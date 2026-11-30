"""
crypto_switch.py — PQC Crypto-Agility (BUILD_PLAN.md Phase 8 + Phase 8b)
================================================================
Real cryptographic operations — no mocking.

Phase 8b redesign of the per-mode stack (supersedes Phase 8's simpler
two-cipher-suite design — see BUILD_PLAN.md Phase 8b "Decisions finalized"
for the full rationale of every choice below):

    MODE_NORMAL:
      - Key agreement: HYBRID ECDH P-256 + ML-KEM-768, combined via HKDF.
        Always hybrid now (Phase 8's MODE_NORMAL was pure classical ECDH,
        vulnerable to harvest-now-decrypt-later the moment a large-scale
        quantum computer exists) — closing that gap costs one ML-KEM-768
        encapsulation (~0.3ms measured), not the expensive half of the stack.
      - Key refresh: PER-MESSAGE (BUILD_PLAN H.12). Phase 8b cached this per
        epoch; that caching is removed. Every message now performs a fresh
        ECDH + KEM agreement, so forward secrecy is per message rather than
        per 10-15 s epoch, and the sender matches the receiver, which never
        cached. Costs ~0.31 ms/message measured — ~2% of a secure-mode
        FALCON-1024 signature.
      - Per-message signing: ECDSA P-256 (fast; real-time integrity does not
        need to be quantum-safe today).
      - Payload cipher: AES-256-GCM, per message.

    MODE_SECURE (this IS the escalated tier — there is no separate
    intermediate "baseline secure" state; on_malicious_detection /
    on_peer_alert switching straight to MODE_SECURE now means straight to
    this tier, not the Phase-8-shipped Kyber-768/FALCON-512 pairing):
      - Key agreement: HYBRID ECDH P-256 + ML-KEM-1024, combined via HKDF,
        PER-MESSAGE refresh (H.12, same as MODE_NORMAL).
      - Per-message signing: FALCON-1024 on EVERY message (not just
        periodic) — maximum real-time non-repudiation during an active
        incident, at NIST Level 5. Measured: sign ~15.9ms, verify ~0.12ms
        on this dev machine (both real pqcrypto calls, not estimated).
        Dispatched off the asyncio event loop (H.11).
      - Payload cipher: XChaCha20-Poly1305, per message (unchanged from
        Phase 8 — the 192-bit nonce space matters specifically here, since
        secure mode is usually triggered by a high-message-rate DoS-style
        campaign).

NOTHING on the message path is cached per epoch any more. The ONLY per-epoch
work left is the FALCON-512 beacon below, which is exactly what "epoch" now
means in this system.

    Periodic FALCON-512 epoch beacon (both modes, runs continuously,
    independent of current mode — see make_epoch_beacon/verify_epoch_beacon
    below and network_controller.py's beacon timer): every 10-15s, signs a
    statement endorsing the vehicle's CURRENT ECDSA identity key for that
    epoch, plus carries that epoch's Kyber-768 ciphertext. Bounds a future
    ECDSA break to one epoch's exposure window (<=15s) instead of unbounded
    forgery: once quantum computers can break P-256, an attacker can derive
    any vehicle's ECDSA private key from its already-broadcast public key
    and forge indefinitely UNLESS forgeries also require a fresh FALCON
    endorsement they cannot produce (FALCON not broken by the same quantum
    computer). This is why FALCON-512 remains a distinct identity-key slot
    from FALCON-1024 — the beacon is a low-frequency, non-realtime-critical
    signature, so the smaller/faster tier is the right choice there; the
    escalated tier's per-message signing is real-time-critical during an
    active incident, where the stronger tier is worth the extra ~4ms.

Three per-vehicle identity-key slots now (was two in Phase 8), each
generated fresh at process startup / first use:
    "ecdsa"      — ECDSA P-256, used for MODE_NORMAL per-message signing
                   AND is the key the epoch beacon endorses.
    "falcon512"  — FALCON-512, used ONLY to sign the periodic epoch beacon.
    "falcon1024" — FALCON-1024, used for MODE_SECURE per-message signing.

Library note: CLAUDE.md specifies liboqs-python for Kyber/FALCON. That
package's own PyPI wheel is a thin Python binding — importing it triggers a
first-run clone-and-build of the liboqs C library via cmake, and this
environment has no cmake/build toolchain available (confirmed: the build
fails immediately on `cmake: not recognized`). `pqcrypto` was used instead —
it ships PREBUILT wheels of the same PQClean reference implementations
(ML-KEM-768/1024 are Kyber-768/1024's FIPS 203 standardized names; FALCON
unchanged) with no compilation step, so it's still real, unmocked NIST PQC,
just via a different maintained package than the one named in CLAUDE.md.
Swap back to liboqs-python here if this ever runs somewhere with a working
build toolchain — the public API of this module doesn't change either way.

Broadcast key agreement: BSM messages are broadcast to every subscriber
over Redis pub/sub, not addressed to one recipient, so standard pairwise
ECDH/KEM has no single "other party." Confidentiality is provided by SHARED
network keypairs (common/network_keys/, provisioned once via
common/generate_network_keys.py — see that script's docstring for the full
rationale and documented limitation) that every legitimate vehicle loads
independently at startup, combined with a per-EPOCH ephemeral key
agreement/encapsulation (Phase 8b — was per-message in Phase 8).
Integrity/authenticity comes from the per-vehicle identity signing keypairs
described above, embedded in every message (self-certifying envelope).
Signature verification happens BEFORE decryption is attempted, so a
tampered or forged message never reaches the AEAD step at all.

Owner: Member A (stub) -> Stage 3 (Phase 8) -> Phase 8b refinements (this file)
"""

