"""
server.py — Flower FL Server with Krum + FedProx
=================================================
Implements the FL aggregation server for the V2V IDS system.

Key design decisions (per build plan):
  - Aggregation: Single-Krum (NOT FedAvg) — see krum.py for full explanation
  - FedProx: server supplies proximal_mu in fit_config; clients apply the
    proximal loss term locally (see fedprox.py for boundary docs)
  - Blacklist: vehicles flagged as attackers by IDS are excluded from rounds
    by tracking their client IDs. The attacker container participates in
    BSM generation but its FL update (if it sends one) is rejected here.

Indefinite operation (BUILD_PLAN.md Phase 7):
  Flower's fl.server.start_server() is fundamentally a fixed-round-count,
  one-shot call — it returns once its ServerConfig(num_rounds=N) rounds
  complete, and there is no built-in "run forever" mode. To get indefinite
  operation without forking Flower, main() wraps start_server() in an outer
  Python loop: each iteration is one CHECKPOINTED SESSION of NUM_ROUNDS
  rounds. After a session ends, the current global weights are (a) saved to
  disk (MODEL_DIR/fl_checkpoint.pt) so a full process restart resumes
  FL progress instead of restarting from the Phase 1 baseline, and (b)
  written back into strategy.initial_parameters so the NEXT start_server()
  call (same strategy instance, reused across sessions — this is what makes
  the Krum history / aggregation metrics / attack-detector state continuous
  across the whole indefinite runtime, not reset every session) resumes
  from where this session left off, rather than Flower's default behaviour
  of re-seeding from whatever self.initial_parameters was at construction
  time (Flower's FedAvg.initialize_parameters() clears that reference to
  None after its first read, so it MUST be re-set before every session).
  Clients (vehicle.py's persistent _fl_client_loop, attacker.py's
  _fl_poisoning_loop) detect the resulting disconnect when a session ends
  and reconnect for the next one — this is expected, ongoing behaviour.

Owner: Member B
"""

from __future__ import annotations
import json
import time
import logging
import os
import sys
from collections import OrderedDict, deque
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple, Union

import numpy as np
import flwr as fl
from flwr.common import (
    FitRes,
    Parameters,
    Scalar,
    ndarrays_to_parameters,
    parameters_to_ndarrays,
)
from flwr.server.client_proxy import ClientProxy
from flwr.server.strategy import FedAvg

from krum                  import krum_select_with_scores
from fedprox               import make_fit_config, make_evaluate_config
from aggregation_metrics   import AggregationMetricsCollector
from attack_detector       import FLAttackDetector, FLAG_CONSECUTIVE_ROUNDS

sys.path.insert(0, "/app")
from common.fl_crypto import wrap_for_wire, unwrap_from_wire
from common.model_tcn import TCNClassifier
from common.class_taxonomy import STAGE2_CLASS_NAMES
from common.constants import (
    NUMERIC_FEATURE_COLS,
    CATEGORICAL_FEATURE_COLS,
    DRIVERS_PROFILE_TO_CODE,
)

# H.66: second line of defence. fl_server has NO entrypoint
# (`CMD ["python", "server.py"]`), so common/cpu_budget.sh never runs here and
# this is the only place the thread pool gets sized to the cgroup.
try:
    from common.cpu_budget import configure as _configure_cpu_budget
    _configure_cpu_budget()
except Exception:  # noqa: BLE001  never block startup on this
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("fl_server")

# ── Configuration from environment variables ──────────────────────────────────
# NUM_ROUNDS: rounds PER CHECKPOINTED SESSION (Phase 7 — no longer "total
# rounds, then exit forever"; the outer loop in main() chains sessions
# indefinitely, checkpointing between each).
NUM_ROUNDS         = int(os.environ.get("NUM_ROUNDS",        "10"))
KRUM_F             = int(os.environ.get("KRUM_F",            "1"))    # assumed Byzantine clients
# ── The floor is ONE number (H.23) ───────────────────────────────────────────
# Krum's mathematical minimum client count is f+3 (n > f+2), because each
# client's score sums its k = n-f-2 nearest distances: at n = f+2, k = 0, every
# score ties at 0.0 and "selection" degenerates to whichever index sorts first.
#
# This value is enforced in TWO places that must agree:
#   1. our own below-floor guard in configure_fit/configure_evaluate, and
#   2. Flower's client_manager.sample(min_num_clients=min_available_clients),
#      which BLOCKS (wait_for, 24h timeout) rather than returning short.
#
# H.22 let them disagree — the guard checked KRUM_F+3=4 while Flower's sampler
# enforced a baked-in 10 — so the guard passed at 4 clients and the round then
# blocked forever inside sample(). A guard that checks a different number from
# the thing it is guarding is decorative.
#
# Hence max(), not a plain default: an env var may RAISE the floor (a
# deployment that wants a bigger cohort than Krum strictly needs) but can never
# lower it below the point where Krum stops being Krum.
_KRUM_MIN_CLIENTS  = KRUM_F + 3


def _floor_env(name: str) -> int:
    """Read a client-count floor from env, clamped up to Krum's minimum."""
    raw = os.environ.get(name)
    if raw is None:
        return _KRUM_MIN_CLIENTS
    val = int(raw)
    if val < _KRUM_MIN_CLIENTS:
        logger.warning(
            f"[Config] {name}={val} is below Krum's mathematical minimum "
            f"(krum_f+3={_KRUM_MIN_CLIENTS}); raising it to {_KRUM_MIN_CLIENTS}. "
            f"Lower KRUM_F if you genuinely want a smaller cohort."
        )
        return _KRUM_MIN_CLIENTS
    return val


MIN_FIT_CLIENTS    = _floor_env("MIN_FIT_CLIENTS")
MIN_AVAIL_CLIENTS  = _floor_env("MIN_AVAIL_CLIENTS")
# MIN_EVAL_CLIENTS used to default to a hardcoded 5, which broke a 4-vehicle
# fleet on its own even once everything else was right.
MIN_EVAL_CLIENTS   = _floor_env("MIN_EVAL_CLIENTS")
PROXIMAL_MU        = float(os.environ.get("PROXIMAL_MU",     "0.01"))
LOCAL_EPOCHS       = int(os.environ.get("LOCAL_EPOCHS",      "3"))
BATCH_SIZE         = int(os.environ.get("BATCH_SIZE",        "256"))
FL_SERVER_PORT     = int(os.environ.get("FL_SERVER_PORT",    "8080"))
MODEL_DIR          = os.environ.get("MODEL_DIR", "/app/model")
CHECKPOINT_FILENAME = os.environ.get("FL_CHECKPOINT_FILENAME", "fl_checkpoint.pt")

# ── Fleet settling (H.20 option 2B, redesigned in H.22) ──────────────────────
# H.20 used a single wall-clock window opened when the server booted. A real
# run proved that wrong: the window ran 19:10:02-19:10:32 while the first
# vehicle only finished loading its LightGBM + TCN models at 19:10:43. It
# observed ZERO clients for its entire life, then fell through into a silent
# infinite block. Container boot measured 41-80 s, so no fixed window chosen
# in advance is safe.
#
# The clock now starts when the FIRST client appears, not when the server does:
#
#   phase 1  wait for the first client            (no timer at all)
#   phase 2  grace, let the rest arrive           FLEET_INITIAL_GRACE_S
#   phase 3  require an unchanged count for       FLEET_STABLE_S
#            any change -> FLEET_CHANGE_GRACE_S, then phase 3 again
#
# Phase 1 is deliberately untimed: "how long does a container take to boot" is
# not knowable here, but "a client has connected" is observable.
FLEET_INITIAL_GRACE_S = int(os.environ.get("FLEET_INITIAL_GRACE_S", "20"))
FLEET_CHANGE_GRACE_S  = int(os.environ.get("FLEET_CHANGE_GRACE_S",  "10"))
FLEET_STABLE_S        = int(os.environ.get("FLEET_STABLE_S",        "10"))
# How often to report progress while waiting. Without this the server looked
# hung for 4m34s in the run that motivated all of the above.
FLEET_LOG_EVERY_S     = int(os.environ.get("FLEET_LOG_EVERY_S",     "15"))
# Retry delay after an empty sample (H.21). Short: the disconnect race resolves
# as soon as the manager's registry and num_available() agree again.
SAMPLE_RETRY_DELAY_S  = float(os.environ.get("SAMPLE_RETRY_DELAY_S", "2"))

# ── Round-quality gates (H.24) ───────────────────────────────────────────────
# Three real runs on 2026-08-06 produced 268 Krum selections of which 257 chose
# a client reporting samples=0 — an update from a vehicle whose replay buffer
# was empty, i.e. the unchanged global model handed straight back. The server
# logged every one of them as "valid Krum selection", because the only test was
# a client COUNT.
#
# Two distinct failure modes hide behind that count:
#
#   VACUOUS  every client reports 0 samples. All updates are byte-identical, so
#            every pairwise distance is 0, every Krum score ties at 0.0, and
#            "selection" is whichever index sorts first. 27/29, 109/156 and
#            78/82 rounds in the three runs.
#
#   NO-OP    SOME clients have data and some do not. The empty ones are still
#            mutually identical, so they form the tightest possible cluster and
#            Krum — which by construction picks the tightest cluster — prefers
#            them over the clients that actually trained. 44 of the 47
#            genuinely-separated rounds in the 1.0-cpu run went this way.
#            Krum rejected the attacker correctly and then selected a no-op.
#
# Neither is a Krum bug. Krum is doing exactly what it promises; the promise
# just does not mean "learning happened".
KRUM_TIE_ABS_EPS = float(os.environ.get("KRUM_TIE_ABS_EPS", "1e-9"))
KRUM_TIE_REL_EPS = float(os.environ.get("KRUM_TIE_REL_EPS", "1e-6"))

