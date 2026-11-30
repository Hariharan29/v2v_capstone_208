#!/usr/bin/env python3
"""
test_phase25_below_floor_backoff.py — BUILD_PLAN H.43
======================================================
The FL server skipped below-floor rounds without sleeping, so the round loop
span as fast as the CPU allowed for as long as the fleet was short.

MEASURED IN run1_v10 (4 vehicles, 2026-08-08): after the fleet stopped, the
server advanced rounds 2396 -> 3394 in FIVE SECONDS — ~200 rounds/s — emitting
two ERROR lines per round. That is 10,000 log lines in 5 s, which is exactly
the docker-log export's line cap: rounds 1..2395 were pushed out of the export
entirely and the FL history for that run became unrecoverable.

The defect destroyed its own evidence. That is what makes it worth a test
rather than a comment: a busy loop is easy to dismiss as cosmetic until it
eats the data you were trying to collect.

`BELOW_FLOOR_BACKOFF_S` (default 10 s) fixes it. It is SEPARATE from
VACUOUS_BACKOFF_S (5 s) on purpose:
  vacuous     — clients ARE connected but their buffers are empty. Worth
                retrying soon; data can appear at any moment.
  below floor — the clients are ABSENT. Nothing changes in milliseconds, and
                every retry costs two ERROR lines.

This file pins:
  [1] the constant exists, is env-overridable, and defaults high enough
  [2] _below_floor ACTUALLY sleeps — measured, not read from source
  [3] it does not sleep when the fleet is sufficient (no idle cost)
  [4] setting it to 0 restores the old behaviour (tests need that escape hatch)

Run: python3 tests/test_phase25_below_floor_backoff.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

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


class FakeManager:
    """Minimal client_manager stand-in — only num_available() is read."""
    def __init__(self, n):
        self._n = n

    def num_available(self):
        return self._n


def main():
    import server as mod

    print("=" * 70)
    print("Phase 25 — below-floor backoff (H.43)")
    print("=" * 70)

    # ── [1] The constant ────────────────────────────────────────────────────
    print("\n[1] The knob exists and is sane")
    check("BELOW_FLOOR_BACKOFF_S is defined",
          hasattr(mod, "BELOW_FLOOR_BACKOFF_S"))
    check("default is >= 5s — enough to keep a stopped fleet from filling a "
          "10,000-line log export in seconds",
          mod.BELOW_FLOOR_BACKOFF_S >= 5.0, f"{mod.BELOW_FLOOR_BACKOFF_S}")
    check("it is SEPARATE from VACUOUS_BACKOFF_S (different situations, "
          "different urgency)",
          mod.BELOW_FLOOR_BACKOFF_S != mod.VACUOUS_BACKOFF_S
          or mod.VACUOUS_BACKOFF_S == 0,
          f"below_floor={mod.BELOW_FLOOR_BACKOFF_S} vacuous={mod.VACUOUS_BACKOFF_S}")

    # ── [2] It actually sleeps ──────────────────────────────────────────────
    # Driven, not grepped. A `time.sleep` sitting in a branch that never runs
    # would pass a source check and spin in production.
    print("\n[2] _below_floor SLEEPS when the fleet is short (measured)")
    strategy = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
    strategy.krum_f = 1

    orig = mod.BELOW_FLOOR_BACKOFF_S
    orig_wait = mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS
    try:
        mod.BELOW_FLOOR_BACKOFF_S = 0.4
        # Escalation OFF so this section measures the backoff alone, and a
        # SHORT-but-nonzero fleet (3 of 4) rather than zero: since H.45, zero
        # clients means "escalate and wait", so FakeManager(0) here would block
        # forever against a manager that never returns a fleet. Sections [5]
        # and [6] cover the escalation.
        mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = 0
        t0 = time.monotonic()
        skipped = strategy._below_floor("fit", 1, FakeManager(3))
        elapsed = time.monotonic() - t0
        check("a below-floor round is reported as skipped", skipped is True)
        check(f"...and it took >= the backoff ({elapsed:.2f}s >= 0.4s) — the "
              f"loop is rate-limited, not spinning",
              elapsed >= 0.35, f"{elapsed:.3f}s")

        # The regression, stated as a rate: at 200 rounds/s the old loop needed
        # 5 s to emit the 10,000 lines that truncated run1_v10's export.
        max_rate = 1.0 / mod.BELOW_FLOOR_BACKOFF_S
        check(f"round rate is bounded at {max_rate:.1f}/s "
              f"(run1_v10 measured ~200/s with no backoff)",
              max_rate <= 5.0)

        # ── [3] No cost when the fleet is fine ──────────────────────────────
        print("\n[3] No sleep when the fleet is sufficient")
        t0 = time.monotonic()
        ok = strategy._below_floor("fit", 2, FakeManager(10))
        fast = time.monotonic() - t0
        check("a healthy round is NOT below floor", ok is False)
        check(f"...and returns immediately ({fast*1000:.1f}ms) — the backoff "
              f"must not tax normal operation", fast < 0.05, f"{fast:.3f}s")

        # ── [4] The escape hatch ────────────────────────────────────────────
        print("\n[4] Setting it to 0 restores the old behaviour")
        mod.BELOW_FLOOR_BACKOFF_S = 0.0
        t0 = time.monotonic()
        strategy._below_floor("fit", 3, FakeManager(3))
        zero = time.monotonic() - t0
        check(f"backoff=0 skips without sleeping ({zero*1000:.1f}ms) — "
              f"tests/test_phase19 relies on this to stay under its watchdog",
              zero < 0.05, f"{zero:.3f}s")
    finally:
        mod.BELOW_FLOOR_BACKOFF_S = orig
        mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = orig_wait

    check("the production default is restored after the test",
          mod.BELOW_FLOOR_BACKOFF_S == orig and orig >= 5.0)

    # ── [5] H.44: after N empty rounds, WAIT instead of burning rounds ──────
    print("\n[5] After N below-floor rounds it waits for the fleet (H.44)")
    check("BELOW_FLOOR_WAIT_AFTER_ROUNDS is defined and > 0",
          getattr(mod, "BELOW_FLOOR_WAIT_AFTER_ROUNDS", 0) > 0,
          f"{getattr(mod, 'BELOW_FLOOR_WAIT_AFTER_ROUNDS', None)}")

    ob, ow = mod.BELOW_FLOOR_BACKOFF_S, mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS
    of = (mod.FLEET_INITIAL_GRACE_S, mod.FLEET_STABLE_S,
          mod.FLEET_CHANGE_GRACE_S, mod.FLEET_LOG_EVERY_S)
    try:
        mod.BELOW_FLOOR_BACKOFF_S = 0.0
        mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = 3
        (mod.FLEET_INITIAL_GRACE_S, mod.FLEET_STABLE_S,
         mod.FLEET_CHANGE_GRACE_S, mod.FLEET_LOG_EVERY_S) = (0.1, 0.1, 0.1, 30)

        s = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
        s.krum_f = 1
        s._session_count = 0

        # A manager that is empty for the first few polls, then the fleet
        # returns — so the wait must TERMINATE, not hang.
        # SHORT (3 of the 4 needed), not EMPTY: since H.45 zero clients
        # escalates on the FIRST round, which would short-circuit the very
        # threshold this section exists to test. Zero is covered in [6]. A
        # short-but-nonzero fleet is also the realistic case for the threshold
        # — a client restarting rather than the whole fleet vanishing.
        class Returning:
            def __init__(self, empty_polls, then, short=3):
                self.calls, self.empty_polls = 0, empty_polls
                self.then, self.short = then, short

            def num_available(self):
                self.calls += 1
                return self.short if self.calls <= self.empty_polls else self.then

        # empty_polls counts EVERY num_available() call, including the one
        # _below_floor makes itself. Rounds 1/2 fit + round 2 evaluate + round 3
        # fit = 4 calls that must all still read empty; the fleet returns only
        # once _wait_for_fleet starts polling (call 5+). Set to 2 at first,
        # which made the fleet look healthy on the threshold round so
        # _below_floor returned early and nothing waited.
        cm = Returning(empty_polls=4, then=6)
        # Rounds 1 and 2: below floor, counted, no wait yet.
        for rnd in (1, 2):
            s._below_floor("fit", rnd, cm)
        check("rounds below the floor are counted by ROUND, not by call",
              len(s._below_floor_rounds) == 2, f"{s._below_floor_rounds}")

        # Both phases of the SAME round must not double-count.
        s._below_floor("evaluate", 2, cm)
        check("configure_fit and configure_evaluate in one round count ONCE "
              "(otherwise the threshold is silently halved)",
              len(s._below_floor_rounds) == 2, f"{s._below_floor_rounds}")

        # Round 3 hits the threshold -> waits, fleet returns, counter resets.
        t0 = time.monotonic()
        skipped = s._below_floor("fit", 3, cm)
        waited = time.monotonic() - t0
        check("the threshold round still reports the round as skipped",
              skipped is True)
        check("...and it WAITED for the fleet rather than returning instantly",
              waited > 0.05, f"{waited:.3f}s")
        check("the wait TERMINATED when clients returned (did not hang)",
              waited < 20.0, f"{waited:.1f}s")
        check("the below-floor counter is reset after a wait, so the next "
              "outage starts a fresh count",
              s._below_floor_rounds == set(), f"{s._below_floor_rounds}")

        # Only 'fit' may trigger the wait — otherwise a round settles twice.
        s2 = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
        s2.krum_f = 1
        s2._session_count = 0
        cm2 = Returning(empty_polls=0, then=0)
        for rnd in (1, 2, 3, 4):
            s2._below_floor("evaluate", rnd, cm2)
        t0 = time.monotonic()
        s2._below_floor("evaluate", 5, cm2)
        ev = time.monotonic() - t0
        check("the 'evaluate' phase never triggers the wait on its own — one "
              "settle per round, not two",
              ev < 0.5, f"{ev:.3f}s")

        # ── [6] H.45: the two pacing defects run1_v12 measured ──────────────
        print("\n[6] Per-ROUND pacing, and zero clients escalates at once (H.45)")
        # (a) The backoff must fire ONCE PER ROUND. It fired in both
        # configure_fit and configure_evaluate, so BELOW_FLOOR_BACKOFF_S=10
        # produced a 20 s gap between rounds — measured in run1_v12 as
        # 03:30:23 -> 03:30:43 for one round.
        mod.BELOW_FLOOR_BACKOFF_S = 0.5
        mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = 0     # isolate the backoff
        s3 = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
        s3.krum_f = 1
        s3._session_count = 0
        short = FakeManager(3)                    # below floor 4, but NOT zero
        t0 = time.monotonic()
        s3._below_floor("fit", 1, short)
        s3._below_floor("evaluate", 1, short)
        per_round = time.monotonic() - t0
        check(f"one below-floor ROUND costs ~1x the backoff, not 2x "
              f"({per_round:.2f}s for backoff=0.5s)",
              0.4 <= per_round < 0.9, f"{per_round:.3f}s — sleeping per PHASE")

        # (b) Zero clients must not wait out the round threshold. A short
        # fleet can recover between rounds; an EMPTY one cannot.
        mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = 5
        s4 = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
        s4.krum_f = 1
        s4._session_count = 0

        class EmptyThenBack:
            def __init__(self):
                self.calls = 0

            def num_available(self):
                self.calls += 1
                return 0 if self.calls <= 1 else 6

        s4._below_floor("fit", 1, EmptyThenBack())
        check("with ZERO clients the wait triggers on the FIRST round, not "
              "after the threshold — run1_v12 burned rounds 201-205 and 70s "
              "before escalating",
              s4._below_floor_rounds == set(),
              f"counter not reset -> no escalation happened: {s4._below_floor_rounds}")

        # A merely-SHORT fleet must still take the patient path.
        s5 = mod.KrumFedProxStrategy.__new__(mod.KrumFedProxStrategy)
        s5.krum_f = 1
        s5._session_count = 0
        mod.BELOW_FLOOR_BACKOFF_S = 0.0
        s5._below_floor("fit", 1, FakeManager(3))
        check("a SHORT-but-nonzero fleet does NOT escalate immediately — it is "
              "a transient worth retrying",
              s5._below_floor_rounds == {1}, f"{s5._below_floor_rounds}")
    finally:
        mod.BELOW_FLOOR_BACKOFF_S, mod.BELOW_FLOOR_WAIT_AFTER_ROUNDS = ob, ow
        (mod.FLEET_INITIAL_GRACE_S, mod.FLEET_STABLE_S,
         mod.FLEET_CHANGE_GRACE_S, mod.FLEET_LOG_EVERY_S) = of

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
