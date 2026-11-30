#!/usr/bin/env python3
"""detector_rule_compare.py — candidate FL outlier rules, on logs already held.

H.119 showed the shipped rule (`mean + 2*std` over one round's Krum scores) is
blind at and above 20% adversarial penetration, with an exact bound: k identical
outliers among n cannot exceed a z-score of sqrt((n-k)/k), because they set the
mean and deviation they are then measured against.

Rather than pick a replacement by argument — the failure mode behind both
retracted claims in FINDINGS 24.1 — this evaluates candidates against every
archived run that printed its Krum scores. That is a genuine penetration ladder
from 20% to 90%, plus the coordinated case, at zero cost.

GROUND TRUTH, given a KNOWN attacker count k, is the LARGEST GAP in the sorted
scores, taking whichever side holds exactly k members. It deliberately does not
assume the poisoners are the high group: under coordinated poisoning every attacker submits
one identical vector, so their pairwise distance is zero and they score 0.0000
while the single honest client scores ~189. The poisoners are the LOW group
there, and a rule that hunts high outliers flags the honest client instead —
which is worse than flagging nothing, and is exactly what this must be able to
express.

Client labels are never used: Flower's `client_N` is per-round positional, not a
stable identity (H.111.2).

USAGE:
    python benchmark/detector_rule_compare.py            # the whole ladder
    python benchmark/detector_rule_compare.py --log X --clients 20 --attackers 5
"""
from __future__ import annotations

import argparse
import io
import os
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT.parent          # project7-270726/

# Two formats, because the log format changed at H.118 and the archived runs
# predate it. Both carry the same content.
RE_SCORES_NEW = re.compile(r"\[Krum\] Round \d+: Scores:\s*(.+)")
RE_SCORES_OLD = re.compile(r"\[Krum\] Scores \(n=\d+, f=\d+, k=\d+\):\s*(.+)")
RE_ONE = re.compile(r"\*?client_\d+=([0-9.]+)")

#: The ladder. (label, path relative to project7-270726/, clients, attackers)
LADDER = [
    ("sweep 10v/0.25p", "fullsweep/sweep_h75_baseline/highway_7_10v_0.25p_constrained.log", 10, 2),
    ("anchor 20v/0.25p", "final_anchor_001/final_anchor_001.log", 20, 5),
    ("sweep 20v/0.50p", "fullsweep/sweep_h75_baseline/highway_7_20v_0.50p_constrained.log", 20, 10),
    ("sweep 20v/0.75p", "fullsweep/sweep_h75_baseline/highway_7_20v_0.75p_constrained.log", 20, 15),
    ("majority-Byz", "majorityByzantine/majority_byzantine_corrupt.log.txt", 10, 9),
    ("coordinated", "coordi_sybil/coord_collapse_off.log.txt", 10, 9),
]


def rounds_from(text: str):
    out = []
    for rx in (RE_SCORES_NEW, RE_SCORES_OLD):
        for m in rx.finditer(text):
            sc = [float(v) for v in RE_ONE.findall(m.group(1))]
            if sc:
                out.append(sc)
        if out:
            break
    return out


def ground_truth(scores, k):
    """(poisoner_values, benign_values, 'high'|'low') for a known attacker count.

    Split at the LARGEST GAP in the sorted scores, then take whichever side has
    exactly k members as the attackers. Gap-splitting is what recovered exactly
    5 poisoners in all 1,283 rounds of the anchor run, and unlike a tightness
    heuristic it does not assume the attackers are the high group.

    That matters: coordinated poisoning submits ONE identical vector, so every
    attacker sits at pairwise distance 0 and scores 0.0000 while the lone honest
    client scores ~189. The attackers are the LOW group there, and a rule that
    hunts high outliers accuses the honest client.

    A first attempt chose between the two candidate splits by which group was
    TIGHTER. It mislabelled every sweep cell — benign clients cluster at the
    bottom more tightly than five poisoners cluster at the top — so the split is
    made by the gap and only then matched against k.
    """
    s = sorted(scores)
    if k <= 0 or k >= len(s):
        return [], s, "n/a"
    gaps = [(s[i + 1] - s[i], i) for i in range(len(s) - 1)]
    _gap, i = max(gaps)
    low, high = s[:i + 1], s[i + 1:]
    if len(high) == k:
        return high, low, "high"
    if len(low) == k:
        return low, high, "low"
    # The gap does not separate k from n-k: no usable ground truth this round.
    return [], s, "unsplit"


