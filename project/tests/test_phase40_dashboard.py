#!/usr/bin/env python3
"""
test_phase40_dashboard.py — FINDINGS 14.1 option C / 14.2.3 (H.80)
===================================================================
The static run report and its map panel.

  [1] ONE PARSER. Every number comes from `analyse_sweep.analyse()`. A second
      set of regexes for the same quantities would be a second source of truth
      — the failure this project has recorded fourteen times.
  [2] traces are collected for benign, attacker and campaign-switch lines, and
      an attacker's later campaigns inherit the scenario from its startup line
  [3] THE M1/M2 HYBRID RULE: a vehicle is drawn only on its own scenario's
      canvas. A multi-scenario log must produce SEPARATE panels — highway_2
      and highway_7 are independent simulation runs of the same road to within
      ~40 m, so one canvas would show vehicles as neighbours that never
      coexisted: geographically plausible and causally false (FINDINGS 14.2.1)
  [4] lap 0 only — drawing past the first lap renders the H.55 teleport
  [5] an unavailable map SAYS SO. A silently omitted panel reads as "the run
      had no geometry", which is a different and wrong statement.
  [6] the FATAL/void-run banner survives into the page, and recall is stated
      as underivable rather than shown as a blank

Runs without the dataset and without a browser: the renderer is called
directly and its HTML is inspected.

Run: python3 tests/test_phase40_dashboard.py
"""
from __future__ import annotations

import sys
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


import dashboard as D  # noqa: E402

LOG = """
15:44:55 [INFO] generator: [ReplayGenerator:vehicle_01] replaying highway_7/Test/highway_7 sender='veh_23053' (71 real messages, speed_multiplier=1.0x)
15:44:56 [INFO] generator: [ReplayGenerator:vehicle_02] replaying urban_2/Test/urban_2 sender='veh_2445' (111 real messages, speed_multiplier=1.0x)
15:44:58 [WARNING] generator: [AttackerReplay:attacker_01] replaying REAL 'dosAttack' traffic from highway_7/Test/highway_7_dosAttack sender='veh_27144' (711 real malicious messages, speed_multiplier=1.0x)
15:46:03 [WARNING] generator: [AttackerReplay:attacker_01] campaign switched to REAL 'randomPositionOffset' (sender='veh_27004', 116 messages)
"""


def test_one_parser():
    print("\n[1] one parser — no second source of truth for the metrics")
    src = (ROOT / "benchmark" / "dashboard.py").read_text(encoding="utf-8")
    check("imports analyse_sweep", "import analyse_sweep as A" in src)
    check("calls analyse()", "A.analyse(text)" in src)
    # The only regexes it may own are the REPLAY lines, which analyse_sweep
    # does not expose as trajectories. Any regex naming a metric is a smell.
    for forbidden in ("stage1_prob", "SELECTED", "DEGENERATE", "TIED",
                      "Crypto mode"):
        check(f"no private regex for {forbidden!r}",
              f'r"' not in src.split("class Trace")[0].replace(forbidden, "")
              or forbidden not in src.split("class Trace")[0],
              "dashboard is re-parsing a metric analyse_sweep already owns")


def test_trace_collection():
    print("\n[2] traces: benign, attacker, and campaign switches")
    traces, sybil = D.collect_traces(LOG)
    by = {(t.container, t.sender): t for t in traces}
    check("four traces collected", len(traces) == 4, str(len(traces)))
    check("benign trace found", ("vehicle_01", "veh_23053") in by)
    check("attacker startup trace found", ("attacker_01", "veh_27144") in by)
    check("campaign switch trace found", ("attacker_01", "veh_27004") in by)
    sw = by[("attacker_01", "veh_27004")]
    check("the switch inherits the scenario from startup",
          sw.scenario == "highway_7", sw.scenario)
    check("the switch derives its subset",
          sw.subset == "highway_7_randomPositionOffset", sw.subset)
    check("roles are tagged",
          by[("vehicle_01", "veh_23053")].role == "benign" and
          by[("attacker_01", "veh_27144")].role == "attacker")
    check("no Sybil containers in this log", sybil == [])

    # A container replaying one sender twice must not double-draw it.
    dup = D.collect_traces(LOG + LOG)[0]
    check("repeated lines are deduplicated", len(dup) == 4, str(len(dup)))


