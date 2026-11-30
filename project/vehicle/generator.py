"""
generator.py — Benign Vehicle BSM Generator (BUILD_PLAN.md Part D / Phase 10
item 6: replay real recorded NextGen data instead of synthesizing)
=============================================================================
Replaces synthetic Gaussian-sampled BSMs with a REAL recorded VeReMi NextGen
vehicle trajectory, replayed message-by-message at (a scalable multiple of)
its own real inter-message cadence. Rationale (BUILD_PLAN.md Part D item 6):
re-implementing all 15 NextGen attacks' exact parameter ranges to synthesize
the new 33-feature/3D schema would be rebuilding the dataset authors' own
simulator for data that's still synthetic; replaying real data instead
removes that work AND makes the live Docker demo run on real, peer-reviewed
attack/benign traffic.

Source data: Part D's spec says "each container reads its assigned
veh_XXXX.json" — the per-vehicle raw JSON files `veremi_nextgen/
extract_veremi_nextgen.py` produces. Those are deleted after each scenario's
ETL run (disk-budget cleanup, see BUILD_PLAN.md) and are not present in this
repo. What IS present is the flattened `dataset/flat/<scenario>/<split>/`
parquet (project/dataset/flat/, ~15GB, already used to train the IDS) — this
module replays from THAT instead. Sender-side fields (sender_pos_x/y/z,
sender_spd/acl/hed, sender_drivers_profile, sender_distance_to_road_edge)
are identical across every receiver-copy of the same real message (the same
fact ids_gbt_tcn/feature_engineering.py's own dedup relies on), so extracting
one representative row per (sender_id, messageID) from the flattened table
gives back that sender's real, complete broadcast sequence — genuinely the
same real trajectory a veh_XXXX.json would have contained, just sourced from
a different stage of the same pipeline.

This class replays a REAL BENIGN vehicle's trajectory (source subset is the
scenario's own baseline subset, e.g. "highway_2" — confirmed by direct data
inspection to contain ONLY Benign-labeled traffic, unlike "highway_2_dosAttack"
etc which mix a labeled attacker in among mostly-benign background traffic).
Defaults to the Test split (never seen in training) and spreads containers
across ALL scenarios present on disk — see common/replay_source.py.
AttackerGenerator (attacker/generator.py) is the counterpart that replays
from a labelled-attacker subset/sender instead.

Owner: Member A (vehicle module)
"""

from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from common.class_taxonomy import BENIGN_CLASS_IDX
from common.message_schema import BSMMessage
from common.replay_source import load_sender_sequence, resolve_scenario

logger = logging.getLogger(__name__)

REPLAY_GROUP_KEYS = ["subset", "sender_id"]

# Fallback cadence when replay data is exhausted or a gap is implausible
# (real V2V BSM intervals are consistently ~1s in this dataset — confirmed
# during Phase 10 parity testing: dt_sender medians all cluster at ~1.0s).
_DEFAULT_INTERVAL_S = 1.0
_MAX_PLAUSIBLE_INTERVAL_S = 5.0   # a gap bigger than this is a data artifact, not real cadence



