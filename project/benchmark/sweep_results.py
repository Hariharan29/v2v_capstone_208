"""
sweep_results.py — the penetration x fleet-size sweep, transcribed once
=======================================================================
The FL-TP comparison is a PROTOCOL comparison, not a metric one (H.37): FL-TP's
five attacks are all position falsification on the original VeReMi, so our
five-family collapse is category-mismatched and is NOT an FL-TP result. What IS
comparable is the experimental protocol — attack penetration 0.25/0.50/0.75
across vehicle-count buckets.

`benchmark_ids.py` printed "NOT RUN" for that comparison long after the sweep
had run twice. Same failure shape as the stale H.8 marker (H.75.1): the record
and the reality disagreed and nothing checked. Values live HERE, exactly once,
and `benchmark_ids.py` imports them — the same contract `our_offline_results.py`
and `paper_reference.py` already follow.

PROVENANCE. Every figure is [M], from the 2026-08-14 run on the build carrying
H.74 and H.75.1-H.75.11, analysed by `benchmark/analyse_sweep.py`. Raw logs and
meta under `fullsweep/sweep_h75_baseline/` and `fullsweep/sweep_strength/`.

CONFIGURATION IS PART OF THE RESULT — a cell run under different settings is a
different experiment, not a comparable row:

    scenario        highway_7          split           Test
    channel model   OFF                cpu_mode        constrained (cpus 1.0)
    duration        600 s per cell     Stage 1 point   0.9950
    attack mode     randomPositionOffset, dosAttack, reversedHeading,
                    zeroSpeedReport            (4 classes — an FL claim needs 3+)

Owner: benchmark
"""
from __future__ import annotations

#: Provenance tag for every value in this module.
PROVENANCE = "[M] 2026-08-14, post-H.75 build, analyse_sweep.py"

CONFIG = {
    "scenario": "highway_7",
    "split": "Test",
    "duration_s": 600,
    "cpu_mode": "constrained",
    "vehicle_cpus": 1.0,
    "stage1_threshold": 0.9950,
    "channel_model": False,
    "attack_classes": ("randomPositionOffset", "dosAttack",
                       "reversedHeading", "zeroSpeedReport"),
    "fl_poison_strength": 1.0,
}

#: The penetration x fleet grid. `krum_valid` is None where the cell is below
#: Krum's client floor — that is correct behaviour (n must exceed KRUM_F+2),
#: not a failure, and it must never be reported as 0%.
CELLS = [
    # fleet, penetration, benign, attackers, verdicts, fp, precision,
    # exact_naming, krum_rounds, krum_valid
    dict(fleet=10, penetration=0.25, benign=8,  attackers=2,
         verdicts=7_482,  fp=0,  precision=1.0000, exact=0.969,
         krum_rounds=566, krum_valid=533, krum_feasible=True),
    dict(fleet=10, penetration=0.50, benign=5,  attackers=5,
         verdicts=12_065, fp=4,  precision=0.9997, exact=0.965,
         krum_rounds=483, krum_valid=465, krum_feasible=True),
    dict(fleet=10, penetration=0.75, benign=2,  attackers=8,
         verdicts=8_360,  fp=0,  precision=1.0000, exact=0.969,
         krum_rounds=0,   krum_valid=None, krum_feasible=False),
    dict(fleet=20, penetration=0.25, benign=15, attackers=5,
         verdicts=38_927, fp=40, precision=0.9990, exact=0.950,
         krum_rounds=256, krum_valid=240, krum_feasible=True),
    dict(fleet=20, penetration=0.50, benign=10, attackers=10,
         verdicts=51_869, fp=0,  precision=1.0000, exact=0.969,
         krum_rounds=317, krum_valid=280, krum_feasible=True),
    dict(fleet=20, penetration=0.75, benign=5,  attackers=15,
         verdicts=38_060, fp=8,  precision=0.9998, exact=0.955,
         krum_rounds=257, krum_valid=236, krum_feasible=True),
]

