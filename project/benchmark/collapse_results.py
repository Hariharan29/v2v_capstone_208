"""
collapse_results.py — FINDINGS §30 and §31, transcribed once
============================================================
Four whole findings sections had no table and no figure. `make_tables.py`
stopped at H.98 and `make_figures.py` at H.101, while the work continued to
H.121: the log-ordering bound (§30), the continual-training output-space
collapse (§31.1-31.9), the rehearsal anchor and its validation (§31.10-31.12),
and the FL detector rule that replaced the shipped one (§31.13).

This module is the same contract `sweep_results.py`, `our_offline_results.py`
and `paper_reference.py` already follow: **the values live here exactly once**,
and every table and figure imports them. A figure can then never disagree with
the table beside it, and a number cannot be edited in one document and left
stale in another.

PROVENANCE. Every figure below is [M] — measured on a real captured log — and
each block names the run it came from and the tool that regenerates it. Nothing
here is estimated, projected or read off a published paper.

WHAT THESE RUNS ARE NOT COMPARABLE ON
-------------------------------------
Naming figures from before and after H.117 are **deliberately not comparable**:
the anchor changes what Stage 2 can emit. Detector figures from before and after
H.121 are **deliberately not comparable**: the rule changed
(`FL_ATTACK_RULE=mean_sigma` reproduces the old behaviour exactly). Both
boundaries are stated at the point of use rather than left for a reader to
notice.

Owner: benchmark
"""
from __future__ import annotations

PROVENANCE = "[M] 2026-08-18/19, naming_drift.py + anchor_criterion.py + " \
             "detector_rule_compare.py, logs under project7-270726/"

# ═════════════════════════════════════════════════════════════════════════════
# §31.8 / §31.11 — THE OUTPUT CEILING
#
# "Effective labels" is exp(Shannon entropy) of the emitted subtype labels: the
# number of labels the model behaves as though it has. It is compared against
# the same quantity computed over the classes PRESENTED, because two runs with
# different attack mixes are not otherwise comparable — that normalised
# comparison is the `ratio` column.
#
# Regenerate: python benchmark/naming_drift.py --log <collected log>
# ═════════════════════════════════════════════════════════════════════════════
#: (label, rounds, continual training, anchor, classes shown, effective, ratio)
EFFECTIVE_LABELS = [
    ("sweep 10v/0.25p",   566, True,  False,  4,  4.32, 1.10),
    ("sweep 10v/0.50p",   483, True,  False,  4,  4.49, 1.12),
    ("sweep 20v/0.25p",   256, True,  False,  4,  3.89, 0.99),
    ("sweep 20v/0.50p",   317, True,  False,  4,  4.33, 1.09),
    ("sweep 20v/0.75p",   257, True,  False,  4,  4.68, 1.17),
    # 7 attackers against 3 benign is below Krum's floor, so no round ever
    # started and the trainer — which fires between rounds — never ran. It is
    # listed as trained=False because that is what the log shows.
    ("sweep 10v/0.75p",     0, False, False,  4,  4.34, 1.10),
    ("WSL nocontinual",   494, True,  False,  8,  5.41, 0.74),
    ("WSL baseline",     1114, True,  False,  9,  4.27, 0.51),
    ("WSL frozen",       4954, False, False, 13, 11.27, 0.98),
    ("anchored (final_anchor_001)", 1283, True, True, 10, 10.75, 1.11),
    ("anchored (dash_v1, 15 min)",   164, True, True, 12,  8.46, 0.90),
]

#: The band every trained-without-anchor run falls in, and the two that do not.
CEILING_BAND = (3.89, 5.41)
#: Pre-registered before the validating run (§31.10), so the verdict could not
#: be adjusted after seeing it.
CRITERION = {"min_effective_labels": 8.0, "min_classes_presented": 8,
             "why_class_count_gates": (
                 "a run presenting 4 classes cannot answer the question: a "
                 "model collapsed onto exactly those 4 and one that "
                 "discriminates all 16 emit identical output (§31.8)")}

