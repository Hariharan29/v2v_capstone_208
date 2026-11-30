"""
fl_poisoning.py — Federated Learning Poisoning Attack (PyTorch / Stage 2 TCN)
=============================================================================
BUILD_PLAN.md Part D / Decision D1 (Phase 11): ported TensorFlow → PyTorch
alongside vehicle/client.py. The poisoning STRATEGY is unchanged — only the
model plumbing (state_dict exchange instead of get_weights/set_weights, a
PyTorch training loop instead of a Keras one, and the TCN's split
numeric/categorical inputs).

Implements two poisoning techniques the attacker container uses in FL rounds:

  1. Label Flipping  (when poisoning THIS round)
     Generates synthetic windows and assigns them all one WRONG label, then
     trains the local Stage 2 model on that mislabelled dataset.

  2. Weight Noise Injection  (when poisoning THIS round)
     After label-flip training, Gaussian noise is added to every tensor.
     Moderate scale — large enough to be a measurable outlier Krum detects
     and rejects, not so extreme it is trivially filtered by any sanity check.

  3. Attack MAGNITUDE  (poison_strength — H.75.4, replaces poison_probability
     as the stealth axis)

         w_out = w_global + strength * (w_poisoned - w_global)

     strength 1.0 reproduces the un-scaled poisoned update EXACTLY, so every
     result recorded at the old default remains valid and comparable.

     WHY THIS REPLACED THE BERNOULLI SKIP. The old "skip" branch returned the
     received global weights UNCHANGED. Every attacker that skipped in a round
     was therefore BYTE-IDENTICAL to every other attacker that skipped, at
     pairwise distance exactly 0, so their Krum scores tied and the round was
     correctly refused. It escaped the vacuous gate because it reported
     num_examples=50 rather than 0. A binomial model on attacker count alone
     predicted every sweep cell's tie rate within 2 pp (H.71.3), and run D
     confirmed it: at poison_probability=1.0 validity went 62.7% -> 95.9%
     (H.73.1). **Every Krum figure recorded before run D measured that
     artefact, not Byzantine robustness.**

     The skip branch was also not a model of stealth. A stealthy attacker
     submits a PLAUSIBLE update; that one submitted NOTHING, which is a
     different behaviour that merely happened to be invisible to the gates.
     Imitating an honest client properly is not cheap either — an honest
     client trains on windows Stage 1 flagged and Stage 2 named, labelled by
     Stage 2's own prediction (vehicle/vehicle.py:553-565), so a faithful
     abstention needs the attacker to run the whole receive path. That option
     is costed and HELD, not taken (FIX_PACKAGE_H75.md 14.3).

     Magnitude is the better axis regardless. "Does Krum catch an attacker
     that poisons 40% of the time?" is a question about a coin flip. "At what
     attack magnitude does Krum stop separating the poisoner?" is a question
     about the DEFENCE, it is how Byzantine robustness is measured in the
     literature, and the 26.9x separation already recorded is the first point
     on that curve.

     Any strength > 0 gives a per-attacker DISTINCT update, because the RNG is
     seeded per vehicle (`vehicle_id + 42`), so the tie is removed by
     construction rather than by luck. strength == 0 reproduces the old
     degenerate no-op exactly and is REFUSED at construction.

     PREDICTION, so a sweep can be targeted. krum.py uses UNSQUARED L2
     (np.linalg.norm) summed over the k nearest neighbours, so a poisoner's
     score scales approximately LINEARLY in strength. Measured at strength
     1.0: poisoner 161.6-162.9 against benign max 6.011. Parity is therefore
     predicted near strength = 6.011 / 162 ~= 0.037, so the interesting range
     is 0.01-0.10.

     `poison_probability` is RETIRED, not silently ignored. Every round now
     poisons, at `poison_strength`. `attacker.py` REFUSES TO START if
     FL_POISON_ROUND_PROBABILITY is set to anything other than 1.0, and names
     FL_POISON_STRENGTH in the error. A setting that quietly stops doing what
     its name says is the failure this project has recorded twelve times; an
     old command line must fail loudly, not drift.

  4. COORDINATION  (coordination_seed — H.78, the case Krum actually loses)

     H.77 ran 9 attackers against 1 benign client and Krum selected the honest
     client in 186 of 186 rounds. That is NOT evidence that Krum tolerates 90%
     Byzantine — its guarantee needs f < (n-2)/2 = 4. It works for a geometric
     reason: nine INDEPENDENT poisoners form a shell of radius d around the
     honest update, mutually sqrt(2)*d apart, so with k = n-f-2 = 7 the honest
     score is 7d against a poisoner's d + 6*sqrt(2)*d = 9.4853d. Predicted
     ratio 1.3550, measured 1.3517. The honest client is the CENTRE of the
     attack cloud and wins the argmin by construction.

     Invert that and the attacker wins by the same construction. m clients
     submitting ONE identical vector are at pairwise distance 0 — the tightest
     cluster obtainable — so Krum selects one of them (H.75.5). Independence
     was doing all the work in H.77, and coordination removes it.

     `coordination_seed` makes that attack runnable. Every attacker sharing the
     seed derives identical synthetic data, identical shuffling and identical
     noise, so it submits an identical update. The defence is already shipped
     and on by default — the server groups submissions by exact bytes and lets
     each distinct vector vote once (KRUM_COLLAPSE_DUPLICATES). Until H.78 that
     defence had never fired outside the test suite.

     THE EXPERIMENT NEEDS BOTH CELLS. With the collapse ON, the honest client
     is expected to survive. With it OFF, a poisoner is expected to be selected
     in most rounds — and that control is what makes the first cell mean
     anything, because a passing result on its own is indistinguishable from an
     attack that never landed. `n_distinct_vectors` on the server reports which
     of the two happened.

     None (the default) reproduces every H.75/H.77 result exactly: the RNG stays
     seeded per vehicle and no two attackers coincide.

**The attacker encrypts its updates exactly like an honest client** —
common/fl_crypto.py's wrap_for_wire/unwrap_from_wire (BUILD_PLAN.md Phase 8b
Decision 3). This is deliberate and load-bearing for the experiment: since
Phase 8b, fl_server/server.py DROPS any client whose update fails
FL-channel verification, before Krum runs. An attacker that skipped the
encryption would therefore be filtered out by the crypto layer and never
reach the Krum pool at all — which would silently turn the headline
"Krum rejects the poisoned update" result into "the crypto layer rejected a
malformed update", a much weaker and different claim. The threat model is a
LEGITIMATELY PROVISIONED but malicious fleet member (it holds the same
network keypair every vehicle does — see generate_network_keys.py's
documented limitation), so it can and does produce valid ciphertext. Krum
must beat it on the weight values, not on the envelope.

Why poisoned rounds are still defeated by Krum
-----------------------------------------------
Krum scores each client update by summing pairwise L2 distances to its
n-f-2 nearest neighbours. A label-flipped + noisy update is directionally
different from the benign updates, so its score is systematically higher and
Single-Krum selects a benign client's update instead.

Owner: Attacker module
"""

