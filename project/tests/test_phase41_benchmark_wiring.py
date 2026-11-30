#!/usr/bin/env python3
"""
test_phase41_benchmark_wiring.py — the stale-marker failure, structurally closed
================================================================================
Three times now a result existed and the report did not say so:

    H.75.1   a stale H.8 marker claimed work was outstanding after it was done
    H.76     benchmark_ids.py printed "NOT RUN" for the penetration sweep for
             weeks after the sweep had run TWICE
    item 1   MAJORITY_BYZANTINE, COORDINATED_POISONING and SYBIL_MULTI_IDENTITY
             were transcribed into sweep_results.py and never printed anywhere

Each time the fix was to update the text, and each time nothing stopped the next
one. This test is the structural fix: **every result constant declared in
`sweep_results.py` must be consumed by `benchmark_ids.py`.** Adding a new
experiment to the registry without wiring it up now fails here instead of
silently producing a report that omits it.

  [1] every public result constant in sweep_results is referenced by
      benchmark_ids — the drift guard itself
  [2] the three runtime-robustness experiments render, with their numbers
  [3] the QUOTING RULES travel with the numbers. A figure that can be
      misquoted must carry its rule in the same output, not in a document the
      reader may not open — both "Krum tolerates 90% Byzantine" and "Krum
      defeated coordinated poisoning" are wrong and both are refuted in-line.
  [4] they are NOT presented as a paper comparison. No reference paper runs
      these cells, so a "[SECONDARY n]" heading would invite the exact category
      error this file exists to prevent (H.37).
  [5] the JSON export carries them too — the report is read both ways

Run: python3 tests/test_phase41_benchmark_wiring.py
"""
from __future__ import annotations

import io
import json
import re
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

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


import sweep_results as SW  # noqa: E402

BENCH_SRC = (ROOT / "benchmark" / "benchmark_ids.py").read_text(encoding="utf-8")

# Values that are inputs or metadata rather than results to report.
_NOT_RESULTS = {"PROVENANCE", "CONFIG", "CAVEATS"}


def _result_constants():
    return [n for n in dir(SW)
            if n.isupper() and not n.startswith("_") and n not in _NOT_RESULTS]


def test_every_result_is_consumed():
    print("\n[1] every result constant in sweep_results reaches benchmark_ids")
    names = _result_constants()
    check("the registry exposes result constants", len(names) >= 6, str(names))
    for n in sorted(names):
        check(f"{n} is referenced by benchmark_ids.py",
              f"SW.{n}" in BENCH_SRC,
              "declared in sweep_results.py but never printed — this is the "
              "H.76 'NOT RUN' failure recurring")


def _run_report() -> tuple[str, dict]:
    import benchmark_ids as B
    with tempfile.TemporaryDirectory() as td:
        jf = Path(td) / "r.json"
        argv = sys.argv
        sys.argv = ["benchmark_ids.py", "--json", str(jf)]
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                B.main()
            data = json.loads(jf.read_text()) if jf.exists() else {}
        finally:
            sys.argv = argv
    return buf.getvalue(), data


OUT, REPORT = _run_report()


def test_experiments_render():
    print("\n[2] the three experiments render with their numbers")
    mb, cp, sy = (SW.MAJORITY_BYZANTINE, SW.COORDINATED_POISONING,
                  SW.SYBIL_MULTI_IDENTITY)
    check("majority-Byzantine section present", "MAJORITY BYZANTINE" in OUT)
    check("its selection count renders",
          f"{mb['cell_b']['krum_valid']}/{mb['cell_b']['rounds']} valid" in OUT)
    check("coordinated section present", "COORDINATED POISONING" in OUT)
    check("the validity test renders",
          f"{cp['distinct_vectors_per_round']} distinct vectors" in OUT,
          "without it the cells are uninterpretable")
    check("both coordinated outcomes render",
          cp["collapse_on"]["outcome"] in OUT and
          cp["collapse_off"]["outcome"] in OUT)
    check("Sybil section present", "MULTI-IDENTITY SYBIL" in OUT)
    check("the gate result renders",
          f"{sy['gated_detections']} gated" in OUT and
          f"{sy['blacklists']} blacklists" in OUT)
    check("the mechanism renders, not just the zero",
          "one per replay lap" in OUT)


