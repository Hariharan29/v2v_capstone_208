#!/usr/bin/env python3
"""Phase 50 — the Stage 2 rehearsal anchor (H.117).

WHAT IS BEING PROTECTED
-----------------------
Stage 2's continual-training labels are its own predictions, and the
`REPLAY_MIN_CONFIDENCE` gate admits only what the model is already sure about.
A class it becomes unsure of never re-enters the buffer, is never trained on,
and is lost. Measured across nine runs (FINDINGS 31.8): every run that trained
emits 3.9-5.4 effective output labels whether shown 4, 8 or 9 classes; the one
run that did not train emits 11.27 from 13.

The fix mixes frozen GROUND-TRUTH windows into every batch. The property that
matters is [C]: a buffer holding ONE class must still produce a training set
covering ALL of them. Everything else here guards a way that could silently
stop being true.

    python tests/test_phase50_rehearsal_anchor.py
"""
from __future__ import annotations

import io
import os
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "vehicle", ROOT / "common"):
    sys.path.insert(0, str(p))

from common.class_taxonomy import STAGE2_CLASS_NAMES, N_STAGE2_CLASSES  # noqa: E402
from common.constants import WINDOW_SIZE, N_FEATURES                    # noqa: E402
from common import constants as C                                       # noqa: E402

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" — {detail}" if detail else ""))


def _anchor_paths():
    return sorted((ROOT / "model").glob("stage2_anchor_*.npz"))


def _trainer(**kw):
    from continual_trainer import ContinualTrainer
    return ContinualTrainer(**kw)


def _buffer(label: int, n: int):
    """n buffered windows, ALL of one class — the collapsed case."""
    return [(np.zeros((WINDOW_SIZE, N_FEATURES), dtype=np.float32), label)
            for _ in range(n)]


# ── [A] the artifact ────────────────────────────────────────────────────────
def test_artifact():
    print("\n[A] the shipped anchor artifact matches the runtime contract")
    hits = _anchor_paths()
    check("[A1] exactly one stage2_anchor_*.npz in model/", len(hits) == 1,
          f"{[h.name for h in hits]}")
    if len(hits) != 1:
        return
    z = np.load(str(hits[0]), allow_pickle=False)
    X, y = z["X"], z["y"]
    check("[A2] windows are (WINDOW_SIZE, N_FEATURES)",
          X.ndim == 3 and X.shape[1:] == (WINDOW_SIZE, N_FEATURES), f"{X.shape}")
    check("[A3] float32, as the buffer stores", X.dtype == np.float32, str(X.dtype))
    check("[A4] every Stage 2 class has anchor windows",
          len(set(y.tolist())) == N_STAGE2_CLASSES,
          f"{len(set(y.tolist()))}/{N_STAGE2_CLASSES}")
    check("[A5] labels index STAGE2_CLASS_NAMES",
          y.min() >= 0 and y.max() < N_STAGE2_CLASSES, f"{y.min()}..{y.max()}")
    check("[A6] class order recorded matches the taxonomy",
          list(z["classes"]) == list(STAGE2_CLASS_NAMES))
    # H.56: the buffer stores SCALED numerics. An unscaled anchor would train
    # the TCN on sender_pos_y around 454,574 while it is served values near 0 —
    # the exact defect that cost every pre-H.56 FL metric.
    num = X[:, :, :len(C.NUMERIC_FEATURE_COLS)]
    check("[A7] numeric block is standardised, not raw",
          float(np.abs(num).max()) < 60.0, f"max|numeric|={np.abs(num).max():.1f}")
    scaler = str(z["scaler"])
    check("[A8] built with the scaler that is actually shipped",
          (ROOT / "model" / scaler).exists(), scaler)
    check("[A9] NOT built from the Test split", str(z["split"]) != "Test",
          str(z["split"]))


# ── [B] the property the fix exists for ─────────────────────────────────────
def test_one_class_buffer_trains_all():
    print("\n[B] a buffer holding ONE class still trains on ALL of them")
    hits = _anchor_paths()
    if not hits:
        check("[B] anchor artifact present", False, "no artifact to test")
        return
    t = _trainer(anchor_enabled=True, anchor_path=str(hits[0]))
    Xt, yt, Xv, yv = t.prepare_training_data(_buffer(3, 20))
    check("[B1] a batch is produced", Xt is not None)
    if Xt is None:
        return
    check("[B2] the training set covers every Stage 2 class",
          len(set(yt.tolist())) == N_STAGE2_CLASSES,
          f"{sorted(set(yt.tolist()))}")
    # The whole failure mode is a class receiving NO gradient for a round.
    check("[B3] without the anchor it would cover exactly one",
          len(set(_trainer(anchor_enabled=False)
                  .prepare_training_data(_buffer(3, 20))[1].tolist())) == 1)


