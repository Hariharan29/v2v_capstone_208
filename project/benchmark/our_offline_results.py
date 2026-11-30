#!/usr/bin/env python3
"""
our_offline_results.py — our own measured offline results, V0 and V1
=====================================================================
BUILD_PLAN H.41. The mirror of paper_reference.py: every number here is OURS,
tagged [M] (measured), transcribed from the training run that produced the
artifacts. One home for transcription, so a comparison can never invent a
result and an error has exactly one place to be fixed.

TWO MODEL VERSIONS, BOTH KEPT:

  V1 — 27 features (25 numeric + 2 categorical). THE DEPLOYED MODEL. The
       artifacts in model/ are V1, the runtime is frozen at V1 (H.39), and
       every runtime number since run1_v9 is V1's.
       Source: **gbt-tcn-v1.log**, verified as the run that produced the
       shipped artifacts — its Stage 1 Test line (acc 0.9437 / P 0.9551 /
       R 0.7172 / F1 0.8192 / AUC 0.9283) matches model/stage1_metrics_*.json
       exactly, and its threshold 0.9681 matches the shipped one.

THE OPERATING POINT THESE NUMBERS ARE AT (H.93). Every value in this module is
computed at Stage 1's CALIBRATED threshold **0.9681** — confirmed from
`model/combined_pipeline_metrics_*.json`, which records
`stage1_threshold_used = 0.9680881389992032`.

**Every RUNTIME number in FINDINGS 20-23 is at 0.9950 instead**, set via
`IDS_STAGE1_THRESHOLD`. The two are different operating points on the same
model, so an offline F1 and a runtime detection rate are NOT two measurements
of one quantity. State which one any figure comes from — the CaTch comparison,
which is this project's headline, is entirely OFFLINE and therefore at 0.9681.
  V0 — 33 features. The 2026-08-04 contract, superseded. Kept because H.35's
       controlled comparison rests on it and because most of the captured
       Docker runs (run1_v8..run3_v8) were measured on it. Source: gbt-tcn.log.

WHICH V1 EXECUTION — this cost a wrong published number once (H.42)
-------------------------------------------------------------------
ONE notebook, TWO executions. `gbt-tcn_v1.ipynb` IS the training file that
produced the current model and every artifact in model/ — its code contains the
complete pipeline including section 8b (the relational Sybil classifier).

What differs is which EXECUTION each file records:

  gbt-tcn-v1.log     the console log of the COMPLETE run of that notebook.
                     16-way, macro F1 0.7782, section 8b ran. Stage 1 Test and
                     the 0.9681 threshold match model/ exactly.
                     ^^ TRANSCRIBE FROM HERE.
  the .ipynb's       leftovers from an EARLIER, PARTIAL execution: only 8 of
  stored outputs     13 code cells carry output, execution counts skip 6,
                     'section 8b' never appears, and the Stage 1 Test figures
                     (0.9461 / 0.9693 / 0.7199 / 0.8262 / 0.9300) do not match
                     the shipped artifacts.

H.41 transcribed the notebook's STORED OUTPUTS and concluded that V0 (16-way)
and V1 (15-way) were not comparable, and that the real gain was +0.80 pp. Both
halves were wrong. The deployed V1 run is 16-way and includes
`trafficCongestionSybil`, exactly as V0 does.

    V0 macro F1 (16 classes)   0.7689   (log reports 0.7688)
    V1 macro F1 (16 classes)   0.7782
    delta                      +0.93 pp, like for like, no caveat needed

The guard kept here: **a notebook's saved outputs are not a record of the
deployed run — verify against the shipped artifacts before transcribing.**
Saved cells can predate the run that actually produced model/.
`like_for_like_macro_f1()` returns a straight 16-vs-16 comparison and still
exists so a future model evaluated over a different class list cannot be
compared naively.
"""
from __future__ import annotations

# ── Per-class combined-pipeline results on the held-out Test split ───────────
# (precision, recall, f1, support). Combined = Stage 1 gate THEN Stage 2
# naming, so a class fails here if EITHER stage fails.
V1_PER_CLASS = {
    "Benign":                     (0.958, 0.995, 0.976, 578792),
    "accelerationMultiplication": (0.978, 0.808, 0.885, 3021),
    "constantPositionOffset":     (0.916, 0.726, 0.810, 7865),
    "constantSpeedOffset":        (0.917, 0.835, 0.874, 7675),
    "dataReplay":                 (0.960, 0.792, 0.868, 7850),
    "dosAttack":                  (1.000, 0.999, 0.999, 20859),
    "feignedBraking":             (0.935, 0.832, 0.881, 2459),
    "positionMirroring":          (0.597, 0.100, 0.172, 8046),
    "randomPositionOffset":       (0.999, 0.999, 0.999, 7891),
    "randomSpeedOffset":          (0.999, 0.975, 0.987, 8541),
    "reversedHeading":            (0.999, 0.993, 0.996, 6121),
    "suddenConstantSpeed":        (0.749, 0.468, 0.576, 1113),
    "suddenStop":                 (0.815, 0.882, 0.847, 4556),
    "timeDelayAttack":            (0.001, 0.000, 0.000, 7894),
    "zeroSpeedReport":            (0.945, 0.968, 0.957, 6217),
    # STAGE-1-ONLY at runtime, but NAMED offline by the relational Sybil
    # classifier (section 8b). Present in BOTH V0 and V1 combined evals, which
    # is why both are 16-way metrics. See class_taxonomy.STAGE1_ONLY_CLASSES.
    "trafficCongestionSybil":     (0.964, 0.462, 0.624, 8000),
}

