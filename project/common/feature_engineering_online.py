"""
feature_engineering_online.py — Streaming (per-message) equivalent of
ids_gbt_tcn/feature_engineering.py's batch `add_features()`.
============================================================================
BUILD_PLAN.md Part D / Phase 10, item 4 — "the hardest piece: online feature
engineering." The training pipeline (`ids_gbt_tcn/feature_engineering.py`,
also embedded in `gbt-tcn_v1.ipynb`) computes features with pandas
`groupby`/`shift`/`rolling` over a complete, already-collected table. A
running vehicle sees one message at a time and has no such table — this
module reproduces the SAME feature values one message at a time, by holding
small per-sender state instead of re-scanning history.

Correctness contract: tests/test_phase10_feature_parity.py replays real
NextGen data message-by-message through this engine and asserts the emitted
feature vectors match `add_features()` on the same data, within float
tolerance. That test is the actual spec this file must satisfy — read it
alongside this file, not instead of it.

Scope decision (flagged, not silently assumed): this module produces the 31
NUMERIC_FEATURE_COLS + 2 CATEGORICAL_FEATURE_COLS that Stage 1/Stage 2 were
trained on. It does NOT compute RELATIONAL_COLS (`oneshot_frac`/`nbr_n`/etc,
gbt-tcn_v1.ipynb section 8b) — those need cross-sender, same-second
neighbourhood state (every message currently in flight from every other
sender this receiver has heard), a materially different kind of state than
the per-sender history here, and are needed only to NAME
trafficCongestionSybil at runtime, not to detect it: Stage 1 (which uses
only NUMERIC_FEATURE_COLS/CATEGORICAL_FEATURE_COLS, per
gbt-tcn_v1.ipynb section 8b's own design) still flags it maliciously; it
simply arrives at the vehicle's own inference cascade with subtype
"unknown", exactly the same fallback Part D already specifies for any
message Stage 2 cannot window. Revisit if runtime Sybil naming is wanted.

Grouping key: batch code groups by (subset, sender_id) because the training
data POOLS multiple independently-simulated scenario replays where the same
sender_id string is reused for unrelated vehicles/trajectories (see that
file's own docstring). A running vehicle only ever observes one real,
continuous stream per sender_id — there is no "subset" to pool across at
runtime — so this engine's state is keyed on sender_id alone. This is a
genuine, intentional difference from the batch code, not a parity gap: the
parity test replays a single real (scenario, subset) at a time, which
collapses batch's (subset, sender_id) grouping to the same single-subset
per-sender sequences this engine naturally produces.

Owner: Shared (Part D / Phase 10)
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, Optional

from common.constants import (NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS,
                              ROLLING_WINDOW, V1_DROPPED_FEATURES,
                              DT_SENDER_CLIP_MIN, DT_SENDER_CLIP_MAX)

NaN = float("nan")


def _angular_diff_deg(a_deg: float, b_deg: float) -> float:
    diff = (a_deg - b_deg + 180.0) % 360.0 - 180.0
    return abs(diff)


def _mean_std(values: Deque[float]) -> tuple[float, float]:
    """pandas `.rolling(N, min_periods=1).mean()/.std()` equivalent: mean of
    whatever's in the window (>=1 sample), sample std (ddof=1, NaN for <2
    samples) — NOT population std. `values` may itself contain NaN entries
    (e.g. dt_sender is NaN for a sender's very first message); pandas' rolling
    mean/std SKIP NaNs among the present values (min_count semantics), not
    propagate them, so this does the same.
    """
    present = [v for v in values if v == v]  # v == v is False for NaN, no numpy needed
    n = len(present)
    if n == 0:
        return NaN, NaN
    mean = sum(present) / n
    if n < 2:
        return mean, NaN
    var = sum((v - mean) ** 2 for v in present) / (n - 1)   # ddof=1
    return mean, math.sqrt(var)


@dataclass
class _SenderState:
    """Everything needed to compute the next message's features for one
    sender, without re-scanning that sender's full history."""
    prev_pos_x: float
    prev_pos_y: float
    prev_spd: float
    prev_acl: float
    prev_hed: float
    prev_rcv_time_s: float
    # Rolling deques hold RAW per-message values, oldest-first, capped at
    # ROLLING_WINDOW — mirrors the batch code's `shift(1)` + `.rolling(W)`
    # composition: at message i, the window covers messages [i-W, i-1], i.e.
    # everything already in the deque BEFORE this message is appended.
    spd_hist:   Deque[float] = field(default_factory=lambda: deque(maxlen=ROLLING_WINDOW))
    acl_hist:   Deque[float] = field(default_factory=lambda: deque(maxlen=ROLLING_WINDOW))
    hed_hist:   Deque[float] = field(default_factory=lambda: deque(maxlen=ROLLING_WINDOW))
    pos_delta_mag_hist: Deque[float] = field(default_factory=lambda: deque(maxlen=ROLLING_WINDOW))
    dt_hist:    Deque[float] = field(default_factory=lambda: deque(maxlen=ROLLING_WINDOW))


class OnlineFeatureEngine:
    """
    Streaming equivalent of `add_features()`. One instance per receiving
    vehicle; call `ingest_message(...)` once per received BSM (after
    verify+decrypt, with the receiver's own current state already filled
    in), get back a dict of the 33 model features, ready for
    `NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS` ordering.

    Cold start (a sender's first-ever message): dt_sender and every
    consistency/rolling feature is NaN — LightGBM handles NaN natively in
    split-finding (confirmed: Stage 1 does no imputation), so Stage 1 is
    valid from message 1. This matches the batch code's own NaN behaviour
    on a sender's first row exactly (shift(1) of an empty history is NaN).
    """

    def __init__(self):
        self._senders: Dict[str, _SenderState] = {}

    def reset_sender(self, sender_id: str) -> None:
        """Drop a sender's history (e.g. on blacklist) — a fresh 'first
        message' cold start next time that sender_id is seen again."""
        self._senders.pop(sender_id, None)

    def ingest_message(
        self,
        sender_id: str,
        rcvTime_ns: float,
        sender_pos_x: float, sender_pos_y: float, sender_pos_z: float,
        sender_spd: float, sender_acl: float, sender_hed: float,
        sender_distance_to_road_edge: float,
        sender_drivers_profile: str,
        receiver_pos_x: float, receiver_pos_y: float, receiver_pos_z: float,
        receiver_spd: float, receiver_acl: float, receiver_hed: float,
        receiver_drivers_profile: str,
    ) -> Dict[str, float | str]:
        """Returns a dict keyed by every name in NUMERIC_FEATURE_COLS +
        CATEGORICAL_FEATURE_COLS. Updates this sender's rolling state as a
        side effect (call exactly once per real received message, in
        rcvTime order — out-of-order delivery is the caller's problem to
        resolve before calling this, same as the old ids_inference.py's
        sort-by-rcvTime window did)."""
        prev = self._senders.get(sender_id)
        cur_rcv_time_s = rcvTime_ns / 1e9

        if prev is None:
            # Cold start: no previous message, so nothing to DIFF against —
            # dt_sender/pos_delta_mag/the 3 consistency errors are all NaN,
            # matching batch's shift(1) on an empty history. But sender_spd/
            # sender_acl/sender_hed are this message's own real telemetry,
            # available regardless of history — batch's rolling window is
            # over the RAW (shifted) column, not a delta, so the row AFTER
            # this one needs these three actually appended to the deques
            # below, same as the warm-start path. Only dt_sender/
            # pos_delta_mag are genuinely unavailable (NaN) and skipped.
            dt_sender = NaN
            pos_consistency_error = NaN
            spd_consistency_error = NaN
            heading_consistency_error = NaN
            pos_delta_mag = NaN
            roll_means_stds = {
                "sender_spd_roll_mean": NaN, "sender_spd_roll_std": NaN,
                "sender_acl_roll_mean": NaN, "sender_acl_roll_std": NaN,
                "sender_hed_roll_mean": NaN, "sender_hed_roll_std": NaN,
                "pos_delta_mag_roll_mean": NaN, "pos_delta_mag_roll_std": NaN,
                "dt_sender_roll_mean": NaN, "dt_sender_roll_std": NaN,
            }
            prev = _SenderState(
                prev_pos_x=sender_pos_x, prev_pos_y=sender_pos_y,
                prev_spd=sender_spd, prev_acl=sender_acl, prev_hed=sender_hed,
                prev_rcv_time_s=cur_rcv_time_s,
            )
            self._senders[sender_id] = prev
        else:
            # Requirements §1.3: Δt "clipped to a sane range (e.g. [0,30] s)".
            # Applied here AND in ids_gbt_tcn/feature_engineering.py with the
            # SAME constants — clipping one side only would be exactly the
            # train/serve skew H.52 measured.
            dt_sender = cur_rcv_time_s - prev.prev_rcv_time_s
            dt_sender = min(max(dt_sender, DT_SENDER_CLIP_MIN),
                            DT_SENDER_CLIP_MAX)

            actual_dx = sender_pos_x - prev.prev_pos_x
            actual_dy = sender_pos_y - prev.prev_pos_y
            pos_delta_mag = math.hypot(actual_dx, actual_dy)

            prev_hed_rad = math.radians(prev.prev_hed)
            expected_dx = math.sin(prev_hed_rad) * prev.prev_spd * dt_sender
            expected_dy = math.cos(prev_hed_rad) * prev.prev_spd * dt_sender
            pos_consistency_error = math.hypot(actual_dx - expected_dx, actual_dy - expected_dy)

            actual_spd_delta = sender_spd - prev.prev_spd
            expected_spd_delta = prev.prev_acl * dt_sender
            spd_consistency_error = abs(actual_spd_delta - expected_spd_delta)

            if pos_delta_mag < 0.5:
                heading_consistency_error = NaN
            else:
                implied_heading = math.degrees(math.atan2(actual_dx, actual_dy))
                heading_consistency_error = _angular_diff_deg(sender_hed, implied_heading)

            # Rolling stats computed from whatever's in the deques BEFORE this
            # message is appended — i.e. the up-to-5 messages strictly before
            # this one, matching batch's shift(1)+rolling(5) composition.
            spd_mean, spd_std = _mean_std(prev.spd_hist)
            acl_mean, acl_std = _mean_std(prev.acl_hist)
            hed_mean, hed_std = _mean_std(prev.hed_hist)
            pdm_mean, pdm_std = _mean_std(prev.pos_delta_mag_hist)
            dt_mean, dt_std = _mean_std(prev.dt_hist)
            roll_means_stds = {
                "sender_spd_roll_mean": spd_mean, "sender_spd_roll_std": spd_std,
                "sender_acl_roll_mean": acl_mean, "sender_acl_roll_std": acl_std,
                "sender_hed_roll_mean": hed_mean, "sender_hed_roll_std": hed_std,
                "pos_delta_mag_roll_mean": pdm_mean, "pos_delta_mag_roll_std": pdm_std,
                "dt_sender_roll_mean": dt_mean, "dt_sender_roll_std": dt_std,
            }

        # Append THIS message's raw values for the NEXT message's rolling
        # windows to see (batch's shift(1): row i's window covers row i-1's
        # raw value, so every row — including the very first — contributes
        # its spd/acl/hed once computed). pos_delta_mag/dt_sender are only
        # appended when they're real (not the cold-start NaN) — batch's
        # rolling window at row i only ever contains as many real prior
        # values as actually exist, never a NaN placeholder for "no data yet".
        prev.spd_hist.append(sender_spd)
        prev.acl_hist.append(sender_acl)
        prev.hed_hist.append(sender_hed)
        if pos_delta_mag == pos_delta_mag:   # not NaN
            prev.pos_delta_mag_hist.append(pos_delta_mag)
        if dt_sender == dt_sender:           # not NaN
            prev.dt_hist.append(dt_sender)
        prev.prev_pos_x, prev.prev_pos_y = sender_pos_x, sender_pos_y
        prev.prev_spd, prev.prev_acl, prev.prev_hed = sender_spd, sender_acl, sender_hed
        prev.prev_rcv_time_s = cur_rcv_time_s

        relative_distance = math.hypot(sender_pos_x - receiver_pos_x, sender_pos_y - receiver_pos_y)
        relative_speed_diff = sender_spd - receiver_spd
        relative_heading_diff = _angular_diff_deg(sender_hed, receiver_hed)

        row = {
            "sender_pos_x": sender_pos_x, "sender_pos_y": sender_pos_y, "sender_pos_z": sender_pos_z,
            "sender_spd": sender_spd, "sender_acl": sender_acl, "sender_hed": sender_hed,
            "sender_distance_to_road_edge": sender_distance_to_road_edge,
            "receiver_pos_x": receiver_pos_x, "receiver_pos_y": receiver_pos_y, "receiver_pos_z": receiver_pos_z,
            "receiver_spd": receiver_spd, "receiver_acl": receiver_acl, "receiver_hed": receiver_hed,
            "dt_sender": dt_sender,
            "pos_consistency_error": pos_consistency_error,
            "spd_consistency_error": spd_consistency_error,
            "heading_consistency_error": heading_consistency_error,
            "pos_delta_mag": pos_delta_mag,
            **roll_means_stds,
            "relative_distance": relative_distance,
            "relative_speed_diff": relative_speed_diff,
            "relative_heading_diff": relative_heading_diff,
            "sender_drivers_profile": sender_drivers_profile,
            "receiver_drivers_profile": receiver_drivers_profile,
        }
        # H.32: every V0 field is still COMPUTED above, then filtered to the
        # active set. Two reasons for filter-not-delete:
        #   1. FEATURE_SET is selectable, so the same code path has to serve
        #      both v0 (33 features, the shipped artifacts) and v1 (27).
        #   2. The dropped values stay available for diagnostics — the
        #      receiver-staleness measurement in H.31 needed exactly these.
        # The cost is a few arithmetic ops per message on quantities Stage 1
        # never sees, which is not measurable against a FALCON signature.
        wanted = set(NUMERIC_FEATURE_COLS) | set(CATEGORICAL_FEATURE_COLS)
        missing = wanted - set(row)
        # Still fail loudly if the contract asks for something this function
        # does not produce — that is the drift the original assert caught. Only
        # the EXTRA direction is now tolerated, and only for the V1 drop list.
        assert not missing, f"feature set mismatch: online engine cannot produce {missing}"
        extra = set(row) - wanted
        assert extra <= set(V1_DROPPED_FEATURES), \
            f"unexpected extra features from the online engine: {extra - set(V1_DROPPED_FEATURES)}"
        return {k: row[k] for k in NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS}