# ── [C] the boundaries the mixture must respect ─────────────────────────────
def test_boundaries():
    print("\n[C] anchoring stays inside its remit")
    hits = _anchor_paths()
    if not hits:
        return
    t = _trainer(anchor_enabled=True, anchor_path=str(hits[0]))

    # VALIDATION stays local. Anchoring it would raise the reported metric for
    # a reason unrelated to the fleet and break comparability with every
    # earlier run.
    Xt, yt, Xv, yv = t.prepare_training_data(_buffer(3, 50))
    check("[C1] validation holds only the buffered class",
          set(yv.tolist()) == {3}, f"{sorted(set(yv.tolist()))}")

    # A round must still be justified by REAL observations (H.71/H.73
    # abstainer semantics). Anchors supplement; they never manufacture.
    out = t.prepare_training_data(_buffer(3, 2))
    check("[C2] too few real windows still abstains", out == (None, None, None, None))

    # The knob must reach zero, or it cannot be swept to zero.
    t0 = _trainer(anchor_enabled=True, anchor_path=str(hits[0]), anchor_ratio=0.0)
    check("[C3] ratio 0 injects nothing",
          len(set(t0.prepare_training_data(_buffer(3, 20))[1].tolist())) == 1)

    # Ratio scales the mixture.
    n_by_ratio = {}
    for r in (0.5, 1.0, 2.0):
        tr = _trainer(anchor_enabled=True, anchor_path=str(hits[0]), anchor_ratio=r)
        n_by_ratio[r] = len(tr.prepare_training_data(_buffer(3, 100))[0])
    check("[C4] more ratio, more windows",
          n_by_ratio[0.5] < n_by_ratio[1.0] < n_by_ratio[2.0], f"{n_by_ratio}")


# ── [D] failure modes ───────────────────────────────────────────────────────
def test_failure_modes():
    print("\n[D] absence warns, wrong shape refuses")
    # A missing artifact is an older image, not a reason to refuse to start.
    t = _trainer(anchor_enabled=True, anchor_path="", model_dir=str(ROOT / "tests"))
    check("[D1] a missing anchor degrades to pseudo-labels, no exception",
          t._anchor_X is None)

    # A wrong-width anchor means V0 artifacts against a V1 runtime. That must
    # NOT degrade quietly: it would train the TCN in a different feature space
    # than it serves (H.39/H.56).
    import tempfile
    bad = Path(tempfile.gettempdir()) / "phase50_bad_anchor.npz"
    np.savez(bad, X=np.zeros((4, WINDOW_SIZE, N_FEATURES - 6), dtype=np.float32),
             y=np.zeros(4, dtype=np.int64))
    raised = False
    try:
        _trainer(anchor_enabled=True, anchor_path=str(bad))
    except ValueError:
        raised = True
    check("[D2] a V0-width anchor raises rather than degrading", raised)
    bad.unlink(missing_ok=True)


# ── [E] the settings are real, not decorative ───────────────────────────────
def test_settings_reach_the_code():
    print("\n[E] the newly registered settings are read by the code")
    from common.runtime_config import SETTINGS
    names = {s.name for s in SETTINGS}
    for n in ("REPLAY_MIN_CONFIDENCE", "REPLAY_MAX_PER_CLASS_FRACTION",
              "REPLAY_BUFFER_ATTACK_MAX", "CONTINUAL_MIN_WINDOWS",
              "CONTINUAL_ANCHOR_ENABLED", "CONTINUAL_ANCHOR_RATIO",
              "CONTINUAL_ANCHOR_PATH", "FL_ATTACK_OUTLIER_SIGMA",
              "FL_ATTACK_FLAG_ROUNDS", "ATTACK_CAMPAIGN_MIN_MESSAGES",
              "ATTACK_CAMPAIGN_MAX_MESSAGES", "ATTACK_IDLE_MIN_S",
              "ATTACK_IDLE_MAX_S", "REPLAY_HARD_MIN_MESSAGES"):
        check(f"[E] {n} registered", n in names)

    # H.117 moved the ring-buffer capacity to an env literal in vehicle.py so
    # the registry drift check can read it. The literal must not drift from
    # constants.py, which is where it came from.
    src = io.open(ROOT / "vehicle" / "vehicle.py", encoding="utf-8").read()
    m = re.search(r'os\.environ\.get\(\s*"REPLAY_BUFFER_ATTACK_MAX"\s*,\s*"(\d+)"',
                  src)
    check("[E] the vehicle.py literal == constants.REPLAY_BUFFER_ATTACK_MAX",
          bool(m) and int(m.group(1)) == C.REPLAY_BUFFER_ATTACK_MAX,
          f"literal={m.group(1) if m else None} constants={C.REPLAY_BUFFER_ATTACK_MAX}")

    # The gate that CAUSES the collapse must stay reachable; a hard-coded copy
    # left behind would be the "wrong copy silently wins" failure again.
    rb = io.open(ROOT / "vehicle" / "replay_buffer.py", encoding="utf-8").read()
    check("[E] MIN_CONFIDENCE reads the environment",
          "REPLAY_MIN_CONFIDENCE" in rb and "MIN_CONFIDENCE = 0.9" not in rb)


def main():
    print("=" * 74)
    print("  PHASE 50 — Stage 2 rehearsal anchor (H.117)")
    print("=" * 74)
    test_artifact()
    test_one_class_buffer_trains_all()
    test_boundaries()
    test_failure_modes()
    test_settings_reach_the_code()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)


if __name__ == "__main__":
    main()
