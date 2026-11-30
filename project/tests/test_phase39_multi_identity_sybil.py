#!/usr/bin/env python3
"""
test_phase39_multi_identity_sybil.py — BUILD_PLAN H.79
=======================================================
`trafficCongestionSybil` is defined by its identity COUNT, not by a trajectory.
The dataset has ~44,000 phantoms sending ~1 message each; the harness replayed
ONE phantom's two messages in a loop under ONE sender_id, so the receiver's
window filled and Stage 2 named it — 97.5% of Sybil verdicts named, 79% of
those into the wrong family (H.46). The runtime attack was not a Sybil attack.

`SYBIL_MULTI_IDENTITY` emits under many phantom ids instead. This tests the
mechanism; the honest-reporting condition is a caveat, and [6] asserts the
caveat is printed rather than left in a document.

  [1] OFF by default, and the off path is byte-for-byte the old behaviour
  [2] only trafficCongestionSybil takes the multi-identity path — every other
      class is one attacker driving one trajectory, where one identity is
      faithful
  [3] emitted sender_ids are namespaced per container. THE HAZARD: two
      attackers drawing overlapping phantom windows would otherwise emit the
      SAME sender_id and a receiver would splice two unrelated trajectories
      into one sender's history — manufacturing the position-falsification
      signature H.55 removed
  [4] each phantom numbers its own messages from 0, and a lap reset clears
      every phantom's counter (H.55 applies per identity)
  [5] the loader deduplicates on (sender_id, messageID), NOT messageID alone —
      phantoms number independently, so a single-column dedup would silently
      discard most of the identity fleet
  [6] no window threshold is applied, and the caveat is printed at the point
      of use

Runs WITHOUT the dataset: the loader is exercised through a stub, because what
is being tested is the emission contract, not Arrow. [5] and [6] read the
source, which is the only way to assert a negative like "no threshold here".

Run: python3 tests/test_phase39_multi_identity_sybil.py
"""
from __future__ import annotations

import importlib.util
import logging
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


# Both generators are module `generator`; load the attacker's by path so it
# cannot collide with the vehicle's in sys.modules (the phase37 lesson).
_spec = importlib.util.spec_from_file_location(
    "attacker_generator_p39", ROOT / "attacker" / "generator.py")
AG = importlib.util.module_from_spec(_spec)
sys.modules["attacker_generator_p39"] = AG


def load_attacker_generator(env: dict):
    """(Re)load the attacker generator under a given environment."""
    import os
    old = {k: os.environ.get(k) for k in env}
    os.environ.update({k: str(v) for k, v in env.items()})
    try:
        _spec.loader.exec_module(AG)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return AG


_ROW_KEYS = None


def _fake_row(i: int, sender: str) -> dict:
    """One SENDER_COLS row, plus the multi-identity tag."""
    global _ROW_KEYS
    if _ROW_KEYS is None:
        from common.replay_source import SENDER_COLS
        _ROW_KEYS = list(SENDER_COLS)
    r = {k: 0.0 for k in _ROW_KEYS}
    r["sender_drivers_profile"] = "normal"
    r["rcvTime_ns"] = float(i) * 1e9
    r["sendTime_ns"] = float(i) * 1e9
    r["_sybil_sender_id"] = sender
    return r


def build(vehicle_id: str, n_identities: int, rows_per: int, multi=True):
    """An AttackerReplayGenerator with both loaders stubbed."""
    mod = load_attacker_generator({
        "SYBIL_MULTI_IDENTITY": "1" if multi else "0",
        "SYBIL_N_IDENTITIES": str(n_identities),
    })
    ids = [f"veh_{1000 + i}" for i in range(n_identities)]
    rows = [_fake_row(i, ids[i % n_identities])
            for i in range(n_identities * rows_per)]

    mod.load_multi_sender_sequence = lambda **kw: (rows, ids)
    mod.load_sender_sequence = lambda **kw: (rows, "veh_single")
    mod.resolve_scenario = lambda requested, split, vehicle_id: "highway_7"

    g = mod.AttackerReplayGenerator(
        vehicle_id=vehicle_id, attack_mode="trafficCongestionSybil")
    return mod, g


# ─────────────────────────────────────────────────────────────────────────────
def test_off_by_default():
    print("\n[1] OFF by default")
    import os
    os.environ.pop("SYBIL_MULTI_IDENTITY", None)
    mod = load_attacker_generator({})
    check("SYBIL_MULTI_IDENTITY defaults to off", mod.SYBIL_MULTI_IDENTITY is False)
    check("SYBIL_N_IDENTITIES defaults to 300", mod.SYBIL_N_IDENTITIES == 300)

    mod, g = build("attacker_01", 4, 3, multi=False)
    check("the off path keeps one identity", g._sybil_identities is None)
    m = g.generate()
    check("the off path emits the container id", m.sender_id == "attacker_01",
          m.sender_id)


