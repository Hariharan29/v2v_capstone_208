#!/usr/bin/env python3
"""
dt_reference.py — the TRAINING dt_sender distribution (BUILD_PLAN H.50)
========================================================================
Computes the distribution of `dt_sender` as the MODEL SAW IT DURING TRAINING,
in exactly the same buckets `vehicle/timing_probe.py` reports at runtime, so
the two can be laid side by side.

WHY. `dt_sender` is computed from a different clock in each place, and nothing
in the code says so because both call the field `rcvTime_ns`:

    training  dt = rcvTime_ns.diff()   <- the dataset's SIMULATED receive time
    runtime   rcvTime_ns = time.time_ns()  <- WALL CLOCK at the container

The three `dt_sender*` features carry **13.08% of Stage 1's split gain**
(`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6,
`dt_sender_roll_std` 1.54% rank 19). An earlier note called roll_std "the 4th
most important feature" — that was SPLIT COUNT, not gain, and is corrected here.

If the two distributions differ materially, 13% of the model's decision gain is
being served values from a different population than it was trained on. H.52
measured them: training is a spike at 1.0 s (99.6% in-band, p99 1.0013) and
runtime is a smear (68-71% in-band), with 14% of runtime observations in the
0.05-0.8 s range where training has EXACTLY ZERO.

This script does NOT assume the skew exists. It measures one side of it.

USAGE — run where the dataset lives (it is not in the repo):

    python3 benchmark/dt_reference.py                      # Test split, all scenarios
    python3 benchmark/dt_reference.py --split Train        # what Stage 1 trained on
    python3 benchmark/dt_reference.py --scenario urban_7
    python3 benchmark/dt_reference.py --json benchmark/results/dt_reference.json

Then compare against the runtime summaries with:

    python3 benchmark/analyse_sweep.py --log <run.log>     # prints the probe lines
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))

from timing_probe import BUCKET_EDGES, _bucket_labels   # noqa: E402  THE same buckets


def summarise(values) -> dict:
    """Same statistics the runtime probe emits, so the two are comparable."""
    s = sorted(v for v in values if v == v)          # drop NaN, as .diff() does
    n = len(s)
    if n == 0:
        return {"n": 0}
    mean = sum(s) / n
    std = math.sqrt(sum((x - mean) ** 2 for x in s) / n)

    def q(p):
        return s[min(int(p * n), n - 1)]

    counts = [0] * (len(BUCKET_EDGES) + 1)
    for x in s:
        i = 0
        while i < len(BUCKET_EDGES) and x >= BUCKET_EDGES[i]:
            i += 1
        counts[i] += 1
    return {
        "n": n, "mean": mean, "std": std,
        "p50": q(0.50), "p95": q(0.95), "p99": q(0.99),
        "min": s[0], "max": s[-1],
        "buckets": {lab: c / n for lab, c in zip(_bucket_labels(), counts)},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="Test",
                    help="Train | Validation | Test (default Test — the split "
                         "the runtime replays)")
    ap.add_argument("--scenario", default=None,
                    help="one scenario name; default is every scenario on disk")
    ap.add_argument("--all-subsets", action="store_true",
                    help="include attack subsets too. Default is the BENIGN "
                         "baseline only, to match what the runtime probe "
                         "measures — dosAttack is a flooding attack whose dt "
                         "distribution is nothing like a 1 Hz beacon.")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    try:
        import pandas as pd
        import pyarrow.dataset as pads
        from common.replay_source import dataset_root, discover_scenarios
    except Exception as e:                                    # noqa: BLE001
        print(f"FATAL: needs pandas+pyarrow and the dataset: {e}")
        return 1

    try:
        root = Path(dataset_root())
    except FileNotFoundError as e:
        print(f"FATAL: {e}")
        print("Run this on the machine that has dataset/flat, or set "
              "REPLAY_DATASET_ROOT.")
        return 1

    scenarios = ([args.scenario] if args.scenario
                 else discover_scenarios(args.split))
    print("=" * 78)
    print(f"TRAINING dt_sender distribution — split={args.split}")
    print("=" * 78)
    print(f"dataset: {root}")
    print("Computed exactly as ids_gbt_tcn/feature_engineering.py does:")
    print("    dt = rcvTime_ns.diff()  grouped by (subset, sender_id)")
    print("i.e. the dataset's SIMULATED receive time, NOT wall clock.\n")

    report = {"split": args.split, "scenarios": {}}
    pooled = []
    for sc in scenarios:
        d = root / sc / args.split
        if not d.exists():
            print(f"  {sc:12s} — no {args.split} split on disk, skipped")
            continue
        # The parquet files are named `part_NN_NNNNN.parquet`, NOT after the
        # scenario — a first version globbed `{scenario}*.parquet` and silently
        # found nothing, reporting "no data found" on a dataset that was
        # present. Glob every parquet in the split directory; the SUBSET is a
        # COLUMN, not a filename.
        files = sorted(d.glob("*.parquet"))
        if not files:
            print(f"  {sc:12s} — no parquet files in {d}, skipped")
            continue
        ds = pads.dataset([str(f) for f in files], format="parquet")
        cols = [c for c in ("rcvTime_ns", "sender_id", "subset")
                if c in ds.schema.names]
        # PUSH THE SUBSET FILTER INTO THE SCAN. Reading every subset into
        # pandas and filtering afterwards loads ~16x more rows than needed —
        # urban_7/Test alone is tens of millions — and ran for >12 minutes
        # without finishing a single scenario.
        #
        # Only the BENIGN baseline subset, whose name is the scenario itself
        # (the others are `<scenario>_<attackClass>`). The runtime probe
        # measures traffic from benign vehicles, so including attack subsets
        # would compare different populations — dosAttack in particular is a
        # flooding attack whose dt distribution is nothing like a 1 Hz beacon.
        filt = None
        if not args.all_subsets and "subset" in ds.schema.names:
            filt = pads.field("subset") == sc
        # Keep this in Arrow/NumPy. Converting sender_id to pandas produced
        # Python string objects for tens of millions of rows and died with
        # ArrayMemoryError on urban_7. Only two columns are needed, and the
        # sender only as a GROUP KEY — so dictionary-encode it to int codes and
        # never materialise the strings.
        tbl = ds.to_table(columns=["rcvTime_ns", "sender_id", "messageID"],
                          filter=filt)
        if tbl.num_rows == 0:
            print(f"  {sc:12s} — no rows with subset=={sc!r}, skipped")
            continue
        import numpy as np
        codes = tbl.column("sender_id").combine_chunks().dictionary_encode()
        sender = np.asarray(codes.indices).astype("int64")
        rcv = np.asarray(tbl.column("rcvTime_ns").combine_chunks(),
                         dtype="float64") / 1e9
        msgid = np.asarray(tbl.column("messageID").combine_chunks(),
                           dtype="int64")
        del tbl, codes

        # REPLICATE ids_gbt_tcn/feature_engineering.py EXACTLY:
        #   line 188  dedup = df.drop_duplicates(["subset","sender_id","messageID"])
        #   line  89  dedup.sort_values(["subset","sender_id","rcvTime_ns"])
        #   line  93  dt = (rcvTime_ns/1e9).groupby([subset,sender_id]).diff()
        #
        # The dedup key is **messageID**, NOT the timestamp. The dataset holds
        # one row per (sender, RECEIVER, message), so a single broadcast
        # appears many times with slightly different rcvTime. Deduping on time
        # keeps those copies, and the sorted diffs then collapse to ~0 —
        # measured p50 0.0000 instead of 1.0000, which is what a first version
        # of this script reported. The training comment says it outright:
        # "the true sequence of messages that sender actually sent, with no
        # receiver-duplication artifacts".
        first = np.lexsort((msgid, sender))
        sender, rcv, msgid = sender[first], rcv[first], msgid[first]
        keep = np.empty(len(rcv), dtype=bool)
        keep[0] = True
        keep[1:] = (sender[1:] != sender[:-1]) | (msgid[1:] != msgid[:-1])
        sender, rcv = sender[keep], rcv[keep]
        del msgid, first, keep

        order = np.lexsort((rcv, sender))
        sender, rcv = sender[order], rcv[order]
        d = np.diff(rcv)
        same = sender[1:] == sender[:-1]      # drops each sender's first row,
        vals = d[same].tolist()               # exactly as .diff()'s NaN does
        del sender, rcv, d, same, order
        pooled.extend(vals)
        st = summarise(vals)
        report["scenarios"][sc] = st
        print(f"  {sc:12s} n={st['n']:>9,}  mean={st['mean']:.4f}  "
              f"std={st['std']:.4f}  p50={st['p50']:.4f}  p99={st['p99']:.4f}")

    if not pooled:
        print("\nNo data found. Check --split and the dataset layout.")
        return 1

    tot = summarise(pooled)
    report["pooled"] = tot
    print(f"\n  {'POOLED':12s} n={tot['n']:>9,}  mean={tot['mean']:.4f}  "
          f"std={tot['std']:.4f}  p50={tot['p50']:.4f}  p99={tot['p99']:.4f}")
    print(f"\n  bucket shares (compare against the runtime TimingProbe lines):")
    for lab, frac in tot["buckets"].items():
        bar = "#" * int(60 * frac)
        print(f"    {lab:>9} {frac:6.3f} {bar}")

    print("\nHOW TO READ THE COMPARISON")
    print("  If the runtime p50/p99 and bucket shares match these, dt_sender is")
    print("  NOT skewed and the L10 timing hypothesis is dead — look elsewhere.")
    print("  If the runtime distribution is wider, or its mass sits outside the")
    print("  trained band, then a top-5 feature is being served from a")
    print("  different population than it was trained on, and the size of that")
    print("  gap is the size of the problem.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
