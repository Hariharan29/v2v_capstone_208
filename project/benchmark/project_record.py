#!/usr/bin/env python3
"""
project_record.py — the measurements that lived only in prose, transcribed once
===============================================================================
Third member of the transcription family, alongside `our_offline_results.py`
(ours, offline), `paper_reference.py` (theirs) and `sweep_results.py` (ours,
runtime). Those three cover results. This one covers everything the report needs
that was previously ONLY in FINDINGS prose:

    runtime per-class detection and naming      FINDINGS 3.4, 20.2
    false-positive characterisation             FINDINGS 6, 20.4
    the train/serve dt_sender skew              FINDINGS 6.10
    CPU / thread sensitivity and inference cost FINDINGS 17.4, 27.1
    refuted hypotheses                          FINDINGS 6.4, 6.8, 6.10
    figures we published and later corrected    FINDINGS 26.1, 27.1, 20.3
    defects found, and which runs they void     FINDINGS 14.5, 15, 18.8, 19.4a
    the limitation register                     FINDINGS 6, 9, 23.6
    the experiment register                     FINDINGS 20-23
    validation evidence                         FINDINGS 10

WHY. A number that exists only inside a paragraph cannot be checked by a test,
cannot be regenerated into a table, and drifts silently — which is exactly how
H.86 put a wrong headline into four documents for weeks. Everything here is
[M] (measured by us) unless a row says otherwise, and each block names the
FINDINGS section it came from so a reader can get back to the reasoning.

NOTHING IS COMPUTED HERE. If a value can be derived from an artifact, it
belongs in the artifact-reading code in `make_tables.py`, not in this file.

Owner: benchmark
"""
from __future__ import annotations

PROVENANCE = "[M] transcribed from FINDINGS.md, 2026-08-16"

# ─────────────────────────────────────────────────────────────────────────────
# RUNTIME DETECTION, PER CLASS — FINDINGS 20.2
#
# Ranges span the six sweep cells. Detection RATE is per-class and derivable
# (the attacker's campaign log gives the denominator); the AGGREGATE runtime
# recall is not, which is why no total appears here.
# ─────────────────────────────────────────────────────────────────────────────
RUNTIME_PER_CLASS = {
    "dosAttack":            dict(rate=(0.960, 0.982), exact=(0.90, 0.93),
                                 family="same as exact", note=""),
    "randomPositionOffset": dict(rate=(0.883, 0.919), exact=(0.86, 0.89),
                                 family="1.00",
                                 note="residual error is entirely INSIDE the "
                                      "position-falsification family"),
    "reversedHeading":      dict(rate=(0.828, 0.871), exact=(0.95, 0.99),
                                 family="0.95-0.99", note=""),
    "zeroSpeedReport":      dict(rate=(0.696, 0.927), exact=(0.87, 0.91),
                                 family="see FINDINGS 20.5",
                                 note="ONE outlier cell at 10% exact "
                                      "(20v/0.25p) — unexplained, closed as "
                                      "open. Was 16.9% detection / 1% naming "
                                      "before the H.74 replay fix."),
}

# ─────────────────────────────────────────────────────────────────────────────
# EXACT vs FAMILY NAMING, PER CLASS — FINDINGS 3.4
#
# ONE run (run2_v9, 6 vehicles, threshold 0.995), 6,815 attacker-sourced
# verdicts attributed to the campaign in flight, 'unknown' excluded. The same
# predictions scored two ways.
#
# QUOTING RULE. family >= exact is ARITHMETIC — a coarser partition cannot
# score lower — so "family beats exact" is not a result. The result is the SIZE
# and the CONCENTRATION of the gap.
# ─────────────────────────────────────────────────────────────────────────────
FAMILY_NAMING_SOURCE = ("run2_v9, 6 vehicles + 1 attacker, threshold 0.995, "
                        "docker-logs-run2_v9_6Vehicles_Calibrated995.csv")
FAMILY_NAMING = {
    #                              n     exact  family
    "dosAttack":                  (1709, 0.972, 0.972),
    "feignedBraking":             (874,  0.968, 0.968),
    "dataReplay":                 (967,  0.967, 0.967),
    "randomSpeedOffset":          (896,  0.933, 0.934),
    "accelerationMultiplication": (1394, 0.831, 0.862),
    "suddenConstantSpeed":        (918,  0.000, 0.904),
    "positionMirroring":          (57,   0.035, 0.070),
}
FAMILY_NAMING_TOTAL = (6815, 0.798, 0.927)

# The three defensible denominators for the same run. They differ, and mixing
# them in one sentence has happened before.
NAMING_DENOMINATORS = {
    0.798: "6,815 attacker-sourced verdicts attributed to the campaign in "
           "flight — USE THIS ONE (shares its denominator with the family "
           "figure, so the two are comparable)",
    0.846: "all 7,131 verdicts as analyse_sweep.py reports them, including 193 "
           "true positives falling outside a campaign window",
    0.780: "a pre-H.33 pass that predates campaign attribution",
}

# ─────────────────────────────────────────────────────────────────────────────
# FALSE POSITIVES — FINDINGS 6 (L10, CLOSED as a characterised limitation)
# and FINDINGS 20.4. DO NOT REOPEN; this is the reporting record.
# ─────────────────────────────────────────────────────────────────────────────
FALSE_POSITIVES = {
    "rate_per_vehicle_minute": (0.55, 0.71),
    "rate_per_minute_6v": (0.8, 3.1),
    "rate_config": "threshold 0.9950, 6-vehicle fleet, a FIXED attack mix",
    "extremes": {
        "run1_v12": (11.0, "a flooding-heavy attack mix — the same threshold"),
        "run1_v10": (0.05, "a different mix, same threshold"),
    },
    "sweep_totals": {"verdicts": 156_763, "fp": 52,
                     "precision": (0.9990, 1.0000)},
    # The structure, which is what makes the gate work.
    "singleton_per_pair": True,
    "time_correlated": True,
    "bursts": [("09:24:45", 26), ("09:26:10", 14)],
    "burst_cell": "20v/0.25p", "burst_senders": 3,
    "shared_trigger": "NOT IDENTIFIED — reported as unexplained, closed as "
                      "open by standing decision (FINDINGS 20.5)",
    # Attribution, by SHAP on the shipped booster.
    "shap_attribution": {
        "physics consistency": 0.29,
        "timing (the three dt_sender features)": 0.13,
        "road geometry": 0.10,
        "absolute position (sender_pos_x/y)": 0.009,
        "pairing-dependent (relative_*)": 0.001,
    },
    "per_receiver_correlation": {
        "timing dispersion vs FP count": (0.967, 0.764),
        "FP allocation across identical runs": -0.104,
    },
    "gate_effect": {"before": (0.118, 0.212), "after": (0.40, 0.55),
                    "sweep_at_min_det_2": 1.0000},
}

