"""
generator.py — Attacker BSM Generator (BUILD_PLAN.md Part D / Phase 10 item 6:
replay real recorded attack traffic instead of synthesizing it)
=============================================================================
Replaces ~690 lines of hand-written synthesis (19 per-mode `_generate_*`
methods driven by the retired `ATTACK_MODE_*` taxonomy, sampling from
`attack_feature_stats.json`, plus all the per-campaign stateful machinery:
locked feature vectors, replay caches, grid formations, eventual-stop
transitions, delay queues, Sybil ID pools) with replay of a REAL recorded
VeReMi NextGen attacker vehicle.

Why (Part D item 6's reasoning): the alternative was re-implementing all 15
NextGen attacks against `attack classification info.md`'s exact parameter
ranges — "effectively rebuilding the dataset authors' simulator, for data
that would still be synthetic." Replay removes that work entirely, makes the
live Docker demo run on **real peer-reviewed attack traffic**, and closes off
the "your synthetic generator's distributions were the real problem" doubt
that already cost this project one dataset migration.

What this changes for the demo: the attacker is no longer parameterised by a
mode STRING it then fabricates data for. It selects a real attack SUBSET
(e.g. `highway_2_dosAttack`) and replays a sender the dataset itself labels
malicious. Behaviour is therefore exactly what the dataset authors simulated
— including the classes our IDS is weak on (`timeDelayAttack`,
`positionMirroring` — BUILD_PLAN.md Part E), which is the honest way to demo
them rather than hand-tuning synthetic versions the IDS happens to catch.

The retired stateful modes are not "lost features": Sybil identity rotation,
replayed data, grid formations etc. are all present in the real recorded
traffic as the dataset authors generated them. What is gone is OUR
approximation of them.

Only the BSM path changed. `attacker/fl_poisoning.py` still synthesises
weight updates — it manipulates model weights, not BSM content, so it is
unaffected by the schema/replay change (Part D item 6's explicit carve-out).

Owner: Attacker module
"""

from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import List, Optional

import numpy as np

from common.class_taxonomy import (
    CLASS_NAMES, CLASS_NAME_TO_IDX, BENIGN_CLASS_IDX, SYBIL_CLASS_NAME)
from common.message_schema import BSMMessage
from common.replay_source import (
    load_sender_sequence, load_multi_sender_sequence, resolve_scenario)

logger = logging.getLogger(__name__)

REPLAY_GROUP_KEYS = ["subset", "sender_id"]

# ── H.79: multi-identity Sybil ───────────────────────────────────────────────
# The class the harness could not previously represent. `STAGE1_ONLY_CLASSES`
# is right about the DATASET (many phantoms, ~1 message each, so Stage 2 cannot
# name it) and was WRONG about the harness, which replayed every Sybil row
# under ONE identity so windows filled and Stage 2 named it — 97.5% of Sybil
# verdicts named, 79% of those into the wrong family (H.46).
#
# OFF by default. It changes what `trafficCongestionSybil` MEANS at runtime, so
# every Sybil figure recorded before and after it is a different experiment,
# and a default flip would silently invalidate comparisons.
SYBIL_MULTI_IDENTITY = os.environ.get(
    "SYBIL_MULTI_IDENTITY", "0") not in ("0", "", "false", "False")
SYBIL_N_IDENTITIES = int(os.environ.get("SYBIL_N_IDENTITIES") or "300")
# SYBIL_CLASS_NAME is IMPORTED from class_taxonomy, never redefined here.
# It already owns the name (it is what STAGE1_ONLY_CLASSES is built from),
# and a second assignment is exactly the drift tests/test_phase6_constants.py
# exists to prevent — caught by it, not by review.

_DEFAULT_INTERVAL_S = 1.0
_MAX_PLAUSIBLE_INTERVAL_S = 5.0

# The 15 real NextGen attack class names — these double as the attack-subset
# suffixes (`<scenario>_<attackName>`), so they are the valid ATTACK_MODE
# values. Replaces the retired NETWORK_ATTACK_MODES list of invented modes.
ATTACK_CLASS_NAMES: List[str] = [
    c for c in CLASS_NAMES if c != CLASS_NAMES[BENIGN_CLASS_IDX]
]


