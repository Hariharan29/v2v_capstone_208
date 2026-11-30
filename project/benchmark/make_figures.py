#!/usr/bin/env python3
"""
make_figures.py — Phase 9 charts in Paper 3's presentation style
================================================================
Reproduces the paper's Fig. 1 (KEM) and Fig. 2 (signatures) layout —
log-scale grouped bars with a data table underneath — restricted to the
primitives this project actually uses, with OUR measured column appended.

Saber, Lightsaber, Firesaber, Kyber512 and all CRYSTALS-Dilithium levels are
omitted: they appear in the paper but are irrelevant here.

The "This project (x86_64)" group is visually separated and labelled a
different hardware class. It is there for scale, NOT as a competing result —
absolute times do not transfer between an x86_64 laptop and an automotive MCU.

H.85 EXTENSION — the IDS and FL figures.
Fig. 1/2 above are the CRYPTO charts and predate everything else. The paper
also needs the detection and federated-learning results, and they must come
from the SAME modules benchmark_ids.py reads (`paper_reference.py`,
`our_offline_results.py`, `sweep_results.py`) so a figure can never disagree
with the table beside it. That is the whole reason these live here rather than
in a notebook:

    fig6_catch_per_class.png   our F1 vs CaTch's, per attack        [M] vs [P]
    fig7_strength_curve.png    Krum separation vs attack magnitude  [M]
    fig8_penetration_grid.png  detection + FL validity across cells [M]

# fig3..fig5 are ALREADY TAKEN: fig3 is threshold_analysis.py's operating-point
# chart (FINDINGS 412). Numbering continues from 6 so no two tools can write
# the same filename and silently overwrite each other.

NEVER put a published number and one of ours in the same BAR GROUP unless the
tasks match. Fig. 6 is legitimate (same dataset, same split, same attacks) and
still carries the detection-vs-naming asymmetry in its caption; Fig. 8 is ours
alone. FL-TP's accuracy is deliberately NOT plotted anywhere — it is an ordinal
tolerance metric and cannot share an axis with ours (H.37).

Run:
    python3 benchmark/make_figures.py [--json benchmark/results/crypto_benchmark.json]
    python3 benchmark/make_figures.py --only ids     # skip the crypto charts
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from benchmark.paper3_reference import KEM_MS, SIG_MS, TARGETS  # noqa: E402

# Kept to ONE line: the caption renders as "{group}\n{detail}\n[{class}]", so a
# two-line group name here makes this column's caption taller than the other
# four and it collides with the data table below.
OURS = "This project"

# ═════════════════════════════════════════════════════════════════════════════
# THEME LAYER (H.101)
#
# Two selected themes, not one theme and an inversion. The dark steps are the
# SAME EIGHT HUES restepped for a dark surface and validated as a set against
# it — flipping a light palette onto a dark ground fails the contrast and CVD
# gates, which is the usual reason "dark mode" charts read as muddy.
#
# Both palettes were checked with the data-viz validator at `--pairs all`:
#     light  worst CVD dE 9.2 (deutan) · normal-vision 24.0 · slot 3 sits
#            below 3:1 on white, so every chart using it carries DIRECT LABELS
#            (the documented relief)
#     dark   worst CVD dE 9.4 (deutan) · normal-vision 20.9 · all three >= 3:1
#
# CATEGORICAL HUES ARE ASSIGNED IN FIXED SLOT ORDER AND NEVER CYCLED, capped at
# three series: a fourth would put yellow beside orange and fail the all-pairs
# floor. Where a chart needs more distinctions it uses position or facets.
#
# WHICH THEME FOR WHICH JOB:
#     light  papers. Reviewers print, venues are white two-column, and a dark
#            figure on a white page reads as a pasted screenshot.
#     dark   slides, the defence, demos.
# `REPORT.md` cites the LIGHT set; the dark set is a parallel render.
# ═════════════════════════════════════════════════════════════════════════════
THEMES = {
    "light": dict(
        surface="#fcfcfb", panel="#f4f4f1",
        ink="#0b0b0b", ink2="#52514e", muted="#8a8880",
        grid="#e6e5df", axis="#c9c8c0",
        s1="#2a78d6", s2="#eb6834", s3="#1baf7a",
        good="#0f8a2f", bad="#c8352f", warn="#b07800",
        # sequential blue, near-surface -> dark
        seq=["#eaf2fd", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5",
             "#256abf", "#184f95", "#0d366b"],
        # box tints for the schematics: a wash of the matching series hue
        fill1="#eef4fd", fill2="#fdefe8", fill3="#e9f7f2", filln="#f4f4f1",
        fill_bad="#fdecec",
    ),
    "dark": dict(
        surface="#16161a", panel="#1e1e23",
        ink="#f4f4f2", ink2="#b8b7ae", muted="#87867e",
        grid="#2a2a30", axis="#3a3a42",
        s1="#3987e5", s2="#d95926", s3="#199e70",
        good="#37b24d", bad="#e5534b", warn="#d99a1e",
        # sequential blue for a DARK ground: near-surface -> bright
        seq=["#181d26", "#16304f", "#184f95", "#256abf", "#2a78d6",
             "#3987e5", "#6da7ec", "#a8c9f2"],
        fill1="#182333", fill2="#2b1d16", fill3="#122a24", filln="#212127",
        fill_bad="#31191a",
    ),
}

#: The active theme. `apply_theme()` rebinds the module-level colour names
#: below, so every figure function reads them without knowing a theme exists.
THEME = "light"
OURS_C = THEIRS_C = THIRD_C = ""
GOOD_C = BAD_C = WARN_C = ""
GRID_C = AXIS_C = INK = INK2 = MUTED = SURFACE = PANEL = ""
SEQ: list[str] = []
BOX_FILL = ATK_FILL = INF_FILL = NEU_FILL = BAD_FILL = ""
KEM_COLOURS: list[str] = []
SIG_COLOURS: list[str] = []


def apply_theme(name: str) -> None:
    """Bind the palette and the matplotlib defaults for one theme.

    TYPOGRAPHY IS MOST OF WHAT DATED THESE FIGURES. Everything here rendered in
    DejaVu Sans, matplotlib's default, which is the single strongest "old
    chart" signal. The fallback chain degrades predictably rather than
    silently: Segoe UI is a Windows font, and the sweep machine is Linux.
    """
    global THEME, OURS_C, THEIRS_C, THIRD_C, GOOD_C, BAD_C, WARN_C
    global GRID_C, AXIS_C, INK, INK2, MUTED, SURFACE, PANEL, SEQ
    global BOX_FILL, ATK_FILL, INF_FILL, NEU_FILL, BAD_FILL
    global KEM_COLOURS, SIG_COLOURS

    THEME = name
    t = THEMES[name]
    OURS_C, THEIRS_C, THIRD_C = t["s1"], t["s2"], t["s3"]
    GOOD_C, BAD_C, WARN_C = t["good"], t["bad"], t["warn"]
    GRID_C, AXIS_C = t["grid"], t["axis"]
    INK, INK2, MUTED = t["ink"], t["ink2"], t["muted"]
    SURFACE, PANEL = t["surface"], t["panel"]
    SEQ = list(t["seq"])
    BOX_FILL, ATK_FILL, INF_FILL = t["fill1"], t["fill2"], t["fill3"]
    NEU_FILL, BAD_FILL = t["filln"], t["fill_bad"]
    # The two crypto charts carry two series each; slots 1 and 3, which are the
    # widest-separated adjacent pair in both modes.
    KEM_COLOURS = [t["s1"], t["seq"][5 if name == "light" else 6]]
    SIG_COLOURS = [t["s3"], t["s2"]]

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Inter", "Helvetica Neue", "Arial",
                            "Liberation Sans", "DejaVu Sans"],
        "figure.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": AXIS_C,
        "axes.labelcolor": INK2,
        "axes.titlecolor": INK,
        "axes.linewidth": 0.8,
        "axes.grid": False,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.labelcolor": INK2,
        "ytick.labelcolor": INK2,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "grid.color": GRID_C,
        "grid.linewidth": 0.8,
        "legend.frameon": False,
        "legend.labelcolor": INK2,
        "figure.titlesize": 13,
        "axes.titlesize": 11.5,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.5,
        "font.size": 9,
        "savefig.dpi": 200,
        "figure.dpi": 200,
    })


def _finish(fig, out: Path, top: float = 0.99, extra_bottom: float = 0.0):
    """Reserve room for the caption, lay out, save, close, log.

    Replaces the hand-tuned `tight_layout(rect=...)` that ended every figure
    function. Those rects were fitted to one caption length at one figure size
    and broke the moment either changed — which is how four captions came to
    overlap tick labels.
    """
    lines = getattr(fig, "_caption_lines", 0)
    h_in = fig.get_size_inches()[1]
    bottom = extra_bottom
    if lines:
        bottom += 0.018 + lines * (10.5 / 72.0) / h_in
    fig.tight_layout(rect=(0, bottom, 1, top))
    fig.savefig(out)
    plt.close(fig)
    print(f"wrote {out}")


def rbar(ax, x, y, w, h, color, horizontal=False, r=0.28, **kw):
    """A bar with ROUNDED data-ends, anchored square to the baseline.

    matplotlib has no rounded bar; this draws one. The rounding is capped at a
    fraction of the SHORT side so a thin bar does not turn into a lozenge, and
    it is skipped entirely below a few pixels where it would just look like
    anti-aliasing noise.
    """
    from matplotlib.patches import FancyBboxPatch
    if horizontal:
        size = min(abs(w) * 0.5, h * r)
    else:
        size = min(abs(h) * 0.5, w * r)
    if size <= 0 or not np.isfinite(size):
        return ax.bar(x, h, w, bottom=y, color=color, **kw)
    return ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={size}",
        linewidth=0, facecolor=color, mutation_aspect=1, **kw))


def _stat(entry: dict) -> float:
    """THE PER-MESSAGE COST STATISTIC: the MEDIAN (H.96).

    FALCON signing is rejection-sampling based, so its distribution has a heavy
    right tail: the mean chases outliers and the median converges fast. Three
    crypto latency records for this system disagreed by up to 60% on
    FALCON-512 sign (FINDINGS 29.3 / table T40), and a good part of that spread
    is tail rather than host.

    THE SPLIT, and it is not cosmetic:
      * a claim of the form "a message COSTS x"      -> MEDIAN (here)
      * a claim of the form "sustained LOAD is y"    -> MEAN
    Total CPU time over N messages is N x the MEAN by definition, so
    `target_model.py` and `constrained_sim.py` deliberately keep the mean. Using
    a median there would understate load, and the load model is what the
    hardware-feasibility projection rests on.

    Falls back to the mean for artifacts written before medians were stored.
    """
    return entry.get("median_ms", entry.get("mean_ms"))


def _host_of(d: dict) -> str:
    """The machine a crypto record came from, if it says (H.96).

    Records written before H.96 carry no `_meta`, which is exactly why three of
    them could not be adjudicated. Older artifacts degrade to the generic label
    rather than claiming a host they never recorded.
    """
    m = d.get("_meta") or {}
    host = m.get("host")
    return f"{host} ({m.get('machine', '?')})" if host else "x86_64, host not recorded"


def _load_ours(json_path: Path | None) -> dict:
    """Our measured per-operation MEDIANS, keyed '<alg> <op>'."""
    if not json_path or not json_path.exists():
        return {}
    d = json.loads(json_path.read_text()).get("timings", {})
    return {k: _stat(v) for k, v in d.items()}


def build(fig_path: Path, title: str, table: dict, ops: tuple,
          op_labels: tuple, our_op_alias: dict, our_map: dict, ours: dict,
          colours: list, our_detail: str = "x86_64"):
    """The two published-comparison crypto charts.

    H.101 REDESIGN. The original reproduced Rathweg et al.'s own presentation
    style, including a dense data table bolted under the axis. That was
    faithful, and it was the most dated thing in the set: the table duplicated
    T13, doubled the figure height and forced 7pt type. Removed. What is left
    is the comparison itself, with the hardware class named under each group.

    `our_op_alias` maps the paper's op keys onto the names benchmark_crypto.py
    records; the paper says encap/decap where we record encapsulate/
    decapsulate, and getting it wrong silently renders our column as blanks.
    """
    algs = list(table)
    targets = list(TARGETS)
    groups = targets + ([OURS] if ours else [])

    vals, missing = {}, []
    for al in algs:
        vals[al] = {}
        for t in targets:
            vals[al][t] = [table[al][t][o] for o in ops]
        if ours:
            our_alg = our_map[al]
            row = []
            for o in ops:
                key = f"{our_alg} {our_op_alias.get(o, o)}"
                if key not in ours:
                    missing.append(key)
                row.append(ours.get(key, np.nan))
            vals[al][OURS] = row
    if missing:
        print(f"  WARNING: {len(missing)} measured value(s) not found: "
              f"{missing}")

    n_ops, n_alg = len(ops), len(algs)
    fig, ax = plt.subplots(figsize=(13.4, 6.0))

    slot_w = 1.0
    group_w = n_ops * slot_w + 0.8
    bar_w = slot_w / (n_alg + 0.9)          # thinner marks, real gaps

    xticks, xlabels = [], []
    for gi, g in enumerate(groups):
        g0 = gi * group_w
        for oi in range(n_ops):
            centre = g0 + oi * slot_w + slot_w / 2
            xticks.append(centre)
            xlabels.append(op_labels[oi])
            for ai, al in enumerate(algs):
                x = centre + (ai - (n_alg - 1) / 2) * bar_w
                v = vals[al][g][oi]
                if np.isnan(v):
                    continue
                ax.bar(x, v, bar_w * 0.84, color=colours[ai % len(colours)],
                       label=al if (gi == 0 and oi == 0) else None, zorder=3)

    ax.set_yscale("log")
    ax.set_ylabel("time per operation, ms (log)", color=INK2)
    ax.set_title(title, fontsize=13.5, color=INK, pad=54)
    ax.set_xticks(xticks)
    ax.set_xticklabels(xlabels, fontsize=8.5)
    _style(ax, axis="y", spines=("top", "right", "left"))
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(-0.8, (len(groups) - 1) * group_w + n_ops * slot_w + 0.1)

    # Group captions in axes-fraction y, so the log range cannot move them.
    for gi, g in enumerate(groups):
        g0 = gi * group_w
        centre = g0 + (n_ops * slot_w) / 2
        is_ours = g == OURS
        detail = TARGETS[g]["detail"] if g in TARGETS else our_detail
        cls = TARGETS[g]["class"] if g in TARGETS else "reference build"
        ax.text(centre, 1.075, g, transform=ax.get_xaxis_transform(),
                ha="center", va="bottom", fontsize=9.5,
                fontweight="bold" if is_ours else "normal",
                color=THEIRS_C if is_ours else INK)
        ax.text(centre, 1.018, f"{detail}  ·  {cls}",
                transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                fontsize=7.6, color=MUTED)
        if gi:
            ax.axvline(g0 - 0.4, color=GRID_C, lw=1.0, zorder=1)

    ax.legend(ncol=len(algs), loc="upper left", fontsize=9,
              bbox_to_anchor=(0.0, -0.09))
    _caption(fig,
             "Log scale spans five decades: the automotive-MCU groups sit "
             "three orders of magnitude above the application-core groups. "
             "Our column is there FOR SCALE, never as a competing result — "
             "absolute times do not transfer between hardware classes. "
             "Per-operation values are tabulated in T13.")
    _finish(fig, fig_path)


# ─────────────────────────────────────────────────────────────────────────────
# H.85 — IDS and FL figures
#
# Every value comes from the modules benchmark_ids.py reads. Nothing is retyped
# here, so a figure cannot drift from the table it sits beside.
# ─────────────────────────────────────────────────────────────────────────────
# PALETTE: see THEMES / apply_theme() at the top of this file (H.101).
# The module-level colour names are REBOUND per theme, so every
# figure below reads them without knowing a theme exists. A
# hardcoded copy used to live here and silently shadowed them.


def _style(ax, axis="y", spines=("top", "right")):
    """Recessive chrome. `axis` is the axis the GRIDLINES run along.

    H.101: this defaulted to a y-grid unconditionally, which is wrong for every
    horizontal bar chart here — the lines ran across the CATEGORY axis, where
    they carry no information, instead of the value axis. Callers now say.
    """
    ax.spines[list(spines)].set_visible(False)
    for sp in ("left", "bottom"):
        if sp not in spines:
            ax.spines[sp].set_color(AXIS_C)
    ax.grid(axis=axis, color=GRID_C, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelcolor=INK2, length=3)


def _caption(fig, text, wrap=120):
    """Provenance/caveat under every figure, WRAPPED rather than clipped.

    These charts travel into a paper and a slide deck separately from their
    table, so the caveat has to be on the image. H.101 added wrapping: four
    captions previously ran off the right edge, and hand-inserted newlines
    only worked at one figure width.
    """
    import textwrap
    nl = chr(10)
    paras = text.split(nl)
    body = nl.join(nl.join(textwrap.wrap(p, wrap)) if p.strip() else ""
                   for p in paras)
    fig.text(0.012, 0.010, body, fontsize=7.4, color=MUTED, va="bottom")
    # Remember the height this needs, in figure fraction, so _finish() can
    # reserve it. A fixed rect bottom cannot work now that captions wrap to a
    # variable number of lines at a variable figure width.
    fig._caption_lines = body.count(nl) + 1


def fig_threshold_operating_point(out: Path) -> None:
    """Fig. 3 — the Stage 1 operating point, on live traffic.

    H.101. This figure had NO regeneration path: `threshold_analysis.
    make_figure()` existed but nothing called it, so the committed PNG was a
    manual legacy artifact with no dark variant. Wiring it in here makes it
    part of the standard build and gives it both themes like the other 18.

    Its two runs are named in its own legend, which is how the source logs
    were identified: a 10-vehicle dosAttack cell and a 4-vehicle
    feignedBraking cell, both at threshold 0.995.
    """
    import threshold_analysis as TA
    logs = ROOT.parent / "Docker_logs"
    names = ["docker-logs-calibrated_threshold_995_10_vehicle.csv",
             "docker-logs-calibrated_threshold_995_4_vehicle_noFL.csv"]
    runs = []
    for n in names:
        p = logs / n
        if not p.exists():
            print(f"  skip fig3 — {n} not found under {logs}")
            return
        d = TA.load(p)
        d["log"] = n
        runs.append(d)
    TA.make_figure(runs, out, theme=THEME)


def fig_fp_attribution(out):
    """Fig. 4 - what actually pushes a benign message over the line.

    The highest-value figure in the offline set relative to its cost: ONE
    chart carrying the evidence that refuted three separate hypotheses. The
    two SMALLEST bars are the load-bearing ones - absolute position at 0.9%
    cancelled a planned V2 retrain, and pairing-dependent features at 0.1%
    cancelled three harness rebuilds.

    LINEAR scale, deliberately. A log axis would make the small bars legible
    and destroy the message: the 290x gap between top and bottom IS the
    result. Direct labels carry the small values instead.
    """
    import project_record as PR
    att = PR.FALSE_POSITIVES["shap_attribution"]
    items = sorted(att.items(), key=lambda kv: kv[1])
    names = [k for k, _ in items]
    vals = [v for _, v in items]
    # The two that refuted a hypothesis get the alert colour; they are the
    # point of the chart, not an afterthought.
    refuters = {"absolute position (sender_pos_x/y)",
                "pairing-dependent (relative_*)"}
    cols = [BAD_C if n in refuters else OURS_C for n in names]

    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(10.4, 4.6))
    ax.barh(y, vals, 0.58, color=cols, zorder=3)
    for i, v in enumerate(vals):
        ax.text(v + 0.006, i, f"{v:.1%}", va="center", fontsize=9.5,
                color=INK, fontweight="bold" if names[i] in refuters else
                "normal")
    ax.set_yticks(y, names, fontsize=9)
    ax.set_xlim(0, max(vals) * 1.30)
    ax.set_xlabel("share of the upward push on a false positive", color=INK2)
    ax.set_title("What pushes a benign message over the line\n"
                 "measured by SHAP on the shipped booster, as "
                 "false-positive push minus correctly-classified-benign push",
                 fontsize=12, color=INK)
    _style(ax, axis="x")

    ax.annotate("these two REFUTED a hypothesis:\n"
                "no V2 retrain, no harness rebuild",
                xy=(vals[0], 0.5), xytext=(max(vals) * 0.42, 0.35),
                fontsize=8.6, color=BAD_C,
                arrowprops=dict(arrowstyle="->", color=BAD_C, lw=1.2,
                                connectionstyle="arc3,rad=-0.25"))

    _caption(fig,
             "Split count is a poor proxy for influence: `sender_pos_x/y` "
             "rank #2 and #3 in the booster BY SPLIT COUNT and contribute "
             "0.9% of the error, which is why the memorisation hypothesis "
             "was refuted without a retrain. The pairing-dependent features "
             "at 0.1% are why no feature in the deployed model depends on "
             "the replay harness pairing senders with receivers. Timing is "
             "the family behind the confirmed cause - see Figure 18.")
    _finish(fig, out)


def fig_f1_vs_support(out):
    """Fig. 5 - per-class F1 against class support, with both averages drawn.

    Makes the macro-vs-weighted rule self-evident instead of asserted. The
    two failing classes are large AND at the bottom, so a support-weighted
    average hides them while a macro average does not - and the two
    horizontal lines show exactly how much.
    """
    import our_offline_results as O
    v1 = O.V1["combined"]
    pts = [(c, p[3], p[2]) for c, p in O.V1_PER_CLASS.items()]
    fail = {"timeDelayAttack", "positionMirroring"}

    fig, ax = plt.subplots(figsize=(10.6, 5.6))
    for name, sup, f1 in pts:
        bad = name in fail
        ax.scatter(sup, f1, s=118 if bad else 74,
                   color=BAD_C if bad else OURS_C,
                   edgecolor=SURFACE, linewidth=1.2,
                   zorder=4, marker="D" if bad else "o")

    ax.axhline(v1["macro_f1"], color=THEIRS_C, lw=1.8, ls="--", zorder=2)
    ax.axhline(v1["weighted_f1"], color=THIRD_C, lw=1.8, ls=":", zorder=2)
    # Left-anchored: Benign sits at the far right on both lines' height, and
    # right-anchored labels collided with it.
    ax.text(780, v1["macro_f1"] - 0.048,
            f"macro F1 {v1['macro_f1']:.4f}", fontsize=9, color=THEIRS_C,
            ha="left", fontweight="bold")
    ax.text(780, v1["weighted_f1"] + 0.020,
            f"weighted F1 {v1['weighted_f1']:.4f}", fontsize=9, color=THIRD_C,
            ha="left", fontweight="bold")

    # Label only what a reader must be able to name: the two failures, the
    # weakest survivors, and Benign (which is what drags weighted up).
    for name, sup, f1 in pts:
        if name in fail or f1 < 0.70 or name == "Benign":
            ax.annotate(name, (sup, f1), textcoords="offset points",
                        xytext=(9, -3), fontsize=8.2,
                        color=BAD_C if name in fail else INK2)

    ax.set_xscale("log")
    ax.set_xlim(700, 2.2e6)
    ax.set_ylim(-0.06, 1.06)
    ax.set_xlabel("class support in the Test split, log scale", color=INK2)
    ax.set_ylabel("combined-pipeline F1", color=INK2)
    ax.set_title("Why macro F1 and weighted F1 disagree\n"
                 "the two failing classes are LARGE, so a support-weighted "
                 "average hides them", fontsize=12, color=INK)
    _style(ax, axis="both")
    _caption(fig,
             "Held-out Test split at Stage 1 threshold 0.9681. The gap "
             f"between the two lines is {(v1['weighted_f1']-v1['macro_f1'])*100:.1f} "
             "percentage points and it is entirely `timeDelayAttack` (F1 "
             "0.000 on 7,894 samples) and `positionMirroring` (0.172 on "
             "8,046) - both Stage 1 RECALL failures, not naming failures. "
             "This is why every figure in this project quotes macro beside "
             "weighted.")
    _finish(fig, out)


def fig_krum_geometry(out):
    """Fig. 22 - why a lone honest client wins against 9 poisoners.

    The mechanism behind the majority-Byzantine result, which is prose-only
    everywhere else and is the most misread result in the project: it looks
    like "Krum tolerates 90% Byzantine" and it is not that at all. Krum's
    guarantee is VOID at f=9. The honest client wins by GEOMETRY.

    A 2-D DRAWING OF A HIGH-DIMENSIONAL ARGUMENT, and the figure says so:
    independent perturbations in a 291,614-parameter space are near-
    orthogonal, so pairwise poisoner distance is about sqrt(2)*d while every
    poisoner sits at d from the honest update. Nine mutually-sqrt(2) points
    do not exist in a plane; the circle is a schematic.
    """
    import sweep_results as SW
    b = SW.MAJORITY_BYZANTINE["cell_b"]
    n_p = SW.MAJORITY_BYZANTINE["attackers"]

    fig, (ax, tx) = plt.subplots(1, 2, figsize=(12.4, 6.0),
                                 gridspec_kw={"width_ratios": [1.05, 1]})

    ang = np.linspace(0, 2 * np.pi, n_p, endpoint=False) + np.pi / 2
    px, py = np.cos(ang), np.sin(ang)
    ax.add_patch(plt.Circle((0, 0), 1.0, fill=False, ls="--", lw=1.2,
                            color=MUTED, zorder=1))
    for x, y in zip(px, py):
        ax.plot([0, x], [0, y], color=GRID_C, lw=1.0, zorder=2)
    # One pairwise edge, labelled - the quantity the whole argument turns on.
    ax.plot([px[0], px[1]], [py[0], py[1]], color=THEIRS_C, lw=2.0, zorder=3)
    ax.annotate("~$\\sqrt{2}\\,d$", ((px[0] + px[1]) / 2, (py[0] + py[1]) / 2),
                textcoords="offset points", xytext=(-14, 20), fontsize=10.5,
                color=THEIRS_C, fontweight="bold", ha="center")
    ax.annotate("$d$", (px[4] / 2, py[4] / 2), textcoords="offset points",
                xytext=(-16, -4), fontsize=10.5, color=INK2,
                fontweight="bold")

    ax.scatter(px, py, s=150, color=THEIRS_C, edgecolor=SURFACE, lw=1.4,
               zorder=5, label=f"{n_p} poisoners (independent)")
    ax.scatter([0], [0], s=210, color=OURS_C, edgecolor=SURFACE, lw=1.6,
               marker="D", zorder=6, label="1 honest client")
    ax.set_xlim(-1.5, 1.5)
    ax.set_ylim(-1.45, 1.55)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.legend(loc="lower center", fontsize=9, ncol=1,
              bbox_to_anchor=(0.5, -0.10))
    ax.set_title("Independent poisoners form a SHELL,\nnot a cluster",
                 fontsize=11.5, color=INK)

    tx.axis("off")
    tx.set_title("So the honest client is the centre — and Krum takes the "
                 "ARGMIN", fontsize=11.5, color=INK)
    rows = [
        ("Krum neighbours", "$k = n - f - 2 = 10 - 1 - 2 = 7$"),
        ("honest score", "$7d$   (the 7 nearest poisoners, each at $d$)"),
        ("poisoner score",
         "$d + 6\\sqrt{2}\\,d = 9.4853d$   (1 honest + 6 siblings)"),
        ("predicted ratio", f"$9.4853 / 7 = {b['ratio_predicted']:.4f}$"),
        ("MEASURED ratio", f"**{b['ratio_measured']:.4f}**"),
        ("honest score, measured", f"{b['honest_score_mean']:.2f}"),
        ("lowest poisoner, measured", f"{b['poisoner_min_mean']:.2f}"),
        ("rounds won by the honest client",
         f"**{b['rounds']} / {b['rounds']}**"),
    ]
    for i, (lab, val) in enumerate(rows):
        yy = 0.90 - i * 0.105
        tx.text(0.02, yy, lab, fontsize=9.5, color=INK2, va="center")
        tx.text(0.52, yy, val.replace("**", ""), fontsize=10.5,
                color=INK, va="center",
                fontweight="bold" if "**" in val else "normal")
    tx.text(0.02, 0.045,
            "The guarantee needs $f < (n-2)/2 = 4$.  Here $f = 9$, so it is "
            "VOID.",
            fontsize=10, color=BAD_C, fontweight="bold", va="center")

    _caption(fig,
             "A 2-D SCHEMATIC OF A HIGH-DIMENSIONAL ARGUMENT: in a "
             "291,614-parameter space independent perturbations are "
             "near-orthogonal, so poisoners sit about sqrt(2)*d apart while "
             "each is d from the honest update. Nine mutually-sqrt(2) points "
             "do not exist in a plane. NEVER quote this as 'Krum tolerates "
             "90% Byzantine' - the claim is the sufficient condition: "
             "UNCOORDINATED poisoners cannot displace a lone honest client, "
             "at any count. Coordinated identical updates are the opposite "
             "case and win by construction (Figure 12).")
    _finish(fig, out)


def fig_catch_per_class(out: Path) -> None:
    """Fig. 6 — our per-class F1 against CaTch's, on the SAME dataset/split.

