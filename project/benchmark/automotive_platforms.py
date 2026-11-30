#!/usr/bin/env python3
"""
automotive_platforms.py — PQC-capable automotive targets
=========================================================
Paper 3's four targets are not the platforms this project actually targets.
This module registers the automotive network controllers / processors that
are explicitly designed to run a PQC stack, so the cost model can be stated
against real deployment candidates instead of a Raspberry Pi proxy.

PROVENANCE IS TRACKED PER FIELD. Three different kinds of number appear here
and they must never be silently mixed:

  "published"  — a figure from Paper 3's own measurements
  "reported"   — a vendor/third-party claim supplied to this project. NOT
                 independently verified here. Where such a claim conflicts
                 with a well-established figure, the conflict is recorded in
                 `caveats` rather than quietly propagated.
  "estimated"  — derived by this project from architecture + clock. Always
                 a bracket, never a point value.

None of the platforms below have been measured by this project. We have no
access to the hardware (student project, laptops only), which is precisely
why `constrained_sim.py` exists.
"""
from __future__ import annotations

PLATFORMS = {
    # ── Primary deployment candidates ───────────────────────────────────────
    "Infineon AURIX TC4Dx": {
        "class": "automotive MCU (PQC-native)",
        "cores": "TriCore + PPU",
        "clock_mhz": 500,
        "process": "28 nm",
        "pqc_support": "NATIVE — first AURIX with PQC support in hardware",
        "safety": "ISO/SAE 21434, ASIL-D",
        "notes": (
            "Parallel processing for embedded AI; Ethernet and CAN-XL "
            "networking accelerators, which matter because PQC key exchange "
            "is bandwidth-hungry (our MODE_SECURE wire payload is 3.3x "
            "MODE_NORMAL)."
        ),
        "provenance": "reported",
        "per_op_ms": None,
        # Confirmed approach (2026-08-05): no TC4Dx figures exist, so the
        # AURIX family is represented by TC3x — Paper 3's own PUBLISHED
        # Aurix TC375 LK column — scaled for clock. See AURIX_PROXY below.
        "proxy": "Aurix TC375 LK",
        "proxy_clock_mhz": 300,
        "caveats": [
            "No per-operation PQC timings exist for the TC4Dx. The AURIX row "
            "in every table is therefore TC3x (TC375 LK, 300 MHz TriCore) "
            "from Paper 3, clock-scaled to 500 MHz. Same microarchitecture "
            "family, so clock scaling is defensible in a way cross-"
            "architecture scaling never is.",
            "This proxy models the TC4Dx's SOFTWARE PQC path only. It "
            "deliberately gives the part NO credit for its PQC accelerator, "
            "which is its whole value proposition. So the AURIX numbers "
            "below are a WORST CASE / LOWER BOUND on that part, not a "
            "prediction of it. State it that way — claiming the TC4Dx is "
            "infeasible would be as wrong as claiming it is fast.",
        ],
    },
    "NXP S32G274A": {
        "class": "automotive network processor",
        "cores": "4x Cortex-A53 + 3x lockstep Cortex-M7",
        "clock_mhz": 1000,
        "pqc_support": "HSE crypto accelerator (AES/ECC/SHA); lattice PQC in software",
        "safety": "ASIL-D (M7 lockstep domain)",
        "notes": "Widely used for V2X and OTA update security.",
        "provenance": "reported",
        "per_op_ms": {"NTRUEncrypt encrypt": 0.28},
        "cycles": {"NTRUEncrypt encrypt": 2.24e5},
        "caveats": [
            "The 0.28 ms / 2.24e5 cycle pair is self-consistent at ~800 MHz "
            "(2.24e5 / 0.28e-3 = 8.0e8), close to the part's 1.0 GHz A53. "
            "This is a USEFUL anchor and is used as a cross-check below.",
            "The accompanying claim '66x faster than classical ECDH' does NOT "
            "reconcile. It implies ECDH costs 0.28 x 66 = 18.5 ms on this "
            "part. A P-256 scalar multiplication on a 1 GHz Cortex-A53 is "
            "~0.3-2 ms in software and far less via the HSE. Our own estimate "
            "for S32G3 ECDH exchange is 0.28-0.42 ms. Do not reproduce the "
            "66x figure without checking what it was measured against "
            "(possibly an unoptimised P-384 software path, or a full "
            "handshake rather than one exchange).",
            "NTRUEncrypt is not ML-KEM. Both are lattice schemes, but NTRU "
            "encryption is cheaper than a Kyber encapsulation (no hashing / "
            "sampling). Use it to bound the order of magnitude, not to "
            "substitute for a Kyber number.",
        ],
    },
    "NXP i.MX 9": {
        "class": "application processor",
        "cores": "Cortex-A55",
        "clock_mhz": 1700,
        "pqc_support": "EdgeLock secure enclave; lattice PQC in software",
        "provenance": "reported",
        "per_op_ms": None,
        "caveats": [
            "Cortex-A55 is the A53's successor (~15-20% higher IPC at equal "
            "clock). At 1.7 GHz it would outperform every target in Paper 3 "
            "including the RPi4, so it is the most comfortable candidate — "
            "but no PQC figures were supplied, so it is not placed in the "
            "feasibility table.",
        ],
    },
    "TI TM4C1294": {
        "class": "embedded MCU",
        "cores": "Cortex-M4F",
        "clock_mhz": 120,
        "pqc_support": "software only",
        "provenance": "reported",
        "per_op_ms": None,
        "hybrid_ikev2": {
            "suite": "ECDH-P384 + ML-KEM-768",
            "sa_overhead_ms": 98.2,
            "sa_overhead_pct": 2.9,
            "traffic_increase_pct": 42,
            "ip_fragmentation": False,
        },
        "caveats": [
            "This datapoint is a SESSION-ESTABLISHMENT cost, not a "
            "per-message cost, so it maps onto our PER-EPOCH key agreement "
            "(ECDH + ML-KEM encapsulate) and NOT onto per-message signing. "
            "That is the right analogy and a genuinely encouraging one: "
            "98.2 ms of hybrid PQC key exchange on a 120 MHz Cortex-M4F.",
            "It says nothing about FALCON signing, which is where this "
            "project's cost actually lives.",
            "+42% traffic without IP fragmentation is a useful precedent for "
            "our +230% MODE_SECURE wire growth (1,953 -> 6,517 B), which is "
            "far larger and WOULD fragment a 1500-byte MTU. See caveat in "
            "target_model output.",
        ],
    },
}

