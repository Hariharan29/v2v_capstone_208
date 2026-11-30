"""
feature_engineering.py -- Builds features for the GBT+TCN two-stage IDS
using ONLY information a real receiving vehicle actually has at inference
time: the sender's own reported history (as received) and the receiver's
own true state. NEVER uses groundTruth-derived "true" values as a feature --
that data does not exist for a real receiver at inference time and would be
leakage (see BUILD_PLAN.md's correction on this).

Grouping key is (subset, sender_id), NOT sender_id alone. Confirmed by
direct inspection of real highway_2 data: sender_id strings are reused
across the 16 independently-simulated subsets (baseline + 15 attack
replays) for DIFFERENT underlying vehicles/trajectories -- pooling by
sender_id alone silently blends unrelated simulation runs together
(19,015 "unique senders" pooled across subsets vs. 482 real senders within
any single subset). All history-based features (deltas, rolling stats)
group by (subset, sender_id).

IMPORTANT correctness fix (confirmed against real data, not hypothetical):
the same broadcast message is received by ~2 vehicles on average (confirmed:
avg_receivers/msg ~1.95-1.97 across every subset checked), so the raw
receiver-perspective table has multiple rows per actual sent message. Naively
computing "time since this sender's previous message" on that table treats
two receiver-copies of the SAME message (near-identical rcvTime, differing
only by propagation delay) as consecutive events in the sender's sequence --
producing spurious near-zero dt entries. Caught by a concrete symptom: median
dt_sender came out ~1 microsecond for several attack labels vs ~1 second for
Benign, before this fix, on data confirmed clean (a manually inspected
single-sender/subset trace showed a perfect uniform 1-second cadence).
Fix: sender-history features (dt, consistency errors, rolling stats) are
computed on a table deduplicated to one row per (subset, sender_id,
messageID) -- since sender-reported fields are identical across every
receiver-copy of the same message (confirmed earlier this session) -- then
merged back onto the full receiver-perspective table. Receiver-specific
features (relative_distance etc.) are NOT deduplicated -- those legitimately
differ per receiving vehicle.

Self-consistency features implemented (all from the sender's own reported
trajectory over time, comparing what a physically-consistent report should
look like against what was actually reported -- exactly the receivable
signal a real IDS has to work with):
  - dt_sender: time since this sender's previous message
  - pos_consistency_error: |actual position delta - (prev speed * dt in the
    prev heading direction)|
  - spd_consistency_error: |actual speed delta - prev acceleration * dt|
  - heading_consistency_error: angular difference between reported heading
    and the heading implied by the actual position delta
  - rolling (trailing, shifted -- no leakage of the current row into its
    own statistic) mean/std of speed, acceleration, heading, position-delta
    magnitude, and dt, over a trailing window of ROLLING_WINDOW messages
  - relative_distance / relative_speed_diff: receiver's own true state vs.
    the sender's claimed state -- legitimate, receivable, no grouping
    needed (both are already columns on the same row)
"""
from __future__ import annotations
import os
import numpy as np

from common.constants import DT_SENDER_CLIP_MIN, DT_SENDER_CLIP_MAX
import pandas as pd

ROLLING_WINDOW = 5

GROUP_KEYS = ["subset", "sender_id"]


def _heading_to_unit_vector(heading_deg: pd.Series) -> tuple:
    rad = np.deg2rad(heading_deg.to_numpy())
    return np.sin(rad), np.cos(rad)


def _angular_diff_deg(a_deg: np.ndarray, b_deg: np.ndarray) -> np.ndarray:
    diff = (a_deg - b_deg + 180.0) % 360.0 - 180.0
    return np.abs(diff)


SENDER_HISTORY_COLS = [
    "dt_sender", "pos_consistency_error", "spd_consistency_error",
    "heading_consistency_error", "pos_delta_mag",
    "sender_spd_roll_mean", "sender_spd_roll_std",
    "sender_acl_roll_mean", "sender_acl_roll_std",
    "sender_hed_roll_mean", "sender_hed_roll_std",
    "pos_delta_mag_roll_mean", "pos_delta_mag_roll_std",
    "dt_sender_roll_mean", "dt_sender_roll_std",
]


