"""
replay_source.py — Shared loader for replaying real recorded VeReMi NextGen
trajectories (BUILD_PLAN.md Part D / Phase 10 item 6)
============================================================================
Both vehicle/generator.py (benign) and attacker/generator.py (malicious)
replay real recorded senders out of the flattened parquet dataset. The
selection and loading logic is identical apart from which subset/label they
filter for, so it lives here once rather than being duplicated (and drifting)
in two places.

Three things this module gets deliberately right:

1. **Whole-dataset coverage without whole-dataset loading.** Each container
   deterministically picks ONE (scenario, sender) pair and loads only that
   sender. Fleet-wide, containers spread across every scenario present on
   disk; per-container cost stays bounded. Measured on the real local data:
   the index scan is 0.1s (highway_2) to 2.8s (urban_7), and materializing a
   single sender is 45 rows / <0.1MB (highway_2) to 23,996 rows / 9MB
   (urban_7) — comfortably inside docker-compose's 1G per-vehicle limit.
   Loading a whole scenario's subset instead would be ~4.6M rows (~2.3GB in
   pandas) and would blow that limit outright.

2. **Two-pass loading.** Pass 1 scans ONLY the `sender_id` column (with the
   subset/label filter pushed down into pyarrow) to learn which senders
   exist and how many messages each has — streamed in batches, so peak
   memory is a set of ID strings, not a DataFrame. Pass 2 then materializes
   only the chosen sender's rows.

3. **Senders are keyed by (scenario, subset, sender_id), never sender_id
   alone.** ids_gbt_tcn/feature_engineering.py documents this from direct
   inspection of the real data: sender_id strings are REUSED across the
   independently-simulated subsets for DIFFERENT underlying vehicles
   (19,015 "unique senders" pooled across subsets vs. 482 real ones within
   a single subset). Pooling by sender_id alone would splice unrelated
   trajectories into one fake vehicle — producing exactly the physically
   impossible jumps the IDS is trained to flag, so a "benign" container
   would broadcast traffic that looks malicious. Selection therefore always
   happens WITHIN one (scenario, subset).

Owner: Shared (Part D / Phase 10)
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

# Sender-side columns a replayed message needs. Projected explicitly so pass 2
# never materializes the receiver_* half of the row (which the replaying
# container fills in from its own state — see message_schema.py).
SENDER_COLS = [
    "rcvTime_ns", "sendTime_ns",
    "sender_pos_x", "sender_pos_y", "sender_pos_z",
    "sender_pos_noise_x", "sender_pos_noise_y", "sender_pos_noise_z",
    "sender_spd", "sender_spd_noise", "sender_acl", "sender_acl_noise",
    "sender_hed", "sender_hed_noise",
    "sender_drivers_profile", "sender_distance_to_road_edge",
]

# Prefer senders with at least a full Stage 2 window's worth of messages.
# WINDOW_SIZE (15) is not arbitrary: ids_inference.py only runs Stage 2 once
# 15 messages are buffered for a sender, so replaying a 5-message trajectory
# means that container can NEVER exercise the subtype classifier — it would
# loop forever reporting subtype "unknown". Observed for real: vehicle_07 on
# urban_7 was assigned a 5-message sender before this was raised.
# H.74: this threshold is compared against DISTINCT messageID, not row count.
# Comparing it against rows made it a no-op — see the pass-1 comment below.
# HARD_MIN is the floor we fall back to when no sender in a subset is long
# enough (some attack classes genuinely have short attacker traces), with a
# warning rather than a crash. trafficCongestionSybil's one-shot phantoms sit
# below even HARD_MIN by construction — see BUILD_PLAN.md Part E L9.
from common.constants import WINDOW_SIZE
PREFERRED_MIN_MESSAGES = WINDOW_SIZE
HARD_MIN_MESSAGES = int(os.environ.get("REPLAY_HARD_MIN_MESSAGES", "2"))

# Scanner batch size for PASS 2. It governed pass 1 as well until H.74 replaced
# that loop with a single Arrow hash aggregate, which has no batch parameter.
# MEASURED, not guessed: on urban_7/Test (the largest scenario, ~4.6M rows in
# the baseline subset) a 262,144-row batch costs ~291 MB of RSS, while 32,768
# costs ~0 MB for the identical result (601 senders found either way) and only
# ~2s more. Against docker-compose.yml's per-vehicle memory limit — which also
# has to hold torch, lightgbm and both models — the larger batch was over half
# the budget for nothing.
_SCAN_BATCH = 32_768


def dataset_root() -> Path:
    """/app/dataset/flat in the container (read-only mount — see
    docker-compose.yml); project/dataset/flat in dev. REPLAY_DATASET_ROOT
    overrides both."""
    override = os.environ.get("REPLAY_DATASET_ROOT")
    if override:
        return Path(override)
    candidates = [
        Path("/app/dataset/flat"),
        Path(__file__).resolve().parent.parent / "dataset" / "flat",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"Replay dataset not found in any candidate path: {[str(p) for p in candidates]}. "
        f"Mount project/dataset/flat into the container (see docker-compose.yml) or "
        f"set REPLAY_DATASET_ROOT."
    )


def discover_scenarios(split: str) -> List[str]:
    """Every scenario directory that actually has parquet for `split`, from
    the filesystem — cheap, no data read."""
    root = dataset_root()
    found = []
    for d in sorted(root.iterdir()):
        if d.is_dir() and (d / split).is_dir() and any((d / split).glob("*.parquet")):
            found.append(d.name)
    if not found:
        raise FileNotFoundError(f"No scenario has parquet for split {split!r} under {root}")
    return found


def resolve_scenario(requested: Optional[str], split: str, vehicle_id: str) -> str:
    """`requested` may be a scenario name, or "all"/None to spread containers
    deterministically across every scenario on disk (so the fleet as a whole
    exercises the ENTIRE dataset while each container loads only one
    scenario)."""
    scenarios = discover_scenarios(split)
    if requested and requested != "all":
        if requested not in scenarios:
            raise ValueError(
                f"REPLAY_SCENARIO {requested!r} not available for split {split!r}. "
                f"Present: {scenarios}"
            )
        return requested
    idx = _stable_index(vehicle_id, len(scenarios))
    return scenarios[idx]


def _stable_index(vehicle_id: str, n: int) -> int:
    """Deterministic per-container index. Uses the numeric suffix when there
    is one (vehicle_03 -> 3) so a scaled fleet spreads evenly and
    reproducibly; falls back to a stable hash of the whole string."""
    digits = "".join(filter(str.isdigit, vehicle_id))
    if digits:
        return int(digits) % n
    return (sum(ord(c) for c in vehicle_id)) % n


def load_sender_sequence(
    scenario: str,
    split: str,
    subset: str,
    vehicle_id: str,
    label_equals: Optional[str] = None,
    label_not_equals: Optional[str] = None,
) -> tuple[list[dict], str]:
    """
    Two-pass load of ONE real sender's message sequence.

    Parameters
    ----------
    subset            : the subset to draw from, e.g. "highway_2_dosAttack"
                         or the scenario name itself for the benign baseline
    label_equals      : keep only rows the dataset labels exactly this (used
                         by the attacker to get genuinely malicious senders —
                         most senders in an attack subset are benign
                         background traffic)
    label_not_equals  : inverse filter (unused today; here so the benign side
                         can exclude labelled attackers if it ever replays
                         from an attack subset)

    Returns
    -------
    (rows, source_sender_id) — rows is a list of dicts over SENDER_COLS,
    ordered by rcvTime_ns.
    """
    import pyarrow.dataset as pads

    split_dir = dataset_root() / scenario / split
    files = sorted(split_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files found under {split_dir}")

    dset = pads.dataset([str(f) for f in files], format="parquet")

    filt = pads.field("subset") == subset
    if label_equals is not None:
        filt = filt & (pads.field("label") == label_equals)
    if label_not_equals is not None:
        filt = filt & (pads.field("label") != label_not_equals)

    # ── Pass 1: index scan — count DISTINCT messageID per sender ──────────
    # H.74. This used to count ROWS, and rows are not messages: the flat table
    # carries one row per RECEIVING vehicle, so the count was inflated by the
    # number of vehicles in range. Measured on Test, per scenario:
    #
    #     scenario     rows        distinct msgs   inflation
    #     highway_7    3,011,370      43,391        69.4x
    #     urban_7      4,653,931      86,813        53.6x
    #     urban_2        406,801     113,779         3.6x
    #     highway_2       44,259      18,892         2.3x
    #
    # A threshold of WINDOW_SIZE against a raw row count therefore meant "at
    # least 6.5 real messages" on highway_2 and "at least 0.2" on highway_7 —
    # the guard's strictness varied 30x with the MAP, and on the dense
    # scenarios it excluded nothing at all. Senders delivering as few as ONE
    # message passed it, and Stage 2 can never fill a window from those, so the
    # container reported subtype 'unknown' forever. That is what produced 0-1%
    # exact naming for zeroSpeedReport at low penetration (FINDINGS 18.8).
    #
    # Done as a single Arrow hash aggregate rather than the previous per-batch
    # Python loop. Measured, this machine, warm cache, against the old loop at
    # _SCAN_BATCH: highway_7 7.60s/+211MB -> 0.58s/+56MB, urban_7
    # 12.42s/+285MB -> 5.37s/+283MB. Counting the RIGHT thing is cheaper than
    # counting the wrong one. Two alternatives were measured and rejected:
    # Python sets over both columns (10.18s warm, 61.69s cold), and a streaming
    # per-batch dedup (+382MB on urban_7 — worse, because urban_7's duplicates
    # mostly span batch boundaries).
    _t = dset.to_table(columns=["sender_id", "messageID"], filter=filt)
    _g = _t.group_by("sender_id").aggregate([("messageID", "count_distinct")])
    counts: dict[str, int] = dict(zip(
        _g.column("sender_id").to_pylist(),
        _g.column("messageID_count_distinct").to_pylist(),
    ))
    del _t, _g

    # Selection indexes into the FILTERED list, not the full one.
    #
    # A forward probe from a position in the full list was tried first, to keep
    # every already-sound draw where it was. It is WRONG: when two adjacent
    # slots are both short, two different containers probe forward onto the
    # SAME sender. Measured — attacker_01 and attacker_02 both landed on
    # veh_25305. Two containers replaying one trajectory under two identities
    # is a worse defect than the one being fixed, so distinctness wins over
    # continuity. Indexing the filtered list keeps `_stable_index`'s guarantee
    # that distinct numeric ids draw distinct senders while there are enough of
    # them, which is the property the fleet actually depends on.
    #
    # The cost is that EVERY container's draw moves, because len(eligible)
    # changes the modulus. Runs before H.74 are therefore not sender-for-sender
    # comparable with runs after it.
    all_senders = sorted(counts)
    if not all_senders:
        raise ValueError(
            f"No senders at all in {scenario}/{split}/{subset}"
            + (f" labelled {label_equals!r}" if label_equals else "")
        )

    eligible = sorted(sid for sid, n in counts.items() if n >= PREFERRED_MIN_MESSAGES)
    n_preferred = len(eligible)
    source_sender_id: Optional[str] = (
        eligible[_stable_index(vehicle_id, len(eligible))] if eligible else None
    )
    if source_sender_id is None:
        # Reachable for the first time now that the count is honest — under the
        # row-count version `eligible` was never empty, so this warning and the
        # HARD_MIN fallback below were DEAD CODE in every run ever done.
        short = sorted(sid for sid, n in counts.items() if n >= HARD_MIN_MESSAGES)
        if short:
            source_sender_id = short[_stable_index(vehicle_id, len(short))]
            logger.warning(
                f"[replay_source] No sender in {scenario}/{split}/{subset}"
                + (f" labelled {label_equals!r}" if label_equals else "")
                + f" has >={PREFERRED_MIN_MESSAGES} messages (a full Stage 2 window). "
                  f"Falling back to a shorter trace — this container will report "
                  f"subtype 'unknown' because Stage 2 can never fill its window."
            )
    if source_sender_id is None:
        raise ValueError(
            f"No sender with >={HARD_MIN_MESSAGES} messages in {scenario}/{split}/{subset}"
            + (f" labelled {label_equals!r}" if label_equals else "")
            + " (trafficCongestionSybil's one-shot phantoms legitimately hit this — "
              "see BUILD_PLAN.md Part E L9)"
        )

    # ── Pass 2: materialize only that sender's rows ───────────────────────
    # Still batched, and for a reason pass 1 no longer shares: pass 1 reads two
    # narrow columns, this reads all 17, so `to_table(filter=...)` decodes at
    # ROW-GROUP granularity before filtering, and on urban_7 it pulled hundreds
    # of MB into memory to return a few thousand rows. Streaming the scanner
    # and concatenating only the matching batches keeps peak memory to one
    # batch at a time. Measured: this is the difference between ~919MB and
    # ~370MB total process RSS on the worst-case scenario.
    import pyarrow as pa
    batches = [
        b for b in dset.scanner(
            columns=SENDER_COLS + ["messageID"],
            filter=filt & (pads.field("sender_id") == source_sender_id),
            batch_size=_SCAN_BATCH,
        ).to_batches()
        if b.num_rows
    ]
    if not batches:
        raise ValueError(
            f"Sender {source_sender_id!r} vanished between pass 1 and pass 2 in "
            f"{scenario}/{split}/{subset} — this should be impossible"
        )
    df = pa.Table.from_batches(batches).to_pandas()
    del batches
    # The raw table has ~2 rows per real message (one per receiving vehicle);
    # sender-side fields are identical across those copies, so dedup on
    # messageID recovers the true broadcast sequence.
    df = df.drop_duplicates(subset=["messageID"]).sort_values("rcvTime_ns")

    logger.info(
        f"[replay_source] {scenario}/{split}/{subset}"
        + (f" label={label_equals}" if label_equals else "")
        + f": {n_preferred}/{len(all_senders)} senders have a full "
          f"{PREFERRED_MIN_MESSAGES}-message window, picked {source_sender_id!r} "
          f"({len(df)} real messages)"
    )
    # Post-condition, cheap and worth having: pass 1 now counts the same thing
    # pass 2 delivers, so a disagreement means the two filters have drifted
    # apart. Under the row-count version these two numbers were unrelated by
    # construction and nothing noticed.
    if len(df) != counts[source_sender_id]:
        logger.warning(
            f"[replay_source] pass-1 count {counts[source_sender_id]} != pass-2 "
            f"delivered {len(df)} for {source_sender_id!r} — filters have drifted"
        )
    return df[SENDER_COLS].to_dict("records"), source_sender_id


# ─────────────────────────────────────────────────────────────────────────────
# H.79 — multi-identity load, for trafficCongestionSybil
# ─────────────────────────────────────────────────────────────────────────────
def load_multi_sender_sequence(
    scenario: str,
    split: str,
    subset: str,
    vehicle_id: str,
    n_identities: int,
    label_equals: Optional[str] = None,
) -> tuple[list[dict], list[str]]:
    """
    Load MANY senders' rows, interleaved by time, each row tagged with the
    sender it came from.

    WHY THIS EXISTS. `load_sender_sequence` draws ONE sender and the attacker
    replays it under ONE identity. For every other attack class that is
    faithful. For `trafficCongestionSybil` it is not, and H.46 measured the
    consequence: the dataset's Sybil attack is ~44,000 phantom identities
    sending ~1 message each, but the harness replayed one phantom's two
    messages in a loop under a single id, so the receiver's window FILLED and
    Stage 2 named it — 97.5% of Sybil verdicts were named, 79% of those into
    the wrong family. The runtime attack was not a Sybil attack at all.

    THE STRUCTURE IS THE ATTACK. What makes Sybil Sybil is the identity count,
    not the trajectory, so a faithful replay must carry many identities and the
    short per-identity traces that come with them. That is also why the result
    of using this is expected to be WORSE by every naming metric, and why the
    honest framing matters more than the number (option D, FINDINGS 14.4).

    NO WINDOW THRESHOLD IS APPLIED, deliberately. `PREFERRED_MIN_MESSAGES`
    exists so Stage 2 can fill a window; here, not filling one is the
    phenomenon being reproduced. Filtering for long traces would select
    precisely the senders that are least Sybil-like and rebuild the artefact
    this function exists to remove.

    Returns
    -------
    (rows, source_sender_ids) — rows carry an extra `_sybil_sender_id` key
    naming the original sender, ordered by rcvTime_ns ACROSS identities so the
    interleaving matches the recording.
    """
    import pyarrow as pa
    import pyarrow.dataset as pads

    split_dir = dataset_root() / scenario / split
    files = sorted(split_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files found under {split_dir}")
    dset = pads.dataset([str(f) for f in files], format="parquet")

    filt = pads.field("subset") == subset
    if label_equals is not None:
        filt = filt & (pads.field("label") == label_equals)

    _t = dset.to_table(columns=["sender_id", "messageID"], filter=filt)
    _g = _t.group_by("sender_id").aggregate([("messageID", "count_distinct")])
    counts: dict[str, int] = dict(zip(
        _g.column("sender_id").to_pylist(),
        _g.column("messageID_count_distinct").to_pylist(),
    ))
    del _t, _g

    all_senders = sorted(counts)
    if not all_senders:
        raise ValueError(
            f"No senders at all in {scenario}/{split}/{subset}"
            + (f" labelled {label_equals!r}" if label_equals else "")
        )

    # A CONTIGUOUS window of the sorted list, offset per container. Two
    # attackers must not share phantoms — that would put one identity on two
    # containers, which is the defect H.74 rejected the forward probe for.
    n_identities = max(1, min(int(n_identities), len(all_senders)))
    start = _stable_index(vehicle_id, len(all_senders))
    picked = [all_senders[(start + i) % len(all_senders)] for i in range(n_identities)]

    batches = [
        b for b in dset.scanner(
            columns=SENDER_COLS + ["messageID", "sender_id"],
            filter=filt & (pads.field("sender_id").isin(picked)),
            batch_size=_SCAN_BATCH,
        ).to_batches()
        if b.num_rows
    ]
    if not batches:
        raise ValueError(
            f"None of the {len(picked)} chosen Sybil identities returned rows in "
            f"{scenario}/{split}/{subset} — this should be impossible"
        )
    df = pa.Table.from_batches(batches).to_pandas()
    del batches
    # Dedup on (sender_id, messageID), NOT messageID alone. Phantom identities
    # number their messages independently, so messageID collides across them
    # and a single-column dedup would discard most of the fleet of identities —
    # silently turning the multi-identity attack back into a small one.
    df = (df.drop_duplicates(subset=["sender_id", "messageID"])
            .sort_values("rcvTime_ns"))

    rows = df[SENDER_COLS].to_dict("records")
    for r, sid in zip(rows, df["sender_id"].tolist()):
        r["_sybil_sender_id"] = sid

    per_identity = df.groupby("sender_id").size()
    logger.warning(
        f"[replay_source] MULTI-IDENTITY load {scenario}/{split}/{subset}"
        + (f" label={label_equals}" if label_equals else "")
        + f": {len(picked)} identities of {len(all_senders)} available, "
          f"{len(rows)} messages total, "
          f"{float(per_identity.mean()):.2f} messages per identity "
          f"(min {int(per_identity.min())}, max {int(per_identity.max())}). "
          f"Identities below WINDOW_SIZE={PREFERRED_MIN_MESSAGES} cannot fill a "
          f"Stage 2 window and will be reported as subtype 'unknown' — that is "
          f"the real structure of this attack, not a defect."
    )
    return rows, picked
