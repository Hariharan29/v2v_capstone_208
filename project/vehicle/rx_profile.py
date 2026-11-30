"""
rx_profile.py — where does a receiver's CPU time actually go? (H.62)
====================================================================
A 0.50-penetration sweep cell discarded 798 messages with

    REPLAY/SKEW REJECTED: message age 30.3s exceeds +/-30.0s window

sustained across the whole run (ages 30.0-92.7 s, median 30.8). The receiver
was tens of seconds behind the traffic. Two synchronous calls run INLINE on the
asyncio event loop for every received message, and the reception loop is
strictly serial (`async for` then `await self._handle_bsm`, with no real await
point in the hot path), so one message is fully processed before the next is
read:

    vehicle.py:437   verify_and_decrypt_full()   ECDSA P-256 + AES-GCM, or
                                                 FALCON in MODE_SECURE
    vehicle.py:492   ids.ingest()                Stage 1 LightGBM, then the
                                                 Stage 2 TCN when Stage 1 flags

An earlier note in this project attributed the backlog to VERIFICATION. That
was never measured. Stage 2 is a PyTorch convolution stack and only runs on
messages Stage 1 flags as malicious — which is exactly what rises with attacker
penetration — so it is the better suspect. This module exists to settle it with
numbers instead of an argument.

THE DECISIVE FIGURE IS `busy`, NOT THE MEANS. Per-call means say which stage is
expensive; `busy` (time in that stage divided by elapsed wall time) says whether
the core is SATURATED, and that is what decides the remedy:

    busy total < ~60%   the loop is BLOCKED, not saturated. Moving the work to
                        a single-worker executor (option D) is sufficient: the
                        loop keeps draining Redis and messages stop aging.

    busy total ~ 100%   the core is SATURATED. Option D cannot help, because a
                        worker thread shares the same core — it would only move
                        the backlog from the Redis buffer into the executor
                        queue, and message age is measured to the moment of
                        verification, so reported ages could get WORSE. The
                        remedy is then to reduce per-message cost or to shed
                        load explicitly and COUNT the drops.

Design follows vehicle/timing_probe.py (H.50) deliberately: one summary line
per interval rather than per-message logging, a single env switch, and a log
format analyse_sweep.py can parse. A profiler that costs measurable time would
change the thing it measures — this is two perf_counter reads and a float
add per stage.

Disable with IDS_RX_PROFILE=0.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Dict, List

logger = logging.getLogger(__name__)

ENABLED = os.environ.get("IDS_RX_PROFILE", "1") not in ("0", "", "false", "False")
LOG_EVERY_S = float(os.environ.get("IDS_RX_PROFILE_EVERY_S", "30"))

# The stages timed. Kept explicit rather than free-form so the summary line has
# a fixed shape and the analyser regex cannot drift.
STAGES = ("verify", "ingest", "stage2")

# H.64: `stage2` runs INSIDE `ingest` — vehicle.py times ingest(), which calls
# _run_inference(), which calls _run_stage2(). Summing all three therefore
# double-counts Stage 2, and the first real measurement produced busy_total up
# to 2.03 on a single core, which is impossible for a wall-time fraction and
# should have been caught by the bounds check in the tests. It was not, because
# the test only asserted each STAGE stays within [0, 1].
#
# Only the top-level stages contribute to the total. Stage 2 is still reported
# in full, as a share of the same wall clock, because attribution is the whole
# point — it is just not added twice.
NESTED_STAGES = ("stage2",)
TOP_LEVEL_STAGES = tuple(s for s in STAGES if s not in NESTED_STAGES)

_profiles: Dict[str, "RxProfile"] = {}


def get_profile(vehicle_id: str) -> "RxProfile":
    """One profile per vehicle, shared by every module that records into it.

    `vehicle.py` times `verify` and `ingest`; `ids_inference.py` times `stage2`
    from inside the cascade. They must land in the SAME object or the summary
    would report two unrelated halves of one message's cost.
    """
    p = _profiles.get(vehicle_id)
    if p is None:
        p = _profiles[vehicle_id] = RxProfile(vehicle_id)
    return p


class _Stage:
    __slots__ = ("n", "total", "samples", "worst")

    def __init__(self):
        self.n = 0
        self.total = 0.0
        self.samples: List[float] = []
        self.worst = 0.0

    def add(self, dt: float) -> None:
        self.n += 1
        self.total += dt
        self.worst = max(self.worst, dt)
        # Bounded reservoir: percentiles need samples, but an unbounded list on
        # a flooding receiver is its own memory leak. 4096 is ample for a p99
        # over a 30 s window and costs ~32 KB.
        if len(self.samples) < 4096:
            self.samples.append(dt)

    def reset(self) -> None:
        self.n = 0
        self.total = 0.0
        self.samples = []
        self.worst = 0.0


class RxProfile:
    """Accumulates per-stage wall time for one receiving vehicle."""

    def __init__(self, vehicle_id: str):
        self.vehicle_id = vehicle_id
        self._stages = {s: _Stage() for s in STAGES}
        # H.67: ONE clock. Durations are measured with perf_counter, so the
        # window must be too. Mixing perf_counter for the numerator and
        # monotonic for the denominator let `busy` exceed 1.0 by clock drift
        # alone under load — a real failure observed in the suite, and
        # indistinguishable at a glance from the H.64 double-counting bug.
        self._window_start = time.perf_counter()
        self._last_log = time.perf_counter()
        self._messages = 0
        self._discards = 0

    # ── recording ─────────────────────────────────────────────────────────────
    def observe(self, stage: str, seconds: float) -> None:
        if not ENABLED or stage not in self._stages:
            return
        self._stages[stage].add(seconds)
        if time.perf_counter() - self._last_log >= LOG_EVERY_S:
            self.flush()

    def message(self) -> None:
        """One fully-handled received message, for a throughput figure."""
        if ENABLED:
            self._messages += 1

    def discard(self) -> None:
        """One message rejected by the replay/skew window — the symptom this
        module exists to explain, counted in the same place as the cause."""
        if ENABLED:
            self._discards += 1

    def timer(self, stage: str) -> "_Timer":
        """`with profile.timer("verify"): ...` — a context manager so a raised
        exception still records the time already spent."""
        return _Timer(self, stage)

    # ── reporting ─────────────────────────────────────────────────────────────
    def flush(self) -> None:
        if not ENABLED:
            return
        now = time.perf_counter()
        elapsed = max(now - self._window_start, 1e-9)

        parts = []
        busy_total = 0.0
        for name in STAGES:
            st = self._stages[name]
            if st.n == 0:
                parts.append(f"{name}: n=0")
                continue
            s = sorted(st.samples)
            busy = st.total / elapsed
            # H.64: nested stages are reported but NOT added — see NESTED_STAGES.
            if name in TOP_LEVEL_STAGES:
                busy_total += busy
            parts.append(
                f"{name}: n={st.n} mean={st.total / st.n * 1000:.2f}ms "
                f"p50={_q(s, 0.50) * 1000:.2f}ms p95={_q(s, 0.95) * 1000:.2f}ms "
                f"p99={_q(s, 0.99) * 1000:.2f}ms max={st.worst * 1000:.2f}ms "
                f"busy={busy:.3f}"
            )

        logger.info(
            f"[RxProfile:{self.vehicle_id}] window={elapsed:.1f}s "
            f"msgs={self._messages} discards={self._discards} "
            f"throughput={self._messages / elapsed:.1f}/s "
            f"busy_total={busy_total:.3f} | " + " | ".join(parts)
        )
        # The interpretation, emitted with the numbers so a reader of the log
        # does not have to remember the threshold.
        if busy_total >= 0.85:
            logger.warning(
                f"[RxProfile:{self.vehicle_id}] busy_total={busy_total:.3f} — the "
                f"event loop's core is SATURATED. Moving this work to an "
                f"executor cannot add throughput on a 1-core container; reduce "
                f"per-message cost or shed load explicitly (H.62)."
            )

        for st in self._stages.values():
            st.reset()
        self._messages = 0
        self._discards = 0
        self._window_start = now
        self._last_log = now

    def final_report(self) -> None:
        if ENABLED and any(st.n for st in self._stages.values()):
            self.flush()


class _Timer:
    __slots__ = ("_p", "_stage", "_t0")

    def __init__(self, p: RxProfile, stage: str):
        self._p = p
        self._stage = stage
        self._t0 = 0.0

    def __enter__(self):
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        # Records even when the body raised: a failed verification still
        # consumed the core, and excluding it would understate `busy`.
        self._p.observe(self._stage, time.perf_counter() - self._t0)
        return False


def _q(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    return sorted_vals[min(int(p * len(sorted_vals)), len(sorted_vals) - 1)]
