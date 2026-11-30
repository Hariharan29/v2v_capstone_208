"""
replay_buffer.py — Thread-Safe Ring Buffer for Continual Learning
=================================================================
BUILD_PLAN.md Part D / Decision D1 item 5 (Phase 11): stores WINDOWS
(WINDOW_SIZE x N_FEATURES float32) plus the predicted subtype label, NOT
single feature rows as before. The old contract (one raw 17-feature row per
entry, windowed later by continual_trainer.py) is retired along with
BSMMessage.to_feature_vector() — the IDS cascade now works on windows
natively (vehicle/ids_inference.py already maintains a WINDOW_SIZE sliding
buffer per sender), so the window is what is actually available at the moment
a detection happens, and re-deriving one from stored rows would be both
redundant and wrong (rows from different senders must never be windowed
together).

Only ONE buffer is used now, not two. Decision D1: "The benign buffer loses
its training role entirely (Stage 1 never retrains) — keep it only if it's
still wanted for local metrics, otherwise drop it and say why." It is
DROPPED. Reason, stated explicitly: Stage 2 is a 14-way ATTACK-SUBTYPE
classifier whose label space contains no Benign class at all
(STAGE2_CLASS_NAMES), so a benign window has no valid target to train
against. Feeding benign windows in would require inventing a 15th "Benign"
class that the shipped stage2_classes_*.json does not have, silently
diverging the federated model from the centrally-trained one it must stay
compatible with. Benign traffic counts are still visible via the IDS's own
per-message logging, so nothing observable is lost.

Pseudo-label self-training mitigations (Decision D1's "Accepted costs" —
these are REQUIRED, not optional, and are implemented here):
  (a) confidence gate  — only windows whose Stage 2 softmax confidence
                          exceeds MIN_CONFIDENCE are buffered at all
  (b) per-class cap    — no single predicted class may occupy more than
                          MAX_PER_CLASS_FRACTION of the buffer, so one
                          confidently-wrong class cannot dominate training
  (c) distribution log — class_distribution() is logged every FL round by
                          vehicle.py, so collapse/drift is visible rather
                          than silent
At runtime a vehicle has no ground truth: Stage 2's training labels are
Stage 2's OWN predictions. This risks reinforcing its own errors. These
mitigations bound that risk; they do not eliminate it. This remains a
genuine open limitation of the design — see BUILD_PLAN.md Decision D1.

Ring Buffer Behaviour
---------------------
- Fixed maximum capacity (configurable, default from constants.py).
- When full, the oldest window is silently evicted to make room.
- The buffer persists across training rounds — it does NOT clear after
  a round; old data gradually ages out via eviction.

Owner: Member A (vehicle module)
"""

from __future__ import annotations
import logging
import os
import threading
from collections import Counter, deque
from typing import Deque, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

# A single buffered sample: (window, subtype_label_idx)
#   window : (WINDOW_SIZE, N_FEATURES) float32
#   label  : int — index into common.class_taxonomy.STAGE2_CLASS_NAMES
#            (the 14-way space the TCN actually outputs), NOT into CLASS_NAMES
Sample = Tuple[np.ndarray, int]

# (a) Only buffer a window if Stage 2 was at least this confident. D1 says
# "start ~0.9, tune" — starting value, not a tuned one.
# H.117: registered as REPLAY_MIN_CONFIDENCE. H.116 measured this gate to be
# the CAUSE of Stage 2's output-space collapse rather than a mitigation for it —
# it admits only what the model is already sure about, so a class it becomes
# unsure of never re-enters the buffer and is never trained on again.
MIN_CONFIDENCE = float(os.environ.get("REPLAY_MIN_CONFIDENCE", "0.9"))

# (b) No single predicted class may exceed this fraction of buffer occupancy.
# H.117: registered as REPLAY_MAX_PER_CLASS_FRACTION. Bounds how much of the
# buffer ONE class may take; it cannot see the buffer's class SET shrinking,
# because a class at 0% occupancy is under every cap.
MAX_PER_CLASS_FRACTION = float(os.environ.get("REPLAY_MAX_PER_CLASS_FRACTION", "0.5"))


