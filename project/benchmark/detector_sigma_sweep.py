#!/usr/bin/env python3
"""detector_sigma_sweep.py — is the FL attack detector's blindness a PARAMETER
problem or a STRUCTURAL one? (H.119)

H.118 measured 0 anomalies flagged in 1,283 rounds at 25% penetration, against
9/9 in FINDINGS 21 and 2/2 in the H.91.1 smoke run. The arithmetic explains it:
`attack_detector.py` flags a client whose Krum score exceeds
`mean + OUTLIER_SIGMA * std` of the SAME round's scores, and poisoners that are
a quarter of the population inflate both statistics enough to lift the threshold
above themselves.

That explanation predicts something testable, and the Krum scores are already in
the log — every round prints all of them. So this needs no new run: replay the
detector's own rule at a range of sigma and see whether ANY value separates
poisoners from benign clients.

WHY THE ANSWER MATTERS MORE THAN THE NUMBER
-------------------------------------------
If some sigma works, this is a default to change. If none does, a mean/sigma
rule cannot express the failure at high penetration and the remedy is a
different statistic — which is a documented limitation, not a tuning task. The
project has twice reached a wrong conclusion by reasoning about a parameter
instead of sweeping it (FINDINGS 24.1); this is the cheap sweep.

GROUND TRUTH comes from the score distribution, not from client labels: Flower's
`client_N` labels are per-round POSITIONAL and not stable identities (H.111.2),
so counting per-label would be meaningless. Poisoners are identified per round
as the scores above the midpoint of the largest gap — which is only valid
because the separation is enormous (18.5x at the closest point) and is asserted
below rather than assumed.

USAGE:
    python benchmark/detector_sigma_sweep.py --log <collected log>
"""
from __future__ import annotations

import argparse
import io
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

RE_SCORES = re.compile(r"\[Krum\] Round (\d+): Scores:\s*(.+)")
RE_ONE = re.compile(r"\*?(client_\d+)=([0-9.]+)")

# The expected number of poisoners, taken from the run rather than assumed.
RE_ATTACKER = re.compile(r"\[(attacker_\d+)\]")


def rounds_from(text: str):
    """Every round's score vector, in log order."""
    out = []
    for m in RE_SCORES.finditer(text):
        scores = [float(v) for _, v in RE_ONE.findall(m.group(2))]
        if scores:
            out.append((int(m.group(1)), scores))
    return out


def split_by_gap(scores):
    """(benign, poisoner) split at the largest gap in the sorted scores.

    Valid ONLY when the gap dominates the spread, which is asserted by the
    caller. A z-score rule is exactly what is under test here, so ground truth
    must not be derived from one.
    """
    s = sorted(scores)
    if len(s) < 3:
        return s, []
    gaps = [(s[i + 1] - s[i], i) for i in range(len(s) - 1)]
    gap, i = max(gaps)
    return s[:i + 1], s[i + 1:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--sigmas", default="0.5,1.0,1.5,2.0,2.5,3.0")
    a = ap.parse_args()

    text = io.open(a.log, encoding="utf-8", errors="replace").read()
    rounds = rounds_from(text)
    if not rounds:
        print("no Krum score lines in this log")
        return 2
    n_att = len({m.group(1) for m in RE_ATTACKER.finditer(text)})

    print("=" * 74)
    print("  FL attack detector — sigma sweep over the LOGGED Krum scores")
    print("=" * 74)
    print(f"  rounds        {len(rounds):,}")
    print(f"  clients/round {len(rounds[0][1])}")
    print(f"  attackers     {n_att} (from the log's own container ids)\n")

    # Characterise the separation before trusting the gap split.
    seps, n_poison = [], []
    for _, sc in rounds:
        ben, poi = split_by_gap(sc)
        if poi and ben:
            seps.append(min(poi) / max(ben))
            n_poison.append(len(poi))
    if not seps:
        print("  no separable rounds — the gap split does not apply here")
        return 2
    print(f"  separation (lowest poisoner / highest benign): "
          f"min {min(seps):.1f}x  median {statistics.median(seps):.1f}x")
    print(f"  poisoners per round by gap split: "
          f"{min(n_poison)}-{max(n_poison)} (expected {n_att})")
    if min(seps) < 3.0:
        print("  !! separation is too small for a gap split to be ground truth;")
        print("     treat the table below as indicative only.")
    print()

    print(f"  {'sigma':>7}{'rounds w/ a flag':>19}{'poisoners flagged':>20}"
          f"{'benign flagged':>16}")
    results = []
    for sig in [float(x) for x in a.sigmas.split(",")]:
        rounds_flagged = tp = fp = tot_poison = 0
        for _, sc in rounds:
            mean = statistics.fmean(sc)
            std = statistics.pstdev(sc)
            thr = mean + sig * std
            ben, poi = split_by_gap(sc)
            tot_poison += len(poi)
            flagged = [s for s in sc if s > thr]
            if flagged:
                rounds_flagged += 1
            tp += sum(1 for s in flagged if poi and s >= min(poi))
            fp += sum(1 for s in flagged if not poi or s < min(poi))
        recall = tp / tot_poison if tot_poison else 0.0
        results.append((sig, rounds_flagged, tp, fp, recall))
        print(f"  {sig:>7.1f}{rounds_flagged:>19,}{tp:>20,}{fp:>16,}"
              f"   recall {recall:.1%}")

    best = max(results, key=lambda r: (r[4], -r[3]))
    print()
    if best[4] >= 0.9 and best[3] == 0:
        print(f"  PARAMETER PROBLEM: sigma={best[0]} flags "
              f"{best[4]:.0%} of poisoners with {best[3]} benign false flags.")
        print("  The default of 2.0 is simply too high for this penetration.")
    elif best[4] < 0.5:
        print("  STRUCTURAL: no sigma in the swept range separates poisoners")
        print("  from benign clients. The poisoners ARE a large enough share of")
        print("  the population to set the statistics the threshold is built")
        print("  from, so lowering sigma flags benign clients before it flags")
        print("  poisoners. A mean/std rule cannot express this failure; the")
        print("  remedy is a different statistic (rank- or median-based), not a")
        print("  smaller number. Report it as a limitation, not a default.")
    else:
        print(f"  MIXED: best sigma={best[0]} reaches {best[4]:.0%} recall with")
        print(f"  {best[3]:,} benign flags. A tuning improvement exists but it")
        print("  is not clean; state both numbers if it is adopted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
