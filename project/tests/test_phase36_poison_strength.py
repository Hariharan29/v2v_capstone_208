#!/usr/bin/env python3
"""
test_phase36_poison_strength.py — BUILD_PLAN H.75.4
====================================================
`FL_POISON_STRENGTH` replaced `FL_POISON_ROUND_PROBABILITY` as the stealth
axis. The old Bernoulli skip returned the global model UNCHANGED, so every
abstaining attacker was byte-identical, sat at pairwise distance 0, and tied
the Krum round — a harness artefact that dominated every Krum figure recorded
before run D (H.71.3, H.73.1).

    w_out = w_global + strength * (w_poisoned - w_global)

  [1] strength is validated at construction: (0, 1], and 0 is REFUSED rather
      than clamped — 0 reproduces the degenerate no-op
  [2] strength 1.0 is an exact identity — every pre-H.75 result reproduces
  [3] the sent delta scales LINEARLY with strength. THIS IS THE REGRESSION
      TEST FOR A REAL BUG: `_state_dict_to_ndarrays` returns numpy VIEWS onto
      the live parameters, so the pre-training snapshot tracked the model
      through training unless copied. With the view, `w_global` held the
      POST-training weights by the time the interpolation ran, so only the
      gaussian noise was scaled and the trained delta stayed at full
      magnitude — the attack did not weaken with strength at all. The
      signature was `poison_perturbation` coming out exactly equal to the
      noise norm at every strength.
  [4] two attackers at the same strength produce DISTINCT updates — this is
      what removes the tie by construction rather than by luck
  [5] the reported metric equals the delta actually sent
  [6] the retired setting fails loudly instead of drifting

Needs torch and the model artifacts' architecture, not the artifacts
themselves — the model is constructed, not loaded.

Run: python3 tests/test_phase36_poison_strength.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "attacker"))

logging.disable(logging.WARNING)

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


import torch  # noqa: E402
from common.model_tcn import TCNClassifier              # noqa: E402
from common.constants import (                          # noqa: E402
    NUMERIC_FEATURE_COLS, DRIVERS_PROFILE_TO_CODE)
from common.class_taxonomy import STAGE2_CLASS_NAMES    # noqa: E402
from common.fl_crypto import wrap_for_wire, unwrap_from_wire  # noqa: E402
import fl_poisoning as FP                               # noqa: E402


def mk():
    torch.manual_seed(0)
    return TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS),
        n_classes=len(STAGE2_CLASS_NAMES),
        cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE), 4])


GLOBAL = [v.detach().cpu().numpy().copy() for v in mk().state_dict().values()]


def run(vehicle_id: int, strength: float):
    c = FP.FLPoisoningClient(model=mk(), vehicle_id=vehicle_id,
                             n_fake=16, poison_strength=strength)
    out, n_ex, met = c.fit(wrap_for_wire([a.copy() for a in GLOBAL]),
                           {"server_round": 1, "batch_size": 16})
    real = unwrap_from_wire(out)
    delta = float(sum(np.linalg.norm(a - b) for a, b in zip(GLOBAL, real)))
    return real, delta, met


def test_validation():
    print("\n[1] strength is validated at construction")
    for bad in (0.0, -0.1, 1.5):
        try:
            FP.FLPoisoningClient(model=mk(), vehicle_id=1, n_fake=4,
                                 poison_strength=bad)
            check(f"strength={bad} refused", False, "constructed")
        except ValueError:
            check(f"strength={bad} refused", True)
    try:
        c = FP.FLPoisoningClient(model=mk(), vehicle_id=1, n_fake=4,
                                 poison_strength=1.0)
        check("strength=1.0 accepted", c.poison_strength == 1.0)
    except ValueError as e:
        check("strength=1.0 accepted", False, str(e))


def test_identity_at_one():
    print("\n[2] strength 1.0 is an EXACT identity on the poisoned weights")
    # Same vehicle, same seed, so the poisoning path is deterministic. The
    # s==1.0 branch is guarded by `if s != 1.0`, so no arithmetic touches the
    # weights at all — pre-H.75 results must reproduce bit for bit.
    a, da, _ = run(1, 1.0)
    b, db, _ = run(1, 1.0)
    check("two runs at 1.0 are bit-identical",
          all(np.array_equal(x, y) for x, y in zip(a, b)), f"{da} vs {db}")


def test_linear_scaling():
    print("\n[3] the sent delta scales LINEARLY (regression: views vs copies)")
    _, full, met_full = run(1, 1.0)
    rows = []
    for s in (0.5, 0.1, 0.037, 0.01):
        _, d, met = run(1, s)
        rows.append((s, d, d / full, met))
        print(f"        s={s:<6} sent L2 {d:9.4f}   ratio {d/full:.4f}")
    worst = max(abs(r[2] - r[0]) / r[0] for r in rows)
    check("every strength lands within 2% of its nominal ratio",
          worst < 0.02, f"worst relative error {worst:.4%}")
    # The bug's signature, asserted directly: if the snapshot were a view,
    # poison_perturbation would equal the noise norm regardless of strength.
    noisy = [abs(r[3]["poison_perturbation"] - r[3]["poison_noise_l2"]) < 1e-6
             for r in rows]
    check("poison_perturbation is NOT just the noise norm (the view bug)",
          not any(noisy), "perturbation == noise at some strength")


def test_distinct_updates():
    print("\n[4] two attackers at the same strength are DISTINCT")
    for s in (1.0, 0.1, 0.01):
        a, _, _ = run(1, s)
        b, _, _ = run(2, s)
        same = all(np.array_equal(x, y) for x, y in zip(a, b))
        check(f"s={s}: attacker_1 != attacker_2", not same,
              "byte-identical — the tie would return")


def test_metric_matches():
    print("\n[5] the reported metric equals what was actually sent")
    for s in (1.0, 0.1):
        _, d, met = run(1, s)
        check(f"s={s}: poison_perturbation == measured delta",
              abs(met["poison_perturbation"] - d) < 1e-3,
              f"metric={met['poison_perturbation']:.4f} measured={d:.4f}")
        check(f"s={s}: poison_strength is reported",
              abs(met["poison_strength"] - s) < 1e-9)


def test_retired_setting():
    print("\n[6] the retired setting fails loudly, in code AND in the sweep")
    src = (ROOT / "attacker" / "attacker.py").read_text(encoding="utf-8")
    check("attacker.py raises SystemExit on a non-1.0 value",
          "FL_POISON_ROUND_PROBABILITY" in src and "RETIRED" in src
          and "SystemExit" in src)
    check("the error names the replacement", "FL_POISON_STRENGTH" in src)
    sh = (ROOT / "benchmark" / "run_penetration_sweep.sh").read_text(encoding="utf-8")
    check("the sweep script aborts before starting containers",
          "is RETIRED (H.75.4)" in sh and "exit 1" in sh)
    # Still DECLARED in compose: deleting it would let an operator's old value
    # be silently dropped by compose, which is the H.72 trap.
    yml = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    check("it is still DECLARED in compose (so it reaches the guard)",
          "FL_POISON_ROUND_PROBABILITY:" in yml)


def main():
    print("=" * 74)
    print("  Phase 36 — poison STRENGTH as the stealth axis (H.75.4)")
    print("=" * 74)
    test_validation()
    test_identity_at_one()
    test_linear_scaling()
    test_distinct_updates()
    test_metric_matches()
    test_retired_setting()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 74)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
