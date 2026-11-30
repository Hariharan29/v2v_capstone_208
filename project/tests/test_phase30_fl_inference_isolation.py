#!/usr/bin/env python3
"""
test_phase30_fl_inference_isolation.py — BUILD_PLAN H.56
=========================================================
Four defects found by the full-codebase audit, all on the path between the
IDS and the federated learner.

DEFECT 1 — the replay buffer stored UNSCALED windows (requirement 6.2).
    `get_window_array()` duplicated Stage 2's preprocessing and omitted the
    `(x - mean) / std` step that `_run_stage2()` applies. The TCN was therefore
    federated-trained on `sender_pos_y` around 454,574 and served the same
    feature standardised to about 0. Every FL round dragged the model away from
    the space it is actually used in.

DEFECT 2 — the shared Stage 2 model was left in TRAIN mode.
    `vehicle.py` hands the live inference model to the FL client and runs that
    client in a worker thread. `fit()` called `.train()` (dropout p=0.25 in
    three places) and never restored `eval()`; `evaluate()` returns early when
    it has no validation windows, BEFORE its own `eval()` call. Inference could
    also read weights midway through `optimizer.step()`.

DEFECT 3 — `ReplayBuffer` documented thread-safety it did not implement, while
    genuinely being written from the event loop and read from the FL thread.

DEFECT 4 — the Krum audit trail and the metrics collector grew without bound in
    a server whose stated requirement is INDEFINITE operation.

  [1] buffered windows are scaled, and identical to what inference consumes
  [2] both paths go through ONE shared helper, so they cannot drift again
  [3] the shared model is in eval() before and after fit(), and after an
      evaluate() that returns early
  [4] training does not mutate the shared instance until the round ends
  [5] inference forces eval() if anything left the model in train()
  [6] ReplayBuffer is correct under genuine concurrent access
  [7] both histories are bounded

Run: python3 tests/test_phase30_fl_inference_isolation.py
"""
from __future__ import annotations

import ast
import logging
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "fl_server"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _window(n, **over):
    from common.constants import (NUMERIC_FEATURE_COLS as N,
                                  CATEGORICAL_FEATURE_COLS as C)
    row = {c: 0.0 for c in N}
    row["sender_pos_x"] = 216151.0        # the real scaler means — raw values
    row["sender_pos_y"] = 454574.0        # this large are the whole point
    row["sender_spd"] = 11.5
    row.update(over)
    for c in C:
        row[c] = "normal"
    return deque([dict(row) for _ in range(n)])


# ── [1][2] the scaler defect ──────────────────────────────────────────────────
def test_buffered_window_is_scaled():
    import ids_inference as ii
    from common.constants import (NUMERIC_FEATURE_COLS as N,
                                  CATEGORICAL_FEATURE_COLS as C, WINDOW_SIZE)
    ii._load_artifacts(str(ROOT / "model"))

    w = _window(WINDOW_SIZE)
    eng = ii.IDSInferenceEngine.__new__(ii.IDSInferenceEngine)
    eng._windows = {"v": w}
    eng.window_size = WINDOW_SIZE
    arr = eng.get_window_array("v")

    check("[1] get_window_array returns the full feature width",
          arr is not None and arr.shape == (WINDOW_SIZE, len(N) + len(C)),
          f"{None if arr is None else arr.shape}")

    ix, iy = N.index("sender_pos_x"), N.index("sender_pos_y")
    check("[1] sender_pos_x is STANDARDISED, not raw",
          abs(float(arr[0, ix])) < 10.0,
          f"got {float(arr[0, ix])} — raw 216151.0 means the scaler is missing")
    check("[1] sender_pos_y is STANDARDISED, not raw",
          abs(float(arr[0, iy])) < 10.0,
          f"got {float(arr[0, iy])} — raw 454574.0 means the scaler is missing")

    # The decisive check: byte-identical to what the model actually consumes.
    expected = ii._stage2_numeric_block(w)
    check("[1] the buffered numeric block EQUALS what inference feeds the TCN",
          np.allclose(arr[:, :len(N)], expected, atol=0, rtol=0),
          "buffer and inference disagree — this is the 6.2 train/serve mismatch")

    # And the scaler is genuinely doing something, so the test cannot pass by
    # both paths being unscaled.
    raw = np.stack([[float(w[0][c]) for c in N]]).astype(np.float32)
    check("[1] the scaler materially changes the values (guard against a no-op)",
          abs(float(raw[0, iy]) - float(expected[0, iy])) > 1000.0)