from __future__ import annotations
import base64
import json
import logging
import os
import random
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from nacl import bindings as nacl_bindings
from pqcrypto.kem.ml_kem_768 import (
    encrypt as _kyber768_encapsulate,     # (public_key) -> (ciphertext, shared_secret)
    decrypt as _kyber768_decapsulate,     # (secret_key, ciphertext) -> shared_secret
)
from pqcrypto.kem.ml_kem_1024 import (
    encrypt as _kyber1024_encapsulate,
    decrypt as _kyber1024_decapsulate,
)
from pqcrypto.sign.falcon_512 import (
    generate_keypair as _falcon512_generate_keypair,
    sign as _falcon512_sign,
    verify as _falcon512_verify,
)
from pqcrypto.sign.falcon_1024 import (
    generate_keypair as _falcon1024_generate_keypair,
    sign as _falcon1024_sign,
    verify as _falcon1024_verify,
)

from common.message_schema import (
    MODE_NORMAL, MODE_SECURE, WIRE_FORMAT_VERSION, REPLAY_MAX_AGE_S,
)

logger = logging.getLogger(__name__)

# Per-epoch key refresh window (Phase 8b) — same randomized-per-arming
# pattern as network_controller.py's revert timer, for the same reason
# (a fixed interval is a timing side-channel).
EPOCH_MIN_S: float = 10.0
EPOCH_MAX_S: float = 15.0

_HKDF_INFO = {
    MODE_NORMAL: b"v2v-normal-hybrid-aead-key",
    MODE_SECURE: b"v2v-secure-hybrid-aead-key",
}

# Kyber tier used for hybrid key agreement, per mode (Phase 8b: MODE_SECURE
# escalates from 768 to 1024; MODE_NORMAL stays at 768).
_KYBER_BACKENDS = {
    MODE_NORMAL: {
        "encapsulate": _kyber768_encapsulate,
        "decapsulate": _kyber768_decapsulate,
        "pub_file": "kyber_network_public.bin",
        "priv_file": "kyber_network_private.bin",
    },
    MODE_SECURE: {
        "encapsulate": _kyber1024_encapsulate,
        "decapsulate": _kyber1024_decapsulate,
        "pub_file": "kyber1024_network_public.bin",
        "priv_file": "kyber1024_network_private.bin",
    },
}

# Identity signing algorithm used for per-message signing, per mode
# (Phase 8b: MODE_NORMAL -> fast ECDSA, MODE_SECURE -> FALCON-1024 on every
# message during an active incident).
_SIGN_KEY_TYPE_FOR_MODE = {MODE_NORMAL: "ecdsa", MODE_SECURE: "falcon1024"}


# ── Network keypair loading (shared, provisioned — see module docstring) ──────
def _network_keys_dir() -> Path:
    """
    In container: /app/common/network_keys (Dockerfile flattens app/*.py and
    common/ into the same /app directory). At project root (dev/tests):
    common/ is a sibling of vehicle/, not nested under it.
    """
    candidates = [
        Path(__file__).resolve().parent / "common" / "network_keys",
        Path(__file__).resolve().parent.parent / "common" / "network_keys",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"network_keys/ not found in any candidate path: {[str(p) for p in candidates]}. "
        f"Run `python3 common/generate_network_keys.py` once to provision it."
    )


_ecdh_network_cache: Optional[Tuple[Any, Any]] = None      # (public, private)
_kyber_network_cache: Dict[str, Tuple[bytes, bytes]] = {}  # mode -> (public, private)


def _load_ecdh_network_keys() -> Tuple[Any, Any]:
    """The single shared ECDH P-256 network keypair — used for the hybrid
    combiner in BOTH modes (only the Kyber tier differs by mode)."""
    global _ecdh_network_cache
    if _ecdh_network_cache is not None:
        return _ecdh_network_cache
    d = _network_keys_dir()
    public_key = serialization.load_pem_public_key((d / "ecdh_network_public.pem").read_bytes())
    private_key = serialization.load_pem_private_key(
        (d / "ecdh_network_private.pem").read_bytes(), password=None
    )
    _ecdh_network_cache = (public_key, private_key)
    return _ecdh_network_cache


def _load_kyber_network_keys(mode: str) -> Tuple[bytes, bytes]:
    """Returns (public_key_bytes, private_key_bytes) for the Kyber tier
    matching `mode` (768 for MODE_NORMAL, 1024 for MODE_SECURE)."""
    if mode in _kyber_network_cache:
        return _kyber_network_cache[mode]
    d = _network_keys_dir()
    backend = _KYBER_BACKENDS[mode]
    public_key = (d / backend["pub_file"]).read_bytes()
    private_key = (d / backend["priv_file"]).read_bytes()
    _kyber_network_cache[mode] = (public_key, private_key)
    return _kyber_network_cache[mode]


# ── Per-vehicle identity keypairs (real, generated fresh per process) ─────────
_IDENTITY_KEY_TYPES = ("ecdsa", "falcon512", "falcon1024")
_identity_cache: Dict[str, Tuple[bytes, Any]] = {}   # key_type -> (public_bytes, private_material)