# ── H.75.5: collapse byte-identical updates before scoring ────────────────────
# Single-Krum picks the client whose update sits in the tightest cluster. m
# clients submitting the SAME vector are therefore at pairwise distance 0 and
# form the tightest cluster obtainable, so they win by construction — the
# aggregator lets one update vote m times. That is a genuine weakness, not a
# harness quirk: it is the FL analogue of a Sybil attack, and colluding clients
# can exploit it deliberately by agreeing on one vector.
#
# It also fired accidentally throughout this project. Before H.75.4 an attacker
# that declined to poison returned the received global model unchanged, so
# every abstainer in a round was byte-identical (H.71.3). The empty-buffer
# filter above catches the num_samples==0 case only; those clients reported 50.
#
# Collapsing to one representative per distinct vector is the fix, and it is
# reported rather than silent. Default ON. Set to 0 to reproduce a pre-H.75
# run exactly.
KRUM_COLLAPSE_DUPLICATES = os.environ.get(
    "KRUM_COLLAPSE_DUPLICATES", "1") not in ("0", "", "false", "False")
# Pacing after a vacuous round. Without it the loop span 39 rounds/minute doing
# nothing at all, burning CPU that the vehicles need for IDS inference and
# filling the log with rounds that cannot be reported. Not a correctness knob —
# set to 0 to disable.
VACUOUS_BACKOFF_S = float(os.environ.get("VACUOUS_BACKOFF_S", "5"))
# H.43: separate knob for the BELOW-FLOOR path, which had no backoff at all
# and span at ~200 rounds/s in run1_v10. Longer than the vacuous backoff on
# purpose: a missing fleet does not reappear in milliseconds, and every
# skipped round costs two ERROR lines that can flood a log export.
BELOW_FLOOR_BACKOFF_S = float(os.environ.get("BELOW_FLOOR_BACKOFF_S", "10"))
# H.44: after this many DISTINCT below-floor rounds, stop retrying once per
# round and wait for the fleet instead (untimed, same as startup). Rounds are
# not free — they advance NUM_ROUNDS, drive checkpoint cadence, and inflate
# the analyser's FL counts, so a disconnected fleet should cost ONE wait, not
# an unbounded series of empty rounds. Set to 0 to disable and keep the
# per-round backoff only.
BELOW_FLOOR_WAIT_AFTER_ROUNDS = int(os.environ.get("BELOW_FLOOR_WAIT_AFTER_ROUNDS", "5"))

# ── Continuous operation (BUILD_PLAN H.20) ───────────────────────────────────
# Flower's start_server() is blocking and runs exactly num_rounds, then returns
# and tears down the gRPC server — which forces every client to reconnect. The
# session loop existed only to work around that.
#
# With FL_CONTINUOUS=1 the server instead runs one very long session and
# checkpoints from INSIDE aggregate_fit every CHECKPOINT_EVERY_ROUNDS rounds,
# so clients stay connected for the whole run. Set FL_CONTINUOUS=0 for the
# legacy session-per-checkpoint behaviour.
FL_CONTINUOUS          = os.environ.get("FL_CONTINUOUS", "1") == "1"
CHECKPOINT_EVERY_ROUNDS = int(os.environ.get("CHECKPOINT_EVERY_ROUNDS", str(NUM_ROUNDS)))

# H.56 defect 4 — ceiling on the in-memory Krum audit trail. The server is
# designed to run indefinitely (§6.4), so an unbounded per-round list is a slow
# leak. 5000 rounds of history is far more than any consumer reads (the startup
# summary and get_krum_history()) and is a few MB at most.
KRUM_HISTORY_MAX = int(os.environ.get("KRUM_HISTORY_MAX", "5000"))
CONTINUOUS_MAX_ROUNDS  = int(os.environ.get("CONTINUOUS_MAX_ROUNDS", "1000000"))


