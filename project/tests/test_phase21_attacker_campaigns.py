#!/usr/bin/env python3
"""
test_phase21_attacker_campaigns.py — BUILD_PLAN H.26
=====================================================
The attacker ran exactly ONE campaign per container lifetime and then went
silent forever.

`_network_attack_loop()` called `_start_new_campaign()` once, above the loop.
Inside the loop, an exhausted campaign called `_start_idle()` — which set a new
idle window but never refilled `_messages_remaining`. When that window expired
the counter was still 0, so it idled again. Forever.

Measured in run1_v6 (2026-08-06, 10 vehicles, 16.2 min): 1 `Campaign] Starting`
against 22 `Campaign ended`, attacker silent for the last 11.1 minutes. The
same 1-start signature is in EVERY captured run. Consequences:

  - every detection number came from one ~3-minute burst
  - ATTACK_MODE="random" never got past its first class, so the multi-class
    campaign structure the design documents never actually ran
  - precision was computed over long attacker-silent stretches: 1.0000 during
    the campaign vs 0.6067 for the run as a whole

These tests drive the REAL `_network_attack_loop` coroutine with fakes for
Redis/generator/crypto and a compressed clock. Asserting on the loop's
behaviour rather than on the shape of the source is the point: the old code
read perfectly plausibly.

Run: python3 tests/test_phase21_attacker_campaigns.py
"""
from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "attacker"))
sys.path.insert(0, str(ROOT / "common"))
# attacker/Dockerfile COPYs vehicle/crypto_switch.py in flat beside
# attacker.py, so `from crypto_switch import ...` resolves in the image.
# On the host it has to be put on the path explicitly.
#
# APPEND, never insert(0): vehicle/ and attacker/ BOTH contain a generator.py,
# and they are different modules. Putting vehicle/ first makes
# `from generator import AttackerGenerator` resolve against the vehicle's
# generator and fail. attacker/ must win.
sys.path.append(str(ROOT / "vehicle"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


class FakeRedis:
    """Records every published BSM."""
    def __init__(self):
        self.published = []

    async def publish(self, channel, payload):
        self.published.append((channel, payload))


class FakeGenerator:
    """Stands in for AttackerReplayGenerator. Zero inter-message delay."""
    def __init__(self):
        self.campaigns = []
        self.campaign_times = []

    def start_campaign(self, mode):
        import time as _t
        self.campaigns.append(mode)
        self.campaign_times.append(_t.monotonic())

    def generate(self, mode=None):
        return types.SimpleNamespace(
            __dict__={"sender_id": "attacker_01", "label": mode},
            sender_id="attacker_01", label=mode)

    @property
    def next_interval_s(self):
        return 0.0


def build_attacker(mod, attack_mode="random"):
    """A live Attacker with __init__ bypassed — it would open Redis sockets."""
    a = mod.Attacker.__new__(mod.Attacker)
    import numpy as np
    a.vehicle_id = "attacker_01"
    a._rng = np.random.default_rng(seed=1234)
    a._campaign_mode = None
    a._messages_remaining = 0
    a._idle_until = 0.0
    a._campaigns_run = 0
    a._idled_since_campaign = False
    a._current_mode = "normal"
    a._redis = FakeRedis()
    a._generator = FakeGenerator()
    return a


async def run_loop(attacker, seconds, mod):
    """Run the real loop against a compressed clock, then cancel it."""
    task = asyncio.create_task(attacker._network_attack_loop())
    await asyncio.sleep(seconds)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


def main():
    import attacker as mod

    print("=" * 70)
    print("Phase 21 — attacker campaign cycling (H.26)")
    print("=" * 70)

    # Compress the clock: real campaigns are 100-200 messages with 15-45 s
    # idle gaps, which cannot be exercised inside a unit test. Shrinking the
    # CONSTANTS (not the logic) keeps the state machine identical.
    orig = (mod.CAMPAIGN_MIN_MESSAGES, mod.CAMPAIGN_MAX_MESSAGES,
            mod.IDLE_MIN_S, mod.IDLE_MAX_S)
    mod.CAMPAIGN_MIN_MESSAGES, mod.CAMPAIGN_MAX_MESSAGES = 3, 5
    mod.IDLE_MIN_S, mod.IDLE_MAX_S = 0.05, 0.10

    # Patch out the real crypto: sign_and_encrypt does a FALCON/ECDSA sign per
    # message and would dominate the runtime of a loop test.
    real_sign = mod.sign_and_encrypt
    mod.sign_and_encrypt = lambda d, mode="normal": {"m": "x"}

    try:
        # ── [1] The regression ──────────────────────────────────────────────
        print("\n[1] The attacker must not fall silent after campaign 1")
        a = build_attacker(mod)
        asyncio.run(run_loop(a, 4.0, mod))
        n_campaigns = len(a._generator.campaigns)
        check("more than ONE campaign ran", n_campaigns > 1,
              f"only {n_campaigns} — this is the H.26 bug")
        # Throughput here is bounded by the loop's 1 s idle-poll granularity,
        # not by the compressed idle window, so ~1 campaign/second is the
        # ceiling. An earlier threshold of 4-in-2s only passed because the
        # H.26.7 regression skipped the gaps entirely.
        check("campaigns keep cycling for the whole window",
              n_campaigns >= 3, f"{n_campaigns} in 4s")
        check("messages were published throughout, not only at the start",
              len(a._redis.published) >= 3 * n_campaigns - 2,
              f"{len(a._redis.published)} msgs / {n_campaigns} campaigns")

        # ── [2] Traffic continues in the LATER part of the run ──────────────
        print("\n[2] Traffic is sustained, not front-loaded")
        a = build_attacker(mod)

        async def halves():
            task = asyncio.create_task(a._network_attack_loop())
            await asyncio.sleep(1.0)
            first = len(a._redis.published)
            await asyncio.sleep(1.0)
            second = len(a._redis.published) - first
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return first, second

        first, second = asyncio.run(halves())
        # The precise counts are timing-dependent; "still sending" is the
        # invariant. run1_v6's second half had exactly zero.
        check("messages sent in the FIRST half", first > 0, f"{first}")
        check("messages sent in the SECOND half (was 0 for 11 min in run1_v6)",
              second > 0, f"{second}")

        # ── [3] ATTACK_MODE='random' actually varies the class ──────────────
        print("\n[3] ATTACK_MODE='random' reaches more than one class")
        a = build_attacker(mod)
        # H.34: _start_new_campaign reads ATTACK_MODE_RANDOM / ATTACK_MODES,
        # which attacker.py derives from ATTACK_MODE at import. Setting
        # ATTACK_MODE alone no longer changes behaviour, so set the derived
        # values — a test that patched only the raw env string would silently
        # exercise whatever the module happened to import with.
        orig_mode = (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES)
        mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES = "random", True, []
        try:
            asyncio.run(run_loop(a, 2.5, mod))
        finally:
            (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM,
             mod.ATTACK_MODES) = orig_mode
        distinct = set(a._generator.campaigns)
        check("more than one attack class was replayed", len(distinct) > 1,
              f"{sorted(distinct)}")
        check("every class is a real NextGen class name",
              all(c in mod.ATTACK_CLASS_NAMES for c in distinct),
              f"{sorted(distinct)}")

        # ── [4] A pinned ATTACK_MODE stays pinned ───────────────────────────
        print("\n[4] A pinned ATTACK_MODE is still honoured every campaign")
        pinned = mod.ATTACK_CLASS_NAMES[0]
        a = build_attacker(mod)
        orig_mode = (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES)
        mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES = pinned, False, [pinned]
        try:
            asyncio.run(run_loop(a, 1.5, mod))
        finally:
            (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM,
             mod.ATTACK_MODES) = orig_mode
        check("cycling still happens when pinned",
              len(a._generator.campaigns) > 1, f"{len(a._generator.campaigns)}")
        check("every campaign used the pinned class",
              set(a._generator.campaigns) == {pinned},
              f"{set(a._generator.campaigns)}")

        # ── [5] The idle gap is real, not skipped ───────────────────────────
        print("\n[5] Idle gaps between campaigns are still observed")
        a = build_attacker(mod)
        a._messages_remaining = 0
        a._idle_until = 0.0
        a._start_idle()
        import time as _t
        gap = a._idle_until - _t.time()
        check("first exhaustion idles rather than starting immediately",
              mod.IDLE_MIN_S * 0.9 <= gap <= mod.IDLE_MAX_S * 1.1, f"{gap:.3f}s")
        check("idle does NOT refill the message counter (that is the next "
              "campaign's job)", a._messages_remaining == 0)
        check("campaign counter advanced", a._campaigns_run == 1,
              f"{a._campaigns_run}")

        # ── [6] The end-of-campaign cycle is a TWO-state machine ────────────
        print("\n[6] Exhausted -> idle -> next campaign, and back")
        a = build_attacker(mod)
        check("starts in the 'not yet idled' half",
              a._idled_since_campaign is False)
        a._start_idle()
        a._idled_since_campaign = True
        before = len(a._generator.campaigns)
        a._start_new_campaign()
        check("a campaign starts once an idle window has elapsed",
              len(a._generator.campaigns) == before + 1)
        check("...and it refills the message counter",
              a._messages_remaining >= mod.CAMPAIGN_MIN_MESSAGES,
              f"{a._messages_remaining}")
        check("...and RE-ARMS the idle half, so this campaign gets a gap too",
              a._idled_since_campaign is False)

        # ── [7] EVERY campaign is followed by its own idle gap ──────────────
        # H.26.7 regression. The first version of this fix used
        # `if self._idle_until:` as the discriminator; _idle_until is never
        # reset, so after the first idle every campaign ran back-to-back with
        # no gap. run1_v7 showed 7 'Starting' against 1 'ended'.
        #
        # Section [5] only checked the FIRST idle, and [1]-[4] only counted
        # campaigns — none of them could see this. Counting gaps is what
        # distinguishes "cycling" from "cycling correctly".
        print("\n[7] Idle gaps separate EVERY pair of campaigns")
        a = build_attacker(mod)
        asyncio.run(run_loop(a, 3.0, mod))
        n_camp = len(a._generator.campaigns)
        check("several campaigns ran", n_camp >= 3, f"{n_camp}")
        check("one idle per completed campaign (was 1 total in run1_v7)",
              a._campaigns_run >= n_camp - 1,
              f"{a._campaigns_run} idles / {n_camp} campaigns")
        times = a._generator.campaign_times
        gaps = [times[i] - times[i - 1] for i in range(1, len(times))]
        # Each gap = campaign send time (~0, the fake generator has no delay)
        # + the idle window + up to 1 s of idle-poll granularity.
        floor_gap = mod.IDLE_MIN_S
        bad = [g for g in gaps if g < floor_gap]
        check(f"every gap >= IDLE_MIN_S ({floor_gap}s)", not bad,
              f"{len(bad)} of {len(gaps)} too short: "
              f"{[round(g,3) for g in bad[:5]]}")
        # Randomisation is asserted ONLY when the observed gaps are large
        # enough to show it. The loop polls idle in 1 s steps, so with the
        # compressed 0.05-0.10 s idle windows every gap quantises to exactly
        # 1.0 s and this check was measuring the poll granularity, not the
        # randomness — it failed intermittently under parallel test load.
        # _start_idle()'s use of rng.uniform is covered by section [5].
        resolvable = [g for g in gaps if g > 1.2]
        check("gaps are randomised (only assertable above the 1s poll floor)",
              len(resolvable) < 2
              or len(set(round(g, 3) for g in resolvable)) > 1,
              f"{[round(g,3) for g in resolvable]}")

        # ── [8] H.34 — an explicit class list ROUND-ROBINS ──────────────────
        # Controlled comparisons need the class mix pinned, not just the
        # threshold: TP volume (hence precision) depends heavily on which
        # classes were drawn. Random selection over a 2-class subset can give
        # 8-of-one/1-of-the-other and silently unbalance the very comparison it
        # was meant to control, so an explicit list cycles deterministically.
        print("\n[8] An explicit ATTACK_MODE list cycles deterministically")
        pair = [mod.ATTACK_CLASS_NAMES[0], mod.ATTACK_CLASS_NAMES[1]]
        a = build_attacker(mod)
        orig_mode = (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES)
        mod.ATTACK_MODE = ",".join(pair)
        mod.ATTACK_MODE_RANDOM, mod.ATTACK_MODES = False, list(pair)
        try:
            asyncio.run(run_loop(a, 4.5, mod))
        finally:
            (mod.ATTACK_MODE, mod.ATTACK_MODE_RANDOM,
             mod.ATTACK_MODES) = orig_mode
        seq = a._generator.campaigns
        check("both pinned classes ran", set(seq) == set(pair), f"{set(seq)}")
        check("strict alternation, not a random draw",
              seq == [pair[i % 2] for i in range(len(seq))], f"{seq}")
        check("balanced to within one campaign",
              abs(seq.count(pair[0]) - seq.count(pair[1])) <= 1,
              f"{seq.count(pair[0])} vs {seq.count(pair[1])}")
        check("no class outside the pinned list",
              not (set(seq) - set(pair)), f"{set(seq) - set(pair)}")

    finally:
        (mod.CAMPAIGN_MIN_MESSAGES, mod.CAMPAIGN_MAX_MESSAGES,
         mod.IDLE_MIN_S, mod.IDLE_MAX_S) = orig
        mod.sign_and_encrypt = real_sign

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
