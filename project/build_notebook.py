"""H.90: REGENERATE THIS AFTER ANY CHANGE TO ids_gbt_tcn/.
The output is a BUILD ARTIFACT and had gone stale — the committed copy was
missing H.53's DT_SENDER_CLIP_MIN/MAX, i.e. it had not been rebuilt since
that change. Regeneration is idempotent (identical md5 on a second run) and
does NOT retrain anything: the shipped model came from gbt-tcn_v1.ipynb, the
live notebook. But anyone who RETRAINS from the regenerated output now gets a
model trained WITH clipping — a different model from the shipped one.

Assembles project/ids_training_gbt_tcn.ipynb.

Inlines the validated feature-engineering / windowing / TCN-architecture
modules verbatim from project/ids_gbt_tcn/ (so the notebook runs the same
code that was tested against real data), and pairs them with orchestration
written specifically for the full ~15GB Kaggle run:

  - single-pass, memory-bounded chunked data prep (the old notebook loaded
    the whole dataset into one DataFrame FOUR times -- measured 11x
    parquet->RAM expansion means 15GB parquet needs ~164GB RAM, vs Kaggle's
    ~30GB, so it could not have completed)
  - distinct train_stage1()/train_stage2() names (a notebook re-run of the
    Stage 1 cell would otherwise have silently called Stage 2's train())
  - batched Stage 2 inference at evaluation (was one giant GPU tensor)
  - scenario-derived artifact naming (make_plots had SCENARIO hardcoded to
    "highway_2" and would FileNotFoundError on any other dataset)
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PKG = ROOT / "ids_gbt_tcn"
OUT = ROOT / "ids_training_gbt_tcn.ipynb"


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": text.splitlines(keepends=True)}


def inline_module(path: Path, drop_imports: tuple = ()) -> str:
    """Strips the module docstring (kept as a markdown cell instead) and any
    `from <sibling> import ...` lines -- a notebook is one flat namespace with
    no local package to import from."""
    lines = path.read_text(encoding="utf-8").split("\n")
    out, in_doc, delims = [], False, 0
    for i, line in enumerate(lines):
        s = line.strip()
        if i == 0 and s.startswith('"""'):
            in_doc, delims = True, s.count('"""')
            if delims >= 2:
                in_doc = False
            continue
        if in_doc:
            delims += s.count('"""')
            if delims >= 2:
                in_doc = False
            continue
        if any(s.startswith(f"from {m} import") for m in drop_imports):
            continue
        # __file__ does not exist in a notebook cell; ARTIFACTS_DIR is defined
        # globally in the config cell instead.
        if s.startswith("ARTIFACTS_DIR = Path(__file__)"):
            continue
        out.append(line)
    return "\n".join(out).strip("\n") + "\n"


cells = []

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ intro â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""# V2V IDS â€” Stage 1 GBT + Stage 2 TCN (VeReMi NextGen)

Two-stage misbehaviour-detection cascade, trained end-to-end on Kaggle.

- **Stage 1 â€” LightGBM binary gate** (Benign vs. malicious) on row-level
  physics-consistency + rolling-window features.
- **Stage 2 â€” TCN attack-subtype classifier** (dilated causal residual blocks),
  trained only on malicious per-sender windows.

### To run this on a new dataset, edit **one line**: `KAGGLE_DATASET_SLUG` in the config cell below.

Everything else â€” scenario discovery, artifact naming, class list, memory
budgets â€” is derived from whatever data is actually found. The notebook works
unchanged whether the uploaded dataset is one scenario or all four.

---

**No groundTruth-derived features are used as model input.** A real receiving
vehicle never has access to another vehicle's true (pre-falsification) state,
so using it would be leakage and produce an undeployable model. Every feature
here comes only from what a receiver actually observes: the sender's own
reported message history, and the receiver's own true state.

**Memory-bounded by construction.** The flattened dataset expands ~11x from
parquet into pandas (measured), so the full ~15GB dataset would need ~164GB
RAM to load in one go â€” far past Kaggle's ~30GB. Data prep therefore streams
**one `(scenario, split, subset)` chunk at a time**, keeps only bounded
samples, and frees each chunk before the next. `(subset, sender_id)` is the
grouping key for every history/window feature, and subsets are independent
simulation replays, so per-subset chunking gives **identical** results to
processing everything at once â€” it is not an approximation.

