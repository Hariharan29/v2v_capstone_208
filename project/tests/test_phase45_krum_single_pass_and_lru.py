#!/usr/bin/env python3
"""
test_phase45_krum_single_pass_and_lru.py — BUILD_PLAN H.89 / H.90
==================================================================
Two performance/robustness fixes that must NOT move a recorded number.

H.89 — Krum built the O(n^2) distance matrix TWICE per round, because
`server.py` called `krum_select()` and then `krum_scores()` on the same inputs.
Measured waste: 44-49% of Krum's cost (1.4 s at fleet 10, 3.3 s at fleet 20).
The fix adds `krum_select_with_scores()` and makes both originals delegate, so
there is exactly ONE implementation.

H.90 — per-sender IDS state was never evicted. Every distinct `sender_id` left
6.53 KB retained permanently across five parallel maps, so the 44,408-phantom
pool a multi-identity Sybil attacker can draw on would cost ~283 MB PER
RECEIVER. Bounded by an LRU COUNT, never an idle timeout.

  [1] the three Krum entry points agree EXACTLY — same index, same scores,
      bit-for-bit. This is the whole safety argument for H.89: if they agree,
      no recorded number can move.
  [2] there is exactly one distance-matrix implementation, and the originals
      delegate to it
  [3] the LRU bound is a REGISTERED tunable, present in registry, compose and
      .env with the same default (the H.75.6 three-copy contract)
  [4] eviction is LRU (least recently HEARD FROM), evicts through
      `reset_sender()` so all five maps are cleaned by one code path, and
      never evicts the sender currently being processed
  [5] the default CANNOT fire at recorded scale. Worst observed distinct
      senders at one receiver: 17 in the sweep, 148 under Sybil.
  [6] it is a count bound, NOT a timeout — a timeout could evict a live slow
      sender, empty its Stage 2 window and turn a named verdict into
      'unknown', which is the H.60 defect (naming 1.3% -> 37.9%)

Run: python3 tests/test_phase45_krum_single_pass_and_lru.py
"""
from __future__ import annotations

import io
import os
import re
import sys
from collections import OrderedDict, deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fl_server"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# ─────────────────────────────────────────────────────────────── H.89 ────────
def test_krum_entry_points_agree():
    print("\n[1] the three Krum entry points agree bit-for-bit")
    from krum import krum_select, krum_scores, krum_select_with_scores
    rng = np.random.default_rng(11)

    def mk(scale):
        # Realistic shape: 291,614 params over 38 arrays.
        return [(rng.standard_normal(s) * scale).astype(np.float32)
                for s in [8000] * 36 + [2000, 1614]]

    worst = 0.0
    for n in (5, 10, 20):
        # Mix benign-scale and poisoner-scale so the ordering is non-trivial.
        cw = [mk(1.0 if i % 4 else 50.0) for i in range(n)]
        i1, w1 = krum_select(cw, f=1)
        s1 = krum_scores(cw, f=1)
        i2, w2, s2 = krum_select_with_scores(cw, f=1)
        check(f"n={n}: selected index identical", i1 == i2, f"{i1} vs {i2}")
        check(f"n={n}: selected weights are the same object",
              all(a is b for a, b in zip(w1, w2)))
        check(f"n={n}: argmin of scores == selected index",
              int(np.argmin(s2)) == i2)
        worst = max(worst, max(abs(a - b) for a, b in zip(s1, s2)))
    check("scores are bit-identical across all entry points", worst == 0.0,
          f"max abs diff {worst} — a non-zero here means H.89 MOVED a number")


def test_single_implementation():
    print("\n[2] exactly one distance-matrix implementation")
    src = (ROOT / "fl_server" / "krum.py").read_text(encoding="utf-8")
    check("the shared helper exists", "_pairwise_and_scores" in src)
    check("only one np.linalg.norm loop remains",
          src.count("np.linalg.norm(flat[i] - flat[j])") == 1,
          f"found {src.count('np.linalg.norm(flat[i] - flat[j])')}")
    for fn in ("def krum_select(", "def krum_scores("):
        i = src.index(fn)
        body = src[i:src.index("\ndef ", i + 10) if "\ndef " in src[i + 10:] else len(src)]
        check(f"{fn.split('(')[0][4:]} delegates rather than recomputing",
              "distances = np.zeros" not in body)

    server = (ROOT / "fl_server" / "server.py").read_text(encoding="utf-8")
    check("server.py calls the single-pass entry point",
          "krum_select_with_scores(" in server)
    check("server.py no longer calls both separately",
          "krum_scores(client_weights" not in server)


