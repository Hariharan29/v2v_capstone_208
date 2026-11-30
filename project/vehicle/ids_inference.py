"""
ids_inference.py — IDS Model Inference Engine (BUILD_PLAN.md Part D / Phase 10)
================================================================================
Loads the two-stage GBT+TCN cascade ONCE at startup — replaces the retired
single 20-class Keras model (CLAUDE.md's stack section / BUILD_PLAN.md
Phases 5/5b):

    Stage 1 — LightGBM binary gate (Benign vs. malicious), native `.txt`
              booster, frozen/read-only (BUILD_PLAN.md Decision D1) — runs
              on EVERY message, from the first one (LightGBM handles NaN
              natively in split-finding; confirmed Stage 1 does no
              imputation, so cold-start NaN features are valid input).
    Stage 2 — PyTorch TCN, 14-way attack-subtype classifier — runs ONLY
              when Stage 1 flags malicious AND >=WINDOW_SIZE=15 messages
              are buffered for that sender (Part D item 4's cascade spec).
              Below that threshold, or for a Stage-1-flagged
              trafficCongestionSybil message (which structurally can never
              accumulate 15 messages from one phantom sender — see
              feature_engineering_online.py), subtype is reported as
              "unknown" rather than guessed.

Per-sender streaming feature computation is common/feature_engineering_online.py's
OnlineFeatureEngine (validated against real data by
tests/test_phase10_feature_parity.py) — this module owns the WINDOW_SIZE=15
sliding buffer of those feature vectors per sender and the cascade decision;
it does not recompute features itself.

Caller contract: `ingest(msg)` expects a `common.message_schema.BSMMessage`
with the receiver_* fields (and rcvTime_ns) ALREADY filled in — a real
receiving vehicle knows its own current state at all times; filling those
fields in is vehicle.py's job (BUILD_PLAN.md Part D item 5), immediately
after verify+decrypt, before calling this engine.

Owner: Member A
"""

from __future__ import annotations
import json
import logging
import os
import threading
from collections import OrderedDict, deque, namedtuple
from time import perf_counter as _perf
from pathlib import Path
from typing import Optional

import numpy as np

from common.constants import (
    NUMERIC_FEATURE_COLS,
    CATEGORICAL_FEATURE_COLS,
    WINDOW_SIZE,
    DRIVERS_PROFILE_TO_CODE,
    STAGE1_DRIVERS_PROFILE_TO_CODE,
    ATTACK_FAMILY,
    UNKNOWN_FAMILY,
    family_of,
)
from common.class_taxonomy import (
    STAGE2_CLASS_NAMES,
    SYBIL_CLASS_NAME,
    BENIGN_CLASS_NAME,
    BENIGN_CLASS_IDX,
    CLASS_NAME_TO_IDX,
)
from common.feature_engineering_online import OnlineFeatureEngine
from common.model_tcn import TCNClassifier

logger = logging.getLogger(__name__)

UNKNOWN_SUBTYPE = "unknown"

InferenceResult = namedtuple(
    "InferenceResult",
    # H.38: `family` and `family_confidence` APPENDED, never inserted —
    # existing positional construction and unpacking stay valid.
    ["is_attack_class", "is_confident", "class_idx", "class_name", "confidence",
     "stage", "family", "family_confidence"],
    # DEFAULTS so the two new fields are OPTIONAL. Without them every existing
    # construction of InferenceResult — including several in the test suite —
    # becomes a TypeError, which is precisely the "all consumers must move
    # together" breakage a frozen-contract change is supposed to avoid. The
    # runtime paths all set both explicitly; the default only covers callers
    # that predate H.38.
    defaults=(UNKNOWN_FAMILY, 0.0),
)
# is_attack_class : bool  — Stage 1's own calibrated malicious/benign verdict.
#                            Defined from message 1 (NaN-tolerant GBT).
# is_confident    : bool  — mirrors is_attack_class. Stage 1's threshold was
#                            itself calibrated (by recall target, not max-F1
#                            — see gbt-tcn_v1.ipynb) specifically to BE the
#                            "confident enough to act on" boundary; there is
#                            no separate softmax-over-16-classes confidence
#                            concept anymore (that was the old flat Keras
#                            classifier's shape). Kept as its own field
#                            (rather than collapsing into is_attack_class)
#                            so vehicle.py's existing `result.is_confident`
#                            call sites keep working unchanged; revisit if a
#                            more nuanced network-action gate is wanted once
#                            item 5 (vehicle.py) is ported.
# class_idx       : int   — index into common.class_taxonomy.CLASS_NAMES
#                            (the 16-way full space: Benign + 15 attacks),
#                            NOT into STAGE2_CLASS_NAMES (14-way) — this is
#                            a DIFFERENT index space, converted once here so
#                            every downstream consumer only deals with one.
# class_name      : str   — "Benign" | one of STAGE2_CLASS_NAMES | "unknown"
# confidence      : float — Stage 1's malicious-probability when subtype is
#                            "unknown" or Benign; Stage 2's softmax
#                            probability for the named class otherwise.
# stage           : str   — "stage1_only" | "stage1_stage2" — which stage(s)
#                            actually ran, for logging/diagnostics.

