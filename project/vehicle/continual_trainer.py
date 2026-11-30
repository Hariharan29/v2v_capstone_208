"""
continual_trainer.py — Continual Learning Training Data Preparer
================================================================
BUILD_PLAN.md Part D / Decision D1 item 4 (Phase 11): trains Stage 2 ONLY,
and no longer builds windows itself.

What changed and why: this module used to receive raw per-message feature
ROWS from two buffers and slide a window over them. That is now both
impossible and wrong:
  - impossible: replay_buffer.py stores WINDOWS now (Decision D1 item 5), so
    there are no rows to slide over;
  - wrong: sliding a window across a buffer of rows silently mixes messages
    from DIFFERENT senders into one window. The IDS's real windows are
    strictly per-sender (ids_inference.py keeps one deque per sender_id, and
    the training-side windowing groups by (subset, sender_id) for exactly
    this reason — see ids_gbt_tcn/windowing.py). The old behaviour produced
    windows that could never occur at inference time.
The buffer now hands over the exact windows the IDS actually classified, so
this module's job reduces to shuffling and splitting them.

Also note there is only ONE buffer now (attack windows). The benign buffer
was dropped — Stage 2's label space has no Benign class to train against;
see replay_buffer.py's docstring for the full reasoning.

Pipeline
--------
  attack_windows (from ReplayBuffer.sample_all())
        ↓
  Shuffle
        ↓
  80/20 train/val split
        ↓
  X_train, y_train, X_val, y_val   (X: (N, WINDOW_SIZE, N_FEATURES) float32)

Owner: Member A (vehicle module)
"""

from __future__ import annotations
import glob
import logging
import os
from typing import List, Optional, Tuple

import numpy as np

from common.constants import WINDOW_SIZE, N_FEATURES
from common.class_taxonomy import STAGE2_CLASS_NAMES, N_STAGE2_CLASSES

logger = logging.getLogger(__name__)

# (window, subtype_label_idx) — matches replay_buffer.Sample
Sample = Tuple[np.ndarray, int]
TrainBatch = Tuple[
    Optional[np.ndarray],  # X_train — (N, WINDOW_SIZE, N_FEATURES) float32
    Optional[np.ndarray],  # y_train — (N,) int64
    Optional[np.ndarray],  # X_val
    Optional[np.ndarray],  # y_val
]

# Below this many windows an FL round is not worth running — a handful of
# windows produces a gradient dominated by noise, and Krum's distance
# computation is more informative when clients send comparably-sized updates.
#
# H.117 registered this as CONTINUAL_MIN_WINDOWS and deliberately did NOT
# change it. Anchors SUPPLEMENT observed windows; they must never manufacture a
# round local traffic did not justify. If they did, a vehicle that saw no
# attacks would still train — on data identical to every other vehicle's — and
# the abstainer semantics every FL figure depends on (H.71/H.73) would change
# underneath the measurement.
MIN_WINDOWS_FOR_ROUND = int(os.environ.get("CONTINUAL_MIN_WINDOWS", "8"))