# Primitives this project uses that Paper 3 does not publish. These are
# first-class reported metrics for our paper, not afterthoughts: together
# they are the entire MODE_NORMAL steady state plus both modes' ciphers and
# the whole receive path.
PROJECT_PRIMITIVES = {
    "ECDSA P-256 sign":            "MODE_NORMAL per-message signing (tx)",
    "ECDSA P-256 verify":          "MODE_NORMAL per-message verification (rx)",
    "ECDH P-256 exchange":         "BOTH modes, per-message key agreement (rx)",
    "ECDH P-256 keygen":           "BOTH modes, per-epoch ephemeral (tx)",
    "AES-256-GCM encrypt":         "MODE_NORMAL payload cipher (tx)",
    "AES-256-GCM decrypt":         "MODE_NORMAL payload cipher (rx)",
    "XChaCha20-Poly1305 encrypt":  "MODE_SECURE payload cipher (tx)",
    "XChaCha20-Poly1305 decrypt":  "MODE_SECURE payload cipher (rx)",
    "FALCON-512 sign":             "epoch beacon signing (both modes)",
    "FALCON-512 verify":           "epoch beacon verification (both modes)",
    "FALCON-1024 sign":            "MODE_SECURE per-message signing (tx)",
    "FALCON-1024 verify":          "MODE_SECURE per-message verification (rx)",
    "ML-KEM-768 encapsulate":      "MODE_NORMAL per-epoch key agreement (tx)",
    "ML-KEM-768 decapsulate":      "MODE_NORMAL per-message key agreement (rx)",
    "ML-KEM-1024 encapsulate":     "MODE_SECURE per-epoch key agreement (tx)",
    "ML-KEM-1024 decapsulate":     "MODE_SECURE per-message key agreement (rx)",
}


def ntru_crosscheck(s32g3_kyber1024_encap_ms: float) -> dict:
    """Cross-check our S32G3 Kyber estimate against the reported S32G274A
    NTRUEncrypt anchor, normalising for clock (S32G3 A53 @1.3 GHz vs
    S32G274A A53 @1.0 GHz — same microarchitecture, so clock scaling is
    legitimate here in a way it never is across architectures)."""
    ntru_at_1300 = 0.28 * (1000 / 1300)
    return {
        "reported_ntru_at_1000mhz_ms": 0.28,
        "ntru_scaled_to_1300mhz_ms": ntru_at_1300,
        "our_kyber1024_encap_est_ms": s32g3_kyber1024_encap_ms,
        "ratio": s32g3_kyber1024_encap_ms / ntru_at_1300,
    }


# ── AURIX proxy ─────────────────────────────────────────────────────────────
# TC4Dx has no published PQC figures. Represent the family with TC3x
# (Paper 3's Aurix TC375 LK, 300 MHz TriCore), clock-scaled to the TC4Dx's
# 500 MHz. Same family => clock scaling is legitimate here.
#
# CRITICAL FRAMING: this models the SOFTWARE PQC path and gives the TC4Dx no
# credit for its hardware PQC accelerator. Every AURIX number derived this way
# is a WORST-CASE LOWER BOUND on the real part, never a prediction of it.
AURIX_PROXY_SOURCE = "Aurix TC375 LK"
AURIX_TC375_MHZ = 300
AURIX_TC4DX_MHZ = 500
AURIX_CLOCK_SCALE = AURIX_TC375_MHZ / AURIX_TC4DX_MHZ   # 0.6


def aurix_tc4dx_software_bound(tc375_ms: float) -> float:
    """Clock-scale a published TC375 figure to TC4Dx. SOFTWARE path only —
    the result is an upper bound on time (lower bound on performance)."""
    return tc375_ms * AURIX_CLOCK_SCALE