The one legitimate ours-vs-published bar chart in this project: same
dataset, same 15 attacks, same test split. The caption still has to carry
the asymmetry — their F1 is BINARY detection of that attack vs benign,
ours must also NAME it — because that makes a favourable comparison
conservative rather than inflated.
"""
    from paper_reference import catch_mean_f1, CATCH_TABLE_II
    import our_offline_results as OURS

    names = [c for c in OURS.COMMON_CLASSES
             if c != "Benign" and c in CATCH_TABLE_II]
    ours = [OURS.V1_PER_CLASS[c][2] for c in names]
    theirs = [catch_mean_f1(c) for c in names]
    order = sorted(range(len(names)), key=lambda i: -(ours[i] - theirs[i]))
    names = [names[i] for i in order]
    ours = [ours[i] for i in order]
    theirs = [theirs[i] for i in order]

    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(9.2, 0.42 * len(names) + 2.0))
    ax.barh(y - 0.21, ours, 0.38, label="Ours (V1, 16-way — must NAME)",
            color=OURS_C, zorder=3)
    ax.barh(y + 0.21, theirs, 0.38, zorder=3,
            label="CaTch (binary per-attack, mean of 4 scenarios)",
            color=THEIRS_C)
    ax.set_yticks(y, [n.replace("Attack", "") for n in names], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("F1")
    ax.set_xlim(0, 1.0)
    n_better = sum(1 for a, b in zip(ours, theirs) if a > b)
    ax.set_title(f"Per-attack F1 on VeReMi NextGen (Test) — better on "
                 f"{n_better} of {len(names)}\n"
                 f"mean {sum(theirs)/len(theirs):.3f} -> {sum(ours)/len(ours):.3f}",
                 fontsize=11)
    _style(ax)
    ax.legend(fontsize=8.5, loc="lower right", frameon=False)
    fig.text(0.01, 0.005,
             "CaTch F1 is BINARY detection of that attack vs benign; ours is "
             "16-way and must also name it. The comparison is conservative.",
             fontsize=7.5, color=MUTED)
    fig.tight_layout()
    fig.savefig(out, dpi=170)
    plt.close(fig)
    print(f"wrote {out}")


def fig_strength_curve(out: Path) -> None:
    """Fig. 7 — Krum's separation as attack magnitude falls.

