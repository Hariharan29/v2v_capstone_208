"""
generate_network_keys.py — One-time V2V network keypair provisioning
======================================================================
Generates the SHARED network keypairs crypto_switch.py and fl_crypto.py use
for broadcast-compatible hybrid encryption:

  BSM channel (vehicle <-> vehicle, broadcast over Redis bsm:broadcast):
    - ECDH P-256              (MODE_NORMAL baseline  — BUILD_PLAN.md Phase 8)
    - ML-KEM-768 (Kyber-768)  (MODE_NORMAL hybrid component AND MODE_SECURE
                                default tier — Phase 8b: hybrid ECDH+Kyber-768
                                is now the always-on baseline in both modes,
                                not just MODE_SECURE)
    - ML-KEM-1024 (Kyber-1024) (MODE_SECURE ESCALATED tier only — Phase 8b:
                                on an active IDS-triggered incident, the
                                vehicle-side stack escalates from the
                                Kyber-768/FALCON-512 secure baseline to
                                Kyber-1024/FALCON-1024 for the duration of
                                the incident. Not used by the FL channel or
                                by MODE_NORMAL.)

  FL channel (vehicle -> FL server, over Flower's gRPC connection):
    - ECDH P-256 + ML-KEM-768 (Phase 8b decision 3: SAME hybrid primitives as
                                vehicle-side MODE_NORMAL, but this is a
                                SEPARATE keypair dedicated to the FL server as
                                recipient — the FL channel is one-sender-to-
                                one-receiver (each vehicle -> the server), not
                                the many-to-many broadcast the BSM channel is,
                                so reusing the BSM network keypair would let
                                any vehicle decrypt FL traffic meant for the
                                server, not just the server itself. Pinned
                                permanently at the 768/512 tier — the FL
                                channel never escalates, regardless of
                                vehicle-side mode switching, per Phase 8b
                                decision 3's rationale.)

Why SHARED keypairs, not per-vehicle pairwise ones: BSM messages are
broadcast to every subscriber over Redis pub/sub (bsm:broadcast), not
addressed to one recipient — standard pairwise ECDH/KEM key agreement has no
single "other party" to agree a key with. Any vehicle holding a network
PRIVATE key can recover the per-message symmetric key from the ephemeral
public key / KEM ciphertext embedded in each message; this is the same
pattern real broadcast/group encryption schemes use (one group public key,
one group private key shared among authorised members) — not a shortcut
specific to this project. The FL-channel keypair follows the identical
mechanism for a different reason: simple, consistent file-based provisioning
across every container, with the FL server being the only party that
actually needs (or is expected) to use the FL private half.

KNOWN LIMITATION (documented, not an oversight): the private halves of these
keypairs are committed to the repo and loaded independently by every
container that needs them — analogous to a V2X group credential every
legitimate vehicle (or, for the FL keypair, the server) is pre-provisioned
with (no runtime central service is involved, so this doesn't violate the
"strictly decentralized, no shared gateway" architecture rule — it's static
provisioning, like the model/ artifacts). This gives real confidentiality
against anyone OUTSIDE the provisioned fleet (the actual V2V/FL threat
model), NOT confidentiality between vehicles inside the fleet, or between a
vehicle and the server for the FL keypair specifically — which is exactly
the intended trust boundary: the server is a legitimate, trusted recipient
of FL weight updates, just as every vehicle is a legitimate recipient of BSM
broadcasts. A production deployment would provision this via a real V2X PKI
/ hardware security module, not a committed repo file. Per-message
integrity/authenticity comes from each party's own PER-VEHICLE (or, for the
server, per-process) identity signing keypair (ECDSA P-256 / FALCON-512,
generated fresh at process startup), not from these shared keypairs.

Run once (idempotent — will not overwrite existing keys):
    python3 common/generate_network_keys.py
"""
from __future__ import annotations
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from pqcrypto.kem.ml_kem_768 import generate_keypair as kyber768_generate_keypair
from pqcrypto.kem.ml_kem_1024 import generate_keypair as kyber1024_generate_keypair

OUT_DIR = Path(__file__).resolve().parent / "network_keys"


def _write_ecdh_pair(priv_path: Path, pub_path: Path) -> None:
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key()
    priv_path.write_bytes(
        priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    pub_path.write_bytes(
        pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    print(f"Wrote {priv_path} and {pub_path}")


def _write_kem_pair(priv_path: Path, pub_path: Path, generate_fn) -> None:
    pub, priv = generate_fn()
    priv_path.write_bytes(priv)
    pub_path.write_bytes(pub)
    print(f"Wrote {priv_path} ({len(priv)}B) and {pub_path} ({len(pub)}B)")


def main():
    OUT_DIR.mkdir(exist_ok=True)

    # ── BSM channel: ECDH P-256 + Kyber-768 (hybrid baseline, both modes) ──────
    bsm_ecdh_priv  = OUT_DIR / "ecdh_network_private.pem"
    bsm_ecdh_pub   = OUT_DIR / "ecdh_network_public.pem"
    bsm_kyber_priv = OUT_DIR / "kyber_network_private.bin"
    bsm_kyber_pub  = OUT_DIR / "kyber_network_public.bin"

    # ── BSM channel: Kyber-1024 (MODE_SECURE escalated tier only) ─────────────
    bsm_kyber1024_priv = OUT_DIR / "kyber1024_network_private.bin"
    bsm_kyber1024_pub  = OUT_DIR / "kyber1024_network_public.bin"

    # ── FL channel: ECDH P-256 + Kyber-768 (separate keypair, server-held) ─────
    fl_ecdh_priv  = OUT_DIR / "fl_ecdh_network_private.pem"
    fl_ecdh_pub   = OUT_DIR / "fl_ecdh_network_public.pem"
    fl_kyber_priv = OUT_DIR / "fl_kyber_network_private.bin"
    fl_kyber_pub  = OUT_DIR / "fl_kyber_network_public.bin"

    all_paths = [
        bsm_ecdh_priv, bsm_ecdh_pub, bsm_kyber_priv, bsm_kyber_pub,
        bsm_kyber1024_priv, bsm_kyber1024_pub,
        fl_ecdh_priv, fl_ecdh_pub, fl_kyber_priv, fl_kyber_pub,
    ]
    if all(p.exists() for p in all_paths):
        print(f"All network keys already exist in {OUT_DIR} — not overwriting. "
              f"Delete them first if you really want to rotate.")
        return

    if not (bsm_ecdh_priv.exists() and bsm_ecdh_pub.exists()):
        _write_ecdh_pair(bsm_ecdh_priv, bsm_ecdh_pub)
    if not (bsm_kyber_priv.exists() and bsm_kyber_pub.exists()):
        _write_kem_pair(bsm_kyber_priv, bsm_kyber_pub, kyber768_generate_keypair)
    if not (bsm_kyber1024_priv.exists() and bsm_kyber1024_pub.exists()):
        _write_kem_pair(bsm_kyber1024_priv, bsm_kyber1024_pub, kyber1024_generate_keypair)
    if not (fl_ecdh_priv.exists() and fl_ecdh_pub.exists()):
        _write_ecdh_pair(fl_ecdh_priv, fl_ecdh_pub)
    if not (fl_kyber_priv.exists() and fl_kyber_pub.exists()):
        _write_kem_pair(fl_kyber_priv, fl_kyber_pub, kyber768_generate_keypair)

    print(f"\nNetwork keys provisioned in {OUT_DIR}")


if __name__ == "__main__":
    main()