def _compute_sender_history_features(dedup: pd.DataFrame) -> pd.DataFrame:
    """Runs on a table with exactly one row per (subset, sender_id,
    messageID) -- the true sequence of messages that sender actually sent,
    with no receiver-duplication artifacts."""
    dedup = dedup.sort_values(GROUP_KEYS + ["rcvTime_ns"]).reset_index(drop=True)
    g = dedup.groupby(GROUP_KEYS, sort=False)

    rcv_time_s = dedup["rcvTime_ns"] / 1e9
    dt = rcv_time_s.groupby([dedup["subset"], dedup["sender_id"]]).diff()
    # Requirements §1.3: Δt "clipped to a sane range (e.g. [0,30] s)".
    # Implemented H.53, with the SAME constants the streaming engine uses
    # (common/feature_engineering_online.py) — clipping one side only would be
    # a train/serve skew of exactly the kind H.52 measured.
    #
    # NaN survives the clip: it marks a sender's FIRST message, which has no
    # predecessor, and LightGBM handles NaN natively in split-finding.
    dt = dt.clip(lower=DT_SENDER_CLIP_MIN, upper=DT_SENDER_CLIP_MAX)
    dedup["dt_sender"] = dt

    prev_pos_x = g["sender_pos_x"].shift(1)
    prev_pos_y = g["sender_pos_y"].shift(1)
    prev_spd = g["sender_spd"].shift(1)
    prev_acl = g["sender_acl"].shift(1)
    prev_hed = g["sender_hed"].shift(1)

    actual_dx = dedup["sender_pos_x"] - prev_pos_x
    actual_dy = dedup["sender_pos_y"] - prev_pos_y
    actual_pos_delta_mag = np.sqrt(actual_dx**2 + actual_dy**2)

    sin_h, cos_h = _heading_to_unit_vector(prev_hed)
    dt_safe = dt.to_numpy()
    expected_dx = sin_h * prev_spd.to_numpy() * dt_safe
    expected_dy = cos_h * prev_spd.to_numpy() * dt_safe
    dedup["pos_consistency_error"] = np.sqrt(
        (actual_dx.to_numpy() - expected_dx) ** 2 + (actual_dy.to_numpy() - expected_dy) ** 2
    )

    actual_spd_delta = dedup["sender_spd"] - prev_spd
    expected_spd_delta = prev_acl.to_numpy() * dt_safe
    dedup["spd_consistency_error"] = np.abs(actual_spd_delta.to_numpy() - expected_spd_delta)

    implied_heading = np.degrees(np.arctan2(actual_dx.to_numpy(), actual_dy.to_numpy()))
    dedup["heading_consistency_error"] = _angular_diff_deg(dedup["sender_hed"].to_numpy(), implied_heading)
    # Heading is meaningless when the vehicle barely moved -- don't penalize noise-scale jitter.
    dedup.loc[actual_pos_delta_mag < 0.5, "heading_consistency_error"] = np.nan

    dedup["pos_delta_mag"] = actual_pos_delta_mag

    g = dedup.groupby(GROUP_KEYS, sort=False)  # re-bind now that new cols exist
    for col in ["sender_spd", "sender_acl", "sender_hed", "pos_delta_mag", "dt_sender"]:
        shifted = g[col].shift(1)
        roll = shifted.groupby([dedup["subset"], dedup["sender_id"]]).rolling(
            ROLLING_WINDOW, min_periods=1
        )
        dedup[f"{col}_roll_mean"] = roll.mean().reset_index(level=GROUP_KEYS, drop=True)
        dedup[f"{col}_roll_std"] = roll.std().reset_index(level=GROUP_KEYS, drop=True)

    return dedup[GROUP_KEYS + ["messageID"] + SENDER_HISTORY_COLS]


RELATIONAL_COLS = ["nbr_n", "oneshot_frac", "along_track", "cross_track",
                    "spd_vs_nbr", "hed_vs_nbr"]