class ReplayGenerator:
    """
    Replays one real recorded benign vehicle's trajectory from the flattened
    VeReMi NextGen dataset, looping back to the start when exhausted.

    Parameters
    ----------
    vehicle_id : str            — this CONTAINER's identity (used as the
                                    outgoing senderID — NOT the source
                                    dataset's original sender_id, which only
                                    determines WHICH real trajectory this
                                    container replays)
    scenario, split, subset    : str | None — which real data to replay from;
                                    default via REPLAY_SCENARIO/REPLAY_SPLIT/
                                    REPLAY_SUBSET env vars (scenario name
                                    itself as subset = the all-Benign baseline)
    speed_multiplier           : float — real cadence is replayed at this
                                    multiple (>1 = faster than real-time, for
                                    demo purposes); default via
                                    REPLAY_SPEED_MULTIPLIER, 1.0 = real-time
    """

    def __init__(
        self,
        vehicle_id: str,
        scenario: Optional[str] = None,
        split: Optional[str] = None,
        subset: Optional[str] = None,
        speed_multiplier: Optional[float] = None,
    ):
        self.vehicle_id = vehicle_id
        # Default split is Test — the split the IDS was NOT trained on (a
        # geographically distinct area by dataset design). Replaying Train
        # would mean demoing detection on data the model memorised.
        split = split or os.environ.get("REPLAY_SPLIT", "Test")
        # H.75.6: the code fallback is "highway_7", matching compose. It was
        # "all" until now, so H.57's change of default lived ONLY in
        # docker-compose.yml — any run outside compose (a test, a benchmark, a
        # direct `docker run`) silently spread the fleet across four maps 2-3 km
        # apart, which is the very configuration H.57 removed. CLAUDE.md
        # documented both values in different sections as a result.
        scenario = resolve_scenario(
            scenario or os.environ.get("REPLAY_SCENARIO", "highway_7"), split, vehicle_id
        )
        # `or`-form, NOT os.environ.get(NAME, default) — H.75.10.
        #
        # H.75.6 made REPLAY_SUBSET a compose passthrough declared as
        # "${REPLAY_SUBSET:-}", which sets it to the EMPTY STRING rather than
        # leaving it absent. The two-argument form returns the default only
        # when the name is ABSENT, so it returned "" and every vehicle filtered
        # the dataset on `subset == ""`, matched no rows, and died inside
        # load_sender_sequence. Attackers derive their subset from the attack
        # class and never read this, so they replayed normally — a fleet where
        # the attackers work and the vehicles are silent.
        #
        # Any setting whose compose default is empty MUST be read this way.
        # tests/test_phase35_runtime_config.py now asserts that.
        subset = subset or os.environ.get("REPLAY_SUBSET") or scenario
        self.speed_multiplier = speed_multiplier or float(os.environ.get("REPLAY_SPEED_MULTIPLIER", "1.0"))

        self._sequence = self._load_sender_sequence(scenario, split, subset, vehicle_id)
        self._cursor = 0
        self._lap = 0
        # Monotonically advancing replay clock — real per-step dt is added to
        # this every generate() call regardless of lap, so downstream
        # dt_sender/consistency features never see a negative or huge jump at
        # the loop boundary (position/speed DO "teleport" back to lap start —
        # an accepted, documented simulation artifact of looping a finite
        # real trace, not something this module tries to smooth over).
        self._send_time_ns = float(self._sequence[0]["sendTime_ns"])
        self._message_counter = 0
        self._current_row = self._sequence[0]   # most recently generated message's own row

        logger.info(
            f"[ReplayGenerator:{vehicle_id}] replaying {scenario}/{split}/{subset} "
            f"sender={self._source_sender_id!r} ({len(self._sequence)} real messages, "
            f"speed_multiplier={self.speed_multiplier}x)"
        )

    # ── Public ────────────────────────────────────────────────────────────────
    def generate(self) -> BSMMessage:
        """Return the next real message in this vehicle's replayed
        trajectory, advancing the replay cursor and clock."""
        row = self._sequence[self._cursor]
        interval_s = self._interval_for(self._cursor)

        if self._cursor > 0 or self._lap > 0:
            self._send_time_ns += interval_s * 1e9

        msg = BSMMessage(
            sendTime_ns=self._send_time_ns,
            sender_id=self.vehicle_id,
            sender_alias=self._stable_alias(self.vehicle_id),
            messageID=self._message_counter,
            sender_pos_x=row["sender_pos_x"], sender_pos_y=row["sender_pos_y"], sender_pos_z=row["sender_pos_z"],
            sender_pos_noise_x=row["sender_pos_noise_x"], sender_pos_noise_y=row["sender_pos_noise_y"],
            sender_pos_noise_z=row["sender_pos_noise_z"],
            sender_spd=row["sender_spd"], sender_spd_noise=row["sender_spd_noise"],
            sender_acl=row["sender_acl"], sender_acl_noise=row["sender_acl_noise"],
            sender_hed=row["sender_hed"], sender_hed_noise=row["sender_hed_noise"],
            sender_drivers_profile=row["sender_drivers_profile"],
            sender_distance_to_road_edge=row["sender_distance_to_road_edge"],
            label=BENIGN_CLASS_IDX,
        )

        self._current_row = row
        self._message_counter += 1
        self._cursor += 1
        if self._cursor >= len(self._sequence):
            self._cursor = 0
            self._lap += 1
            # H.55 — the cursor wrapping teleports this vehicle from the END of
            # its recorded trajectory back to the START (measured: 144-1698 m,
            # 62-470x the median per-message step). `pos_delta_mag`,
            # `pos_consistency_error` and the two `pos_delta_mag_roll_*`
            # features are per-sender position deltas, so without a signal the
            # receiver reads that jump as a benign vehicle producing a textbook
            # position-falsification signature.
            #
            # Resetting the message counter IS that signal: a receiver seeing
            # messageID go backwards knows this is a new trajectory session and
            # clears its per-sender history, exactly as it would for a
            # first-ever message. Nothing keys on messageID being monotonic —
            # it is not used for replay protection, dedup or signature binding
            # (audited H.55), so this is free.
            self._message_counter = 0
            # INFO, not DEBUG: this was invisible in every run log we reviewed
            # (0 occurrences across run1_v13/run1_v14/run2_v14) precisely
            # because it was logged below the configured level.
            logger.info(
                f"[ReplayGenerator:{self.vehicle_id}] replay looped (lap "
                f"{self._lap}) — trajectory restart, messageID reset to 0"
            )

        return msg

    @property
    def current_state(self) -> dict:
        """This vehicle's own most-recently-generated position/kinematics —
        i.e. what it currently knows about itself. Used to fill in the
        receiver_* fields of an INCOMING message this vehicle just received
        (a real receiver always knows its own current state; BSMMessage's
        receiver_* fields are deliberately not part of the wire payload —
        see message_schema.py's docstring)."""
        r = self._current_row
        return {
            "receiver_vehicle_id": self.vehicle_id,
            "receiver_pos_x": r["sender_pos_x"], "receiver_pos_y": r["sender_pos_y"], "receiver_pos_z": r["sender_pos_z"],
            "receiver_pos_noise_x": r["sender_pos_noise_x"], "receiver_pos_noise_y": r["sender_pos_noise_y"],
            "receiver_pos_noise_z": r["sender_pos_noise_z"],
            "receiver_spd": r["sender_spd"], "receiver_spd_noise": r["sender_spd_noise"],
            "receiver_acl": r["sender_acl"], "receiver_acl_noise": r["sender_acl_noise"],
            "receiver_hed": r["sender_hed"], "receiver_hed_noise": r["sender_hed_noise"],
            "receiver_drivers_profile": r["sender_drivers_profile"],
        }

    @property
    def next_interval_s(self) -> float:
        """Seconds to sleep before the NEXT generate() call, at real cadence
        scaled by speed_multiplier — read by vehicle.py's generation loop
        instead of a fixed env-var interval."""
        return self._interval_for(self._cursor) / self.speed_multiplier

    # ── Internal ──────────────────────────────────────────────────────────────
    def _interval_for(self, cursor: int) -> float:
        if cursor == 0:
            return _DEFAULT_INTERVAL_S
        dt = (self._sequence[cursor]["rcvTime_ns"] - self._sequence[cursor - 1]["rcvTime_ns"]) / 1e9
        if dt <= 0 or dt > _MAX_PLAUSIBLE_INTERVAL_S:
            return _DEFAULT_INTERVAL_S
        return float(dt)

    @staticmethod
    def _stable_alias(vehicle_id: str) -> int:
        return abs(hash(vehicle_id)) % 1_000_000

    def _load_sender_sequence(self, scenario: str, split: str, subset: str, vehicle_id: str) -> list[dict]:
        """Two-pass load of one REAL benign sender's trajectory — see
        common/replay_source.py for why it is two-pass (memory) and why
        selection stays within one (scenario, subset) (sender_id reuse)."""
        seq, source_sender_id = load_sender_sequence(
            scenario=scenario, split=split, subset=subset, vehicle_id=vehicle_id,
        )
        self._source_sender_id = source_sender_id
        return seq


# Backward-compatible alias — old callers importing BenignGenerator (the
# retired synthetic generator) get the real replay-based replacement.
BenignGenerator = ReplayGenerator
