#!/bin/sh
# cpu_budget.sh — size the BLAS/OpenMP thread pools to the CGROUP, not the host
# ============================================================================
# BUILD_PLAN H.66. Measured inside a `cpus: 1.0` container on a 24-core host:
#
#     threads   mean ms    msg/s     vs 1   throttles
#           1       1.6    616.5    1.00x   0 (0.00s stalled)
#           2       1.4    735.7    0.84x   0 (0.00s stalled)
#           4       5.5    181.8    3.39x   2 (0.13s stalled)
#          24     796.7      1.3  491.14x   240 (316.69s stalled)
#
# 491x, with 316.69 seconds of kernel-enforced stall as direct confirmation.
#
# WHY IT HAPPENS. `cpus: 1.0` is a CFS BANDWIDTH limit — 100 ms of CPU per
# 100 ms period. It is not a CPU MASK, so `os.cpu_count()` AND
# `sched_getaffinity` both still report the host's 24 cores. PyTorch, OpenMP and
# the BLAS libraries size their pools from that, then 24 threads each try to run
# work needing ~1.6 ms of single-thread CPU. Together they demand ~38 ms of CPU
# per pass against a 100 ms budget shared with everything else in the container,
# and the kernel freezes the whole cgroup until the next period.
#
# WHY THIS IS A SHELL SCRIPT AND NOT PYTHON. OpenMP reads OMP_NUM_THREADS when
# it initialises, which happens on `import torch`. Setting it from Python after
# that import is too late. The environment has to be right before the
# interpreter starts, so this is sourced by the entrypoints.
# `common/cpu_budget.py` then repeats the work through `torch.set_num_threads()`
# as a second line of defence for any process that did not come through an
# entrypoint.
#
# FLOOR, NOT ROUND. At a 1.0 quota, 1 and 2 threads throttle zero times while 4
# already throttles twice. Taking the floor of the quota keeps demand inside the
# budget by construction.
#
# An UNLIMITED cgroup leaves everything unset: with no quota the host core count
# is the correct pool size, and overriding it would slow the unconstrained case
# down for no reason.

cpu_budget_detect() {
    # Echoes the integer thread count, or nothing when unconstrained.
    _q=""; _p=""
    if [ -r /sys/fs/cgroup/cpu.max ]; then                 # cgroup v2
        read -r _q _p < /sys/fs/cgroup/cpu.max
        [ "$_q" = "max" ] && return 0
    elif [ -r /sys/fs/cgroup/cpu/cpu.cfs_quota_us ] \
      && [ -r /sys/fs/cgroup/cpu/cpu.cfs_period_us ]; then # cgroup v1
        _q=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us 2>/dev/null)
        _p=$(cat /sys/fs/cgroup/cpu/cpu.cfs_period_us 2>/dev/null)
        [ -z "$_q" ] || [ "$_q" -le 0 ] 2>/dev/null && return 0
    else
        return 0
    fi
    [ -z "$_p" ] || [ "$_p" -le 0 ] 2>/dev/null && return 0
    _t=$(( _q / _p ))                                      # integer div = floor
    [ "$_t" -lt 1 ] && _t=1
    echo "$_t"
}

# H.69: a CAP on top of the quota. Measured at a fixed 1.0 cpu quota, the
# Stage 2 forward pass is MONOTONIC in thread count:
#
#     threads    1      2      4     24
#     mean ms  1.6    1.9    5.9  136.6
#
# One thread is optimal and more is always worse. A 15-message x 27-feature TCN
# is far too small to amortise thread-coordination overhead, so parallelism buys
# nothing and costs a great deal. Pinning to the QUOTA alone was right for the
# pathological 1-cpu case and wrong as a ceiling everywhere else: it handed the
# unconstrained mode 24 threads for a model that peaks at 1, and that mode then
# measured 345 ms against the constrained mode's 2.3 ms.
#
# The receive path runs continuously and is what this protects. FL local
# TRAINING is a different workload — batched over many windows — and may prefer
# more threads; if round times regress, raise TORCH_MAX_THREADS and measure
# rather than assuming. That trade-off is untested.
TORCH_MAX_THREADS="${TORCH_MAX_THREADS:-1}"

cpu_budget_apply() {
    # Respect an explicit operator override: if OMP_NUM_THREADS is already set,
    # someone chose it deliberately and this must not silently disagree.
    if [ -n "${OMP_NUM_THREADS:-}" ]; then
        echo "[cpu_budget] OMP_NUM_THREADS=$OMP_NUM_THREADS already set — leaving it alone"
        return 0
    fi
    _threads=$(cpu_budget_detect)
    if [ -z "$_threads" ]; then
        # No quota, but the cap still applies: the thread count that is optimal
        # for this model does not depend on how many cores are available.
        _threads="$TORCH_MAX_THREADS"
        _why="no CPU quota; applying the model cap"
    else
        _why="cgroup quota"
        if [ "$_threads" -gt "$TORCH_MAX_THREADS" ]; then
            echo "[cpu_budget] quota allows $_threads threads, capping to $TORCH_MAX_THREADS"
            echo "[cpu_budget]   (this model is monotonic in thread count: 1.6ms at 1,"
            echo "[cpu_budget]    5.9ms at 4, 136.6ms at 24 — H.69)"
            _threads="$TORCH_MAX_THREADS"
        fi
    fi
    OMP_NUM_THREADS="$_threads";      export OMP_NUM_THREADS
    MKL_NUM_THREADS="$_threads";      export MKL_NUM_THREADS
    OPENBLAS_NUM_THREADS="$_threads"; export OPENBLAS_NUM_THREADS
    NUMEXPR_NUM_THREADS="$_threads";  export NUMEXPR_NUM_THREADS
    TORCH_NUM_THREADS="$_threads";    export TORCH_NUM_THREADS
    echo "[cpu_budget] $_why — pinning thread pools to $_threads"
    echo "[cpu_budget]   (unset would default to the HOST core count and throttle;"
    echo "[cpu_budget]    measured 491x slower at 24 threads under a 1.0 cpu quota, H.66)"
}