**Known structural limitation:** `trafficCongestionSybil` cannot be classified
by Stage 2. Every phantom Sybil identity broadcasts exactly one message (mean
group size 1.002, confirmed empirically), so no temporal window exists for it.
It is inherently relational and needs a graph-based model. Stage 1 still flags
these messages as malicious; Stage 2 simply never names the subtype."""
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ setup â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md("## 1. Setup"))
cells.append(code(
'''import sys, subprocess
for pkg in ["lightgbm", "joblib"]:
    try:
        __import__(pkg)
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg])

import gc
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as pads
import pyarrow.compute as pc
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader
import lightgbm as lgb
import joblib
import matplotlib.pyplot as plt
from sklearn.metrics import (
    accuracy_score, precision_recall_fscore_support, roc_auc_score,
    confusion_matrix, classification_report, precision_recall_curve,
)

%matplotlib inline

SEED = 42
np.random.seed(SEED)
torch.manual_seed(SEED)

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("torch", torch.__version__, "| device:", DEVICE)
if DEVICE.type == "cuda":
    print("gpu:", torch.cuda.get_device_name(0))'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ config â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md("## 2. Configuration â€” **the only cell you need to edit**"))
cells.append(code(
'''# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  EDIT THIS ONE LINE: your uploaded Kaggle dataset.
#  All of these forms work -- bare name, "user/name", or a pasted path:
#      "vnxtgen-flat"
#      "hariharankl/vnxtgen-flat"
#      "/kaggle/input/vnxtgen-flat"
#      "/kaggle/input/datasets/hariharankl/vnxtgen-flat"
#  Nothing else in this notebook needs changing.
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
KAGGLE_DATASET_SLUG = "vnxtgen-flat"
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

SPLITS = ("Train", "Validation", "Test")


def discover_split_dirs(root: Path):
    """Finds every <scenario>/<split>/ directory holding parquet, at ANY
    nesting depth -- so it works whether the upload is the bare `flat/`
    tree, a single scenario, or wrapped in an extra folder by the zip."""
    found = []
    for split in SPLITS:
        for d in sorted(Path(root).rglob(split)):
            if d.is_dir() and any(d.glob("*.parquet")):
                found.append((d.parent.name, split, d))
    return sorted(set(found))


# Tolerate a bare name, "user/name", or a full pasted path -- a Kaggle
# dataset actually mounts at /kaggle/input/<name>, but the site's URL is
# /datasets/<user>/<name>, and pasting that is an easy mistake to make.
_raw = KAGGLE_DATASET_SLUG.strip().strip("/")
_name = _raw.split("/")[-1]
_candidates = [
    Path("/" + _raw) if KAGGLE_DATASET_SLUG.strip().startswith("/") else None,
    Path("/kaggle/input") / _name,
    Path("/kaggle/input") / _raw,
    Path("/kaggle/input"),          # last resort: scan every attached dataset
    Path("dataset/flat"),           # local dev, full 4-scenario tree
    Path("dataset/highway_2"),      # local dev, single scenario
]

# Find the root holding the parquet, then work out the layout. Kaggle does
# not always preserve directory structure on upload, so DO NOT depend on it:
# every row carries `scenario`/`split`/`subset` as real columns, which are
# authoritative. Directories, when present, are only used to scope reads
# (cheaper I/O); when absent we partition purely by those columns.
DATA_ROOT, SPLIT_DIRS, LAYOUT = None, [], None
for p in _candidates:
    if p is None or not p.exists():
        continue
    if not any(p.rglob("*.parquet")):
        continue
    DATA_ROOT = p
    SPLIT_DIRS = discover_split_dirs(p)
    LAYOUT = "dirs" if SPLIT_DIRS else "flat"
    break

if DATA_ROOT is None:
    tried = "\\n".join(f"    {p}" for p in _candidates if p is not None)
    avail = ""
    if Path("/kaggle/input").exists():
        avail = "\\n  attached datasets under /kaggle/input:\\n" + "\\n".join(
            f"    {d.name}" for d in sorted(Path("/kaggle/input").iterdir()))
    raise FileNotFoundError(
        f"No *.parquet found anywhere.\\n  tried:\\n{tried}{avail}\\n"
        f"  Set KAGGLE_DATASET_SLUG to the dataset's folder name under /kaggle/input/."
    )

_n_files = sum(1 for _ in Path(DATA_ROOT).rglob("*.parquet"))
print(f"layout: {LAYOUT}  ({_n_files} parquet files)")
if LAYOUT == "flat":
    print("  no <scenario>/<split>/ directories found -- partitioning by the\\n"
          "  scenario/split/subset COLUMNS instead (equivalent, just more I/O).")

if LAYOUT == "dirs":
    SCENARIOS = sorted({s for s, _, _ in SPLIT_DIRS})
else:
    # Read the scenario column only, streamed, to learn which scenarios exist.
    _d = pads.dataset(DATA_ROOT, format="parquet")
    _seen = set()
    for _b in _d.scanner(columns=["scenario"], batch_size=262_144).to_batches():
        _seen.update(pc.unique(_b["scenario"]).to_pylist())
    SCENARIOS = sorted(_seen)
    del _d
SCENARIO_NAME = "_".join(SCENARIOS) if len(SCENARIOS) > 1 else SCENARIOS[0]

ARTIFACTS_DIR = Path("artifacts")
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

# â”€â”€ Memory budgets â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Sized so peak RSS stays well under Kaggle's ~30GB while keeping far more
# data than either model needs. On a single small scenario these caps never
# bind, so behaviour there is identical to processing everything at once.
STAGE1_ROWS_PER_CHUNK = 80_000    # uniform row sample per chunk for the GBT
MAL_WINDOWS_PER_CHUNK = 20_000    # malicious windows kept per chunk (Stage 2)
BENIGN_WINDOWS_PER_CHUNK = 6_000  # Benign windows kept per chunk (Stage 2 is now 15-way)
MAX_WINDOWS_PER_CHUNK = 400_000   # safety valve on a pathologically big chunk

# Stage 1 operating point. Measured on real highway_2: selecting the
# threshold by TARGET RECALL beats the usual max-F1 rule by a wide margin
# on the Test split -- F1 0.784 vs 0.686, precision 0.781 vs 0.573 -- and
# was the most stable rule across model configs (see BUILD_PLAN.md Part D).
# Max-F1 parks the gate in a low-precision regime that does not survive the
# geographic Train->Test shift; a recall target holds a sane operating
# point instead.
#
# Tried 0.80 -> 0.85 on 2026-08-02 and REVERTED after measurement. It bought
# +7.4 pts Test recall for -16 pts precision (0.969 -> 0.809), a net LOSS:
# combined macro F1 fell 0.7853 -> 0.7626, and it wrecked two previously
# strong classes -- `suddenStop` F1 0.928 -> 0.552 and
# `constantPositionOffset` 0.823 -> 0.650. Critically it did NOT fix the
# classes it was meant to (`timeDelayAttack` 0.000 -> 0.007), because those
# are a feature-information problem, not a threshold problem.
STAGE1_TARGET_RECALL = 0.80

print("DATA_ROOT     :", DATA_ROOT)
print("scenarios     :", SCENARIOS)
print("SCENARIO_NAME :", SCENARIO_NAME)
if LAYOUT == "dirs":
    print("units         :", len(SPLIT_DIRS), "scenario/split directories")
    for s, sp, d in SPLIT_DIRS:
        print(f"   {s}/{sp}")'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ inlined modules â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""## 3. Feature engineering

Receiver-observable features only. The inline comments document the
receiver-duplication bug this caught during validation: every broadcast is
received by ~2 vehicles, so per-sender history must be computed on a table
deduplicated to one row per `(subset, sender_id, messageID)`, then merged
back â€” otherwise two receiver-copies of the *same* message look like two
consecutive messages and produce spurious near-zero inter-arrival times."""
))
cells.append(md(
"""### Feature set — V0 or V1

`TRAIN_FEATURE_SET` selects which column list the whole notebook trains on. It
is read by the inlined `feature_engineering.py` cell below, so it MUST be set
before that cell runs.

| | features | what it is |
|---|---|---|
| `v0` | 33 | the 2026-08-04 contract. **Offline comparison only** — see below |
| **`v1`** | **27** | v0 minus six sender x receiver / receiver-absolute columns. **This is the deployed contract.** |

**The runtime no longer has this choice (H.39).** `common/constants.py` is
frozen at v1 and ignores the environment, so a v0 model trained here will be
REFUSED by `ids_inference.py` at container startup. That is deliberate: v0
exists to reproduce H.35's controlled comparison, not to be deployed. The
variable is called `TRAIN_FEATURE_SET` rather than `FEATURE_SET` so an
`export` left over from a notebook session cannot reach a container.

**V1 drops** `relative_distance`, `relative_speed_diff`,
`relative_heading_diff`, `receiver_pos_x/y/z`.

*Why.* At runtime the receiver is never the vehicle a message was recorded
against, and containers replay from four different SUMO maps with independent
coordinate origins — so `relative_distance` subtracts coordinates from
unrelated frames and is dimensionally meaningless, while the two relative
scalars are distribution-shifted (co-located vehicles share a road and cluster
near zero; cross-map pairs do not). `receiver_pos_x/y/z` are raw map
coordinates of the listener: no misbehaviour signal, only map memorisation,
and `receiver_pos_z` had zero splits in the V0 booster.

**Measured cost: ~2.2% of Stage 1's total split gain.** In exchange the runtime
distribution shift goes away entirely — see BUILD_PLAN H.31/H.32.

`receiver_spd/acl/hed` and `receiver_drivers_profile` deliberately STAY: the
receiver's own state is valid under any pairing, and they are the only features
that differ between vehicles receiving the same broadcast. Dropping them would
make every federated client's update byte-identical and collapse Krum (H.29).

Set `TRAIN_FEATURE_SET = "v0"` below to reproduce the original artifacts
exactly. Measured benefit of v1: subtype naming 63% -> 79.8% (FINDINGS 3.4).
It did NOT fix the runtime false positives — that was refuted in H.35."""
))
cells.append(code('''import os

# Set BEFORE the feature_engineering cell below — that module reads it at
# import time. TRAINING-side only: common/constants.py is frozen at v1 (H.39)
# and ignores the environment, so this cannot affect a running container.
TRAIN_FEATURE_SET = "v1"    # <-- "v0" reproduces the 2026-08-04 artifacts
os.environ["TRAIN_FEATURE_SET"] = TRAIN_FEATURE_SET
print(f"TRAIN_FEATURE_SET = {TRAIN_FEATURE_SET}")'''))
cells.append(code(inline_module(PKG / "feature_engineering.py")))

