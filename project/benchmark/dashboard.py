#!/usr/bin/env python3
"""
dashboard.py — static run report generator (FINDINGS 14.1 option C, part A)
============================================================================
Point it at a finished run's log, get one self-contained HTML page.

    python3 benchmark/dashboard.py --log fullsweep/cell_10v_025p.log
    python3 benchmark/dashboard.py --dir fullsweep/sweep_h75_baseline -o report.html

WHY OPTION C. Reading interleaved container logs is not practical: a 6-vehicle
20-minute run emits tens of thousands of lines from seven containers into one
stream. Option C is "static generator first, live view later" — the parsing and
layout are ~80% of the live view's work, and the static page alone produces the
figures the write-up needs, reproducibly and without live infrastructure.

ONE PARSER, NOT TWO. Everything numeric comes from `analyse_sweep.analyse()`,
which is the parser the sweep already trusts. A dashboard with its own regexes
would be a second source of truth for the same numbers, and this project has
recorded fourteen instances of "two copies, the wrong one silently wins". If a
number is wrong here it is wrong in the sweep report too, which is the correct
failure mode.

THE MAP PANEL — the M1/M2 HYBRID (FINDINGS 14.2.3)
--------------------------------------------------
M1 pinned the scenario so nothing cross-map could be superimposed. M2 drew one
mini-map per scenario so superposition was structurally impossible. Since H.57
pinned `REPLAY_SCENARIO` to highway_7 by default, M1's protection is already in
force for every run and M2's advantage — working on unpinned `all` runs — has
no runs left to apply to. They converge on the same picture.

What is built here is M2's RULE on M1's data: a vehicle is only ever drawn on
its own scenario's canvas, and that canvas is usually the only one because the
fleet is pinned. The guarantee survives if someone runs `REPLAY_SCENARIO=all`
again — the page degrades into genuine small multiples instead of silently
producing the plausible-but-false single frame that §14.2.1 identified as the
worst outcome, because it looks right.

Two properties of the replay make an honest panel possible, and both are used:

  * position travels INSIDE the message (real recorded UTM), so no dataset join
    is needed for the geometry — though the trajectory here is read from the
    dataset, because the logs carry verdicts and not coordinates;
  * `sendTime_ns` is TRUE SIMULATION TIME, not wall clock, so ordering on it is
    phase-correct.

LAP 0 ONLY. A replayed trajectory loops, and `sendTime_ns` keeps climbing into
time the sender never existed in. Drawing past the first lap would show a
vehicle teleporting back to its start — the H.55 artefact, rendered. One lap is
70-306 s of true trajectory on the senders this fleet draws, which is more than
a demo needs.

The map panel is OPTIONAL: it needs the dataset, and the page says so plainly
when it is absent rather than omitting the section silently.

Owner: benchmark
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

import analyse_sweep as A  # noqa: E402  — THE parser; see module docstring

# Which sender each container replayed, and from where. Both generators log a
# line of this shape at startup, and the attacker logs another on every
# campaign switch — so an attacker contributes several (subset, sender) pairs
# over a run and all of them belong on the map.
RE_BENIGN_REPLAY = re.compile(
    r"\[ReplayGenerator:(\S+?)\] replaying (\S+?)/(\S+?)/(\S+?) "
    r"sender='([^']+)' \((\d+) real messages")
RE_ATTACK_REPLAY = re.compile(
    r"\[AttackerReplay:(\S+?)\] replaying REAL '([^']+)' traffic from "
    r"(\S+?)/(\S+?)/(\S+?) sender='([^']+)' \((\d+) real")
RE_ATTACK_SWITCH = re.compile(
    r"\[AttackerReplay:(\S+?)\] campaign switched to REAL '([^']+)' "
    r"\(sender='([^']+)', (\d+) messages\)")
# H.79 — a Sybil attacker has no single sender to draw.
RE_SYBIL = re.compile(r"\[AttackerReplay:(\S+?)\] MULTI-IDENTITY SYBIL is ON")


class Trace:
    __slots__ = ("container", "scenario", "split", "subset", "sender",
                 "n_messages", "role", "attack_class", "points")

    def __init__(self, container, scenario, split, subset, sender, n, role,
                 attack_class=None):
        self.container = container
        self.scenario = scenario
        self.split = split
        self.subset = subset
        self.sender = sender
        self.n_messages = n
        self.role = role
        self.attack_class = attack_class
        self.points: List[Tuple[float, float]] = []


def collect_traces(text: str) -> Tuple[List[Trace], List[str]]:
    """Every (container, scenario, subset, sender) the log reports."""
    traces: List[Trace] = []
    sybil_containers: List[str] = []
    # An attacker's campaign switch names the sender but not the subset, so
    # carry the scenario forward from that container's startup line.
    ctx: Dict[str, Tuple[str, str]] = {}

    for m in RE_BENIGN_REPLAY.finditer(text):
        c, scen, split, subset, sender, n = m.groups()
        ctx[c] = (scen, split)
        traces.append(Trace(c, scen, split, subset, sender, int(n), "benign"))
    for m in RE_ATTACK_REPLAY.finditer(text):
        c, cls, scen, split, subset, sender, n = m.groups()
        ctx[c] = (scen, split)
        traces.append(Trace(c, scen, split, subset, sender, int(n),
                            "attacker", cls))
    for m in RE_ATTACK_SWITCH.finditer(text):
        c, cls, sender, n = m.groups()
        scen, split = ctx.get(c, (None, None))
        if scen is None:
            continue
        traces.append(Trace(c, scen, split, f"{scen}_{cls}", sender, int(n),
                            "attacker", cls))
    sybil_containers = sorted({m.group(1) for m in RE_SYBIL.finditer(text)})

    # One container may replay the same sender twice across campaigns.
    seen = set()
    uniq = []
    for t in traces:
        k = (t.container, t.subset, t.sender)
        if k not in seen:
            seen.add(k)
            uniq.append(t)
    return uniq, sybil_containers


def load_points(traces: List[Trace]) -> Optional[str]:
    """Fill each trace's lap-0 positions from the dataset.

    Returns None on success, or a human-readable reason the map is unavailable.
    The reason is SHOWN on the page: a silently missing panel would read as
    "the run had no geometry", which is a different and wrong statement.
    """
    try:
        from common.replay_source import dataset_root
        import pyarrow.dataset as pads
    except Exception as e:                                   # pragma: no cover
        return f"pyarrow/replay_source unavailable ({e})"

    try:
        root = dataset_root()
    except Exception as e:
        return f"dataset root not resolvable ({e})"
    if not Path(root).exists():
        return (f"dataset not present at {root} — the map panel needs the "
                f"parquet trajectories; every other panel is unaffected")

    by_scen: Dict[str, List[Trace]] = {}
    for t in traces:
        by_scen.setdefault((t.scenario, t.split), []).append(t)

    for (scen, split), group in by_scen.items():
        split_dir = Path(root) / scen / split
        files = sorted(split_dir.glob("*.parquet"))
        if not files:
            continue
        dset = pads.dataset([str(f) for f in files], format="parquet")
        for t in group:
            try:
                tb = dset.to_table(
                    columns=["sender_pos_x", "sender_pos_y", "messageID",
                             "rcvTime_ns"],
                    filter=((pads.field("subset") == t.subset) &
                            (pads.field("sender_id") == t.sender)))
                df = (tb.to_pandas()
                        .drop_duplicates(subset=["messageID"])
                        .sort_values("rcvTime_ns"))
                # LAP 0 ONLY — see the module docstring.
                df = df.head(t.n_messages)
                t.points = list(zip(df["sender_pos_x"].tolist(),
                                    df["sender_pos_y"].tolist()))
            except Exception:
                t.points = []
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Rendering
# ─────────────────────────────────────────────────────────────────────────────
_PALETTE = ["#2f7ed8", "#8bbc21", "#910000", "#1aadce", "#492970",
            "#f28f43", "#77a1e5", "#c42525", "#a6c96a", "#4572a7"]


def _svg_scenario(scen: str, traces: List[Trace], w=520, h=380) -> str:
    pts = [p for t in traces for p in t.points]
    if not pts:
        return (f"<p class='muted'>No trajectory rows found for {html.escape(scen)}.</p>")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    dx, dy = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    pad = 24

    def X(x):
        return pad + (x - x0) / dx * (w - 2 * pad)

    def Y(y):
        # UTM northing increases upward; SVG y increases downward.
        return h - pad - (y - y0) / dy * (h - 2 * pad)

    out = [f"<svg viewBox='0 0 {w} {h}' class='map' role='img' "
           f"aria-label='trajectories on {html.escape(scen)}'>"]
    out.append(f"<rect x='0' y='0' width='{w}' height='{h}' class='mapbg'/>")
    for i, t in enumerate(traces):
        if not t.points:
            continue
        col = _PALETTE[i % len(_PALETTE)]
        d = " ".join(f"{'M' if j == 0 else 'L'}{X(x):.1f},{Y(y):.1f}"
                     for j, (x, y) in enumerate(t.points))
        dash = "" if t.role == "benign" else " stroke-dasharray='5 3'"
        out.append(f"<path d='{d}' fill='none' stroke='{col}' "
                   f"stroke-width='2'{dash}/>")
        sx, sy = t.points[0]
        ex, ey = t.points[-1]
        out.append(f"<circle cx='{X(sx):.1f}' cy='{Y(sy):.1f}' r='3.5' fill='{col}'/>")
        out.append(f"<rect x='{X(ex)-3:.1f}' y='{Y(ey)-3:.1f}' width='6' "
                   f"height='6' fill='{col}'/>")
    out.append(f"<text x='{pad}' y='{h-6}' class='axis'>"
               f"{x1-x0:.0f} m E-W · {y1-y0:.0f} m N-S</text>")
    out.append("</svg>")
    return "".join(out)


def _tbl(rows, headers) -> str:
    th = "".join(f"<th>{html.escape(str(x))}</th>" for x in headers)
    tr = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>"
                                  for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _fmt(v, nd=4):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def render(res: dict, traces: List[Trace], map_reason: Optional[str],
           sybil_containers: List[str], title: str, sources: List[str]) -> str:
    v = res.get("verdict", {})
    b = res.get("blacklist", {})

    # ── banners: FATAL and WARNING must be impossible to scroll past ────────
    banners = []
    if res.get("FATAL"):
        banners.append(f"<div class='banner fatal'><b>VOID RUN</b><br>"
                       f"{html.escape(res['FATAL'])}</div>")
    if res.get("WARNING"):
        banners.append(f"<div class='banner warn'><b>WARNING</b><br>"
                       f"{html.escape(res['WARNING'])}</div>")
    if res.get("krum_note"):
        banners.append(f"<div class='banner note'><b>Krum note</b><br>"
                       f"{html.escape(res['krum_note'])}</div>")

    # ── overview ────────────────────────────────────────────────────────────
    kv = [
        ("Verdicts", v.get("total", 0)),
        ("True positives", v.get("true_positives", 0)),
        ("False positives", v.get("false_positives", 0)),
        ("Verdict precision", _fmt(v.get("precision"))),
        ("Blacklist precision", _fmt(b.get("precision"))),
        ("Receivers", res.get("receivers")),
        ("Attackers", res.get("n_attackers")),
        ("Campaigns", f"{res.get('campaigns_complete')}/{res.get('campaigns_total')} complete"),
        ("Replay discards", res.get("replay_discards")),
        ("Krum rounds", res.get("krum_rounds_total")),
        ("Krum validity", _fmt(res.get("krum_valid_fraction"))),
        ("Crypto symmetric", res.get("crypto_symmetric")),
    ]
    cards = "".join(
        f"<div class='card'><div class='k'>{html.escape(str(k))}</div>"
        f"<div class='v'>{html.escape(str(val))}</div></div>" for k, val in kv)

    # RECALL IS NOT DERIVABLE FROM LOGS. Stating it as a blank cell would read
    # as zero; it gets a sentence instead.
    recall_note = (
        "<p class='muted'>Runtime <b>recall</b> is not derivable from a log: "
        "vehicles record verdicts, not a denominator of attacker messages "
        "received-but-not-flagged. Use Stage 1's offline Test recall (0.7252) "
        "and say which one you are quoting.</p>")

    # ── IDS tab ─────────────────────────────────────────────────────────────
    pcd = res.get("per_class_detection", {})
    ids_rows = []
    for cls, d in sorted(pcd.items()):
        sent = d.get("messages_sent", 0)
        det = d.get("detected", 0)
        ids_rows.append([
            cls, d.get("campaigns", 0), sent, det,
            f"{det/sent:.1%}" if sent else "n/a",
            d.get("named_correct", "-"),
            _fmt(d.get("naming_accuracy"), 3),
            _fmt(d.get("family_accuracy"), 3),
        ])
    ids_tbl = _tbl(ids_rows, ["class", "campaigns", "sent", "detected",
                              "detection rate", "named correct",
                              "exact naming", "family"])

    fp_senders = v.get("false_positive_senders", {})
    fp_tbl = (_tbl([[s, n] for s, n in fp_senders.items()], ["sender", "FPs"])
              if fp_senders else "<p class='muted'>No false positives.</p>")

    rx = res.get("rx_profile", {})
    rx_tbl = _tbl(
        [[k, d.get("windows"), d.get("messages"), d.get("discards"),
          _fmt(d.get("mean_throughput_per_s"), 2), _fmt(d.get("mean_busy"), 3)]
         for k, d in sorted(rx.items())],
        ["receiver", "windows", "messages", "discards", "msg/s", "busy"]
    ) if rx else "<p class='muted'>No receive-path profile lines.</p>"

    # ── FL tab ──────────────────────────────────────────────────────────────
    fl_rows = [
        ["rounds seen", res.get("fl_rounds_seen")],
        ["max round", res.get("fl_max_round")],
        ["Krum selections", res.get("krum_selections")],
        ["valid", res.get("krum_rounds_total", 0) - res.get("krum_degenerate_rounds", 0)
            - res.get("krum_tied_rounds", 0) - res.get("krum_vacuous_rounds", 0)],
        ["degenerate", res.get("krum_degenerate_rounds")],
        ["tied", res.get("krum_tied_rounds")],
        ["vacuous", res.get("krum_vacuous_rounds")],
        ["rounds with empty-buffer clients", res.get("rounds_with_empty_buffer_clients")],
        ["clients excluded (empty buffer)", res.get("clients_excluded_empty_buffer")],
    ]
    fl_tbl = _tbl(fl_rows, ["metric", "value"])
    fl_note = (
        "<p class='muted'>A cell below Krum's client floor (<code>n &gt; "
        "KRUM_F+2</code>) starts <b>no rounds</b>. That is the floor working, "
        "not a 0% validity result, and must never be reported as one.</p>")

    # ── crypto tab ──────────────────────────────────────────────────────────
    crypto_tbl = _tbl([
        ["escalations", res.get("crypto_escalations")],
        ["reverts", res.get("crypto_reverts")],
        ["symmetric", res.get("crypto_symmetric")],
    ], ["metric", "value"])

    # ── map tab: the M1/M2 hybrid ───────────────────────────────────────────
    by_scen: Dict[str, List[Trace]] = {}
    for t in traces:
        by_scen.setdefault(t.scenario, []).append(t)

    if map_reason:
        map_body = (f"<div class='banner warn'><b>Map unavailable</b><br>"
                    f"{html.escape(map_reason)}</div>")
    elif not by_scen:
        map_body = "<p class='muted'>No replay lines found in this log.</p>"
    else:
        panels = []
        for scen in sorted(by_scen):
            group = by_scen[scen]
            legend = "".join(
                f"<li><span class='sw' style='background:{_PALETTE[i % len(_PALETTE)]}'></span>"
                f"{html.escape(t.container)} — {html.escape(t.sender)}"
                f"{'' if t.role == 'benign' else ' · ' + html.escape(t.attack_class or 'attack')}"
                f" <span class='muted'>({t.n_messages} msg)</span></li>"
                for i, t in enumerate(group))
            panels.append(
                f"<div class='panel'><h3>{html.escape(scen)}</h3>"
                f"{_svg_scenario(scen, group)}<ul class='legend'>{legend}</ul></div>")
        multi = len(by_scen) > 1
        contract = (
            "<div class='banner note'><b>Fidelity contract — M1/M2 hybrid.</b> "
            "A vehicle is drawn only on its own scenario's canvas. "
            + ("<b>This run spans more than one scenario</b>, so the panels are "
               "genuine small multiples: highway_2 and highway_7 are independent "
               "simulation runs of the SAME road to within ~40 m, so drawing "
               "them together would show vehicles as neighbours that never "
               "coexisted — geographically plausible and causally false."
               if multi else
               "This run is pinned to one scenario (H.57), so there is one "
               "canvas. Senders within it were recorded in the same simulation "
               "but were not necessarily contemporaneous — caption accordingly.")
            + " Solid = benign, dashed = attacker. Circle = first message, "
            "square = last. <b>Lap 0 only</b>: a replayed trajectory loops, and "
            "drawing past the first lap would render the H.55 teleport."
            "</div>")
        sybil_note = ""
        if sybil_containers:
            sybil_note = (
                f"<div class='banner note'><b>Multi-identity Sybil (H.79) is on</b> "
                f"for {html.escape(', '.join(sybil_containers))}. Those containers "
                f"emit under many phantom identities and have no single "
                f"trajectory, so they are absent from the map by construction.</div>")
        map_body = contract + sybil_note + f"<div class='panels'>{''.join(panels)}</div>"

    src_list = "".join(f"<li><code>{html.escape(s)}</code></li>" for s in sources)

    return f"""<!doctype html>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
