#!/usr/bin/env python3
"""
test_phase22_family_logging.py — BUILD_PLAN H.38
=================================================
The vehicle now logs the behavioural FAMILY and a family-level confidence
alongside the exact subtype:

    [IDS] sender=attacker_01 class='constantSpeedOffset' stage1_prob=0.9972
          stage2_conf=0.4131 family='SpeedFalsification' family_conf=0.9402

Why it matters: exact naming is ~80% and family naming ~93% on the same
predictions, and the gap is not noise — `suddenConstantSpeed` is named
correctly 0% of the time and placed in the right family 90% of the time. The
model reliably identifies WHAT KIND of attack this is while being unreliable
about which subtype. Logging both makes that visible per message instead of
only in post-hoc analysis.

FAMILY CONFIDENCE IS NOT THE WINNER'S PROBABILITY. It is the SUM of the Stage 2
softmax over every class in the winner's family — the model's actual belief in
the family. That is why it can read "41% constantSpeedOffset, 94% speed
falsification" on one line, and why it is always >= the exact confidence.

This file pins:
  [1] the family map is total, derived, and falls back rather than raising
  [2] family confidence == summed softmax, and >= exact confidence
  [3] the log lines APPEND, so pre-H.38 regexes still match
  [4] both log formats parse, and family accuracy >= exact accuracy
  [5] a short window yields family 'unknown' — never a guess

Run: python3 tests/test_phase22_family_logging.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def main():
    from common.class_taxonomy import (ATTACK_FAMILY, FAMILY_NAMES, N_FAMILIES,
                                       CLASS_NAMES, STAGE2_CLASS_NAMES,
                                       family_of, UNKNOWN_FAMILY)

    print("=" * 70)
    print("Phase 22 — family name + family confidence on the console (H.38)")
    print("=" * 70)

    # ── [1] The map ─────────────────────────────────────────────────────────
    print("\n[1] The family map is total and derived")
    check(f"{N_FAMILIES} attack families: {FAMILY_NAMES}",
          N_FAMILIES == 5 and len(FAMILY_NAMES) == 5)
    check("every class in the taxonomy has a family",
          all(c in ATTACK_FAMILY for c in CLASS_NAMES))
    check("every Stage 2 output class has a family (these are what gets logged)",
          all(family_of(c) != UNKNOWN_FAMILY for c in STAGE2_CLASS_NAMES),
          f"{[c for c in STAGE2_CLASS_NAMES if family_of(c) == UNKNOWN_FAMILY]}")
    check("an unknown subtype falls back instead of raising — a verdict must "
          "never be lost because its family could not be resolved",
          family_of("unknown") == UNKNOWN_FAMILY)

    # ── [2] Family confidence == summed softmax ─────────────────────────────
    # Reproduces the computation in ids_inference._run_stage2 against a
    # hand-built probability vector, so the property is pinned independently of
    # a trained model being present.
    print("\n[2] Family confidence is the SUMMED softmax, not the winner's own")
    probs = np.zeros(len(STAGE2_CLASS_NAMES))
    speed = [i for i, c in enumerate(STAGE2_CLASS_NAMES)
             if family_of(c) == "SpeedFalsification"]
    other = [i for i in range(len(STAGE2_CLASS_NAMES)) if i not in speed]
    # Deliberately diffuse WITHIN the speed family: no single class wins
    # outright, but the family does — the case the whole feature exists for.
    probs[speed[0]] = 0.40
    for i in speed[1:]:
        probs[i] = 0.50 / len(speed[1:])
    for i in other:
        probs[i] = 0.10 / len(other)
    probs = probs / probs.sum()

    idx = int(np.argmax(probs))
    exact_conf = float(probs[idx])
    fam = family_of(STAGE2_CLASS_NAMES[idx])
    fam_conf = float(sum(p for k, p in enumerate(probs)
                         if ATTACK_FAMILY.get(STAGE2_CLASS_NAMES[k]) == fam))

    check("winner is in SpeedFalsification", fam == "SpeedFalsification")
    check(f"family confidence ({fam_conf:.3f}) >= exact confidence "
          f"({exact_conf:.3f})", fam_conf >= exact_conf - 1e-12)
    check("family confidence is meaningfully HIGHER when probability is spread "
          "across the family — this is the case the feature exists for",
          fam_conf > exact_conf + 0.2, f"{fam_conf:.3f} vs {exact_conf:.3f}")
    check("family confidence never exceeds 1.0", fam_conf <= 1.0 + 1e-9)
    total = sum(float(sum(p for k, p in enumerate(probs)
                          if ATTACK_FAMILY.get(STAGE2_CLASS_NAMES[k]) == f))
                for f in FAMILY_NAMES)
    check("summing every family's confidence recovers the full softmax mass",
          abs(total - 1.0) < 1e-9, f"{total}")

    # ── [3] Log format is APPEND-only ───────────────────────────────────────
    print("\n[3] The log lines APPEND — pre-H.38 regexes still match")
    ids_src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    veh_src = (ROOT / "vehicle" / "vehicle.py").read_text(encoding="utf-8")
    check("[IDS] line keeps class then stage1_prob then stage2_conf, in order",
          "class={class_name!r} " in ids_src
          and "stage1_prob={stage1_prob:.4f} stage2_conf=" in ids_src)
    check("[IDS] line appends family + family_conf AFTER them",
          "family={family!r} family_conf={family_confidence:.4f}" in ids_src)
    check("ATTACK CLASS line keeps class/conf/stage/is_confident in order",
          "class={result.class_name!r} conf={result.confidence:.3f} " in veh_src
          and "stage={result.stage} is_confident={result.is_confident}" in veh_src)
    check("ATTACK CLASS line appends family + family_conf AFTER them",
          "family={result.family!r} family_conf={result.family_confidence:.3f}"
          in veh_src)

    # ── [4] Both formats parse; family accuracy >= exact ────────────────────
    print("\n[4] Analysers read old AND new logs")
    from analyse_sweep import RE_V_NAMED, RE_V_FAMILY, analyse
    OLD = ("[IDS] sender=attacker_01 class='feignedBraking' "
           "stage1_prob=1.0000 stage2_conf=1.0000")
    NEW = ("[IDS] sender=attacker_01 class='feignedBraking' "
           "stage1_prob=1.0000 stage2_conf=0.4131 "
           "family='SpeedFalsification' family_conf=0.9402")
    check("pre-H.38 line still matches the verdict regex, unchanged",
          RE_V_NAMED.search(OLD) is not None
          and RE_V_NAMED.search(OLD).group(2) == "feignedBraking")
    check("pre-H.38 line yields NO family (not a wrong one)",
          RE_V_FAMILY.search(OLD) is None)
    check("post-H.38 line matches the SAME verdict regex",
          RE_V_NAMED.search(NEW) is not None
          and RE_V_NAMED.search(NEW).group(2) == "feignedBraking")
    fm = RE_V_FAMILY.search(NEW)
    check("post-H.38 line yields family and family_conf",
          fm is not None and fm.group(1) == "SpeedFalsification"
          and abs(float(fm.group(2)) - 0.9402) < 1e-9)

    log = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[vehicle_02] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'feignedBraking' replay for 10 messages",
        NEW, NEW,
        # Wrong subtype, RIGHT family — the case family reporting exists for.
        "[IDS] sender=attacker_01 class='constantSpeedOffset' stage1_prob=0.99 "
        "stage2_conf=0.40 family='SpeedFalsification' family_conf=0.88",
        # Wrong subtype AND wrong family.
        "[IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99 "
        "stage2_conf=0.90 family='DoS_Sybil' family_conf=0.91",
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s"])
    e = analyse(log)["per_class_detection"]["feignedBraking"]
    check("exact naming 2/4 = 50%", abs(e["naming_accuracy"] - 0.50) < 1e-9,
          f"{e['naming_accuracy']}")
    check("family naming 3/4 = 75% — the extra one is the right family with "
          "the wrong subtype", abs(e["family_accuracy"] - 0.75) < 1e-9,
          f"{e['family_accuracy']}")
    check("family accuracy >= exact accuracy, always",
          e["family_accuracy"] >= e["naming_accuracy"])
    check("mean family confidence reported",
          e["mean_family_confidence"] is not None
          and 0.0 < e["mean_family_confidence"] <= 1.0)

    old_only = analyse("\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'feignedBraking' replay for 10 messages",
        OLD,
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s"]))
    oe = old_only["per_class_detection"]["feignedBraking"]
    check("a pre-H.38 log reports family accuracy as None, NOT 0% — "
          "'not logged' and 'always wrong' must not look the same",
          oe["family_accuracy"] is None and oe["naming_accuracy"] == 1.0)

    # ── [5] Short window -> family 'unknown' ────────────────────────────────
    print("\n[5] A short window yields family 'unknown', never a guess")
    check("ids_inference sets UNKNOWN_FAMILY on the short-window path",
          "family=UNKNOWN_FAMILY" in ids_src)
    check("...and Benign uses its own family, not an attack family",
          'family=family_of(class_name)' in ids_src)

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
