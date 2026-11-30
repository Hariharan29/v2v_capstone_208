#!/usr/bin/env python3
"""
paper3_reference.py — Paper 3 (PQC automotive) published benchmark data
=======================================================================
Transcribed from the paper's Fig. 1 (KEM), Fig. 2 (signatures) and Table 1
(sizes). All times in MILLISECONDS, all sizes in BYTES.

SCOPE — deliberately narrow. Only the primitives this project actually uses
are transcribed. Kyber512, Lightsaber/Saber/Firesaber and all three
CRYSTALS-Dilithium levels appear in the paper but are irrelevant here and are
omitted rather than carried as dead weight.

HARDWARE CLASSES — the distinction that drives every conclusion below.
The paper's four targets are NOT one class:

  Renesas R7F7015032   RH850 automotive MCU
  Aurix TC375 LK       TriCore @300 MHz automotive MCU
  Raspberry Pi 2       Cortex-A7  @900 MHz   application cores
  Raspberry Pi 4       Cortex-A72 @1.5 GHz   application cores

The stated deployment target is NXP S32G-class. An S32G274A is 4x Cortex-A53
@1.0 GHz plus 3x lockstep Cortex-M7 — it is a network processor, NOT an MCU.
A V2X stack and its crypto run on the A53 application cores under Linux /
AUTOSAR Adaptive; the M7s handle real-time safety control. Architecturally
those A53s sit BETWEEN RPi2 (A7) and RPi4 (A72).

So (confirmed decision, 2026-08-05):
  PRIMARY reference = RPi2..RPi4 bracket, as an S32G A53 proxy
  FLOOR   reference = Aurix / Renesas, i.e. an MCU-only ECU deployment

H.98 — A RETIRED CORROBORATION, recorded so it is not reinstated. This
docstring used to add: *this project's measured Kyber768 keygen/encap on x86_64
(0.191 / 0.202 ms) land almost exactly on the paper's RPi4 column (0.17 / 0.21),
so the local build already performs like an A-profile core.* On the current
record (`Harsha-3`, 200 iterations) ML-KEM-768 measures 0.031 / 0.034 ms, about
5x FASTER than the RPi4 column, and the coincidence is gone.

The bracket does not depend on it. The S32G A53 estimate comes from THIS
PAPER'S OWN RPi2 and RPi4 columns via integer-IPC x clock; our x86 numbers are
not an input. The retired sentence showed only that one host happened to match
RPi4 on one code path — a coincidence that read like evidence until the host
changed. Do not restate it with the new numbers.
"""
from __future__ import annotations

TARGETS = {
    "Renesas R7F7015032": {"class": "automotive MCU", "detail": "RH850"},
    "Aurix TC375 LK":     {"class": "automotive MCU", "detail": "TriCore @300 MHz"},
    "Raspberry Pi 2":     {"class": "application cores", "detail": "Cortex-A7 @900 MHz"},
    "Raspberry Pi 4":     {"class": "application cores", "detail": "Cortex-A72 @1.5 GHz"},
}

# S32G A53 proxy bracket, and the conservative MCU floor.
S32G_PROXY = ["Raspberry Pi 2", "Raspberry Pi 4"]
MCU_FLOOR = ["Aurix TC375 LK", "Renesas R7F7015032"]

# ── Fig. 1: KEM, milliseconds ───────────────────────────────────────────────
KEM_MS = {
    "Kyber768": {
        "Renesas R7F7015032": {"keygen": 63.99, "encap": 81.93, "decap": 82.26},
        "Aurix TC375 LK":     {"keygen": 61.84, "encap": 80.58, "decap": 77.79},
        "Raspberry Pi 2":     {"keygen": 1.68,  "encap": 2.16,  "decap": 2.18},
        "Raspberry Pi 4":     {"keygen": 0.17,  "encap": 0.21,  "decap": 0.24},
    },
    "Kyber1024": {
        "Renesas R7F7015032": {"keygen": 100.48, "encap": 122.76, "decap": 123.03},
        "Aurix TC375 LK":     {"keygen": 97.90,  "encap": 121.05, "decap": 117.04},
        "Raspberry Pi 2":     {"keygen": 2.64,   "encap": 3.24,   "decap": 3.25},
        "Raspberry Pi 4":     {"keygen": 0.26,   "encap": 0.32,   "decap": 0.35},
    },
}

