"""
download_veremi_nextgen.py — Download every VeReMi NextGen asset (all four
scenarios: highway_2, highway_7, urban_2, urban_7 — the "whole 36GB" dataset)
from Zenodo, resumable and retry-safe.

Parses `dataset_download_links.md` (bundled in this same folder, so this
script is self-contained and can be copied to another machine on its own)
for the real Zenodo URLs rather than hand-transcribing them — that file
already has every scenario's links in the exact markdown badge-link format
the dataset's GitHub page publishes.

Usage:
    python3 download_veremi_nextgen.py [--out DIR] [--scenarios highway_2,highway_7,...] [--dry-run]

Resumable: uses HTTP Range requests via `curl -C -` under the hood (through
requests' stream + a local .part file), so a killed/interrupted run can just
be re-invoked and it'll continue rather than re-download from scratch.

NOTE ON SCALE: this is meant to be run by a human, not in an automated
sandbox — the full set is ~36GB across four scenarios. Consider running
per-scenario (--scenarios highway_2) first to validate before committing to
all four. See RUN_ON_REMOTE_MACHINE.md in this folder for the full
download -> extract -> flatten walkthrough.
"""
from __future__ import annotations
import argparse
import re
import sys
import time
from pathlib import Path

try:
    import requests
except ImportError:
    print("This script needs `requests` (pip install requests).", file=sys.stderr)
    raise

LINKS_MD_CANDIDATES = [
    Path(__file__).resolve().parent / "dataset_download_links.md",
    Path(__file__).resolve().parent.parent.parent / "dataset download links.md",
    Path(__file__).resolve().parent.parent / "dataset download links.md",
]

# Matches: | `filename.ext` | [![Download](...)](https://zenodo.org/.../files/NAME?download=1) |
LINK_RE = re.compile(r"\]\((https://zenodo\.org/records/\d+/files/[^)\s]+)\)")

RETRY_COUNT = 5
RETRY_BACKOFF_S = 5
CHUNK_SIZE = 1024 * 1024  # 1 MB


def find_links_md() -> Path:
    for p in LINKS_MD_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"'dataset download links.md' not found in any candidate path: "
        f"{[str(p) for p in LINKS_MD_CANDIDATES]}"
    )


def parse_links(md_text: str) -> dict[str, list[tuple[str, str]]]:
    """
    Returns {scenario_name: [(filename, url), ...]}, grouped by the markdown
    '## InTAS_<scenario>' section headers.
    """
    scenarios: dict[str, list[tuple[str, str]]] = {}
    current_scenario = None
    for line in md_text.splitlines():
        header = re.match(r"^##\s+InTAS_(\w+)", line)
        if header:
            current_scenario = header.group(1)
            scenarios[current_scenario] = []
            continue
        if current_scenario is None:
            continue
        m = LINK_RE.search(line)
        if not m:
            continue
        url = m.group(1)
        # filename = URL's basename, minus the ?download=1 query string
        filename = url.rsplit("/", 1)[-1].split("?", 1)[0]
        scenarios[current_scenario].append((filename, url))
    return scenarios


def download_one(url: str, dest: Path) -> None:
    """Resumable download: appends to a .part file using an HTTP Range
    request if one already exists, then renames to the final filename."""
    part = dest.with_suffix(dest.suffix + ".part")
    existing_bytes = part.stat().st_size if part.exists() else 0

    for attempt in range(1, RETRY_COUNT + 1):
        headers = {"Range": f"bytes={existing_bytes}-"} if existing_bytes else {}
        try:
            with requests.get(url, headers=headers, stream=True, timeout=60) as r:
                if r.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {r.status_code} for {url}")
                mode = "ab" if existing_bytes and r.status_code == 206 else "wb"
                if mode == "wb":
                    existing_bytes = 0  # server didn't honour Range -- restart clean
                with open(part, mode) as f:
                    for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            f.write(chunk)
                            existing_bytes += len(chunk)
            part.rename(dest)
            return
        except Exception as e:
            print(f"    attempt {attempt}/{RETRY_COUNT} failed for {dest.name}: {e}")
            if attempt < RETRY_COUNT:
                time.sleep(RETRY_BACKOFF_S * attempt)
    raise RuntimeError(f"Giving up on {url} after {RETRY_COUNT} attempts")


