"""
message_schema.py — Frozen shared contracts for V2V IDS system.

IMPORTANT: This file is a team-wide contract. Do NOT change field names
or types without agreement from both Member A and Member B, as both
sides of the codebase depend on this schema.

BSM Schema (BUILD_PLAN.md Part D / Phase 10 — VeReMi NextGen wire format,
replaces the old 17-field 2D sender-only schema):

A sender broadcasts ONLY what it can actually know about itself — real V2X
physics, not a training-data convenience. `sendTime_ns` and every `sender_*`
field are set by the SENDER at broadcast time. `rcvTime_ns` and every
`receiver_*` field are left `None` on the wire and filled in LOCALLY by each
RECEIVING vehicle immediately after verify+decrypt (its own clock, its own
already-known current state) — never transmitted, since a sender cannot know
a receiver's state or a message's future receive time. Both blocks live in
one dataclass (rather than a sender-only wire class plus a separate
receiver-side row class) because the same fields, once both halves are
filled in, are exactly the row `common/feature_engineering_online.py` needs
to compute the model's 33 engineered features — matching the flattened
VeReMi NextGen dataset's own row shape (see feature_engineering.py's
`NUMERIC_FEATURE_COLS`), which is what gbt-tcn_v1.ipynb trained on.

    sendTime_ns   : float — sender's broadcast timestamp (ns)
    rcvTime_ns    : float | None — receiver's local timestamp (ns); filled by receiver
    sender_id     : str   — unique vehicle identifier
    sender_alias  : int   — VeReMi NextGen's per-subset alias id for sender_id
    messageID     : int   — message sequence id (per sender)
    receiver_vehicle_id : str | None — filled by receiver
    sender_pos_x/y/z, sender_pos_noise_x/y/z : float — 3D position + noise
    sender_spd, sender_spd_noise             : float
    sender_acl, sender_acl_noise             : float
    sender_hed, sender_hed_noise             : float
    sender_drivers_profile                   : str  — "NORMAL"|"CAUTIOUS"|"AGGRESSIVE"
    sender_distance_to_road_edge             : float — sender side only
    receiver_pos_x/y/z, receiver_pos_noise_x/y/z : float | None — filled by receiver
    receiver_spd, receiver_spd_noise             : float | None
    receiver_acl, receiver_acl_noise             : float | None
    receiver_hed, receiver_hed_noise             : float | None
    receiver_drivers_profile                     : str | None — filled by receiver
    label         : int   — ground truth class (0=Benign, 1-15=attack); -1 if unknown

FL Weight Update Schema (Vehicle → FL Server via Flower):
    vehicle_id    : int   — numeric vehicle ID
    weights       : list  — list of numpy arrays (model layer weights)
    num_samples   : int   — number of samples used for this local training step

Redis Channel Names (frozen):
    BSM_CHANNEL   = "bsm:broadcast"         — vehicle↔vehicle BSM messages
    ALERT_CHANNEL = "mode:alert"             — crypto-mode change trigger (Stage 3)
    NORMAL_CHANNEL= "mode:normal"            — revert-to-normal trigger (Stage 3)
    EPOCH_BEACON_CHANNEL = "epoch:beacon"    — periodic FALCON-512 identity
                                                endorsement (Phase 8b)
"""

from __future__ import annotations
import time
from dataclasses import dataclass, asdict, field
from typing import Optional
import json

# BUILD_PLAN.md Phase 6 (constants consolidation): FEATURE_COLS/N_FEATURES/
# WINDOW_SIZE/N_CLASSES/CLASS_NAMES/BENIGN_CLASS_IDX used to be independently
# defined here AND in constants.py — a drift risk on a "frozen contract" file.
# Both are now re-exported from constants.py (which itself sources
# CLASS_NAMES/N_CLASSES/BENIGN_CLASS_IDX from class_taxonomy.py) instead of
# being redefined — see tests/test_phase6_constants.py for the drift check.
from common.constants import (  # noqa: F401 (re-export)
    FEATURE_COLS,
    NUMERIC_FEATURE_COLS,
    CATEGORICAL_FEATURE_COLS,
    N_FEATURES,
    WINDOW_SIZE,
    STRIDE,
    ROLLING_WINDOW,
    N_CLASSES,
    CLASS_NAMES,
    BENIGN_CLASS_IDX,
    STAGE2_CLASS_NAMES,
    N_STAGE2_CLASSES,
    SYBIL_CLASS_NAME,
)

# ── Redis channel names ────────────────────────────────────────────────────────
BSM_CHANNEL    = "bsm:broadcast"   # vehicle ↔ vehicle BSM broadcast
ALERT_CHANNEL  = "mode:alert"      # on attack detection → trigger PQC switch (Stage 3)
NORMAL_CHANNEL = "mode:normal"     # after timeout → revert to normal crypto (Stage 3)
EPOCH_BEACON_CHANNEL = "epoch:beacon"  # periodic FALCON-512 identity endorsement (Phase 8b)