def test_quoting_rules_travel_with_the_numbers():
    print("\n[3] the quoting rules are in the same output as the numbers")
    check("the 90%-Byzantine misquote is refuted in-line",
          "NEVER quote as 'Krum tolerates 90% Byzantine'" in OUT)
    check("its reason is given, not just the prohibition",
          "guarantee" in OUT and "(n-2)/2" in OUT)
    check("the coordinated misquote is refuted in-line",
          "NEVER quote as 'Krum defeated coordinated poisoning'" in OUT)
    check("the correct claim is stated",
          "DENIAL-OF-SERVICE against the FL channel" in OUT)
    check("the Sybil scope limit is stated",
          "PROVISIONING is" in OUT and "not modelled" in OUT)
    check("aggregating the two Sybil modes is forbidden in-line",
          "NEVER aggregate Sybil across the two modes" in OUT)
    check("raising the window is refused as a fix",
          "BLACKLIST_WINDOW_S is NOT the fix" in OUT)


def test_not_a_paper_comparison():
    print("\n[4] not presented as a paper comparison")
    check("the section is labelled OURS, not SECONDARY",
          "[OURS] Runtime robustness" in OUT)
    check("it says no paper comparison exists",
          "no paper comparison exists" in OUT)
    # The heading must not be numbered into the SECONDARY sequence, or a reader
    # scanning headings will treat it as a published-value comparison.
    heads = re.findall(r"^\[SECONDARY \d+\].*$", OUT, re.M)
    check("no SECONDARY heading mentions these experiments",
          not any(k in h for h in heads
                  for k in ("Byzantine", "Coordinated", "Sybil")), str(heads))


def test_json_export():
    print("\n[5] the JSON export carries them")
    key = "ours_runtime_robustness"
    check(f"{key} present in the JSON", key in REPORT, str(list(REPORT))[:200])
    blk = REPORT.get(key, {})
    for sub in ("majority_byzantine", "coordinated_poisoning",
                "multi_identity_sybil"):
        check(f"{sub} in the JSON", sub in blk)
    check("the JSON says it is not a paper comparison",
          "not_a_paper_comparison" in blk)


def test_artifact_label_order_is_respected():
    """H.94. The confusion matrix is indexed by the ARTIFACT's `labels`, which
    is NOT the same order as CLASS_NAMES — the two differ in their last two
    entries. Collapsing with the wrong one silently swapped `zeroSpeedReport`
    and `trafficCongestionSybil` between families, and every published
    five-family figure was wrong for weeks because the headline moved only
    0.07 pp.

    The frozen-contract tests cannot catch this: they check that CLASS_NAMES is
    defined once and re-exported identically, which says nothing about the
    order a THIRD-PARTY artifact was written in.
    """
    print()
    print("[6] the family collapse uses the ARTIFACT's label order (H.94)")
    import glob as _glob
    hits = sorted(_glob.glob(str(ROOT / "model" /
                                 "combined_pipeline_metrics_*.json")))
    if not hits:
        check("combined metrics artifact present", False, "not in model/")
        return
    art = json.loads(io.open(hits[0], encoding="utf-8").read())
    labels, cm, per = art["labels"], art["confusion_matrix"], art["per_class"]

    # [a] The artifact's own order is the authoritative one: under IT, and only
    #     under it, every confusion row sum equals the per-class support the
    #     same file records.
    bad = [n for i, n in enumerate(labels)
           if int(per[n]["support"]) != sum(cm[i])]
    check("every row sum matches its per-class support under the ARTIFACT's "
          "label order", not bad, f"mismatched: {bad[:4]}")

    # [b] If the orders happen to differ, collapsing with CLASS_NAMES must give
    #     a DIFFERENT answer — otherwise this test proves nothing and someone
    #     has quietly reordered one of them.
    from common.class_taxonomy import CLASS_NAMES, ATTACK_FAMILY
    from benchmark_ids import collapse_confusion, prf_from_cm
    right = prf_from_cm(collapse_confusion(cm, labels, ATTACK_FAMILY)[1])
    if list(labels) != list(CLASS_NAMES):
        wrong = prf_from_cm(collapse_confusion(cm, CLASS_NAMES,
                                               ATTACK_FAMILY)[1])
        check("the two label orders really do give different collapses",
              abs(right["macro_f1"] - wrong["macro_f1"]) > 1e-9,
              "if these agree, the guard is vacuous")
    else:
        check("label orders agree, so the hazard is currently inert", True)

    # [c] And the shipped tool must print the RIGHT one.
    check("benchmark_ids.py prints the corrected collapsed macro F1",
          f"macro F1 {right['macro_f1']:.4f}" in OUT,
          f"expected macro F1 {right['macro_f1']:.4f} in the output")


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase41_benchmark_wiring.py")
    print("=" * 74)
    test_every_result_is_consumed()
    test_experiments_render()
    test_quoting_rules_travel_with_the_numbers()
    test_not_a_paper_comparison()
    test_json_export()
    test_artifact_label_order_is_respected()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
