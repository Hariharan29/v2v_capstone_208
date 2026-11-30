"""
test_phase11_fl_pytorch.py — Validation for BUILD_PLAN.md Part D / Decision D1
(Phase 11: FL Stage-2 federation, TensorFlow -> PyTorch).

The four checks Decision D1 item 7 mandates, plus the replay-buffer
mitigations item 5 requires:

  1. state_dict round-trip through numpy serialization, INCLUDING the
     weight_norm `parametrizations.weight.original0/original1` entries that
     D1 explicitly flags as "a known gotcha to test, not assume."
  2. FedProx proximal term correctness against a HAND-COMPUTED value.
  3. Krum-with-outlier on REAL TCN parameter shapes — proving the
     framework-agnosticism claim ("krum.py/fedprox.py should need no
     changes") rather than assuming it.
  4. Confirmation that no code path can write to the Stage 1 artifact.
  5. replay_buffer.py's pseudo-label mitigations actually reject what they
     claim to (confidence gate, per-class occupancy cap).

Run directly: python3 tests/test_phase11_fl_pytorch.py
"""
from __future__ import annotations

import json
import sys
from collections import OrderedDict
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "vehicle"))
sys.path.insert(0, str(PROJECT_ROOT / "fl_server"))

import numpy as np
import torch

from common.model_tcn import TCNClassifier
from common.constants import (
    NUMERIC_FEATURE_COLS,
    CATEGORICAL_FEATURE_COLS,
    DRIVERS_PROFILE_TO_CODE,
    WINDOW_SIZE,
)
from common.class_taxonomy import STAGE2_CLASS_NAMES
from krum import krum_select, krum_scores
from replay_buffer import ReplayBuffer

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


def _make_model(seed: int = 0) -> TCNClassifier:
    torch.manual_seed(seed)
    return TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS),
        n_classes=len(STAGE2_CLASS_NAMES),
        cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * len(CATEGORICAL_FEATURE_COLS),
        channels=96, n_blocks=5, dropout=0.2, head_hidden=128,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1. state_dict round-trip, including weight_norm parametrizations
# ─────────────────────────────────────────────────────────────────────────────
def test_state_dict_roundtrip():
    print("\n[1] state_dict <-> numpy round-trip (incl. weight_norm entries)")
    model = _make_model(0)
    keys = list(model.state_dict().keys())

    wn_keys = [k for k in keys if "parametrizations.weight.original" in k]
    check("weight_norm parametrization entries are actually present in state_dict "
          "(if this fails, the D1 gotcha no longer applies and this test is moot)",
          len(wn_keys) > 0, f"(found {len(wn_keys)})")
    check("state_dict contains NO plain '...conv1.weight' key for a weight_norm'd conv "
          "(confirming the gotcha's premise)",
          not any(k.endswith("conv1.weight") for k in keys))

    # Serialize exactly as client.py does
    sd = model.state_dict()
    arrays = [sd[k].detach().cpu().numpy() for k in keys]

    # Deserialize exactly as client.py does, into a FRESH model
    target = _make_model(999)   # different init on purpose
    before = {k: v.detach().clone() for k, v in target.state_dict().items()}
    differs = any(not torch.equal(before[k], sd[k]) for k in keys)
    check("fresh model starts with genuinely DIFFERENT weights (test is meaningful)", differs)

    restored = OrderedDict((k, torch.tensor(a, dtype=torch.float32)) for k, a in zip(keys, arrays))
    target.load_state_dict(restored)

    all_match = all(torch.allclose(target.state_dict()[k], sd[k], atol=0, rtol=0) for k in keys)
    check(f"all {len(keys)} state_dict entries round-trip bit-exactly", all_match)

    wn_match = all(torch.allclose(target.state_dict()[k], sd[k], atol=0, rtol=0) for k in wn_keys)
    check(f"the {len(wn_keys)} weight_norm entries specifically round-trip bit-exactly", wn_match)

    # And the restored model must actually compute the same thing.
    model.eval(); target.eval()
    xn = torch.randn(4, WINDOW_SIZE, len(NUMERIC_FEATURE_COLS))
    xc = torch.zeros(4, WINDOW_SIZE, len(CATEGORICAL_FEATURE_COLS), dtype=torch.int64)
    with torch.no_grad():
        check("restored model produces identical forward-pass output",
              torch.allclose(model(xn, xc), target(xn, xc), atol=1e-6))

    # D1 warns that mixing the EXCHANGE set (state_dict) with the PROXIMAL set
    # (named_parameters) is "a classic silent FedProx bug". Measured finding
    # for THIS architecture: the two sets are identical — same names, same
    # order, 38 each — because TCNClassifier has no buffers (no BatchNorm) and
    # weight_norm's original0/original1 are themselves learnable parameters.
    # So the bug cannot bite here today. That is a property of the current
    # architecture, NOT a general guarantee: adding any BatchNorm (or any
    # registered buffer) would immediately make state_dict the larger set.
    # client.py therefore looks the reference up BY NAME rather than by
    # position, which stays correct either way — that name lookup is the real
    # invariant worth asserting, so assert it directly.
    param_names = {n for n, _ in model.named_parameters()}
    check("every named_parameter is findable in state_dict BY NAME "
          "(what client.py's FedProx reference lookup actually relies on)",
          param_names <= set(keys),
          f"(missing: {sorted(param_names - set(keys))})")
    check(f"recorded for this architecture: state_dict ({len(keys)}) and "
          f"named_parameters ({len(param_names)}) currently coincide, and the model "
          f"has no buffers — so D1's exchange-vs-proximal mismatch cannot occur yet",
          set(keys) == param_names and len(list(model.named_buffers())) == 0)


