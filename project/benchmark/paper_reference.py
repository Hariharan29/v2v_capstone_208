#!/usr/bin/env python3
"""
paper_reference.py — published values from the six reference papers
====================================================================
BUILD_PLAN H.41. One module, no computation: every number here is TRANSCRIBED
from a paper and tagged [P] (published). Nothing in this file is measured by
us. Keeping them in one place means a comparison can never silently invent a
baseline, and a transcription error has exactly one home.

PROVENANCE TIERS. The three papers promoted in H.41 are PRIMARY — same task,
same or near-same dataset, directly comparable. The earlier three are
SECONDARY: still cited, still useful, but each carries a category mismatch that
must be stated wherever its number appears.

  PRIMARY
    veremi_nextgen   dataset + CaTch baseline. SAME dataset, SAME 15 attacks,
                     SAME test split we run on. The only true like-for-like.
    fl_vanet         federated misbehaviour classification. Same task, same
                     framework (Flower), VeReMi EXTENSION not NextGen.
    pqc_automotive   automotive PQC case study. Parameter-set parity.

  SECONDARY
    fltp             trajectory PREDICTION, not classification. Its accuracy
                     counts an attack-ID prediction correct within a threshold
                     eta, so it is not exact-match multi-class accuracy at all.
                     Comparable ONLY as an experimental protocol (H.37).
    veremi_prep      a Data-in-Brief DATA ARTICLE. Its RF is an illustrative
                     baseline for a preprocessing framework, on the ORIGINAL
                     VeReMi, BINARY. Not a competitive detector (H.41).
    vemisnet         99.81% on VeReMi EXTENSION with SMOTE applied post-split.
                     The NextGen authors state their attacks are harder than
                     Extension's, and prove it (Table III below), so this
                     number must never be set beside a NextGen result without
                     that caveat.
"""
from __future__ import annotations

# ── PRIMARY 1: VeReMi NextGen — the dataset we run on ────────────────────────
# Hermann, Remmers, Eisermann, Erb & Kargl, "VeReMi NextGen: A Dataset for
# Evaluating Misbehavior Detection Systems in VANETs", IEEE VNC 2026, Montreal.
# DOI 10.18725/OPARU-60763
#
# Table II — CaTch MDS, per attack type, per scenario. CaTch is a
# plausibility/consistency MDS of nine detectors whose thresholds the authors
# optimised PER SCENARIO to maximise F1 (their ref [18]) — a tuned baseline,
# not a strawman.
#
# WHAT THIS METRIC IS: binary detection of THAT attack versus benign, within
# that scenario. It is NOT 16-way classification. Our combined pipeline must
# also NAME the attack, which is strictly harder — so a favourable comparison
# is conservative, and the difference must be stated every time.
NEXTGEN_CITATION = ("Hermann et al., VeReMi NextGen: A Dataset for Evaluating "
                    "Misbehavior Detection Systems in VANETs, IEEE VNC 2026")

# scenario order: urban 2AM, urban 7AM, highway 2AM, highway 7AM
NEXTGEN_SCENARIOS = ("urban_2AM", "urban_7AM", "highway_2AM", "highway_7AM")

# (accuracy, precision, recall, f1) per scenario, keyed by OUR class names.
CATCH_TABLE_II = {
    "timeDelayAttack": [(.83, .22, .04, .06), (.77, .19, .01, .02),
                        (.73, .17, .10, .13), (.79, .17, .04, .06)],
    "constantPositionOffset": [(.94, .89, .80, .85), (.88, .86, .41, .56),
                               (.85, .60, .70, .65), (.89, .76, .51, .61)],
    "randomPositionOffset": [(.98, .90, .99, .94), (.99, .94, .99, .96),
                             (.90, .67, .97, .79), (.96, .86, .98, .92)],
    "positionMirroring": [(.81, .53, .12, .19), (.82, .49, .07, .11),
                          (.72, .25, .15, .19), (.78, .26, .05, .09)],
    "constantSpeedOffset": [(.89, .84, .51, .64), (.88, .83, .32, .46),
                            (.82, .54, .55, .55), (.84, .61, .27, .38)],
    "randomSpeedOffset": [(.93, .89, .74, .81), (.91, .93, .65, .77),
                          (.86, .61, .73, .67), (.89, .83, .66, .74)],
    "zeroSpeedReport": [(.96, .89, .93, .91), (.98, .85, .85, .85),
                        (.90, .66, .93, .77), (.94, .63, .63, .63)],
    "suddenStop": [(.87, .07, .02, .03), (.91, .06, .01, .02),
                   (.82, .15, .22, .18), (.87, .24, .12, .16)],
    "suddenConstantSpeed": [(.96, .19, .53, .28), (.96, .32, .63, .42),
                            (.86, .18, .81, .30), (.94, .23, .56, .32)],
    "reversedHeading": [(.87, .82, .47, .59), (.94, .77, .46, .58),
                        (.82, .51, .51, .51), (.94, .59, .57, .58)],
    "feignedBraking": [(.90, .05, .02, .03), (.95, .06, .02, .03),
                       (.82, .06, .08, .07), (.93, .05, .05, .05)],
    "accelerationMultiplication": [(.90, .10, .03, .05), (.94, .13, .04, .06),
                                   (.81, .10, .13, .12), (.91, .10, .07, .08)],
    "dosAttack": [(.64, .87, .22, .35), (.56, .87, .12, .21),
                  (.68, .69, .39, .50), (.61, .73, .14, .23)],
    "trafficCongestionSybil": [(.59, .84, .15, .26), (.53, .82, .07, .14),
                               (.59, .66, .25, .37), (.54, .79, .14, .24)],
    "dataReplay": [(.83, .59, .18, .27), (.80, .62, .24, .34),
                   (.75, .32, .25, .28), (.82, .55, .30, .39)],
}

