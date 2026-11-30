#!/usr/bin/env python3
"""
test_phase29_trajectory_session.py — BUILD_PLAN H.55
=====================================================
A replayed sender that reaches the end of its recorded trace WRAPS to the
start (vehicle/generator.py), teleporting its position:

    veh_23053    71 msgs   70 s     313.9 m jump   168x its median step
    veh_23585   307 msgs  306 s     144.3 m        470x
    veh_2445    111 msgs  110 s   1,411.6 m        110x
    veh_2454     76 msgs   94 s   1,184.3 m         85x
    veh_2433     72 msgs   74 s   1,217.9 m         62x
    veh_25640   233 msgs  232 s   1,697.7 m        144x

Four of the 25 V1 features are per-sender POSITION DELTAS — `pos_delta_mag`,
`pos_consistency_error`, `pos_delta_mag_roll_mean`, `pos_delta_mag_roll_std` —
and ROLLING_WINDOW=5 spreads each jump over five more messages. The messages
are labelled BENIGN. So without a signal, every benign vehicle presents a
textbook position-falsification signature 4-17 times per 20-minute run.

THE FIX (H.55 option 2): the generators reset `messageID` to 0 at every cursor
rewind; the receiver treats a messageID DECREASE as a trajectory-session
boundary and clears that sender's streaming history, making the first
post-wrap message a cold start with NaN deltas — identical to a genuinely
first-seen sender, which is in-distribution because training has exactly that
at every sender's first row.

Chosen over "chain to a continuing sender" (option 6), which was measured
infeasible: the continuation graph has NO cycle at all in urban_2 or
highway_2, and only urban_7 clears a defensible 25 m join tolerance.

  [1] every cursor rewind resets the counter — all four sites
  [2] a messageID decrease clears per-sender history; the cold start is real
  [3] normal monotonic traffic is NEVER reset (no detection is suppressed)
  [4] the wrap is logged at INFO — it was invisible at DEBUG in every run log
      we reviewed, which is why this went unnoticed for the whole project
  [5] messageID is not load-bearing elsewhere, so resetting it is safe

Run: python3 tests/test_phase29_trajectory_session.py
"""
from __future__ import annotations

import ast
import logging
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


# ── [1] every cursor rewind resets the message counter ────────────────────────
def _assigns_zero(node, attr):
    return (isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Attribute) and t.attr == attr
                    for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and node.value.value == 0)