def _add_relational_features(df: pd.DataFrame) -> pd.DataFrame:
    """Receiver-local neighbourhood context: what ELSE this receiver heard in
    the same second. Computed per row (never deduplicated) because it is
    inherently receiver-specific, exactly like relative_distance.

    Motivated and validated by measurement, not assumption. On real
    highway_2, these six columns alone separate `trafficCongestionSybil`
    from Benign at **AUC 0.9999 / F1 0.987** (versus 0.8845 using the
    content features alone) -- `oneshot_frac` has median 1.0 for Sybil and
    0.0 for Benign, which is close to a definitional signature: every
    phantom identity broadcasts once and vanishes.

    Deliberately NOT expected to help `timeDelayAttack` (measured AUC 0.4717
    with these features, i.e. worse than chance -- the `along_track` lag
    hypothesis was tested and refuted) or `positionMirroring` (0.4751).
    They are included for the Sybil case and because a GBT simply ignores
    uninformative columns.
    """
    t = (df["rcvTime_ns"] / 1e9).astype(np.int64)               # 1-second buckets
    key = [df["subset"], df["receiver_vehicle_id"], t]
    g = df.groupby(key, sort=False)

    df["nbr_n"] = g["sender_id"].transform("nunique").astype(np.float32)
    x_med = g["sender_pos_x"].transform("median")
    y_med = g["sender_pos_y"].transform("median")
    spd_med = g["sender_spd"].transform("median")
    hed_med = g["sender_hed"].transform("median")

    # fraction of this receiver's current neighbours that are one-shot senders
    cnt = df.groupby([df["subset"], df["receiver_vehicle_id"], df["sender_id"]],
                      sort=False)["messageID"].transform("size")
    df["oneshot_frac"] = df.assign(_o=(cnt <= 2).astype(np.float32)) \
        .groupby(key, sort=False)["_o"].transform("mean").astype(np.float32)

    # offset from the local pack, split along/across the direction of travel
    dx = (df["sender_pos_x"] - x_med).to_numpy()
    dy = (df["sender_pos_y"] - y_med).to_numpy()
    h = np.deg2rad(hed_med.to_numpy())
    df["along_track"] = (dx * np.sin(h) + dy * np.cos(h)).astype(np.float32)
    df["cross_track"] = (dx * np.cos(h) - dy * np.sin(h)).astype(np.float32)
    df["spd_vs_nbr"] = (df["sender_spd"] - spd_med).astype(np.float32)
    df["hed_vs_nbr"] = _angular_diff_deg(df["sender_hed"].to_numpy(),
                                          hed_med.to_numpy()).astype(np.float32)
    return df


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    dedup = df.drop_duplicates(subset=GROUP_KEYS + ["messageID"]).copy()
    history = _compute_sender_history_features(dedup)

    df = df.merge(history, on=GROUP_KEYS + ["messageID"], how="left", validate="many_to_one")
    df = _add_relational_features(df)

    df["relative_distance"] = np.sqrt(
        (df["sender_pos_x"] - df["receiver_pos_x"]) ** 2
        + (df["sender_pos_y"] - df["receiver_pos_y"]) ** 2
    )
    df["relative_speed_diff"] = df["sender_spd"] - df["receiver_spd"]
    df["relative_heading_diff"] = _angular_diff_deg(
        df["sender_hed"].to_numpy(), df["receiver_hed"].to_numpy()
    )

    df["sender_drivers_profile"] = df["sender_drivers_profile"].astype("category")
    df["receiver_drivers_profile"] = df["receiver_drivers_profile"].astype("category")

    return df


