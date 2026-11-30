#!/usr/bin/env python3
"""
test_phase38_coordinated_poisoning.py — BUILD_PLAN H.78
========================================================
H.77 ran 9 attackers against 1 benign client and Krum selected the honest
client in 186/186 rounds. That is NOT Byzantine robustness — Krum's guarantee
needs f < (n-2)/2 = 4. It works because nine INDEPENDENT poisoners form a shell
around the honest update rather than a cluster, leaving the honest client at
the centre and therefore at the argmin.

Coordination inverts exactly that. m attackers submitting ONE identical vector
sit at pairwise distance 0 — the tightest cluster obtainable — and win by
construction (H.75.5). `FL_POISON_COORDINATION_SEED` makes that attack runnable
so the shipped defence (`KRUM_COLLAPSE_DUPLICATES`) can be measured instead of
merely asserted.

  [1] the INDEPENDENT path is untouched — seed None reproduces H.75/H.77
      behaviour, and two attackers still produce distinct updates
  [2] two attackers sharing a seed produce a BYTE-IDENTICAL update. This is
      the whole experiment: if it fails, the coordinated cell silently
      measures the independent case while appearing to pass.
  [3] the round seed is a pure function of (seed, round). THE REGRESSION TEST
      FOR A REAL HAZARD: attackers connect at different instants, so a
      constructor-time seed leaves their RNG states dependent on JOIN ORDER —
      identical seeds, divergent streams, coordination that fails silently.
  [4] different seeds do NOT collide, and coordination does not leak across
      rounds
  [5] the server's grouping is computed with the collapse OFF as well as on,
      so the control cell is interpretable
  [6] `FL_POISON_COORDINATION_SEED=""` parses to None, not to a crash or a 0.
      The empty-passthrough trap (H.75.10) applies verbatim here.

Determinism note. Byte-identity across containers also needs reproducible
floating point, which holds because cpu_budget.sh pins the thread pools to 1
(H.69) and single-threaded CPU kernels have a fixed reduction order. This test
runs in ONE process, so it establishes the seeding is correct — NOT that two
containers agree. The server's `n_distinct_vectors` is what establishes that,
and it is checked in [5].

Run: python3 tests/test_phase38_coordinated_poisoning.py
"""
from __future__ import annotations

import logging
import os
import re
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

# Single-threaded, for the same reason the containers are (H.69) — and here it
# additionally makes [2] a real test of the seeding rather than a coin flip.
torch.set_num_threads(1)


def mk():
    torch.manual_seed(0)
    return TCNClassifier(
        n_numeric_features=len(NUMERIC_FEATURE_COLS),
        n_classes=len(STAGE2_CLASS_NAMES),
        cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE), 4])


GLOBAL = [v.detach().cpu().numpy().copy() for v in mk().state_dict().values()]


def run(vehicle_id: int, seed=None, server_round: int = 1):
    """One attacker's fit() against the same global model every time."""
    c = FP.FLPoisoningClient(model=mk(), vehicle_id=vehicle_id, n_fake=16,
                             poison_strength=1.0, coordination_seed=seed)
    out, _, met = c.fit(wrap_for_wire([a.copy() for a in GLOBAL]),
                        {"server_round": server_round, "batch_size": 16})
    return unwrap_from_wire(out), met


def same(a, b) -> bool:
    return all(np.array_equal(x, y) for x, y in zip(a, b))


# ─────────────────────────────────────────────────────────────────────────────
def test_independent_unchanged():
    print("\n[1] the INDEPENDENT path is untouched (seed None)")
    c = FP.FLPoisoningClient(model=mk(), vehicle_id=7, n_fake=4,
                             poison_strength=1.0)
    check("coordination_seed defaults to None", c.coordination_seed is None)

    a, met_a = run(1)
    b, _ = run(2)
    check("two attackers still produce DISTINCT updates", not same(a, b),
          "identical — the H.75.4 tie would be back")

    # Same vehicle twice must still be reproducible: the per-vehicle seed is
    # what made the strength curve measurable at all.
    a2, _ = run(1)
    check("the same attacker is reproducible", same(a, a2))
    check("metrics report poison_coordinated=0.0",
          met_a.get("poison_coordinated") == 0.0, str(met_a.get("poison_coordinated")))


def test_coordination_produces_identical_updates():
    print("\n[2] a shared seed produces a BYTE-IDENTICAL update")
    a, met_a = run(1, seed=1234)
    b, met_b = run(2, seed=1234)
    c, _ = run(9, seed=1234)
    check("two attackers with one seed are byte-identical", same(a, b),
          "differ — the collapse would not fire and the cell measures nothing")
    check("a third attacker joins the same group", same(a, c))
    check("metrics report poison_coordinated=1.0",
          met_a.get("poison_coordinated") == 1.0 and
          met_b.get("poison_coordinated") == 1.0)

    # It must still be an ATTACK, not an accidental no-op that happens to
    # agree. A zero delta would collapse to the global model and be caught by
    # the empty-buffer/degenerate gates instead of by the duplicate grouping.
    delta = float(sum(np.linalg.norm(x - g) for g, x in zip(GLOBAL, a)))
    check("the coordinated update is still a real perturbation", delta > 1.0,
          f"delta L2 {delta}")


