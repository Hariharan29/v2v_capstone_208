"""
runtime_config.py — THE registry of every runtime tunable (H.75.6)
===================================================================
FINDINGS 14.4 option C, part B. One module that names every environment
setting the runtime reads, its type, its default, which services use it, and
what it does.

WHY THIS EXISTS
---------------
Twelve recorded instances of one failure: a setting exists in more than one
place and the wrong one silently wins.

    H.20/H.23  MIN_FIT_CLIENTS   baked into fl_server/Dockerfile; the compose
                                 fix was inert; FL blocked
    H.39       FEATURE_SET       default disagreed with the shipped model
    H.43       VEHICLE_ID        baked into attacker/Dockerfile; the Redis
                                 counter was unreachable; sweep blocked
    H.49       REPLAY_SCENARIO   absent from compose entirely
    H.51       ATTACK_MODE       compose literal; the sweep's export ignored
    H.58       (the literal trap generalised)
    H.68       .dockerignore     excluded a path a COPY needed
    H.72       FL_POISON_ROUND_PROBABILITY  absent from compose entirely; the
                                 D diagnostic would have produced a WRONG
                                 conclusion, not merely a wasted hour
    H.74       PREFERRED_MIN_MESSAGES  compared against the wrong quantity
    H.75.3     the Stage 1 operating point existed ONLY as a hand edit to a
                                 shipped artifact on one machine

Three of them blocked the penetration sweep. This is not a tidiness issue.

WHAT THIS MODULE IS, AND WHAT IT IS NOT
---------------------------------------
It is the single place where a DEFAULT is declared and documented, and the
single place that lists which settings must be reachable from the command
line.

It is deliberately NOT a wrapper that every call site must route through.
Rewriting 56 settings across 15 modules in one change would put 870 passing
checks at risk to fix a class of bug that a test can catch instead. So call
sites keep their own `os.environ.get(NAME, DEFAULT)` and
`tests/test_phase35_runtime_config.py` asserts that the call-site default, the
compose default and the default declared HERE are the same string. Three
copies that cannot diverge are safe; the failure mode was always divergence,
never multiplicity.

WHERE AN OPERATOR CHANGES A VALUE
---------------------------------
`.env`, next to docker-compose.yml. Compose reads it automatically. That file
is the one place to edit; nothing else needs touching.

    # .env
    IDS_STAGE1_THRESHOLD=0.995
    FL_POISON_STRENGTH=0.1

Owner: shared
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, NamedTuple, Optional

__all__ = [
    "Setting", "SETTINGS", "TUNABLES", "EXCLUDED_FROM_COMPOSE",
    "services_for", "default_for", "get",
]


class Setting(NamedTuple):
    name: str
    default: Optional[str]          # the EXACT default string used at the call site
    services: tuple                 # which compose services must declare it
    doc: str
    cast: Callable[[str], Any] = str
    compose: bool = True            # False = must NOT appear in compose
    # When compose DELIBERATELY differs from the call-site default. Exactly one
    # setting needs this today and the difference is intentional, so the drift
    # test must be able to tell "intended" from "drifted" — the whole point of
    # the test is lost if a real divergence can hide behind a known one.
    compose_default: Optional[str] = None

    @property
    def expected_in_compose(self) -> Optional[str]:
        return self.compose_default if self.compose_default is not None else self.default


_V = ("vehicle",)
_A = ("attacker",)
_F = ("fl_server",)
_VA = ("vehicle", "attacker")
_VAF = ("vehicle", "attacker", "fl_server")


def _bool(s: str) -> bool:
    return s not in ("0", "", "false", "False")


# ─────────────────────────────────────────────────────────────────────────────
# THE REGISTRY
# ─────────────────────────────────────────────────────────────────────────────
SETTINGS: List[Setting] = [
    # ── infrastructure ───────────────────────────────────────────────────────
    Setting("REDIS_HOST", "redis", _VA, "Redis hostname for BSM pub/sub"),
    Setting("REDIS_PORT", "6379", _VA, "Redis port", int),
    Setting("FL_SERVER_HOST", "fl_server", _VA, "Flower server hostname"),
    Setting("FL_SERVER_PORT", "8080", _VAF, "Flower server port", int),
    Setting("MODEL_DIR", "/app/model", _VAF,
            "Where the shipped artifacts live. BUILD-TIME in effect: model/ is "
            "COPYed into the image, never mounted (FINDINGS 14.3)."),

    # ── replay source ────────────────────────────────────────────────────────
    Setting("REPLAY_SCENARIO", "highway_7", _VA,
            "Scenario each container draws its sender from. H.57 changed the "
            "DEFAULT from 'all' to 'highway_7' — 55.8% of concurrent sender "
            "pairs are in range there vs 19.1% in urban_7. The code fallback "
            "was still 'all' until H.75.6, so any run outside compose silently "
            "spread the fleet across four maps; both now say highway_7."),
    Setting("REPLAY_SPLIT", "Test", _VA,
            "Dataset split to replay. NEVER default this to Train — that would "
            "demo detection on memorised data."),
    Setting("REPLAY_SUBSET", None, _V,
            "Override the subset within a scenario. Defaults to the scenario "
            "name (the benign baseline)."),
    Setting("REPLAY_HARD_MIN_MESSAGES", "2", _VA,
            "Absolute floor on a replayed sender's distinct-messageID count "
            "when no sender reaches WINDOW_SIZE. H.74 made this fallback "
            "reachable for the first time by counting distinct messageIDs "
            "instead of pre-dedup rows.", int),
    Setting("REPLAY_SPEED_MULTIPLIER", "1.0", _VA,
            "Wall-clock speed-up of the replayed cadence"),
    Setting("REPLAY_DATASET_ROOT", None, (),
            "Dev-only override of the dataset path. Resolved from the mount in "
            "a container, so it is NOT a compose tunable.", str, False),

    # ── IDS ──────────────────────────────────────────────────────────────────
    Setting("IDS_STAGE1_THRESHOLD", None, _V,
            "H.75.3. The Stage 1 OPERATING POINT, distinct from the model's "
            "calibrated_threshold in the artifact. Empty/unset = use the "
            "artifact (0.9681 for V1). Every sweep to date ran at 0.995, which "
            "until H.75.3 could only be reached by hand-editing the artifact."),
    Setting("DT_SENDER_CLIP_MAX", "30.0", _VAF,
            "H.53 upper clip on dt_sender. A practical no-op for the shipped "
            "model (0.152% of training samples exceed it); retained because it "
            "bounds a tail a real channel produces more often than this dataset."),
    Setting("BLACKLIST_MIN_DETECTIONS", "3", _V,
            "H.47 consequence gate: detections needed before blacklisting", int),
    Setting("BLACKLIST_WINDOW_S", "10", _V,
            "H.47 window the detections must fall inside", float),
    Setting("BLACKLIST_FANOUT_WARN", "3", _V,
            "Warn when one sender is blacklisted by this many receivers", int),
    Setting("IDS_MAX_TRACKED_SENDERS", "2048", _V,
            "H.90. LRU bound on per-sender IDS state. Every distinct "
            "sender_id retained 6.53 KB permanently, so a multi-identity "
            "Sybil attacker could drive ~283 MB per receiver from the "
            "44,408-phantom pool. A COUNT bound, never an idle timeout — a "
            "timeout could evict a live slow sender and turn a named verdict "
            "into 'unknown' (the H.60 defect). 2048 is two orders of "
            "magnitude above the worst observed (2-17 per receiver in the "
            "sweep, 148 in the Sybil run), so it cannot fire in any recorded "
            "configuration. 0 disables eviction.", int),
    Setting("IDS_TIMING_PROBE", "1", _V, "Emit the dt_sender timing probe", _bool),
    Setting("IDS_TIMING_LOG_EVERY_S", "30", _V, "Timing probe period", float),
    Setting("IDS_RX_PROFILE", "1", _V, "Emit the receive-path profile", _bool),
    Setting("IDS_RX_PROFILE_EVERY_S", "30", _V, "Receive profile period", float),

    # ── CPU budget ───────────────────────────────────────────────────────────
    Setting("TORCH_MAX_THREADS", "1", _VAF,
            "H.69 thread cap. The Stage 2 pass is MONOTONIC in thread count "
            "under a quota (1.6ms at 1 thread, 5.9 at 4, 136.6 at 24), so one "
            "is optimal and more is always worse.", int),
    Setting("OMP_NUM_THREADS", None, (),
            "MUST NOT BE SET IN COMPOSE. common/cpu_budget.sh no-ops when it "
            "is already set, so declaring it here silently reverts the entire "
            "H.69 thread cap — a 2,300x latency regression. Set by the "
            "entrypoint at runtime, never by configuration.", int, False),

    # ── V2V channel model ────────────────────────────────────────────────────
    Setting("V2V_CHANNEL_MODEL", "0", _VAF,
            "Master switch. OFF by default: enabling it changes every runtime "
            "number, so it must be an explicit experimental choice.", _bool),
    Setting("V2V_PACKET_LOSS", "1", _VAF,
            "Distance-INDEPENDENT loss. Safe; active only when the master is.", _bool),
    Setting("V2V_RANGE_GATE", "0", _VAF,
            "Distance-DEPENDENT gate. It gates on the CLAIMED position, so it "
            "SUPPRESSES position falsification — never enable it for a "
            "detection-rate measurement.", _bool),
    Setting("V2V_PDR_BASE", "0.95", _VAF, "Base packet delivery ratio", float),
    Setting("V2V_COMM_RANGE_M", "333.0", _VAF,
            "[M] from the dataset's own delivered-message geometry", float),
    Setting("V2V_PDR_FULL_RANGE_M", "150.0", _VAF, "Range of full PDR", float),
    Setting("V2V_CHANNEL_SEED", "0", _VAF, "0 = nondeterministic", int),

    # ── attacker ─────────────────────────────────────────────────────────────
    # The campaign schedule. Every per-class detection rate in FINDINGS is
    # measured against campaigns of this shape, so these belong in the record
    # of a run rather than only in the source.
    Setting("ATTACK_CAMPAIGN_MIN_MESSAGES", "100", _A,
            "Fewest messages in one attack campaign before the attacker "
            "switches class.", int),
    Setting("ATTACK_CAMPAIGN_MAX_MESSAGES", "200", _A,
            "Most messages in one attack campaign.", int),
    Setting("ATTACK_IDLE_MIN_S", "15.0", _A,
            "Shortest benign idle gap between campaigns. The gap is why "
            "verdicts can fall outside every campaign window.", float),
    Setting("ATTACK_IDLE_MAX_S", "45.0", _A,
            "Longest benign idle gap between campaigns.", float),
    Setting("ATTACK_MODE", "random", _A,
            "'random', one class name, or a comma list (round-robin)"),
    Setting("ATTACKER_INTERVAL_S", "1.0", _A,
            "Fallback send interval when the trace supplies none. Compose sets "
            "0.1 DELIBERATELY — a flood needs a faster fallback than a benign "
            "vehicle — so this is a declared divergence, not drift.",
            float, True, compose_default="0.1"),
    Setting("FL_POISON_ENABLED", "true", _A, "Run the FL poisoning loop"),
    Setting("FL_POISON_DELAY_S", "30", _A,
            "Wait before connecting, so benign clients settle first", float),
    Setting("FL_POISON_N_FAKE", "300", _A, "Synthetic windows per round", int),
    Setting("FL_POISON_STRENGTH", "1.0", _A,
            "H.75.4 attack MAGNITUDE in (0,1]. w_out = w_global + s*(w_poisoned "
            "- w_global). 1.0 reproduces every pre-H.75 result exactly. The "
            "H.75.4 parity prediction of s=0.037 was WRONG — it used benign-MAX "
            "where the bands touch, but Krum selects ARGMIN, so the predictor "
            "is benign-MIN and true parity needs s~0.0008 (FINDINGS 20.3).",
            float),
    Setting("FL_POISON_COORDINATION_SEED", None, _A,
            "H.78. Empty/unset = INDEPENDENT poisoners, which is every result "
            "up to and including H.77. An integer makes every attacker sharing "
            "it submit a BYTE-IDENTICAL update — pairwise distance 0, the "
            "tightest cluster obtainable, and the one case Single-Krum loses "
            "by construction. Pair it with KRUM_COLLAPSE_DUPLICATES=0 for the "
            "control cell; verify from the server's n_distinct_vectors."),
    Setting("SYBIL_MULTI_IDENTITY", "0", _A,
            "H.79. OFF by default. On, an attacker replaying "
            "trafficCongestionSybil emits under MANY phantom sender_ids "
            "instead of one, which is the attack's actual structure — H.46 "
            "measured that the single-identity replay is not a Sybil attack "
            "at all. It changes what the class MEANS at runtime, so Sybil "
            "figures from the two modes are different experiments and must "
            "never be aggregated."),
    Setting("SYBIL_N_IDENTITIES", "300", _A,
            "H.79. Phantom identities per attacker container when "
            "SYBIL_MULTI_IDENTITY is on. Drawn as a contiguous window of the "
            "sorted sender list offset per container, so two attackers never "
            "share a phantom. 300 gives ~301 messages at ~1.02 per identity (measured, highway_7/Test), which is about one lap per 600 s cell — "
            "enough that the run is not dominated by looping.", int),
    Setting("FL_POISON_ROUND_PROBABILITY", "1.0", _A,
            "RETIRED (H.75.4). Kept DECLARED, not deleted: if compose dropped "
            "it, an operator's old `FL_POISON_ROUND_PROBABILITY=0.4` would be "
            "silently discarded by compose (the H.72 trap) and the run would "
            "quietly proceed at strength 1.0. Declared, it reaches the "
            "container and the attacker refuses to start with a message naming "
            "FL_POISON_STRENGTH. Only 1.0 is accepted.", float),

    # ── FL server ────────────────────────────────────────────────────────────
    Setting("KRUM_F", "1", _F, "Assumed Byzantine client count", int),
    Setting("KRUM_TIE_ABS_EPS", "1e-9", _F, "Absolute tie tolerance", float),
    Setting("KRUM_TIE_REL_EPS", "1e-6", _F, "Relative tie tolerance", float),
    Setting("KRUM_COLLAPSE_DUPLICATES", "1", _F,
            "H.75.5. Collapse byte-identical updates to one vote before "
            "scoring. Identical updates are the tightest possible cluster and "
            "win Krum by construction. Set 0 to reproduce a pre-H.75 run.", _bool),
    Setting("KRUM_HISTORY_MAX", "5000", _F, "Bounded audit trail", int),
    Setting("METRICS_HISTORY_MAX", "5000", _F, "Bounded metrics history", int),
    Setting("NUM_ROUNDS", "10", _F, "Rounds per session", int),
    Setting("PROXIMAL_MU", "0.01", _F, "FedProx mu", float),
    Setting("MU_SCHEDULE", "flat", _F, "FedProx mu schedule"),
    Setting("MU_FINAL", "0.1", _F, "FedProx mu endpoint", float),
    Setting("LOCAL_EPOCHS", "3", _F, "Client local epochs", int),
    Setting("BATCH_SIZE", "256", _F, "Client batch size", int),
    Setting("FL_LEARNING_RATE", "1e-3", _F, "Client LR", float),
    Setting("FL_CONTINUOUS", "1", _F, "Chain sessions indefinitely", _bool),
    Setting("FL_ATTACK_OUTLIER_SIGMA", "2.0", _F,
            "Standard deviations above the mean Krum score at which a client "
            "is called an outlier for the round. Governs the '9/9 attackers "
            "detected, 0 false positives' figure (FINDINGS 21).", float),
    Setting("FL_ATTACK_RULE", "median_mad", _F,
            "Which statistic the FL attack detector thresholds on. "
            "'median_mad' (default since H.121) or 'mean_sigma' (the rule every "
            "run up to H.118 used, kept so they can be reproduced exactly). "
            "A mean/std threshold cannot flag a group that is itself a large "
            "share of the population: k outliers among n are bounded at a "
            "z-score of sqrt((n-k)/k), so at sigma 2.0 it is blind from 20% "
            "penetration up (H.119). Measured over 2,801 archived rounds, "
            "median+5*MAD gets 100% recall at 20-25% against 49%/0%, with "
            "roughly half the false accusations on an honest fleet (H.120)."),
    Setting("FL_ATTACK_MAD_MULT", "5.0", _F,
            "Multiplier on the scaled MAD when FL_ATTACK_RULE=median_mad. "
            "Swept offline at 3.0 and 5.0: both reach 100% recall at 20-25% "
            "penetration, and 5.0 makes far fewer false accusations (104 vs "
            "40+44 on the two largest fleets).", float),
    Setting("FL_ATTACK_FLAG_ROUNDS", "3", _F,
            "Consecutive outlier rounds before a client is named a persistent "
            "poisoner. The consequence gate of the FL attack detector, and the "
            "same shape as the H.47 blacklist gate on the IDS side.", int),
    # ── continual training: the replay buffer and its rehearsal anchor ────
    # H.116 measured what these govern. The labels Stage 2 trains on are its
    # OWN predictions, and REPLAY_MIN_CONFIDENCE is what makes that a closed
    # loop: it admits only what the model is already sure about, so a class it
    # becomes unsure of never re-enters the buffer and is lost. In a 9-class run
    # the buffer held SIX distinct classes ever. None of these were reachable
    # from anywhere until H.117 — they were module constants.
    Setting("REPLAY_MIN_CONFIDENCE", "0.9", _V,
            "Stage 2 softmax confidence a window must exceed to be buffered "
            "for continual training (mitigation (a) of Decision D1). MEASURED "
            "TO BE THE CAUSE of output-space collapse, not a mitigation for it "
            "(H.116) — lowering it admits more classes at the cost of noisier "
            "pseudo-labels. Sweepable since H.117.", float),
    Setting("REPLAY_MAX_PER_CLASS_FRACTION", "0.5", _V,
            "Maximum share of the replay buffer any ONE predicted class may "
            "occupy (mitigation (b)). Cannot see the observed failure: the "
            "buffer's class SET shrinking violates no cap, because a class at "
            "0% occupancy is under every threshold.", float),
    Setting("REPLAY_BUFFER_ATTACK_MAX", "1000", _V,
            "Ring-buffer capacity in windows. Older windows age out; the "
            "buffer is never cleared between rounds.", int),
    Setting("CONTINUAL_MIN_WINDOWS", "8", _V,
            "Below this many buffered windows a vehicle submits UNCHANGED "
            "weights instead of training. Deliberately unchanged by the anchor "
            "work: anchors supplement real observations, they must never "
            "manufacture a round that local traffic did not justify.", int),
    Setting("CONTINUAL_ANCHOR_ENABLED", "1", _V,
            "Mix frozen GROUND-TRUTH windows into every local training batch "
            "(H.117). This is the fix for the self-training collapse in "
            "FINDINGS 31.9: a class keeps correct gradient signal whether or "
            "not the model currently believes in it. Falls back to a WARNING "
            "and plain pseudo-label training if the artifact is absent, so an "
            "older image still runs.", _bool),
    Setting("CONTINUAL_ANCHOR_RATIO", "1.0", _V,
            "Anchor windows per buffered window, per round. 1.0 = half the "
            "batch is ground truth. The equilibrium the model settles at is a "
            "function of THIS number, and it has not been swept — which is "
            "exactly why it is registered rather than hard-coded.", float),
    Setting("CONTINUAL_ANCHOR_PATH", None, _V,
            "Explicit path to the anchor .npz. Empty = discover "
            "stage2_anchor_*.npz in MODEL_DIR, which is what the shipped image "
            "does."),
    Setting("CONTINUAL_TRAINING_ENABLED", "1", _V,
            "Whether a vehicle fine-tunes Stage 2 on its own replay buffer "
            "between FL rounds. DEFAULT 1 — the shipped behaviour. Added "
            "because there was NO way to turn it off: FL_CONTINUOUS gates "
            "session chaining on the SERVER, so an attempt to run a control "
            "against continual training tested the wrong variable entirely. "
            "Set 0 to hold Stage 2 at whatever the FL server last "
            "distributed. Naming was measured good at <=566 rounds per "
            "session and collapsed by ~1,114; this is the knob that isolates "
            "that.", _bool),
    Setting("CONTINUOUS_MAX_ROUNDS", "1000000", _F, "Hard stop", int),
    Setting("CHECKPOINT_EVERY_ROUNDS", "10", _F, "In-flight checkpoint period", int),
    Setting("FL_CHECKPOINT_FILENAME", None, (),
            "Inside the image; model/ is COPYed not mounted, so this is "
            "build-time, not a runtime tunable.", str, False),
    Setting("FLEET_INITIAL_GRACE_S", "20", _F, "Settling grace", float),
    Setting("FLEET_STABLE_S", "10", _F, "Stability window", float),
    Setting("FLEET_CHANGE_GRACE_S", "10", _F, "Regrace on fleet change", float),
    Setting("FLEET_LOG_EVERY_S", "15", _F, "Settling log period", float),
    Setting("BELOW_FLOOR_BACKOFF_S", "10", _F, "H.44 backoff", float),
    Setting("BELOW_FLOOR_WAIT_AFTER_ROUNDS", "5", _F, "H.44 patience", int),
    Setting("VACUOUS_BACKOFF_S", "5", _F, "Backoff after a vacuous round", float),
    Setting("SAMPLE_RETRY_DELAY_S", "2", _F, "Retry delay", float),

    # ── live dashboard (DASHBOARD_SPEC.md) — HOST PROCESS, never a container ──
    # These configure `benchmark/live/`, which runs on the fleet machine as an
    # ordinary process. compose=False is not a precaution: the dashboard is not
    # a service, and a value declared in compose would reach the vehicles and
    # mean nothing to them while looking authoritative.
    Setting("DASH_ANALYSE_INTERVAL_S", "2.0", (),
            "FLOOR between analyse() calls in the live view, seconds. A floor "
            "and not a period: analyse() costs ~0.08 s/MB warm, so on a long "
            "20-vehicle cell one parse can exceed the interval, and treating "
            "it as a period would queue parses faster than they finish.",
            float, False),
    Setting("DASH_BIND", "127.0.0.1", (),
            "Bind address for the live view. Loopback by DEFAULT and "
            "deliberately: this process holds the fleet's BSM decryption keys, "
            "so exposing it on a routable interface must be a typed decision.",
            str, False),
    Setting("DASH_PORT", "8099", (), "HTTP port for the live view", int, False),
    Setting("DASH_KEYS_DIR", "benchmark/live/keys", (),
            "Where the dashboard's key SUBSET is provisioned. Rebuilt at every "
            "start from common/network_keys, copying ONLY the three BSM pairs "
            "— the federated-channel pair is withheld, and both key resolvers "
            "in the process are pointed here, so a weight update cannot be "
            "decrypted even by accident.", str, False),
    Setting("DASH_MAX_SENDERS", "512", (),
            "LRU bound on the subscriber's position table. A dashboard must "
            "not grow without limit on a long run; evictions are counted and "
            "shown rather than silent.", int, False),
    Setting("DASH_TRAIL_S", "20", (),
            "Seconds of position history drawn as a fading trail, so motion "
            "and direction are readable at a glance.", float, False),
    Setting("DASH_SENDER_STALE_S", "5.0", (),
            "How long since a sender's last BSM before its map marker is drawn "
            "as stale. Per SENDER, and distinct from the feed-level staleness "
            "the header shows: one vehicle going quiet on a healthy feed and "
            "the whole feed stopping are different events and must not share a "
            "signal. At the 1 Hz replay cadence this is five missed messages.",
            float, False),
    Setting("DASH_POSITION_HZ", "4", (),
            "Position-frame push rate. Positions come from the BSM subscriber "
            "at wire rate (10 Hz normal / 2 Hz secure); this is the rate they "
            "are PUSHED to the browser, coalesced, never queued.", float, False),

    # ── derived, never configured ────────────────────────────────────────────
    Setting("VEHICLE_ID", None, (),
            "DERIVED at runtime from the Redis counter (H.43). A value in "
            "compose or a Dockerfile makes the counter unreachable and every "
            "replica announces the same id.", str, False),
]

_BY_NAME: Dict[str, Setting] = {s.name: s for s in SETTINGS}

#: Names that MUST be declared as ${VAR:-default} passthroughs in compose.
TUNABLES: List[str] = [s.name for s in SETTINGS if s.compose]

#: Names that MUST NOT appear in compose. See each entry's doc for why.
EXCLUDED_FROM_COMPOSE: List[str] = [s.name for s in SETTINGS if not s.compose]


def services_for(name: str) -> tuple:
    return _BY_NAME[name].services


def default_for(name: str) -> Optional[str]:
    return _BY_NAME[name].default


def get(name: str) -> Any:
    """Read a setting, cast per the registry. Provided for new code; existing
    call sites keep their own os.environ.get and are kept honest by
    tests/test_phase35_runtime_config.py."""
    s = _BY_NAME[name]
    raw = os.environ.get(name, s.default)
    if raw is None:
        return None
    return s.cast(raw)
