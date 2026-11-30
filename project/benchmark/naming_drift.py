#!/usr/bin/env python3
"""naming_drift.py — how subtype naming decays across a federated session.

WHY THIS EXISTS, AND WHAT IT FOUND. FINDINGS 31 originally bounded the effect
with two points — naming good at 566 rounds, collapsed at 1,114 — and called
for the threshold between them. This script was written to find it, from a log
already on disk: a single-session log carries both the round events and the
verdicts, so every verdict can be placed on the round axis by the time it was
emitted, and no new run is needed.

**There is no threshold. The curve is flat and the framing was wrong** (H.114).
Within the degraded session naming does not decay: the one class spanning three
or more buckets reads 85/100/65/100%, a class measured at rounds 336-448 and
again at 1,008-1,114 reads 97.9% then 99.0%, and a third class is already at
11% by rounds 112-224. What actually differs between a degraded run and the
frozen control is the SIZE OF THE OUTPUT SPACE — see `collapse()` below, which
is the measurement that replaced the threshold hunt. Do not read the bucket
table as a decay curve; read it alongside the collapse block.

WHAT IT MEASURES. For each verdict attributed to a running campaign, the exact
subtype and the family are scored against that campaign's class — the same
attribution rule as `analyse_sweep.analyse()`, deliberately reusing its regexes
and its `chronological()` so the two cannot drift apart. Verdicts are then
bucketed by how many aggregation rounds had completed when they were logged.

TWO THINGS IT IS NOT.

  * It is NOT a controlled experiment. A class's campaigns are not spread
    evenly across the session, so a class present only early and only late is
    comparing different campaigns as well as different round counts. The
    per-class tables print the campaign count per bucket so this is visible
    rather than hidden. Read a class as evidence only where it has campaigns in
    three or more buckets.
  * It is NOT precise to better than about a second. Round lines come from
    fl_server and verdicts from the vehicles; `chronological()` resolves to
    whole seconds (FINDINGS 30), so a verdict can be attributed to a round
    adjacent to the true one. At ~25 rounds/minute that is well under one
    round, and bucket widths here are in the hundreds.

USAGE:
    python benchmark/naming_drift.py --log <file> [--buckets 10]
    python benchmark/naming_drift.py --log <file> --class accelerationMultiplication
"""
from __future__ import annotations

import argparse
import io
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark import analyse_sweep as A          # noqa: E402
from common.class_taxonomy import ATTACK_FAMILY   # noqa: E402


def collect(text: str) -> dict:
    """One ordered pass: every attacker verdict, tagged with the round count.

    Returns the raw observations plus the axis metadata a caller needs to say
    what it is looking at. No aggregation happens here — bucketing is the
    caller's choice and must not be baked into the extraction.
    """
    text = A.chronological(text)

    active: dict[str, dict] = {}
    obs: list[dict] = []          # one entry per attributed verdict
    rounds_seen = 0               # round EVENTS, not distinct numbers (H.112.4)
    selections = 0
    last_round_no = 0
    restarts = 0
    campaign_seq = 0              # which campaign each verdict belongs to

    for line in text.splitlines():
        m = A.RE_ROUND.search(line)
        if m:
            n = int(m.group(1))
            if n < last_round_no:
                restarts += 1
            last_round_no = n
            rounds_seen += 1
            continue

        # Counted from the line that states its own outcome. The two are
        # separate lines, so they are matched separately and never paired by
        # index — H.111.2 is what index-pairing two line lists produces.
        if A.RE_KRUM_SEL.search(line):
            selections += 1
            continue

        m = A.RE_CAMPAIGN_START.search(line)
        who = cls = None
        if m:
            who, cls = m.group(1), m.group(2)
        else:
            m = A.RE_CAMPAIGN_START_NOID.search(line)
            if m:
                who, cls = A.SOLE_ATTACKER, m.group(1)
        if who is not None:
            campaign_seq += 1
            active[who] = {"class": cls, "seq": campaign_seq}
            continue

        m = A.RE_CAMPAIGN_END.search(line) or A.RE_CAMPAIGN_END_NOID.search(line)
        if m:
            who = m.group(1) if m.re is A.RE_CAMPAIGN_END else A.SOLE_ATTACKER
            if active.pop(who, None) is None and len(active) == 1:
                active.pop(next(iter(active)))
            continue

        named = A.RE_V_NAMED.search(line)
        unknown = None if named else A.RE_V_UNKNOWN.search(line)
        if not named and not unknown:
            continue
        sender = (named or unknown).group(1)
        if not sender.startswith("attacker"):
            continue                      # a false positive names no campaign
        cur = active.get(sender)
        if cur is None and len(active) == 1 and A.SOLE_ATTACKER in active:
            cur = active[A.SOLE_ATTACKER]
        if cur is None:
            continue                      # between campaigns — no ground truth

        pred = named.group(2) if named else "unknown"
        fam_m = A.RE_V_FAMILY.search(line) if named else None
        true_fam = ATTACK_FAMILY.get(cur["class"])
        obs.append({
            "rounds": rounds_seen,
            "true": cur["class"],
            "pred": pred,
            "seq": cur["seq"],
            "exact": pred == cur["class"],
            # family is scored only where the vehicle LOGGED one, so the
            # denominators of the two columns are stated separately below
            # rather than silently shared.
            "fam_logged": fam_m is not None,
            "fam_ok": bool(fam_m and true_fam and fam_m.group(1) == true_fam),
        })

    return {"obs": obs, "rounds_seen": rounds_seen, "max_round": last_round_no,
            "selections": selections, "session_restarts": restarts}


