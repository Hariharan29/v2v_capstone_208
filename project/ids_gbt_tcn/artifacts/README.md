# GBT+TCN artifacts

**This folder is intentionally empty of model files.**

Local artifacts were removed during the 2026-08-02 cleanup. They were
`highway_2`-only outputs from several different local validation runs with
different settings (mixed naming conventions, mixed tree counts), and were
superseded by the full four-scenario Kaggle run. Keeping them risked
someone reading stale `highway_2` numbers as the project's results.

## Where the real artifacts come from

Training runs on Kaggle (`project/ids_training_gbt_tcn.ipynb`), which writes
to `/kaggle/working/artifacts/`. Download that folder from the completed
Kaggle run and drop its contents here:

| File | Purpose |
|---|---|
| `stage1_gbt_<scenarios>.joblib` | Stage 1 GBT, full sklearn wrapper (notebook/analysis use) |
| `stage1_gbt_<scenarios>.txt` | Stage 1 GBT, **native LightGBM format — this is the deployment artifact** (version-stable, portable; `.joblib` is a pickle and is brittle across library upgrades) |
| `stage1_feature_cols_<scenarios>.json` | Exact feature column order the model expects |
| `stage1_metrics_<scenarios>.json` | Train/Val/Test metrics + the calibrated threshold |
| `stage2_tcn_<scenarios>.pt` | Stage 2 TCN `state_dict` |
| `stage2_classes_<scenarios>.json` | Class order matching the TCN's output indices |
| `stage2_scaler_<scenarios>.npz` | Train-set mean/std for numeric standardisation |
| `stage2_metrics_<scenarios>.json` | Per-class metrics, confusion matrix, training history |
| `combined_pipeline_metrics_<scenarios>_Test.json` | End-to-end composed metrics |
| `plot_*.png` | Confusion matrices, per-class F1, TCN curves, GBT importance |

The two Stage 1 formats were verified bit-identical (max |Δ| = 0.0 across
20,000 rows, identical threshold decisions) — see BUILD_PLAN.md Part D.

## Reading the numbers

**`BUILD_PLAN.md` Part D is the authoritative record of results**, including
the caveats that matter:
- Test is a **separate geographic area** by dataset design, so Test is the
  only honest number — Validation is optimistic, and during tuning two
  configs with *higher* Validation F1 scored substantially *worse* on Test.
- Reported metrics are **scenario-balanced, not message-weighted** (the
  per-chunk row cap over-weights small scenarios ~31x). Label them as such.
- `trafficCongestionSybil` is absent from Stage 2 by construction — every
  phantom identity sends exactly one message, so no window can exist.
- `timeDelayAttack` and `positionMirroring` are the weakest classes
  end-to-end; both are Stage 1 recall failures, not Stage 2 failures.