# ── Feature sets (BUILD_PLAN H.32) ───────────────────────────────────────────
# TRAINING-side copy. common/constants.py holds the RUNTIME copy, whose
# NUMERIC_FEATURE_COLS is now a fixed 25-column literal (25 numeric + 2
# categorical = the 27-feature contract) — tests/test_phase6_constants.py
# checks that the v1
# selection here reproduces it exactly, AND that it still matches the shipped
# model artifacts.
#
#   v0  33 features, the 2026-08-04 contract. OFFLINE COMPARISON ONLY (H.39).
#   v1  27 features, dropping the six sender-x-receiver / receiver-absolute
#       columns listed in V1_DROPPED_FEATURES. This is what the runtime is.
#
# Rationale in full lives in common/constants.py; the short version is that the
# dropped six contribute ~2.2% of Stage 1's split gain and carry 100% of the
# runtime distribution shift (the runtime receiver is never the vehicle a
# message was recorded against, and containers replay from four different SUMO
# maps). receiver_spd/acl/hed deliberately STAY: the receiver's own state is
# valid under any pairing and is the only thing that differentiates FL clients.
#
# THE RUNTIME NO LONGER HAS A CHOICE (H.39). common/constants.py is frozen at
# V1 and ignores the environment entirely. The knob survives HERE, and only
# here, because reproducing the V0 model is what H.35's controlled comparison
# rests on — the claim "dropping the relative features did NOT change the FP
# rate (2.92/min vs 0.81-3.12/min)" is only checkable if a V0 model can still
# be built.
#
# It is called TRAIN_FEATURE_SET, not FEATURE_SET, deliberately: the old name
# was read by BOTH the notebook and the runtime, so a shell `export
# FEATURE_SET=v0` for a training run could follow you into `docker compose up`
# and silently select a column list for a model that does not exist. Different
# name, no shared blast radius. Training v0 now produces artifacts that a
# current container will REFUSE to load (ids_inference.py cross-checks the
# shipped stage1_feature_cols_*.json) — which is the correct outcome, not a
# limitation: V0 artifacts belong in an offline comparison, never in a fleet.
_V0_NUMERIC_FEATURE_COLS = [
    "sender_pos_x", "sender_pos_y", "sender_pos_z",
    "sender_spd", "sender_acl", "sender_hed",
    "sender_distance_to_road_edge",
    "receiver_pos_x", "receiver_pos_y", "receiver_pos_z",
    "receiver_spd", "receiver_acl", "receiver_hed",
    "dt_sender", "pos_consistency_error", "spd_consistency_error",
    "heading_consistency_error", "pos_delta_mag",
    "sender_spd_roll_mean", "sender_spd_roll_std",
    "sender_acl_roll_mean", "sender_acl_roll_std",
    "sender_hed_roll_mean", "sender_hed_roll_std",
    "pos_delta_mag_roll_mean", "pos_delta_mag_roll_std",
    "dt_sender_roll_mean", "dt_sender_roll_std",
    "relative_distance", "relative_speed_diff", "relative_heading_diff",
]
V1_DROPPED_FEATURES = (
    "receiver_pos_x", "receiver_pos_y", "receiver_pos_z",
    "relative_distance", "relative_speed_diff", "relative_heading_diff",
)

TRAIN_FEATURE_SET = os.environ.get("TRAIN_FEATURE_SET", "v1").strip().lower()
if TRAIN_FEATURE_SET not in ("v0", "v1"):
    raise ValueError(
        f"TRAIN_FEATURE_SET={TRAIN_FEATURE_SET!r} is not recognised; "
        f"expected 'v0' or 'v1'.")

NUMERIC_FEATURE_COLS = (
    list(_V0_NUMERIC_FEATURE_COLS) if TRAIN_FEATURE_SET == "v0" else
    [c for c in _V0_NUMERIC_FEATURE_COLS if c not in V1_DROPPED_FEATURES])
print(f"[feature_engineering] TRAIN_FEATURE_SET={TRAIN_FEATURE_SET} -> "
      f"{len(NUMERIC_FEATURE_COLS)} numeric features"
      + (f" (dropped {', '.join(V1_DROPPED_FEATURES)})"
         if TRAIN_FEATURE_SET == "v1" else "")
      + ("  [WARNING] v0 artifacts CANNOT be deployed — the runtime is frozen "
         "at v1 (H.39) and will refuse to load them. Offline comparison only."
         if TRAIN_FEATURE_SET == "v0" else ""))
# RELATIONAL_COLS (above) are deliberately NOT part of NUMERIC_FEATURE_COLS —
# they are used only by the dedicated non-windowed Sybil classifier
# (gbt-tcn_v1.ipynb section 8b), not by Stage 1/Stage 2 training. This list
# previously included them inline (a drift from the notebook's own copy,
# caught by tests/test_phase6_constants.py's training-side parity check —
# BUILD_PLAN.md Part D) — fixed to match gbt-tcn_v1.ipynb, the actual
# training source for the shipped artifacts.
CATEGORICAL_FEATURE_COLS = ["sender_drivers_profile", "receiver_drivers_profile"]
ALL_FEATURE_COLS = NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS
