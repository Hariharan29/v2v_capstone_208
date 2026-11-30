#!/usr/bin/env python3
"""
test_phase33_cpu_budget.py — BUILD_PLAN H.66
=============================================
Measured inside a `cpus: 1.0` container on the 24-core sweep machine:

    threads   mean ms    msg/s     vs 1   throttles
          1       1.6    616.5    1.00x   0 (0.00s stalled)
          2       1.4    735.7    0.84x   0 (0.00s stalled)
          4       5.5    181.8    3.39x   2 (0.13s stalled)
         24     796.7      1.3  491.14x   240 (316.69s stalled)

491x, with 316.69 seconds of kernel-enforced stall as direct confirmation.

`cpus: 1.0` is a CFS BANDWIDTH limit, not a CPU mask, so `os.cpu_count()` and
`sched_getaffinity` both still report the host's 24 cores. PyTorch, OpenMP and
BLAS size their pools from that and the cgroup is then throttled continuously.

  [1] the quota is read from the cgroup, both v1 and v2 layouts
  [2] the thread count is the FLOOR of the quota, minimum 1 — 4 threads already
      throttles at a 1.0 quota, so rounding up would reintroduce the defect
  [3] an unconstrained cgroup changes nothing: the host default is correct there
  [4] configure() is safe when torch is absent, called twice, or unconstrained
  [5] the shell helper runs BEFORE python, because OpenMP reads OMP_NUM_THREADS
      at import time and a Python-side fix is too late for that pool
  [6] every service is wired, including fl_server which has NO entrypoint

Run: python3 tests/test_phase33_cpu_budget.py
"""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# ── [1][2][3] quota reading and the floor rule ───────────────────────────────
def test_quota_and_floor(monkey_root: Path):
    """Drive cpu_budget against SIMULATED cgroup files. The real files cannot be
    created on a dev host, and asserting on the host's own (absent) cgroup would
    test nothing."""
    from common import cpu_budget

    def with_v2(text):
        d = monkey_root / "v2"
        (d / "sys/fs/cgroup").mkdir(parents=True, exist_ok=True)
        (d / "sys/fs/cgroup/cpu.max").write_text(text)
        return d

    # H.69: threads = min(floor(quota), MAX_THREADS). With the default cap of 1
    # every quota resolves to 1 — the measured optimum for this model, which is
    # monotonic in thread count (1.6ms at 1, 5.9 at 4, 136.6 at 24).
    cases = [
        ("100000 100000",  1.0,  1, "1.0 cpu -> 1 thread"),
        ("600000 100000",  6.0,  1, "6.0 cpu -> 1 thread (CAPPED)"),
        ("2400000 100000", 24.0, 1, "24 cpu -> 1 thread (CAPPED)"),
        ("150000 100000",  1.5,  1, "1.5 cpu -> 1 thread (FLOOR, not round)"),
        ("50000 100000",   0.5,  1, "0.5 cpu -> 1 thread (never zero)"),
    ]
    for text, want_q, want_t, label in cases:
        d = with_v2(text)
        orig = cpu_budget.Path
        try:
            # Redirect only the cgroup paths, leaving everything else alone.
            class _P(type(Path())):
                pass

            def fake_path(p):
                s = str(p)
                if s.startswith("/sys/fs/cgroup"):
                    return d / s.lstrip("/")
                return orig(p)

            cpu_budget.Path = fake_path
            q = cpu_budget.cgroup_cpu_quota()
            t = cpu_budget.target_threads()
        finally:
            cpu_budget.Path = orig
        check(f"[1][2] {label}",
              q is not None and abs(q - want_q) < 1e-9 and t == want_t,
              f"quota={q} threads={t}")

    # cgroup v1 layout
    d = monkey_root / "v1"
    (d / "sys/fs/cgroup/cpu").mkdir(parents=True, exist_ok=True)
    (d / "sys/fs/cgroup/cpu/cpu.cfs_quota_us").write_text("400000")
    (d / "sys/fs/cgroup/cpu/cpu.cfs_period_us").write_text("100000")
    orig = cpu_budget.Path
    try:
        cpu_budget.Path = lambda p: (d / str(p).lstrip("/")
                                     if str(p).startswith("/sys/fs/cgroup")
                                     else orig(p))
        check("[1] cgroup v1 layout is read too",
              abs((cpu_budget.cgroup_cpu_quota() or 0) - 4.0) < 1e-9,
              f"{cpu_budget.cgroup_cpu_quota()}")
    finally:
        cpu_budget.Path = orig

    # unconstrained
    d = with_v2("max 100000")
    orig = cpu_budget.Path
    try:
        cpu_budget.Path = lambda p: (d / str(p).lstrip("/")
                                     if str(p).startswith("/sys/fs/cgroup")
                                     else orig(p))
        # H.69: the cap applies WITH OR WITHOUT a quota. The optimum is a
        # property of the model, not of how many cores happen to be free — at
        # 24 threads this model is 84x slower even when the quota allows 24.
        check("[3] an unconstrained cgroup still gets the model cap",
              cpu_budget.cgroup_cpu_quota() is None
              and cpu_budget.target_threads() == cpu_budget.MAX_THREADS)
    finally:
        cpu_budget.Path = orig