# Keys generated but NOT yet active (H.15 two-phase rotation). Populated by
# prepare_identity_rotation(), drained by commit_identity_rotation(). The
# beacon endorses whatever is staged here so peers hold a binding before the
# first message signed with it. Guarded by _state_lock like the active cache.
_pending_identity: Dict[str, Tuple[bytes, Any]] = {}

# Downgrade accounting (H.16). The real run emitted 1,833 WARNING lines for
# this in under five minutes, which buries everything else in the log. Count
# them all, log periodically.
_downgrade_count = 0
_DOWNGRADE_LOG_EVERY = 250


def _note_downgrade() -> None:
    global _downgrade_count
    _downgrade_count += 1
    if _downgrade_count % _DOWNGRADE_LOG_EVERY == 1:
        logger.warning(
            f"[crypto_switch] DOWNGRADED traffic accepted for IDS intake "
            f"(peer in MODE_NORMAL, this vehicle escalated): "
            f"{_downgrade_count} so far. These are excluded from trust "
            f"actions but still analysed — see BUILD_PLAN H.16."
        )


def downgrade_stats() -> Dict[str, int]:
    """Observability for downgraded traffic, so a run can quantify how much
    of it occurs rather than inferring it from log volume."""
    return {"downgraded_accepted": _downgrade_count}

# Guards _identity_cache, _epoch_cache and _epoch_counter (BUILD_PLAN H.11).
# Until sign_and_encrypt() was moved onto an executor these globals were only
# ever touched from the single asyncio thread and needed no protection. Now
# the generation loop signs on a worker thread while the beacon timer and the
# reception path still run on the event loop, so the check-then-act sequences
# in _get_epoch_material() and _get_identity_keypair() can interleave.
#
# RLock, not Lock: _get_epoch_material() calls into helpers that also take it.
#
# Scope rule — hold this ONLY around cache reads/writes, never around the
# actual signing or key generation. Signing needs no shared state once it
# holds its epoch material and keypair tuple, and FALCON keygen takes ~400 ms
# on target hardware; serialising either would reintroduce the very stall this
# change removes.
_state_lock = threading.RLock()


def _generate_keypair(key_type: str) -> Tuple[bytes, Any]:
    """
    Generate a fresh (public_key_bytes, private_key_material) identity
    keypair for `key_type`. Called once per key_type per process (each
    vehicle/attacker container is its own process, so this naturally gives
    every vehicle its own identity — see module docstring for what this
    proves and doesn't prove without a real PKI).
    """
    if key_type == "falcon512":
        return _falcon512_generate_keypair()   # (public, private), both raw bytes
    if key_type == "falcon1024":
        return _falcon1024_generate_keypair()
    if key_type == "ecdsa":
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_bytes = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        return pub_bytes, priv   # pub is bytes, priv is a cryptography key object
    raise ValueError(f"Unknown identity key_type: {key_type!r}")


def _get_identity_keypair(key_type: str) -> Tuple[bytes, Any]:
    """Returns this process's (public, private) pair for `key_type`.

    Thread-safe (BUILD_PLAN H.11): callers may now run on an executor thread
    because sign_and_encrypt() is dispatched off the event loop. The check-
    then-create below is not atomic on its own — two threads could both see a
    missing key and both generate one, leaving the loser's public key
    published in a message whose cache entry had already been replaced.

    Returns a TUPLE, so once a caller holds it, a concurrent rotation cannot
    split its (pub, priv) pair — the message is always signed with a
    consistent identity even if rotation lands mid-signature.
    """
    with _state_lock:
        if key_type not in _identity_cache:
            _identity_cache[key_type] = _generate_keypair(key_type)
            logger.info(f"[crypto_switch] Generated fresh {key_type} identity keypair for this process")
        return _identity_cache[key_type]


def _check_rotatable(key_types: Tuple[str, ...]) -> None:
    if "falcon512" in key_types:
        raise ValueError(
            "refusing to rotate the falcon512 beacon key — it is the identity "
            "root that endorses the others (BUILD_PLAN H.9.5)"
        )


def prepare_identity_rotation(
    key_types: Tuple[str, ...] = ("ecdsa", "falcon1024")
) -> Dict[str, bytes]:
    """
    Generate the NEXT identity keypairs and stage them, WITHOUT activating them.

    Half of the two-phase rotation that closes H.14's forward gap (H.15). The
    old single-shot rotate_identity_keys() swapped keys and only then published
    an endorsing beacon, leaving a window in which this vehicle signed with a
    key its peers had no binding for. Any message in that window fell back to
    raw sig_pub, so a blacklisted-by-root sender briefly looked clean.

    Sequence is now: prepare -> beacon (endorses the STAGED keys) -> commit.
    Peers therefore always learn a binding BEFORE the first message using it.

    Generation runs OUTSIDE the lock — FALCON-1024 keygen is ~79 ms here and
    ~400 ms on S32G-class silicon, and holding a lock that long would stall
    every signer. Only the staging write is locked.
    """
    _check_rotatable(key_types)
    fresh = {kt: _generate_keypair(kt) for kt in key_types}   # unlocked, slow
    with _state_lock:                                          # locked, fast
        _pending_identity.clear()
        _pending_identity.update(fresh)
    logger.info(f"[crypto_switch] Staged next identity keys: {', '.join(key_types)}")
    return {kt: pair[0] for kt, pair in fresh.items()}


