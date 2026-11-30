# Running the VeReMi NextGen acquisition pipeline on another machine

This folder is self-contained — copy the whole `veremi_nextgen/` folder to the
machine that has enough free disk space and run everything from inside it.
Nothing outside this folder is needed (the download-links file is bundled
here as `dataset_download_links.md`).

## What you're producing

The full dataset is ~36GB of downloaded zips across 4 scenarios
(`highway_2`, `highway_7`, `urban_2`, `urban_7`). You don't need to send that
back — you only need to send back the final **Parquet** output, which is a
flattened, labeled table and is much smaller than the raw JSON. Send back
only the `flat/` folder this pipeline produces.

## 1. Setup

```
python3 -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/Mac
pip install -r requirements.txt
```

Needs Python 3.10+. No GPU, no special hardware — this stage is pure I/O and
JSON parsing, not model training.

## 2. Disk space

Measured on a real full run of the smallest scenario (`highway_2`, all 15
available attack subsets + baseline):

| Stage | highway_2 (measured) | All 4 scenarios (extrapolated) |
|---|---|---|
| Raw zips (downloaded) | 343MB | ~36GB |
| Extracted JSON (uncompressed) | 1.5GB (**4.4x** the zip size) | ~150GB+ if done all at once |
| Flattened Parquet (final output) | 92MB (**0.27x** the zip size) | Well under the raw 36GB total |

**`run_pipeline.py` processes one scenario at a time and deletes that
scenario's raw zip + extracted JSON as soon as its Parquet output is
written**, so peak disk usage is roughly "one scenario's raw + extracted +
parquet simultaneously" — not the sum of all four. `highway_7` and `urban_7`
are the large ones (~50x bigger than `highway_2`/`urban_2`); at the measured
4.4x extraction ratio, budget at least **60-80GB free** to be safe for
whichever of those runs at peak (raw + extracted + parquet, before cleanup
fires), more if you'd rather not risk it.

If you'd rather see everything and not auto-delete, pass
`--keep-intermediates` — but then you do need room for all four scenarios at
once. Extrapolating the measured 4.4x ratio to the full 36GB gives ~158GB
extracted; raw (36GB) + extracted (~158GB) + parquet (~10GB) simultaneously
comes to **~204GB** — over budget even with 200GB free. So even on a
200GB+ machine, `--keep-intermediates` for a *full* four-scenario run isn't
recommended; the default per-scenario cleanup keeps peak usage to one
scenario's worth regardless of total disk available. (`--keep-intermediates`
is fine for a single smaller scenario if you want to poke at the raw JSON.)

## 3. Run

Recommended: smallest scenarios first, to catch problems early without
burning hours on the big ones.

```
python3 run_pipeline.py --scenarios highway_2
python3 run_pipeline.py --scenarios urban_2
python3 run_pipeline.py --scenarios highway_7
python3 run_pipeline.py --scenarios urban_7
```

Or all four in one go (runs smallest-first automatically):

```
python3 run_pipeline.py
```

This downloads → extracts → flattens → cleans up intermediates, per
scenario, writing progress and per-scenario message/label counts to stdout as
it goes.

**Parallelized end to end** (download, extract, and flatten all use multiple
workers by default — this is the main lever for wall-clock time, since disk
is no longer the constraint on a 200GB+ machine):
- Downloads run concurrently (`--download-workers`, default 4) — independent
  HTTP downloads, network-bound, safe to raise if the connection can take it.
- Extraction runs concurrently (`--extract-workers`, default 4) — each zip
  unpacks to its own subdirectory independently; Python's zlib decompression
  releases the GIL, so threads give real speedup here too.
- Flattening runs one process per CPU core by default (`--flatten-workers`,
  default `os.cpu_count()`) — JSON parsing is pure-Python CPU work, and each
  vehicle file is independent, so this scales close to linearly with cores.
  Lower any of these if the machine needs to stay responsive for other work
  while this runs (e.g. `--flatten-workers 2`).

```
python3 run_pipeline.py --download-workers 8 --extract-workers 8 --flatten-workers 8
```

Measured on this 4-core dev machine across repeated runs: the full
download → extract → flatten → cleanup cycle for `highway_2` (343MB raw)
took **~4-5.5 minutes** parallelized (network variance accounts for most of
that spread), versus ~10-15 minutes single-threaded. A machine with more
cores than 4 should do better still on the flatten stage in particular.

**Resumable.** If a download fails partway (network drop, etc.), just
re-run the same command — completed files are skipped, partial ones resume
from where they left off (HTTP Range requests). If the whole run is
interrupted, re-running just picks up wherever it stopped.

## 4. What you get

```
flat/
  highway_2/{Train,Validation,Test}/part_*.parquet
  highway_7/{Train,Validation,Test}/part_*.parquet
  urban_2/{Train,Validation,Test}/part_*.parquet
  urban_7/{Train,Validation,Test}/part_*.parquet
```

Zip up the `flat/` folder and send it back (cloud transfer / USB drive —
whatever's easiest given the size). That's the only thing needed to resume
training on the original machine; read it back with:

```python
import pandas as pd
df = pd.read_parquet("flat/highway_2")   # or point at the whole flat/ tree
```

## 5. If something breaks

- `run_pipeline.py --scenarios X` re-run picks up from where it stopped —
  safe to just retry.
- A single corrupt/incomplete zip prints `[FAIL] ... re-download and retry`
  during extraction — delete that one zip from `raw/InTAS_<scenario>/` and
  re-run the same scenario; the downloader will only re-fetch what's missing.
- If a message record has an unexpected/malformed field (shouldn't happen,
  but this is 36GB of externally-generated data we haven't fully explored),
  the flatten stage won't crash — it defaults that one field to `None` and
  prints a `parse warnings` count at the end of each scenario/split. A
  handful is nothing to worry about; if the count is large relative to the
  message total, something's off with that subset and it's worth a closer
  look before trusting the output.
- Each script also runs standalone if you want more manual control:
  `download_veremi_nextgen.py` → `extract_veremi_nextgen.py` →
  `flatten_and_label.py` (see each file's own docstring for args).
