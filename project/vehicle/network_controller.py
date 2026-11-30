"""
network_controller.py — Local Per-Vehicle Network Controller
============================================================
This module runs INSIDE each vehicle container (not a separate service).
Implements the decentralised V2V trust model: no single point of failure.

Current responsibilities:
  1. On malicious detection: log event, blacklist sender, publish mode:alert to Redis
  2. Start/reset a RANDOMIZED timeout timer — after that timeout with no new
     detections, publish mode:normal and log reversion (Phase 8)
  3. Maintain current crypto mode string (passed to crypto_switch, which does
     real ECDSA/ECDH/AES-256-GCM or FALCON/Kyber/XChaCha20-Poly1305 work —
     BUILD_PLAN.md Phase 8, no longer a stub)
  4. (Phase 8b) Run a continuous periodic FALCON-512 epoch-beacon publish
     loop, independent of current crypto mode — see run_epoch_beacon_loop().
  5. (Phase 8b) Maintain a SEPARATE sig_pub-keyed blacklist for crypto-layer
     verification skipping (is_sig_pub_blacklisted/blacklist_sig_pub) —
     distinct from the existing senderID-keyed blacklist above, which
     continues to gate network actions (alerts/mode switches) exactly as
     before. sig_pub is the cryptographically meaningful identity anchor
     (available BEFORE decryption, unlike the self-declared senderID field
     which only exists inside the decrypted payload); senderID isn't itself
     cryptographically bound to a specific key. This is a defense-in-depth/
     efficiency measure (skip an expensive FALCON-1024 verify on traffic
     already known-bad), NOT a security boundary.
  6. (BUILD_PLAN H.9.5/H.11) The blacklist now keys on the STABLE FALCON-512
     identity root learned from verified epoch beacons, not on the rotating
     per-message key. This supersedes the previous note here that a
     key-rotating identity "still gets back in and is an accepted
     limitation" — for an identity whose beacon we have seen, rotating ECDSA
     or FALCON-1024 no longer sheds a blacklist entry. Where no beacon has
     been seen the lookup falls back to raw sig_pub, i.e. the old behaviour.
     A genuinely NEW identity (fresh falcon512 root, never endorsed) is still
     a fresh identity — that is a PKI problem, not a blacklist one, and
     remains the documented limitation.
  7. (BUILD_PLAN H.11) Drives identity-key rotation from the beacon loop, so
     every rotation is immediately followed by a beacon endorsing the new
     keys.

Owner: Member A
"""

from __future__ import annotations
import asyncio
import json
import logging
import random
import time
from collections import deque
from typing import Dict, Optional

import redis.asyncio as aioredis

from common.constants import (
    IDENTITY_ROTATION_MIN_BEACONS,
    IDENTITY_ROTATION_MAX_BEACONS,
    IDENTITY_ROOT_MAX_GENERATIONS,
)
from common.message_schema import (
    ALERT_CHANNEL,
    NORMAL_CHANNEL,
    EPOCH_BEACON_CHANNEL,
    MODE_NORMAL,
    MODE_SECURE,
    ModeAlertEvent,
    make_alert_event,
    make_normal_event,
)
from crypto_switch import (   # BUILD_PLAN.md Phase 8 (real crypto) + Phase 8b (refinements)
    sign_and_encrypt,
    make_epoch_beacon,
    prepare_identity_rotation,
    commit_identity_rotation as crypto_commit_identity_rotation,
    EPOCH_MIN_S as _CRYPTO_EPOCH_MIN_S,
    EPOCH_MAX_S as _CRYPTO_EPOCH_MAX_S,
)

logger = logging.getLogger(__name__)

# Seconds of no malicious traffic before reverting to normal mode. RANDOMIZED
# (not fixed) per BUILD_PLAN.md Phase 8 / Requirements §8.2 — a fixed timeout
# is a timing side-channel (an observer can predict exactly when a vehicle
# will drop back to the weaker mode). Re-sampled fresh every time the timer
# is (re)armed, not once at startup.
TIMEOUT_MIN_S: float = float(20)
TIMEOUT_MAX_S: float = float(40)