Log-log, because the point IS the linearity: an unsquared-L2 Krum score
must scale linearly in the interpolation factor, and it does to five
significant figures. The benign MINIMUM is drawn, not the maximum —
Krum selects an ARGMIN, so benign-min is what a poisoner must beat, and
using benign-max is the error that produced the wrong s~0.037 parity
prediction (FINDINGS 20.3).
"""
    import sweep_results as SW

    s = [d["strength"] for d in SW.STRENGTH_CURVE]
    pois = [d["poisoner_min"] for d in SW.STRENGTH_CURVE]
    ben = [d["benign_min"] for d in SW.STRENGTH_CURVE]

    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    ax.plot(s, pois, "o-", color=THEIRS_C, lw=2, label="poisoner score (min)")
    ax.plot(s, ben, "s-", color=OURS_C, lw=2, label="benign score (MIN — what argmin sees)")
    ax.fill_between(s, ben, pois, color=OURS_C, alpha=0.07)
    for x, p, b in zip(s, pois, ben):
        ax.annotate(f"{p/b:,.0f}x", (x, (p * b) ** 0.5), fontsize=8,
                    ha="center", color=MUTED)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("FL_POISON_STRENGTH (attack magnitude)")
    ax.set_ylabel("Krum score")
    total = sum(d["rounds"] for d in SW.STRENGTH_CURVE)
    ax.set_title(f"Krum separation vs attack magnitude\n"
                 f"{sum(d['poisoner_selected'] for d in SW.STRENGTH_CURVE)} "
                 f"poisoners selected in {total:,} scored rounds", fontsize=11)
    _style(ax)
    ax.grid(axis="x", color=GRID_C, lw=0.7)
    ax.legend(fontsize=8.5, frameon=False)
    fig.tight_layout()
    fig.savefig(out, dpi=170)
    plt.close(fig)
    print(f"wrote {out}")


def fig_penetration_grid(out: Path) -> None:
    """Fig. 8 — detection and FL validity across the penetration x fleet grid.

OURS ALONE. FL-TP's grid is the same PROTOCOL but its accuracy is an
ordinal-tolerance trajectory metric, so it cannot share an axis (H.37) and
is not plotted. The infeasible cell is drawn as a labelled gap rather than
a zero: 10v/0.75p starts no rounds because 10 clients sit below Krum's
floor of 12, and rendering that as 0% validity would be a lie.
"""
    import sweep_results as SW

    cells = SW.CELLS
    labels = [f"{c['fleet']}v\n{c['penetration']:.2f}p" for c in cells]
    x = np.arange(len(cells))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8.4, 6.4), sharex=True)

    a1.bar(x, [c["verdicts"] for c in cells], 0.6, color=OURS_C)
    for i, c in enumerate(cells):
        a1.annotate(f"{c['fp']} FP\nP={c['precision']:.4f}",
                    (i, c["verdicts"]), textcoords="offset points",
                    xytext=(0, 4), ha="center", fontsize=7.5)
    a1.set_ylabel("verdicts")
    a1.set_title(f"Runtime detection and FL validity — {SW.TOTAL_VERDICTS:,} "
                 f"verdicts, {SW.TOTAL_FP} false positives", fontsize=11)
    _style(a1)

    for i, c in enumerate(cells):
        if not c["krum_feasible"]:
            a2.annotate("no rounds\n(below Krum's\nclient floor)", (i, 0.5),
                        ha="center", va="center", fontsize=7.5,
                        color=WARN_C)
            continue
        v = c["krum_valid"] / c["krum_rounds"]
        a2.bar(i, v, 0.6, color=OURS_C)
        a2.annotate(f"{v:.1%}\n{c['krum_valid']}/{c['krum_rounds']}", (i, v),
                    textcoords="offset points", xytext=(0, 4), ha="center",
                    fontsize=7.5)
    a2.set_ylim(0, 1.15)
    a2.set_ylabel("Krum round validity")
    a2.set_xticks(x, labels, fontsize=9)
    _style(a2)
    fig.text(0.01, 0.005,
             "Ours alone. FL-TP shares the protocol but its accuracy is an "
             "ordinal-tolerance metric and cannot share an axis (H.37).",
             fontsize=7.5, color=MUTED)
    fig.tight_layout()
    fig.savefig(out, dpi=170)
    plt.close(fig)
    print(f"wrote {out}")


# ─────────────────────────────────────────────────────────────────────────────
# H.95 — the detail figures. Same rule as the tables: every value is read from
# a data module or a shipped artifact, so a figure cannot drift from the table
# beside it.
# ─────────────────────────────────────────────────────────────────────────────
MODEL_DIR = ROOT / "model"
RESULTS = ROOT / "benchmark" / "results"


def _combined():
    hits = sorted(MODEL_DIR.glob("combined_pipeline_metrics_*.json"))
    return json.loads(hits[0].read_text(encoding="utf-8")) if hits else None


def fig_error_budget(out: Path) -> None:
    """Fig. 9 — WHERE the errors are, split by kind.

The single most decision-relevant chart in the offline set: it says the
naming stage is not the bottleneck. Two panels rather than two y-axes —
a share-of-errors breakdown cannot share a scale with per-class counts.
"""
    cj = _combined()
    if not cj or not cj.get("confusion_matrix"):
        print("skip fig9 — no confusion matrix"); return
    cm, labels = cj["confusion_matrix"], cj["labels"]
    bi = labels.index("Benign")

    miss = fp = mis = 0
    per_miss = {}
    for i, ti in enumerate(labels):
        for j, tj in enumerate(labels):
            if i == j:
                continue
            n = cm[i][j]
            if j == bi:
                miss += n
                per_miss[ti] = per_miss.get(ti, 0) + n
            elif i == bi:
                fp += n
            else:
                mis += n
    tot = miss + fp + mis

    fig, (a1, a2) = plt.subplots(
        2, 1, figsize=(8.6, 7.4), gridspec_kw={"height_ratios": [1, 3.1]})

    # Panel 1 — one stacked bar, the error budget by kind.
    kinds = [("missed by Stage 1", miss, OURS_C),
             ("Benign flagged (FP)", fp, THEIRS_C),
             ("misnamed by Stage 2", mis, THIRD_C)]
    left = 0
    for name, n, c in kinds:
        a1.barh(0, n, 0.5, left=left, color=c, edgecolor=SURFACE, linewidth=2.4)
        # Label INSIDE only where the segment is wide enough to hold the text;
        # narrow segments carry their share in the legend row instead. An
        # overflowing in-bar label is the commonest way a stacked bar goes wrong.
        if n / tot > 0.12:
            a1.text(left + n / 2, 0, f"{n/tot:.1%}", ha="center", va="center",
                    color=SURFACE, fontsize=12, fontweight="bold")
        left += n
    a1.set_xlim(0, tot)
    a1.set_ylim(-0.5, 0.6)
    a1.axis("off")
    a1.set_title(f"The error budget — {tot:,} errors in "
                 f"{sum(sum(r) for r in cm):,} Test messages\n"
                 f"{miss/tot:.0%} are Stage 1 MISSES; only {mis/tot:.0%} are "
                 f"Stage 2 misnamings", fontsize=11.5, color=INK, pad=10)
    for i, (name, n, c) in enumerate(kinds):
        a1.text(i * 0.335, -0.46, "■", transform=a1.transAxes,
                color=c, fontsize=13, va="center")
        a1.text(i * 0.335 + 0.028, -0.46,
                f"{name}\n{n:,}  ({n/tot:.1%})",
                transform=a1.transAxes, fontsize=8, color=INK2, va="center")

    # Panel 2 — which classes those misses belong to.
    items = sorted(per_miss.items(), key=lambda kv: kv[1])
    names = [k for k, _ in items]
    vals = [v for _, v in items]
    rate = [v / sum(cm[labels.index(k)]) for k, v in items]
    y = np.arange(len(names))
    a2.barh(y, vals, 0.62, color=OURS_C)
    for i, (v, r) in enumerate(zip(vals, rate)):
        a2.text(v + tot * 0.004, i, f"{v:,}  ({r:.0%} of the class)",
                va="center", fontsize=8, color=INK2)
    a2.set_yticks(y, names, fontsize=8.5)
    a2.set_xlabel("messages of this attack that Stage 1 passed as Benign",
                  fontsize=9, color=INK2)
    a2.set_xlim(0, max(vals) * 1.38)
    _style(a2, axis="x")
    _caption(fig, "Combined pipeline, held-out Test split, Stage 1 threshold "
                  "0.9681. Read from the shipped confusion matrix.")
    _finish(fig, out)


def fig_confusion(out: Path) -> None:
    """Fig. 10 — the 16x16 confusion matrix, row-normalised.

Sequential single hue, light->dark, because the value is a MAGNITUDE
(share of a true class). Never a rainbow. Row-normalised so the 578,792
Benign rows do not flatten every attack row to invisibility.
"""
    cj = _combined()
    if not cj or not cj.get("confusion_matrix"):
        print("skip fig10 — no confusion matrix"); return
    cm, labels = np.array(cj["confusion_matrix"], float), cj["labels"]
    norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)

    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seqblue", SEQ)

    fig, ax = plt.subplots(figsize=(10.2, 8.8))
    im = ax.imshow(norm, cmap=cmap, vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=55, ha="right",
                  fontsize=8, color=INK2)
    ax.set_yticks(range(len(labels)), labels, fontsize=8, color=INK2)
    ax.set_xlabel("predicted", fontsize=9.5, color=INK)
    ax.set_ylabel("actual", fontsize=9.5, color=INK)
    for i in range(len(labels)):
        for j in range(len(labels)):
            v = norm[i, j]
            if v >= 0.01:
                ax.text(j, i, f"{v*100:.0f}", ha="center", va="center",
                        fontsize=6.8,
                        color=SURFACE if v > 0.55 else INK)
    ax.set_xticks(np.arange(-.5, len(labels), 1), minor=True)
    ax.set_yticks(np.arange(-.5, len(labels), 1), minor=True)
    ax.grid(which="minor", color=SURFACE, lw=1.4)
    ax.tick_params(which="minor", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.036, pad=0.02)
    cb.set_label("share of the true class", fontsize=8.5, color=INK2)
    cb.outline.set_visible(False)
    ax.set_title("Combined 16-way confusion, row-normalised (%)\n"
                 "the `Benign` COLUMN is the Stage 1 miss channel — it holds "
                 "85% of all errors", fontsize=11.5, color=INK, pad=12)
    _caption(fig, "Cells below 1% are left unlabelled. Held-out Test split, "
                  "Stage 1 threshold 0.9681.")
    _finish(fig, out)


def fig_catch_scenario_spread(out: Path) -> None:
    """Fig. 11 — CaTch's PER-SCENARIO spread against our single global point.

