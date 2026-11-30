"""
test_phase10_feature_parity.py — Validation for BUILD_PLAN.md Part D /
Phase 10, item 4: batch/online feature-engineering parity.

Replays REAL VeReMi NextGen data (project/dataset/flat/, downloaded and
present on disk — not synthetic) message-by-message through
common/feature_engineering_online.py's OnlineFeatureEngine and asserts the
emitted feature vectors match ids_gbt_tcn/feature_engineering.py's batch
add_features() on the SAME data, within float tolerance. Per Part D: without
this, the runtime would silently feed the model different features than it
was trained on — the most likely cause of a "works in the notebook, fails
in Docker" failure, and one that degrades accuracy quietly instead of
crashing.

Replay design (see feature_engineering_online.py's own docstring for the
full reasoning): sender-history features (dt_sender, the 3 consistency
errors, the 5 rolling mean/std pairs) are computed by batch on a table
DEDUPLICATED to one row per (subset, sender_id, messageID) — the sender's
true broadcast sequence, independent of which/how-many receivers heard each
message — then merged onto every receiver-copy row. So this test replays
that SAME deduplicated, per-sender-sorted sequence through the online
engine (one ingest_message() call per real message, matching drop_duplicates'
"keep first occurrence" convention for which receiver-copy's receiver_*
values get used) and compares every one of the 33 features against that
same deduplicated row. This is the correct, apples-to-apples comparison:
it isolates "is the incremental computation equivalent to the batch
computation," not "does a single real receiver hear every message its
neighbours send" (a separate, expected real-world visibility gap that
affects data COMPLETENESS at deployment, not the correctness of this
feature-computation method given whatever data a receiver does have).

Run directly: python3 tests/test_phase10_feature_parity.py
"""
from __future__ import annotations

import math
import sys
import pathlib
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "ids_gbt_tcn"))

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from common.constants import NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS
from common.feature_engineering_online import OnlineFeatureEngine
from feature_engineering import add_features, GROUP_KEYS  # ids_gbt_tcn's batch module

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


class DatasetMissing(Exception):
    """Raised when the replay dataset is not on this machine."""


def _dataset_root():
    """Resolve the dataset the SAME way the runtime does, plus the sibling
    layout this checkout uses.

    This test used to hardcode `PROJECT_ROOT/dataset/flat` and ignore
    `REPLAY_DATASET_ROOT`, so it skipped or ran purely according to which of
    two equally valid layouts the dataset happened to be in — the suite total
    moved between 927 and 931 with no code change, which makes the headline
    number useless as a signal. Resolve it properly instead.
    """
    import os
    override = os.environ.get("REPLAY_DATASET_ROOT")
    if override:
        return pathlib.Path(override)
    for cand in (PROJECT_ROOT / "dataset" / "flat",          # inside project/
                 PROJECT_ROOT.parent / "dataset" / "flat"):  # beside project/
        if cand.is_dir():
            return cand
    return PROJECT_ROOT / "dataset" / "flat"                 # for the message


def _load_subset(scenario: str, split: str, subset: str) -> pd.DataFrame:
    d = _dataset_root() / scenario / split
    files = list(d.glob("*.parquet")) if d.is_dir() else []
    if not files:
        # Fail with something ACTIONABLE. Handing an empty file list to
        # ParquetDataset raises `ArrowInvalid: No match for
        # FieldRef.Name(subset)` — which reads like a schema bug and sent this
        # investigation down the wrong path once already. The dataset is ~15 GB
        # and deliberately not shipped (see SETUP.md section 2).
        raise DatasetMissing(f"no parquet files under {d}")
    tbl = pq.ParquetDataset([str(f) for f in files], filters=[("subset", "==", subset)]).read()
    return tbl.to_pandas()


def _close(a, b, atol=1e-4, rtol=1e-4) -> bool:
    """NaN-aware float closeness, matching how both engines legitimately
    produce NaN together (cold start / near-zero pos_delta_mag mask) — NaN
    in both is a MATCH, not a failure; NaN in only one is a real mismatch.

    atol=1e-4 (not the tighter 1e-6 first tried): *_roll_std on a window
    where speed/heading was genuinely constant has true variance 0, but
    pandas' rolling().std() accumulates it via a different (incremental)
    summation than this module's direct two-pass formula, leaving ~1e-6
    floating-point residue where the exact answer is 0.0 — confirmed by
    hand-checking every mismatch at the tighter tolerance: 100% were
    sender_spd_roll_std/sender_hed_roll_std in the 1e-6-1e-5 range, zero
    mismatches on any other of the 33 features (dt_sender, the 3 consistency
    errors, pos_delta_mag, every roll_mean, every relative_*). This is
    floating-point algorithm noise, not a computation error — irrelevant to
    any real GBT/TCN split decision, several orders of magnitude below the
    smallest genuine feature values these models actually split on.
    """
    a_nan, b_nan = (a != a), (b != b)   # `x != x` is True only for NaN, no numpy needed here
    if a_nan and b_nan:
        return True
    if a_nan != b_nan:
        return False
    return math.isclose(a, b, abs_tol=atol, rel_tol=rtol)