def commit_identity_rotation() -> Dict[str, bytes]:
    """
    Activate previously staged keys. No-op (returns {}) if nothing is staged.

    From this moment sign_and_encrypt() uses the new keys — which is safe only
    because the beacon endorsing them has already gone out.
    """
    with _state_lock:
        if not _pending_identity:
            return {}
        _identity_cache.update(_pending_identity)
        activated = {kt: pair[0] for kt, pair in _pending_identity.items()}
        _pending_identity.clear()
    logger.info(f"[crypto_switch] Activated identity keys: {', '.join(activated)}")
    return activated


def peek_identity_for_beacon(key_type: str) -> bytes:
    """Public key the NEXT beacon should endorse: the staged one if a rotation
    is in flight, otherwise the active one. Keeps make_epoch_beacon() honest
    about which generation it is vouching for."""
    with _state_lock:
        if key_type in _pending_identity:
            return _pending_identity[key_type][0]
    return _get_identity_keypair(key_type)[0]


def rotate_identity_keys(
    key_types: Tuple[str, ...] = ("ecdsa", "falcon1024")
) -> Dict[str, bytes]:
    """Single-shot rotation (prepare + commit with no beacon between).

    Retained for tests and manual use. PRODUCTION SHOULD NOT CALL THIS — the
    beacon loop uses prepare/commit so peers learn the binding first. Calling
    it directly reopens H.14's forward gap.
    """
    _check_rotatable(key_types)
    prepare_identity_rotation(key_types)
    return commit_identity_rotation()


# ── Signing / verification (dispatches on key_type, not mode directly) ────────
def _sign_raw(key_type: str, private_material: Any, data: bytes) -> bytes:
    if key_type == "falcon512":
        return _falcon512_sign(private_material, data)
    if key_type == "falcon1024":
        return _falcon1024_sign(private_material, data)
    return private_material.sign(data, ec.ECDSA(hashes.SHA256()))


def _verify_raw(key_type: str, public_bytes: bytes, data: bytes, sig: bytes) -> bool:
    try:
        if key_type == "falcon512":
            return bool(_falcon512_verify(public_bytes, data, sig))
        if key_type == "falcon1024":
            return bool(_falcon1024_verify(public_bytes, data, sig))
        public_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_bytes)
        public_key.verify(sig, data, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False
    except Exception as e:
        logger.warning(f"[crypto_switch] Signature check raised {type(e).__name__}: {e}")
        return False


def _sign(mode: str, private_material: Any, data: bytes) -> bytes:
    return _sign_raw(_SIGN_KEY_TYPE_FOR_MODE[mode], private_material, data)


def _verify_signature(mode: str, public_bytes: bytes, data: bytes, sig: bytes) -> bool:
    return _verify_raw(_SIGN_KEY_TYPE_FOR_MODE[mode], public_bytes, data, sig)


# ── Hybrid key agreement (ECDH P-256 + Kyber, combined via HKDF) ──────────────
def _hkdf(mode: str, combined_secret: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO[mode],
    ).derive(combined_secret)


def _agree_key_sender_fresh(mode: str) -> Tuple[bytes, bytes, bytes]:
    """
    Sender side: FRESH hybrid key agreement (real ECDH exchange + real KEM
    encapsulation every call — this is the actual PQC work the benchmarking
    requirement measures). Returns (symmetric_key, eph_pub_bytes, kem_ct_bytes).

    Not epoch-aware itself — _get_epoch_material() below wraps this with the
    per-epoch caching so this function always does real fresh crypto work
    when called, exactly like Phase 8's per-message design did.
    """
    ecdh_network_pub, _ = _load_ecdh_network_keys()
    kyber_network_pub, _ = _load_kyber_network_keys(mode)

    ephemeral_priv = ec.generate_private_key(ec.SECP256R1())
    ecdh_shared = ephemeral_priv.exchange(ec.ECDH(), ecdh_network_pub)
    eph_pub_bytes = ephemeral_priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )

    kem_ct, kem_shared = _KYBER_BACKENDS[mode]["encapsulate"](kyber_network_pub)

    symmetric_key = _hkdf(mode, ecdh_shared + kem_shared)
    return symmetric_key, eph_pub_bytes, kem_ct


def _agree_key_receiver(mode: str, eph_pub_bytes: bytes, kem_ct: bytes) -> bytes:
    """Receiver side: recover the same symmetric key using both network
    private keys. Not epoch-aware — deterministically recovers whatever key
    the sender used for THIS message's embedded material, regardless of the
    receiver's own epoch timing (the receiver never needs to track the
    sender's epoch boundaries at all)."""
    _, ecdh_network_priv = _load_ecdh_network_keys()
    _, kyber_network_priv = _load_kyber_network_keys(mode)

    ephemeral_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), eph_pub_bytes)
    ecdh_shared = ecdh_network_priv.exchange(ec.ECDH(), ephemeral_pub)
    kem_shared = _KYBER_BACKENDS[mode]["decapsulate"](kyber_network_priv, kem_ct)

    return _hkdf(mode, ecdh_shared + kem_shared)


