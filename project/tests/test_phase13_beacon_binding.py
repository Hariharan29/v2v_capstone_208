#!/usr/bin/env python3
"""
test_phase13_beacon_binding.py — BUILD_PLAN H.9.5
==================================================
Verifies that the FALCON-512 epoch beacon now endorses the FALCON-1024
per-message key, and that blacklisting keys on the stable root so an
attacker cannot escape by rotating its signing key.

Uses real crypto throughout (CLAUDE.md: never mock PQC).

Run: python3 tests/test_phase13_beacon_binding.py
"""
from __future__ import annotations

import base64
import importlib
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


def fresh_crypto():
    """A separate crypto_switch instance = a separate vehicle identity."""
    import crypto_switch
    m = importlib.reload(crypto_switch)
    return m


class FakeController:
    """Only the blacklist surface of LocalNetworkController, lifted verbatim
    in behaviour so this test does not need Redis."""

    def __init__(self, ttl=60.0):
        self._sig_pub_blacklist = {}
        self._identity_root = {}
        self._blacklist_ttl_s = ttl

    def note_beacon_binding(self, binding):
        root = binding["root"]
        for k in ("ecdsa", "falcon1024"):
            if binding.get(k):
                self._identity_root[binding[k]] = root

    def _blacklist_key(self, sig_pub):
        return self._identity_root.get(sig_pub, sig_pub)

    def blacklist_sig_pub(self, sig_pub):
        self._sig_pub_blacklist[self._blacklist_key(sig_pub)] = (
            time.time() + self._blacklist_ttl_s)

    def is_sig_pub_blacklisted(self, sig_pub):
        k = self._blacklist_key(sig_pub)
        e = self._sig_pub_blacklist.get(k)
        if e is None:
            return False
        if time.time() >= e:
            del self._sig_pub_blacklist[k]
            return False
        return True


def main():
    print("=" * 68)
    print("Phase 13 — beacon endorsement + rotation-proof blacklist (H.9.5)")
    print("=" * 68)

    cs = fresh_crypto()

    print("\n[1] Beacon endorses the FALCON-1024 key")
    beacon = cs.make_epoch_beacon("vehicle_01")
    check("beacon carries falcon1024_pub", "falcon1024_pub" in beacon)
    check("beacon still carries ecdsa_pub", "ecdsa_pub" in beacon)
    check("beacon verifies", cs.verify_epoch_beacon(beacon))

    f1024_pub, _ = cs._get_identity_keypair("falcon1024")
    check("endorsed falcon1024_pub is this vehicle's real key",
          base64.b64decode(beacon["falcon1024_pub"]) == f1024_pub)

    print("\n[2] Tampering with the endorsed FALCON-1024 key is detected")
    other = fresh_crypto()
    other_f1024, _ = other._get_identity_keypair("falcon1024")
    forged = dict(beacon)
    forged["falcon1024_pub"] = base64.b64encode(other_f1024).decode("ascii")
    check("swapped falcon1024_pub fails verification",
          not cs.verify_epoch_beacon(forged))

    print("\n[3] A pre-H.9.5 beacon (no falcon1024_pub) is rejected")
    legacy = {k: v for k, v in beacon.items() if k != "falcon1024_pub"}
    check("legacy beacon rejected", not cs.verify_epoch_beacon(legacy))

    print("\n[4] beacon_identity_binding gates on verification")
    b = cs.beacon_identity_binding(beacon)
    check("valid beacon yields a binding", b is not None)
    check("binding root is the FALCON-512 key",
          b["root"] == base64.b64decode(beacon["falcon_pub"]))
    check("binding carries both leaf keys",
          b["ecdsa"] == base64.b64decode(beacon["ecdsa_pub"])
          and b["falcon1024"] == f1024_pub)
    check("forged beacon yields NO binding",
          cs.beacon_identity_binding(forged) is None)

    print("\n[5] THE ACTUAL FIX — rotation no longer escapes a blacklist")
    ctrl = FakeController()
    ctrl.note_beacon_binding(b)

    ecdsa_pub = base64.b64decode(beacon["ecdsa_pub"])
    ctrl.blacklist_sig_pub(ecdsa_pub)
    check("blacklisted via its ECDSA key", ctrl.is_sig_pub_blacklisted(ecdsa_pub))
    check("SAME identity also blocked via its FALCON-1024 key",
          ctrl.is_sig_pub_blacklisted(f1024_pub))

    # Rotate: same root, new leaves — exactly what an evading attacker does.
    rotated_ecdsa = b"rotated-ecdsa-key-material-0001"
    ctrl.note_beacon_binding({"root": b["root"], "ecdsa": rotated_ecdsa,
                              "falcon1024": b"rotated-falcon1024-0001"})
    check("ROTATED key is still blacklisted (evasion blocked)",
          ctrl.is_sig_pub_blacklisted(rotated_ecdsa))

    print("\n[6] A different vehicle is NOT collaterally blacklisted")
    ob = other.make_epoch_beacon("vehicle_02")
    obind = other.beacon_identity_binding(ob)
    ctrl.note_beacon_binding(obind)
    check("unrelated identity stays clean",
          not ctrl.is_sig_pub_blacklisted(obind["ecdsa"]))
    check("...and so does its falcon1024 key",
          not ctrl.is_sig_pub_blacklisted(obind["falcon1024"]))

    print("\n[7] Fallback: unknown key with no beacon behaves as before")
    ctrl2 = FakeController()
    unknown = b"never-seen-a-beacon-for-this"
    check("unknown key not blacklisted by default",
          not ctrl2.is_sig_pub_blacklisted(unknown))
    ctrl2.blacklist_sig_pub(unknown)
    check("raw sig_pub blacklist still works without any beacon",
          ctrl2.is_sig_pub_blacklisted(unknown))

    print("\n" + "=" * 68)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