def test_single_preprocessing_definition():
    """DEFECT 1 happened because two copies of the preprocessing existed and one
    silently lost a step. Pin that only the shared helper applies the scaler."""
    src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    scaling_fns = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(fn):
            if (isinstance(node, ast.Name)
                    and node.id in ("_stage2_scaler_mean", "_stage2_scaler_std")):
                scaling_fns.add(fn.name)
    scaling_fns -= {"_load_artifacts"}
    check("[2] exactly ONE function applies the Stage 2 scaler",
          scaling_fns == {"_stage2_numeric_block"},
          f"functions touching the scaler: {sorted(scaling_fns)}")

    def _called_names(fn):
        """Names invoked in `fn`, whether as a bare call or a method call —
        H.57/P1a routed both callers through `self._numeric_block`, so a check
        that only looked for bare `_stage2_numeric_block(...)` would miss the
        indirection and report a regression that is not one."""
        out = set()
        for n in ast.walk(fn):
            if not isinstance(n, ast.Call):
                continue
            if isinstance(n.func, ast.Name):
                out.add(n.func.id)
            elif isinstance(n.func, ast.Attribute):
                out.add(n.func.attr)
        return out

    by_name = {f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}
    for caller in ("_run_stage2", "get_window_array"):
        calls = _called_names(by_name[caller])
        # Either directly, or via the memo wrapper — but never by reimplementing.
        ok = ("_stage2_numeric_block" in calls) or ("_numeric_block" in calls)
        check(f"[2] {caller} uses the shared numeric helper",
              ok, f"calls={sorted(calls)}")

    check("[2] the memo wrapper itself delegates to the one shared definition",
          "_stage2_numeric_block" in _called_names(by_name["_numeric_block"]),
          "the memo must not reimplement the preprocessing")


# ── [3][4][5] the shared-model defect ─────────────────────────────────────────
def _fl_client():
    import ids_inference as ii
    from client import IDSFlowerClient
    ii._load_artifacts(str(ROOT / "model"))
    model = ii.get_stage2_model()

    from common.constants import (NUMERIC_FEATURE_COLS as N,
                                  CATEGORICAL_FEATURE_COLS as C, WINDOW_SIZE)
    nfeat = len(N) + len(C)
    rng = np.random.default_rng(0)

    def provider():
        X = rng.normal(0, 1, (24, WINDOW_SIZE, nfeat)).astype(np.float32)
        X[:, :, len(N):] = 0.0                    # categorical codes
        y = rng.integers(0, 3, 24).astype(np.int64)
        return X[:20], y[:20], X[20:], y[20:]

    return IDSFlowerClient(model=model, data_provider=provider, vehicle_id=1), model


def test_shared_model_stays_in_eval():
    import torch
    client, model = _fl_client()

    check("[3] the shared model starts in eval()", not model.training)

    before = {k: v.detach().clone() for k, v in model.state_dict().items()}

    # Drive fit() directly (bypassing the wire codec, which is exercised by
    # phase 11) so this test isolates the train/eval and mutation behaviour.
    client._global_state = None
    X, y, Xv, yv = client._data_provider()
    import client as cl

    class _Cap:
        """Watch the shared model's mode DURING training, from another thread —
        the exact interleaving the real system produces."""
        def __init__(self):
            self.saw_train = False
            self.stop = False

        def run(self):
            # Yield between polls. A tight spin here holds the GIL and makes the
            # very training it is watching crawl.
            while not self.stop:
                if model.training:
                    self.saw_train = True
                time.sleep(0.0005)

    cap = _Cap()
    t = threading.Thread(target=cap.run, daemon=True)
    t.start()
    try:
        client.fit_local_for_test = None
        params = client._state_dict_to_ndarrays()
        client.set_parameters(cl.wrap_for_wire(params))
        # real training path
        client.fit(cl.wrap_for_wire(params), {"local_epochs": 2, "batch_size": 8,
                                              "proximal_mu": 0.0, "server_round": 1})
    finally:
        cap.stop = True
        t.join(timeout=2)

    check("[3] the shared model is in eval() AFTER fit()", not model.training,
          "fit() left dropout enabled on the live detector")
    check("[4] the shared model was NEVER in train() during fit()",
          not cap.saw_train,
          "training ran in-place on the inference model")

    after = model.state_dict()
    changed = any(not torch.equal(before[k], after[k]) for k in before)
    check("[4] fit() still publishes trained weights to the shared model",
          changed, "the copy-back did not happen — FL would have no effect")