#: The detection-margin curve. A poisoner counts as SELECTED only if the
#: selected index is among the f highest scorers IN THAT ROUND — a global score
#: band is invalid here, because the bands overlap at low strength.
STRENGTH_CURVE = [
    dict(strength=1.0,   poisoner_min=161.665, benign_min=0.017,
         rounds=693, poisoner_selected=0, validity=0.947),
    dict(strength=0.3,   poisoner_min=48.514,  benign_min=0.040,
         rounds=700, poisoner_selected=0, validity=0.991),
    dict(strength=0.1,   poisoner_min=16.168,  benign_min=0.034,
         rounds=722, poisoner_selected=0, validity=0.992),
    dict(strength=0.037, poisoner_min=5.988,   benign_min=0.027,
         rounds=737, poisoner_selected=0, validity=0.988),
    dict(strength=0.01,  poisoner_min=1.622,   benign_min=0.131,
         rounds=664, poisoner_selected=0, validity=0.995),
]

#: The majority-Byzantine experiment (H.77 / FINDINGS 21). NOT part of the
#: penetration grid — a separate two-cell run at 9 attackers + 1 benign, the
#: substitute for the unrunnable 5-attackers/no-benign cell.
#:
#: QUOTING RULE. Cell B is NOT evidence that Krum tolerates 90% Byzantine — its
#: guarantee needs f < (n-2)/2 = 4 and f is 9. It establishes a SUFFICIENT
#: condition: UNCOORDINATED poisoners never displace a lone honest client,
#: because independent perturbations form a shell around the honest update
#: rather than a cluster, leaving the honest client at the centre and therefore
#: the argmin. Coordinated identical updates are the opposite case and win by
#: construction (H.75.5) — that is what KRUM_COLLAPSE_DUPLICATES defends.
MAJORITY_BYZANTINE = {
    "fleet": 10, "attackers": 9, "benign": 1, "poison_strength": 1.0,
    "cell_a": dict(krum_f=9, client_floor=12, rounds=0, krum_invocations=0,
                   below_floor_refusals=64, resettles=12,
                   outcome="no round ever started; global model untouched"),
    "cell_b": dict(krum_f=1, client_floor=4, rounds=186, krum_valid=186,
                   degenerate=0, tied=0, vacuous=0, poisoner_selected=0,
                   distinct_ids_selected=1,
                   honest_score_mean=189.2929, honest_score_range=(189.0590, 189.5905),
                   poisoner_min_mean=255.8590, poisoner_min_range=(255.4353, 256.1879),
                   ratio_predicted=1.3550, ratio_measured=1.3517,
                   outcome="the lone honest client selected in every round"),
    # The honest observer, in both cells — the reason for 9+1 over 10+0.
    "ids_cell_a": dict(verdicts=3_427, attackers_found=9, detections=11, fp=0,
                       discards=0),
    "ids_cell_b": dict(verdicts=3_543, attackers_found=9, detections=11, fp=0,
                       discards=0),
}

#: H.82 / FINDINGS 23 — coordinated poisoning and multi-identity Sybil, run
#: 2026-08-14. Separate experiments, NOT part of the penetration grid.
#:
#: QUOTING RULE for COORDINATED. Never "Krum defeated coordinated poisoning":
#: with the collapse OFF, nine identical poisoners scored EXACTLY 0.0000 against
#: the honest client's 189, so argmin would have picked a poisoner in every
#: round. Krum's SCORING was defeated 189-to-0. What stopped it is two
#: independent structural gates — the duplicate collapse and the TIE detector —
#: each of which turns the attack from corruption into REFUSAL. The claim is
#: "coordinated poisoning is a denial-of-service against the FL channel, not a
#: model-corruption attack": 0 poisoners selected and 0 checkpoints written in
#: both configurations.
COORDINATED_POISONING = {
    "fleet": 10, "attackers": 9, "benign": 1, "krum_f": 1,
    "coordination_seed": 1234,
    # The validity test. Both cells, every round, without exception.
    "submissions_per_round": 10, "distinct_vectors_per_round": 2,
    "collapse_on":  dict(rounds=255, outcome="DEGENERATE", degenerate=255,
                         tied=0, poisoner_selected=0, checkpoints=0,
                         note="collapse takes 10 voters to 2, below Krum's "
                              "floor of >3; the honest client is never "
                              "selected because no selection happens"),
    "collapse_off": dict(rounds=283, outcome="TIED", degenerate=0, tied=283,
                         poisoner_selected=0, checkpoints=0,
                         poisoner_score=0.0, honest_score=189.0,
                         note="argmin WOULD have picked a poisoner every "
                              "round; the H.51/H.24 tie gate refused instead"),
    "ids_collapse_on":  dict(verdicts=3_107, attackers_found=9, fp=0, gated=12),
    "ids_collapse_off": dict(verdicts=2_542, attackers_found=9, fp=0, gated=10),
}

