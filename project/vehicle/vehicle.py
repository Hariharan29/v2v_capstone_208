"""
vehicle.py — Benign Vehicle Container Logic (BUILD_PLAN.md Part D / Phase 10
item 5)
============================================================================
Every container running this file is a BENIGN vehicle.
Attacker logic has been fully separated into attacker/attacker.py.

Four concurrent asyncio loops:
  1. _generation_loop()  — replay this vehicle's real recorded trajectory
                           (vehicle/generator.py's ReplayGenerator), publish
                           to bsm:broadcast at real (or speed-multiplied) cadence
  2. _reception_loop()   — subscribe to channels, run the Stage 1/Stage 2
                           IDS cascade on incoming BSMs
  3. _fl_client_loop()   — persistent Flower connection (BUILD_PLAN.md Phase 7)
  4. run_epoch_beacon_loop() — periodic FALCON-512 identity endorsement (Phase 8b)

BUILD_PLAN.md Part D / Phase 10 migration notes:
  - IDS is now the two-stage GBT+TCN cascade (vehicle/ids_inference.py),
    not a single Keras model — no model is loaded directly here anymore.
  - Generation replays REAL recorded VeReMi NextGen data (item 6) instead of
    synthesizing it — see generator.py's own docstring for why and how.
  - A receiving vehicle must fill in its OWN current state (receiver_*
    fields) on every incoming BSMMessage before running IDS inference — see
    common/message_schema.py's docstring on why those fields aren't part of
    the wire payload. That state comes from this vehicle's OWN generator
    (whatever it most recently replayed for itself), via
    ReplayGenerator.current_state.
  - (Phase 11, DONE) Continual-learning buffering is wired: every window
    Stage 2 confidently names is buffered as a (WINDOW_SIZE x N_FEATURES,
    subtype) pair for the federated Stage 2 model to train on. Only ONE
    buffer exists now — the benign buffer was dropped, since Stage 2's label
    space has no Benign class. See replay_buffer.py for that reasoning and
    for the pseudo-label mitigations (confidence gate, per-class cap,
    distribution logging) Decision D1 requires.

Key boundaries:
  - vehicle.py builds training data; client.py executes the FL round
  - fedprox_mu is NOT hardcoded here — it is read from server fit_config
  - crypto_switch.py hooks are already wired (Phase 8/8b)
  - AttackLogger writes detection events to /app/logs/attacks.jsonl

Owner: Member A
"""

from __future__ import annotations
import asyncio
import json
import logging
import os
import sys
import time
from typing import Optional

import redis.asyncio as aioredis

# ── Path setup so container can find common/ ─────────────────────────────────
sys.path.insert(0, "/app")
sys.path.insert(0, "/app/common")

from common.message_schema import (
    BSMMessage,
    ModeAlertEvent,
    BSM_CHANNEL,
    ALERT_CHANNEL,
    NORMAL_CHANNEL,
    EPOCH_BEACON_CHANNEL,
    WINDOW_SIZE,
)
from common.constants import REPLAY_BUFFER_ATTACK_MAX, SECURE_MODE_MIN_INTERVAL_S
from common.class_taxonomy import STAGE2_CLASS_NAMES
from common import channel_model
import rx_profile

import ids_inference
from generator           import ReplayGenerator
from ids_inference        import IDSInferenceEngine
from network_controller   import LocalNetworkController
from crypto_switch        import (
    sign_and_encrypt,
    # verify_and_decrypt (the no-identity variant) is deliberately NOT
    # imported: H.84 moved the last caller — the alert path — onto the
    # identity-aware variant, and re-importing it invites the same gap back.
    verify_and_decrypt_with_identity,
    verify_and_decrypt_full,
    extract_sig_pub,
    beacon_identity_binding,
    MODE_SECURE,
)
from replay_buffer        import ReplayBuffer
from continual_trainer    import ContinualTrainer
from attack_logger        import AttackLogger

# ──────────────────────  Import Flower client ──────────────────────
from client import IDSFlowerClient, start_fl_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("vehicle")

# H.66: second line of defence — torch's own intra-op pool can still be
# resized after import, and fl_server has no entrypoint at all.
try:
    from common.cpu_budget import configure as _configure_cpu_budget
    _configure_cpu_budget()
except Exception:  # noqa: BLE001  never block startup on a profiler
    pass

logger.info("[vehicle] two-stage GBT+TCN cascade (ids_inference.py)")


# ── Configuration from environment variables ──────────────────────────────────
VEHICLE_ID              = os.environ.get("VEHICLE_ID",             "vehicle_00")
REDIS_HOST              = os.environ.get("REDIS_HOST",             "redis")
REDIS_PORT              = int(os.environ.get("REDIS_PORT",         "6379"))
FL_SERVER_HOST          = os.environ.get("FL_SERVER_HOST",         "fl_server")
FL_SERVER_PORT          = int(os.environ.get("FL_SERVER_PORT",     "8080"))
MODEL_DIR               = os.environ.get("MODEL_DIR",              "/app/model")
# H.112. Default "1" = the shipped behaviour, unchanged. See runtime_config.
CONTINUAL_TRAINING_ENABLED = os.environ.get("CONTINUAL_TRAINING_ENABLED", "1") \
    not in ("0", "", "false", "False")
