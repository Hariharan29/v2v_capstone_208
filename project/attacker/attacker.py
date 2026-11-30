"""
attacker.py — Dedicated Attacker Vehicle Container
====================================================
Runs TWO concurrent attack vectors, as per the system design:

  (A) Network / BSM attacks
      _network_attack_loop() — generates malicious BSM messages
      and publishes them to bsm:broadcast.
      Attack mode is driven by a CAMPAIGN state:
        - Each campaign: 100-200 consecutive messages of one attack mode
        - Between campaigns: 15-45 s idle gap (no messages)
        - Interval comes from the real recorded trace (generator.next_interval_s)
      ATTACK_MODE env var pins one real NextGen attack class name, or "random".

      Attack types (all 19 VeReMi classes — see common/class_taxonomy.py):
        dos, dos_random, dos_disruptive, sybil, dos_disruptive_sybil,
        data_replay, data_replay_sybil, grid_sybil, const_pos,
        const_pos_offset, random_pos, random_pos_offset, const_speed,
        const_speed_offset, random_speed, random_speed_offset,
        eventual_stop, delayed_messages, disruptive

  (B) FL poisoning attack
      _fl_poisoning_loop() — connects to the Flower FL server as a
      legitimate-looking client but sends label-flipped + noisy weight
      updates EVERY round, scaled by FL_POISON_STRENGTH (default 1.0):
          w_out = w_global + strength * (w_poisoned - w_global)
      The old Bernoulli skip returned the global weights UNCHANGED, which made
      abstaining attackers byte-identical and tied the Krum round — it was a
      harness artefact, not stealth (H.71.3 / H.75.4).
      Krum on the server side rejects the poisoned updates.

      Enabled via FL_POISON_ENABLED=true (default true).

This container does NOT run an IDS — it is a pure attacker.

Owner: Attacker module
"""

from __future__ import annotations
import asyncio
import json
import logging
import os
import sys
import time
from typing import Optional

import numpy as np
import redis.asyncio as aioredis

# ── Path setup so container can find common/ ──────────────────────────────────
sys.path.insert(0, "/app")
sys.path.insert(0, "/app/common")

from common.message_schema import BSM_CHANNEL
from common.redis_channels  import BSM_CHANNEL as _BSM_CHANNEL_CHECK  # alias verify
from generator               import (AttackerGenerator, ATTACK_CLASS_NAMES,
                                     parse_attack_modes)
from fl_poisoning            import FLPoisoningClient, start_fl_poisoning_client
from crypto_switch           import sign_and_encrypt   # the REAL vehicle-side crypto

# H.66: second line of defence. entrypoint.sh sizes OMP/BLAS before python
# starts; this resizes torch's own intra-op pool, which is what runs the
# poisoning client's local training.
try:
    from common.cpu_budget import configure as _configure_cpu_budget
    _configure_cpu_budget()
except Exception:  # noqa: BLE001  never block startup on a profiler
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("attacker")


# ── Configuration from environment variables ──────────────────────────────────
VEHICLE_ID         = os.environ.get("VEHICLE_ID",        "attacker_01")
# ATTACK_MODE accepts three shapes (H.34):
#   "random"              uniform over all 15 classes, with replacement
#   "classA"              pinned to one class, every campaign
#   "classA,classB,..."   ROUND-ROBIN over the listed classes, in order
#
# The list form exists for controlled comparisons: pinning threshold AND class
# mix is the only way to attribute a difference between two runs to the model.
# Round-robin rather than random over the subset, because random selection over
# two classes can produce 8-of-one/1-of-the-other and silently unbalance the
# comparison it was meant to control.
ATTACK_MODE        = os.environ.get("ATTACK_MODE",       "random")
ATTACK_MODE_RANDOM = ATTACK_MODE.strip().lower() == "random"
# H.45: parsed by generator.parse_attack_modes, the SHARED definition. This
# file used to split-and-strip here while generator.py compared the whole raw
# string against the class list — two parsers for one env var. A valid list
# passed here and then killed the container inside the generator before any
# campaign ran. One parser now, imported by both.
#
# Still validated at IMPORT so a bad value fails immediately with the full
# valid list, rather than at the first campaign from deep inside the generator.
ATTACK_MODES       = ([] if ATTACK_MODE_RANDOM
                      else parse_attack_modes(ATTACK_MODE))