# ─────────────────────────────────────────────────────────────────────────────
# THE dt_sender TRAIN/SERVE SKEW — FINDINGS 6.10, the CAUSE behind L10
#
# The training side is computed by `benchmark/dt_reference.py` and lives in
# results/dt_reference.json, so make_tables reads it from there. Only the
# RUNTIME side is transcribed, because it comes from container logs.
# ─────────────────────────────────────────────────────────────────────────────
DT_SKEW = {
    "training_clock": "the dataset's SIMULATED receive time "
                      "(ids_gbt_tcn/feature_engineering.py)",
    "runtime_clock": "time.time_ns() — WALL CLOCK (vehicle/vehicle.py)",
    "same_field_name": "rcvTime_ns — which is why the code does not say so",
    "training_in_band_frac": 0.996,      # 0.8-1.25 s bucket, pooled Test
    "runtime_in_band_frac": (0.68, 0.71),
    "runtime_never_seen_frac": 0.14,     # in a range training never saw
    "split_gain_share": 0.1308,
    "split_gain_detail": {"dt_sender_roll_mean": (0.0650, 5),
                          "dt_sender": (0.0504, 6),
                          "dt_sender_roll_std": (0.0154, 19)},
    "standard": "ETSI EN 302 637-2 allows CAM intervals of 100-1000 ms driven "
                "by vehicle dynamics; the dataset uses a fixed 1.0 s, which is "
                "T_GenCamMax — the SLOWEST legal rate",
    "mitigation_shipped": "DT_SENDER_CLIP_MAX=30.0 (H.53) — a practical no-op "
                          "for the shipped model (0.152% of training and ~0% "
                          "of runtime samples exceed it), retained because it "
                          "bounds a tail a real channel would produce more "
                          "often than this dataset does",
    "status": "CLOSED as a characterised limitation. The remedy needs "
              "standards-compliant beacon schedules a fixed-rate dataset "
              "cannot supply — out of scope.",
}

# ─────────────────────────────────────────────────────────────────────────────
# COMPUTE COST — FINDINGS 17.4 (threads), 20.1 (live fleet), 27.1 (Krum)
#
# THE STANDING LESSON: benchmark WARM. The Krum figure was published cold and
# was inflated ~8x; the live round rate is what caught it.
# ─────────────────────────────────────────────────────────────────────────────
THREAD_STUDY = {  # Stage 2 forward pass at a FIXED cpus: 1.0 quota
    1:  dict(stage2_ms=(1.6, 1.7), throughput="599-621 msg/s", throttle=0),
    2:  dict(stage2_ms=(1.6, 1.9), throughput="—", throttle=0),
    4:  dict(stage2_ms=(5.7, 5.9), throughput="—", throttle=None),
    24: dict(stage2_ms=(136.6, 560.0), throughput="84-335x slower",
             throttle="41-168 events, 76-243 s stalled"),
}
THREAD_STUDY_NOTE = (
    "`cpus: 1.0` is a BANDWIDTH limit, not a CPU mask, so os.cpu_count() and "
    "sched_getaffinity both still report the host's 24 cores and PyTorch sized "
    "its pool from that. The model is far too small to amortise thread "
    "coordination: one thread is optimal and more is always worse, "
    "monotonically. Fixed by common/cpu_budget.{sh,py}.")

COMPUTE = {
    "stage2_quota_1core_ms": (1.6, 1.7),
    "stage2_live_fleet_ms": (3.1, 6.3),
    "stage2_unthrottled_host_ms": (15, 25),
    "krum_round_ms_warm": {10: 82, 20: 426},
    "krum_saving_frac": (0.46, 0.57),
    "receive_path_busy": (0.03, 0.10),
    "throughput_msg_s": (8.6, 18.6),
    "per_sender_state_bytes": 6530,
    "sender_lru_bound": 2048,
    "worst_observed_senders": {"sweep": 17, "sybil": 148},
}

# ─────────────────────────────────────────────────────────────────────────────
# HYPOTHESES TESTED AND REFUTED — a reportable methodological contribution
# FINDINGS 6.4, 6.8, 6.10, 26
# ─────────────────────────────────────────────────────────────────────────────
REFUTED = [
    dict(n=1, hypothesis="receiver-relative features are out-of-distribution "
                         "because replay pairs senders and receivers that were "
                         "never paired in the recording",
         method="removed the six features, RETRAINED as V1, re-ran at a "
                "matched threshold",
         result="FP rate unchanged: 2.92/min against V0's 0.81-3.12/min",
         verdict="REFUTED", ref="H.35"),
    dict(n=2, hypothesis="a frame-invariant range_rate_error would replace the "
                         "pairing-dependent feature without losing detection",
         method="offline AUC per class against the existing top feature",
         result="loses 8 classes to 2; both apparent wins confounded by "
                "receiver staleness",
         verdict="REFUTED", ref="H.31"),
    dict(n=3, hypothesis="the model memorised absolute map coordinates",
         method="SHAP attribution on the shipped booster — no retrain needed",
         result="sender_pos_x/y are 0.9% of the upward push, despite ranking "
                "#2 and #3 by SPLIT COUNT",
         verdict="REFUTED", ref="H.36"),
    dict(n=4, hypothesis="the receiver's own state (staleness, queue depth) "
                         "drives the false positives",
         method="per-receiver correlation across runs",
         result="the per-receiver FP allocation does not even replicate "
                "across identical runs (r = -0.104)",
         verdict="REFUTED", ref="H.49"),
    dict(n=5, hypothesis="a dt_sender train/serve clock skew drives them",
         method="both code paths read, feature importance measured, then the "
                "two distributions measured in the same buckets",
         result="training is a metronome (99.6% in band), runtime is a smear "
                "(68-71%), and the three dt features carry 13.08% of Stage 1's "
                "split gain",
         verdict="CONFIRMED — this is the cause", ref="H.50/H.52"),
    dict(n=6, hypothesis="false positives are a memoryless per-message process",
         method="timestamp analysis of all 52 sweep FPs",
         result="they arrive in fleet-wide bursts (26 + 14 seconds apart) but "
                "never repeat a (receiver, sender) pair",
         verdict="REFUTED in mechanism, upheld in consequence", ref="H.75.8"),
]