Stronger than fig6, and more honest: CaTch's thresholds were tuned per
scenario, so its four values are a RANGE, and ours is one operating point
across all four. Drawing their range as a bar with their best marked
answers the reviewer who says comparing against a mean flatters us.
"""
    from paper_reference import CATCH_TABLE_II
    import our_offline_results as OURS

    names = sorted(CATCH_TABLE_II, key=lambda c: OURS.V1_PER_CLASS[c][2])
    lo = [min(s[3] for s in CATCH_TABLE_II[c]) for c in names]
    hi = [max(s[3] for s in CATCH_TABLE_II[c]) for c in names]
    ours = [OURS.V1_PER_CLASS[c][2] for c in names]
    y = np.arange(len(names))

    fig, ax = plt.subplots(figsize=(9.4, 0.44 * len(names) + 2.2))
    for i, (a, b) in enumerate(zip(lo, hi)):
        ax.plot([a, b], [i, i], color=THEIRS_C, lw=5, solid_capstyle="round",
                zorder=2)
    ax.scatter(hi, y, s=26, color=THEIRS_C, zorder=3,
               label="CaTch — range over 4 scenarios, thresholds tuned PER "
                     "scenario")
    ax.scatter(ours, y, s=58, color=OURS_C, zorder=4, marker="D",
               edgecolor=SURFACE, linewidth=1.0,
               label="Ours (V1) — ONE global operating point, and must NAME "
                     "the attack")
    n_better = sum(1 for o, h in zip(ours, hi) if o > h)
    # Neutral connector: the GEOMETRY already says which side won, and status
    # colours are reserved for status. Colouring this green/red would be a
    # status hue doing a series job.
    for i, (o, h) in enumerate(zip(ours, hi)):
        ax.annotate("", xy=(o, i), xytext=(h, i),
                    arrowprops=dict(arrowstyle="-", lw=0.8, color=MUTED,
                                    linestyle=":"), zorder=1)
    ax.set_yticks(y, names, fontsize=8.5)
    ax.set_xlim(0, 1.02)
    ax.set_xlabel("F1", fontsize=9.5, color=INK)
    ax.set_title("Per-attack F1 vs CaTch, against their BEST scenario\n"
                 f"better on {n_better} of {len(names)} even under the most "
                 f"hostile framing", fontsize=11.5, color=INK)
    _style(ax, axis="x")
    ax.legend(fontsize=8, loc="lower right", frameon=False)
    _caption(fig, "CaTch F1 is BINARY detection of that attack vs benign; "
                  "ours is 16-way and must also name it. Same dataset, same "
                  "Test split, same 15 attacks.")
    _finish(fig, out)


def fig_fltp_penetration(out: Path) -> None:
    """Fig. 12 — the shared PROTOCOL, in two panels that never share an axis.

FL-TP's accuracy is an ordinal-tolerance trajectory metric and ours is
detection precision: putting them on one scale would be the dual-axis
mistake wearing a disguise. Two panels, two captions, one conclusion —
naive averaging collapses past the halfway point and a robust rule does
not.
"""
    from paper_reference import FLTP
    import sweep_results as SW

    pens = list(FLTP["penetrations"])
    x = np.arange(len(pens))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.0, 4.5))

    for fleet, mk in ((10, "o"), (20, "s")):
        a1.plot(x, [FLTP["accuracy_grid"][p][fleet][0] for p in pens],
                mk + "-", color=OURS_C, lw=2,
                label=f"their ROBUST method, fleet {fleet}")
        a1.plot(x, [FLTP["fedavg_accuracy_grid"][p][fleet][0] for p in pens],
                mk + "--", color=THEIRS_C, lw=2,
                label=f"their plain FedAvg, fleet {fleet}")
    a1.set_xticks(x, [f"{p:.0%}" for p in pens])
    a1.set_ylim(0, 1.05)
    a1.set_ylabel("FL-TP accuracy (ordinal tolerance)", fontsize=9, color=INK2)
    a1.set_xlabel("attacker penetration", fontsize=9, color=INK2)
    a1.set_title("FL-TP [P] — the baseline collapses", fontsize=10.5,
                 color=INK)
    a1.annotate("FedAvg collapses\nto 0.16-0.19", (1.5, 0.30),
                fontsize=8, color=BAD_C, ha="center")
    _style(a1)
    a1.legend(fontsize=7.2, frameon=False, loc="center left")

    for fleet, mk in ((10, "o"), (20, "s")):
        pts = [(i, c) for i, p in enumerate(pens) for c in SW.CELLS
               if c["fleet"] == fleet and abs(c["penetration"] - p) < 1e-9]
        a2.plot([i for i, _ in pts], [c["precision"] for _, c in pts],
                mk + "-", color=OURS_C, lw=2,
                label=f"ours — detection precision, fleet {fleet}")
        feas = [(i, c) for i, c in pts if c["krum_feasible"]]
        a2.plot([i for i, _ in feas],
                [c["krum_valid"] / c["krum_rounds"] for _, c in feas],
                mk + "--", color=THIRD_C, lw=2,
                label=f"ours — Krum round validity, fleet {fleet}")
    for i, c in [(i, c) for i, p in enumerate(pens) for c in SW.CELLS
                 if not c["krum_feasible"] and abs(c["penetration"] - p) < 1e-9]:
        a2.annotate("no rounds\n(below Krum's floor)", (i, 0.80), fontsize=7,
                    color=MUTED, ha="center")
    a2.set_xticks(x, [f"{p:.0%}" for p in pens])
    a2.set_ylim(0.75, 1.03)
    a2.set_ylabel("ours (fraction)", fontsize=9, color=INK2)
    a2.set_xlabel("attacker penetration", fontsize=9, color=INK2)
    a2.set_title("This work [M] — detection and FL both hold", fontsize=10.5,
                 color=INK)
    _style(a2)
    a2.legend(fontsize=7.2, frameon=False, loc="lower left")

    fig.suptitle("The shared experimental protocol — penetration x fleet size",
                 fontsize=12, color=INK)
    _caption(fig, "[X] THE TWO PANELS DO NOT SHARE AN AXIS AND MUST NOT BE "
                  "SUBTRACTED. FL-TP is trajectory PREDICTION scored with an "
                  "ordinal tolerance; ours is misbehaviour detection. The "
                  "comparable finding is the SHAPE.")
    _finish(fig, out)


def fig_crypto_escalation(out: Path, jsonp: Path) -> None:
    """Fig. 13 — what crypto-agility actually costs, decomposed.

Two panels: latency (log, because the modes differ by ~2 orders) and wire
size. The reportable content is the SHAPE — the escalation is almost
entirely signing, verification gets CHEAPER, and the post-quantum KEM is
negligible in both modes.
"""
    if not jsonp.exists():
        print("skip fig13 — no crypto JSON"); return
    d = json.loads(jsonp.read_text(encoding="utf-8"))
    t = {k: _stat(v) for k, v in d["timings"].items()}     # MEDIAN — see _stat
    e = d["end_to_end"]

    parts = [
        ("signature", THEIRS_C, t["ECDSA P-256 sign"], t["FALCON-1024 sign"]),
        ("KEM encapsulate", OURS_C, t["ML-KEM-768 encapsulate"],
         t["ML-KEM-1024 encapsulate"]),
        ("AEAD encrypt", THIRD_C, t["AES-256-GCM encrypt"],
         t["XChaCha20-Poly1305 encrypt"]),
    ]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.0, 4.8),
                                 gridspec_kw={"width_ratios": [1.65, 1]})

    x = np.arange(2)
    w = 0.24
    for k, (name, c, n, s) in enumerate(parts):
        vals = [n, s]
        a1.bar(x + (k - 1) * w, vals, w * 0.9, color=c, label=name)
        for xi, v in zip(x + (k - 1) * w, vals):
            # Adaptive precision: on a fast host the AEAD row is ~4e-4 and
            # a fixed 3 decimals renders it as "0.000", which reads as zero.
            lab = f"{v:.3f}" if v >= 0.01 else f"{v:.4f}"
            a1.text(xi, v * 1.15, lab, ha="center", fontsize=7.4, color=INK2)
    a1.set_yscale("log")
    # Headroom for the tallest bar's value label AND the legend above it.
    a1.set_ylim(top=max(t["FALCON-1024 sign"], t["ECDSA P-256 sign"]) * 60)
    a1.set_xticks(x, ["MODE_NORMAL\n(steady state, 10 Hz)",
                      "MODE_SECURE\n(transient, 2 Hz by design)"], fontsize=9)
    a1.set_ylabel("MEDIAN ms per message, log scale", fontsize=9, color=INK2)
    a1.set_title("Send-path cost by primitive\n"
                 "the escalation is almost ENTIRELY the signature",
                 fontsize=10.5, color=INK)
    _style(a1)
    a1.legend(fontsize=8, frameon=False, loc="upper left")

    # ONE series here (wire size by mode), so ONE hue. Using the left panel's
    # primitive colours would make blue mean two different things across the
    # figure.
    for i, val in enumerate([e["normal"]["wire_bytes"],
                             e["secure"]["wire_bytes"]]):
        a2.bar(i, val, 0.5, color=OURS_C)
        a2.text(i, val + e["secure"]["wire_bytes"] * 0.025, f"{val:,} B",
                ha="center", fontsize=9.5, color=INK, fontweight="bold")
    # Both threshold labels go in the white gap BETWEEN the bars (x=0.5),
    # which is clear all the way up — anywhere else they land on a bar.
    a2.axhline(1500, color=BAD_C, lw=1.4, ls="--")
    a2.text(0.5, 1500 - e["secure"]["wire_bytes"] * 0.085,
            "1500 B Ethernet MTU", fontsize=7.6, color=BAD_C, ha="center")
    a2.axhline(2048, color=MUTED, lw=1.2, ls=":")
    a2.text(0.5, 2048 + e["secure"]["wire_bytes"] * 0.022, "2048 B CAN-XL",
            fontsize=7.6, color=MUTED, ha="center")
    a2.set_xticks([0, 1], ["MODE_NORMAL", "MODE_SECURE"], fontsize=9)
    a2.set_ylabel("wire bytes per message", fontsize=9, color=INK2)
    a2.set_ylim(0, e["secure"]["wire_bytes"] * 1.2)
    a2.set_title(f"Wire size — {e['secure']['wire_bytes']/e['normal']['wire_bytes']:.1f}x, "
                 f"and it fragments", fontsize=10.5, color=INK)
    _style(a2)

    fig.suptitle("The cost of crypto-agility, measured end to end",
                 fontsize=12, color=INK)
    _caption(fig,
             f"[M] {_host_of(d)}, MEDIAN of {d.get('iterations', '?')} "
             f"iterations after 3 warm-up calls. Median, not mean: FALCON "
             f"signing is rejection-sampling based and its mean chases the "
             f"tail.\nSustained-LOAD figures (T26, fig14) keep the mean, "
             f"because total CPU time over N messages is N x the mean. Sizes "
             f"are identical across every recorded run; latencies are not — "
             f"see T40.")
    _finish(fig, out)


def fig_hardware_feasibility(out: Path) -> None:
    """Fig. 14 — the projection onto published automotive silicon.

Each mode at ITS OWN cadence, which is the whole point: MODE_SECURE
throttles to 2 Hz by design, and costing it at 10 Hz overstates its load
5x — the error that once produced 'FALCON-1024 does not fit'.
"""
    from benchmark import paper3_reference as P3

    tgts = ["Raspberry Pi 4", "Raspberry Pi 2", "Aurix TC375 LK",
            "Renesas R7F7015032"]
    wrong = [P3.feasibility("FALCON-1024", "Kyber1024", t,
                            bsm_hz=P3.NORMAL_MODE_HZ)["total_load"]
             for t in tgts]
    right = [P3.feasibility("FALCON-1024", "Kyber1024", t,
                            bsm_hz=P3.SECURE_MODE_HZ)["total_load"]
             for t in tgts]

    y = np.arange(len(tgts))
    fig, ax = plt.subplots(figsize=(9.6, 4.6))
    ax.barh(y + 0.19, wrong, 0.36, color=THEIRS_C,
            label="costed at 10 Hz — the WRONG question")
    ax.barh(y - 0.19, right, 0.36, color=OURS_C,
            label="at MODE_SECURE's own 2 Hz cadence")
    for i, (a, b) in enumerate(zip(right, wrong)):
        ax.text(a * 1.12, i - 0.19, f"{a:.2f}", va="center", fontsize=8,
                color=INK2)
        ax.text(b * 1.12, i + 0.19, f"{b:.1f}", va="center", fontsize=8,
                color=INK2)
    ax.axvline(1.0, color=BAD_C, lw=1.6, ls="--")
    # y is INVERTED below, so a small y sits at the TOP and would land in the
    # title. Anchor it just under the last bar instead.
    ax.text(1.06, len(tgts) - 0.44, "one core", fontsize=8, color=BAD_C,
            va="center")
    ax.set_xscale("log")
    ax.set_yticks(y, [f"{t}\n[{P3.TARGETS[t]['class']}]" for t in tgts],
                  fontsize=8.5)
    ax.invert_yaxis()
    ax.set_xlabel("projected CPU load, fraction of one core (log scale)",
                  fontsize=9, color=INK2)
    ax.set_title("Projected MODE_SECURE load on published automotive targets\n"
                 "the two application-core parts fit at the design cadence; "
                 "the MCUs do not", fontsize=11.5, color=INK)
    _style(ax, axis="x")
    # Below the axis: every in-plot corner is occupied by a bar on a log scale
    # spanning three decades.
    ax.legend(fontsize=8, frameon=False, ncol=2, loc="upper center",
              bbox_to_anchor=(0.5, -0.16))
    _caption(fig,
             "[X] AN ARITHMETIC PROJECTION, NOT A MEASUREMENT — our operation "
             "counts x their published per-operation times. We have never run "
             "on automotive silicon.\nECDH is excluded (Rathweg et al. publish "
             "none), so every bar is a LOWER BOUND. The stated target is NXP "
             "S32G-class, architecturally BETWEEN the two Pi rows.")
    _finish(fig, out)


def fig_dt_skew(out: Path) -> None:
    """Fig. 15 — the train/serve clock skew behind the false positives.