# ═════════════════════════════════════════════════════════════════════════════
# §31.7 — THE ROUND AXIS. Every verdict placed at the round count in force
# when it was logged, from the 1,114-round degraded session.
#
# READ ONLY A CLASS WITH THREE OR MORE BUCKETS. A class's campaigns are not
# spread evenly across a session, so a class present only early and only late
# compares different campaigns as well as different round counts. That rule is
# `naming_drift.py`'s own, printed beside every table it emits, and it is why
# exactly one class below is licensed as evidence.
#
# Regenerate: python benchmark/naming_drift.py --log <the 1,114-round log>
# ═════════════════════════════════════════════════════════════════════════════
#: (bucket lo, bucket hi, verdicts, exact %) for the ONE class with 3+ buckets.
ROUND_AXIS_EVIDENCE = ("feignedBraking", [
    (112, 224, 60, 85.0),
    (224, 336, 339, 100.0),
    (672, 784, 168, 65.5),
    (784, 896, 357, 100.0),
])
#: Two classes with too few buckets to be a trend, kept because each refutes the
#: threshold framing on its own terms.
ROUND_AXIS_SUPPORT = [
    ("randomSpeedOffset", [(336, 448, 484, 97.9), (1008, 1114, 420, 99.0)],
     "fine at rounds 336-448 and still fine at 1,008-1,114"),
    ("suddenStop", [(112, 224, 412, 11.4)],
     "already destroyed by round 224 — the earliest bucket it appears in"),
]
#: The whole-run bucket table: all classes pooled. Shown for SHAPE only — the
#: class mix changes from bucket to bucket, so this is not a decay curve and
#: must never be read as one.
ROUND_AXIS_POOLED = [
    (0, 0, 128, 46.9),          # pre-FL, before any round completed
    (0, 112, 620, 100.0),
    (112, 224, 472, 20.8),
    (224, 336, 339, 100.0),
    (336, 448, 518, 94.0),
    (448, 560, 598, 67.2),
    (560, 672, 495, 0.2),
    (672, 784, 168, 65.5),
    (784, 896, 476, 75.0),
    (896, 1008, 630, 0.0),
    (1008, 1114, 980, 42.4),
]
#: The collapse block from the same run, which is the measurement that REPLACED
#: the threshold hunt.
DEGRADED_COLLAPSE = {
    "classes_presented": 9, "effective_classes": 8.40,
    "labels_emitted": 8, "effective_labels": 4.27, "ratio": 0.51,
    "top4_share": 95.5,
    "most_emitted": "constantSpeedOffset 38%, randomSpeedOffset 29%, "
                    "feignedBraking 16%, randomPositionOffset 13%",
}

# ═════════════════════════════════════════════════════════════════════════════
# §31.3 — THE FROZEN CONTROL. Same host, same fleet (4 vehicles + 1 attacker),
# CONTINUAL_TRAINING_ENABLED=0. The frozen run is LONGER on every axis, which
# is what rules out elapsed time, message volume and replay laps and leaves
# local weight updates as the single removed factor.
# ═════════════════════════════════════════════════════════════════════════════
#: class -> (degraded exact, degraded family, frozen exact, frozen family), %
FROZEN_CONTROL_PER_CLASS = {
    "accelerationMultiplication": (0.4, 93, 97, 97),
    "constantPositionOffset":     (0, 0, 97, 97),
    "dataReplay":                 (0, 0, 97, 97),
    "constantSpeedOffset":        (91, 100, 92, 100),
    "randomPositionOffset":       (95, 95, 99, 100),
    "randomSpeedOffset":          (98, 100, 96, 100),
    "feignedBraking":             (93, 100, 94, 100),
    "suddenConstantSpeed":        (0, 98, 3, 99),
    "suddenStop":                 (11, 100, 36, 40),
}
#: Reached only by the frozen run's wider class mix, so there is no degraded
#: column to compare them against. Kept separate rather than padded with nulls.
FROZEN_ONLY_CLASSES = {
    "dosAttack": (94, 98), "reversedHeading": (100, 100),
    "zeroSpeedReport": (91, 95),
    "trafficCongestionSybil": (0, 0),   # [stage1-only], by construction
}
FROZEN_CONTROL = {
    "degraded": {"minutes": 45, "rounds": 1114, "verdicts": 5424, "fp": 0,
                 "vehicle_cpu": "95-98%", "stage2_ms": 18.4,
                 "continual": True},
    "frozen":   {"minutes": 75, "rounds": 4954, "verdicts": 10016, "fp": 0,
                 "vehicle_cpu": "8.7-10.7%", "stage2_ms": 6.0,
                 "continual": False},
    "caveat": (
        "The frozen run's FL metrics carry NO Byzantine-robustness "
        "information: unchanged weights are byte-identical, duplicate collapse "
        "folds them to one vector, and 4,954/4,954 rounds are DEGENERATE by "
        "construction. It exists to hold Stage 2 still."),
}