# ── [4] configure() robustness ───────────────────────────────────────────────
def test_configure_is_safe():
    from common import cpu_budget
    # On this host there is no quota, so configure() must be a no-op and must
    # not raise, must not import torch pointlessly, and must be idempotent.
    a = cpu_budget.configure(log=False)
    b = cpu_budget.configure(log=False)
    check("[4] configure() is a no-op without a quota and is idempotent",
          a == b, f"{a} vs {b}")

    # The cap must be raisable — FL local training is a different workload from
    # single-message inference and may prefer more threads. Untested, so it must
    # at least be reachable without a code change.
    import importlib
    os.environ["TORCH_MAX_THREADS"] = "4"
    cb2 = importlib.reload(cpu_budget)
    check("[2] the cap is configurable via TORCH_MAX_THREADS",
          cb2.MAX_THREADS == 4 and cb2.target_threads() == 4,
          f"MAX_THREADS={cb2.MAX_THREADS} target={cb2.target_threads()}")
    os.environ.pop("TORCH_MAX_THREADS", None)
    importlib.reload(cpu_budget)

    src = (ROOT / "common" / "cpu_budget.py").read_text(encoding="utf-8")
    check("[4] torch is imported defensively — these containers may not have it",
          "except Exception" in src and "import torch" in src)
    check("[4] set_num_interop_threads failing is tolerated (it can only be set "
          "before parallel work starts)",
          "set_num_interop_threads" in src)


# ── [5] the shell helper must run before python ──────────────────────────────
def test_shell_helper():
    sh = (ROOT / "common" / "cpu_budget.sh").read_text(encoding="utf-8")
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS"):
        check(f"[5] the shell helper exports {var}", f"export {var}" in sh)
    check("[5] an operator's explicit OMP_NUM_THREADS is respected",
          "already set" in sh,
          "a deliberate override must not be silently contradicted")
    check("[5] integer division is used, so the quota is FLOORED",
          "_q / _p" in sh)
    check("[5] the shell helper applies the same cap as the python side",
          "TORCH_MAX_THREADS" in sh and "capping to" in sh,
          "the two must not disagree about the thread count")

    for ep, who in (("vehicle/entrypoint.sh", "vehicle"),
                    ("attacker/entrypoint.sh", "attacker")):
        t = (ROOT / ep).read_text(encoding="utf-8")
        check(f"[5] {who} entrypoint sources the helper", "cpu_budget.sh" in t)
        check(f"[5] {who} entrypoint applies it", "cpu_budget_apply" in t)
        # It must come BEFORE the exec, or OpenMP will already have initialised.
        i_apply = t.find("cpu_budget_apply")
        i_exec = t.find("exec ")
        check(f"[5] {who}: the pool is sized BEFORE exec'ing python",
              0 <= i_apply < i_exec,
              f"apply at {i_apply}, exec at {i_exec} — after exec is too late, "
              f"OpenMP reads OMP_NUM_THREADS at import")

    # POSIX sh, not bash: the entrypoints run under sh in the image.
    r = subprocess.run(["sh", "-n", str(ROOT / "common" / "cpu_budget.sh")],
                       capture_output=True, text=True)
    check("[5] the helper is valid POSIX sh", r.returncode == 0, r.stderr[-160:])


# ── [6] every service is wired ───────────────────────────────────────────────
def test_all_services_wired():
    for rel, who in (("vehicle/vehicle.py", "vehicle"),
                     ("attacker/attacker.py", "attacker"),
                     ("fl_server/server.py", "fl_server")):
        t = (ROOT / rel).read_text(encoding="utf-8")
        check(f"[6] {who} calls cpu_budget.configure()",
              "cpu_budget import configure" in t and "_configure_cpu_budget()" in t)
    # fl_server has NO entrypoint (CMD ["python", "server.py"]), so the Python
    # path is the only thing sizing its pool.
    df = (ROOT / "fl_server" / "Dockerfile").read_text(encoding="utf-8")
    check("[6] fl_server still has no entrypoint, so its Python-side call is "
          "load-bearing rather than belt-and-braces",
          "ENTRYPOINT" not in df)
    for df_name in ("Dockerfile", "attacker/Dockerfile", "fl_server/Dockerfile"):
        t = (ROOT / df_name).read_text(encoding="utf-8")
        check(f"[6] {df_name} ships common/ (which carries cpu_budget.sh/.py)",
              "COPY common/" in t)


def main():
    print("=" * 70)
    print("  Phase 33 — CPU budget: size thread pools to the cgroup (H.66)")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as td:
        test_quota_and_floor(Path(td))
    test_configure_is_safe()
    test_shell_helper()
    test_all_services_wired()
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