The clearest single picture of this project's main limitation: training
is a metronome and runtime is a smear, and three features built on that
gap carry 13% of Stage 1's split gain.
"""
    import project_record as PR
    p = RESULTS / "dt_reference.json"
    if not p.exists():
        print("skip fig15 — no dt_reference.json"); return
    dt = json.loads(p.read_text(encoding="utf-8"))
    buckets = list(dt["pooled"]["buckets"])
    pooled = [dt["pooled"]["buckets"][b] for b in buckets]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.0, 4.4),
                                 gridspec_kw={"width_ratios": [1.5, 1]})
    x = np.arange(len(buckets))
    a1.bar(x, pooled, 0.62, color=OURS_C)
    for i, v in enumerate(pooled):
        if v > 0:
            # "0.00%" on a 4e-6 bar reads as zero and is not what the bar says.
            lab = f"{v:.1%}" if v >= 0.5 else (f"{v:.2%}" if v >= 1e-4
                                              else "<0.01%")
            a1.text(i, max(v, 1e-5) * 1.25, lab, ha="center", fontsize=7.6,
                    color=INK2)
    a1.set_yscale("log")
    a1.set_ylim(1e-6, 3)
    a1.set_xticks(x, buckets, fontsize=8, rotation=20)
    a1.set_xlabel("dt_sender bucket (seconds between messages)", fontsize=9,
                  color=INK2)
    a1.set_ylabel("share of TRAINING messages, log", fontsize=9, color=INK2)
    a1.set_title("Training: a metronome\n"
                 f"p50 = {dt['pooled']['p50']:.4f} s, "
                 f"{dt['pooled']['buckets']['0.8-1.25']:.1%} in one bucket",
                 fontsize=10.5, color=INK)
    _style(a1)

    tr = PR.DT_SKEW["training_in_band_frac"]
    rl, rh = PR.DT_SKEW["runtime_in_band_frac"]
    a2.bar([0], [tr], 0.5, color=OURS_C)
    a2.bar([1], [(rl + rh) / 2], 0.5, color=THEIRS_C,
           yerr=[[(rl + rh) / 2 - rl], [rh - (rl + rh) / 2]],
           capsize=6, ecolor=INK2)
    a2.text(0, tr + 0.03, f"{tr:.1%}", ha="center", fontsize=11,
            fontweight="bold", color=INK)
    a2.text(1, rh + 0.06, f"{rl:.0%}-{rh:.0%}", ha="center", fontsize=11,
            fontweight="bold", color=INK)
    a2.set_xticks([0, 1], ["training\n(simulated clock)",
                           "runtime\n(wall clock)"], fontsize=9)
    a2.set_ylim(0, 1.15)
    a2.set_ylabel("fraction inside the 0.8-1.25 s band", fontsize=9,
                  color=INK2)
    a2.set_title("Runtime: a smear", fontsize=10.5, color=INK)
    _style(a2)

    fig.suptitle("Both fields are called `rcvTime_ns` — which is why the code "
                 "does not say so", fontsize=11.5, color=INK)
    _caption(fig,
             "L10, CLOSED as a characterised limitation. 14% of runtime "
             "observations land in a range training never saw, and the three "
             "dt_sender features carry 13.08% of Stage 1's split gain.\n"
             "A limitation of SIMULATION-TRAINED misbehaviour detection, not "
             "of this model: ETSI EN 302 637-2 allows 100-1000 ms CAM "
             "intervals and the dataset uses a fixed 1.0 s.")
    _finish(fig, out)


def fig_thread_study(out: Path) -> None:
    """Fig. 16 — one thread is optimal, and more is monotonically worse.

A 2,300x regression caused by a container seeing the HOST's core count.
Worth a figure because the shape is counter-intuitive and the lesson
generalises: `cpus: N` is a bandwidth limit, not a CPU mask.
"""
    import project_record as PR
    ts = PR.THREAD_STUDY
    ks = sorted(ts)
    mid = [sum(ts[k]["stage2_ms"]) / 2 for k in ks]
    lo = [ts[k]["stage2_ms"][0] for k in ks]
    hi = [ts[k]["stage2_ms"][1] for k in ks]

    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    ax.plot(ks, mid, "o-", color=OURS_C, lw=2, markersize=8)
    ax.fill_between(ks, lo, hi, color=OURS_C, alpha=0.15)
    for k, v in zip(ks, mid):
        ax.annotate(f"{v:,.1f} ms", (k, v), textcoords="offset points",
                    xytext=(0, 11), ha="center", fontsize=8.5, color=INK2)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(ks, [str(k) for k in ks], fontsize=9)
    ax.set_xlabel("PyTorch threads, at a FIXED `cpus: 1.0` quota", fontsize=9,
                  color=INK2)
    ax.set_ylabel("Stage 2 forward pass, ms (log)", fontsize=9, color=INK2)
    ax.set_title("More threads is always worse — monotonically\n"
                 "1 thread 1.6-1.7 ms against 24 threads at 136-560 ms",
                 fontsize=11.5, color=INK)
    _style(ax)
    ax.set_xlim(0.85, 34)          # headroom so the last value label fits
    ax.annotate("CFS throttling:\n41-168 events,\n76-243 s stalled",
                (24, 300), xytext=(5, 340), fontsize=8, color=BAD_C,
                arrowprops=dict(arrowstyle="->", color=BAD_C, lw=1.2))
    _caption(fig,
             "`cpus: 1.0` is a BANDWIDTH limit, not a CPU mask — "
             "os.cpu_count() still reported the host's 24 cores and PyTorch "
             "sized its pool from that.\nFixed by common/cpu_budget.{sh,py}. "
             "At the worst cell this was a ~2,300x regression: 5,077-5,354 ms "
             "-> 2.3 ms, 877 replay discards -> 0.")
    _finish(fig, out)


def fig_krum_separation(out: Path) -> None:
    """Fig. 17 — Krum's honest-vs-poisoner margin in all three FL experiments.

The one chart that tells the whole FL story, including the case Krum
LOSES. Coordinated poisoners score exactly 0.0000, so on a log axis they
are drawn as a floor marker with a label — never as a bar that would
imply a small positive value.
"""
    import sweep_results as SW

    mb = SW.MAJORITY_BYZANTINE["cell_b"]
    cp = SW.COORDINATED_POISONING["collapse_off"]
    s1 = SW.STRENGTH_CURVE[0]
    exps = [
        ("Sweep cell\n10v / 25%\n(2 poisoners)", s1["benign_min"],
         s1["poisoner_min"], "argmin picks BENIGN", True),
        ("Majority Byzantine\n9 poisoners, 1 honest\n(uncoordinated)",
         mb["honest_score_mean"], mb["poisoner_min_mean"],
         "argmin picks HONEST", True),
        ("COORDINATED\n9 identical poisoners\n(collapse OFF)",
         cp["honest_score"], cp["poisoner_score"],
         "argmin would pick a POISONER", False),
    ]
    x = np.arange(len(exps))
    fig, ax = plt.subplots(figsize=(9.4, 5.2))
    w = 0.32
    for i, (lab, honest, pois, verdict, ok) in enumerate(exps):
        ax.bar(i - w / 2 - 0.012, honest, w, color=OURS_C, zorder=3,
               label="honest / benign score (min)" if i == 0 else None)
        ax.text(i - w / 2, honest * 1.2, f"{honest:,.2f}", ha="center",
                fontsize=8.5, color=INK2)
        if pois > 0:
            ax.bar(i + w / 2 + 0.012, pois, w, color=THEIRS_C, zorder=3,
                   label="poisoner score (min)" if i == 0 else None)
            ax.text(i + w / 2, pois * 1.2, f"{pois:,.2f}", ha="center",
                    fontsize=8.5, color=INK2)
        else:
            ax.scatter([i + w / 2], [0.012], marker="v", s=110, color=BAD_C,
                       zorder=5)
            ax.text(i + w / 2, 0.02, "EXACTLY\n0.0000", ha="center",
                    fontsize=8.5, color=BAD_C, fontweight="bold")
        # The verdict goes in the HEADROOM above the bars, not at the baseline
        # where it would sit on top of them. Axes-fraction y, so the log scale
        # cannot move it.
        ax.text(i, 0.80, verdict, ha="center", fontsize=9,
                transform=ax.get_xaxis_transform(),
                color=GOOD_C if ok else BAD_C, fontweight="bold")
    ax.set_yscale("log")
    ax.set_ylim(0.003, 1e4)
    ax.set_xticks(x, [e[0] for e in exps], fontsize=8.8)
    ax.set_ylabel("Krum score, log scale (lower wins — Krum takes the ARGMIN)",
                  fontsize=9, color=INK2)
    ax.set_title("Krum's margin in three regimes — including the one it loses",
                 fontsize=11.5, color=INK)
    _style(ax)
    ax.legend(fontsize=8.5, frameon=False, loc="upper left")
    _caption(fig,
             "Coordinated identical updates sit at pairwise distance 0, form "
             "the tightest cluster obtainable, and DEFEAT Krum's scoring "
             "189-to-0.\nWhat stopped them is two structural gates (duplicate "
             "collapse, tie detection), not the score: 0 poisoners selected "
             "and 0 checkpoints written in every cell.")
    _finish(fig, out)


def fig_sybil_gate(out: Path) -> None:
    """Fig. 18 — the consequence gate against multi-identity Sybil: a cliff.

Sequential single hue on a magnitude (event count). The finding is that
every `min_det >= 2` cell is EXACTLY zero out to two minutes — a cliff,
not a gradient — so this is a TIMESCALE problem and the adversary sets
the parameter.
"""
    import sweep_results as SW
    g = SW.SYBIL_BLACKLIST_GRID
    wins = list(g["windows_s"])
    mds = sorted(g["events"])
    M = np.array([[g["events"][m][w] for w in wins] for m in mds], float)

    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seqblue", SEQ)

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    im = ax.imshow(M, cmap=cmap, aspect="auto", vmin=0, vmax=M.max())
    for i in range(len(mds)):
        for j in range(len(wins)):
            v = M[i, j]
            ax.text(j, i, f"{v:,.0f}", ha="center", va="center", fontsize=9.5,
                    color=SURFACE if v > M.max() * 0.55 else INK,
                    fontweight="bold" if v == 0 else "normal")
    ax.set_xticks(range(len(wins)), [f"{w} s" for w in wins], fontsize=9)
    ax.set_yticks(range(len(mds)), [f"min_det = {m}" for m in mds], fontsize=9)
    ax.set_xlabel("BLACKLIST_WINDOW_S", fontsize=9, color=INK2)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks(np.arange(-.5, len(wins), 1), minor=True)
    ax.set_yticks(np.arange(-.5, len(mds), 1), minor=True)
    ax.grid(which="minor", color=SURFACE, lw=2)
    ax.tick_params(which="minor", length=0)
    sm, sw = g["shipped_setting"]
    ax.add_patch(plt.Rectangle((wins.index(sw) - 0.5, mds.index(sm) - 0.5), 1, 1,
                               fill=False, edgecolor=BAD_C, lw=2.5))
    # INSIDE the highlighted cell — placed outside it, this label lands in a
    # neighbouring row and reads as marking the wrong setting.
    ax.text(wins.index(sw), mds.index(sm) + 0.30, "SHIPPED DEFAULT",
            ha="center", fontsize=7.4, color=BAD_C, fontweight="bold")
    ax.set_title("Consequence-gate events under multi-identity Sybil — "
                 "a cliff, not a gradient\n"
                 "every `min_det >= 2` cell is EXACTLY zero out to 120 s",
                 fontsize=11, color=INK, pad=22)
    _caption(fig,
             "Identical at thresholds 0.9900 and 0.9950, so it is not a "
             "confidence problem. It is a TIMESCALE problem: doubling the "
             "phantom count doubles the window needed, so the ADVERSARY sets "
             "the parameter.\nDetection works (99.7% stage1_only, 162 "
             "phantoms flagged); the consequence layer produced 0 blacklists. "
             "Counts are an UPPER BOUND — the replay reproduces the decision, "
             "not the consequence.")
    _finish(fig, out)


# ═════════════════════════════════════════════════════════════════════════════
# H.99 — the three SCHEMATIC figures (architecture, data flow, threat model).
#
# These are the only figures in this file that are not plots of measured data,
# and they are held to a different rule: a schematic earns its place by showing
# a MECHANISM the prose cannot state compactly, never by decorating a section.
# Each therefore carries real measured numbers at the points where a reader
# would otherwise ask "how much?" or "how well?".
#
# Colour keeps its meaning across all three: blue = benign / this system,
# orange = adversary, aqua = shared infrastructure, red = the adversary's reach.
# ═════════════════════════════════════════════════════════════════════════════
# The four schematic fills (BOX_FILL / ATK_FILL / INF_FILL / NEU_FILL) and
# BAD_FILL are bound by apply_theme(), which carries a dark-surface variant of
# each. A hardcoded copy lived here until H.101 and would have overridden the
# dark theme with light-pink and pale-blue washes — the same shadowing bug the
# main palette block had. Do not reintroduce one.


#: One text line, in axes fraction. Everything below derives from it, so a box
#: can never be too small for its content — which is how the first draft of
#: these three figures failed: heights were hand-tuned and every box overflowed.
LINE_H = 0.034
PAD_TOP = 0.062      # title baseline to first body line
PAD_BOT = 0.022


def _box_h(lines) -> float:
    """The height a box NEEDS for its content. Never pass a literal height."""
    return PAD_TOP + PAD_BOT + LINE_H * max(len(lines), 1)


def _box(ax, x, top, w, title, lines=(), fill=None, edge=None,
         lw=1.4, fs=8.0, title_fs=9.0, ls="-", h=None):
    # Resolved at CALL time, not definition time. Python binds default
    # arguments once, at `def`, which was before apply_theme() had bound any
    # colour — so a themed default silently became the empty string.
    """Draw a titled box anchored at its TOP edge, sized to its content.

    Anchoring at the top and deriving the height is what makes a stack of
    boxes with different line counts line up without arithmetic in the caller.
    Returns (bottom, height) so callers can chain.
    """
    from matplotlib.patches import FancyBboxPatch
    fill = BOX_FILL if fill is None else fill
    edge = OURS_C if edge is None else edge
    h = h if h is not None else _box_h(lines)
    y = top - h
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.008,rounding_size=0.015",
                                linewidth=lw, edgecolor=edge, facecolor=fill,
                                linestyle=ls, zorder=2))
    ax.text(x + w / 2, top - 0.018, title, ha="center", va="top",
            fontsize=title_fs, fontweight="bold", color=INK, zorder=3)
    for i, ln in enumerate(lines):
        ax.text(x + 0.018, top - PAD_TOP - i * LINE_H, ln, ha="left",
                va="top", fontsize=fs, color=INK2, zorder=3)
    return y, h


def _arrow(ax, p0, p1, label="", color=None, style="-|>", lw=1.5, fs=7.2,
           rad=0.0, dashed=False, lab_dy=0.014, ha="center"):
    color = color or MUTED
    ax.annotate("", xy=p1, xytext=p0, zorder=4,
                arrowprops=dict(arrowstyle=style, lw=lw, color=color,
                                shrinkA=2, shrinkB=2,
                                linestyle="--" if dashed else "-",
                                connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 + lab_dy, label,
                ha=ha, va="bottom", fontsize=fs, color=color, zorder=5)


def _canvas(w, h, title, subtitle=""):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_title(title + ("\n" + subtitle if subtitle else ""),
                 fontsize=12, color=INK, pad=8)
    return fig, ax


def fig_architecture(out):
    """Fig. 19 - the deployed architecture.