REFUTED_LESSONS = (
    "Split count is a poor proxy for influence on the decision — "
    "`sender_pos_x/y` rank #2 and #3 by split count and contribute 0.9% of the "
    "error.",
    "Cheap gates before expensive commitments — three measurements costing "
    "about two days avoided two retrains and a week of harness engineering.",
    "SWEEP THE AXIS, DO NOT ARGUE ABOUT IT. Both wrong claims of the final "
    "month came from reasoning about a parameter instead of measuring it, and "
    "both were refuted by a sweep taking minutes on data already on disk.",
)

# ─────────────────────────────────────────────────────────────────────────────
# FIGURES PUBLISHED AND LATER CORRECTED
#
# This block is deliberately kept. A project that reports only its final
# numbers gives a reader no way to judge how the numbers were arrived at, and
# every row here was caught by a mechanism that is now permanent.
# ─────────────────────────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────────────────────────
# H.146 — counts that used to be transcribed into VALIDATION and went stale.
# The settings count is DERIVED, so it cannot drift again; the suite count
# cannot be derived without running the suite, so it carries its date.
# ─────────────────────────────────────────────────────────────────────────────
from common.runtime_config import SETTINGS as _SETTINGS   # noqa: E402

N_SETTINGS = len(_SETTINGS)
SUITE = {"files": 50, "checks": 1_949, "measured": "2026-08-21",
         # MACHINE-DEPENDENT by six. test_phase53's end-to-end block
         # takes the refusal path where no fleet can be brought up and
         # the success path where one can, and the success path emits
         # six more checks ([C3] x4, [C4], [C5]). The block prints
         # which path it took, so the branch is visible rather than a
         # silent skip. This figure is the one measured end to end on
         # the development machine; a fleet host reports 1,940.
         "on_fleet_host": 1_940}


CORRECTIONS = [
    dict(ref="H.94", what="the five-family collapse at accuracy 0.9566 / "
                          "macro F1 0.8485 / weighted F1 0.9519, with "
                          "SpeedFalsification at support 35,365 and DoS_Sybil "
                          "at 27,076",
         actual="accuracy 0.9573 / macro F1 0.8491 / weighted F1 0.9530, with "
                "SpeedFalsification 33,582 and DoS_Sybil 28,859",
         cause="the confusion matrix is indexed by the ARTIFACT'S label order, "
               "which ends `... zeroSpeedReport, trafficCongestionSybil` — "
               "CLASS_NAMES ends with those two the other way round. The "
               "collapse was re-indexed with CLASS_NAMES, so it put "
               "`zeroSpeedReport` (6,217 rows, SpeedFalsification) into "
               "DoS_Sybil and `trafficCongestionSybil` (8,000 rows, DoS_Sybil) "
               "into SpeedFalsification",
         caught="an independent second implementation, in make_tables.py, that "
                "read the artifact's own `labels` and disagreed",
         guard="benchmark_ids.py now uses the artifact's labels, prints a note "
               "when the order differs, and REFUSES to collapse if they are "
               "not a permutation of each other"),
    dict(ref="H.114", what="Stage 2's runtime naming degrades GRADUALLY with "
                           "round count, so there is a threshold somewhere "
                           "between 566 and 1,114 rounds",
         actual="it is OUTPUT-SPACE COLLAPSE and there is NO threshold. Placing "
                "every verdict on the round axis shows no monotonic decay — "
                "randomSpeedOffset is 97.9% at rounds 336-448 and 99.0% at "
                "1,008-1,114, while suddenStop is already at 11% by round 224. "
                "What differs is the SIZE of the output space: 0.51 normalised "
                "against 0.98 frozen, with four labels taking 95.5% of all "
                "verdicts",
         cause="two runs were compared end to end without looking inside "
               "either, so a difference in KIND read as a difference in DEGREE",
         caught="benchmark/naming_drift.py, on a log already on disk",
         guard="the round-bisection run was CANCELLED rather than run; "
               "'good at 566, collapsed at 1,114' must never be quoted as a "
               "threshold"),
    dict(ref="H.121", what="the FL attack detector's figures form one "
                           "comparable series",
         actual="they do not. FL_ATTACK_RULE changed the default from "
                "mean+2*sigma to median+5*MAD, so detector metrics before and "
                "after H.121 measure different rules",
         cause="a default was replaced because the old one was blind at >=20% "
               "penetration — an improvement, but still a break in the series",
         caught="stated at the point of change rather than found later",
         guard="FL_ATTACK_RULE=mean_sigma reproduces every run up to H.118 "
               "exactly, so the old series remains reproducible"),
    dict(ref="H.143", what="H.136's suite total began as a prediction and was "
                           "dragged by two blanket substitutions; the true "
                           "value is unrecoverable because no backup exists",
         actual="the total was COPIED from H.135, no substitution touched it, "
                "and a backup does exist — ~35 dated project_*.rar snapshots "
                "in the archive root",
         cause="the corruption audit reasoned from internal arithmetic without "
               "first checking whether a version history was available",
         caught="looking for one, three days later",
         guard="the snapshot archive is recorded in CLAUDE.md's working "
               "conventions; 'not recoverable' is a measurement and must be "
               "made before it is asserted"),
    dict(ref="H.86", what="vs CaTch: better on 12 of 14, mean F1 0.771",
         actual="better on 14 of 15, mean F1 0.765",
         cause="the figure was self-consistent with FINDINGS 2.4's per-class "
               "table, but that TABLE had gone stale — 10 of its 14 rows "
               "matched neither V0 nor V1, so it came from an intermediate "
               "run (H.42's notebook-output trap)",
         caught="regenerating the table from our_offline_results.py",
         guard="tests/test_phase46_doc_currency.py recomputes the headline and "
               "diffs it against every document on every run"),
    dict(ref="H.91.1", what="the Krum de-duplication saves 1,485 ms/round at "
                            "fleet 10 and 1.7-3.9 hours across the campaign",
         actual="82 ms at fleet 10, 426 ms at fleet 20",
         cause="the benchmark measured a COLD first call including numpy "
               "warm-up — inflated about 8x",
         caught="the live smoke run: 590 rounds in 600 s against 566 recorded "
                "is +4%, and a real 1.4 s saving is arithmetically impossible "
                "at that round rate",
         guard="benchmark warm, or the number measures the allocator"),
    dict(ref="H.73", what="Krum validity 62.7% / 8.0% / 6.1% / 0% / 0% — read "
                          "as Byzantine robustness failing at scale",
         actual="95.9% valid; the rejections were a HARNESS ARTEFACT",
         cause="an attacker that declined to poison returned the unchanged "
               "global model, so all abstainers in a round were byte-identical "
               "at pairwise distance 0 and the round tied. A binomial model on "
               "ATTACKER COUNT ALONE predicts every cell within 2 pp",
         caught="run D, at FL_POISON_ROUND_PROBABILITY=1.0",
         guard="the probability axis is RETIRED; the attacker refuses to start "
               "unless it is 1.0 (H.75.4)"),
    dict(ref="H.75.4", what="Krum parity with the benign cluster is predicted "
                            "at attack magnitude s = 0.037",
         actual="parity needs s ~ 0.0008, about 46x smaller",
         cause="the prediction divided by the benign MAXIMUM, where the score "
               "bands touch — but Krum selects the ARGMIN, so a poisoner must "
               "beat the benign MINIMUM",
         caught="sweeping the magnitude axis: 0 poisoners selected at s=0.037",
         guard="the standing lesson — sweep the axis, do not argue about it"),
    dict(ref="H.42", what="V0 and V1 were not comparable (16-way vs 15-way) "
                          "and the real gain was +0.80 pp",
         actual="both runs are 16-way; the gain is +0.93 pp, like for like",
         cause="transcribed from the notebook's SAVED OUTPUT CELLS, which are "
               "leftovers of an earlier PARTIAL execution — only 8 of 13 cells "
               "carry output and the Stage 1 figures do not match the shipped "
               "artifacts",
         caught="comparing the notebook's Stage 1 line against "
                "model/stage1_metrics_*.json",
         guard="a notebook's saved outputs are not a record of the deployed "
               "run — transcribe from the console log, verify against model/"),
    dict(ref="H.46", what="trafficCongestionSybil at runtime: naming n/a, "
                          "family accuracy 100%",
         actual="0% exact, 20% family",
         cause="the rule assumed the runtime replay was a Sybil attack. It was "
               "not — the attacker replayed every Sybil row under ONE identity, "
               "so windows filled and Stage 2 named it, 79% into the wrong "
               "family",
         caught="scoring every class from what was LOGGED instead of from what "
                "the taxonomy predicted",
         guard="H.79 implements real multi-identity Sybil; never aggregate the "
               "two modes"),
    dict(ref="H.82.10", what="raising BLACKLIST_WINDOW_S destroys precision on "
                             "the standard attack mix",
         actual="the window is INERT there — 10 s and 600 s are identical in "
                "all six cells (same TP, 0 FP, precision 1.0000)",
         cause="reasoning, not measurement. False positives never repeat a "
               "(receiver, sender) pair at ANY horizon, so a longer window "
               "cannot admit one",
         caught="a grid over 3 thresholds x 4 min_det x 6 windows, on logs "
                "already on disk",
         guard="the same standing lesson"),
    dict(ref="H.75.1/H.76", what="benchmark_ids.py printed 'NOT RUN' for the "
                                 "FL-TP protocol comparison",
         actual="the sweep had run TWICE by then",
         cause="the record and the reality disagreed and nothing checked",
         caught="reading the output of the tool that was supposed to report it",
         guard="sweep_results.py is the single home, benchmark_ids.py imports "
               "it, and test_phase41 fails if any of it stops being printed"),
]

