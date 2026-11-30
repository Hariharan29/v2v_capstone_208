"""
extract_veremi_nextgen.py — Extract every downloaded VeReMi NextGen zip into
a clean per-vehicle-JSON directory tree.

Confirmed by direct inspection of real downloaded data (not assumed): each
top-level zip (e.g. InTAS_highway_2_timeDelayAttack.zip) contains a NESTED
zip per split --

    InTAS_highway_2_timeDelayAttack/
        Train/InTAS_highway_2_timeDelayAttack.zip
        Validation/InTAS_highway_2_timeDelayAttack.zip
        Test/InTAS_highway_2_timeDelayAttack.zip

-- and each of THOSE nested zips contains the actual per-vehicle JSON files
(e.g. veh_1306.json). This script un-nests both levels into:

    <out>/<scenario>/<split>/<subset_name>/veh_XXXX.json

where <subset_name> is either the scenario name itself (baseline) or
"<scenario>_<attackType>" (e.g. "highway_2_timeDelayAttack").

Usage:
    python3 extract_veremi_nextgen.py --raw veremi_nextgen_raw --out veremi_nextgen_extracted
"""
from __future__ import annotations
import argparse
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DEFAULT_EXTRACT_WORKERS = 4


def extract_one_subset_zip(zip_path: Path, dest_root: Path) -> None:
    """Extract one top-level subset zip (e.g. InTAS_highway_2_dosAttack.zip),
    un-nesting its inner per-split zips into dest_root/<split>/<subset>/."""
    subset_stem = zip_path.stem  # e.g. "InTAS_highway_2_dosAttack"

    with zipfile.ZipFile(zip_path) as outer:
        for inner_name in outer.namelist():
            if not inner_name.endswith(".zip"):
                continue
            # inner_name looks like "InTAS_highway_2_dosAttack/Train/InTAS_highway_2_dosAttack.zip"
            parts = inner_name.split("/")
            split_name = next((p for p in parts if p in ("Train", "Validation", "Test")), None)
            if split_name is None:
                print(f"    [skip] unexpected inner path (no Train/Validation/Test): {inner_name}")
                continue

            target_dir = dest_root / split_name / subset_stem.replace("InTAS_", "")
            target_dir.mkdir(parents=True, exist_ok=True)

            with outer.open(inner_name) as inner_zip_bytes:
                import io
                with zipfile.ZipFile(io.BytesIO(inner_zip_bytes.read())) as inner_zip:
                    for member in inner_zip.namelist():
                        if not member.endswith(".json"):
                            continue
                        filename = Path(member).name
                        with inner_zip.open(member) as src, open(target_dir / filename, "wb") as dst:
                            shutil.copyfileobj(src, dst)


def _extract_task(zip_path: Path, dest_root: Path) -> tuple[str, bool, str]:
    try:
        extract_one_subset_zip(zip_path, dest_root)
        return (zip_path.name, True, "")
    except zipfile.BadZipFile as e:
        return (zip_path.name, False, str(e))


def extract_many(zips: list, dest_root: Path, workers: int = DEFAULT_EXTRACT_WORKERS) -> int:
    """Extracts a scenario's zips concurrently. Each zip is fully independent
    (own inner-zip -> JSON files, own target subdirectories), so this is
    embarrassingly parallel -- zlib decompression releases the GIL, so
    threads give real speedup without the process-spawn overhead a
    ProcessPoolExecutor would add here. Returns the count of failures."""
    failed = 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(_extract_task, zip_path, dest_root): zip_path for zip_path in zips}
        for future in as_completed(futures):
            name, ok, err = future.result()
            if ok:
                print(f"  extracted {name}")
            else:
                print(f"  [FAIL] {name}: corrupt/incomplete zip, re-download this one: {err}")
                failed += 1
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, default=Path("veremi_nextgen_raw"),
                     help="Directory produced by download_veremi_nextgen.py")
    ap.add_argument("--out", type=Path, default=Path("veremi_nextgen_extracted"),
                     help="Output directory for the flattened per-vehicle JSON tree")
    ap.add_argument("--scenarios", type=str, default=None,
                     help="Comma-separated subset, e.g. 'highway_2,highway_7'")
    ap.add_argument("--workers", type=int, default=DEFAULT_EXTRACT_WORKERS,
                     help=f"Concurrent zip extractions (default: {DEFAULT_EXTRACT_WORKERS})")
    args = ap.parse_args()

    if not args.raw.exists():
        raise FileNotFoundError(f"{args.raw} not found -- run download_veremi_nextgen.py first")

    scenario_dirs = sorted(args.raw.glob("InTAS_*"))
    wanted = set(args.scenarios.split(",")) if args.scenarios else None

    for scenario_dir in scenario_dirs:
        scenario = scenario_dir.name.replace("InTAS_", "")
        if wanted and scenario not in wanted:
            continue

        dest_root = args.out / scenario
        zips = sorted(scenario_dir.glob("*.zip"))
        print(f"{scenario}: {len(zips)} subset zips to extract ({args.workers} concurrent)")
        extract_many(zips, dest_root, args.workers)

    print("\nDone. Extracted tree: <out>/<scenario>/<split>/<subset>/veh_XXXX.json")


if __name__ == "__main__":
    main()
