#!/usr/bin/env python3
"""
blacklist_grid.py — sweep the BLACKLIST tier offline (H.75.8)
==============================================================
`threshold_analysis.py` sweeps the VERDICT tier: it parses
`[IDS] sender=... stage1_prob=P` and asks what a different probability
threshold would have done. It contains zero references to
`CONFIRMED MALICIOUS` and cannot touch the blacklist tier at all.

More importantly the blacklist tier is NOT a threshold on a probability.
Since H.47 it is a TEMPORAL gate — three verdicts on one sender within ten
seconds — so it has three parameters, not one:

    (stage1_threshold, BLACKLIST_MIN_DETECTIONS, BLACKLIST_WINDOW_S)

This replays that gate over verdict streams already captured. No new runs are
needed: every verdict line carries a receiver, a sender, a timestamp and a
probability, and ground truth is in the sender id (`attacker_*` vs
`vehicle_*`).

WHAT IT MEASURES, AND THE TWO LIMITS THAT TRAVEL WITH THE RESULT
----------------------------------------------------------------
1. Log timestamps are 1-SECOND resolution, so a 10 s window carries up to ~10%
   quantisation error. Stated, not discovered later.
2. This replays the DECISION, not the CONSEQUENCE. In the live system a
   blacklist also suppresses later messages from that sender, so the real
   verdict stream under a different min_det would differ from the captured
   one. Every count here is therefore an UPPER BOUND on blacklist events.
   Precision is much less affected, because it is a ratio over the same
   stream.

Ground truth is exact, so precision is exact:
    TP — the blacklisted sender id starts with `attacker`
    FP — it starts with `vehicle`

Recall is NOT derivable and is never printed. Vehicles log verdicts, not a
denominator of attacker messages received-but-not-flagged.

CAPTURE THE LOGS WITH `docker compose logs -t --no-color`, NOT the CSV export.
The export labels every replica `project/vehicle`, which destroys the
per-receiver attribution the gate depends on — the same trap FINDINGS 13
records for the pinned-scenario experiment.

Usage:
    python3 benchmark/blacklist_grid.py --dir <sweep dir>
    python3 benchmark/blacklist_grid.py --log <one.log> [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

# Both verdict shapes: Stage 2 named a subtype, or the window was too short.
# Matches the SAME lines analyse_sweep.py counts as tier A, deliberately — a
# blacklist is a strict subset of the verdict stream, so a different regex here
# would silently change the denominator.
RE_NAMED = re.compile(r"\[IDS\] sender=(\S+) class='([^']*)' stage1_prob=([\d.]+)")
RE_UNKNOWN = re.compile(
    r"\[IDS\] sender=(\S+) malicious \(stage1_prob=([\d.]+)\) but window")
# `vehicle-8  | 05:47:08 ...` — the compose replica prefix IS the receiver.
RE_LINE = re.compile(r"^([A-Za-z0-9_.-]+)\s*\|\s*(\d{2}):(\d{2}):(\d{2})\b")

DEFAULT_THRESHOLDS = (0.9681, 0.99, 0.995, 0.999, 0.9995)
DEFAULT_MIN_DET = (1, 2, 3, 5)
DEFAULT_WINDOWS = (5.0, 10.0, 20.0, 30.0)


def parse(text: str) -> Tuple[List[tuple], Dict[str, int]]:
    """-> ([(receiver, sender, t_seconds, prob)], stats)"""
    out: List[tuple] = []
    stats = {"lines": 0, "verdicts": 0, "no_timestamp": 0}
    day = 0
    prev = None
    for line in text.splitlines():
        stats["lines"] += 1
        m = RE_NAMED.search(line)
        prob = None
        if m:
            sender, prob = m.group(1), float(m.group(3))
        else:
            m = RE_UNKNOWN.search(line)
            if not m:
                continue
            sender, prob = m.group(1), float(m.group(2))
        lm = RE_LINE.match(line)
        if not lm:
            stats["no_timestamp"] += 1
            continue
        receiver = lm.group(1)
        t = int(lm.group(2)) * 3600 + int(lm.group(3)) * 60 + int(lm.group(4))
        # Midnight rollover: a run that crosses 00:00 would otherwise jump
        # backwards by 86,400 s and split every window.
        if prev is not None and t + 43200 < prev:
            day += 1
        prev = t
        out.append((receiver, sender, t + day * 86400, prob))
        stats["verdicts"] += 1
    return out, stats


def replay(verdicts, thr: float, min_det: int, window_s: float) -> Dict[str, float]:
    """Re-run the H.47 gate at one (threshold, min_det, window) point."""
    hits: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    events: List[Tuple[str, str, float]] = []
    blacklisted: set = set()
    for receiver, sender, t, p in verdicts:
        if p < thr:
            continue
        key = (receiver, sender)
        if key in blacklisted:
            continue          # a sender is blacklisted once per receiver
        h = hits[key]
        h.append(t)
        # keep only the window
        while h and t - h[0] > window_s:
            h.pop(0)
        if len(h) >= min_det:
            events.append((receiver, sender, t))
            blacklisted.add(key)
    tp = sum(1 for _, s, _ in events if s.startswith("attacker"))
    fp = sum(1 for _, s, _ in events if s.startswith("vehicle"))
    n = tp + fp
    return {
        "events": n, "tp": tp, "fp": fp,
        "precision": (tp / n) if n else float("nan"),
        "distinct_senders": len({s for _, s, _ in events}),
    }


def run_file(path: Path, thresholds, min_dets, windows, receivers_hint=None):
    verdicts, stats = parse(path.read_text(encoding="utf-8", errors="replace"))
    recv = len({r for r, _, _, _ in verdicts})
    span = (max(t for _, _, t, _ in verdicts) - min(t for _, _, t, _ in verdicts)
            ) if verdicts else 0
    print("=" * 78)
    print(path.name)
    print("=" * 78)
    print(f"  {stats['verdicts']:,} verdicts over {recv} receiver(s), "
          f"span {span}s ({span/60:.1f} min)")
    if stats["no_timestamp"]:
        print(f"  !! {stats['no_timestamp']} verdict line(s) had no parseable "
              f"'<replica> | HH:MM:SS' prefix and were DROPPED. If this is most "
              f"of them the log is a CSV export, which destroys per-receiver "
              f"attribution — recapture with `docker compose logs -t --no-color`.")
    if not verdicts:
        return {}
    veh_min = max(1.0, span / 60.0) * max(1, recv)   # vehicle-minutes

    rows = {}
    print(f"\n  {'thr':>7} {'min_det':>7} {'win_s':>6} {'events':>7} {'TP':>6} "
          f"{'FP':>4} {'precision':>9} {'ev/veh-min':>11}")
    for thr in thresholds:
        for md in min_dets:
            for w in windows:
                r = replay(verdicts, thr, md, w)
                rows[f"{thr}|{md}|{w}"] = r
                print(f"  {thr:>7.4f} {md:>7d} {w:>6.0f} {r['events']:>7d} "
                      f"{r['tp']:>6d} {r['fp']:>4d} {r['precision']:>9.4f} "
                      f"{r['events']/veh_min:>11.3f}")
    return {"file": path.name, "verdicts": stats["verdicts"], "receivers": recv,
            "span_s": span, "grid": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--thresholds", type=float, nargs="*", default=list(DEFAULT_THRESHOLDS))
    ap.add_argument("--min-det", type=int, nargs="*", default=list(DEFAULT_MIN_DET))
    ap.add_argument("--windows", type=float, nargs="*", default=list(DEFAULT_WINDOWS))
    a = ap.parse_args()

    targets = []
    if a.log:
        targets.append(a.log)
    if a.dir:
        targets += sorted(a.dir.glob("*.log")) + sorted(a.dir.glob("*.log.txt"))
    if not targets:
        ap.error("pass --dir or --log")

    print("BLACKLIST-TIER GRID (H.75.8) — offline replay of the H.47 gate")
    print("  Counts are an UPPER BOUND: a live blacklist also suppresses the")
    print("  sender's later messages, which this replay cannot reproduce.")
    print("  Timestamps are 1-SECOND resolution (~10% error on a 10s window).")
    print("  Recall is NOT derivable from logs and is never shown.\n")

    report = [run_file(p, a.thresholds, a.min_det, a.windows) for p in targets]
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