def test_evaluate_early_return_leaves_eval():
    import client as cl
    client, model = _fl_client()
    client._data_provider = lambda: (None, None, None, None)
    params = client._state_dict_to_ndarrays()
    client.evaluate(cl.wrap_for_wire(params), {"server_round": 1})
    check("[3] evaluate() with no val windows leaves the model in eval()",
          not model.training)


def test_inference_forces_eval():
    import ids_inference as ii
    from common.constants import WINDOW_SIZE
    ii._load_artifacts(str(ROOT / "model"))
    eng = ii.IDSInferenceEngine.__new__(ii.IDSInferenceEngine)
    ii._stage2_model.train()                       # simulate a stray train()
    try:
        # H.57/P1a added a `sender` argument for the per-sender memo.
        out = eng._run_stage2("v", _window(WINDOW_SIZE))
        check("[5] inference forces eval() when it finds train mode",
              not ii._stage2_model.training and out is not None)
    finally:
        ii._stage2_model.eval()


# ── [6] ReplayBuffer under real concurrency ───────────────────────────────────
def test_replay_buffer_concurrency():
    from replay_buffer import ReplayBuffer
    from common.constants import WINDOW_SIZE
    buf = ReplayBuffer(max_size=500, name="t")
    nfeat = 27
    errors = []

    def writer(label):
        try:
            for _ in range(400):
                buf.add(np.zeros((WINDOW_SIZE, nfeat), np.float32), label, 0.99)
        except Exception as e:                      # noqa: BLE001
            errors.append(repr(e))

    def reader():
        try:
            for _ in range(400):
                snap = buf.sample_all()
                buf.class_distribution()
                buf.stats()
                if snap and len(snap[0]) != 2:
                    errors.append("torn sample")
        except Exception as e:                      # noqa: BLE001
            errors.append(repr(e))

    ts = [threading.Thread(target=writer, args=(i,)) for i in range(3)]
    ts += [threading.Thread(target=reader) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=30)

    check("[6] concurrent add/sample raises nothing and never tears",
          not errors, f"{errors[:3]}")
    dist = buf.class_distribution()
    check("[6] the per-class cap held under concurrency",
          all(v / max(len(buf), 1) <= buf.max_per_class_fraction + 0.02
              for v in dist.values()),
          f"len={len(buf)} dist={dist}")
    check("[6] the buffer has a lock", hasattr(buf, "_lock"))


# ── [7] bounded histories ─────────────────────────────────────────────────────
def test_histories_bounded():
    from fl_server.aggregation_metrics import (AggregationMetricsCollector,
                                               METRICS_HISTORY_MAX)
    import server as S
    c = AggregationMetricsCollector(log_dir=str(ROOT / "benchmark" / "results" / "_t"))
    check("[7] the metrics history is a bounded deque",
          isinstance(c._history, deque) and c._history.maxlen == METRICS_HISTORY_MAX,
          f"{type(c._history).__name__}")
    src = (ROOT / "fl_server" / "server.py").read_text(encoding="utf-8")
    check("[7] the Krum history is a bounded deque",
          "deque(maxlen=KRUM_HISTORY_MAX)" in src)
    check("[7] the bound is configurable", S.KRUM_HISTORY_MAX > 0)


def main():
    print("=" * 70)
    print("  Phase 30 — FL / inference isolation (H.56)")
    print("=" * 70)
    logging.disable(logging.CRITICAL)
    try:
        test_buffered_window_is_scaled()
        test_single_preprocessing_definition()
        test_shared_model_stays_in_eval()
        test_evaluate_early_return_leaves_eval()
        test_inference_forces_eval()
        test_replay_buffer_concurrency()
        test_histories_bounded()
    finally:
        logging.disable(logging.NOTSET)
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