# ─────────────────────────────────────────────────────────────────────────────
# KrumFedProxStrategy — Custom Flower strategy
# ─────────────────────────────────────────────────────────────────────────────
class KrumFedProxStrategy(FedAvg):
    """
    Custom Flower strategy combining:
      1. Single-Krum aggregation (Byzantine-robust selection, NOT averaging)
      2. FedProx config supply (proximal_mu sent in fit_config each round)

    Extends FedAvg only for its client sampling, min_fit_clients, and
    evaluate logic. The aggregate_fit() method is completely overridden
    to implement Single-Krum instead of FedAvg's weighted average.

    One instance is constructed in main() and REUSED across every checkpoint
    session (Phase 7) — self.latest_parameters, self._krum_history,
    self._metrics_collector, and self._attack_detector all persist for the
    server's entire indefinite runtime, not just one session.

    Parameters
    ----------
    initial_parameters : Parameters  — starting weights (Phase 1 model, or a
                                        resumed checkpoint — see main())
    krum_f             : int         — number of assumed Byzantine clients
    proximal_mu        : float       — FedProx mu (sent to clients, not applied here)
    local_epochs       : int         — local training epochs per round
    batch_size         : int         — local training batch size
    """

    def __init__(
        self,
        initial_parameters: Parameters,
        krum_f:       int   = KRUM_F,
        proximal_mu:  float = PROXIMAL_MU,
        local_epochs: int   = LOCAL_EPOCHS,
        batch_size:   int   = BATCH_SIZE,
        num_rounds:   int   = NUM_ROUNDS,
    ):
        super().__init__(
            min_fit_clients           = MIN_FIT_CLIENTS,
            min_available_clients     = MIN_AVAIL_CLIENTS,
            min_evaluate_clients      = MIN_EVAL_CLIENTS,
            initial_parameters        = initial_parameters,
            fit_metrics_aggregation_fn  = self._aggregate_fit_metrics,
            evaluate_metrics_aggregation_fn = self._aggregate_eval_metrics,
        )
        self.krum_f       = krum_f
        self.proximal_mu  = proximal_mu
        self.local_epochs = local_epochs
        self.batch_size   = batch_size
        self.num_rounds   = num_rounds

        # Latest aggregated global parameters — tracked separately from
        # self.initial_parameters because Flower's FedAvg.initialize_parameters()
        # clears self.initial_parameters to None after its first read. main()
        # reads this after each session to checkpoint to disk and to reseed
        # self.initial_parameters for the next session.
        self.latest_parameters: Parameters = initial_parameters

        # Round-by-round logging: track Krum selection history (spans all sessions)
        # H.56 defect 4 — BOUNDED. This server's stated requirement (§6.4) is
        # INDEFINITE operation, and this list was appended once per round and
        # never trimmed, so its memory grew without limit for as long as the
        # server was up. A deque with maxlen keeps the recent audit trail —
        # which is all any consumer reads — at a fixed ceiling.
        # get_krum_history() already returns list(...), so this is a drop-in.
        self._krum_history: Deque[Dict] = deque(maxlen=KRUM_HISTORY_MAX)

        # H.20 auditability: a run's Byzantine-robustness claim is only as good
        # as the number of rounds where Krum actually ran. Counted, not inferred.
        #
        # H.24: FOUR outcomes, not two. "valid" now means Krum ran AND the
        # scores discriminated AND the winner had data — the conjunction the
        # Byzantine-robustness claim actually needs.
        self._valid_rounds = 0
        self._degenerate_rounds = 0   # too few clients for Krum to mean anything
        self._tied_rounds = 0         # scores indistinguishable -> arbitrary pick
        self._vacuous_rounds = 0      # every client had an empty buffer
        self._last_round_vacuous = False

        # H.20 (2B): fleets are settled once per session. Tracks which session
        # we have already waited for, so the wait happens at round 1 of EACH
        # session rather than only the very first — clients reconnect between
        # sessions, and session 2 round 1 was measurably slower for that reason.
        self._settled_for_session = -1

        # H.21: last observed client count, so a GROWING fleet triggers a
        # re-settle. Growth only — waiting on a shrink would stall forever on
        # a permanently-dead client.
        self._last_seen_clients = 0

        # H.20: set by main() in continuous mode so aggregate_fit() can
        # checkpoint WITHOUT tearing down the gRPC server. Left None in legacy
        # session mode, where main() checkpoints between sessions instead.
        self._checkpoint_model = None
        self._checkpoint_dir = None
        self._checkpoint_every = 0
        self._session_count = 0   # bumped by main() before each start_server() call

        # ── Observability modules (persist across sessions too) ────────────────
        self._metrics_collector = AggregationMetricsCollector()
        self._attack_detector   = FLAttackDetector()

        # H.23: THE floor. Every below-floor guard reads this one attribute, and
        # it is deliberately >= the value handed to Flower as
        # min_available_clients — the number its blocking sample() enforces.
        # krum_f is a constructor argument and may differ from the module-level
        # KRUM_F the min_* constants were derived from (tests construct
        # strategies directly), so recompute rather than trusting the constant.
        self._client_floor = max(MIN_AVAIL_CLIENTS, MIN_FIT_CLIENTS, krum_f + 3)

        # H.29: at exactly n = f+3 the neighbour count k = n-f-2 = 1, so each
        # client's score is the distance to its single nearest neighbour. The
        # globally closest PAIR are each other's nearest neighbour, so they
        # always share the smallest score — the minimum can never be unique and
        # every round is correctly rejected as TIED. Krum needs n >= f+4 to
        # produce an unambiguous winner. Say so at startup rather than letting
        # an operator run a 4-client fleet and collect zero valid rounds.
        if MIN_FIT_CLIENTS < krum_f + 4:
            logger.warning(
                f"[Strategy] Client floor is {MIN_FIT_CLIENTS} (= krum_f+3). At "
                f"exactly krum_f+3 the Krum neighbour count k = n-f-2 = 1, and "
                f"the two mutually-closest clients ALWAYS tie for the minimum, "
                f"so no round can produce a unique winner. Rounds at that size "
                f"will be rejected as TIED. Run at least {krum_f + 4} clients "
                f"for unambiguous selection."
            )

        logger.info(
            f"[Strategy] KrumFedProxStrategy initialised: "
            f"rounds_per_session={num_rounds} min_clients={MIN_FIT_CLIENTS} "
            f"floor={self._client_floor} krum_f={krum_f} proximal_mu={proximal_mu}"
        )

    # ── FedProx: per-round config sent to clients ─────────────────────────────
    def _wait_for_fleet(self, client_manager) -> int:
        """Wait for the client population to stop growing before round 1.

        WHY (BUILD_PLAN H.20, option 2B). Sampling is already dynamic —
        `fraction_fit` defaults to 1.0, so FedAvg samples every AVAILABLE
        client each round. The only fixed quantity was the wait gate, which
        docker-compose pinned to 10; at a 4-vehicle scale the server waited
        forever.

        Dropping the gate to Krum's floor alone would swing the other way:
        round 1 would fire the instant 4 of 10 clients had connected, and the
        other 6 would miss the round. So instead of a fixed target, wait until
        the count is STABLE — that adapts to any fleet size without knowing it
        in advance.

        Returns the settled client count.
        """
        floor = self.krum_f + 3
        logger.info(
            f"[Fleet] Settling: wait for first client (NO timeout), then "
            f"{FLEET_INITIAL_GRACE_S}s grace + {FLEET_STABLE_S}s stability "
            f"(Krum floor {floor})"
        )

        # ── Phase 1: wait for the FIRST client. Deliberately untimed. ─────────
        # Container boot measured 41-80 s and is not knowable in advance, so
        # any pre-arrival timer is a guess — the H.20 version guessed 30 s and
        # expired 11 s before the first vehicle could connect. "A client has
        # connected" is observable; "how long will boot take" is not.
        waited = 0.0
        next_log = FLEET_LOG_EVERY_S
        while client_manager.num_available() < 1:
            time.sleep(1.0)
            waited += 1.0
            if waited >= next_log:
                next_log += FLEET_LOG_EVERY_S
                logger.info(
                    f"[Fleet] Still waiting for the first client "
                    f"({waited:.0f}s elapsed; need >={floor} for Krum). "
                    f"Vehicles load their IDS models before connecting."
                )

        n = client_manager.num_available()
        logger.info(f"[Fleet] First client(s) arrived: {n} connected")

        # ── Phases 2-3: grace, then require a stable count ────────────────────
        grace = FLEET_INITIAL_GRACE_S
        while True:
            # Grace: let stragglers arrive. The count may move freely here.
            self._sleep_with_progress(client_manager, grace, "grace")

            # Stability: the count must hold for FLEET_STABLE_S. ANY change
            # restarts the cycle with the shorter change-grace, so a fleet
            # that is still arriving keeps extending the wait instead of being
            # sampled half-connected.
            n = client_manager.num_available()
            deadline = time.time() + FLEET_STABLE_S
            changed = False
            while time.time() < deadline:
                time.sleep(0.5)
                now_n = client_manager.num_available()
                if now_n != n:
                    logger.info(
                        f"[Fleet] Count changed {n} -> {now_n} during the "
                        f"{FLEET_STABLE_S}s stability window — restarting with "
                        f"{FLEET_CHANGE_GRACE_S}s grace"
                    )
                    changed = True
                    break
            if not changed:
                logger.info(f"[Fleet] Settled at {n} clients")
                return n
            grace = FLEET_CHANGE_GRACE_S

    def _sleep_with_progress(self, client_manager, seconds: int, label: str) -> None:
        """Sleep while reporting progress, so the server is never silently
        blocked. A 4m34s silence is what made the H.20 failure look like a
        hang instead of a misconfiguration."""
        started = time.time()
        next_log = FLEET_LOG_EVERY_S
        while time.time() - started < seconds:
            time.sleep(0.5)
            elapsed = time.time() - started
            if elapsed >= next_log:
                next_log += FLEET_LOG_EVERY_S
                logger.info(
                    f"[Fleet] {label}: {client_manager.num_available()} "
                    f"client(s), {elapsed:.0f}/{seconds}s"
                )

    def _sample_with_retry(self, server_round, parameters, client_manager):
        """Sample clients, retrying once if a disconnect race empties the round.

        THE RACE (flwr 1.23.0, verified in source). FedAvg.configure_fit does:

            sample_size, _ = self.num_fit_clients(client_manager.num_available())
            clients = client_manager.sample(num_clients=sample_size, ...)

        and SimpleClientManager.sample() then re-reads the registry:

            available_cids = list(self.clients)
            if num_clients > len(available_cids):
                return []          # <-- the ENTIRE round gets zero clients

        With fraction_fit=1.0, sample_size EQUALS num_available exactly, so a
        single client disconnecting between those two reads empties the round.

        This was always possible; continuous operation (H.20) is what makes it
        matter, because it runs orders of magnitude more rounds than the old
        10-round sessions did. Bounded impact — aggregate_fit already guards
        `if not results` — but a silently skipped round is a confusing gap in
        a long run, so it is logged (A) and retried once (B).
        """
        instructions = super().configure_fit(server_round, parameters, client_manager)
        if instructions:
            return instructions

        n_avail = (client_manager.num_available()
                   if hasattr(client_manager, "num_available") else 0)
        if n_avail <= 0:
            return instructions   # genuinely no clients — not the race

        logger.warning(
            f"[Strategy] Round {server_round}: sampling returned 0 clients "
            f"despite {n_avail} available — likely a disconnect race. Retrying "
            f"in {SAMPLE_RETRY_DELAY_S}s."
        )
        time.sleep(SAMPLE_RETRY_DELAY_S)
        instructions = super().configure_fit(server_round, parameters, client_manager)

        if instructions:
            logger.info(
                f"[Strategy] Round {server_round}: retry succeeded with "
                f"{len(instructions)} clients"
            )
        else:
            logger.error(
                f"[Strategy] Round {server_round}: still 0 clients after retry "
                f"({client_manager.num_available()} available) — ROUND SKIPPED. "
                f"No aggregation, previous global model retained."
            )
        return instructions

    # ── The below-floor guard, shared by fit and evaluate (H.23) ──────────────
    def _floor(self) -> int:
        """The single client-count floor.

        getattr-with-fallback because tests build strategies via __new__ and
        never run __init__; a guard that raises AttributeError would be worse
        than a guard that recomputes.
        """
        return getattr(self, "_client_floor", None) or (
            getattr(self, "krum_f", KRUM_F) + 3)

    def _below_floor(self, phase: str, server_round: int, client_manager) -> bool:
        """True if this round must be skipped rather than attempted.

        WHY THIS EXISTS, and why it is called from configure_evaluate too:
        Flower runs evaluate_round for EVERY round, including one whose
        fit_round already returned None. Both paths end in
        client_manager.sample(min_num_clients=...), which does not return short
        — it calls wait_for(), whose timeout is 24 HOURS. So an unguarded
        configure_evaluate blocks the server for a day on a short fleet.

        H.22 guarded only configure_fit. The 4-vehicle run therefore logged
        "configure_fit: no clients selected, cancel" correctly, then blocked
        inside configure_evaluate of the SAME round — [ROUND 2] never printed.
        Returning [] from both is what actually advances the round loop.
        """
        if not hasattr(client_manager, "num_available"):
            return False
        n_now = client_manager.num_available()
        floor = self._floor()
        if n_now >= floor:
            return False
        logger.error(
            f"[Fleet] Round {server_round}: only {n_now} client(s), below the "
            f"floor of {floor} (krum_f={getattr(self, 'krum_f', KRUM_F)}). "
            f"SKIPPING {phase} rather than blocking; will retry on the next "
            f"round. Scale up the fleet or lower KRUM_F."
        )
        # ── H.43/H.44: do not spin, and do not burn rounds forever ───────────
        # Skipping without a sleep made this a BUSY LOOP: measured at ~200
        # rounds/s in run1_v10, which burned a core after the fleet stopped and
        # emitted 10,000 log lines in 5 seconds — flooding the docker-log export
        # past its 10k-line cap so rounds 1..2395 were truncated out and that
        # run's FL history became unrecoverable.
        #
        # A fixed backoff (H.43) stopped the spin but still consumed a round
        # every BELOW_FLOOR_BACKOFF_S seconds against an empty fleet. Round
        # numbers are not free: they advance NUM_ROUNDS, drive checkpoint
        # cadence, and end up in the analyser's round statistics, so a
        # disconnected fleet quietly inflates every FL count in the report.
        #
        # H.44: after BELOW_FLOOR_WAIT_AFTER_ROUNDS distinct below-floor rounds,
        # stop retrying per-round and WAIT — reusing _wait_for_fleet, the same
        # untimed "wait for the first client, then grace + stability" used at
        # startup. One long wait instead of hundreds of empty rounds.
        #
        # Counted by distinct ROUND NUMBER, not by call: configure_fit and
        # configure_evaluate both reach here in the same round, which would
        # otherwise double the count and halve the effective threshold. Only the
        # "fit" phase may trigger the wait, so a round settles at most once.
        if not hasattr(self, "_below_floor_rounds"):
            self._below_floor_rounds = set()
        self._below_floor_rounds.add(server_round)

        # ZERO clients escalates IMMEDIATELY (H.45). "3 clients when 4 are
        # needed" and "nobody is connected" are different situations wearing
        # the same branch: the first is a transient worth retrying per-round
        # (a client restarting, a straggler reconnecting), the second cannot
        # improve by retrying — there is nothing to retry against.
        #
        # Measured in run1_v12: with clients=0 the server still burned rounds
        # 201-205 and 70 seconds waiting out the round threshold before doing
        # the one useful thing, which was to wait. Escalating on the first
        # empty round removes all of it.
        nobody_home = (n_now == 0)
        can_wait = (BELOW_FLOOR_WAIT_AFTER_ROUNDS > 0
                    and phase == "fit"
                    and (nobody_home
                         or len(self._below_floor_rounds) >= BELOW_FLOOR_WAIT_AFTER_ROUNDS))

        if can_wait:
            logger.warning(
                f"[Fleet] {len(self._below_floor_rounds)} rounds below the floor "
                f"— no longer retrying once per round. Waiting for the fleet to "
                f"return (untimed, exactly as at startup), then re-settling."
            )
            n = self._wait_for_fleet(client_manager)
            # Reset either way. If the fleet came back the next round proceeds
            # normally; if it came back SHORT we start counting again rather
            # than waiting forever in a tight re-entry.
            self._below_floor_rounds = set()
            # Re-settle for this session so the next round does not immediately
            # repeat the wait it just completed.
            self._settled_for_session = getattr(self, "_session_count", None)
            if n >= floor:
                logger.info(
                    f"[Fleet] Fleet restored: {n} client(s) >= floor {floor}. "
                    f"Resuming from round {server_round + 1}."
                )
                # This round is still skipped — its configure_evaluate has
                # already been told to skip — but the next one is live.
            return True

        # Sleep ONCE PER ROUND, not once per phase (H.45). configure_fit and
        # configure_evaluate both reach here in the same round, so sleeping in
        # both doubled the intended pace: BELOW_FLOOR_BACKOFF_S=10 produced a
        # 20 s gap between rounds, which is what run1_v12 measured. The backoff
        # is a per-round rate limit; "fit" is the phase that opens a round.
        if BELOW_FLOOR_BACKOFF_S > 0 and phase == "fit":
            time.sleep(BELOW_FLOOR_BACKOFF_S)
        return True

    def configure_fit(
        self,
        server_round: int,
        parameters:   Parameters,
        client_manager,
    ):
        """Override to inject FedProx mu into each client's fit config."""
        # Settle once per SESSION, not once per process: clients disconnect
        # and reconnect between sessions, so session 2's round 1 needs the
        # same grace period session 1's did.
        #
        # BEST-EFFORT by design. Settling is a startup convenience, not a
        # correctness invariant — Flower's own min_available_clients still
        # enforces the floor either way. So skip it rather than raise when the
        # caller cannot support it: a partially-constructed strategy (tests
        # build one via __new__) or a client_manager stand-in without
        # num_available(). Crashing configure_fit over an optional wait would
        # take down the whole round.
        can_count = hasattr(client_manager, "num_available")

        floor = self._floor()

        if (getattr(self, "_settled_for_session", None) != self._session_count
                and can_count):
            n_settled = self._wait_for_fleet(client_manager)
            self._last_seen_clients = n_settled
            # Mark settled ONLY on success. If we came up short, the next round
            # settles again — which is how a fleet that is still growing gets
            # another chance rather than being stuck with a bad first reading.
            if n_settled >= floor:
                self._settled_for_session = self._session_count

        # ── Re-settle on fleet GROWTH (H.21) ──────────────────────────────────
        # In session mode every session boundary was a free re-sync: settle
        # again, catch stragglers. Continuous mode has one session, so that
        # disappeared — the fleet was settled once at round 1 and never again.
        #
        # Sampling still picks up late joiners on its own (verified against
        # flwr 1.23.0: configure_fit re-reads num_available() every round and
        # sample() reads the live registry), so this is NOT about exclusion.
        # It is about not federating over a half-arrived fleet during a burst
        # of reconnections — e.g. several containers restarting at once.
        #
        # GROWTH ONLY. Re-settling on a shrink would stall the server waiting
        # for clients that have permanently gone — the exact failure mode that
        # ruled out option 2C.
        elif can_count:
            n_now = client_manager.num_available()
            if n_now > getattr(self, "_last_seen_clients", 0):
                logger.info(
                    f"[Fleet] Round {server_round}: client count grew "
                    f"{self._last_seen_clients} -> {n_now}; re-settling"
                )
                self._last_seen_clients = self._wait_for_fleet(client_manager)
            else:
                self._last_seen_clients = n_now

        # ── Below the floor: SKIP the round, do not block (H.22, H.23) ───────
        # Calling super().configure_fit() here would reach
        # client_manager.sample(min_num_clients=...), which BLOCKS — that is
        # exactly how the H.20 run went silent for 4m34s. Returning [] makes
        # Flower log "configure_fit: no clients selected, cancel" and move on.
        # The next round settles again, so this self-heals the moment enough
        # clients arrive; no restart, and no busy-spin either, since settling
        # itself takes tens of seconds.
        if self._below_floor("fit", server_round, client_manager):
            return []

        # ── H.24: back off after a vacuous round ──────────────────────────────
        # Not correctness — pacing. With empty buffers a round completes in
        # ~0.4 s, so the loop ran 39 rounds/minute producing nothing, burning
        # CPU the vehicles needed for IDS inference and filling the log with
        # rounds that cannot be reported. Buffers fill from replayed traffic on
        # their own schedule; polling them faster does not make them fill
        # faster. Set VACUOUS_BACKOFF_S=0 to disable.
        if getattr(self, "_last_round_vacuous", False) and VACUOUS_BACKOFF_S > 0:
            logger.info(
                f"[Fleet] Round {server_round}: previous round was VACUOUS "
                f"(all buffers empty); waiting {VACUOUS_BACKOFF_S:.0f}s before "
                f"asking again rather than spinning."
            )
            time.sleep(VACUOUS_BACKOFF_S)

        client_instructions = self._sample_with_retry(
            server_round, parameters, client_manager
        )

        # Build fit config with FedProx mu (Member A's client reads this)
        config = make_fit_config(
            server_round  = server_round,
            total_rounds  = self.num_rounds,
            local_epochs  = self.local_epochs,
            batch_size    = self.batch_size,
            base_mu       = self.proximal_mu,
        )

        # Phase 8b Decision 3: encrypt the outgoing global parameters for the
        # FL channel — once per round (not once per client; `parameters` is
        # identical for every sampled client this round, same as a BSM
        # broadcast to multiple receivers using one shared network keypair).
        encrypted_parameters = ndarrays_to_parameters(
            wrap_for_wire(parameters_to_ndarrays(parameters))
        )

        # Inject config into each client instruction
        updated_instructions = []
        for client, fit_ins in client_instructions:
            from flwr.common import FitIns
            updated_fit_ins = FitIns(
                parameters = encrypted_parameters,
                config     = config,
            )
            updated_instructions.append((client, updated_fit_ins))

        logger.info(
            f"[Strategy] Session {self._session_count} round {server_round}: "
            f"configured {len(updated_instructions)} clients "
            f"with proximal_mu={config['proximal_mu']:.4f}"
        )
        return updated_instructions

    def configure_evaluate(
        self,
        server_round: int,
        parameters:   Parameters,
        client_manager,
    ):
        """Override to inject evaluate config."""
        # H.23: the guard that was missing. Flower calls evaluate_round for
        # every round INCLUDING one whose fit_round returned None, and
        # super().configure_evaluate() reaches the same blocking sample() that
        # configure_fit was guarded against. Without this, a short fleet skipped
        # fit correctly and then hung here for the rest of the run.
        if self._below_floor("evaluate", server_round, client_manager):
            return []

        client_instructions = super().configure_evaluate(
            server_round, parameters, client_manager
        )
        eval_config = make_evaluate_config(server_round)
        # Phase 8b Decision 3: same FL-channel encryption as configure_fit,
        # once per round for the whole cohort.
        encrypted_parameters = ndarrays_to_parameters(
            wrap_for_wire(parameters_to_ndarrays(parameters))
        )
        updated = []
        for client, eval_ins in client_instructions:
            from flwr.common import EvaluateIns
            updated.append((client, EvaluateIns(encrypted_parameters, eval_config)))
        return updated

    # ── Krum: aggregate client updates ────────────────────────────────────────
    def aggregate_fit(
        self,
        server_round: int,
        results:      List[Tuple[ClientProxy, FitRes]],
        failures:     List[Union[Tuple[ClientProxy, FitRes], BaseException]],
    ) -> Tuple[Optional[Parameters], Dict[str, Scalar]]:
        """
        SINGLE-KRUM AGGREGATION — NOT FedAvg.

        Selects exactly ONE client update per round based on Krum scores.
        The selected update becomes the new global model directly.
        No averaging is performed.

        Steps:
        1. Collect weight arrays from all successful clients.
        2. Run krum_select() to score and select the most Byzantine-robust update.
        3. Return the selected client's weights as the new global parameters.
        4. Log selection details for analysis/slides.
        """
        if not results:
            logger.warning(f"[Strategy] Round {server_round}: no results received")
            return None, {}

        if failures:
            logger.warning(
                f"[Strategy] Round {server_round}: {len(failures)} client failures "
                f"(continuing with {len(results)} successful)"
            )

        # ── Collect client weights ─────────────────────────────────────────────
        client_weights: List[List[np.ndarray]] = []
        client_ids:     List[str]              = []
        client_samples: List[int]              = []

        for client_proxy, fit_res in results:
            # Phase 8b Decision 3: incoming weights are FL-channel-encrypted
            # (see vehicle/client.py's wrap_for_wire) — decrypt+verify before
            # Krum ever sees them. A client whose update fails verification
            # (tampered/forged, or a malformed wire payload) is excluded from
            # this round's Krum pool entirely, same fail-closed contract as
            # crypto_switch.py's BSM verification.
            raw_ndarrays = parameters_to_ndarrays(fit_res.parameters)
            weights = unwrap_from_wire(raw_ndarrays)
            if weights is None:
                logger.warning(
                    f"[Strategy] Round {server_round}: FL-channel decryption/"
                    f"verification failed for client {client_proxy.cid} — "
                    f"excluding from this round's Krum pool"
                )
                continue

            num_samples = fit_res.num_examples
            client_id   = client_proxy.cid

            client_weights.append(weights)
            client_ids.append(client_id)
            client_samples.append(num_samples)

        if not client_weights:
            logger.warning(
                f"[Strategy] Round {server_round}: no client updates decrypted "
                f"successfully — skipping aggregation this round"
            )
            return None, {}

        logger.info(
            f"[Strategy] Round {server_round}: received updates from "
            f"{len(client_weights)} clients: {client_ids}"
        )

        # ── H.24 gate 1: VACUOUS — nobody had any data ────────────────────────
        # Every client returns the unchanged global model, so all updates are
        # byte-identical, all pairwise distances are 0, and Krum's "selection"
        # is whichever index happens to sort first. Aggregating produces the
        # model we already had while logging it as a successful robust round.
        #
        # Refuse instead. Flower keeps the previous parameters either way; the
        # difference is that the audit trail now says so.
        if all(s == 0 for s in client_samples):
            # getattr-with-default: tests build strategies via __new__ and never
            # run __init__ (same reason _degenerate_rounds does it below).
            self._vacuous_rounds = getattr(self, '_vacuous_rounds', 0) + 1
            self._last_round_vacuous = True
            logger.warning(
                f"[Krum] Round {server_round}: VACUOUS — all {len(client_ids)} "
                f"clients reported 0 training samples (empty replay buffers). "
                f"Every update is identical, so Krum scores cannot "
                f"discriminate. REFUSING to aggregate; no robustness claim "
                f"applies to this round."
            )
            self._krum_history.append({
                "session":      self._session_count,
                "round":        server_round,
                "n_clients":    len(client_ids),
                "client_ids":   client_ids,
                "outcome":      "vacuous",
                "krum_valid":   False,
                "krum_scores":  None,      # never fabricate
                "selected_idx": None,
                "selected_id":  None,
                "num_samples":  None,
            })
            return None, {"krum_valid": 0.0, "round_outcome_vacuous": 1.0,
                          "n_clients": float(len(client_ids))}
        self._last_round_vacuous = False

        # ── H.24 gate 2: drop NO-OP clients from the Krum pool ────────────────
        # Clients with an empty buffer return identical weights, so they are at
        # mutual distance 0 — the tightest cluster that can exist. Krum selects
        # the tightest cluster BY CONSTRUCTION, so whenever any client has no
        # data it wins over every client that actually trained. Measured: 44 of
        # the 47 genuinely-separated rounds in the 1.0-cpu run selected a
        # samples=0 client. Krum rejected the attacker and then adopted a no-op.
        #
        # Excluding them is fail-closed, not permissive: a client that is
        # excluded cannot be selected. An attacker cannot exploit this by
        # claiming samples>0 either — that only keeps it in a pool where its
        # poisoned update scores 40x worse than everyone else's.
        n_before = len(client_weights)
        if any(s == 0 for s in client_samples):
            keep = [i for i, s in enumerate(client_samples) if s > 0]
            logger.warning(
                f"[Krum] Round {server_round}: excluding "
                f"{n_before - len(keep)}/{n_before} client(s) that reported 0 "
                f"samples — an empty-buffer update is byte-identical to the "
                f"global model and would win Krum by being closest to the "
                f"other empty ones."
            )
            client_weights = [client_weights[i] for i in keep]
            client_ids     = [client_ids[i]     for i in keep]
            client_samples = [client_samples[i] for i in keep]

        # ── H.75.5: collapse byte-identical updates ───────────────────────────
        # See KRUM_COLLAPSE_DUPLICATES for why. Done AFTER the empty-buffer
        # filter and BEFORE `n` is taken, so the degenerate gate below and
        # Krum's k = n-f-2 both see the collapsed count — scoring m copies as
        # m clients is exactly the thing being removed.
        #
        # Exact-bytes grouping, not a distance threshold. Two clients that
        # genuinely trained and landed close together are DIFFERENT clients and
        # must both vote; only an identical vector is a duplicate. blake2b over
        # each array's raw bytes in order, with shape and dtype folded in so
        # two arrays that share bytes but not shape cannot collide.
        #
        # H.78: the GROUPING now runs unconditionally and only the COLLAPSE is
        # gated on KRUM_COLLAPSE_DUPLICATES. `n_distinct_vectors` is therefore
        # recorded every round in both configurations, which is what makes the
        # coordinated-poisoning control cell interpretable: with the collapse
        # OFF, "Krum selected a poisoner" is only evidence about the collapse if
        # the attackers were in fact byte-identical, and that is exactly what
        # this counter reports. Without it, a coordination attempt that silently
        # failed to produce identical vectors is indistinguishable from one that
        # worked — the experiment would measure nothing and look like it passed.
        # Cost is one blake2b over ~1.1 MB per client per round.
        n_dup_collapsed = 0
        n_distinct_vectors = len(client_weights)
        dup_groups: List[List[str]] = []
        if len(client_weights) > 1:
            import hashlib

            def _digest(ws: List[np.ndarray]) -> str:
                h = hashlib.blake2b(digest_size=16)
                for a in ws:
                    a = np.ascontiguousarray(a)
                    h.update(str(a.dtype).encode())
                    h.update(str(a.shape).encode())
                    h.update(a.tobytes())
                return h.hexdigest()

            seen: Dict[str, int] = {}
            keep_idx: List[int] = []
            members: Dict[int, List[str]] = {}
            for i, ws in enumerate(client_weights):
                d = _digest(ws)
                if d in seen:
                    members[seen[d]].append(client_ids[i])
                else:
                    seen[d] = i
                    keep_idx.append(i)
                    members[i] = [client_ids[i]]
            n_distinct_vectors = len(keep_idx)

            if len(keep_idx) != len(client_weights) and not KRUM_COLLAPSE_DUPLICATES:
                # Observability only — the defence is OFF, so say so loudly
                # rather than let the round look ordinary. This is the control
                # cell for H.78 and the line a reader needs to trust it.
                logger.error(
                    f"[Krum] Round {server_round}: "
                    f"{len(client_weights) - len(keep_idx)} DUPLICATE update(s) "
                    f"detected but NOT collapsed — KRUM_COLLAPSE_DUPLICATES is "
                    f"off. {len(client_weights)} submissions from {len(keep_idx)} "
                    f"distinct vectors. Identical updates are at pairwise "
                    f"distance 0 and win Krum by construction; this round's "
                    f"selection is expected to be attacker-controlled. Groups: "
                    + "; ".join("=".join(members[i]) for i in keep_idx
                                if len(members[i]) > 1)
                )

            if len(keep_idx) != len(client_weights) and KRUM_COLLAPSE_DUPLICATES:
                n_dup_collapsed = len(client_weights) - len(keep_idx)
                dup_groups = [members[i] for i in keep_idx if len(members[i]) > 1]
                logger.warning(
                    f"[Krum] Round {server_round}: COLLAPSED {n_dup_collapsed} "
                    f"duplicate update(s) — {len(client_weights)} submissions from "
                    f"{len(keep_idx)} distinct vectors. Identical updates form the "
                    f"tightest possible cluster and would win Krum by construction, "
                    f"so each distinct vector votes ONCE. Groups: "
                    + "; ".join("=".join(g) for g in dup_groups)
                )
                client_weights = [client_weights[i] for i in keep_idx]
                client_ids     = [client_ids[i]     for i in keep_idx]
                client_samples = [client_samples[i] for i in keep_idx]

        # ── Run Single-Krum selection ──────────────────────────────────────────
        n = len(client_weights)

        # ── FAIL-CLOSED Krum guard (BUILD_PLAN H.20) ──────────────────────────
        # This used to fall back to `client_weights[0]` with fabricated
        # `[0.0] * n` scores, and only a WARNING. Three problems, all real:
        #
        #   1. The round still produced a global model, so a run could be
        #      silently non-robust end to end.
        #   2. Flower's results list has NO ordering guarantee, so "first
        #      client" is arbitrary — if the attacker landed at index 0 its
        #      POISONED weights became the global model. Precisely the outcome
        #      Krum exists to prevent.
        #   3. The fabricated zero scores went into _krum_history, making a
        #      degenerate round indistinguishable from a real one in the audit
        #      trail that the "0/N poisoned selections" claim rests on.
        #
        # Refusing to aggregate is strictly safer: Flower keeps the previous
        # global parameters, the run continues, and nothing unverified is
        # adopted. Scores are recorded as None, never invented.
        if n <= self.krum_f + 2:
            # H.82: name the RIGHT cause. This attributed every reduction to
            # the empty-buffer filter, which was the only one that existed when
            # it was written. Under coordinated poisoning the reduction comes
            # from the H.75.5 duplicate collapse instead, and the message read
            # "was 10 before excluding empty-buffer clients" on 255 consecutive
            # rounds where not one client had an empty buffer — pointing a
            # reader at the wrong subsystem for the headline result of the
            # experiment.
            causes = []
            if n_dup_collapsed:
                causes.append(f"{n_dup_collapsed} collapsed as byte-identical "
                              f"duplicates into {n_distinct_vectors} distinct "
                              f"vector(s)")
            n_empty = n_before - n - n_dup_collapsed
            if n_empty > 0:
                causes.append(f"{n_empty} excluded for an empty buffer")
            extra = (f" (was {n_before}: " + "; ".join(causes) + ")"
                     if causes else "")
            logger.error(
                f"[Krum] Round {server_round}: DEGENERATE — only {n} clients"
                f"{extra}, need >{self.krum_f + 2} for Byzantine-robust "
                f"selection. REFUSING to aggregate; keeping the previous global "
                f"model. NO ROBUSTNESS GUARANTEE APPLIES TO THIS ROUND."
            )
            self._degenerate_rounds = getattr(self, '_degenerate_rounds', 0) + 1
            self._krum_history.append({
                "session":      self._session_count,
                "round":        server_round,
                "n_clients":    n,
                "n_before_filter": n_before,
                "n_dup_collapsed": n_dup_collapsed,   # H.75.5
                "n_distinct_vectors": n_distinct_vectors,  # H.78
                "dup_groups":      dup_groups or None,
                "client_ids":   client_ids,
                "outcome":      "degenerate",
                "krum_valid":   False,
                "krum_scores":  None,      # never fabricate
                "selected_idx": None,
                "selected_id":  None,
                "num_samples":  None,
            })
            return None, {"krum_valid": 0.0, "n_clients": float(n)}

        # H.89: ONE pass. This was krum_select(...) followed by
        # krum_scores(...), each rebuilding the same O(n^2) distance matrix —
        # 44-49% of Krum's cost thrown away every round. Bit-identical output,
        # verified before the change; see krum._pairwise_and_scores.
        selected_idx, selected_weights, scores = krum_select_with_scores(
            client_weights, f=self.krum_f)

        # ── H.24 gate 3: TIED — the WINNER is not uniquely determined ─────────
        # H.29 corrects this gate. It originally tested the GLOBAL SPREAD
        # (max - min), which is the wrong quantity. Krum selects argmin, so the
        # only thing that matters is whether the MINIMUM is unique. A round can
        # have a large spread and still be arbitrary:
        #
        #     Round 29: *client_0=0.0000 | client_1=0.0000
        #               | client_2=0.5147 | client_3=0.0000
        #
        # Three clients tie at the minimum, argmin returns whichever Flower
        # listed first, and the old check waved it through because the spread
        # was 0.51. Measured across the three 6-vehicle runs: 138 of 366
        # "valid" rounds had a non-unique minimum. The count was overstated for
        # the third time.
        #
        # The correct test is the MARGIN between best and runner-up. It
        # subsumes the old one: if every score is identical, the margin is 0.
        #
        # CONSEQUENCE, and it is a real constraint (see _warn_floor_ambiguity):
        # at n = f+3 the neighbour count k = n-f-2 = 1, so each score is the
        # distance to that client's single nearest neighbour. The globally
        # closest PAIR are each other's nearest, so they always share the
        # smallest score. The minimum can therefore NEVER be unique at n = f+3,
        # and every such round is correctly rejected here. Unambiguous Krum
        # needs n >= f+4.
        #
        # Relative epsilon as well as absolute: at large weight norms the
        # scores are large too, and a margin of 1e-9 between scores of 50 is
        # just as uninformative as one between scores of 0.
        ordered = sorted(scores)
        spread = float(ordered[-1] - ordered[0]) if scores else 0.0
        margin = float(ordered[1] - ordered[0]) if len(ordered) > 1 else 0.0
        tie_tol = max(KRUM_TIE_ABS_EPS, KRUM_TIE_REL_EPS * abs(float(max(scores))))
        n_at_min = sum(1 for v in scores if v - ordered[0] <= tie_tol)
        if margin <= tie_tol:
            self._tied_rounds = getattr(self, '_tied_rounds', 0) + 1
            logger.error(
                f"[Krum] Round {server_round}: TIED — {n_at_min} of {n} clients "
                f"share the minimum score (margin to runner-up {margin:.3e}, "
                f"tolerance {tie_tol:.3e}, full spread {spread:.3e}). argmin "
                f"would pick whichever the client manager listed first, which "
                f"is arbitrary, not Byzantine-robust. REFUSING to aggregate. "
                f"NO ROBUSTNESS GUARANTEE APPLIES TO THIS ROUND."
            )
            self._krum_history.append({
                "session":      self._session_count,
                "round":        server_round,
                "n_clients":    n,
                "client_ids":   client_ids,
                "n_dup_collapsed": n_dup_collapsed,   # H.75.5
                "n_distinct_vectors": n_distinct_vectors,  # H.78
                "dup_groups":      dup_groups or None,
                "outcome":      "tied",
                "krum_valid":   False,
                # Scores ARE recorded here, unlike the degenerate case: they
                # were genuinely computed, they are simply uninformative. That
                # distinction matters when auditing why a round was rejected.
                "krum_scores":  [round(s, 4) for s in scores],
                "krum_spread":  spread,
                "krum_margin":  margin,
                "n_at_min":     n_at_min,
                "selected_idx": None,
                "selected_id":  None,
                "num_samples":  None,
            })
            return None, {"krum_valid": 0.0, "round_outcome_tied": 1.0,
                          "n_clients": float(n), "krum_spread": spread,
                          "krum_margin": margin, "n_at_min": float(n_at_min)}

        self._valid_rounds = getattr(self, '_valid_rounds', 0) + 1

        selected_id = client_ids[selected_idx]

        # ── Log round results ──────────────────────────────────────────────────
        round_log = {
            "session":       self._session_count,
            "round":         server_round,
            "n_clients":     n,
            "n_before_filter": n_before,
            "n_dup_collapsed": n_dup_collapsed,   # H.75.5
            "n_distinct_vectors": n_distinct_vectors,  # H.78
            "dup_groups":      dup_groups or None,
            "outcome":       "valid",
            # H.24: True now means Krum ran AND the scores discriminated AND
            # the winner had training data. H.20's version meant only "enough
            # clients were present", which 257 of 268 real selections satisfied
            # while selecting an update from an empty buffer.
            "krum_valid":    True,
            "krum_spread":   spread,
            "krum_margin":   margin,   # H.29: the winner beat the runner-up by this
            "krum_f":        self.krum_f,
            "client_ids":    client_ids,
            "krum_scores":   [round(s, 4) for s in scores],
            "selected_idx":  selected_idx,
            "selected_id":   selected_id,
            "num_samples":   client_samples[selected_idx],
        }
        self._krum_history.append(round_log)

        logger.info(
            f"[Krum] Round {server_round}: SELECTED client_{selected_idx} "
            f"(id={selected_id}, samples={client_samples[selected_idx]}, "
            f"n_clients={n}, krum_valid=True)"
        )
        logger.info(
            f"[Krum] Round {server_round}: Scores: "
            + " | ".join(
                f"{'*' if i == selected_idx else ' '}client_{i}={scores[i]:.4f}"
                for i in range(n)
            )
        )

        # ── Return selected weights as new global parameters ───────────────────
        aggregated_parameters = ndarrays_to_parameters(selected_weights)
        self.latest_parameters = aggregated_parameters   # Phase 7: track for checkpointing

        # ── Record metrics and run anomaly detection ───────────────────────────
        self._metrics_collector.record_round(
            round_n      = server_round,
            client_ids   = client_ids,
            krum_scores  = scores,
            selected_idx = selected_idx,
        )
        self._attack_detector.analyse_round(
            round_n      = server_round,
            client_ids   = client_ids,
            krum_scores  = scores,
            selected_idx = selected_idx,
        )

        # Metrics for Flower's built-in logging
        metrics: Dict[str, Scalar] = {
            "selected_client_idx": float(selected_idx),
            "n_clients":           float(n),
            "krum_score_selected": float(scores[selected_idx]) if scores else 0.0,
            "krum_score_min":      float(min(scores)) if scores else 0.0,
            "krum_score_max":      float(max(scores)) if scores else 0.0,
        }

        # ── Periodic in-flight checkpoint (H.20) ───────────────────────────────
        # Saving here rather than between sessions is what lets the server run
        # continuously: clients never see a disconnect. save_checkpoint()
        # swallows its own exceptions, so a failed write cannot break a round.
        if (getattr(self, '_checkpoint_every', 0)
                and self._checkpoint_model is not None
                and server_round % self._checkpoint_every == 0):
            logger.info(
                f"[Server] Round {server_round}: in-flight checkpoint "
                f"(every {self._checkpoint_every} rounds, no restart)"
            )
            save_checkpoint(self._checkpoint_model, aggregated_parameters,
                            self._checkpoint_dir)
            self._log_robustness_summary(server_round)

        return aggregated_parameters, metrics

    def _log_robustness_summary(self, server_round: int) -> None:
        """One line that qualifies the Byzantine-robustness claim.

        H.24 — this line used to read "156/156 rounds had valid Krum selection
        (100.0%), 0 DEGENERATE" on a run where 153 of those 156 selections were
        of a client with an empty buffer. It was true and it was useless: the
        only thing it tested was client count.

        FOUR outcomes are now reported, because they fail for different reasons
        and a reader needs to tell them apart:

          valid       Krum ran, scores discriminated, winner had data
          DEGENERATE  too few clients (n <= f+2); k = n-f-2 <= 0
          TIED        enough clients, but scores indistinguishable
          VACUOUS     every client reported an empty buffer

        Only `valid` supports a Byzantine-robustness claim.
        """
        deg = getattr(self, '_degenerate_rounds', 0)
        tie = getattr(self, '_tied_rounds', 0)
        vac = getattr(self, '_vacuous_rounds', 0)
        rejected = deg + tie + vac
        total = self._valid_rounds + rejected
        if not total:
            return
        pct = self._valid_rounds / total * 100
        level = logger.info if rejected == 0 else logger.warning
        level(
            f"[Robustness] Through round {server_round}: "
            f"{self._valid_rounds}/{total} rounds VALID ({pct:.1f}%) — "
            f"{deg} DEGENERATE, {tie} TIED, "
            f"{vac} VACUOUS. Byzantine-robustness claims apply "
            f"ONLY to the {self._valid_rounds} valid rounds."
        )

    # ── Evaluate aggregation ──────────────────────────────────────────────────
    def aggregate_evaluate(self, server_round, results, failures):
        """Guard Flower's inherited weighted-loss average against an all-zero
        example count.

        FOUND IN THE FIRST REAL DOCKER RUN (docker-logs-2026-08-04): the
        server CRASHED at the end of round 1 with

            File ".../strategy/aggregate.py", weighted_loss_avg
              return sum(weighted_losses) / num_total_evaluation_examples
            ZeroDivisionError: float division by zero

        taking the whole FL session down and cascading into GOAWAY /
        TRANSIENT_FAILURE on every client. Cause: a vehicle that has not yet
        buffered any windows correctly reports `num_examples=0` from
        evaluate() (there is genuinely nothing to evaluate on). Early in a
        run that is true of EVERY client simultaneously, so FedAvg divides by
        zero.

        This is a legitimate, expected state — not an error — so it must be
        handled rather than allowed to kill the server: a fleet that has not
        yet witnessed enough attack traffic simply has no evaluation signal
        this round. Returns None for the loss (Flower records "no metric"),
        and the round proceeds normally.
        """
        if not results:
            return None, {}
        total = sum(r.num_examples for _, r in results)
        if total == 0:
            logger.info(
                f"[Strategy] Round {server_round}: all {len(results)} clients reported "
                f"0 evaluation examples (no windows buffered yet) — skipping loss "
                f"aggregation this round. This is expected early in a run, not an error."
            )
            return None, {}
        return super().aggregate_evaluate(server_round, results, failures)

    # ── Metric aggregation helpers ─────────────────────────────────────────────
    @staticmethod
    def _aggregate_fit_metrics(metrics_list):
        """Aggregate fit metrics across clients for Flower's logging."""
        if not metrics_list:
            return {}
        total_samples = sum(n for n, _ in metrics_list)
        if total_samples == 0:
            return {}
        aggregated = {}
        for key in metrics_list[0][1]:
            vals = [m[key] for _, m in metrics_list if key in m]
            if vals:
                aggregated[key] = float(np.mean(vals))
        return aggregated

    @staticmethod
    def _aggregate_eval_metrics(metrics_list):
        """Aggregate evaluate metrics across clients for Flower's logging."""
        if not metrics_list:
            return {}
        total_samples = sum(n for n, _ in metrics_list)
        if total_samples == 0:
            return {}
        aggregated = {}
        for key in metrics_list[0][1]:
            weighted_vals = [
                metrics[key] * n
                for n, metrics in metrics_list
                if key in metrics
            ]
            if weighted_vals:
                aggregated[key] = float(sum(weighted_vals) / total_samples)
        return aggregated

    def get_krum_history(self) -> List[Dict]:
        """Return the full history of Krum selections across all sessions."""
        return list(self._krum_history)


