#!/usr/bin/env python3
"""export_anchor_set.py — build the Stage 2 REHEARSAL ANCHOR artifact (H.117)

WHY THIS EXISTS
---------------
Stage 2's continual-training labels are Stage 2's OWN predictions, and
`MIN_CONFIDENCE = 0.9` admits only what the model is already sure about. A
class it becomes unsure of never re-enters the buffer, is never trained on, and
is lost. Measured (FINDINGS 31.9): in a 9-class run the replay buffer held
**6 distinct classes ever**, and the model's output collapsed to ~4.3 effective
labels. Every run that trained sits at 3.9-5.4 effective labels whatever it was
shown; the one run that did not train sits at 11.27 from 13 classes.

This script produces the missing ingredient: a small, FROZEN set of windows
carrying GROUND-TRUTH labels for every Stage 2 class, shipped in the image and
mixed into every local training batch. A class then keeps correct gradient
signal whether or not the model currently believes in it. That is textbook
rehearsal against catastrophic forgetting; the novelty here is only that the
forgetting was self-inflicted by the pseudo-labels.

WHAT IT GUARANTEES, AND WHAT IT CANNOT
--------------------------------------
The anchor labels come from the SAME training data the shipped artifact was
trained on, so the ceiling of this fix is the artifact's own behaviour — the
frozen run, 75.4% exact naming. It restores; it does not improve. Nothing here
touches `suddenStop` (36% frozen, offline F1 0.847) or the L10 timing skew,
because those are present with zero training.

THE REPRESENTATION MUST MATCH THE BUFFER EXACTLY
------------------------------------------------
`ids_inference.get_window_array()` stores `[scaled numeric | categorical codes
as float32]`, shape (WINDOW_SIZE, N_FEATURES). H.56 defect 1 was precisely this
contract being violated in the other direction — the buffer stored RAW features
while inference saw scaled ones, so FL trained on `sender_pos_y` around 454,574
and served values around 0. This script therefore applies the SHIPPED scaler and
asserts that the training-side categorical encoding is identical to the
runtime's, rather than assuming it.

USAGE (from project/, with dataset/flat present):
    python ids_gbt_tcn/export_anchor_set.py --per-class 64
    python ids_gbt_tcn/export_anchor_set.py --scenarios highway_7 --per-class 32
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ids_gbt_tcn"))
sys.path.insert(0, str(ROOT / "common"))

from common.class_taxonomy import STAGE2_CLASS_NAMES, N_STAGE2_CLASSES  # noqa: E402
from common.constants import (                                          # noqa: E402
    WINDOW_SIZE, NUMERIC_FEATURE_COLS as RT_NUMERIC,
    CATEGORICAL_FEATURE_COLS as RT_CATEGORICAL,
    DRIVERS_PROFILE_TO_CODE as RT_PROFILE_CODE,
)

import feature_engineering as FE       # noqa: E402  — the TRAINING-side engine
import windowing as W                  # noqa: E402

DEFAULT_SCENARIOS = ["highway_2", "highway_7", "urban_2", "urban_7"]


def _check_contracts() -> None:
    """Refuse to write an artifact the runtime would silently misread.

    Every one of these has a recorded failure behind it: the feature list
    (H.39), the categorical encoding (two different maps exist and using the
    wrong one shifts Stage 1 probabilities by up to 0.95), and the scaler
    (H.56). An assert here is cheap; a silently wrong anchor set would poison
    every federated round it touched.
    """
    if list(FE.NUMERIC_FEATURE_COLS) != list(RT_NUMERIC):
        raise SystemExit(
            f"FATAL: training NUMERIC_FEATURE_COLS ({len(FE.NUMERIC_FEATURE_COLS)}) "
            f"!= runtime ({len(RT_NUMERIC)}). TRAIN_FEATURE_SET="
            f"{FE.TRAIN_FEATURE_SET!r}; the runtime is frozen at v1 (H.39).")
    if list(FE.CATEGORICAL_FEATURE_COLS) != list(RT_CATEGORICAL):
        raise SystemExit("FATAL: categorical column order differs from runtime.")
    if dict(W.DRIVERS_PROFILE_TO_CODE) != dict(RT_PROFILE_CODE):
        raise SystemExit(
            f"FATAL: categorical ENCODING differs.\n"
            f"  training: {dict(W.DRIVERS_PROFILE_TO_CODE)}\n"
            f"  runtime : {dict(RT_PROFILE_CODE)}\n"
            f"Stage 1 and Stage 2 use different maps on purpose; this must be "
            f"Stage 2's (constants.DRIVERS_PROFILE_TO_CODE).")
    if W.WINDOW_SIZE != WINDOW_SIZE:
        raise SystemExit("FATAL: WINDOW_SIZE differs between training and runtime.")


def _load_scaler(model_dir: Path):
    hits = sorted(model_dir.glob("stage2_scaler_*.npz"))
    if not hits:
        raise SystemExit(
            f"FATAL: no stage2_scaler_*.npz in {model_dir}. The anchor windows "
            f"must be standardised with the SAME scaler the runtime applies, "
            f"or FL trains in one space and infers in another (H.56).")
    if len(hits) > 1:
        raise SystemExit(f"FATAL: {len(hits)} scalers in {model_dir}: {hits}")
    z = np.load(str(hits[0]))
    return hits[0], z["mean"].astype(np.float32), z["std"].astype(np.float32)


def _subset_windows(df: pd.DataFrame):
    """Features + windows for ONE subset, exactly as the training pipeline does.

    Per subset, never across: `add_features` computes per-sender history and
    `GROUP_KEYS` is (subset, sender_id), so feeding it mixed subsets would
    manufacture windows that cannot occur — the same error
    `continual_trainer.py` documents on its own history.
    """
    feat = FE.add_features(df)
    return W.build_windows(feat)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenarios", default=",".join(DEFAULT_SCENARIOS))
    ap.add_argument("--split", default="Train",
                    help="NEVER Test — the anchor must not come from the split "
                         "every reported number is measured on.")
    ap.add_argument("--per-class", type=int, default=64)
    ap.add_argument("--dataset-root", default=None)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    if a.split.lower() == "test":
        raise SystemExit(
            "REFUSED: --split Test. Anchoring on the evaluation split would "
            "train the deployed model on the data every reported figure is "
            "measured against.")

    _check_contracts()

    model_dir = Path(a.model_dir) if a.model_dir else ROOT / "model"
    ds_root = Path(a.dataset_root) if a.dataset_root else None
    if ds_root is None:
        for cand in (ROOT / "dataset" / "flat", ROOT.parent / "dataset" / "flat"):
            if cand.is_dir():
                ds_root = cand
                break
    if ds_root is None or not ds_root.is_dir():
        raise SystemExit(f"FATAL: dataset not found (looked under {ROOT}).")

    scaler_path, mean, std = _load_scaler(model_dir)
    scenarios = [s.strip() for s in a.scenarios.split(",") if s.strip()]
    rng = np.random.default_rng(a.seed)

    print(f"dataset   {ds_root}")
    print(f"scaler    {scaler_path.name}")
    print(f"scenarios {', '.join(scenarios)}   split={a.split}")
    print(f"target    {a.per_class} windows x {N_STAGE2_CLASSES} classes\n")

    pool: dict[str, list] = {c: [] for c in STAGE2_CLASS_NAMES}
    t0 = time.time()

    # STRATIFIED ACROSS SCENARIOS, not greedy. The shipped artifact was trained
    # on all four maps, so an anchor drawn entirely from whichever scenario was
    # read first would rehearse a narrower distribution than the model actually
    # learned. The cap rises scenario by scenario, so each contributes its share
    # and a later one still covers for a class an earlier one lacked.
    for si, scen in enumerate(scenarios):
        cap = int(round(a.per_class * (si + 1) / len(scenarios)))
        d = ds_root / scen / a.split
        files = sorted(glob.glob(str(d / "*.parquet")))
        if not files:
            print(f"  [{scen}] no parquet files under {d} — skipped")
            continue
        for fi, f in enumerate(files):
            need = [c for c in STAGE2_CLASS_NAMES if len(pool[c]) < cap]
            if not need:
                break
            tbl = pq.read_table(f, columns=["subset"])
            subsets = sorted(set(tbl.column("subset").to_pylist()))
            # The pure-benign subset is named for the scenario itself and
            # carries no Stage 2 label; skip it rather than window it away.
            subsets = [s for s in subsets if s != scen]
            for sub in subsets:
                need = [c for c in STAGE2_CLASS_NAMES if len(pool[c]) < cap]
                if not need:
                    break
                # The attack a subset carries is in its name; if none of the
                # classes still needed can come from it, do not read it at all.
                tail = sub[len(scen) + 1:] if sub.startswith(scen + "_") else sub
                if tail not in need:
                    continue
                df = pq.ParquetDataset([f], filters=[("subset", "==", sub)]).read().to_pandas()
                if len(df) < WINDOW_SIZE:
                    continue
                Xn, Xc, y, _meta = _subset_windows(df)
                if len(y) == 0:
                    continue
                for cls in set(y.tolist()) & set(need):
                    idx = np.flatnonzero(y == cls)
                    room = cap - len(pool[cls])
                    if room <= 0:
                        continue
                    take = idx if len(idx) <= room else rng.choice(idx, room, replace=False)
                    for i in take:
                        pool[cls].append(
                            np.concatenate([Xn[i], Xc[i].astype(np.float32)], axis=1))
            got = sum(len(v) for v in pool.values())
            print(f"  [{scen}] file {fi + 1}/{len(files)}  "
                  f"{sum(1 for v in pool.values() if v)}/{N_STAGE2_CLASSES} classes  "
                  f"{got} windows  ({time.time() - t0:.0f}s)")

    empty = [c for c, v in pool.items() if not v]
    short = {c: len(v) for c, v in pool.items() if 0 < len(v) < a.per_class}
    if empty:
        print(f"\n  !! {len(empty)} class(es) with NO anchor windows: {empty}")
        print("     A class with no anchor is exactly the class that will be "
              "forgotten. Widen --scenarios or lower --per-class.")
    if short:
        print(f"\n  ~~ under quota (kept anyway): {short}")

    X = np.stack([w for c in STAGE2_CLASS_NAMES for w in pool[c]]).astype(np.float32)
    yi = np.array([STAGE2_CLASS_NAMES.index(c)
                   for c in STAGE2_CLASS_NAMES for _ in pool[c]], dtype=np.int64)

    # Scale the numeric block ONLY — the trailing columns are integer codes the
    # embedding layers consume, and standardising them would be meaningless.
    n_num = len(RT_NUMERIC)
    X[:, :, :n_num] = (X[:, :, :n_num] - mean) / std

    out = Path(a.out) if a.out else model_dir / (
        "stage2_anchor_" + "_".join(scenarios) + ".npz")
    np.savez_compressed(
        out, X=X, y=yi,
        classes=np.array(STAGE2_CLASS_NAMES),
        scaler=np.array(scaler_path.name),
        split=np.array(a.split),
        scenarios=np.array(scenarios),
    )
    counts = {STAGE2_CLASS_NAMES[i]: int((yi == i).sum()) for i in range(N_STAGE2_CLASSES)}
    print(f"\nwrote {out}")
    print(f"  X {X.shape} {X.dtype}   y {yi.shape}   "
          f"{out.stat().st_size / 1e6:.2f} MB on disk")
    print(f"  classes with windows: {sum(1 for v in counts.values() if v)}"
          f"/{N_STAGE2_CLASSES}")
    for c, n in counts.items():
        print(f"    {c:<30}{n:>5}")
    return 0 if not empty else 1


if __name__ == "__main__":
    raise SystemExit(main())
