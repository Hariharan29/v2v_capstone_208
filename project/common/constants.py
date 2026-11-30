"""
constants.py — System-wide numeric constants (V2X IDS project)
==============================================================
Single source of truth for all magic numbers.
Import from here instead of redefining in individual modules.

BUILD_PLAN.md Phase 6 (constants consolidation): CLASS_NAMES/N_CLASSES/
BENIGN_CLASS_IDX are now defined in class_taxonomy.py (the class-taxonomy
source of truth) and re-exported below for existing consumers that import
them from here — see tests/test_phase6_constants.py for the automated
drift check ensuring none of these are ever redefined in more than one place.

BUILD_PLAN.md Part D / Phase 10: FEATURE_COLS (17, sender-only, 2D) is
replaced by the two-stage GBT+TCN IDS's engineered feature set (31 numeric +
2 categorical, 3D position, sender AND receiver). NUMERIC_FEATURE_COLS /
CATEGORICAL_FEATURE_COLS below MUST match
ids_gbt_tcn/feature_engineering.py's NUMERIC_FEATURE_COLS /
CATEGORICAL_FEATURE_COLS exactly, column-for-column, in order — that file
(and gbt-tcn_v1.ipynb's own copy of it) is the TRAINING-side source of
truth; this is the RUNTIME's copy. A mismatch here would silently feed the
model different features than it was trained on, which is exactly the drift
tests/test_phase6_constants.py's static scan exists to catch — extended in
this phase to also flag it if these two lists (or WINDOW_SIZE/STRIDE/
ROLLING_WINDOW) ever diverge from the training-side module.

Owner: Shared (frozen — team-wide contract)
"""


import os

from common.class_taxonomy import (  # noqa: F401 (re-export)
    CLASS_NAMES,
    BENIGN_CLASS_IDX,
    N_CLASSES,
    N_ATTACK_CLASSES,
    STAGE2_CLASS_NAMES,
    N_STAGE2_CLASSES,
    SYBIL_CLASS_NAME,
    BENIGN_CLASS_NAME,
    STAGE1_ONLY_CLASSES,
    is_stage1_only,
    # H.38 — the behavioural family map. Re-exported here (never
    # redefined) so consumers that already import from constants.py do
    # not need a second import path; class_taxonomy.py owns it.
    ATTACK_FAMILY,
    FAMILY_NAMES,
    N_FAMILIES,
    UNKNOWN_FAMILY,
    family_of,
)

# ── Feature space (BUILD_PLAN.md Part D / Phase 10, revised H.32, FROZEN H.39) ─
# Order matters — this is the exact column order the Stage 1 GBT and the
# Stage 2 TCN were trained on (gbt-tcn_v1.ipynb cell 6 / feature engineering),
# and ids_inference.py RAISES if it disagrees with the shipped
# stage1_feature_cols_*.json, so drift fails at model load rather than
# silently producing garbage probabilities.
#
# ONE FEATURE SET. H.39 removed the FEATURE_SET env switch: model/ ships V1
# artifacts and nothing else, so a v0 runtime selected a column list for a
# model that does not exist. The switch had to be set identically on THREE
# services in EVERY compose file (9 places) and its absence surfaced as a
# torch shape error in the first FL round, not as a startup message. The
# training side keeps the choice — see ids_gbt_tcn/feature_engineering.py's
# TRAIN_FEATURE_SET, deliberately named differently so a shell export left
# over from a notebook run cannot reach a container.
#
# THE SIX COLUMNS V1 DROPPED (BUILD_PLAN H.31/H.32) — one rule: anything
# computed from sender AND receiver state together, plus raw receiver map
# coordinates. Kept below as V1_DROPPED_FEATURES because the online engine
# still COMPUTES them for diagnostics and filters them out; the name is also
# how H.31/H.35 refer to them.
#
#   relative_distance        hypot(sender_pos - receiver_pos). At runtime the
#                            receiver is never the vehicle a message was
#                            recorded against, and containers replay from four
#                            different SUMO maps with independent coordinate
#                            origins — so this subtracts coordinates from
#                            unrelated frames. Not an unusual value: a
#                            dimensionally meaningless one. Training bounds it
#                            by radio range (~300 m); runtime gives kilometres.
#   relative_speed_diff      Not meaningless, but distribution-shifted: in
#   relative_heading_diff    training these compare CO-LOCATED vehicles (similar
#                            speeds, shared road direction, so both concentrate
#                            near zero); under cross-map pairing they compare
#                            unrelated vehicles and spread out.
#   receiver_pos_x/y/z       Raw absolute map coordinates of the LISTENER. They
#                            carry no misbehaviour signal — a model can only
#                            memorise map regions with them — and they are the
#                            stale half of the receiver-staleness artefact
#                            measured in H.31 (receiver position lags its own
#                            reported velocity by 12-23 m/s under flooding and
#                            replay traffic). receiver_pos_z had 0 splits in the
#                            V0 booster: it was dead weight regardless.
#
# WHAT DELIBERATELY STAYS:
#   receiver_spd/acl/hed, receiver_drivers_profile — the receiver's OWN state.
#   Same distribution regardless of pairing, genuinely known by a real vehicle,
#   and they are the only features that differ between vehicles receiving the
#   same broadcast. Removing them would make every FL client's update byte-
#   identical and collapse Krum entirely (H.29).
#
# Measured cost of dropping the six: ~2.2% of V0 Stage 1's total split gain.
# Measured benefit: subtype naming 63% -> 79.8% (FINDINGS §3.4). It did NOT
# fix the runtime false positives — that hypothesis was refuted in H.35.
# ── Inter-message interval bounds (Requirements §1.3, implemented H.53) ──────
# §1.3 mandates that the Δt feature be "clipped to a sane range (e.g. [0, 30] s)".
# It never was. Measured consequences of leaving it unbounded:
#   - training dt_sender reaches 6.0 s at p99 on highway_2 and far higher in the
#     tail, where a sender leaves and re-enters radio range
#   - runtime dt_sender reached 44 s in run1_v14
# Neither is an inter-MESSAGE interval in any useful sense; both are "this
# sender was gone for a while", which the model should see as one saturated
# category rather than as a continuum it can split on arbitrarily.
#
# Clipping is applied IDENTICALLY in ids_gbt_tcn/feature_engineering.py (batch)
# and common/feature_engineering_online.py (streaming). A clip on one side only
# would be a train/serve skew of exactly the kind H.52 measured.
#
# NOTE this does NOT address the H.52 finding. That skew is at the LOW end
# (runtime queueing puts 14% of benign traffic below 0.8 s, where training has
# 0.000), and no upper clip touches it.
DT_SENDER_CLIP_MIN = 0.0
DT_SENDER_CLIP_MAX = float(os.environ.get("DT_SENDER_CLIP_MAX", "30.0"))