# ─────────────────────────────────────────────────────────────────────────────
# DEFECTS FOUND AND FIXED — with the runs each one voids
# ─────────────────────────────────────────────────────────────────────────────
DEFECTS = [
    dict(ref="H.55", name="the replay wrap artefact",
         what="a replayed sender reaching the end of its trace wrapped to row 0 "
              "and TELEPORTED 144-1698 m — 62-470x its median step",
         impact="four V1 features are per-sender position deltas, so every "
                "BENIGN vehicle manufactured a position-falsification signature "
                "4-17 times per 20-minute run, in every run ever done",
         why_missed="the only trace was a logger.debug call",
         fix="reset messageID at each cursor rewind and treat a decrease as a "
             "trajectory-session boundary",
         voids="every run before H.55 — do not compare their FP counts with "
               "later runs"),
    dict(ref="H.116", name="the confidence gate is not a mitigation",
         what="continual training labels Stage 2's own predictions, gated at "
              "MIN_CONFIDENCE = 0.9",
         impact="the gate admits exactly the confident predictions, which are "
                "the ones a collapsing model is most confident about — so it "
                "SELECTS FOR the collapse it was meant to prevent, holding "
                "Stage 2 to 4-5 effective output labels whatever it is shown",
         why_missed="Decision D1 recorded self-labelling as an accepted cost "
                    "and shipped three mitigations; none of the three was ever "
                    "measured against a run long enough to show the effect",
         fix="a rehearsal anchor: 896 frozen ground-truth windows mixed into "
             "every batch, one per class before any class repeats (H.117)",
         voids="every runtime NAMING figure measured with training on and no "
               "anchor. Detection, precision and Krum results are untouched"),
    dict(ref="H.145", name="the live map was not a map",
         what="the two axes carried independent scales, heading was read as "
              "radians from +x when sender_hed is degrees on a compass bearing "
              "from +y, and two of the three legend states were produced by "
              "nothing at all",
         impact="a display-only defect — no metric reads the map — but it was "
                "the panel a reader would trust most: an 11x anisotropy on "
                "highway_7, arrows at a mean 107 degrees of error, and every "
                "marker drawn 'clean' whatever had happened to that sender",
         why_missed="the legend documented three states and nothing checked "
                    "that any of them was REACHABLE",
         fix="one scale on both axes, the compass convention the feature "
             "engine already uses, blacklisted senders emitted from the "
             "analyser, per-sender staleness from the subscriber",
         voids="nothing measured — the map has never fed a number"),
    dict(ref="H.74", name="the replay trace-length defect",
         what="senders were filtered on the PRE-dedup ROW count and the "
              "POST-dedup trace was delivered",
         impact="the flat table carries one row per RECEIVING vehicle, so the "
                "inflation is the number of vehicles in range — 2.3x on "
                "highway_2 up to 69.4x on highway_7. A threshold of "
                "WINDOW_SIZE against rows therefore excluded nothing: senders "
                "delivering ONE message passed it, Stage 2 could never fill a "
                "window, and the container reported 'unknown' forever",
         why_missed="the draw is DETERMINISTIC (id % n), so it reproduced "
                    "exactly every run and looked like a stable property",
         fix="count distinct messageID, as an Arrow aggregate",
         voids="every draw moved — runs before H.74 are not sender-for-sender "
               "comparable with runs after it. This, not sampling, is the real "
               "cause of zeroSpeedReport at 0-1% exact naming"),
    dict(ref="H.56 (1)", name="the FL train/serve scaling mismatch",
         what="the replay buffer stored UNSCALED windows",
         impact="federated training saw sender_pos_y around 454,574 while "
                "inference served it around 0",
         why_missed="it was written as a requirement and never implemented; "
                    "nothing compared the two paths",
         fix="one definition of Stage 2 preprocessing (_stage2_numeric_block)",
         voids="ALL FL metrics from before H.56"),
    dict(ref="H.56 (2)", name="dropout on the live detector",
         what="fit() left the shared Stage 2 model in TRAIN mode",
         impact="dropout p=0.25 active on the live detector",
         why_missed="the model is shared between the trainer and the detector "
                    "and nothing asserted its mode",
         fix="guarded by ids_inference.stage2_lock(); the model stays in eval()",
         voids="ALL FL metrics from before H.56"),
    dict(ref="H.75.10", name="a passthrough with an EMPTY default",
         what="compose rendered \"${REPLAY_SUBSET:-}\", which SETS the variable "
              "to an empty string, and os.environ.get(NAME, default) applies "
              "its default only when the name is ABSENT",
         impact="every vehicle died at generator construction while attackers "
                "ran normally",
         why_missed="the suite's 909 checks all passed — no test ran the real "
                    "startup path under the environment COMPOSE RENDERS",
         fix="read such settings as os.environ.get(NAME) or default",
         voids="nothing measured — it was caught by a smoke run before any "
               "result depended on it"),
    dict(ref="H.69", name="PyTorch sized its thread pool from the HOST",
         what="cpus: 1.0 is a bandwidth limit, not a CPU mask, so the container "
              "still saw 24 cores",
         impact="Stage 2 at 5,077-5,354 ms instead of 2.3 ms — about 2,300x — "
                "with 877 replay discards and dosAttack detection at 0.6%",
         why_missed="the figures looked like an honest small-CPU result rather "
                    "than a misconfiguration",
         fix="common/cpu_budget.{sh,py} — a cgroup-quota read plus a thread cap",
         voids="every 'constrained' column in FINDINGS 17.1"),
    dict(ref="H.84", name="the alert path did not bind identity",
         what="the alert consumer verified the message but did not check the "
              "signing key against the blacklist",
         impact="a blacklisted vehicle's alerts were still honoured",
         why_missed="the blacklist was keyed on the claimed sender id",
         fix="verify_and_decrypt_with_identity, gated on the signature key",
         voids="nothing — no recorded result depended on the alert path"),
    dict(ref="H.90", name="per-sender state grew without bound",
         what="6.53 KB retained per distinct sender_id, permanently, across "
              "five parallel maps",
         impact="3.8 MB at the shipped default; 283 MB per receiver against "
                "the full 44,408-phantom pool a Sybil attacker can draw on",
         why_missed="inert at recorded scale — the worst observed sender count "
                    "at one receiver is 17 in the sweep and 148 under Sybil",
         fix="an LRU bound on COUNT (never a timeout, which could evict a live "
             "slow sender and turn a named verdict into 'unknown')",
         voids="nothing"),
]