cells.append(md(
"""## 4. Windowing

Window extraction is fully vectorized (a single fancy-index gather).
Verified to produce **byte-identical** output to the original per-window
loop on real `highway_2` data â€” same 50,468 windows, same label counts â€”
at ~6x the speed, which matters at full scale."""
))
cells.append(code(inline_module(PKG / "windowing.py", drop_imports=("feature_engineering",))))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ chunked data preparation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""## 5. Data preparation â€” single pass, memory-bounded

Streams one `(scenario, split, subset)` chunk at a time and keeps only:

| Kept | Used by |
|---|---|
| uniform row sample | Stage 1 GBT (train / calibrate / test) |
| malicious windows | Stage 2 TCN |
| uniform all-class **Test** windows + their Stage 1 features | combined pipeline eval |

Sampling is **uniform, never stratified** â€” that preserves the natural
class balance, which both the Stage 1 threshold calibration and the
combined evaluation depend on being representative.

Stage 1 features are carried through with **real `NaN`s intact** (LightGBM
splits on missing natively). They are deliberately *not* taken from the
window tensor, whose `NaN`s have been zero-filled for the TCN â€” that
substitution would quietly feed Stage 1 different values at evaluation
than it saw in training."""
))
cells.append(code(
'''STAGE1_COLS = NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS
KEY_COLS = ["subset", "sender_id", "messageID"]

try:
    import resource

    def _rss_gb():  # linux/kaggle
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
except ImportError:
    import psutil

    def _rss_gb():  # windows dev
        return psutil.Process().memory_info().rss / 1e9


def _distinct(dset, cols, base_filter=None):
    """Streams `cols` in record batches to find distinct combinations.
    Materializing a whole column (`to_table`) would pull tens of millions of
    strings into memory on the big scenarios just to learn ~16 names."""
    seen = set()
    sc = dset.scanner(columns=cols, filter=base_filter, batch_size=262_144)
    for batch in sc.to_batches():
        if len(cols) == 1:
            seen.update(pc.unique(batch[cols[0]]).to_pylist())
        else:
            seen.update(zip(*(batch[c].to_pylist() for c in cols)))
    return sorted(seen)


def iter_chunk_specs():
    """Yields (scenario, split, subset, dataset, filter_expr) for every unit
    of work, for BOTH layouts:
      dirs -- read scoped to <scenario>/<split>/, filter on subset only
      flat -- one dataset over everything, filter on all three columns
    The `subset` grouping is what matters for correctness: (subset, sender_id)
    is the key for every history/window feature, and subsets are independent
    simulation replays, so chunking this way is exact either way."""
    if LAYOUT == "dirs":
        for scenario, split, split_dir in SPLIT_DIRS:
            dset = pads.dataset(split_dir, format="parquet")
            for subset in _distinct(dset, ["subset"]):
                yield scenario, split, subset, dset, (pads.field("subset") == subset)
    else:
        dset = pads.dataset(DATA_ROOT, format="parquet")
        combos = _distinct(dset, ["scenario", "split", "subset"])
        for scenario, split, subset in combos:
            if split not in SPLITS:
                continue
            f = ((pads.field("scenario") == scenario)
                 & (pads.field("split") == split)
                 & (pads.field("subset") == subset))
            yield scenario, split, subset, dset, f


def prepare_data():
    rng = np.random.default_rng(SEED)
    s1 = defaultdict(list)                            # split -> [DataFrame]  (Stage 1 rows)
    win = defaultdict(lambda: ([], [], [], []))       # split -> (Xn, Xc, y, stage1_feats)
    stats = defaultdict(lambda: {"rows": 0, "windows": 0, "mal_windows": 0, "ben_windows": 0})

    t0 = time.time()
    specs = list(iter_chunk_specs())
    print(f"{len(specs)} (scenario, split, subset) chunks to process\\n")

    for n_done, (scenario, split, subset, dset, filt) in enumerate(specs, 1):
        chunk = dset.to_table(filter=filt).to_pandas()
        if not chunk.empty:
            chunk = add_features(chunk)
            stats[split]["rows"] += len(chunk)

            # â”€â”€ Stage 1: uniform row sample, NaNs preserved â”€â”€
            # Numerics cast to float32: halves the retained Stage 1 memory
            # (and the pd.concat spike at the end, which transiently doubles
            # it). Lossless in effect -- LightGBM bins every feature into at
            # most 255 buckets internally, so float32 vs float64 cannot change
            # a split, and NaN survives the cast. This offsets the extra
            # window memory from STRIDE=2; the previous full run peaked at
            # 25.2 GB against Kaggle's ~30 GB, which was too little margin.
            n = min(len(chunk), STAGE1_ROWS_PER_CHUNK)
            idx = rng.choice(len(chunk), n, replace=False) if n < len(chunk) else np.arange(len(chunk))
            s1_chunk = chunk.iloc[idx][STAGE1_COLS + ["label"]].copy()
            s1_chunk[NUMERIC_FEATURE_COLS] = s1_chunk[NUMERIC_FEATURE_COLS].astype(np.float32)
            s1[split].append(s1_chunk)
            del s1_chunk

            # â”€â”€ Windows â”€â”€
            # Stage 2 is now 15-way (Benign + 14 subtypes) rather than a
            # malicious-only classifier behind a hard gate, so BOTH malicious
            # and Benign windows are retained, for every split. Stage 1's
            # per-window features are carried alongside; its probability is
            # appended as an extra TCN input channel after Stage 1 trains.
            Xn, Xc, y, meta = build_windows(chunk, max_windows=MAX_WINDOWS_PER_CHUNK, rng=rng)
            if len(y):
                stats[split]["windows"] += len(y)
                m = y != "Benign"
                keep = []
                if m.sum():
                    sel = np.flatnonzero(m)
                    if len(sel) > MAL_WINDOWS_PER_CHUNK:
                        sel = rng.choice(sel, MAL_WINDOWS_PER_CHUNK, replace=False)
                    keep.append(sel)
                    stats[split]["mal_windows"] += len(sel)
                if (~m).sum():
                    sel = np.flatnonzero(~m)
                    if len(sel) > BENIGN_WINDOWS_PER_CHUNK:
                        sel = rng.choice(sel, BENIGN_WINDOWS_PER_CHUNK, replace=False)
                    keep.append(sel)
                    stats[split]["ben_windows"] += len(sel)
                if keep:
                    sel = np.sort(np.concatenate(keep))
                    per_msg = chunk.drop_duplicates(subset=KEY_COLS)[KEY_COLS + STAGE1_COLS]
                    feats = meta.iloc[sel][KEY_COLS].merge(per_msg, on=KEY_COLS, how="left")
                    feats[NUMERIC_FEATURE_COLS] = feats[NUMERIC_FEATURE_COLS].astype(np.float32)
                    win[split][0].append(Xn[sel]); win[split][1].append(Xc[sel])
                    win[split][2].append(y[sel]); win[split][3].append(feats[STAGE1_COLS])
            del Xn, Xc, y, meta
        del chunk
        gc.collect()
        print(f"  [{n_done:>3}/{len(specs)}] {scenario}/{split}/{subset:<40s}"
              f" rows={stats[split]['rows']:>12,} win={stats[split]['mal_windows']+stats[split]['ben_windows']:>8,}"
              f"  [rss {_rss_gb():.1f} GB, {time.time()-t0:.0f}s]")

    out = {"stage1": {}, "stage2": {}}
    for split in SPLITS:
        if s1[split]:
            df = pd.concat(s1[split], ignore_index=True)
            for c in CATEGORICAL_FEATURE_COLS:
                df[c] = df[c].astype("category")
            out["stage1"][split] = (df[STAGE1_COLS], (df["label"] != "Benign").astype(int),
                                     df["label"].to_numpy())
        if win[split][0]:
            out["stage2"][split] = (np.concatenate(win[split][0]),
                                     np.concatenate(win[split][1]),
                                     np.concatenate(win[split][2]),
                                     pd.concat(win[split][3], ignore_index=True))
    del s1, win
    gc.collect()

    print(f"\\nprepared in {time.time()-t0:.1f}s   peak RSS {_rss_gb():.1f} GB")
    for split in SPLITS:
        if split in out["stage1"]:
            X, y, _ = out["stage1"][split]
            print(f"  stage1[{split:<10}] {len(X):>10,} rows  malicious={y.mean():.3f}")
    for split in SPLITS:
        if split in out["stage2"]:
            yy = out["stage2"][split][2]
            print(f"  stage2[{split:<10}] {len(yy):>10,} windows  "
                  f"malicious={(yy != 'Benign').mean():.3f}")
    return out


DATA = prepare_data()'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ stage 1 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""## 6. Stage 1 â€” LightGBM binary gate

The decision threshold is calibrated on **Validation only**, then applied
unchanged to Test â€” it never sees a Test label.

**Threshold rule: target recall, not max-F1.** Measured on real
`highway_2`, picking the threshold at 80% Validation recall beat the
conventional max-F1 rule substantially on Test:

| rule | Test F1 | Test precision |
|---|---|---|
| **target recall 0.80** | **0.784** | **0.781** |
| max-F1 (conventional) | 0.686 | 0.573 |

Max-F1 sits on a flat part of the curve and parks the gate in a
low-precision regime that does not survive the geographic Trainâ†’Test
shift; it was also unstable, swinging Test precision 0.45â€“0.58 between
otherwise identical runs. Precision matters here beyond the metric: a
false positive escalates the vehicle's crypto mode, so 43% â†’ 22%
false-alarm rate is a real system-level gain.

Metrics are reported for the malicious class specifically, not just
accuracy â€” on the previous dataset a model scored 100% binary accuracy
while being useless per-class, and headline accuracy hid it."""
))
cells.append(code(
'''def train_stage1(data, scenario_name):
    t0 = time.time()
    X_tr, y_tr, _ = data["stage1"]["Train"]
    X_va, y_va, _ = data["stage1"]["Validation"]
    X_te, y_te, lab_te = data["stage1"]["Test"]
    print(f"train={len(X_tr):,} val={len(X_va):,} test={len(X_te):,}")

    model = lgb.LGBMClassifier(
        objective="binary",
        n_estimators=5000,     # 1500 -> 5000 (2026-08-02): the full-dataset run
                                # reported best_iteration=1492 against a 1500
                                # ceiling, i.e. it was TRUNCATED, still improving,
                                # never early-stopped. This was the one measured
                                # limitation of that run. Early stopping (100
                                # rounds) decides where it actually converges.
        learning_rate=0.03,
        num_leaves=255,
        min_child_samples=100,
        subsample=0.8,
        subsample_freq=1,      # REQUIRED: without it LightGBM ignores `subsample`
        colsample_bytree=0.8,
        reg_lambda=1.0,
        is_unbalance=True,
        random_state=SEED,
        n_jobs=-1,
        verbose=-1,
    )
    model.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], eval_metric="auc",
              callbacks=[lgb.early_stopping(100, verbose=False), lgb.log_evaluation(0)])
    print(f"best iteration: {model.best_iteration_}")

    # Threshold by target recall on Validation (never on Test). Measured to
    # beat max-F1 by +0.095 Test F1 and +0.21 Test precision -- see the
    # STAGE1_TARGET_RECALL note in the config cell.
    p_va = model.predict_proba(X_va)[:, 1]
    prec, rec, thr = precision_recall_curve(y_va, p_va)
    prec, rec = prec[:-1], rec[:-1]           # align with `thr`
    ok = np.flatnonzero(rec >= STAGE1_TARGET_RECALL)
    if len(ok):
        best_t = float(thr[ok[-1]])            # highest precision meeting the recall target
    else:
        f1 = 2 * prec * rec / (prec + rec + 1e-12)
        best_t = float(thr[int(np.nanargmax(f1))])
        print("  [warn] recall target unreachable on Validation; fell back to max-F1")
    i = int(np.argmin(np.abs(thr - best_t)))
    print(f"threshold @ recall>={STAGE1_TARGET_RECALL:.2f} on Validation: {best_t:.4f} "
          f"(val P={prec[i]:.4f} R={rec[i]:.4f})")

    metrics = {"calibrated_threshold": best_t}
    for name, X, y in [("train", X_tr, y_tr), ("validation", X_va, y_va), ("test", X_te, y_te)]:
        p = model.predict_proba(X)[:, 1]
        pc_, rc_, f1c, _ = precision_recall_fscore_support(
            y, (p >= best_t).astype(int), average="binary", zero_division=0)
        metrics[name] = {
            "accuracy_calibrated": accuracy_score(y, (p >= best_t).astype(int)),
            "precision_malicious_calibrated": pc_,
            "recall_malicious_calibrated": rc_,
            "f1_malicious_calibrated": f1c,
            "roc_auc": roc_auc_score(y, p) if y.nunique() > 1 else float("nan"),
            "confusion_matrix_calibrated": confusion_matrix(y, (p >= best_t).astype(int)).tolist(),
            "n": int(len(y)), "malicious_rate": float(y.mean()),
        }
        print(f"[{name:<10}] acc={metrics[name]['accuracy_calibrated']:.4f} "
              f"P={pc_:.4f} R={rc_:.4f} F1={f1c:.4f} AUC={metrics[name]['roc_auc']:.4f}")

    # Per-attack-class detection rate. This is the ONLY place
    # `trafficCongestionSybil` can be reported: it is detectable at row level
    # but produces zero windows (every phantom identity sends 1-2 messages),
    # so it never appears in the window-based Stage 2 / combined tables. It is
    # also the largest attack class, so omitting it understates the system.
    p_te = model.predict_proba(X_te)[:, 1]
    flagged = p_te >= best_t
    print("\\n Stage 1 per-class detection (recall at the calibrated threshold):")
    rows = []
    for c in sorted(set(lab_te)):
        if c == "Benign":
            continue
        m = lab_te == c
        rows.append((c, int(m.sum()), float(flagged[m].mean())))
    for c, n, r in sorted(rows, key=lambda z: -z[2]):
        print(f"   {c:<28s} n={n:>9,}  detected={r:6.1%}")
    ben = lab_te == "Benign"
    print(f"   {'Benign (false-alarm rate)':<28s} n={int(ben.sum()):>9,}  flagged={flagged[ben].mean():6.1%}")
    metrics["per_class_detection"] = {c: {"n": n, "recall": r} for c, n, r in rows}

    # Saved in BOTH formats on purpose:
    #  .joblib -- full sklearn wrapper (feature names, categorical handling,
    #             best_iteration_, predict_proba). Convenient, but it is a
    #             pickle underneath and is sensitive to Python/LightGBM
    #             version changes.
    #  .txt    -- LightGBM's native booster format: version-stable, portable
    #             (loadable from C++/other runtimes), smaller. This is the one
    #             to ship as the frozen deployment artifact (BUILD_PLAN.md
    #             Decision D1 bakes Stage 1 read-only into the vehicle image,
    #             where a brittle pickle is a poor fit). Feature order is
    #             preserved separately in stage1_feature_cols_*.json.
    joblib.dump(model, ARTIFACTS_DIR / f"stage1_gbt_{scenario_name}.joblib")
    model.booster_.save_model(str(ARTIFACTS_DIR / f"stage1_gbt_{scenario_name}.txt"),
                               num_iteration=model.best_iteration_)
    (ARTIFACTS_DIR / f"stage1_feature_cols_{scenario_name}.json").write_text(
        json.dumps({"numeric": NUMERIC_FEATURE_COLS, "categorical": CATEGORICAL_FEATURE_COLS}, indent=2))
    metrics["_meta"] = {"scenario": scenario_name, "elapsed_seconds": time.time() - t0,
                        "best_iteration": int(model.best_iteration_ or 0)}
    (ARTIFACTS_DIR / f"stage1_metrics_{scenario_name}.json").write_text(json.dumps(metrics, indent=2))
    imp = pd.Series(model.feature_importances_, index=X_tr.columns).sort_values(ascending=False)
    imp.to_csv(ARTIFACTS_DIR / f"stage1_feature_importance_{scenario_name}.csv")
    print(f"\\ntop 10 features:\\n{imp.head(10)}")
    print(f"elapsed: {time.time()-t0:.1f}s")
    return model, metrics


stage1_model, stage1_metrics = train_stage1(DATA, SCENARIO_NAME)'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ TCN arch â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md("## 7. TCN architecture"))
cells.append(code(inline_module(PKG / "model_tcn.py")))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ stage 2 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""## 8. Stage 2 â€” TCN attack-subtype classifier

**Soft cascade.** Stage 2 is 15-way (Benign + 14 subtypes) over *all*
windows, with Stage 1's P(malicious) as an extra input channel. The previous
hard gate discarded any window Stage 1 scored below threshold, which was
measured to be very costly: `positionMirroring` scored F1 0.61 in isolation
but collapsed to 0.19 end-to-end. Class-weighted cross-entropy handles the
Benign-dominant imbalance."""
))
cells.append(code(
'''MAX_EPOCHS = 60
PATIENCE = 10
BATCH_SIZE = 256
LR = 1e-3


def _loader(Xn, Xc, y, shuffle):
    ds_ = TensorDataset(torch.from_numpy(Xn), torch.from_numpy(Xc.astype(np.int64)),
                        torch.from_numpy(y))
    return DataLoader(ds_, batch_size=BATCH_SIZE, shuffle=shuffle,
                      pin_memory=(DEVICE.type == "cuda"))


@torch.no_grad()
def _predict(model, Xn, Xc, batch=4096):
    """Batched inference -- a single tensor over every Test window would OOM
    the GPU at full scale."""
    model.eval()
    out = []
    for i in range(0, len(Xn), batch):
        xb_n = torch.from_numpy(Xn[i:i + batch]).to(DEVICE)
        xb_c = torch.from_numpy(Xc[i:i + batch].astype(np.int64)).to(DEVICE)
        out.append(model(xb_n, xb_c).argmax(1).cpu().numpy())
    return np.concatenate(out) if out else np.array([], dtype=np.int64)


def _augment(data, stage1, split):
    """Appends Stage 1's P(malicious) as an extra constant input channel.

    This is the soft cascade: Stage 1 informs Stage 2 instead of gating it.
    Under the old hard gate, any window Stage 1 scored below threshold could
    never be classified -- measured cost was severe (`positionMirroring`
    F1 0.61 in isolation collapsing to 0.19 end-to-end). Stage 2 now sees
    every window plus Stage 1's opinion, so a gate miss is recoverable."""
    Xn, Xc, y, feats = data["stage2"][split]
    X1 = feats.copy()
    for c in CATEGORICAL_FEATURE_COLS:
        X1[c] = X1[c].astype("category")
    p = stage1.predict_proba(X1[STAGE1_COLS])[:, 1].astype(np.float32)
    ch = np.repeat(p[:, None, None], Xn.shape[1], axis=1)          # (N, T, 1)
    return np.concatenate([Xn, ch], axis=2), Xc, y, p


def train_stage2(data, stage1, scenario_name):
    t0 = time.time()
    classes = sorted({c for s in data["stage2"] for c in np.unique(data["stage2"][s][2])})
    c2i = {c: i for i, c in enumerate(classes)}
    print(f"{len(classes)} classes (Benign + subtypes): {classes}")

    enc, probs = {}, {}
    for s in data["stage2"]:
        Xn, Xc, y, p = _augment(data, stage1, s)
        enc[s] = (Xn, Xc, np.array([c2i[c] for c in y], dtype=np.int64))
        probs[s] = p
    for s in SPLITS:
        if s in enc:
            print(f"  {s:<10} {len(enc[s][2]):>9,} windows")

    Xn_tr = enc["Train"][0]
    mean = Xn_tr.reshape(-1, Xn_tr.shape[-1]).mean(0)
    std = Xn_tr.reshape(-1, Xn_tr.shape[-1]).std(0)
    std[std < 1e-6] = 1.0
    scale = lambda a: ((a - mean) / std).astype(np.float32)

    tr = _loader(scale(enc["Train"][0]), enc["Train"][1], enc["Train"][2], True)
    va = _loader(scale(enc["Validation"][0]), enc["Validation"][1], enc["Validation"][2], False)

    # SQRT inverse-frequency weighting, not raw inverse-frequency. Stage 2 is
    # now 15-way with Benign at ~75-85% of windows; raw inverse frequency gave
    # Benign an ~80x smaller weight than the rarest attack, which made the
    # model predict attacks almost everywhere -- measured Benign recall 0.237
    # and overall accuracy 0.36. Sqrt compresses that ratio to ~9x, keeping
    # rare classes learnable without inverting the real-world prior that most
    # traffic is benign.
    counts = np.bincount(enc["Train"][2], minlength=len(classes))
    w = np.sqrt(counts.sum() / (counts + 1e-6))
    w = torch.tensor(w / w.mean(), dtype=torch.float32, device=DEVICE)

    model = TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS) + 1,   # +1 = Stage 1 probability channel
        n_classes=len(classes),
        cat_cardinalities=[len(DRIVERS_PROFILE_CATEGORIES)] * len(CATEGORICAL_FEATURE_COLS),
        channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
    ).to(DEVICE)
    print(f"parameters: {sum(p.numel() for p in model.parameters()):,}")

    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, "min", factor=0.5, patience=4)
    crit = nn.CrossEntropyLoss(weight=w)

    best, best_state, bad, history = float("inf"), None, 0, []
    for ep in range(1, MAX_EPOCHS + 1):
        model.train(); tl = 0.0
        for xb_n, xb_c, yb in tr:
            xb_n, xb_c, yb = xb_n.to(DEVICE), xb_c.to(DEVICE), yb.to(DEVICE)
            opt.zero_grad()
            loss = crit(model(xb_n, xb_c), yb)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            tl += loss.item() * len(yb)
        tl /= len(enc["Train"][2])

        model.eval(); vl = 0.0; P = []; T = []
        with torch.no_grad():
            for xb_n, xb_c, yb in va:
                xb_n, xb_c, yb = xb_n.to(DEVICE), xb_c.to(DEVICE), yb.to(DEVICE)
                lo = model(xb_n, xb_c)
                vl += crit(lo, yb).item() * len(yb)
                P.append(lo.argmax(1).cpu().numpy()); T.append(yb.cpu().numpy())
        vl /= len(enc["Validation"][2])
        P, T = np.concatenate(P), np.concatenate(T)
        acc = accuracy_score(T, P)
        _, _, mf1, _ = precision_recall_fscore_support(T, P, average="macro", zero_division=0)
        sched.step(vl)
        history.append({"epoch": ep, "train_loss": tl, "val_loss": vl,
                        "val_acc": acc, "val_f1_macro": mf1})
        print(f"epoch {ep:3d}  train_loss={tl:.4f}  val_loss={vl:.4f}  "
              f"val_acc={acc:.4f}  val_f1_macro={mf1:.4f}")
        if vl < best - 1e-4:
            best, best_state, bad = vl, {k: v.clone() for k, v in model.state_dict().items()}, 0
        else:
            bad += 1
            if bad >= PATIENCE:
                print(f"early stopping at epoch {ep}")
                break
    model.load_state_dict(best_state)

    metrics = {"classes": classes, "history": history, "excluded_classes": {
        "trafficCongestionSybil": "structurally unwindowable -- phantom identities send "
                                   "exactly one message each (mean group size 1.002); needs a "
                                   "relational/graph model, not a sequence model"}}
    for s in SPLITS:
        if s not in enc:
            continue
        pred = _predict(model, scale(enc[s][0]), enc[s][1])
        true = enc[s][2]
        p_, r_, f_, sup = precision_recall_fscore_support(
            true, pred, labels=range(len(classes)), zero_division=0)
        rep = classification_report(true, pred, target_names=classes,
                                     labels=range(len(classes)), zero_division=0, output_dict=True)
        metrics[s.lower()] = {
            "accuracy": accuracy_score(true, pred), "macro_f1": float(np.mean(f_)),
            "weighted_f1": rep["weighted avg"]["f1-score"],
            "per_class": {classes[i]: {"precision": p_[i], "recall": r_[i],
                                        "f1": f_[i], "support": int(sup[i])}
                          for i in range(len(classes))},
            "confusion_matrix": confusion_matrix(true, pred, labels=range(len(classes))).tolist(),
            "n": int(len(true)),
        }
        m = metrics[s.lower()]
        print(f"[{s:<10}] acc={m['accuracy']:.4f} macro_f1={m['macro_f1']:.4f} "
              f"weighted_f1={m['weighted_f1']:.4f}")

    torch.save(model.state_dict(), ARTIFACTS_DIR / f"stage2_tcn_{scenario_name}.pt")
    (ARTIFACTS_DIR / f"stage2_classes_{scenario_name}.json").write_text(json.dumps(classes, indent=2))
    np.savez(ARTIFACTS_DIR / f"stage2_scaler_{scenario_name}.npz", mean=mean, std=std)
    (ARTIFACTS_DIR / f"stage2_metrics_{scenario_name}.json").write_text(json.dumps(metrics, indent=2))
    print(f"\\nelapsed: {time.time()-t0:.1f}s")
    return model, metrics, classes, (mean, std)