:root {{ --bg:#ffffff; --fg:#16181d; --muted:#5c6370; --line:#e3e6ea;
        --card:#f6f8fa; --accent:#2f6feb; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg:#14161a; --fg:#e6e8eb; --muted:#9aa3af; --line:#2a2e35;
          --card:#1c1f25; --accent:#6ea8ff; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg);
       font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif; }}
header {{ padding:20px 28px; border-bottom:1px solid var(--line); }}
h1 {{ margin:0 0 4px; font-size:19px; }}
main {{ padding:20px 28px 60px; }}
nav {{ display:flex; gap:4px; border-bottom:1px solid var(--line);
      padding:0 28px; flex-wrap:wrap; }}
nav button {{ background:none; border:0; border-bottom:2px solid transparent;
             padding:10px 14px; font:inherit; color:var(--muted);
             cursor:pointer; }}
nav button[aria-selected=true] {{ color:var(--fg); border-bottom-color:var(--accent); }}
section[hidden] {{ display:none; }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(165px,1fr));
         gap:10px; margin:14px 0 22px; }}
.card {{ background:var(--card); border:1px solid var(--line);
        border-radius:8px; padding:10px 12px; }}
.card .k {{ color:var(--muted); font-size:12px; }}
.card .v {{ font-size:19px; font-weight:600; margin-top:2px; }}
table {{ border-collapse:collapse; width:100%; margin:8px 0 18px;
        font-variant-numeric:tabular-nums; }}
