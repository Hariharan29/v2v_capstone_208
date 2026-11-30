"""
channel_model.py — V2V radio range and packet loss (BUILD_PLAN H.57 / R1b)
==========================================================================
Until now every vehicle received every other vehicle's messages
unconditionally: Redis pub/sub is a perfect broadcast bus with no range, no
loss and no congestion. That is the largest single realism gap in the harness
— a real receiver hears a small, changing subset of the fleet.

THE RANGE IS MEASURED, NOT INVENTED. The flattened dataset holds one row per
(sender, RECEIVER, message), and a row exists only where the simulation
actually DELIVERED that message. So the sender-receiver distance distribution
over delivered messages IS the simulator's own effective channel:

    highway_7   3,011,370 delivered pairs   p50 146 m   p95 303 m   max 333 m
    urban_7     4,653,931 delivered pairs   p50 129 m   p95 300 m   max 333 m

Both cut off at exactly 333 m, so `V2V_COMM_RANGE_M = 333.0` is [M] — the
value the dataset itself was generated with. The PDR SHAPE within that range
cannot be derived the same way (the table contains only delivered messages, so
non-deliveries are unobservable), and is therefore [E] — a defensible curve,
not a measured one.

─────────────────────────────────────────────────────────────────────────────
DEFAULT OFF, AND WHY
─────────────────────────────────────────────────────────────────────────────
`V2V_CHANNEL_MODEL=0` by default. Enabling it changes EVERY runtime number —
detection counts, false-positive rates, Krum's client pool — because vehicles
stop hearing part of the fleet. That is a deliberate experimental choice, not
something to inherit silently, and the penetration sweep must decide it
explicitly rather than have it change underneath a comparison.

─────────────────────────────────────────────────────────────────────────────
THE LIMITATION YOU MUST READ BEFORE ENABLING THE RANGE GATE
─────────────────────────────────────────────────────────────────────────────
The flat table has NO ground-truth position column — only the CLAIMED
`sender_pos_*` (verified: the schema carries sender_pos_x/y/z and their noise
terms, nothing else). For benign traffic the claimed position IS the true one,
so the gate is physically correct. For a POSITION-FALSIFICATION attacker it is
not: the attacker is physically nearby and transmits a false position, but the
gate can only see the false one.

Consequence: an attacker claiming a distant position would be dropped as
out-of-range and never reach the IDS at all — the detector would never get the
chance to catch the very attack it is best at. Position falsification is our
largest attack family, so a range gate on claimed positions would
systematically suppress it.

This is why the two components are separately switchable:

  V2V_PACKET_LOSS   distance-INDEPENDENT Bernoulli loss. Physically sound for
                    every sender regardless of what it claims, because it does
                    not read position at all. Safe to enable on its own.

  V2V_RANGE_GATE    distance-DEPENDENT. Realistic for benign traffic, and
                    WRONG for position falsification for the reason above.
                    Enable it for connectivity/topology experiments; do NOT
                    enable it for a run whose headline is attack detection.

Fixing this properly needs a ground-truth position the dataset does not
publish, or a regenerated dataset that carries one. Recorded, not hidden.
"""
from __future__ import annotations

import math
import os
import random
from typing import Optional

# ── Configuration ────────────────────────────────────────────────────────────
# Master switch. Off by default — see the header.
CHANNEL_MODEL_ENABLED = os.environ.get("V2V_CHANNEL_MODEL", "0") not in ("0", "", "false", "False")

# Distance-independent packet loss (safe component).
PACKET_LOSS_ENABLED = os.environ.get("V2V_PACKET_LOSS", "1") not in ("0", "", "false", "False")
# Baseline probability that a message inside the full-reliability radius is
# delivered. [E] — a channel with no loss at all is the thing we are fixing.
PDR_BASE = float(os.environ.get("V2V_PDR_BASE", "0.95"))

# Distance-dependent range gate (the component with the caveat).
RANGE_GATE_ENABLED = os.environ.get("V2V_RANGE_GATE", "0") not in ("0", "", "false", "False")
# [M] measured from the dataset's own delivered-message geometry (see header).
COMM_RANGE_M = float(os.environ.get("V2V_COMM_RANGE_M", "333.0"))
# [E] inside this radius delivery is at PDR_BASE; beyond it, reliability decays
# to zero at COMM_RANGE_M. 150 m sits near the dataset's median delivered
# distance (146-129 m), so most traffic is in the reliable zone.
PDR_FULL_RANGE_M = float(os.environ.get("V2V_PDR_FULL_RANGE_M", "150.0"))

_rng = random.Random(int(os.environ.get("V2V_CHANNEL_SEED", "0")) or None)


def delivery_probability(distance_m: Optional[float]) -> float:
    """Probability this message is delivered, in [0, 1].

    Piecewise [E]:
        d <= PDR_FULL_RANGE_M   -> PDR_BASE                (reliable zone)
        d >= COMM_RANGE_M       -> 0.0                     (out of range)
        between                 -> PDR_BASE * cos^2 ramp   (smooth roll-off)

    A cosine-squared taper rather than a straight line: real reception
    probability does not fall off linearly with distance, and a smooth
    shoulder avoids an implausible cliff at the edge of the reliable zone.
    `distance_m=None` means the caller could not compute a distance (a message
    with no usable position), which is treated as "range unknown" — the range
    term is skipped and only packet loss applies.
    """
    p = PDR_BASE if PACKET_LOSS_ENABLED else 1.0

    if not RANGE_GATE_ENABLED or distance_m is None:
        return max(0.0, min(1.0, p))

    if distance_m <= PDR_FULL_RANGE_M:
        return max(0.0, min(1.0, p))
    if distance_m >= COMM_RANGE_M:
        return 0.0

    span = COMM_RANGE_M - PDR_FULL_RANGE_M
    t = (distance_m - PDR_FULL_RANGE_M) / span          # 0 -> 1 across the ramp
    return max(0.0, min(1.0, p * (math.cos(0.5 * math.pi * t) ** 2)))


def should_receive(distance_m: Optional[float]) -> bool:
    """True iff this message reaches the application layer.

    Returns True unconditionally when the master switch is off, so the model
    costs one boolean check on the hot path when disabled.
    """
    if not CHANNEL_MODEL_ENABLED:
        return True
    p = delivery_probability(distance_m)
    if p >= 1.0:
        return True
    if p <= 0.0:
        return False
    return _rng.random() < p


def planar_distance(ax, ay, bx, by) -> Optional[float]:
    """2-D distance, or None if any coordinate is missing/non-finite.

    Deliberately planar: the dataset's coordinates are projected UTM metres and
    z varies by a couple of metres at most, so including it would add noise
    rather than accuracy.
    """
    try:
        d = math.hypot(float(ax) - float(bx), float(ay) - float(by))
    except (TypeError, ValueError):
        return None
    return d if math.isfinite(d) else None


def describe() -> str:
    """One line for the startup log, so every run records what channel it ran
    with — a result measured under a different channel is a different result."""
    if not CHANNEL_MODEL_ENABLED:
        return "channel model DISABLED (perfect broadcast — every vehicle hears every other)"
    parts = []
    if PACKET_LOSS_ENABLED:
        parts.append(f"packet_loss(pdr_base={PDR_BASE:.3f})")
    if RANGE_GATE_ENABLED:
        parts.append(
            f"range_gate(full={PDR_FULL_RANGE_M:.0f}m, max={COMM_RANGE_M:.0f}m) "
            f"[WARNING: gates on CLAIMED position — suppresses position "
            f"falsification, see channel_model.py header]"
        )
    return "channel model ENABLED: " + (" + ".join(parts) if parts else "no components active")
