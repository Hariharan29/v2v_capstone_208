"""
client.py — Real Flower FL Client (PyTorch / Stage 2 TCN)
=========================================================
BUILD_PLAN.md Part D / Decision D1 item 1 (Phase 11): ported from
TensorFlow/Keras to PyTorch. Only STAGE 2 (the TCN attack-subtype
classifier) is federated — Stage 1 (LightGBM) is centrally trained and
frozen, because a gradient-boosted tree ensemble has no weight vector for
Krum to compute distances over or for FedProx's ||w - w_global||^2 to be
defined on. Nothing in this file may write to a Stage 1 artifact.

INTERFACE CONTRACT (unchanged shapes — callers and Flower see the same API):
  IDSFlowerClient(model, data_provider, vehicle_id)
    .get_parameters(config)  → List[np.ndarray]
    .set_parameters(params)  → None
    .fit(parameters, config) → (weights, num_samples, metrics)
    .evaluate(parameters, config) → (loss, num_samples, metrics)
  start_fl_client(server_address, flower_client) → None

Parameter exchange — the two subtleties that make this correct:

1. **Fixed, explicitly-captured key order.** `state_dict()` iteration order
   is stable for a given construction, but relying on it implicitly across
   independently-constructed clients is a silent-corruption risk: Krum would
   be computing distances between weight vectors whose elements mean
   different things. The key order is captured ONCE at construction
   (`self._param_keys`) and every serialize/deserialize uses that list.

2. **weight_norm's state_dict entries.** `common/model_tcn.py` wraps its
   convolutions in `nn.utils.parametrizations.weight_norm`, so the
   state_dict contains `...parametrizations.weight.original0` /
   `original1` rather than a plain `...weight`. These round-trip through
   numpy fine (they are ordinary tensors), but they are NOT in
   `model.parameters()` under the same names — which is exactly why the
   proximal term below iterates a different set than the exchange does.
   tests/test_phase11_fl_pytorch.py asserts this round-trips losslessly.

FedProx proximal term (MEMBER A'S BOUNDARY):
  The proximal_mu value is sent by the server in config["proximal_mu"].
  The loss modification is: loss += (mu/2) * Σ ||p - p_global||^2
  applied HERE, over `model.parameters()` (TRAINABLE tensors only) — while
  parameter EXCHANGE covers the full `state_dict` (which also includes
  non-trainable buffers). Mixing those two sets up is a classic silent
  FedProx bug; the shapes are asserted at runtime rather than assumed.
  The server does NOT apply any proximal correction — see fedprox.py.

FL-channel encryption (BUILD_PLAN.md Phase 8b Decision 3) is unchanged and
framework-agnostic: it operates on List[np.ndarray] via
common/fl_crypto.py's wrap_for_wire/unwrap_from_wire, so the TF→PyTorch port
does not touch it.

Owner: Member B
"""

from __future__ import annotations
import copy
import logging
import os
import sys
import threading
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
import flwr as fl
from flwr.common import NDArrays, Scalar

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/common")
from common.fl_crypto import wrap_for_wire, unwrap_from_wire

logger = logging.getLogger(__name__)


# H.56 defect 2 — the lock guarding the SHARED Stage 2 TCN.
#
# Resolved lazily and tolerantly: this module is imported by tests and by the
# attacker's poisoning client, neither of which loads the IDS. When
# ids_inference is present its module-level lock is THE lock, so the FL thread
# and the inference path serialise against the same object; otherwise we fall
# back to a private one, which is correct because there is then no shared model
# to contend over.
_FALLBACK_LOCK = threading.RLock()


def _stage2_lock():
    try:
        try:
            import ids_inference                      # flat in the image
        except ImportError:
            from vehicle import ids_inference         # repo layout
        return ids_inference.stage2_lock()
    except Exception:                                  # noqa: BLE001
        return _FALLBACK_LOCK