from __future__ import annotations
import logging
import sys
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
import flwr as fl
from flwr.common import NDArrays, Scalar

sys.path.insert(0, "/app")
from common.constants import (
    NUMERIC_FEATURE_COLS,
    CATEGORICAL_FEATURE_COLS,
    N_FEATURES,
    WINDOW_SIZE,
    DRIVERS_PROFILE_TO_CODE,
    FL_POISON_NOISE_SCALE,
    FL_POISON_LOCAL_EPOCHS,
)
from common.class_taxonomy import STAGE2_CLASS_NAMES
from common.fl_crypto import wrap_for_wire, unwrap_from_wire

logger = logging.getLogger(__name__)

# Which subtype every synthetic window gets mislabelled as. Must be a valid
# index into STAGE2_CLASS_NAMES (the 14-way space the TCN outputs) — the old
# hardcoded `5 # DoS class index` referred to the retired 20-class taxonomy
# and would now silently point at a different class.
FLIP_TARGET_CLASS_NAME = "dosAttack"


# ─────────────────────────────────────────────────────────────────────────────
# FLPoisoningClient — Flower NumPyClient that sends intermittently poisoned updates
# ─────────────────────────────────────────────────────────────────────────────
class FLPoisoningClient(fl.client.NumPyClient):
    """
    Participates in Flower FL rounds as an intermittent poisoning attacker.

    Parameters
    ----------
    model               : common.model_tcn.TCNClassifier — the Stage 2 model
    vehicle_id          : int   — numeric vehicle ID (for logging)
    n_fake              : int   — synthetic windows per poisoned round
    poison_strength     : float — attack magnitude in (0, 1]. 1.0 is the
                                   un-scaled poisoned update. See the module
                                   docstring section 3 for why this replaced
                                   poison_probability.
    coordination_seed   : int | None — H.78. None (the default) is the
                                   INDEPENDENT attacker of H.75/H.77: the RNG is
                                   seeded per vehicle and no two attackers ever
                                   produce the same vector. An int makes every
                                   attacker sharing it derive an IDENTICAL
                                   update, which is the colluding-Sybil case
                                   Krum genuinely loses. See section 4.
    """

    def __init__(
        self,
        model,
        vehicle_id: int = 0,
        n_fake: int = 300,
        poison_strength: float = 1.0,
        coordination_seed: Optional[int] = None,
    ):
        self.model = model
        self.vehicle_id = vehicle_id
        self.n_fake = n_fake
        self.poison_strength = float(poison_strength)
        self.coordination_seed = (
            None if coordination_seed is None else int(coordination_seed)
        )
        # Refused, not clamped. strength 0 returns the global model unchanged,
        # which is exactly the byte-identical no-op that made every pre-run-D
        # Krum figure a measurement of the harness (H.71.3). Silently clamping
        # to a floor would hide an operator's intent; raising states it.
        if not 0.0 < self.poison_strength <= 1.0:
            raise ValueError(
                f"poison_strength={self.poison_strength} is outside (0, 1]. "
                f"0 reproduces the degenerate identical-update no-op that H.71.3 "
                f"identified as a harness artefact; >1 is an amplified attack that "
                f"nothing in the analysis pipeline expects. Use 1.0 for the "
                f"un-scaled attack."
            )
        # INDEPENDENT mode: per-vehicle seed, so two attackers never coincide.
        # COORDINATED mode: this instance is re-seeded per round inside fit()
        # from (coordination_seed, server_round) — see _seed_for_round() for why
        # a constructor-time seed is not sufficient.
        self._rng = np.random.default_rng(seed=vehicle_id + 42)

        self._device = next(model.parameters()).device
        # Same fixed-key-order contract as vehicle/client.py — a differently
        # ordered update would be scored by Krum as an outlier for the wrong
        # reason (misaligned tensors), confounding the experiment.
        self._param_keys: List[str] = list(model.state_dict().keys())

        if FLIP_TARGET_CLASS_NAME not in STAGE2_CLASS_NAMES:
            raise ValueError(
                f"FLIP_TARGET_CLASS_NAME {FLIP_TARGET_CLASS_NAME!r} is not in "
                f"STAGE2_CLASS_NAMES — the label-flip target must be a class the "
                f"model can actually output."
            )
        self._flip_target_idx = STAGE2_CLASS_NAMES.index(FLIP_TARGET_CLASS_NAME)

        logger.info(
            f"[FLPoison:{vehicle_id}] FLPoisoningClient ready (PyTorch Stage 2 TCN, "
            f"n_fake={n_fake}, noise_scale={FL_POISON_NOISE_SCALE}, "
            f"poison_strength={self.poison_strength:.4f}, "
            f"flip_target={FLIP_TARGET_CLASS_NAME!r}=idx{self._flip_target_idx}, "
            f"mode={'COORDINATED seed=%d' % self.coordination_seed if self.coordination_seed is not None else 'INDEPENDENT'})"
        )
        if self.coordination_seed is not None:
            logger.warning(
                f"[FLPoison:{vehicle_id}] COORDINATED poisoning is ON "
                f"(seed={self.coordination_seed}). Every attacker sharing this "
                f"seed submits the SAME update, which is the colluding case Krum "
                f"loses by construction (H.75.5). Verify from the SERVER log's "
                f"n_distinct_vectors — a coordination attempt that fails to "
                f"produce byte-identical vectors measures nothing."
            )

    # ── H.78: per-round seed derivation ───────────────────────────────────────
    def _seed_for_round(self, server_round: int) -> int:
        """
        Coordinated attackers must agree on the RNG stream WITHOUT talking to
        each other. `server_round` is the only value every client provably
        shares, so the seed is derived from it.

        A CONSTRUCTOR-TIME seed is not enough, and this is the subtle part.
        Attackers connect at different instants, so one may fit round 4 as its
        first round while another is on its third. Their RNG states would then
        differ despite the identical seed, the synthetic windows would differ,
        and the updates would not be identical — the coordination would fail
        silently and the experiment would measure the independent case while
        appearing to measure the coordinated one. Re-seeding per round makes the
        stream a pure function of (seed, round) and removes join-order entirely.
        """
        return (int(self.coordination_seed) * 1_000_003 + int(server_round)) % (2**31 - 1)

    # ── Parameter (de)serialization — mirrors vehicle/client.py exactly ───────
    def _state_dict_to_ndarrays(self) -> NDArrays:
        sd = self.model.state_dict()
        return [sd[k].detach().cpu().numpy() for k in self._param_keys]

    def get_parameters(self, config: Dict) -> NDArrays:
        return wrap_for_wire(self._state_dict_to_ndarrays())

    def set_parameters(self, parameters: NDArrays) -> None:
        real = unwrap_from_wire(parameters)
        if real is None:
            logger.error(
                f"[FLPoison:{self.vehicle_id}] FL-channel decryption failed for incoming "
                f"global parameters — keeping current weights"
            )
            return
        if len(real) != len(self._param_keys):
            logger.error(
                f"[FLPoison:{self.vehicle_id}] Parameter count mismatch "
                f"({len(real)} vs {len(self._param_keys)}) — refusing to load"
            )
            return
        self.model.load_state_dict(
            OrderedDict(
                (k, torch.tensor(a, dtype=torch.float32)) for k, a in zip(self._param_keys, real)
            )
        )

    def fit(
        self,
        parameters: NDArrays,
        config: Dict[str, Scalar],
    ) -> Tuple[NDArrays, int, Dict[str, Scalar]]:
        """
        Receive global weights, poison them, and return the result scaled by
        `poison_strength`.

        EVERY round poisons (H.75.4). There is no skip branch: the one that
        existed returned the received parameters unchanged, which made all
        abstaining attackers byte-identical and tied the round. See the module
        docstring section 3.

        'poisoned_this_round' stays in metrics — always 1.0 now — because the
        results pipeline reads it and a key that vanishes is worse than a key
        that is constant. 'poison_strength' is added beside it so the magnitude
        is recoverable from the metrics alone.
        """
        self.set_parameters(parameters)
        server_round = int(config.get("server_round", -1))
        batch_size = int(config.get("batch_size", 64))

        # ── H.78: coordinated mode — make this round a pure function of the
        # shared seed and the round number ────────────────────────────────────
        # Everything downstream that consumes randomness is re-seeded here:
        # `self._rng` (synthetic windows, labels, gaussian noise) and torch's
        # global generator (DataLoader shuffling). Miss either and the updates
        # diverge.
        #
        # Byte-identity across containers additionally requires the FLOATING
        # POINT to be reproducible. It is, for a specific and checkable reason:
        # cpu_budget.sh pins the thread pools to 1 (H.69), and single-threaded
        # CPU kernels have a fixed reduction order. Under multiple threads the
        # accumulation order varies and the last bits can differ — which the
        # exact-bytes grouping would treat as distinct clients, correctly.
        # THIS IS NOT ASSUMED: the server reports n_distinct_vectors every
        # round (H.78) and the experiment is only valid if it reads 1 for the
        # attacker group.
        # THREE generators feed this round, and missing any one of them makes
        # coordination fail silently:
        #   self._rng          — synthetic windows, labels, gaussian noise
        #   loader_generator   — DataLoader shuffling
        #   torch's GLOBAL RNG — DROPOUT masks, because the TCN is put in
        #                        train() mode below and nn.Dropout draws from
        #                        the global generator regardless of any
        #                        DataLoader generator.
        # The dropout case is the one that is easy to miss and impossible to
        # see in the output: it only diverges between attackers that have
        # fitted a DIFFERENT NUMBER of prior rounds, so it is invisible when
        # every client joins together and appears the moment one joins late —
        # which is the normal case in a real fleet. Caught by
        # tests/test_phase38 [3], not by review.
        loader_generator = None
        if self.coordination_seed is not None:
            round_seed = self._seed_for_round(server_round)
            self._rng = np.random.default_rng(seed=round_seed)
            loader_generator = torch.Generator().manual_seed(round_seed)
            torch.manual_seed(round_seed)

        # Keep the global weights to interpolate against. Taken BEFORE
        # training, from the model we have just loaded them into, so this is
        # the same tensor order as the poisoned side (self._param_keys) rather
        # than the wire order — mixing the two would scale the wrong tensors.
        #
        # `.copy()` IS LOAD-BEARING. `_state_dict_to_ndarrays` returns
        # `tensor.numpy()`, which is a VIEW that shares memory with the live
        # parameter. Without the copy this "snapshot" tracks the model through
        # training, so by Step 4 `global_weights` holds the POST-training
        # weights and `w_global + s*(w_poisoned - w_global)` scales only the
        # gaussian noise while leaving the trained delta at full magnitude —
        # i.e. the attack does not weaken with strength at all. Caught by
        # measurement, not review: the sent delta refused to scale linearly
        # (73.42 / 7.76 / 2.60 at s = 1.0 / 0.1 / 0.01, against an expected
        # 73.4 / 7.34 / 0.73) and `poison_perturbation` came out exactly equal
        # to the noise norm at every strength, which is the signature.
        global_weights = [a.copy() for a in self._state_dict_to_ndarrays()]

        logger.warning(
            f"[FLPoison:{self.vehicle_id}] Round {server_round} — POISONING: "
            f"generating {self.n_fake} label-flipped synthetic windows"
        )

        # ── Step 1: synthetic windows, split for the TCN's two inputs ─────────
        n_num = len(NUMERIC_FEATURE_COLS)
        Xn = self._rng.standard_normal((self.n_fake, WINDOW_SIZE, n_num)).astype(np.float32)
        # Categorical inputs index embedding tables — they MUST be valid codes,
        # not gaussian noise, or the forward pass raises an index error rather
        # than producing a poisoned update.
        Xc = self._rng.integers(
            low=0, high=len(DRIVERS_PROFILE_TO_CODE),
            size=(self.n_fake, WINDOW_SIZE, len(CATEGORICAL_FEATURE_COLS)),
        ).astype(np.int64)
        y_fake = np.full(self.n_fake, self._flip_target_idx, dtype=np.int64)

        loader = DataLoader(
            TensorDataset(torch.from_numpy(Xn), torch.from_numpy(Xc), torch.from_numpy(y_fake)),
            batch_size=batch_size, shuffle=True,
            # None in independent mode == today's behaviour exactly (torch's
            # global RNG). A generator only appears in coordinated mode.
            generator=loader_generator,
        )

        # ── Step 2: label-flip training ───────────────────────────────────────
        optimizer = torch.optim.Adam(self.model.parameters(), lr=1e-3)
        loss_fn = nn.CrossEntropyLoss()
        self.model.train()
        for epoch in range(FL_POISON_LOCAL_EPOCHS):
            epoch_losses = []
            for xb_n, xb_c, yb in loader:
                xb_n, xb_c, yb = xb_n.to(self._device), xb_c.to(self._device), yb.to(self._device)
                optimizer.zero_grad()
                loss = loss_fn(self.model(xb_n, xb_c), yb)
                loss.backward()
                optimizer.step()
                epoch_losses.append(float(loss.item()))
            logger.debug(
                f"[FLPoison:{self.vehicle_id}] Round {server_round} epoch "
                f"{epoch+1}/{FL_POISON_LOCAL_EPOCHS}: loss={float(np.mean(epoch_losses)):.4f}"
            )

        # ── Step 3: Gaussian noise on every tensor ────────────────────────────
        poisoned_weights = []
        total_perturbation = 0.0
        for w in self._state_dict_to_ndarrays():
            noise = self._rng.normal(0.0, FL_POISON_NOISE_SCALE, size=w.shape).astype(w.dtype)
            poisoned_weights.append(w + noise)
            total_perturbation += float(np.linalg.norm(noise))

        # ── Step 4: scale toward the global model (H.75.4) ────────────────────
        #     w_out = w_global + strength * (w_poisoned - w_global)
        #
        # At strength 1.0 this is an identity on `poisoned_weights`, so results
        # recorded before H.75 remain exactly reproducible. It is applied to
        # BOTH the trained delta and the gaussian noise deliberately: the axis
        # is "a weaker attack", and scaling only the trained part would leave a
        # noise floor that never shrinks and would flatten the low end of the
        # curve into a constant.
        #
        # The per-attacker RNG (seed=vehicle_id+42) is upstream of this, so two
        # attackers never produce the same vector at any strength > 0. That is
        # what removes the tie BY CONSTRUCTION rather than by luck.
        s = self.poison_strength
        if s != 1.0:
            poisoned_weights = [
                g + s * (p - g) for g, p in zip(global_weights, poisoned_weights)
            ]
        # Report the perturbation ACTUALLY SENT, not the pre-scaling one. The
        # unscaled figure would make every strength look identical in the logs.
        sent_perturbation = float(sum(
            np.linalg.norm(p - g) for g, p in zip(global_weights, poisoned_weights)
        ))

        logger.warning(
            f"[FLPoison:{self.vehicle_id}] Round {server_round} — poisoned update ready. "
            f"strength={s:.4f} noise L2={total_perturbation:.4f} "
            f"sent delta L2={sent_perturbation:.4f} | poisoned_this_round=True"
        )

        metrics: Dict[str, Scalar] = {
            "poison_perturbation": sent_perturbation,
            "poison_noise_l2": total_perturbation,
            "poison_strength": float(s),
            "is_attacker": 1.0,
            "poisoned_this_round": 1.0,
            "vehicle_id": float(self.vehicle_id),
            # H.78. 1.0 = coordinated. Carried in metrics so the analysis can
            # tell the two attacks apart from the server side alone, without
            # needing the attacker containers' logs.
            "poison_coordinated": 1.0 if self.coordination_seed is not None else 0.0,
        }
        # Encrypted exactly like an honest client's — see module docstring on
        # why this matters for the experiment's validity.
        return wrap_for_wire(poisoned_weights), self.n_fake, metrics

    def evaluate(
        self,
        parameters: NDArrays,
        config: Dict[str, Scalar],
    ) -> Tuple[float, int, Dict[str, Scalar]]:
        """Dummy evaluation — the attacker runs no real IDS evaluation."""
        self.set_parameters(parameters)
        return 0.0, 1, {"accuracy": 0.0, "is_attacker": 1.0}


# ─────────────────────────────────────────────────────────────────────────────
# start_fl_poisoning_client — called from attacker.py's _fl_poisoning_loop
# ─────────────────────────────────────────────────────────────────────────────
def start_fl_poisoning_client(
    server_address: str,
    poison_client: FLPoisoningClient,
) -> None:
    """
    Connect to the Flower FL server and participate in all rounds. Whether
    each round is poisoned is decided probabilistically inside
    FLPoisoningClient.fit().

    Called from attacker.py's _fl_poisoning_loop() in a thread executor so it
    does not block the asyncio event loop.
    """
    logger.warning(
        f"[FLPoison:{poison_client.vehicle_id}] Connecting to FL server at "
        f"{server_address} (poisoning every round, "
        f"strength={poison_client.poison_strength:.4f})"
    )
    try:
        fl.client.start_numpy_client(
            server_address=server_address,
            client=poison_client,
        )
        logger.info(f"[FLPoison:{poison_client.vehicle_id}] FL poisoning session completed")
    except Exception as e:
        logger.error(f"[FLPoison:{poison_client.vehicle_id}] FL poisoning session failed: {e}")
        raise
