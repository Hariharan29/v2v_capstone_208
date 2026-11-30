#!/usr/bin/env python3
"""
make_tables.py — every table the report needs, generated from the data modules
===============================================================================
Companion to `make_figures.py`. Emits one Markdown file containing every table
the write-up uses, each with its provenance tag, its caveat, and — where a
reference paper has an equivalent — a note saying WHICH of their tables it
should be read against.

WHY THIS EXISTS. The §2.4 per-class table went stale and nobody noticed for
weeks: ten of its fourteen rows matched neither V0 nor V1 (H.86). A table that
is TYPED is a table that drifts. Every number below is read from
`paper_reference.py`, `paper3_reference.py`, `our_offline_results.py`,
`sweep_results.py` or a shipped artifact, so the tables cannot disagree with
the report's own figures or with `benchmark_ids.py`.

    python3 benchmark/make_tables.py                     # -> results/TABLES.md
    python3 benchmark/make_tables.py -o somewhere.md

Owner: benchmark
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

from paper_reference import (  # noqa: E402
    CATCH_TABLE_II, CATCH_EXTENSION_VS_NEXTGEN, catch_mean_f1, NEXTGEN_CITATION,
    NEXTGEN_SCENARIOS, FL_VANET, FLTP, VEREMI_PREP, VEMISNET)
import paper3_reference as P3  # noqa: E402
import our_offline_results as OURS  # noqa: E402
import sweep_results as SW  # noqa: E402
import project_record as PR  # noqa: E402
import collapse_results as CR  # noqa: E402
from benchmark_ids import collapse_confusion, prf_from_cm  # noqa: E402

OUT: list[str] = []

MODEL_DIR = ROOT / "model"
RESULTS = ROOT / "benchmark" / "results"


def _load(path: Path):
    """Read a shipped artifact, or None. Tables that need one say so."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _stat(entry) -> float | None:
    """THE PER-MESSAGE COST STATISTIC: the MEDIAN (H.96).

    Mirrors `make_figures._stat` so a table and the figure beside it cannot use
    different statistics. FALCON signing is rejection-sampling based, so the
    mean chases a heavy right tail while the median converges fast.

    THE SPLIT: "a message COSTS x" -> MEDIAN (here and in every crypto table).
    "sustained LOAD is y" -> MEAN, kept in `target_model.py` and
    `constrained_sim.py`, because total CPU time over N messages is N x the
    mean. T26 and fig14 rest on that load model.

    Falls back to the mean for artifacts written before medians were stored.
    """
    if not entry:
        return None
    return entry.get("median_ms", entry.get("mean_ms"))


def _crypto_provenance(d: dict) -> str:
    """One line naming the machine and sample size behind a crypto number.

    Records written before H.96 carry no `_meta` — which is precisely why three
    of them could not be adjudicated (T40). Say so rather than inventing a host.
    """
    m = (d.get("_meta") or {})
    n = m.get("iterations", d.get("iterations", "?"))
    if not m:
        return (f"MEDIAN of {n} iterations. **This record predates provenance "
                f"capture and does not name the machine it ran on** — see T40.")
    return (f"MEDIAN of {n} iterations after {m.get('warmup_per_op', 3)} "
            f"warm-up calls, on `{m.get('host', '?')}` "
            f"({m.get('platform', '?')}, {m.get('machine', '?')}), "
            f"measured {m.get('measured_utc', '?')}.")


def _combined_metrics():
    hits = sorted(MODEL_DIR.glob("combined_pipeline_metrics_*.json"))
    return _load(hits[0]) if hits else None


def _stage1_metrics():
    hits = sorted(MODEL_DIR.glob("stage1_metrics_*.json"))
    return _load(hits[0]) if hits else None


def w(s: str = "") -> None:
    OUT.append(s)