# ── Per-epoch key caching (Phase 8b: replaces Phase 8's per-message agreement) ─
# mode -> {"key": bytes, "eph_pub": bytes, "kem_ct": bytes, "expiry": float, "epoch_id": int}
_epoch_cache: Dict[str, Dict[str, Any]] = {}
_epoch_counter: Dict[str, int] = {MODE_NORMAL: 0, MODE_SECURE: 0}


def _get_epoch_material(mode: str) -> Dict[str, Any]:
    """
    BEACON-ONLY as of BUILD_PLAN H.12. Do NOT call this from the message path.

    Returns this process's current epoch key material for `mode`, performing a
    fresh hybrid key agreement only when no epoch is cached or the cached one
    expired. Expiry is a randomized 10-15 s window, resampled every time an
    epoch is (re)armed (same pattern as network_controller.py's revert timer).

    Its ONLY remaining caller is make_epoch_beacon(), which needs a stable
    per-epoch KEM ciphertext to bind into its endorsement statement.
    sign_and_encrypt() used to call this too; it now performs a fresh
    agreement per message, so that traffic gets per-message forward secrecy
    instead of per-epoch. Re-attaching this to the message path would silently
    undo that.
    """
    # Locked check-then-act (BUILD_PLAN H.11). Unguarded, two threads could
    # both observe an expired epoch and both arm a new one: one key agreement
    # wasted, the epoch counter double-incremented, and two messages in the
    # same window signed under different epoch IDs — silently breaking the
    # "one epoch per 10-15 s" property the beacon asserts.
    #
    # The work inside is a hybrid ECDH + KEM agreement, ~0.3 ms measured. That
    # is short enough to hold the lock across; the expensive operations
    # (signing, keygen) are deliberately outside it.
    with _state_lock:
        cached = _epoch_cache.get(mode)
        now = time.time()
        if cached is not None and now < cached["expiry"]:
            return cached

        key, eph_pub, kem_ct = _agree_key_sender_fresh(mode)
        _epoch_counter[mode] += 1
        cached = {
            "key": key,
            "eph_pub": eph_pub,
            "kem_ct": kem_ct,
            "expiry": now + random.uniform(EPOCH_MIN_S, EPOCH_MAX_S),
            "epoch_id": _epoch_counter[mode],
        }
        _epoch_cache[mode] = cached
        logger.debug(f"[crypto_switch] New epoch #{cached['epoch_id']} for mode={mode}")
        return cached


def force_new_epoch(mode: str) -> None:
    """Invalidates the cached epoch for `mode`, forcing the next message to
    perform a fresh key agreement. Exposed for tests and for callers that
    want to force-rotate (e.g. immediately on a mode switch)."""
    with _state_lock:
        _epoch_cache.pop(mode, None)


def current_epoch_id(mode: str) -> int:
    """Current epoch counter for `mode` (0 if no epoch armed yet this
    process). Used by the epoch beacon to report which epoch it's endorsing."""
    cached = _epoch_cache.get(mode)
    return cached["epoch_id"] if cached else 0


# ── AEAD encryption ────────────────────────────────────────────────────────────
def _aead_encrypt(mode: str, key: bytes, plaintext: bytes) -> Tuple[bytes, bytes]:
    if mode == MODE_SECURE:
        nonce = os.urandom(24)   # XChaCha20's extended nonce
        ciphertext = nacl_bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
            plaintext, None, nonce, key
        )
    else:
        nonce = os.urandom(12)   # AES-GCM standard nonce
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    return ciphertext, nonce


def _aead_decrypt(mode: str, key: bytes, ciphertext: bytes, nonce: bytes) -> Optional[bytes]:
    try:
        if mode == MODE_SECURE:
            return nacl_bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
                ciphertext, None, nonce, key
            )
        return AESGCM(key).decrypt(nonce, ciphertext, None)
    except Exception:
        return None   # tampered ciphertext, wrong key, or corrupted tag


