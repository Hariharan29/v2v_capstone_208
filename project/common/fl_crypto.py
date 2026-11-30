"""
fl_crypto.py — FL channel application-layer encryption (BUILD_PLAN.md Phase 8b,
Decision 3)
============================================================================
Real cryptographic operations — no mocking.

The FL channel (vehicle Flower client <-> fl_server) currently carries model
weight arrays with ZERO crypto — Flower's own wire serialisation (protobuf
over gRPC) is plaintext. This module adds an application-layer encryption
wrapper around that channel, independent of Flower's `certificates=` TLS
option (per the architecture decision: TLS would protect the transport, but
this project's crypto-agility story is about the payload itself, matching
the same self-certifying-envelope pattern crypto_switch.py already uses for
BSM traffic).

Cipher suite — SAME hybrid primitives as vehicle-side MODE_NORMAL, but a
SEPARATE keypair (see common/generate_network_keys.py's docstring for why:
the FL channel is one-sender-to-one-receiver, not the BSM channel's
many-to-many broadcast) and PINNED PERMANENTLY — no escalation, no coupling
to any vehicle-side crypto-mode state:
    - Key agreement : HYBRID ECDH P-256 + ML-KEM-768, combined via HKDF.
                       Fresh real key agreement every call (FL rounds are
                       already orders of magnitude less frequent than BSMs,
                       so there's no need for crypto_switch.py's per-epoch
                       caching here — every encrypt_weights() call does real,
                       fresh ECDH + KEM work).
    - Payload cipher : AES-256-GCM.
    - Identity        : FALCON-512, signs every message directly (unlike
                       vehicle-side MODE_NORMAL's fast-ECDSA-plus-periodic-
                       FALCON-beacon split — FL messages are infrequent
                       enough that paying full FALCON-512 cost per message
                       is cheap here, so there's no need for a separate
                       fast/slow signing split).

This module is deliberately self-contained (no import from vehicle/
crypto_switch.py) because it must run in BOTH the vehicle container and the
fl_server container, which are separate Docker images that don't share
vehicle/ code — see fl_server/Dockerfile's `COPY common/ ./common/`.

Wire integration: Flower's NumPyClient interface only exchanges
`NDArrays` (`List[np.ndarray]`) — there is no lower-level hook to encrypt
the wire bytes directly. wrap_for_wire()/unwrap_from_wire() solve this by
serialising the REAL weights list + the encryption envelope into a SINGLE
opaque uint8 ndarray, so the encrypted blob round-trips through Flower's own
NDArrays<->Parameters (de)serialisation completely unchanged. See
vehicle/client.py (get_parameters/set_parameters) and fl_server/server.py
(aggregate_fit/configure_fit/configure_evaluate) for the call sites.

Owner: Member A / Member B shared boundary (Phase 8b)
"""

from __future__ import annotations
import base64
import io
import json
import logging
import os
from pathlib import Path
from typing import Any, List, Optional, Tuple

import numpy as np
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pqcrypto.kem.ml_kem_768 import (
    encrypt as _kyber768_encapsulate,   # (public_key) -> (ciphertext, shared_secret)
    decrypt as _kyber768_decapsulate,   # (secret_key, ciphertext) -> shared_secret
)
from pqcrypto.sign.falcon_512 import (
    generate_keypair as _falcon512_generate_keypair,
    sign as _falcon512_sign,
    verify as _falcon512_verify,
)

logger = logging.getLogger(__name__)

_HKDF_INFO = b"v2v-fl-channel-hybrid-aead-key"


# ── Network keypair loading (shared, provisioned via generate_network_keys.py) ─
def _network_keys_dir() -> Path:
    """
    This file lives in common/ in both dev (project/common/fl_crypto.py) and
    every container (Dockerfiles COPY common/ ./common/, so it lands at
    /app/common/fl_crypto.py) — network_keys/ is always a direct sibling.
    """
    candidates = [
        Path(__file__).resolve().parent / "network_keys",
        Path("/app/common/network_keys"),
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"network_keys/ not found in any candidate path: {[str(p) for p in candidates]}. "
        f"Run `python3 common/generate_network_keys.py` once to provision it."
    )