#: H.82 / FINDINGS 23.6 — multi-identity Sybil.
#:
#: QUOTING RULE. DETECTION works and the consequence layer does NOT. This is the
#: first runtime trafficCongestionSybil result that measures the attack it names
#: (H.46's artefact is gone) and STAGE1_ONLY_CLASSES is true at runtime for the
#: first time. It also measures only the DETECTION-SIDE structure: the phantoms
#: share one process, one keypair and one Redis connection, so provisioning
#: (obtaining many valid credentials) is not modelled. NEVER aggregate Sybil
#: across the single- and multi-identity modes — they are different attacks.
SYBIL_MULTI_IDENTITY = {
    "identities_requested": 300, "identities_available": 44_408,
    "messages_per_identity": 1.00,
    "vehicles": 5, "attackers": 2, "duration_s": 600,
    "verdicts": 1_209, "stage1_only": 1_205, "stage1_only_frac": 0.997,
    "phantoms_flagged": 162, "fp": 4, "discards": 0,
    # The finding: the H.47 consequence gate never fires.
    "gated_detections": 0, "blacklists": 0, "crypto_escalations": 0,
    "pairs_by_verdict_count": {1: 374, 2: 230, 3: 125},
    "pairs_reaching_3_within_window": 0,
    "span_of_3_verdicts_s": (443, 503),
    "why": "the gate accumulates per (receiver, sender) pair and the phantom "
           "identity IS the sender key; three verdicts on one pair arrive one "
           "per replay lap, 443-503 s apart, so a 10 s window never holds two. "
           "Raising BLACKLIST_WINDOW_S is NOT the fix — the attacker answers "
           "with more identities. Detection needs an AGGREGATE signal (rate of "
           "distinct new identities per unit time), H.48.3(4).",
}

