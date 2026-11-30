#!/usr/bin/env python3
"""
test_phase20_krum_round_quality.py — BUILD_PLAN H.24
=====================================================
Krum can report a perfectly "valid" round while guaranteeing nothing. Three
real Docker runs on 2026-08-06 made 268 selections; 257 of them chose a client
that reported samples=0 — an update from a vehicle with an empty replay buffer,
i.e. the unchanged global model handed straight back. Every one was logged as

    [Robustness] ... 156/156 rounds had valid Krum selection (100.0%)

True, and useless: the only thing tested was client COUNT.

This file pins the three ways a round can fail to support a robustness claim,
each of which the count check misses:

  VACUOUS   every client reported 0 samples. All updates identical, all
            pairwise distances 0, all scores tie, argmin returns index 0.
  TIED      enough clients with data, but the scores still do not
            discriminate. Selection is arbitrary.
  NO-OP     some clients have data and some do not. The empty ones are
            mutually identical, so they are the tightest possible cluster —
            and Krum selects the tightest cluster BY CONSTRUCTION. It rejects
            the attacker correctly and then adopts a no-op.

Section [4] demonstrates the NO-OP bug directly against krum_select() before
asserting the fix, so the test documents the defect rather than just the
patch.

Run: python3 tests/test_phase20_krum_round_quality.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fl_server"))
sys.path.insert(0, str(ROOT / "common"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def make_results(specs):
    """specs: list of (weight_fill_value, num_examples) -> Flower FitRes list.

    Equal fill values produce byte-identical updates, which is exactly what a
    client with an empty buffer sends back: the global model, untouched.
    """
    from flwr.common import Status, Code, FitRes, ndarrays_to_parameters
    from fl_crypto import wrap_for_wire
    out = []
    for i, (fill, n_ex) in enumerate(specs):
        w = [np.full((4, 4), float(fill), dtype=np.float32)]
        out.append((
            type("P", (), {"cid": f"client_{i}"})(),
            FitRes(status=Status(code=Code.OK, message=""),
                   parameters=ndarrays_to_parameters(wrap_for_wire(w)),
                   num_examples=n_ex, metrics={}),
        ))
    return out


# H.75.5 made byte-identical updates COLLAPSE to one vote before scoring, so a
# tie can no longer be constructed by repeating a fill value — those rounds now
# become DEGENERATE (n drops below the floor) instead of TIED, which is the
# collapse working, not a regression.
#
# TIE_FILLS builds the same TIED outcome from five DISTINCT vectors. With
# krum_f=1 and n=5, k = n-f-2 = 2, and 4x4 fill arrays put the clients on a line
# at |a-b|*4 apart:
#     client_0 (0)    score 44
#     client_1 (1)    score 40   <- tied minimum
#     client_2 (10)   score 40   <- tied minimum
#     client_3 (11)   score 44
#     client_4 (4000) score 31916
# Two clients share the minimum with a spread of ~32k, which is exactly the
# H.29 shape [9] exists to test — a wide spread hiding an arbitrary argmin.
TIE_FILLS = [(0, 50), (1, 50), (10, 50), (11, 50), (4000, 50)]


def make_strategy(server_mod, krum_f=1):
    from flwr.common import ndarrays_to_parameters
    return server_mod.KrumFedProxStrategy(
        initial_parameters=ndarrays_to_parameters(
            [np.zeros((4, 4), dtype=np.float32)]),
        krum_f=krum_f)


def main():
    import server as server_mod

    print("=" * 70)
    print("Phase 20 — Krum round quality: vacuous / tied / no-op (H.24)")
    print("=" * 70)

    # ── [1] VACUOUS ─────────────────────────────────────────────────────────
    print("\n[1] VACUOUS — every client reports an empty buffer")
    s = make_strategy(server_mod)
    # Identical weights AND zero samples: the real shape of an idle fleet.
    agg, met = s.aggregate_fit(1, make_results([(0, 0)] * 5), [])
    check("refuses to aggregate", agg is None, f"got {type(agg).__name__}")
    check("krum_valid=0 in metrics", met.get("krum_valid") == 0.0, f"{met}")
    check("flagged as vacuous", met.get("round_outcome_vacuous") == 1.0, f"{met}")
    check("counted as vacuous, not valid",
          (s._vacuous_rounds, s._valid_rounds) == (1, 0),
          f"vac={s._vacuous_rounds} valid={s._valid_rounds}")
    h = s.get_krum_history()[-1]
    check("history outcome='vacuous'", h["outcome"] == "vacuous", h["outcome"])
    check("scores are None, NOT fabricated zeros", h["krum_scores"] is None)
    check("no client recorded as selected", h["selected_id"] is None)
    check("backoff flag set for the next round", s._last_round_vacuous is True)

    # ── [2] TIED ────────────────────────────────────────────────────────────
    print("\n[2] TIED — clients HAVE data but the scores do not discriminate")
    s = make_strategy(server_mod)
    # DISTINCT vectors, real sample counts: passes the vacuous gate, passes the
    # H.75.5 duplicate collapse, and still ties. Five copies of one fill would
    # now collapse to a single vote and land in the DEGENERATE gate instead —
    # see TIE_FILLS.
    agg, met = s.aggregate_fit(1, make_results(TIE_FILLS), [])
    check("refuses to aggregate", agg is None, f"got {type(agg).__name__}")
    check("flagged as tied", met.get("round_outcome_tied") == 1.0, f"{met}")
    check("counted as tied, not valid",
          (s._tied_rounds, s._valid_rounds) == (1, 0),
          f"tied={s._tied_rounds} valid={s._valid_rounds}")
    # The spread is now WIDE (~32k) while the margin to the runner-up is 0 —
    # the H.29 shape. Spread being large is the point: the old max-min gate
    # waved exactly this through.
    check("margin to runner-up is ~0 even though the spread is wide",
          met.get("krum_margin", 1) < 1e-9 and met.get("krum_spread", 0) > 1.0,
          f"margin={met.get('krum_margin')} spread={met.get('krum_spread')}")
    h = s.get_krum_history()[-1]
    check("history outcome='tied'", h["outcome"] == "tied", h["outcome"])
    check("scores ARE recorded (they were computed, just uninformative) — "
          "unlike the degenerate case", h["krum_scores"] is not None)
    check("no client recorded as selected", h["selected_id"] is None)
    check("NOT counted as vacuous — the distinction matters when auditing",
          s._vacuous_rounds == 0, f"{s._vacuous_rounds}")

    # ── [3] A genuinely separated round is still VALID ──────────────────────
    print("\n[3] Real separation still aggregates — the gates are not blanket")
    s = make_strategy(server_mod)
    # UNEVEN spacing and n >= krum_f+4. Evenly spaced fills give several
    # clients the same nearest-neighbour sums, so the MINIMUM ties even though
    # the spread is wide — which H.29 now correctly rejects.
    agg, met = s.aggregate_fit(1, make_results(
        [(0, 50), (1, 50), (3, 50), (10, 50), (30, 50)]), [])
    check("aggregates", agg is not None)
    check("counted valid", s._valid_rounds == 1, f"{s._valid_rounds}")
    check("no gate misfired",
          (s._tied_rounds, s._vacuous_rounds, s._degenerate_rounds) == (0, 0, 0),
          f"{s._tied_rounds}/{s._vacuous_rounds}/{s._degenerate_rounds}")
    h = s.get_krum_history()[-1]
    check("history outcome='valid'", h["outcome"] == "valid", h["outcome"])
    check("winner had training data", h["num_samples"] > 0, f"{h['num_samples']}")

    # ── [4] The NO-OP bug, demonstrated then fixed ──────────────────────────
    print("\n[4] NO-OP — Krum prefers clients that did nothing")
    from krum import krum_select
    # Two idle clients (identical), four that trained (distinct). This is the
    # ordinary shape of a fleet where replay buffers fill at different rates.
    # Fills are deliberately NOT evenly spaced: with k=1 an evenly-spaced pool
    # gives every client the same nearest-neighbour distance, so the tie gate
    # fires and the round never reaches the point this section is testing.
    # (That is correct behaviour — equal distances genuinely cannot
    # discriminate — but it makes for a useless fixture.)
    specs = [(0, 0), (0, 0), (0, 0), (0, 0),
             (100, 50), (150, 50), (300, 50), (800, 50), (2000, 50)]
    raw = [np.full((4, 4), float(f), dtype=np.float32) for f, _ in specs]
    idx_unfiltered, _ = krum_select([[w] for w in raw], f=1)
    check("DEFECT CONFIRMED: unfiltered Krum picks a samples=0 client — the "
          "two idle clients are at mutual distance 0, the tightest cluster "
          "that can exist",
          specs[idx_unfiltered][1] == 0,
          f"picked idx {idx_unfiltered} with samples={specs[idx_unfiltered][1]}")

    s = make_strategy(server_mod)
    agg, met = s.aggregate_fit(1, make_results(specs), [])
    check("FIXED: the round still aggregates", agg is not None)
    h = s.get_krum_history()[-1]
    check("...and the winner now has data",
          h["num_samples"] is not None and h["num_samples"] > 0,
          f"outcome={h['outcome']} samples={h['num_samples']}")
    check("pool was filtered 9 -> 5", (h["n_before_filter"], h["n_clients"]) == (9, 5),
          f"{h['n_before_filter']} -> {h['n_clients']}")

    # ── [5] Filtering must not manufacture a false quorum ───────────────────
    print("\n[5] If filtering drops the pool below the floor -> DEGENERATE")
    s = make_strategy(server_mod)
    # 5 clients, only 2 with data. Filtered pool of 2 is <= f+2 = 3.
    agg, met = s.aggregate_fit(1, make_results(
        [(0, 0), (0, 0), (0, 0), (10, 50), (20, 50)]), [])
    check("refuses rather than running Krum on 2 clients", agg is None)
    check("counted degenerate", s._degenerate_rounds == 1, f"{s._degenerate_rounds}")
    check("not counted valid", s._valid_rounds == 0, f"{s._valid_rounds}")
    h = s.get_krum_history()[-1]
    check("history records the pre-filter size too, so the cause is auditable",
          h["n_before_filter"] == 5 and h["n_clients"] == 2,
          f"{h['n_before_filter']} -> {h['n_clients']}")

    # ── [6] Byzantine rejection survives all of it ──────────────────────────
    print("\n[6] The poisoned update is still rejected")
    s = make_strategy(server_mod)
    # Four benign clients clustered, one far outlier — the shape seen in the
    # real runs, where the attacker scored ~54 against ~0.5-1.4.
    specs = [(0, 50), (1, 50), (3, 50), (7, 50), (500, 50)]
    agg, met = s.aggregate_fit(1, make_results(specs), [])
    check("round is valid", agg is not None and s._valid_rounds == 1)
    h = s.get_krum_history()[-1]
    check("the outlier was NOT selected", h["selected_idx"] != 4,
          f"selected idx {h['selected_idx']}")
    check("its score is far worse than the winner's",
          h["krum_scores"][4] > 10 * h["krum_scores"][h["selected_idx"]],
          f"{h['krum_scores']}")

    # An attacker cannot dodge the no-op filter by claiming samples>0: that
    # only keeps it in a pool where it loses on distance.
    s = make_strategy(server_mod)
    s.aggregate_fit(1, make_results(
        [(0, 0), (0, 0), (1, 50), (2, 50), (5, 50), (500, 50), (2000, 99999)]), [])
    h = s.get_krum_history()[-1]
    check("an attacker claiming a huge sample count still loses",
          h["selected_idx"] is not None and h["krum_scores"][-1] ==
          max(h["krum_scores"]), f"{h['krum_scores']}")

    # ── [7] Four-state robustness summary ───────────────────────────────────
    print("\n[7] The summary reports four outcomes, not two")
    import logging
    s = make_strategy(server_mod)
    # Uneven spacing again — see [4]. Evenly spaced fills tie at k=1.
    s.aggregate_fit(1, make_results(
        [(0, 50), (1, 50), (5, 50), (20, 50), (100, 50)]), [])
    s.aggregate_fit(2, make_results(TIE_FILLS), [])              # tied (distinct vectors)
    s.aggregate_fit(3, make_results([(0, 0)] * 5), [])           # vacuous
    s.aggregate_fit(4, make_results([(0, 50), (1, 50)]), [])     # degenerate

    captured = []

    class Grab(logging.Handler):
        def emit(self, rec):
            captured.append(rec.getMessage())

    lg = logging.getLogger("fl_server")
    hnd = Grab()
    lg.addHandler(hnd)
    try:
        s._log_robustness_summary(4)
    finally:
        lg.removeHandler(hnd)

    line = next((m for m in captured if "[Robustness]" in m), "")
    check("counts are 1 valid / 1 degenerate / 1 tied / 1 vacuous",
          (s._valid_rounds, s._degenerate_rounds, s._tied_rounds,
           s._vacuous_rounds) == (1, 1, 1, 1),
          f"{s._valid_rounds}/{s._degenerate_rounds}/{s._tied_rounds}/"
          f"{s._vacuous_rounds}")
    check("summary names all four states", all(
        w in line for w in ("VALID", "DEGENERATE", "TIED", "VACUOUS")), line)
    check("valid fraction uses ALL rounds as the denominator (1/4 = 25%), "
          "not just valid+degenerate", "1/4" in line and "25.0%" in line, line)

    # ── [8] Tie tolerance is relative, not just absolute ────────────────────
    print("\n[8] Tie detection scales with score magnitude")
    # Krum scores are DISTANCES, so "large weights" alone does not make them
    # large — widely separated weights does. These fixtures produce scores in
    # the thousands, where a spread of 4e-4 is negligible in relative terms and
    # an absolute-only epsilon of 1e-9 would wrongly call the round valid.
    s = make_strategy(server_mod)
    s.aggregate_fit(1, make_results(
        [(0, 50), (1000, 50), (2000, 50), (3000, 50), (4000, 50)]), [])
    check("a spread that is negligible RELATIVE to the scores counts as tied",
          s._tied_rounds == 1 and s._valid_rounds == 0,
          f"tied={s._tied_rounds} valid={s._valid_rounds}")

    s = make_strategy(server_mod)
    s.aggregate_fit(1, make_results(
        [(0, 50), (1000, 50), (2000, 50), (5000, 50), (20000, 50)]), [])
    check("a real spread at the same magnitude is still valid",
          s._valid_rounds == 1 and s._tied_rounds == 0,
          f"valid={s._valid_rounds} tied={s._tied_rounds}")

    # ── [9] H.29 — a TIE AT THE MINIMUM, with a wide overall spread ─────────
    # The exact shape seen in run3_v8 round 29:
    #     *client_0=0.0000 | client_1=0.0000 | client_2=0.5147 | client_3=0.0000
    # Three clients share the minimum, so argmin returns whichever the client
    # manager listed first. The ORIGINAL gate tested max-min = 0.51 and waved it
    # through. Across three 6-vehicle runs that mistake counted 138 of 366
    # rounds as valid when the selection was arbitrary.
    print("\n[9] A tie AT THE MINIMUM is rejected even when the spread is wide")
    s = make_strategy(server_mod)
    agg, met = s.aggregate_fit(1, make_results(TIE_FILLS), [])
    check("refuses to aggregate", agg is None, f"got {type(agg).__name__}")
    check("counted TIED", s._tied_rounds == 1 and s._valid_rounds == 0,
          f"tied={s._tied_rounds} valid={s._valid_rounds}")
    h = s.get_krum_history()[-1]
    check("the overall spread is LARGE — the old max-min check passed this",
          h["krum_spread"] > 1.0, f"spread={h['krum_spread']}")
    check("...but the margin to the runner-up is ~0", h["krum_margin"] < 1e-9,
          f"margin={h['krum_margin']}")
    check("history records HOW MANY shared the minimum",
          h.get("n_at_min", 0) >= 2, f"n_at_min={h.get('n_at_min')}")

    # ── [10] The structural consequence: n = f+3 can never win ──────────────
    # At n = f+3 the neighbour count k = n-f-2 = 1, so each score is the
    # distance to that client's single nearest neighbour. The globally closest
    # PAIR are each other's nearest, so they always share the smallest score.
    # No fixture can make the minimum unique at this size — Krum needs f+4.
    print("\n[10] At n = krum_f+3 the minimum can NEVER be unique (k=1)")
    ok = True
    for fills in ([(0, 50), (1, 50), (3, 50), (7, 50)],
                  [(0, 50), (10, 50), (11, 50), (900, 50)],
                  [(0, 50), (2, 50), (100, 50), (5000, 50)]):
        s = make_strategy(server_mod)          # krum_f=1 -> floor 4, k=1
        agg, _ = s.aggregate_fit(1, make_results(fills), [])
        if agg is not None or s._tied_rounds != 1:
            ok = False
            check(f"n=4 always ties (fills {[f for f, _ in fills]})", False,
                  f"agg={agg is not None} tied={s._tied_rounds}")
            break
    if ok:
        check("every 4-client pool ties however the weights are spread — a "
              "krum_f+3 fleet yields zero valid rounds", True)

    s = make_strategy(server_mod)              # same weights, one more client
    agg, _ = s.aggregate_fit(1, make_results(
        [(0, 50), (1, 50), (3, 50), (7, 50), (200, 50)]), [])
    check("...and n = krum_f+4 (k=2) resolves it",
          agg is not None and s._valid_rounds == 1, f"valid={s._valid_rounds}")

    # ── [11] H.75.5 — byte-identical updates collapse to ONE vote ───────────
    # Single-Krum picks the client in the tightest cluster, so m clients
    # submitting the SAME vector sit at pairwise distance 0, form the tightest
    # cluster obtainable, and win by construction — the aggregator lets one
    # update vote m times. That is the FL analogue of a Sybil attack, and it
    # also fired accidentally: before H.75.4 an attacker declining to poison
    # returned the global model unchanged (H.71.3).
    print("\n[11] Byte-identical updates collapse to one vote (H.75.5)")
    s = make_strategy(server_mod)
    # 3 identical + 3 distinct = 6 submissions, 4 distinct vectors. After the
    # collapse n=4 > krum_f+2=3, so the round still runs — the collapse must
    # not turn a workable round degenerate while enough distinct clients remain.
    agg, met = s.aggregate_fit(1, make_results(
        [(7, 50), (7, 50), (7, 50), (0, 50), (30, 50), (100, 50)]), [])
    h = s.get_krum_history()[-1]
    check("the duplicates were collapsed", h.get("n_dup_collapsed", 0) == 2,
          f"n_dup_collapsed={h.get('n_dup_collapsed')}")
    check("the collapsed group is NAMED in the audit trail",
          bool(h.get("dup_groups")) and len(h["dup_groups"][0]) == 3,
          f"dup_groups={h.get('dup_groups')}")
    check("scoring saw 4 clients, not 6", h["n_clients"] == 4,
          f"n_clients={h['n_clients']}")

    # Distinct-but-close updates are DIFFERENT clients and must both vote —
    # the collapse is exact-bytes, never a distance threshold.
    s = make_strategy(server_mod)
    s.aggregate_fit(1, make_results(
        [(0, 50), (1e-7, 50), (3, 50), (10, 50), (30, 50)]), [])
    h = s.get_krum_history()[-1]
    check("near-duplicates are NOT collapsed", h.get("n_dup_collapsed", 0) == 0,
          f"n_dup_collapsed={h.get('n_dup_collapsed')}")

    # An all-identical round collapses to one and the DEGENERATE gate refuses
    # it. That is the shape EVERY pre-H.75 abstain round had, now rejected for
    # the right reason rather than as an accidental tie.
    s = make_strategy(server_mod)
    agg, met = s.aggregate_fit(1, make_results([(9, 50)] * 5), [])
    h = s.get_krum_history()[-1]
    check("an all-identical round collapses to 1 and is refused",
          agg is None and h["n_clients"] == 1 and h["outcome"] == "degenerate",
          f"n={h['n_clients']} outcome={h['outcome']}")

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
