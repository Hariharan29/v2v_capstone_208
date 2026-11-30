#!/usr/bin/env python3
"""
test_phase14_concurrency_rotation.py — BUILD_PLAN H.11
=======================================================
Covers the executor + lock change and identity rotation. Real crypto only.

The concurrency checks deliberately hammer the module from many threads at
once: the bug this guards against (two threads both arming an epoch) is a
race, so a single-threaded test would pass whether or not the lock exists.

Run: python3 tests/test_phase14_concurrency_rotation.py
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import importlib
import sys
import threading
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
    from common.constants import (IDENTITY_ROTATION_MIN_BEACONS,
                                  IDENTITY_ROTATION_MAX_BEACONS)

    print("=" * 70)
    print("Phase 14 — executor concurrency + identity rotation (H.11)")
    print("=" * 70)

    print("\n[1] Lock exists and guards the shared caches")
    check("_state_lock present", hasattr(cs, "_state_lock"))
    check("is an RLock (helpers re-enter it)",
          isinstance(cs._state_lock, type(threading.RLock())))

    print("\n[2] Concurrent epoch arming produces exactly ONE epoch")
    # RETARGETED for H.12. This check used to drive the race through
    # sign_and_encrypt(), but the message path no longer touches epoch
    # material at all — every message now does its own key agreement. Driving
    # the lock through signing would test nothing.
    #
    # _get_epoch_material() is still shared state, reached concurrently by the
    # beacon timer (event loop) and anything else that arms an epoch, so the
    # race is real — it just lives on the beacon path now. Exercise it there.
    cs.force_new_epoch(MODE_NORMAL)
    cs._epoch_counter[MODE_NORMAL] = 0
    start = threading.Barrier(16)

    def arm_once(_):
        start.wait()                       # maximise the race window
        return cs._get_epoch_material(MODE_NORMAL)["kem_ct"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        cts = list(ex.map(arm_once, range(16)))
    check("all 16 concurrent arming calls succeeded", len(cts) == 16)
    check("all shared ONE epoch (no duplicate arming)", len(set(cts)) == 1,
          f"saw {len(set(cts))} distinct epochs")
    check("epoch counter incremented exactly once",
          cs._epoch_counter[MODE_NORMAL] == 1,
          f"counter={cs._epoch_counter[MODE_NORMAL]}")

    print("\n[2b] Concurrent SIGNING gets fresh material per message (H.12)")
    start2 = threading.Barrier(16)

    def sign_once(i):
        start2.wait()
        return cs.sign_and_encrypt({"i": i}, mode=MODE_NORMAL)

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        payloads = list(ex.map(sign_once, range(16)))
    check("all 16 concurrent signs succeeded", len(payloads) == 16)
    check("each concurrent message got its OWN key material",
          len({p["kem_ct"] for p in payloads}) == 16,
          f"only {len({p['kem_ct'] for p in payloads})}/16 unique")
    check("concurrent signing armed NO epochs",
          cs._epoch_counter[MODE_NORMAL] == 1,
          f"counter={cs._epoch_counter[MODE_NORMAL]}")

    print("\n[3] Every concurrently-signed message still verifies")
    ok = all(cs.verify_and_decrypt(p, mode=MODE_NORMAL) is not None
             for p in payloads)
    check("all 16 verify+decrypt correctly", ok)

    print("\n[4] Rotation refuses to touch the FALCON-512 root")
    raised = False
    try:
        cs.rotate_identity_keys(("falcon512",))
    except ValueError:
        raised = True
    check("rotating falcon512 raises ValueError", raised)
    root_before, _ = cs._get_identity_keypair("falcon512")
    cs.rotate_identity_keys()
    root_after, _ = cs._get_identity_keypair("falcon512")
    check("falcon512 root unchanged by a normal rotation",
          root_before == root_after)

    print("\n[5] Rotation actually changes the per-message keys")
    ecdsa_before, _ = cs._get_identity_keypair("ecdsa")
    f1024_before, _ = cs._get_identity_keypair("falcon1024")
    new_pubs = cs.rotate_identity_keys()
    ecdsa_after, _ = cs._get_identity_keypair("ecdsa")
    f1024_after, _ = cs._get_identity_keypair("falcon1024")
    check("ecdsa key rotated", ecdsa_before != ecdsa_after)
    check("falcon1024 key rotated", f1024_before != f1024_after)
    check("returned pubs match the installed ones",
          new_pubs["ecdsa"] == ecdsa_after
          and new_pubs["falcon1024"] == f1024_after)

    print("\n[6] Beacon endorses the keys AFTER rotation")
    beacon = cs.make_epoch_beacon("vehicle_01")
    b = cs.beacon_identity_binding(beacon)
    check("beacon verifies post-rotation", b is not None)
    check("beacon endorses the CURRENT ecdsa key", b["ecdsa"] == ecdsa_after)
    check("beacon endorses the CURRENT falcon1024 key",
          b["falcon1024"] == f1024_after)
    check("beacon root is still the unrotated falcon512", b["root"] == root_after)

    print("\n[7] Signing during rotation never yields a torn (pub, priv) pair")
    # A torn pair would produce a signature that does not verify against the
    # sig_pub shipped alongside it — exactly what the tuple-return guarantees
    # against. Sign continuously while rotating underneath.
    stop = threading.Event()
    bad = []

    def signer():
        while not stop.is_set():
            p = cs.sign_and_encrypt({"x": 1}, mode=MODE_SECURE)
            if cs.verify_and_decrypt(p, mode=MODE_SECURE) is None:
                bad.append(p)

    threads = [threading.Thread(target=signer) for _ in range(4)]
    for t in threads:
        t.start()
    for _ in range(3):
        cs.rotate_identity_keys()
        time.sleep(0.05)
    stop.set()
    for t in threads:
        t.join(timeout=10)
    check("no message failed verification across 3 live rotations",
          not bad, f"{len(bad)} torn signatures")

    print("\n[8] run_in_executor path signs correctly")

    async def via_executor():
        return await asyncio.get_running_loop().run_in_executor(
            None, cs.sign_and_encrypt, {"hello": "world"}, MODE_SECURE)

    p = asyncio.run(via_executor())
    msg = cs.verify_and_decrypt(p, mode=MODE_SECURE)
    check("executor-signed message round-trips", msg == {"hello": "world"},
          f"got {msg}")

    print("\n[9] Rotation cadence constants")
    # H.14 retuned this from 3-4 beacons to EVERY beacon, so a compromised
    # per-message key is useful for at most one beacon interval (10-15 s)
    # rather than 30-60 s.
    check("rotation happens on EVERY beacon",
          IDENTITY_ROTATION_MIN_BEACONS == 1
          and IDENTITY_ROTATION_MAX_BEACONS == 1,
          f"{IDENTITY_ROTATION_MIN_BEACONS}-{IDENTITY_ROTATION_MAX_BEACONS}")

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