V1_DROPPED_FEATURES = (
    "receiver_pos_x", "receiver_pos_y", "receiver_pos_z",
    "relative_distance", "relative_speed_diff", "relative_heading_diff",
)

NUMERIC_FEATURE_COLS = [
    "sender_pos_x", "sender_pos_y", "sender_pos_z",
    "sender_spd", "sender_acl", "sender_hed",
    "sender_distance_to_road_edge",
    "receiver_spd", "receiver_acl", "receiver_hed",
    "dt_sender", "pos_consistency_error", "spd_consistency_error",
    "heading_consistency_error", "pos_delta_mag",
    "sender_spd_roll_mean", "sender_spd_roll_std",
    "sender_acl_roll_mean", "sender_acl_roll_std",
    "sender_hed_roll_mean", "sender_hed_roll_std",
    "pos_delta_mag_roll_mean", "pos_delta_mag_roll_std",
    "dt_sender_roll_mean", "dt_sender_roll_std",
]
# Unchanged by V1: receiver_drivers_profile is the receiver's own attribute,
# not a sender-x-receiver combination.
CATEGORICAL_FEATURE_COLS = ["sender_drivers_profile", "receiver_drivers_profile"]

# Categorical encoding for sender_drivers_profile/receiver_drivers_profile —
# MUST match ids_gbt_tcn/windowing.py's DRIVERS_PROFILE_CATEGORIES/
# DRIVERS_PROFILE_TO_CODE/UNKNOWN_PROFILE_CODE exactly (also embedded in
# gbt-tcn_v1.ipynb cell 8): the TCN's categorical embedding layers were
# trained against these exact integer codes, in this exact order.
DRIVERS_PROFILE_CATEGORIES = ["NORMAL", "CAUTIOUS", "AGGRESSIVE"]
DRIVERS_PROFILE_TO_CODE    = {c: i for i, c in enumerate(DRIVERS_PROFILE_CATEGORIES)}
UNKNOWN_PROFILE_CODE       = len(DRIVERS_PROFILE_CATEGORIES)  # reserved index for unseen/missing

# Stage 1 (LightGBM) uses a DIFFERENT categorical encoding than Stage 2's
# DRIVERS_PROFILE_TO_CODE above — do not use one where the other is needed.
# gbt-tcn_v1.ipynb's Stage 1 training does `df[c] = df[c].astype("category")`
# with NO explicit categories list, so pandas assigns codes by ALPHABETICAL
# order of whatever values are present (AGGRESSIVE, CAUTIOUS, NORMAL), not
# DRIVERS_PROFILE_CATEGORIES' declared order. The shipped stage1_gbt_*.txt
# is the NATIVE LightGBM booster format (not the .joblib sklearn wrapper),
# which does not embed a pandas_categorical mapping at all — Booster.predict()
# on a raw array expects pre-encoded integers matching whatever LightGBM saw
# at train time. Verified empirically (not assumed): a real LGBMClassifier
# fit on pandas-categorical columns, then reloaded via
# Booster(model_file=...) and predict()'d on a raw numpy array — using this
# alphabetical mapping matches the sklearn wrapper's own predict_proba()
# exactly (max diff 0.0); using DRIVERS_PROFILE_TO_CODE's order instead
# shifts predicted probabilities by up to 0.95 on the same inputs.
STAGE1_DRIVERS_PROFILE_TO_CODE = {
    c: i for i, c in enumerate(sorted(DRIVERS_PROFILE_CATEGORIES))
}