th,td {{ text-align:left; padding:6px 10px; border-bottom:1px solid var(--line); }}
th {{ color:var(--muted); font-weight:600; font-size:12px;
     text-transform:uppercase; letter-spacing:.04em; }}
.tblwrap {{ overflow-x:auto; }}
.muted {{ color:var(--muted); }}
.banner {{ border-radius:8px; padding:11px 14px; margin:12px 0;
          border:1px solid var(--line); background:var(--card); }}
.banner.fatal {{ border-color:#c0392b; background:#c0392b18; }}
.banner.warn {{ border-color:#c98a00; background:#c98a0018; }}
.panels {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(430px,1fr));
          gap:20px; }}
.panel {{ border:1px solid var(--line); border-radius:8px; padding:12px; }}
.panel h3 {{ margin:0 0 8px; font-size:14px; }}
svg.map {{ width:100%; height:auto; }}
.mapbg {{ fill:var(--card); }}
.axis {{ fill:var(--muted); font-size:10px; }}
.legend {{ list-style:none; padding:0; margin:8px 0 0; font-size:12px; }}
.legend li {{ margin:2px 0; }}
.sw {{ display:inline-block; width:11px; height:11px; border-radius:2px;
      margin-right:6px; vertical-align:-1px; }}
code {{ font-size:12px; }}
</style>
<header>
  <h1>{html.escape(title)}</h1>
  <div class="muted">generated {datetime.now():%Y-%m-%d %H:%M} ·
    numbers from <code>benchmark/analyse_sweep.py</code>, the same parser the
    sweep report uses</div>
</header>
<nav role="tablist">
  <button role="tab" aria-selected="true" data-t="overview">Overview</button>
  <button role="tab" aria-selected="false" data-t="ids">IDS</button>
  <button role="tab" aria-selected="false" data-t="fl">Federated learning</button>
  <button role="tab" aria-selected="false" data-t="crypto">Crypto</button>
  <button role="tab" aria-selected="false" data-t="map">Map</button>
  <button role="tab" aria-selected="false" data-t="raw">Raw</button>
</nav>
<main>
  {''.join(banners)}
  <section id="overview">
    <div class="cards">{cards}</div>
    {recall_note}
    <h2>Sources</h2><ul>{src_list}</ul>
  </section>
  <section id="ids" hidden>
    <h2>Per-class detection</h2><div class="tblwrap">{ids_tbl}</div>
    <h2>False positives by sender</h2><div class="tblwrap">{fp_tbl}</div>
    <h2>Receive path</h2><div class="tblwrap">{rx_tbl}</div>
  </section>
  <section id="fl" hidden>
    <h2>Krum rounds</h2><div class="tblwrap">{fl_tbl}</div>{fl_note}
  </section>
  <section id="crypto" hidden>
    <h2>Crypto agility</h2><div class="tblwrap">{crypto_tbl}</div>
    <p class="muted">Symmetric means every escalation was matched by a revert.
    An asymmetric cycle means a vehicle stayed in the escalated mode when the
    run ended.</p>
  </section>
  <section id="map" hidden>{map_body}</section>
  <section id="raw" hidden>
    <h2>Parsed result</h2>
    <pre style="overflow:auto"><code>{html.escape(json.dumps(res, indent=2, default=str))}</code></pre>
  </section>
</main>
<script>
const tabs=[...document.querySelectorAll('nav button')];
tabs.forEach(b=>b.onclick=()=>{{
  tabs.forEach(x=>x.setAttribute('aria-selected', x===b));
  document.querySelectorAll('main section').forEach(s=>
    s.hidden = s.id !== b.dataset.t);
}});
</script>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--log", type=Path, help="one run log")
    g.add_argument("--dir", type=Path, help="directory of *.log to concatenate")
    ap.add_argument("-o", "--out", type=Path, default=Path("run_report.html"))
    ap.add_argument("--title", default=None)
    ap.add_argument("--no-map", action="store_true",
                    help="skip the dataset read for the map panel")
    args = ap.parse_args()

    if args.log:
        files = [args.log]
    else:
        files = sorted(list(args.dir.glob("*.log")) + list(args.dir.glob("*.log.txt")))
        if not files:
            sys.exit(f"no *.log or *.log.txt under {args.dir}")
    text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files)

    res = A.analyse(text)
    traces, sybil = collect_traces(text)
    reason = "map panel skipped (--no-map)" if args.no_map else load_points(traces)

    title = args.title or (args.log.name if args.log else args.dir.name)
    args.out.write_text(
        render(res, traces, reason, sybil, f"Run report — {title}",
               [str(f) for f in files]),
        encoding="utf-8")
    drawn = sum(1 for t in traces if t.points)
    print(f"wrote {args.out}  ({len(files)} log file(s), "
          f"{res.get('verdict', {}).get('total', 0)} verdicts, "
          f"{drawn}/{len(traces)} trajectories drawn)")
    # Say WHY on the terminal too, not only on the page. "0/35 drawn" with no
    # reason reads as a dashboard bug; the actual cause is usually that the
    # dataset has moved (it has moved twice) and is a one-line fix with
    # REPLAY_DATASET_ROOT.
    if reason:
        print(f"  map: {reason}")
    elif drawn < len(traces):
        print(f"  map: {len(traces) - drawn} trace(s) had no rows in the "
              f"dataset — usually a subset/sender the log names but this "
              f"dataset copy does not carry")
    if res.get("FATAL"):
        print(f"FATAL: {res['FATAL']}")


if __name__ == "__main__":
    main()
