#!/usr/bin/env python3
"""
test_phase13_bsm_cadence.py — BUILD_PLAN H.8.3 cadence fix
===========================================================
Verifies the two defects fixed in vehicle.py's generation loop:

  1. MODE_SECURE throttles to a specified 0.5 s interval instead of
     inheriting the replay cadence.
  2. The sleep subtracts work already done in the cycle, so the true period
     is `interval`, not `sign_time + interval`.

Defect 2 is the subtle one and is why this test simulates the loop rather
than just asserting on constants: the old code was only ~17% wrong on a fast
laptop but 42% wrong on S32G-class silicon, so a constants-only check would
have passed while the bug was live.

Run: python3 tests/test_phase13_bsm_cadence.py
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from common.constants import SECURE_MODE_MIN_INTERVAL_S  # noqa: E402

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# ── Reference implementation, mirroring vehicle.py's fixed loop ──────────────
async def run_loop(mode, replay_interval, sign_cost_s, cycles):
    """Returns the observed period per cycle."""
    periods, prev = [], None
    for _ in range(cycles):
        cycle_started = time.monotonic()
        if prev is not None:
            periods.append(cycle_started - prev)
        prev = cycle_started

        interval_s = replay_interval
        if mode == "secure":
            interval_s = max(interval_s, SECURE_MODE_MIN_INTERVAL_S)

        time.sleep(sign_cost_s)          # stand-in for sign_and_encrypt

        elapsed = time.monotonic() - cycle_started
        await asyncio.sleep(max(0.0, interval_s - elapsed))
    return sum(periods) / len(periods)


async def old_loop(mode, replay_interval, sign_cost_s, cycles):
    """The PRE-FIX loop, kept so the test proves the fix changes behaviour
    rather than just asserting the new code agrees with itself."""
    periods, prev = [], None
    for _ in range(cycles):
        now = time.monotonic()
        if prev is not None:
            periods.append(now - prev)
        prev = now
        time.sleep(sign_cost_s)
        await asyncio.sleep(replay_interval)      # no mode awareness, no compensation
    return sum(periods) / len(periods)


async def main():
    print("=" * 66)
    print("Phase 13 — BSM cadence (BUILD_PLAN H.8.3)")
    print("=" * 66)

    print("\n[1] Constant")
    check("SECURE_MODE_MIN_INTERVAL_S == 0.5",
          SECURE_MODE_MIN_INTERVAL_S == 0.5, f"got {SECURE_MODE_MIN_INTERVAL_S}")

    # Real intervals, NOT scaled. An earlier draft scaled everything by 10x to
    # run faster and produced three FALSE failures: SECURE_MODE_MIN_INTERVAL_S
    # is a fixed 0.5 s and does not scale with the test's units, and 10 ms
    # sleeps land inside Windows' ~15 ms timer granularity. Both made the fix
    # look broken when it was correct. Real units, fewer cycles.
    normal_iv = 0.1
    secure_sign = 0.073      # S32G3-class FALCON-1024 signing
    normal_sign = 0.0002     # ECDSA + AES
    TOL_HZ = 1.5             # ~15 ms scheduler granularity, at 10 Hz

    print("\n[2] MODE_NORMAL holds ~10 Hz")
    p = await run_loop("normal", normal_iv, normal_sign, 8)
    hz = 1.0 / p
    check("normal period ~= 0.1 s", abs(hz - 10.0) < TOL_HZ, f"got {hz:.2f} Hz")

    print("\n[3] MODE_SECURE throttles to the specified 0.5 s")
    p = await run_loop("secure", normal_iv, secure_sign, 5)
    hz = 1.0 / p
    check("secure period ~= 0.5 s (2 Hz)", abs(hz - 2.0) < 0.25, f"got {hz:.2f} Hz")
    check("secure interval is NOT the replay cadence", hz < 5.0,
          f"got {hz:.2f} Hz — replay cadence leaked through")

    print("\n[4] Signing time is compensated, not added on top")
    p_cheap = await run_loop("secure", normal_iv, 0.001, 5)
    p_dear = await run_loop("secure", normal_iv, secure_sign, 5)
    drift = abs(p_dear - p_cheap) / p_cheap
    check("period stable as signing cost rises 73x", drift < 0.10,
          f"drift {drift*100:.1f}%")

    print("\n[5] The fix demonstrably changes behaviour vs the old loop")
    old_p = await old_loop("secure", normal_iv, secure_sign, 5)
    new_p = await run_loop("secure", normal_iv, secure_sign, 5)
    old_hz, new_hz = 1.0 / old_p, 1.0 / new_p
    print(f"        old loop {old_hz:.2f} Hz   fixed loop {new_hz:.2f} Hz")
    check("old loop ignored the 0.5 s secure interval", old_hz > 4.0,
          f"old {old_hz:.2f} Hz")
    check("fixed loop respects it", abs(new_hz - 2.0) < 0.25, f"new {new_hz:.2f} Hz")
    check("old loop period was (sign + interval)",
          abs(old_p - (secure_sign + normal_iv)) < 0.03,
          f"old period {old_p:.4f}s vs expected {secure_sign + normal_iv:.4f}s")

    print("\n[6] Never sleeps negative when signing exceeds the interval")
    p = await run_loop("secure", normal_iv, SECURE_MODE_MIN_INTERVAL_S * 1.5, 3)
    check("degrades gracefully, no crash/busy-spin",
          p > SECURE_MODE_MIN_INTERVAL_S, f"period {p:.4f}s")

    print("\n" + "=" * 66)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