# ─────────────────────────────────────────────────────────────────────────────
# Model / checkpoint loading (Phase 7)
# ─────────────────────────────────────────────────────────────────────────────
def _find_artifact(model_dir: Path, prefix: str, suffix: str) -> Path:
    """Stage 2 artifacts are named <prefix><scenario(s)><suffix>. Errors
    loudly on zero or multiple matches rather than guessing."""
    matches = sorted(model_dir.glob(f"{prefix}*{suffix}"))
    if len(matches) == 0:
        raise FileNotFoundError(f"No artifact matching '{prefix}*{suffix}' in {model_dir}")
    if len(matches) > 1:
        raise FileNotFoundError(
            f"Multiple artifacts matching '{prefix}*{suffix}' in {model_dir}: {matches} "
            f"— ambiguous, remove the stale one(s)."
        )
    return matches[0]


def load_initial_model(model_dir: str):
    """
    Load the starting STAGE 2 model for this server process.

    BUILD_PLAN.md Part D / Decision D1 item 2 (Phase 11): the federated model
    is the Stage 2 TCN, not the retired single Keras model. Stage 1 (LightGBM)
    is centrally trained and frozen — this server never loads, aggregates, or
    writes it. That is not an oversight: a tree ensemble has no weight vector
    for Krum/FedProx to operate on (Decision D1).

    Resumes from an FL checkpoint (MODEL_DIR/fl_checkpoint.pt) if one exists
    from a previous process run; otherwise starts from the centrally-trained
    stage2_tcn_*.pt baseline. Either way the SAME in-memory model object is
    reused by save_checkpoint() between sessions.

    Returns
    -------
    (model, initial_parameters) — the TCNClassifier and its state_dict as
    Flower-native Parameters, serialized in a FIXED key order (see
    vehicle/client.py for why the order must be explicit and shared).
    """
    import torch  # lazy import — keeps import cost off non-server paths

    d = Path(model_dir)
    checkpoint_path = d / CHECKPOINT_FILENAME

    # H.39: fail HERE, at startup, if the server's feature contract disagrees
    # with the shipped artifacts. The vehicle has had this check since Phase 10
    # (ids_inference.py); the server did not, and the asymmetry was the whole
    # problem. A server built to the wrong width does not crash on boot — it
    # crashes in the FIRST FL ROUND with `Error(s) in loading state_dict`,
    # because only 2 of 38 tensors differ and the parameter COUNT is identical,
    # so nothing upstream notices. Measured: a 31-numeric server against
    # 25-numeric clients is 136,770 floats vs 135,234, and Krum's
    # np.linalg.norm(flat[i] - flat[j]) breaks on the length mismatch first.
    # Nothing corrupts silently, but the failure names torch, not the contract.
    #
    # Absent manifest => WARN, do not raise. A checkpoint-only model dir is a
    # legitimate configuration (the server resumes from fl_checkpoint.pt and
    # needs no Stage 1 artifact of its own), and refusing to start because a
    # file it does not otherwise use is missing would be a worse failure than
    # the one this guards against. Verify when verification is possible.
    try:
        cols_path = _find_artifact(d, "stage1_feature_cols_", ".json")
    except FileNotFoundError:
        cols_path = None
        logger.warning(
            "[Server] No stage1_feature_cols_*.json in %s — cannot verify that "
            "this server's %d-column feature contract matches the artifacts the "
            "clients were built against. Proceeding; a mismatch will surface as "
            "a state_dict size mismatch instead.",
            d, len(NUMERIC_FEATURE_COLS) + len(CATEGORICAL_FEATURE_COLS))
    shipped_cols = json.loads(cols_path.read_text()) if cols_path else None
    if shipped_cols is not None and (
       shipped_cols.get("numeric") != list(NUMERIC_FEATURE_COLS) or
       shipped_cols.get("categorical") != list(CATEGORICAL_FEATURE_COLS)):
        raise ValueError(
            f"Feature contract mismatch between {cols_path.name} "
            f"({len(shipped_cols.get('numeric', []))} numeric + "
            f"{len(shipped_cols.get('categorical', []))} categorical) and "
            f"common/constants.py ({len(NUMERIC_FEATURE_COLS)} + "
            f"{len(CATEGORICAL_FEATURE_COLS)}). The Stage 2 TCN input width is "
            f"derived from constants.py, so this server would build a model "
            f"incompatible with every client's state_dict. The runtime feature "
            f"set is FROZEN at v1 (H.39) — this means model/ holds artifacts "
            f"from a different feature set, not that a setting is missing."
        )

    model = TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS),
        n_classes=len(STAGE2_CLASS_NAMES),
        cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * len(CATEGORICAL_FEATURE_COLS),
        # Must match gbt-tcn_v1.ipynb's Stage 2 training cell — TCNClassifier's
        # own defaults are different (channels=64). load_state_dict() below
        # fails loudly on a mismatch, so this cannot silently corrupt anything,
        # but keep it in sync with the notebook by hand.
        channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
    )

    if checkpoint_path.exists():
        logger.info(f"[Server] Resuming from FL checkpoint: {checkpoint_path}")
        model.load_state_dict(torch.load(str(checkpoint_path), map_location="cpu"))
    else:
        baseline_path = _find_artifact(d, "stage2_tcn_", ".pt")
        logger.info(
            f"[Server] No checkpoint found — starting fresh from the centrally-trained "
            f"Stage 2 baseline: {baseline_path}"
        )
        model.load_state_dict(torch.load(str(baseline_path), map_location="cpu"))

    # Cross-check the shipped class list against our own taxonomy — a silent
    # permutation here would make every client train against shuffled labels.
    classes_path = _find_artifact(d, "stage2_classes_", ".json")
    shipped = json.loads(classes_path.read_text())
    if shipped != STAGE2_CLASS_NAMES:
        raise ValueError(
            f"Shipped stage2_classes_*.json order {shipped!r} does not match "
            f"common/class_taxonomy.py's STAGE2_CLASS_NAMES {STAGE2_CLASS_NAMES!r}."
        )

    sd = model.state_dict()
    param_keys = list(sd.keys())
    weights = [sd[k].detach().cpu().numpy() for k in param_keys]
    logger.info(
        f"[Server] Stage 2 TCN loaded. state_dict entries={len(weights)}, "
        f"Total params={sum(w.size for w in weights):,}"
    )
    return model, ndarrays_to_parameters(weights)


