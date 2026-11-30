#!/usr/bin/env python3
"""
test_phase24_stage1_only.py — BUILD_PLAN H.42
==============================================
Two things, both caused by the same habit: asserting on SOURCE TEXT instead of
running the code.

[A] THE BENIGN PATH RAISED NameError. H.38 wrote
        family=family_of(class_name)
    into the Benign branch of `_run_inference`. `class_name` is bound only by
    the Stage 2 path further down, which that branch returns before reaching.
    So EVERY benign message — the overwhelmingly common path — raised
    `NameError: name 'class_name' is not defined`.

    It passed review because the H.38 test asserted the literal string
    `'family=family_of(class_name)' in ids_src`. A source-text check cannot see
    an unbound name. These tests DRIVE the real method with fakes.

[B] trafficCongestionSybil is STAGE-1-ONLY, and scoring it as a naming failure
    measured the taxonomy rather than the model. The attack is many phantom
    identities each sending ~1 message, so a per-sender window of WINDOW_SIZE
    can never fill and Stage 2 structurally cannot name it. Offline it IS named,
    by the separate relational Sybil classifier (section 8b) — which is why the
    combined pipeline is 16-way in BOTH the V0 and V1 shipped runs.

    So: subtype accuracy is n/a BY DESIGN, family is DoS_Sybil from the frozen
    contract, and the analyser must say "stage1-only", never 0%.

Run: python3 tests/test_phase24_stage1_only.py
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _engine(monkey_prob, window_len, mod):
    """A real IDSInferenceEngine with the two models faked out.

    __init__ is bypassed (it loads ~300 MB of artifacts); the module globals the
    method actually reads are patched instead. The METHOD under test is the real
    one — that is the entire point of this file.
    """
    eng = mod.IDSInferenceEngine.__new__(mod.IDSInferenceEngine)
    eng.window_size = 15
    eng._windows = {}
    eng._engine = None
    feat = {c: 0.0 for c in mod.NUMERIC_FEATURE_COLS}
    feat.update({c: "Normal" for c in mod.CATEGORICAL_FEATURE_COLS})
    eng._windows["s1"] = [dict(feat) for _ in range(window_len)]
    mod._stage1_model = types.SimpleNamespace(
        predict=lambda row: np.array([monkey_prob]))
    mod._stage1_threshold = 0.5
    return eng


def main():
    import vehicle.ids_inference as mod
    from common.class_taxonomy import (STAGE1_ONLY_CLASSES, SYBIL_CLASS_NAME,
                                       is_stage1_only, ATTACK_FAMILY,
                                       BENIGN_CLASS_NAME, family_of)

    print("=" * 70)
    print("Phase 24 — stage-1-only classes + the benign-path NameError (H.42)")
    print("=" * 70)

    # ── [A] The benign path, EXECUTED ───────────────────────────────────────
    print("\n[A] The Benign branch runs without raising")
    eng = _engine(0.01, 15, mod)
    try:
        res = eng._run_inference("s1")
        ok, err = True, ""
    except Exception as e:                                   # noqa: BLE001
        ok, err = False, f"{type(e).__name__}: {e}"
        res = None
    check("a benign message does not raise (H.38 raised NameError here)",
          ok, err)
    if res is not None:
        check("benign verdict is Benign, not an attack",
              res.is_attack_class is False and res.class_name == "Benign")
        check("benign family is 'Benign', resolved from the contract",
              res.family == family_of(BENIGN_CLASS_NAME) == "Benign",
              f"{res.family!r}")
        check("benign family confidence is Stage 1's own judgement",
              abs(res.family_confidence - 0.99) < 1e-6, f"{res.family_confidence}")

    # A short window on a MALICIOUS message is the stage1-only path.
    print("\n[A2] The short-window (stage1-only) branch runs without raising")
    eng = _engine(0.99, 3, mod)
    try:
        res2 = eng._run_inference("s1")
        ok2, err2 = True, ""
    except Exception as e:                                   # noqa: BLE001
        ok2, err2 = False, f"{type(e).__name__}: {e}"
        res2 = None
    check("a short-window malicious message does not raise", ok2, err2)
    if res2 is not None:
        check("it is flagged malicious with stage='stage1_only'",
              res2.is_attack_class and res2.stage == "stage1_only")
        check("subtype is 'unknown' — never guessed from a partial window",
              res2.class_name == "unknown")
        check("family is 'unknown' too — a short window looks the same "
              "whatever caused it, so Sybil must NOT be claimed here",
              res2.family == "unknown", f"{res2.family!r}")

    # ── [B] The stage-1-only contract ───────────────────────────────────────
    print("\n[B] trafficCongestionSybil is a stage-1-only class")
    check("STAGE1_ONLY_CLASSES contains exactly trafficCongestionSybil",
          STAGE1_ONLY_CLASSES == (SYBIL_CLASS_NAME,), f"{STAGE1_ONLY_CLASSES}")
    check("is_stage1_only() agrees, and is False for a windowable class",
          is_stage1_only(SYBIL_CLASS_NAME) and not is_stage1_only("dosAttack"))
    check("its family is DoS_Sybil in the frozen contract",
          ATTACK_FAMILY[SYBIL_CLASS_NAME] == "DoS_Sybil")
    from common.class_taxonomy import STAGE2_CLASS_NAMES
    check("it is NOT in the Stage 2 output space (that is WHY it is "
          "stage-1-only)", SYBIL_CLASS_NAME not in STAGE2_CLASS_NAMES)

    # ── [C] The analyser scores it as stage1-only, not as a failure ─────────
    print("\n[C] The analyser reports it as stage1-only, never 0%")
    from analyse_sweep import analyse
    log = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[vehicle_02] Initialising benign vehicle",
        f"[attacker_01] [Campaign] Starting REAL '{SYBIL_CLASS_NAME}' replay for 10 messages",
        # Sybil ALWAYS arrives as a short-window stage1-only verdict.
        "[IDS] sender=attacker_01 malicious (stage1_prob=0.9990) but window only "
        "1/15 — subtype unknown stage=stage1_only family='unknown' family_conf=0.9990",
        "[IDS] sender=attacker_01 malicious (stage1_prob=0.9980) but window only "
        "1/15 — subtype unknown stage=stage1_only family='unknown' family_conf=0.9980",
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    e = analyse(log, receivers=2)["per_class_detection"][SYBIL_CLASS_NAME]
    check("it is marked stage1_only in the report (metadata for the reader)",
          e["stage1_only"] is True)
    check("both messages counted as DETECTED (Stage 1 does its job)",
          e["detected"] == 2)
    # H.46 CORRECTION. This block previously asserted naming=None ("n/a") and
    # family=100% "resolved from the contract". run1_v12 proved both wrong:
    # during real Sybil campaigns 97.5% of verdicts WERE named by Stage 2
    # (1,173 as suddenConstantSpeed), and the logged families were 79.4%
    # SpeedFalsification against 20.1% DoS_Sybil. The old rule reported 100%
    # family accuracy where the measured value was 20.1% — it manufactured a
    # result and hid a large misnaming.
    #
    # The premise failed because "many phantom identities, ~1 message each" is
    # true of the DATASET but not of our RUNTIME: the attacker replays every
    # Sybil row under one identity, so windows fill and Stage 2 names it.
    check("naming accuracy is the REAL measured value, not suppressed to n/a "
          "(here 0.0 — these verdicts were stage1-only)",
          e["naming_accuracy"] == 0.0, f"{e['naming_accuracy']}")
    # None, not 0.0: every verdict here declined to name a family
    # (`family='unknown'`), and a declination is not a wrong answer. It is
    # excluded from the family denominator, exactly as a pre-H.38 log is.
    # What matters is that it is NOT credited as correct — which is what the
    # H.42 rule did.
    check("family accuracy comes from what was LOGGED, never credited "
          "wholesale from the contract (all-declined -> None, NOT 100%)",
          e["family_accuracy"] is None, f"{e['family_accuracy']}")
    check("the true family is still recorded, for the reporter to explain with",
          e["true_family"] == "DoS_Sybil")

    # And the case that exposed it: windows DO fill, Stage 2 DOES name.
    mixed = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        f"[attacker_01] [Campaign] Starting REAL '{SYBIL_CLASS_NAME}' replay for 10 messages",
        "[IDS] sender=attacker_01 class='suddenConstantSpeed' stage1_prob=0.99 "
        "stage2_conf=0.80 family='SpeedFalsification' family_conf=0.90",
        "[IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99 "
        "stage2_conf=0.90 family='DoS_Sybil' family_conf=0.95",
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    me = analyse(mixed, receivers=1)["per_class_detection"][SYBIL_CLASS_NAME]
    check("a Sybil campaign whose verdicts ARE named reports 0% exact "
          "(Stage 2 cannot emit the class) — not n/a",
          me["naming_accuracy"] == 0.0, f"{me['naming_accuracy']}")
    check("...and family accuracy reflects the MISNAMING (1 of 2 = 50%), "
          "which the old rule would have reported as 100%",
          me["family_accuracy"] == 0.5, f"{me['family_accuracy']}")

    # A windowable class must be unaffected by all of the above.
    log2 = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'dosAttack' replay for 10 messages",
        "[IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99 "
        "stage2_conf=0.97 family='DoS_Sybil' family_conf=0.98",
        "[IDS] sender=attacker_01 class='suddenStop' stage1_prob=0.99 "
        "stage2_conf=0.51 family='SpeedFalsification' family_conf=0.60",
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    d = analyse(log2, receivers=1)["per_class_detection"]["dosAttack"]
    check("a windowable class still reports a real naming accuracy",
          d["naming_accuracy"] == 0.5 and d["stage1_only"] is False,
          f"{d['naming_accuracy']}")

    # ── [D] The log line carries the family fields ──────────────────────────
    print("\n[D] The stage1-only log line is parseable by the H.38 regex")
    from analyse_sweep import RE_V_UNKNOWN, RE_V_FAMILY
    line = ("[IDS] sender=attacker_01 malicious (stage1_prob=0.9990) but window "
            "only 1/15 — subtype unknown stage=stage1_only family='unknown' "
            "family_conf=0.9990")
    check("the verdict regex still matches (unchanged prefix)",
          RE_V_UNKNOWN.search(line) is not None)
    check("the family tail is now present on this line too",
          RE_V_FAMILY.search(line) is not None
          and RE_V_FAMILY.search(line).group(1) == "unknown")

    # Structural, not textual — a substring check hits this file's own
    # explanatory comments, which is a smaller version of the very mistake
    # being guarded against. Walk the AST and assert no local is READ in
    # `_run_inference` before any assignment to it.
    import ast
    ids_src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.walk(ast.parse(ids_src))
              if isinstance(n, ast.FunctionDef) and n.name == "_run_inference")
    params = {a.arg for a in fn.args.args}
    # min(), NOT setdefault-on-walk: ast.walk is breadth-first, so the first
    # node it yields for a name is not the earliest LINE. Written that way at
    # first, this check silently passed on the re-injected bug — verified by
    # re-injecting it, which is the only way to know a guard works.
    first_store, first_load = {}, {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Name):
            d = first_store if isinstance(n.ctx, ast.Store) else first_load
            d[n.id] = min(d.get(n.id, n.lineno), n.lineno)
    unbound = [v for v, ln in first_load.items()
               if v not in params and v in first_store and ln < first_store[v]]
    check("no local in _run_inference is READ before it is assigned "
          "(AST-checked — the substring check that replaced it could not see "
          "an unbound name, which is how H.38 shipped)",
          not unbound, f"read-before-assign: {unbound}")

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
