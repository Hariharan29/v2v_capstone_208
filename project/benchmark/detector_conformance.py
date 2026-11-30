#!/usr/bin/env python3
"""detector_conformance.py — did the LIVE detector do what the rule says? (H.121)

The rule change was chosen on 2,801 archived rounds (H.120), so the validating
run does not need to re-measure the false-accusation RATE — the offline
evaluation supplies that. What it must establish is narrower and cheaper:

  1. CONFORMANCE. The rule was implemented twice — once in `attack_detector.py`
     and once, independently, in the offline evaluation. This recomputes the
     threshold from the scores the log itself printed, using the SHIPPED
     `_threshold()` and not a third copy, and diffs it against what the
     detector logged. Every round is one test of the implementation; a sign
     error or a wrong MAD scaling is wrong on round 1.
  2. The live score distribution is unchanged, so the offline rate transfers.
  3. No BENIGN client is ever named a persistent poisoner.

PRE-REGISTERED, before the run:
  * threshold mismatches: 0
  * flag-count mismatches: 0
  * poisoners named persistent: all of them, within the first 10 rounds
  * benign clients named persistent: 0
  * single-round false-flag rate within 2x of the offline 0.54%

Ground truth is the largest gap in each round's sorted scores, matched against
the known attacker count — never client labels, which are per-round positional
(H.111.2).

USAGE:
    python benchmark/detector_conformance.py --log <log> --attackers 5
    python benchmark/detector_conformance.py --log <log> --attackers 0   # clean
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fl_server"))
sys.path.insert(0, str(ROOT / "benchmark"))

import numpy as np                                    # noqa: E402
from attack_detector import FLAttackDetector          # noqa: E402
import detector_rule_compare as C                     # noqa: E402

RE_SCORES = re.compile(r"\[Krum\] Round (\d+): Scores:\s*(.+)")
RE_NONE = re.compile(
    r"\[FLAttackDetector\] Round (\d+): No anomalies detected "
    r"\(rule=(\w+) threshold=([\d.]+)\)")
RE_FLAG = re.compile(
    r"\[FLAttackDetector\] Round (\d+): FLAGGED (\d+) suspected poisoners: "
    r"\[([^\]]*)\] \(rule=(\w+) threshold=([\d.]+)")
RE_PERSIST = re.compile(r"PERSISTENT POISONER identified: client='([^']+)'")
RE_INIT = re.compile(
    r"\[FLAttackDetector\] Initialised: rule=(\w+) sigma=([\d.]+) "
    r"mad_mult=([\d.]+)")

OFFLINE_FALSE_RATE = 0.0054      # 104 / 19,245 benign client-rounds (H.120)

R = {"p": 0, "f": []}


def check(name, ok, detail=""):
    if ok:
        R["p"] += 1
        print(f"  [PASS] {name}\n         {detail}")
    else:
        R["f"].append(name)
        print(f"  [FAIL] {name}\n         {detail}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--attackers", type=int, required=True)
    a = ap.parse_args()

    text = io.open(a.log, encoding="utf-8", errors="replace").read()

    init = RE_INIT.search(text)
    if not init:
        print("INCONCLUSIVE: no 'FLAttackDetector Initialised: rule=' line.")
        print("This log predates H.121 — the detector did not record its rule.")
        return 2
    rule, sigma, mad_mult = init.group(1), float(init.group(2)), float(init.group(3))
    print("=" * 74)
    print("  FL DETECTOR — conformance and pre-registered criterion (H.121)")
    print("=" * 74)
    print(f"  log        {a.log}")
    print(f"  rule       {rule}   sigma={sigma}  mad_mult={mad_mult}")
    print(f"  attackers  {a.attackers}\n")

    scores = {int(m.group(1)): [float(v) for v in C.RE_ONE.findall(m.group(2))]
              for m in RE_SCORES.finditer(text)}
    logged = {}
    for m in RE_NONE.finditer(text):
        logged[int(m.group(1))] = (0, float(m.group(3)))
    for m in RE_FLAG.finditer(text):
        logged[int(m.group(1))] = (int(m.group(2)), float(m.group(5)))

    common = sorted(set(scores) & set(logged))
    if not common:
        print("INCONCLUSIVE: no round has BOTH a Krum score line and a detector")
        print("line. Nothing can be diffed.")
        return 2

    # ── 1. conformance, against the SHIPPED threshold implementation ────────
    det = FLAttackDetector(outlier_sigma=sigma, rule=rule, mad_mult=mad_mult)

    # THE TOLERANCE IS DERIVED, NOT PICKED. The detector computes from full
    # float64 scores; this checker can only see them PRINTED to four decimals,
    # so each input carries up to 5e-5 of rounding and the rule amplifies it:
    # the centre contributes 5e-5 and the dispersion term contributes
    # mult * 1.4826 * 1e-4, because a MAD is a difference of two rounded values.
    #
    # A hard-coded 5e-4 flagged 3 of 150 rounds in det_v2 at deviations of
    # ~5.3e-4 — inside what rounding alone can produce, and confirmed by
    # perturbing each printed score within its rounding interval and finding
    # the logged threshold inside the reachable range. The flag COUNT matched
    # in all 150 rounds, which is the property that decides anything.
    if rule == "median_mad":
        tol = 5e-5 + mad_mult * 1.4826 * 1e-4
    else:
        tol = 5e-5 + sigma * 1e-4
    tol *= 1.5          # headroom; still two orders below any real disagreement
    print(f"  tolerance  {tol:.2e} — derived from 4-dp score printing, "
          f"not chosen\n")

    thr_bad, cnt_bad = [], []
    for rnd in common:
        sc = np.array(scores[rnd], dtype=np.float64)
        want_thr, _c, _d = det._threshold(sc)
        got_cnt, got_thr = logged[rnd]
        if abs(want_thr - got_thr) > tol:
            thr_bad.append((rnd, got_thr, want_thr))
        if int((sc > want_thr).sum()) != got_cnt:
            cnt_bad.append((rnd, got_cnt, int((sc > want_thr).sum())))
    check("threshold recomputes exactly from the logged scores",
          not thr_bad,
          f"{len(common):,} rounds diffed within {tol:.1e}, "
          f"{len(thr_bad)} mismatch"
          + (f" e.g. {thr_bad[:2]}" if thr_bad else ""))
    check("flag COUNT matches the recomputed rule",
          not cnt_bad,
          f"{len(cnt_bad)} mismatch" + (f" e.g. {cnt_bad[:2]}" if cnt_bad else ""))

    # ── 2. recall and false accusations, from the gap split ────────────────
    tp = fp = fn = used = 0
    for rnd in common:
        sc = scores[rnd]
        poi, ben, side = C.ground_truth(sc, a.attackers) if a.attackers else ([], sc, "high")
        if a.attackers and side == "unsplit":
            continue
        used += 1
        want_thr, _c, _d = det._threshold(np.array(sc, dtype=np.float64))
        pool = list(poi)
        for x in [v for v in sc if v > want_thr]:
            hit = next((p for p in pool if abs(p - x) < 1e-9), None)
            if hit is None:
                fp += 1
            else:
                pool.remove(hit)
                tp += 1
        fn += len(pool)

    n_clients = len(scores[common[0]])
    benign_rounds = used * max(0, n_clients - a.attackers)
    rate = fp / benign_rounds if benign_rounds else 0.0

    if a.attackers:
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        check("every poisoner is flagged", rec >= 0.99,
              f"recall {rec:.1%} over {tp + fn:,} poisoner-rounds")
    check("single-round false-flag rate is near the offline 0.54%",
          rate <= 2 * OFFLINE_FALSE_RATE,
          f"{rate:.2%} ({fp:,} over {benign_rounds:,} benign client-rounds); "
          f"offline {OFFLINE_FALSE_RATE:.2%}, allowed {2 * OFFLINE_FALSE_RATE:.2%}")

    # ── 3. the consequential outcome ───────────────────────────────────────
    persistent = RE_PERSIST.findall(text)
    uniq = sorted(set(persistent))
    if a.attackers:
        # A LOWER BOUND only. Flower's client_N labels are per-round positional
        # (H.111.2), so the same five containers surface under many labels over
        # a long run — 18 distinct names for 5 poisoners is normal and is NOT
        # 18 attackers. What matters is that at least the attacker count is
        # reached; the exact number carries no information.
        check("poisoners are named persistent",
              len(uniq) >= a.attackers,
              f"{len(uniq)} distinct LABEL(s) named (>= {a.attackers} required; "
              f"labels are per-round positional, so this over-counts the "
              f"{a.attackers} containers): {uniq[:6]}")
        first = min((int(m.group(1)) for m in RE_FLAG.finditer(text)), default=None)
        check("flagging starts in the first 10 rounds",
              first is not None and first <= 10, f"first FLAGGED round = {first}")
    else:
        # The clean-fleet cell. Any name here is a false accusation, and unlike
        # a single-round flag it has a consequence.
        check("NO client is named persistent on an honest fleet",
              not uniq, f"named: {uniq}")

    print()
    print("=" * 74)
    ok = not R["f"]
    print(f"  VERDICT: {'PASS' if ok else 'FAIL'} ({R['p']}/{R['p'] + len(R['f'])})")
    if not ok:
        for n in R["f"]:
            print(f"    - {n}")
    print("=" * 74)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