# ─────────────────────────────────────────────────────────────────────────────
# THE LIMITATION REGISTER — everything we cannot claim, and why
# ─────────────────────────────────────────────────────────────────────────────
LIMITATIONS = [
    dict(id="L10", title="runtime false positives",
         state="CLOSED as a characterised limitation",
         detail="0.55-0.71 FP per vehicle-minute under a fixed attack mix. "
                "Cause measured on both sides: dt_sender comes from a "
                "simulated clock in training and wall clock at runtime.",
         consequence="mitigated by the H.47 gate, which raises blacklist "
                     "precision from 0.118-0.212 to 0.40-0.55, and to 1.0000 "
                     "on the sweep",
         remedy="needs standards-compliant beacon schedules the fixed-rate "
                "dataset cannot supply — OUT OF SCOPE"),
    dict(id="LIM-HW", title="no automotive hardware measurement",
         state="OPEN, and unresolvable with the equipment available",
         detail="every automotive figure is published, reported or estimated. "
                "We have never run on automotive silicon.",
         consequence="all hardware tables ship with [P]/[R]/[E] tags; the "
                     "AURIX TC4Dx is modelled by clock-scaling the TC375 and "
                     "gets NO credit for its PQC accelerator, so it is a "
                     "worst-case lower bound and not a prediction",
         remedy="the accelerator's throughput is the single most valuable "
                "missing datapoint in this work — name it as future work"),
    dict(id="LIM-NAMING", title="subtype naming collapses under continual "
                                "training",
         state="FIXED by the rehearsal anchor (H.117), validated (H.118), with "
               "one characterised residual",
         detail="local weight updates on self-labelled data hold Stage 2 to "
                "3.9-5.4 effective output labels whatever it is shown, against "
                "11.27 for an untrained model shown 13 classes. Per-session, "
                "so the sweep's separate cells never showed it.",
         consequence="every runtime naming figure measured before H.117 holds "
                     "FOR SESSIONS OF THAT LENGTH and must not be "
                     "extrapolated to a continuously running fleet. Detection, "
                     "precision, FP counts and every Krum result are "
                     "untouched — none depend on the subtype label",
         remedy="anchored runs reach 90.5% exact against a frozen ceiling of "
                "95.7% on the same ten classes. The residual is ONE class, "
                "constantPositionOffset, and is CLOSED as a characterised "
                "cost — CONTINUAL_ANCHOR_RATIO will not be swept"),
    dict(id="LIM-DETECT", title="the FL attack detector has two cases nothing "
                                "fixes",
         state="OPEN, bounded, and confined to NAMING poisoners",
         detail="under coordinated poisoning the sign INVERTS — identical "
                "updates score 0.0000 and the attackers become the LOW group, "
                "so every high-outlier rule accuses the honest client. At 90% "
                "independent penetration the poisoner margin (1.35x) is "
                "smaller than the natural benign spread (1.9x)",
         consequence="none for robustness: Krum takes an argmin, not a "
                     "z-score, and selected an honest client in 1,283 of 1,283 "
                     "rounds. This subsystem names poisoners and nothing more",
         remedy="the coordinated case is already refused by "
                "KRUM_COLLAPSE_DUPLICATES; the 90% case is a signal-to-noise "
                "limit, not a rule choice"),
    dict(id="LIM-ORDER", title="log ordering resolves to whole seconds before "
                               "H.114.2",
         state="CHARACTERISED, and fixed for every capture from H.114.2 on",
         detail="the capture dropped Docker's nanosecond field and the parser "
                "had no fractional group — either alone loses it. 100% of "
                "108,250 timestamped lines share their second with another "
                "container",
         consequence="swept over 5 seeds: the headline tier is INVARIANT "
                     "(verdicts, precision, campaigns, the naming histogram) "
                     "and only campaign-attributed metrics move — detection "
                     "rate by <= 0.71 pp, naming by <= 0.30 pp",
         remedy="`-t` at every capture site AND a widened RE_TS, both shipped. "
                "NOT retrofittable: the nanosecond data never survived "
                "`docker compose down -v`, so older logs keep the bound"),
    dict(id="LIM-RECALL", title="runtime recall is not derivable",
         state="STRUCTURAL",
         detail="vehicles log verdicts, not a denominator of attacker messages "
                "received-but-not-flagged",
         consequence="no aggregate runtime recall is stated anywhere; "
                     "per-class detection rate IS derivable and is reported",
         remedy="use Stage 1's offline Test recall (0.7172 for V1) and say "
                "that is what it is"),
    dict(id="LIM-SYBIL", title="the consequence layer does not fire on "
                                "multi-identity Sybil",
         state="MEASURED, with a named and unscheduled remedy",
         detail="detection works (99.7% stage1_only) and the H.47 gate "
                "produces 0 blacklists, because it accumulates per (receiver, "
                "sender) pair and the phantom identity IS the sender key",
         consequence="no single value of MIN_DET serves both this and the "
                     "standard attack mix. The window axis is free and buys a "
                     "factor, not immunity",
         remedy="an AGGREGATE signal keyed on rate of distinct NEW identities "
                "per receiver per unit time, ALONGSIDE the per-sender gate"),
    dict(id="LIM-PROV", title="Sybil provisioning is not modelled",
         state="SCOPE",
         detail="the phantoms share one process, one keypair and one Redis "
                "connection",
         consequence="this reproduces the DETECTION-SIDE structure only; "
                     "obtaining many valid credentials is out of scope",
         remedy="none planned — it is a PKI question, not a detection one"),
    dict(id="LIM-MTU", title="MODE_SECURE fragments the MTU",
         state="A STATED COST, not a defect",
         detail="6,542 B wire payload against 1,982 B in normal mode — five "
                "datagrams at a 1500 B Ethernet MTU, and it still fragments "
                "on CAN-XL at 2048 B",
         consequence="the TI TM4C1294 hybrid-IKEv2 precedent deliberately kept "
                     "its growth UNDER the MTU; we are well past it",
         remedy="none — it is a consequence of FALCON-1024 signatures plus "
                "hybrid KEM material, and belongs in the paper as a cost"),
    dict(id="LIM-ROT", title="identity rotation is never validated in Docker",
         state="OPEN",
         detail="ECDSA and FALCON-1024 rotate every 3-4 epoch beacons "
                "(30-60 s); the FALCON-512 root never rotates",
         consequence="verified by unit test, NOT by a multi-container run",
         remedy="one run with rotation instrumented"),
    dict(id="LIM-OPEN1", title="the zeroSpeedReport naming outlier",
         state="CLOSED AS OPEN — do not reopen",
         detail="10% exact naming in 20v/0.25p against 87-91% in every other "
                "cell",
         consequence="reported as unexplained, with the obvious hypothesis "
                     "(the H.74 draw) tested and ruled out",
         remedy="an unexplained observation stated cleanly is stronger "
                "evidence than a speculative cause"),
    dict(id="LIM-OPEN2", title="the shared trigger behind the FP bursts",
         state="CLOSED AS OPEN — do not reopen",
         detail="the 40 FPs in 20v/0.25p arrived in two fleet-wide bursts, 26 "
                "at 09:24:45 and 14 at 09:26:10, across three senders",
         consequence="fleet-wide synchronisation with singleton per-pair "
                     "incidence is everything the data support",
         remedy="future work would look at fleet level rather than per "
                "receiver"),
    dict(id="LIM-TS", title="log timestamps are whole seconds, so campaign "
                            "attribution carries a bounded ambiguity",
         state="CHARACTERISED — accepted for the existing corpus, fixed for "
               "future runs",
         detail="the capture drops Docker's nanosecond time field (no -t) and "
                "the analyser's timestamp pattern has no fractional-second "
                "group, so ordering resolves to whole seconds. Measured on the "
                "smoke log: 100% of 108,250 timestamped lines share their "
                "second with another container, the busiest second holds 351 "
                "lines across 11 containers, and 118 verdicts (2.25%) fall in "
                "a second containing a campaign boundary",
         consequence="re-interleaving within each second at random, preserving "
                     "every container's own order, across 5 seeds: the verdict "
                     "tier is INVARIANT (5,250 verdicts, 0 FP, precision "
                     "1.0000, identical naming histogram, 9/7 campaigns). Only "
                     "campaign-attributed metrics move — per-class detection "
                     "rate by at most 0.71 pp and naming accuracy by at most "
                     "0.30 pp",
         remedy="capture with -t and widen the timestamp pattern, adopted for "
                "ALL FUTURE RUNS. NOT retrofitted — the nanosecond data never "
                "survived `docker compose down -v`, and a re-run to move "
                "per-class rates by under a point is not justified"),
]

