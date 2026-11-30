#!/usr/bin/env python3
"""
make_report.py — the complete project report, generated
========================================================
ONE document containing everything this project can defend, from which
conference and journal papers are cut. It is deliberately larger than any
submission: nothing is omitted for length.

WHY GENERATED AND NOT TYPED. The same reason `make_tables.py` exists: a table
that is typed is a table that drifts, and this project has lost ten of fourteen
rows that way (H.86) and swapped two classes another time (H.94). Every number
below is read from a data module or a shipped artifact at build time, and every
table is produced by calling `make_tables`' own functions — so the report, the
table pack and `benchmark_ids.py` physically cannot disagree.

    python3 benchmark/make_report.py            # -> REPORT.md at the repo root
    python3 benchmark/make_report.py -o X.md

Owner: benchmark
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

import make_tables as MT                      # noqa: E402
import our_offline_results as OURS            # noqa: E402
import sweep_results as SW                    # noqa: E402
import project_record as PR                   # noqa: E402
import paper3_reference as P3                 # noqa: E402
from paper_reference import (                 # noqa: E402
    CATCH_TABLE_II, catch_mean_f1, FL_VANET, FLTP, VEREMI_PREP, VEMISNET,
    NEXTGEN_CITATION)

OUT: list[str] = []


def w(s: str = "") -> None:
    OUT.append(s)


def emit(fn) -> None:
    """Run one of make_tables' table functions and splice its markdown in here.

    Reuses the exact generator the table pack uses, so a table in this report
    and the same table in TABLES.md are the same bytes by construction.
    """
    saved = list(MT.OUT)
    MT.OUT.clear()
    fn()
    produced = list(MT.OUT)
    MT.OUT.clear()
    MT.OUT.extend(saved)
    OUT.extend(produced)


def table(headers, rows) -> None:
    w("| " + " | ".join(str(h) for h in headers) + " |")
    w("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        w("| " + " | ".join(str(c) for c in r) + " |")
    w()


#: Report figure numbers are SEQUENTIAL in reading order; FILENAMES carry the
#: project's own numbering, which has gaps (fig4 and fig5 were reserved and
#: never used) and does not match. Two schemes for one set of figures is a
#: guaranteed misunderstanding, so every caption names its file.
def fig(name: str, caption: str) -> None:
    global _FIG_N
    _FIG_N += 1
    w(f"![Figure {_FIG_N}](benchmark/results/{name})")
    w()
    w(f"**Figure {_FIG_N}** — {caption}")
    w()
    w(f"<sub>`benchmark/results/{name}` · dark variant at "
      f"`benchmark/results/dark/{name}`</sub>")
    w()


_FIG_N = 0


def _crypto():
    p = ROOT / "benchmark/results/crypto_benchmark.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _combined():
    hits = sorted((ROOT / "model").glob("combined_pipeline_metrics_*.json"))
    return json.loads(hits[0].read_text(encoding="utf-8")) if hits else {}


def _stage1():
    hits = sorted((ROOT / "model").glob("stage1_metrics_*.json"))
    return json.loads(hits[0].read_text(encoding="utf-8")) if hits else {}


# ═════════════════════════════════════════════════════════════════════════════
def part0_how_to_read():
    w("# V2V-FL-CryptoAgility — complete project report")
    w()
    w("A decentralised misbehaviour-detection system for vehicle-to-vehicle "
      "networks: a two-stage learned detector, federated learning under a real "
      "adversary, and post-quantum crypto-agility, running as Docker "
      "containers over Redis pub/sub.")
    w()
    w("---")
    w()
    w("## 0. How to read this report")
    w()
    w("**This document is the SOURCE from which papers are cut.** It is larger "
      "than any submission on purpose: nothing is omitted for length, "
      "including the results that failed, the figures that were published and "
      "later corrected, and the claims that cannot be made. "
      "`PAPER_OUTLINE.md` maps this material onto page budgets.")
    w()
    w("### 0.1 Provenance tags — never move a number between them")
    w()
    table(["tag", "meaning"],
          [["**[M]**", "measured by us, on real operations or real containers"],
           ["**[P]**", "published in a reference paper, transcribed and "
            "PDF-verified"],
           ["**[R]**", "reported by a vendor or third party, **not verified "
            "by us**"],
           ["**[E]**", "estimated by us from architecture and clock — always "
            "a bracket"],
           ["**[X]**", "**NOT comparable** — stated at the point of use"]])
    w("### 0.2 The two operating points")
    w()
    s1 = _stage1()
    thr = s1.get("calibrated_threshold", 0.9681)
    w(f"Every **offline** figure is at Stage 1's calibrated threshold "
      f"**{thr:.4f}**, chosen on validation and shipped inside the artifact. "
      f"Every **runtime** figure is at **{SW.CONFIG['stage1_threshold']}**, set "
      f"via `IDS_STAGE1_THRESHOLD`.")
    w()
    w("**These are two operating points on one model.** An offline F1 and a "
      "runtime detection rate are not two measurements of one quantity, and "
      "the single easiest mistake with this report is to treat them as such.")
    w()
    w("### 0.3 Ten rules that travel with the numbers")
    w()
    w("Each is one sentence. Dropping one turns a defensible claim into an "
      "indefensible one, and every one of them exists because it was once got "
      "wrong here.")
    w()
    table(["#", "rule", "why"],
          [[1, "State the detection-vs-naming asymmetry wherever CaTch "
            "appears", "their metric is binary; ours must also name"],
           [2, "Quote macro F1 beside weighted F1, always",
            "the gap is two classes failing outright, not noise"],
           [3, "Runtime recall is NOT derivable",
            "vehicles log verdicts, not a denominator of missed attacks"],
           [4, "Name the operating point on every detection figure",
            "0.9681 offline, 0.9950 runtime"],
           [5, "\"We have never run on automotive silicon\"",
            "every hardware figure is [P], [R] or [E]"],
           [6, "The five-family grouping is OURS, never an FL-TP result",
            "FL-TP's five attacks are all one family here"],
           [7, "Krum's guarantee is VOID at f=9",
            "it needs f < (n-2)/2 = 4; the result is geometry, not the "
            "guarantee"],
           [8, "Say \"Krum's SCORING was defeated\", never \"Krum defeated "
            "coordinated poisoning\"", "argmin would have picked a poisoner "
            "every round"],
           [9, "Give the escalation ratio its definition",
            "send path and round trip differ by more than 2x"],
           [10, "Never quote the accuracy gain over Roy without the recall "
            "regression", "the comparison is MIXED in both directions"]])
    w("### 0.4 Source documents behind this report")
    w()
    table(["document", "role"],
          [["`FINDINGS.md`", "consolidated results, organised by topic — the "
            "reasoning behind every number"],
           ["`BUILD_PLAN.md`", "the chronological record, Parts A–H.99 — what "
            "was tried, when, and why it changed"],
           ["`benchmark/METRICS_FOR_PAPER.md`", "the provenance-tagged metrics "
            "subset"],
           ["`benchmark/RELATED_WORK_FOR_PAPER.md`", "the six reference "
            "papers, what is comparable and what is not"],
           ["`benchmark/results/TABLES.md`", "44 generated tables"],
           ["`benchmark/results/*.png`", "19 generated figures"],
           ["`PAPER_OUTLINE.md`", "how to cut this material to a page budget"],
           ["`CLAUDE.md`", "architecture, frozen contracts, standing rules"]])
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part1_summary():
    v1 = OURS.V1
    shared = list(CATCH_TABLE_II)
    mo = sum(OURS.V1_PER_CLASS[c][2] for c in shared) / len(shared)
    mt = sum(catch_mean_f1(c) for c in shared) / len(shared)
    better = sum(1 for c in shared if OURS.V1_PER_CLASS[c][2] > catch_mean_f1(c))

    w("## 1. Executive summary")
    w()
    w("### 1.1 What the system is")
    w()
    w("Each vehicle runs an identical container and independently: replays a "
      "real recorded sender from VeReMi NextGen, signs and encrypts every "
      "message, receives and verifies its neighbours' messages, runs a "
      "two-stage detector over them, escalates its own cryptographic mode on "
      "detection, broadcasts that change, and times out back on its own. "
      "**There is no shared gateway and no central crypto manager.** The only "
      "central element is a federated-learning server that aggregates Stage 2 "
      "weights and touches no detection decision.")
    w()
    fig("fig19_architecture.png",
        "the deployed architecture, and the central/decentral split "
        "the design rests on.")
    w("### 1.2 Headline results")
    w()
    table(["area", "result", "evidence"],
          [["**Offline detection**",
            f"16-way accuracy **{v1['combined']['accuracy']:.4f}**, macro F1 "
            f"**{v1['combined']['macro_f1']:.4f}**, weighted F1 "
            f"{v1['combined']['weighted_f1']:.4f}", "§6"],
           ["**vs the dataset authors' own baseline**",
            f"better on **{better} of {len(shared)}** attacks, mean F1 "
            f"{mt:.3f} -> **{mo:.3f}**, on the same split and the same attacks",
            "§7, T2"],
           ["**Runtime at fleet scale**",
            f"**{SW.TOTAL_VERDICTS:,} verdicts**, {SW.TOTAL_FP} false "
            f"positives, precision 0.9990-1.0000, zero replay discards", "§8"],
           ["**Byzantine robustness**",
            f"**0 poisoners selected in {SW.TOTAL_KRUM_ROUNDS:,} rounds** "
            f"across two orders of magnitude of attack magnitude", "§9, T7"],
           ["**The case the defence loses**",
            "coordinated poisoning defeats Krum's scoring **189-to-0**; "
            "converted to refusal by two structural gates", "§9, T9"],
           ["**Post-quantum crypto**",
            "real hybrid PQC, parameter sizes matching the published "
            "reference **to the byte**", "§10"],
           ["**Reproducibility**",
            f"{PR.SUITE['files']} test files / {PR.SUITE['checks']:,} checks, "
            "77,906 messages replayed through "
            "both feature engines with 0 mismatches", "§12, T39"]])
    w("### 1.3 The positioning claim, stated factually")
    w()
    w("> No prior work combines misbehaviour detection, federated learning "
      "**with adversarial clients**, and post-quantum crypto-agility on this "
      "dataset. Gurjar et al. is the closest federated-VANET work — same task, "
      "same framework (Flower), and it independently prefers FedProx — but has "
      "**no adversarial clients at all**, so there is no Byzantine baseline in "
      "the federated-VANET literature to beat. **This is a gap we fill, not a "
      "comparison we win.**")
    w()
    w("### 1.4 What this work does NOT claim")
    w()
    table(["claim we do not make", "why"],
          [["\"We beat published latency figures\"",
            "different silicon class; **we have never run on automotive "
            "hardware**"],
           ["\"Our 16-way accuracy beats a binary baseline\"",
            "a category error — the like-for-like is our Stage 1 gate alone"],
           ["\"Krum tolerates 90% Byzantine clients\"",
            "its guarantee is void at that f; the result is geometric"],
           ["\"Krum defeated coordinated poisoning\"",
            "its scoring was comprehensively defeated; two unrelated gates "
            "refused"],
           ["\"We fixed the runtime false positives\"",
            "we characterised their cause and did not remove them"],
           ["\"Our detector generalises beyond this dataset\"",
            "one dataset, four scenarios, and a measured simulation artefact "
            "in the timing features"]])
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part2_history():
    w("## 2. Project history and evolution")
    w()
    w("**This section exists because the final numbers are not "
      "self-explanatory.** Two model families, three datasets considered, one "
      "complete architecture reversal, and a long list of things that were "
      "built and then closed. A reader who sees only the last column cannot "
      "tell which choices were forced and which were free.")
    w()
    w("### 2.1 The abandoned model — a 20-class Keras CNN+GRU+Attention")
    w()
    w("The project's first detector was a single 20-class Keras model on the "
      "original VeReMi taxonomy. **It collapsed:** 10.5% 20-way accuracy with "
      "**16 of 19 attack classes at exactly 0.000 F1** — that is, it learned "
      "to predict the majority class and nothing else.")
    w()
    w("**What that failure bought.** It forced three decisions that the "
      "current system rests on:")
    w()
    w("1. **Split detection from naming.** One model doing both, on a heavily "
      "   imbalanced 20-way problem, learns neither. The two-stage cascade "
      "   exists because of this.")
    w("2. **Move to VeReMi NextGen.** The taxonomy and the feature set were "
      "   both inadequate; the newer dataset supplies 3D position, both "
      "   sender and receiver, and four scenarios.")
    w("3. **Drop TensorFlow entirely.** The runtime is now LightGBM + PyTorch, "
      "   and no Keras remains in any runtime file.")
    w()
    w("### 2.2 Dataset migration")
    w()
    w("Three datasets carry the name \"VeReMi\" and they are not "
      "interchangeable. The full comparison is in T43; the migration path was "
      "original VeReMi -> **VeReMi NextGen (2026)**, skipping the Extension "
      "that most of the literature uses. The NextGen authors measure their own "
      "attacks as substantially harder (T3), which is why our absolute "
      "numbers sit below papers reporting 99%+ on the Extension.")
    w()
    w("### 2.3 Model versions")
    w()
    emit(MT.t1_offline_headline)
    emit(MT.t17_v0_v1_delta)
    w("### 2.4 Phase record")
    w()
    table(["phase", "content", "status"],
          [["Phases 1–4", "root-cause fixes on the original pipeline, "
            "taxonomy expansion, generator consistency", "superseded by 5b"],
           ["Phase 5", "20-way accuracy on the Keras model", "**FAILED** — "
            "see §2.1"],
           ["Phase 5b", "migration to VeReMi NextGen; two-stage GBT+TCN "
            "pipeline built", "DONE"],
           ["Phase 6", "constants consolidation + drift-prevention tests",
            "DONE"],
           ["Phase 7", "FL server indefinite operation + checkpointing",
            "DONE"],
           ["Phase 8 / 8b", "crypto-agility: real ECDSA/ECDH/AES and "
            "FALCON/ML-KEM/XChaCha20, hybrid agreement, epoch beacons, "
            "FL-channel encryption", "DONE"],
           ["Phase 9", "benchmark harness against the reference papers",
            "DONE"],
           ["Phase 10", "runtime re-integration on the new contract", "DONE"],
           ["Phase 11", "federated Stage 2 via `state_dict` exchange", "DONE"],
           ["Parts E–H.99", "training run, Docker validation, the sweep "
            "campaign, adversarial experiments, the audit and correction "
            "record", "DONE"]])
    w("### 2.5 Built, then closed — and why")
    w()
    w("**Recording these matters more than it looks.** Each was implemented or "
      "specified, then closed on evidence rather than abandoned quietly.")
    w()
    table(["item", "disposition", "reason"],
          [["V2 model (drop `sender_pos_x/y/z`)", "**CANCELLED**",
            "SHAP put absolute position at 0.9% of the false-positive push — "
            "the retrain could not have helped"],
           ["Harness fixes B1/B2/B3 (scenario pinning, spatial clustering)",
            "**CANCELLED**",
            "no feature in the deployed model depends on sender/receiver "
            "pairing, so none could change a verdict"],
           ["R3 pseudonym rotation", "**CLOSED, not implemented**",
            "out of scope for the claims made"],
           ["Attacker as a full compromised vehicle", "**CLOSED**",
            "it existed to model an INTERMITTENT attacker, and the stealth "
            "axis was retired in favour of magnitude, which a cheaper "
            "instrument answered better"],
           ["Five attackers / no benign vehicles", "**SUPERSEDED**",
            "unrunnable as specified: no rounds start, and with no benign "
            "vehicle the consequence of corruption is unmeasurable. Replaced "
            "by 9 attackers + 1 benign"],
           ["`FL_POISON_ROUND_PROBABILITY`", "**RETIRED**",
            "intermittency was a harness artefact generator; the attacker now "
            "refuses to start unless it is 1.0"],
           ["Map panel option M3", "**NOT BUILT**",
            "the M1/M2 hybrid converged once the scenario was pinned"],
           ["Live dashboard (part B)", "**NOT BUILT**",
            "off the critical path for the write-up"]])
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part3_related():
    w("## 3. Background and related work")
    w()
    w("### 3.1 Three datasets, one name")
    w()
    emit(MT.t43_datasets)
    w("### 3.2 The six reference papers")
    w()
    emit(MT.t14_papers)
    emit(MT.t31_capability_matrix)
    emit(MT.t44_metric_availability)
    w("### 3.3 The difficulty bridge")
    w()
    emit(MT.t3_difficulty)
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part4_design():
    w("## 4. System design")
    w()
    w("### 4.1 Architecture and the central/decentral split")
    w()
    w("Single Docker image; role selected by the `ROLE` environment variable; "
      "`VEHICLE_ID` derived from the container index. Redis pub/sub carries "
      "both the BSM broadcast and the crypto-mode signalling, because V2V is "
      "many-to-many and pub/sub avoids per-vehicle connection management.")
    w()
    table(["", "what"],
          [["**CENTRAL**", "Stage 1, trained once and shipped **frozen** "
            "inside the image (read-only at runtime, never mutated by FL) · "
            "the FL server's Krum selection over Stage 2 weights"],
           ["**PER VEHICLE**", "every detection verdict · every crypto-mode "
            "escalation and its timeout · every blacklist entry · the local "
            "Stage 2 training that feeds federation"]])
    w("### 4.2 The detection cascade")
    w()
    emit(MT.t4_class_taxonomy)
    emit(MT.t5_features)
    w("**Why Stage 1 is not federated.** A gradient-boosted tree ensemble has "
      "no weight vector for Krum or FedProx to operate on. Federating it would "
      "require exchanging trees, which neither aggregation rule is defined "
      "over. Stage 1 is therefore centrally trained once and frozen; **only "
      "Stage 2 is federated.**")
    w()
    w("### 4.3 The receive path end to end")
    w()
    fig("fig20_pipeline.png",
        "the receive path, annotated with the measured error split. "
        "85.2% of all errors occur at the Stage 1 gate; 5.2% at Stage 2 "
        "naming.")
    w("### 4.4 Federated learning, and the limits that bind it")
    w()
    emit(MT.t23_krum_limits)
    w("### 4.5 Cryptographic modes")
    w()
    emit(MT.t24_crypto_modes)
    w("### 4.6 The consequence gate")
    w()
    w("A single confident verdict does not blacklist. **Three detections "
      "within 10 s** on the same `(receiver, sender)` pair are required before "
      "blacklisting, alerting or crypto escalation.")
    w()
    w("**It is consequence control only — it does not reduce the "
      "false-positive rate.** What it does is convert a noisy verdict stream "
      "into a precise action stream, and T11 measures by how much.")
    w()
    w("### 4.7 Threat model")
    w()
    fig("fig21_threat_model.png",
        "the adversary defined in one place: three surfaces, what "
        "it controls on each, what it cannot do, and the measured outcome.")
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part5_method():
    w("## 5. Methodology")
    w()
    w("### 5.1 Data")
    w()
    c = SW.CONFIG
    table(["property", "value"],
          [["dataset", "VeReMi NextGen (Hermann et al., IEEE VNC 2026)"],
           ["scenarios", "urban_2AM, urban_7AM, highway_2AM, highway_7AM"],
           ["on-disk form", "flattened Parquet, ~15 GB, mounted READ-ONLY"],
           ["training split", "Train / Validation / Test, as published"],
           ["runtime split", f"**{c['split']}** — the split the IDS did NOT "
            f"train on"],
           ["runtime scenario", f"**{c['scenario']}**"],
           ["generation", "**real recorded senders are REPLAYED**, never "
            "synthesised"]])
    w("**Two data rules that are not optional.** `REPLAY_SPLIT` must never be "
      "`Train` — that would demonstrate detection on memorised data. And the "
      "runtime scenario is pinned to one map: a fleet spanning four maps "
      "2-3 km apart has almost no senders in mutual range, and an earlier "
      "configuration drift did exactly that silently.")
    w()
    w("### 5.2 Training")
    w()
    s1 = _stage1()
    if s1:
        rows = []
        for split in ("train", "validation", "test"):
            d = s1[split]
            rows.append([split.title(), f"{d['n']:,}",
                         f"{d['malicious_rate']:.4f}"])
        table(["split", "messages", "malicious rate"], rows)
    w("Stage 1 is a LightGBM binary classifier with a threshold calibrated on "
      "the validation split. Stage 2 is a PyTorch temporal convolutional "
      "network over a 15-message window, trained on gated traffic only. A "
      "third, non-windowed relational classifier names "
      "`trafficCongestionSybil` offline, because that attack is structurally "
      "unwindowable — every phantom identity sends roughly one message.")
    w()
    w("### 5.3 The runtime harness")
    w()
    table(["setting", "value", "why it matters"],
          [["duration", f"{c['duration_s']} s per cell", "fixed, so cells are "
            "comparable"],
           ["CPU", f"cpus {c['vehicle_cpus']} per container",
            "a bandwidth limit, not a core mask — see §11.7 and Figure 19"],
           ["Stage 1 point", f"**{c['stage1_threshold']}**",
            "not the artifact's calibrated value"],
           ["channel model", "OFF", "its range component gates on the CLAIMED "
            "position, so it suppresses position falsification — never enable "
            "it for a detection measurement"],
           ["attack classes", f"{len(c['attack_classes'])} pinned",
            "an FL claim needs 3+, or replay buffers converge and Krum ties"],
           ["poison strength", f"{c['fl_poison_strength']}",
            "s=1.0 reproduces every pre-magnitude-axis result exactly"]])
    w("### 5.4 The configuration surface")
    w()
    w(f"**{PR.N_SETTINGS} settings, declared once**, in "
      f"`common/runtime_config.py`. `.env` is "
      "the single file an operator edits; compose is passthrough-only; no "
      "Dockerfile bakes a tunable. A test asserts that the registry default, "
      "the compose default and the Python call-site default are equal.")
    w()
    w("**This exists because of twelve recorded instances of one failure "
      "mode:** a setting present in two places, where the wrong copy silently "
      "wins. Three of those instances blocked a sweep. A thirteenth variant — "
      "the copy that was *missing entirely* — appears in T35.")
    w()
    w("### 5.5 The experiment register")
    w()
    emit(MT.t38_experiments)
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part6_offline():
    w("## 6. Offline detection results")
    w()
    w("All figures in this section are at Stage 1's calibrated threshold, on "
      "the held-out Test split.")
    w()
    emit(MT.t15_cascade)
    fig("fig3_threshold_operating_point.png",
        "Stage 1 separation and the precision/recall trade-off the "
        "operating point is chosen from.")
    emit(MT.t16_per_class_full)
    fig("fig5_f1_vs_support.png",
        "why macro F1 and weighted F1 disagree — the two failing classes are "
        "LARGE, so a support-weighted average hides them. The 16.8 pp gap "
        "between the two lines is entirely `timeDelayAttack` and "
        "`positionMirroring`.")
    fig("fig10_confusion_matrix.png",
        "the full 16-way confusion matrix, row-normalised. The "
        "`Benign` column is the Stage 1 miss channel.")
    emit(MT.t19_confusions)
    fig("fig9_error_budget.png",
        "the error budget split by kind, and which classes Stage 1 "
        "misses.")
    emit(MT.t18_family_collapse)
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part7_comparison():
    w("## 7. Comparison against the state of the art")
    w()
    emit(MT.t2_vs_catch)
    fig("fig6_catch_per_class.png",
        "per-attack F1 against CaTch's mean over four scenarios.")
    emit(MT.t30_catch_per_scenario)
    fig("fig11_catch_scenario_spread.png",
        "CaTch's per-scenario RANGE against our single global "
        "operating point. The hostile framing, pre-empted.")
    emit(MT.t28_vs_roy)
    emit(MT.t42_vs_vemisnet)
    emit(MT.t41_vs_gurjar)
    emit(MT.t29_fltp_grid)
    fig("fig12_fltp_protocol.png",
        "the shared experimental protocol, in two panels that never "
        "share an axis.")
    emit(MT.t32_headline_scoreboard)
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part8_runtime():
    w("## 8. Runtime detection at fleet scale")
    w()
    emit(MT.t6_sweep)
    fig("fig8_penetration_grid.png",
        "detection and FL validity across the six cells.")
    emit(MT.t20_runtime_per_class)
    emit(MT.t21_family_naming)
    emit(MT.t22_false_positives)
    emit(MT.t11_blacklist)
    w("### 8.6 Historical run record")
    w()
    w("**Every run below predates at least one fix that invalidates it for "
      "precision or false-positive claims** (T35 lists which, with the runs each "
      "voids). They are "
      "retained because the progression is the evidence that the fixes "
      "mattered, and because a reader encountering an older number elsewhere "
      "needs to be able to place it.")
    w()
    table(["run", "config", "verdicts", "precision", "note"],
          [["2", "15m55s, threshold 0.9635", "2,601", "0.752", "pre-gate, "
            "pre-fix baseline"],
           ["3", "4m49s, strict downgrade gate", "50", "0.800",
            "**the gate broke detection** — Stage 2 share fell to 16%"],
           ["4", "9m29s, constrained", "844", "0.807", ""],
           ["5", "10m39s", "2,315", "0.579", "**threshold change failed**"],
           ["6", "12m36s, threshold 0.995", "634", "**0.929**", "the "
            "threshold result, predicted then validated"],
           ["7", "9m04s, 4 vehicles, no FL", "403", "**0.985**", ""],
           ["run1_v8", "V0, 6 vehicles", "2,342", "**0.9936**",
            "0.81 FP/min"],
           ["run2_v8", "V0, 6 vehicles", "5,100", "**0.9933**",
            "1.42 FP/min"],
           ["run3_v8", "V0, 6 vehicles", "4,937", "0.9838", "3.12 FP/min"],
           ["run1_v9", "**V1**, threshold 0.9681", "6,417", "0.9355",
            "9.77 FP/min — **a different operating point, not a regression**"],
           ["run2_v9", "**V1**, threshold 0.995", "7,131", "0.9828",
            "2.92 FP/min; the naming figures in T21 come from this run"]])
    w("**The comparison that must not be made from this table:** `run1_v9` "
      "against the `_v8` runs. It ran at a different threshold, and the "
      "difference is the gate, not the model.")
    w()
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part9_fl():
    w("## 9. Federated learning under attack")
    w()
    w("**Three experiments, and they must be reported together.** Taken "
      "singly, the first reads as an unqualified success and the third as an "
      "unqualified failure; together they describe when a Byzantine-robust "
      "aggregation rule works and what stops it when it does not.")
    w()
    emit(MT.t7_strength)
    fig("fig7_strength_curve.png",
        "Krum's separation as attack magnitude falls, log-log. The "
        "point is the LINEARITY, which also validates the instrument.")
    emit(MT.t8_majority)
    fig("fig22_krum_geometry.png",
        "why a lone honest client wins against nine poisoners — and why it is "
        "NOT the guarantee. Independent perturbations form a SHELL about the "
        "honest update rather than a cluster, leaving it the argmin: ratio "
        "1.3550 predicted, 1.3517 measured.")
    emit(MT.t9_coordinated)
    fig("fig17_krum_separation.png",
        "honest versus poisoner scores in all three regimes, "
        "including the one Krum loses.")
    emit(MT.t10_sybil)
    fig("fig18_sybil_gate.png",
        "the consequence-gate cliff under multi-identity Sybil. "
        "Every `min_det >= 2` cell is exactly zero out to two minutes.")
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part9b_collapse():
    import collapse_results as CR

    w("## 9b. What continual training does to Stage 2, and the fix")
    w()
    w("**This is the most consequential negative result in the project, and "
      "it bounds a figure reported four sections earlier.** Every runtime "
      "naming number in \u00a78 was measured with local training ON and no "
      "anchor, on sessions of at most 566 aggregation rounds. A longer session "
      "shows what those sessions could not.")
    w()
    w("### 9b.1 The observation, and why the sweep could not see it")
    w()
    w("A single 1,114-round session degraded `accelerationMultiplication` to "
      "0.4% exact naming while its FAMILY-level accuracy stayed at 93%: the "
      "verdicts were not lost, they were relabelled onto a sibling. Detection "
      "was untouched throughout \u2014 5,424 verdicts, zero false positives, "
      "precision 1.0000, and Krum selected zero poisoners in 1,100 rounds.")
    w()
    w("The sweep never showed it because **drift is per SESSION**: its 3,516 "
      "rounds were six separate cells, the largest 566, `MODEL_DIR` is not a "
      "volume, and the checkpoint dies with the container. \u00a78 is not "
      "wrong; its naming figures hold for sessions of that length and must not "
      "be extrapolated to a continuously running fleet.")
    w()
    emit(MT.t46_frozen_control)
    fig("fig28_frozen_control.png",
        "the control run per class, with what training cost. Three classes "
        "collapse and six do not, which is what makes this a collapse of the "
        "OUTPUT SPACE rather than a general degradation.")
    w("### 9b.2 It is not drift, and there is no threshold")
    w()
    w("The first framing was wrong and is recorded as such (T34). Placing "
      "every verdict on the round axis shows no monotonic decay: the one class "
      "with three or more buckets reads 85, 100, 65, 100.")
    w()
    fig("fig24_no_threshold.png",
        "naming against the number of aggregation rounds completed. Dots and "
        "not a line, because joining them would draw a trend the data does "
        "not contain.")
    emit(MT.t45_output_ceiling)
    fig("fig23_output_ceiling.png",
        "effective output labels across eleven captured runs. The band is an "
        "ABSOLUTE ceiling: the same 3.9-5.4 labels whether the run was shown "
        "4 classes, 8 or 9.")
    w("### 9b.3 The mechanism")
    w()
    w("Stage 2's continual-training labels are **Stage 2's own predictions** "
      "\u2014 at runtime a vehicle has no ground truth. The shipped mitigation "
      "was a confidence gate at 0.9, and the gate is not a mitigation: it "
      "admits exactly the confident predictions, which are the ones a "
      "collapsing model is most confident about. It selects FOR the collapse "
      "it was meant to prevent.")
    w()
    w("### 9b.4 The fix, and a criterion fixed before the run")
    w()
    w("`model/stage2_anchor_*.npz` ships 896 ground-truth windows \u2014 64 "
      "per class across all 14 windowable classes, drawn from the Train split "
      "and scaled with the shipped scaler \u2014 and the trainer mixes them "
      "into every batch, one per class before any class repeats. A buffer "
      "holding one class now trains on all fourteen.")
    w()
    emit(MT.t47_anchor_criterion)
    emit(MT.t48_like_for_like)
    fig("fig25_anchor_recovery.png",
        "the recovery on the shared ten classes, and the single class the "
        "entire shortfall lives in.")
    w("**What the anchor cannot do.** Its labels come from the artifact's own "
      "training data, so it RESTORES rather than improves: it cannot lift a "
      "class the shipped model was never good at, and `suddenStop` sits at 36% "
      "exact with the model completely frozen against an offline F1 of 0.847.")
    w()
    w("### 9b.5 The detector rule, swept and replaced")
    w()
    w("A separate subsystem NAMES persistent poisoners from the Krum scores. "
      "It was blind at and above 20% adversarial penetration, and the reason "
      "is arithmetic rather than tuning.")
    w()
    fig("fig27_zscore_ceiling.png",
        "k identical outliers among n cannot exceed a z-score of "
        "sqrt((n-k)/k), because they set the mean and the deviation they are "
        "then measured against.")
    emit(MT.t49_detector_rules)
    fig("fig26_detector_rules.png",
        "four candidate rules on 2,801 archived rounds. Two panels and not "
        "two axes: recall is a percentage of poisoner-rounds, false "
        "accusations are a count of benign client-rounds.")
    w(f"**{CR.DETECTOR_SCOPE}**")
    w()
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part10_crypto():
    w("## 10. Post-quantum cryptography")
    w()
    emit(MT.t12_crypto_sizes)
    emit(MT.t25_primitives)
    fig("fig13_crypto_escalation.png",
        "what escalation costs, decomposed by primitive, with the "
        "wire-size consequence.")
    emit(MT.t13_crypto_timings)
    fig("fig1_kem.png", "ML-KEM cost across four published targets "
        "and ours.")
    fig("fig2_signatures.png",
        "FALCON cost, same layout.")
    emit(MT.t27_falcon_vs_dilithium)
    emit(MT.t26_feasibility)
    fig("fig14_hardware_feasibility.png",
        "projected core load on published automotive targets, each "
        "mode at its own cadence. AN ARITHMETIC PROJECTION, NOT A "
        "MEASUREMENT.")
    w("### 10.7 The MTU consequence")
    w()
    cb = _crypto()
    if cb:
        e = cb["end_to_end"]
        n, s = e["normal"]["wire_bytes"], e["secure"]["wire_bytes"]
        w(f"MODE_SECURE's **{s:,} B** payload fragments into **five datagrams** "
          f"on a 1500 B Ethernet MTU, and still fragments on CAN-XL (2048 B), "
          f"against {n:,} B in MODE_NORMAL.")
        w()
    w("**A stated cost, not a defect.** It is a consequence of FALCON-1024 "
      "signatures plus hybrid KEM material. The comparable precedent in the "
      "literature (a TI TM4C1294 hybrid IKEv2 deployment) deliberately kept "
      "its growth *under* the MTU; this system is well past it, and the paper "
      "should say so rather than omit it.")
    w()
    emit(MT.t40_crypto_provenance)
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part11_negative():
    w("## 11. Negative results, corrections and limitations")
    w()
    w("**This section is a contribution, not an appendix.** A project that "
      "reports only its final numbers gives a reader no way to judge how those "
      "numbers were arrived at, and every entry below was caught by a "
      "mechanism that is now permanent.")
    w()
    emit(MT.t33_refuted)
    fig("fig4_fp_attribution.png",
        "what actually pushes a benign message over the line. The two "
        "SMALLEST bars are the load-bearing ones: absolute position at 0.9% "
        "cancelled a planned retrain, and pairing-dependent features at 0.1% "
        "cancelled three harness rebuilds.")
    emit(MT.t37_dt_skew)
    fig("fig15_dt_skew.png",
        "the train/serve clock skew behind the false positives. "
        "Training is a metronome; runtime is a smear.")
    emit(MT.t34_corrections)
    emit(MT.t35_defects)
    emit(MT.t50_log_ordering)
    fig("fig29_log_ordering.png",
        "what the ordering ambiguity leaves invariant and what it moves. The "
        "headline tier does not move at all; only campaign-attributed metrics "
        "do, and by under a point.")
    emit(MT.t36_limitations)
    w("### 11.7 Compute: one thread is optimal, and more is monotonically "
      "worse")
    w()
    fig("fig16_thread_study.png",
        "Stage 2 latency against thread count at a fixed 1-core "
        "quota.")
    ts = PR.THREAD_STUDY
    table(["threads", "Stage 2 forward pass", "throughput", "throttle events"],
          [[k, f"{v['stage2_ms'][0]}-{v['stage2_ms'][1]} ms", v["throughput"],
            v["throttle"] if v["throttle"] is not None else "—"]
           for k, v in sorted(ts.items())])
    w(PR.THREAD_STUDY_NOTE)
    w()
    w("**The reversal worth reporting:** with the cap in place, an "
      "*unconstrained* 24-CPU container becomes the WORST allocation (345 ms) "
      "against a 1-CPU container at 2.3 ms — a 150x gap in favour of the "
      "smaller budget. Oversubscription is worse than an honest small quota.")
    w()
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part12_repro():
    w("## 12. Reproducibility and validation")
    w()
    emit(MT.t39_validation)
    w("### 12.2 What a reader can re-run, and what they cannot")
    w()
    table(["artefact", "re-runnable?", "cost"],
          [["every table and figure in this report", "**yes**",
            "two commands, about ten seconds, no Docker and no dataset"],
           ["the offline metrics", "**yes**, recomputed from the shipped "
            "confusion matrix", "seconds"],
           ["the crypto benchmark", "**yes**", "about four minutes on one "
            "host"],
           ["the six-cell sweep", "yes, but", "hours of Docker, and re-running "
            "changes the sender draw, so it produces a NEW experiment rather "
            "than a reproduction of the recorded one"],
           ["the adversarial FL cells", "same", "same"],
           ["anything on automotive silicon", "**no**",
            "no such hardware was ever available"]])
    w("### 12.3 Configuration comparability")
    w()
    w("`preflight_reproduce.py` compares a checkout's static configuration "
      "against the settings the recorded results were measured under, before a "
      "run starts. Current status: **26 ok, 1 warn, 0 fail**. It does not "
      "prove the numbers reproduce — it proves the run would be comparable.")
    w()
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part13_future():
    w("## 13. Limitations and future work")
    w()
    w("### 13.1 The three limitations that bound every claim")
    w()
    table(["limitation", "consequence", "status"],
          [["**No automotive hardware measurement**",
            "every hardware figure is [P], [R] or [E]; the AURIX TC4Dx is "
            "modelled by clock-scaling and gets NO credit for its PQC "
            "accelerator, so it is a worst-case lower bound",
            "unresolvable with the equipment available"],
           ["**Runtime recall is not derivable**",
            "no aggregate runtime recall is stated anywhere; per-class "
            "detection rate is derivable and is reported",
            "structural"],
           ["**Simulation-trained timing**",
            "the dataset's fixed 1.0 s beacon interval is the slowest legal "
            "ETSI rate, and three features built on it carry 13.08% of "
            "Stage 1's split gain",
            "characterised, remedy out of scope"]])
    w("### 13.2 Future work, in the order the evidence supports it")
    w()
    w("1. **Standards-compliant beacon schedules.** ETSI EN 302 637-2 allows "
      "CAM intervals of 100-1000 ms driven by vehicle dynamics; the dataset "
      "uses a fixed 1.0 s. This is the named remedy for T37 and the "
      "fixed-rate dataset cannot supply it.")
    w("2. **An aggregate identity-rate signal.** Detecting multi-identity "
      "Sybil needs the rate of distinct NEW identities per receiver per unit "
      "time, running **alongside** the per-sender gate rather than replacing "
      "it. No per-sender evidence substitutes (T10).")
    w("3. **Automotive silicon**, and specifically the AURIX TC4Dx PQC "
      "accelerator's throughput — **the single most valuable missing "
      "datapoint in this work.**")
    w("4. **Identity rotation validated end to end.** Implemented and "
      "unit-tested; never exercised in a multi-container run.")
    w()
    w("### 13.3 Two observations reported as unexplained")
    w()
    w("**These are closed as open by standing decision.** Both are "
      "characterised from measured data with the obvious hypothesis tested and "
      "ruled out, and an unexplained observation stated cleanly is stronger "
      "evidence than a speculative cause.")
    w()
    table(["observation", "what is known", "what was ruled out"],
          [["`zeroSpeedReport` naming outlier",
            "10% exact naming in one cell against 87-91% in every other",
            "the replay draw defect, which was fixed and did not explain it"],
           ["False-positive bursts",
            "the 40 FPs in one cell arrived in two fleet-wide bursts, 26 and "
            "14, across three senders",
            "a memoryless per-message process — refuted; the bursts are "
            "time-correlated but never repeat a (receiver, sender) pair"]])
    w("---")
    w()


# ═════════════════════════════════════════════════════════════════════════════
def part14_appendix():
    w("## Appendix A — Complete figure index")
    w()
    table(["figure", "content", "section"],
          [["fig1_kem.png", "ML-KEM cost, four published targets + ours",
            "§10"],
           ["fig2_signatures.png", "FALCON cost, same layout", "§10"],
           ["fig3_threshold_operating_point.png",
            "Stage 1 separation and the operating-point trade-off", "§6"],
           ["**fig4_fp_attribution.png**",
            "**SHAP attribution of the false positives — the evidence behind "
            "three refutations**", "§11"],
           ["**fig5_f1_vs_support.png**",
            "**per-class F1 against support, with both averages drawn**",
            "§6"],
           ["fig6_catch_per_class.png", "per-attack F1 vs CaTch's mean", "§7"],
           ["fig7_strength_curve.png",
            "Krum separation vs attack magnitude, log-log", "§9"],
           ["fig8_penetration_grid.png",
            "detection and FL validity across six cells", "§8"],
           ["fig9_error_budget.png", "the error budget by kind", "§6"],
           ["fig10_confusion_matrix.png",
            "the 16x16 confusion, row-normalised", "§6"],
           ["fig11_catch_scenario_spread.png",
            "CaTch's per-scenario range vs our single point", "§7"],
           ["fig12_fltp_protocol.png",
            "the shared protocol, two panels, no shared axis", "§7"],
           ["fig13_crypto_escalation.png",
            "escalation decomposed by primitive + wire size", "§10"],
           ["fig14_hardware_feasibility.png",
            "projected core load on four targets", "§10"],
           ["fig15_dt_skew.png", "the train/serve clock skew", "§11"],
           ["fig16_thread_study.png", "Stage 2 latency vs thread count",
            "§11"],
           ["fig17_krum_separation.png",
            "honest vs poisoner scores, three regimes", "§9"],
           ["fig18_sybil_gate.png", "the consequence-gate cliff", "§9"],
           ["**fig19_architecture.png**", "**the deployed architecture**",
            "§1, §4"],
           ["**fig20_pipeline.png**",
            "**the receive path, annotated with the error split**", "§4"],
           ["**fig21_threat_model.png**",
            "**the adversary by surface, with outcomes**", "§4"],
           ["**fig22_krum_geometry.png**",
            "**the shell geometry behind the majority-Byzantine result**",
            "§9"],
           ["**fig23_output_ceiling.png**",
            "**effective output labels across eleven runs, and the ceiling**",
            "§9b"],
           ["**fig24_no_threshold.png**",
            "**naming on the round axis — no threshold, no decay**",
            "§9b"],
           ["**fig25_anchor_recovery.png**",
            "**collapsed / anchored / frozen, and the one class that lags**",
            "§9b"],
           ["**fig26_detector_rules.png**",
            "**four detector rules: recall, and the cost to the innocent**",
            "§9b"],
           ["**fig27_zscore_ceiling.png**",
            "**why the shipped detector rule was blind by arithmetic**",
            "§9b"],
           ["**fig28_frozen_control.png**",
            "**the frozen control per class, and what training cost**",
            "§9b"],
           ["**fig29_log_ordering.png**",
            "**what log-ordering ambiguity moves, and what it does not**",
            "§11"]])
    w()
    w("**All of them exist in BOTH themes**: `benchmark/results/` is the "
      "light set this report cites and papers use; "
      "`benchmark/results/dark/` is the same set restepped for a dark "
      "surface, for slides and the defence. Both palettes are validated for "
      "colour-vision deficiency against their own surface — the dark "
      "set is not an inversion of the light one.")
    w()
    w("## Appendix B — Key implementation files")
    w()
    table(["file", "role"],
          [["`vehicle/vehicle.py`", "the vehicle process: receive path, "
            "verification, IDS dispatch"],
           ["`vehicle/generator.py`", "replays real recorded senders"],
           ["`vehicle/ids_inference.py`", "the two-stage cascade, per-sender "
            "window state, LRU bound"],
           ["`vehicle/crypto_switch.py`", "ECDSA/FALCON, ML-KEM, AEAD, hybrid "
            "agreement, epoch beacons"],
           ["`vehicle/network_controller.py`", "crypto-mode state machine, "
            "blacklist, consequence gate"],
           ["`vehicle/continual_trainer.py` / `replay_buffer.py`",
            "local Stage 2 training that feeds federation"],
           ["`attacker/attacker.py` / `generator.py`",
            "attack replay, multi-identity Sybil"],
           ["`attacker/fl_poisoning.py`", "label-flip poisoning, magnitude- "
            "and coordination-controlled"],
           ["`fl_server/server.py` / `krum.py` / `fedprox.py`",
            "Flower server, Krum selection with duplicate collapse, FedProx"],
           ["`common/constants.py`", "the frozen feature contract"],
           ["`common/class_taxonomy.py`", "class names, Stage-2 subset, family "
            "map — defined exactly once"],
           ["`common/feature_engineering_online.py`",
            "the streaming equivalent of the batch training features"],
           ["`common/replay_source.py`", "sender selection and trace delivery"],
           ["`common/runtime_config.py`",
            f"all {PR.N_SETTINGS} settings, declared once"],
           ["`common/fl_crypto.py`", "application-layer FL channel encryption"],
           ["`ids_gbt_tcn/`", "training-side modules"],
           ["`gbt-tcn_v1.ipynb`", "the notebook that produced the deployed "
            "artifacts"]])
    w("## Appendix C — Analysis and benchmark tooling")
    w()
    table(["tool", "what it produces"],
          [["`benchmark/benchmark_ids.py`",
            "the six-paper detection and FL comparison"],
           ["`benchmark/benchmark_crypto.py`",
            "PQC per-operation latency and sizes, with host provenance"],
           ["`benchmark/make_tables.py`", "every numbered table"],
           ["`benchmark/make_figures.py`",
            "every figure, in both the light and the dark theme"],
           ["`benchmark/make_report.py`", "**this document**"],
           ["`benchmark/analyse_sweep.py`",
            "the log parser every consumer reuses"],
           ["`benchmark/blacklist_grid.py`",
            "replays the consequence gate over captured verdicts"],
           ["`benchmark/threshold_analysis.py`",
            "replays the Stage 1 operating point"],
           ["`benchmark/attribute_false_positives.py`",
            "per-receiver SHAP attribution"],
           ["`benchmark/dashboard.py`",
            "a self-contained HTML report from one log"],
           ["`benchmark/target_model.py`", "the per-mode hardware cost model"],
           ["`preflight_reproduce.py`",
            "is this checkout still comparable to the record?"]])
    w("## Appendix D — Glossary of terms that are easy to conflate")
    w()
    table(["term", "meaning"],
          [["`N_CLASSES` = 16", "Benign + 15 attacks — the full label space"],
           ["`N_ATTACK_CLASSES` = 15", "attacks only"],
           ["`N_STAGE2_CLASSES` = 14",
            "windowable attacks Stage 2 can name"],
           ["`N_FAMILIES` = 5",
            "behavioural families — a REPORTING layer, never a model output"],
           ["exact naming", "the predicted subtype equals the true subtype"],
           ["family naming", "the SAME prediction scored at family "
            "granularity; `family >= exact` is arithmetic, not a result"],
           ["`stage1_only`", "flagged by the gate, not nameable by Stage 2"],
           ["verdict", "one logged detection on one message"],
           ["gated detection",
            "a verdict that survived the 3-in-10 s consequence gate"],
           ["Krum VALID round",
            "a round with a unique, non-degenerate, non-vacuous winner"],
           ["degenerate round",
            "fewer distinct vectors than Krum's floor — no selection happens"],
           ["tied round", "two or more clients at equal lowest score"],
           ["poison strength `s`",
            "w_out = w_global + s*(w_poisoned - w_global)"],
           ["penetration", "the fraction of the fleet that is an attacker"]])


# ═════════════════════════════════════════════════════════════════════════════
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", type=Path, default=ROOT / "REPORT.md")
    args = ap.parse_args()

    for fn in (part0_how_to_read, part1_summary, part2_history, part3_related,
               part4_design, part5_method, part6_offline, part7_comparison,
               part8_runtime, part9_fl, part9b_collapse, part10_crypto,
               part11_negative,
               part12_repro, part13_future, part14_appendix):
        fn()

    # Contents, built from the headings the body ACTUALLY emitted — the same
    # rule the tables use, so an entry cannot point at a section that moved.
    # The 44 numbered tables are skipped: they have their own index, and
    # listing them here would bury the narrative structure.
    import re as _re
    toc = ["## Contents", ""]
    for ln in OUT:
        m = _re.match(r"^(#{2,3}) (.+)$", ln)
        if not m:
            continue
        text = m.group(2).strip()
        depth = len(m.group(1)) - 2
        if text == "Contents" or _re.match(r"^T\d+ ", text):
            continue
        # A `###` counts only if it is one of THIS REPORT'S numbered
        # subsections. The emitted tables carry their own `###` entries for
        # individual corrections, defects and limitations (H.94, LIM-HW, ...),
        # and listing ~30 of those buries the narrative structure.
        if depth and not _re.match(r"^\d+\.\d", text):
            continue
        anchor = _re.sub(r"[^a-z0-9 -]", "", text.lower()).replace(" ", "-")
        toc.append("  " * depth + f"- [{text}](#{anchor})")
    # DERIVED, never typed (H.146). Both counts were hand-written and the
    # figure count was already wrong by three when this was noticed.
    _tnums = [int(m) for m in _re.findall(r"^## T(\d+) ", chr(10).join(OUT),
                                          _re.M)]
    _nfig = len(set(_re.findall(r"!\[[^\]]*\]\(([^)]+)\)",
                                chr(10).join(OUT))))
    toc += ["",
            f"**The {len(_tnums)} tables are numbered T1-T{max(_tnums)} "
            f"throughout and indexed separately in "
            f"`benchmark/results/TABLES.md`; the {_nfig} figures are indexed "
            f"in Appendix A.**", "", "---", ""]

    cut = OUT.index("## 0. How to read this report")
    body_lines = OUT[:cut] + toc + OUT[cut:]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(body_lines), encoding="utf-8")
    body = "\n".join(body_lines)
    n_tab = len(_re.findall(r"^\|-", body, _re.M))
    print(f"wrote {args.out}")
    print(f"  {len(body_lines):,} lines | ~{len(body.split()):,} words | "
          f"{n_tab} tables ({len(_re.findall(r'^## T', body, _re.M))} numbered)"
          f" | {body.count('![')} figures")


if __name__ == "__main__":
    main()
