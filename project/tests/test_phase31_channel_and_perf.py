#!/usr/bin/env python3
"""
test_phase31_channel_and_perf.py — BUILD_PLAN H.57
===================================================
Four improvements from the post-audit list.

R4  single-scenario fleets. "all" drew a six-vehicle fleet from FOUR maps, so
    vehicles that never coexisted appeared to exchange messages, and any range
    model was impossible (the maps sit 2-3 km apart). Pinned to highway_7 on
    measurement: among senders alive at the same instant, 55.8% of PAIRS are
    within the dataset's own 333 m range there, against 19.1% in urban_7 — so
    a 6-vehicle fleet averages 8.4 of 15 pairs in range rather than 2.9.

R1b radio range + packet loss. Redis pub/sub is a perfect broadcast bus; a
    real receiver hears a small, changing subset of the fleet. The RANGE is
    measured from the dataset itself (one row per delivered (sender, receiver,
    message); the distance distribution cuts off at exactly 333 m). The PDR
    SHAPE is [E].

P1a memoised Stage 2 numeric block. It ran twice per detection — once for
    inference, once when buffering the window for FL.

F1  learning rate moved into fit_config; it was hardcoded at 1e-3 inside
    client.fit(), so the server owned every optimisation knob except the one
    that matters most.

  [1] the channel model is OFF by default and costs nothing when off
  [2] the PDR curve is monotonic, bounded, and hits 0 at the measured range
  [3] the range gate is separately switchable from packet loss, because it
      gates on the CLAIMED position and so suppresses position falsification
  [4] the memo returns correct blocks and is invalidated on every window change
  [5] the learning rate reaches the client, with a back-compatible fallback
  [6] compose pins the scenario for BOTH vehicles and attackers

Run: python3 tests/test_phase31_channel_and_perf.py
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "fl_server"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _reload_channel(**env):
    for k in ("V2V_CHANNEL_MODEL", "V2V_PACKET_LOSS", "V2V_RANGE_GATE",
              "V2V_PDR_BASE", "V2V_COMM_RANGE_M", "V2V_PDR_FULL_RANGE_M"):
        os.environ.pop(k, None)
    os.environ.update({k: str(v) for k, v in env.items()})
    from common import channel_model
    return importlib.reload(channel_model)


# ── [1][2][3] the channel model ───────────────────────────────────────────────
def test_channel_defaults_off():
    cm = _reload_channel()
    check("[1] the channel model is OFF by default", not cm.CHANNEL_MODEL_ENABLED)
    check("[1] with it off, every message is delivered at any distance",
          all(cm.should_receive(d) for d in (0.0, 500.0, 100000.0, None)))
    check("[1] describe() says so plainly", "DISABLED" in cm.describe())


def test_pdr_curve():
    cm = _reload_channel(V2V_CHANNEL_MODEL=1, V2V_RANGE_GATE=1, V2V_PDR_BASE=1.0)
    ds = [0, 50, 150, 200, 250, 300, 332, 333, 400, 5000]
    ps = [cm.delivery_probability(float(d)) for d in ds]

    check("[2] probabilities stay within [0, 1]", all(0.0 <= p <= 1.0 for p in ps),
          f"{ps}")
    check("[2] the curve is monotonically non-increasing with distance",
          all(a >= b - 1e-12 for a, b in zip(ps, ps[1:])), f"{ps}")
    check("[2] delivery is full inside the reliable radius",
          ps[0] == 1.0 and ps[2] == 1.0, f"{ps[:3]}")
    check("[2] delivery is ZERO at and beyond the measured 333 m range",
          ps[ds.index(333)] == 0.0 and ps[-1] == 0.0)
    check("[2] the roll-off is gradual, not a cliff",
          0.0 < ps[ds.index(250)] < 1.0 and 0.0 < ps[ds.index(300)] < 1.0,
          f"250m={ps[ds.index(250)]:.3f} 300m={ps[ds.index(300)]:.3f}")
    check("[2] the range default is the MEASURED 333 m", cm.COMM_RANGE_M == 333.0)


def test_components_are_independent():
    """The range gate reads the CLAIMED position, so it suppresses position
    falsification. It must therefore be switchable separately from the
    distance-independent loss, which is safe for every sender."""
    cm = _reload_channel(V2V_CHANNEL_MODEL=1, V2V_PACKET_LOSS=1,
                         V2V_RANGE_GATE=0, V2V_PDR_BASE=1.0)
    check("[3] with the range gate OFF, a far sender is still heard",
          cm.delivery_probability(10_000.0) == 1.0,
          "distance must not matter when only packet loss is on")

    cm = _reload_channel(V2V_CHANNEL_MODEL=1, V2V_PACKET_LOSS=0,
                         V2V_RANGE_GATE=1, V2V_PDR_BASE=0.5)
    check("[3] with packet loss OFF, in-range delivery is certain",
          cm.delivery_probability(10.0) == 1.0,
          "PDR_BASE must not apply when packet loss is disabled")
    check("[3] but the range gate still cuts off",
          cm.delivery_probability(400.0) == 0.0)

    cm = _reload_channel(V2V_CHANNEL_MODEL=1, V2V_PACKET_LOSS=1,
                         V2V_RANGE_GATE=1, V2V_PDR_BASE=0.9)
    n = sum(cm.should_receive(10.0) for _ in range(4000))
    check("[3] packet loss actually drops messages at the configured rate",
          0.86 < n / 4000 < 0.94, f"delivered {n/4000:.3f}, expected ~0.90")
    check("[3] the warning about claimed positions is in describe()",
          "CLAIMED" in cm.describe())

    check("[3] a missing distance disables only the RANGE term",
          cm.delivery_probability(None) == 0.9,
          "unknown distance must not be treated as out of range")


def test_planar_distance():
    cm = _reload_channel()
    check("[3] planar_distance is correct",
          abs(cm.planar_distance(0, 0, 3, 4) - 5.0) < 1e-9)
    check("[3] planar_distance returns None on missing coordinates",
          cm.planar_distance(0, 0, None, 4) is None
          and cm.planar_distance(0, 0, float("nan"), 4) is None)


# ── [4] the P1a memo ──────────────────────────────────────────────────────────
def test_numeric_block_memo():
    import ids_inference as ii
    from collections import deque
    from common.constants import (NUMERIC_FEATURE_COLS as N,
                                  CATEGORICAL_FEATURE_COLS as C, WINDOW_SIZE)
    ii._load_artifacts(str(ROOT / "model"))

    def row(v):
        r = {c: 0.0 for c in N}
        r["sender_pos_x"], r["sender_pos_y"] = 216151.0 + v, 454574.0
        for c in C:
            r[c] = "normal"
        return r

    from common.feature_engineering_online import OnlineFeatureEngine
    eng = ii.IDSInferenceEngine.__new__(ii.IDSInferenceEngine)
    w = deque([row(0) for _ in range(WINDOW_SIZE)], maxlen=WINDOW_SIZE)
    eng._windows = {"v": w}
    eng.window_size = WINDOW_SIZE
    eng._window_version = {"v": 1}
    eng._numeric_memo = {}
    eng._feature_engine = OnlineFeatureEngine()   # reset_sender() delegates to it

    a = eng._numeric_block("v", w)
    b = eng._numeric_block("v", w)
    check("[4] a repeated call at the same version returns the cached object",
          a is b, "the memo did not hit")
    check("[4] the cached block matches the uncached computation",
          np.array_equal(a, ii._stage2_numeric_block(w)))

    # Change the window the way ingest() does, and bump the version with it.
    w.append(row(500.0))
    eng._window_version["v"] = 2
    c2 = eng._numeric_block("v", w)
    check("[4] a new window version invalidates the memo", c2 is not a)
    check("[4] the refreshed block matches the new window",
          np.array_equal(c2, ii._stage2_numeric_block(w)),
          "a stale block was served after the window changed")

    # A window change WITHOUT a version bump must never be possible in the real
    # engine — pin that ingest() bumps before mutating.
    import ast
    src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    fn = next(f for f in ast.walk(ast.parse(src))
              if isinstance(f, ast.FunctionDef) and f.name == "ingest")
    lines = [n.lineno for n in ast.walk(fn)
             if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name)
             and n.value.id == "ver"]
    calls = [n.lineno for n in ast.walk(fn)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "ingest_message"]
    check("[4] ingest() bumps the version BEFORE mutating the window",
          lines and calls and min(lines) < min(calls),
          f"version-bump lines {lines}, ingest_message at {calls}")

    eng.reset_sender("v")
    check("[4] reset_sender drops the memo (H.55 session boundaries)",
          "v" not in eng._numeric_memo and "v" not in eng._window_version)


# ── [5] the learning rate ─────────────────────────────────────────────────────
def test_learning_rate_plumbed():
    import fedprox
    cfg = fedprox.make_fit_config(1, 10, learning_rate=0.0042)
    check("[5] make_fit_config carries the learning rate",
          cfg.get("learning_rate") == 0.0042, f"{cfg.get('learning_rate')}")
    check("[5] it has a sane default",
          fedprox.make_fit_config(1, 10)["learning_rate"] == fedprox.DEFAULT_LEARNING_RATE)

    src = (ROOT / "vehicle" / "client.py").read_text(encoding="utf-8")
    check("[5] the client READS it from config",
          'config.get("learning_rate"' in src)
    check("[5] the client falls back to the old 1e-3 for an older server",
          'config.get("learning_rate", 1e-3)' in src)
    check("[5] no hardcoded lr=1e-3 remains in the optimizer",
          "lr=1e-3" not in src, "the optimizer still ignores the server")
    check("[5] the optimizer uses the configured value",
          "lr=learning_rate" in src)


# ── [6] compose pins the scenario everywhere it matters ───────────────────────
def test_compose_scenario_pinned():
    import yaml
    d = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    txt = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    check("[6] the default scenario is a single pinned map, not 'all'",
          "${REPLAY_SCENARIO:-highway_7}" in txt and
          "${REPLAY_SCENARIO:-all}" not in txt)

    # The attacker service does NOT inherit the shared env anchor. Pinning the
    # vehicles while leaving it unset put ATTACK traffic on a different map —
    # the same class of miss as H.43 / H.49 / H.51.
    att = d["services"]["attacker"].get("environment", {}) or {}
    check("[6] the ATTACKER service pins the scenario too",
          "REPLAY_SCENARIO" in att,
          "attack traffic would replay from a different map than the fleet")
    check("[6] both use the same override variable",
          str(att.get("REPLAY_SCENARIO", "")).startswith("${REPLAY_SCENARIO"))

    check("[6] the channel model is exposed but defaults off in compose",
          "${V2V_CHANNEL_MODEL:-0}" in txt and "${V2V_RANGE_GATE:-0}" in txt)

    # H.58 — the BINDING case. A Dockerfile ENV is overridden by compose, but a
    # compose LITERAL overrides the caller's export, so the sweep sets a value
    # per cell and it is silently discarded. KRUM_F was `"1"`: every cell would
    # have told Krum to assume ONE Byzantine client while up to 15 of 20 were
    # poisoning. Seventh instance of the one-place-only failure.
    # H.72: FL_POISON_ROUND_PROBABILITY was ABSENT from compose entirely, so
    # `FL_POISON_ROUND_PROBABILITY=1.0 docker compose up` was silently dropped —
    # compose only injects variables it DECLARES. The H.71 diagnosis was about
    # to be tested with exactly that export; the run would have executed at the
    # 0.4 default, reproduced the same tie rate, and been read as refuting the
    # diagnosis. The other three FL_POISON vars were compose literals, equally
    # un-overridable.
    import re as _re
    for var in ("KRUM_F", "ATTACK_MODE", "REPLAY_SCENARIO",
                "FL_POISON_ROUND_PROBABILITY", "FL_POISON_ENABLED",
                "FL_POISON_DELAY_S", "FL_POISON_N_FAKE"):
        found = list(_re.finditer(rf"^\s*{var}:\s*(.+?)\s*$", txt, _re.M))
        lits = [m.group(1).split("#")[0].strip() for m in found
                if "${" not in m.group(1).split("#")[0]]
        check(f"[6] {var} is DECLARED in compose",
              bool(found),
              "absent means an export is silently discarded — compose only "
              "injects variables it declares (H.72)")
        check(f"[6] {var} is never a hardcoded literal in compose",
              not lits, f"literal(s): {lits} — the caller's export is discarded")

    # And no Dockerfile may bake them either.
    for df in ("Dockerfile", "attacker/Dockerfile", "fl_server/Dockerfile"):
        p = ROOT / df
        if not p.exists():
            continue
        body = p.read_text(encoding="utf-8")
        baked = [l.strip() for l in body.splitlines()
                 if l.strip().upper().startswith("ENV ")
                 and any(f"{v}=" in l for v in ("KRUM_F", "ATTACK_MODE",
                                                "MIN_FIT_CLIENTS", "REPLAY_SCENARIO",
                                                "FL_POISON_ENABLED", "FL_POISON_DELAY_S",
                                                "FL_POISON_N_FAKE",
                                                "FL_POISON_ROUND_PROBABILITY"))]
        check(f"[6] {df} bakes no sweep-controlled setting", not baked, f"{baked}")


def main():
    print("=" * 70)
    print("  Phase 31 — channel model, scenario pin, memo, LR (H.57)")
    print("=" * 70)
    try:
        test_channel_defaults_off()
        test_pdr_curve()
        test_components_are_independent()
        test_planar_distance()
        test_numeric_block_memo()
        test_learning_rate_plumbed()
        test_compose_scenario_pinned()
    finally:
        _reload_channel()          # leave the module at its shipped defaults
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