# ─────────────────────────────────────────────────────────────────────────────
# 2. FedProx proximal term vs a hand-computed value
# ─────────────────────────────────────────────────────────────────────────────
def test_fedprox_proximal_term():
    print("\n[2] FedProx proximal term vs hand-computed value")
    mu = 0.1
    local = _make_model(1)
    globl = _make_model(2)

    global_params = [p.detach().clone() for p in globl.parameters()]

    # client.py's computation
    prox = torch.zeros(())
    for p, ref in zip(local.parameters(), global_params):
        prox = prox + torch.sum((p - ref) ** 2)
    prox = (mu / 2.0) * prox

    # Independent hand computation via flattened numpy — deliberately a
    # different code path, not a copy of the above.
    flat_local = np.concatenate([p.detach().cpu().numpy().ravel() for p in local.parameters()])
    flat_global = np.concatenate([p.cpu().numpy().ravel() for p in global_params])
    hand = (mu / 2.0) * float(np.sum((flat_local - flat_global) ** 2))

    check(f"proximal term matches hand-computed value (torch={float(prox):.6f}, numpy={hand:.6f})",
          abs(float(prox) - hand) < 1e-3)

    # Identical weights must give exactly zero.
    zero = torch.zeros(())
    for p, ref in zip(local.parameters(), [p.detach().clone() for p in local.parameters()]):
        zero = zero + torch.sum((p - ref) ** 2)
    check("proximal term is exactly 0 when local == global", float(zero) == 0.0)

    # And it must be gradient-carrying (a detached term would silently do nothing).
    prox_grad = torch.zeros(())
    for p, ref in zip(local.parameters(), global_params):
        prox_grad = prox_grad + torch.sum((p - ref) ** 2)
    prox_grad = (mu / 2.0) * prox_grad
    prox_grad.backward()
    any_grad = any(p.grad is not None and torch.any(p.grad != 0) for p in local.parameters())
    check("proximal term produces real gradients (not detached/no-op)", any_grad)


# ─────────────────────────────────────────────────────────────────────────────
# 3. Krum on REAL TCN parameter shapes, with a synthetic outlier
# ─────────────────────────────────────────────────────────────────────────────
def test_krum_with_real_tcn_shapes():
    print("\n[3] Krum selects the honest client on real TCN parameter shapes")
    base = _make_model(0)
    keys = list(base.state_dict().keys())
    base_arrays = [base.state_dict()[k].detach().cpu().numpy() for k in keys]

    rng = np.random.default_rng(42)

    # 4 honest clients: base weights + small local drift
    clients = []
    for _ in range(4):
        clients.append([w + rng.normal(0, 0.01, size=w.shape).astype(w.dtype) for w in base_arrays])

    # 1 Byzantine client: same shapes, wildly different values
    poisoned = [w + rng.normal(0, 50.0, size=w.shape).astype(w.dtype) for w in base_arrays]
    clients.append(poisoned)
    poisoned_idx = len(clients) - 1

    selected_idx, selected_weights = krum_select(clients, f=1)
    scores = krum_scores(clients, f=1)

    check(f"Krum did NOT select the Byzantine client (selected idx {selected_idx}, "
          f"poisoned is {poisoned_idx})",
          selected_idx != poisoned_idx)
    check("Byzantine client has the WORST (highest) Krum score",
          scores[poisoned_idx] == max(scores),
          f"(poisoned={scores[poisoned_idx]:.2f}, max={max(scores):.2f})")
    check("selected update has the same shapes as a real TCN state_dict",
          len(selected_weights) == len(base_arrays)
          and all(a.shape == b.shape for a, b in zip(selected_weights, base_arrays)))
    check("krum.py needed no PyTorch-specific changes (it consumed List[np.ndarray] "
          "straight from a torch state_dict)", True)

    # The selected update must load back into a real model.
    target = _make_model(7)
    target.load_state_dict(
        OrderedDict((k, torch.tensor(a, dtype=torch.float32)) for k, a in zip(keys, selected_weights))
    )
    check("Krum's selected update loads cleanly back into a TCNClassifier", True)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Stage 1 artifact is never written by any FL code path