stage2_model, stage2_metrics, STAGE2_CLASSES, STAGE2_SCALER = train_stage2(DATA, stage1_model, SCENARIO_NAME)'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ combined evaluation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md(
"""## 9. Combined pipeline evaluation

Stage 1 gates each window's target message; if it says malicious, Stage 2
names the subtype, otherwise the prediction is Benign. This composes the
two stages' errors, so it is always weaker than Stage 2 measured in
isolation â€” that gap is the real cost of the cascade, reported rather than
hidden."""
))
cells.append(code(
'''def evaluate_pipeline(data, stage1, stage2, classes, scaler, threshold, scenario_name):
    """Final prediction is Stage 2's 15-way output directly (soft cascade).
    Stage 1 still runs -- its probability is one of Stage 2's inputs, and it
    remains the cheap standalone gate for deployment -- but it no longer
    vetoes windows before Stage 2 can see them."""
    Xn, Xc, y_true, _ = data["stage2"]["Test"]
    Xn, Xc, _, _ = _augment(data, stage1, "Test")
    print(f"combined eval on {len(y_true):,} Test windows (soft cascade)")

    mean, std = scaler
    pred = np.array([classes[i] for i in _predict(stage2, ((Xn - mean) / std).astype(np.float32), Xc)])

    labels = list(classes)
    p_, r_, f_, sup = precision_recall_fscore_support(y_true, pred, labels=labels, zero_division=0)
    rep = classification_report(y_true, pred, labels=labels, zero_division=0, output_dict=True)
    metrics = {
        "labels": labels, "accuracy": accuracy_score(y_true, pred),
        "macro_f1": float(np.mean(f_)), "weighted_f1": rep["weighted avg"]["f1-score"],
        "per_class": {labels[i]: {"precision": p_[i], "recall": r_[i],
                                   "f1": f_[i], "support": int(sup[i])} for i in range(len(labels))},
        "confusion_matrix": confusion_matrix(y_true, pred, labels=labels).tolist(),
        "n": int(len(y_true)), "stage1_threshold_used": None,  # soft cascade: no hard gate
    }
    print(f"accuracy={metrics['accuracy']:.4f}  macro_f1={metrics['macro_f1']:.4f}  "
          f"weighted_f1={metrics['weighted_f1']:.4f}\\n")
    for l in labels:
        m = metrics["per_class"][l]
        print(f"  {l:<28s} P={m['precision']:.3f} R={m['recall']:.3f} "
              f"F1={m['f1']:.3f} n={m['support']}")
    (ARTIFACTS_DIR / f"combined_pipeline_metrics_{scenario_name}_Test.json").write_text(
        json.dumps(metrics, indent=2))
    return metrics


combined_metrics = evaluate_pipeline(
    DATA, stage1_model, stage2_model, STAGE2_CLASSES, STAGE2_SCALER,
    stage1_metrics["calibrated_threshold"], SCENARIO_NAME)'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ plots â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md("## 10. Plots"))
cells.append(code(
'''def plot_confusion(cm, labels, title):
    cm = np.array(cm, float)
    rs = cm.sum(1, keepdims=True)
    norm = np.divide(cm, rs, out=np.zeros_like(cm), where=rs != 0)
    fig, ax = plt.subplots(figsize=(max(6, len(labels) * .6), max(5, len(labels) * .55)))
    im = ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels))); ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=90, fontsize=8); ax.set_yticklabels(labels, fontsize=8)
    ax.set_xlabel("Predicted"); ax.set_ylabel("True"); ax.set_title(title, fontsize=11)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if norm[i, j] > .01:
                ax.text(j, i, f"{norm[i,j]:.2f}", ha="center", va="center", fontsize=6,
                        color="white" if norm[i, j] > .5 else "black")
    fig.colorbar(im, ax=ax, fraction=.046, pad=.04); fig.tight_layout()
    fig.savefig(ARTIFACTS_DIR / f"plot_{title[:30].replace(' ','_').replace('/','_')}.png", dpi=130)
    plt.show()