def parse_attack_modes(raw: Optional[str]) -> List[str]:
    """THE definition of how an ATTACK_MODE string is read. H.45.

    Accepts one class name, or a comma-separated list to round-robin across
    campaigns (H.34). Whitespace around entries is ignored. Returns the list of
    class names; callers that need a single value take the first.

    WHY THIS IS SHARED. attacker.py and generator.py both had to interpret
    ATTACK_MODE, and they did it DIFFERENTLY: attacker.py split on commas and
    stripped whitespace, while generator.py compared the whole raw string
    against the class list. So `ATTACK_MODE="trafficCongestionSybil, dosAttack"`
    passed attacker.py's validation and then killed the container inside
    generator.py's, before any campaign ran:

        ValueError: ATTACK_MODE 'trafficCongestionSybil, dosAttack' is not a
        real VeReMi NextGen attack class

    Two parsers for one string is the bug. There is now one, and both import it.

    'random' is NOT resolved here — it means different things to the two
    callers (generator: pick one to seed the replay sequence; attacker: draw a
    fresh class per campaign), so each handles it before calling.
    """
    parts = [m.strip() for m in (raw or "").split(",") if m.strip()]
    bad = [m for m in parts if m not in ATTACK_CLASS_NAMES]
    if not parts or bad:
        raise ValueError(
            f"ATTACK_MODE {raw!r} is not usable: "
            + (f"unknown class(es) {bad}. " if bad else "no class names found. ")
            + f"Use 'random', ONE class name, or a comma-separated list to "
              f"round-robin across campaigns "
              f"(e.g. 'trafficCongestionSybil,dosAttack'). "
              f"Valid class names: {ATTACK_CLASS_NAMES}"
        )
    return parts