The one thing this must show, because it is the design's central claim and
prose keeps under-selling it: there is NO shared gateway and NO central
crypto manager. Every vehicle holds its own detector, its own crypto switch
and its own network controller, and the ONLY central element is the FL
server - which aggregates Stage 2 and nothing else.
"""
    fig, ax = _canvas(12.0, 7.2,
                      "Deployed architecture - one image, role by env var, "
                      "no shared gateway",
                      "every runtime number in this work comes from these "
                      "containers over Redis pub/sub, never a simulator")

    _box(ax, 0.010, 0.905, 0.30, "BENIGN VEHICLE  x N",
         ["generator - replays REAL recorded senders",
          "ids_inference - Stage 1 gate + Stage 2 naming",
          "crypto_switch - ECDSA/FALCON, ML-KEM, AEAD",
          "network_controller - OWN mode, OWN blacklist",
          "fl client - Stage 2 only"], fs=7.8)
    _box(ax, 0.010, 0.545, 0.30, "ATTACKER  x M",
         ["same image, ROLE=attacker",
          "replays recorded ATTACK rows (15 types)",
          "fl_poisoning - label flip, magnitude- and",
          "   coordination-controlled"],
         fill=ATK_FILL, edge=THEIRS_C, fs=7.8)

    _box(ax, 0.375, 0.905, 0.235, "REDIS  pub/sub",
         ["channels:",
          "  - BSM broadcast",
          "  - crypto-mode signalling",
          "  - alerts / blacklist",
          "",
          "many-to-many, so no",
          "per-vehicle connection",
          "management"],
         fill=INF_FILL, edge=THIRD_C, fs=7.8)

    _box(ax, 0.680, 0.905, 0.31, "FL SERVER",
         ["Flower + Krum + FedProx",
          "aggregates STAGE 2 ONLY - a tree",
          "   ensemble has no weight vector",
          "   for Krum to operate on"],
         fill=INF_FILL, edge=THIRD_C, fs=7.8)
    _box(ax, 0.680, 0.640, 0.31, "IMAGE / MOUNTS",
         ["model/ COPYed IN, read-only:",
          "   stage1_gbt.txt, stage2_tcn.pt",
          "dataset/flat mounted READ-ONLY",
          "   REPLAY_SPLIT=Test, highway_7"],
         fill=NEU_FILL, edge=MUTED, fs=7.8)

    _arrow(ax, (0.312, 0.800), (0.373, 0.800), "signed + encrypted BSMs",
           OURS_C)
    _arrow(ax, (0.373, 0.735), (0.312, 0.735), "neighbours' BSMs", OURS_C,
           lab_dy=-0.040)
    _arrow(ax, (0.315, 0.480), (0.373, 0.620), "attack BSMs", THEIRS_C,
           rad=-0.15, lab_dy=-0.052)
    _arrow(ax, (0.612, 0.800), (0.678, 0.800), "encrypted state_dict", THIRD_C)
    _arrow(ax, (0.678, 0.735), (0.612, 0.735), "selected global model",
           THIRD_C, lab_dy=-0.040)
    # NO arrow from IMAGE/MOUNTS. An earlier draft drew one to the FL server,
    # which asserts something false: the read-only mounts and the COPYed model
    # artifacts serve the VEHICLE containers. Adjacency plus the caption say it
    # without claiming a data path that does not exist.

    # This block sits in the band BELOW the attacker box (which bottoms out
    # near y=0.325) and ABOVE the summary box at 0.235. Centring it higher
    # overlapped the attacker box.
    ax.text(0.655, 0.320, "NO shared gateway.   NO central crypto manager.",
            ha="center", fontsize=12.5, fontweight="bold", color=BAD_C)
    ax.text(0.655, 0.285,
            "Each vehicle detects, escalates its own crypto mode, broadcasts "
            "the change, and times out back on its own.",
            ha="center", va="top", fontsize=8.8, color=INK2)

    _box(ax, 0.010, 0.235, 0.98,
         "WHAT IS CENTRAL, WHAT IS NOT - the distinction the whole design "
         "rests on",
         ["CENTRAL:  Stage 1, trained once and shipped FROZEN inside the image "
          "(read-only at runtime, never mutated by FL)  |  the FL server's "
          "Krum selection over Stage 2 weights",
          "PER VEHICLE:  every detection verdict  |  every crypto-mode "
          "escalation and its timeout  |  every blacklist entry  |  the local "
          "Stage 2 training that feeds federation"],
         fill=NEU_FILL, edge=MUTED, fs=8.0, title_fs=8.8)

    _caption(fig, "Both crypto modes are HYBRID - classical ECDH AND a "
                  "post-quantum KEM - so ECC is not a fallback. The FL channel "
                  "is encrypted at the application layer.")
    _finish(fig, out)


def fig_pipeline(out):
    """Fig. 20 - the receive path, annotated with where the errors are.

A data-flow diagram is usually decoration. This one is not, because it
carries the measurement that reframes the whole detection story: 85.2% of
all errors occur at the Stage 1 gate and 5.2% at Stage 2 naming. Drawn
without those numbers it would say nothing the prose cannot.
"""
    fig, ax = _canvas(12.6, 7.6,
                      "The receive path, and where the errors actually are",
                      "every annotation is MEASURED - offline at Stage 1 "
                      "threshold 0.9681, runtime at 0.9950")

    top = 0.845
    stages = [
        (0.010, 0.150, "inbound BSM",
         ["verify + decrypt", "identity bound to", "the signing key"],
         INF_FILL, THIRD_C),
        (0.185, 0.150, "features",
         ["streaming engine", "27 = 25 numeric", "+ 2 categorical"],
         NEU_FILL, MUTED),
        (0.360, 0.165, "STAGE 1  gate",
         ["LightGBM, binary", "FROZEN - never", "mutated by FL"],
         BOX_FILL, OURS_C),
        (0.550, 0.165, "STAGE 2  naming",
         ["TCN, 14-way", "window = 15 msgs", "1.6-1.7 ms  [M]"],
         BOX_FILL, OURS_C),
        (0.740, 0.180, "verdict",
         ["exact subtype 79.8%", "family        92.7%", "both logged per msg"],
         BOX_FILL, OURS_C),
    ]
    bot = h = None
    for x, w, t, lns, f, e in stages:
        bot, h = _box(ax, x, top, w, t, lns, fill=f, edge=e, fs=7.6)
    mid = bot + h / 2
    for x0, x1 in ((0.160, 0.183), (0.335, 0.358), (0.525, 0.548),
                   (0.715, 0.738)):
        _arrow(ax, (x0, mid), (x1, mid), "", MUTED)

    _arrow(ax, (0.4425, bot), (0.4425, 0.545), "", BAD_C, lw=2.0)
    ax.text(0.452, 0.585, "benign  ->  dropped", fontsize=7.8, color=INK2)
    # BAD_FILL, not a literal: the theme carries a dark-surface variant of this
    # wash, and a hardcoded light pink renders as a glaring panel on dark.
    _box(ax, 0.330, 0.545, 0.225, "STAGE 1 MISSES",
         ["231,461 attacks pass the", "gate unflagged", "",
          "85.2% of ALL errors"],
         fill=BAD_FILL, edge=BAD_C, fs=7.8)

    _arrow(ax, (0.6325, bot), (0.6325, 0.545), "", THEIRS_C, lw=2.0)
    _box(ax, 0.575, 0.545, 0.20, "STAGE 2 MISNAMES",
         ["wrong sibling, usually", "inside the SAME family", "",
          "5.2% of all errors"],
         fill=ATK_FILL, edge=THEIRS_C, fs=7.8)

    _box(ax, 0.790, 0.545, 0.20, "consequence gate",
         ["3 detections / 10 s ->", "blacklist, alert, crypto", "escalation",
          "precision 1.0000"],
         fill=INF_FILL, edge=THIRD_C, fs=7.8)
    _arrow(ax, (0.885, bot), (0.885, 0.547), "", THIRD_C, lw=1.8)

    _box(ax, 0.010, 0.545, 0.29, "replay buffer -> FL",
         ["SCALED windows (H.56)", "continual trainer", "Stage 2 state_dict",
          "-> Krum + FedProx"],
         fill=INF_FILL, edge=THIRD_C, fs=7.8)
    # Route the FL feedback in the CLEAR BAND between the two rows. An earlier
    # draft ran it at y=0.395, straight through the STAGE 1 MISSES box.
    _arrow(ax, (0.548, 0.600), (0.302, 0.600), "windows -> local training",
           THIRD_C, dashed=True, lab_dy=0.012)

    _box(ax, 0.330, 0.305, 0.66, "THE STAGE1_ONLY CASE - correct, not a bug",
         ["trafficCongestionSybil sends ~1 message per phantom identity, so a "
          "15-message window never",
          "fills and the runtime verdict is 'unknown'. Offline, a separate "
          "non-windowed classifier names it."],
         fill=NEU_FILL, edge=MUTED, fs=7.8, title_fs=8.6)

    # Below the STAGE1_ONLY box, which bottoms out near y=0.153.
    ax.text(0.50, 0.115,
            "The naming stage is NOT the bottleneck - detection is.",
            ha="center", fontsize=12, fontweight="bold", color=INK)
    ax.text(0.50, 0.075,
            "Sixteen times as much error mass sits at the Stage 1 gate as at "
            "Stage 2 naming, so a better classifier cannot move the headline.",
            ha="center", va="top", fontsize=8.8, color=INK2)
    ax.text(0.50, 0.035,
            "This is also why runtime RECALL is not derivable: a vehicle logs "
            "verdicts, not the attacker messages it never flagged.",
            ha="center", va="top", fontsize=8.8, color=INK2)

    _caption(fig, "Error split computed from the shipped 16x16 confusion "
                  "matrix; naming rates from 6,815 attributed runtime "
                  "verdicts; Stage 2 latency measured under a 1-core quota.")
    _finish(fig, out)


def fig_threat_model(out):
    """Fig. 21 - the adversary, by surface, with the result on each.

The adversary is described across three separate result sections and is
never defined in one place. This is that place. Each band names what the
attacker controls and the outcome - including the one surface where the
defence is DEFEATED, which a threat model reporting only successes hides.
"""
    fig, ax = _canvas(12.6, 8.2,
                      "Threat model - three surfaces, and what was measured "
                      "on each",
                      "the adversary is a set of REAL containers in every "
                      "case, never an analytical model")

    _box(ax, 0.010, 0.990, 0.98,
         "WHAT THE ADVERSARY CANNOT DO - the boundary every claim rests on",
         ["forge another vehicle's signature (identity keys are per-process, "
          "never shared)  |  read the FL channel (encrypted at the application "
          "layer)  |  modify the frozen Stage 1 artifact",
          "PROVISIONING IS NOT MODELLED: the Sybil phantoms share one process, "
          "one keypair and one Redis connection, so the identity surface "
          "reproduces the DETECTION-side structure only"],
         fill=NEU_FILL, edge=MUTED, fs=8.0, title_fs=8.8)

    bands = [
        ("MESSAGE surface", 0.805,
         ["controls the content of its own BSMs",
          "replays REAL recorded attack rows -",
          "   15 attack types, not synthesised",
          "swept at 25 / 50 / 75% penetration"],
         ["156,763 verdicts, 52 false positives",
          "precision 0.9990 - 1.0000",
          "per-class detection 69.6 - 98.2%",
          "zero replay discards"],
         "DETECTED", GOOD_C),
        ("FEDERATED-LEARNING surface", 0.565,
         ["controls its own Stage 2 update",
          "attack magnitude s in (0, 1]",
          "and whether poisoners COORDINATE",
          "   (a shared seed -> identical bytes)"],
         ["0 poisoners selected in 3,516 rounds",
          "BUT coordinated: Krum's scoring is",
          "   DEFEATED 189-to-0 - nine at 0.0000",
          "stopped by REFUSAL, not by selection"],
         "MIXED", THEIRS_C),
        ("IDENTITY surface", 0.325,
         ["controls how many pseudonyms it uses",
          "300 phantoms, ~1 message each",
          "   (44,408 available in the data)",
          "the adversary sets the TIMESCALE"],
         ["detection works: 99.7% stage1_only",
          "consequence layer does NOT fire:",
          "   0 blacklists, 0 crypto escalations",
          "remedy named, not implemented"],
         "PARTIAL", BAD_C),
    ]
    for name, top, caps, result, verdict, col in bands:
        _box(ax, 0.010, top, 0.355, name, caps, fill=ATK_FILL,
             edge=THEIRS_C, fs=7.8)
        _box(ax, 0.470, top, 0.395, "measured outcome", result,
             fill=BOX_FILL, edge=OURS_C, fs=7.8)
        y = top - _box_h(caps) / 2
        _arrow(ax, (0.368, y), (0.468, y), "", THEIRS_C, lw=2.2)
        ax.text(0.930, y, verdict, ha="center", va="center", fontsize=11,
                fontweight="bold", color=col)

    # Below the last band, which bottoms out at 0.325 - 0.22 = 0.105.
    ax.text(0.50, 0.062,
            "The FL surface is the only one where a defence is defeated - and "
            "the reframing is the result:",
            ha="center", fontsize=9.2, color=INK2)
    ax.text(0.50, 0.018,
            "coordinated poisoning is a DENIAL-OF-SERVICE against the "
            "federated channel, not model corruption.",
            ha="center", fontsize=10.5, fontweight="bold", color=INK)

    _caption(fig, "Message surface swept at fleets of 10 and 20; FL surface "
                  "also run at 9 attackers against 1 benign. 0 checkpoints "
                  "were written in either coordinated cell, so the global "
                  "model was never corrupted in any configuration tested.")
    _finish(fig, out)


# ─────────────────────────────────────────────────────────────────────────────
# H.146 — FINDINGS 30 and 31. Four sections that had no figure until now.
#
# All module-driven: no Docker run, no re-measurement, and they build wherever
# the repo does.
# ─────────────────────────────────────────────────────────────────────────────
def fig_output_ceiling(out: Path) -> None:
    """Fig. 23 — the ceiling, and the two things that break it.

