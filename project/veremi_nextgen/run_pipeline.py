"""
run_pipeline.py — Orchestrates download -> extract -> flatten ONE SCENARIO AT
A TIME, deleting that scenario's raw zip(s) and extracted JSON tree as soon as
its Parquet output is written, before moving to the next scenario.

Why per-scenario, not "download everything, then extract everything, then
flatten everything": the raw zips (~36GB total) and their extracted JSON
(uncompressed, larger than the zips) can't all fit on disk at once on a
modest machine. Processing one scenario fully through to Parquet and then
freeing its raw+extracted data bounds peak disk usage to roughly one
scenario's worth (the biggest, highway_7 or urban_7) instead of the sum of
all four.

Usage:
    python3 run_pipeline.py --raw raw --extracted extracted --out flat
    python3 run_pipeline.py --scenarios highway_2,urban_2   # smaller ones first, to sanity check
    python3 run_pipeline.py --keep-intermediates            # skip cleanup (needs full disk space)

Requires: requests, pandas, pyarrow (see requirements.txt).
"""
from __future__ import annotations
import argparse
import shutil
from pathlib import Path

import download_veremi_nextgen as dl
import extract_veremi_nextgen as ex
import flatten_and_label as fl

ALL_SCENARIOS = ["highway_2", "highway_7", "urban_2", "urban_7"]


def human_size(path: Path) -> str:
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0
    for unit in ("B", "KB", "MB", "GB"):
        if total < 1024:
            return f"{total:.1f}{unit}"
        total /= 1024
    return f"{total:.1f}TB"


def run_one_scenario(scenario: str, raw_dir: Path, extracted_dir: Path, out_dir: Path,
                      keep_intermediates: bool, download_workers: int, extract_workers: int,
                      flatten_workers) -> None:
    print(f"\n{'=' * 60}\n{scenario}\n{'=' * 60}")

    md_path = dl.find_links_md()
    scenarios = dl.parse_links(md_path.read_text(encoding="utf-8"))
    if scenario not in scenarios:
        print(f"  [SKIP] '{scenario}' not found in links file")
        return

    scenario_raw_dir = raw_dir / f"InTAS_{scenario}"
    print(f"  downloading {len(scenarios[scenario])} files ({download_workers} concurrent) ...")
    done, skipped, failed = dl.download_many(scenarios[scenario], scenario_raw_dir, download_workers)
    print(f"  downloaded={done} skipped={skipped} failed={failed}")
    if failed:
        print(f"  [WARNING] {failed} file(s) failed -- re-run this scenario to retry them "
              f"before trusting the extracted/flattened output")
    print(f"  raw size on disk: {human_size(scenario_raw_dir)}")

    print(f"  extracting ({extract_workers} concurrent) ...")
    scenario_extracted_dir = extracted_dir / scenario
    zips = sorted(scenario_raw_dir.glob("*.zip"))
    extract_failed = ex.extract_many(zips, scenario_extracted_dir, extract_workers)
    if extract_failed:
        print(f"  [WARNING] {extract_failed} zip(s) failed to extract -- re-download and retry "
              f"before trusting the flattened output")
    print(f"  extracted size on disk: {human_size(scenario_extracted_dir)}")

    print(f"  flattening ({flatten_workers or 'auto (cpu_count)'} workers per split) ...")
    for split in ("Train", "Validation", "Test"):
        stats = fl.process_scenario_split(extracted_dir, out_dir, scenario, split, flatten_workers)
        print(f"    {scenario}/{split}: files={stats['files']:,} messages={stats['messages']:,}")
        if stats["warn"]:
            print(f"    {scenario}/{split} parse warnings: {stats['warn']}")
    print(f"  parquet size on disk: {human_size(out_dir / scenario)}")

    if not keep_intermediates:
        print(f"  cleaning up raw zip + extracted JSON for {scenario} (parquet output is kept) ...")
        shutil.rmtree(scenario_raw_dir, ignore_errors=True)
        shutil.rmtree(scenario_extracted_dir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, default=Path("raw"))
    ap.add_argument("--extracted", type=Path, default=Path("extracted"))
    ap.add_argument("--out", type=Path, default=Path("flat"))
    ap.add_argument("--scenarios", type=str, default=None,
                     help="Comma-separated subset, e.g. 'highway_2,urban_2' (default: all four, "
                          "smallest first: highway_2, urban_2, highway_7, urban_7)")
    ap.add_argument("--keep-intermediates", action="store_true",
                     help="Don't delete raw zips/extracted JSON after flattening each scenario "
                          "(needs ~full disk space for all four scenarios at once)")
    ap.add_argument("--download-workers", type=int, default=dl.DEFAULT_DOWNLOAD_WORKERS,
                     help=f"Concurrent downloads per scenario (default: {dl.DEFAULT_DOWNLOAD_WORKERS})")
    ap.add_argument("--extract-workers", type=int, default=ex.DEFAULT_EXTRACT_WORKERS,
                     help=f"Concurrent zip extractions per scenario (default: {ex.DEFAULT_EXTRACT_WORKERS})")
    ap.add_argument("--flatten-workers", type=int, default=None,
                     help="Parallel processes for the flatten stage (default: os.cpu_count())")
    args = ap.parse_args()

    order = ["highway_2", "urban_2", "highway_7", "urban_7"]  # smallest first
    wanted = args.scenarios.split(",") if args.scenarios else order
    scenarios_to_run = [s for s in order if s in wanted]

    for scenario in scenarios_to_run:
        run_one_scenario(scenario, args.raw, args.extracted, args.out, args.keep_intermediates,
                          args.download_workers, args.extract_workers, args.flatten_workers)

    print(f"\n{'=' * 60}")
    print(f"Done. Final output: {args.out}/<scenario>/<split>/part_*.parquet")
    print(f"Total parquet size: {human_size(args.out)}")
    print(f"Zip up '{args.out}' and send it back -- that's the only thing needed for training.")


if __name__ == "__main__":
    main()