_ecdh_network_cache: Optional[Tuple[Any, Any]] = None       # (public, private)
_kyber_network_cache: Optional[Tuple[bytes, bytes]] = None  # (public, private)


def _load_ecdh_network_keys() -> Tuple[Any, Any]:
    global _ecdh_network_cache
    if _ecdh_network_cache is not None:
        return _ecdh_network_cache
    d = _network_keys_dir()
    public_key = serialization.load_pem_public_key((d / "fl_ecdh_network_public.pem").read_bytes())
    private_key = serialization.load_pem_private_key(
        (d / "fl_ecdh_network_private.pem").read_bytes(), password=None
    )
    _ecdh_network_cache = (public_key, private_key)
    return _ecdh_network_cache


def _load_kyber_network_keys() -> Tuple[bytes, bytes]:
    global _kyber_network_cache
    if _kyber_network_cache is not None:
        return _kyber_network_cache
    d = _network_keys_dir()
    public_key = (d / "fl_kyber_network_public.bin").read_bytes()
    private_key = (d / "fl_kyber_network_private.bin").read_bytes()
    _kyber_network_cache = (public_key, private_key)
    return _kyber_network_cache


# ── Per-process FALCON-512 identity keypair (own cache — see module docstring
# on why this can't reuse vehicle/crypto_switch.py's identity cache) ──────────
_identity_cache: Optional[Tuple[bytes, Any]] = None


def _get_identity_keypair() -> Tuple[bytes, Any]:
    global _identity_cache
    if _identity_cache is None:
        _identity_cache = _falcon512_generate_keypair()
        logger.info("[fl_crypto] Generated fresh FALCON-512 identity keypair for this process")
    return _identity_cache


# ── Hybrid key agreement (ECDH P-256 + Kyber-768, combined via HKDF) ──────────
def _hkdf(combined_secret: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO).derive(combined_secret)


def _agree_key_sender_fresh() -> Tuple[bytes, bytes, bytes]:
    """Real fresh ECDH exchange + real fresh Kyber-768 encapsulation every
    call. Returns (symmetric_key, eph_pub_bytes, kem_ct_bytes)."""
    ecdh_network_pub, _ = _load_ecdh_network_keys()
    kyber_network_pub, _ = _load_kyber_network_keys()

    ephemeral_priv = ec.generate_private_key(ec.SECP256R1())
    ecdh_shared = ephemeral_priv.exchange(ec.ECDH(), ecdh_network_pub)
    eph_pub_bytes = ephemeral_priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )

    kem_ct, kem_shared = _kyber768_encapsulate(kyber_network_pub)

    symmetric_key = _hkdf(ecdh_shared + kem_shared)
    return symmetric_key, eph_pub_bytes, kem_ct


def _agree_key_receiver(eph_pub_bytes: bytes, kem_ct: bytes) -> bytes:
    _, ecdh_network_priv = _load_ecdh_network_keys()
    _, kyber_network_priv = _load_kyber_network_keys()

    ephemeral_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), eph_pub_bytes)
    ecdh_shared = ecdh_network_priv.exchange(ec.ECDH(), ephemeral_pub)
    kem_shared = _kyber768_decapsulate(kyber_network_priv, kem_ct)

    return _hkdf(ecdh_shared + kem_shared)


# ── NDArrays <-> bytes (no pickle — np.savez is a safe, self-describing
# container for a list of arbitrary-shape/dtype arrays) ───────────────────────
def _serialize_weights(weights: List[np.ndarray]) -> bytes:
    buf = io.BytesIO()
    np.savez(buf, *weights)
    return buf.getvalue()


def _deserialize_weights(data: bytes) -> List[np.ndarray]:
    buf = io.BytesIO(data)
    with np.load(buf) as npz:
        return [npz[f"arr_{i}"] for i in range(len(npz.files))]


