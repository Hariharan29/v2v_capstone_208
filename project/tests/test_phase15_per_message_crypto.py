#!/usr/bin/env python3
"""
test_phase15_per_message_crypto.py — BUILD_PLAN H.12
=====================================================
Verifies that NOTHING on the message path is cached per epoch any more:
every message performs its own ECDH + KEM agreement, its own AEAD, and its
own signature. The only surviving per-epoch work is the FALCON-512 beacon.

Real crypto throughout (CLAUDE.md: never mock PQC).

Run: python3 tests/test_phase15_per_message_crypto.py
"""
from __future__ import annotations

import importlib
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "common"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def main():
    import crypto_switch as cs
    importlib.reload(cs)
    from common.message_schema import MODE_NORMAL, MODE_SECURE

    print("=" * 70)
    print("Phase 15 — per-message key agreement (H.12)")
    print("=" * 70)

    N = 8

    for mode, kem in ((MODE_NORMAL, "ML-KEM-768"), (MODE_SECURE, "ML-KEM-1024")):
        print(f"\n[{mode}] fresh material per message ({kem})")
        payloads = [cs.sign_and_encrypt({"seq": i}, mode=mode) for i in range(N)]

        kem_cts = {p["kem_ct"] for p in payloads}
        eph_pubs = {p["eph_pub"] for p in payloads}
        nonces = {p["nonce"] for p in payloads}
        sigs = {p["sig"] for p in payloads}

        check(f"{mode}: every message has a UNIQUE kem_ct",
              len(kem_cts) == N, f"{len(kem_cts)}/{N} unique")
        check(f"{mode}: every message has a UNIQUE ephemeral ECDH pubkey",
              len(eph_pubs) == N, f"{len(eph_pubs)}/{N} unique")
        check(f"{mode}: every message has a UNIQUE AEAD nonce",
              len(nonces) == N, f"{len(nonces)}/{N} unique")
        check(f"{mode}: every message has a UNIQUE signature",
              len(sigs) == N, f"{len(sigs)}/{N} unique")

        # sig_pub must NOT change per message — the identity is stable between
        # rotations. Uniqueness here would mean we were re-keying per message.
        check(f"{mode}: sig_pub is STABLE across messages (identity, not ephemeral)",
              len({p["sig_pub"] for p in payloads}) == 1)

        ok = all(cs.verify_and_decrypt(p, mode=mode) == {"seq": i}
                 for i, p in enumerate(payloads))
        check(f"{mode}: all {N} messages verify and decrypt correctly", ok)

    print("\n[3] The message path no longer touches epoch material")
    cs.force_new_epoch(MODE_NORMAL)
    cs.force_new_epoch(MODE_SECURE)
    before = dict(cs._epoch_counter)
    for i in range(5):
        cs.sign_and_encrypt({"i": i}, mode=MODE_NORMAL)
        cs.sign_and_encrypt({"i": i}, mode=MODE_SECURE)
    after = dict(cs._epoch_counter)
    check("signing 10 messages armed ZERO epochs", before == after,
          f"{before} -> {after}")

    print("\n[4] The beacon still uses epoch material (per-epoch by design)")
    b1 = cs.make_epoch_beacon("vehicle_01")
    b2 = cs.make_epoch_beacon("vehicle_01")
    check("two beacons inside one epoch share a kem_ct",
          b1["kem_ct"] == b2["kem_ct"])
    check("...and the same epoch_id", b1["epoch_id"] == b2["epoch_id"])
    check("beacon still verifies", cs.verify_epoch_beacon(b1))

    cs.force_new_epoch(MODE_NORMAL)
    b3 = cs.make_epoch_beacon("vehicle_01")
    check("a new epoch gives the beacon new material",
          b3["kem_ct"] != b1["kem_ct"])
    check("epoch_id advanced", b3["epoch_id"] > b1["epoch_id"])

    print("\n[5] Beacon material is independent of message material")
    msg = cs.sign_and_encrypt({"x": 1}, mode=MODE_NORMAL)
    beacon = cs.make_epoch_beacon("vehicle_01")
    check("a message's kem_ct is NOT the beacon's",
          msg["kem_ct"] != beacon["kem_ct"])

    print("\n[6] Measured cost of the change")
    # Measure the two in SEPARATE batches, never interleaved. An earlier draft
    # alternated them and reported secure-mode agreement at 1.264 ms against a
    # profiled 0.375 ms: each agreement timing was absorbing cache effects from
    # the 21 ms FALCON-1024 signature immediately before it. Interleaving a
    # cheap measurement with an expensive one measures the expensive one twice.
    # MIN of N, not median. This host has enough background jitter that median
    # produced an impossible reading — key agreement (0.676 ms) coming out
    # LARGER than the whole message that contains it (0.460 ms). min-of-N is
    # the standard estimator for "how fast does this code actually run",
    # because noise only ever adds time. The ratio printed below is a sanity
    # check: agreement is a strict subset of the message, so it must be <100%.
    def min_ms(fn, n=25, warmup=5):
        for _ in range(warmup):
            fn()
        best = float("inf")
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            best = min(best, (time.perf_counter() - t0) * 1000)
        return best

    for mode in (MODE_NORMAL, MODE_SECURE):
        a = min_ms(lambda m=mode: cs._agree_key_sender_fresh(m))
        t = min_ms(lambda m=mode: cs.sign_and_encrypt({"x": 1}, mode=m))
        print(f"      {mode:<7} key agreement {a:6.3f} ms | "
              f"whole message {t:7.3f} ms | agreement = {a/t*100:4.1f}% of it")
        check(f"{mode}: per-message agreement stays under 1 ms", a < 1.0,
              f"{a:.3f} ms")
        check(f"{mode}: agreement is a subset of the message (ratio < 100%)",
              a < t, f"agreement {a:.3f} ms vs message {t:.3f} ms")

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