# H.117 — the rehearsal anchor. Default ON: it is the fix for the output-space
# collapse measured in FINDINGS 31.8/31.9, so runs before and after this change
# are NOT comparable on naming, and that discontinuity is deliberate.
CONTINUAL_ANCHOR_ENABLED = os.environ.get("CONTINUAL_ANCHOR_ENABLED", "1") \
    not in ("0", "", "false", "False")
CONTINUAL_ANCHOR_RATIO = float(os.environ.get("CONTINUAL_ANCHOR_RATIO", "1.0"))
# `or`-form, not the two-argument get: a compose passthrough renders an unset
# variable as the EMPTY STRING, and the two-argument form would hand that empty
# string on as if it were a real path (H.75.10).
CONTINUAL_ANCHOR_PATH = os.environ.get("CONTINUAL_ANCHOR_PATH") or ""
# H.117: the ring-buffer capacity was reachable only by editing constants.py
# and rebuilding. The literal below must equal constants.REPLAY_BUFFER_ATTACK_MAX
# — test_phase50 asserts it, because a literal is what the registry drift check
# can actually read.
REPLAY_BUFFER_ATTACK_MAX_ENV = int(
    os.environ.get("REPLAY_BUFFER_ATTACK_MAX", "1000"))

# ── Blacklist accumulation (BUILD_PLAN H.47) ─────────────────────────────────
# A sender must be flagged BLACKLIST_MIN_DETECTIONS times within
# BLACKLIST_WINDOW_S seconds before it is blacklisted, alerted on, and used to
# escalate crypto mode.
#
# WHY. One confident verdict used to be enough, so a SINGLE false positive
# blacklisted a benign neighbour and flipped this vehicle's crypto mode.
# Measured blacklist precision: 0.118 (run1_v11), 0.212 (run1_v12) — i.e. 4 out
# of 5 escalations were provoked by benign traffic.
#
# The defaults are derived from the runs, not guessed. In run1_v12 the ATTACKER
# produced 30-35 detections per receiver within any 5 s window, while isolated
# false positives arrive in ones and twos, so a 3-in-10s rule costs the
# attacker nothing (it clears the bar an order of magnitude over) and removes
# the sporadic FPs. It does NOT remove clustered FPs — see H.47.2, where the
# real cause turns out to be receiver-specific.
#
# Set BLACKLIST_MIN_DETECTIONS=1 to restore the old single-verdict behaviour.
BLACKLIST_MIN_DETECTIONS = int(os.environ.get("BLACKLIST_MIN_DETECTIONS", "3"))
BLACKLIST_WINDOW_S       = float(os.environ.get("BLACKLIST_WINDOW_S",     "10"))
# Self-diagnostic. If ONE receiver blacklists this many distinct senders, the
# receiver is the outlier, not the fleet: measured across three runs, a single
# receiver produced 56-89% of all false positives (H.47.2).
BLACKLIST_FANOUT_WARN    = int(os.environ.get("BLACKLIST_FANOUT_WARN",    "3"))