UNKNOWN_CLASS_IDX = -1   # class_idx has no meaning when class_name == "unknown"


# ─────────────────────────────────────────────────────────────────────────────
# Model loader (singleton, thread-safe via module-level globals)
# ─────────────────────────────────────────────────────────────────────────────
_stage1_model = None
_stage1_threshold: Optional[float] = None
_stage2_model = None
# H.56 defect 2: guards the shared Stage 2 TCN against concurrent access from
# the FL client thread. Module-level and re-entrant — see stage2_lock().
_stage2_model_lock = threading.RLock()
_stage2_scaler_mean: Optional[np.ndarray] = None
_stage2_scaler_std: Optional[np.ndarray] = None
_device = None


def _find_artifact(model_dir: Path, prefix: str, suffix: str) -> Path:
    """Artifacts are named <prefix><scenario(s)><suffix> — the scenario part
    is whatever the Kaggle run was trained on, not hardcoded here. Errors
    loudly on zero or multiple matches rather than silently guessing which
    one to load."""
    matches = sorted(model_dir.glob(f"{prefix}*{suffix}"))
    if len(matches) == 0:
        raise FileNotFoundError(f"No artifact matching '{prefix}*{suffix}' in {model_dir}")
    if len(matches) > 1:
        raise FileNotFoundError(
            f"Multiple artifacts matching '{prefix}*{suffix}' in {model_dir}: {matches} "
            f"— ambiguous, remove the stale one(s)."
        )
    return matches[0]


def _load_artifacts(model_dir: str):
    """Load Stage 1 + Stage 2 once. Called from IDSInferenceEngine.__init__."""
    global _stage1_model, _stage1_threshold
    global _stage2_model, _stage2_scaler_mean, _stage2_scaler_std, _device
    if _stage1_model is not None:
        return  # already loaded

    import lightgbm as lgb  # lazy import
    import torch            # lazy import

    d = Path(model_dir)
    _device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # ── Stage 1: LightGBM binary gate ──────────────────────────────────────
    stage1_path = _find_artifact(d, "stage1_gbt_", ".txt")
    logger.info(f"[IDS] Loading Stage 1 (LightGBM) from {stage1_path}")
    _stage1_model = lgb.Booster(model_file=str(stage1_path))

    cols_path = _find_artifact(d, "stage1_feature_cols_", ".json")
    shipped_cols = json.loads(cols_path.read_text())
    if shipped_cols.get("numeric") != NUMERIC_FEATURE_COLS or \
       shipped_cols.get("categorical") != CATEGORICAL_FEATURE_COLS:
        raise ValueError(
            "Shipped stage1_feature_cols_*.json does not match common/constants.py's "
            "NUMERIC_FEATURE_COLS/CATEGORICAL_FEATURE_COLS order — the model would "
            "silently receive columns in the wrong order. Re-train or fix constants.py."
        )

    # ── The Stage 1 operating point (H.75.3) ───────────────────────────────
    # TWO different numbers, and conflating them has already cost this project
    # a silent divergence:
    #
    #   calibrated_threshold  — what the training run CALIBRATED, 0.9681 for
    #                           V1. A property of the model, shipped in the
    #                           artifact, never edited.
    #   operating point       — what a RUN chooses to detect at. Every sweep
    #                           to date ran at 0.995, which
    #                           benchmark/threshold_analysis.py recommended.
    #
    # Until now the operating point had NO mechanism: the only way to reach
    # 0.995 was to hand-edit `calibrated_threshold` inside the shipped
    # artifact on the run machine. That edit is not in the repo, so this
    # checkout reads 0.9681 while every captured log says 0.9950 — a rebuild
    # from source silently detects at a different threshold, and would have
    # presented as a regression in the middle of the H.74 sweep re-run.
    #
    # IDS_STAGE1_THRESHOLD is now the operating point. Empty or unset means
    # "use the artifact", so the default behaviour is byte-identical to
    # before. The artifact is never written.
    metrics_path = _find_artifact(d, "stage1_metrics_", ".json")
    _calibrated = float(json.loads(metrics_path.read_text())["calibrated_threshold"])
    _override = (os.environ.get("IDS_STAGE1_THRESHOLD") or "").strip()
    if _override:
        try:
            _stage1_threshold = float(_override)
        except ValueError:
            raise ValueError(
                f"IDS_STAGE1_THRESHOLD={_override!r} is not a number. Unset it to use "
                f"the artifact's calibrated {_calibrated:.4f}."
            )
        if not 0.0 < _stage1_threshold <= 1.0:
            raise ValueError(
                f"IDS_STAGE1_THRESHOLD={_stage1_threshold} is outside (0, 1]. Stage 1 "
                f"emits a probability; a threshold outside that range detects "
                f"everything or nothing."
            )
        _threshold_source = f"IDS_STAGE1_THRESHOLD (artifact says {_calibrated:.4f})"
    else:
        _stage1_threshold = _calibrated
        _threshold_source = "artifact calibrated_threshold"
    # Format kept EXACTLY as before ("Stage 1 calibrated threshold: %.4f"):
    # benchmark/threshold_analysis.py's RE_THRESH matches this line, and every
    # log ever captured carries it. The source is appended, not substituted.
    logger.info(
        f"[IDS] Stage 1 calibrated threshold: {_stage1_threshold:.4f} "
        f"[source: {_threshold_source}]"
    )

    # ── Stage 2: PyTorch TCN, 14-way subtype ───────────────────────────────
    stage2_classes_path = _find_artifact(d, "stage2_classes_", ".json")
    shipped_classes = json.loads(stage2_classes_path.read_text())
    if shipped_classes != STAGE2_CLASS_NAMES:
        raise ValueError(
            f"Shipped stage2_classes_*.json order {shipped_classes!r} does not match "
            f"common/class_taxonomy.py's STAGE2_CLASS_NAMES {STAGE2_CLASS_NAMES!r} — "
            f"a mismatch here silently permutes every Stage 2 prediction."
        )

    stage2_pt_path = _find_artifact(d, "stage2_tcn_", ".pt")
    # Architecture hyperparameters MUST match what gbt-tcn_v1.ipynb's Stage 2
    # training cell actually constructs (`channels=96, n_blocks=5,
    # dropout=0.2, head_hidden=128` — TCNClassifier's own bare defaults are
    # DIFFERENT, e.g. channels=64) — load_state_dict() below fails loudly
    # on any mismatch, so a drift here can't silently corrupt inference, but
    # keep this in sync with the notebook by hand until a shipped
    # stage2_arch_*.json artifact makes it self-describing (not yet done).
    _stage2_model = TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS),
        n_classes=len(STAGE2_CLASS_NAMES),
        cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * len(CATEGORICAL_FEATURE_COLS),
        channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
    ).to(_device)
    state_dict = torch.load(str(stage2_pt_path), map_location=_device)
    _stage2_model.load_state_dict(state_dict)
    _stage2_model.eval()
    logger.info(f"[IDS] Loaded Stage 2 (TCN) from {stage2_pt_path}, device={_device}")

    scaler_path = _find_artifact(d, "stage2_scaler_", ".npz")
    scaler = np.load(str(scaler_path))
    _stage2_scaler_mean = scaler["mean"].astype(np.float32)
    _stage2_scaler_std = scaler["std"].astype(np.float32)

    logger.info("[IDS] All artifacts loaded.")


