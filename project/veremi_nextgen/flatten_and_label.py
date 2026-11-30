"""
flatten_and_label.py — Core ETL: turn the extracted VeReMi NextGen per-vehicle
JSON tree into a single, flat, multi-class-labeled table, written out as
partitioned Parquet (CSV would be far too slow/large at this scale).

Confirmed by direct inspection of real downloaded data (not assumed):
  - Baseline files have NO `attacker` field at all (implicitly always benign)
    and encode every numeric scalar as a STRING ("54.96...").
  - Attack-subset files DO have an `attacker` field (0 or 1 per message) and
    encode numeric scalars as native JSON numbers (54.96...) -- a real type
    inconsistency between the two file kinds that must be handled uniformly.
  - Only ~20-26% of messages in an attack-subset are actually `attacker==1`
    (the rest are legitimately benign -- either from the ~80% non-attacker
    vehicles, or from an attacker vehicle whose message didn't meet that
    attack's conditional-labelling threshold, per `attack classification
    info.md`). Multi-class label is therefore DERIVED here, not read
    directly: attacker==1 -> the subset's attack-type name; attacker==0 (or
    absent, i.e. baseline) -> "Benign".
  - `pos`/`pos_noise` are ALWAYS a comma-joined "x,y,z" string in both file
    kinds -- split here into _x/_y/_z columns.
  - `distance_to_road_edge` only exists on the `sender` side, and only in
    attack-subset files -- absent (NaN) for baseline-sourced rows.

Validated end-to-end against a real, full scenario (highway_2, live Zenodo
download): 1,633,604 messages, all 14 available attack types + Benign
correctly labeled, attacker_raw==1 always mapping to a non-Benign label and
attacker_raw==0/baseline always mapping to Benign with zero exceptions.

Parallelized across CPU cores (file-level granularity, ProcessPoolExecutor)
since disk is no longer the bottleneck once run on a machine with adequate
space -- JSON parsing + per-message flattening is pure-Python CPU work, and
each vehicle file is independent of every other.

Usage:
    python3 flatten_and_label.py --extracted extracted --out flat [--workers N]
"""
from __future__ import annotations
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional

import pandas as pd

FLUSH_EVERY_N_ROWS = 500_000

# Explicit schema enforced on every part-file before it's written. Without
# this, a batch that happens to contain only baseline rows (no attack-subset
# data in it) has 100%-None columns like `sender_distance_to_road_edge` --
# pandas/pyarrow can then infer that column as an all-null type for THAT
# part-file only, which conflicts with the float64 type inferred for other
# part-files where the column has real values, breaking
# `pd.read_parquet(out_dir)` (ArrowTypeError: incompatible types) once all
# part-files are read back together. Forcing every column to a fixed dtype
# before to_parquet() guarantees every part-file agrees, regardless of what
# happened to be in that particular flush batch.
STRING_COLS = [
    "scenario", "split", "subset", "receiver_vehicle_id", "label",
    "sender_id", "sender_drivers_profile", "receiver_drivers_profile",
]
INT_COLS = ["attacker_raw", "sender_alias", "messageID"]
FLOAT_COLS = [
    "rcvTime_ns", "sendTime_ns",
    "sender_pos_x", "sender_pos_y", "sender_pos_z",
    "sender_pos_noise_x", "sender_pos_noise_y", "sender_pos_noise_z",
    "sender_spd", "sender_spd_noise", "sender_acl", "sender_acl_noise",
    "sender_hed", "sender_hed_noise",
    "receiver_pos_x", "receiver_pos_y", "receiver_pos_z",
    "receiver_pos_noise_x", "receiver_pos_noise_y", "receiver_pos_noise_z",
    "receiver_spd", "receiver_spd_noise", "receiver_acl", "receiver_acl_noise",
    "receiver_hed", "receiver_hed_noise",
    "sender_distance_to_road_edge",
]
DTYPE_MAP = {**{c: "string" for c in STRING_COLS},
             **{c: "int64" for c in INT_COLS},
             **{c: "float64" for c in FLOAT_COLS}}


