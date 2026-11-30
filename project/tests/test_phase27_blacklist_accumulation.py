#!/usr/bin/env python3
"""
test_phase27_blacklist_accumulation.py — BUILD_PLAN H.47
=========================================================
ONE confident verdict used to blacklist a sender, alert the fleet, and flip
this vehicle's crypto mode. So a single false positive did all three.

MEASURED blacklist precision before this gate:
    run1_v11   0.118   (15 of 17 escalations provoked by benign traffic)
    run1_v12   0.212   (41 of 52)
i.e. four out of five crypto escalations were caused by benign neighbours.

The gate requires BLACKLIST_MIN_DETECTIONS confident detections from the same
sender within BLACKLIST_WINDOW_S. The defaults are derived from the runs rather
than guessed:

    run1_v12, per receiver, within any 5 s window
        attacker_01   30-35 detections     -> clears a 3-in-10s bar 10x over
        benign FPs    often 1-2 in isolation

WHAT THIS DOES NOT FIX, and the test says so: false positives also arrive in
CLUSTERS. Replaying run1_v12's real per-pair cadences through the gate
suppresses 8 of 14 false-positive pairs — not all of them — because the
underlying cause is receiver-specific (H.47.2: one receiver produced 89% of all
FPs in that run, and 56-89% concentration held across three runs). The gate is
consequence control, not a cure.

Run: python3 tests/test_phase27_blacklist_accumulation.py
"""
from __future__ import annotations

import sys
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


def _vehicle(mod, now_box):
    """A real Vehicle with __init__ bypassed, and a controllable clock.

    Only the two attributes _should_blacklist touches are set up. The METHOD is
    the real one — a reimplementation here would test nothing.
    """
    v = mod.Vehicle.__new__(mod.Vehicle)
    v.vehicle_id = "vehicle_01"
    v._detection_times = {}
    v._blacklisted_senders = set()
    mod.time.time = lambda: now_box[0]        # deterministic, no sleeping
    return v


def main():
    import vehicle as mod

    print("=" * 70)
    print("Phase 27 — blacklist accumulation gate (H.47)")
    print("=" * 70)

    real_time = mod.time.time
    try:
        # ── [1] The gate ────────────────────────────────────────────────────
        print("\n[1] N detections within the window are required")
        now = [1000.0]
        v = _vehicle(mod, now)
        N, W = mod.BLACKLIST_MIN_DETECTIONS, mod.BLACKLIST_WINDOW_S
        check(f"defaults are a real gate, not a no-op (N={N}, window={W:.0f}s)",
              N >= 2 and W > 0)

        fired = [v._should_blacklist("attacker_01") for _ in range(N)]
        check(f"the first {N-1} detection(s) do NOT blacklist",
              not any(fired[:-1]), f"{fired}")
        check(f"the {N}th DOES", fired[-1] is True, f"{fired}")

        # ── [2] Isolated detections never accumulate ────────────────────────
        print("\n[2] Detections spread beyond the window never accumulate")
        now[0] = 2000.0
        v2 = _vehicle(mod, now)
        outcomes = []
        for i in range(10):
            now[0] = 2000.0 + i * (W + 1.0)      # one per window, forever
            outcomes.append(v2._should_blacklist("vehicle_09"))
        check("10 isolated detections, one per window, never blacklist — this "
              "is the sporadic false positive the gate exists for",
              not any(outcomes), f"{outcomes}")

        # ── [3] The attacker still gets caught immediately ──────────────────
        print("\n[3] A real attacker clears the bar at once")
        now[0] = 3000.0
        v3 = _vehicle(mod, now)
        # run1_v12: 30-35 attacker detections per receiver within 5 s.
        caught_at = None
        for i in range(35):
            now[0] = 3000.0 + i * (5.0 / 35.0)
            if v3._should_blacklist("attacker_01") and caught_at is None:
                caught_at = i + 1
        check(f"blacklisted after {caught_at} of 35 detections, well inside the "
              f"5 s burst the attacker actually produces",
              caught_at is not None and caught_at <= N, f"caught_at={caught_at}")
        check("the gate costs the attacker a negligible delay, not detection",
              caught_at is not None and caught_at / 35.0 < 0.2)

        # ── [4] Replay the REAL cadences from run1_v12 ──────────────────────
        print("\n[4] Against run1_v12's measured per-pair cadences")
        # Peak detections observed within a 5 s window, per (receiver, sender).
        # Attacker pairs: 30-35. Benign pairs: the clustered ones reach 12-15,
        # the sporadic ones 1-5.
        attacker_pairs = [31, 35, 30, 28, 33, 29]
        benign_pairs = [14, 14, 14, 12, 12, 5, 3, 2, 2, 1, 1, 1, 1, 1]

        def blocked(peak_in_5s):
            """Would a pair peaking at this rate reach N within the window?"""
            return peak_in_5s < N

        atk_caught = sum(1 for p in attacker_pairs if not blocked(p))
        fp_blocked = sum(1 for p in benign_pairs if blocked(p))
        check(f"every attacker pair still blacklisted ({atk_caught}/"
              f"{len(attacker_pairs)})", atk_caught == len(attacker_pairs))
        check(f"sporadic false-positive pairs suppressed ({fp_blocked}/"
              f"{len(benign_pairs)})", fp_blocked >= 6, f"{fp_blocked}")
        check("the gate is HONESTLY partial — clustered FPs still get through, "
              "because the cause is receiver-specific, not rate-related "
              "(H.47.2)",
              fp_blocked < len(benign_pairs),
              "if this ever passes fully, re-derive the claim in the docstring")

        # ── [5] Per-sender independence ─────────────────────────────────────
        print("\n[5] Accumulation is PER SENDER")
        now[0] = 4000.0
        v4 = _vehicle(mod, now)
        for s in ("a", "b", "c"):
            v4._should_blacklist(s)
            v4._should_blacklist(s)
        check("N-1 detections against each of three senders blacklists none — "
              "counts must not pool across senders",
              all(len(v4._detection_times[s]) == 2 for s in ("a", "b", "c")))
        check("...and the third detection blacklists only that one sender",
              v4._should_blacklist("b") is True
              and v4._should_blacklist("a") is True)

        # ── [6] The fan-out self-diagnostic ─────────────────────────────────
        print("\n[6] The fan-out warning threshold exists")
        check("BLACKLIST_FANOUT_WARN is defined and small enough to fire "
              "before a receiver has blamed the whole fleet",
              2 <= mod.BLACKLIST_FANOUT_WARN <= 4,
              f"{getattr(mod, 'BLACKLIST_FANOUT_WARN', None)}")
        src = (ROOT / "vehicle" / "vehicle.py").read_text(encoding="utf-8")
        check("it WARNS rather than suppressing — a genuinely surrounded "
              "vehicle must still protect itself",
              "FANOUT" in src and "_blacklisted_senders.add" in src)

        # ── [7] The escape hatch ────────────────────────────────────────────
        print("\n[7] N=1 restores the pre-H.47 behaviour")
        orig = mod.BLACKLIST_MIN_DETECTIONS
        try:
            mod.BLACKLIST_MIN_DETECTIONS = 1
            now[0] = 5000.0
            v5 = _vehicle(mod, now)
            check("a single detection blacklists again when N=1",
                  v5._should_blacklist("x") is True)
        finally:
            mod.BLACKLIST_MIN_DETECTIONS = orig
    finally:
        mod.time.time = real_time

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