The whole result is that seven runs sit in a flat band regardless of how
many classes they were shown, so the band is drawn as a band and the
classes-shown count is annotated on each row rather than plotted: a
second axis would invite reading a correlation that is precisely what is
absent.
"""
    import collapse_results as CR

    rows = list(CR.EFFECTIVE_LABELS)
    names = [r[0] for r in rows]
    eff = [r[5] for r in rows]
    shown = [r[4] for r in rows]
    anchored = [r[3] for r in rows]
    trained = [r[2] for r in rows]

    y = list(range(len(rows)))[::-1]
    fig, ax = plt.subplots(figsize=(8.6, 5.4))

    lo, hi = CR.CEILING_BAND
    ax.axvspan(lo, hi, color=THEIRS_C, alpha=0.12, zorder=0)
    ax.axvline(CR.CRITERION["min_effective_labels"], color=MUTED, lw=1.2,
               ls=(0, (5, 3)), zorder=1)
    ax.text(CR.CRITERION["min_effective_labels"] + 0.12, len(rows) - 0.4,
            "pre-registered criterion", fontsize=8, color=MUTED, rotation=90,
            va="top")
    ax.text((lo + hi) / 2, 1,
            f"the ceiling, {lo:.1f}-{hi:.1f}", fontsize=8, color=THEIRS_C,
            ha="center", va="center", rotation=90)

    for yi, (n, e, sh, a, tr) in zip(y, zip(names, eff, shown, anchored,
                                            trained)):
        c = OURS_C if (a or not tr) else THEIRS_C
        ax.plot([0, e], [yi, yi], color=c, lw=2.0, alpha=0.55, zorder=2)
        ax.plot([e], [yi], "o", color=c, ms=7.5, zorder=3)
        ax.annotate(f"{e:.2f}", (e, yi), xytext=(9, 0),
                    textcoords="offset points", va="center", fontsize=8.5,
                    color=INK2)
        ax.annotate(f"{sh} shown", (0, yi), xytext=(4, 9),
                    textcoords="offset points", fontsize=7.2, color=MUTED)

    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=8.5)
    ax.set_xlim(0, 13.2)
    ax.set_xlabel("effective output labels  (exp of label entropy)")
    ax.set_title("Continual training caps Stage 2's output space\n"
                 "eleven runs; the seven that trained without the anchor sit in one band",
                 fontsize=11)
    _style(ax, axis="x")
    from matplotlib.lines import Line2D
    ax.legend(handles=[
        Line2D([], [], marker="o", ls="", color=THEIRS_C,
               label="continual training ON, no anchor"),
        Line2D([], [], marker="o", ls="", color=OURS_C,
               label="frozen, or ON with the rehearsal anchor")],
        fontsize=8.5, loc="upper right")
    _caption(fig, "[M] naming_drift.py over eleven captured runs (T45). The band "
                  "is an ABSOLUTE ceiling, not a proportional loss: the same "
                  "3.9-5.4 labels whether 4, 8 or 9 classes were shown. "
                  "`sweep 10v/0.75p` never trained because 7 attackers against "
                  "3 benign is below Krum's floor, so no round started and the "
                  "trainer fires between rounds.")
    _finish(fig, out)


def fig_no_threshold(out: Path) -> None:
    """Fig. 24 — the figure that REFUTES the threshold framing.

Dots, never a joined line: joining them would draw a trend the data does
not contain, which is the exact error this figure exists to correct.

ONLY ONE CLASS IS EVIDENCE. `naming_drift.py` prints its own rule beside
every table — read a class where it has three or more buckets, because a
class present only early and only late compares different campaigns as
well as different round counts. Exactly one class in the 1,114-round
session clears that bar, so exactly one is drawn as evidence and the
other two are drawn as what they are.
"""
    import collapse_results as CR

    cls, ev = CR.ROUND_AXIS_EVIDENCE
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.4, 4.4), sharey=True,
                                 gridspec_kw={"width_ratios": [1, 1]})

    mid = lambda lo, hi: (lo + hi) / 2
    xs = [mid(lo, hi) for lo, hi, _, _ in ev]
    ys = [v for _, _, _, v in ev]
    a1.plot(xs, ys, "o", color=OURS_C, ms=10, zorder=3)
    for (lo, hi, n, v), x in zip(ev, xs):
        a1.annotate(f"{v:g}%", (x, v), xytext=(0, 10),
                    textcoords="offset points", ha="center", fontsize=8.4,
                    color=INK2)
        a1.annotate(f"n={n}", (x, v), xytext=(0, -15),
                    textcoords="offset points", ha="center", fontsize=7.2,
                    color=MUTED)
    a1.set_xlim(0, 1160)
    a1.set_ylim(-8, 114)
    a1.set_yticks([0, 25, 50, 75, 100])
    a1.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    a1.set_xlabel("Krum rounds completed when the verdict was logged")
    a1.set_ylabel("exact subtype naming")
    a1.set_title(f"{cls} — the ONE class with 3+ buckets\n"
                 f"85, 100, 65, 100: no trend", fontsize=10.5)
    _style(a1)

    # the pooled sequence, which is a SHAPE and not a curve
    pooled = CR.ROUND_AXIS_POOLED
    px = [mid(lo, hi) if hi else -30 for lo, hi, _, _ in pooled]
    py = [v for _, _, _, v in pooled]
    a2.plot(px, py, "o", color=MUTED, ms=7, zorder=3)
    a2.set_xlim(-70, 1160)
    a2.set_xlabel("Krum rounds completed")
    a2.set_title("all classes pooled — the mix changes\n"
                 "per bucket, so this is a shape, not a curve", fontsize=10.5)
    _style(a2)

    fig.suptitle("There is no threshold: naming does not decay with round "
                 "count", fontsize=11.5)
    d = CR.DEGRADED_COLLAPSE
    _caption(fig, "[M] naming_drift.py on the 1,114-round session (FINDINGS "
                  "31.7). \"Good at 566, collapsed at 1,114\" is NOT a "
                  "threshold and must never be quoted as one; the round-"
                  "bisection run was cancelled rather than run. What differs "
                  f"between the two runs is the SIZE of the output space: "
                  f"{d['effective_labels']} effective labels from "
                  f"{d['classes_presented']} classes shown (ratio "
                  f"{d['ratio']}), with the top four labels taking "
                  f"{d['top4_share']}% of all verdicts (fig23)." + chr(10) +
                  "Two classes have too few buckets to be a trend and are not "
                  "plotted, but each refutes the framing on its own terms: " +
                  "; ".join(f"{n} {why}"
                            for n, _, why in CR.ROUND_AXIS_SUPPORT) + ".")
    _finish(fig, out, top=0.90)


def fig_anchor_recovery(out: Path) -> None:
    """Fig. 25 — collapsed, anchored and frozen on the same ten classes.

The shortfall is ONE class, and a per-class chart is the only form that
shows that; an aggregate bar would report 90.5% against 95.7% and hide
where the 5 points live.
"""
    import collapse_results as CR

    L, R = CR.LIKE_FOR_LIKE, CR.ANCHOR_RESIDUAL
    fig, (axL, axR) = plt.subplots(1, 2, figsize=(9.4, 4.3),
                                   gridspec_kw={"width_ratios": [1, 1.25]})

    # left: the three aggregates on the shared ten classes
    labels = ["collapsed", "anchored", "frozen\n(the ceiling)"]
    vals = [L["collapsed"], L["anchored"], L["frozen"]]
    cols = [THEIRS_C, OURS_C, THIRD_C]
    axL.bar(labels, vals, color=cols, width=0.62, zorder=3)
    for i, v in enumerate(vals):
        axL.annotate(f"{v:.1f}%", (i, v), xytext=(0, 4),
                     textcoords="offset points", ha="center", fontsize=9,
                     color=INK2)
    axL.set_ylim(0, 108)
    axL.set_ylabel("exact naming, shared 10 classes")
    axL.set_title("The anchor recovers most of the gap", fontsize=10.5)
    _style(axL)

    # right: where the whole shortfall lives
    axR.barh([1, 0], [R["frozen"], R["anchored"]],
             color=[THIRD_C, OURS_C], height=0.5, zorder=3)
    axR.set_yticks([1, 0])
    axR.set_yticklabels(["frozen", "anchored"])
    for yi, v in ((1, R["frozen"]), (0, R["anchored"])):
        axR.annotate(f"{v:.1f}%", (v, yi), xytext=(6, 0),
                     textcoords="offset points", va="center", fontsize=9,
                     color=INK2)
    axR.set_xlim(0, 118)
    axR.set_xlabel("exact naming")
    axR.set_title(f"and the entire shortfall is one class:\n"
                  f"{R['class']}", fontsize=10.5)
    axR.annotate(f"{R['lost_fraction']}% of its verdicts go to\n"
                 f"{R['lost_to']} — a class the anchor keeps\n"
                 f"alive that this mix never presents\n"
                 f"({R['displacing_class_share']}% of all verdicts)",
                 (3, 0.5), fontsize=8.2, color=MUTED, va="center")
    _style(axR, axis="x")

    _caption(fig, "[M] final_anchor_001 against the frozen control and the "
                  "collapsed baseline, scored on the SAME ten classes (T48). "
                  "Quote this comparison, never FINDINGS 31.10's 75.4% — that "
                  "figure came from a 13-class mix and is not a ceiling for a "
                  "differently-mixed run. Anchor labels come from the "
                  "artifact's own training data, so this RESTORES rather than "
                  "improves.")
    _finish(fig, out)


def fig_detector_rules(out: Path) -> None:
    """Fig. 26 — four rules, two panels, deliberately no shared axis.

Recall is a percentage of poisoner-rounds; false accusations are a COUNT
of benign client-rounds. They cannot share a scale, and putting them on
one would let `rank top-f` look like the winner it is not.
"""
    import collapse_results as CR

    rules = CR.DETECTOR_RULES
    names = [r[0].replace(" (shipped)", "\n(shipped)") for r in rules]
    y = list(range(len(rules)))[::-1]
    adopted = [i for i, r in enumerate(rules) if "MAD" in r[0]]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.2, 4.0), sharey=True)

    w_ = 0.34
    for i, (yi, r) in enumerate(zip(y, rules)):
        c = OURS_C if i in adopted else THEIRS_C
        a1.barh(yi + w_ / 2, r[1], height=w_, color=c, zorder=3)
        a1.barh(yi - w_ / 2, r[2], height=w_, color=c, alpha=0.5, zorder=3)
        a1.annotate(f"{r[1]}%", (r[1], yi + w_ / 2), xytext=(5, 0),
                    textcoords="offset points", va="center", fontsize=8,
                    color=INK2)
        a1.annotate(f"{r[2]}%", (r[2], yi - w_ / 2), xytext=(5, 0),
                    textcoords="offset points", va="center", fontsize=8,
                    color=MUTED)
        a2.barh(yi, r[4], height=0.55, color=c, zorder=3)
        a2.annotate(f"{r[4]:,}", (r[4], yi), xytext=(5, 0),
                    textcoords="offset points", va="center", fontsize=8.5,
                    color=INK2)

    a1.set_yticks(y)
    a1.set_yticklabels(names, fontsize=8.5)
    a1.set_xlim(0, 118)
    a1.set_xlabel("poisoner recall  (solid 20% penetration, pale 25%)")
    a1.set_title("caught the poisoners", fontsize=10.5)
    _style(a1, axis="x")

    a2.set_xlim(0, 13000)
    a2.set_xlabel("false accusations on an HONEST fleet (count)")
    a2.set_title("and what it cost the innocent", fontsize=10.5)
    _style(a2, axis="x", spines=("top", "right", "left"))

    fig.suptitle(f"Four detector rules over {CR.DETECTOR_ROUNDS:,} archived "
                 f"rounds, 20%-90% penetration", fontsize=11.5)
    _caption(fig, "[M] detector_rule_compare.py, on logs already held — no new "
                  "run (T49). Two panels and not two axes: recall is a "
                  "percentage of poisoner-rounds, false accusations are a "
                  "COUNT of benign client-rounds. `rank top-f` is "
                  "DISQUALIFIED, not merely expensive: it flags f clients "
                  "every round by construction, so its perfect recall is an "
                  "artefact of every archived run having exactly k=f "
                  "attackers. Detector metrics before and after H.121 are NOT "
                  "comparable.")
    _finish(fig, out, top=0.90)


def fig_zscore_ceiling(out: Path) -> None:
    """Fig. 27 — why the shipped rule was blind, as an exact bound.