# ─────────────────────────────────────────────────────────────────────────────
# THE EXPERIMENT REGISTER — every recorded run, and the configuration that
# makes it comparable. A cell run under different settings is a different
# experiment, not a comparable row.
# ─────────────────────────────────────────────────────────────────────────────
EXPERIMENTS = [
    dict(name="Offline training (V1)", date="2026-08-04",
         setup="4 scenarios, full VeReMi NextGen, held-out Test split",
         scale="n = 4,600,344 Stage 1 test messages",
         point="Stage 1 threshold 0.9681 (calibrated)",
         section="FINDINGS 2", status="the deployed model"),
    dict(name="Penetration x fleet sweep", date="2026-08-14",
         setup="highway_7 / Test, 600 s per cell, cpus 1.0, channel model OFF, "
               "4 pinned attack classes",
         scale="6 cells, 156,763 verdicts",
         point="0.9950", section="FINDINGS 20",
         status="CURRENT — supersedes FINDINGS 18.3-18.6"),
    dict(name="Byzantine detection-margin curve", date="2026-08-14",
         setup="one cell (fleet 10, 25% penetration) swept across attack "
               "MAGNITUDE 1.0 / 0.3 / 0.1 / 0.037 / 0.01",
         scale="3,516 scored Krum rounds",
         point="0.9950", section="FINDINGS 20.3",
         status="CURRENT — the strongest FL result"),
    dict(name="Majority Byzantine", date="2026-08-14",
         setup="9 attackers + 1 benign, two cells at KRUM_F=9 and KRUM_F=1",
         scale="186 rounds in the runnable cell",
         point="0.9950", section="FINDINGS 21",
         status="CURRENT — quote the geometry, never the tolerance"),
    dict(name="Coordinated FL poisoning", date="2026-08-14",
         setup="9 coordinated attackers + 1 benign, collapse ON and OFF",
         scale="538 rounds across both cells",
         point="0.9950", section="FINDINGS 23",
         status="CURRENT — a denial of service, not model corruption"),
    dict(name="Multi-identity Sybil", date="2026-08-14",
         setup="5 vehicles + 2 attackers, 300 phantom identities, 600 s",
         scale="1,209 verdicts, 162 phantoms flagged",
         point="0.9950", section="FINDINGS 23.6",
         status="CURRENT — detection works, consequence does not"),
    dict(name="Post-fix smoke run", date="2026-08-15",
         setup="8 vehicles + 2 attackers, 600 s, ATTACK_MODE=random "
               "(6 classes, NOT the sweep's pinned 4)",
         scale="5,250 verdicts, 590 Krum rounds",
         point="0.9950", section="FINDINGS 27",
         status="a BUILD CHECK, not a result — its verdict count and naming "
                "must not be compared with the sweep"),
    # H.146 — the runs behind FINDINGS 31, none of which had a row here.
    dict(name="Continual-training baseline (WSL)", date="2026-08-18",
         setup="4 vehicles + 1 attacker, 45 min, continual training ON, "
               "9 classes",
         scale="1,114 Krum rounds, 5,424 verdicts",
         point="0.9950", section="FINDINGS 31.1",
         status="the run that EXPOSED the output-space collapse — its naming "
                "figures are the degraded column, never a result"),
    dict(name="Frozen control", date="2026-08-19",
         setup="identical fleet and host, CONTINUAL_TRAINING_ENABLED=0, "
               "75 min, 13 classes",
         scale="4,954 rounds, 10,016 verdicts, 0 FP",
         point="0.9950", section="FINDINGS 31.3",
         status="ISOLATES the cause. Longer on every axis than the baseline, "
                "so time, message volume and replay laps are ruled out. Its FL "
                "metrics carry NO robustness information (4,954/4,954 "
                "degenerate by construction)"),
    dict(name="Anchor validation (final_anchor_001)", date="2026-08-19",
         setup="Harsha-3, 20 clients (15 benign + 5 attackers), KRUM_F=5, "
               "10 pinned classes, 2 h, rehearsal anchor ON",
         scale="1,283 rounds, 354,605 verdicts, 6 FP",
         point="0.9950", section="FINDINGS 31.11",
         status="CURRENT — all 9 pre-registered criteria met; 10.75 effective "
                "output labels against a 3.9-5.4 ceiling"),
    dict(name="Anchor reproduction (dash_v1)", date="2026-08-19",
         setup="15 benign + 5 attackers, 900 s, ATTACK_MODE=random "
               "(12 classes, a mix nobody chose in advance)",
         scale="164 rounds, 30,512 verdicts, 0 FP",
         point="0.9950", section="FINDINGS 31.11a",
         status="corroboration at one eighth the length — does NOT supersede "
                "the validating run and is not an improvement on it"),
    dict(name="Detector-rule validation (det_v1 / det_v2)", date="2026-08-19",
         setup="20 clients / 5 attackers, FL_ATTACK_RULE=median_mad, plus a "
               "clean-fleet cell that is structurally inconclusive",
         scale="150 rounds diffed against the recomputed rule",
         point="0.9950", section="FINDINGS 31.13",
         status="conformance, not a result: 100% poisoner recall, 0.13% "
                "single-round false-flag rate against an offline 0.54%"),
]