REDIS_HOST         = os.environ.get("REDIS_HOST",        "redis")
REDIS_PORT         = int(os.environ.get("REDIS_PORT",    "6379"))
FL_SERVER_HOST     = os.environ.get("FL_SERVER_HOST",    "fl_server")
FL_SERVER_PORT     = int(os.environ.get("FL_SERVER_PORT","8080"))
MODEL_DIR          = os.environ.get("MODEL_DIR",         "/app/model")
ATTACKER_INTERVAL_S = float(os.environ.get("ATTACKER_INTERVAL_S", "1.0"))  # fallback interval
FL_POISON_ENABLED  = os.environ.get("FL_POISON_ENABLED", "true").lower() == "true"
# Delay before FL poisoning loop connects (let benign vehicles connect first)
FL_POISON_DELAY_S  = float(os.environ.get("FL_POISON_DELAY_S", "30"))
# How many synthetic windows to send per FL round
FL_POISON_N_FAKE   = int(os.environ.get("FL_POISON_N_FAKE", "300"))
# ── Attack MAGNITUDE, the stealth axis (H.75.4) ───────────────────────────────
# w_out = w_global + strength * (w_poisoned - w_global). 1.0 is the un-scaled
# attack and reproduces every pre-H.75 result exactly. Range (0, 1]; 0 is
# refused, because it reproduces the byte-identical no-op that made every Krum
# figure before run D a measurement of the harness (BUILD_PLAN H.71.3).
FL_POISON_STRENGTH = float(os.environ.get("FL_POISON_STRENGTH", "1.0"))

# FL_POISON_COORDINATION_SEED (H.78) — the colluding attack.
# Absent/empty (the default) = INDEPENDENT poisoners, which is every result up
# to and including H.77. An integer makes every attacker sharing it submit a
# BYTE-IDENTICAL update: pairwise distance 0, the tightest cluster obtainable,
# and the one case Single-Krum loses by construction (H.75.5).
#
# Read with `or` rather than a two-argument get: compose renders an unset
# passthrough as an EMPTY STRING, and `os.environ.get(NAME, default)` applies
# its default only when the name is ABSENT. That exact mistake shipped in
# REPLAY_SUBSET and killed every vehicle at generator construction while the
# whole test suite passed (H.75.10).
_COORD_SEED_RAW = (os.environ.get("FL_POISON_COORDINATION_SEED") or "").strip()
FL_POISON_COORDINATION_SEED = int(_COORD_SEED_RAW) if _COORD_SEED_RAW else None

# FL_POISON_ROUND_PROBABILITY is RETIRED (H.75.4). It is still READ, and the
# attacker REFUSES TO START if it is set to anything but 1.0 — a setting that
# quietly stops doing what its name says is the failure mode this project has
# recorded twelve times, so an old command line must fail loudly rather than
# drift. run D's invocation (=1.0) still works unchanged.
_RETIRED_ROUND_PROB = os.environ.get("FL_POISON_ROUND_PROBABILITY")
if _RETIRED_ROUND_PROB is not None and _RETIRED_ROUND_PROB.strip() not in ("", "1.0", "1"):
    raise SystemExit(
        f"FATAL: FL_POISON_ROUND_PROBABILITY={_RETIRED_ROUND_PROB!r} is RETIRED (H.75.4).\n"
        f"  The Bernoulli skip branch returned the global model UNCHANGED, which made\n"
        f"  every abstaining attacker byte-identical and tied the Krum round. It was\n"
        f"  never a model of stealth. The stealth axis is now FL_POISON_STRENGTH, the\n"
        f"  attack MAGNITUDE, in (0, 1].\n"
        f"  Set FL_POISON_STRENGTH={_RETIRED_ROUND_PROB} for a weaker attack, or unset\n"
        f"  FL_POISON_ROUND_PROBABILITY entirely. Only 1.0 is still accepted, and it\n"
        f"  means what it always meant: poison every round."
    )

# ── Campaign parameters ───────────────────────────────────────────────────────
# H.117: registered so a run's campaign shape is recorded with the run. Every
# per-class detection rate in FINDINGS is measured against campaigns like these.
CAMPAIGN_MIN_MESSAGES = int(os.environ.get("ATTACK_CAMPAIGN_MIN_MESSAGES", "100"))
CAMPAIGN_MAX_MESSAGES = int(os.environ.get("ATTACK_CAMPAIGN_MAX_MESSAGES", "200"))
IDLE_MIN_S            = float(os.environ.get("ATTACK_IDLE_MIN_S", "15.0"))
IDLE_MAX_S            = float(os.environ.get("ATTACK_IDLE_MAX_S", "45.0"))


