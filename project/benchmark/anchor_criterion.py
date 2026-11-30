#!/usr/bin/env python3
"""anchor_criterion.py — the PRE-REGISTERED verdict on the H.117 anchor run.

The thresholds below were fixed BEFORE the validating run, in FINDINGS 31.10
and BUILD_PLAN H.117.4. They are stated here as code so the verdict cannot be
adjusted after seeing the numbers — which is the failure mode behind two
retracted claims in this project (the s=0.037 parity prediction and the
BLACKLIST_WINDOW_S assertion), both of which came from reasoning toward a
conclusion instead of measuring against one fixed in advance.

WHAT IS BEING DECIDED
---------------------
Continual training holds Stage 2 to ~4-5 effective output labels whatever it is
shown (3.9-5.4 across every trained run recorded; 11.27 for the one untrained
run, from 13 classes). The anchor mixes frozen ground-truth windows into every
batch so no class can lose gradient signal. The question is whether the output
space stays open.

WHY THE CLASS COUNT IS ITSELF A GATE
------------------------------------
A run presenting 4 attack classes CANNOT answer this: a model collapsed onto
exactly those four and one that discriminates all sixteen emit identical output
(FINDINGS 31.8). Fewer than 8 classes presented is reported as INCONCLUSIVE,
never as a pass.

USAGE:
    python benchmark/anchor_criterion.py --log <collected log>
    echo $?        # 0 PASS, 1 FAIL, 2 INCONCLUSIVE
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark import analyse_sweep as A       # noqa: E402
from benchmark import naming_drift as N        # noqa: E402

# ── the pre-registered thresholds ───────────────────────────────────────────
MIN_CLASSES_PRESENTED = 8      # below this the measurement has no headroom
MIN_EFFECTIVE_LABELS = 8.0     # every trained run to date: 3.9-5.4
COLLAPSED_BASELINE = 4.27      # WSL baseline, training ON, 9 classes
FROZEN_CEILING = 11.27         # WSL frozen, training OFF, 13 classes
EXACT_COLLAPSED = 0.533        # overall exact naming, collapsed
# The frozen run's OVERALL exact naming. MIX-DEPENDENT, and therefore not a
# ceiling to compare a differently-mixed run against: the frozen run presented
# 13 classes including three weak ones (suddenStop 36%, suddenConstantSpeed 3%,
# Sybil 0%) that drag its average down. Restricted to the 10 classes the
# validating run presented, the frozen figure is 95.7%. Compare like with like
# or not at all — H.118 nearly recorded "we beat the ceiling" from this number.
EXACT_CEILING = 0.754
MIN_PRECISION = 0.999          # detection must not regress
RECOVERED_CLASSES = ["accelerationMultiplication", "constantPositionOffset",
                     "dataReplay"]
MIN_RECOVERED_EXACT = 0.50     # target is ~97%; 50% is the line between
                               # "recovered" and "still collapsed"

RE_ANCHOR_LOADED = re.compile(
    r"Rehearsal anchor loaded: (\d+) windows, (\d+)/(\d+) classes")
RE_ANCHOR_BATCH = re.compile(r"anchor=(\d+) classes=(\d+)")
RE_NO_ANCHOR = re.compile(r"no anchor artifact found")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    a = ap.parse_args()

    text = io.open(a.log, encoding="utf-8", errors="replace").read()
    res = N.collect(text)
    obs = res["obs"]
    an = A.analyse(text)

    lines, verdicts = [], []

    def record(ok, label, detail):
        verdicts.append(bool(ok))
        lines.append(f"  [{'PASS' if ok else 'FAIL'}] {label}\n         {detail}")

    print("=" * 74)
    print("  PRE-REGISTERED CRITERION — H.117 rehearsal anchor")
    print("=" * 74)
    print(f"  log   {a.log}")
    print(f"  FL    {res['rounds_seen']:,} round events, "
          f"{res['selections']:,} Krum selections, "
          f"{res['session_restarts']} session restart(s)")
    print(f"  IDS   {len(obs):,} attributed verdicts\n")

    # ── gate 0: did the anchor actually reach the training batches ──────────
    loaded = RE_ANCHOR_LOADED.findall(text)
    batches = RE_ANCHOR_BATCH.findall(text)
    if RE_NO_ANCHOR.search(text):
        print("  INCONCLUSIVE: at least one vehicle logged 'no anchor artifact")
        print("  found'. The artifact did not reach the image. Rebuild after")
        print("  confirming model/stage2_anchor_*.npz exists, and re-run.")
        return 2
    if not loaded:
        print("  INCONCLUSIVE: no vehicle logged 'Rehearsal anchor loaded'.")
        print("  Either CONTINUAL_ANCHOR_ENABLED=0 or this log predates H.117.")
        return 2
    anchor_classes = max(int(c) for _, c, _ in loaded)
    n_stage2 = max(int(t) for _, _, t in loaded)
    record(anchor_classes == n_stage2,
           f"the anchor covers every Stage 2 class",
           f"{anchor_classes}/{n_stage2} classes, loaded by "
           f"{len(loaded)} vehicle(s)")
    if batches:
        cls_in_batch = max(int(c) for _, c in batches)
        record(cls_in_batch >= n_stage2,
               "training batches carry every class",
               f"max classes in one batch = {cls_in_batch} "
               f"over {len(batches):,} logged batches")

    # ── gate 1: does this run have the headroom to answer at all ────────────
    col = N.collapse(obs)
    presented = col["distinct_true"]
    if presented < MIN_CLASSES_PRESENTED:
        print(f"  INCONCLUSIVE: only {presented} attack classes presented "
              f"(need >= {MIN_CLASSES_PRESENTED}).")
        print("  A narrow mix cannot distinguish a fixed model from a collapsed")
        print("  one — both emit the same labels (FINDINGS 31.8). Re-run with a")
        print("  wider ATTACK_MODE; this is not a failure of the fix.")
        return 2

    # ── THE criterion ───────────────────────────────────────────────────────
    record(col["eff_pred"] >= MIN_EFFECTIVE_LABELS,
           f"effective output labels >= {MIN_EFFECTIVE_LABELS}",
           f"{col['eff_pred']:.2f} emitted from {presented} classes presented "
           f"(collapsed {COLLAPSED_BASELINE}, ceiling {FROZEN_CEILING})")

    exact = sum(o["exact"] for o in obs) / len(obs) if obs else 0.0
    record(exact > EXACT_COLLAPSED,
           f"overall exact naming above the collapsed {EXACT_COLLAPSED:.1%}",
           f"{exact:.1%}  (ceiling {EXACT_CEILING:.1%})")

    per = {}
    for o in obs:
        d = per.setdefault(o["true"], [0, 0])
        d[0] += o["exact"]
        d[1] += 1
    for cls in RECOVERED_CLASSES:
        if cls not in per:
            lines.append(f"  [ -- ] {cls} was not presented in this run")
            continue
        hit, tot = per[cls]
        record(hit / tot >= MIN_RECOVERED_EXACT,
               f"{cls} recovered",
               f"{hit / tot:.1%} exact over {tot:,} verdicts "
               f"(was ~0% collapsed, ~97% frozen)")

    # ── detection must not regress ──────────────────────────────────────────
    v = an["verdict"]
    prec = v["precision"] if v.get("precision") is not None else 0.0
    record(prec >= MIN_PRECISION,
           f"detection precision >= {MIN_PRECISION}",
           f"{prec:.4f}  ({v['true_positives']:,} TP / "
           f"{v['false_positives']:,} FP)")
    record(an["replay_discards"] == 0, "zero replay discards",
           f"{an['replay_discards']:,}")

    # ── Krum, reported alongside because the fleet is large enough to mean it ─
    valid = an.get("krum_valid_fraction")
    print("  " + "-" * 70)
    print(f"  Krum (reported, NOT part of the pass criterion)")
    print(f"    validity   {valid if valid is None else f'{valid:.1%}'}  "
          f"({an['krum_selections']:,} selections / "
          f"{an['krum_rounds_total']:,} rounds)")
    print(f"    rejected   {an['krum_degenerate_rounds']} degenerate / "
          f"{an['krum_tied_rounds']} tied / {an['krum_vacuous_rounds']} vacuous")
    print(f"    attackers  {an['n_attackers']} replaying")
    print("  " + "-" * 70 + "\n")

    for ln in lines:
        print(ln)

    ok = all(verdicts)
    print("\n" + "=" * 74)
    print(f"  VERDICT: {'PASS' if ok else 'FAIL'} "
          f"({sum(verdicts)}/{len(verdicts)} criteria met)")
    if not ok:
        print("  A FAIL here is a real result, not a broken run: it means")
        print("  rehearsal anchoring does not hold the output space open, and")
        print("  the defect is documented as characterised rather than fixed.")
    print("=" * 74)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
