#!/usr/bin/env python3
"""
threshold_analysis.py — Stage 1 operating-point analysis from real run logs
============================================================================
Two jobs:

  1. PREDICT — from one run's `stage1_prob` distribution, derive the
     precision/recall trade-off for any candidate threshold. This is what
     produced the 0.995 recommendation.
  2. VALIDATE — compare two runs at different thresholds and check the
     prediction held.

Both operate on real Docker logs. Ground truth is the container role encoded
in the sender id (`attacker_*` vs `vehicle_*`), so TP/FP are exact rather
than inferred.

WHY RATES, NOT COUNTS. Runs differ in length, so raw counts are not
comparable. Everything below is per-minute. Comparing a 9-minute run's counts
against a 13-minute run's would have made the threshold look far better than
it is.

Run:
    python3 benchmark/threshold_analysis.py --predict <log.csv>
    python3 benchmark/threshold_analysis.py --compare <baseline.csv> <new.csv>
    python3 benchmark/threshold_analysis.py --predict <log> --json out.json
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
from pathlib import Path

# `[IDS] sender=X ... stage1_prob=P` — emitted for every malicious verdict,
# in both the named-subtype and short-window forms.
RE_PROB = re.compile(r"\[IDS\] sender=(\S+).*?stage1_prob=([0-9.]+)")
RE_VERDICT = re.compile(r"\[IDS\] sender=(\S+) ")
RE_THRESH = re.compile(r"calibrated threshold: ([0-9.]+)")
# H.33: `[Campaign] Starting ...` is the per-campaign line — one per campaign,
# so a 9-campaign run yields 9 matches. The previous regex read
# `[AttackerReplay:...] replaying REAL '...'`, which the GENERATOR logs when it
# loads a source subset, not when a campaign starts: measured 1 match against
# 9 campaigns on run1_v9, so the run was labelled with a single class and the
# --compare guard could not see a class-mix mismatch at all.
RE_ATTACK = re.compile(r"\[Campaign\] Starting REAL '([^']+)' replay")

DEFAULT_GRID = (0.9635, 0.99, 0.995, 0.999, 0.9995)


def _rows(path: Path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for r in csv.reader(fh):
            if len(r) >= 3:
                yield r


def load(path: Path) -> dict:
    """Extract everything needed for threshold analysis from one run log."""
    tp_probs, fp_probs = [], []
    tp_n = fp_n = 0
    t0 = t1 = None
    threshold = None
    attacks: list[str] = []

    for r in _rows(path):
        try:
            t = datetime.datetime.fromisoformat(r[0].replace("Z", "+00:00"))
            t0 = t0 or t
            t1 = t
        except ValueError:
            pass
        line = r[2]

        if threshold is None:
            m = RE_THRESH.search(line)
            if m:
                threshold = float(m.group(1))
        # H.33: collect EVERY campaign, not just the first. Before H.26 the
        # attacker ran one campaign per container lifetime so a single label
        # was correct; it now cycles, and reporting one class of nine both
        # mislabels the run and — worse — lets the --compare guard below pass
        # two runs as "like-for-like" when only their FIRST campaigns matched.
        m = RE_ATTACK.search(line)
        if m and m.group(1) not in attacks:
            attacks.append(m.group(1))

        m = RE_VERDICT.search(line)
        if m:
            if m.group(1).startswith("attacker"):
                tp_n += 1
            else:
                fp_n += 1
        m = RE_PROB.search(line)
        if m:
            (tp_probs if m.group(1).startswith("attacker") else fp_probs).append(
                float(m.group(2)))

    minutes = (t1 - t0).total_seconds() / 60 if t0 and t1 else 0.0
    return {
        # `attack` stays a single display string for continuity with earlier
        # reports; `attacks` is the real ground truth and is what comparisons
        # must use.
        "log": path.name, "threshold": threshold,
        "attack": ", ".join(attacks) if attacks else None,
        "attacks": attacks, "n_campaign_classes": len(attacks),
        "minutes": round(minutes, 2),
        "tp": tp_n, "fp": fp_n,
        "precision": tp_n / (tp_n + fp_n) if (tp_n + fp_n) else None,
        "tp_per_min": tp_n / minutes if minutes else None,
        "fp_per_min": fp_n / minutes if minutes else None,
        "tp_probs": tp_probs, "fp_probs": fp_probs,
    }


def predict(d: dict, grid=DEFAULT_GRID) -> list:
    """What WOULD each threshold have kept, given this run's probabilities?"""
    tp, fp = d["tp_probs"], d["fp_probs"]
    if not tp or not fp:
        return []
    out = []
    for t in grid:
        kt = sum(1 for p in tp if p >= t)
        kf = sum(1 for p in fp if p >= t)
        out.append({
            "threshold": t,
            "tp_kept": kt / len(tp),
            "fp_kept": kf / len(fp),
            "precision": kt / (kt + kf) if (kt + kf) else None,
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--predict", type=Path)
    ap.add_argument("--compare", type=Path, nargs=2, metavar=("BASELINE", "NEW"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    if not args.predict and not args.compare:
        ap.error("pass --predict or --compare")

    report = {}

    if args.predict:
        d = load(args.predict)
        print("=" * 74)
        print(f"PREDICT — {d['log']}")
        print("=" * 74)
        print(f"  threshold in force : {d['threshold']}")
        print(f"  attack replayed    : {d['attack']}")
        print(f"  duration           : {d['minutes']:.1f} min")
        print(f"  verdicts           : TP {d['tp']} / FP {d['fp']}  "
              f"precision {d['precision']:.4f}")
        if d["tp_probs"] and d["fp_probs"]:
            tpp, fpp = sorted(d["tp_probs"]), sorted(d["fp_probs"])
            print(f"\n  stage1_prob separation (this is what makes the trade-off work):")
            print(f"    attacker median {tpp[len(tpp)//2]:.4f}  min {tpp[0]:.4f}")
            print(f"    benign   median {fpp[len(fpp)//2]:.4f}  min {fpp[0]:.4f}")
            rows = predict(d)
            print(f"\n  {'threshold':<12}{'TP kept':>10}{'FP kept':>10}{'precision':>12}")
            for r in rows:
                mark = "  <- in force" if d["threshold"] and abs(
                    r["threshold"] - d["threshold"]) < 1e-6 else ""
                print(f"  {r['threshold']:<12}{r['tp_kept']*100:9.1f}%"
                      f"{r['fp_kept']*100:9.1f}%{r['precision']:12.3f}{mark}")
            report["predict"] = {"run": {k: v for k, v in d.items()
                                         if not k.endswith("_probs")},
                                 "grid": rows}
        else:
            print("\n  no stage1_prob values found — cannot build the curve")

    if args.compare:
        b, n = load(args.compare[0]), load(args.compare[1])
        print("\n" + "=" * 74)
        print("VALIDATE — prediction vs measurement")
        print("=" * 74)
        for lbl, d in (("baseline", b), ("new", n)):
            print(f"  {lbl:<9} thr={d['threshold']}  attack={d['attack']}  "
                  f"{d['minutes']:.1f}min  TP {d['tp']} FP {d['fp']}  "
                  f"prec {d['precision']:.4f}")

        # Compare the SETS, not a single label (H.33). Two runs whose first
        # campaigns happen to match can still replay entirely different mixes,
        # and TP volume — hence precision — depends heavily on which classes
        # were drawn.
        bs, ns = set(b.get("attacks") or []), set(n.get("attacks") or [])
        if bs != ns:
            only_b, only_n = sorted(bs - ns), sorted(ns - bs)
            print("\n  WARNING: different attack classes replayed — the "
                  "comparison is NOT like-for-like, and TP retention and "
                  "precision in particular are not meaningful.")
            if only_b:
                print(f"    only in baseline: {', '.join(only_b)}")
            if only_n:
                print(f"    only in new:      {', '.join(only_n)}")
            print(f"    shared:           {', '.join(sorted(bs & ns)) or '(none)'}")
            print("    Pin ATTACK_MODE on both runs for a controlled comparison.")

        print(f"\n  Per-minute (runs differ in length, so counts are not comparable):")
        print(f"    FP  {b['fp_per_min']:6.1f}/min -> {n['fp_per_min']:6.1f}/min"
              f"   = {n['fp_per_min']/b['fp_per_min']*100:5.1f}% kept")
        print(f"    TP  {b['tp_per_min']:6.1f}/min -> {n['tp_per_min']:6.1f}/min"
              f"   = {n['tp_per_min']/b['tp_per_min']*100:5.1f}% kept")
        print(f"    precision {b['precision']:.3f} -> {n['precision']:.3f}")

        pred = {r["threshold"]: r for r in predict(b)}
        if n["threshold"] in pred:
            p = pred[n["threshold"]]
            print(f"\n  Predicted from the baseline's distribution at "
                  f"thr={n['threshold']}:")
            print(f"    FP kept   predicted {p['fp_kept']*100:5.1f}%   "
                  f"measured {n['fp_per_min']/b['fp_per_min']*100:5.1f}%")
            print(f"    TP kept   predicted {p['tp_kept']*100:5.1f}%   "
                  f"measured {n['tp_per_min']/b['tp_per_min']*100:5.1f}%")
            print(f"    precision predicted {p['precision']:.3f}   "
                  f"measured {n['precision']:.3f}")
            print("\n  NOTE on TP retention: messages dropped before reaching the")
            print("  IDS (e.g. replay-window rejections under CPU starvation)")
            print("  cannot become true positives either, so a measured TP-kept")
            print("  BELOW prediction is a lower bound, not necessarily a worse")
            print("  threshold. Check the run's REPLAY/SKEW count before"),
            print("  concluding the prediction failed.")
        report["compare"] = {
            "baseline": {k: v for k, v in b.items() if not k.endswith("_probs")},
            "new": {k: v for k, v in n.items() if not k.endswith("_probs")},
        }

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ── Figure generation ───────────────────────────────────────────────────────
def make_figure(runs: list, out: Path, theme: str = "light"):
    """Two panels: the stage1_prob separation that makes the trade-off
    possible, and the resulting precision/FP curve. Both from real run data —
    nothing here is synthetic."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    # H.101: share make_figures' theme so fig3 matches the other 18 in both
    # light and dark. Without this it was the one figure with no dark variant,
    # which is a gap a reader only discovers mid-talk.
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    import make_figures as _MF
    from make_figures import apply_theme
    apply_theme(theme)
    OURS_C, THIRD_C = _MF.OURS_C, _MF.THIRD_C
    BAD_C, WARN_C = _MF.BAD_C, _MF.WARN_C
    INK, INK2, MUTED = _MF.INK, _MF.INK2, _MF.MUTED
    SERIES = [OURS_C, THIRD_C]
    ALERT = [BAD_C, WARN_C]

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    import re as _re

    def _label(d):
        m = _re.search(r"(\d+)_vehicle", d["log"])
        return f"{m.group(1)} veh, {d['attack']}" if m else str(d["attack"])

    ax = axes[0]
    # DENSITY, not counts. The FP population is 10-60x smaller than the TP one
    # (45 vs 589, and 6 vs 397), so on a count axis it renders as an invisible
    # smear against the attacker histogram. Density makes the SHAPES
    # comparable, which is the thing being shown. FP drawn as a step outline so
    # it stays legible where the two overlap.
    for i, d in enumerate(runs):
        if not d["tp_probs"] or not d["fp_probs"]:
            continue
        lbl = _label(d)
        ax.hist(d["tp_probs"], bins=40, alpha=0.45, density=True,
                label=f"attacker — {lbl} (n={len(d['tp_probs'])})",
                color=SERIES[i % 2])
        ax.hist(d["fp_probs"], bins=40, density=True, histtype="step", lw=2,
                label=f"benign FP — {lbl} (n={len(d['fp_probs'])})",
                color=ALERT[i % 2])
    ax.set_xlabel("Stage 1 probability")
    ax.set_ylabel("density")
    ax.set_title("Attacker vs benign separation at thr=0.995\n"
                 "(the overlap is why raising further gives diminishing returns)")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.35, linestyle=":", color=_MF.GRID_C)

    ax = axes[1]
    for i, d in enumerate(runs):
        rows = predict(d, grid=np.linspace(0.9950, 0.99995, 40))
        if not rows:
            continue
        lbl = _label(d)
        ax.plot([r["fp_kept"] * 100 for r in rows],
                [r["tp_kept"] * 100 for r in rows],
                marker="o", ms=3, label=lbl, color=SERIES[i % 2])
    ax.set_xlabel("false positives retained (%)")
    ax.set_ylabel("true positives retained (%)")
    ax.set_title("Trade-off above the 0.995 operating point\n"
                 "(down-left = stricter threshold)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.35, linestyle=":", color=_MF.GRID_C)

    fig.suptitle("Stage 1 operating point — measured on live Docker traffic, "
                 "threshold 0.995 in force", fontsize=12.5, color=INK)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=170)
    plt.close(fig)
    print(f"wrote {out}")