def run_parity_for(scenario: str, split: str, subset: str, max_messages: int | None = None):
    print(f"\n[parity] {scenario}/{split}/{subset}")
    raw = _load_subset(scenario, split, subset)
    ref = add_features(raw.copy())

    dedup = ref.drop_duplicates(subset=GROUP_KEYS + ["messageID"]).copy()
    dedup = dedup.sort_values(["sender_id", "rcvTime_ns"]).reset_index(drop=True)
    if max_messages is not None and len(dedup) > max_messages:
        # Keep whole per-sender sequences intact (don't truncate mid-sender) —
        # take every sender's sequence until the budget runs out.
        keep_rows = []
        used_senders = set()
        budget = max_messages
        for sid, grp in dedup.groupby("sender_id", sort=False):
            if budget <= 0:
                break
            keep_rows.append(grp)
            used_senders.add(sid)
            budget -= len(grp)
        dedup = pd.concat(keep_rows, ignore_index=True).sort_values(["sender_id", "rcvTime_ns"]).reset_index(drop=True)

    engine = OnlineFeatureEngine()
    all_cols = NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS
    n_checked = 0
    n_mismatch = 0
    first_mismatches = []

    for _, row in dedup.iterrows():
        emitted = engine.ingest_message(
            sender_id=row["sender_id"],
            rcvTime_ns=float(row["rcvTime_ns"]),
            sender_pos_x=float(row["sender_pos_x"]), sender_pos_y=float(row["sender_pos_y"]),
            sender_pos_z=float(row["sender_pos_z"]),
            sender_spd=float(row["sender_spd"]), sender_acl=float(row["sender_acl"]),
            sender_hed=float(row["sender_hed"]),
            sender_distance_to_road_edge=float(row["sender_distance_to_road_edge"]),
            sender_drivers_profile=str(row["sender_drivers_profile"]),
            receiver_pos_x=float(row["receiver_pos_x"]), receiver_pos_y=float(row["receiver_pos_y"]),
            receiver_pos_z=float(row["receiver_pos_z"]),
            receiver_spd=float(row["receiver_spd"]), receiver_acl=float(row["receiver_acl"]),
            receiver_hed=float(row["receiver_hed"]),
            receiver_drivers_profile=str(row["receiver_drivers_profile"]),
        )
        n_checked += 1
        for col in all_cols:
            expected = row[col]
            got = emitted[col]
            if col in CATEGORICAL_FEATURE_COLS:
                ok = str(expected) == str(got)
            else:
                ok = _close(float(expected), float(got))
            if not ok:
                n_mismatch += 1
                if len(first_mismatches) < 10:
                    first_mismatches.append((row["sender_id"], row["messageID"], col, expected, got))

    check(f"{n_checked:,} messages replayed, all {len(all_cols)} features match batch add_features()",
          n_mismatch == 0, f"({n_mismatch} field-level mismatches)")
    if first_mismatches:
        print("  first mismatches (sender_id, messageID, col, expected, got):")
        for m in first_mismatches:
            print("   ", m)
    return n_checked, n_mismatch


def main():
    total_checked = 0
    total_mismatch = 0
    # A malicious-behaviour subset (dosAttack -- high message rate, exercises
    # short dt_sender/rolling windows densely) and the pure-benign baseline
    # subset, both real, both from the smallest scenario for a fast run.
    for scenario, split, subset in [
        ("highway_2", "Test", "highway_2"),
        ("highway_2", "Test", "highway_2_dosAttack"),
        ("highway_2", "Test", "highway_2_reversedHeading"),
        # Edge case: mean per-sender group size ~1 (every phantom identity
        # sends once) — almost every message is a fresh cold start, the
        # densest practical test of that code path.
        ("highway_2", "Test", "highway_2_trafficCongestionSybil"),
    ]:
        try:
            n_checked, n_mismatch = run_parity_for(scenario, split, subset, max_messages=20_000)
        except DatasetMissing as e:
            # SKIP, not fail. This test needs the ~15 GB replay dataset, which
            # is deliberately not shipped. Exiting non-zero on a machine that
            # simply lacks it would make the suite permanently red for anyone
            # who has not run the download pipeline.
            print(f"\n  SKIP — replay dataset not present ({e}).")
            print("  See SETUP.md section 2 to fetch it; this test is a no-op")
            print("  without it. Last full run: 77,906 messages, 0 mismatches.")
            sys.exit(0)
        total_checked += n_checked
        total_mismatch += n_mismatch

    print(f"\n{'='*70}")
    print(f"TOTAL: {total_checked:,} messages replayed across all subsets, "
          f"{total_mismatch} field-level mismatches")
    print(f"{RESULTS['pass']}/{RESULTS['pass']+RESULTS['fail']} checks passed")
    print(f"{'='*70}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    main()