def bucketise(obs: list[dict], rounds_seen: int, n_buckets: int) -> list[dict]:
    """Equal-width buckets on the ROUND axis, not on verdict count.

    Equal-width-in-rounds is the axis the question is about. Equal-count
    buckets would compress exactly the region where verdicts are dense, which
    is where a threshold would have to be read off.
    """
    width = max(1, -(-rounds_seen // n_buckets)) if rounds_seen else 1
    out = [{"lo": i * width, "hi": min((i + 1) * width, rounds_seen),
            "n": 0, "exact": 0, "fam_n": 0, "fam_ok": 0,
            "classes": {}, "campaigns": set()} for i in range(n_buckets)]
    pre = {"lo": None, "hi": None, "n": 0, "exact": 0, "fam_n": 0, "fam_ok": 0,
           "classes": {}, "campaigns": set()}
    for o in obs:
        i = min(o["rounds"] // width, n_buckets - 1) if width else 0
        b = pre if o["rounds"] == 0 else out[i]
        b["n"] += 1
        b["exact"] += o["exact"]
        b["fam_n"] += o["fam_logged"]
        b["fam_ok"] += o["fam_ok"]
        b["campaigns"].add(o["seq"])
        c = b["classes"].setdefault(o["true"],
                                    {"n": 0, "exact": 0, "fam_n": 0,
                                     "fam_ok": 0, "campaigns": set(),
                                     "named": {}})
        c["n"] += 1
        c["exact"] += o["exact"]
        c["fam_n"] += o["fam_logged"]
        c["fam_ok"] += o["fam_ok"]
        c["campaigns"].add(o["seq"])
        c["named"][o["pred"]] = c["named"].get(o["pred"], 0) + 1
    return ([pre] if pre["n"] else []) + out


def _pct(num: int, den: int) -> str:
    return f"{num / den * 100:5.1f}%" if den else "    -"


def _effective_classes(counter: dict) -> float:
    """exp(Shannon entropy) — how many classes the distribution BEHAVES like.

    A raw distinct count is the wrong instrument: one stray verdict into a
    class counts the same as a third of the traffic. The exponential of the
    entropy weights by mass, so a run that emits fifteen labels but puts 95% of
    them into four still reports about four.
    """
    total = sum(counter.values())
    if not total:
        return 0.0
    h = -sum((v / total) * math.log(v / total) for v in counter.values() if v)
    return math.exp(h)


def collapse(obs: list[dict]) -> dict:
    """Output-space collapse, NORMALISED by the class mix actually presented.

    The bare number of labels a run emits is not comparable between runs: two
    runs with different attack mixes have different ceilings. Dividing the
    effective count of PREDICTED classes by the effective count of TRUE classes
    removes that. 1.0 means the classifier's output is as varied as the traffic
    it was shown; 0.5 means it is answering with half the vocabulary.
    """
    pred = {}
    true = {}
    for o in obs:
        pred[o["pred"]] = pred.get(o["pred"], 0) + 1
        true[o["true"]] = true.get(o["true"], 0) + 1
    n = sum(pred.values()) or 1
    top4 = sum(sorted(pred.values(), reverse=True)[:4]) / n
    ep, et = _effective_classes(pred), _effective_classes(true)
    return {"pred": pred, "true": true, "eff_pred": ep, "eff_true": et,
            "ratio": (ep / et) if et else None, "top4_share": top4,
            "distinct_pred": len(pred), "distinct_true": len(true)}


def report(res: dict, buckets: list[dict], min_verdicts: int,
           only: list[str] | None) -> None:
    print("=" * 74)
    print("naming vs federated session length")
    print("=" * 74)
    print(f"  round events      {res['rounds_seen']:,}"
          f"   (max round number {res['max_round']:,})")
    print(f"  Krum selections   {res['selections']:,}"
          f"   <- the number of times the global model actually changed")
    print(f"  attributed verds  {len(res['obs']):,}")
    if res["session_restarts"]:
        print(f"  !! {res['session_restarts']} session restart(s): the axis is "
              f"CUMULATIVE round events, not the server's round number.")
        print(f"     A restart reloads from checkpoint, so cumulative is the "
              f"right axis — but say so when quoting.")
    if not res["obs"]:
        print("  no attributed verdicts — nothing to plot.")
        return

    # ── output-space collapse, the run-level summary ────────────────────────
    col = collapse(res["obs"])
    print()
    print(f"  output-space collapse (whole run, normalised by the class mix)")
    print(f"      true classes presented   {col['distinct_true']:>3}"
          f"   effective {col['eff_true']:5.2f}")
    print(f"      distinct labels emitted  {col['distinct_pred']:>3}"
          f"   effective {col['eff_pred']:5.2f}")
    print(f"      ratio  {col['ratio']:.2f}"
          f"   <- 1.0 = output as varied as the traffic shown")
    print(f"      top-4 labels take {col['top4_share']:.1%} of all verdicts")
    absorbers = sorted(col["pred"].items(), key=lambda kv: -kv[1])[:4]
    n = sum(col["pred"].values()) or 1
    print(f"      most-emitted: "
          + ", ".join(f"{k} {v / n:.0%}" for k, v in absorbers))

    print()
    print(f"  {'rounds':>14}{'verds':>8}{'exact':>8}{'family':>8}"
          f"{'camps':>7}  classes")
    for b in buckets:
        rng = "pre-FL" if b["lo"] is None else f"{b['lo']:,}-{b['hi']:,}"
        if not b["n"]:
            continue
        print(f"  {rng:>14}{b['n']:>8,}{_pct(b['exact'], b['n']):>8}"
              f"{_pct(b['fam_ok'], b['fam_n']):>8}{len(b['campaigns']):>7}"
              f"  {len(b['classes'])}")

    # ── per class, which is the only level a threshold can be read from ─────
    classes = sorted({c for b in buckets for c in b["classes"]})
    if only:
        classes = [c for c in classes if c in only]
    for cls in classes:
        rows = [(b, b["classes"][cls]) for b in buckets if cls in b["classes"]]
        total = sum(c["n"] for _, c in rows)
        if total < min_verdicts:
            continue
        spread = len(rows)
        print()
        print(f"  {cls}   ({total:,} verdicts across {spread} bucket(s))")
        if spread < 3:
            print(f"      NOT evidence of a trend: this class appears in "
                  f"{spread} bucket(s). Campaign placement, not round count, "
                  f"could explain any difference.")
        print(f"      {'rounds':>12}{'verds':>8}{'exact':>8}{'family':>8}"
              f"{'camps':>7}  most common name")
        for b, c in rows:
            rng = "pre-FL" if b["lo"] is None else f"{b['lo']:,}-{b['hi']:,}"
            top = max(c["named"].items(), key=lambda kv: kv[1])
            print(f"      {rng:>12}{c['n']:>8,}{_pct(c['exact'], c['n']):>8}"
                  f"{_pct(c['fam_ok'], c['fam_n']):>8}"
                  f"{len(c['campaigns']):>7}  {top[0]} "
                  f"{top[1] / c['n'] * 100:.0f}%")
        # The one number this script exists to produce.
        crossed = None
        for b, c in rows:
            if c["n"] >= 20 and c["exact"] / c["n"] < 0.5:
                crossed = b
                break
        if crossed is not None and spread >= 3:
            lo = "pre-FL" if crossed["lo"] is None else f"{crossed['lo']:,}"
            print(f"      -> first bucket below 50% exact starts at round {lo}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", required=True, help="a docker compose log capture")
    ap.add_argument("--buckets", type=int, default=10)
    ap.add_argument("--min-verdicts", type=int, default=50,
                    help="skip classes with fewer verdicts than this")
    ap.add_argument("--class", dest="cls", action="append",
                    help="restrict the per-class tables (repeatable)")
    a = ap.parse_args()

    text = io.open(a.log, encoding="utf-8", errors="replace").read()
    res = collect(text)
    buckets = bucketise(res["obs"], res["rounds_seen"], a.buckets)
    report(res, buckets, a.min_verdicts, a.cls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
