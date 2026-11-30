#!/usr/bin/env python3
"""
test_phase7_fl_lifecycle.py — FL session lifecycle (BUILD_PLAN Phase 7)
=======================================================================
PORTED TO PYTORCH, 2026-08-05 (BUILD_PLAN H.13).

This file was written against the retired Keras model and had been failing
since the Phase 10/11 migration: it called `model.save(".keras")` and
`model.get_weights()`, neither of which exists on the PyTorch TCN. It was
excluded from the recorded check counts rather than fixed, which is exactly
how it rotted unnoticed — see BUILD_PLAN H.6 item 7.

SCOPE — deliberately does NOT re-test what test_phase11_fl_pytorch.py already
covers (state_dict round-trip, FedProx proximal term, Krum selection, Stage 1
staying frozen, replay-buffer mitigations). This file owns the LIFECYCLE
concerns only:

  1. checkpoint persistence, and that it holds the weights actually saved
  2. resumption preferring the checkpoint over the central baseline
  3. refusal to write a shape-mismatched update
  4. the persistent client pulling FRESH data on every round
  5. a client with an empty buffer degrading gracefully instead of raising

Dropped from the old version: the Section 6 "real localhost gRPC" test, which
was already disabled by default because it hung in this environment. Real
multi-container wiring is validated by `docker compose up`, which is the
actual deployment target.

Run: python3 tests/test_phase7_fl_lifecycle.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "fl_server"))
sys.path.insert(0, str(ROOT / "common"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# load_initial_model() needs BOTH the Stage 2 weights and the class list — it
# reads the class list to size the output layer. Copying only the .pt gives a
# FileNotFoundError on stage2_classes_*.json.
_REQUIRED_ARTIFACTS = ("stage2_tcn_*.pt", "stage2_classes_*.json")


def _baseline_artifacts():
    """All artifacts load_initial_model() needs, or None if any are missing."""
    found = []
    for pattern in _REQUIRED_ARTIFACTS:
        hits = list((ROOT / "model").glob(pattern))
        if not hits:
            return None
        found.append(hits[0])
    return found


def main():
    import torch
    from common.constants import (NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS,
                                  DRIVERS_PROFILE_TO_CODE, WINDOW_SIZE)
    from common.class_taxonomy import STAGE2_CLASS_NAMES
    from common.model_tcn import TCNClassifier
    from flwr.common import ndarrays_to_parameters, parameters_to_ndarrays

    print("=" * 70)
    print("Phase 7 — FL session lifecycle (PyTorch)")
    print("=" * 70)

    n_num = len(NUMERIC_FEATURE_COLS)
    n_cat = len(CATEGORICAL_FEATURE_COLS)
    n_cls = len(STAGE2_CLASS_NAMES)

    def make_model(seed=0):
        torch.manual_seed(seed)
        return TCNClassifier(
            n_numeric_features=n_num,
            n_classes=n_cls,
            cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * n_cat,
            channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
        )

    # ── 1-3. Checkpointing ──────────────────────────────────────────────────
    print("\n[1] Checkpoint persistence")
    import server as server_mod

    tmp_dir = Path(tempfile.mkdtemp(prefix="v2v_fl_ckpt_"))
    try:
        model = make_model(0)
        keys = list(model.state_dict().keys())
        ckpt = tmp_dir / server_mod.CHECKPOINT_FILENAME

        check("no checkpoint exists initially", not ckpt.exists())

        # Mutate the weights so the checkpoint is distinguishable from the
        # starting point. A checkpoint that happened to equal the baseline
        # would make the "resumed from checkpoint" assertion below vacuous.
        base = [v.cpu().numpy() for v in model.state_dict().values()]
        mutated = [w + 1.0 for w in base]
        server_mod.save_checkpoint(
            model, ndarrays_to_parameters(mutated), str(tmp_dir))

        check("save_checkpoint() writes the file", ckpt.exists())
        check("checkpoint is torch .pt, not .keras", ckpt.suffix == ".pt",
              f"suffix={ckpt.suffix}")

        reloaded = torch.load(ckpt, map_location="cpu", weights_only=False)
        sd = reloaded.get("state_dict", reloaded) if isinstance(reloaded, dict) else reloaded
        check("checkpoint holds every state_dict key",
              set(sd.keys()) == set(keys), f"{len(sd)} vs {len(keys)}")

        got = np.array([np.asarray(sd[k].cpu()).ravel()[0] for k in keys])
        want = np.array([w.ravel()[0] for w in mutated])
        check("checkpoint holds the MUTATED weights, not the originals",
              np.allclose(got, want))

        print("\n[2] Resumption after a simulated process restart")
        arts = _baseline_artifacts()
        if arts is None:
            print("      SKIP — model/ artifacts absent (see model/README.md): "
                  + ", ".join(_REQUIRED_ARTIFACTS))
        else:
            for a in arts:
                shutil.copy(a, tmp_dir / a.name)
            m2, params2 = server_mod.load_initial_model(str(tmp_dir))
            arrs = parameters_to_ndarrays(params2)
            check("load_initial_model() returns a TCNClassifier",
                  isinstance(m2, TCNClassifier))
            check("parameter count matches state_dict", len(arrs) == len(keys),
                  f"{len(arrs)} vs {len(keys)}")
            check("RESUMED from the checkpoint, not the central baseline",
                  np.allclose(np.array([a.ravel()[0] for a in arrs]), want))

        print("\n[3] save_checkpoint() refuses a mismatched update")
        # It does NOT raise: save_checkpoint() catches everything and logs
        # "continuing without it", deliberately, so a bad checkpoint cannot
        # kill the server mid-session. The property that matters is therefore
        # that the EXISTING checkpoint survives intact rather than being
        # half-overwritten. Asserting on a raise (as this test did before the
        # port) tested the wrong thing.
        before_bytes = ckpt.read_bytes()
        server_mod.save_checkpoint(
            model, ndarrays_to_parameters(base[:-1]), str(tmp_dir))
        check("mismatched update did NOT corrupt the existing checkpoint",
              ckpt.read_bytes() == before_bytes)

        after = torch.load(ckpt, map_location="cpu", weights_only=False)
        after_sd = after.get("state_dict", after) if isinstance(after, dict) else after
        check("checkpoint still holds the previously-saved weights",
              np.allclose(
                  np.array([np.asarray(after_sd[k].cpu()).ravel()[0] for k in keys]),
                  want))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # ── 4. Persistent client pulls fresh data ───────────────────────────────
    print("\n[4] Persistent client pulls FRESH data each round")
    from client import IDSFlowerClient

    calls = {"n": 0}

    def make_batch(n_samples, seed):
        rng = np.random.default_rng(seed)
        X = rng.normal(size=(n_samples, WINDOW_SIZE, n_num + n_cat)).astype(np.float32)
        # Categorical columns must carry valid codes, not gaussian noise —
        # they index an embedding table.
        for c in range(n_cat):
            X[:, :, n_num + c] = rng.integers(
                0, len(DRIVERS_PROFILE_TO_CODE), size=(n_samples, WINDOW_SIZE))
        y = rng.integers(0, n_cls, size=n_samples).astype(np.int64)
        return X, y

    def provider():
        calls["n"] += 1
        Xt, yt = make_batch(16, calls["n"])
        Xv, yv = make_batch(8, 100 + calls["n"])
        return Xt, yt, Xv, yv

    model = make_model(1)
    cl = IDSFlowerClient(model=model, data_provider=provider, vehicle_id=7)
    start = [v.cpu().numpy().copy() for v in model.state_dict().values()]

    # fit() returns weights ENCRYPTED for the wire (Phase 8b Decision 3,
    # common/fl_crypto.py) — a single opaque uint8 array, not the plain
    # per-tensor list. Comparing it directly against `start` is a shape error;
    # it must be unwrapped first. Asserting on the wrapped form also gives us
    # a free check that FL updates really are encrypted in transit.
    from fl_crypto import unwrap_from_wire

    w1, n1, _ = cl.fit(start, {"local_epochs": 1, "batch_size": 8,
                               "proximal_mu": 0.0, "server_round": 1})
    check("round 1 called the data provider", calls["n"] == 1, f"calls={calls['n']}")
    check("round 1 update is ENCRYPTED for the wire (1 opaque array)",
          len(w1) == 1 and w1[0].dtype == np.uint8,
          f"len={len(w1)} dtype={w1[0].dtype if w1 else None}")
    check("round 1 trained on the provided samples", n1 == 16, f"n={n1}")

    plain1 = unwrap_from_wire(w1)
    check("round 1 update decrypts back to a full parameter set",
          plain1 is not None and len(plain1) == len(start),
          f"{None if plain1 is None else len(plain1)} vs {len(start)}")

    w2, _, _ = cl.fit(w1, {"local_epochs": 1, "batch_size": 8,
                           "proximal_mu": 0.0, "server_round": 2})
    check("round 2 pulled FRESH data (provider called again)", calls["n"] == 2,
          f"calls={calls['n']}")

    loss, n_val, _ = cl.evaluate(w2, {"server_round": 2})
    check("evaluate() also pulls fresh data", calls["n"] == 3, f"calls={calls['n']}")
    check("evaluate() returns a finite loss over real samples",
          n_val > 0 and np.isfinite(loss), f"loss={loss} n={n_val}")

    plain2 = unwrap_from_wire(w2)
    check("weights actually moved across two rounds",
          plain2 is not None
          and any(not np.allclose(a, b) for a, b in zip(start, plain2)))

    # ── 5. Empty buffer ─────────────────────────────────────────────────────
    print("\n[5] A client with an empty buffer degrades gracefully")
    empty = IDSFlowerClient(model=make_model(2),
                            data_provider=lambda: (None, None, None, None),
                            vehicle_id=8)
    we, ne, _ = empty.fit(start, {"local_epochs": 1, "batch_size": 8,
                                  "proximal_mu": 0.0, "server_round": 1})
    check("empty fit() reports 0 examples", ne == 0, f"n={ne}")
    plain_e = unwrap_from_wire(we)
    check("empty fit() still returns a full (decryptable) parameter set",
          plain_e is not None and len(plain_e) == len(start),
          f"{None if plain_e is None else len(plain_e)} vs {len(start)}")
    le, nve, _ = empty.evaluate(start, {"server_round": 1})
    check("empty evaluate() reports 0 examples", nve == 0, f"n={nve}")
    check("empty evaluate() returns a finite loss", np.isfinite(le), f"loss={le}")

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