# ── Public API: BSM sign+encrypt / verify+decrypt (frozen — do not rename) ────
def sign_and_encrypt(message: dict, mode: str = MODE_NORMAL) -> dict:
    """
    Sign and encrypt an outgoing BSM message before publishing to Redis.

    Parameters
    ----------
    message : dict  — the raw BSM message dict (already serialised-ready)
    mode    : str   — MODE_NORMAL or MODE_SECURE

    Returns
    -------
    dict — {"mode", "payload", "nonce", "eph_pub", "kem_ct", "sig", "sig_pub"},
           all binary fields base64-encoded so the whole dict is JSON-safe
           for Redis pub/sub. "eph_pub"+"kem_ct" are ALWAYS both present now
           (Phase 8b: hybrid key agreement in both modes, was mode-conditional
           single-field in Phase 8).
    """
    if mode not in (MODE_NORMAL, MODE_SECURE):
        logger.warning(f"[crypto_switch] Unknown mode '{mode}', defaulting to normal")
        mode = MODE_NORMAL

    plaintext = json.dumps(message).encode("utf-8")

    # PER-MESSAGE hybrid key agreement (BUILD_PLAN H.12). Phase 8b cached this
    # per epoch (10-15 s) to amortize the KEM cost; that caching is removed.
    # Three reasons:
    #   1. Forward secrecy is per message again, not per epoch. A compromised
    #      epoch key exposed up to 15 s of traffic; now it exposes one message.
    #   2. It restores symmetry with the receive path, which never cached —
    #      _agree_key_receiver() has always run fresh on every inbound message.
    #      The asymmetry meant sender and receiver did different amounts of
    #      work for the same message, which made the cost model confusing.
    #   3. The cost that motivated the cache is no longer significant. Measured
    #      here: ECDH keygen 0.036 + exchange 0.084 + ML-KEM encap 0.187/0.274
    #      = ~0.31 ms normal, ~0.39 ms secure. Against a 15.9 ms FALCON-1024
    #      signature in secure mode that is ~2%; and signing now runs off the
    #      event loop anyway (H.11), so it costs no responsiveness.
    #
    # The EPOCH concept survives for the beacon only — see make_epoch_beacon().
    sym_key, eph_pub, kem_ct = _agree_key_sender_fresh(mode)
    ciphertext, nonce = _aead_encrypt(mode, sym_key, plaintext)

    key_type = _SIGN_KEY_TYPE_FOR_MODE[mode]
    sig_pub, sig_priv = _get_identity_keypair(key_type)

    # Millisecond timestamp, fixed 8-byte big-endian so the concatenation below
    # stays unambiguous (H.15). It goes INSIDE the signed blob — a timestamp an
    # attacker could rewrite would provide no replay bound at all.
    ts_ms = int(time.time() * 1000)
    ts_bytes = ts_ms.to_bytes(8, "big")

    # Sign the transmitted ciphertext+nonce+kem material+timestamp
    # (encrypt-then-sign) — binds every piece of transmitted crypto material
    # together so an attacker can't mix-and-match parts from different valid
    # messages, and can't shift a captured message's age.
    signed_blob = ciphertext + nonce + eph_pub + kem_ct + ts_bytes
    signature = _sign(mode, sig_priv, signed_blob)

    return {
        "v": WIRE_FORMAT_VERSION,
        "mode": mode,
        "ts": ts_ms,
        "payload": base64.b64encode(ciphertext).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "eph_pub": base64.b64encode(eph_pub).decode("ascii"),
        "kem_ct": base64.b64encode(kem_ct).decode("ascii"),
        "sig": base64.b64encode(signature).decode("ascii"),
        "sig_pub": base64.b64encode(sig_pub).decode("ascii"),
    }


def extract_sig_pub(payload: dict) -> Optional[bytes]:
    """
    Cheaply extracts and base64-decodes just the sig_pub field from a raw
    payload dict, WITHOUT performing any signature verification or
    decryption. Phase 8b blacklist-based crypto-layer exclusion: the caller
    checks this against a sig_pub-keyed blacklist BEFORE paying for the
    expensive FALCON-1024 verify, skipping it entirely for traffic already
    known-bad. Returns None if the field is missing or malformed.
    """
    try:
        return base64.b64decode(payload["sig_pub"])
    except (KeyError, TypeError, ValueError):
        return None


def _verify_and_decrypt_impl(payload: dict, mode: str) -> Optional[Tuple[dict, bytes, bool]]:
    """Shared implementation for the three public entry points — returns
    (msg_dict, sig_pub_bytes, downgraded) or None. Kept private so each
    public entry point's return contract stays independently frozen."""
    # ── Wire-version gate (H.15) ────────────────────────────────────────────
    # Fail LOUDLY on skew. Before this existed, a mixed-version fleet just saw
    # every message fail signature verification with no hint why.
    peer_v = payload.get("v")
    if peer_v != WIRE_FORMAT_VERSION:
        logger.error(
            f"[crypto_switch] WIRE VERSION MISMATCH: peer sent v={peer_v}, "
            f"this build speaks v={WIRE_FORMAT_VERSION}. Discarding. "
            f"All containers must be rebuilt from the same source."
        )
        return None

    effective_mode = payload.get("mode", mode)
    if effective_mode not in (MODE_NORMAL, MODE_SECURE):
        logger.warning(f"[crypto_switch] Unknown mode '{effective_mode}' in payload — discarding")
        return None

    # ── Downgrade detection (H.15, REWORKED in H.16) ────────────────────────
    # A downgraded message is MARKED, not discarded.
    #
    # H.15 rejected these outright. A real 10-vehicle run showed why that was
    # wrong: 1,833 rejections, and because rejected messages never reached the
    # IDS, per-sender windows never filled (18 verdicts stalled at 1/15).
    # Stage 2 ran 8 times against 2,154 in the previous run — detection
    # collapsed during exactly the incidents the escalation exists for.
    #
    # The fix follows the precedent already set by the Section 6.3 decision
    # ("gates network actions only — IDS intake is never gated"): the
    # downgrade gates TRUST, not OBSERVATION. The message is still fully
    # verified and decrypted, so the IDS can see it; the caller receives a
    # `downgraded` flag and must not treat it as full-tier authenticated.
    #
    # Note the security property is preserved: an attacker gains nothing by
    # downgrading, because detection still runs on their traffic and a
    # downgraded message can never vouch for anything.
    downgraded = (effective_mode == MODE_NORMAL and mode == MODE_SECURE)
    if downgraded:
        _note_downgrade()

    try:
        ciphertext = base64.b64decode(payload["payload"])
        nonce = base64.b64decode(payload["nonce"])
        eph_pub = base64.b64decode(payload["eph_pub"])
        kem_ct = base64.b64decode(payload["kem_ct"])
        signature = base64.b64decode(payload["sig"])
        sig_pub = base64.b64decode(payload["sig_pub"])
        ts_ms = int(payload["ts"])
    except (KeyError, TypeError, ValueError) as e:
        logger.warning(f"[crypto_switch] Malformed payload — discarding: {e}")
        return None

    # ── Replay gate (H.15) ──────────────────────────────────────────────────
    # Checked BEFORE the signature so a flood of stale replays costs a
    # subtraction rather than a FALCON-1024 verify. The timestamp is inside
    # the signed blob, so a forged one fails verification a moment later —
    # this check is a cheap filter, not the security boundary itself.
    age_s = time.time() - (ts_ms / 1000.0)
    if abs(age_s) > REPLAY_MAX_AGE_S:
        logger.warning(
            f"[crypto_switch] REPLAY/SKEW REJECTED: message age {age_s:.1f}s "
            f"exceeds +/-{REPLAY_MAX_AGE_S}s window — discarding"
        )
        return None

    signed_blob = ciphertext + nonce + eph_pub + kem_ct + ts_ms.to_bytes(8, "big")
    if not _verify_signature(effective_mode, sig_pub, signed_blob, signature):
        logger.warning(
            f"[crypto_switch] Signature verification failed ({effective_mode}) — "
            f"tampered or forged message, discarding"
        )
        return None

    try:
        sym_key = _agree_key_receiver(effective_mode, eph_pub, kem_ct)
    except Exception as e:
        logger.warning(f"[crypto_switch] Key recovery failed: {e}")
        return None

    plaintext = _aead_decrypt(effective_mode, sym_key, ciphertext, nonce)
    if plaintext is None:
        logger.warning(
            f"[crypto_switch] AEAD decryption failed ({effective_mode}) — "
            f"tampered ciphertext, discarding"
        )
        return None

    try:
        return json.loads(plaintext), sig_pub, downgraded
    except json.JSONDecodeError as e:
        logger.warning(f"[crypto_switch] Decrypted payload is not valid JSON — discarding: {e}")
        return None