class AttackerReplayGenerator:
    """
    Replays one real recorded ATTACKER vehicle's trajectory, looping when
    exhausted. The replayed sender is chosen from rows the dataset itself
    labels with the requested attack class — NOT merely from the attack
    subset, most of whose senders are legitimate background traffic recorded
    alongside the attacker.

    Parameters
    ----------
    vehicle_id  : str        — this CONTAINER's identity (outgoing sender_id)
    attack_mode : str | None — one of ATTACK_CLASS_NAMES, or "random" to pick
                   one. Default from the ATTACK_MODE env var.
    scenario/split : str | None — which real data slice; env-overridable via
                   REPLAY_SCENARIO / REPLAY_SPLIT.
    speed_multiplier : float — replay cadence multiplier (>1 = faster than
                   real time). DoS-family traces are already high-rate in the
                   real data, so this is a demo knob, not the mechanism that
                   makes a flood a flood.
    """

    def __init__(
        self,
        vehicle_id: str,
        attack_mode: Optional[str] = None,
        scenario: Optional[str] = None,
        split: Optional[str] = None,
        speed_multiplier: Optional[float] = None,
        seed: Optional[int] = None,
        # Accepted and ignored — the retired synthetic generator took these.
        stats_path: Optional[str] = None,
        attack_stats_path: Optional[str] = None,
    ):
        self.vehicle_id = vehicle_id
        # Default split is Test: the split the IDS was NOT trained on (a
        # geographically distinct area by dataset design). Replaying Train
        # would mean demoing detection on data the model memorised.
        self.split = split or os.environ.get("REPLAY_SPLIT", "Test")
        # H.75.6: the code fallback is "highway_7", matching compose. It was
        # "all" until now, so H.57's change of default lived ONLY in
        # docker-compose.yml — any run outside compose (a test, a benchmark, a
        # direct `docker run`) silently spread the fleet across four maps 2-3 km
        # apart, which is the very configuration H.57 removed. CLAUDE.md
        # documented both values in different sections as a result.
        self.scenario = resolve_scenario(
            scenario or os.environ.get("REPLAY_SCENARIO", "highway_7"), self.split, vehicle_id
        )
        self.speed_multiplier = speed_multiplier or float(
            os.environ.get("REPLAY_SPEED_MULTIPLIER", "1.0")
        )
        self._rng = np.random.default_rng(
            seed if seed is not None else abs(hash(vehicle_id)) % (2**31)
        )

        # H.79 — set before the load, which is what populates them, so an
        # exception inside the loader cannot leave generate() reading a missing
        # attribute instead of the real error.
        self._sybil_identities: Optional[List[str]] = None
        self._sybil_counters: Optional[dict] = None

        requested = attack_mode or os.environ.get("ATTACK_MODE", "random")
        self.attack_mode = self._resolve_mode(requested)

        self._sequence = self._load_attacker_sequence(self.attack_mode)
        self._cursor = 0
        self._lap = 0
        self._send_time_ns = float(self._sequence[0]["sendTime_ns"])
        self._message_counter = 0
        self._current_row = self._sequence[0]

        logger.warning(
            f"[AttackerReplay:{vehicle_id}] replaying REAL {self.attack_mode!r} traffic "
            f"from {self.scenario}/{self.split}/{self.scenario}_{self.attack_mode} "
            f"sender={self._source_sender_id!r} ({len(self._sequence)} real malicious "
            f"messages, speed_multiplier={self.speed_multiplier}x)"
        )
        if self._sybil_identities:
            # OPTION D's CONDITION, printed at the point of use rather than
            # left in a document. The measurement is worth having; presenting
            # it without this caveat is not (FINDINGS 14.4).
            logger.warning(
                f"[AttackerReplay:{vehicle_id}] MULTI-IDENTITY SYBIL is ON — "
                f"{len(self._sybil_identities)} phantom identities from one "
                f"container. QUOTE WITH THIS CAVEAT: the identities share one "
                f"process, one network keypair and one Redis connection, so "
                f"this reproduces the DETECTION-SIDE structure of a Sybil "
                f"attack (many short-lived senders) and NOT its provisioning "
                f"(a real attacker must obtain many valid credentials). Naming "
                f"metrics are expected to be WORSE than the single-identity "
                f"replay and that is the correct result, not a regression — "
                f"the single-identity number was measuring a different attack "
                f"(H.46). Never aggregate Sybil across the two modes."
            )

    # ── Public ────────────────────────────────────────────────────────────────
    def generate(self, mode: Optional[str] = None) -> BSMMessage:
        """Next real malicious message in this attacker's replayed trajectory.

        `mode` is accepted for signature compatibility with the retired
        synthetic generator's `generate(mode=...)`. Switching attack type
        mid-stream means loading a different sender's whole trajectory, so
        it is start_campaign()'s job, not a per-message argument.
        """
        if mode is not None and mode != self.attack_mode:
            logger.debug(
                f"[AttackerReplay:{self.vehicle_id}] generate(mode={mode!r}) ignored; "
                f"call start_campaign() to switch attack type"
            )

        row = self._sequence[self._cursor]
        interval_s = self._interval_for(self._cursor)
        if self._cursor > 0 or self._lap > 0:
            self._send_time_ns += interval_s * 1e9

        # ── H.79: which identity is this message from? ────────────────────────
        # In multi-identity mode the row carries the phantom it was recorded
        # under, and the emitted sender_id is namespaced to this container.
        # Namespacing is not cosmetic: two attacker containers drawing
        # overlapping phantom windows would otherwise emit the SAME sender_id,
        # and a receiver would splice two unrelated trajectories into one
        # sender's history — manufacturing exactly the position-falsification
        # signature H.55 spent a fix removing.
        phantom = row.get("_sybil_sender_id") if self._sybil_identities else None
        if phantom is not None:
            out_sender_id = f"{self.vehicle_id}~{phantom}"
            out_message_id = self._sybil_counters.get(phantom, 0)
            self._sybil_counters[phantom] = out_message_id + 1
        else:
            out_sender_id = self.vehicle_id
            out_message_id = self._message_counter

        msg = BSMMessage(
            sendTime_ns=self._send_time_ns,
            sender_id=out_sender_id,
            sender_alias=abs(hash(out_sender_id)) % 1_000_000,
            messageID=out_message_id,
            sender_pos_x=row["sender_pos_x"], sender_pos_y=row["sender_pos_y"],
            sender_pos_z=row["sender_pos_z"],
            sender_pos_noise_x=row["sender_pos_noise_x"],
            sender_pos_noise_y=row["sender_pos_noise_y"],
            sender_pos_noise_z=row["sender_pos_noise_z"],
            sender_spd=row["sender_spd"], sender_spd_noise=row["sender_spd_noise"],
            sender_acl=row["sender_acl"], sender_acl_noise=row["sender_acl_noise"],
            sender_hed=row["sender_hed"], sender_hed_noise=row["sender_hed_noise"],
            sender_drivers_profile=row["sender_drivers_profile"],
            sender_distance_to_road_edge=row["sender_distance_to_road_edge"],
            # Ground-truth label of the REAL recorded message being replayed.
            # Receiving vehicles never use this (it is not a model input) — it
            # exists so detections can be scored against truth.
            label=CLASS_NAME_TO_IDX[self.attack_mode],
        )

        self._current_row = row
        self._message_counter += 1
        self._cursor += 1
        if self._cursor >= len(self._sequence):
            self._cursor = 0
            self._lap += 1
            # H.55 — same trajectory-restart teleport as the benign replay; see
            # vehicle/generator.py for the full reasoning. Reset here too, so a
            # wrap is not scored as a detection the attacker did not earn.
            self._message_counter = 0
            # H.79: reset every phantom's counter as well, for the same reason.
            # Without this a looping Sybil attacker's phantoms would each keep
            # a monotonically climbing messageID across laps, so the receiver
            # would never see the trajectory-session boundary and would join a
            # phantom's lap-2 position to its lap-1 history — the H.55 teleport,
            # reintroduced once per identity.
            if self._sybil_counters is not None:
                for k in self._sybil_counters:
                    self._sybil_counters[k] = 0
            logger.info(
                f"[AttackerReplay:{self.vehicle_id}] replay looped (lap "
                f"{self._lap}) — trajectory restart, messageID reset to 0"
            )
        return msg

    def start_campaign(self, mode: str) -> None:
        """Switch to replaying a different real attack class, reloading that
        class's real attacker trajectory. Replaces the retired per-mode
        stateful-reset logic — there is no synthetic state to reset now, only
        a different real trace to load."""
        mode = self._resolve_mode(mode)
        # H.55 — a campaign start rewinds the cursor to 0 as well, which is the
        # same trajectory teleport as a wrap (and a mode switch additionally
        # jumps to a DIFFERENT sender's trace, so the discontinuity is
        # unbounded). Reset the counter on both paths for the same reason.
        if mode == self.attack_mode:
            self._cursor = 0
            self._lap = 0
            self._message_counter = 0
            return
        self.attack_mode = mode
        self._sequence = self._load_attacker_sequence(mode)
        self._cursor = 0
        self._lap = 0
        self._message_counter = 0
        self._current_row = self._sequence[0]
        logger.warning(
            f"[AttackerReplay:{self.vehicle_id}] campaign switched to REAL {mode!r} "
            f"(sender={self._source_sender_id!r}, {len(self._sequence)} messages)"
        )

    @property
    def next_interval_s(self) -> float:
        """Seconds to sleep before the next generate(), at the real recorded
        cadence scaled by speed_multiplier. A real dosAttack trace is already
        high-rate — the flood comes from the DATA, not from the hardcoded
        per-mode interval table (ATTACK_MODE_INTERVALS) this replaces."""
        return self._interval_for(self._cursor) / self.speed_multiplier

    @property
    def current_state(self) -> dict:
        """This attacker's own current kinematics, for filling in the
        receiver_* fields of messages IT receives (same contract as
        vehicle/generator.py's ReplayGenerator)."""
        r = self._current_row
        return {
            "receiver_vehicle_id": self.vehicle_id,
            "receiver_pos_x": r["sender_pos_x"], "receiver_pos_y": r["sender_pos_y"],
            "receiver_pos_z": r["sender_pos_z"],
            "receiver_pos_noise_x": r["sender_pos_noise_x"],
            "receiver_pos_noise_y": r["sender_pos_noise_y"],
            "receiver_pos_noise_z": r["sender_pos_noise_z"],
            "receiver_spd": r["sender_spd"], "receiver_spd_noise": r["sender_spd_noise"],
            "receiver_acl": r["sender_acl"], "receiver_acl_noise": r["sender_acl_noise"],
            "receiver_hed": r["sender_hed"], "receiver_hed_noise": r["sender_hed_noise"],
            "receiver_drivers_profile": r["sender_drivers_profile"],
        }

    # ── Internal ──────────────────────────────────────────────────────────────
    def _resolve_mode(self, requested: str) -> str:
        """Resolve ATTACK_MODE to ONE class to seed the initial replay sequence.

        H.45: this must understand the LIST form. H.34 added
        `ATTACK_MODE="classA,classB"` (round-robin across campaigns) and taught
        attacker.py to parse it — but attacker.py constructs this generator with
        `attack_mode=None`, and `None or os.environ.get("ATTACK_MODE")` falls
        straight back to the RAW env string. So the generator re-read a value
        only attacker.py knew how to parse, and rejected it:

            ValueError: ATTACK_MODE 'trafficCongestionSybil, dosAttack' is not a
            real VeReMi NextGen attack class

        The container died at startup before a single campaign ran. The list
        form had therefore NEVER worked end to end, in either spelling —
        whitespace after the comma was not the cause, though it would also have
        failed on its own since only attacker.py stripped it.

        Which class is returned barely matters: attacker.py drives the actual
        per-campaign mode. This only seeds the first sequence, so the FIRST
        listed class is used — deterministic, and it matches the round-robin
        order attacker.py starts from.
        """
        requested = (requested or "random").strip()
        if requested.lower() == "random":
            return str(self._rng.choice(ATTACK_CLASS_NAMES))

        # parse_attack_modes is THE definition, shared with attacker.py, so the
        # two cannot disagree about what a given ATTACK_MODE string means —
        # which is the bug this whole method exists to close.
        return parse_attack_modes(requested)[0]

    def _interval_for(self, cursor: int) -> float:
        if cursor == 0:
            return _DEFAULT_INTERVAL_S
        dt = (self._sequence[cursor]["rcvTime_ns"] - self._sequence[cursor - 1]["rcvTime_ns"]) / 1e9
        if dt <= 0 or dt > _MAX_PLAUSIBLE_INTERVAL_S:
            return _DEFAULT_INTERVAL_S
        return float(dt)

    def _load_attacker_sequence(self, attack_mode: str) -> list[dict]:
        """Two-pass load of one REAL attacker's trajectory. `label_equals`
        is what guarantees a genuinely malicious sender: most senders in an
        attack subset are benign background traffic recorded alongside the
        attacker."""
        # ── H.79: the Sybil carve-out ─────────────────────────────────────────
        # Every other class is one attacker driving one trajectory, so one
        # identity is faithful. Sybil is defined by its identity COUNT, so one
        # identity is not the attack. Only this class takes the multi-identity
        # path, and only when it is switched on.
        if SYBIL_MULTI_IDENTITY and attack_mode == SYBIL_CLASS_NAME:
            seq, ids = load_multi_sender_sequence(
                scenario=self.scenario,
                split=self.split,
                subset=f"{self.scenario}_{attack_mode}",
                vehicle_id=self.vehicle_id,
                n_identities=SYBIL_N_IDENTITIES,
                label_equals=attack_mode,
            )
            self._source_sender_id = f"<{len(ids)} phantom identities>"
            self._sybil_identities = ids
            # Per-phantom message counters. A real Sybil fleet's identities each
            # number their own messages from 0; sharing one counter would make
            # the phantoms look like a single sender that renamed itself, which
            # is a different attack.
            self._sybil_counters = {sid: 0 for sid in ids}
            return seq

        seq, source_sender_id = load_sender_sequence(
            scenario=self.scenario,
            split=self.split,
            subset=f"{self.scenario}_{attack_mode}",
            vehicle_id=self.vehicle_id,
            label_equals=attack_mode,
        )
        self._source_sender_id = source_sender_id
        self._sybil_identities = None
        self._sybil_counters = None
        return seq


# Backward-compatible alias — attacker.py's existing import keeps working.
AttackerGenerator = AttackerReplayGenerator