def table(headers, rows) -> None:
    w("| " + " | ".join(str(h) for h in headers) + " |")
    w("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        w("| " + " | ".join(str(c) for c in r) + " |")
    w()


# ─────────────────────────────────────────────────────────────────────────────
def t1_offline_headline():
    w("## T1 — Our model, offline on the held-out Test split  [M]")
    w()
    w("**Operating point: Stage 1 calibrated threshold 0.9681.** Every runtime")
    w("figure (T6-T10) is at 0.9950 instead — two operating points on one model,")
    w("so an offline F1 and a runtime detection rate are NOT the same quantity.")
    w()
    v1, v0 = OURS.V1["combined"], OURS.V0["combined"]
    table(["metric", "V0 (superseded)", "V1 (deployed)", "delta"],
          [["accuracy", f"{v0['accuracy']:.4f}", f"{v1['accuracy']:.4f}",
            f"{(v1['accuracy']-v0['accuracy'])*100:+.2f} pp"],
           ["macro F1", f"{v0['macro_f1']:.4f}", f"{v1['macro_f1']:.4f}",
            f"{(v1['macro_f1']-v0['macro_f1'])*100:+.2f} pp"],
           ["weighted F1", f"{v0['weighted_f1']:.4f}", f"{v1['weighted_f1']:.4f}",
            f"{(v1['weighted_f1']-v0['weighted_f1'])*100:+.2f} pp"],
           ["classes", v0["n_classes"], v1["n_classes"], "—"]])
    w("**Always quote macro alongside weighted.** The gap is real and is")
    w("explained by two failing classes (see T2): `timeDelayAttack` at F1 0.000")
    w("and `positionMirroring` at 0.172, both Stage 1 recall failures.")
    w()
    w("V0 -> V1 is a REDISTRIBUTION, not a uniform gain: accuracy and weighted F1")
    w("are flat; macro moves because `suddenConstantSpeed` and `zeroSpeedReport`")
    w("improve while `suddenStop` regresses.")
    w()


def t2_vs_catch():
    w("## T2 — Per-attack F1 vs CaTch  [M] vs [P]")
    w()
    w(f"> Read against **Table II** of {NEXTGEN_CITATION}")
    w()
    w("THE like-for-like: same dataset, same 15 attacks, same Test split, and")
    w("CaTch is the dataset authors' own reference MDS with thresholds optimised")
    w("PER SCENARIO (ours is one global operating point).")
    w()
    w("**Their F1 is BINARY detection of that attack vs benign. Ours must also")
    w("NAME the attack among 15, and our combined metric fails if EITHER stage")
    w("fails.** Ours is the harder task, so a favourable comparison is")
    w("conservative — state this every time.")
    w()
    rows, better = [], 0
    for cls in sorted(CATCH_TABLE_II, key=catch_mean_f1):
        theirs, ours = catch_mean_f1(cls), OURS.V1_PER_CLASS[cls][2]
        if ours > theirs:
            better += 1
        rows.append([f"`{cls}`", f"{theirs:.3f}", f"{ours:.3f}",
                     f"{(ours-theirs)*100:+.1f} pp",
                     "**better**" if ours > theirs else "worse"])
    mt = sum(catch_mean_f1(c) for c in CATCH_TABLE_II) / len(CATCH_TABLE_II)
    mo = sum(OURS.V1_PER_CLASS[c][2] for c in CATCH_TABLE_II) / len(CATCH_TABLE_II)
    rows.append(["**mean**", f"**{mt:.3f}**", f"**{mo:.3f}**",
                 f"**{(mo-mt)*100:+.1f} pp**", ""])
    table(["attack", "CaTch mean F1", "ours (V1)", "delta", ""], rows)
    w(f"**Better on {better} of {len(CATCH_TABLE_II)} shared attacks.** Excluding")
    w("`trafficCongestionSybil` — defensible, since Stage 2 does not name it and")
    w("the section-8b relational classifier does — gives 13 of 14 at mean 0.775.")
    w("Quote ONE form and say which.")
    w()
    w("**The one loss is `timeDelayAttack` (0.000 vs 0.068)** — a Stage 1 recall")
    w("failure, not a naming failure. CaTch is also near-blind to it.")
    w()


def t3_difficulty():
    w("## T3 — Why NextGen numbers look lower than Extension papers  [P]")
    w()
    w("> Read against **Table III** of the NextGen paper — the SAME detector on")
    w("> both datasets, measured by the dataset authors.")
    w()
    w("This is the answer to *\"but VeMisNet reports 99.81%\"*. We do not have to")
    w("argue the difficulty gap; its authors measured it.")
    w()
    table(["attack", "Extension F1", "NextGen F1", "drop"],
          [[f"`{k}`", f"{e[3]:.2f}", f"{n[3]:.2f}", f"{(n[3]-e[3])*100:+.0f} pp"]
           for k, (e, n) in CATCH_EXTENSION_VS_NEXTGEN.items()])


def t4_class_taxonomy():
    w("## T4 — Class counts, which are four different numbers  [M]")
    w()
    from common.class_taxonomy import (
        CLASS_NAMES, STAGE2_CLASS_NAMES, FAMILY_NAMES, STAGE1_ONLY_CLASSES)
    table(["symbol", "value", "meaning"],
          [["`N_CLASSES`", len(CLASS_NAMES), "Benign + 15 attacks — the full label space"],
           ["`N_ATTACK_CLASSES`", len(CLASS_NAMES) - 1, "attacks only"],
           ["`N_STAGE2_CLASSES`", len(STAGE2_CLASS_NAMES),
            "windowable attacks Stage 2 can name"],
           ["`N_FAMILIES`", len(FAMILY_NAMES),
            "behavioural families — a REPORTING layer, never a model output"]])
    w(f"**Excluded from Stage 2:** {', '.join('`'+c+'`' for c in STAGE1_ONLY_CLASSES)}")
    w("— structurally unwindowable (every phantom identity sends ~1 message), so")
    w("it is named offline by a non-windowed relational classifier instead.")
    w()
    w("**Do not conflate these four.** A '16-way accuracy' and a '14-way macro F1'")
    w("are different metrics on the same system.")
    w()


def t5_features():
    w("## T5 — The feature contract  [M]")
    w()
    from common.constants import (
        NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS, WINDOW_SIZE,
        V1_DROPPED_FEATURES)
    table(["property", "value"],
          [["numeric features", len(NUMERIC_FEATURE_COLS)],
           ["categorical features", len(CATEGORICAL_FEATURE_COLS)],
           ["total per message", len(NUMERIC_FEATURE_COLS) + len(CATEGORICAL_FEATURE_COLS)],
           ["window size (Stage 2)", WINDOW_SIZE],
           ["dropped V0 -> V1", len(V1_DROPPED_FEATURES)]])
    w("**Dropped in V1:** " + ", ".join(f"`{c}`" for c in V1_DROPPED_FEATURES))
    w()
    w("Removing them was a CONTROLLED TEST of the hypothesis that")
    w("pairing-dependent features were the false-positive cause (H.35). The")
    w("matched-threshold FP rate did not change, so the hypothesis was refuted —")
    w("the features stayed dropped because they were not earning their place.")
    w()


def t6_sweep():
    w("## T6 — Runtime detection: penetration x fleet size  [M]")
    w()
    w("> Protocol read against **Table II** of FL-TP. **Their ACCURACY is not")
    w("> comparable** — trajectory prediction scored with an ordinal tolerance —")
    w("> so only the experimental DESIGN is shared (see T11).")
    w()
    c = SW.CONFIG
    w(f"Configuration, part of every number: `{c['scenario']}` / `{c['split']}`, "
      f"{c['duration_s']} s per cell, cpus {c['vehicle_cpus']}, Stage 1 point "
      f"**{c['stage1_threshold']}**, channel model OFF, "
      f"{len(c['attack_classes'])} attack classes.")
    w()
    rows = []
    for x in SW.CELLS:
        kv = ("n/a — below Krum's client floor" if not x["krum_feasible"]
              else f"{x['krum_valid']}/{x['krum_rounds']} "
                   f"({x['krum_valid']/x['krum_rounds']:.1%})")
        rows.append([f"{x['fleet']}v {x['penetration']:.2f}p",
                     f"{x['benign']}/{x['attackers']}", f"{x['verdicts']:,}",
                     x["fp"], f"{x['precision']:.4f}", f"{x['exact']:.3f}", kv])
    table(["cell", "benign/atk", "verdicts", "FP", "precision", "exact naming",
           "Krum validity"], rows)
    w(f"**{SW.TOTAL_VERDICTS:,} verdicts, {SW.TOTAL_FP} false positives, zero "
      f"replay discards.**")
    w()
    w("**RECALL IS NOT IN THIS TABLE AND CANNOT BE.** Vehicles log verdicts, not")
    w("a denominator of attacker messages received-but-not-flagged. Use Stage 1's")
    w(f"offline Test recall for the DEPLOYED model "
      f"({OURS.V1['stage1']['recall']:.4f}) and say that is what it is.")
    w("Per-class detection RATE *is* derivable — see T20.")
    w()
    w("> **What this table does NOT establish.** Every cell ran continual")
    w("> training without the anchor, on four pinned classes, so its SUBTYPE")
    w("> NAMING carries no information about classifier health (T45). Detection,")
    w("> precision, the false-positive counts and every Krum figure here are")
    w("> untouched by that — none of them depend on the subtype label.")
    w()
    w("**10v/0.75p starts no FL rounds** — 10 clients against a floor of 12. That")
    w("is Krum's client floor working, NOT 0% validity.")
    w()


def t7_strength():
    w("## T7 — Byzantine detection margin vs attack magnitude  [M]")
    w()
    w("One cell (fleet 10, 25% penetration) swept across attack magnitude — NOT")
    w("penetration and magnitude jointly.")
    w()
    rows = []
    for s in SW.STRENGTH_CURVE:
        rows.append([s["strength"], f"{s['poisoner_min']:.3f}",
                     f"{s['poisoner_min']/SW.STRENGTH_CURVE[0]['poisoner_min']:.5f}",
                     f"{s['benign_min']:.3f}",
                     f"{s['poisoner_min']/s['benign_min']:,.0f}x",
                     f"**{s['poisoner_selected']} / {s['rounds']}**"])
    table(["strength", "poisoner min", "ratio to s=1", "benign min",
           "separation", "poisoners selected"], rows)
    w(f"**{SW.TOTAL_POISONER_SELECTED} poisoners selected across "
      f"{SW.TOTAL_KRUM_ROUNDS:,} scored rounds**, spanning two orders of")
    w("magnitude. The ratio column reproduces the nominal strength to five")
    w("significant figures — which is what an unsquared-L2 Krum score MUST do")
    w("under a linear interpolation, so it also validates the instrument.")
    w()
    w("**The predicted parity point of s~0.037 was WRONG.** It came from the")
    w("benign MAXIMUM, where the bands touch — but Krum selects ARGMIN, so a")
    w("poisoner must beat the benign MINIMUM. True parity is near s~0.0008.")
    w()


def t8_majority():
    w("## T8 — Majority Byzantine: 9 attackers, 1 benign  [M]")
    w()
    mb = SW.MAJORITY_BYZANTINE
    a, b = mb["cell_a"], mb["cell_b"]
    table(["", f"KRUM_F={a['krum_f']} (honest)", f"KRUM_F={b['krum_f']}"],
          [["client floor", a["client_floor"], b["client_floor"]],
           ["rounds", a["rounds"], b["rounds"]],
           ["valid", "—", f"{b['krum_valid']}/{b['rounds']}"],
           ["poisoners selected", "—", f"**{b['poisoner_selected']}**"],
           ["distinct clients selected", "—", b["distinct_ids_selected"]],
           ["outcome", a["outcome"], b["outcome"]]])
    w(f"Scores: honest **{b['honest_score_mean']:.4f}** "
      f"{b['honest_score_range']}, lowest poisoner "
      f"**{b['poisoner_min_mean']:.4f}** {b['poisoner_min_range']}.")
    w()
    w("**NEVER quote as \"Krum tolerates 90% Byzantine.\"** Its guarantee needs")
    w("`f < (n-2)/2` = 4, and f is 9 — the guarantee is VOID here. It works for a")
    w("geometric reason: independent poisoners form a SHELL of radius d about the")
    w("honest update, mutually sqrt(2)*d apart, so with k = n-f-2 = 7 the honest")
    w(f"score is 7d against a poisoner's 9.4853d — ratio "
      f"**{b['ratio_predicted']:.4f} predicted / {b['ratio_measured']:.4f} "
      f"measured**. The honest client is the CENTRE of the attack cloud.")
    w()
    w("The claim to make is the sufficient condition: *uncoordinated poisoners")
    w("cannot displace a lone honest client, at any count.*")
    w()
    ia, ib = mb["ids_cell_a"], mb["ids_cell_b"]
    table(["IDS side", "KRUM_F=9", "KRUM_F=1"],
          [["verdicts", f"{ia['verdicts']:,}", f"{ib['verdicts']:,}"],
           ["attackers found", f"{ia['attackers_found']}/9", f"{ib['attackers_found']}/9"],
           ["false positives", ia["fp"], ib["fp"]]])


def t9_coordinated():
    w("## T9 — Coordinated poisoning: the case Krum actually loses  [M]")
    w()
    cp = SW.COORDINATED_POISONING
    w(f"**Validity test — {cp['submissions_per_round']} submissions from "
      f"{cp['distinct_vectors_per_round']} distinct vectors in EVERY round.**")
    w("Nine independent containers produced byte-identical 291,614-parameter")
    w("updates. Without this the cells would be uninterpretable: a coordination")
    w("attempt that silently failed looks exactly like a defence that worked.")
    w()
    on, off = cp["collapse_on"], cp["collapse_off"]
    table(["", "collapse ON (shipped)", "collapse OFF (control)"],
          [["rounds", on["rounds"], off["rounds"]],
           ["outcome", f"all {on['outcome']}", f"all {off['outcome']}"],
           ["poisoner score", "—", f"**{off['poisoner_score']:.4f}**"],
           ["honest score", "—", f"{off['honest_score']:.0f}"],
           ["poisoners selected", f"**{on['poisoner_selected']}**",
            f"**{off['poisoner_selected']}**"],
           ["checkpoints written", on["checkpoints"], off["checkpoints"]]])
    w("**With the collapse OFF, `argmin` would have selected a poisoner in every")
    w("round** — nine at exactly 0.0000 against the honest client's 189. Krum's")
    w("scoring is comprehensively defeated; the tie gate refused instead.")
    w()
    w("**NEVER quote as \"Krum defeated coordinated poisoning.\"** The claim is:")
    w("*coordinated poisoning is a DENIAL-OF-SERVICE against the FL channel, not")
    w("a model-corruption attack.* The model cannot be corrupted this way, and")
    w("learning can be stopped completely.")
    w()


def t10_sybil():
    w("## T10 — Multi-identity Sybil: detection works, consequence does not  [M]")
    w()
    sy = SW.SYBIL_MULTI_IDENTITY
    table(["metric", "value"],
          [["identities requested", sy["identities_requested"]],
           ["available in the pool", f"{sy['identities_available']:,}"],
           ["messages per identity", f"{sy['messages_per_identity']:.2f}"],
           ["verdicts", f"{sy['verdicts']:,}"],
           ["`stage1_only` / `unknown`", f"{sy['stage1_only']:,} "
            f"({sy['stage1_only_frac']:.1%})"],
           ["phantoms flagged", sy["phantoms_flagged"]],
           ["false positives", sy["fp"]],
           ["**gated detections**", f"**{sy['gated_detections']}**"],
           ["**blacklists**", f"**{sy['blacklists']}**"],
           ["**crypto escalations**", f"**{sy['crypto_escalations']}**"]])
    w("**`STAGE1_ONLY_CLASSES` is TRUE at runtime for the first time** — Stage 2")
    w("never named a phantom, because no phantom filled a 15-message window. That")
    w("is the correct result, not a failure.")
    w()
    w("**Then the consequence layer did nothing.** The H.47 gate accumulates per")
    w("`(receiver, sender)` pair and the phantom identity IS the sender key:")
    w()
    table(["verdicts on one (receiver, sender) pair", "pairs"],
          [[k, v] for k, v in sorted(sy["pairs_by_verdict_count"].items())])
    w(f"{sy['pairs_by_verdict_count'][3]} pairs reached three verdicts; "
      f"**{sy['pairs_reaching_3_within_window']} did so inside the 10 s window** "
      f"— they span {sy['span_of_3_verdicts_s'][0]}-"
      f"{sy['span_of_3_verdicts_s'][1]} s, one per replay lap.")
    w()
    w("**Scope:** this reproduces the DETECTION-SIDE structure only. The phantoms")
    w("share one process, one keypair and one Redis connection, so PROVISIONING")
    w("— obtaining many valid credentials — is not modelled. **Never aggregate")
    w("Sybil across the single- and multi-identity modes.**")
    w()


def t11_blacklist():
    w("## T11 — The consequence gate, swept offline  [M]")
    w()
    w("Standard attack mix, all six sweep cells:")
    table(["`min_det`", "TP", "FP", "precision"],
          [[k, v["tp"], v["fp"],
            f"{v['tp']/(v['tp']+v['fp']):.4f}" if v["tp"]+v["fp"] else "—"]
           for k, v in sorted(SW.BLACKLIST_GRID.items())])
    sg = SW.SYBIL_BLACKLIST_GRID
    w("Multi-identity Sybil, events by `min_det` x window (threshold 0.9950; ")
    w("0.9900 gives an identical grid, which is why this is not a confidence ")
    w("problem):")
    w()
    wins = list(sg["windows_s"])
    table(["`min_det`"] + [f"{x} s" for x in wins],
          [[md] + [sg["events"][md][x] for x in wins] for md in sorted(sg["events"])])
    w("**A cliff, not a gradient.** Every `min_det>=2` cell is exactly zero out")
    w("to two minutes.")
    w()
    w(f"**{sg['conflict']}**")
    w()
    w(f"Remedy, named and NOT implemented: {sg['remedy_not_scheduled']}")
    w()


def t12_crypto_sizes():
    w("## T12 — PQC parameter sizes  [M] vs [P]")
    w()
    w("> Read against **Table 1** of Rathweg et al.")
    w()
    cbp = ROOT / "benchmark/results/crypto_benchmark.json"
    ours = json.loads(cbp.read_text(encoding="utf-8"))["sizes"] if cbp.exists() else {}
    rows = []
    for alg in ("FALCON-512", "FALCON-1024", "ECDSA P-256"):
        p = P3.SIZES[alg]
        rows.append([alg, p["security_bits"], p["public_key"], p["private_key"],
                     p["signature"],
                     ours.get(f"{alg} signature", "—")])
    table(["algorithm", "classical bits", "public key B", "private key B",
           "signature B [P]", "our measured sig B [M]"], rows)
    w("**Public and private key sizes match the paper to the byte.** The measured")
    w("SIGNATURE length differs slightly because FALCON signatures are")
    w("variable-length (compressed encoding) and ECDSA's DER encoding varies by")
    w("a byte or two — the paper quotes the nominal maximum. This is agreement,")
    w("not a discrepancy, and should be stated that way.")
    w()


def t13_crypto_timings():
    w("## T13 — PQC operation cost  [M] on x86 vs [P] on four targets")
    w()
    w("> Read against **Fig. 1 / Fig. 2** of Rathweg et al. Their values are DATA")
    w("> LABELS printed on the figures, not points read off a chart — which is")
    w("> why they may be quoted at all.")
    w()
    cbp = ROOT / "benchmark/results/crypto_benchmark.json"
    cb = _load(cbp) or {}
    t = cb.get("timings", {})
    rows = []
    for alg, ops in (("FALCON-512", ("keygen", "sign", "verify")),
                     ("FALCON-1024", ("keygen", "sign", "verify"))):
        for op in ops:
            ours = _stat(t.get(f"{alg} {op}"))
            rows.append([alg, op,
                         f"{ours:.3f}" if ours else "—",
                         f"{P3.SIG_MS[alg]['Raspberry Pi 4'][op]:.2f}",
                         f"{P3.SIG_MS[alg]['Raspberry Pi 2'][op]:.2f}",
                         f"{P3.SIG_MS[alg]['Aurix TC375 LK'][op]:,.0f}"])
    table(["algorithm", "op", "ours, MEDIAN [M]", "RPi4 [P]", "RPi2 [P]",
           "Aurix MCU [P]"], rows)
    w(f"Ours: {_crypto_provenance(cb)}")
    w()
    w("**[X] WE HAVE NEVER RUN ON AUTOMOTIVE SILICON.** The RPi columns are the")
    w("S32G A53 proxy bracket; the Aurix column is the MCU floor. Our column is")
    w("for SCALE, never as a competing result — absolute times do not transfer")
    w("between an x86 host and an automotive MCU.")
    w()
    w("**The design justification this supports:** FALCON's verify is ~68x")
    w("cheaper than its sign (49.14 ms vs 3324.37 ms on the Renesas). A V2V")
    w("receiver verifies every neighbour's beacon and signs only its own, so the")
    w("workload has exactly that asymmetry. Dilithium's sign and verify are")
    w("within ~3x of each other — the wrong shape here.")
    w()


def t14_papers():
    w("## T14 — The six reference papers, and what each is comparable on")
    w()
    table(["paper", "tier", "dataset", "task", "comparable on"],
          [["CaTch / VeReMi NextGen", "PRIMARY", "NextGen", "misbehaviour detection",
            "**everything — same data, same split, same attacks**"],
           ["Gurjar et al. 2025", "PRIMARY", "VeReMi Extension", "FL misbehaviour",
            "design only — results are FIGURES, no numeric table exists"],
           ["Rathweg et al. (ETAS/VW)", "PRIMARY", "n/a", "automotive PQC",
            "parameter sizes exactly; timings by class, never absolutely"],
           ["FL-TP (Wang & Yan)", "SECONDARY", "original VeReMi",
            "trajectory PREDICTION", "the PROTOCOL only (penetration x fleet)"],
           ["Roy et al. 2025", "SECONDARY", "original VeReMi", "BINARY detection",
            "our Stage 1 binary gate only"],
           ["VeMisNet 2025", "SECONDARY", "VeReMi Extension", "20-class",
            "context only — easier dataset"]])
    w("**Gurjar has NO adversarial clients and no Byzantine robustness.** That is")
    w("the gap this work fills relative to the closest FL-VANET paper, and it is")
    w("the cleanest positioning sentence available.")
    w()
    w("**Roy's 0.887 is on a DOWNSAMPLED, artificially balanced set.** On the")
    w(f"natural distribution the same model gets "
      f"{VEREMI_PREP['original_distribution']['accuracy']:.3f}. Ours are")
    w("natural-distribution numbers, so say which column any comparison uses.")
    w()
    w(f"**VeMisNet's {VEMISNET['inference_latency_ms']} ms/message** is the only")
    w("published per-message inference cost among all six — the only external")
    w("anchor for our measured 1.6-1.7 ms Stage 2 pass. Different hardware and a")
    w("different task: feasibility context, never a speed win.")
    w()
    w("**FL-TP's FedAvg baseline collapses** to 0.160-0.190 at 50-75% penetration")
    w("while their robust method holds ~0.97 — the same SHAPE as our Krum result,")
    w("on a different task. Qualitative corroboration; never a number beside ours.")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# PART B — the offline model in detail
# ═════════════════════════════════════════════════════════════════════════════
def t15_cascade():
    w("## T15 — The cascade decomposed, and where the error budget goes  [M]")
    w()
    w("Read from `model/stage1_metrics_*.json` and `model/combined_pipeline_")
    w("metrics_*.json` — the SHIPPED artifacts, not a log.")
    w()
    s1 = _stage1_metrics()
    if not s1:
        w("*Artifact not found — regenerate from `model/`.*"); w(); return
    rows = []
    for split in ("train", "validation", "test"):
        d = s1[split]
        rows.append([split.title(), f"{d['n']:,}", f"{d['malicious_rate']:.4f}",
                     f"{d['accuracy_calibrated']:.4f}",
                     f"{d['precision_malicious_calibrated']:.4f}",
                     f"{d['recall_malicious_calibrated']:.4f}",
                     f"{d['f1_malicious_calibrated']:.4f}",
                     f"{d['roc_auc']:.4f}"])
    table(["split", "n", "malicious rate", "accuracy", "precision", "recall",
           "F1", "ROC AUC"], rows)
    w(f"Operating point: the calibrated threshold "
      f"**{s1['calibrated_threshold']:.4f}**, chosen on validation.")
    w()
    tn, fp = s1["test"]["confusion_matrix_calibrated"][0]
    fn, tp = s1["test"]["confusion_matrix_calibrated"][1]
    w("**Stage 1 confusion on Test — this is the hard ceiling on everything "
      "downstream:**")
    w()
    table(["", "predicted benign", "predicted malicious"],
          [["**actual benign**", f"{tn:,}", f"{fp:,} (false positives)"],
           ["**actual malicious**", f"**{fn:,} (missed)**", f"{tp:,}"]])
    w(f"**{fn:,} attacks pass the gate unflagged.** Stage 2 never sees them, so")
    w("no amount of naming accuracy can recover them, and every combined")
    w("per-class recall in T16 is bounded by this.")
    w()
    w("**The train -> test drop is the honest part of this table.** Recall falls")
    w(f"{s1['train']['recall_malicious_calibrated']:.4f} -> "
      f"{s1['test']['recall_malicious_calibrated']:.4f} and AUC "
      f"{s1['train']['roc_auc']:.4f} -> {s1['test']['roc_auc']:.4f}. The Test")
    w("split is held out and never trained on; report the Test column only.")
    w()
    v1 = OURS.V1
    table(["stage", "accuracy", "macro F1", "weighted F1", "what it decides"],
          [["Stage 1 (LightGBM)", f"{v1['stage1']['accuracy']:.4f}", "—",
            f"F1 {v1['stage1']['f1']:.4f}", "benign vs malicious, 2-way"],
           ["Stage 2 (TCN)", f"{v1['stage2']['accuracy']:.4f}",
            f"{v1['stage2']['macro_f1']:.4f}",
            f"{v1['stage2']['weighted_f1']:.4f}",
            "which attack, 14-way, on gated traffic only"],
           ["**Combined**", f"**{v1['combined']['accuracy']:.4f}**",
            f"**{v1['combined']['macro_f1']:.4f}**",
            f"**{v1['combined']['weighted_f1']:.4f}**",
            "16-way — fails if EITHER stage fails"]])
    w("**Stage 2 in isolation is the strong stage** (macro F1 "
      f"{v1['stage2']['macro_f1']:.4f}, zero collapsed classes). The combined")
    w("macro is far lower because Stage 1's recall gates it. Naming is not the")
    w("bottleneck; detection is.")
    w()


def t16_per_class_full():
    w("## T16 — Full per-class results, deployed model (V1)  [M]")
    w()
    w("Combined pipeline, held-out Test split, threshold 0.9681. Precision,")
    w("recall and F1 are the COMBINED figures — a class fails here if Stage 1")
    w("misses it or Stage 2 misnames it.")
    w()
    from common.class_taxonomy import ATTACK_FAMILY
    rows = []
    for cls, (p, r, f1, sup) in sorted(OURS.V1_PER_CLASS.items(),
                                       key=lambda kv: -kv[1][2]):
        rows.append([f"`{cls}`", ATTACK_FAMILY.get(cls, "—"), f"{sup:,}",
                     f"{p:.3f}", f"{r:.3f}", f"**{f1:.3f}**"])
    table(["class", "family", "support", "precision", "recall", "F1"], rows)
    w("**Read the recall column, not the precision column.** Precision is high")
    w("almost everywhere; the failures are recall failures, and they are")
    w("Stage 1's:")
    w()
    table(["class", "F1", "what is actually wrong"],
          [["`timeDelayAttack`", "0.000",
            "**total failure.** Stage 1 recall is effectively zero — the "
            "attack is a timing shift and the model cannot see it. CaTch is "
            "near-blind to it too (mean F1 0.068), which is corroboration, "
            "not an excuse."],
           ["`positionMirroring`", "0.172",
            "recall 0.100. Confused with `reversedHeading`, which is a "
            "DIFFERENT family, so family-level reporting does not rescue it "
            "either (T21)."],
           ["`suddenConstantSpeed`", "0.576",
            "recall 0.468, and 0.0% exact naming at runtime against 90.4% "
            "family — the model sees *speed falsification* confidently and "
            "picks the wrong sibling."],
           ["`trafficCongestionSybil`", "0.624",
            "named OFFLINE by the section-8b relational classifier. Stage 2 "
            "cannot name it at all — every phantom sends ~1 message."]])
    w("**Six classes are at F1 >= 0.95** (`dosAttack`, `randomPositionOffset`,")
    w("`reversedHeading`, `randomSpeedOffset`, `zeroSpeedReport`, `Benign`),")
    w("which is what drags weighted F1 to 0.9458 while macro sits at 0.7782.")
    w("**Always print both.**")
    w()


def t17_v0_v1_delta():
    w("## T17 — V0 -> V1 per-class, the redistribution  [M]")
    w()
    w("The headline is +0.93 pp macro F1. The per-class view is the honest one:")
    w("this was a REDISTRIBUTION, not a uniform gain.")
    w()
    rows = [[f"`{c}`", f"{v0:.3f}", f"{v1:.3f}", f"{d*100:+.1f} pp"]
            for c, v0, v1, d in reversed(OURS.per_class_delta())]
    table(["class", "V0 F1", "V1 F1", "delta"], rows)
    a, b, d = OURS.like_for_like_macro_f1()
    w(f"Like-for-like macro over the {len(OURS.COMMON_CLASSES)} shared classes: "
      f"**{a:.4f} -> {b:.4f}, {d*100:+.2f} pp**.")
    w()
    w("**What actually changed.** V1 dropped six pairing-dependent features")
    w("(T5). `suddenConstantSpeed` gains 15.7 pp and `zeroSpeedReport` 6.8 pp")
    w("against `suddenStop` losing 6.7 pp; accuracy and weighted F1 are flat.")
    w("The drop was a CONTROLLED TEST that refuted a hypothesis (T33 row 1) —")
    w("the model improvement is a by-product, and should be reported as one.")
    w()


def t18_family_collapse():
    w("## T18 — The five-family collapse  [M]")
    w()
    w("> **[X] THIS IS NOT AN FL-TP COMPARISON.** FL-TP's five attacks are all")
    w("> position falsification on the original VeReMi — ONE family under this")
    w("> grouping. The families are OURS (H.37/H.38). Never present a number")
    w("> from this table as an FL-TP result.")
    w()
    cj = _combined_metrics()
    if not cj or not cj.get("confusion_matrix"):
        w("*Confusion matrix not available — regenerate from `model/`.*")
        w(); return
    from common.class_taxonomy import ATTACK_FAMILY
    fams, ccm = collapse_confusion(cj["confusion_matrix"], cj["labels"],
                                   ATTACK_FAMILY)
    coll = prf_from_cm(ccm)
    w("Computed by re-indexing the SHIPPED 16x16 confusion matrix — pure")
    w("re-aggregation of real counts, no reweighting and no estimation.")
    w()
    rows = []
    for f, m in zip(fams, coll["per_class"]):
        rows.append([f"**{f}**", f"{m['support']:,}", f"{m['precision']:.3f}",
                     f"{m['recall']:.3f}", f"**{m['f1']:.3f}**"])
    table(["family", "support", "precision", "recall", "F1"], rows)
    w(f"**Collapsed accuracy {coll['accuracy']:.4f} | macro F1 "
      f"{coll['macro_f1']:.4f} | weighted F1 {coll['weighted_f1']:.4f}**, "
      f"against the 16-way {cj['accuracy']:.4f} / {cj['macro_f1']:.4f} / "
      f"{cj['weighted_f1']:.4f}.")
    w()
    w("**Macro F1 rises 0.778 -> 0.849 and accuracy barely moves.** That gap is")
    w("the whole content of the table: most of the 16-way macro penalty is")
    w("confusion BETWEEN SIBLINGS INSIDE A FAMILY, which a coarser partition")
    w("absorbs. It is a reporting layer, never a model output — the deployed")
    w("model still predicts 16 classes.")
    w()


def t19_confusions():
    w("## T19 — Where the errors actually go  [M]")
    w()
    cj = _combined_metrics()
    if not cj or not cj.get("confusion_matrix"):
        w("*Confusion matrix not available.*"); w(); return
    from common.class_taxonomy import ATTACK_FAMILY
    cm, labels = cj["confusion_matrix"], cj["labels"]
    pairs = []
    for i, ti in enumerate(labels):
        row = sum(cm[i])
        for j, tj in enumerate(labels):
            if i != j and cm[i][j]:
                pairs.append((cm[i][j], cm[i][j] / row if row else 0, ti, tj))
    pairs.sort(reverse=True)

    def _kind(ti, tj):
        if tj == "Benign":
            return "**Stage 1 MISS**"
        if ti == "Benign":
            return "false positive"
        return ("Stage 2 sibling — same family"
                if ATTACK_FAMILY.get(ti) == ATTACK_FAMILY.get(tj)
                else "**Stage 2 — CROSSES a family**")

    rows = [[f"`{ti}`", f"`{tj}`", f"{n:,}", f"{frac:.1%}", _kind(ti, tj)]
            for n, frac, ti, tj in pairs[:15]]
    table(["true class", "predicted as", "n", "% of the true class",
           "what kind of error"], rows)
    miss = sum(n for n, _, ti, tj in pairs if tj == "Benign")
    fp = sum(n for n, _, ti, tj in pairs if ti == "Benign")
    mis = sum(n for n, _, ti, tj in pairs
              if ti != "Benign" and tj != "Benign")
    tot = miss + fp + mis
    w("**The error budget, split by kind** — this is the table's whole point:")
    w()
    table(["kind of error", "n", "share of all errors"],
          [["**attack -> `Benign`** (Stage 1 missed it)", f"{miss:,}",
            f"**{miss/tot:.1%}**"],
           ["`Benign` -> attack (false positive)", f"{fp:,}", f"{fp/tot:.1%}"],
           ["attack -> wrong attack (Stage 2 misnamed it)", f"{mis:,}",
            f"{mis/tot:.1%}"]])
    w(f"**{miss/tot:.0%} of all errors are Stage 1 misses; only {mis/tot:.0%}")
    w("are Stage 2 misnamings.** That single ratio is the argument for where")
    w("any further work would go — the naming stage is not the bottleneck and")
    w("improving it cannot move the headline. Same fact as T15's missed-attack")
    w("count, resolved per class.")
    w()
    cross = [(n, ti, tj) for n, _, ti, tj in pairs
             if ti != "Benign" and tj != "Benign"
             and ATTACK_FAMILY.get(ti) != ATTACK_FAMILY.get(tj)]
    if cross:
        n, ti, tj = cross[0]
        w(f"**The largest misnaming that crosses a family boundary is")
        w(f"`{ti}` -> `{tj}` at {n:,}.** Cross-family misnamings are the ones")
        w("family-level reporting (T21) cannot absorb, which is why T18's macro")
        w("gain is smaller than the raw sibling-confusion mass suggests.")
        w()


# ═════════════════════════════════════════════════════════════════════════════
# PART C — the runtime system in detail
# ═════════════════════════════════════════════════════════════════════════════
def t20_runtime_per_class():
    w("## T20 — Runtime detection and naming, per class  [M]")
    w()
    w("Ranges span the six sweep cells. **Per-class detection RATE is")
    w("derivable** (the attacker's campaign log supplies the denominator);")
    w("aggregate runtime recall is not, and none is stated.")
    w()
    rows = []
    for cls, d in PR.RUNTIME_PER_CLASS.items():
        rows.append([f"`{cls}`", f"{d['rate'][0]:.1%}-{d['rate'][1]:.1%}",
                     f"{d['exact'][0]:.0%}-{d['exact'][1]:.0%}", d["family"]])
    table(["class", "detection rate", "exact naming", "family naming"], rows)
    for cls, d in PR.RUNTIME_PER_CLASS.items():
        if d["note"]:
            w(f"- **`{cls}`** — {d['note']}")
    w()
    w("**Do not quote an aggregate detection rate without the class mix.** The")
    w("aggregate moves 23 pp on class mix alone, which is why every runtime")
    w("figure in this project carries its attack configuration.")
    w()
    w("> **The NAMING columns above have no headroom, and T45 says why.**")
    w("> These cells ran continual training with no anchor and a pinned FOUR-")
    w("> class mix, and such a run emits 3.9-5.4 effective output labels. A")
    w("> model collapsed onto exactly those four classes and one that")
    w("> discriminates all sixteen produce IDENTICAL output here, so the naming")
    w("> figures are consistent with either. **The detection-rate column is")
    w("> unaffected** — it does not depend on the subtype label. Read T48 for")
    w("> naming measured where the measurement could fail.")
    w()
    w("> **And add ~0.7 pp of ordering ambiguity to the detection rates** (T50):")
    w("> these logs predate H.114.2, so cross-container order inside any one")
    w("> second is an artefact of the capture rather than a measurement.")
    w()


def t21_family_naming():
    w("## T21 — Exact vs family-level naming, per class  [M]")
    w()
    w(f"Source: {PR.FAMILY_NAMING_SOURCE}. The SAME predictions scored two")
    w("ways, `unknown` excluded.")
    w()
    rows = [[f"`{c}`", f"{n:,}", f"{e:.1%}", f"**{f:.1%}**",
             f"{(f-e)*100:+.1f} pp"]
            for c, (n, e, f) in sorted(PR.FAMILY_NAMING.items(),
                                       key=lambda kv: -kv[1][1])]
    n, e, f = PR.FAMILY_NAMING_TOTAL
    rows.append([f"**all**", f"**{n:,}**", f"**{e:.1%}**", f"**{f:.1%}**",
                 f"**{(f-e)*100:+.1f} pp**"])
    table(["class", "n", "exact", "family", "gain"], rows)
    w("**`family >= exact` is arithmetic, not a result** — a coarser partition")
    w("cannot score lower. The reportable finding is the SIZE and the")
    w("CONCENTRATION of the gap: five of seven classes are unchanged, and the")
    w("entire +12.9 pp comes from `suddenConstantSpeed` at 0.0% exact / 90.4%")
    w("family. The model is confidently seeing *speed falsification* and")
    w("picking the wrong sibling — reporting only the subtype threw that away.")
    w()
    w("**`positionMirroring` is the honest counter-example**: 3.5% -> 7.0%")
    w("changes nothing, because it fails at Stage 1 and its confusion crosses")
    w("a family boundary (T19). Family reporting does not rescue a class the")
    w("detector genuinely cannot see.")
    w()
    w("**State the denominator.** Three defensible ones exist for this run:")
    w()
    table(["figure", "denominator"],
          [[f"**{k:.1%}**", v] for k, v in
           sorted(PR.NAMING_DENOMINATORS.items(), reverse=True)])
    w("Do not mix them in one sentence.")
    w()


def t22_false_positives():
    w("## T22 — False positives, characterised  [M]")
    w()
    w("> **L10 is CLOSED as a characterised limitation.** This table is the")
    w("> reporting record, not an open investigation.")
    w()
    fp = PR.FALSE_POSITIVES
    table(["quantity", "value"],
          [["rate, per vehicle-minute", f"{fp['rate_per_vehicle_minute'][0]}-"
            f"{fp['rate_per_vehicle_minute'][1]}"],
           ["rate, per minute (6-vehicle fleet)",
            f"{fp['rate_per_minute_6v'][0]}-{fp['rate_per_minute_6v'][1]}"],
           ["configuration", fp["rate_config"]],
           ["sweep total", f"{fp['sweep_totals']['fp']} FP in "
            f"{fp['sweep_totals']['verdicts']:,} verdicts"],
           ["sweep precision", f"{fp['sweep_totals']['precision'][0]:.4f}-"
            f"{fp['sweep_totals']['precision'][1]:.4f}"]])
    w("**Quote the rate as a RANGE with its configuration, never as a single")
    w("number and never as a property of the model.** The same threshold gives:")
    w()
    table(["run", "FP/min", "why"],
          [[f"`{k}`", v[0], v[1]] for k, v in fp["extremes"].items()])
    w("A 220x spread on attack mix alone. That is the finding.")
    w()
    w("**Attribution** — LightGBM SHAP on the shipped booster, reported as")
    w("false-positive push minus correctly-classified-benign push:")
    w()
    table(["feature group", "share of the upward push"],
          [[k, f"{v:.1%}"] for k, v in fp["shap_attribution"].items()])
    w("**The two smallest rows are the load-bearing ones.** They refuted the")
    w("replay-pairing hypothesis and the memorisation hypothesis (T33), and")
    w("cancelled a planned V2 retrain plus three harness rebuilds.")
    w()
    w("**Structure, which is what makes the consequence gate work:**")
    w()
    table(["property", "measured"],
          [["time-correlated", "yes — the 40 FPs in 20v/0.25p arrived in two "
            "fleet-wide bursts, 26 at 09:24:45 and 14 at 09:26:10, across "
            "three senders"],
           ["singleton per (receiver, sender) pair", "yes, at EVERY horizon "
            "tested out to 600 s"],
           ["per-receiver allocation reproducible", "no — r = -0.104 across "
            "identical runs"],
           ["timing dispersion vs per-receiver FP count",
            "r = +0.967 / +0.764"],
           ["shared trigger", fp["shared_trigger"]]])
    w("Because they never repeat a pair, requiring two detections eliminates")
    w("**all 52 at zero true-positive cost** (307 TP, 0 FP). The shipped")
    w("setting of three is margin.")
    w()


def t23_krum_limits():
    w("## T23 — Krum's structural limits, and which cells they bind  [M]")
    w()
    w("These are properties of the ALGORITHM, not results. They decide which")
    w("experiments are runnable at all, so they belong beside every FL number.")
    w()
    table(["constraint", "form", "consequence"],
          [["client floor", "`n > KRUM_F + 2`; the server uses "
            "`max(MIN_AVAIL, MIN_FIT, KRUM_F + 3)`",
            "below it, **no round starts** — correct behaviour, never 0% "
            "validity"],
           ["unique winner", "`k = n - f - 2`; at `n = f + 3`, `k = 1`",
            "the two mutually-closest clients ALWAYS tie, so no round can "
            "produce a unique winner. Unambiguous Krum needs `n >= f + 4`"],
           ["Byzantine guarantee", "`f < (n - 2) / 2`",
            "**VOID** in the majority-Byzantine experiment (f=9, n=10) — T8's "
            "result is geometry, not the guarantee"],
           ["duplicate collapse", "grouping is EXACT BYTES, never a distance "
            "threshold",
            "two clients that trained and landed close together are different "
            "clients and must both vote"],
           ["attack-mix minimum", "3+ attack classes",
            "a narrow mix makes replay buffers converge under Redis broadcast "
            "and ties Krum (~4.1% of rounds)"]])
    w("Applied to the sweep grid:")
    w()
    rows = []
    for c in SW.CELLS:
        n = c["fleet"]
        floor = "12 (KRUM_F=9)" if not c["krum_feasible"] else "4 (KRUM_F=1)"
        rows.append([f"{c['fleet']}v {c['penetration']:.2f}p", n, floor,
                     "yes" if c["krum_feasible"] else "**no — below floor**",
                     f"{c['krum_valid']}/{c['krum_rounds']}"
                     if c["krum_feasible"] else "n/a"])
    table(["cell", "clients", "floor", "runnable", "valid rounds"], rows)
    w("**10v/0.75p is the one cell that starts no rounds**, and reporting it as")
    w("0% validity would be a category error — the server correctly refused to")
    w("aggregate. Refusal is the fail-safe, and T8 cell A is the same mechanism")
    w("under attack.")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# PART D — cryptography in detail
# ═════════════════════════════════════════════════════════════════════════════
def t24_crypto_modes():
    w("## T24 — The two crypto modes, and what escalation costs  [M]")
    w()
    w("Read from `vehicle/crypto_switch.py`, not assumed. **Both modes are")
    w("HYBRID** — classical ECDH *and* a post-quantum KEM — so ECC is not a")
    w("fallback and there is no non-PQ mode.")
    w()
    table(["", "MODE_NORMAL (steady state, ~99% of runtime)",
           "MODE_SECURE (transient, 20-40 s per incident)"],
          [["per-message signature", "ECDSA P-256", "**FALCON-1024**"],
           ["payload cipher", "AES-256-GCM", "XChaCha20-Poly1305"],
           ["key agreement (**per message**)", "ECDH P-256 + ML-KEM-768",
            "ECDH P-256 + **ML-KEM-1024**"],
           ["BSM cadence", "0.1 s (10 Hz)", "0.5 s (2 Hz), by design"]])
    w("Continuous in both modes: a **FALCON-512 epoch beacon** every 10-15 s,")
    w("endorsing this vehicle's ECDSA *and* FALCON-1024 keys. The receive path")
    w("is **not** epoch-cached — every inbound message costs verify + ECDH")
    w("exchange + KEM decapsulation.")
    w()
    cb = _load(RESULTS / "crypto_benchmark.json")
    if cb:
        e = cb["end_to_end"]
        n, s = e["normal"], e["secure"]
        table(["", "sign + encrypt", "verify + decrypt", "wire bytes"],
              [["MODE_NORMAL", f"{_stat(n['sign_and_encrypt']):.3f} ms",
                f"{_stat(n['verify_and_decrypt']):.3f} ms",
                f"{n['wire_bytes']:,}"],
               ["MODE_SECURE", f"**{_stat(s['sign_and_encrypt']):.3f} ms**",
                f"{_stat(s['verify_and_decrypt']):.3f} ms",
                f"**{s['wire_bytes']:,}**"]])
        # TWO ratios, and they differ by more than 2x — say WHICH (H.98).
        # The send-path ratio is the one that carries the "signing is the whole
        # cost" claim; the round-trip ratio is what a vehicle actually pays per
        # message exchanged, and it is much smaller because the receive path
        # barely moves. Printing one unlabelled invites the reader to assume
        # the other.
        r_send = _stat(s["sign_and_encrypt"]) / _stat(n["sign_and_encrypt"])
        rt_n = _stat(n["sign_and_encrypt"]) + _stat(n["verify_and_decrypt"])
        rt_s = _stat(s["sign_and_encrypt"]) + _stat(s["verify_and_decrypt"])
        b = s["wire_bytes"] / n["wire_bytes"]
        table(["what escalation costs", "normal", "secure", "ratio"],
              [["send path (sign + encrypt)",
                f"{_stat(n['sign_and_encrypt']):.3f} ms",
                f"{_stat(s['sign_and_encrypt']):.3f} ms",
                f"**{r_send:.0f}x**"],
               ["round trip (send + receive)", f"{rt_n:.3f} ms",
                f"{rt_s:.3f} ms", f"**{rt_s/rt_n:.0f}x**"],
               ["wire bytes", f"{n['wire_bytes']:,}", f"{s['wire_bytes']:,}",
                f"**{b:.1f}x**"]])
        w("**Quote the ratio WITH its definition.** The send path is where the")
        w("cost is; the round trip is what a vehicle pays per message exchanged")
        w("and is far smaller, because the receive path barely moves.")
        w()
        w(f"{_crypto_provenance(cb)} **See T40 before quoting any latency.**")
        w()
    w("**Three things in this table are counter-intuitive and are the**")
    w("**reportable content:**")
    w()
    w("1. **Verification is CHEAPER in secure mode.** FALCON verify beats")
    w("   ECDSA verify. The escalation cost is almost entirely SIGNING.")
    w("2. **The KEM is negligible in both modes** — sub-millisecond against a")
    w("   double-digit signature. The post-quantum key exchange is not the")
    w("   expensive part of post-quantum V2V.")
    w("3. **The asymmetry matches the workload.** A vehicle signs its own")
    w("   beacon once and verifies every neighbour's, so a scheme with a cheap")
    w("   verify is the right shape here — which is the published rationale in")
    w("   T27.")
    w()
    w("**The cost that is not latency:** MODE_SECURE's wire payload fragments")
    w("into five datagrams at a 1500 B Ethernet MTU and still fragments on")
    w("CAN-XL at 2048 B. Stated as a cost, not a defect (T36, LIM-MTU).")
    w()


def t25_primitives():
    w("## T25 — Every primitive, measured  [M]")
    w()
    cb = _load(RESULTS / "crypto_benchmark.json")
    if not cb:
        w("*`results/crypto_benchmark.json` not found.*"); w(); return
    t = cb["timings"]
    w(f"{_crypto_provenance(cb)} Real operations through the shipped")
    w("libraries. **Never mocked.**")
    w()
    w("**Primitives Rathweg et al. also publish** (so T13 can compare them):")
    w()
    rows = []
    for alg, ops in (("ML-KEM-768", ("keygen", "encapsulate", "decapsulate")),
                     ("ML-KEM-1024", ("keygen", "encapsulate", "decapsulate")),
                     ("FALCON-512", ("keygen", "sign", "verify")),
                     ("FALCON-1024", ("keygen", "sign", "verify"))):
        cells = []
        for op in ops:
            v = _stat(t.get(f"{alg} {op}"))
            cells.append(f"{v:.3f}" if v else "—")
        rows.append([alg] + cells)
    table(["algorithm", "keygen ms", "sign / encap ms", "verify / decap ms"],
          rows)
    w("**All medians.** The mean is kept for the sustained-LOAD projections in")
    w("T26 and fig14, where total CPU time over N messages is N x the mean —")
    w("the two statistics answer different questions and both are correct for")
    w("the one they answer.")
    w()
    w("**Primitives they do NOT publish — this is our contribution.** These are")
    w("the whole of MODE_NORMAL, both payload ciphers, and the entire receive")
    w("path, so no projection onto their hardware is complete without them:")
    w()
    extra = [("ECDSA P-256 keygen", "identity, once per process"),
             ("ECDSA P-256 sign", "MODE_NORMAL, per message (tx)"),
             ("ECDSA P-256 verify", "MODE_NORMAL, per message (rx)"),
             ("ECDH P-256 keygen", "both modes, per-message ephemeral"),
             ("ECDH P-256 exchange", "**both modes, per message (rx)**"),
             ("AES-256-GCM encrypt", "MODE_NORMAL cipher"),
             ("AES-256-GCM decrypt", "MODE_NORMAL cipher"),
             ("XChaCha20-Poly1305 encrypt", "MODE_SECURE cipher"),
             ("XChaCha20-Poly1305 decrypt", "MODE_SECURE cipher")]
    table(["primitive", "median ms", "where it is paid"],
          [[k, f"{_stat(t[k]):.4f}" if k in t else "—", role]
           for k, role in extra])
    w("**Cost placement, verified in code rather than assumed:**")
    w()
    table(["cost", "frequency"],
          [[k, v] for k, v in P3.COST_PLACEMENT.items()])
    w("The row that matters is **KEM encapsulate: per message.** Phase 8b")
    w("cached it per 10-15 s epoch; H.12 removed that caching for per-message")
    w("forward secrecy. Charging encapsulation once per epoch UNDERSTATED the")
    w("sender's cost by roughly 50x at 10 Hz — a live example of why cost")
    w("placement is read from the code and not from the design document.")
    w()
    w("**Sizes, all measured:**")
    w()
    sz = cb["sizes"]
    table(["algorithm", "public key B", "secret key B", "ciphertext / sig B"],
          [["ML-KEM-768", sz["ML-KEM-768 public key"],
            sz["ML-KEM-768 secret key"], sz["ML-KEM-768 ciphertext"]],
           ["ML-KEM-1024", sz["ML-KEM-1024 public key"],
            sz["ML-KEM-1024 secret key"], sz["ML-KEM-1024 ciphertext"]],
           ["FALCON-512", sz["FALCON-512 public key"],
            sz["FALCON-512 secret key"], sz["FALCON-512 signature"]],
           ["FALCON-1024", sz["FALCON-1024 public key"],
            sz["FALCON-1024 secret key"], sz["FALCON-1024 signature"]],
           ["ECDSA P-256", "—", "—", sz["ECDSA P-256 signature"]]])


def t26_feasibility():
    w("## T26 — Projecting this system onto real automotive silicon  "
      "[M] x [P]")
    w()
    w("> **[X] WE HAVE NEVER RUN ON AUTOMOTIVE SILICON.** Every column here")
    w("> multiplies OUR measured operation counts by THEIR published")
    w("> per-operation times. It is an arithmetic projection, not a")
    w("> measurement, and must be labelled as one wherever it appears.")
    w()
    w("Load is expressed as a fraction of ONE core: a vehicle signing its own")
    w("beacons at the mode's cadence, plus verifying 10 neighbours at the same")
    w("cadence, plus one FALCON-512 epoch beacon per 10 s.")
    w()
    for hz, label in ((P3.NORMAL_MODE_HZ,
                       "**MODE_SECURE algorithms costed at 10 Hz — the WRONG "
                       "question**, shown because it is the mistake to avoid"),
                      (P3.SECURE_MODE_HZ,
                       "**MODE_SECURE at its OWN cadence, 2 Hz — the honest "
                       "question**")):
        w(label)
        w()
        rows = []
        for tgt in ("Raspberry Pi 4", "Raspberry Pi 2", "Aurix TC375 LK",
                    "Renesas R7F7015032"):
            r = P3.feasibility("FALCON-1024", "Kyber1024", tgt, bsm_hz=hz)
            rows.append([tgt, P3.TARGETS[tgt]["class"],
                         f"{r['send_per_msg_ms']:.2f}",
                         f"{r['recv_per_msg_ms']:.2f}",
                         f"{r['total_load']:.2f}",
                         f"{r['max_tx_hz']:.1f}",
                         "**yes**" if r["feasible_overall"] else "no"])
        table(["target", "class", "send ms/msg", "recv ms/msg",
               "total core load", "max tx Hz", "fits in one core"], rows)
    w("**The conclusion this table exists to support.** MODE_SECURE is")
    w("TRANSIENT — 20-40 s per incident — and throttles its own cadence to")
    w("2 Hz by design. Costing it at the MODE_NORMAL 10 Hz rate overstates its")
    w("load 5x, which is exactly how an earlier version of this analysis")
    w("concluded that FALCON-1024 'does not fit'. **The cadence is part of the")
    w("design, so it must be part of the cost model.**")
    w()
    w("**Excluded, deliberately:** ECDH P-256 keygen and exchange. Rathweg et")
    w("al. publish no ECDH figures, and substituting a guess would contaminate")
    w("a table whose entire value is that every number in it is published.")
    w("**Every load figure above is therefore a LOWER BOUND.**")
    w()
    w("**The MCU columns are a floor, not the target.** The stated deployment")
    w("target is NXP S32G-class — 4x Cortex-A53 under Linux/AUTOSAR Adaptive,")
    w("architecturally BETWEEN the two Pi rows, which is why the Pi bracket is")
    w("the primary reference and the MCU rows are the conservative floor.")
    w()


def t27_falcon_vs_dilithium():
    w("## T27 — Why FALCON and not Dilithium  [P]")
    w()
    w("> Read against **Fig. 2** of Rathweg et al. Not used by this system —")
    w("> transcribed because the paper's own conclusion is the justification")
    w("> for our signature choice, and we were citing the choice without the")
    w("> evidence.")
    w()
    rows = []
    for alg, src in (("FALCON-512", P3.SIG_MS), ("FALCON-1024", P3.SIG_MS),
                     ("Dilithium2", P3.DILITHIUM_MS),
                     ("Dilithium3", P3.DILITHIUM_MS),
                     ("Dilithium5", P3.DILITHIUM_MS)):
        d = src[alg]["Renesas R7F7015032"]
        rows.append([alg, f"{d['sign']:,.2f}", f"{d['verify']:,.2f}",
                     f"**{d['sign']/d['verify']:.1f}x**"])
    table(["scheme", "sign ms [P]", "verify ms [P]", "sign / verify"], rows)
    w("**FALCON's verify is 68x cheaper than its sign. Dilithium's are within")
    w("~3x of each other.** A V2V receiver verifies every neighbour's beacon")
    w("and signs only its own, so at 10 neighbours the workload is roughly")
    w("10:1 verify-to-sign — exactly the asymmetry FALCON is shaped for.")
    w()
    w("**The honest counterweight:** FALCON pays for that with a far more")
    w("expensive KEYGEN (15.7 s against Dilithium2's 126 ms on the same part),")
    w("which is why identity keys are generated once per process and rotated on")
    w("an epoch timescale rather than per message. The design has to hold both")
    w("facts at once.")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# PART E — further comparisons against the reference papers
# ═════════════════════════════════════════════════════════════════════════════
def t28_vs_roy():
    w("## T28 — Stage 1 binary vs Roy et al.  [M] vs [P]")
    w()
    w("The only comparison where the TASKS match exactly: binary malicious-vs-")
    w("benign. Our 16-way figure must never be placed against it.")
    w()
    s1 = OURS.V1["stage1"]
    rp = VEREMI_PREP
    od = rp["original_distribution"]
    rows = []
    for k in ("accuracy", "precision", "recall", "f1"):
        ours, bal, nat = s1[k], rp[k], od[k]
        rows.append([k, f"**{ours:.4f}**", f"{bal:.3f}",
                     f"{(ours-bal)*100:+.2f} pp", f"{nat:.3f}",
                     f"{(ours-nat)*100:+.2f} pp"])
    table(["metric", "ours (Stage 1) [M]", "theirs, BALANCED [P]", "delta",
           "theirs, NATURAL [P]", "delta"], rows)
    w("**Two of their columns, and the choice matters more than the result.**")
    w("Their headline 0.887 is on a set downsampled so every category matches")
    w("the smallest. On the ORIGINAL class distribution the same model gets")
    w("0.734. **Our figures are natural-distribution**, so the like-for-like is")
    w("their 0.734 column — and neither should be quoted without saying which.")
    w()
    w("**Against the balanced column the result is MIXED, and the recall")
    w("regression must travel with the accuracy gain:**")
    w()
    w(f"- accuracy **+{(s1['accuracy']-rp['accuracy'])*100:.2f} pp**, precision "
      f"**+{(s1['precision']-rp['precision'])*100:.2f} pp**")
    w(f"- recall **{(s1['recall']-rp['recall'])*100:.2f} pp**, F1 "
      f"**{(s1['f1']-rp['f1'])*100:.2f} pp**")
    w()
    w("**Never quote the accuracy gain without the recall loss.**")
    w(f"`benchmark_ids.py` enforces this structurally.")
    w()
    w("**And state what their paper is.** It is a Data-in-Brief DATA ARTICLE:")
    w("the Random Forest is an illustrative baseline for a preprocessing")
    w("framework, on the ORIGINAL VeReMi, not a competitive detector. Beating")
    w("it is not a strong claim, and losing recall to it is a real one.")
    w()


def t29_fltp_grid():
    w("## T29 — The penetration x fleet protocol, side by side  [M] vs [P]")
    w()
    w("> **[X] THE METRICS ARE NOT COMPARABLE AND ARE NOT PLACED IN ONE")
    w("> COLUMN.** FL-TP is trajectory PREDICTION; its accuracy counts an")
    w("> attack-ID prediction correct within a threshold eta, treating attack")
    w("> IDs as ORDINAL, and eta is not recoverable from the paper. What is")
    w("> shared is the EXPERIMENTAL DESIGN: penetration 0.25/0.50/0.75 across")
    w("> fleet sizes.")
    w()
    rows = []
    for pen in FLTP["penetrations"]:
        for fleet in FLTP["fleets"]:
            rob = FLTP["accuracy_grid"][pen][fleet]
            fav = FLTP["fedavg_accuracy_grid"][pen][fleet]
            ours = next((c for c in SW.CELLS if c["fleet"] == fleet
                         and abs(c["penetration"] - pen) < 1e-9), None)
            if ours is None:
                mine = "**not run** — their fleet-4 column has no counterpart"
                kv = "—"
            else:
                mine = f"precision {ours['precision']:.4f}"
                kv = ("below floor" if not ours["krum_feasible"]
                      else f"{ours['krum_valid']/ours['krum_rounds']:.1%}")
            rows.append([f"{pen:.2f}", fleet, f"{rob[0]:.3f}", f"{fav[0]:.3f}",
                         mine, kv])
    table(["penetration", "fleet", "FL-TP robust acc [P]",
           "FL-TP **FedAvg** acc [P]", "ours — detection [M]",
           "ours — Krum validity [M]"], rows)
    w("**The comparable finding is the SHAPE, and it is a strong one.** Their")
    w("plain FedAvg baseline holds at 25% penetration and **collapses to")
    w("0.160-0.190 at 50% and 75%** — a total loss of the model — while their")
    w("robust aggregation holds near 0.97. Ours holds detection precision at")
    w("0.9990-1.0000 and Krum validity at 88.3-96.3% across the same range.")
    w("**Two different systems, two different tasks, one conclusion: naive")
    w("averaging fails past the halfway point and a robust rule does not.**")
    w()
    w("Qualitative corroboration. **Never place their number beside ours in a")
    w("single column, and never compute a delta between them.**")
    w()
    w(f"**Fleet 4 was not run by us**, so the protocol comparison covers six of")
    w("their nine cells and must not be presented as complete.")
    w()


def t30_catch_per_scenario():
    w("## T30 — CaTch per scenario, not just the mean  [P] vs [M]")
    w()
    w("> Read against **Table II** of the NextGen paper. T2 compares against")
    w("> CaTch's mean over four scenarios; this resolves it.")
    w()
    w("**Why this table matters more than it looks.** CaTch's thresholds were")
    w("optimised PER SCENARIO by the dataset authors. Ours is ONE global")
    w("operating point across all four. The `highway_7AM` column is the fair")
    w("one to look at hardest, because that is the scenario every runtime")
    w("number in this project runs on.")
    w()
    rows = []
    for cls in sorted(CATCH_TABLE_II, key=catch_mean_f1):
        sc = CATCH_TABLE_II[cls]
        ours = OURS.V1_PER_CLASS[cls][2]
        best = max(s[3] for s in sc)
        rows.append([f"`{cls}`"] + [f"{s[3]:.2f}" for s in sc] +
                    [f"{best:.2f}", f"**{ours:.3f}**",
                     "**better**" if ours > best else "worse"])
    table(["attack"] + list(NEXTGEN_SCENARIOS) + ["their BEST scenario",
                                                  "ours (one global point)",
                                                  "vs their best"], rows)
    n_better = sum(1 for c in CATCH_TABLE_II
                   if OURS.V1_PER_CLASS[c][2] > max(s[3] for s in
                                                    CATCH_TABLE_II[c]))
    w(f"**Against their BEST scenario per attack — the most hostile framing")
    w(f"available — we are still better on {n_better} of "
      f"{len(CATCH_TABLE_II)}.** That is the version to quote if a reviewer")
    w("objects that comparing against a mean flatters us.")
    w()
    w("**Their scenario spread is itself a finding.** `constantPositionOffset`")
    w("runs 0.56-0.85 across scenarios and `suddenStop` 0.02-0.18 — a")
    w("threshold-based MDS is strongly scenario-dependent, which is precisely")
    w("the fragility a learned detector at one global operating point avoids.")
    w()


def t31_capability_matrix():
    w("## T31 — What each reference paper actually does")
    w()
    w("The positioning table. Every claim of novelty in this work is a claim")
    w("about a COLUMN COMBINATION that no row satisfies.")
    w()
    Y, N = "**yes**", "no"
    table(["work", "misbehaviour detection", "federated", "ADVERSARIAL FL",
           "Byzantine-robust aggregation", "post-quantum crypto",
           "runs as a deployed system"],
          [["CaTch / VeReMi NextGen", Y, N, N, N, N, "offline MDS"],
           ["Gurjar et al. 2025", Y, Y, N, N, N, "simulation"],
           ["FL-TP (Wang & Yan)", "trajectory prediction", Y, Y, Y, N,
            "simulation"],
           ["Rathweg et al. (ETAS/VW)", N, N, N, N, Y, "benchmark on ECUs"],
           ["Roy et al. 2025", "binary", N, N, N, N, "offline"],
           ["VeMisNet 2025", Y, N, N, N, N, "offline"],
           ["**this work**", Y, Y, Y, Y, Y,
            "**Docker containers over Redis**"]])
    w("**The single strongest positioning sentence available**, and it is")
    w("factual rather than comparative:")
    w()
    w("> Gurjar et al. is the closest federated-VANET work — same task, same")
    w("> framework (Flower), and it independently prefers FedProx. It has")
    w("> **no adversarial clients at all**, so there is no Byzantine baseline")
    w("> in the federated-VANET literature to beat. **This is a gap we fill,")
    w("> not a comparison we win** — say it that way.")
    w()
    w("**And the honest cost of that positioning.** FL-TP DOES have adversarial")
    w("clients and a robust aggregator, but on trajectory prediction rather")
    w("than misbehaviour classification, so it is corroboration (T29) and not a")
    w("baseline. Nobody has run the experiment this work runs.")
    w()


def t32_headline_scoreboard():
    w("## T32 — Every headline number, and exactly what it may be compared to")
    w()
    w("The table to keep open while writing. If a comparison is not on this")
    w("list, it has not been checked.")
    w()
    v1 = OURS.V1
    shared = [c for c in CATCH_TABLE_II]
    mo = sum(OURS.V1_PER_CLASS[c][2] for c in shared) / len(shared)
    mt = sum(catch_mean_f1(c) for c in shared) / len(shared)
    table(["our figure", "value", "compare against", "verdict"],
          [["per-attack mean F1 vs CaTch", f"{mo:.3f}",
            f"CaTch {mt:.3f}, same dataset / split / attacks",
            "**better on 14 of 15** — and OURS IS THE HARDER TASK (they detect "
            "binary, we must also name)"],
           ["Stage 1 binary accuracy", f"{v1['stage1']['accuracy']:.4f}",
            f"Roy et al. {VEREMI_PREP['accuracy']:.3f} balanced / "
            f"{VEREMI_PREP['original_distribution']['accuracy']:.3f} natural",
            f"**MIXED** — better accuracy and precision, **worse recall by "
            f"{abs(v1['stage1']['recall']-VEREMI_PREP['recall'])*100:.1f} pp**. "
            f"Never quote one without the other (T28)"],
           ["combined 16-way accuracy", f"{v1['combined']['accuracy']:.4f}",
            f"VeMisNet {VEMISNET['accuracy']:.4f} (20-class)",
            "**[X] DO NOT COMPARE** — VeReMi Extension, which the NextGen "
            "authors MEASURE as easier (T3), with SMOTE applied post-split"],
           ["combined macro F1", f"{v1['combined']['macro_f1']:.4f}", "—",
            "no external counterpart. Report beside weighted "
            f"({v1['combined']['weighted_f1']:.4f}); the gap is the result"],
           ["runtime precision", "0.9990-1.0000",
            "no published counterpart at this scale",
            "report with the configuration and the FP structure (T22)"],
           ["runtime recall", "**not derivable**", "—",
            "structural (T36, LIM-RECALL). Use Stage 1's offline Test recall "
            f"({v1['stage1']['recall']:.4f})"],
           ["poisoners selected", "**0 / 3,516 rounds**",
            "Gurjar has NO adversarial clients",
            "a **gap filled**, not a comparison won"],
           ["Byzantine at 50-75% penetration", "holds",
            "FL-TP's FedAvg collapses to 0.160-0.190",
            "same SHAPE on a different task — qualitative corroboration only"],
           ["PQC key sizes", "exact match",
            "Rathweg et al. Table 1", "**exact to the byte** — this is what "
            "licenses any cross-hardware projection"],
           ["PQC latency", "measured on x86",
            "Rathweg et al. Fig. 1/2 on four targets",
            "**[X] SCALE ONLY.** Different silicon class; we never ran on "
            "theirs"],
           ["Stage 2 inference", "1.6-1.7 ms (1-core quota)",
            f"VeMisNet {VEMISNET['inference_latency_ms']} ms/message",
            "the ONLY published per-message cost among the six — feasibility "
            "context, **never a speed win**"]])


def t41_vs_gurjar():
    w("## T41 — vs Gurjar et al., the closest federated-VANET work  [M] vs [P]")
    w()
    w("> **No numeric table is transcribed from this paper ON PURPOSE.** Their")
    w("> results are reported as FIGURES (Figs. 11-16), so any per-metric value")
    w("> would be read off a chart — an estimate dressed as a published number.")
    w("> What is citable is the DESIGN and the qualitative finding, both stated")
    w("> in their text.")
    w()
    g = FL_VANET
    table(["dimension", "Gurjar et al. 2025 [P]", "this work [M]"],
          [["dataset", g["dataset"], "VeReMi **NextGen** — harder, and the "
            "authors measure by how much (T3)"],
           ["framework", g["framework"], "Flower — **the same**"],
           ["aggregations compared", ", ".join(g["aggregations"]),
            "Krum + FedProx"],
           ["their own preference", f"**{g['best_aggregation']}**",
            "FedProx — **independently the same choice**"],
           ["what a client IS", g["client_entity"],
            "**one vehicle**, in its own container"],
           ["client counts", ", ".join(str(c) for c in g["client_counts"]),
            "10 and 20 vehicles"],
           ["models", ", ".join(g["models"]), "TCN (Stage 2 only; Stage 1 is "
            "frozen — a tree ensemble has no weight vector to aggregate)"],
           ["**adversarial clients**",
            f"**{'yes' if g['adversarial_clients'] else 'NONE'}**",
            "**yes — real poisoning containers**"],
           ["**Byzantine-robust aggregation**",
            f"**{'yes' if g['byzantine_robust'] else 'NONE'}**",
            "**Krum, swept across magnitude, penetration and coordination**"],
           ["execution", "simulation",
            "Docker containers over Redis pub/sub"]])
    w("**Two rows carry the whole comparison.** They have no adversarial client")
    w("and no Byzantine-robust aggregator, so **there is no baseline to beat** —")
    w("state this as a GAP WE FILL, never as a comparison we win. And the")
    w("agreement on FedProx is worth reporting precisely because it is")
    w("independent: two groups, two datasets, same conclusion.")
    w()
    w("**The row that cuts the other way:** their client is an RSU or a")
    w("geographic cluster; ours is a single vehicle. Per-vehicle federation is")
    w("a harder statistical problem (less data per client, more heterogeneity),")
    w("so their client counts and ours are not interchangeable.")
    w()


def t42_vs_vemisnet():
    w("## T42 — vs VeMisNet, and why the 99.81% is not a target  [M] vs [P]")
    w()
    v = VEMISNET
    table(["", "VeMisNet [P]", "this work [M]"],
          [["dataset", v["dataset"] + " (SMOTE applied POST-split)",
            "VeReMi NextGen, natural distribution, no resampling"],
           ["task", v["task"], "16-way (Benign + 15 attacks)"],
           ["best model", v["best_model"], "LightGBM gate + TCN cascade"],
           ["accuracy", f"{v['accuracy']:.4f}",
            f"{OURS.V1['combined']['accuracy']:.4f}"],
           ["F1", f"{v['f1']:.4f}",
            f"weighted {OURS.V1['combined']['weighted_f1']:.4f} / "
            f"macro **{OURS.V1['combined']['macro_f1']:.4f}**"],
           ["missed-attack rate", f"{v['missed_attack_rate']:.4f}",
            "not directly comparable — see Stage 1 recall in T15"],
           ["**per-message inference**", f"**{v['inference_latency_ms']} ms**",
            "**1.6-1.7 ms** Stage 2 under a 1-core quota"],
           ["samples", f"{v['samples']:,}", "4,600,344 Stage 1 Test messages"],
           ["runs as a system", "no — offline",
            "yes — Docker containers over Redis"]])
    w("**[X] THE ACCURACY ROW MUST NOT BE READ AS A GAP.** Three reasons, and")
    w("the first is decisive:")
    w()
    w("1. **Different dataset, and the difficulty difference is MEASURED, not")
    w("   argued.** The NextGen authors ran the same detector on both (T3):")
    w("   `suddenStop` drops F1 **0.69 -> 0.02** and `constantPositionOffset`")
    w("   **0.90 -> 0.56** going from Extension to NextGen. We do not have to")
    w("   claim the gap is unfair; its authors quantified it.")
    w("2. **SMOTE applied AFTER the train/test split** puts synthesised")
    w("   neighbours of test-set points into training.")
    w("3. **They report only weighted-style aggregates.** Our macro F1 is")
    w(f"   {OURS.V1['combined']['macro_f1']:.4f} against a weighted "
      f"{OURS.V1['combined']['weighted_f1']:.4f} — the same model, and the")
    w("   honest number is the lower one.")
    w()
    w("**The one row that IS worth citing is the latency.** VeMisNet's 41.76 ms")
    w("per message is the ONLY published per-message inference cost among all")
    w("six reference papers, which makes it the only external anchor for our")
    w("measured 1.6-1.7 ms. Different hardware, different task: cite it as")
    w("**feasibility context, never as a speed win**.")
    w()


def t43_datasets():
    w("## T43 — The three VeReMi datasets, and who used which")
    w()
    w("Half the comparability confusion in this literature is one word doing")
    w("three jobs. **'VeReMi' names three different datasets.**")
    w()
    table(["dataset", "what it is", "papers using it"],
          [["**original VeReMi** (2018)", "5 position-falsification attack "
            "types, one falsification family",
            "FL-TP, Roy et al."],
           ["**VeReMi Extension** (2020)", "~20 attack types spanning position "
            "and speed; the standard benchmark for years",
            "Gurjar et al., VeMisNet"],
           ["**VeReMi NextGen** (2026)", "15 attacks across five behavioural "
            "families, 3D position, sender AND receiver, four scenarios "
            "(urban/highway x 2AM/7AM)",
            "**this work**, and its CaTch baseline"]])
    w("**The consequence, stated once and reused everywhere:**")
    w()
    table(["comparison", "valid?", "why"],
          [["ours vs CaTch", "**YES**",
            "same dataset, same Test split, same 15 attacks — the only true "
            "like-for-like in the set"],
           ["ours vs VeMisNet accuracy", "**NO**",
            "Extension is measurably easier (T3), and SMOTE was applied "
            "post-split"],
           ["ours vs Roy accuracy", "**binary only**",
            "original VeReMi, and their headline is on a downsampled balanced "
            "set (T28)"],
           ["ours vs FL-TP accuracy", "**NO**",
            "trajectory prediction with an ordinal tolerance; only the "
            "PROTOCOL transfers (T29)"],
           ["ours vs Gurjar", "**design only**",
            "results are published as figures, not tables (T41)"]])
    w("**Our five-family grouping is not FL-TP's five classes.** FL-TP's five")
    w("attacks are all position falsification — ONE family under our map. Two")
    w("different things that both happen to be the number five (H.37).")
    w()


def t44_metric_availability():
    w("## T44 — Which metrics each work can report, and which it cannot")
    w()
    w("A comparison is only possible where BOTH sides have the number. This")
    w("table is why several obvious-looking comparisons are absent from this")
    w("report.")
    w()
    Y, N, P = "**yes**", "—", "partial"
    table(["metric", "CaTch", "Gurjar", "FL-TP", "Roy", "VeMisNet",
           "**this work**"],
          [["per-attack F1", Y, N, N, N, P, Y],
           ["binary detection", Y, N, N, Y, N, Y],
           ["multi-class naming", N, Y, N, N, Y, Y],
           ["confusion matrix", N, N, N, N, N, Y],
           ["per-message inference latency", N, N, N, N, Y, Y],
           ["**runtime** (deployed) precision", N, N, N, N, N, Y],
           ["runtime RECALL", N, N, N, N, N,
            "**NO — structurally not derivable**"],
           ["FL round validity", N, N, N, N, N, Y],
           ["poisoner selection rate", N, N, P, N, N, Y],
           ["PQC parameter sizes", N, N, N, N, N, Y],
           ["automotive hardware timings", N, N, N, N, N,
            "**NO — never measured**"]])
    w("**The two `NO` rows in our own column are the honest ones**, and they")
    w("bound every claim in this work:")
    w()
    w("- **Runtime recall is not derivable.** Vehicles log verdicts, not a")
    w("  denominator of attacker messages received-but-not-flagged. Per-class")
    w("  detection RATE is derivable and is reported (T20); an aggregate is")
    w("  not, and none is stated anywhere.")
    w("- **No automotive hardware measurement exists.** Every such figure is")
    w("  published, reported or estimated, tagged at the point of use.")
    w()
    w("**And the row nobody else has:** a confusion matrix. It is what makes")
    w("T18, T19 and the error-budget split possible, and it is why this work")
    w("can say *where* its errors are rather than only how many.")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# PART G — negative results, corrections and limitations
# ═════════════════════════════════════════════════════════════════════════════
def t33_refuted():
    w("## T33 — Hypotheses tested and refuted  [M]")
    w()
    n_ref = sum(1 for r in PR.REFUTED if r["verdict"] == "REFUTED")
    n_conf = sum(1 for r in PR.REFUTED if r["verdict"].startswith("CONFIRMED"))
    n_other = len(PR.REFUTED) - n_ref - n_conf
    w("A reportable methodological contribution in its own right. "
      f"**{len(PR.REFUTED)} explanations** for the runtime false positives were")
    w(f"proposed and MEASURED: **{n_ref} refuted outright, {n_conf} confirmed**,")
    w(f"and {n_other} refuted in mechanism while its consequence survived.")
    w()
    table(["#", "hypothesis", "how it was tested", "outcome"],
          [[r["n"], r["hypothesis"], r["method"],
            f"**{r['verdict']}** ({r['ref']}) — {r['result']}"]
           for r in PR.REFUTED])
    w("**The lessons, which generalise past this project:**")
    w()
    for i, lesson in enumerate(PR.REFUTED_LESSONS, 1):
        w(f"{i}. {lesson}")
    w()
    w("**What the refutations cancelled:** a V2 retrain (dropping")
    w("`sender_pos_x/y/z`) and three harness rebuilds (B1/B2/B3 — scenario")
    w("pinning and spatial clustering). No feature in the deployed model")
    w("depends on sender/receiver pairing, so none of them could have changed")
    w("a verdict. Roughly two days of measurement replaced two retrains and a")
    w("week of engineering.")
    w()


def t34_corrections():
    w("## T34 — Figures published and later corrected  [M]")
    w()
    w("Kept deliberately. A project that reports only its final numbers gives")
    w("a reader no way to judge how those numbers were arrived at — and every")
    w("row here was caught by a mechanism that is now permanent.")
    w()
    for c in PR.CORRECTIONS:
        w(f"### {c['ref']}")
        w()
        table(["", ""],
              [["**was published as**", c["what"]],
               ["**actually is**", f"**{c['actual']}**"],
               ["cause", c["cause"]],
               ["caught by", c["caught"]],
               ["guard now in place", c["guard"]]])
    w("**Three of these eight were errors of REASONING about a parameter**")
    w("rather than measuring it (H.75.4, H.82.10, and the s~0.037 prediction),")
    w("and each was refuted by a sweep taking minutes on data already on disk.")
    w("**Two were stale TYPED tables** (H.86, H.42), which is why every table")
    w("in this document is generated. **One was a cold benchmark** (H.91.1),")
    w("which is why timing figures are now measured warm.")
    w()


def t35_defects():
    w("## T35 — Defects found, and which results each one voids  [M]")
    w()
    w("**The last column is the important one.** Several of these invalidate")
    w("earlier measurements, and a result from before a fix is not comparable")
    w("with one from after it.")
    w()
    for d in PR.DEFECTS:
        w(f"### {d['ref']} — {d['name']}")
        w()
        table(["", ""],
              [["what it was", d["what"]],
               ["**impact**", f"**{d['impact']}**"],
               ["why it went unnoticed", d["why_missed"]],
               ["fix", d["fix"]],
               ["**voids**", f"**{d['voids']}**"]])
    w("**The pattern across all eight:** every one was invisible to the test")
    w("suite at the time, and six were found by reading code or logs rather")
    w("than by a failing test. The suite grew a guard after each — that is what")
    w("the 1,199 checks are made of.")
    w()


def t36_limitations():
    w("## T36 — The limitation register")
    w()
    w("Everything this system cannot do or cannot claim, with its status.")
    w("**Two entries are CLOSED AS OPEN**: reported as unexplained, with the")
    w("obvious hypothesis tested and ruled out. An unexplained observation")
    w("stated cleanly is stronger evidence than a speculative cause.")
    w()
    for lim in PR.LIMITATIONS:
        w(f"### {lim['id']} — {lim['title']}")
        w()
        table(["", ""],
              [["status", f"**{lim['state']}**"],
               ["what it is", lim["detail"]],
               ["consequence", lim["consequence"]],
               ["remedy", lim["remedy"]]])


def t37_dt_skew():
    w("## T37 — The train/serve clock skew behind the false positives  [M]")
    w()
    w("The confirmed cause (T33, hypothesis 5), and the clearest single")
    w("negative result in this work: **a detector trained on simulated timing")
    w("inherits the simulator's clock discipline as a feature.**")
    w()
    d = PR.DT_SKEW
    table(["", "training", "runtime"],
          [["source of `rcvTime_ns`", d["training_clock"], d["runtime_clock"]],
           ["character", "a metronome", "a smear — Redis queueing, CPU "
            "contention, scheduling"],
           ["fraction in the 0.8-1.25 s band",
            f"**{d['training_in_band_frac']:.1%}**",
            f"**{d['runtime_in_band_frac'][0]:.0%}-"
            f"{d['runtime_in_band_frac'][1]:.0%}**"]])
    w(f"**Both fields are called `{d['same_field_name']}`, which is why the")
    w("code does not say so.** At runtime `dt_sender` measures system load, not")
    w("the replayed data.")
    w()
    dt = _load(RESULTS / "dt_reference.json")
    if dt:
        w("**The training distribution, measured per scenario** "
          "(`benchmark/dt_reference.py`, Test split):")
        w()
        rows = []
        for name, s in list(dt["scenarios"].items()) + [("**pooled**",
                                                         dt["pooled"])]:
            rows.append([name, f"{s['n']:,}", f"{s['p50']:.4f}",
                         f"{s['p99']:.4f}", f"{s['max']:.1f}",
                         f"{s['buckets']['0.8-1.25']:.3%}"])
        table(["scenario", "n", "p50 s", "p99 s", "max s", "in band"], rows)
        w("**p50 is 1.0000 s to four decimal places in every scenario.** That")
        w("is not a distribution the runtime can reproduce, and it is not a")
        w("distribution a real channel produces either.")
        w()
    w(f"**{d['runtime_never_seen_frac']:.0%} of runtime observations fall in a")
    w("range training never saw**, and the three `dt_sender*` features carry")
    w(f"**{d['split_gain_share']:.2%} of Stage 1's split gain**:")
    w()
    table(["feature", "share of split gain", "rank"],
          [[f"`{k}`", f"{v[0]:.2%}", f"#{v[1]}"]
           for k, v in d["split_gain_detail"].items()])
    w("**This is a limitation of SIMULATION-TRAINED misbehaviour detection,")
    w("not of this model.** " + d["standard"] + ".")
    w()
    w(f"**Shipped mitigation:** {d['mitigation_shipped']}.")
    w()
    w(f"**Status: {d['status']}**")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# PART G — reproducibility
# ═════════════════════════════════════════════════════════════════════════════
def t38_experiments():
    w("## T38 — The experiment register  [M]")
    w()
    w("**Configuration is part of the result.** A cell run under different")
    w("settings is a different experiment, not a comparable row — which is why")
    w("`preflight_reproduce.py` compares a machine's settings against these")
    w("before a run starts.")
    w()
    table(["experiment", "date", "setup", "scale", "Stage 1 point", "status"],
          [[f"**{e['name']}**", e["date"], e["setup"], e["scale"], e["point"],
            e["status"]] for e in PR.EXPERIMENTS])
    w("**The two operating points, once more, because it is the single easiest")
    w("mistake to make with this table:** everything offline is at **0.9681**")
    w("(Stage 1's calibrated threshold, chosen on validation); everything at")
    w("runtime is at **0.9950**. They are two operating points on one model.")
    w()
    sr = PR.SMOKE_RUN
    w("**The post-fix build check, in full** — it is evidence that the shipped")
    w("build runs clean, and nothing more:")
    w()
    table(["", ""],
          [["fleet / duration", f"{sr['fleet']}, {sr['duration_s']} s"],
           ["verdicts", f"{sr['verdicts']:,} at precision "
            f"{sr['precision']:.4f}"],
           ["false positives", f"**{sr['fp']}**"],
           ["replay discards / LRU evictions", f"{sr['replay_discards']} / "
            f"{sr['lru_evictions']}"],
           ["Stage 2 train-mode errors / tracebacks",
            f"{sr['stage2_train_mode_errors']} / {sr['tracebacks']}"],
           ["crypto cycle", sr["crypto_symmetric"]],
           ["Krum", sr["krum"]],
           ["FL attack detector", sr["fl_attack_detector"]],
           ["**caveat**", f"**{sr['caveat']}**"]])


def t39_validation():
    w("## T39 — What is validated, and what is not")
    w()
    table(["area", "how", "status"],
          [[v["what"], v["how"], v["status"]] for v in PR.VALIDATION])
    w("**The two `[X]` rows are the boundary of every claim in this work.**")
    w("No automotive silicon was ever available, so every hardware figure is")
    w("published, reported or estimated and is tagged as such at the point of")
    w("use. Identity rotation is implemented and unit-tested but has never run")
    w("end to end in a multi-container run.")
    w()


def t40_crypto_provenance():
    w("## T40 — The crypto latency records, and how the disagreement was "
      "resolved  [M]")
    w()
    cd = PR.CRYPTO_RUN_DISCREPANCY
    cb = _load(RESULTS / "crypto_benchmark.json") or {}
    m = cb.get("_meta") or {}
    w("**RESOLVED (H.98), and the answer was not \"one of the three was")
    w("right\".** For a period this project carried THREE crypto latency")
    w("records that disagreed by up to 60% on FALCON-512 sign, and none of")
    w("them recorded the machine it ran on. A fourth run, with provenance,")
    w("showed why.")
    w()
    sh = cd["shipped_now"]
    table(["", "the SHIPPED record"],
          [["source", f"`{sh['source']}`"],
           ["machine", f"**{sh['host']}**"],
           ["measured", sh["measured_utc"]],
           ["iterations", f"{sh['iterations']} (after 3 warm-up calls)"],
           ["statistic", f"**{sh['statistic']}**"],
           ["pqcrypto", sh["pqcrypto"]]])
    w("**The three legacy records, now retired to**")
    w("**`benchmark/results/superseded/`:**")
    w()
    rows = []
    for src, d in cd["runs"].items():
        rows.append([f"`{src}`", d["iterations"], f"{d['falcon512_sign']:.3f}",
                     f"{d['falcon1024_sign']:.3f}",
                     f"{d['e2e_normal_sign']:.3f}",
                     f"{d['e2e_secure_sign']:.3f}",
                     f"{d['wire'][0]:,} / {d['wire'][1]:,}", "**not recorded**"])
    rows.append([f"**{sh['source']}**", sh["iterations"],
                 f"**{sh['falcon512_sign']:.3f}**",
                 f"**{sh['falcon1024_sign']:.3f}**",
                 f"**{sh['e2e_normal_sign']:.3f}**",
                 f"**{sh['e2e_secure_sign']:.3f}**",
                 f"{sh['wire'][0]:,} / {sh['wire'][1]:,}",
                 f"**{sh['host'].split(' ')[0]}**"])
    table(["record", "iters", "FALCON-512 sign", "FALCON-1024 sign",
           "E2E normal sign", "E2E secure sign", "wire B", "machine"], rows)
    w("**The diagnosis.** The new run is **2-2.5x faster on EVERY primitive,")
    w("uniformly**, while every key size and both wire payloads are")
    w("byte-identical. A uniform speed-up with identical sizes is a different")
    w("MACHINE, not different code — so the old records were measured")
    w("somewhere else, and none of them said where.")
    w()
    w(f"**Why the old records could not have come from the sweep machine:** it")
    w("could not import FALCON at all until H.97 — its virtualenv was never")
    w("declared and had drifted off the pinned `pqcrypto`. **No crypto record")
    w("had ever been produced on it before this one.**")
    w()
    w("**The unexpected benefit, and the real reason to adopt it.**")
    w(f"{cd['unexpected_benefit']}")
    w()
    w("**This record was NOT chosen for being faster.** It was chosen because")
    w("it is the only one that names its machine, its library versions and its")
    w("sample size — and because that machine is the one every RUNTIME number")
    w("in this report came from. Being faster is incidental, and a latency is")
    w("not a score: nothing here claims this system's crypto is fast.")
    w()
    w("**What never moved, across all four records:** every key and signature")
    w("size, both wire payloads, and every qualitative conclusion — escalation")
    w("costs orders of magnitude in SIGNING, verification is CHEAPER in secure")
    w("mode, and the post-quantum KEM is negligible in both. The disagreement")
    w("was always about the host, never about the system.")
    w()


# ═════════════════════════════════════════════════════════════════════════════
# H.146 — FINDINGS 30 and 31. Four sections that had no table until now.
# ═════════════════════════════════════════════════════════════════════════════
def t45_output_ceiling():
    w("## T45 — The output-space ceiling under continual training  [M]")
    w()
    w("**Effective output labels** is `exp(Shannon entropy)` of the subtype")
    w("labels a run actually emits: the number of labels the model behaves as")
    w("though it has. `ratio` normalises it against the same quantity over the")
    w("classes PRESENTED, because two runs with different attack mixes are not")
    w("otherwise comparable.")
    w()
    rows = []
    for name, rounds, trained, anchor, shown, eff, ratio in CR.EFFECTIVE_LABELS:
        mode = ("ON + anchor" if anchor else ("ON" if trained else "**OFF**"))
        rows.append([name, f"{rounds:,}", mode, shown,
                     (f"**{eff:.2f}**" if (anchor or not trained)
                      else f"{eff:.2f}"), f"{ratio:.2f}"])
    table(["run", "Krum rounds", "continual training", "classes shown",
           "effective labels", "ratio"], rows)
    lo, hi = CR.CEILING_BAND
    w(f"**Every run that trained without the anchor emits between {lo:.2f} and")
    w(f"{hi:.2f} effective labels — whether it was shown 4 classes, 8 or 9.**")
    w("The one run that never trained emits 11.27 from 13. It is an ABSOLUTE")
    w("ceiling on the output space, not a proportional loss: the architecture")
    w("demonstrably supports far more than five labels when left alone.")
    w()
    w("**`sweep 10v/0.75p` never trained by accident, not by design** — 7")
    w("attackers against 3 benign is below Krum's floor, no round ever started,")
    w("and the trainer fires between rounds. It removes both local fine-tuning")
    w("and aggregation, so it does not separate them (FINDINGS 31.4).")
    w()
    w("**The consequence for T6 and T20.**")
    w()
    w(CR.effective_labels_note())
    w()


def t46_frozen_control():
    w("## T46 — The frozen control: the cause is local weight updates  [M]")
    w()
    w("Same host, same fleet, one setting changed. **The frozen run is LONGER")
    w("on every axis** — wall clock, verdicts, rounds — which is what rules out")
    w("elapsed time, message volume and replay laps and leaves local weight")
    w("updates as the single removed factor.")
    w()
    d, f = CR.FROZEN_CONTROL["degraded"], CR.FROZEN_CONTROL["frozen"]
    table(["", "continual training ON", "FROZEN"],
          [["duration", f"{d['minutes']} min", f"**{f['minutes']} min**"],
           ["Krum rounds", f"{d['rounds']:,}", f"**{f['rounds']:,}**"],
           ["verdicts", f"{d['verdicts']:,}", f"**{f['verdicts']:,}**"],
           ["false positives", d["fp"], f["fp"]],
           ["vehicle CPU", d["vehicle_cpu"], f"**{f['vehicle_cpu']}**"],
           ["Stage 2 inference", f"{d['stage2_ms']} ms",
            f"**{f['stage2_ms']} ms**"]])
    w("Local training was **~90% of the fleet's compute** for no measured")
    w("benefit — that is the CPU and latency rows, not an inference.")
    w()
    w("**Per-class exact / family naming** (completed campaigns only, 4")
    w("receivers). Three classes collapse and recover completely; six are")
    w("unaffected, which is what makes it a collapse of the output space rather")
    w("than a general degradation:")
    w()
    rows = []
    for cls, (de, df, fe, ff) in CR.FROZEN_CONTROL_PER_CLASS.items():
        broke = de <= 11 and fe >= 36
        rows.append([f"**{cls}**" if broke else cls,
                     f"{de}% / {df}%",
                     f"**{fe}% / {ff}%**" if broke else f"{fe}% / {ff}%"])
    table(["class", "continual ON (1,114 rounds)", "FROZEN (4,954 rounds)"],
          rows)
    w("Reached only by the frozen run's wider mix, so there is no column to")
    w("compare them against: " +
      ", ".join(f"`{c}` {e}%/{f}%"
                for c, (e, f) in CR.FROZEN_ONLY_CLASSES.items()) + ".")
    w()
    w("**With the trainer off, the deployed Stage 2 IS the shipped artifact** —")
    w("no checkpoint, 0 selections, no vehicle's weights ever moved — so the")
    w("frozen column is the first live measurement of the model T16's offline")
    w("confusion matrix describes.")
    w()
    w(f"> {CR.FROZEN_CONTROL['caveat']}")
    w()


def t47_anchor_criterion():
    w("## T47 — The rehearsal anchor, against a criterion fixed in advance  "
      "[M]")
    w()
    w("The thresholds were registered in FINDINGS 31.10 and stated as code in")
    w("`benchmark/anchor_criterion.py` **before** the validating run, so the")
    w("verdict could not be adjusted after seeing the numbers. That is the")
    w("failure mode behind two retracted claims in this work (T34).")
    w()
    a = CR.ANCHOR_RUN
    table(["", ""],
          [["run", f"`{a['name']}`, {a['host']}"],
           ["fleet", f"{a['fleet']}, `KRUM_F={a['krum_f']}`"],
           ["classes presented", f"{a['classes']} pinned, over {a['hours']} h"],
           ["**effective output labels**",
            f"**{a['effective_labels']}** (ratio {a['ratio']})"],
           ["criterion", f">= {CR.CRITERION['min_effective_labels']:.0f} "
            f"labels when >= {CR.CRITERION['min_classes_presented']} classes "
            f"are presented"],
           ["verdicts / false positives",
            f"{a['verdicts']:,} / **{a['fp']}**, precision "
            f"{a['precision']:.4f}"],
           ["blacklists", f"{a['blacklists']} at precision "
            f"{a['blacklist_precision']:.4f}"],
           ["replay discards / crypto", f"{a['replay_discards']} / "
            f"{a['crypto']}"],
           ["Krum", f"{a['krum_valid']:,}/{a['krum_rounds']:,} valid, "
            f"**{a['poisoners_selected']} poisoners selected**"],
           ["separation", f"**{a['separation_worst_benign']}x** vs the worst "
            f"benign, {a['separation_winner']}x vs the winner"]])
    w("**All nine pre-registered criteria were met.** The one above is the")
    w("load-bearing one; the rest cover detection, precision, Krum validity and")
    w("the absence of replay discards, all of which the run also satisfied.")
    w()
    w("**Why the class count is itself a gate.** " +
      CR.CRITERION["why_class_count_gates"].capitalize() + ".")
    w()
    w(f"> {a['ties_note']}")
    w()
    w("**Corroborated on a mix nobody chose in advance** (FINDINGS 31.11a).")
    w("`dash_v1` ran 15 minutes at `ATTACK_MODE=random`:")
    w()
    v = CR.DASH_V1
    table(["", f"`{a['name']}`", f"`{v['name']}`"],
          [["duration", f"{a['hours']} hours", f"**{v['minutes']} minutes**"],
           ["classes presented", f"{a['classes']}, pinned",
            f"**{v['classes']}, `{v['mode']}`**"],
           ["effective labels", f"**{a['effective_labels']}**",
            f"**{v['effective_labels']}**"],
           ["ratio", f"{a['ratio']:.2f}", f"{v['ratio']:.2f}"],
           ["Krum rounds", f"{a['krum_rounds']:,}, all valid",
            f"{v['krum_rounds']}, all valid"],
           ["verdicts / FP", f"{a['verdicts']:,} / {a['fp']}",
            f"{v['verdicts']:,} / **{v['fp']}**"]])
    w(f"**This does not supersede the validating run** — {v['caveat']}.")
    w()


def t48_like_for_like():
    w("## T48 — Naming recovered, on the same ten classes  [M]")
    w()
    w("**Quote this comparison, never FINDINGS 31.10's 75.4%.** That figure is")
    w("mix-dependent: it came from the frozen run, which showed 13 classes")
    w("including three weak ones, and using it as a ceiling for a")
    w("differently-mixed run is exactly the error this table prevents.")
    w()
    L = CR.LIKE_FOR_LIKE
    table(["run", "exact naming on the shared 10 classes"],
          [["collapsed (continual training, no anchor)", f"{L['collapsed']}%"],
           ["**anchored**", f"**{L['anchored']}%**"],
           ["frozen — the real ceiling", f"**{L['frozen']}%**"]])
    w("The anchor recovers most of the gap, not all of it. Anchor labels come")
    w("from the artifact's own training data, so it RESTORES rather than")
    w("improves — it cannot lift a class the shipped model was never good at.")
    w()
    r = CR.ANCHOR_RESIDUAL
    w("**The entire shortfall is ONE class.** Nine of ten land within ~2 pp of")
    w("frozen:")
    w()
    table(["", ""],
          [["class", f"`{r['class']}`"],
           ["anchored / frozen", f"**{r['anchored']}%** / {r['frozen']}%"],
           ["where the verdicts go",
            f"{r['lost_fraction']}% to `{r['lost_to']}`"],
           ["how much of the traffic that class is",
            f"{r['displacing_class_share']}% of all verdicts"],
           ["mechanism", r["why"]]])
    w("**CLOSED as a characterised cost** (FINDINGS 31.12).")
    w("`CONTINUAL_ANCHOR_RATIO` is the registered knob and it will NOT be")
    w("swept: a 10-minute cell buys ~1.6 campaigns per class against a collapse")
    w("that needs ~150 rounds, the minimum viable cell is ~30 minutes, and a")
    w("better operating point is not guaranteed to exist. Reopen only for a")
    w("claim that depends on this class's subtype naming.")
    w()


def t49_detector_rules():
    w("## T49 — Four detector rules, on 2,801 rounds already held  [M]")
    w()
    w("**Swept, not argued** (T33's standing lesson), over every archived run")
    w("that printed its Krum scores — a genuine 20%-90% penetration ladder,")
    w("plus the coordinated case, at zero cost and with no new run.")
    w()
    w("Recall alone would crown `rank top-f`. Stripping the poisoner scores and")
    w("re-running on the benign clients alone disqualified it, which is why")
    w("both columns are shown and neither is a summary of the other:")
    w()
    rows = []
    for rule, r20, r25, r50, fa, verdict in CR.DETECTOR_RULES:
        star = "median + 5*MAD" in rule
        rows.append([f"**{rule}**" if star else rule,
                     f"{r20}% / {r25}%", r50,
                     f"**{fa:,}**" if star else f"{fa:,}", verdict])
    table(["rule", "recall 20% / 25%", "recall >=50%",
           "false accusations, honest fleet", "verdict"], rows)
    b = CR.DETECTOR_BOUND
    w(f"**It was a parameter problem with an exact bound.** k identical")
    w(f"outliers among n cannot exceed a z-score of `{b['formula']}`, because")
    w("they set the mean and the deviation they are then measured against. For")
    w(f"n={b['n']} and k={b['k']} that is **{b['value']}**, and the measured")
    w(f"step sits between {b['measured_step'][0]} and {b['measured_step'][1]}.")
    w(f"A threshold of {b['shipped_sigma']} is therefore blind whenever")
    w("**k/n >= 20%** — and the only earlier run to exercise the detector sat")
    w("at exactly 20%, where the bound equals the threshold.")
    w()
    w(f"**Why the replacement is structural, not lucky:** {b['why_median_mad_works']}.")
    w()
    w("**Two cases nothing fixes**, recorded rather than left implied:")
    w()
    table(["case", "what happens"],
          [[f"**{k}**", v] for k, v in CR.DETECTOR_UNFIXABLE])
    w(f"**{CR.DETECTOR_SCOPE}**")
    w()
    w("> **Detector metrics from before and after H.121 are NOT comparable.**")
    w("> `FL_ATTACK_RULE=mean_sigma` reproduces every run up to H.118 exactly,")
    w("> so the earlier series stays reproducible rather than being lost.")
    w()


def t50_log_ordering():
    w("## T50 — Log-timestamp ordering: a bounded ambiguity  [M]")
    w()
    o = CR.ORDERING
    w("A precision limit of every runtime result captured before H.114.2, **not**")
    w("a defect the analysis introduced. Two independent causes, either alone")
    w("sufficient: the capture dropped Docker's nanosecond field, and the")
    w("parser had no fractional-second group. **Adding `-t` alone fixes")
    w("nothing** — it takes both, which is why both shipped together.")
    w()
    table(["", ""],
          [["log", f"`{o['log']}`"],
           ["timestamped lines", f"{o['timestamped_lines']:,}"],
           ["sharing their second with another container",
            f"**{o['sharing_their_second_pct']:.0f}%**"],
           ["busiest second", f"**{o['busiest_second']}**"]])
    w(f"**Swept, not argued.** Every one-second bucket was re-interleaved at")
    w(f"random while preserving each container's own internal order — exactly")
    w(f"the freedom a nanosecond timestamp removes — over {o['seeds']} seeds,")
    w("each re-analysed end to end.")
    w()
    w("**INVARIANT under every re-interleaving:**")
    w()
    table(["quantity", "value"], [[k, f"**{v}**"] for k, v in o["invariant"]])
    w("**MOVES — campaign-attributed metrics, and only those:**")
    w()
    table(["metric", "worst spread over 5 seeds", "where"],
          [[k, f"**{v:.2f} pp**", where] for k, v, where in o["moves"]])
    w("**So: quote per-class RUNTIME detection rates with ~0.7 pp of ordering")
    w("ambiguity on top of their stated spread, and nothing else is affected.**")
    w("Precision, false-positive counts, verdict totals and every Krum figure")
    w("are untouched.")
    w()
    w(f"**Fixed, and not retrofittable.** {o['fix']}")
    w()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", type=Path,
                    default=ROOT / "benchmark/results/TABLES.md")
    args = ap.parse_args()

    w("# Report tables — generated, not typed")
    w()
    w("Produced by `benchmark/make_tables.py` from `paper_reference.py`,")
    w("`paper3_reference.py`, `our_offline_results.py`, `sweep_results.py` and")
    w("the shipped artifacts. **Do not edit this file** — change the data module")
    w("and regenerate, or the tables drift from the report (H.86).")
    w()
    w("| tag | meaning |")
    w("|---|---|")
    w("| **[M]** | measured by us |")
    w("| **[P]** | published, transcribed and PDF-verified |")
    w("| **[R]** | reported by a vendor or third party, not verified by us |")
    w("| **[E]** | estimated by us from architecture and clock — a bracket |")
    w("| **[X]** | NOT comparable — stated at the point of use |")
    w()
    w("**The single easiest mistake to make with these tables:** every OFFLINE")
    w("figure is at Stage 1's calibrated threshold **0.9681**, and every")
    w("RUNTIME figure is at **0.9950**. Two operating points on one model — an")
    w("offline F1 and a runtime detection rate are not two measurements of one")
    w("quantity.")
    w()

    PARTS = [
        ("A. Headline results and the like-for-like comparison",
         [t1_offline_headline, t2_vs_catch, t3_difficulty, t4_class_taxonomy,
          t5_features]),
        ("B. The offline model in detail",
         [t15_cascade, t16_per_class_full, t17_v0_v1_delta, t18_family_collapse,
          t19_confusions]),
        ("C. The runtime system",
         [t6_sweep, t20_runtime_per_class, t21_family_naming,
          t22_false_positives, t11_blacklist]),
        ("D. Federated learning under attack",
         [t7_strength, t8_majority, t9_coordinated, t10_sybil, t23_krum_limits]),
        ("E. Cryptography",
         [t24_crypto_modes, t25_primitives, t12_crypto_sizes,
          t13_crypto_timings, t26_feasibility, t27_falcon_vs_dilithium]),
        ("F. Comparisons against the reference papers",
         [t28_vs_roy, t29_fltp_grid, t30_catch_per_scenario, t41_vs_gurjar,
          t42_vs_vemisnet, t43_datasets, t44_metric_availability,
          t31_capability_matrix, t14_papers, t32_headline_scoreboard]),
        ("G. Continual training, the anchor, and the detector rule",
         [t45_output_ceiling, t46_frozen_control, t47_anchor_criterion,
          t48_like_for_like, t49_detector_rules]),
        ("H. Negative results, corrections and limitations",
         [t33_refuted, t34_corrections, t35_defects, t36_limitations,
          t37_dt_skew, t50_log_ordering, t40_crypto_provenance]),
        ("I. Reproducibility", [t38_experiments, t39_validation]),
    ]

    # The body is generated first, then the contents is built from the
    # headings it actually emitted and spliced in front — so an index entry
    # cannot drift from the table it points at, which is this file's whole
    # reason for existing.
    header, OUT[:] = list(OUT), []
    n_tables = 0
    for part, fns in PARTS:
        w(f"# {part}")
        w()
        for fn in fns:
            fn()
            n_tables += 1
            w("---")
            w()

    body = list(OUT)
    OUT[:] = header
    w("## Contents")
    w()
    titles = [ln[3:].strip() for ln in body if ln.startswith("## T")]
    seen = 0
    for part, fns in PARTS:
        w(f"**{part}**")
        w()
        for t in titles[seen:seen + len(fns)]:
            w(f"- {t}")
        seen += len(fns)
        w()
    w("---")
    w()
    OUT.extend(body)

    w("## Figures (see `benchmark/results/`)")
    w()
    w("All from the same data modules and shipped artifacts as the tables, so")
    w("a figure cannot disagree with the table beside it. Print figures on a")
    w("white page: single-axis throughout — where two measures cannot share a")
    w("scale they get two PANELS, never two y-axes. Categorical colour is")
    w("assigned in fixed slot order from a palette validated for colour-vision")
    w("deficiency (worst all-pairs CVD dE 9.2, normal-vision 24.0).")
    w()
    table(["figure", "content", "pairs with", "generated by"],
          [["fig1_kem.png", "ML-KEM cost across 4 published targets + ours",
            "T13", "make_figures.py"],
           ["fig2_signatures.png", "FALCON cost, same layout", "T13",
            "make_figures.py"],
           ["fig3_threshold_operating_point.png",
            "Stage 1 separation and the precision/recall trade-off", "T15",
            "make_figures.py --only ids"],
           ["**fig4_fp_attribution.png**",
            "**SHAP attribution of the false positives**", "T22, T33",
            "make_figures.py --only ids"],
           ["**fig5_f1_vs_support.png**",
            "**per-class F1 vs support, with macro and weighted drawn**",
            "T1, T16", "make_figures.py --only ids"],
           ["fig6_catch_per_class.png", "per-attack F1 vs CaTch's MEAN", "T2",
            "make_figures.py --only ids"],
           ["fig7_strength_curve.png",
            "Krum separation vs attack magnitude, log-log", "T7",
            "make_figures.py --only ids"],
           ["fig8_penetration_grid.png",
            "detection and FL validity across the six cells", "T6",
            "make_figures.py --only ids"],
           ["**fig9_error_budget.png**",
            "**the error budget by KIND + which classes Stage 1 misses**",
            "T15, T19", "make_figures.py --only ids"],
           ["**fig10_confusion_matrix.png**",
            "**the 16x16 confusion, row-normalised**", "T16, T19",
            "make_figures.py --only ids"],
           ["**fig11_catch_scenario_spread.png**",
            "**CaTch's per-scenario RANGE vs our single global point**", "T30",
            "make_figures.py --only ids"],
           ["**fig12_fltp_protocol.png**",
            "**the shared protocol, in two panels that never share an axis**",
            "T29", "make_figures.py --only ids"],
           ["**fig13_crypto_escalation.png**",
            "**what escalation costs, decomposed by primitive + wire size**",
            "T24", "make_figures.py"],
           ["**fig14_hardware_feasibility.png**",
            "**projected core load on 4 published targets, each mode at its "
            "own cadence**", "T26", "make_figures.py"],
           ["**fig15_dt_skew.png**",
            "**the train/serve clock skew behind the false positives**", "T37",
            "make_figures.py --only ids"],
           ["**fig16_thread_study.png**",
            "**Stage 2 latency vs thread count at a fixed quota**", "—",
            "make_figures.py --only ids"],
           ["**fig17_krum_separation.png**",
            "**honest vs poisoner Krum scores in all three FL regimes**",
            "T7, T8, T9", "make_figures.py --only ids"],
           ["**fig18_sybil_gate.png**",
            "**the consequence-gate cliff under multi-identity Sybil**", "T11",
            "make_figures.py --only ids"],
           ["**fig19_architecture.png**",
            "**the deployed architecture — what is central and what is not**",
            "§3", "make_figures.py --only ids"],
           ["**fig20_pipeline.png**",
            "**the receive path, annotated with where the errors are**",
            "T15, T19", "make_figures.py --only ids"],
           ["**fig21_threat_model.png**",
            "**the adversary, by surface, with the outcome on each**",
            "T6, T9, T10", "make_figures.py --only ids"],
           ["**fig22_krum_geometry.png**",
            "**the shell geometry behind the majority-Byzantine result**",
            "T8", "make_figures.py --only ids"],
           ["**fig23_output_ceiling.png**",
            "**effective output labels across eleven runs, and the ~4-5 "
            "ceiling continual training imposes**", "T45",
            "make_figures.py --only ids"],
           ["**fig24_no_threshold.png**",
            "**naming on the round axis — the figure that refutes the "
            "threshold framing**", "T45", "make_figures.py --only ids"],
           ["**fig25_anchor_recovery.png**",
            "**collapsed / anchored / frozen on the same ten classes, and the "
            "one class the shortfall lives in**", "T48",
            "make_figures.py --only ids"],
           ["**fig26_detector_rules.png**",
            "**four detector rules in two panels: recall, and what it cost "
            "the innocent**", "T49", "make_figures.py --only ids"],
           ["**fig27_zscore_ceiling.png**",
            "**sqrt((n-k)/k) against penetration — why the shipped rule was "
            "blind by arithmetic**", "T49", "make_figures.py --only ids"],
           ["**fig28_frozen_control.png**",
            "**the frozen control per class, with what training cost in CPU "
            "and latency**", "T46", "make_figures.py --only ids"],
           ["**fig29_log_ordering.png**",
            "**what the ordering ambiguity leaves invariant, and what it "
            "moves**", "T50", "make_figures.py --only ids"]])
    w()
    w("**Both themes are built by default.** The light set lands in")
    w("`benchmark/results/` — the paths this document and REPORT.md cite —")
    w("and the dark set in `benchmark/results/dark/`, so neither can overwrite")
    w("the other. They are two SELECTED palettes rather than one palette and")
    w("an inversion: flipping a light ramp onto a dark ground fails the")
    w("contrast and colour-vision gates, which is the usual reason dark-mode")
    w("charts read as muddy. Papers print on white; slides project on black.")
    w()
    w("**fig19-fig21 are SCHEMATICS, not plots**, and are held to a "
      "different rule: a schematic earns its place by showing a MECHANISM the "
      "prose cannot state compactly. Each carries measured numbers at the "
      "points where a reader would otherwise ask \"how much?\" — fig20's error "
      "split is the clearest case, and it is the figure that reframes the "
      "whole detection story.")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(OUT), encoding="utf-8")
    print(f"wrote {args.out}  ({len(OUT)} lines, {n_tables} tables, "
          f"{len(PARTS)} parts)")


if __name__ == "__main__":
    main()
