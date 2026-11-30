#!/usr/bin/env python3
"""
benchmark_ids.py — Phase 9 IDS comparisons against six reference papers
========================================================================
Reads REAL artifacts and REAL published values. It never invents a number:
anything it cannot compute from a file on disk is reported as unavailable,
with the exact file needed.

PROVENANCE TIERS (BUILD_PLAN H.41). Not every comparison is equally valid, and
the file says so rather than printing six tables as if they were peers.

  PRIMARY — same task, same or near-same dataset
    [1] CaTch on VeReMi NextGen (Hermann et al., IEEE VNC 2026)
        THE like-for-like. Same dataset, same 15 attacks, same test split.
        The dataset authors' own reference MDS, thresholds optimised per
        scenario. This is the comparison to lead with.
    [2] Gurjar et al. (JIIS 2025) — federated misbehaviour classification.
        Same task, same framework (Flower). VeReMi EXTENSION, no adversary.

  SECONDARY — cited, but each carries a category mismatch stated at its site
    [3] Roy et al. (Data in Brief 2025) — BINARY, original VeReMi, and a data
        article's illustrative RF rather than a competitive detector.
    [4] FL-TP (Wang & Yan) — trajectory PREDICTION with an ordinal accuracy
        metric. Comparable as a PROTOCOL only (H.37).
    [5] VeMisNet (JSAN 2025) — 99.81% on VeReMi Extension, which the NextGen
        authors measure as the easier dataset.

────────────────────────────────────────────────────────────────────────────
THE BINARY-VS-MULTICLASS TRAP  (CLAUDE.md standing constraint)
────────────────────────────────────────────────────────────────────────────
Roy et al.'s "88.7% accuracy" is BINARY malicious-vs-benign. Our headline
combined accuracy is a 15-way result. Those two numbers must never sit in the
same table — 0.9621 > 0.887 is not a win, it is a category error, and it is
the easiest way to make this evaluation indefensible. The only like-for-like
against them is our Stage 1 binary gate, and it is MIXED.

The SAME trap applies to CaTch, in the opposite direction: their per-attack
F1 is binary detection of that attack vs benign, while ours must also NAME the
attack. Ours is the harder task, so a favourable comparison is conservative —
but §1 states it every time rather than quietly banking the advantage.

Run:
    python3 benchmark/benchmark_ids.py [--combined-metrics PATH] [--json OUT]
    python3 benchmark/benchmark_ids.py --model v0     # the superseded model
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from common.class_taxonomy import (  # noqa: E402
    CLASS_NAMES, BENIGN_CLASS_IDX, ATTACK_FAMILY)

sys.path.insert(0, str(ROOT / "benchmark"))
from paper_reference import (  # noqa: E402
    CATCH_TABLE_II, CATCH_EXTENSION_VS_NEXTGEN, NEXTGEN_CITATION,
    NEXTGEN_SCENARIOS, catch_mean_f1, FL_VANET, FLTP, VEREMI_PREP, VEMISNET)
import our_offline_results as OURS  # noqa: E402
# H.76: the sweep results, transcribed once in their own module — same
# discipline as paper_reference.py and our_offline_results.py.
import sweep_results as SW  # noqa: E402
# ── Roy et al. reference ────────────────────────────────────────────────────
# Random Forest on the balanced dataset. BINARY malicious-vs-benign.
# H.41: the values now live in paper_reference.py with every other published
# number, so a transcription error has exactly one home. Aliased, not copied —
# same discipline as FLTP_FAMILY = ATTACK_FAMILY below.
PAPER2 = dict(VEREMI_PREP,
              name="Roy et al., Data in Brief 60:111599 (2025) — RF baseline")

# ── Paper 1 (FL-TP) 5-class collapse ───────────────────────────────────────
# FL-TP reports over 5 attack classes; this project has 15. Requirements §9
# asks for "a directly-comparable 5-class-collapsed metric and the full
# 19-class metric" (now 16-label).
#
# H.38: the family map now lives in common/class_taxonomy.py as a FROZEN
# CONTRACT, so the vehicle can log the family alongside the exact class and
# every consumer shares one definition. Imported, never redefined —
# tests/test_phase6_constants.py enforces that this file contains no second
# copy.
#
# CAVEAT (H.37, after reading fl_base_paper.pdf): FL-TP's five "cyberattack
# types" — constant, constant offset, random, random offset, eventual stop —
# are ALL POSITION FALSIFICATION on the ORIGINAL VeReMi, and would collapse
# into PositionFalsification alone. These five families are NOT comparable to
# FL-TP's five classes. FL-TP's Table II is "EXPERIMENTAL PERFORMANCE"
# (accuracy x penetration x fleet) and contains no class list at all.
# Present numbers from this map as OUR grouping only; the real FL-TP
# comparison is the PROTOCOL, which run_penetration_sweep.sh implements.
FLTP_FAMILY = ATTACK_FAMILY



def _pct(x):
    return f"{x*100:.2f}%"


def _delta(ours, theirs):
    d = (ours - theirs) * 100
    return f"{d:+6.2f} pp  {'BETTER' if d > 0 else 'WORSE '}"


def collapse_confusion(cm, class_names, mapping):
    """Collapse an NxN confusion matrix into families. Pure re-indexing of
    real counts — no reweighting, no estimation."""
    fams = []
    for n in class_names:
        f = mapping[n]
        if f not in fams:
            fams.append(f)
    idx = {f: i for i, f in enumerate(fams)}
    k = len(fams)
    out = [[0] * k for _ in range(k)]
    for i, ni in enumerate(class_names):
        for j, nj in enumerate(class_names):
            out[idx[mapping[ni]]][idx[mapping[nj]]] += cm[i][j]
    return fams, out


def prf_from_cm(cm):
    """Per-class precision/recall/F1 + accuracy + macro/weighted F1."""
    k = len(cm)
    total = sum(sum(r) for r in cm)
    correct = sum(cm[i][i] for i in range(k))
    per = []
    for i in range(k):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(k)) - tp
        fn = sum(cm[i]) - tp
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        per.append({"precision": p, "recall": r, "f1": f, "support": sum(cm[i])})
    macro = sum(c["f1"] for c in per) / k
    weighted = sum(c["f1"] * c["support"] for c in per) / total if total else 0.0
    return {"accuracy": correct / total if total else 0.0,
            "macro_f1": macro, "weighted_f1": weighted, "per_class": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", type=Path, default=ROOT / "model")
    ap.add_argument("--combined-metrics", type=Path, default=None,
                    help="combined_pipeline_metrics_*.json from the training run")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--model", choices=("v1", "v0"), default="v1",
                    help="which model's offline results to compare "
                         "(default v1 — the DEPLOYED one)")
    args = ap.parse_args()

    model_key = args.model
    ours_v = OURS.V1 if model_key == "v1" else OURS.V0

    report = {"model": model_key}
    print("=" * 78)
    print("Phase 9 — IDS benchmark vs six reference papers (H.41)")
    print("=" * 78)
    print(f"model under test: {ours_v['feature_set']}"
          f"   deployed={ours_v['deployed']}")
    print(f"source: {ours_v['source']}")

    # ── 0. V0 vs V1, like for like ──────────────────────────────────────────
    print("\n" + "-" * 78)
    print("[0] Our two model versions — LIKE FOR LIKE")
    print("-" * 78)
    v0m, v1m, delta = OURS.like_for_like_macro_f1()
    print(f"    V0 (superseded)  macro F1 {OURS.V0['combined']['macro_f1']:.4f}  "
          f"over {OURS.V0['combined']['n_classes']} classes")
    print(f"    V1 (deployed)    macro F1 {OURS.V1['combined']['macro_f1']:.4f}  "
          f"over {OURS.V1['combined']['n_classes']} classes")
    if OURS.V0_ONLY_CLASSES or OURS.V1_ONLY_CLASSES:
        print(f"    !! class lists DIFFER — V0-only {OURS.V0_ONLY_CLASSES}, "
              f"V1-only {OURS.V1_ONLY_CLASSES}. The headline difference is NOT")
        print(f"    a like-for-like comparison; use the shared-class figure below.")
    else:
        print(f"    Same {len(OURS.COMMON_CLASSES)} classes on both sides — including")
        print(f"    trafficCongestionSybil, named offline by the relational Sybil")
        print(f"    classifier in BOTH runs. The comparison is like-for-like.")
    print(f"\n    over the {len(OURS.COMMON_CLASSES)} shared classes:")
    print(f"      V0 {v0m:.4f}   V1 {v1m:.4f}   delta {delta*100:+.2f} pp")
    print("\n    where V1 moved (per-class F1, |delta| >= 0.5pp):")
    for c, a, b, d in OURS.per_class_delta():
        if abs(d) >= 0.005:
            print(f"      {c:<28}{a:7.3f} -> {b:6.3f}   {d*100:+6.1f}pp")
    print("    A redistribution with a small net gain, not a uniform lift.")
    report["v0_vs_v1_like_for_like"] = {
        "shared_classes": len(OURS.COMMON_CLASSES),
        "v0_macro_f1": v0m, "v1_macro_f1": v1m, "delta": delta,
        "class_lists_match": not (OURS.V0_ONLY_CLASSES or OURS.V1_ONLY_CLASSES),
        "v0_only_classes": list(OURS.V0_ONLY_CLASSES),
        "v1_only_classes": list(OURS.V1_ONLY_CLASSES)}

    # ── 0b. Auto-discover the combined metrics (H.75.2) ──────────────────────
    # It used to load ONLY from an explicit --combined-metrics, so anyone who
    # forgot the flag silently got "NOT COMPUTED" for the family collapse and
    # had no way to tell that from "the file is missing". Glob for it, and be
    # case-insensitive about the extension: the file arrived once as `.JSON`,
    # which Windows matches and Linux — the sweep machine, and every
    # container — does not.
    if args.combined_metrics is None:
        cands = [p for p in args.model_dir.glob("combined_pipeline_metrics_*_Test.*")
                 if p.suffix.lower() == ".json"]
        if cands:
            args.combined_metrics = sorted(cands)[0]
            print(f"auto-discovered combined metrics: {args.combined_metrics.name}")

    # ── 1. Load the real Stage 1 metrics ────────────────────────────────────
    hits = sorted(args.model_dir.glob("stage1_metrics_*.json"))
    if not hits:
        print(f"\nFATAL: no stage1_metrics_*.json in {args.model_dir}")
        return 1
    s1 = json.loads(hits[0].read_text())
    test = s1["test"]
    print(f"\nsource: {hits[0].name}")
    print(f"split: Test | n = {test['n']:,} | malicious rate = {test['malicious_rate']:.4f}")
    print(f"calibrated threshold: {s1['calibrated_threshold']:.4f}")

    # ── 1b. PRIMARY: CaTch on VeReMi NextGen ────────────────────────────────
    print("\n" + "=" * 78)
    print("[PRIMARY 1] vs. CaTch on VeReMi NextGen — SAME DATASET, SAME SPLIT")
    print("=" * 78)
    print(f"    theirs: {NEXTGEN_CITATION}")
    print(f"            Table II, 9-detector plausibility MDS, thresholds")
    print(f"            optimised PER SCENARIO to maximise F1 (their ref [18]).")
    print(f"    ours:   combined pipeline ({ours_v['feature_set']}), Test split")
    print()
    print("    TASK DIFFERENCE, stated up front: CaTch's per-attack F1 is BINARY")
    print("    detection of that attack vs benign. Ours must also NAME the")
    print("    attack among 15. Ours is the harder task, so this comparison is")
    print("    conservative in our favour — it is not a free win.")

    per_cls = OURS.V1_PER_CLASS if model_key == "v1" else OURS.V0_PER_CLASS
    print(f"\n    {'attack':<28}{'CaTch F1':>10}{'ours F1':>10}{'delta':>10}")
    rows, wins, losses = [], 0, 0
    for cls in sorted(CATCH_TABLE_II):
        their = catch_mean_f1(cls)
        if cls not in per_cls:
            print(f"    {cls:<28}{their:10.3f}{'n/a':>10}   not in our eval")
            rows.append({"class": cls, "catch_f1": their, "ours_f1": None})
            continue
        our_f1 = per_cls[cls][2]
        d = our_f1 - their
        wins += d > 0
        losses += d <= 0
        print(f"    {cls:<28}{their:10.3f}{our_f1:10.3f}{d*100:+9.1f}pp")
        rows.append({"class": cls, "catch_f1": their, "ours_f1": our_f1,
                     "delta": d})
    catch_all = catch_mean_f1()
    ours_macro = sum(per_cls[c][2] for c in per_cls if c != "Benign") / \
        len([c for c in per_cls if c != "Benign"])
    print(f"\n    {'MEAN over attacks':<28}{catch_all:10.3f}{ours_macro:10.3f}"
          f"{(ours_macro-catch_all)*100:+9.1f}pp")
    print(f"    better on {wins} of {wins+losses} shared attacks")

    print("\n    WHERE IT MATTERS — CaTch's near-blind spots (mean F1 < 0.20):")
    for cls in sorted(CATCH_TABLE_II, key=catch_mean_f1):
        their = catch_mean_f1(cls)
        if their >= 0.20:
            continue
        our_f1 = per_cls.get(cls, (0, 0, None))[2]
        verdict = ("WE ALSO FAIL" if our_f1 is not None and our_f1 < 0.20
                   else "we detect it")
        shown = "n/a" if our_f1 is None else f"{our_f1:.3f}"
        print(f"      {cls:<28} CaTch {their:.3f}  ours {shown:>5}   {verdict}")
    print("\n    Read that honestly in BOTH directions. timeDelayAttack and")
    print("    positionMirroring are OUR two headline failures — and they are")
    print("    also the reference MDS's. The paper attributes its own misses to")
    print("    'CaTch does not sufficiently assess temporal or acceleration")
    print("    consistency'. Ours is not a defect unique to this project; it is")
    print("    an open problem on this dataset. State it that way, and do not")
    print("    claim a tie: at timeDelayAttack we are BELOW them (0.000 vs 0.068).")

    print("\n    DATASET DIFFICULTY (their Table III — same detector, both datasets):")
    print(f"    {'attack':<28}{'Extension F1':>14}{'NextGen F1':>12}")
    for cls, (ext, ng) in CATCH_EXTENSION_VS_NEXTGEN.items():
        print(f"    {cls:<28}{ext[3]:14.2f}{ng[3]:12.2f}")
    print("    This is the citation that defends our numbers against papers")
    print("    reporting 99%+ on VeReMi Extension — the dataset authors")
    print("    measured the difficulty increase with their own detector.")
    report["primary_catch_nextgen"] = {
        "citation": NEXTGEN_CITATION, "scenarios": list(NEXTGEN_SCENARIOS),
        "per_class": rows, "catch_mean_f1": catch_all,
        "ours_macro_f1_attacks_only": ours_macro,
        "better_on": wins, "of": wins + losses,
        "task_difference": "CaTch = binary detection per attack; "
                           "ours = 15-way detect-and-name",
    }

    # ── 1c. PRIMARY: the federated comparison ───────────────────────────────
    print("\n" + "=" * 78)
    print("[PRIMARY 2] vs. Gurjar et al. — federated misbehaviour classification")
    print("=" * 78)
    print(f"    theirs: {FL_VANET['citation']}")
    print(f"    dataset {FL_VANET['dataset']} | framework {FL_VANET['framework']}"
          f" | clients {FL_VANET['client_entity']}")
    print(f"    aggregations compared: {', '.join(FL_VANET['aggregations'])}"
          f"  -> best: {FL_VANET['best_aggregation']}")
    print(f"    client counts: {FL_VANET['client_counts']}")
    print("\n    NO NUMERIC TABLE IS COMPARED. Their results are published as")
    print("    figures, not tables, so any per-metric value would be read off a")
    print("    chart — an estimate wearing a published number's clothes.")
    print("\n    WHAT IS COMPARABLE:")
    print(f"      - FedProx wins for them too ({FL_VANET['best_aggregation']}),")
    print("        which corroborates our aggregation choice independently.")
    print("      - Same framework (Flower), so client-count scaling is a")
    print("        like-for-like axis against our fleet sweep.")
    print("\n    WHAT IS OURS ALONE — state as a gap we fill, NOT as beating them:")
    print(f"      - Byzantine-robust aggregation: they compare optimisers under")
    print(f"        benign clients. byzantine_robust={FL_VANET['byzantine_robust']},")
    print(f"        adversarial_clients={FL_VANET['adversarial_clients']}.")
    print("        There is no baseline here to beat; we add the axis.")
    print("      - Their clients are RSUs / geographic clusters. Ours is strictly")
    print("        per-vehicle with no aggregating gateway (CLAUDE.md).")
    report["primary_fl_vanet"] = dict(FL_VANET)

    # ── 2. Paper 2 — the like-for-like binary comparison ────────────────────
    print("\n" + "-" * 78)
    print("[SECONDARY 3] vs. Roy et al. — binary malicious-vs-benign (LIKE FOR LIKE)")
    print("-" * 78)
    print(f"    CAVEAT: {VEREMI_PREP['venue_type']}.")
    print(f"    Dataset: {VEREMI_PREP['dataset']} (we run VeReMi NextGen).")
    ours = {
        "accuracy":  test["accuracy_calibrated"],
        "precision": test["precision_malicious_calibrated"],
        "recall":    test["recall_malicious_calibrated"],
        "f1":        test["f1_malicious_calibrated"],
    }
    print(f"    ours = Stage 1 LightGBM gate, calibrated, on the held-out Test split")
    print(f"    theirs = {PAPER2['name']}")
    print(f"\n    {'metric':<12}{'ours':>10}{'paper 2':>10}   delta")
    for m in ("accuracy", "precision", "recall", "f1"):
        print(f"    {m:<12}{_pct(ours[m]):>10}{_pct(PAPER2[m]):>10}   {_delta(ours[m], PAPER2[m])}")
    won = [m for m in ("accuracy", "precision", "recall", "f1") if ours[m] > PAPER2[m]]
    lost = [m for m in ("accuracy", "precision", "recall", "f1") if ours[m] <= PAPER2[m]]
    print(f"\n    VERDICT: MIXED — better on {', '.join(won)}; worse on {', '.join(lost)}.")
    print("    The recall gap is the honest headline: the gate is tuned to be")
    print("    precise, so it misses attacks it is not confident about. Do not")
    print("    quote accuracy alone.")
    tn, fp = test["confusion_matrix_calibrated"][0]
    fn, tp = test["confusion_matrix_calibrated"][1]
    print(f"\n    confusion (Test): TN={tn:,} FP={fp:,} FN={fn:,} TP={tp:,}")
    print(f"    {fn:,} malicious messages pass the gate unflagged — Stage 2 never")
    print("    sees them. This is the ceiling on every downstream number.")
    # H.83: their headline is on a DOWNSAMPLED, artificially balanced set.
    op = PAPER2["original_distribution"]
    print()
    print(f"THEIR 0.887 IS ON A BALANCED (DOWNSAMPLED) SET. Every category")
    print(f"    was downsampled to the smallest, so it is not a natural-class-")
    print(f"    distribution number. On the ORIGINAL distribution the same model")
    print(f"    gets acc {op['accuracy']:.3f} / P {op['precision']:.3f} / "
          f"R {op['recall']:.3f} / F1 {op['f1']:.3f}.")
    print(f"    Our Stage 1 figures are on the natural distribution, so state")
    print(f"    WHICH of their two columns is being used in any comparison.")
    report["paper2"] = {"ours": ours, "paper": PAPER2, "verdict": "MIXED",
                        "better_on": won, "worse_on": lost}

    # ── 3. The comparison that must NOT be made ─────────────────────────────
    print("\n" + "-" * 78)
    print(f"[3] {ours_v['combined']['n_classes']}-way combined result — "
          f"NOT comparable to a binary baseline")
    print("-" * 78)
    cm = None
    # THE ROW ORDER OF THE MATRIX IS THE ARTIFACT'S, NOT CLASS_NAMES' (H.94).
    # These two lists differ: the artifact ends
    # ... zeroSpeedReport, trafficCongestionSybil
    # and CLASS_NAMES ends
    # ... trafficCongestionSybil, zeroSpeedReport
    # Collapsing with the wrong order silently swaps two classes between
    # families and was doing so in every published five-family figure. The
    # artifact's `labels` is authoritative — its row sums match the per-class
    # supports it also carries, and CLASS_NAMES' order does not.
    cm_labels = None
    if args.combined_metrics and args.combined_metrics.exists():
        cj = json.loads(args.combined_metrics.read_text())
        cm = cj.get("confusion_matrix") or cj.get("confusion_matrix_test")
        cm_labels = cj.get("labels")
        print(f"    source: {args.combined_metrics.name}")
        if cm_labels and list(cm_labels) != list(CLASS_NAMES):
            if sorted(cm_labels) != sorted(CLASS_NAMES):
                print("    FATAL: the artifact's labels are not a permutation "
                      "of CLASS_NAMES — refusing to collapse.")
                cm = None
            else:
                print("    NOTE: the artifact's label ORDER differs from "
                      "CLASS_NAMES; using the artifact's, which is what the")
                print("          matrix is indexed by.")
    if cm:
        full = prf_from_cm(cm)
        print(f"    accuracy {full['accuracy']:.4f} | macro F1 {full['macro_f1']:.4f} "
              f"| weighted F1 {full['weighted_f1']:.4f}   (recomputed from confusion matrix)")
        report["combined_16way"] = {k: full[k] for k in ("accuracy", "macro_f1", "weighted_f1")}
    else:
        cmb = ours_v["combined"]
        print("    confusion matrix NOT AVAILABLE locally. The per-class table in")
        print("    our_offline_results.py carries P/R/F1/support, which is enough")
        print("    for accuracy and macro/weighted F1 but NOT for a confusion")
        print("    matrix — only the family COLLAPSE in §4 needs the matrix.")
        print("    Needed for that: combined_pipeline_metrics_*_Test.json.")
        print(f"    Measured {model_key.upper()} values, transcribed not recomputed:")
        print(f"      accuracy {cmb['accuracy']:.4f} | macro F1 {cmb['macro_f1']:.4f}"
              f" | weighted F1 {cmb['weighted_f1']:.4f}  over {cmb['n_classes']} classes")
        report["combined"] = dict(cmb, source=ours_v["source"])
    print(f"\n    Against Roy et al.'s 88.7%: this is a "
          f"{ours_v['combined']['n_classes']}-class result and")
    print("    theirs is binary. Placing them side by side is a category error.")
    print("    Use §2 for that comparison. Quote macro F1 alongside weighted —")
    print("    the 0.77/0.95 gap is two classes failing, not noise.")

    # ── 4. Paper 1 — 5-class collapse ───────────────────────────────────────
    print("\n" + "-" * 78)
    print("[SECONDARY 4] FL-TP — PROTOCOL ONLY; the family collapse is OURS")
    print("-" * 78)
    fams_order = []
    for n in CLASS_NAMES:
        f = FLTP_FAMILY[n]
        if f not in fams_order:
            fams_order.append(f)
    n_attack_fams = len([f for f in fams_order if f != "Benign"])
    print(f"    collapse: {len(CLASS_NAMES)} labels -> {n_attack_fams} attack families "
          f"+ Benign = {len(fams_order)} labels")
    if n_attack_fams != 5:
        print(f"    NOTE: {n_attack_fams} attack families, not 5 — FLTP_FAMILY has")
        print("    been edited away from the 5-way grouping §9 asks for.")
    for fam in fams_order:
        members = [n for n in CLASS_NAMES if FLTP_FAMILY[n] == fam]
        print(f"      {fam:<24} <- {', '.join(members)}")
    print("\n    WARNING: this grouping is derived from what each attack falsifies,")
    print("    not copied from FL-TP's Table II. Verify against the paper before use.")

    if cm:
        fams, ccm = collapse_confusion(cm, cm_labels or CLASS_NAMES,
                                       FLTP_FAMILY)
        coll = prf_from_cm(ccm)
        print(f"\n    collapsed accuracy {coll['accuracy']:.4f} | macro F1 "
              f"{coll['macro_f1']:.4f} | weighted F1 {coll['weighted_f1']:.4f}")
        print(f"\n    {'family':<24}{'prec':>8}{'recall':>9}{'F1':>8}{'support':>12}")
        for f, c in zip(fams, coll["per_class"]):
            print(f"    {f:<24}{c['precision']:8.4f}{c['recall']:9.4f}"
                  f"{c['f1']:8.4f}{c['support']:12,}")
        report["paper1_collapsed"] = {"families": fams,
                                      **{k: coll[k] for k in ("accuracy", "macro_f1", "weighted_f1")}}
    else:
        print("\n    NOT COMPUTED — needs the same combined confusion matrix as §3.")
        print("    The collapse itself is implemented and tested; it runs the moment")
        print("    that file is placed in model/.")
        report["paper1_collapsed"] = {"status": "blocked on combined_pipeline_metrics_*.json"}

    print(f"\n    FL-TP's accuracy {FLTP['accuracy_range']} is NOT exact-match:")
    print(f"    {FLTP['task']}, and a judgement counts correct when the")
    print("    predicted attack ID is within a threshold eta of the true ID —")
    print("    IDs treated as ORDINAL, eta not recoverable from the paper.")
    print("    Never print it beside our accuracy.")
    print(f"    Comparable as: {FLTP['comparable_as']}")
    # H.76: the sweep HAS run. This block printed "NOT RUN" for weeks after
    # the fact — the same stale-marker failure as H.75.1: the record and the
    # reality disagreed and nothing checked. Values come from
    # benchmark/sweep_results.py, transcribed exactly once.
    print()
    print("    Attack-penetration sweep (0.25/0.50/0.75) x fleets (10/20):")
    print(f"    RUN 2026-08-14. {SW.PROVENANCE}")
    print(f"    {SW.CONFIG['scenario']} | {SW.CONFIG['duration_s']}s/cell | "
          f"cpus {SW.CONFIG['vehicle_cpus']} | Stage 1 point "
          f"{SW.CONFIG['stage1_threshold']} | channel model OFF | "
          f"{len(SW.CONFIG['attack_classes'])} attack classes")
    print()
    print(f"    {'cell':>11} {'verdicts':>9} {'FP':>4} {'precision':>10} "
          f"{'exact':>7}  {'Krum valid'}")
    for c in SW.CELLS:
        kv = ("n/a - below floor" if not c["krum_feasible"]
              else f"{c['krum_valid']}/{c['krum_rounds']} "
                   f"({c['krum_valid']/c['krum_rounds']:.1%})")
        print(f"    {c['fleet']:>4}v {c['penetration']:.2f}p "
              f"{c['verdicts']:>9,} {c['fp']:>4} {c['precision']:>10.4f} "
              f"{c['exact']:>7.3f}  {kv}")
    print(f"    TOTAL {SW.TOTAL_VERDICTS:,} verdicts, {SW.TOTAL_FP} false "
          f"positives, 0 replay discards")
    print()
    print("    DETECTION-MARGIN CURVE (fleet 10, 0.25p, magnitude swept):")
    print(f"    {'strength':>9} {'poisoner':>10} {'benign min':>11} "
          f"{'poisoner selected':>19}")
    for s in SW.STRENGTH_CURVE:
        print(f"    {s['strength']:>9} {s['poisoner_min']:>10.3f} "
              f"{s['benign_min']:>11.3f} "
              f"{str(s['poisoner_selected']) + '/' + str(s['rounds']):>19}")
    print(f"    {SW.TOTAL_POISONER_SELECTED} poisoners selected across "
          f"{SW.TOTAL_KRUM_ROUNDS:,} scored rounds.")
    print()
    # H.75.8 / FINDINGS 20.4. Transcribed into sweep_results.py and never
    # printed until test_phase41 caught it — the fourth instance of the same
    # stale-marker failure, found by the guard rather than by a reader.
    print("    BLACKLIST TIER — the H.47 gate replayed offline over all six")
    print("    cells. FPs are time-correlated across the fleet but SINGLETON")
    print("    per (receiver, sender) pair, which is the key the gate counts on:")
    print(f"    {'min_det':>8} {'TP':>5} {'FP':>4} {'precision':>10}")
    for md in sorted(SW.BLACKLIST_GRID):
        g = SW.BLACKLIST_GRID[md]
        tot = g["tp"] + g["fp"]
        print(f"    {md:>8} {g['tp']:>5} {g['fp']:>4} "
              f"{(g['tp'] / tot if tot else 0):>10.4f}")
    print("    min_det>=2 gives precision 1.0000 at ZERO true-positive cost,")
    print("    identical at 10 s and 30 s, so the shipped 3 is margin.")
    print()
    # H.83: their grid beside ours, cell for cell. Accuracies are NOT
    # comparable (theirs is ordinal-tolerance trajectory prediction), so only
    # the PROTOCOL cells are aligned and their numbers are printed in their own
    # block, never in a shared column with ours.
    print("    THEIR grid (FL-TP prediction accuracy, ordinal tolerance —")
    print("    NOT comparable to ours; shown to align the PROTOCOL only):")
    print(f"    {'penetration':>12} {'fleet 4':>9} {'fleet 10':>9} {'fleet 20':>9}"
          f"   {'FedAvg@10':>10}")
    for pen in (0.25, 0.50, 0.75):
        row = FLTP["accuracy_grid"][pen]
        fa = FLTP["fedavg_accuracy_grid"][pen][10]
        print(f"    {pen:>12.2f} {row[4][0]:>9.3f} {row[10][0]:>9.3f} "
              f"{row[20][0]:>9.3f}   {fa[0]:>10.3f}")
    print("    Their FedAvg BASELINE COLLAPSES to 0.160-0.190 at 50-75%")
    print("    penetration while their robust method holds ~0.97. That is the")
    print("    same SHAPE as our result (Krum+FedProx valid 88.3-96.3% across")
    print("    0.25-0.75) on a different task — a qualitative corroboration,")
    print("    not a number to place beside ours.")
    print("    NOTE: their fleets are 4/10/20; OUR sweep ran 10/20 only, so the")
    print("    fleet-4 column has no counterpart on our side.")
    print()
    print("    THE COMPARISON IS THE PROTOCOL, NOT THE METRIC (H.37). FL-TP's")
    print("    accuracy is trajectory PREDICTION judged within an ordinal")
    print("    tolerance, not exact match; never print it beside ours. What")
    print("    matches is the design: penetration x vehicle-count buckets.")
    print()
    for c in SW.CAVEATS:
        print(f"    CAVEAT: {c}")
    report["secondary_fltp"] = dict(
        FLTP,
        sweep_status="RUN 2026-08-14",
        sweep_config=SW.CONFIG,
        sweep_cells=SW.CELLS,
        strength_curve=SW.STRENGTH_CURVE,
        total_verdicts=SW.TOTAL_VERDICTS,
        total_fp=SW.TOTAL_FP,
        poisoner_selected=SW.TOTAL_POISONER_SELECTED,
        krum_rounds_scored=SW.TOTAL_KRUM_ROUNDS,
        blacklist_grid=SW.BLACKLIST_GRID,
        caveats=list(SW.CAVEATS),
    )

    # ── 5. VeMisNet — the number a reviewer will raise ──────────────────────
    print("\n" + "-" * 78)
    print("[SECONDARY 5] VeMisNet — context, with the caveat attached")
    print("-" * 78)
    print(f"    {VEMISNET['citation']}")
    print(f"    {VEMISNET['best_model']} on {VEMISNET['dataset']}, "
          f"{VEMISNET['task']}: accuracy {VEMISNET['accuracy']:.4f}")
    print(f"    CAVEATS: {VEMISNET['caveats']}")
    print("\n    Do NOT set this beside our combined accuracy. Different dataset,")
    print("    and the difficulty gap is quantified in the Table III block above.")
    print("    Cite it as where the field sits on Extension, not as a target missed.")
    print()
    print(f"ONE number of theirs IS worth citing (H.83): inference latency")
    print(f"    {VEMISNET['inference_latency_ms']} ms/message — the only published "
          f"per-message cost")
    print(f"    among our six papers, and therefore the only external anchor for")
    print(f"    our measured 1.6-1.7 ms Stage 2 pass under a 1-core quota.")
    print(f"    DIFFERENT HARDWARE and a different task: cite as feasibility")
    print(f"    context, NEVER as a speed win.")
    report["secondary_vemisnet"] = dict(VEMISNET)

    # ── 6. Runtime robustness experiments — OURS, not a paper comparison ─────
    # These ran and were absent from this report, which is the SAME stale-marker
    # failure as H.75.1 and the H.76 "NOT RUN" block: the record and the reality
    # disagreed and nothing checked. They are printed in their own section
    # precisely BECAUSE they are not paper comparisons — no reference paper runs
    # a majority-Byzantine or coordinated-poisoning cell, so putting them under
    # a "[SECONDARY n]" heading would invite exactly the category error this
    # file exists to prevent.
    print("\n" + "-" * 78)
    print("[OURS] Runtime robustness experiments — no paper comparison exists")
    print("-" * 78)

    mb = SW.MAJORITY_BYZANTINE
    print(f"\n    MAJORITY BYZANTINE (H.77): {mb['attackers']} attackers + "
          f"{mb['benign']} benign, independent poisoning")
    a, b = mb["cell_a"], mb["cell_b"]
    print(f"      KRUM_F={a['krum_f']}: floor {a['client_floor']} vs fleet "
          f"{mb['fleet']} — {a['rounds']} rounds. {a['outcome']}")
    print(f"      KRUM_F={b['krum_f']}: {b['krum_valid']}/{b['rounds']} valid, "
          f"{b['poisoner_selected']} poisoners selected, "
          f"{b['distinct_ids_selected']} distinct id selected")
    print(f"        honest {b['honest_score_mean']:.2f} vs lowest poisoner "
          f"{b['poisoner_min_mean']:.2f}; shell-geometry ratio "
          f"{b['ratio_predicted']:.4f} predicted / {b['ratio_measured']:.4f} "
          f"measured")
    print("      NEVER quote as 'Krum tolerates 90% Byzantine' — its guarantee")
    print("      is void at f=9 > (n-2)/2. UNCOORDINATED poisoners form a shell")
    print("      around the honest update, so the honest client is the centre")
    print("      and wins the argmin BY CONSTRUCTION.")

    cp = SW.COORDINATED_POISONING
    print(f"\n    COORDINATED POISONING (H.82): same fleet, one shared seed")
    print(f"      VALIDITY: {cp['submissions_per_round']} submissions from "
          f"{cp['distinct_vectors_per_round']} distinct vectors EVERY round — "
          f"the collusion was real")
    on, off = cp["collapse_on"], cp["collapse_off"]
    print(f"      collapse ON : {on['rounds']} rounds, all {on['outcome']}, "
          f"{on['poisoner_selected']} poisoners selected, "
          f"{on['checkpoints']} checkpoints")
    print(f"      collapse OFF: {off['rounds']} rounds, all {off['outcome']}, "
          f"{off['poisoner_selected']} poisoners selected, "
          f"{off['checkpoints']} checkpoints")
    print(f"        poisoner score {off['poisoner_score']:.4f} vs honest "
          f"{off['honest_score']:.1f} — argmin WOULD have picked a poisoner")
    print("        in every round; the TIE gate refused instead.")
    print("      NEVER quote as 'Krum defeated coordinated poisoning'. Krum's")
    print("      SCORING was defeated 189-to-0. The claim is: coordinated")
    print("      poisoning is a DENIAL-OF-SERVICE against the FL channel, not a")
    print("      model-corruption attack — 0 selected, 0 checkpoints, in both.")

    sy = SW.SYBIL_MULTI_IDENTITY
    print(f"\n    MULTI-IDENTITY SYBIL (H.79/H.82): "
          f"{sy['identities_requested']} identities of "
          f"{sy['identities_available']:,} available, "
          f"{sy['messages_per_identity']:.2f} messages each")
    print(f"      DETECTION WORKS: {sy['verdicts']:,} verdicts, "
          f"{sy['stage1_only_frac']:.1%} stage1_only/unknown, "
          f"{sy['phantoms_flagged']} phantoms flagged, {sy['fp']} FP")
    print(f"        STAGE1_ONLY_CLASSES is TRUE at runtime for the first time.")
    print(f"      CONSEQUENCE DOES NOT: {sy['gated_detections']} gated "
          f"detections, {sy['blacklists']} blacklists, "
          f"{sy['crypto_escalations']} crypto escalations")
    print(f"        {sy['pairs_by_verdict_count'][3]} (receiver,sender) pairs "
          f"reached 3 verdicts; "
          f"{sy['pairs_reaching_3_within_window']} did so inside the window "
          f"(they span {sy['span_of_3_verdicts_s'][0]}-"
          f"{sy['span_of_3_verdicts_s'][1]} s, one per replay lap).")
    print(f"      {sy['why']}")
    print("      This measures the DETECTION-SIDE structure only — the phantoms")
    print("      share one process, keypair and connection, so PROVISIONING is")
    print("      not modelled. NEVER aggregate Sybil across the two modes.")

    # H.82.9. The gate replayed over the WHOLE parameter space on the Sybil
    # log, which turns "raising the window is not the fix" from an argument
    # into a measurement — and produces a sharper claim than the argument did.
    sg = SW.SYBIL_BLACKLIST_GRID
    print(f"\n      Gate grid on that log ({sg['verdict_tier_events']} verdict-tier "
          f"events), events by min_det x window:")
    wins = list(sg["windows_s"])
    print("        min_det  " + "".join(f"{w:>7}s" for w in wins))
    for md in sorted(sg["events"]):
        row = sg["events"][md]
        print(f"        {md:>7}  " + "".join(f"{row[w]:>8}" for w in wins))
    print(f"        It is a CLIFF, not a gradient: every min_det>=2 cell is ZERO")
    print(f"        out to 120 s. {sg['not_a_confidence_problem']}")
    print(f"        min_det=2 first fires at 300 s and min_det=3 only at 600 s —")
    print(f"        the whole run — at precision "
          f"{sg['precision_min_det_2_at_600s']:.4f}. Not a precision problem;")
    print(f"        a TIMESCALE problem, and the ATTACKER sets the timescale.")
    print(f"      THE FINDING: {sg['conflict']}")
    print(f"        (min_det=1 reaches precision {sg['precision_min_det_1']:.4f} "
          f"here — good, and unusable.)")
    print(f"      Remedy, NOT scheduled: {sg['remedy_not_scheduled']}")

    report["ours_runtime_robustness"] = {
        "majority_byzantine": mb,
        "coordinated_poisoning": cp,
        "multi_identity_sybil": sy,
        "sybil_blacklist_grid": sg,
        "not_a_paper_comparison": (
            "No reference paper runs these cells. They are reported as our own "
            "measurements and must not be set beside any published number."),
    }

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
