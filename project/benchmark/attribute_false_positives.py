#!/usr/bin/env python3
"""
attribute_false_positives.py — WHAT drives the runtime false positives?
=============================================================================
A GATE, not a deliverable. Run it BEFORE committing to a V2 retrain.

THE QUESTION
------------
L10 is that benign vehicles get flagged at runtime: 0.8-3.1 FP/min at
threshold 0.995 on a 6-vehicle fleet (FINDINGS §6).

The first hypothesis was that the receiver-relative features were
out-of-distribution, because the replay harness pairs vehicles whose recorded
trajectories never co-occurred. **That was tested and REFUTED** (BUILD_PLAN
H.35): V1 removed those features entirely and the FP rate did not move —
2.92/min against V0's 0.81-3.12/min at a matched threshold.

The current candidate is **absolute-position memorisation**: in the V1 booster
`sender_pos_x` and `sender_pos_y` are #2 and #3 by split count. If the model is
keying off map regions rather than physics, benign vehicles replaying real
trajectories will be flagged wherever their coordinates resemble a region the
model associates with attacks.

WHY THIS DOES NOT NEED A RETRAIN
--------------------------------
LightGBM exposes per-prediction SHAP values via `predict(pred_contrib=True)`.
Run the SHIPPED booster over benign rows, take the ones it scores above the
calibrated threshold — those ARE the false positives — and rank what pushed
them over. No training, no Kaggle, no artifact regeneration.

WHAT A DECISION LOOKS LIKE
--------------------------
  - `sender_pos_x/y` dominate the FP contributions  -> V2 is motivated
  - they do not                                     -> the memorisation
    hypothesis is refuted too; do NOT spend a second retrain, and read the
    top contributors for the next candidate

VERSION-AGNOSTIC BY DESIGN
--------------------------
The feature list is read from the SHIPPED `stage1_feature_cols_*.json`, never
from `common/constants.py`. So this runs unchanged against V0 (33 features),
V1 (27) or a future V2 (24) — whatever is in `model/` — and `--model-dir`
points it at an archived set. That matters because the whole reason to keep
V0/V1 reproducible is to be able to re-attribute either of them later.

USAGE
-----
    python3 benchmark/attribute_false_positives.py --scenario highway_2
    python3 benchmark/attribute_false_positives.py --scenario all --max-fp 3000
    python3 benchmark/attribute_false_positives.py --model-dir archive/v0_model
    python3 benchmark/attribute_false_positives.py --json benchmark/results/fp_attribution.json

Needs the flattened dataset AND a Stage 1 booster. Exits 0 with SKIP if either
is absent, so it is safe to run anywhere.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ids_gbt_tcn"))

# Groups reported separately. These are HYPOTHESES about what could be driving
# false positives, declared up front so the output cannot be read selectively
# after the fact.
GROUPS = {
    "sender_absolute_position": ("sender_pos_x", "sender_pos_y", "sender_pos_z"),
    "receiver_dependent": ("receiver_pos_x", "receiver_pos_y", "receiver_pos_z",
                           "receiver_spd", "receiver_acl", "receiver_hed",
                           "receiver_drivers_profile", "relative_distance",
                           "relative_speed_diff", "relative_heading_diff"),
    "road_geometry": ("sender_distance_to_road_edge",),
    "physics_consistency": ("pos_consistency_error", "spd_consistency_error",
                            "heading_consistency_error", "pos_delta_mag"),
    "timing": ("dt_sender", "dt_sender_roll_mean", "dt_sender_roll_std"),
}


class Missing(Exception):
    """Dataset or model artifacts absent on this machine."""


def _find(model_dir: Path, prefix: str, suffix: str) -> Path:
    """Same contract as vehicle/ids_inference.py::_find_artifact — loud on
    zero OR multiple matches rather than silently picking one."""
    m = sorted(model_dir.glob(f"{prefix}*{suffix}"))
    if not m:
        raise Missing(f"no {prefix}*{suffix} in {model_dir}")
    if len(m) > 1:
        raise Missing(f"multiple {prefix}*{suffix} in {model_dir}: {m}")
    return m[0]


def load_model(model_dir: Path):
    """Booster + the EXACT column order and threshold it was trained with."""
    import lightgbm as lgb
    booster = lgb.Booster(model_file=str(_find(model_dir, "stage1_gbt_", ".txt")))
    cols = json.loads(_find(model_dir, "stage1_feature_cols_", ".json").read_text())
    metrics = json.loads(_find(model_dir, "stage1_metrics_", ".json").read_text())
    numeric, categorical = cols["numeric"], cols["categorical"]
    ordered = numeric + categorical
    if booster.num_feature() != len(ordered):
        raise Missing(
            f"booster expects {booster.num_feature()} features but "
            f"stage1_feature_cols_*.json lists {len(ordered)} — mismatched "
            f"artifacts in {model_dir}")
    return booster, numeric, categorical, float(metrics["calibrated_threshold"])


def build_features(scenario: str, split: str, max_files: int, numeric, categorical):
    """Batch feature engineering, then select the SHIPPED column order.

    Deliberately selects by the shipped list rather than by
    NUMERIC_FEATURE_COLS: this script must attribute whatever model is in
    --model-dir, which is the point of that flag. That still matters after
    H.39 froze the runtime contract — a V0 model kept for the H.35 comparison
    can be attributed here even though no container would load it.
    """
    import pandas as pd
    from feature_engineering import add_features            # ids_gbt_tcn/
    from common.constants import STAGE1_DRIVERS_PROFILE_TO_CODE

    base = ROOT / "dataset" / "flat"
    if not base.exists():
        raise Missing(f"{base} does not exist")
    scenarios = ([d.name for d in sorted(base.iterdir()) if d.is_dir()]
                 if scenario == "all" else [scenario])
    files: list[Path] = []
    for sc in scenarios:
        d = base / sc / split
        if d.exists():
            files.extend(sorted(d.glob("*.parquet")))
    if not files:
        raise Missing(f"no parquet under dataset/flat/{scenario}/{split}/")
    files = files[:max_files]

    print(f"  reading {len(files)} parquet file(s) from {scenario}/{split}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    print(f"  {len(df):,} rows -> engineering features")
    df = add_features(df)

    missing = [c for c in numeric + categorical if c not in df.columns]
    if missing:
        raise Missing(
            f"add_features() did not produce {missing}. The shipped model "
            f"expects columns this training module no longer computes.")

    X = df[numeric].to_numpy(dtype=np.float64)
    # Stage 1's categorical encoding is NOT Stage 2's. Using
    # DRIVERS_PROFILE_TO_CODE here instead of STAGE1_DRIVERS_PROFILE_TO_CODE
    # shifts probabilities by up to 0.95 (CLAUDE.md, verified empirically) —
    # which would silently invalidate every attribution below.
    cat = np.array([[STAGE1_DRIVERS_PROFILE_TO_CODE.get(v, np.nan)
                     for v in df[c].astype(object)] for c in categorical],
                   dtype=np.float64).T if categorical else np.empty((len(df), 0))
    return df, np.hstack([X, cat])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="highway_2", help="or 'all'")
    ap.add_argument("--split", default="Test",
                    help="Test by default — the split the IDS never trained on")
    ap.add_argument("--model-dir", type=Path, default=ROOT / "model",
                    help="point at an archived V0/V1 set to re-attribute it")
    ap.add_argument("--max-files", type=int, default=6,
                    help="parquet files to read; SHAP is ~0.2 s/row so keep "
                         "this small")
    ap.add_argument("--max-fp", type=int, default=2000,
                    help="cap on false-positive rows sent through SHAP")
    ap.add_argument("--threshold", type=float, default=None,
                    help="override the shipped calibrated threshold")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    print("=" * 78)
    print("FALSE-POSITIVE ATTRIBUTION — what pushes benign rows over the gate?")
    print("=" * 78)

    try:
        booster, numeric, categorical, shipped_thr = load_model(args.model_dir)
    except (Missing, ImportError) as e:
        print(f"\nSKIP — {e}")
        return 0
    thr = args.threshold if args.threshold is not None else shipped_thr
    ordered = numeric + categorical
    print(f"\n  model    : {args.model_dir}")
    print(f"  features : {len(numeric)} numeric + {len(categorical)} categorical "
          f"= {len(ordered)}")
    print(f"  threshold: {thr:.4f}" +
          ("" if args.threshold is None else f"  (overridden; shipped {shipped_thr:.4f})"))

    try:
        df, X = build_features(args.scenario, args.split, args.max_files,
                               numeric, categorical)
    except Missing as e:
        print(f"\nSKIP — {e}")
        return 0

    label_col = next((c for c in ("label", "attack_type", "class")
                      if c in df.columns), None)
    if label_col is None:
        print("FATAL: no label column."); return 2

    benign = df[label_col].astype(str).str.lower().eq("benign").to_numpy()
    if not benign.any():
        print("FATAL: no Benign rows — there are no false positives to explain.")
        return 2

    print(f"\n  scoring {len(X):,} rows ({benign.sum():,} benign)")
    prob = booster.predict(X)

    # A false positive IS a benign row scored above the gate. No inference,
    # no labelling heuristic — the dataset's own label is ground truth.
    fp_mask = benign & (prob >= thr)
    tn_mask = benign & (prob < thr)
    n_fp, n_tn = int(fp_mask.sum()), int(tn_mask.sum())
    rate = n_fp / max(benign.sum(), 1)
    print(f"  benign rows over the gate (FALSE POSITIVES): {n_fp:,} / "
          f"{benign.sum():,} = {rate*100:.2f}%")
    if n_fp == 0:
        print("\n  No false positives at this threshold on this slice — nothing "
              "to attribute.\n  Try --scenario all, or a lower --threshold.")
        return 0

    # Subsample both sides. SHAP is ~0.2 s/row on a 2,975-tree booster, so the
    # full Test split would take days; a few thousand rows is ample for a mean.
    rng = np.random.default_rng(0)
    fp_idx = np.flatnonzero(fp_mask)
    tn_idx = np.flatnonzero(tn_mask)
    if len(fp_idx) > args.max_fp:
        fp_idx = rng.choice(fp_idx, args.max_fp, replace=False)
    if len(tn_idx) > args.max_fp:
        tn_idx = rng.choice(tn_idx, args.max_fp, replace=False)

    print(f"  SHAP on {len(fp_idx):,} FP + {len(tn_idx):,} correctly-classified "
          f"benign rows...")
    t0 = time.time()
    c_fp = booster.predict(X[fp_idx], pred_contrib=True)[:, :len(ordered)]
    c_tn = (booster.predict(X[tn_idx], pred_contrib=True)[:, :len(ordered)]
            if len(tn_idx) else np.zeros((0, len(ordered))))
    print(f"  ...{time.time()-t0:.0f}s")

    # MEAN SIGNED contribution, not mean |contribution|. The question is what
    # pushed these rows UP over the gate; a feature that pulls strongly in both
    # directions averages to ~0 and is not the culprit, but would dominate an
    # absolute-value ranking.
    mean_fp = c_fp.mean(axis=0)
    mean_tn = c_tn.mean(axis=0) if len(tn_idx) else np.zeros(len(ordered))
    # The DIFFERENCE is what distinguishes a false positive from a benign row
    # the model got right — a feature that contributes equally to both explains
    # nothing about the error.
    delta = mean_fp - mean_tn
    total_pos = delta[delta > 0].sum()

    print(f"\n{'feature':<32}{'FP push':>10}{'TN push':>10}{'delta':>10}"
          f"{'share':>9}  group")
    rows = []
    for i, name in enumerate(ordered):
        grp = next((g for g, members in GROUPS.items() if name in members), "")
        share = delta[i] / total_pos if total_pos > 0 and delta[i] > 0 else 0.0
        rows.append((delta[i], name, mean_fp[i], mean_tn[i], share, grp))
    for d, name, mf, mt, share, grp in sorted(rows, reverse=True)[:15]:
        print(f"{name:<32}{mf:>10.4f}{mt:>10.4f}{d:>10.4f}{share*100:>8.1f}%  {grp}")

    # ── Group verdict ───────────────────────────────────────────────────────
    gsum = {g: sum(d for d, n, _, _, _, _ in rows
                   if n in members and d > 0)
            for g, members in GROUPS.items()}
    other = total_pos - sum(gsum.values())
    print(f"\n  upward push toward false positives, by group:")
    for g, v in sorted(gsum.items(), key=lambda kv: -kv[1]):
        print(f"    {g:<28}{v/total_pos*100 if total_pos else 0:6.1f}%")
    print(f"    {'(ungrouped)':<28}{other/total_pos*100 if total_pos else 0:6.1f}%")

    pos_share = gsum["sender_absolute_position"] / total_pos if total_pos else 0.0
    report = {
        "model_dir": str(args.model_dir), "scenario": args.scenario,
        "threshold": thr, "n_features": len(ordered),
        "benign_rows": int(benign.sum()), "false_positives": n_fp,
        "fp_rate": rate,
        "group_share": {g: (v / total_pos if total_pos else 0.0)
                        for g, v in gsum.items()},
        "top_features": [{"feature": n, "delta": float(d), "share": float(s),
                          "group": g}
                         for d, n, _, _, s, g in sorted(rows, reverse=True)[:15]],
    }

    print("\n" + "-" * 78)
    if pos_share >= 0.30:
        print(f"GATE: GO — absolute sender position accounts for "
              f"{pos_share*100:.0f}% of the upward push on false positives. "
              f"V2 (dropping sender_pos_x/y/z) is motivated.")
        report["gate"] = "go"
    elif pos_share >= 0.15:
        print(f"GATE: WEAK — absolute position accounts for "
              f"{pos_share*100:.0f}%. Real but not dominant; V2 would help "
              f"some and cost ~6.8% of Stage 1 split gain. Read the top "
              f"features above before committing a retrain.")
        report["gate"] = "weak"
    else:
        print(f"GATE: NO-GO — absolute position accounts for only "
              f"{pos_share*100:.0f}% of the upward push. The memorisation "
              f"hypothesis is REFUTED like the relative-feature one before it. "
              f"Do NOT spend a retrain on V2; the top features above name the "
              f"next candidate.")
        report["gate"] = "no-go"

    print("\nREAD THIS BEFORE ACTING:")
    print("  * SIGNED contributions, and reported as FP-minus-TN. A feature")
    print("    that pushes every benign row up equally explains nothing about")
    print("    why SOME are misclassified.")
    print("  * This attributes the SHIPPED model. It cannot tell you what a")
    print("    retrained model would do — only whether the candidate feature")
    print("    is implicated in the errors this one makes.")
    print("  * Removing a feature does not transfer its contribution to zero:")
    print("    a retrained model redistributes across what remains. V1 is the")
    print("    precedent — dropping 2.2% of gain changed the FP rate by none.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