# ─────────────────────────────────────────────────────────────────────────────
# Attacker class
# ─────────────────────────────────────────────────────────────────────────────
class Attacker:
    def __init__(self):
        self.vehicle_id = VEHICLE_ID
        self._redis:         Optional[aioredis.Redis]     = None
        self._generator:     Optional[AttackerGenerator]  = None
        self._poison_client: Optional[FLPoisoningClient]  = None
        self._current_mode = "normal"   # passed to crypto_switch.sign_and_encrypt

        # ── Campaign state ────────────────────────────────────────────────────
        self._rng                          = np.random.default_rng(
            seed=abs(hash(VEHICLE_ID)) % (2**31)
        )
        self._campaign_mode:               Optional[str]   = None
        self._messages_remaining:          int             = 0
        self._idle_until:                  float           = 0.0   # POSIX timestamp
        self._campaigns_run:               int             = 0
        # Which half of the end-of-campaign cycle we are in (H.26.7):
        #   False -> the campaign just ran out; idle next
        #   True  -> the idle window has elapsed; start the next campaign
        # Reset to False by _start_new_campaign(), so EVERY campaign is
        # followed by its own idle gap.
        self._idled_since_campaign:        bool            = False

        logger.info(
            f"[{self.vehicle_id}] Attacker initialised. "
            f"attack_mode={ATTACK_MODE!r} "
            f"({'random over all ' + str(len(ATTACK_CLASS_NAMES)) if ATTACK_MODE_RANDOM else 'round-robin over ' + str(len(ATTACK_MODES))} class(es)) "
            f"fallback_interval={ATTACKER_INTERVAL_S}s "
            f"fl_poison={FL_POISON_ENABLED} "
            f"poison_strength={FL_POISON_STRENGTH:.4f} "
            f"poison_coordination={'seed=%d' % FL_POISON_COORDINATION_SEED if FL_POISON_COORDINATION_SEED is not None else 'INDEPENDENT'}"
        )

    async def start(self):
        """Connect to Redis, optionally load model, then run all attack loops concurrently."""
        # ── Redis ─────────────────────────────────────────────────────────────
        self._redis = aioredis.Redis(
            host=REDIS_HOST, port=REDIS_PORT,
            decode_responses=True, socket_timeout=5,
        )
        await self._redis.ping()
        logger.info(f"[{self.vehicle_id}] Redis connected at {REDIS_HOST}:{REDIS_PORT}")

        # ── BSM generator ─────────────────────────────────────────────────────
        self._generator = AttackerGenerator(
            vehicle_id  = self.vehicle_id,
            attack_mode = None,   # always None — attacker.py drives mode via campaigns
        )

        # ── FL poisoning model (load only if FL poisoning is enabled) ─────────
        # BUILD_PLAN.md Part D / Decision D1 (Phase 11): the federated model is
        # the Stage 2 PyTorch TCN, not the retired Keras model. The attacker
        # constructs the SAME architecture the honest clients use and seeds it
        # from the shipped centrally-trained baseline, so its poisoned update
        # has identical shapes to theirs — otherwise Krum would reject it for
        # being malformed rather than for being poisoned, which is a much
        # weaker (and misleading) result.
        if FL_POISON_ENABLED:
            import torch
            from pathlib import Path
            from common.model_tcn import TCNClassifier
            from common.class_taxonomy import STAGE2_CLASS_NAMES
            from common.constants import (
                NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS, DRIVERS_PROFILE_TO_CODE,
            )

            baselines = sorted(Path(MODEL_DIR).glob("stage2_tcn_*.pt"))
            if baselines:
                logger.info(
                    f"[{self.vehicle_id}] Loading Stage 2 TCN for FL poisoning from {baselines[0]}"
                )
                fl_model = TCNClassifier(
                    n_numeric_features=len(NUMERIC_FEATURE_COLS),
                    n_classes=len(STAGE2_CLASS_NAMES),
                    cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * len(CATEGORICAL_FEATURE_COLS),
                    # Must match gbt-tcn_v1.ipynb's training cell — see
                    # vehicle/ids_inference.py for the same note.
                    channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
                )
                fl_model.load_state_dict(torch.load(str(baselines[0]), map_location="cpu"))
                vehicle_id_int = int("".join(filter(str.isdigit, self.vehicle_id)) or "99")
                self._poison_client = FLPoisoningClient(
                    model               = fl_model,
                    vehicle_id          = vehicle_id_int,
                    n_fake              = FL_POISON_N_FAKE,
                    poison_strength     = FL_POISON_STRENGTH,
                    coordination_seed   = FL_POISON_COORDINATION_SEED,
                )
            else:
                logger.warning(
                    f"[{self.vehicle_id}] No stage2_tcn_*.pt found in {MODEL_DIR} — "
                    f"FL poisoning DISABLED"
                )

        # ── Launch attack loops ───────────────────────────────────────────────
        tasks = [
            asyncio.create_task(self._network_attack_loop(), name="network_attack"),
        ]
        if FL_POISON_ENABLED and self._poison_client is not None:
            tasks.append(
                asyncio.create_task(self._fl_poisoning_loop(), name="fl_poisoning")
            )

        logger.info(
            f"[{self.vehicle_id}] Attack loops started: "
            + ", ".join(t.get_name() for t in tasks)
        )
        await asyncio.gather(*tasks)

    # ── Campaign management ───────────────────────────────────────────────────
    def _start_new_campaign(self) -> None:
        """Pick a new attack mode and campaign length. Log at WARNING level."""
        # BUILD_PLAN.md Part D / Phase 10 item 6: modes are now the REAL
        # NextGen attack class names (which are also the attack-subset
        # suffixes the generator replays from), not the retired invented
        # NETWORK_ATTACK_MODES strings.
        # H.34 — two selection policies, deliberately different:
        #
        #   ATTACK_MODE="random"   uniform random over all 15 classes, WITH
        #                          REPLACEMENT, drawn fresh each campaign. No
        #                          cycle, no coverage guarantee: run1_v9 drew 7
        #                          distinct classes in 9 campaigns with
        #                          dataReplay appearing three times.
        #   explicit list          ROUND-ROBIN in the order given. Deterministic
        #                          and balanced, which is what a controlled
        #                          comparison needs — random selection over two
        #                          classes can easily give 8 of one and 1 of the
        #                          other and quietly ruin the comparison.
        #
        # A single pinned class is just a round-robin of length 1, so this is
        # backward compatible with ATTACK_MODE="<oneClass>".
        if ATTACK_MODE_RANDOM:
            mode = str(self._rng.choice(ATTACK_CLASS_NAMES))
        else:
            mode = ATTACK_MODES[self._campaigns_run % len(ATTACK_MODES)]

        n_messages = int(self._rng.integers(CAMPAIGN_MIN_MESSAGES, CAMPAIGN_MAX_MESSAGES + 1))

        self._campaign_mode      = mode
        self._messages_remaining = n_messages
        # Re-arm the idle half of the cycle (H.26.7): this campaign must get
        # its own gap when it runs out.
        self._idled_since_campaign = False
        self._generator.start_campaign(mode)

        logger.warning(
            f"[{self.vehicle_id}] [Campaign] Starting REAL '{mode}' replay for "
            f"{n_messages} messages (cadence comes from the recorded data — see "
            f"generator.next_interval_s)"
        )

    def _start_idle(self) -> None:
        """Enter idle gap between campaigns."""
        idle_s = float(self._rng.uniform(IDLE_MIN_S, IDLE_MAX_S))
        self._idle_until = time.time() + idle_s
        self._campaigns_run += 1
        logger.info(
            f"[{self.vehicle_id}] [Campaign] Campaign {self._campaigns_run} ended "
            f"— idle for {idle_s:.1f}s, then the next campaign starts"
        )

    # ── Loop A: Network / BSM attacks ─────────────────────────────────────────
    async def _network_attack_loop(self):
        """
        Campaign-based BSM attack loop.
        - Runs sustained campaigns of 100-200 messages of one mode.
        - Between campaigns: idle for 15-45 s (no messages sent).
        - Sleep interval per iteration is the REAL recorded inter-message
          gap of the trace being replayed (generator.next_interval_s).
        - Polls in 1 s increments during idle to stay responsive to shutdown.
        """
        logger.info(f"[{self.vehicle_id}] Network attack loop started (campaign mode)")
        # Kick off the first campaign immediately
        self._start_new_campaign()

        while True:
            # ── Idle phase ────────────────────────────────────────────────────
            now = time.time()
            if now < self._idle_until:
                await asyncio.sleep(1.0)   # poll in 1s increments
                continue

            # ── Campaign exhausted → idle, then START THE NEXT ONE ────────────
            # H.26. This block used to call _start_idle() unconditionally:
            #
            #     if self._messages_remaining <= 0:
            #         self._start_idle()
            #         continue
            #
            # When the idle window expired, _messages_remaining was STILL 0, so
            # it idled again. And again. _start_new_campaign() was only ever
            # called once, above the loop, so the attacker sent exactly ONE
            # campaign per container lifetime and then went silent forever.
            #
            # Confirmed across every run captured to date — 'Campaign] Starting'
            # appears once in each, against up to 22 'Campaign ended' lines
            # (run1_v6, 2026-08-06: 1 start, 22 ends, attacker silent for the
            # last 11.1 of 16.2 minutes). Every attack-detection number this
            # project has produced came from a single ~3-minute burst, and
            # ATTACK_MODE="random" never got past its first class.
            #
            # H.26.7 — the first fix used `if self._idle_until:` as the
            # discriminator. That was wrong in the other direction: _idle_until
            # is never reset to 0, so after the FIRST idle every subsequent
            # exhaustion took the _start_new_campaign() branch and the 15-45 s
            # gap between campaigns disappeared. run1_v7 shows it plainly —
            # 7 `Starting` against 1 `ended`, campaigns running back to back.
            #
            # The state needed is "have we idled since the current campaign
            # ended", which is a two-state cycle and needs its own flag:
            #
            #   exhausted, not yet idled -> idle
            #   idle elapsed             -> next campaign (clears the flag)
            if self._messages_remaining <= 0:
                if not self._idled_since_campaign:
                    self._start_idle()
                    self._idled_since_campaign = True
                else:
                    self._start_new_campaign()   # clears _idled_since_campaign
                continue   # idle path sleeps 1s per poll iteration

            # ── Active campaign: send one message ─────────────────────────────
            try:
                msg     = self._generator.generate(mode=self._campaign_mode)
                payload = sign_and_encrypt(msg.__dict__, mode=self._current_mode)
                await self._redis.publish(BSM_CHANNEL, json.dumps(payload))
                self._messages_remaining -= 1
                logger.debug(
                    f"[{self.vehicle_id}] Attack BSM published → "
                    f"mode={self._campaign_mode} remaining={self._messages_remaining} "
                    f"sender={msg.sender_id} label={msg.label}"
                )
            except Exception as e:
                logger.error(f"[{self.vehicle_id}] Network attack error: {e}")

            # Real recorded inter-message cadence (scaled by
            # REPLAY_SPEED_MULTIPLIER), replacing the hardcoded per-mode
            # ATTACK_MODE_INTERVALS table. A real dosAttack trace is already a
            # flood in the data itself.
            await asyncio.sleep(self._generator.next_interval_s)

    # ── Loop B: FL Poisoning ──────────────────────────────────────────────────
    async def _fl_poisoning_loop(self):
        """
        Wait for benign vehicles to start connecting, then connect to the
        FL server and participate in every session, poisoning EVERY round at
        magnitude FL_POISON_STRENGTH (H.75.4). Reconnects both
        on connection failure AND on a clean session end (BUILD_PLAN.md
        Phase 7: the FL server now runs indefinitely across chained,
        checkpointed sessions rather than a fixed NUM_ROUNDS-then-exit run —
        a clean return from start_fl_poisoning_client means "this session's
        rounds are done", not "the server is finished forever". The
        pre-Phase-7 version of this loop `break`d on clean completion, which
        would have silently stopped poisoning after the very first session.
        """
        logger.info(
            f"[{self.vehicle_id}] FL poisoning loop started — "
            f"waiting {FL_POISON_DELAY_S}s before connecting "
            f"(poison_strength={FL_POISON_STRENGTH:.4f})"
        )

        await asyncio.sleep(FL_POISON_DELAY_S)

        server_address = f"{FL_SERVER_HOST}:{FL_SERVER_PORT}"
        retry_delay    = 10.0

        while True:
            logger.warning(
                f"[{self.vehicle_id}] Connecting to FL server at "
                f"{server_address} (poisoning every round, strength={FL_POISON_STRENGTH:.4f})"
            )
            try:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    start_fl_poisoning_client,
                    server_address,
                    self._poison_client,
                )
                logger.info(
                    f"[{self.vehicle_id}] FL poisoning session ended (server "
                    f"checkpointed) — reconnecting"
                )
            except Exception as e:
                logger.error(
                    f"[{self.vehicle_id}] FL poisoning session failed: {e} — "
                    f"retrying in {retry_delay}s"
                )
                await asyncio.sleep(retry_delay)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────
async def main():
    attacker = Attacker()
    await attacker.start()


if __name__ == "__main__":
    asyncio.run(main())