# ── Crypto mode strings ────────────────────────────────────────────────────────
MODE_NORMAL = "normal"             # ECC + AES-256-GCM  (default)
MODE_SECURE = "secure"            # Falcon + Kyber + XChaCha20 (Stage 3)


# ── BSM dataclass ─────────────────────────────────────────────────────────────
@dataclass
class BSMMessage:
    """Basic Safety Message — frozen schema, do not add fields without team consent.

    Sender fields are always populated (set at broadcast time). Receiver
    fields (and rcvTime_ns) are `None` on the wire and filled in locally by
    whichever vehicle receives+decrypts this message — see module docstring.
    There is deliberately no `to_feature_vector()` here anymore: deriving the
    33 engineered model features requires combining this message with the
    receiving vehicle's own state AND that sender's rolling history, which
    only `feature_engineering_online.py`'s per-sender streaming state can do
    (a single message is not enough context on its own, unlike the old
    17-feature schema where each BSM carried its own complete feature row).
    """
    sendTime_ns:  float
    sender_id:    str
    sender_alias: int
    messageID:    int

    sender_pos_x: float
    sender_pos_y: float
    sender_pos_z: float
    sender_pos_noise_x: float
    sender_pos_noise_y: float
    sender_pos_noise_z: float
    sender_spd:         float
    sender_spd_noise:   float
    sender_acl:         float
    sender_acl_noise:   float
    sender_hed:         float
    sender_hed_noise:   float
    sender_drivers_profile:       str
    sender_distance_to_road_edge: float

    # Filled in locally by the receiver after verify+decrypt — never transmitted.
    rcvTime_ns:          Optional[float] = None
    receiver_vehicle_id: Optional[str]   = None
    receiver_pos_x: Optional[float] = None
    receiver_pos_y: Optional[float] = None
    receiver_pos_z: Optional[float] = None
    receiver_pos_noise_x: Optional[float] = None
    receiver_pos_noise_y: Optional[float] = None
    receiver_pos_noise_z: Optional[float] = None
    receiver_spd:         Optional[float] = None
    receiver_spd_noise:   Optional[float] = None
    receiver_acl:         Optional[float] = None
    receiver_acl_noise:   Optional[float] = None
    receiver_hed:         Optional[float] = None
    receiver_hed_noise:   Optional[float] = None
    receiver_drivers_profile: Optional[str] = None

    label: int = -1   # -1 = unknown (receivers don't know the true label)


# ── FL weight update ───────────────────────────────────────────────────────────
@dataclass
class FLWeightUpdate:
    """Schema for weight updates sent from vehicle Flower client to FL server."""
    vehicle_id:  int
    num_samples: int
    # Note: actual weight arrays are passed through Flower's native wire format,
    # not serialised through this dataclass. This class is used for metadata only.

    def to_json(self) -> str:
        return json.dumps(asdict(self))


# ── Mode alert event ───────────────────────────────────────────────────────────
@dataclass
class ModeAlertEvent:
    """
    Published to ALERT_CHANNEL when a vehicle detects a malicious message.
    Stage 3: network_controller.py reads this to trigger the crypto switch.
    """
    event:        str    # "mode:alert" | "mode:normal"
    triggered_by: str    # vehicle_id that detected the attack
    timestamp:    float  # POSIX timestamp
    detected_class: Optional[int] = None   # predicted class index (if alert)
    confidence:   Optional[float] = None   # model confidence

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @staticmethod
    def from_json(data: str) -> "ModeAlertEvent":
        return ModeAlertEvent(**json.loads(data))


def make_alert_event(triggered_by: str, detected_class: int, confidence: float) -> ModeAlertEvent:
    return ModeAlertEvent(
        event="mode:alert",
        triggered_by=triggered_by,
        timestamp=time.time(),
        detected_class=detected_class,
        confidence=confidence,
    )


def make_normal_event(triggered_by: str) -> ModeAlertEvent:
    return ModeAlertEvent(
        event="mode:normal",
        triggered_by=triggered_by,
        timestamp=time.time(),
    )


# ── Wire format version (BUILD_PLAN H.15) ────────────────────────────────────
# Bumped whenever the signed envelope or the epoch beacon changes shape. Every
# payload and beacon carries it so a version-skewed container fails LOUDLY
# instead of silently discarding traffic it cannot parse — which is exactly
# what happened when the beacon gained falcon1024_pub in H.10 and no version
# field existed to explain the sudden verification failures.
#
#   1 — Phase 8b envelope; beacon endorsed ECDSA only
#   2 — H.10 beacon also endorses falcon1024_pub
#   3 — H.15 envelope adds `v` and `ts`; ts is inside the signed blob
WIRE_FORMAT_VERSION = 3

# Maximum accepted age (and future skew) of a signed message, in seconds.
# This is the replay bound: a captured message stops verifying once it is
# older than this, so replay is limited to the window rather than unlimited.
# Requires clocks synced to well within this — NTP-class is ample. Chosen to
# sit comfortably under BLACKLIST_TTL_SECONDS (60) so a replayed message can
# never outlive the blacklist entry that would catch its sender.
REPLAY_MAX_AGE_S = 30.0