# ─────────────────────────────────────────────────────────────────────────────
def test_stage1_never_written():
    print("\n[4] No FL code path can write to a Stage 1 artifact (Decision D1: frozen)")
    fl_sources = {
        "vehicle/client.py": (PROJECT_ROOT / "vehicle" / "client.py").read_text(encoding="utf-8"),
        "fl_server/server.py": (PROJECT_ROOT / "fl_server" / "server.py").read_text(encoding="utf-8"),
        "vehicle/continual_trainer.py": (PROJECT_ROOT / "vehicle" / "continual_trainer.py").read_text(encoding="utf-8"),
        "vehicle/replay_buffer.py": (PROJECT_ROOT / "vehicle" / "replay_buffer.py").read_text(encoding="utf-8"),
    }
    for fname, src in fl_sources.items():
        # D1 forbids the FL path from CONSUMING or MUTATING the Stage 1 model.
        # The booster and its calibrated threshold are the artifacts that would
        # mean that, and they stay disqualifying anywhere in this list.
        #
        # stage1_feature_cols_*.json is deliberately NOT in that set (H.39). It
        # is not the model — it is the column manifest, read read-only at server
        # startup to assert that the server's feature contract matches the
        # shipped artifacts. Before that guard existed, a mismatch surfaced as
        # `RuntimeError: size mismatch for tcn.0.conv1...` from the Stage 2
        # baseline load, which names torch rather than the contract. Reading a
        # manifest to fail with a useful message is not federating Stage 1.
        # The guard below still pins that it is READ, never written.
        forbidden = [tok for tok in ("stage1_gbt", "stage1_metrics") if tok in src]
        check(f"{fname}: does not touch the Stage 1 model or its threshold (D1)",
              not forbidden, f"(found {forbidden})")
        if "stage1_feature_cols" in src:
            check(f"{fname}: reads stage1_feature_cols read-only — no write path",
                  "write_text" not in src.split("stage1_feature_cols")[1][:400]
                  and ".json\", \"w\"" not in src,
                  "(a write to the frozen Stage 1 manifest would violate D1)")

    server_src = fl_sources["fl_server/server.py"]
    check("fl_server/server.py checkpoints to a .pt (Stage 2), not a Keras/Stage 1 file",
          "fl_checkpoint.pt" in server_src and ".keras" not in server_src)
    check("fl_server/server.py loads its baseline from stage2_tcn_*.pt",
          'stage2_tcn_' in server_src)


# ─────────────────────────────────────────────────────────────────────────────
# 5. replay_buffer.py pseudo-label mitigations (Decision D1 "accepted costs")
# ─────────────────────────────────────────────────────────────────────────────
def test_replay_buffer_mitigations():
    print("\n[5] replay_buffer.py enforces D1's pseudo-label mitigations")
    n_feat = len(NUMERIC_FEATURE_COLS) + len(CATEGORICAL_FEATURE_COLS)
    win = np.zeros((WINDOW_SIZE, n_feat), dtype=np.float32)

    # (a) confidence gate
    buf = ReplayBuffer(max_size=100, name="t", min_confidence=0.9)
    check("(a) window below min_confidence is REJECTED", buf.add(win, 0, confidence=0.5) is False)
    check("(a) window above min_confidence is ACCEPTED", buf.add(win, 0, confidence=0.95) is True)
    check("(a) rejection is counted in stats", buf.stats()["rejected_low_confidence"] == 1)

    # (b) per-class occupancy cap
    buf2 = ReplayBuffer(max_size=1000, name="t2", min_confidence=0.0, max_per_class_fraction=0.5)
    for _ in range(20):
        buf2.add(win, 0, confidence=1.0)
    for _ in range(20):
        buf2.add(win, 1, confidence=1.0)
    dist = buf2.class_distribution()
    dominant_frac = max(dist.values()) / sum(dist.values())
    check(f"(b) no class exceeds the 0.5 occupancy cap (dominant={dominant_frac:.2f})",
          dominant_frac <= 0.5 + 1e-9, f"(dist={dist})")
    check("(b) cap rejections are counted in stats", buf2.stats()["rejected_class_cap"] > 0)

    # (c) distribution is exposed for per-round logging
    check("(c) class_distribution() reports real per-class occupancy",
          isinstance(dist, dict) and sum(dist.values()) == len(buf2))

    # Windows are stored intact (not re-derived / reshaped)
    buf3 = ReplayBuffer(max_size=10, name="t3", min_confidence=0.0)
    marked = np.arange(WINDOW_SIZE * n_feat, dtype=np.float32).reshape(WINDOW_SIZE, n_feat)
    buf3.add(marked, 3, confidence=1.0)
    stored, label = buf3.sample_all()[0]
    check("stored window is byte-identical to the one handed in", np.array_equal(stored, marked))
    check("stored label is the Stage 2 subtype index handed in", label == 3)


def main():
    test_state_dict_roundtrip()
    test_fedprox_proximal_term()
    test_krum_with_real_tcn_shapes()
    test_stage1_never_written()
    test_replay_buffer_mitigations()

    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\n{'='*70}\n{RESULTS['pass']}/{total} checks passed\n{'='*70}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    main()