def plot_f1(per_class, title):
    items = sorted(per_class.items(), key=lambda kv: kv[1]["f1"])
    f1s = [v["f1"] for _, v in items]
    fig, ax = plt.subplots(figsize=(8, max(4, len(items) * .35)))
    ax.barh([k for k, _ in items], f1s,
            color=["#d62728" if f < .3 else "#ff7f0e" if f < .6 else "#2ca02c" for f in f1s])
    ax.set_xlabel("F1"); ax.set_xlim(0, 1); ax.set_title(title, fontsize=11)
    ax.axvline(.5, color="gray", ls="--", lw=1); fig.tight_layout()
    fig.savefig(ARTIFACTS_DIR / f"plot_{title[:30].replace(' ','_').replace('/','_')}.png", dpi=130)
    plt.show()


plot_confusion(stage1_metrics["test"]["confusion_matrix_calibrated"], ["Benign", "malicious"],
               "Stage 1 GBT - Test confusion")
plot_confusion(stage2_metrics["test"]["confusion_matrix"], STAGE2_CLASSES,
               "Stage 2 TCN - Test confusion")
plot_confusion(combined_metrics["confusion_matrix"], combined_metrics["labels"],
               "Combined pipeline - Test confusion")
plot_f1(stage2_metrics["test"]["per_class"], "Stage 2 TCN - per-class F1 (Test)")
plot_f1(combined_metrics["per_class"], "Combined pipeline - per-class F1 (Test)")