# Table III — the SAME detector on both datasets. This is the citation that
# makes our NextGen numbers defensible against 99%-on-Extension papers: the
# dataset authors measured the difficulty increase themselves.
CATCH_EXTENSION_VS_NEXTGEN = {
    #                          Extension (A,P,R,F1)   NextGen (A,P,R,F1)
    "constantPositionOffset": ((.95, .99, .82, .90), (.89, .95, .40, .56)),
    "randomSpeedOffset":      ((.95, .96, .87, .91), (.91, .98, .61, .75)),
    "suddenStop":             ((.89, .98, .53, .69), (.92, .17, .01, .02)),
}


def catch_mean_f1(cls: str | None = None) -> float:
    """Mean CaTch F1 — for one class across scenarios, or over all 15."""
    if cls is not None:
        return sum(s[3] for s in CATCH_TABLE_II[cls]) / len(CATCH_TABLE_II[cls])
    return sum(catch_mean_f1(c) for c in CATCH_TABLE_II) / len(CATCH_TABLE_II)


# ── PRIMARY 2: federated misbehaviour classification ─────────────────────────
# Gurjar, Grover, Kheterpal & Vasilakos, "Federated learning-based misbehavior
# classification system for VANET intrusion detection", Journal of Intelligent
# Information Systems 63:807-830 (2025). DOI 10.1007/s10844-025-00920-0
#
# NO NUMERIC TABLE IS TRANSCRIBED HERE ON PURPOSE. Their results are reported
# as figures (Figs. 11-16), not tables, so any per-metric value would be read
# off a chart — an estimate dressed as a published number. What IS citable is
# the qualitative finding and the experimental design, both stated in the text.
FL_VANET = {
    "citation": ("Gurjar, Grover, Kheterpal & Vasilakos, J. Intelligent "
                 "Information Systems 63:807-830, 2025"),
    "dataset": "VeReMi Extension",
    "framework": "Flower",                     # same as ours
    "aggregations": ("FedAvg", "FedProx", "FedYogi"),
    "best_aggregation": "FedProx",             # stated in text, Sec 5.2
    "client_counts": (1, 3, 5, 8, 10),         # geographic clusters
    "client_entity": "RSU / geographic cluster",   # NOT per-vehicle
    "models": ("RNN", "LSTM", "BiLSTM", "RNN-LSTM", "RNN-BiLSTM"),
    "byzantine_robust": False,   # verified: no Krum/Byzantine/poisoning in text
    "adversarial_clients": False,
}

# ── PRIMARY 3: automotive PQC ────────────────────────────────────────────────
# Rathweg, Osman, Fleig, Katsigianni & Tschache (ETAS GmbH / Volkswagen AG),
# "Impacts of Post-Quantum Cryptography on Automotive Security: A Case Study".
# Numeric parameter-set values live in paper3_reference.py, which predates this
# module; this entry exists so all six papers are enumerated in one place.
PQC_AUTOMOTIVE = {
    "citation": ("Rathweg, Osman, Fleig, Katsigianni & Tschache (ETAS/VW), "
                 "Impacts of Post-Quantum Cryptography on Automotive "
                 "Security: A Case Study"),
    "numeric_values_in": "benchmark/paper3_reference.py",
}