def _encode_categorical(value: str, mapping: dict, unknown_fallback: float) -> float:
    return float(mapping.get(str(value).upper(), unknown_fallback))


def _stage2_numeric_block(window) -> np.ndarray:
    """The (WINDOW_SIZE, N_numeric) float32 numeric block EXACTLY as the TCN
    consumes it — extracted, NaN-filled, and standardised with the shipped
    scaler.

    H.56 defect 1: this function exists so there is ONE definition of Stage 2's
    numeric preprocessing. `_run_stage2` (inference) and `get_window_array`
    (the FL replay buffer) previously each had their own copy, and the buffer's
    copy omitted the scaler — so the model was federated-trained on raw
    coordinates in the hundreds of thousands and inferred on standardised
    values near zero.
    """
    numeric = np.stack([
        [float(f[c]) for c in NUMERIC_FEATURE_COLS] for f in window
    ]).astype(np.float32)
    numeric = np.nan_to_num(numeric, nan=0.0, posinf=0.0, neginf=0.0)
    if _stage2_scaler_mean is None or _stage2_scaler_std is None:
        raise RuntimeError(
            "Stage 2 scaler not loaded — refusing to produce an unscaled "
            "window. Call _load_artifacts() first."
        )
    return (numeric - _stage2_scaler_mean) / _stage2_scaler_std


def _stage2_categorical_block(window) -> np.ndarray:
    """The (WINDOW_SIZE, N_categorical) block as float32 integer codes.

    Returned as float32 so `get_window_array` can concatenate it with the
    numeric block into a single array; `_run_stage2` and `client.py` both cast
    to int64 before the embedding layers. See _stage2_numeric_block for why
    these are shared helpers rather than inline duplicates.
    """
    return np.stack([
        [_encode_categorical(f[c], DRIVERS_PROFILE_TO_CODE, len(DRIVERS_PROFILE_TO_CODE))
         for c in CATEGORICAL_FEATURE_COLS]
        for f in window
    ]).astype(np.float32)