def save_checkpoint(model, parameters: Parameters, model_dir: str) -> None:
    """
    Persist the current global Stage 2 weights so a full process restart
    resumes FL progress instead of restarting from the central baseline.
    Reuses the already-loaded model object rather than reconstructing it.
    """
    import torch
    try:
        weights = parameters_to_ndarrays(parameters)
        param_keys = list(model.state_dict().keys())
        if len(weights) != len(param_keys):
            raise ValueError(
                f"checkpoint refused: {len(weights)} arrays vs {len(param_keys)} "
                f"state_dict entries"
            )
        state = OrderedDict(
            (k, torch.tensor(w, dtype=torch.float32)) for k, w in zip(param_keys, weights)
        )
        model.load_state_dict(state)
        checkpoint_path = Path(model_dir) / CHECKPOINT_FILENAME
        torch.save(model.state_dict(), str(checkpoint_path))
        logger.info(f"[Server] Checkpoint saved to {checkpoint_path}")
    except Exception as e:
        logger.error(f"[Server] Failed to save checkpoint: {e} — continuing without it")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────
def main():
    """
    Start the Flower FL server for indefinite operation: an outer loop
    chains checkpointed sessions of NUM_ROUNDS rounds each, forever, so the
    system never hits a hard "10 rounds then exit" ceiling (BUILD_PLAN.md
    Phase 7 / Requirements §6.4). The strategy instance — and therefore its
    Krum history, aggregation metrics, and attack-detector state — persists
    across every session.
    """
    logger.info("=" * 60)
    logger.info("  V2V IDS Federated Learning Server (indefinite operation)")
    logger.info(f"  Rounds per session: {NUM_ROUNDS}")
    logger.info(f"  Min clients:        {MIN_FIT_CLIENTS}")
    logger.info(f"  Krum f:             {KRUM_F}")
    logger.info(f"  Proximal mu:        {PROXIMAL_MU}")
    logger.info(f"  Port:               {FL_SERVER_PORT}")
    logger.info("=" * 60)

    model, initial_parameters = load_initial_model(MODEL_DIR)

    strategy = KrumFedProxStrategy(
        initial_parameters = initial_parameters,
        krum_f             = KRUM_F,
        proximal_mu        = PROXIMAL_MU,
        local_epochs       = LOCAL_EPOCHS,
        batch_size         = BATCH_SIZE,
        num_rounds         = NUM_ROUNDS,
    )

    # ── Continuous mode (H.20) ────────────────────────────────────────────────
    # One long-lived start_server() call, checkpointing from inside
    # aggregate_fit(). Clients connect once and stay connected: no periodic
    # disconnect, no reconnect storm, no settle wait after the first round.
    if FL_CONTINUOUS:
        strategy._session_count = 1
        strategy._checkpoint_model = model
        strategy._checkpoint_dir = MODEL_DIR
        strategy._checkpoint_every = CHECKPOINT_EVERY_ROUNDS
        logger.info(
            f"\n{'='*60}\n  CONTINUOUS mode — one session, checkpoint every "
            f"{CHECKPOINT_EVERY_ROUNDS} rounds\n  Clients stay connected; no "
            f"periodic restart\n{'='*60}"
        )
        try:
            fl.server.start_server(
                server_address = f"0.0.0.0:{FL_SERVER_PORT}",
                config         = fl.server.ServerConfig(num_rounds=CONTINUOUS_MAX_ROUNDS),
                strategy       = strategy,
            )
        finally:
            # Save whatever the last round produced, even on Ctrl-C or crash —
            # otherwise up to CHECKPOINT_EVERY_ROUNDS rounds of work is lost.
            logger.info("[Server] Shutting down — saving final checkpoint")
            save_checkpoint(model, strategy.latest_parameters, MODEL_DIR)
            strategy._log_robustness_summary(-1)
        return

    session = 0
    while True:
        session += 1
        strategy._session_count = session
        round_start = (session - 1) * NUM_ROUNDS + 1
        round_end   = session * NUM_ROUNDS
        logger.info(
            f"\n{'='*60}\n  Starting FL session {session} "
            f"(global rounds {round_start}-{round_end})\n{'='*60}"
        )

        fl.server.start_server(
            server_address = f"0.0.0.0:{FL_SERVER_PORT}",
            config         = fl.server.ServerConfig(num_rounds=NUM_ROUNDS),
            strategy       = strategy,
        )
        strategy._log_robustness_summary(round_end)

        # ── Checkpoint + resume point for the next session ─────────────────────
        save_checkpoint(model, strategy.latest_parameters, MODEL_DIR)
        strategy.initial_parameters = strategy.latest_parameters

        # ── Post-session summary (cumulative across all sessions so far) ───────
        history = strategy.get_krum_history()
        if history:
            logger.info("\n" + "=" * 60)
            logger.info(f"  Krum Selection Summary (all sessions, {len(history)} rounds total)")
            logger.info("=" * 60)
            for entry in history[-NUM_ROUNDS:]:   # this session's rounds only, keep it short
                logger.info(
                    f"  Session {entry['session']} Round {entry['round']:>2}: "
                    f"selected={entry['selected_id']} "
                    f"score={entry['krum_scores'][entry['selected_idx']]:.4f}"
                )
            logger.info("=" * 60)

        logger.info(strategy._metrics_collector.summary())
        suspects = strategy._attack_detector.persistent_suspects
        if suspects:
            logger.error(
                f"\n  ⚠ PERSISTENT FL POISONERS IDENTIFIED: {suspects}\n"
                f"  These clients were flagged as outliers for "
                f"{FLAG_CONSECUTIVE_ROUNDS} or more consecutive rounds."
            )
        else:
            logger.info("  No persistent FL poisoners detected so far.")

        logger.info(f"[Server] Session {session} complete — starting next session "
                     f"(clients will reconnect automatically)")


if __name__ == "__main__":
    main()