def verify_and_decrypt(payload: dict, mode: str = MODE_NORMAL) -> dict | None:
    """
    Verify and decrypt an incoming BSM payload received from Redis.

    Parameters
    ----------
    payload : dict — the raw payload received from Redis
    mode    : str  — fallback mode if payload["mode"] is missing (shouldn't
                      normally happen for well-formed messages — the mode
                      the SENDER actually used is authoritative)

    Returns
    -------
    dict  — the decrypted + verified BSM message dict, or
    None  — if verification or decryption fails (caller discards and may
            blacklist the sender) — covers: unknown mode, malformed payload,
            invalid/forged signature (checked BEFORE decryption is
            attempted), or a tampered/corrupted ciphertext.
    """
    result = _verify_and_decrypt_impl(payload, mode)
    return result[0] if result else None


def verify_and_decrypt_with_identity(payload: dict, mode: str = MODE_NORMAL) -> Optional[Tuple[dict, bytes]]:
    """
    Phase 8b additive variant of verify_and_decrypt() that ALSO returns the
    sender's sig_pub bytes (the cryptographically meaningful identity
    anchor), for callers that need to key a blacklist by sig_pub rather than
    the self-declared senderID string embedded in the message content.
    verify_and_decrypt() itself is left unchanged (frozen return contract —
    every existing caller/test keeps working) — this is a new, separate
    entry point, not a signature change to the old one.

    Returns
    -------
    (msg_dict, sig_pub_bytes) — on success, or
    None                      — on any verification/decryption failure
                                 (same failure conditions as verify_and_decrypt).

    Does NOT report whether the message was downgraded — use
    verify_and_decrypt_full() for that. Contract deliberately unchanged so
    existing callers and tests keep working (H.16).
    """
    result = _verify_and_decrypt_impl(payload, mode)
    return (result[0], result[1]) if result else None


def verify_and_decrypt_full(
    payload: dict, mode: str = MODE_NORMAL
) -> Optional[Tuple[dict, bytes, bool]]:
    """
    H.16 entry point: everything the other two return, PLUS whether the
    message arrived at a weaker crypto tier than this vehicle is currently
    using (`downgraded`).

    A downgraded message is fully verified and decrypted — its signature and
    AEAD were checked exactly as any other — so it is safe to analyse. What it
    must NOT do is act as full-tier authentication: callers should keep it out
    of trust-conferring paths. Detection is not a trust-conferring path, which
    is why the IDS still sees it.

    Returns
    -------
    (msg_dict, sig_pub_bytes, downgraded) — on success, or
    None                                  — on any verification failure.
    """
    return _verify_and_decrypt_impl(payload, mode)


