#!/usr/bin/env python3
"""
test_phase17_hardening.py — BUILD_PLAN H.15
============================================
Four hardening changes, all with real crypto:

  1. DOWNGRADE gate  — an escalated receiver refuses MODE_NORMAL traffic,
                       asymmetrically, so escalate/revert cannot split the fleet
  2. REPLAY gate     — signed timestamp bounds replay to REPLAY_MAX_AGE_S
  3. WIRE VERSION    — version skew fails loudly instead of silently
  4. FORWARD GAP     — the beacon endorses staged keys BEFORE they sign anything

Run: python3 tests/test_phase17_hardening.py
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


def main():
    import crypto_switch as cs
    importlib.reload(cs)
    from common.message_schema import (MODE_NORMAL, MODE_SECURE,
                                       WIRE_FORMAT_VERSION, REPLAY_MAX_AGE_S)

    M = {"sender_id": "vehicle_01", "spd": 12.0}

    print("=" * 70)
    print("Phase 17 — downgrade / replay / version / forward-gap (H.15)")
    print("=" * 70)

    # ── 1. Downgrade ────────────────────────────────────────────────────────
    print("\n[1] Downgrade detection — MARKED, not discarded (H.16)")
    p_norm = cs.sign_and_encrypt(M, mode=MODE_NORMAL)
    p_sec = cs.sign_and_encrypt(M, mode=MODE_SECURE)

    # H.15 DISCARDED downgraded traffic. A real run showed that starved the
    # IDS: windows never filled, Stage 2 ran 8 times instead of 2,154. The
    # downgrade now gates TRUST, not OBSERVATION.
    full = cs.verify_and_decrypt_full(p_norm, mode=MODE_SECURE)
    check("escalated receiver ACCEPTS normal-mode traffic (IDS must see it)",
          full is not None and full[0] == M)
    check("...and FLAGS it as downgraded", full is not None and full[2] is True)

    for label, payload, rx_mode in (
        ("normal->normal", p_norm, MODE_NORMAL),
        ("secure->normal", p_sec, MODE_NORMAL),
        ("secure->secure", p_sec, MODE_SECURE),
    ):
        r = cs.verify_and_decrypt_full(payload, mode=rx_mode)
        check(f"{label}: accepted", r is not None and r[0] == M)
        check(f"{label}: NOT flagged downgraded", r is not None and r[2] is False)

    check("legacy verify_and_decrypt() still returns just the message",
          cs.verify_and_decrypt(p_norm, mode=MODE_SECURE) == M)
    wi = cs.verify_and_decrypt_with_identity(p_norm, mode=MODE_SECURE)
    check("legacy with_identity() still returns a 2-tuple (contract frozen)",
          wi is not None and len(wi) == 2 and wi[0] == M)

    stats = cs.downgrade_stats()
    check("downgrades are counted for observability",
          stats["downgraded_accepted"] > 0, f"{stats}")
    print("      ^ detection is deliberately NOT gated on this flag: gating it")
    print("        would let an attacker evade simply by sending MODE_NORMAL.")

    # ── 2. Replay ───────────────────────────────────────────────────────────
    print("\n[2] Replay gate")
    fresh = cs.sign_and_encrypt(M, mode=MODE_NORMAL)
    check("a fresh message verifies", cs.verify_and_decrypt(fresh, mode=MODE_NORMAL) == M)
    check("timestamp is present and integral", isinstance(fresh.get("ts"), int))

    stale = dict(fresh)
    stale["ts"] = int((time.time() - REPLAY_MAX_AGE_S - 5) * 1000)
    check(f"a message older than {REPLAY_MAX_AGE_S}s is REJECTED",
          cs.verify_and_decrypt(stale, mode=MODE_NORMAL) is None)

    future = dict(fresh)
    future["ts"] = int((time.time() + REPLAY_MAX_AGE_S + 5) * 1000)
    check("a far-future timestamp is REJECTED (clock skew both ways)",
          cs.verify_and_decrypt(future, mode=MODE_NORMAL) is None)

    # The timestamp must be INSIDE the signed blob, or an attacker just
    # rewrites it and replays forever. Rewinding a captured message to "now"
    # must therefore fail the signature.
    forged = dict(fresh)
    forged["ts"] = int(time.time() * 1000) + 1
    check("rewriting ts to 'now' FAILS the signature (ts is authenticated)",
          cs.verify_and_decrypt(forged, mode=MODE_NORMAL) is None)

    check("replay INSIDE the window still verifies (bounded, not eliminated)",
          cs.verify_and_decrypt(fresh, mode=MODE_NORMAL) == M)
    print("      ^ honest scope: this bounds replay to the window, it does not")
    print("        eliminate it. A seen-nonce cache would; see H.15 notes.")

    # ── 3. Wire version ─────────────────────────────────────────────────────
    print("\n[3] Wire-version gate")
    check("payload carries a version", fresh.get("v") == WIRE_FORMAT_VERSION)
    old = dict(fresh)
    old["v"] = WIRE_FORMAT_VERSION - 1
    check("older version REJECTED", cs.verify_and_decrypt(old, mode=MODE_NORMAL) is None)
    missing = {k: v for k, v in fresh.items() if k != "v"}
    check("missing version REJECTED (pre-H.15 peer)",
          cs.verify_and_decrypt(missing, mode=MODE_NORMAL) is None)

    beacon = cs.make_epoch_beacon("vehicle_01")
    check("beacon carries a version", beacon.get("v") == WIRE_FORMAT_VERSION)
    bad_beacon = dict(beacon)
    bad_beacon["v"] = 1
    check("version-skewed beacon REJECTED", not cs.verify_epoch_beacon(bad_beacon))

    # ── 4. Forward gap ──────────────────────────────────────────────────────
    print("\n[4] Forward gap — beacon endorses keys BEFORE they sign")
    active_before, _ = cs._get_identity_keypair("falcon1024")

    staged = cs.prepare_identity_rotation()
    check("staging returns new public keys",
          staged["falcon1024"] != active_before)
    still_active, _ = cs._get_identity_keypair("falcon1024")
    check("staging does NOT activate the new key yet",
          still_active == active_before)

    b = cs.make_epoch_beacon("vehicle_01")
    binding = cs.beacon_identity_binding(b)
    check("beacon verifies while a rotation is staged", binding is not None)
    check("beacon endorses the STAGED key, not the active one",
          binding["falcon1024"] == staged["falcon1024"],
          "peers would have no binding for the key about to be used")

    # A message signed right now must still use the OLD key, which peers
    # already have a binding for from the previous beacon.
    p_mid = cs.sign_and_encrypt(M, mode=MODE_SECURE)
    check("messages during staging still use the OLD (already-bound) key",
          base64.b64decode(p_mid["sig_pub"]) == active_before)

    activated = cs.commit_identity_rotation()
    now_active, _ = cs._get_identity_keypair("falcon1024")
    check("commit activates the staged key", now_active == staged["falcon1024"])
    check("commit reports what it activated",
          activated["falcon1024"] == staged["falcon1024"])
    p_after = cs.sign_and_encrypt(M, mode=MODE_SECURE)
    check("messages after commit use the NEW key (already endorsed)",
          base64.b64decode(p_after["sig_pub"]) == staged["falcon1024"])
    check("that message still round-trips",
          cs.verify_and_decrypt(p_after, mode=MODE_SECURE) == M)

    check("commit with nothing staged is a no-op",
          cs.commit_identity_rotation() == {})

    print("\n[5] The FALCON-512 root is still never rotatable")
    raised = False
    try:
        cs.prepare_identity_rotation(("falcon512",))
    except ValueError:
        raised = True
    check("staging the root raises ValueError", raised)

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