# ── H.90: bound on per-sender tracked state ──────────────────────────────────
# Every distinct sender_id leaves permanent state in five parallel maps
# (_windows, _last_msg_id, _window_version, _numeric_memo, and the online
# feature engine). Nothing ever evicted it. Measured: 6.53 KB retained per
# distinct sender, so the phantom pool available to a multi-identity Sybil
# attacker (44,408 in highway_7/Test) would cost ~283 MB PER RECEIVER — an
# amplification vector that H.79 made reachable.
#
# A COUNT bound, deliberately not an idle timeout. A timeout could evict a slow
# but live sender mid-run, emptying its Stage 2 window and turning a named
# verdict into 'unknown' — precisely the H.60 defect, which cost naming
# 1.3% -> 37.9%. A count bound only acts when the sender count exceeds it.
#
# The default cannot fire in any recorded configuration. Measured maximum
# distinct senders at one receiver: 2-17 across the six sweep cells (the fleet
# size caps it) and 148 in the multi-identity Sybil run. 2048 is two orders of
# magnitude above the worst observed, so FINDINGS 20-23 are unaffected.
#
# `or`-form, not the two-argument get: a compose passthrough renders an unset
# variable as the EMPTY STRING and the two-argument form would return "" (H.75.10).
IDS_MAX_TRACKED_SENDERS = int(
    (os.environ.get("IDS_MAX_TRACKED_SENDERS") or "2048").strip())


def stage2_lock():
    """The lock guarding the SHARED Stage 2 TCN instance.

    H.56 defect 2. `vehicle.py` hands `get_stage2_model()` to the FL client and
    runs that client in a ThreadPoolExecutor thread, so federated training and
    IDS inference touch one object from two threads. Every reader and writer of
    the shared model must hold this:

      - `_run_stage2`  — around the forward pass
      - `client.py`    — around `load_state_dict` and around the copy-back of
                         trained weights

    Re-entrant because the inference path may nest calls under it. Training
    itself runs OUTSIDE the lock, on a detached copy, so a multi-epoch round
    never stalls detection.
    """
    return _stage2_model_lock


def get_stage2_model():
    """The loaded Stage 2 TCN (a real torch.nn.Module, module-level singleton
    — see _load_artifacts). BUILD_PLAN.md Decision D1: Stage 2 is the
    federated component, so vehicle.py's FL client loop needs a reference to
    THIS SAME model instance (not a second copy loaded separately) to pass
    to IDSFlowerClient once client.py is ported to PyTorch (Phase 11, not
    yet done — this accessor exists so vehicle.py's wiring is ready for it).
    Returns None if no IDSInferenceEngine has been constructed yet."""
    return _stage2_model