# ─────────────────────────────────────────────────────────────────────────────
# IDSFlowerClient — Real Flower numpy client wrapping the Stage 2 TCN
# ─────────────────────────────────────────────────────────────────────────────
class IDSFlowerClient(fl.client.NumPyClient):
    """
    Flower federated learning client wrapping the V2V IDS Stage 2 TCN.

    Implements FedProx proximal regularisation client-side:
        loss = cross_entropy(logits, y) + (mu/2) * Σ ||p - p_global||^2

    The proximal term keeps local weights close to the last received global
    weights, preventing excessive drift on non-IID vehicle data.

    BUILD_PLAN.md Phase 7: the client connection is PERSISTENT (one
    IDSFlowerClient instance lives for the vehicle's whole runtime, across
    every FL session the indefinitely-running server issues), so
    fit()/evaluate() call `data_provider()` fresh on every invocation to
    always train on whatever is CURRENTLY in the replay buffer.

    Parameters
    ----------
    model         : common.model_tcn.TCNClassifier — the SAME instance the
                    local IDS cascade uses for inference (see
                    ids_inference.get_stage2_model()), so an FL round
                    improves the model the vehicle is actually defending
                    itself with, not a detached copy.
    data_provider : Callable[[], Tuple[X_train, y_train, X_val, y_val]]
                    — called fresh at the start of every fit()/evaluate();
                    any of the four may be None if the buffer holds too few
                    windows yet.
    vehicle_id    : int  — numeric vehicle ID (for logging)
    """

    def __init__(
        self,
        model,
        data_provider,
        vehicle_id: int = 0,
    ):
        self.model = model
        self._data_provider = data_provider
        self.vehicle_id = vehicle_id

        self._device = next(model.parameters()).device if model is not None else torch.device("cpu")

        # Subtlety (1): capture the key order ONCE, here.
        self._param_keys: List[str] = list(model.state_dict().keys()) if model is not None else []

        # Global weights for the proximal term — set in set_parameters() at the
        # start of each fit() call. Keyed by the same fixed order.
        self._global_state: Optional[OrderedDict] = None

        logger.info(
            f"[Client:{vehicle_id}] IDSFlowerClient ready (PyTorch Stage 2 TCN, "
            f"device={self._device}, {len(self._param_keys)} state_dict entries, "
            f"data pulled fresh from the replay buffer each round)"
        )

    # ── Parameter (de)serialization ───────────────────────────────────────────
    def _state_dict_to_ndarrays(self) -> NDArrays:
        sd = self.model.state_dict()
        return [sd[k].detach().cpu().numpy() for k in self._param_keys]

    def _ndarrays_to_state_dict(self, arrays: NDArrays) -> OrderedDict:
        if len(arrays) != len(self._param_keys):
            raise ValueError(
                f"[Client:{self.vehicle_id}] Parameter count mismatch: received "
                f"{len(arrays)} arrays but this model's state_dict has "
                f"{len(self._param_keys)} entries. Refusing to load — a partial "
                f"or reordered load would silently corrupt the model."
            )
        return OrderedDict(
            (k, torch.tensor(a, dtype=torch.float32)) for k, a in zip(self._param_keys, arrays)
        )

    # ── Flower NumPyClient API ────────────────────────────────────────────────

    def get_parameters(self, config: Dict) -> NDArrays:
        """
        Return current Stage 2 weights, encrypted for the wire (BUILD_PLAN.md
        Phase 8b Decision 3) — see common/fl_crypto.py.
        """
        return wrap_for_wire(self._state_dict_to_ndarrays())

    def set_parameters(self, parameters: NDArrays) -> None:
        """
        Load received global weights into the local Stage 2 model, and keep a
        copy as the FedProx reference.

        `parameters` arrives FL-channel-encrypted (Phase 8b) — verify+decrypt
        before use. On failure (tampered/forged update, or a malformed wire
        payload), keep the current weights rather than crash the round.
        """
        real = unwrap_from_wire(parameters)
        if real is None:
            logger.error(
                f"[Client:{self.vehicle_id}] FL-channel decryption/verification failed "
                f"for incoming global parameters — keeping current weights"
            )
            return

        try:
            state = self._ndarrays_to_state_dict(real)
        except ValueError as e:
            logger.error(str(e))
            return

        # H.56 defect 2: the model is SHARED with the IDS inference path, which
        # runs on the asyncio event loop while this runs in a worker thread.
        # load_state_dict() rewrites every tensor, so an unguarded call lets a
        # concurrent forward pass read a half-updated model.
        with _stage2_lock():
            self.model.load_state_dict(state)
            self.model.eval()          # the shared instance is ALWAYS eval
        self._global_state = OrderedDict(
            (k, v.detach().clone().to(self._device)) for k, v in state.items()
        )

    def fit(
        self,
        parameters: NDArrays,
        config: Dict[str, Scalar],
    ) -> Tuple[NDArrays, int, Dict[str, Scalar]]:
        """
        Receive global weights, run local Stage 2 training with FedProx,
        return updated weights.

        Config keys received from server (see fedprox.make_fit_config()):
            local_epochs, batch_size, proximal_mu, server_round
        """
        self.set_parameters(parameters)

        local_epochs = int(config.get("local_epochs", 3))
        batch_size = int(config.get("batch_size", 256))
        proximal_mu = float(config.get("proximal_mu", 0.01))
        # H.57 (F1): server-supplied. The 1e-3 fallback is the value this was
        # hardcoded to, so a client talking to an older server is unchanged.
        learning_rate = float(config.get("learning_rate", 1e-3))
        server_round = int(config.get("server_round", -1))

        X_train, y_train, _X_val, _y_val = self._data_provider()

        logger.info(
            f"[Client:{self.vehicle_id}] fit() round={server_round} "
            f"epochs={local_epochs} batch={batch_size} mu={proximal_mu:.4f} "
            f"lr={learning_rate:g} "
            f"windows={0 if X_train is None else len(X_train)}"
        )

        if X_train is None or len(X_train) == 0:
            logger.info(
                f"[Client:{self.vehicle_id}] No training windows available this round "
                f"— returning unchanged weights"
            )
            return wrap_for_wire(self._state_dict_to_ndarrays()), 0, {
                "train_loss": 0.0, "train_accuracy": 0.0,
            }

        # The TCN takes (numeric, categorical) separately. The replay buffer
        # stores whole feature windows in NUMERIC_FEATURE_COLS +
        # CATEGORICAL_FEATURE_COLS order (see vehicle.py), so split them back
        # out on the same boundary the model was trained with.
        from common.constants import NUMERIC_FEATURE_COLS
        n_num = len(NUMERIC_FEATURE_COLS)
        Xn = torch.from_numpy(X_train[:, :, :n_num].astype(np.float32))
        Xc = torch.from_numpy(X_train[:, :, n_num:].astype(np.int64))
        yt = torch.from_numpy(y_train.astype(np.int64))

        loader = DataLoader(TensorDataset(Xn, Xc, yt), batch_size=batch_size, shuffle=True)

        # H.56 defect 2 — TRAIN ON A DETACHED COPY, NOT THE SHARED INSTANCE.
        #
        # `self.model` is the very object vehicle/ids_inference.py runs
        # inference with, and this method executes in a ThreadPoolExecutor
        # thread while the asyncio loop keeps classifying messages. Training in
        # place had two consequences:
        #   1. `.train()` enabled dropout (p=0.25 in three places) on the LIVE
        #      detector, and nothing restored eval() — `fit()` never did, and
        #      `evaluate()` returns early when it has no validation windows,
        #      before reaching its own eval() call. Verdicts were then randomly
        #      corrupted for the rest of the run.
        #   2. inference could read weights midway through an optimizer.step().
        #
        # Training a copy fixes both without holding a lock across a multi-epoch
        # round (which would stall detection instead). The trained weights are
        # copied back under the lock at the end, so the vehicle still defends
        # itself with the federated model — that property is why the instance is
        # shared in the first place.
        train_model = copy.deepcopy(self.model).to(self._device)
        optimizer = torch.optim.Adam(train_model.parameters(), lr=learning_rate)
        loss_fn = nn.CrossEntropyLoss()

        # Subtlety (2): the proximal term iterates TRAINABLE parameters, which
        # is a different (smaller) set than the exchanged state_dict. Build the
        # reference list by the same named_parameters() order the loop uses,
        # and assert the shapes line up rather than trusting they do.
        global_params: Optional[List[torch.Tensor]] = None
        if self._global_state is not None and proximal_mu > 0.0:
            global_params = []
            for name, p in train_model.named_parameters():
                ref = self._global_state.get(name)
                if ref is None or ref.shape != p.shape:
                    logger.warning(
                        f"[Client:{self.vehicle_id}] FedProx reference missing/mismatched "
                        f"for {name!r} — disabling the proximal term this round rather "
                        f"than computing it against the wrong tensor."
                    )
                    global_params = None
                    break
                global_params.append(ref)

        train_model.train()
        train_losses, train_accs = [], []
        for epoch in range(local_epochs):
            epoch_losses, epoch_accs = [], []
            for xb_n, xb_c, yb in loader:
                xb_n, xb_c, yb = xb_n.to(self._device), xb_c.to(self._device), yb.to(self._device)
                optimizer.zero_grad()
                logits = train_model(xb_n, xb_c)
                ce_loss = loss_fn(logits, yb)

                prox_term = torch.zeros((), device=self._device)
                if global_params is not None:
                    for p, ref in zip(train_model.parameters(), global_params):
                        prox_term = prox_term + torch.sum((p - ref) ** 2)
                    prox_term = (proximal_mu / 2.0) * prox_term

                total_loss = ce_loss + prox_term
                total_loss.backward()
                nn.utils.clip_grad_norm_(train_model.parameters(), 5.0)
                optimizer.step()

                preds = logits.argmax(dim=1)
                epoch_losses.append(float(total_loss.item()))
                epoch_accs.append(float((preds == yb).float().mean().item()))

            train_losses.append(float(np.mean(epoch_losses)))
            train_accs.append(float(np.mean(epoch_accs)))
            logger.info(
                f"[Client:{self.vehicle_id}] Round {server_round} epoch "
                f"{epoch+1}/{local_epochs}: loss={train_losses[-1]:.4f} acc={train_accs[-1]:.4f}"
            )

        final_loss = float(np.mean(train_losses))
        final_acc = float(np.mean(train_accs))
        metrics: Dict[str, Scalar] = {"train_loss": final_loss, "train_accuracy": final_acc}

        # Publish the round's result onto the SHARED instance under the lock, so
        # the vehicle defends itself with the model it just trained — but never
        # observes it mid-write, and never in train() mode.
        with _stage2_lock():
            self.model.load_state_dict(train_model.state_dict())
            self.model.eval()

        logger.info(
            f"[Client:{self.vehicle_id}] fit() done: loss={final_loss:.4f} "
            f"acc={final_acc:.4f} vehicle_id={self.vehicle_id}"
        )
        return wrap_for_wire(self._state_dict_to_ndarrays()), len(X_train), metrics

    def evaluate(
        self,
        parameters: NDArrays,
        config: Dict[str, Scalar],
    ) -> Tuple[float, int, Dict[str, Scalar]]:
        """
        Evaluate the global Stage 2 model on a freshly-pulled local validation
        set of held-out malicious windows.
        """
        self.set_parameters(parameters)
        server_round = int(config.get("server_round", -1))

        _X_train, _y_train, X_val, y_val = self._data_provider()
        if X_val is None or len(X_val) == 0:
            logger.info(f"[Client:{self.vehicle_id}] evaluate() — no val windows this round")
            return 0.0, 0, {"accuracy": 0.0}

        from common.constants import NUMERIC_FEATURE_COLS
        n_num = len(NUMERIC_FEATURE_COLS)
        Xn = torch.from_numpy(X_val[:, :, :n_num].astype(np.float32)).to(self._device)
        Xc = torch.from_numpy(X_val[:, :, n_num:].astype(np.int64)).to(self._device)
        yv = torch.from_numpy(y_val.astype(np.int64)).to(self._device)

        # H.56 defect 2: guarded like every other touch of the shared instance.
        # The eval() here used to be the ONLY thing that restored the model
        # after fit() enabled dropout on it — and it sits after an early return
        # (no validation windows), so it often never ran. The shared model is
        # now kept in eval() at all times by set_parameters()/fit(); this call
        # is retained as a cheap assertion of that invariant.
        with _stage2_lock():
            self.model.eval()
            with torch.no_grad():
                logits = self.model(Xn, Xc)
                loss = float(nn.CrossEntropyLoss()(logits, yv).item())
                acc = float((logits.argmax(dim=1) == yv).float().mean().item())

        logger.info(
            f"[Client:{self.vehicle_id}] evaluate() round={server_round}: "
            f"loss={loss:.4f} acc={acc:.4f} (val_windows={len(X_val)})"
        )
        return loss, len(X_val), {"accuracy": acc}