# Seconds a sender stays blacklisted before being re-evaluated (Section 6.3 fix).
# A permanent blacklist starves the continual-learning attack replay buffer once
# a sender is silenced — a TTL periodically re-admits it for network actions.
# IDS intake/buffering is no longer gated by blacklist status at all (see
# vehicle.py's _handle_bsm) — this TTL only bounds how long network actions
# (alerts, mode switches) stay suppressed for a given sender.
BLACKLIST_TTL_SECONDS: float = float(60)


class LocalNetworkController:
    """
    Per-vehicle network controller.

    Parameters
    ----------
    vehicle_id     : str       — this vehicle's ID (e.g. "vehicle_03")
    redis_conn     : aioredis.Redis  — shared async Redis connection
    timeout_min_s  : float     — revert-to-normal timeout lower bound (default 20s)
    timeout_max_s  : float     — revert-to-normal timeout upper bound (default 40s)
    epoch_beacon_min_s : float — epoch-beacon publish interval lower bound (Phase 8b,
                                 default matches crypto_switch's own key-refresh window)
    epoch_beacon_max_s : float — epoch-beacon publish interval upper bound
    """

    def __init__(
        self,
        vehicle_id: str,
        redis_conn: aioredis.Redis,
        timeout_min_s: float = TIMEOUT_MIN_S,
        timeout_max_s: float = TIMEOUT_MAX_S,
        blacklist_ttl_s: float = BLACKLIST_TTL_SECONDS,
        epoch_beacon_min_s: float = _CRYPTO_EPOCH_MIN_S,
        epoch_beacon_max_s: float = _CRYPTO_EPOCH_MAX_S,
    ):
        self.vehicle_id  = vehicle_id
        self._redis      = redis_conn
        self._timeout_min_s = timeout_min_s
        self._timeout_max_s = timeout_max_s
        self._blacklist_ttl_s = blacklist_ttl_s
        self._epoch_beacon_min_s = epoch_beacon_min_s
        self._epoch_beacon_max_s = epoch_beacon_max_s

        # Current crypto mode — passed to crypto_switch on every message
        self._current_mode: str = MODE_NORMAL

        # Blacklisted sender IDs → expiry timestamp (TTL, not permanent — see
        # BLACKLIST_TTL_SECONDS). Gates network actions only, not IDS intake.
        self._blacklist: Dict[str, float] = {}

        # Phase 8b: SEPARATE sig_pub-keyed blacklist for crypto-layer
        # verification skipping (see class docstring point 5). Keyed by raw
        # sig_pub bytes, TTL-bounded like the senderID blacklist above.
        self._sig_pub_blacklist: Dict[bytes, float] = {}

        # Identity binding learned from VERIFIED epoch beacons (BUILD_PLAN
        # H.9.5): rotating per-message key -> stable FALCON-512 root key.
        # Blacklisting the root instead of the leaf is what stops an attacker
        # escaping a blacklist by rotating its signing key. Populated by
        # note_beacon_binding(); until a beacon has been seen for a sender the
        # blacklist falls back to raw sig_pub, so this can never be WORSE than
        # the previous behaviour — only better once a beacon arrives.
        self._identity_root: Dict[bytes, bytes] = {}

        # Per-root ring of recent key GENERATIONS (BUILD_PLAN H.14). Each entry
        # is the tuple of leaf keys one beacon endorsed. deque(maxlen=K) evicts
        # the oldest generation automatically; we then drop that generation's
        # leaves out of _identity_root, which is what actually bounds memory.
        # Without this the map grew ~70 MB/day at 10 peers and 1.4 GB/day at
        # 200 — an OOM against the 2 GB container limit.
        self._root_generations: Dict[bytes, deque] = {}

        # Identity-key rotation cadence, counted in beacons rather than
        # seconds so rotation is always immediately followed by an endorsing
        # beacon (BUILD_PLAN H.11). Randomized per cycle, like every other
        # timer here.
        self._beacons_since_rotation = 0
        self._rotate_every_n_beacons = random.randint(
            IDENTITY_ROTATION_MIN_BEACONS, IDENTITY_ROTATION_MAX_BEACONS
        )

        # Asyncio handle for the revert-to-normal timer
        self._revert_task: Optional[asyncio.Task] = None

        # Timestamp of last malicious detection (for metrics/logging)
        self._last_alert_time: Optional[float] = None

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def current_mode(self) -> str:
        return self._current_mode

    def is_blacklisted(self, sender_id: str) -> bool:
        """
        True iff sender_id is currently blacklisted and its TTL has not expired.
        Expired entries are lazily evicted here. Gates network actions only —
        IDS intake/buffering is never gated by blacklist status (Section 6.3 fix).
        """
        expiry = self._blacklist.get(sender_id)
        if expiry is None:
            return False
        if time.time() >= expiry:
            del self._blacklist[sender_id]
            logger.info(
                f"[Controller:{self.vehicle_id}] Blacklist entry for '{sender_id}' "
                f"expired (TTL={self._blacklist_ttl_s}s) — re-eligible for network actions"
            )
            return False
        return True

    def refresh_blacklist(self, sender_id: str) -> None:
        """
        Extend an already-blacklisted sender's TTL without re-triggering alerts
        or a mode switch. Called when a confident-malicious message keeps
        arriving from a sender that is already blacklisted, so the TTL doesn't
        lapse mid-campaign while avoiding redundant alert/broadcast spam.
        """
        self._blacklist[sender_id] = time.time() + self._blacklist_ttl_s

    def note_beacon_binding(self, binding: Dict[str, bytes]) -> None:
        """
        Record the identity binding asserted by a VERIFIED epoch beacon
        (BUILD_PLAN H.9.5). `binding` comes from
        crypto_switch.beacon_identity_binding(), which returns None for any
        beacon that fails FALCON-512 verification — so an unverified beacon
        can never poison this map.

        Maps each rotatable per-message key onto the stable FALCON-512 root,
        retaining at most IDENTITY_ROOT_MAX_GENERATIONS generations per root
        (H.14). Evicting a generation is SAFE: the blacklist lookup falls back
        to the raw sig_pub, i.e. pre-H.9.5 behaviour. Eviction can only weaken
        rotation-proofing for an old key, never break correctness.
        """
        root = binding["root"]
        leaves = tuple(
            binding[k] for k in ("ecdsa", "falcon1024") if binding.get(k)
        )
        if not leaves:
            return

        gens = self._root_generations.setdefault(
            root, deque(maxlen=IDENTITY_ROOT_MAX_GENERATIONS))

        # Beacons repeat far more often than keys change, so ignore a repeat of
        # the generation we already hold. Without this, a peer that stops
        # rotating would flush its own history out of the ring with duplicates.
        if gens and gens[-1] == leaves:
            return

        # deque(maxlen) silently discards the oldest on append — capture it
        # FIRST so its leaves can be removed from _identity_root. Missing this
        # is how a "bounded" cache stays unbounded.
        evicted = gens[0] if len(gens) == gens.maxlen else None
        gens.append(leaves)

        for leaf in leaves:
            self._identity_root[leaf] = root

        if evicted is not None:
            for leaf in evicted:
                # Only drop it if it still points at THIS root: a key could in
                # principle have been re-bound by a later beacon.
                if self._identity_root.get(leaf) == root:
                    del self._identity_root[leaf]

    def identity_binding_stats(self) -> dict:
        """Observability for the bounded map — lets a run prove retention is
        actually capped rather than assuming it."""
        return {
            "roots_tracked": len(self._root_generations),
            "leaf_bindings": len(self._identity_root),
            "max_generations_per_root": IDENTITY_ROOT_MAX_GENERATIONS,
            "deepest_root_history": max(
                (len(g) for g in self._root_generations.values()), default=0),
        }

    def _blacklist_key(self, sig_pub: bytes) -> bytes:
        """Resolve a per-message signing key to the identity we blacklist on.

        Returns the stable FALCON-512 root if a verified beacon has bound this
        key to one, otherwise sig_pub itself. The fallback is what makes this
        safe to ship ahead of key rotation: with no beacon seen yet, behaviour
        is byte-for-byte what it was before.
        """
        return self._identity_root.get(sig_pub, sig_pub)

    def is_sig_pub_blacklisted(self, sig_pub: bytes) -> bool:
        """
        Phase 8b crypto-layer exclusion check: True iff this identity is
        currently blacklisted and its TTL has not expired. Callers use this
        BEFORE invoking crypto_switch.verify_and_decrypt_with_identity() (via
        the cheap crypto_switch.extract_sig_pub()) so a known-bad identity's
        traffic never pays for an expensive FALCON-1024 verify. Expired
        entries are lazily evicted here, same pattern as is_blacklisted().

        H.9.5: the lookup is now on the resolved identity root, so rotating a
        signing key does not shake off a blacklist entry.
        """
        key = self._blacklist_key(sig_pub)
        expiry = self._sig_pub_blacklist.get(key)
        if expiry is None:
            return False
        if time.time() >= expiry:
            del self._sig_pub_blacklist[key]
            return False
        return True

    def blacklist_sig_pub(self, sig_pub: bytes) -> None:
        """(Re-)blacklists this identity for BLACKLIST_TTL_SECONDS. Idempotent
        — safe to call on every confident-malicious message from an
        already-blacklisted identity, same as refresh_blacklist().

        H.9.5: keyed on the resolved identity root where one is known, so the
        entry survives the sender rotating its per-message signing key.
        """
        self._sig_pub_blacklist[self._blacklist_key(sig_pub)] = (
            time.time() + self._blacklist_ttl_s
        )

    async def on_malicious_detection(
        self,
        sender_id:      str,
        detected_class: int,
        confidence:     float,
        sig_pub:        Optional[bytes] = None,
    ):
        """
        Called by vehicle.py reception_loop the FIRST time IDS confidently flags
        a sender as malicious (not on every subsequent message — see
        refresh_blacklist for the repeat case).

        Actions taken:
        1. Blacklist the sender (TTL-bounded, not permanent) — by senderID,
           and by sig_pub too if the caller has it (Phase 8b: enables the
           crypto-layer verification-skip fast path for this identity)
        2. Switch to secure mode locally
        3. Broadcast mode:alert to all peers via Redis
        4. Reset/restart the revert-to-normal timer

        Parameters
        ----------
        sig_pub : bytes, optional — the malicious message's cryptographic
            identity (Phase 8b). Pass this whenever the caller has it (i.e.
            went through verify_and_decrypt_with_identity()) so the sig_pub
            blacklist gets populated too — see class docstring point 5.
        """
        # 1. Blacklist (TTL-bounded)
        self._blacklist[sender_id] = time.time() + self._blacklist_ttl_s
        if sig_pub is not None:
            self.blacklist_sig_pub(sig_pub)
        logger.warning(
            f"[Controller:{self.vehicle_id}] Malicious detection from '{sender_id}' "
            f"class={detected_class} conf={confidence:.3f} — blacklisted "
            f"(TTL={self._blacklist_ttl_s}s"
            + (", sig_pub also blacklisted)" if sig_pub is not None else ")")
        )

        # 2. Switch mode locally
        await self._trigger_crypto_switch(MODE_SECURE)

        # 3. Broadcast alert
        event = make_alert_event(
            triggered_by=self.vehicle_id,
            detected_class=detected_class,
            confidence=confidence,
        )
        await self._publish_alert(event)
        self._last_alert_time = time.time()

        # 4. Reset revert timer
        self._reset_revert_timer()

    async def on_peer_alert(self, event: ModeAlertEvent):
        """
        Called when this vehicle receives a mode:alert from a peer vehicle.
        Switches own crypto mode to secure and resets its own revert timer.
        """
        logger.info(
            f"[Controller:{self.vehicle_id}] Received peer alert from "
            f"'{event.triggered_by}' — switching to secure mode"
        )
        await self._trigger_crypto_switch(MODE_SECURE)
        self._reset_revert_timer()

    def get_blacklist(self) -> frozenset:
        return frozenset(self._blacklist)

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _trigger_crypto_switch(self, mode: str):
        """
        Switches the controller's active crypto mode. crypto_switch.py reads
        this mode string on every subsequent sign_and_encrypt()/
        verify_and_decrypt() call and selects the matching real cipher suite
        (ECDSA/ECDH/AES-256-GCM for normal, FALCON/Kyber/XChaCha20-Poly1305
        for secure) — there's no separate "handshake" step here since both
        modes' keys are already provisioned/generated at process startup.
        """
        if self._current_mode == mode:
            return  # already in this mode

        prev_mode = self._current_mode
        self._current_mode = mode
        logger.info(f"[Controller:{self.vehicle_id}] Crypto mode: {prev_mode} → {mode}")

    async def _publish_alert(self, event: ModeAlertEvent):
        """Publish a mode-change event to the Redis alert channel."""
        try:
            payload = sign_and_encrypt(
                {"event_json": event.to_json()},
                mode=self._current_mode,
            )
            await self._redis.publish(ALERT_CHANNEL, json.dumps(payload))
            logger.debug(f"[Controller:{self.vehicle_id}] Published to {ALERT_CHANNEL}")
        except Exception as e:
            logger.error(f"[Controller:{self.vehicle_id}] Failed to publish alert: {e}")

    async def _publish_normal(self):
        """
        Publish a revert-to-normal event after timeout. Signed+encrypted the
        same as alerts (Phase 8) — an unsigned mode:normal would let a forged
        message trick peers into dropping back to the weaker mode early.
        """
        try:
            event = make_normal_event(triggered_by=self.vehicle_id)
            payload = sign_and_encrypt(
                {"event_json": event.to_json()},
                mode=self._current_mode,
            )
            await self._redis.publish(NORMAL_CHANNEL, json.dumps(payload))
            logger.info(f"[Controller:{self.vehicle_id}] Published mode:normal (timeout revert)")
        except Exception as e:
            logger.error(f"[Controller:{self.vehicle_id}] Failed to publish normal event: {e}")

    def _reset_revert_timer(self):
        """Cancel any existing revert timer and start a fresh one."""
        if self._revert_task and not self._revert_task.done():
            self._revert_task.cancel()
        self._revert_task = asyncio.create_task(self._revert_after_timeout())

    async def _revert_after_timeout(self):
        """
        Wait a RANDOMIZED interval (drawn fresh every time this is armed —
        not once at startup), then revert to normal mode if no further
        detections. Randomized per Requirements §8.2: a fixed timeout is a
        timing side-channel an observer could use to predict exactly when
        a vehicle drops its guard.
        """
        timeout_s = random.uniform(self._timeout_min_s, self._timeout_max_s)
        try:
            await asyncio.sleep(timeout_s)
            logger.info(
                f"[Controller:{self.vehicle_id}] No detections for {timeout_s:.1f}s "
                f"— reverting to normal mode"
            )
            await self._trigger_crypto_switch(MODE_NORMAL)
            await self._publish_normal()
        except asyncio.CancelledError:
            pass  # Timer was reset by a new detection — expected behaviour

    # ── Phase 8b: periodic FALCON-512 epoch beacon ───────────────────────────────
    async def run_epoch_beacon_loop(self):
        """
        Runs for the controller's entire lifetime, independent of the
        current crypto mode or any detection events — NOT started
        automatically at construction time (would risk interfering with
        tests/callers that construct a controller without an intent to run
        its full async lifecycle; see class docstring point 4). The owner
        (vehicle.py's start()) schedules this as its own task, exactly like
        the generation/reception/fl_client loops.

        Every randomized 10-15s interval (resampled fresh each iteration,
        same side-channel rationale as the revert timer), publishes a fresh
        FALCON-512-signed epoch-beacon endorsing this vehicle's current
        ECDSA identity key to EPOCH_BEACON_CHANNEL.
        """
        logger.info(f"[Controller:{self.vehicle_id}] Epoch beacon loop started "
                     f"(interval={self._epoch_beacon_min_s}-{self._epoch_beacon_max_s}s)")
        while True:
            interval = random.uniform(self._epoch_beacon_min_s, self._epoch_beacon_max_s)
            await asyncio.sleep(interval)

            # Identity rotation is deliberately driven from THIS loop, not a
            # timer of its own (BUILD_PLAN H.11). Rotation must be immediately
            # followed by a beacon endorsing the new keys: between rotating and
            # the next beacon, peers hold no endorsement for the new identity
            # and must either reject it (availability loss) or accept it
            # unendorsed (defeating the mechanism). Rotating here closes that
            # window to zero, because the beacon is published on the very next
            # line.
            # TWO-PHASE rotation (H.15): stage -> beacon -> activate.
            #
            # The beacon endorses the STAGED keys, so peers hold a binding for
            # them before the first message that uses one. Activating first
            # (as H.11 did) left a window where this vehicle signed with a key
            # nobody could resolve to its root — during which a
            # blacklisted-by-root sender briefly looked clean.
            self._beacons_since_rotation += 1
            rotating = self._beacons_since_rotation >= self._rotate_every_n_beacons
            if rotating:
                rotating = await self._stage_identity_rotation()

            await self._publish_epoch_beacon()

            if rotating:
                # Only activate once the endorsing beacon is actually out.
                crypto_commit_identity_rotation()
                self._beacons_since_rotation = 0
                # Resample so rotation cadence isn't a fixed multiple of the
                # beacon interval — same side-channel rationale as the timers.
                self._rotate_every_n_beacons = random.randint(
                    IDENTITY_ROTATION_MIN_BEACONS, IDENTITY_ROTATION_MAX_BEACONS
                )

    async def _stage_identity_rotation(self) -> bool:
        """Generate the next identity keys off the event loop and stage them.

        Returns True if staging succeeded, so the caller knows whether to
        commit after the beacon goes out.

        FALCON-1024 keygen is ~79 ms here and ~326-396 ms on S32G-class
        silicon. Inline that would stall every loop in the vehicle for longer
        than a whole secure-mode message interval — worse than the per-message
        signing stall H.11 removed. pqcrypto releases the GIL, so an executor
        thread genuinely runs it in parallel.

        Pre-generating a spare keypair was considered and rejected: even at
        per-beacon rotation the duty cycle is 2.6-4.0% of one core on S32G3,
        so staging on demand is sufficient and keeps one fewer private key
        resident in memory.
        """
        try:
            new_pubs = await asyncio.get_running_loop().run_in_executor(
                None, prepare_identity_rotation
            )
            logger.info(
                f"[Controller:{self.vehicle_id}] Staged identity keys "
                f"({', '.join(new_pubs)}); this beacon endorses them"
            )
            return True
        except Exception as e:
            # A failed rotation must not kill the beacon loop — the existing
            # keys stay valid and endorsed, so continuing is strictly safer
            # than stopping (which would end all beacons and, with them, every
            # peer's ability to bind this vehicle's identity).
            logger.error(
                f"[Controller:{self.vehicle_id}] Identity rotation FAILED, "
                f"keeping current keys: {e}"
            )
            return False

    async def _publish_epoch_beacon(self):
        """Builds and publishes one epoch beacon. Published as PLAIN JSON
        (not wrapped via sign_and_encrypt) — the beacon is already a
        self-contained, independently FALCON-verifiable structure; the whole
        point is that any receiver can verify it without first needing to
        decrypt anything."""
        try:
            beacon = make_epoch_beacon(self.vehicle_id)
            await self._redis.publish(EPOCH_BEACON_CHANNEL, json.dumps(beacon))
            logger.debug(
                f"[Controller:{self.vehicle_id}] Published epoch beacon "
                f"(epoch_id={beacon['epoch_id']})"
            )
        except Exception as e:
            logger.error(f"[Controller:{self.vehicle_id}] Failed to publish epoch beacon: {e}")