def test_m1_m2_rule():
    print("\n[3] the M1/M2 hybrid rule — one canvas per scenario")
    traces, _ = D.collect_traces(LOG)
    for t in traces:                      # give every trace a drawable path
        t.points = [(216100.0 + i, 449700.0 + 2 * i) for i in range(5)]
    page = D.render({"verdict": {}, "blacklist": {}}, traces, None, [],
                    "t", ["x.log"])
    check("two scenarios produce two panels",
          page.count("<h3>") == 2, str(page.count("<h3>")))
    check("both scenarios are named",
          "<h3>highway_7</h3>" in page and "<h3>urban_2</h3>" in page)
    check("the multi-scenario caveat is stated, not implied",
          "never coexisted" in page and "causally false" in page)

    single = [t for t in traces if t.scenario == "highway_7"]
    page1 = D.render({"verdict": {}, "blacklist": {}}, single, None, [],
                     "t", ["x.log"])
    check("a pinned run gets one panel and the pinned wording",
          page1.count("<h3>") == 1 and "pinned to one scenario" in page1)
    check("the contract is always named on the page",
          "M1/M2 hybrid" in page and "M1/M2 hybrid" in page1)


def test_lap_zero_only():
    print("\n[4] lap 0 only")
    src = (ROOT / "benchmark" / "dashboard.py").read_text(encoding="utf-8")
    check("the loader truncates to the trace's own message count",
          "df.head(t.n_messages)" in src,
          "without this the panel renders the H.55 wrap teleport")
    check("the reason is stated in the page, not only in the source",
          "Lap 0 only" in D.render({"verdict": {}, "blacklist": {}},
                                   [_t()], None, [], "t", ["x"]))


def _t():
    t = D.Trace("vehicle_01", "highway_7", "Test", "highway_7", "veh_1", 5,
                "benign")
    t.points = [(0.0, 0.0), (1.0, 1.0)]
    return t


def test_unavailable_map_is_stated():
    print("\n[5] an unavailable map says so")
    page = D.render({"verdict": {}, "blacklist": {}}, [],
                    "dataset not present at /nope", [], "t", ["x"])
    check("the page carries a Map unavailable banner",
          "Map unavailable" in page)
    check("the reason is shown verbatim", "dataset not present at /nope" in page)

    # Not present-but-empty: an empty map section would read as "no geometry".
    page2 = D.render({"verdict": {}, "blacklist": {}}, [], None, [], "t", ["x"])
    check("no traces gives an explicit message, not a blank panel",
          "No replay lines found" in page2)


def test_banners_and_recall():
    print("\n[6] void-run banner and the recall statement")
    page = D.render({"verdict": {"total": 0}, "blacklist": {},
                     "FATAL": "NO ATTACK CAMPAIGNS in this log",
                     "WARNING": "no verdict lines matched"},
                    [], None, [], "t", ["x"])
    check("FATAL is rendered as a VOID RUN banner",
          "VOID RUN" in page and "NO ATTACK CAMPAIGNS" in page)
    check("WARNING is rendered too", "no verdict lines matched" in page)
    check("recall is stated as underivable, not left blank",
          "not derivable from a log" in page)
    check("the offline recall to quote instead is named", "0.7252" in page)
    check("the Krum floor is explained rather than shown as 0%",
          "not a 0% validity result" in page)


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase40_dashboard.py — H.80")
    print("=" * 74)
    test_one_parser()
    test_trace_collection()
    test_m1_m2_rule()
    test_lap_zero_only()
    test_unavailable_map_is_stated()
    test_banners_and_recall()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