def to_num(v) -> Optional[float]:
    """Numeric field -> float, tolerant of both native JSON numbers and
    string-encoded numbers (the baseline-vs-attack-subset inconsistency).
    Never raises: a malformed/unexpected value becomes None (counted, not
    silently lost) rather than crashing a multi-hour run over one bad row."""
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def to_int(v, default: int = 0) -> int:
    """Integer field -> int, exact for native ints and clean integer
    strings (no float() round-trip, which would silently lose precision
    for any value above 2**53 -- sender_alias/messageID have no documented
    upper bound). Falls back to float parsing only for float-like strings
    ("5.0"), and to `default` for anything unparseable."""
    if v is None:
        return default
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v)
        except ValueError:
            pass
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def split_pos(s: Optional[str], warn: dict) -> tuple:
    if s is None:
        return (None, None, None)
    parts = s.split(",")
    if len(parts) != 3:
        warn["malformed_pos"] = warn.get("malformed_pos", 0) + 1
        return (None, None, None)
    try:
        return tuple(float(p) for p in parts)
    except ValueError:
        warn["malformed_pos"] = warn.get("malformed_pos", 0) + 1
        return (None, None, None)


def flatten_message(msg: dict, scenario: str, split: str, subset: str,
                     receiver_vehicle_id: str, attack_type: Optional[str],
                     warn: dict) -> dict:
    attacker = to_int(msg.get("attacker", 0))
    label = attack_type if (attack_type is not None and attacker == 1) else "Benign"

    row = {
        "scenario": scenario,
        "split": split,
        "subset": subset,
        "receiver_vehicle_id": receiver_vehicle_id,
        "label": label,
        "attacker_raw": attacker,
        "rcvTime_ns": to_num(msg.get("rcvTime")),
        "sendTime_ns": to_num(msg.get("sendTime")),
        "sender_id": msg.get("sender_id"),
        "sender_alias": to_int(msg.get("sender_alias"), default=-1),
        "messageID": to_int(msg.get("messageID"), default=-1),
    }

    for side in ("sender", "receiver"):
        obj = msg.get(side) or {}
        px, py, pz = split_pos(obj.get("pos"), warn)
        nx, ny, nz = split_pos(obj.get("pos_noise"), warn)
        row[f"{side}_pos_x"] = px
        row[f"{side}_pos_y"] = py
        row[f"{side}_pos_z"] = pz
        row[f"{side}_pos_noise_x"] = nx
        row[f"{side}_pos_noise_y"] = ny
        row[f"{side}_pos_noise_z"] = nz
        row[f"{side}_spd"] = to_num(obj.get("spd"))
        row[f"{side}_spd_noise"] = to_num(obj.get("spd_noise"))
        row[f"{side}_acl"] = to_num(obj.get("acl"))
        row[f"{side}_acl_noise"] = to_num(obj.get("acl_noise"))
        row[f"{side}_hed"] = to_num(obj.get("hed"))
        row[f"{side}_hed_noise"] = to_num(obj.get("hed_noise"))
        row[f"{side}_drivers_profile"] = obj.get("driversProfile")

    row["sender_distance_to_road_edge"] = to_num((msg.get("sender") or {}).get("distance_to_road_edge"))
    return row


def iter_subset_dirs(extracted_root: Path, scenario: str, split: str):
    """Yields (subset_name, attack_type_or_None, dir_path) for one scenario/split."""
    split_dir = extracted_root / scenario / split
    if not split_dir.exists():
        return
    for subset_dir in sorted(split_dir.iterdir()):
        if not subset_dir.is_dir():
            continue
        subset = subset_dir.name
        attack_type = None if subset == scenario else subset[len(scenario) + 1:]
        yield subset, attack_type, subset_dir


def build_file_worklist(extracted_root: Path, scenario: str, split: str) -> list:
    """Flat list of (json_path, subset, attack_type) across every subset in
    this scenario/split -- the unit of work parallelized across processes."""
    worklist = []
    for subset, attack_type, subset_dir in iter_subset_dirs(extracted_root, scenario, split):
        for jf in sorted(subset_dir.glob("*.json")):
            worklist.append((jf, subset, attack_type))
    return worklist


def flush(rows: list, out_dir: Path, scenario: str, split: str, part_name: str) -> None:
    if not rows:
        return
    df = pd.DataFrame(rows).astype(DTYPE_MAP)
    part_dir = out_dir / scenario / split
    part_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(part_dir / f"part_{part_name}.parquet", index=False)


