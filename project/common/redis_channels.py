"""
redis_channels.py — Frozen Redis channel names and crypto mode strings
======================================================================
All inter-container communication goes through these channels via Redis pub/sub.
Import from here — never hardcode channel strings in application logic.

Channels
--------
BSM_CHANNEL    : vehicle ↔ vehicle BSM broadcast
ALERT_CHANNEL  : vehicle → fleet  (attack detected → switch to PQC)
NORMAL_CHANNEL : vehicle → fleet  (timeout → revert to AES-GCM)

Crypto Modes
------------
MODE_NORMAL : AES-256-GCM (default low-latency mode)
MODE_SECURE : Falcon-512 + Kyber-768 + XChaCha20-Poly1305 (Stage 3 PQC mode)

Owner: Shared (frozen — team-wide contract)
"""

# ── Redis pub/sub channels ────────────────────────────────────────────────────
BSM_CHANNEL    = "bsm:broadcast"   # vehicle ↔ vehicle BSM messages
ALERT_CHANNEL  = "mode:alert"      # on attack detection → triggers fleet-wide PQC switch
NORMAL_CHANNEL = "mode:normal"     # after timeout → reverts fleet to normal crypto mode

# ── Crypto mode identifiers ───────────────────────────────────────────────────
MODE_NORMAL = "normal"   # AES-256-GCM + ECDSA  (REAL since Phase 8, not a stub)
MODE_SECURE = "secure"   # Falcon + Kyber + XChaCha20 (Stage 3 PQC implementation)