# ── Fig. 2: signatures, milliseconds ────────────────────────────────────────
SIG_MS = {
    "FALCON-512": {
        "Renesas R7F7015032": {"keygen": 15712.34, "sign": 3324.37, "verify": 49.14},
        "Aurix TC375 LK":     {"keygen": 8504.46,  "sign": 2338.48, "verify": 27.47},
        "Raspberry Pi 2":     {"keygen": 238.28,   "sign": 62.11,   "verify": 0.92},
        "Raspberry Pi 4":     {"keygen": 46.46,    "sign": 13.74,   "verify": 0.16},
    },
    "FALCON-1024": {
        "Renesas R7F7015032": {"keygen": 27094.31, "sign": 7016.86, "verify": 95.70},
        "Aurix TC375 LK":     {"keygen": 24087.47, "sign": 5121.28, "verify": 54.01},
        "Raspberry Pi 2":     {"keygen": 694.45,   "sign": 132.82,  "verify": 1.75},
        "Raspberry Pi 4":     {"keygen": 138.26,   "sign": 29.75,   "verify": 0.33},
    },
}

# ── Fig. 2: CRYSTALS-Dilithium, milliseconds (H.83) ─────────────────────────
# Not used by this system — recorded because the PAPER'S OWN CONCLUSION is a
# design justification for our FALCON choice, and we were citing the choice
# without the evidence. Dilithium's sign and verify are within ~3x of each
# other; FALCON's verify is 68x cheaper than its sign (49.14 vs 3324.37 ms on
# the Renesas). A V2V receiver verifies far more often than it signs — every
# neighbour's beacon, versus its own — so a scheme with a cheap verify is the
# right shape for this workload. The paper reaches the same conclusion for
# secure boot, which is verify-heavy for the same reason.
DILITHIUM_MS = {
    "Dilithium2": {
        "Renesas R7F7015032": {"keygen": 125.84, "sign": 360.30, "verify": 127.62},
        "Aurix TC375 LK":     {"keygen": 133.71, "sign": 420.24, "verify": 137.53},
        "Raspberry Pi 2":     {"keygen": 3.26,   "sign": 9.28,   "verify": 3.37},
        "Raspberry Pi 4":     {"keygen": 0.29,   "sign": 1.17,   "verify": 0.31},
    },
    "Dilithium3": {
        "Renesas R7F7015032": {"keygen": 333.89, "sign": 964.97, "verify": 324.19},
        "Aurix TC375 LK":     {"keygen": 236.50, "sign": 715.33, "verify": 233.77},
        "Raspberry Pi 2":     {"keygen": 5.90,   "sign": 17.08,  "verify": 5.83},
        "Raspberry Pi 4":     {"keygen": 0.51,   "sign": 2.26,   "verify": 0.50},
    },
    "Dilithium5": {
        "Renesas R7F7015032": {"keygen": 567.31, "sign": 1093.92, "verify": 564.01},
        "Aurix TC375 LK":     {"keygen": 401.62, "sign": 774.43,  "verify": 403.24},
        "Raspberry Pi 2":     {"keygen": 9.81,   "sign": 18.91,   "verify": 10.20},
        "Raspberry Pi 4":     {"keygen": 0.78,   "sign": 2.27,    "verify": 0.81},
    },
}

#: The paper's stated recommendation, quoted rather than paraphrased, because
#: it is the citation behind our FALCON-over-Dilithium choice.
FALCON_RATIONALE = (
    "Rathweg et al.: FALCON's Verify() is dramatically cheaper than its Sign() "
    "(49.14 ms vs 3324.37 ms on the Renesas R7F7015032), so the paper judges "
    "FALCON more suitable where verification dominates. A V2V receiver verifies "
    "every neighbour's beacon and signs only its own, so this system has that "
    "same asymmetry.")

# ── Table 1: sizes in bytes ─────────────────────────────────────────────────
SIZES = {
    "FALCON-512":  {"security_bits": 120, "public_key": 897,  "private_key": 1281, "signature": 666},
    "FALCON-1024": {"security_bits": 277, "public_key": 1793, "private_key": 2305, "signature": 1280},
    "ECDSA P-256": {"security_bits": 128, "public_key": 32,   "private_key": 32,   "signature": 64},
}