def test_only_sybil_takes_the_path():
    print("\n[2] only trafficCongestionSybil takes the multi-identity path")
    mod = load_attacker_generator({"SYBIL_MULTI_IDENTITY": "1"})
    check("the carve-out names exactly one class",
          mod.SYBIL_CLASS_NAME == "trafficCongestionSybil")
    src = (ROOT / "attacker" / "generator.py").read_text(encoding="utf-8")
    check("the guard requires BOTH the flag and the class",
          "if SYBIL_MULTI_IDENTITY and attack_mode == SYBIL_CLASS_NAME:" in src)

    ids = ["veh_1", "veh_2"]
    rows = [_fake_row(i, ids[i % 2]) for i in range(6)]
    mod.load_multi_sender_sequence = lambda **kw: (rows, ids)
    mod.load_sender_sequence = lambda **kw: (rows, "veh_single")
    mod.resolve_scenario = lambda requested, split, vehicle_id: "highway_7"
    g = mod.AttackerReplayGenerator(vehicle_id="attacker_01",
                                    attack_mode="dosAttack")
    check("dosAttack stays single-identity", g._sybil_identities is None)
    check("dosAttack emits the container id",
          g.generate().sender_id == "attacker_01")


def test_namespacing():
    print("\n[3] emitted ids are namespaced per container")
    _, g1 = build("attacker_01", 4, 2)
    _, g2 = build("attacker_02", 4, 2)
    s1 = {g1.generate().sender_id for _ in range(8)}
    s2 = {g2.generate().sender_id for _ in range(8)}
    check("one container emits many distinct ids", len(s1) == 4, str(s1))
    check("two containers never collide", not (s1 & s2), str(s1 & s2))
    check("the container is recoverable from the id",
          all(x.startswith("attacker_01~") for x in s1), str(s1))


def test_per_phantom_counters():
    print("\n[4] each phantom numbers its own messages, and laps reset all")
    _, g = build("attacker_01", 3, 2)          # 3 identities x 2 messages
    seen: dict = {}
    for _ in range(6):
        m = g.generate()
        seen.setdefault(m.sender_id, []).append(m.messageID)
    check("every phantom starts at 0",
          all(v[0] == 0 for v in seen.values()), str(seen))
    check("each phantom numbers independently",
          all(v == list(range(len(v))) for v in seen.values()), str(seen))

    # The 6th generate() wraps the cursor. H.55 applies PER IDENTITY: without
    # the reset a phantom's lap-2 position joins its lap-1 history and the
    # receiver reads the trajectory teleport as position falsification.
    check("the lap reset cleared every phantom counter",
          all(v == 0 for v in g._sybil_counters.values()),
          str(g._sybil_counters))
    m = g.generate()
    check("the first message after a lap restarts at 0", m.messageID == 0,
          str(m.messageID))


def test_loader_dedup_and_threshold():
    print("\n[5]/[6] loader: dedup key, no threshold, caveat printed")
    src = (ROOT / "common" / "replay_source.py").read_text(encoding="utf-8")
    body = src[src.index("def load_multi_sender_sequence"):]

    check("dedup is on (sender_id, messageID), not messageID alone",
          'drop_duplicates(subset=["sender_id", "messageID"])' in body,
          "a single-column dedup discards most phantoms")

    check("no PREFERRED_MIN_MESSAGES filter is applied to the draw",
          "n >= PREFERRED_MIN_MESSAGES" not in body,
          "filtering for long traces selects the least Sybil-like senders")

    check("the loader reports the per-identity message count",
          "messages per identity" in body)

    gsrc = (ROOT / "attacker" / "generator.py").read_text(encoding="utf-8")
    check("the honest-reporting caveat is printed at the point of use",
          "QUOTE WITH THIS CAVEAT" in gsrc)
    check("the caveat states the provisioning limit",
          "one network keypair" in gsrc and "provisioning" in gsrc)
    check("the caveat forbids aggregating across the two modes",
          "Never aggregate Sybil across the two modes" in gsrc)

    # Registered, so the three-copy drift test covers it.
    from common.runtime_config import SETTINGS
    names = {s.name for s in SETTINGS}
    check("both settings are in the registry",
          {"SYBIL_MULTI_IDENTITY", "SYBIL_N_IDENTITIES"} <= names)


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    print("=" * 74)
    print("  test_phase39_multi_identity_sybil.py — H.79")
    print("=" * 74)
    test_off_by_default()
    test_only_sybil_takes_the_path()
    test_namespacing()
    test_per_phantom_counters()
    test_loader_dedup_and_threshold()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