V0_PER_CLASS = {
    "Benign":                     (0.958, 0.996, 0.977, 578792),
    "accelerationMultiplication": (0.974, 0.821, 0.891, 3021),
    "constantPositionOffset":     (0.926, 0.716, 0.808, 7865),
    "constantSpeedOffset":        (0.895, 0.802, 0.846, 7675),
    "dataReplay":                 (0.952, 0.808, 0.874, 7850),
    "dosAttack":                  (1.000, 0.991, 0.995, 20859),
    "feignedBraking":             (0.929, 0.846, 0.886, 2459),
    "positionMirroring":          (0.577, 0.104, 0.177, 8046),
    "randomPositionOffset":       (0.999, 0.999, 0.999, 7891),
    "randomSpeedOffset":          (0.999, 0.975, 0.987, 8541),
    "reversedHeading":            (0.998, 0.993, 0.996, 6121),
    "suddenConstantSpeed":        (0.367, 0.488, 0.419, 1113),
    "suddenStop":                 (0.875, 0.956, 0.914, 4556),
    "timeDelayAttack":            (0.006, 0.000, 0.000, 7894),
    "zeroSpeedReport":            (0.934, 0.848, 0.889, 6217),
    # Named offline by the relational Sybil classifier (section 8b), which
    # BOTH runs executed. Stage-1-only at runtime — see
    # class_taxonomy.STAGE1_ONLY_CLASSES.
    "trafficCongestionSybil":     (0.971, 0.482, 0.644, 8000),
}

# ── Headline figures, exactly as each run reported them ──────────────────────
V1 = {
    "feature_set": "v1 (27 = 25 numeric + 2 categorical)",
    "deployed": True,
    "source": "gbt-tcn_v1.ipynb, complete run — recorded in gbt-tcn-v1.log",
    "stage1": {"accuracy": 0.9437, "precision": 0.9551, "recall": 0.7172,
               "f1": 0.8192, "auc": 0.9283},
    # Identical to the shipped artifact — which is how the COMPLETE execution
    # was identified. The notebook's stale saved outputs report
    # acc 0.9461 / P 0.9693 / R 0.7199 / F1 0.8262 / AUC 0.9300 and do not
    # match, so those cells are not a record of the deployed run.
    "stage1_shipped_artifact": {"accuracy": 0.9437, "precision": 0.9551,
                                "recall": 0.7172, "f1": 0.8192, "auc": 0.9283,
                                "n": 4600344},
    "stage2": {"accuracy": 0.9219, "macro_f1": 0.8967, "weighted_f1": 0.9214},
    "combined": {"accuracy": 0.9563, "macro_f1": 0.7782, "weighted_f1": 0.9458,
                 "n_classes": 16},
    "calibrated_threshold": 0.9681,
}

V0 = {
    "feature_set": "v0 (33 = 31 numeric + 2 categorical)",
    "deployed": False,
    "source": "gbt-tcn.log (2026-08-04 full 4-scenario run)",
    "stage1": {"accuracy": 0.9459, "precision": 0.9611, "recall": 0.7252,
               "f1": 0.8266, "auc": 0.9273},
    "stage2": {"accuracy": 0.9128, "macro_f1": 0.8766, "weighted_f1": 0.9134},
    "combined": {"accuracy": 0.9564, "macro_f1": 0.7688, "weighted_f1": 0.9459,
                 "n_classes": 16},
    "calibrated_threshold": 0.9635,
}

# Classes present in BOTH evaluations. Any V0-vs-V1 comparison must use this.
COMMON_CLASSES = tuple(sorted(set(V1_PER_CLASS) & set(V0_PER_CLASS)))
V0_ONLY_CLASSES = tuple(sorted(set(V0_PER_CLASS) - set(V1_PER_CLASS)))
# Both directions, so a future version evaluated over a LARGER class list is
# caught too — H.42 was only noticed because the counts differed at all.
V1_ONLY_CLASSES = tuple(sorted(set(V1_PER_CLASS) - set(V0_PER_CLASS)))


def like_for_like_macro_f1():
    """Macro F1 for both versions over the classes they SHARE.

    Returns (v0_macro, v1_macro, delta). Both shipped runs are 16-way, so this
    currently equals the published difference (+0.93 pp). It is kept as the
    sanctioned entry point precisely so that a future model evaluated over a
    different class list cannot be compared naively — the H.42 mistake.
    """
    v0 = sum(V0_PER_CLASS[c][2] for c in COMMON_CLASSES) / len(COMMON_CLASSES)
    v1 = sum(V1_PER_CLASS[c][2] for c in COMMON_CLASSES) / len(COMMON_CLASSES)
    return v0, v1, v1 - v0


def per_class_delta():
    """Per-class F1 change V0 -> V1 over the shared classes, worst first."""
    return sorted(((c, V0_PER_CLASS[c][2], V1_PER_CLASS[c][2],
                    V1_PER_CLASS[c][2] - V0_PER_CLASS[c][2])
                   for c in COMMON_CLASSES), key=lambda r: r[3])
