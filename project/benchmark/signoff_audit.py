#!/usr/bin/env python3
"""
signoff_audit.py — the seven sign-off passes, re-runnable
=========================================================
Written for the 2026-08-21 sign-off and kept because four of the five defects
it found were the kind that come back the moment a document is edited: a
generated artefact left stale, a duplicated section number, a next-steps list
of finished work, and a suite total that was assembled instead of measured.

    python benchmark/signoff_audit.py            all seven passes
    python benchmark/signoff_audit.py --pass 4   just one

WHAT EACH PASS IS FOR

    1  archives   every cited run still exists; every artefact ships; nothing
                  generated is older than what generates it
    2  numbers    every headline recomputed FROM THE SHIPPED ARTIFACT, not from
                  the transcription modules, and traced into every document
    3  code       frozen contracts, no stubs, no TF/Keras, real crypto, no
                  gateway, no baked tunable, no leaked developer path
    4  claims     no retired figure standing unmarked; no hardware cell tagged
                  [M]; every registered limitation reaching the report
    5  repro      TABLES.md and REPORT.md rebuild byte-identical; figures
                  rebuild; the harness runs; the crypto record names its host
    6  docs       no duplicated section number, no dead link, no stale
                  next-steps list, every script documented
    7  ops        the operator surface: scripts refuse cleanly, .env is the one
                  edit point, compose is passthrough, the safe defaults hold

A NOTE ON WHAT A FAILURE MEANS HERE. In the pass that produced these, EIGHT of
the twelve initial failures were the CHECK being wrong rather than the project:
a `.joblib` glob for a `.npz` artefact, a substring test that matched the
comment forbidding the thing it looked for, a heading regex that truncated
"31.11a" to "31.11" and invented duplicates. Read a failure as a question, not
a verdict, and check the check first.
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent / "signoff"
PASSES = [
    ("a1_archives.py", "archives, logs and the runs the project cites"),
    ("a2_numbers.py", "headline numbers, recomputed from the shipped artifact"),
    ("a3_implementation.py", "implementation integrity"),
    ("a4_claims.py", "claims, provenance and retired figures"),
    ("a5_repro.py", "reproducibility: regenerate and diff"),
    ("a6_docs.py", "document structure and internal consistency"),
    ("a7_ops.py", "operations, configuration and the run contract"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pass", dest="only", type=int,
                    help="run one pass, 1-7")
    args = ap.parse_args()

    todo = [PASSES[args.only - 1]] if args.only else PASSES
    failed = []
    for f, what in todo:
        r = subprocess.run([sys.executable, str(HERE / f)])
        if r.returncode:
            failed.append(f)

    print()
    print("=" * 78)
    if failed:
        print(f"  SIGN-OFF: {len(failed)} pass(es) reported a failure: "
              f"{', '.join(failed)}")
        print("  Check the CHECK before the project — eight of the twelve")
        print("  failures in the original run were the check's own fault.")
    else:
        print(f"  SIGN-OFF: all {len(todo)} pass(es) clean")
    print("=" * 78)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