# ── SECONDARY 1: FL-TP ───────────────────────────────────────────────────────
FLTP = {
    "citation": ("Wang & Yan, Federated Learning-based Vehicle Trajectory "
                 "Prediction against Cyberattacks"),
    "task": "trajectory PREDICTION (not misbehaviour classification)",
    "dataset": "original VeReMi",
    "attack_types": 5,        # all position falsification (H.37)
    "accuracy_range": (0.959, 0.979),
    # H.83: the FULL Table II grid, transcribed. Storing only the RANGE threw
    # away exactly the structure our penetration sweep was built to compare
    # against — penetration x fleet — and left the report unable to line its
    # cells up against theirs. Values are mean +- std over their repeats.
    #                    fleet 4          fleet 10         fleet 20
    "accuracy_grid": {
        0.25: {4: (0.974, 0.0008), 10: (0.978, 0.0007), 20: (0.978, 0.0008)},
        0.50: {4: (0.959, 0.003),  10: (0.977, 0.0008), 20: (0.977, 0.001)},
        0.75: {4: (0.963, 0.001),  10: (0.973, 0.001),  20: (0.979, 0.001)},
    },
    # THE BASELINE COLLAPSE — the most citable thing in this paper for us.
    # Plain FedAvg holds at 25% penetration and COLLAPSES to ~0.16-0.19 at 50%
    # and 75%, while their robust aggregation stays ~0.97. That is the same
    # SHAPE of result as ours (Krum+FedProx holding across 0.25-0.75), on a
    # different task, and it is a qualitative corroboration rather than a
    # number to place beside ours.
    "fedavg_accuracy_grid": {
        0.25: {4: (0.946, 0.005),  10: (0.931, 0.0047), 20: (0.938, 0.003)},
        0.50: {4: (0.871, 0.009),  10: (0.160, 0.001),  20: (0.160, 0.0009)},
        0.75: {4: (0.170, 0.006),  10: (0.190, 0.0006), 20: (0.190, 0.0003)},
    },
    "centralised_lstm_accuracy": {0.25: (0.964, 0.002), 0.50: (0.956, 0.003),
                                  0.75: (0.915, 0.007)},
    # Their fleets are 4/10/20. OUR sweep ran 10/20 only, so the fleet-4 column
    # has no counterpart on our side. Stated so the protocol comparison is not
    # silently presented as complete.
    "fleet_4_not_run_by_us": True,
    # Their accuracy counts a judgement correct when the predicted attack ID is
    # within a threshold eta of the true ID — attack IDs treated as ORDINAL.
    # eta is not recoverable from the paper, so this range is NOT comparable to
    # an exact-match multi-class accuracy. Never print it beside ours.
    "exact_match": False,
    "comparable_as": "experimental protocol only: penetration 0.25/0.50/0.75 "
                     "x fleets 4/10/20",
    "penetrations": (0.25, 0.50, 0.75),
    "fleets": (4, 10, 20),
}

# ── SECONDARY 2: the VeReMi preprocessing data article ───────────────────────
VEREMI_PREP = {
    "citation": ("Roy, Bhattacharjee & Krejcar, Improving internet of vehicles "
                 "research: a systematic preprocessing framework for the "
                 "VeReMi dataset, Data in Brief 60:111599, 2025"),
    "venue_type": "Data article — the RF is an illustrative baseline for a "
                  "preprocessing framework, not a competitive detector",
    "dataset": "original VeReMi",
    "task": "BINARY (malicious vs benign)",
    "accuracy": 0.887, "precision": 0.871, "recall": 0.903, "f1": 0.887,
    # H.83. THE HEADLINE IS ON A DOWNSAMPLED, ARTIFICIALLY BALANCED SET.
    # Their Table 3 has two columns and we had only transcribed one. Every
    # category was downsampled to the size of the smallest, so 0.887 is not a
    # natural-class-distribution number — on the ORIGINAL distribution the same
    # model gets 0.734. Our Stage 1 binary figures are on the natural
    # distribution, so the like-for-like is closer to their 0.734 column than
    # their 0.887 one, and neither should be quoted without saying which.
    "balanced_by_downsampling": True,
    "original_distribution": {"accuracy": 0.734, "precision": 0.682,
                              "recall": 0.716, "f1": 0.698},
}

# ── SECONDARY 3: VeMisNet ────────────────────────────────────────────────────
VEMISNET = {
    "citation": ("VeMisNet: Enhanced Feature Engineering for Deep "
                 "Learning-Based Misbehavior Detection in VANETs, "
                 "J. Sensor and Actuator Networks 14(5):100, 2025"),
    "dataset": "VeReMi Extension",
    "task": "multi-class (20 attack categories)",
    "best_model": "BiLSTM",
    "accuracy": 0.9981, "f1": 0.9981,
    # H.83. Reported alongside the headline and not previously transcribed.
    # The LATENCY is the interesting one: it is the only published per-message
    # inference cost among our six papers, so it is the only external anchor
    # for our own 1.6-1.7 ms Stage 2 measurement. DIFFERENT HARDWARE and a
    # different task — cite as context for feasibility, never as a speed win.
    "inference_latency_ms": 41.76,
    "missed_attack_rate": 0.0019,
    "false_alarm_rate": 0.0005,
    "samples": 500_000,
    "scales_to": "2M samples at >99.5% accuracy",
    "caveats": ("SMOTE applied post train/test split; per-message rows; "
                "VeReMi Extension, which the NextGen authors measure as "
                "EASIER than NextGen (see CATCH_EXTENSION_VS_NEXTGEN)"),
}

PRIMARY = ("veremi_nextgen", "fl_vanet", "pqc_automotive")
SECONDARY = ("fltp", "veremi_prep", "vemisnet")