# ─────────────────────────────────────────────────────────────────────────────
# Inference Engine
# ─────────────────────────────────────────────────────────────────────────────
class IDSInferenceEngine:
    """
    Maintains per-sender streaming feature state + a WINDOW_SIZE sliding
    buffer of feature vectors, and runs the Stage 1 -> Stage 2 cascade.

    Usage:
        engine = IDSInferenceEngine(model_dir="/app/model")
        result = engine.ingest(bsm)   # bsm: BSMMessage, receiver_* filled in
        if result and result.is_attack_class and result.is_confident:
            ...
    """

    def __init__(
        self,
        model_dir: Optional[str] = None,
        window_size: int = WINDOW_SIZE,
        confidence_threshold: float = 0.5,
    ):
        if model_dir is None:
            model_dir = os.environ.get("MODEL_DIR", "/app/model")

        _load_artifacts(model_dir)

        self.window_size = window_size
        self.confidence_threshold = confidence_threshold

        self._feature_engine = OnlineFeatureEngine()
        # Per-sender sliding window of feature dicts (from the online engine)
        # OrderedDict, not dict: eviction is LRU and needs move_to_end.
        # Insertion order alone would evict the OLDEST sender rather than
        # the least recently HEARD FROM, which is the wrong one to drop.
        self._windows: OrderedDict[str, deque] = OrderedDict()
        self._evicted_senders = 0

        # H.55: last messageID seen per sender, for trajectory-session
        # detection. Read tolerantly in ingest() for the same reason the timing
        # probe is (tests construct this engine via __new__).
        self._last_msg_id: dict[str, int] = {}
        self._session_resets = 0

        # H.57 (P1a): memoised Stage 2 numeric block, per sender.
        # `_stage2_numeric_block` is a nested Python comprehension over the
        # whole WINDOW_SIZE window and runs on the hottest path in the vehicle.
        # On a DETECTION it used to run twice for the same window — once in
        # _run_stage2 and again in get_window_array when buffering the sample
        # for FL. Keyed by a per-sender version counter bumped on every ingest,
        # so a stale window can never be served.
        self._window_version: dict[str, int] = {}
        self._numeric_memo: dict[str, tuple] = {}

        # H.50: dt_sender timing probe. Constructed lazily-tolerantly — several
        # tests build this engine via __new__ and would otherwise miss the
        # attribute (the H.38/H.47 lesson: new required state breaks every
        # existing construction site).
        try:
            from timing_probe import TimingProbe          # flat in the image
        except ImportError:                                # pragma: no cover
            from vehicle.timing_probe import TimingProbe   # repo layout
        self._timing_probe = TimingProbe(
            os.environ.get("VEHICLE_ID", "vehicle_00"))

        # H.62: the SAME profile object vehicle.py records verify/ingest into,
        # so one summary line covers the whole per-message cost. Resolved
        # tolerantly for the same reason the timing probe is.
        try:
            try:
                from rx_profile import get_profile          # flat in the image
            except ImportError:
                from vehicle.rx_profile import get_profile  # repo layout
            self._rx_profile = get_profile(
                os.environ.get("VEHICLE_ID", "vehicle_00"))
        except Exception:                                    # pragma: no cover
            self._rx_profile = None

    # ── Public API ────────────────────────────────────────────────────────────
    def ingest(self, msg) -> Optional[InferenceResult]:
        """
        Compute this message's engineered features (updating this sender's
        streaming history as a side effect), append to that sender's
        WINDOW_SIZE buffer, and run the Stage 1 -> Stage 2 cascade.

        `msg` must be a BSMMessage with receiver_* fields (and rcvTime_ns)
        already filled in by the caller.
        """
        sender = msg.sender_id

        # H.55 — TRAJECTORY SESSION BOUNDARY.
        # A replayed sender that reaches the end of its recorded trace wraps to
        # the start, teleporting 144-1698 m (62-470x its median per-message
        # step). Four of the 25 V1 features are per-sender position deltas
        # (`pos_delta_mag`, `pos_consistency_error`, `pos_delta_mag_roll_mean`,
        # `pos_delta_mag_roll_std`), and with ROLLING_WINDOW=5 each jump also
        # contaminates the next five messages — so a benign vehicle would
        # otherwise present a textbook position-falsification signature roughly
        # 4-17 times per vehicle in a 20-minute run.
        #
        # The generators signal the restart by resetting messageID to 0. A
        # decrease therefore means "new trajectory session", and the correct
        # response is to drop this sender's streaming history so the first
        # message after the wrap is a cold start with NaN deltas — IDENTICAL to
        # a genuinely first-seen sender, which is in-distribution because
        # training has exactly that at every sender's first row.
        #
        # This does not suppress detections: only the delta features go NaN for
        # one message, and every absolute feature is still scored.
        msg_id = getattr(msg, "messageID", None)
        if msg_id is not None:
            seen = getattr(self, "_last_msg_id", None)
            if seen is None:
                seen = self._last_msg_id = {}
            prev_id = seen.get(sender)
            if prev_id is not None and msg_id < prev_id:
                # H.60: begin_trajectory_session(), NOT reset_sender(). The
                # latter also drops the Stage 2 window, which blinded subtype
                # naming for 15 messages after every wrap and took the measured
                # unknown rate from 1.3% to 37.9%.
                self.begin_trajectory_session(sender)
                self._session_resets = getattr(self, "_session_resets", 0) + 1
                logger.info(
                    f"[IDS] {sender}: trajectory session boundary "
                    f"(messageID {prev_id} -> {msg_id}) — delta features reset, "
                    f"Stage 2 window retained"
                )
            seen[sender] = msg_id

        # P1a: this sender's window is about to change, so any memoised block
        # for it is now stale. Bump BEFORE the mutation, not after.
        ver = getattr(self, "_window_version", None)
        if ver is None:
            ver = self._window_version = {}
        ver[sender] = ver.get(sender, 0) + 1

        features = self._feature_engine.ingest_message(
            sender_id=sender,
            rcvTime_ns=msg.rcvTime_ns,
            sender_pos_x=msg.sender_pos_x, sender_pos_y=msg.sender_pos_y, sender_pos_z=msg.sender_pos_z,
            sender_spd=msg.sender_spd, sender_acl=msg.sender_acl, sender_hed=msg.sender_hed,
            sender_distance_to_road_edge=msg.sender_distance_to_road_edge,
            sender_drivers_profile=msg.sender_drivers_profile,
            receiver_pos_x=msg.receiver_pos_x, receiver_pos_y=msg.receiver_pos_y, receiver_pos_z=msg.receiver_pos_z,
            receiver_spd=msg.receiver_spd, receiver_acl=msg.receiver_acl, receiver_hed=msg.receiver_hed,
            receiver_drivers_profile=msg.receiver_drivers_profile,
        )

        if sender not in self._windows:
            self._windows[sender] = deque(maxlen=self.window_size)
            self._evict_if_over_capacity(sender)
        self._windows[sender].append(features)
        # Mark as most-recently-heard-from. O(1) on an OrderedDict.
        # Tolerant of a plain dict: several tests build this engine via
        # __new__ and assign `_windows = {}`, and the same lesson applies here
        # as to _numeric_memo/_timing_probe above — adding required state must
        # not break every existing construction site (H.38/H.47).
        if isinstance(self._windows, OrderedDict):
            self._windows.move_to_end(sender)

        # H.50: record dt_sender BEFORE the cascade runs, so the sample is
        # taken for every message including ones that end up Benign — the
        # distribution is the point, and gating it on a verdict would sample
        # only the tail. One list append and a clock comparison; the summary
        # I/O happens once per IDS_TIMING_LOG_EVERY_S.
        if getattr(self, "_timing_probe", None) is not None:
            self._timing_probe.observe(sender, features.get("dt_sender"))

        return self._run_inference(sender)

    def _evict_if_over_capacity(self, just_added: str) -> None:
        """Drop the least-recently-heard-from senders past the count bound.

        H.90. Eviction goes through `reset_sender()` so every parallel map is
        cleared by the SAME code the blacklist path uses — five maps drifting
        apart is exactly how a partial reset becomes a stale-window bug.

        `just_added` is never evicted: dropping the sender whose message is
        being processed would discard the window immediately after creating it.
        """
        cap = IDS_MAX_TRACKED_SENDERS
        # A plain dict has no LRU order, so eviction would pick arbitrarily.
        # Skip rather than guess: the only constructions that use one are tests.
        if cap <= 0 or not isinstance(self._windows, OrderedDict):
            return
        if len(self._windows) <= cap:
            return
        while len(self._windows) > cap:
            oldest, _ = next(iter(self._windows.items()))
            if oldest == just_added:
                # Only possible when cap is 1; nothing else is evictable.
                break
            self.reset_sender(oldest)
            self._evicted_senders += 1
            if self._evicted_senders in (1, 10, 100) or \
                    self._evicted_senders % 1000 == 0:
                logger.warning(
                    f"[IDS] Evicted least-recently-used sender {oldest!r} — "
                    f"tracking {len(self._windows)}/{cap} senders "
                    f"({self._evicted_senders} evicted so far). Expected only "
                    f"under an identity-churn attack; raise "
                    f"IDS_MAX_TRACKED_SENDERS if a legitimate fleet is larger."
                )

    def reset_sender(self, sender_id: str):
        """FULL reset — streaming history AND the Stage 2 window.

        For BLACKLISTING only. A sender that was silenced and is later
        re-admitted should not be judged on history accumulated before it was
        silenced, so a complete cold start is correct there.

        Do NOT call this for a replay wrap: see begin_trajectory_session(),
        and H.60 for what happened when the two were the same call.
        """
        self._feature_engine.reset_sender(sender_id)
        self._windows.pop(sender_id, None)
        getattr(self, "_numeric_memo", {}).pop(sender_id, None)
        getattr(self, "_window_version", {}).pop(sender_id, None)

    def begin_trajectory_session(self, sender_id: str):
        """PARTIAL reset for a replay WRAP — history only, window RETAINED.

        H.60. H.55 used reset_sender() here, which also dropped the Stage 2
        window. Stage 2 is gated on a full 15-message window, so every wrap
        blinded subtype naming for 15 messages. Attacker trajectories are short
        (220 messages, wrapping 4x in a 180 s run) and each wrap is seen by
        every receiver, so the cost compounded: the measured 'unknown' rate went
        from 1.3% (v14, pre-H.55) to 37.9%, with 70% of unknowns falling within
        15 messages of a boundary. Detection was never affected — Stage 1 runs
        per message — but naming collapsed.

        Clearing the window was never needed to achieve H.55's goal. The
        teleport reaches the model ONLY through the difference features, and
        those come only from the _SenderState dropped here: with it gone,
        pos_delta_mag and pos_consistency_error are NaN for the wrap message and
        the 144-1698 m jump never becomes a number the model reads.

        The window holds already-computed feature dicts, not a trajectory. A
        pre-wrap entry is a valid feature vector from the same sender, and the
        one entry that could have been contaminated — the delta spanning the
        wrap — is exactly the one this reset makes NaN. Those entries age out
        through the deque's maxlen within 15 messages anyway.

        The NaN row itself is an already-handled case: _stage2_numeric_block
        zero-fills before standardising, which is what every sender's genuine
        first message gets, and training contains that case at every sender's
        first row.
        """
        self._feature_engine.reset_sender(sender_id)
        # Deliberately NOT self._windows.pop(...) — that is the H.60 defect.
        # The memo is dropped even though its version counter already
        # invalidates it, so the invariant stays explicit rather than implied.
        getattr(self, "_numeric_memo", {}).pop(sender_id, None)

    def get_window_array(self, sender_id: str) -> Optional[np.ndarray]:
        """
        This sender's current window as a (WINDOW_SIZE, N_FEATURES) float32
        array, in NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS order —
        the exact window Stage 2 just classified. Returns None unless the
        window is full.

        Used by vehicle.py to buffer the window for Stage 2's federated
        continual learning (Phase 11). Categorical columns are emitted as
        their integer codes cast to float so the whole window is one array;
        client.py splits them back out on the same boundary and casts to
        int64 before the embedding layers. NaNs are zero-filled to match
        _run_stage2's own preprocessing exactly — a buffered window must be
        identical to what the model actually saw.
        """
        window = self._windows.get(sender_id)
        if window is None or len(window) < self.window_size:
            return None

        # H.56 defect 1 — this MUST go through the same helpers `_run_stage2`
        # uses. It previously duplicated the preprocessing and omitted the
        # standardisation step, so the replay buffer stored RAW features while
        # inference saw scaled ones: FL trained the TCN on sender_pos_y around
        # 454,574 while it was served values around 0. That is exactly the
        # train/serve mismatch requirement 6.2 exists to prevent, and it made
        # every federated round drag the model away from the space it is
        # actually used in.
        #
        # Sharing the helpers is the point: two copies of this preprocessing is
        # what allowed them to diverge silently in the first place.
        numeric = self._numeric_block(sender_id, window)
        categorical = _stage2_categorical_block(window)

        return np.concatenate([numeric, categorical], axis=1)

    # ── Internal ──────────────────────────────────────────────────────────────
    def _stage1_row(self, features: dict) -> np.ndarray:
        numeric = [float(features[c]) for c in NUMERIC_FEATURE_COLS]
        categorical = [
            _encode_categorical(features[c], STAGE1_DRIVERS_PROFILE_TO_CODE, float("nan"))
            for c in CATEGORICAL_FEATURE_COLS
        ]
        return np.array(numeric + categorical, dtype=np.float64).reshape(1, -1)

    def _run_inference(self, sender: str) -> InferenceResult:
        window = self._windows[sender]
        latest = window[-1]

        # ── Stage 1: every message ─────────────────────────────────────────
        row = self._stage1_row(latest)
        stage1_prob = float(_stage1_model.predict(row)[0])
        is_attack_class = stage1_prob >= _stage1_threshold

        if not is_attack_class:
            result = InferenceResult(
                is_attack_class=False, is_confident=False,
                class_idx=BENIGN_CLASS_IDX, class_name="Benign",
                confidence=1.0 - stage1_prob, stage="stage1_only",
                # Benign is its own family; no Stage 2 ran, so family
                # confidence mirrors the Stage 1 judgement.
                #
                # H.42: this read `family_of(class_name)`, and `class_name` is
                # not bound on this branch — it is assigned only by the Stage 2
                # path further down, which this return precedes. Every BENIGN
                # message raised NameError, i.e. the most common path in the
                # system. It survived review because the H.38 test asserted the
                # SOURCE STRING `family=family_of(class_name)` rather than
                # executing the branch. Tests now drive the real method.
                family=family_of(BENIGN_CLASS_NAME),
                family_confidence=1.0 - stage1_prob,
            )
            logger.debug(f"[IDS] sender={sender} Benign (stage1_prob={stage1_prob:.4f})")
            return result

        # ── Stage 2: only when Stage 1 flags malicious AND the window is full ──
        if len(window) < self.window_size:
            result = InferenceResult(
                is_attack_class=True, is_confident=True,
                class_idx=UNKNOWN_CLASS_IDX, class_name=UNKNOWN_SUBTYPE,
                confidence=stage1_prob, stage="stage1_only",
                # Window too short for Stage 2 — the subtype is 'unknown', so
                # the family is unknown too. Never guessed.
                #
                # H.42: this is ALSO the path every trafficCongestionSybil
                # message takes, and it is structural, not a shortfall — the
                # attack is many phantom identities each sending ~1 message, so
                # a 15-message per-sender window can never fill. The engine
                # still must not CLAIM Sybil here: a short window looks
                # identical whatever the cause. It reports "malicious,
                # stage1_only, subtype not determined" and lets the analyser
                # resolve the family from the campaign ground truth
                # (class_taxonomy.STAGE1_ONLY_CLASSES).
                family=UNKNOWN_FAMILY, family_confidence=stage1_prob,
            )
            # Family fields are emitted on THIS line too (H.42). They were
            # missing, so every Stage-1-only verdict was invisible to the H.38
            # family regex and the analyser could not tell "no family logged"
            # from "family not applicable".
            logger.info(
                f"[IDS] sender={sender} malicious (stage1_prob={stage1_prob:.4f}) but "
                f"window only {len(window)}/{self.window_size} — subtype unknown "
                f"stage=stage1_only family={UNKNOWN_FAMILY!r} "
                f"family_conf={stage1_prob:.4f}"
            )
            return result

        class_name, class_confidence, family, family_confidence =             self._run_stage2(sender, window)
        class_idx = CLASS_NAME_TO_IDX[class_name] if class_name in CLASS_NAME_TO_IDX else UNKNOWN_CLASS_IDX

        result = InferenceResult(
            is_attack_class=True, is_confident=True,
            class_idx=class_idx, class_name=class_name,
            confidence=class_confidence, stage="stage1_stage2",
            family=family, family_confidence=family_confidence,
        )
        logger.info(
            f"[IDS] sender={sender} class={class_name!r} "
            f"stage1_prob={stage1_prob:.4f} stage2_conf={class_confidence:.4f} "
            f"family={family!r} family_conf={family_confidence:.4f}"
        )
        return result

    def _numeric_block(self, sender: str, window) -> np.ndarray:
        """P1a — `_stage2_numeric_block(window)` memoised for this sender's
        current window version. Returns the SAME array object to both callers,
        which is safe because neither mutates it: `_run_stage2` only wraps it in
        a torch tensor, and `get_window_array` concatenates it into a new
        array."""
        memo = getattr(self, "_numeric_memo", None)
        if memo is None:
            memo = self._numeric_memo = {}
        ver = getattr(self, "_window_version", {}).get(sender)
        hit = memo.get(sender)
        if hit is not None and hit[0] == ver:
            return hit[1]
        block = _stage2_numeric_block(window)
        memo[sender] = (ver, block)
        return block

    def _run_stage2(self, sender: str, window: deque) -> tuple[str, float, str, float]:
        import torch

        # H.62: Stage 2 is the suspected dominant cost on the receive path — a
        # PyTorch convolution stack that runs ONLY when Stage 1 flags a message,
        # which is exactly what rises with attacker penetration. Timed here
        # rather than in vehicle.py so the measurement covers the forward pass
        # itself and not the surrounding cascade.
        _rxp = getattr(self, "_rx_profile", None)
        _t0 = _perf() if _rxp is not None else 0.0

        numeric = self._numeric_block(sender, window)
        categorical = _stage2_categorical_block(window).astype(np.int64)

        x_numeric = torch.from_numpy(numeric[np.newaxis, :, :]).to(_device)       # (1, W, N_num)
        x_categorical = torch.from_numpy(categorical[np.newaxis, :, :]).to(_device)  # (1, W, N_cat)

        # H.56 defect 2 — the Stage 2 TCN instance is SHARED with the FL client,
        # which trains it in a ThreadPoolExecutor thread (vehicle.py's
        # _fl_client_loop). Without this lock a forward pass could read weights
        # midway through an optimizer.step(), and could run while the module is
        # in train() mode with dropout live. Held only for the forward pass —
        # training happens on a detached copy, so this never blocks for long.
        with stage2_lock():
            # Belt and braces: assert eval mode at the point of use rather than
            # trusting that nothing left it in train(). Dropout is p=0.25 in
            # three places, so a stray train() silently randomises verdicts.
            if _stage2_model.training:
                logger.error(
                    "[IDS] Stage 2 model was in TRAIN mode at inference — "
                    "forcing eval(). Dropout would have randomised this verdict."
                )
                _stage2_model.eval()
            with torch.no_grad():
                logits = _stage2_model(x_numeric, x_categorical)
                probs = torch.softmax(logits, dim=1)[0].cpu().numpy()

        if _rxp is not None:
            _rxp.observe("stage2", _perf() - _t0)

        idx = int(np.argmax(probs))
        confidence = float(probs[idx])
        class_name = STAGE2_CLASS_NAMES[idx]

        # ── Family confidence (H.38) ─────────────────────────────────────────
        # The SUM of the softmax over every class in the winner's family, not
        # the winner's own probability. That is the model's actual belief in
        # the family, and it is what makes the pair informative: a message can
        # be 41% 'constantSpeedOffset' and 94% 'SpeedFalsification' at once.
        #
        # Always >= `confidence` (the winner is a member of its own family), so
        # a test can assert the ordering.
        family = family_of(class_name)
        if family == UNKNOWN_FAMILY:
            family_confidence = confidence
        else:
            family_confidence = float(sum(
                p for k, p in enumerate(probs)
                if ATTACK_FAMILY.get(STAGE2_CLASS_NAMES[k]) == family))

        if class_name == SYBIL_CLASS_NAME:
            # Structurally unreachable — trafficCongestionSybil is excluded
            # from STAGE2_CLASS_NAMES (never in the TCN's output space) —
            # kept as a defensive assertion, not a real code path.
            raise AssertionError(f"{SYBIL_CLASS_NAME} must never be a Stage 2 output class")

        return class_name, confidence, family, family_confidence