# ── Periodic FALCON-512 epoch beacon (Phase 8b) ────────────────────────────────
def make_epoch_beacon(vehicle_id: str) -> dict:
    """
    Builds and signs a FALCON-512 statement endorsing this vehicle's CURRENT
    ECDSA identity key, for the current MODE_NORMAL epoch (the beacon always
    endorses the ECDSA key specifically, regardless of which mode the
    vehicle happens to be in right now — see module docstring). Also carries
    that epoch's Kyber-768 ciphertext, cryptographically binding the epoch's
    KEM material to the endorsement.

    Forces a MODE_NORMAL epoch to exist (arms one if none is cached yet) so
    there is always real epoch material to endorse, even if this vehicle
    hasn't sent a normal-mode BSM yet this epoch.

    Returns
    -------
    dict — {"vehicle_id", "epoch_id", "timestamp", "ecdsa_pub", "kem_ct",
            "falcon_pub", "falcon_sig"}, all binary fields base64-encoded.
    """
    epoch = _get_epoch_material(MODE_NORMAL)
    # Endorse the keys this vehicle is ABOUT to use if a rotation is staged,
    # otherwise the ones it is using (H.15). This is what closes the forward
    # gap: the binding reaches peers before the first message that needs it.
    ecdsa_pub = peek_identity_for_beacon("ecdsa")
    falcon1024_pub = peek_identity_for_beacon("falcon1024")
    falcon_pub, falcon_priv = _get_identity_keypair("falcon512")

    # Statement now endorses BOTH per-message signing identities (BUILD_PLAN
    # H.9.5): the ECDSA key used in MODE_NORMAL and the FALCON-1024 key used
    # in MODE_SECURE. Previously only ECDSA was endorsed, which left the
    # secure-mode identity unanchored — and made the FALCON-1024 key
    # unrotatable, since peers had no way to learn a new one was legitimate.
    #
    # Concatenation is unambiguous without length prefixes because every
    # component is fixed-width for a given parameter set: ECDSA P-256
    # uncompressed point, FALCON-1024 public key 1793 B, ML-KEM-768
    # ciphertext 1088 B, epoch_id 8 B. If any of those ever become
    # variable-length, this MUST become length-prefixed first.
    statement = (ecdsa_pub + falcon1024_pub + epoch["kem_ct"]
                 + epoch["epoch_id"].to_bytes(8, "big"))
    signature = _sign_raw("falcon512", falcon_priv, statement)

    return {
        "v": WIRE_FORMAT_VERSION,
        "vehicle_id": vehicle_id,
        "epoch_id": epoch["epoch_id"],
        "timestamp": time.time(),
        "ecdsa_pub": base64.b64encode(ecdsa_pub).decode("ascii"),
        "falcon1024_pub": base64.b64encode(falcon1024_pub).decode("ascii"),
        "kem_ct": base64.b64encode(epoch["kem_ct"]).decode("ascii"),
        "falcon_pub": base64.b64encode(falcon_pub).decode("ascii"),
        "falcon_sig": base64.b64encode(signature).decode("ascii"),
    }


def verify_epoch_beacon(beacon: dict) -> bool:
    """
    Verifies a received epoch beacon's FALCON-512 signature over its own
    endorsement statement. Returns True iff the statement is internally
    consistent and the signature is valid for the embedded falcon_pub —
    does NOT (and cannot) prove the falcon_pub itself belongs to a
    legitimate vehicle without a real PKI, same documented limitation as
    the rest of this module's identity model.
    """
    peer_v = beacon.get("v")
    if peer_v != WIRE_FORMAT_VERSION:
        logger.error(
            f"[crypto_switch] BEACON WIRE VERSION MISMATCH: peer sent v={peer_v}, "
            f"this build speaks v={WIRE_FORMAT_VERSION}. Discarding — rebuild "
            f"all containers from the same source."
        )
        return False

    try:
        ecdsa_pub = base64.b64decode(beacon["ecdsa_pub"])
        falcon1024_pub = base64.b64decode(beacon["falcon1024_pub"])
        kem_ct = base64.b64decode(beacon["kem_ct"])
        epoch_id = int(beacon["epoch_id"])
        falcon_pub = base64.b64decode(beacon["falcon_pub"])
        falcon_sig = base64.b64decode(beacon["falcon_sig"])
    except (KeyError, TypeError, ValueError) as e:
        # A beacon without falcon1024_pub is a PRE-H.9.5 beacon. Rejecting it
        # is deliberate: accepting it would leave the secure-mode identity
        # unendorsed, which is the exact gap this change closes. All
        # containers must be rebuilt together — this is a wire-format change.
        logger.warning(f"[crypto_switch] Malformed epoch beacon — discarding: {e}")
        return False

    statement = (ecdsa_pub + falcon1024_pub + kem_ct
                 + epoch_id.to_bytes(8, "big"))
    return _verify_raw("falcon512", falcon_pub, statement, falcon_sig)


def beacon_identity_binding(beacon: dict) -> Optional[Dict[str, bytes]]:
    """
    Returns the identity binding a VERIFIED beacon asserts, or None if the
    beacon does not verify.

    This is the lookup that makes identity-key rotation safe against blacklist
    evasion (BUILD_PLAN H.9.5). The FALCON-512 beacon key is the STABLE root —
    it never rotates — while the ECDSA and FALCON-1024 per-message keys may.
    Blacklisting the root instead of the rotating leaf means an attacker
    cannot escape a blacklist by re-keying.

    Returns {"root": falcon512_pub, "ecdsa": ecdsa_pub,
             "falcon1024": falcon1024_pub}.
    """
    if not verify_epoch_beacon(beacon):
        return None
    try:
        return {
            "root": base64.b64decode(beacon["falcon_pub"]),
            "ecdsa": base64.b64decode(beacon["ecdsa_pub"]),
            "falcon1024": base64.b64decode(beacon["falcon1024_pub"]),
        }
    except (KeyError, TypeError, ValueError):
        return None