# ─────────────────────────────────────────────────────────────────────────────
# Main Vehicle Class
# ─────────────────────────────────────────────────────────────────────────────
class Vehicle:
    def __init__(self):
        self.vehicle_id  = VEHICLE_ID
        self._redis:      Optional[aioredis.Redis]         = None
        self._controller: Optional[LocalNetworkController] = None
        self._ids:        Optional[IDSInferenceEngine]     = None
        self._generator:  Optional[ReplayGenerator]         = None

        # ── Replay buffer (continual learning, Stage 2 only) ──────────────────
        # BUILD_PLAN.md Part D / Decision D1 item 5 (Phase 11): stores WINDOWS
        # (WINDOW_SIZE x N_FEATURES) plus Stage 2's predicted subtype, and
        # there is only ONE buffer now — the benign buffer was dropped because
        # Stage 2's label space has no Benign class to train against. See
        # replay_buffer.py's docstring for the full reasoning and for the
        # pseudo-label mitigations it enforces.
        self._attack_buffer = ReplayBuffer(
            max_size = REPLAY_BUFFER_ATTACK_MAX_ENV,
            name     = "attack",
        )

        # ── Continual training helper ──────────────────────────────────────────
        # None when disabled, so every use site must handle its absence rather
        # than a silently no-op trainer that still looks like it is running.
        if CONTINUAL_TRAINING_ENABLED:
            self._trainer = ContinualTrainer(
                window_size    = WINDOW_SIZE,
                anchor_enabled = CONTINUAL_ANCHOR_ENABLED,
                anchor_ratio   = CONTINUAL_ANCHOR_RATIO,
                anchor_path    = CONTINUAL_ANCHOR_PATH,
                model_dir      = MODEL_DIR,
            )
        else:
            self._trainer = None
            logger.warning(
                f"[{self.vehicle_id}] CONTINUAL_TRAINING_ENABLED=0 — Stage 2 "
                f"will NOT be fine-tuned locally; it holds whatever the FL "
                f"server last distributed.")

        # ── Structured attack event logger ────────────────────────────────────
        self._attack_logger = AttackLogger(vehicle_id=self.vehicle_id)

        # H.62: receive-path profiler. Answers whether the event loop's core is
        # BLOCKED (option D helps) or SATURATED (it cannot). Shared with
        # ids_inference so Stage 2's cost lands in the same summary.
        self._rx_profile = rx_profile.get_profile(self.vehicle_id)

        # H.47: recent confident-detection times per sender, for the
        # accumulation gate. Bounded by the pruning in _should_blacklist, so a
        # long-lived vehicle cannot grow this without limit.
        self._detection_times: dict[str, list[float]] = {}
        self._blacklisted_senders: set[str] = set()

        logger.info(
            f"[{self.vehicle_id}] Initialising benign vehicle | "
            f"Redis={REDIS_HOST}:{REDIS_PORT} | "
            f"FL={FL_SERVER_HOST}:{FL_SERVER_PORT}"
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    async def start(self):
        """Connect to Redis, load the IDS cascade, then run all four loops
        concurrently.

        The FL client loop opens its persistent connection immediately —
        it doesn't wait for any buffer threshold, since the server (not the
        vehicle) now drives round cadence (BUILD_PLAN.md Phase 7).
        """
        # ── Redis connection ──────────────────────────────────────────────────
        self._redis = aioredis.Redis(
            host=REDIS_HOST, port=REDIS_PORT,
            decode_responses=True, socket_timeout=5,
        )
        await self._redis.ping()
        logger.info(f"[{self.vehicle_id}] Redis connected at {REDIS_HOST}:{REDIS_PORT}")

        # ── Network controller ────────────────────────────────────────────────
        self._controller = LocalNetworkController(
            vehicle_id = self.vehicle_id,
            redis_conn = self._redis,
            # timeout_min_s/timeout_max_s left at class defaults (randomized
            # 20-40s, BUILD_PLAN.md Phase 8) — not pinned here.
        )

        # ── Real recorded trajectory replay (Part D item 6) ────────────────────
        self._generator = ReplayGenerator(self.vehicle_id)

        # ── IDS cascade: Stage 1 LightGBM + Stage 2 TCN ────────────────────────
        logger.info(f"[{self.vehicle_id}] Loading IDS cascade from {MODEL_DIR}")
        self._ids = IDSInferenceEngine(
            model_dir            = MODEL_DIR,
            window_size          = WINDOW_SIZE,
            confidence_threshold = 0.5,
        )
        logger.info(f"[{self.vehicle_id}] IDS cascade loaded successfully")

        # ── Start all four loops ──────────────────────────────────────────────
        tasks = [
            asyncio.create_task(self._generation_loop(), name="generation"),
            asyncio.create_task(self._reception_loop(),  name="reception"),
            asyncio.create_task(self._fl_client_loop(),  name="fl_client"),
            asyncio.create_task(self._controller.run_epoch_beacon_loop(), name="epoch_beacon"),
        ]
        logger.info(f"[{self.vehicle_id}] All loops started")
        await asyncio.gather(*tasks)

    # ── Loop 1: Generation ────────────────────────────────────────────────────
    async def _generation_loop(self):
        """
        Replay this vehicle's real recorded trajectory and publish to
        bsm:broadcast, sleeping the REAL recorded inter-message interval
        (scaled by REPLAY_SPEED_MULTIPLIER) between messages rather than a
        fixed rate — see generator.py's ReplayGenerator.
        """
        # H.57: record the channel this run used. A result measured under a
        # different channel is a different result, so it must be in the log.
        logger.info(f"[{self.vehicle_id}] {channel_model.describe()}")
        logger.info(
            f"[{self.vehicle_id}] Generation loop started "
            f"(replaying real recorded data, speed_multiplier={self._generator.speed_multiplier}x)"
        )

        while True:
            cycle_started = time.monotonic()

            # Read the mode ONCE and use it for both the cadence decision and
            # the signing call. Re-reading it would let a mid-cycle mode switch
            # pair a normal-mode interval with a secure-mode signature.
            mode = self._controller.current_mode

            interval_s = self._generator.next_interval_s
            if mode == MODE_SECURE:
                # Deliberate, specified throttle. A FALCON-1024 signature costs
                # ~73 ms on S32G-class silicon; holding the normal 10 Hz there
                # would burn most of a core and stall this event loop.
                interval_s = max(interval_s, SECURE_MODE_MIN_INTERVAL_S)

            try:
                msg = self._generator.generate()
                # Sign OFF the event loop (BUILD_PLAN H.11). sign_and_encrypt()
                # is a synchronous C call: in MODE_SECURE it is a FALCON-1024
                # signature, ~17 ms here and ~73 ms on S32G-class silicon.
                # Called inline it froze this whole vehicle — reception, IDS
                # inference, the FL client and the beacon timer all stall,
                # because asyncio is cooperatively scheduled on one thread.
                # pqcrypto releases the GIL (measured), so a worker thread
                # genuinely runs in parallel rather than just deferring.
                payload = await asyncio.get_running_loop().run_in_executor(
                    None, sign_and_encrypt, msg.__dict__, mode
                )
                await self._redis.publish(BSM_CHANNEL, json.dumps(payload))
                logger.debug(f"[{self.vehicle_id}] BSM published → {BSM_CHANNEL}")
            except Exception as e:
                logger.error(f"[{self.vehicle_id}] Generation error: {e}")

            # Sleep the REMAINDER of the interval, not the whole thing. Signing
            # happens inside the cycle, so sleeping interval_s unconditionally
            # made the true period (sign + interval) — the cadence then drifted
            # with how slow the host's crypto was (BUILD_PLAN H.8.3).
            elapsed = time.monotonic() - cycle_started
            await asyncio.sleep(max(0.0, interval_s - elapsed))

    def _handle_epoch_beacon(self, raw_data: str) -> None:
        """
        Consume a peer's periodic FALCON-512 epoch beacon (BUILD_PLAN H.9.5).

        Until this existed the beacon was WRITE-ONLY: every vehicle published
        one to EPOCH_BEACON_CHANNEL and nobody subscribed, so
        verify_epoch_beacon() was reachable only from tests. The mechanism
        that bounds a future ECDSA break to one epoch was therefore inert at
        runtime. This closes that.

        beacon_identity_binding() returns None unless the FALCON-512
        signature verifies, so an unverified or forged beacon cannot enter the
        identity map.
        """
        try:
            beacon = json.loads(raw_data)
        except (ValueError, TypeError) as e:
            logger.warning(f"[{self.vehicle_id}] Malformed epoch beacon: {e}")
            return

        # Our own beacon carries no information we don't already have.
        if beacon.get("vehicle_id") == self.vehicle_id:
            return

        binding = beacon_identity_binding(beacon)
        if binding is None:
            logger.warning(
                f"[{self.vehicle_id}] Epoch beacon from "
                f"'{beacon.get('vehicle_id')}' FAILED verification — ignoring"
            )
            return

        self._controller.note_beacon_binding(binding)
        logger.debug(
            f"[{self.vehicle_id}] Bound identity keys of "
            f"'{beacon.get('vehicle_id')}' to its FALCON-512 root"
        )

    # ── Loop 2: Reception ─────────────────────────────────────────────────────
    async def _reception_loop(self):
        """
        Subscribe to bsm:broadcast, mode:alert, and mode:normal channels.
        Run IDS inference on every received BSM from OTHER vehicles.
        """
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(
            BSM_CHANNEL, ALERT_CHANNEL, NORMAL_CHANNEL, EPOCH_BEACON_CHANNEL
        )
        logger.info(f"[{self.vehicle_id}] Reception loop subscribed to channels")

        async for raw_msg in pubsub.listen():
            if raw_msg["type"] != "message":
                continue

            channel = raw_msg["channel"]
            data    = raw_msg["data"]

            try:
                if channel == BSM_CHANNEL:
                    await self._handle_bsm(data)
                elif channel == ALERT_CHANNEL:
                    await self._handle_alert(data)
                elif channel == NORMAL_CHANNEL:
                    await self._handle_normal(data)
                elif channel == EPOCH_BEACON_CHANNEL:
                    self._handle_epoch_beacon(data)
            except Exception as e:
                logger.error(
                    f"[{self.vehicle_id}] Reception error on {channel}: {e}"
                )

    def _should_blacklist(self, sender: str) -> bool:
        """True once `sender` has been confidently flagged enough times recently.

        BUILD_PLAN H.47. Records this detection, drops any older than
        BLACKLIST_WINDOW_S, and reports whether the count has reached
        BLACKLIST_MIN_DETECTIONS.

        The point is to separate a SUSTAINED attacker from an isolated false
        positive. Measured in run1_v12: the attacker produced 30-35 detections
        per receiver inside any 5 s window, so a 3-in-10s bar costs it nothing,
        while sporadic false positives never accumulate. Blacklist precision was
        0.118-0.212 before this gate — 4 of 5 escalations came from benign
        traffic, each one flipping the receiver's crypto mode.

        NOT a confidence threshold and not a replacement for one: Stage 1's
        calibrated threshold still decides what counts as a detection. This
        decides what counts as ENOUGH detections to act on the network.
        """
        # Lazily initialised rather than assumed. __init__ sets it, but callers
        # that bypass __init__ (several tests construct Vehicle via __new__ to
        # avoid opening Redis sockets and loading ~300 MB of models) would
        # otherwise hit AttributeError on a path that has nothing to do with
        # what they are testing. Same lesson as H.38's InferenceResult defaults:
        # adding required state breaks every existing construction site.
        if not hasattr(self, "_detection_times"):
            self._detection_times = {}
        now = time.time()
        seen = self._detection_times.setdefault(sender, [])
        seen.append(now)
        # Prune in place; the list can never exceed the detections that fit in
        # one window, so this is the memory bound as well as the time filter.
        cutoff = now - BLACKLIST_WINDOW_S
        while seen and seen[0] < cutoff:
            seen.pop(0)
        return len(seen) >= BLACKLIST_MIN_DETECTIONS

    @property
    def _rxp(self):
        """The receive-path profiler, resolved lazily and tolerantly.

        H.62. Several tests drive `_handle_bsm` on a Vehicle built via
        `__new__`, which never runs `__init__`. Referring to `self._rx_profile`
        directly broke two of them instantly — the same trap H.38/H.47 recorded
        and that `_timing_probe`, `_last_msg_id` and `_numeric_memo` are all
        read defensively to avoid. New required state on a long-lived object is
        never free.
        """
        p = getattr(self, "_rx_profile", None)
        if p is None:
            p = self._rx_profile = rx_profile.get_profile(
                getattr(self, "vehicle_id", VEHICLE_ID))
        return p

    async def _handle_bsm(self, raw_data: str):
        """
        Process a received BSM:
          0. Cheap sig_pub extraction (no verification) — if that identity is
             currently sig_pub-blacklisted (Phase 8b), skip verification
             entirely. Defense-in-depth/efficiency only, not a security
             boundary — see network_controller.py's own docstring.
          1. Decrypt/verify (identity-aware, so sig_pub can be recorded on
             the next blacklist event)
          2. Skip own messages
          3. Fill in THIS vehicle's own current state as the message's
             receiver_* fields (BUILD_PLAN.md Part D item 2 — a sender
             never transmits receiver-side data; the receiver fills it in
             locally from what it already knows about itself)
          4. Run the Stage 1 -> Stage 2 IDS cascade (blacklisted senders are
             NOT skipped here — Section 6.3 fix: blacklisting gates network
             actions only, not IDS intake)
          5. Malicious → first confident detection logs/blacklists/alerts,
             later ones just refresh the blacklist TTL
        """
        payload = json.loads(raw_data)

        # NOTE (regression found in the first real Docker run,
        # docker-logs-2026-08-04): Phase 8b originally SKIPPED verification
        # entirely here for a sig_pub-blacklisted identity, as a cost
        # optimisation. That silently re-broke BUILD_PLAN.md's Section 6.3
        # fix, whose whole point is that "blacklisting gates network actions
        # only, not IDS intake, so the attack replay buffer keeps growing
        # from senders already blacklisted instead of stalling once the first
        # alert fires."
        #
        # Observed consequence: the attacker was detected and blacklisted at
        # its ~2nd message, after which its traffic never reached ingest
        # again, so no sender ever accumulated the WINDOW_SIZE=15 messages
        # Stage 2 needs. Every vehicle finished the run with
        # `total_added: 0` — the replay buffer was permanently empty, so
        # every FL round trained on nothing and Krum scored all clients
        # 0.0000. The efficiency win was not worth disabling the project's
        # entire federated-learning contribution, so intake is no longer
        # gated. The sig_pub blacklist is still maintained and still gates
        # network actions below.
        sig_pub = extract_sig_pub(payload)

        # H.16: use the _full variant so a DOWNGRADED message (peer still in
        # MODE_NORMAL while we are escalated) is still verified, decrypted and
        # fed to the IDS, rather than dropped. H.15 dropped these, and a real
        # run showed the cost: 1,833 discards, per-sender windows stuck at
        # 1/15, and Stage 2 reached 8 times instead of 2,154. The downgrade
        # gates TRUST, not OBSERVATION — same principle as the Section 6.3
        # fix above.
        # H.62: timed. This runs INLINE on the event loop, and whether it or
        # Stage 2 dominates decides whether moving the work to an executor can
        # help at all — see vehicle/rx_profile.py.
        with self._rxp.timer("verify"):
            result = verify_and_decrypt_full(
                payload, mode=self._controller.current_mode)
        if result is None:
            # H.62: counted. A replay/skew rejection arrives here as None, so
            # the discard lands in the SAME summary line as the per-stage cost
            # that produced the backlog — the symptom next to the cause.
            self._rxp.discard()
            logger.warning(f"[{self.vehicle_id}] Crypto verification failed — discarding")
            return
        msg_dict, sig_pub, downgraded = result

        # Ignore own messages
        if msg_dict.get("sender_id") == self.vehicle_id:
            return

        sender = msg_dict.get("sender_id", "unknown")
        already_blacklisted = self._controller.is_blacklisted(sender)

        # Parse BSMMessage, then fill in OUR OWN current state as the
        # receiver_* fields (never transmitted by the sender — see
        # common/message_schema.py's docstring).
        try:
            bsm = BSMMessage(**{k: msg_dict[k] for k in BSMMessage.__dataclass_fields__})
            bsm.rcvTime_ns = float(time.time_ns())
            for field_name, value in self._generator.current_state.items():
                setattr(bsm, field_name, value)
        except Exception as e:
            logger.warning(f"[{self.vehicle_id}] BSM parse error: {e}")
            return

        # ── H.57 (R1b): radio range and packet loss ─────────────────────────
        # Redis pub/sub is a perfect broadcast bus. A real receiver hears a
        # small, changing subset of the fleet, so without this every vehicle
        # sees every other unconditionally — the largest realism gap in the
        # harness. Applied AFTER crypto verification and BEFORE the IDS,
        # because a message the radio never delivered must not reach the
        # detector, must not update that sender's streaming history, and must
        # not be counted as traffic.
        #
        # Disabled by default (V2V_CHANNEL_MODEL=0): enabling it changes every
        # runtime number, which is a deliberate experimental choice rather than
        # something to inherit silently. Read common/channel_model.py before
        # turning the RANGE component on — it gates on the CLAIMED position, so
        # it suppresses position falsification.
        if channel_model.CHANNEL_MODEL_ENABLED:
            own = self._generator.current_state
            dist = channel_model.planar_distance(
                bsm.sender_pos_x, bsm.sender_pos_y,
                own.get("receiver_pos_x"), own.get("receiver_pos_y"),
            )
            if not channel_model.should_receive(dist):
                self._channel_dropped = getattr(self, "_channel_dropped", 0) + 1
                if self._channel_dropped % 200 == 0:
                    logger.info(
                        f"[{self.vehicle_id}] channel: {self._channel_dropped} "
                        f"messages not delivered (range/loss)"
                    )
                return

        # ── IDS inference (Stage 1 -> Stage 2 cascade) ──────────────────────────
        # H.62: also inline on the event loop. `stage2` is timed separately
        # inside the cascade, so `ingest` minus `stage2` is the Stage 1 +
        # feature-engineering cost.
        self._rxp.message()
        with self._rxp.timer("ingest"):
            result = self._ids.ingest(bsm)
        if result is None:
            return

        if result.is_attack_class:
            logger.warning(
                f"[{self.vehicle_id}] ⚠ ATTACK CLASS: sender={sender!r} "
                f"class={result.class_name!r} conf={result.confidence:.3f} "
                f"stage={result.stage} is_confident={result.is_confident} "
                # H.38: appended, so the existing fields keep their positions
                # and every regex written against the old format still matches.
                f"family={result.family!r} family_conf={result.family_confidence:.3f}"
            )

            # ── Buffer the window for Stage 2 continual learning (Phase 11) ──
            # Only when Stage 2 actually ran and named a real subtype: a
            # "unknown" verdict (window not yet full, or a Sybil-style
            # unwindowable sender) has no valid Stage 2 label to train
            # against. The buffer applies its own confidence gate and
            # per-class cap on top of this — see replay_buffer.py.
            if result.stage == "stage1_stage2" and result.class_name in STAGE2_CLASS_NAMES:
                window = self._ids.get_window_array(sender)
                if window is not None:
                    self._attack_buffer.add(
                        window     = window,
                        label      = STAGE2_CLASS_NAMES.index(result.class_name),
                        confidence = result.confidence,
                    )

            # ── Network actions only when confident (avoid false-positive alerts) ──
            if result.is_confident and already_blacklisted:
                # Already blacklisted: just refresh the TTL so it doesn't
                # lapse mid-campaign — do NOT re-log/re-alert on every
                # message, that would spam the alert channel and logs.
                self._controller.refresh_blacklist(sender)
                logger.debug(
                    f"[{self.vehicle_id}] Already-blacklisted sender={sender!r} "
                    f"class={result.class_name!r} (TTL refreshed, no re-alert)"
                )
            elif result.is_confident and not self._should_blacklist(sender):
                # H.47: confident, but not yet CORROBORATED. Logged so the
                # detection is never invisible — this is the tier that used to
                # blacklist immediately, and 4 of 5 such escalations were
                # provoked by benign traffic.
                seen = len(self._detection_times.get(sender, ()))
                logger.info(
                    f"[{self.vehicle_id}] ◦ ATTACK SUSPECTED: sender={sender!r} "
                    f"class={result.class_name!r} conf={result.confidence:.3f} — "
                    f"{seen}/{BLACKLIST_MIN_DETECTIONS} detections within "
                    f"{BLACKLIST_WINDOW_S:.0f}s, no network action yet"
                )
            elif result.is_confident:
                # ── Log the detection event ────────────────────────────────────
                # `downgraded` is recorded (H.16) so post-run analysis can
                # separate detections made on full-tier traffic from those made
                # on weaker-tier traffic accepted during an escalation window.
                #
                # Detection itself is deliberately NOT gated on it. Blacklisting
                # and alerting only ever RAISE this vehicle's security posture,
                # and suppressing them would hand an attacker an easy evasion:
                # send MODE_NORMAL and never be flagged. What `downgraded` must
                # prevent is a weaker-tier message conferring trust — and no
                # path here does that.
                self._attack_logger.log_detection(
                    sender_id    = sender,
                    class_idx    = result.class_idx,
                    class_name   = result.class_name,
                    confidence   = result.confidence,
                    action_taken = ("blacklisted_and_alerted_downgraded_tier"
                                    if downgraded else "blacklisted_and_alerted"),
                    mode_before  = self._controller.current_mode,
                )

                logger.warning(
                    f"[{self.vehicle_id}] ⚠ CONFIRMED MALICIOUS (confident): sender={sender!r} "
                    f"class={result.class_name!r} conf={result.confidence:.3f} — blacklisting"
                )

                # ── Reset sender window, blacklist, propagate alert ────────────
                # H.47 self-diagnostic. A receiver that blacklists many DISTINCT
                # senders is more likely to be the outlier than the fleet: in
                # run1_v12 one receiver produced 89% of all false positives, and
                # 56-89% concentration held across three runs. Warn rather than
                # suppress — a genuinely surrounded vehicle is possible, and
                # silently withholding protection would be the worse failure.
                if not hasattr(self, "_blacklisted_senders"):
                    self._blacklisted_senders = set()   # see _should_blacklist
                self._blacklisted_senders.add(sender)
                if len(self._blacklisted_senders) >= BLACKLIST_FANOUT_WARN:
                    logger.warning(
                        f"[{self.vehicle_id}] ⚠ FANOUT: this vehicle has now "
                        f"blacklisted {len(self._blacklisted_senders)} distinct "
                        f"senders {sorted(self._blacklisted_senders)}. Either it "
                        f"is genuinely surrounded, or THIS receiver's own state "
                        f"is driving false positives — check its replay "
                        f"scenario before trusting these verdicts (H.47.2)."
                    )
                self._ids.reset_sender(sender)
                await self._controller.on_malicious_detection(
                    sender_id      = sender,
                    detected_class = result.class_idx,
                    confidence     = result.confidence,
                    sig_pub        = sig_pub,
                )
            else:
                logger.info(
                    f"[{self.vehicle_id}] ℹ LOW-CONFIDENCE ATTACK: sender={sender!r} "
                    f"class={result.class_name!r} conf={result.confidence:.3f} — "
                    f"no network action taken"
                )
        else:
            logger.debug(
                f"[{self.vehicle_id}] ✓ Benign: sender={sender!r} "
                f"conf={result.confidence:.3f}"
            )

    async def _handle_alert(self, raw_data: str):
        """Received a mode:alert from a peer vehicle → switch to secure mode.

        The alert is SIGNED AND ENCRYPTED by network_controller._publish_alert
        (Phase 8), so it must be verified+decrypted before the ModeAlertEvent
        can be read — exactly like a BSM. This was missed in the Phase 8
        crypto work: the handler used to json.loads() the raw payload and hand
        the *encrypted envelope* straight to ModeAlertEvent, which failed with
        "unexpected keyword argument 'mode'" (the envelope's own mode field)
        on every single alert. Found in the first real Docker run
        (docker-logs-2026-08-04): peer alerts NEVER propagated, so the
        decentralised alert-sharing this project's architecture depends on
        was silently dead — every vehicle escalated only on its own detection.
        """
        try:
            payload = json.loads(raw_data)
            # H.84: identity-aware, and blacklist-gated.
            #
            # This path used to call the NO-IDENTITY verify variant, which
            # returns the message but NOT the sender's sig_pub. Two
            # consequences, both found by audit rather than by a run:
            #
            #   1. The sig_pub BLACKLIST NEVER APPLIED HERE. It gates BSM
            #      network actions, but alerts went through ungated — so a
            #      sender this vehicle had already decided was malicious could
            #      still drive its crypto mode. The blacklist exists precisely
            #      to stop trusting that identity, and one path ignored it.
            #   2. `triggered_by` is a SELF-DECLARED FIELD inside the message.
            #      Every vehicle holds the same network keypair (see
            #      generate_network_keys.py), and the threat model is a
            #      LEGITIMATELY PROVISIONED but malicious member, so any fleet
            #      member could forge an alert attributed to any vehicle.
            #
            # Bounded severity, stated so this is not over-claimed: alerts only
            # ever ESCALATE crypto mode, which is the fail-safe direction.
            # The exposure is forced escalation and false attribution —
            # not a detection bypass. It is still wrong, and the fix was
            # already imported in this module and never wired up.
            result = verify_and_decrypt_with_identity(
                payload, mode=self._controller.current_mode)
            if result is None:
                logger.warning(f"[{self.vehicle_id}] Alert failed crypto verification — discarding")
                return
            msg, sig_pub = result
            if self._controller.is_sig_pub_blacklisted(sig_pub):
                # Same gate the BSM path applies. Logged rather than silent:
                # an attacker spamming alerts from a blacklisted identity is
                # itself an observation worth having in the run log.
                logger.warning(
                    f"[{self.vehicle_id}] Alert from a BLACKLISTED sig_pub — "
                    f"ignoring (claimed triggered_by is not authenticated; see H.84)"
                )
                return
            event = ModeAlertEvent.from_json(msg["event_json"])
            if event.triggered_by != self.vehicle_id:
                logger.info(
                    f"[{self.vehicle_id}] Peer alert from {event.triggered_by!r} "
                    f"(class={event.detected_class} conf={event.confidence}) — escalating"
                )
                await self._controller.on_peer_alert(event)
        except Exception as e:
            logger.error(f"[{self.vehicle_id}] Alert parse error: {e}")

    async def _handle_normal(self, raw_data: str):
        """Received a mode:normal revert from a peer (informational)."""
        logger.info(f"[{self.vehicle_id}] Received mode:normal from peer")

    # ── Loop 3: FL client (persistent) ────────────────────────────────────────
    async def _fl_client_loop(self):
        """
        Maintain ONE persistent Flower connection for the vehicle's whole
        lifetime (BUILD_PLAN.md Phase 7).

        Passes the REAL Stage 2 TCN instance (ids_inference.get_stage2_model()
        — the SAME object the local IDS cascade runs inference with, not a
        second copy), so an FL round improves the model this vehicle is
        actually defending itself with. Phase 11 ported client.py to PyTorch,
        so this path is now live rather than structurally-present-but-broken.
        """
        vehicle_id_int = int("".join(filter(str.isdigit, self.vehicle_id)) or "0")
        fl_client = IDSFlowerClient(
            model         = ids_inference.get_stage2_model(),
            data_provider = self._get_training_data,
            vehicle_id    = vehicle_id_int,
        )

        server_address = f"{FL_SERVER_HOST}:{FL_SERVER_PORT}"
        loop           = asyncio.get_event_loop()
        retry_delay_s  = 10.0

        logger.info(f"[{self.vehicle_id}] FL client loop started (persistent connection)")

        while True:
            try:
                await loop.run_in_executor(
                    None,
                    start_fl_client,
                    server_address,
                    fl_client,
                )
                logger.info(
                    f"[{self.vehicle_id}] FL session ended (server checkpointed) "
                    f"— reconnecting"
                )
            except Exception as e:
                logger.error(
                    f"[{self.vehicle_id}] FL connection failed: {e} — "
                    f"retrying in {retry_delay_s}s"
                )
                await asyncio.sleep(retry_delay_s)

    def _get_training_data(self):
        """
        Called by IDSFlowerClient.fit()/evaluate() at the start of every FL
        round — hands over whatever windows are CURRENTLY buffered. May
        return (None, None, None, None) when too few windows have
        accumulated; IDSFlowerClient handles that by returning an
        unchanged-weights update, which is the correct behaviour for a
        vehicle that has not yet seen enough attack traffic.

        The buffer's class distribution is logged every round here — that is
        Decision D1's mitigation (c) for pseudo-label self-training: a local
        model collapsing onto one confidently-wrong class shows up as a
        skewed distribution here rather than silently degrading the
        federated model.
        """
        attack_windows = self._attack_buffer.sample_all()

        if self._trainer is None:
            # CONTINUAL_TRAINING_ENABLED=0. Returning the same shape the
            # too-few-windows case returns means IDSFlowerClient sends an
            # UNCHANGED-weights update, which is what "hold Stage 2 where the
            # server put it" means.
            #
            # CONSEQUENCE, stated because it looks like a defect otherwise:
            # every vehicle then submits byte-identical parameters, so Krum's
            # duplicate collapse (H.75.5) folds them to one vector and rounds
            # go DEGENERATE or TIED. That is the H.71/H.73 abstainer signature
            # and it is EXPECTED here. The FL metrics of such a run carry no
            # Byzantine-robustness information; the run exists to hold Stage 2
            # still, not to measure aggregation.
            logger.info(
                f"[{self.vehicle_id}] FL round data: continual training is "
                f"DISABLED — submitting unchanged weights "
                f"(windows={len(attack_windows)} buffered but not trained on)")
            return None, None, None, None

        X_train, y_train, X_val, y_val = self._trainer.prepare_training_data(attack_windows)

        logger.info(
            f"[{self.vehicle_id}] FL round data: "
            f"windows={len(attack_windows)} | buf_stats={self._attack_buffer.stats()}"
        )

        if X_train is not None and len(X_val) == 0:
            X_val, y_val = X_train[:1], y_train[:1]

        return X_train, y_train, X_val, y_val


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────
async def main():
    vehicle = Vehicle()
    await vehicle.start()


if __name__ == "__main__":
    asyncio.run(main())
