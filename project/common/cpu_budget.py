"""
cpu_budget.py — size torch's thread pool to the CGROUP, not the host (H.66)
===========================================================================
The primary fix is `common/cpu_budget.sh`, sourced by the entrypoints, because
OpenMP reads `OMP_NUM_THREADS` when it initialises on `import torch` and a
Python-side change after that is too late for the OpenMP pool.

This module is the SECOND line of defence, and it is not redundant:

  - `torch.set_num_threads()` still takes effect after import for torch's own
    intra-op pool, which is what runs the Stage 2 convolutions;
  - `fl_server` has no entrypoint at all (`CMD ["python", "server.py"]`), so the
    shell path never runs there;
  - anything invoked directly — a diagnostic, a test, `docker compose run` with
    an overridden entrypoint — bypasses the shell too.

Measured inside a `cpus: 1.0` container on a 24-core host (H.66):

    threads    1 -> 1.6 ms, 0 throttles
    threads   24 -> 796.7 ms, 240 throttles, 316.69 s stalled     (491x)

`cpus: 1.0` is a CFS BANDWIDTH limit, not a CPU mask, so `os.cpu_count()` and
`sched_getaffinity` both still report 24 and every thread-pool default is wrong.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def cgroup_cpu_quota() -> Optional[float]:
    """The CPU budget this process actually has, in cores, or None if
    unconstrained. Reads the cgroup rather than inferring from core counts —
    the whole defect is that the core counts lie under a bandwidth limit."""
    try:
        v2 = Path("/sys/fs/cgroup/cpu.max")
        if v2.exists():
            parts = v2.read_text().split()
            if len(parts) == 2 and parts[0] != "max":
                q, p = int(parts[0]), int(parts[1])
                return q / p if p > 0 else None
            return None
        q_f = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
        p_f = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
        if q_f.exists() and p_f.exists():
            q, p = int(q_f.read_text()), int(p_f.read_text())
            if q > 0 and p > 0:
                return q / p
    except Exception:                                            # noqa: BLE001
        pass
    return None


# H.69: the CAP. Measured at a fixed 1.0 cpu quota, the Stage 2 forward pass is
# MONOTONIC in thread count — 1.6 ms at 1, 1.9 at 2, 5.9 at 4, 136.6 at 24. One
# thread is optimal and more is always worse: a 15 x 27 TCN cannot amortise
# thread-coordination overhead. Pinning to the quota alone fixed the pathological
# 1-cpu case and left the 24-cpu case at 345 ms against constrained's 2.3 ms.
#
# Applies with OR without a quota, because the optimum is a property of the
# model, not of how many cores happen to be free.
#
# The receive path is what this protects. FL local TRAINING is batched over many
# windows and may prefer more; if round times regress, raise this and MEASURE
# rather than assume. That trade-off is untested.
MAX_THREADS = max(1, int(os.environ.get("TORCH_MAX_THREADS", "1")))


def target_threads() -> Optional[int]:
    """The thread count to use: min(floor(quota), MAX_THREADS), minimum 1.

    Floor rather than round on the quota, from the measurement: at a 1.0 quota,
    1 and 2 threads throttle zero times while 4 throttles twice. Flooring keeps
    demand inside the budget by construction.

    Returns MAX_THREADS even when unconstrained — see the note above.
    """
    quota = cgroup_cpu_quota()
    if quota is None:
        return MAX_THREADS
    return max(1, min(int(quota), MAX_THREADS))


def configure(log: bool = True) -> Optional[int]:
    """Pin torch's thread pools to the cgroup budget. Returns the count applied,
    or None when unconstrained or torch is unavailable.

    Safe to call more than once and safe to call when torch is not installed —
    this runs in containers that may not have it.
    """
    n = target_threads()
    if n is None:
        return None

    explicit = os.environ.get("OMP_NUM_THREADS")
    try:
        import torch
    except Exception:                                            # noqa: BLE001
        return None

    before = torch.get_num_threads()
    try:
        torch.set_num_threads(n)
        # Inter-op is a separate pool and can only be set before any parallel
        # work has started; failing here is normal and not worth an error.
        try:
            torch.set_num_interop_threads(n)
        except Exception:                                        # noqa: BLE001
            pass
    except Exception as e:                                       # noqa: BLE001
        if log:
            logger.warning(f"[cpu_budget] could not set torch threads: {e}")
        return None

    if log:
        q = cgroup_cpu_quota()
        qs = f"{q:.2f} cpu quota" if q is not None else "no quota"
        logger.info(
            f"[cpu_budget] {qs}, cap {MAX_THREADS} -> torch threads {before} -> {n}"
            + (f" (OMP_NUM_THREADS={explicit} set by the entrypoint)" if explicit
               else " (OMP_NUM_THREADS was NOT set — the entrypoint did not run,"
                    " so the OpenMP pool may still be host-sized)")
        )
        if before > n * 2:
            logger.warning(
                f"[cpu_budget] the default was {before} threads. Left alone this "
                f"model runs 491x slower under a 1.0 cpu quota (316.69 s stalled, "
                f"H.66) and 84x slower even at 24 (H.69)."
            )
    return n