SMOKE_RUN = {
    "date": "2026-08-15", "build": "carrying H.84-H.91",
    "fleet": "8 vehicles + 2 attackers", "duration_s": 600,
    "verdicts": 5_250, "precision": 1.0000, "fp": 0,
    "replay_discards": 0, "lru_evictions": 0, "stage2_train_mode_errors": 0,
    "tracebacks": 0, "crypto_symmetric": "16/16",
    "krum": "583/590 valid",
    "fl_attack_detector": "named BOTH attackers as persistent poisoners",
    "caveat": "ATTACK_MODE=random (6 classes), not the sweep's pinned 4 — so "
              "this is NOT the FINDINGS 20.1 cell and its verdict count and "
              "naming must not be compared to it",
}

# ─────────────────────────────────────────────────────────────────────────────
# VALIDATION EVIDENCE — what is actually checked, and what is not
# ─────────────────────────────────────────────────────────────────────────────
VALIDATION = [
    dict(what="Automated test suite", how=f"{SUITE['files']} files, "
                                          f"{SUITE['checks']:,} checks, "
                                          f"nothing skipped",
         status=f"[M] passing, measured {SUITE['measured']}"),
    dict(what="Batch-vs-streaming feature parity",
         how="77,906 real messages replayed through BOTH engines",
         status="[M] 0 field-level mismatches"),
    dict(what="Configuration surface",
         how=f"{N_SETTINGS} settings; the registry, compose and the Python "
             f"call site are asserted equal",
         status="[M] 0 undeclared environment variables in the runtime"),
    dict(what="Frozen contract drift",
         how="class names, feature columns, family map and window size are "
             "each defined exactly once and identity-checked",
         status="[M] enforced at import and in tests"),
    dict(what="Document currency",
         how="live values recomputed from the code and diffed against every "
             "document",
         status="[M] enforced on every run (the H.86 class of error)"),
    dict(what="Reproduction comparability",
         how="preflight_reproduce.py compares the machine's settings against "
             "MEASURED_UNDER before a run starts",
         status="[M] 26 ok, 1 warn, 0 fail"),
    dict(what="Real multi-container Docker execution",
         how="every runtime number comes from containers over Redis, never a "
             "simulator",
         status="[M]"),
    # H.146 — the two things FINDINGS 31 validated, neither of which had a row.
    dict(what="Stage 2 output space under continual training",
         how="effective output labels (exp of label entropy) measured over ten "
             "runs against a criterion fixed BEFORE the validating run",
         status="[M] ceiling 3.9-5.4 without the anchor; 10.75 with it"),
    dict(what="FL attack detector rule",
         how="four candidate rules replayed over 2,801 archived Krum rounds "
             "spanning 20-90% penetration, then a live conformance cell",
         status="[M] median+5*MAD adopted; metrics before and after H.121 are "
                "NOT comparable"),
    dict(what="Automotive hardware", how="—",
         status="[X] NEVER — see LIM-HW"),
    dict(what="Identity rotation end to end", how="unit test only",
         status="[X] not validated in Docker — see LIM-ROT"),
]