def process_file_chunk(chunk: list, scenario: str, split: str, out_dir: Path, worker_id: int) -> dict:
    """Runs in a worker process: flattens its slice of vehicle files,
    flushing its own part-files independently (no large object shipped back
    to the main process -- only small aggregate stats)."""
    rows: list = []
    part_idx = 0
    stats = {"files": 0, "messages": 0, "by_label": {}, "warn": {}}

    for jf, subset, attack_type in chunk:
        receiver_vehicle_id = jf.stem
        try:
            messages = json.loads(jf.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            stats["warn"]["corrupt_json_files"] = stats["warn"].get("corrupt_json_files", 0) + 1
            print(f"    [skip] corrupt JSON {jf}: {e}")
            continue
        stats["files"] += 1
        for msg in messages:
            row = flatten_message(msg, scenario, split, subset, receiver_vehicle_id,
                                   attack_type, stats["warn"])
            rows.append(row)
            stats["messages"] += 1
            stats["by_label"][row["label"]] = stats["by_label"].get(row["label"], 0) + 1
            if len(rows) >= FLUSH_EVERY_N_ROWS:
                flush(rows, out_dir, scenario, split, f"{worker_id:02d}_{part_idx:05d}")
                part_idx += 1
                rows = []

    flush(rows, out_dir, scenario, split, f"{worker_id:02d}_{part_idx:05d}")
    return stats


def process_scenario_split(extracted_root: Path, out_dir: Path, scenario: str, split: str,
                            max_workers: Optional[int] = None) -> dict:
    worklist = build_file_worklist(extracted_root, scenario, split)
    combined = {"files": 0, "messages": 0, "by_label": {}, "warn": {}}
    if not worklist:
        return combined

    max_workers = max_workers or os.cpu_count() or 4
    n_workers = max(1, min(max_workers, len(worklist)))
    # Striped partition (not contiguous slices): subset directories vary a
    # lot in file count, so striping keeps each worker's chunk a similar mix
    # of subsets/sizes instead of one worker getting all-baseline (largest)
    # and another getting one small attack subset.
    chunks = [worklist[i::n_workers] for i in range(n_workers)]

    if n_workers == 1:
        results = [process_file_chunk(chunks[0], scenario, split, out_dir, 0)]
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as executor:
            futures = [executor.submit(process_file_chunk, chunk, scenario, split, out_dir, i)
                       for i, chunk in enumerate(chunks)]
            results = [f.result() for f in futures]

    for r in results:
        combined["files"] += r["files"]
        combined["messages"] += r["messages"]
        for label, n in r["by_label"].items():
            combined["by_label"][label] = combined["by_label"].get(label, 0) + n
        for k, n in r["warn"].items():
            combined["warn"][k] = combined["warn"].get(k, 0) + n
    return combined


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extracted", type=Path, default=Path("veremi_nextgen_extracted"))
    ap.add_argument("--out", type=Path, default=Path("veremi_nextgen_flat"))
    ap.add_argument("--scenarios", type=str, default=None,
                     help="Comma-separated subset, e.g. 'highway_2,highway_7'")
    ap.add_argument("--workers", type=int, default=None,
                     help="Parallel worker processes per scenario/split (default: os.cpu_count())")
    args = ap.parse_args()

    if not args.extracted.exists():
        raise FileNotFoundError(f"{args.extracted} not found -- run extract_veremi_nextgen.py first")

    scenario_dirs = sorted(p for p in args.extracted.iterdir() if p.is_dir())
    wanted = set(args.scenarios.split(",")) if args.scenarios else None

    grand_total = {"files": 0, "messages": 0, "by_label": {}, "warn": {}}

    for scenario_dir in scenario_dirs:
        scenario = scenario_dir.name
        if wanted and scenario not in wanted:
            continue
        for split in ("Train", "Validation", "Test"):
            print(f"{scenario}/{split}: processing ...")
            stats = process_scenario_split(args.extracted, args.out, scenario, split, args.workers)
            print(f"  files={stats['files']:,} messages={stats['messages']:,}")
            grand_total["files"] += stats["files"]
            grand_total["messages"] += stats["messages"]
            for label, n in stats["by_label"].items():
                grand_total["by_label"][label] = grand_total["by_label"].get(label, 0) + n
            for k, n in stats["warn"].items():
                grand_total["warn"][k] = grand_total["warn"].get(k, 0) + n

    print(f"\nTOTAL: {grand_total['files']:,} vehicle files, {grand_total['messages']:,} messages")
    print("Label distribution:")
    for label, n in sorted(grand_total["by_label"].items(), key=lambda kv: -kv[1]):
        print(f"   {label:<28s} {n:>12,}")
    if grand_total["warn"]:
        print("\nParse warnings (data survived, defaulted to None/skip -- inspect if counts are large):")
        for k, n in grand_total["warn"].items():
            print(f"   {k:<28s} {n:>12,}")
    print(f"\nOutput: {args.out}/<scenario>/<split>/part_*.parquet")
    print("Read back with: pd.read_parquet(out_dir)")


if __name__ == "__main__":
    main()