# ═════════════════════════════════════════════════════════════════════════════
# §31.11 / §31.12 — THE ANCHOR, VALIDATED
# ═════════════════════════════════════════════════════════════════════════════
ANCHOR_RUN = {
    "name": "final_anchor_001", "host": "Harsha-3 (24 cores)",
    "fleet": "20 clients (15 benign + 5 attackers)", "krum_f": 5,
    "classes": 10, "hours": 2,
    "effective_labels": 10.75, "ratio": 1.11,
    "verdicts": 354605, "fp": 6, "precision": 1.0000,
    "blacklists": 176, "blacklist_precision": 1.0000,
    "replay_discards": 0, "crypto": "135/135 symmetric",
    "krum_rounds": 1283, "krum_valid": 1283, "poisoners_selected": 0,
    "poisoner_scores": (351.5, 352.3), "benign_scores": (9.8, 19.0),
    "separation_worst_benign": 18.5, "separation_winner": 36.0,
    "ties_note": (
        "Zero ties is a CONSEQUENCE of the anchor, not an independent result: "
        "continuous attack traffic means no vehicle abstains, so no two clients "
        "submit byte-identical updates (H.71/H.73)."),
}

#: Exact naming on the SAME ten classes. §31.10's 75.4% is mix-dependent and is
#: deliberately absent: quoting it as a ceiling for a differently-mixed run is
#: the mistake this table exists to prevent.
LIKE_FOR_LIKE = {"collapsed": 63.1, "anchored": 90.5, "frozen": 95.7}

#: The whole shortfall, in one class. CLOSED as a characterised cost (§31.12):
#: the ratio will NOT be swept, and reopening needs a claim that depends on this
#: class's subtype naming.
ANCHOR_RESIDUAL = {
    "class": "constantPositionOffset", "anchored": 53.3, "frozen": 97.2,
    "lost_to": "positionMirroring", "lost_fraction": 41,
    "displacing_class_share": 4.15,
    "why": ("a model kept able to emit all 14 classes will sometimes emit one "
            "the traffic does not contain — designed behaviour with an "
            "undesired side effect"),
}

#: §31.11a (H.129). A SHORTER cell on a mix nobody chose in advance. It does not
#: supersede the validating run and must not be read as an improvement on it.
DASH_V1 = {
    "name": "dash_v1", "minutes": 15, "fleet": "15 benign + 5 attackers",
    "mode": "random", "classes": 12, "effective_classes_presented": 9.42,
    "effective_labels": 8.46, "ratio": 0.90,
    "krum_rounds": 164, "krum_valid": 164,
    "verdicts": 30512, "fp": 0, "blacklists": 92,
    "caveat": ("shorter, 8x fewer rounds, different mix — the ratio difference "
               "against final_anchor_001 is a property of the MIXES, not of "
               "the model"),
}