class ReplayBuffer:
    """
    Fixed-capacity ring buffer storing (window, subtype_label) pairs.

    Parameters
    ----------
    max_size       : int   — maximum number of windows to retain (oldest evicted first)
    name           : str   — descriptive name for logging
    min_confidence : float — mitigation (a); windows below this are rejected
    max_per_class_fraction : float — mitigation (b)
    """

    def __init__(
        self,
        max_size: int,
        name: str = "replay",
        min_confidence: float = MIN_CONFIDENCE,
        max_per_class_fraction: float = MAX_PER_CLASS_FRACTION,
    ):
        self._buffer: Deque[Sample] = deque(maxlen=max_size)
        self._max_size = max_size
        self.name = name
        self.min_confidence = min_confidence
        self.max_per_class_fraction = max_per_class_fraction

        # H.56 defect 3 — this class claimed thread-safety it did not have.
        # It is genuinely reached from two threads: vehicle.py's asyncio loop
        # calls add() on every detection, while the FL client thread calls
        # sample_all() from _get_training_data(). add()'s per-class cap is a
        # read-modify-write (count, then append) which can miscount when
        # interleaved, so the cap silently stopped bounding what it exists to
        # bound. Individual deque ops are atomic under CPython, so nothing was
        # corrupted — the mitigation was just unreliable.
        self._lock = threading.RLock()

        self._total_added = 0        # cumulative accepted (never reset)
        self._rejected_confidence = 0
        self._rejected_class_cap = 0

        logger.debug(
            f"[ReplayBuffer:{name}] Initialised (max_size={max_size}, "
            f"min_confidence={min_confidence}, max_per_class_fraction={max_per_class_fraction})"
        )

    # ── Public API ────────────────────────────────────────────────────────────

    def add(self, window: np.ndarray, label: int, confidence: float) -> bool:
        """
        Offer one (window, predicted-subtype) pair to the buffer. Returns True
        if it was accepted, False if a mitigation rejected it.

        Parameters
        ----------
        window     : (WINDOW_SIZE, N_FEATURES) float32 — the exact window the
                      IDS classified (NOT re-derived from stored rows)
        label      : int   — Stage 2's predicted class index into
                      STAGE2_CLASS_NAMES
        confidence : float — Stage 2's softmax probability for `label`
        """
        with self._lock:
            # (a) confidence gate
            if confidence < self.min_confidence:
                self._rejected_confidence += 1
                return False

            # (b) per-class occupancy cap — only enforced once the buffer holds
            # enough to make the fraction meaningful, otherwise the very first
            # window of any class would trivially be "100% of the buffer".
            # The count and the append must be ONE atomic step (H.56 defect 3).
            if len(self._buffer) >= 10:
                current = sum(1 for _, lab in self._buffer if lab == label)
                if (current + 1) / (len(self._buffer) + 1) > self.max_per_class_fraction:
                    self._rejected_class_cap += 1
                    return False

            self._buffer.append((np.asarray(window, dtype=np.float32), int(label)))
            self._total_added += 1
            return True

    def sample_all(self) -> List[Sample]:
        """Return ALL windows currently in the buffer (insertion order).

        Called from the FL client THREAD while the event loop may be adding —
        the copy is taken under the lock so the caller gets a consistent
        snapshot rather than a buffer mutating underneath it."""
        with self._lock:
            return list(self._buffer)

    def sample(self, n: int) -> List[Sample]:
        """Return UP TO n randomly selected windows."""
        with self._lock:
            if not self._buffer:
                return []
            n = min(n, len(self._buffer))
            all_samples = list(self._buffer)
        idx = np.random.choice(len(all_samples), size=n, replace=False)
        return [all_samples[i] for i in idx]

    def class_distribution(self) -> dict:
        """Mitigation (c): predicted-class occupancy, for per-round logging.
        A collapsing/drifting local model shows up here as one class
        approaching the cap while others empty out."""
        with self._lock:
            return dict(Counter(lab for _, lab in self._buffer))

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer)

    @property
    def total_added(self) -> int:
        """Cumulative windows ACCEPTED (monotonic — not reset on eviction)."""
        return self._total_added

    @property
    def is_empty(self) -> bool:
        return len(self._buffer) == 0

    def stats(self) -> dict:
        """Snapshot of buffer state for logging — taken atomically, so the
        counts in one line are mutually consistent."""
        with self._lock:
            return self._stats_locked()

    def _stats_locked(self) -> dict:
        return {
            "name": self.name,
            "current": len(self._buffer),
            "max_size": self._max_size,
            "total_added": self._total_added,
            "fill_pct": round(100.0 * len(self._buffer) / self._max_size, 1),
            "rejected_low_confidence": self._rejected_confidence,
            "rejected_class_cap": self._rejected_class_cap,
            "class_distribution": self.class_distribution(),
        }
