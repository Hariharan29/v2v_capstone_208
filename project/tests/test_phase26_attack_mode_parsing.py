#!/usr/bin/env python3
"""
test_phase26_attack_mode_parsing.py — BUILD_PLAN H.45
======================================================
`ATTACK_MODE="trafficCongestionSybil, dosAttack"` killed the attacker container
at startup, before a single campaign ran:

    ValueError: ATTACK_MODE 'trafficCongestionSybil, dosAttack' is not a real
    VeReMi NextGen attack class

TWO PARSERS FOR ONE ENV VAR. H.34 added the comma-separated list form and
taught attacker.py to read it — split on commas, strip whitespace, validate
each entry. generator.py was never told, and compared the WHOLE RAW STRING
against the class list. attacker.py then constructs the generator with
`attack_mode=None`, and `None or os.environ.get("ATTACK_MODE")` falls straight
back to the raw string — so the value passed one validator and was rejected by
the other, in the same process, at import time.

The list form had therefore NEVER worked end to end. Not a whitespace problem:
`"a,b"` with no space fails identically, because only attacker.py stripped.

Fixed by making `generator.parse_attack_modes` THE definition and importing it
into attacker.py. One string, one parser.

This file pins:
  [1] the exact string from the failed run parses
  [2] both consumers agree, always — the property that was violated
  [3] invalid values still fail loudly, at import, with the valid list
  [4] 'random' still works and is NOT resolved by the shared parser

Run: python3 tests/test_phase26_attack_mode_parsing.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "attacker"))
sys.path.insert(0, str(ROOT / "common"))
# APPEND, never insert(0): vehicle/ also contains a generator.py and it is a
# DIFFERENT module. Putting it first makes `from generator import ...` resolve
# against the vehicle's generator and fail. Same trap as test_phase21.
sys.path.append(str(ROOT / "vehicle"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def main():
    from generator import (parse_attack_modes, AttackerGenerator,
                           ATTACK_CLASS_NAMES)

    print("=" * 70)
    print("Phase 26 — ATTACK_MODE list parsing (H.45)")
    print("=" * 70)

    gen = AttackerGenerator.__new__(AttackerGenerator)
    gen._rng = np.random.default_rng(0)

    # ── [1] The string that crashed the run ─────────────────────────────────
    print("\n[1] The exact value from the failed run")
    CRASHED = "trafficCongestionSybil, dosAttack"
    try:
        modes = parse_attack_modes(CRASHED)
        ok, err = True, ""
    except ValueError as e:                                   # noqa: BLE001
        ok, err, modes = False, str(e), []
    check("the list form parses instead of raising", ok, err)
    check("...into both classes, in the order given (round-robin order)",
          modes == ["trafficCongestionSybil", "dosAttack"], f"{modes}")
    check("the generator can SEED from it (this is where the container died)",
          gen._resolve_mode(CRASHED) == "trafficCongestionSybil",
          "generator._resolve_mode still rejects the list")

    print("\n[1b] Whitespace was never the real cause")
    check("the no-space spelling parses identically",
          parse_attack_modes("trafficCongestionSybil,dosAttack") == modes)
    check("extra whitespace anywhere is tolerated",
          parse_attack_modes("  dosAttack ,  suddenStop  ")
          == ["dosAttack", "suddenStop"])

    # ── [2] The property that was violated ──────────────────────────────────
    print("\n[2] Both consumers cannot disagree — one parser, imported twice")
    src_atk = (ROOT / "attacker" / "attacker.py").read_text(encoding="utf-8")
    check("attacker.py IMPORTS parse_attack_modes rather than re-implementing",
          "parse_attack_modes" in src_atk)
    check("attacker.py no longer splits ATTACK_MODE itself",
          'ATTACK_MODE.split(",")' not in src_atk,
          "(a second split is a second parser)")

    # The invariant, checked on values rather than on source: for every
    # accepted string, the generator's seed must be the FIRST element of the
    # list attacker.py will round-robin over.
    for raw in ("dosAttack",
                "trafficCongestionSybil,dosAttack",
                "suddenStop, feignedBraking, dataReplay",
                "  zeroSpeedReport  "):
        lst = parse_attack_modes(raw)
        seed = gen._resolve_mode(raw)
        check(f"seed == first campaign class for {raw!r}",
              seed == lst[0], f"seed={seed!r} list={lst}")

    # ── [3] Invalid values still fail ───────────────────────────────────────
    print("\n[3] Bad values still fail loudly, with the valid list")
    for bad, why in [("notAClass", "unknown single class"),
                     ("dosAttack,notAClass", "one bad entry in a good list"),
                     (",", "separators only"),
                     ("Benign", "Benign is not an ATTACK class")]:
        try:
            got = parse_attack_modes(bad)
            check(f"rejects {bad!r} ({why})", False, f"accepted -> {got}")
        except ValueError as e:
            check(f"rejects {bad!r} ({why})",
                  "Valid class names" in str(e),
                  "error does not list the valid classes")

    # ── [4] 'random' ────────────────────────────────────────────────────────
    print("\n[4] 'random' is handled by the CALLERS, not the shared parser")
    # Deliberate: 'random' means different things to the two callers — the
    # generator picks one class to seed a sequence, the attacker draws a fresh
    # class per campaign. Resolving it centrally would force one meaning.
    try:
        parse_attack_modes("random")
        check("parse_attack_modes does NOT silently accept 'random'", False,
              "it should raise; callers handle 'random' before calling")
    except ValueError:
        check("parse_attack_modes does NOT silently accept 'random' — callers "
              "handle it, because it means different things to each", True)
    check("the generator still resolves 'random' to a real class",
          gen._resolve_mode("random") in ATTACK_CLASS_NAMES)
    check("...and 'random' is case/whitespace tolerant",
          gen._resolve_mode("  RANDOM  ") in ATTACK_CLASS_NAMES)
    check("an unset/empty ATTACK_MODE falls back to random rather than "
          "crashing the container",
          gen._resolve_mode(None) in ATTACK_CLASS_NAMES
          and gen._resolve_mode("") in ATTACK_CLASS_NAMES)

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
