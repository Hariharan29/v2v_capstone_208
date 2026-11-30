#!/usr/bin/env python3
"""
timing_probe.py — measure the dt_sender train/serve skew (BUILD_PLAN H.50)
===========================================================================
`dt_sender` and its rolling statistics are computed from DIFFERENT clocks in
training and at runtime, and nothing in the code says so because both call the
field `rcvTime_ns`:

    training  ids_gbt_tcn/feature_engineering.py:93
              dt = rcvTime_ns.diff()          <- the DATASET's SIMULATED
                                                 receive time. Clean ~1 s BSM
                                                 cadence, low variance.

    runtime   vehicle/vehicle.py:451
              bsm.rcvTime_ns = time.time_ns() <- WALL CLOCK at this container.
              common/feature_engineering_online.py:177
              dt_sender = cur_rcv_time_s - prev.prev_rcv_time_s

So at runtime `dt_sender` measures Redis queueing, container scheduling and CPU
contention. It is not a property of the replayed data at all.

WHY THIS MATTERS ENOUGH TO INSTRUMENT: `dt_sender_roll_std` is the **4th most
important feature** in the deployed V1 booster (36,695 split gain, behind only
sender_distance_to_road_edge, sender_pos_x and sender_pos_y — see
gbt-tcn-v1.log). A top-5 feature whose serve-time distribution is set by system
load, not by the data, is a candidate root cause for L10 that no previous
hypothesis covered.

WHAT THIS PROBE DOES NOT ASSUME. It does not assume the skew exists or that it
causes false positives. It records the runtime distribution so it can be
compared against the training distribution (computed by
`benchmark/dt_reference.py` on a machine that has the dataset). If the two
match, this hypothesis dies and L10 must be explained some other way.

DESIGN CONSTRAINTS
  - Cheap: one float append and a comparison per message. No I/O per message.
  - Quiet: one summary line per vehicle per IDS_TIMING_LOG_EVERY_S (default
    30 s), not one line per message. A 6-vehicle 20-minute run adds ~240 lines.
  - Append-only where it touches an existing line, so every H.38/H.42 regex
    keeps matching (the discipline that has kept old logs parseable).
  - Off by default? NO — deliberately ON. It costs almost nothing and the runs
    it is meant to explain are already being captured. Set
    IDS_TIMING_PROBE=0 to disable.
"""
from __future__ import annotations

import logging
import math
import os
import time
from typing import Dict, List

logger = logging.getLogger(__name__)

ENABLED = os.environ.get("IDS_TIMING_PROBE", "1").strip() not in ("0", "false", "no")
LOG_EVERY_S = float(os.environ.get("IDS_TIMING_LOG_EVERY_S", "30"))

# The dataset's BSM cadence is ~1 s. Anything far from that at runtime is
# queueing/scheduling, not data. These buckets are reported as fractions so a
# reader can see the shape of the distortion without the raw samples.
#
# Chosen around the expected 1 s rather than as even decades: the question is
# "how far from the trained cadence", not "what order of magnitude".
BUCKET_EDGES = (0.05, 0.25, 0.5, 0.8, 1.25, 2.0, 5.0)


def _bucket_labels() -> List[str]:
    out = [f"<{BUCKET_EDGES[0]:g}"]
    for lo, hi in zip(BUCKET_EDGES, BUCKET_EDGES[1:]):
        out.append(f"{lo:g}-{hi:g}")
    out.append(f">={BUCKET_EDGES[-1]:g}")
    return out


class TimingProbe:
    """Accumulates dt_sender observations and emits periodic summaries.

    One instance per vehicle. Samples are kept only until the next summary, so
    memory is bounded by the message rate times LOG_EVERY_S rather than by the
    run length.
    """

    def __init__(self, vehicle_id: str):
        self.vehicle_id = vehicle_id
        self._samples: List[float] = []
        self._by_sender: Dict[str, int] = {}
        self._next_log = time.monotonic() + LOG_EVERY_S
        self._total = 0
        self._summaries = 0

    def observe(self, sender_id: str, dt_sender: float) -> None:
        """Record one dt_sender. NaN (a sender's first message) is skipped —
        the training side drops it too (`.diff()` yields NaN on the first row
        of each group), so counting it here would compare different things."""
        if not ENABLED:
            return
        if dt_sender is None or dt_sender != dt_sender:      # NaN check
            return
        self._samples.append(float(dt_sender))
        self._by_sender[sender_id] = self._by_sender.get(sender_id, 0) + 1
        self._total += 1
        if time.monotonic() >= self._next_log:
            self.flush()

    def flush(self) -> None:
        """Emit one summary line and reset the window."""
        self._next_log = time.monotonic() + LOG_EVERY_S
        if not self._samples:
            return
        s = sorted(self._samples)
        n = len(s)
        mean = sum(s) / n
        var = sum((x - mean) ** 2 for x in s) / n
        std = math.sqrt(var)

        def q(p: float) -> float:
            return s[min(int(p * n), n - 1)]

        counts = [0] * (len(BUCKET_EDGES) + 1)
        for x in s:
            i = 0
            while i < len(BUCKET_EDGES) and x >= BUCKET_EDGES[i]:
                i += 1
            counts[i] += 1
        hist = " ".join(f"{lab}={c / n:.3f}"
                        for lab, c in zip(_bucket_labels(), counts))

        self._summaries += 1
        # ONE line, fixed key=value shape so analyse_sweep can parse it without
        # a bespoke format. `senders` distinguishes "one chatty sender" from
        # "the whole fleet", which matters when reading a distortion spike.
        logger.info(
            f"[TimingProbe:{self.vehicle_id}] dt_sender n={n} senders={len(self._by_sender)} "
            f"mean={mean:.4f} std={std:.4f} p50={q(0.50):.4f} p95={q(0.95):.4f} "
            f"p99={q(0.99):.4f} min={s[0]:.4f} max={s[-1]:.4f} {hist}"
        )
        self._samples.clear()
        self._by_sender.clear()

    def final_report(self) -> None:
        """Flush whatever is left. Called at shutdown so the last window is not
        silently lost — the tail of a run is where load is often highest."""
        if not ENABLED:
            return
        self.flush()
        logger.info(
            f"[TimingProbe:{self.vehicle_id}] FINAL total_observations={self._total} "
            f"summaries={self._summaries}"
        )