def _rewind_sites(path: Path):
    """Every statement that REWINDS `self._cursor` to 0, with the sibling
    statements in its block — read from the AST rather than by regex, so a
    site added later cannot slip past by being formatted differently.

    `__init__` is excluded: setting the cursor to 0 at construction is
    initialisation, not a rewind, and there is no prior trajectory to leave."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if fn.name == "__init__":
            continue
        for node in ast.walk(fn):
            for block in (getattr(node, "body", None),
                          getattr(node, "orelse", None)):
                if not isinstance(block, list):
                    continue
                if any(_assigns_zero(st, "_cursor") for st in block):
                    out.append((getattr(node, "lineno", -1), block))
    return out


def test_counter_reset_sites():
    for label, rel, expect in (("vehicle", "vehicle/generator.py", 1),
                               ("attacker", "attacker/generator.py", 3)):
        path = ROOT / rel
        sites = _rewind_sites(path)
        check(f"[1] {label}: found the expected {expect} cursor-rewind site(s)",
              len(sites) == expect, f"found {len(sites)}")
        bad = [ln for ln, block in sites
               if not any(isinstance(st, ast.Assign)
                          and any(isinstance(t, ast.Attribute)
                                  and t.attr == "_message_counter"
                                  for t in st.targets)
                          and isinstance(st.value, ast.Constant)
                          and st.value.value == 0
                          for st in block)]
        check(f"[1] {label}: EVERY cursor rewind also resets _message_counter",
              not bad, f"sites missing the reset at lines {bad}")


# ── [4] the wrap must be logged at INFO, not DEBUG ────────────────────────────
def test_wrap_logged_at_info():
    """The whole defect hid behind `logger.debug`. Pin the level: `replay
    looped` appeared 0 times in run1_v13/run1_v14/run2_v14 because of it."""
    for label, rel in (("vehicle", "vehicle/generator.py"),
                       ("attacker", "attacker/generator.py")):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        levels = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "logger"):
                txt = ast.dump(node)
                if "replay looped" in txt:
                    levels.add(node.func.attr)
        check(f"[4] {label}: the wrap is logged, and at info (not debug)",
              levels == {"info"}, f"levels={levels or 'NONE FOUND'}")


# ── [5] messageID is not load-bearing anywhere else at runtime ────────────────
def test_message_id_not_load_bearing():
    """Resetting messageID is only safe because nothing keys on it being
    monotonic. This is a DRIFT test: it pins the exact set of runtime files
    that reference messageID at all, so if a future change adds replay
    protection, dedup or an ordering assumption in a new place, it fails and a
    human decides whether the reset is still safe.

    Matching is done on the AST, so docstrings, comments and f-string log
    messages that merely mention the word do not count — only real references.
    """
    allowed = {
        Path("vehicle/generator.py"),        # emits it
        Path("attacker/generator.py"),       # emits it
        Path("common/message_schema.py"),    # declares it
        Path("common/replay_source.py"),     # selects the column + offline dedup
        Path("vehicle/ids_inference.py"),    # H.55 session-boundary check
    }
    found = set()
    for sub in ("vehicle", "attacker", "common", "fl_server"):
        d = ROOT / sub
        if not d.exists():
            continue
        for p in d.rglob("*.py"):
            try:
                tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                hit = (
                    (isinstance(node, ast.Attribute) and node.attr == "messageID")
                    or (isinstance(node, ast.keyword) and node.arg == "messageID")
                    or (isinstance(node, ast.Constant) and node.value == "messageID")
                    or (isinstance(node, ast.Name) and node.id == "messageID")
                    or (isinstance(node, ast.arg) and node.arg == "messageID")
                )
                if hit:
                    found.add(Path(p.relative_to(ROOT).as_posix()))
                    break
    unexpected = sorted(str(p) for p in found - allowed)
    check("[5] no NEW runtime file has taken a dependency on messageID",
          not unexpected, f"unexpected: {unexpected}")
    check("[5] the H.55 session check is the only ordering use of messageID",
          Path("vehicle/ids_inference.py") in found)


# ── [2][3] the receiver behaviour ─────────────────────────────────────────────
class _Msg:
    """Minimal stand-in for BSMMessage carrying only what ingest() reads."""

    def __init__(self, sender, msg_id, x, y, t):
        self.sender_id = sender
        self.messageID = msg_id
        self.rcvTime_ns = float(t * 1e9)
        self.sender_pos_x, self.sender_pos_y, self.sender_pos_z = x, y, 0.0
        self.sender_spd, self.sender_acl, self.sender_hed = 20.0, 0.0, 90.0
        self.sender_distance_to_road_edge = 2.0
        self.sender_drivers_profile = 0
        self.receiver_pos_x = self.receiver_pos_y = self.receiver_pos_z = 0.0
        self.receiver_spd, self.receiver_acl, self.receiver_hed = 20.0, 0.0, 90.0
        self.receiver_drivers_profile = 0


def _bare_engine_full():
    """A second bare engine, for the window-retention checks."""
    return _bare_engine()


def _bare_engine():
    """Build the IDS shell WITHOUT loading model artefacts — this test is about
    feature-state bookkeeping, not inference (and mirrors how the codebase's
    own tests construct it via __new__)."""
    import ids_inference as ii
    from collections import deque  # noqa: F401  (used via the real class)
    eng = ii.IDSInferenceEngine.__new__(ii.IDSInferenceEngine)
    from common.feature_engineering_online import OnlineFeatureEngine
    eng._feature_engine = OnlineFeatureEngine()
    eng._windows = {}
    eng.window_size = 5
    eng.confidence_threshold = 0.5
    # deliberately DO NOT set _last_msg_id / _session_resets: ingest() must
    # tolerate their absence, per the H.38/H.47 lesson that new required state
    # breaks every existing construction site.
    eng._run_inference = lambda sender: None
    return eng


def test_receiver_session_boundary():
    import ids_inference as ii
    eng = _bare_engine()
    cap = Capture()
    ii.logger.addHandler(cap)
    ii.logger.setLevel(logging.INFO)
    try:
        # A normal run of monotonic messages along a straight road.
        for i in range(6):
            eng.ingest(_Msg("veh_a", i, 100.0 + 20.0 * i, 50.0, 1000 + i))
        f_before = eng._windows["veh_a"][-1]
        check("[3] monotonic traffic produces finite position deltas",
              f_before["pos_delta_mag"] == f_before["pos_delta_mag"]
              and f_before["pos_delta_mag"] > 0,
              f"pos_delta_mag={f_before['pos_delta_mag']}")
        check("[3] monotonic traffic triggers NO session reset",
              getattr(eng, "_session_resets", 0) == 0,
              f"resets={getattr(eng, '_session_resets', 0)}")
        check("[3] ingest() tolerates missing _last_msg_id (built via __new__)",
              isinstance(getattr(eng, "_last_msg_id", None), dict))

        # THE WRAP: messageID goes backwards and the position teleports ~1.4 km,
        # the measured veh_2445 jump.
        n_before = len(eng._windows["veh_a"])
        eng.ingest(_Msg("veh_a", 0, 100.0 + 1411.6, 50.0, 1006))
        f_after = eng._windows["veh_a"][-1]

        check("[2] a messageID DECREASE is detected as a session boundary",
              getattr(eng, "_session_resets", 0) == 1,
              f"resets={getattr(eng, '_session_resets', 0)}")
        # H.60 — THE WINDOW MUST BE RETAINED. H.55 cleared it here, and since
        # Stage 2 is gated on a full 15-message window, every wrap blinded
        # subtype naming for 15 messages: the measured 'unknown' rate went from
        # 1.3% (v14) to 37.9%, with 70% of unknowns inside 15 messages of a
        # boundary. Clearing was never needed — the teleport reaches the model
        # only through the delta features, which the history reset already
        # makes NaN.
        # The deque is capped at window_size, so "retained" means it grew by one
        # OR stayed at the cap — never that it collapsed to a single entry.
        # NB: not `cap` — that name is the logging handler in this scope.
        win_cap = eng.window_size
        expect = min(n_before + 1, win_cap)
        check("[2] the Stage 2 window is RETAINED across a session boundary",
              len(eng._windows["veh_a"]) == expect,
              f"window={len(eng._windows['veh_a'])} (was {n_before}, cap {win_cap}, "
              f"expected {expect}) — clearing it blinds subtype naming for "
              f"window_size messages")
        check("[2] the teleport is NOT presented as a position delta",
              math.isnan(f_after["pos_delta_mag"]),
              f"pos_delta_mag={f_after['pos_delta_mag']} — the 1,411.6 m jump "
              f"leaked into the feature the model reads")
        check("[2] pos_consistency_error is NaN too (the other delta feature)",
              math.isnan(f_after["pos_consistency_error"]),
              f"{f_after['pos_consistency_error']}")
        check("[2] the rolling delta features are NaN (5-message contamination)",
              math.isnan(f_after["pos_delta_mag_roll_mean"])
              and math.isnan(f_after["pos_delta_mag_roll_std"]))
        check("[2] absolute features still scored — detection is NOT suppressed",
              f_after["sender_pos_x"] == 100.0 + 1411.6
              and f_after["sender_spd"] == 20.0)
        check("[2] the boundary is logged at INFO for post-run analysis",
              any("session boundary" in r.getMessage()
                  and r.levelno == logging.INFO for r in cap.records))

        # The point of retaining the window: Stage 2 can still classify. With
        # the window cleared this was structurally impossible until 15 further
        # messages had arrived.
        eng2 = _bare_engine_full()
        ws = eng2.window_size
        for i in range(ws + 3):
            eng2.ingest(_Msg("veh_z", i, 100.0 + 20.0 * i, 50.0, 2000 + i))
        full_before = len(eng2._windows["veh_z"])
        eng2.ingest(_Msg("veh_z", 0, 100.0 + 1411.6, 50.0, 2100))
        check("[2] Stage 2 keeps a FULL window across a boundary (naming continues)",
              full_before == ws and len(eng2._windows["veh_z"]) == ws,
              f"before={full_before} after={len(eng2._windows['veh_z'])} "
              f"(needs {ws} for Stage 2 to run at all — a window below this "
              f"emits 'subtype unknown', which is the H.60 regression)")

        # And the two reset intents must stay distinct.
        eng2.reset_sender("veh_z")
        check("[2] the BLACKLIST path still clears the window (distinct intent)",
              "veh_z" not in eng2._windows,
              "reset_sender must remain a full cold start for blacklisting")

        # Recovery: the very next message must behave normally again.
        eng.ingest(_Msg("veh_a", 1, 100.0 + 1411.6 + 20.0, 50.0, 1007))
        f_next = eng._windows["veh_a"][-1]
        check("[2] the message AFTER the boundary has deltas again",
              f_next["pos_delta_mag"] == f_next["pos_delta_mag"]
              and abs(f_next["pos_delta_mag"] - 20.0) < 1e-6,
              f"pos_delta_mag={f_next['pos_delta_mag']}")

        # Equal IDs are duplicates, not a rewind.
        r = getattr(eng, "_session_resets", 0)
        eng.ingest(_Msg("veh_a", 1, 100.0 + 1411.6 + 40.0, 50.0, 1008))
        check("[3] an EQUAL messageID is not treated as a boundary",
              getattr(eng, "_session_resets", 0) == r)

        # One sender wrapping must not disturb another.
        for i in range(4):
            eng.ingest(_Msg("veh_b", i, 500.0 + 20.0 * i, 80.0, 1000 + i))
        nb = len(eng._windows["veh_b"])
        eng.ingest(_Msg("veh_a", 0, 100.0, 50.0, 1009))
        check("[3] a wrap on one sender leaves other senders untouched",
              len(eng._windows["veh_b"]) == nb, f"veh_b window={len(eng._windows['veh_b'])}")

        # A first-ever sender must not count as a boundary.
        r = getattr(eng, "_session_resets", 0)
        eng.ingest(_Msg("veh_c", 7, 900.0, 10.0, 1010))
        check("[3] a first-seen sender is not a session boundary",
              getattr(eng, "_session_resets", 0) == r)
    finally:
        ii.logger.removeHandler(cap)


def main():
    print("=" * 70)
    print("  Phase 29 — trajectory session boundaries (H.55)")
    print("=" * 70)
    test_counter_reset_sites()
    test_wrap_logged_at_info()
    test_message_id_not_load_bearing()
    test_receiver_session_boundary()
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