DEFAULT_DOWNLOAD_WORKERS = 4


def _download_task(filename: str, url: str, dest: Path) -> tuple[str, bool, str]:
    """One file's worth of work for the thread pool. Returns
    (filename, success, message)."""
    if dest.exists():
        return (filename, True, "already downloaded")
    try:
        download_one(url, dest)
        return (filename, True, "downloaded")
    except Exception as e:
        return (filename, False, str(e))


def download_many(files: list[tuple[str, str]], scenario_dir: Path,
                   workers: int = DEFAULT_DOWNLOAD_WORKERS) -> tuple[int, int, int]:
    """Downloads a scenario's files concurrently (network I/O, so threads --
    not process-bound work). Each file is independently resumable/retried,
    so partial failures don't block the rest. Returns (done, skipped, failed)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    scenario_dir.mkdir(parents=True, exist_ok=True)
    done, skipped, failed = 0, 0, 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(_download_task, filename, url, scenario_dir / filename): filename
                   for filename, url in files}
        for future in as_completed(futures):
            filename, ok, msg = future.result()
            if ok and msg == "already downloaded":
                print(f"  [skip] {filename} already downloaded")
                skipped += 1
            elif ok:
                print(f"  [got]  {filename}")
                done += 1
            else:
                print(f"  [FAIL] {filename}: {msg}")
                failed += 1
    return done, skipped, failed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("veremi_nextgen_raw"),
                     help="Output directory for downloaded zips/JSONs")
    ap.add_argument("--scenarios", type=str, default=None,
                     help="Comma-separated subset, e.g. 'highway_2,highway_7' "
                          "(default: all four)")
    ap.add_argument("--workers", type=int, default=DEFAULT_DOWNLOAD_WORKERS,
                     help=f"Concurrent downloads (default: {DEFAULT_DOWNLOAD_WORKERS})")
    ap.add_argument("--dry-run", action="store_true",
                     help="Just list what would be downloaded, don't fetch anything")
    args = ap.parse_args()

    md_path = find_links_md()
    scenarios = parse_links(md_path.read_text(encoding="utf-8"))

    if not scenarios:
        print(f"No scenarios parsed from {md_path} -- check its format hasn't changed.")
        sys.exit(1)

    wanted = set(args.scenarios.split(",")) if args.scenarios else set(scenarios.keys())
    missing = wanted - set(scenarios.keys())
    if missing:
        print(f"WARNING: requested scenario(s) not found in the links file: {missing}")

    total_files = sum(len(v) for k, v in scenarios.items() if k in wanted)
    print(f"Parsed {len(scenarios)} scenarios, {total_files} files to fetch "
          f"for the selected scenario(s): {sorted(wanted & set(scenarios.keys()))}")

    args.out.mkdir(parents=True, exist_ok=True)
    total_done, total_skipped, total_failed = 0, 0, 0

    for scenario, files in scenarios.items():
        if scenario not in wanted:
            continue
        scenario_dir = args.out / f"InTAS_{scenario}"
        if args.dry_run:
            scenario_dir.mkdir(parents=True, exist_ok=True)
            for filename, url in files:
                print(f"  [dry-run] {scenario}/{filename}  <-  {url}")
            continue
        done, skipped, failed = download_many(files, scenario_dir, args.workers)
        total_done += done
        total_skipped += skipped
        total_failed += failed

    if not args.dry_run:
        print(f"\nDone: {total_done} downloaded, {total_skipped} already present, {total_failed} failed.")
        if total_failed:
            print("Re-run this same command to retry only the failed/incomplete files "
                  "-- completed ones are skipped, partial ones resume from where they left off.")


if __name__ == "__main__":
    main()