# ── Where each cost falls in THIS system ────────────────────────────────────
# Re-verified against vehicle/crypto_switch.py 2026-08-06 (H.25). The previous
# version of this table described the PHASE 8b design and was two revisions
# stale:
#
#   _get_identity_keypair()   -> _identity_cache, generated ONCE per process
#   sign_and_encrypt()        -> line 607 calls _agree_key_sender_fresh(mode),
#                                so ECDH + KEM ENCAPSULATION run PER MESSAGE.
#                                Phase 8b cached these per 10-15 s epoch; H.12
#                                removed that caching for per-message forward
#                                secrecy. Charging encap once per epoch
#                                UNDERSTATED the sender's cost by ~50x at
#                                10 Hz.
#   _get_epoch_material()     -> survives, but only on the beacon path
#                                (line 839), i.e. the FALCON-512 epoch beacon
#   _agree_key_receiver()     -> per received message (never cached)
COST_PLACEMENT = {
    "signature keygen":  "once per process (boot)",
    "KEM encapsulate":   "PER MESSAGE (sender) — H.12 removed epoch caching",
    "signature sign":    "PER MESSAGE (sender)",
    "signature verify":  "PER MESSAGE (receiver)",
    "KEM decapsulate":   "PER MESSAGE (receiver)",
    "FALCON-512 beacon": "once per epoch (10-15 s) — the only per-epoch work",
}

EPOCH_MIN_S, EPOCH_MAX_S = 10.0, 15.0

# MODE_SECURE throttles the BSM cadence to 2 Hz by design
# (common/constants.py SECURE_MODE_MIN_INTERVAL_S = 0.5), and is TRANSIENT —
# 20-40 s per incident, not steady state. Costing it at the MODE_NORMAL 10 Hz
# rate overstates its load 5x, which is exactly how this module previously
# concluded FALCON-1024 "does not fit".
SECURE_MODE_HZ = 2.0
NORMAL_MODE_HZ = 10.0


def feasibility(sig_alg: str, kem_alg: str, target: str,
                bsm_hz: float = NORMAL_MODE_HZ, n_neighbours: int = 10,
                beacon_sig_alg: str = "FALCON-512") -> dict:
    """
    Project this system's crypto load onto `target` using the paper's numbers.

    `bsm_hz` MUST match the mode being modelled — MODE_SECURE runs at
    SECURE_MODE_HZ (2), not the 10 Hz default. The default is the MODE_NORMAL
    rate because that is the steady state.

    Deliberately EXCLUDES ECDH P-256 keygen/exchange: the paper publishes no
    ECDH figures, and substituting a guess would contaminate a table whose
    whole value is that every number in it is published. The returned
    percentages are therefore LOWER BOUNDS on true CPU load.
    """
    s = SIG_MS[sig_alg][target]
    k = KEM_MS[kem_alg][target]

    # Both halves of the hybrid agreement are per-message on the send path now.
    send_per_msg = s["sign"] + k["encap"]         # + AEAD, negligible
    recv_per_msg = s["verify"] + k["decap"]       # + ECDH exchange, excluded

    send_load = send_per_msg * bsm_hz / 1000.0    # fraction of one core
    recv_load = recv_per_msg * bsm_hz * n_neighbours / 1000.0
    # The remaining per-epoch cost is the FALCON-512 beacon signature, NOT the
    # KEM. One signature per 10-15 s.
    epoch_load = SIG_MS[beacon_sig_alg][target]["sign"] / EPOCH_MIN_S / 1000.0

    total = send_load + recv_load + epoch_load
    max_hz = 1000.0 / send_per_msg if send_per_msg else float("inf")

    return {
        "target": target, "class": TARGETS[target]["class"],
        "sig_alg": sig_alg, "kem_alg": kem_alg,
        "boot_keygen_ms": s["keygen"],
        "send_per_msg_ms": send_per_msg,
        "recv_per_msg_ms": recv_per_msg,
        "send_load": send_load,
        "recv_load": recv_load,
        "epoch_load": epoch_load,
        "total_load": total,
        "max_tx_hz": max_hz,
        "feasible_at_rate": send_load <= 1.0,
        "feasible_overall": total <= 1.0,
        "boot_exceeds_epoch": s["keygen"] / 1000.0 > EPOCH_MAX_S,
    }