# ── candidate rules: each returns the set of FLAGGED score values ───────────
def rule_mean_sigma(scores, sigma, k=None):
    thr = statistics.fmean(scores) + sigma * statistics.pstdev(scores)
    return [x for x in scores if x > thr]


def rule_median_mad(scores, c, k=None):
    """median + c * MAD, scaled to be comparable to a standard deviation.

    The textbook answer to "the outliers corrupt the estimator that measures
    them": the median and the MAD both have a 50% breakdown point, so a
    minority of any size cannot move them.
    """
    med = statistics.median(scores)
    mad = statistics.median([abs(x - med) for x in scores]) * 1.4826
    if mad == 0:
        # Every score identical, or a majority identical. No dispersion to
        # measure against — say so by flagging nothing rather than dividing.
        return [x for x in scores if x > med]
    return [x for x in scores if x > med + c * mad]


def rule_rank_top_f(scores, f, k=None):
    """Flag the f highest scorers unconditionally — no threshold at all.

    Cannot be defeated by contaminating the statistics, because it uses none.
    Its cost is that it ALWAYS flags f clients, so on an honest fleet it is
    f false positives per round by construction.
    """
    return sorted(scores)[-f:] if f else []


def evaluate(rounds, k, rule, arg):
    """(true flags, false accusations, missed poisoners, rounds actually used).

    A round whose gap does not split into k and n-k is SKIPPED rather than
    scored, and counted, so no rule is credited or blamed for a round in which
    the ground truth is unknown.
    """
    tp = fp = fn = used = 0
    for sc in rounds:
        poi, _ben, side = ground_truth(sc, k)
        if side == "unsplit":
            continue
        used += 1
        pool = list(poi)
        for x in rule(sc, arg, k):
            hit = next((p for p in pool if abs(p - x) < 1e-9), None)
            if hit is None:
                fp += 1
            else:
                pool.remove(hit)
                tp += 1
        fn += len(pool)
    return tp, fp, fn, used


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log")
    ap.add_argument("--clients", type=int)
    ap.add_argument("--attackers", type=int)
    a = ap.parse_args()

    cases = ([("custom", a.log, a.clients, a.attackers)] if a.log else
             [(n, str(ARCHIVE / p), c, k) for n, p, c, k in LADDER])

    rules = [
        ("mean+2.0s  (SHIPPED)", rule_mean_sigma, 2.0),
        ("mean+1.0s",            rule_mean_sigma, 1.0),
        ("median+3.0*MAD",       rule_median_mad, 3.0),
        ("median+5.0*MAD",       rule_median_mad, 5.0),
        ("rank top-f",           rule_rank_top_f, None),
    ]

    print("=" * 92)
    print("  FL outlier rules across every archived run that printed Krum scores")
    print("=" * 92)
    print("  recall = poisoners flagged / poisoners present")
    print("  FALSE  = benign clients flagged (a false accusation)\n")

    hdr = f"  {'run':<18}{'n/k':>7}{'pen':>6}{'side':>6}{'rounds':>8}  "
    hdr += "".join(f"{name:>22}" for name, _, _ in rules)
    print(hdr)

    for label, path, n, k in cases:
        if not path or not os.path.exists(path):
            print(f"  {label:<18}  (log not found: {path})")
            continue
        rounds = rounds_from(io.open(path, encoding="utf-8", errors="replace").read())
        if not rounds:
            print(f"  {label:<18}  (no Krum score lines — rounds were refused "
                  f"before scoring)")
            continue
        _p, _b, side = ground_truth(rounds[0], k)
        row = (f"  {label:<18}{f'{n}/{k}':>7}{k / n:>5.0%}{side:>6}"
               f"{len(rounds):>8}  ")
        used_any = None
        for _name, fn_, arg in rules:
            arg_eff = k if arg is None else arg
            tp, fp, fn2, used = evaluate(rounds, k, fn_, arg_eff)
            used_any = used
            rec = tp / (tp + fn2) if (tp + fn2) else 0.0
            row += f"{f'{rec:.0%} / {fp:,} FALSE':>22}"
        print(row)
        if used_any is not None and used_any < len(rounds):
            print(f"  {'':<18}  ({len(rounds) - used_any:,} round(s) skipped: "
                  f"the gap did not separate {k} from {n - k})")

    print()
    print("  READ THE 'side' COLUMN FIRST. Where it says 'low', the attackers")
    print("  scored BELOW the honest clients — coordinated poisoning submits one")
    print("  identical vector, so pairwise distance is 0 and Krum's score is 0.")
    print("  Every rule here hunts HIGH outliers, so on that run a 'flag' is the")
    print("  honest client being accused. Recall of 0% there is the good case.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