The curve is arithmetic, not a fit: k identical outliers among n cannot
exceed sqrt((n-k)/k), because they set the mean and deviation they are
measured against. Drawn against the shipped sigma so the crossing is the
figure.
"""
    import collapse_results as CR
    import numpy as _np

    b = CR.DETECTOR_BOUND
    n = b["n"]
    ks = _np.arange(1, n // 2 + 1)
    frac = ks / n * 100.0
    bound = _np.sqrt((n - ks) / ks)

    fig, ax = plt.subplots(figsize=(7.8, 4.4))
    ax.plot(frac, bound, "o-", color=THEIRS_C, lw=2,
            label="max z-score k outliers can reach:  sqrt((n-k)/k)")
    ax.axhline(b["shipped_sigma"], color=BAD_C, lw=1.6, ls=(0, (5, 3)),
               label=f"shipped threshold, sigma = {b['shipped_sigma']}")
    ax.axhspan(b["measured_step"][0], b["measured_step"][1], color=OURS_C,
               alpha=0.22, label=f"measured step, "
                                 f"{b['measured_step'][0]}-{b['measured_step'][1]}")

    kx = b["k"] / n * 100.0
    ax.plot([kx], [b["value"]], "o", ms=10, mfc="none", mec=INK, mew=1.8)
    ax.annotate(f"n={n}, k={b['k']}\nbound {b['value']} < {b['shipped_sigma']}"
                f"\nthe detector cannot fire",
                (kx, b["value"]), xytext=(16, 26),
                textcoords="offset points", fontsize=8.4, color=INK2,
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.9))

    ax.set_xlabel("adversarial penetration, k/n  (%)")
    ax.set_ylabel("z-score")
    ax.set_title("The shipped rule was blind by arithmetic, not by bad luck",
                 fontsize=11)
    _style(ax)
    ax.legend(fontsize=8.5)
    _caption(fig, "[M]/derived (T49). The only earlier run to exercise the "
                  "detector sat at exactly 20% penetration, where the bound "
                  "EQUALS the threshold — which is why it detected 2 of 2 "
                  "there and 0 of 5 at 25%. `median + 5*MAD` is immune for a "
                  "structural reason: " + b["why_median_mad_works"] + ". Krum "
                  "is unaffected throughout — it takes an argmin, not a "
                  "z-score.")
    _finish(fig, out)


def fig_frozen_control(out: Path) -> None:
    """Fig. 28 — the control run, per class, with what training cost.

Three classes collapse and six do not. An aggregate would report a mean
and destroy exactly that structure, so this is per class, sorted by the
size of the recovery.

The cost panels are SEPARATE axes and not one: a percentage of a core
and a latency in milliseconds cannot share a scale, and forcing them
onto one made the millisecond bars unreadable beside a 96.5% bar.
"""
    import collapse_results as CR
    import numpy as _np

    items = sorted(CR.FROZEN_CONTROL_PER_CLASS.items(),
                   key=lambda kv: kv[1][2] - kv[1][0])
    names = [k for k, _ in items]
    deg = [v[0] for _, v in items]
    frz = [v[2] for _, v in items]
    y = _np.arange(len(items))

    fig, (a1, b1, b2) = plt.subplots(
        1, 3, figsize=(11.8, 4.7), gridspec_kw={"width_ratios": [2.4, 1, 1]})

    a1.barh(y + 0.19, deg, height=0.36, color=THEIRS_C, zorder=3)
    a1.barh(y - 0.19, frz, height=0.36, color=OURS_C, zorder=3)
    # DIRECT LABELS, not a legend: the bars fill the axis at both ends, so a
    # legend box has nowhere to sit that is not on top of one. The top row
    # carries the series names and every row carries its value.
    top = len(items) - 1
    for yi, d_, f_ in zip(y, deg, frz):
        tag_d = "  continual training ON" if yi == top else ""
        tag_f = "  FROZEN" if yi == top else ""
        a1.annotate(f"{d_:g}%{tag_d}", (d_, yi + 0.19), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=7.8,
                    color=THEIRS_C if yi == top else MUTED)
        a1.annotate(f"{f_:g}%{tag_f}", (f_, yi - 0.19), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=7.8,
                    color=OURS_C if yi == top else INK2)
    a1.set_yticks(y)
    a1.set_yticklabels(names, fontsize=8.4)
    a1.set_xlim(0, 158)
    a1.set_xticks([0, 25, 50, 75, 100])
    a1.set_xlabel("exact subtype naming (%)")
    a1.set_title("Three classes collapse; six are untouched\n"
                 "1,114 rounds trained vs 4,954 rounds frozen", fontsize=10.5)
    _style(a1, axis="x")

    d, f = CR.FROZEN_CONTROL["degraded"], CR.FROZEN_CONTROL["frozen"]
    #: Separate axes, deliberately: a percentage of a core and a latency in
    #: milliseconds cannot share a scale, and forcing them onto one made the
    #: millisecond bars unreadable beside a 96.5% bar.
    panels = [
        (b1, "vehicle CPU\n(% of one core)", 96.5, 9.7, 132, "{:g}"),
        (b2, "Stage 2 inference\n(ms)", d["stage2_ms"], f["stage2_ms"], 26,
         "{:g}"),
    ]
    for ax, title, dv, fv, xmax, fmt in panels:
        ax.barh([1], [dv], height=0.5, color=THEIRS_C, zorder=3)
        ax.barh([0], [fv], height=0.5, color=OURS_C, zorder=3)
        for yi, v in ((1, dv), (0, fv)):
            ax.annotate(fmt.format(v), (v, yi), xytext=(5, 0),
                        textcoords="offset points", va="center", fontsize=8.4,
                        color=INK2)
        ax.set_yticks([1, 0])
        ax.set_yticklabels(["training ON", "FROZEN"], fontsize=8.2)
        ax.set_xlim(0, xmax)
        ax.set_title(title, fontsize=9.6)
        _style(ax, axis="x")

    fig.suptitle("Local weight updates are the removed factor — and were "
                 "~90% of the fleet's compute", fontsize=11.5)
    _caption(fig, "[M] the frozen control (T46). Same host, same fleet, one "
                  "setting changed. The frozen run is LONGER on every axis - "
                  f"{f['minutes']} min against {d['minutes']}, "
                  f"{f['verdicts']:,} verdicts against {d['verdicts']:,}, 4.4x "
                  "the rounds - so elapsed time, message volume and replay "
                  "laps are ruled out. This run's FL metrics carry NO "
                  "Byzantine-robustness information: unchanged weights are "
                  "byte-identical, so every round is degenerate by "
                  "construction.")
    _finish(fig, out, top=0.90)


def fig_log_ordering(out: Path) -> None:
    """Fig. 29 — what the ordering ambiguity does and does not move.

The point is a boundary, so the figure is a boundary: invariant on one
side, bounded movement on the other. Plotting the bounded quantities
alone would imply the invariant ones were simply not checked.
"""
    import collapse_results as CR

    o = CR.ORDERING
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.0, 3.9),
                                 gridspec_kw={"width_ratios": [1.05, 1]})

    inv = o["invariant"]
    a1.set_xlim(0, 1)
    a1.set_ylim(0, len(inv) + 0.4)
    for i, (k, v) in enumerate(inv[::-1]):
        a1.plot([0.045], [i + 0.5], "o", color=GOOD_C, ms=8)
        a1.text(0.10, i + 0.5, k, fontsize=9, color=INK2, va="center")
        a1.text(0.99, i + 0.5, v, fontsize=9, color=INK, va="center",
                ha="right", fontweight="600")
    a1.set_title(f"INVARIANT under all {o['seeds']} re-interleavings",
                 fontsize=10.5, loc="left")
    a1.axis("off")

    mov = [m for m in o["moves"]]
    yy = list(range(len(mov)))[::-1]
    for yi, (k, v, where) in zip(yy, mov):
        a2.barh(yi, v, height=0.5, color=(THEIRS_C if v else MUTED), zorder=3)
        a2.annotate(f"{v:.2f} pp", (v, yi), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8.6,
                    color=INK2)
    a2.set_yticks(yy)
    a2.set_yticklabels([m[0].replace(" / ", "\n") for m in mov], fontsize=8.2)
    a2.set_xlim(0, 1.05)
    a2.set_xlabel("worst spread over 5 seeds")
    a2.set_title("MOVES — campaign-attributed only", fontsize=10.5, loc="left")
    _style(a2, axis="x")

    _caption(fig, "[M] " + o["log"] + " (T50). Every one-second bucket was "
                  "re-interleaved at random while preserving each container's "
                  "own internal order — exactly the freedom a nanosecond "
                  "timestamp removes. 100% of 108,250 timestamped lines share "
                  "their second with another container, so this is a total "
                  "ambiguity with a small consequence, not a small ambiguity. "
                  "Fixed for every capture from H.114.2 onward; NOT "
                  "retrofittable.")
    _finish(fig, out, top=0.93)


def build_all(args, outdir: Path) -> None:

    outdir.mkdir(parents=True, exist_ok=True)
    if args.only != "crypto":
        fig_threshold_operating_point(
            outdir / "fig3_threshold_operating_point.png")
        fig_fp_attribution(outdir / "fig4_fp_attribution.png")
        fig_f1_vs_support(outdir / "fig5_f1_vs_support.png")
        fig_catch_per_class(outdir / "fig6_catch_per_class.png")
        fig_strength_curve(outdir / "fig7_strength_curve.png")
        fig_penetration_grid(outdir / "fig8_penetration_grid.png")
        # H.95 — the detail figures. Artifact- and module-driven, so they need
        # no Docker run and no re-measurement.
        fig_error_budget(outdir / "fig9_error_budget.png")
        fig_confusion(outdir / "fig10_confusion_matrix.png")
        fig_catch_scenario_spread(outdir / "fig11_catch_scenario_spread.png")
        fig_fltp_penetration(outdir / "fig12_fltp_protocol.png")
        fig_dt_skew(outdir / "fig15_dt_skew.png")
        fig_thread_study(outdir / "fig16_thread_study.png")
        fig_krum_separation(outdir / "fig17_krum_separation.png")
        fig_sybil_gate(outdir / "fig18_sybil_gate.png")
        # H.99 — the schematics. No measured input beyond the numbers written
        # onto them, so they build wherever the repo does.
        fig_architecture(outdir / "fig19_architecture.png")
        fig_pipeline(outdir / "fig20_pipeline.png")
        fig_threat_model(outdir / "fig21_threat_model.png")
        fig_krum_geometry(outdir / "fig22_krum_geometry.png")
        # H.146 — FINDINGS 30 and 31.
        fig_output_ceiling(outdir / "fig23_output_ceiling.png")
        fig_no_threshold(outdir / "fig24_no_threshold.png")
        fig_anchor_recovery(outdir / "fig25_anchor_recovery.png")
        fig_detector_rules(outdir / "fig26_detector_rules.png")
        fig_zscore_ceiling(outdir / "fig27_zscore_ceiling.png")
        fig_frozen_control(outdir / "fig28_frozen_control.png")
        fig_log_ordering(outdir / "fig29_log_ordering.png")
    if args.only == "ids":
        return

    # The two crypto figures below need the measured JSON; so do fig13/fig14.
    fig_crypto_escalation(outdir / "fig13_crypto_escalation.png",
                          args.json)
    fig_hardware_feasibility(outdir / "fig14_hardware_feasibility.png")

    ours = _load_ours(args.json)
    _cb = json.loads(args.json.read_text()) if args.json.exists() else {}
    our_detail = _host_of(_cb)
    if not ours:
        print("note: no measured JSON found — charts will show paper data only.")
        print("      run benchmark_crypto.py --json first to include our column.")

    build(outdir / "fig1_kem.png",
          "KEM Performance — ML-KEM / Kyber 768 & 1024",
          KEM_MS, ("keygen", "encap", "decap"), ("KeyGen", "Enc", "Dec"),
          {"encap": "encapsulate", "decap": "decapsulate"},
          {"Kyber768": "ML-KEM-768", "Kyber1024": "ML-KEM-1024"},
          ours, KEM_COLOURS, our_detail=our_detail)

    build(outdir / "fig2_signatures.png",
          "Signature Performance — FALCON-512 & FALCON-1024",
          SIG_MS, ("keygen", "sign", "verify"), ("KeyGen", "Sign", "Verify"),
          {},  # our op names already match the paper's for signatures
          {"FALCON-512": "FALCON-512", "FALCON-1024": "FALCON-1024"},
          ours, SIG_COLOURS, our_detail=our_detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path,
                    default=ROOT / "benchmark/results/crypto_benchmark.json")
    ap.add_argument("--outdir", type=Path, default=ROOT / "benchmark/results")
    # H.85: the crypto charts need a measured JSON; the IDS/FL ones read the
    # result modules and always work. Separable so a paper rebuild does not
    # require re-running the crypto benchmark.
    ap.add_argument("--only", choices=("crypto", "ids"), default=None,
                    help="restrict to one family of figures")
    # H.101. Two SELECTED themes. `both` is the default because the two
    # audiences have opposite requirements and neither should have to remember
    # to ask: papers print on white, slides project on black.
    ap.add_argument("--theme", choices=("light", "dark", "both"),
                    default="both",
                    help="light -> outdir/ (papers, REPORT.md); "
                         "dark -> outdir/dark/ (slides)")
    args = ap.parse_args()

    todo = (["light", "dark"] if args.theme == "both" else [args.theme])
    for name in todo:
        apply_theme(name)
        # The light set keeps the canonical paths REPORT.md and TABLES.md
        # already cite; dark lands in a parallel directory so neither can
        # overwrite the other.
        out = args.outdir if name == "light" else args.outdir / "dark"
        print(f"--- {name} -> {out}")
        build_all(args, out)


if __name__ == "__main__":
    main()