#: H.82.9 / FINDINGS 23.9 — the H.47 gate replayed over the SYBIL log, whole
#: parameter space. This is the measured form of "the defence has to change
#: kind, not parameter", and it says something stronger than §23.6 did.
#:
#: QUOTING RULE. The headline is NOT "the gate failed". It is that ONE PARAMETER
#: IS OVER-SUBSCRIBED: multi-identity Sybil needs min_det=1 (precision 0.9945
#: here), and min_det=1 is exactly what H.47 abolished because the standard
#: attack mix gives 0.118-0.212 at that setting. Contradictory requirements on
#: one knob. Counts are an UPPER BOUND (the replay reproduces the DECISION, not
#: the CONSEQUENCE — a live blacklist also suppresses later messages).
SYBIL_BLACKLIST_GRID = {
    "source_log": "coordi_sybil/sybil_multi_identity.log.txt",
    "verdict_tier_events": 729,
    "thresholds": (0.9900, 0.9950, 0.9990),
    "windows_s": (10, 30, 60, 120, 300, 600),
    # events at threshold 0.9950, by (min_det, window_s). The threshold is
    # IRRELEVANT to the structure: 0.9900 is identical and 0.9990 only scales.
    "events": {
        1: {10: 729, 30: 729, 60: 729, 120: 729, 300: 729, 600: 729},
        2: {10: 0,   30: 0,   60: 0,   120: 0,   300: 347, 600: 355},
        3: {10: 0,   30: 0,   60: 0,   120: 0,   300: 0,   600: 125},
        5: {10: 0,   30: 0,   60: 0,   120: 0,   300: 0,   600: 0},
    },
    "precision_min_det_1": 0.9945,      # 725 TP / 4 FP — good, and unusable
    "precision_min_det_2_at_600s": 1.0000,
    "shipped_setting": (3, 10),         # min_det, window_s -> 0 events here
    # H.82.10 CORRECTION. The min_det half of the conflict is real; the WINDOW
    # half was reasoning, not measurement, and it is wrong — measured at
    # min_det=3 over all six sweep cells, 10 s and 600 s are IDENTICAL (same TP,
    # 0 FP, precision 1.0000), because FPs never repeat a (receiver, sender)
    # pair at any horizon (FINDINGS 20.4). So (3, 600 s) buys 125 Sybil
    # consequences at precision 1.0000 for zero measured cost. MITIGATION, not
    # a defence, and NOT applied — see FINDINGS 23.10.
    "window_is_inert_on_standard_mix": True,
    "standard_mix_10s_vs_600s": "identical in all six cells at min_det=3",
    "free_mitigation": (3, 600),
    "free_mitigation_applied": False,
    "conflict": (
        "Sybil wants min_det=1 (or a 600 s window, the whole run). The standard "
        "attack mix needs min_det>=2 or blacklist precision collapses to "
        "0.118-0.212 (FINDINGS 6.9). No single value of MIN_DET serves both — "
        "but see window_is_inert_on_standard_mix: the WINDOW axis is free, so "
        "(3, 600 s) is a real if partial mitigation (FINDINGS 23.10)."),
    "not_a_confidence_problem": (
        "0.9900 and 0.9950 give identical grids — the verdicts are present at "
        "any threshold and the gate discards them anyway."),
    "remedy_not_scheduled": (
        "An AGGREGATE signal keyed on something other than the sender id — rate "
        "of distinct NEW identities per receiver per unit time (H.48.3(4)) — "
        "running ALONGSIDE the per-sender gate, not replacing it."),
}

#: Blacklist tier, replayed offline over all six cells (H.75.8 / §20.4).
BLACKLIST_GRID = {1: dict(tp=307, fp=52), 2: dict(tp=307, fp=0),
                  3: dict(tp=307, fp=0)}

TOTAL_VERDICTS = sum(c["verdicts"] for c in CELLS)
TOTAL_FP = sum(c["fp"] for c in CELLS)
TOTAL_KRUM_ROUNDS = sum(s["rounds"] for s in STRENGTH_CURVE)
TOTAL_POISONER_SELECTED = sum(s["poisoner_selected"] for s in STRENGTH_CURVE)

#: Limits that must be quoted alongside any number above.
CAVEATS = (
    # H.94: this said 0.7252, which is V0's Stage 1 Test recall. The sweep ran
    # on V1, whose figure is 0.7172. A cross-reference to the superseded model.
    "Runtime RECALL is NOT derivable from logs — vehicles log verdicts, not a "
    "denominator of attacker messages received-but-not-flagged. Use Stage 1's "
    "offline Test recall for the DEPLOYED model, V1: 0.7172.",
    "10v/0.75p starts no FL rounds: 10 clients against a floor of 12. That is "
    "Krum's client floor, not a failure, and must not be reported as 0%.",
    "The strength curve is ONE cell (fleet 10, 20% penetration) swept across "
    "magnitude — not penetration and magnitude swept jointly.",
    "zeroSpeedReport naming in 20v/0.25p is an unexplained outlier at 10% "
    "exact against 87-91% elsewhere. REPORTED AS UNEXPLAINED and closed as "
    "open by standing decision (FINDINGS 20.5) — do not reopen.",
    "False positives arrive in fleet-wide time-correlated bursts; the shared "
    "trigger is not identified. REPORTED AS UNEXPLAINED and closed as open by "
    "standing decision (FINDINGS 20.5) — do not reopen.",
    "MAJORITY_BYZANTINE cell B ran at KRUM_F=1 against 9 attackers — a "
    "deliberately mis-parameterised server. A correctly-parameterised one "
    "refuses to aggregate (cell A). There is no KRUM_F at which that fleet "
    "both runs and is honestly configured.",
)
