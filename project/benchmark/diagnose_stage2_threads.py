#!/usr/bin/env python3
"""
diagnose_stage2_threads.py — why is one Stage 2 forward pass 3-5 seconds? (H.65)
=================================================================================
The three-mode sweep (H.64) measured the same Stage 2 forward pass, on the same
model and the same messages, at wildly different latencies:

    cpus 1.0     2,670 - 5,354 ms      throughput 0.3 msg/s, 877 discards
    cpus 6.0       135 -   381 ms      throughput 2.1 msg/s,   4 discards
    cpus 24.0      216 -   481 ms      throughput 2.4 msg/s, 221 discards

One to six cores is a 10-20x change, which is not scaling.

THE FIRST HYPOTHESIS WAS THREAD THRASHING, AND A LOCAL TEST DID NOT SUPPORT IT.
On an unconstrained host, varying `torch.set_num_threads` from 1 to 24 moved the
mean from 25.4 ms to 27.0 ms — no thrashing at all. That test could not be
conclusive, because the host had NO CPU QUOTA, and the quota is the thing under
suspicion.

THE MECHANISM THAT FITS. Docker's `cpus: 1.0` is a CFS bandwidth limit:
`cpu.cfs_quota_us = 100000` per `cpu.cfs_period_us = 100000`, i.e. 100 ms of CPU
per 100 ms of wall time. PyTorch sizes its intra-op thread pool from the HOST
core count and does NOT read the cgroup quota, so in a 1-CPU container on a
24-core host it may run 24 threads. A forward pass that costs ~25 ms of
single-thread CPU then costs up to 24 x 25 = 600 ms of CPU time, which cannot
fit in a 100 ms budget: the container is throttled and frozen until the next
period, repeatedly. Wall-clock latency inflates by far more than the thread
count, because each throttle stalls every thread mid-operation.

This script settles it INSIDE the container, where the quota exists.

    docker compose run --rm vehicle python3 /app/benchmark/diagnose_stage2_threads.py

Or against a specific quota without compose:

    docker run --rm --cpus=1.0 -v "$PWD:/app" -w /app <image> \
        python3 benchmark/diagnose_stage2_threads.py

WHAT TO CONCLUDE
  - if 1 thread is dramatically faster than the default, the fix is one line and
    the discards are an artefact of thread configuration, not of the detector;
  - if all thread counts are equally slow, the core genuinely cannot run this
    model at this rate, and the remedy is explicit load shedding (H.65.2).
"""
from __future__ import annotations

import os
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))


def _cgroup_quota() -> str:
    """The CPU budget this process actually has, read from the cgroup rather
    than assumed. v2 first, then v1."""
    try:
        v2 = Path("/sys/fs/cgroup/cpu.max")
        if v2.exists():
            q, p = v2.read_text().split()
            return "unlimited" if q == "max" else f"{int(q) / int(p):.2f} cpu"
        q = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
        p = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
        if q.exists() and p.exists():
            qv, pv = int(q.read_text()), int(p.read_text())
            return "unlimited" if qv < 0 else f"{qv / pv:.2f} cpu"
    except Exception:                                            # noqa: BLE001
        pass
    return "unknown (not a cgroup, or not readable)"


def _throttle_stats():
    """nr_throttled / throttled_time — direct evidence that the quota is biting,
    rather than an inference from latency."""
    try:
        v2 = Path("/sys/fs/cgroup/cpu.stat")
        if v2.exists():
            d = dict(l.split() for l in v2.read_text().splitlines() if " " in l)
            return int(d.get("nr_throttled", 0)), int(d.get("throttled_usec", 0)) / 1e6
        v1 = Path("/sys/fs/cgroup/cpu/cpu.stat")
        if v1.exists():
            d = dict(l.split() for l in v1.read_text().splitlines() if " " in l)
            return int(d.get("nr_throttled", 0)), int(d.get("throttled_time", 0)) / 1e9
    except Exception:                                            # noqa: BLE001
        pass
    return None, None


def main() -> int:
    import torch
    import ids_inference as ii
    from common.constants import (NUMERIC_FEATURE_COLS as N,
                                  CATEGORICAL_FEATURE_COLS as C, WINDOW_SIZE)

    print("=" * 72)
    print("  Stage 2 latency against torch thread count, UNDER THIS CPU QUOTA")
    print("=" * 72)
    print(f"  cgroup cpu budget      : {_cgroup_quota()}")
    print(f"  os.cpu_count()         : {os.cpu_count()}   <- what torch sizes from")
    if hasattr(os, "sched_getaffinity"):
        print(f"  sched_getaffinity      : {len(os.sched_getaffinity(0))}")
    print(f"  torch.get_num_threads(): {torch.get_num_threads()}   <- the default in use")
    print(f"  OMP_NUM_THREADS        : {os.environ.get('OMP_NUM_THREADS', '<unset>')}")
    print()

    ii._load_artifacts(os.environ.get("MODEL_DIR", str(ROOT / "model")))
    row = {c: 0.0 for c in N}
    row["sender_pos_x"], row["sender_pos_y"] = 216151.0, 454574.0
    for c in C:
        row[c] = "normal"
    w = deque([dict(row) for _ in range(WINDOW_SIZE)])
    eng = ii.IDSInferenceEngine.__new__(ii.IDSInferenceEngine)
    eng._windows = {"v": w}
    eng.window_size = WINDOW_SIZE

    default = torch.get_num_threads()
    counts = sorted({1, 2, 4, default, os.cpu_count() or 1})
    print(f"  {'threads':>8}{'mean ms':>10}{'p50':>9}{'p95':>9}{'max':>9}"
          f"{'msg/s':>9}{'vs 1':>8}   throttles")
    base = None
    for nt in counts:
        torch.set_num_threads(nt)
        for _ in range(3):
            eng._run_stage2("v", w)                    # warm up
        t0n, t0t = _throttle_stats()
        ts = []
        for _ in range(30):
            t0 = time.perf_counter()
            eng._run_stage2("v", w)
            ts.append((time.perf_counter() - t0) * 1000)
        t1n, t1t = _throttle_stats()
        ts.sort()
        mean = sum(ts) / len(ts)
        if base is None:
            base = mean
        thr = ("-" if t0n is None
               else f"{t1n - t0n} ({t1t - t0t:.2f}s stalled)")
        print(f"  {nt:>8}{mean:>10.1f}{ts[len(ts)//2]:>9.1f}"
              f"{ts[int(0.95*len(ts))]:>9.1f}{ts[-1]:>9.1f}"
              f"{1000/mean:>9.1f}{mean/base:>7.2f}x   {thr}")
    torch.set_num_threads(default)

    print()
    print("  HOW TO READ THIS")
    print("    A large gap between 1 thread and the default means PyTorch is")
    print("    running host-count threads inside a quota that cannot feed them,")
    print("    and the fix is to pin the thread count to the quota. A non-zero")
    print("    and RISING throttle count is direct confirmation.")
    print("    Flat rows mean the model genuinely cannot run at this rate on this")
    print("    budget, and load shedding is the remedy instead (H.65.2).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