class ContinualTrainer:
    """
    Prepares Stage 2 training batches from the attack replay buffer.

    Parameters
    ----------
    window_size   : int   — temporal sequence length (must match the TCN's input)
    val_fraction  : float — fraction of windows reserved for validation
    seed          : int   — NumPy RNG seed for reproducible shuffling
    """

    def __init__(
        self,
        window_size: int = WINDOW_SIZE,
        val_fraction: float = 0.2,
        seed: int = 42,
        anchor_enabled: bool = True,
        anchor_ratio: float = 1.0,
        anchor_path: str = "",
        model_dir: str = "/app/model",
    ):
        self.window_size = window_size
        self.val_fraction = val_fraction
        self._rng = np.random.default_rng(seed)
        self.anchor_ratio = max(0.0, float(anchor_ratio))
        self._anchor_X = None
        self._anchor_y = None
        self._anchor_by_class = {}
        if anchor_enabled:
            self._load_anchor(anchor_path, model_dir)

    # ── rehearsal anchor (H.117) ─────────────────────────────────────────────

    def _load_anchor(self, anchor_path: str, model_dir: str) -> None:
        """Load the frozen GROUND-TRUTH windows, or warn and carry on without.

        Absence is a WARNING, not a failure. The artifact ships in the image,
        so a missing file means an older image or a checkout that never ran the
        export — in both cases the right behaviour is the pre-H.117 one, said
        out loud, rather than a container that will not start.
        """
        path = anchor_path
        if not path:
            hits = sorted(glob.glob(os.path.join(model_dir, "stage2_anchor_*.npz")))
            if len(hits) > 1:
                logger.error(
                    f"[ContinualTrainer] {len(hits)} anchor artifacts in "
                    f"{model_dir}: {hits}. Refusing to guess — set "
                    f"CONTINUAL_ANCHOR_PATH. Continuing WITHOUT anchoring.")
                return
            path = hits[0] if hits else ""
        if not path or not os.path.exists(path):
            logger.warning(
                f"[ContinualTrainer] CONTINUAL_ANCHOR_ENABLED=1 but no anchor "
                f"artifact found (looked for stage2_anchor_*.npz in "
                f"{model_dir}). Training on PSEUDO-LABELS ALONE, which is the "
                f"configuration measured to collapse Stage 2's output space to "
                f"~4-5 labels (FINDINGS 31.8). Build one with "
                f"ids_gbt_tcn/export_anchor_set.py.")
            return

        z = np.load(path, allow_pickle=False)
        X, y = z["X"].astype(np.float32), z["y"].astype(np.int64)
        # Shape is a HARD failure where absence was not: a wrong-width anchor
        # means V0 artifacts against a V1 runtime, and mixing those trains the
        # TCN on a different feature space than it serves (H.39/H.56).
        if X.ndim != 3 or X.shape[1] != self.window_size or X.shape[2] != N_FEATURES:
            raise ValueError(
                f"Anchor {path} has windows of shape {X.shape[1:]}, expected "
                f"({self.window_size}, {N_FEATURES}). A V0 anchor cannot be "
                f"used with a V1 runtime.")
        if y.size and (y.min() < 0 or y.max() >= N_STAGE2_CLASSES):
            raise ValueError(
                f"Anchor {path} carries label indices outside "
                f"0..{N_STAGE2_CLASSES - 1}.")

        self._anchor_X, self._anchor_y = X, y
        self._anchor_by_class = {int(c): np.flatnonzero(y == c)
                                 for c in np.unique(y)}
        absent = [STAGE2_CLASS_NAMES[i] for i in range(N_STAGE2_CLASSES)
                  if i not in self._anchor_by_class]
        logger.info(
            f"[ContinualTrainer] Rehearsal anchor loaded: {len(y)} windows, "
            f"{len(self._anchor_by_class)}/{N_STAGE2_CLASSES} classes, "
            f"ratio={self.anchor_ratio} — every class keeps ground-truth "
            f"gradient signal each round regardless of what the model "
            f"currently predicts (H.117).")
        if absent:
            logger.warning(
                f"[ContinualTrainer] No anchor windows for {absent} — those "
                f"classes remain exposed to the collapse this exists to stop.")

    def _sample_anchor(self, n: int) -> np.ndarray:
        """Indices for ~n anchor windows, EVERY class before any class repeats.

        The floor is one window per class, even when that exceeds n. A round in
        which some class contributes no gradient is precisely the round that
        starts the forgetting, so the guarantee is worth a handful of extra
        windows on a small batch.
        """
        classes = sorted(self._anchor_by_class)
        per = max(1, n // max(1, len(classes)))
        picked = []
        for c in classes:
            idx = self._anchor_by_class[c]
            k = int(min(per, len(idx)))
            picked.extend(self._rng.choice(idx, k, replace=False).tolist())
        if len(picked) < n:
            rest = np.setdiff1d(np.arange(len(self._anchor_y)),
                                np.asarray(picked, dtype=np.int64))
            extra = int(min(n - len(picked), len(rest)))
            if extra > 0:
                picked.extend(self._rng.choice(rest, extra, replace=False).tolist())
        return np.asarray(picked, dtype=np.int64)

    # ── Public API ────────────────────────────────────────────────────────────

    def prepare_training_data(self, attack_windows: List[Sample]) -> TrainBatch:
        """
        Shuffle and split pre-built windows into train/val arrays.

        Parameters
        ----------
        attack_windows : list of (window, subtype_label_idx) from ReplayBuffer

        Returns
        -------
        (X_train, y_train, X_val, y_val) or (None, None, None, None) if there
        are too few windows for a meaningful round.
        """
        if len(attack_windows) < MIN_WINDOWS_FOR_ROUND:
            logger.debug(
                f"[ContinualTrainer] Only {len(attack_windows)} windows buffered "
                f"(need {MIN_WINDOWS_FOR_ROUND}) — skipping this round. "
                f"Attack-free rounds are normal, especially early on."
            )
            return None, None, None, None

        X = np.stack([w for w, _ in attack_windows]).astype(np.float32)
        y = np.array([lab for _, lab in attack_windows], dtype=np.int64)

        if X.shape[1] != self.window_size:
            logger.error(
                f"[ContinualTrainer] Buffered windows have length {X.shape[1]}, "
                f"expected {self.window_size} — refusing to train on a shape the "
                f"model cannot consume."
            )
            return None, None, None, None

        idx = self._rng.permutation(len(X))
        X, y = X[idx], y[idx]

        split = max(1, int(len(X) * (1.0 - self.val_fraction)))
        X_train, y_train = X[:split], y[:split]
        X_val, y_val = X[split:], y[split:]

        # ── H.117: mix in the frozen ground-truth anchor ─────────────────────
        # TRAIN ONLY, never validation. Validation stays exactly what it was —
        # this vehicle's own pseudo-labelled observations — so the metric the FL
        # client reports still measures local agreement and stays comparable to
        # every run recorded before this change. Anchoring the validation set
        # would make the number go up for a reason unrelated to the fleet.
        # ratio <= 0 means NO anchor windows, not "the per-class floor anyway".
        # The floor inside _sample_anchor exists to protect a small batch, not
        # to override an operator who turned the mixture off; a knob that does
        # not reach zero cannot be swept to zero.
        n_anchor = 0
        if (self._anchor_X is not None and len(X_train) > 0
                and self.anchor_ratio > 0):
            sel = self._sample_anchor(int(round(len(X_train) * self.anchor_ratio)))
            if sel.size:
                X_train = np.concatenate([X_train, self._anchor_X[sel]])
                y_train = np.concatenate([y_train, self._anchor_y[sel]])
                # Reshuffle: without it every real window precedes every anchor,
                # so with mini-batching the last batches of an epoch would be
                # pure anchor and the gradient would not be the mixture intended.
                perm = self._rng.permutation(len(X_train))
                X_train, y_train = X_train[perm], y_train[perm]
                n_anchor = int(sel.size)

        # Mitigation (c) support: the class distribution actually being trained
        # on this round, logged where it is most useful to spot drift.
        unique, counts = np.unique(y_train, return_counts=True)
        dist_str = " | ".join(f"class{c}={n}" for c, n in zip(unique, counts))
        # The class_dist here now covers observed AND anchor windows, which is
        # what the model actually trains on. `anchor=` separates the two, so the
        # buffer's own coverage — the quantity H.116 read back to find the
        # collapse — is still recoverable from the log.
        logger.info(
            f"[ContinualTrainer] Stage 2 dataset: total_windows={len(X)} "
            f"train={len(X_train)} val={len(X_val)} anchor={n_anchor} "
            f"classes={len(unique)} | class_dist: [{dist_str}]"
        )

        return X_train, y_train, X_val, y_val