h = pd.DataFrame(stage2_metrics["history"])
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
ax[0].plot(h.epoch, h.train_loss, label="train"); ax[0].plot(h.epoch, h.val_loss, label="val")
ax[0].set_xlabel("epoch"); ax[0].set_ylabel("loss"); ax[0].legend(); ax[0].set_title("Stage 2 loss")
ax[1].plot(h.epoch, h.val_acc, label="val_acc"); ax[1].plot(h.epoch, h.val_f1_macro, label="val_f1_macro")
ax[1].set_xlabel("epoch"); ax[1].legend(); ax[1].set_title("Stage 2 validation")
fig.tight_layout(); fig.savefig(ARTIFACTS_DIR / "plot_stage2_training_curves.png", dpi=130); plt.show()

imp = pd.read_csv(ARTIFACTS_DIR / f"stage1_feature_importance_{SCENARIO_NAME}.csv",
                  index_col=0).iloc[:, 0].sort_values().tail(20)
fig, ax = plt.subplots(figsize=(8, 6))
ax.barh(imp.index, imp.values, color="#1f77b4")
ax.set_xlabel("LightGBM split count"); ax.set_title("Stage 1 - top 20 features")
fig.tight_layout(); fig.savefig(ARTIFACTS_DIR / "plot_stage1_feature_importance.png", dpi=130); plt.show()'''
))

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ summary â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
cells.append(md("## 11. Summary"))
cells.append(code(
'''print(f"scenario(s): {SCENARIO_NAME}\\n")
s1, s2 = stage1_metrics["test"], stage2_metrics["test"]
print("Stage 1 (binary gate, Test, calibrated threshold)")
print(f"   accuracy {s1['accuracy_calibrated']:.4f} | P {s1['precision_malicious_calibrated']:.4f}"
      f" | R {s1['recall_malicious_calibrated']:.4f} | F1 {s1['f1_malicious_calibrated']:.4f}"
      f" | AUC {s1['roc_auc']:.4f}")
print(f"\\nStage 2 ({len(STAGE2_CLASSES)}-way subtype, isolated, Test)")
print(f"   accuracy {s2['accuracy']:.4f} | macro F1 {s2['macro_f1']:.4f}"
      f" | weighted F1 {s2['weighted_f1']:.4f}")
zero = [c for c, v in s2["per_class"].items() if v["f1"] == 0.0]
print(f"   classes at exactly 0.000 F1: {len(zero)} / {len(STAGE2_CLASSES)}"
      + (f" -> {zero}" if zero else "  (none â€” no class collapse)"))
print(f"\\nCombined pipeline ({len(combined_metrics['labels'])}-way incl. Benign, Test)")
print(f"   accuracy {combined_metrics['accuracy']:.4f}"
      f" | macro F1 {combined_metrics['macro_f1']:.4f}"
      f" | weighted F1 {combined_metrics['weighted_f1']:.4f}")
print(f"\\nartifacts written to: {ARTIFACTS_DIR.resolve()}")
for f in sorted(ARTIFACTS_DIR.iterdir()):
    print("   ", f.name)'''
))

notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.10"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
OUT.write_text(json.dumps(notebook, indent=1), encoding="utf-8")
print(f"wrote {OUT} ({len(cells)} cells)")