# ─────────────────────────────────────────────────────────────── H.90 ────────
def test_bound_is_a_registered_tunable():
    print("\n[3] the LRU bound is a registered tunable (H.75.6 contract)")
    from common.runtime_config import SETTINGS
    reg = {s.name: s for s in SETTINGS}
    s = reg.get("IDS_MAX_TRACKED_SENDERS")
    check("declared in the registry", s is not None)
    if s is None:
        return
    check("registry default is 2048", s.default == "2048", s.default)
    check("cast is int", s.cast is int)

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    check("compose passes it through with the same default",
          '"${IDS_MAX_TRACKED_SENDERS:-2048}"' in compose)
    env = (ROOT / ".env").read_text(encoding="utf-8")
    check(".env carries it with the same default",
          re.search(r"^IDS_MAX_TRACKED_SENDERS=2048\s*$", env, re.M) is not None)

    ids = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    check("the call site reads it with the `or`-form (H.75.10)",
          'os.environ.get("IDS_MAX_TRACKED_SENDERS") or "2048"' in ids)


def _engine(cap: int):
    """An engine with only the state eviction touches — no model load."""
    import importlib
    os.environ["IDS_MAX_TRACKED_SENDERS"] = str(cap)
    sys.path.insert(0, str(ROOT / "vehicle"))
    import ids_inference as II
    importlib.reload(II)
    e = II.IDSInferenceEngine.__new__(II.IDSInferenceEngine)
    e.window_size = 15
    e._windows = OrderedDict()
    e._evicted_senders = 0
    e._last_msg_id, e._window_version, e._numeric_memo = {}, {}, {}

    class _FE:
        def __init__(self):
            self.reset_calls = []

        def reset_sender(self, s):
            self.reset_calls.append(s)

    e._feature_engine = _FE()
    return II, e


def _feed(e, name):
    if name not in e._windows:
        e._windows[name] = deque(maxlen=e.window_size)
        e._evict_if_over_capacity(name)
    e._windows[name].append({})
    e._windows.move_to_end(name)


def test_eviction_behaviour():
    print("\n[4] eviction is LRU, routed through reset_sender, and safe")
    II, e = _engine(8)
    check("the module read the bound", II.IDS_MAX_TRACKED_SENDERS == 8)
    for i in range(20):
        _feed(e, f"veh_{i}")
    check("tracked count is capped", len(e._windows) == 8, str(len(e._windows)))
    check("evicted the expected number", e._evicted_senders == 12,
          str(e._evicted_senders))
    check("the OLDEST were dropped, newest retained",
          "veh_0" not in e._windows and "veh_19" in e._windows)
    check("every eviction went through reset_sender",
          len(e._feature_engine.reset_calls) == 12,
          f"{len(e._feature_engine.reset_calls)} — the five parallel maps must "
          f"be cleaned by ONE code path")

    # LRU, not FIFO: a re-touched old sender must survive.
    e._windows.move_to_end("veh_13")
    for i in range(20, 24):
        _feed(e, f"veh_{i}")
    check("a re-touched sender survives (LRU, not FIFO)", "veh_13" in e._windows)

    # cap 0 disables eviction entirely
    _, e0 = _engine(0)
    for i in range(50):
        _feed(e0, f"veh_{i}")
    check("cap 0 disables eviction", len(e0._windows) == 50,
          str(len(e0._windows)))
    os.environ.pop("IDS_MAX_TRACKED_SENDERS", None)


def test_default_cannot_fire_at_recorded_scale():
    print("\n[5]/[6] the default is inert for every recorded run")
    from common.runtime_config import SETTINGS
    cap = int({s.name: s for s in SETTINGS}["IDS_MAX_TRACKED_SENDERS"].default)
    # Measured maxima, distinct senders at ONE receiver (H.90).
    worst_sweep, worst_sybil = 17, 148
    check("bound exceeds the worst sweep cell by >10x",
          cap > worst_sweep * 10, f"cap {cap} vs {worst_sweep}")
    check("bound exceeds the Sybil run by >10x",
          cap > worst_sybil * 10, f"cap {cap} vs {worst_sybil}")

    src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    # A timeout-based eviction is the thing that WOULD change verdicts.
    check("eviction is not time-based",
          not re.search(r"_evict_if_over_capacity[\s\S]{0,900}?"
                        r"(time\.time\(\)|monotonic\(\)|idle|last_seen)", src),
          "a timeout could evict a LIVE slow sender and turn a named verdict "
          "into 'unknown' — the H.60 defect")
    check("the reason is recorded at the call site",
          "H.60" in src and "COUNT bound" in src)


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase45_krum_single_pass_and_lru.py — H.89 / H.90")
    print("=" * 74)
    test_krum_entry_points_agree()
    test_single_implementation()
    test_bound_is_a_registered_tunable()
    test_eviction_behaviour()
    test_default_cannot_fire_at_recorded_scale()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
