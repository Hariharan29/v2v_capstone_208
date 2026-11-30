#!/usr/bin/env python3
"""
run_suite.py — run every test file and total the checks
=======================================================
    python tests/run_suite.py            every file, one process each
    python tests/run_suite.py --quick    skip the files that take minutes

WHY THIS EXISTS
---------------
The suite total has been wrong twice, in two different ways, and both times
because nobody could produce it on demand.

H.147 recorded a figure ASSEMBLED from per-file numbers taken at different
moments; H.148 corrected it by running everything once, by hand, and recorded
1,934. H.149 found that figure to be **32 too high** against a test tree that
is byte-identical to the snapshot it was measured from — so it was a counting
error, not a change in what runs.

`tests/test_phase46_doc_currency.py` cannot catch either, and says so: its
`_suite_check_count()` reads CLAUDE.md's own claim rather than counting, so
every document agreeing with CLAUDE.md proves only that they agree. Its
docstring notes that a wrong number there "is caught the moment the suite is
run in full" — which requires that running it in full be one command.

TWO REPORT FORMATS, AND THAT IS THE TRAP
----------------------------------------
Files in this suite end in one of two ways:

    426 passed, 0 failed          most files
    55/55 checks passed           test_phase1, 6, 8, 8b, 10, 11, 12

A runner that knows only the first silently drops seven files. That undercounts
by ~200 and looks like a plausible total, which is the worst kind of wrong.
Both are matched here, and the LAST match in a file wins — several files print
a per-section tally as well as a final one, and SUMMING every match over-counts
by exactly those intermediate lines.

WHAT "CHECKS" MEANS HERE
------------------------
Checks EXECUTED: passed plus failed. A file that fails 1 of 18 still executed
18, and reporting 17 would make the total move when a flake fires.

SKIPS ARE REPORTED, NEVER COUNTED
---------------------------------
`test_phase10_feature_parity.py` needs the ~15 GB replay dataset and exits 0
with no tally when it is absent. It contributes 4 checks where the dataset is
present and 0 where it is not, so the total is machine-dependent and this
script says which case it measured. Quote the number WITH that condition.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Both endings. See the module docstring for why one is not enough.
PAT_PASSED_FAILED = re.compile(r"(\d+)\s+passed,\s+(\d+)\s+failed")
PAT_N_OF_N = re.compile(r"(\d+)\s*/\s*(\d+)\s+checks passed")

# Minutes each, and they are the ones a --quick pass is for.
SLOW = {"test_phase48_live_dashboard.py", "test_phase53_ops_scripts.py",
        "test_phase52_runner_scripts.py"}


def tally(out: str):
    """(executed, failed) from a file's output, or None if it printed none."""
    a = list(PAT_PASSED_FAILED.finditer(out))
    if a:
        p, f = int(a[-1].group(1)), int(a[-1].group(2))
        return p + f, f
    b = list(PAT_N_OF_N.finditer(out))
    if b:
        p, n = int(b[-1].group(1)), int(b[-1].group(2))
        return n, n - p
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true",
                    help="skip the three slow files")
    ap.add_argument("--timeout", type=int, default=1800)
    args = ap.parse_args()

    files = sorted((ROOT / "tests").glob("test_*.py"))
    if args.quick:
        files = [f for f in files if f.name not in SLOW]

    total = failed = 0
    no_tally, red = [], []
    t0 = time.time()

    for i, f in enumerate(files, 1):
        r = subprocess.run([sys.executable, str(f)], capture_output=True,
                           text=True, timeout=args.timeout, cwd=str(ROOT))
        got = tally(r.stdout + r.stderr)
        if got is None:
            no_tally.append(f.name)
            print(f"{i:3d}/{len(files)}  {f.name:<52} no tally   rc={r.returncode}")
            continue
        n, fl = got
        total += n
        failed += fl
        if fl or r.returncode:
            red.append((f.name, n, fl, r.returncode))
        print(f"{i:3d}/{len(files)}  {f.name:<52} {n:5d} checks "
              f"{fl:3d} failed  rc={r.returncode}")

    print()
    print("=" * 78)
    print(f"  {len(files)} files, {total:,} checks executed, {failed} failures"
          f"   ({time.time() - t0:.0f}s)")
    if no_tally:
        print(f"  reported no tally (skipped, or a crash): {', '.join(no_tally)}")
        print("   -> the total is CONDITIONAL on this; say so when quoting it")
    if red:
        print("  files with failures:")
        for row in red:
            print("    ", row)
    print("=" * 78)
    return 1 if (failed or red) else 0


if __name__ == "__main__":
    sys.exit(main())