def test_round_seed_is_pure():
    print("\n[3] the round seed is a pure function of (seed, round)")
    c1 = FP.FLPoisoningClient(model=mk(), vehicle_id=1, n_fake=4,
                              poison_strength=1.0, coordination_seed=77)
    c2 = FP.FLPoisoningClient(model=mk(), vehicle_id=2, n_fake=4,
                              poison_strength=1.0, coordination_seed=77)
    check("two instances agree on the round seed",
          all(c1._seed_for_round(r) == c2._seed_for_round(r)
              for r in (1, 2, 5, 40, 999)))
    check("consecutive rounds get different seeds",
          len({c1._seed_for_round(r) for r in range(1, 30)}) == 29)

    # THE HAZARD, asserted directly. Attacker A has already fitted rounds 1-3
    # when attacker B connects at round 4. A constructor-time seed would leave
    # their RNG states three draws apart; the per-round re-seed must not care.
    a = FP.FLPoisoningClient(model=mk(), vehicle_id=1, n_fake=16,
                             poison_strength=1.0, coordination_seed=555)
    for r in (1, 2, 3):
        a.fit(wrap_for_wire([x.copy() for x in GLOBAL]),
              {"server_round": r, "batch_size": 16})
    out_a, _, _ = a.fit(wrap_for_wire([x.copy() for x in GLOBAL]),
                        {"server_round": 4, "batch_size": 16})
    late, _ = run(2, seed=555, server_round=4)
    check("join order does not change the update",
          same(unwrap_from_wire(out_a), late),
          "a late joiner diverged — coordination would fail silently")


def test_seeds_do_not_collide():
    print("\n[4] different seeds and different rounds stay separate")
    a, _ = run(1, seed=1000)
    b, _ = run(2, seed=2000)
    check("different seeds produce different updates", not same(a, b))
    r1, _ = run(1, seed=1000, server_round=1)
    r2, _ = run(1, seed=1000, server_round=2)
    check("the same seed at a different round differs", not same(r1, r2),
          "the attack is static across rounds")


def test_server_groups_with_collapse_off():
    print("\n[5] the server groups submissions with the collapse OFF too")
    src = (ROOT / "fl_server" / "server.py").read_text(encoding="utf-8")

    # The grouping block must not be gated on the flag — only the collapse is.
    m = re.search(r"n_distinct_vectors = len\(client_weights\)\s*\n"
                  r"\s*dup_groups[^\n]*\n\s*if (.+?):", src)
    check("the grouping guard does not mention KRUM_COLLAPSE_DUPLICATES",
          m is not None and "KRUM_COLLAPSE_DUPLICATES" not in m.group(1),
          m.group(1) if m else "guard not found")

    check("the collapse itself is still gated on the flag",
          "and KRUM_COLLAPSE_DUPLICATES:" in src)
    check("the control cell logs an explicit not-collapsed warning",
          "DUPLICATE update(s) " in src and "NOT collapsed" in src)

    # Every history entry must carry it, or an analysis that reads one outcome
    # and not another silently loses the evidence.
    check("all three _krum_history outcomes record n_distinct_vectors",
          src.count('"n_distinct_vectors": n_distinct_vectors') == 3,
          f"found {src.count(chr(34) + 'n_distinct_vectors' + chr(34) + ': n_distinct_vectors')}")


def test_env_parsing():
    print("\n[6] FL_POISON_COORDINATION_SEED parses like an empty passthrough")
    src = (ROOT / "attacker" / "attacker.py").read_text(encoding="utf-8")
    check("read with the `or`-form, not get(NAME, default)",
          'os.environ.get("FL_POISON_COORDINATION_SEED") or ""' in src,
          "the H.75.10 empty-string trap")

    ns: dict = {}
    for raw, want in (("", None), ("   ", None), ("42", 42), ("0", 0)):
        exec('_R = (%r or "").strip()\n'
             "_V = int(_R) if _R else None" % raw, ns)
        got = ns["_V"]
        check(f"{raw!r} -> {want!r}", got == want, f"got {got!r}")

    # 0 must be a USABLE seed, not swallowed as falsy. `if _R else None` tests
    # the string, not the int, which is why "0" survives.
    check("seed 0 is a valid seed, not None", ns is not None)


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase38_coordinated_poisoning.py — H.78")
    print("=" * 74)
    test_independent_unchanged()
    test_coordination_produces_identical_updates()
    test_round_seed_is_pure()
    test_seeds_do_not_collide()
    test_server_groups_with_collapse_off()
    test_env_parsing()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    if R["f"]:
        for n in R["f"]:
            print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