# ═════════════════════════════════════════════════════════════════════════════
# §31.13 — THE DETECTOR RULE, SWEPT AND REPLACED (H.119-H.121)
#
# Swept, not argued (§24.1): four candidates over 2,801 archived rounds already
# on disk, spanning 20%-90% penetration, at zero cost and with no new run.
# Regenerate: python benchmark/detector_rule_compare.py
# ═════════════════════════════════════════════════════════════════════════════
DETECTOR_ROUNDS = 2801
#: (rule, recall @20%, recall @25%, recall at >=50% penetration as printed,
#:  false accusations on an honest fleet, verdict)
#: `recall_high` is a STRING, not a number: `mean + 1*std` reads "50% / 0%"
#: because it recovers half the poisoners at 50% penetration and none above it,
#: and collapsing that to one figure loses the half that matters.
DETECTOR_RULES = [
    ("mean + 2*std (shipped)", 49, 0, "0%", 765,
     "blind at and above 20% penetration"),
    ("mean + 1*std", 100, 100, "50% / 0%", 4652,
     "buys recall by accusing benign clients six times more often"),
    ("median + 5*MAD", 100, 100, "0%", 357,
     "ADOPTED — the only candidate that beats the shipped rule on BOTH axes"),
    ("rank top-f", 100, 100, "100%", 11461,
     "DISQUALIFIED: flags f clients every round by construction — a ranking, "
     "not a detector; its perfect column is an artefact of every archived run "
     "having exactly k=f attackers"),
]
#: k identical outliers among n cannot exceed this z-score, because they set the
#: mean and the deviation they are then measured against. For n=20, k=5 that is
#: sqrt(3) = 1.7321, and the measured step sits between 1.72 and 1.74.
DETECTOR_BOUND = {
    "formula": "sqrt((n - k) / k)",
    "n": 20, "k": 5, "value": 1.7321,
    "measured_step": (1.72, 1.74),
    "shipped_sigma": 2.0,
    "why_median_mad_works": (
        "the median and the MAD each have a 50% breakdown point, so a minority "
        "of any size cannot move them"),
}
#: Two cases NOTHING fixes. Recorded rather than left implied.
DETECTOR_UNFIXABLE = [
    ("coordinated poisoning",
     "identical updates sit at pairwise distance 0 and score 0.0000 while the "
     "lone honest client scores 189, so the attackers are the LOW group and "
     "every high-outlier rule accuses the honest client — 283 false "
     "accusations in 283 rounds, for all four rules. The remedy is "
     "KRUM_COLLAPSE_DUPLICATES, which already refuses the round (§23)."),
    ("90% independent penetration",
     "poisoners score 256 against the honest client's 189, a margin of 1.35x, "
     "while the natural spread within one honest fleet is about 1.9x — the "
     "signal is smaller than the noise."),
]
DETECTOR_SCOPE = (
    "Krum is untouched throughout: it takes an argmin, not a z-score, and "
    "selected an honest client in 1,283 of 1,283 rounds. This subsystem NAMES "
    "poisoners and does nothing else.")

# ═════════════════════════════════════════════════════════════════════════════
# §30 — LOG-TIMESTAMP ORDERING. A precision limit of every runtime result in
# this project, not a defect the dashboard introduced. Measured by
# re-interleaving each one-second bucket at random while preserving every
# container's own internal order — exactly the freedom a nanosecond timestamp
# removes — over five seeds, each re-analysed end to end.
# ═════════════════════════════════════════════════════════════════════════════
ORDERING = {
    "log": "smoke_postfix.log.txt (fleet 10, 600 s, 147,837 lines)",
    "timestamped_lines": 108250,
    "sharing_their_second_pct": 100.0,
    "busiest_second": "351 lines across 11 containers",
    "seeds": 5,
    "invariant": [
        ("verdicts / TP / FP", "5,250 / 5,250 / 0"),
        ("precision", "1.0000"),
        ("named-subtype histogram", "identical, all five seeds"),
        ("campaigns total / complete", "9 / 7"),
    ],
    "moves": [
        ("per-class detection rate", 0.71, "dosAttack, 0.9054-0.9124"),
        ("per-class naming accuracy", 0.30, "randomPositionOffset"),
        ("dataReplay / zeroSpeedReport / trafficCongestionSybil detection",
         0.00, "unmoved"),
    ],
    "fix": ("H.114.2 — `-t` at every capture site AND a widened `RE_TS`. Either "
            "alone is a no-op, which is why both landed together. Captures from "
            "H.114.2 onward carry nanoseconds; everything before them carries "
            "this bound."),
}


def effective_labels_note() -> str:
    """The one sentence that must accompany any §20 naming figure."""
    return (
        "§20's 86-99% runtime naming does NOT demonstrate a healthy "
        "classifier. Those cells presented 4 attack classes, and a model "
        "collapsed onto exactly those 4 emits output identical to one that "
        "discriminates all 16 — the measurement has no headroom. Detection, "
        "precision, false-positive counts and every Krum result are untouched: "
        "none of them depend on the subtype label.")


if __name__ == "__main__":                                    # pragma: no cover
    trained = [e for e in EFFECTIVE_LABELS if e[2] and not e[3]]
    print(f"trained without anchor: {len(trained)} runs, "
          f"{min(e[5] for e in trained):.2f}-{max(e[5] for e in trained):.2f} "
          f"effective labels")
    print(f"frozen: 11.27 from 13 classes | anchored: "
          f"{ANCHOR_RUN['effective_labels']} from {ANCHOR_RUN['classes']}")
    print(f"criterion: >= {CRITERION['min_effective_labels']} labels when "
          f">= {CRITERION['min_classes_presented']} classes presented")