# FEATURE_COLS kept as the combined, ordered list (numeric then categorical)
# for consumers that don't need the numeric/categorical split — e.g. logging,
# or any code ported from the old 17-feature convention that just wants "all
# the columns, in order".
FEATURE_COLS = NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS

N_NUMERIC_FEATURES     = len(NUMERIC_FEATURE_COLS)      # 25
N_CATEGORICAL_FEATURES = len(CATEGORICAL_FEATURE_COLS)  # 2
N_FEATURES             = len(FEATURE_COLS)              # 27 — derived, not hardcoded

# ── Windowing (Stage 2 TCN sequence length + supporting rolling-feature knobs) ─
WINDOW_SIZE    = 15   # temporal sequence length fed into the TCN (was 5)
STRIDE         = 5    # window stride when building overlapping training windows
ROLLING_WINDOW = 5    # trailing window size for the *_roll_mean/*_roll_std features
MIN_GROUP_SIZE = WINDOW_SIZE   # a (subset, sender_id) group shorter than this
                                # can never produce a Stage 2 window at all —
                                # see class_taxonomy.py's SYBIL_CLASS_NAME note.

# ── Replay buffer limits (vehicle-side continual learning) ────────────────────
REPLAY_BUFFER_BENIGN_MAX  = 3000   # max benign samples retained in ring buffer
REPLAY_BUFFER_ATTACK_MAX  = 1000   # max attack samples retained in ring buffer
REPLAY_RATIO              = 0.3    # fraction of training data drawn from old replay

# ── FL poisoning constants ────────────────────────────────────────────────────
FL_POISON_NOISE_SCALE = 0.05       # std of Gaussian noise added to poisoned weights
FL_POISON_LOCAL_EPOCHS = 2         # local epochs for poisoned training


# ── BSM cadence per crypto mode (Phase 12 / BUILD_PLAN H.8.3) ────────────────
# MODE_NORMAL replays the dataset's real recorded inter-message timing, which
# is ~0.1 s (10 Hz) for VeReMi BSMs. MODE_SECURE deliberately throttles: a
# FALCON-1024 signature costs ~73 ms on S32G-class silicon, so holding 10 Hz
# there would consume most of a core and block the event loop.
#
# 0.5 s (2 Hz) in secure mode is the specified, ACCEPTED degradation. Before
# this constant existed the rate sagged to whatever (sign_time + interval)
# happened to produce — 5.8 Hz on an S32G3, 4.3 Hz on an RPi2 — which was
# emergent, hardware-dependent and undocumented. It is now explicit and
# hardware-independent.
SECURE_MODE_MIN_INTERVAL_S = 0.5


# ── Identity-key rotation cadence (BUILD_PLAN H.11, retuned H.14) ────────────
# Counted in EPOCH BEACONS, not seconds: rotation must be immediately followed
# by a beacon endorsing the new keys, or peers hold no endorsement for them.
# Only ECDSA and FALCON-1024 rotate — the FALCON-512 beacon key is the
# identity root and never does.
#
# H.14: EVERY beacon (was 3-4). At a 10-15 s beacon interval the rotation
# period drops from 30-60 s to 10-15 s, so a compromised per-message key is
# useful for at most one beacon interval.
IDENTITY_ROTATION_MIN_BEACONS = 1
IDENTITY_ROTATION_MAX_BEACONS = 1

# ── Identity-binding retention (BUILD_PLAN H.14) ─────────────────────────────
# How many past key GENERATIONS per identity root a receiver keeps in
# network_controller._identity_root. Bounds what was an unbounded leak
# (measured 70 MB/day at 10 peers, 1.4 GB/day at 200).
#
# Sizing rule: K must cover BLACKLIST_TTL_SECONDS, or a replayed message
# signed with a rotated-out key cannot be resolved to its blacklisted root.
#     K >= ceil(BLACKLIST_TTL_SECONDS / min_rotation_period)
# With TTL 60 s and rotation every beacon (10-15 s) that is ceil(60/10) = 6.
# K=9 (H.15) covers 90-135 s — comfortably past the 60 s TTL at every point in
# the beacon jitter, with margin for a future TTL increase. Steady-state cost
# is 347 KB at 10 peers, 6.8 MB at 200.
IDENTITY_ROOT_MAX_GENERATIONS = 9
