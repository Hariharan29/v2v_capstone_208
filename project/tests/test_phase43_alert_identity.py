#!/usr/bin/env python3
"""
test_phase43_alert_identity.py — BUILD_PLAN H.84
=================================================
The BSM path binds identity: it extracts `sig_pub`, verifies with
`verify_and_decrypt_full`, and the sig_pub blacklist gates network actions.
The ALERT path did neither. It called `verify_and_decrypt`, which returns no
`sig_pub`, and then trusted `event.triggered_by` — a self-declared field inside
the message.

  1. The sig_pub BLACKLIST NEVER APPLIED to alerts. A sender this vehicle had
     already decided was malicious could still drive its crypto mode, which is
     the exact thing a blacklist exists to prevent.
  2. `triggered_by` is UNAUTHENTICATED. Every vehicle holds the same network
     keypair and the threat model is a legitimately provisioned but malicious
     member, so any fleet member can forge an alert attributed to anyone.

Severity is bounded and the test says so rather than over-claiming: alerts only
ESCALATE crypto mode, the fail-safe direction. The exposure is forced escalation
and false attribution, not a detection bypass.

  [1] the alert path uses the identity-aware variant, and the no-identity one
      is not imported at all — re-importing it invites the gap straight back
  [2] the sig_pub blacklist gates the alert path
  [3] the BSM path is unchanged (it was already correct)
  [4] the limitation is documented where a reader will meet it, not only in
      BUILD_PLAN: `triggered_by` is authenticated ONLY as far as the shared
      network key allows, and that is stated at the call site
  [5] crypto_switch still exposes all three verify variants — the frozen
      return contract of `verify_and_decrypt` is untouched (H.16)

Source-level, deliberately. Exercising the handler needs Redis, a controller
and a live crypto context; what is being asserted is which function is called
and which gate runs, and that is a property of the code.

Run: python3 tests/test_phase43_alert_identity.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


VEH = (ROOT / "vehicle" / "vehicle.py").read_text(encoding="utf-8")
CRY = (ROOT / "vehicle" / "crypto_switch.py").read_text(encoding="utf-8")


def _alert_handler() -> str:
    """The body of the alert handler, so assertions cannot match the BSM path."""
    i = VEH.index("async def _handle_alert")
    j = VEH.index("async def ", i + 10)
    return VEH[i:j]


def test_identity_aware_call():
    print("\n[1] the alert path is identity-aware")
    body = _alert_handler()
    check("uses verify_and_decrypt_with_identity",
          "verify_and_decrypt_with_identity(" in body)
    check("unpacks the sig_pub it returns",
          re.search(r"msg,\s*sig_pub\s*=\s*result", body) is not None)
    check("does NOT call the no-identity variant",
          not re.search(r"(?<![_\w])verify_and_decrypt\(", body),
          "the no-identity variant returns no sig_pub, which is the whole bug")

    # Strongest form: the name must not be importable in this module at all.
    imports = VEH[:VEH.index("logging.basicConfig")]
    check("the no-identity variant is not imported into vehicle.py",
          not re.search(r"^\s*verify_and_decrypt,\s*$", imports, re.M),
          "an unused import is how this gap survived the first time")


def test_blacklist_gates_alerts():
    print("\n[2] the sig_pub blacklist gates the alert path")
    body = _alert_handler()
    check("checks is_sig_pub_blacklisted", "is_sig_pub_blacklisted(sig_pub)" in body)
    check("returns without acting on a blacklisted alert",
          re.search(r"is_sig_pub_blacklisted\(sig_pub\):.*?return", body,
                    re.S) is not None)
    check("the rejection is logged, not silent",
          re.search(r"is_sig_pub_blacklisted\(sig_pub\):.*?logger\.", body,
                    re.S) is not None,
          "an attacker spamming alerts from a blacklisted identity is itself "
          "an observation worth having in the run log")
    # The gate must precede the action, or it gates nothing.
    b = body.index("is_sig_pub_blacklisted")
    check("the gate runs BEFORE on_peer_alert",
          "on_peer_alert" not in body[:b], "gate is after the action")


def test_bsm_path_unchanged():
    print("\n[3] the BSM path is unchanged (it was already correct)")
    check("still uses verify_and_decrypt_full",
          "verify_and_decrypt_full(" in VEH)
    check("still extracts sig_pub for the BSM path",
          "sig_pub = extract_sig_pub(payload)" in VEH)
    check("still unpacks the downgrade flag",
          "msg_dict, sig_pub, downgraded = result" in VEH)


def test_limitation_is_documented_at_the_call_site():
    print("\n[4] the residual limitation is stated where it is met")
    body = _alert_handler()
    check("says triggered_by is self-declared",
          "SELF-DECLARED" in body or "self-declared" in body)
    check("names the shared-keypair cause",
          "generate_network_keys" in body or "same network keypair" in body)
    check("states the bound rather than over-claiming",
          "fail-safe" in body and "not a detection bypass" in body,
          "alerts only escalate; say so")


def test_crypto_contract_intact():
    print("\n[5] crypto_switch's frozen contracts are untouched")
    for fn in ("def verify_and_decrypt(", "def verify_and_decrypt_with_identity(",
               "def verify_and_decrypt_full("):
        check(f"{fn.split('(')[0][4:]} still exported", fn in CRY)
    check("the no-identity variant still returns a bare dict|None",
          "def verify_and_decrypt(payload: dict, mode: str = MODE_NORMAL) -> dict | None:"
          in CRY,
          "H.16 froze this return contract; other callers and tests rely on it")


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase43_alert_identity.py — H.84")
    print("=" * 74)
    test_identity_aware_call()
    test_blacklist_gates_alerts()
    test_bsm_path_unchanged()
    test_limitation_is_documented_at_the_call_site()
    test_crypto_contract_intact()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