# ─────────────────────────────────────────────────────────────────────────────
# start_fl_client — called from vehicle.py's _fl_client_loop
# ─────────────────────────────────────────────────────────────────────────────
def start_fl_client(
    server_address: str,
    flower_client: IDSFlowerClient,
) -> None:
    """
    Connect to the Flower FL server and participate in one FL SESSION (a
    batch of rounds — the server runs indefinitely across chained
    checkpointed sessions, see fl_server/server.py). Returns when that
    session ends so vehicle.py's _fl_client_loop can reconnect for the next
    one — expected, ongoing behaviour, not a shutdown.

    Notes
    -----
    - Uses insecure gRPC for the simulation environment. The FL PAYLOAD is
      nonetheless encrypted at the application layer (Phase 8b Decision 3),
      which is deliberately independent of the transport — see
      common/fl_crypto.py.
    - For production, add TLS certificates on top of that.
    """
    logger.info(
        f"[Client:{flower_client.vehicle_id}] Connecting to FL server at {server_address}"
    )
    try:
        fl.client.start_numpy_client(
            server_address=server_address,
            client=flower_client,
        )
        logger.info(f"[Client:{flower_client.vehicle_id}] FL session completed successfully")
    except Exception as e:
        logger.error(f"[Client:{flower_client.vehicle_id}] FL session failed: {e}")
        raise