# ─────────────────────────────────────────────────────────────────────────────
# THE CRYPTO BENCHMARK PROVENANCE PROBLEM (found 2026-08-16)
#
# Three crypto latency records exist and NO TWO AGREE. They are three separate
# executions of benchmark_crypto.py on the same host at different times, and
# FALCON's rejection sampling plus a 5-iteration sample make the spread large.
# Sizes agree everywhere and are unaffected; only TIMINGS differ.
#
# This is recorded rather than silently resolved: picking one and deleting the
# others would repeat H.86 (a number whose source nobody can check).
# ─────────────────────────────────────────────────────────────────────────────
CRYPTO_RUN_DISCREPANCY = {
    # ── RESOLVED 2026-08-16 (H.98) ──────────────────────────────────────────
    # A fourth run settled it, and the answer was not "one of the three was
    # right". It was that NONE of them recorded its machine, and the machine is
    # most of the difference: the new run on Harsha-3 is 2-2.5x faster than the
    # shipped record on EVERY primitive, uniformly, with byte-identical sizes.
    # Uniform speed-up + identical sizes = same code, different silicon.
    "resolved": True,
    "resolution_ref": "H.98",
    "resolution": (
        "SUPERSEDED, not adjudicated. The three legacy records are retired to "
        "benchmark/results/superseded/ and the shipped record is the "
        "2026-08-16 run on Harsha-3: 200 iterations, pqcrypto 0.3.4, medians "
        "reported, full provenance in `_meta`. It was NOT chosen for being "
        "faster — it was chosen because it is the only record that names its "
        "machine, its library versions and its sample size, and because that "
        "machine is the one every RUNTIME number in FINDINGS 20-23 came from."),
    "why_the_old_ones_disagreed": (
        "They were almost certainly measured on a different (slower) host from "
        "each other and from the sweep machine, and none recorded which. The "
        "sweep machine could not even import FALCON until H.97, so no crypto "
        "record ever came from it before this one."),
    "unexpected_benefit": (
        "The crypto latencies and the runtime detection numbers now describe "
        "the SAME machine for the first time. Previously the paper's crypto "
        "section and its runtime section were measured on different hosts and "
        "nobody had noticed."),
    "runs": {
        "results/crypto_benchmark.txt": dict(
            iterations=60, falcon512_sign=9.648, falcon1024_sign=20.789,
            e2e_normal_sign=0.089, e2e_secure_sign=21.027, wire=(1953, 6509)),
        "results/crypto_benchmark.json": dict(
            iterations=5, falcon512_sign=5.998, falcon1024_sign=13.146,
            e2e_normal_sign=0.308, e2e_secure_sign=13.243, wire=(1982, 6542)),
        "FINDINGS 4.3 / METRICS 4": dict(
            iterations=60, falcon512_sign=7.709, falcon1024_sign=15.893,
            e2e_normal_sign=0.059, e2e_secure_sign=17.557, wire=(1953, 6517)),
    },
    "what_agrees": "ALL key and signature SIZES, in every record, and the "
                   "qualitative conclusions: escalation costs 1-2 orders of "
                   "magnitude in signing latency and 3.3x in bandwidth, "
                   "verification is CHEAPER in secure mode, and the KEM is "
                   "negligible in both",
    "why": "FALCON signing is rejection-sampling based and genuinely variable "
           "— 15.9 / 16.3 / 20.8 / 25.4 ms measured for the identical "
           "operation on one host — and a 5-iteration sample cannot pin it",
    "consequence": "the FIGURES (fig1, fig2) and the generated crypto tables "
                   "read the JSON; FINDINGS 4.3 and METRICS 4 quote a third "
                   "set. They must not be mixed in one sentence.",
    "resolution": "ONE re-run of benchmark_crypto.py at >=60 iterations, "
                  "writing both .txt and .json, then regenerate the figures "
                  "and tables and update FINDINGS 4.3 and METRICS 4 from it. "
                  "NOT DONE — it must run on the recorded host class, and it "
                  "changes every [M] crypto latency in the paper.",
    "shipped_now": {
        "source": "results/crypto_benchmark.json",
        "host": "Harsha-3 (Linux WSL2 x86_64) — the sweep machine",
        "iterations": 200, "statistic": "median",
        "pqcrypto": "0.3.4", "measured_utc": "2026-08-16T15:48:11Z",
        "falcon512_sign": 2.522, "falcon1024_sign": 5.509,
        "e2e_normal_sign": 0.110, "e2e_secure_sign": 5.722,
        "wire": (1982, 6542),
    },
    "status": "RESOLVED (H.98) — superseded by a fully-provenanced run",
}
