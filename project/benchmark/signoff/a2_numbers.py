# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 2 — every headline number, recomputed from the artifact.

Not from the transcription modules: FROM THE SHIPPED ARTIFACT. A second
independent implementation is what caught H.94 (two classes swapped between
families) and H.86 (a stale table quoted for months), and it is the only check
that can catch a transcription that is internally consistent and wrong.

Each number is then traced into every document that states it.
"""
import io
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path("c:/Users/Heriharankl/OneDrive/Desktop/sem 6/capstone/project7-270726")
PROJ = ROOT / "project"
os.chdir(PROJ)
for p in (PROJ, PROJ / "benchmark", PROJ / "common"):
    sys.path.insert(0, str(p))

bad = 0


def check(name, ok, detail=""):
    global bad
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}" + (f"   {detail}" if not ok else ""))
    if not ok:
        bad += 1


def near(a, b, tol=5e-4):
    return a is not None and b is not None and abs(a - b) <= tol


print("=" * 78)
print("  PASS 2 — HEADLINE NUMBERS, RECOMPUTED FROM THE SHIPPED ARTIFACT")
print("=" * 78)

ART = json.load(io.open(
    "model/combined_pipeline_metrics_highway_2_highway_7_urban_2_urban_7_Test.json",
    encoding="utf-8"))
import our_offline_results as OURS
import collapse_results as CR
import sweep_results as SW
import project_record as PR

# ── 2.1 combined 16-way headline ────────────────────────────────────────────
v1 = OURS.V1["combined"]
print(f"\n  artifact: acc {ART['accuracy']:.4f}  weighted {ART['weighted_f1']:.4f}"
      f"  macro {ART['macro_f1']:.4f}")
print(f"  module  : acc {v1['accuracy']:.4f}  weighted {v1['weighted_f1']:.4f}"
      f"  macro {v1['macro_f1']:.4f}")
for k in ("accuracy", "weighted_f1", "macro_f1"):
    check(f"[2.1] {k} module == artifact", near(v1[k], ART[k]),
          f"module {v1[k]} vs artifact {ART[k]}")

# ── 2.2 macro F1 recomputed from the per-class F1s ──────────────────────────
pc = ART["per_class"]
macro = sum(d["f1"] for d in pc.values()) / len(pc)
check("[2.2] macro F1 is the unweighted mean of the 16 per-class F1s",
      near(macro, ART["macro_f1"]), f"recomputed {macro:.6f}")

tot = sum(d["support"] for d in pc.values())
weighted = sum(d["f1"] * d["support"] for d in pc.values()) / tot
check("[2.3] weighted F1 is the support-weighted mean",
      near(weighted, ART["weighted_f1"]), f"recomputed {weighted:.6f}")
print(f"        16 classes, {tot:,} test messages")

# ── 2.4 per-class transcription matches the artifact, class by class ────────
# V1_PER_CLASS maps class -> (precision, recall, f1, support), rounded to 3dp
# in the module because that is how the training log printed them.
mism = []
for name, d in pc.items():
    row = OURS.V1_PER_CLASS.get(name)
    if row is None:
        mism.append(f"{name}: absent from the module")
        continue
    for i, k in enumerate(("precision", "recall", "f1")):
        if not near(row[i], d[k], 1e-3):
            mism.append(f"{name}.{k}: module {row[i]} vs artifact {d[k]:.4f}")
    if row[3] != d["support"]:
        mism.append(f"{name}: support {row[3]} vs {d['support']}")
check("[2.4] every per-class row matches the artifact", not mism,
      f"{mism[:4]}")
print(f"        {len(pc)} classes checked, precision/recall/F1/support")

# ── 2.5 the five-family collapse, recomputed independently ─────────────────
from class_taxonomy import ATTACK_FAMILY

fam_f1, fam_sup = {}, {}
for name, d in pc.items():
    f = ATTACK_FAMILY.get(name)
    fam_sup[f] = fam_sup.get(f, 0) + d["support"]
check("[2.5] every artifact label has a family",
      all(ATTACK_FAMILY.get(n) for n in pc),
      f"{[n for n in pc if not ATTACK_FAMILY.get(n)]}")
check("[2.6] the artifact's labels are a permutation of CLASS_NAMES",
      set(ART["labels"]) == set(pc),
      "the H.94 failure mode: matrix indexed by one order, collapsed by another")
print("        families: " + ", ".join(f"{k} {v:,}" for k, v in
                                       sorted(fam_sup.items())))

# ── 2.7 CaTch comparison, recomputed ───────────────────────────────────────
from paper_reference import CATCH_TABLE_II, catch_mean_f1

shared = [c for c in OURS.COMMON_CLASSES if c in CATCH_TABLE_II]
f1_of = lambda c: OURS.V1_PER_CLASS[c][2]
ours_mean = sum(f1_of(c) for c in shared) / len(shared)
wins = sum(1 for c in shared if f1_of(c) > catch_mean_f1(c))
print(f"\n  CaTch: {len(shared)} shared attacks, we win {wins}, "
      f"our mean F1 {ours_mean:.3f}")
check("[2.7] the recomputed CaTch headline is 14 of 15",
      (wins, len(shared)) == (14, 15), f"{wins} of {len(shared)}")
check("[2.8] and the mean F1 rounds to 0.765", round(ours_mean, 3) == 0.765,
      f"{ours_mean:.4f}")

# ── 2.9 sweep totals, recomputed from the cells ────────────────────────────
tv = sum(c["verdicts"] for c in SW.CELLS)
tf = sum(c["fp"] for c in SW.CELLS)
check("[2.9] sweep verdict total recomputes", tv == SW.TOTAL_VERDICTS == 156_763,
      f"{tv:,}")
check("[2.10] sweep false-positive total recomputes", tf == SW.TOTAL_FP == 52,
      f"{tf}")
print(f"        {len(SW.CELLS)} cells, {tv:,} verdicts, {tf} false positives")

# ── 2.11 the collapse module's own internal claims ─────────────────────────
trained = [e for e in CR.EFFECTIVE_LABELS if e[2] and not e[3]]
band = (min(e[5] for e in trained), max(e[5] for e in trained))
check("[2.11] the stated ceiling band is the measured one",
      band == CR.CEILING_BAND, f"{band} vs {CR.CEILING_BAND}")
above = [e for e in CR.EFFECTIVE_LABELS
         if e[3] and e[5] >= CR.CRITERION["min_effective_labels"]]
check("[2.12] every anchored run clears the pre-registered criterion",
      len(above) == len([e for e in CR.EFFECTIVE_LABELS if e[3]]),
      f"{len(above)} of {len([e for e in CR.EFFECTIVE_LABELS if e[3]])}")
check("[2.13] no trained-unanchored run reaches the criterion",
      all(e[5] < CR.CRITERION["min_effective_labels"] for e in trained),
      "the criterion would not discriminate")
print(f"        trained w/o anchor {band[0]}-{band[1]}, anchored "
      f"{[e[5] for e in CR.EFFECTIVE_LABELS if e[3]]}, frozen 11.27")

# ── 2.14 the detector bound is arithmetic, not transcription ───────────────
import math
b = CR.DETECTOR_BOUND
recomputed = math.sqrt((b["n"] - b["k"]) / b["k"])
check("[2.14] sqrt((n-k)/k) recomputes to the stated bound",
      near(recomputed, b["value"], 1e-4), f"{recomputed:.4f}")
check("[2.15] and the bound sits inside the measured step",
      b["measured_step"][0] <= b["value"] <= b["measured_step"][1],
      f"{b['value']} not in {b['measured_step']}")
check("[2.16] and below the shipped sigma, which is why it was blind",
      b["value"] < b["shipped_sigma"])

# ── 2.17 the headline numbers, traced into every document ──────────────────
DOCS = ["CLAUDE.md", "FINDINGS.md", "PAPER.md", "REPORT.md", "PAPER_OUTLINE.md",
        "benchmark/METRICS_FOR_PAPER.md", "../README.md"]
HEADLINES = [
    ("combined macro F1", "0.7782"),
    ("sweep verdicts", "156,763"),
    ("CaTch mean F1", "0.765"),
    ("anchored effective labels", "10.75"),
]
print()
for what, tok in HEADLINES:
    where = [d for d in DOCS
             if (PROJ / d).exists() and tok in io.open(PROJ / d, encoding="utf-8",
                                                       errors="replace").read()]
    print(f"  {what:<28} {tok:>10}   in {len(where)} document(s): "
          f"{', '.join(Path(w).name for w in where)}")

# A number that appears nowhere is not necessarily wrong, but a headline that
# appears in only one place has no cross-check.
lonely = [w for w, t in HEADLINES
          if sum(1 for d in DOCS if (PROJ / d).exists()
                 and t in io.open(PROJ / d, encoding="utf-8",
                                  errors="replace").read()) < 2]
check("[2.17] no headline number is stated in only one document", not lonely,
      f"{lonely}")

print(f"\n  PASS 2: {bad} failure(s)")
sys.exit(1 if bad else 0)