# ── Public API: encrypt/decrypt a real weights list ────────────────────────────
def encrypt_weights(weights: List[np.ndarray]) -> dict:
    """
    Sign and encrypt an outgoing FL weight-array list.

    Returns
    -------
    dict — {"payload", "nonce", "eph_pub", "kem_ct", "sig", "sig_pub"}, all
           binary fields base64-encoded so the whole dict is JSON-safe.
    """
    plaintext = _serialize_weights(weights)
    sym_key, eph_pub, kem_ct = _agree_key_sender_fresh()
    nonce = os.urandom(12)
    ciphertext = AESGCM(sym_key).encrypt(nonce, plaintext, None)

    sig_pub, sig_priv = _get_identity_keypair()
    # Encrypt-then-sign, binding every piece of transmitted crypto material
    # together — same pattern as crypto_switch.py's BSM envelope.
    signed_blob = ciphertext + nonce + eph_pub + kem_ct
    signature = _falcon512_sign(sig_priv, signed_blob)

    return {
        "payload": base64.b64encode(ciphertext).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "eph_pub": base64.b64encode(eph_pub).decode("ascii"),
        "kem_ct": base64.b64encode(kem_ct).decode("ascii"),
        "sig": base64.b64encode(signature).decode("ascii"),
        "sig_pub": base64.b64encode(sig_pub).decode("ascii"),
    }


def decrypt_weights(payload: dict) -> Optional[List[np.ndarray]]:
    """
    Verify and decrypt an incoming FL weight-array payload.

    Returns
    -------
    List[np.ndarray] — the recovered real weights, or
    None             — if verification or decryption fails (malformed
                        payload, invalid/forged signature checked BEFORE
                        decryption is attempted, or a tampered ciphertext).
    """
    try:
        ciphertext = base64.b64decode(payload["payload"])
        nonce = base64.b64decode(payload["nonce"])
        eph_pub = base64.b64decode(payload["eph_pub"])
        kem_ct = base64.b64decode(payload["kem_ct"])
        signature = base64.b64decode(payload["sig"])
        sig_pub = base64.b64decode(payload["sig_pub"])
    except (KeyError, TypeError, ValueError) as e:
        logger.warning(f"[fl_crypto] Malformed FL payload — discarding: {e}")
        return None

    signed_blob = ciphertext + nonce + eph_pub + kem_ct
    try:
        valid = bool(_falcon512_verify(sig_pub, signed_blob, signature))
    except InvalidSignature:
        valid = False
    except Exception as e:
        logger.warning(f"[fl_crypto] Signature check raised {type(e).__name__}: {e}")
        valid = False
    if not valid:
        logger.warning("[fl_crypto] FL-channel signature verification failed — "
                        "tampered or forged update, discarding")
        return None

    try:
        sym_key = _agree_key_receiver(eph_pub, kem_ct)
    except Exception as e:
        logger.warning(f"[fl_crypto] FL-channel key recovery failed: {e}")
        return None

    try:
        plaintext = AESGCM(sym_key).decrypt(nonce, ciphertext, None)
    except Exception:
        logger.warning("[fl_crypto] FL-channel AEAD decryption failed — tampered ciphertext, discarding")
        return None

    try:
        return _deserialize_weights(plaintext)
    except Exception as e:
        logger.warning(f"[fl_crypto] Decrypted FL payload is not a valid weights archive — discarding: {e}")
        return None


# ── Wire adapters: wrap/unwrap as a SINGLE opaque NDArrays element ────────────
def wrap_for_wire(weights: List[np.ndarray]) -> List[np.ndarray]:
    """
    Encrypts `weights` and represents the result as a single opaque uint8
    ndarray, so it round-trips through Flower's List[np.ndarray] (NDArrays)
    wire format unchanged — Flower's own serialisation never needs to know
    encryption is happening underneath it.
    """
    payload = encrypt_weights(weights)
    blob = json.dumps(payload).encode("utf-8")
    return [np.frombuffer(blob, dtype=np.uint8).copy()]


def unwrap_from_wire(wire_ndarrays: List[np.ndarray]) -> Optional[List[np.ndarray]]:
    """
    Inverse of wrap_for_wire(). Returns None (fail-closed, same contract as
    decrypt_weights()) if the wire representation is malformed or
    verification/decryption fails.
    """
    if len(wire_ndarrays) != 1:
        logger.warning(
            f"[fl_crypto] Expected exactly 1 opaque array on the FL wire, "
            f"got {len(wire_ndarrays)} — discarding"
        )
        return None
    blob = wire_ndarrays[0].tobytes()
    try:
        payload = json.loads(blob.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        logger.warning(f"[fl_crypto] Malformed FL wire payload — discarding: {e}")
        return None
    return decrypt_weights(payload)
