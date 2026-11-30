# V2V-FL-CryptoAgility — complete project report

A decentralised misbehaviour-detection system for vehicle-to-vehicle networks: a two-stage learned detector, federated learning under a real adversary, and post-quantum crypto-agility, running as Docker containers over Redis pub/sub.

---

## Contents

- [0. How to read this report](#0-how-to-read-this-report)
  - [0.1 Provenance tags — never move a number between them](#01-provenance-tags--never-move-a-number-between-them)
  - [0.2 The two operating points](#02-the-two-operating-points)
  - [0.3 Ten rules that travel with the numbers](#03-ten-rules-that-travel-with-the-numbers)
  - [0.4 Source documents behind this report](#04-source-documents-behind-this-report)
- [1. Executive summary](#1-executive-summary)
  - [1.1 What the system is](#11-what-the-system-is)
  - [1.2 Headline results](#12-headline-results)
  - [1.3 The positioning claim, stated factually](#13-the-positioning-claim-stated-factually)
  - [1.4 What this work does NOT claim](#14-what-this-work-does-not-claim)
- [2. Project history and evolution](#2-project-history-and-evolution)
  - [2.1 The abandoned model — a 20-class Keras CNN+GRU+Attention](#21-the-abandoned-model--a-20-class-keras-cnngruattention)
  - [2.2 Dataset migration](#22-dataset-migration)
  - [2.3 Model versions](#23-model-versions)
  - [2.4 Phase record](#24-phase-record)
  - [2.5 Built, then closed — and why](#25-built-then-closed--and-why)
- [3. Background and related work](#3-background-and-related-work)
  - [3.1 Three datasets, one name](#31-three-datasets-one-name)
  - [3.2 The six reference papers](#32-the-six-reference-papers)
  - [3.3 The difficulty bridge](#33-the-difficulty-bridge)
- [4. System design](#4-system-design)
  - [4.1 Architecture and the central/decentral split](#41-architecture-and-the-centraldecentral-split)
  - [4.2 The detection cascade](#42-the-detection-cascade)
  - [4.3 The receive path end to end](#43-the-receive-path-end-to-end)
  - [4.4 Federated learning, and the limits that bind it](#44-federated-learning-and-the-limits-that-bind-it)
  - [4.5 Cryptographic modes](#45-cryptographic-modes)
  - [4.6 The consequence gate](#46-the-consequence-gate)
  - [4.7 Threat model](#47-threat-model)
- [5. Methodology](#5-methodology)
  - [5.1 Data](#51-data)
  - [5.2 Training](#52-training)
  - [5.3 The runtime harness](#53-the-runtime-harness)
  - [5.4 The configuration surface](#54-the-configuration-surface)
  - [5.5 The experiment register](#55-the-experiment-register)
- [6. Offline detection results](#6-offline-detection-results)
- [7. Comparison against the state of the art](#7-comparison-against-the-state-of-the-art)
- [8. Runtime detection at fleet scale](#8-runtime-detection-at-fleet-scale)
  - [8.6 Historical run record](#86-historical-run-record)
- [9. Federated learning under attack](#9-federated-learning-under-attack)
- [9b. What continual training does to Stage 2, and the fix](#9b-what-continual-training-does-to-stage-2-and-the-fix)
- [10. Post-quantum cryptography](#10-post-quantum-cryptography)
  - [10.7 The MTU consequence](#107-the-mtu-consequence)
- [11. Negative results, corrections and limitations](#11-negative-results-corrections-and-limitations)
  - [11.7 Compute: one thread is optimal, and more is monotonically worse](#117-compute-one-thread-is-optimal-and-more-is-monotonically-worse)
- [12. Reproducibility and validation](#12-reproducibility-and-validation)
  - [12.2 What a reader can re-run, and what they cannot](#122-what-a-reader-can-re-run-and-what-they-cannot)
  - [12.3 Configuration comparability](#123-configuration-comparability)
- [13. Limitations and future work](#13-limitations-and-future-work)
  - [13.1 The three limitations that bound every claim](#131-the-three-limitations-that-bound-every-claim)
  - [13.2 Future work, in the order the evidence supports it](#132-future-work-in-the-order-the-evidence-supports-it)
  - [13.3 Two observations reported as unexplained](#133-two-observations-reported-as-unexplained)
- [Appendix A — Complete figure index](#appendix-a--complete-figure-index)
- [Appendix B — Key implementation files](#appendix-b--key-implementation-files)
- [Appendix C — Analysis and benchmark tooling](#appendix-c--analysis-and-benchmark-tooling)
- [Appendix D — Glossary of terms that are easy to conflate](#appendix-d--glossary-of-terms-that-are-easy-to-conflate)

**The 50 tables are numbered T1-T50 throughout and indexed separately in `benchmark/results/TABLES.md`; the 29 figures are indexed in Appendix A.**

---

## 0. How to read this report

**This document is the SOURCE from which papers are cut.** It is larger than any submission on purpose: nothing is omitted for length, including the results that failed, the figures that were published and later corrected, and the claims that cannot be made. `PAPER_OUTLINE.md` maps this material onto page budgets.

### 0.1 Provenance tags — never move a number between them

| tag | meaning |
|---|---|
| **[M]** | measured by us, on real operations or real containers |
| **[P]** | published in a reference paper, transcribed and PDF-verified |
| **[R]** | reported by a vendor or third party, **not verified by us** |
| **[E]** | estimated by us from architecture and clock — always a bracket |
| **[X]** | **NOT comparable** — stated at the point of use |

### 0.2 The two operating points

Every **offline** figure is at Stage 1's calibrated threshold **0.9681**, chosen on validation and shipped inside the artifact. Every **runtime** figure is at **0.995**, set via `IDS_STAGE1_THRESHOLD`.

**These are two operating points on one model.** An offline F1 and a runtime detection rate are not two measurements of one quantity, and the single easiest mistake with this report is to treat them as such.

### 0.3 Ten rules that travel with the numbers

Each is one sentence. Dropping one turns a defensible claim into an indefensible one, and every one of them exists because it was once got wrong here.

| # | rule | why |
|---|---|---|
| 1 | State the detection-vs-naming asymmetry wherever CaTch appears | their metric is binary; ours must also name |
| 2 | Quote macro F1 beside weighted F1, always | the gap is two classes failing outright, not noise |
| 3 | Runtime recall is NOT derivable | vehicles log verdicts, not a denominator of missed attacks |
| 4 | Name the operating point on every detection figure | 0.9681 offline, 0.9950 runtime |
| 5 | "We have never run on automotive silicon" | every hardware figure is [P], [R] or [E] |
| 6 | The five-family grouping is OURS, never an FL-TP result | FL-TP's five attacks are all one family here |
| 7 | Krum's guarantee is VOID at f=9 | it needs f < (n-2)/2 = 4; the result is geometry, not the guarantee |
| 8 | Say "Krum's SCORING was defeated", never "Krum defeated coordinated poisoning" | argmin would have picked a poisoner every round |
| 9 | Give the escalation ratio its definition | send path and round trip differ by more than 2x |
| 10 | Never quote the accuracy gain over Roy without the recall regression | the comparison is MIXED in both directions |

### 0.4 Source documents behind this report

| document | role |
|---|---|
| `FINDINGS.md` | consolidated results, organised by topic — the reasoning behind every number |
| `BUILD_PLAN.md` | the chronological record, Parts A–H.99 — what was tried, when, and why it changed |
| `benchmark/METRICS_FOR_PAPER.md` | the provenance-tagged metrics subset |
| `benchmark/RELATED_WORK_FOR_PAPER.md` | the six reference papers, what is comparable and what is not |
| `benchmark/results/TABLES.md` | 44 generated tables |
| `benchmark/results/*.png` | 19 generated figures |
| `PAPER_OUTLINE.md` | how to cut this material to a page budget |
| `CLAUDE.md` | architecture, frozen contracts, standing rules |

---

## 1. Executive summary

### 1.1 What the system is

Each vehicle runs an identical container and independently: replays a real recorded sender from VeReMi NextGen, signs and encrypts every message, receives and verifies its neighbours' messages, runs a two-stage detector over them, escalates its own cryptographic mode on detection, broadcasts that change, and times out back on its own. **There is no shared gateway and no central crypto manager.** The only central element is a federated-learning server that aggregates Stage 2 weights and touches no detection decision.

![Figure 1](benchmark/results/fig19_architecture.png)

**Figure 1** — the deployed architecture, and the central/decentral split the design rests on.

<sub>`benchmark/results/fig19_architecture.png` · dark variant at `benchmark/results/dark/fig19_architecture.png`</sub>

### 1.2 Headline results

| area | result | evidence |
|---|---|---|
| **Offline detection** | 16-way accuracy **0.9563**, macro F1 **0.7782**, weighted F1 0.9458 | §6 |
| **vs the dataset authors' own baseline** | better on **14 of 15** attacks, mean F1 0.389 -> **0.765**, on the same split and the same attacks | §7, T2 |
| **Runtime at fleet scale** | **156,763 verdicts**, 52 false positives, precision 0.9990-1.0000, zero replay discards | §8 |
| **Byzantine robustness** | **0 poisoners selected in 3,516 rounds** across two orders of magnitude of attack magnitude | §9, T7 |
| **The case the defence loses** | coordinated poisoning defeats Krum's scoring **189-to-0**; converted to refusal by two structural gates | §9, T9 |
| **Post-quantum crypto** | real hybrid PQC, parameter sizes matching the published reference **to the byte** | §10 |
| **Reproducibility** | 50 test files / 1,949 checks, 77,906 messages replayed through both feature engines with 0 mismatches | §12, T39 |

### 1.3 The positioning claim, stated factually

> No prior work combines misbehaviour detection, federated learning **with adversarial clients**, and post-quantum crypto-agility on this dataset. Gurjar et al. is the closest federated-VANET work — same task, same framework (Flower), and it independently prefers FedProx — but has **no adversarial clients at all**, so there is no Byzantine baseline in the federated-VANET literature to beat. **This is a gap we fill, not a comparison we win.**

### 1.4 What this work does NOT claim

| claim we do not make | why |
|---|---|
| "We beat published latency figures" | different silicon class; **we have never run on automotive hardware** |
| "Our 16-way accuracy beats a binary baseline" | a category error — the like-for-like is our Stage 1 gate alone |
| "Krum tolerates 90% Byzantine clients" | its guarantee is void at that f; the result is geometric |
| "Krum defeated coordinated poisoning" | its scoring was comprehensively defeated; two unrelated gates refused |
| "We fixed the runtime false positives" | we characterised their cause and did not remove them |
| "Our detector generalises beyond this dataset" | one dataset, four scenarios, and a measured simulation artefact in the timing features |

---

## 2. Project history and evolution

**This section exists because the final numbers are not self-explanatory.** Two model families, three datasets considered, one complete architecture reversal, and a long list of things that were built and then closed. A reader who sees only the last column cannot tell which choices were forced and which were free.

### 2.1 The abandoned model — a 20-class Keras CNN+GRU+Attention

The project's first detector was a single 20-class Keras model on the original VeReMi taxonomy. **It collapsed:** 10.5% 20-way accuracy with **16 of 19 attack classes at exactly 0.000 F1** — that is, it learned to predict the majority class and nothing else.

**What that failure bought.** It forced three decisions that the current system rests on:

1. **Split detection from naming.** One model doing both, on a heavily    imbalanced 20-way problem, learns neither. The two-stage cascade    exists because of this.
2. **Move to VeReMi NextGen.** The taxonomy and the feature set were    both inadequate; the newer dataset supplies 3D position, both    sender and receiver, and four scenarios.
3. **Drop TensorFlow entirely.** The runtime is now LightGBM + PyTorch,    and no Keras remains in any runtime file.

### 2.2 Dataset migration

Three datasets carry the name "VeReMi" and they are not interchangeable. The full comparison is in T43; the migration path was original VeReMi -> **VeReMi NextGen (2026)**, skipping the Extension that most of the literature uses. The NextGen authors measure their own attacks as substantially harder (T3), which is why our absolute numbers sit below papers reporting 99%+ on the Extension.

### 2.3 Model versions

## T1 — Our model, offline on the held-out Test split  [M]

**Operating point: Stage 1 calibrated threshold 0.9681.** Every runtime
figure (T6-T10) is at 0.9950 instead — two operating points on one model,
so an offline F1 and a runtime detection rate are NOT the same quantity.

| metric | V0 (superseded) | V1 (deployed) | delta |
|---|---|---|---|
| accuracy | 0.9564 | 0.9563 | -0.01 pp |
| macro F1 | 0.7688 | 0.7782 | +0.94 pp |
| weighted F1 | 0.9459 | 0.9458 | -0.01 pp |
| classes | 16 | 16 | — |

**Always quote macro alongside weighted.** The gap is real and is
explained by two failing classes (see T2): `timeDelayAttack` at F1 0.000
and `positionMirroring` at 0.172, both Stage 1 recall failures.

V0 -> V1 is a REDISTRIBUTION, not a uniform gain: accuracy and weighted F1
are flat; macro moves because `suddenConstantSpeed` and `zeroSpeedReport`
improve while `suddenStop` regresses.

## T17 — V0 -> V1 per-class, the redistribution  [M]

The headline is +0.93 pp macro F1. The per-class view is the honest one:
this was a REDISTRIBUTION, not a uniform gain.

| class | V0 F1 | V1 F1 | delta |
|---|---|---|---|
| `suddenConstantSpeed` | 0.419 | 0.576 | +15.7 pp |
| `zeroSpeedReport` | 0.889 | 0.957 | +6.8 pp |
| `constantSpeedOffset` | 0.846 | 0.874 | +2.8 pp |
| `dosAttack` | 0.995 | 0.999 | +0.4 pp |
| `constantPositionOffset` | 0.808 | 0.810 | +0.2 pp |
| `timeDelayAttack` | 0.000 | 0.000 | +0.0 pp |
| `reversedHeading` | 0.996 | 0.996 | +0.0 pp |
| `randomSpeedOffset` | 0.987 | 0.987 | +0.0 pp |
| `randomPositionOffset` | 0.999 | 0.999 | +0.0 pp |
| `Benign` | 0.977 | 0.976 | -0.1 pp |
| `positionMirroring` | 0.177 | 0.172 | -0.5 pp |
| `feignedBraking` | 0.886 | 0.881 | -0.5 pp |
| `dataReplay` | 0.874 | 0.868 | -0.6 pp |
| `accelerationMultiplication` | 0.891 | 0.885 | -0.6 pp |
| `trafficCongestionSybil` | 0.644 | 0.624 | -2.0 pp |
| `suddenStop` | 0.914 | 0.847 | -6.7 pp |

Like-for-like macro over the 16 shared classes: **0.7689 -> 0.7782, +0.93 pp**.

**What actually changed.** V1 dropped six pairing-dependent features
(T5). `suddenConstantSpeed` gains 15.7 pp and `zeroSpeedReport` 6.8 pp
against `suddenStop` losing 6.7 pp; accuracy and weighted F1 are flat.
The drop was a CONTROLLED TEST that refuted a hypothesis (T33 row 1) —
the model improvement is a by-product, and should be reported as one.

### 2.4 Phase record

| phase | content | status |
|---|---|---|
| Phases 1–4 | root-cause fixes on the original pipeline, taxonomy expansion, generator consistency | superseded by 5b |
| Phase 5 | 20-way accuracy on the Keras model | **FAILED** — see §2.1 |
| Phase 5b | migration to VeReMi NextGen; two-stage GBT+TCN pipeline built | DONE |
| Phase 6 | constants consolidation + drift-prevention tests | DONE |
| Phase 7 | FL server indefinite operation + checkpointing | DONE |
| Phase 8 / 8b | crypto-agility: real ECDSA/ECDH/AES and FALCON/ML-KEM/XChaCha20, hybrid agreement, epoch beacons, FL-channel encryption | DONE |
| Phase 9 | benchmark harness against the reference papers | DONE |
| Phase 10 | runtime re-integration on the new contract | DONE |
| Phase 11 | federated Stage 2 via `state_dict` exchange | DONE |
| Parts E–H.99 | training run, Docker validation, the sweep campaign, adversarial experiments, the audit and correction record | DONE |

### 2.5 Built, then closed — and why

**Recording these matters more than it looks.** Each was implemented or specified, then closed on evidence rather than abandoned quietly.

| item | disposition | reason |
|---|---|---|
| V2 model (drop `sender_pos_x/y/z`) | **CANCELLED** | SHAP put absolute position at 0.9% of the false-positive push — the retrain could not have helped |
| Harness fixes B1/B2/B3 (scenario pinning, spatial clustering) | **CANCELLED** | no feature in the deployed model depends on sender/receiver pairing, so none could change a verdict |
| R3 pseudonym rotation | **CLOSED, not implemented** | out of scope for the claims made |
| Attacker as a full compromised vehicle | **CLOSED** | it existed to model an INTERMITTENT attacker, and the stealth axis was retired in favour of magnitude, which a cheaper instrument answered better |
| Five attackers / no benign vehicles | **SUPERSEDED** | unrunnable as specified: no rounds start, and with no benign vehicle the consequence of corruption is unmeasurable. Replaced by 9 attackers + 1 benign |
| `FL_POISON_ROUND_PROBABILITY` | **RETIRED** | intermittency was a harness artefact generator; the attacker now refuses to start unless it is 1.0 |
| Map panel option M3 | **NOT BUILT** | the M1/M2 hybrid converged once the scenario was pinned |
| Live dashboard (part B) | **NOT BUILT** | off the critical path for the write-up |

---

## 3. Background and related work

### 3.1 Three datasets, one name

## T43 — The three VeReMi datasets, and who used which

Half the comparability confusion in this literature is one word doing
three jobs. **'VeReMi' names three different datasets.**

| dataset | what it is | papers using it |
|---|---|---|
| **original VeReMi** (2018) | 5 position-falsification attack types, one falsification family | FL-TP, Roy et al. |
| **VeReMi Extension** (2020) | ~20 attack types spanning position and speed; the standard benchmark for years | Gurjar et al., VeMisNet |
| **VeReMi NextGen** (2026) | 15 attacks across five behavioural families, 3D position, sender AND receiver, four scenarios (urban/highway x 2AM/7AM) | **this work**, and its CaTch baseline |

**The consequence, stated once and reused everywhere:**

| comparison | valid? | why |
|---|---|---|
| ours vs CaTch | **YES** | same dataset, same Test split, same 15 attacks — the only true like-for-like in the set |
| ours vs VeMisNet accuracy | **NO** | Extension is measurably easier (T3), and SMOTE was applied post-split |
| ours vs Roy accuracy | **binary only** | original VeReMi, and their headline is on a downsampled balanced set (T28) |
| ours vs FL-TP accuracy | **NO** | trajectory prediction with an ordinal tolerance; only the PROTOCOL transfers (T29) |
| ours vs Gurjar | **design only** | results are published as figures, not tables (T41) |

**Our five-family grouping is not FL-TP's five classes.** FL-TP's five
attacks are all position falsification — ONE family under our map. Two
different things that both happen to be the number five (H.37).

### 3.2 The six reference papers

## T14 — The six reference papers, and what each is comparable on

| paper | tier | dataset | task | comparable on |
|---|---|---|---|---|
| CaTch / VeReMi NextGen | PRIMARY | NextGen | misbehaviour detection | **everything — same data, same split, same attacks** |
| Gurjar et al. 2025 | PRIMARY | VeReMi Extension | FL misbehaviour | design only — results are FIGURES, no numeric table exists |
| Rathweg et al. (ETAS/VW) | PRIMARY | n/a | automotive PQC | parameter sizes exactly; timings by class, never absolutely |
| FL-TP (Wang & Yan) | SECONDARY | original VeReMi | trajectory PREDICTION | the PROTOCOL only (penetration x fleet) |
| Roy et al. 2025 | SECONDARY | original VeReMi | BINARY detection | our Stage 1 binary gate only |
| VeMisNet 2025 | SECONDARY | VeReMi Extension | 20-class | context only — easier dataset |

**Gurjar has NO adversarial clients and no Byzantine robustness.** That is
the gap this work fills relative to the closest FL-VANET paper, and it is
the cleanest positioning sentence available.

**Roy's 0.887 is on a DOWNSAMPLED, artificially balanced set.** On the
natural distribution the same model gets 0.734. Ours are
natural-distribution numbers, so say which column any comparison uses.

**VeMisNet's 41.76 ms/message** is the only
published per-message inference cost among all six — the only external
anchor for our measured 1.6-1.7 ms Stage 2 pass. Different hardware and a
different task: feasibility context, never a speed win.

**FL-TP's FedAvg baseline collapses** to 0.160-0.190 at 50-75% penetration
while their robust method holds ~0.97 — the same SHAPE as our Krum result,
on a different task. Qualitative corroboration; never a number beside ours.

## T31 — What each reference paper actually does

The positioning table. Every claim of novelty in this work is a claim
about a COLUMN COMBINATION that no row satisfies.

| work | misbehaviour detection | federated | ADVERSARIAL FL | Byzantine-robust aggregation | post-quantum crypto | runs as a deployed system |
|---|---|---|---|---|---|---|
| CaTch / VeReMi NextGen | **yes** | no | no | no | no | offline MDS |
| Gurjar et al. 2025 | **yes** | **yes** | no | no | no | simulation |
| FL-TP (Wang & Yan) | trajectory prediction | **yes** | **yes** | **yes** | no | simulation |
| Rathweg et al. (ETAS/VW) | no | no | no | no | **yes** | benchmark on ECUs |
| Roy et al. 2025 | binary | no | no | no | no | offline |
| VeMisNet 2025 | **yes** | no | no | no | no | offline |
| **this work** | **yes** | **yes** | **yes** | **yes** | **yes** | **Docker containers over Redis** |

**The single strongest positioning sentence available**, and it is
factual rather than comparative:

> Gurjar et al. is the closest federated-VANET work — same task, same
> framework (Flower), and it independently prefers FedProx. It has
> **no adversarial clients at all**, so there is no Byzantine baseline
> in the federated-VANET literature to beat. **This is a gap we fill,
> not a comparison we win** — say it that way.

**And the honest cost of that positioning.** FL-TP DOES have adversarial
clients and a robust aggregator, but on trajectory prediction rather
than misbehaviour classification, so it is corroboration (T29) and not a
baseline. Nobody has run the experiment this work runs.

## T44 — Which metrics each work can report, and which it cannot

A comparison is only possible where BOTH sides have the number. This
table is why several obvious-looking comparisons are absent from this
report.

| metric | CaTch | Gurjar | FL-TP | Roy | VeMisNet | **this work** |
|---|---|---|---|---|---|---|
| per-attack F1 | **yes** | — | — | — | partial | **yes** |
| binary detection | **yes** | — | — | **yes** | — | **yes** |
| multi-class naming | — | **yes** | — | — | **yes** | **yes** |
| confusion matrix | — | — | — | — | — | **yes** |
| per-message inference latency | — | — | — | — | **yes** | **yes** |
| **runtime** (deployed) precision | — | — | — | — | — | **yes** |
| runtime RECALL | — | — | — | — | — | **NO — structurally not derivable** |
| FL round validity | — | — | — | — | — | **yes** |
| poisoner selection rate | — | — | partial | — | — | **yes** |
| PQC parameter sizes | — | — | — | — | — | **yes** |
| automotive hardware timings | — | — | — | — | — | **NO — never measured** |

**The two `NO` rows in our own column are the honest ones**, and they
bound every claim in this work:

- **Runtime recall is not derivable.** Vehicles log verdicts, not a
  denominator of attacker messages received-but-not-flagged. Per-class
  detection RATE is derivable and is reported (T20); an aggregate is
  not, and none is stated anywhere.
- **No automotive hardware measurement exists.** Every such figure is
  published, reported or estimated, tagged at the point of use.

**And the row nobody else has:** a confusion matrix. It is what makes
T18, T19 and the error-budget split possible, and it is why this work
can say *where* its errors are rather than only how many.

### 3.3 The difficulty bridge

## T3 — Why NextGen numbers look lower than Extension papers  [P]

> Read against **Table III** of the NextGen paper — the SAME detector on
> both datasets, measured by the dataset authors.

This is the answer to *"but VeMisNet reports 99.81%"*. We do not have to
argue the difficulty gap; its authors measured it.

| attack | Extension F1 | NextGen F1 | drop |
|---|---|---|---|
| `constantPositionOffset` | 0.90 | 0.56 | -34 pp |
| `randomSpeedOffset` | 0.91 | 0.75 | -16 pp |
| `suddenStop` | 0.69 | 0.02 | -67 pp |

---

## 4. System design

### 4.1 Architecture and the central/decentral split

Single Docker image; role selected by the `ROLE` environment variable; `VEHICLE_ID` derived from the container index. Redis pub/sub carries both the BSM broadcast and the crypto-mode signalling, because V2V is many-to-many and pub/sub avoids per-vehicle connection management.

|  | what |
|---|---|
| **CENTRAL** | Stage 1, trained once and shipped **frozen** inside the image (read-only at runtime, never mutated by FL) · the FL server's Krum selection over Stage 2 weights |
| **PER VEHICLE** | every detection verdict · every crypto-mode escalation and its timeout · every blacklist entry · the local Stage 2 training that feeds federation |

### 4.2 The detection cascade

## T4 — Class counts, which are four different numbers  [M]

| symbol | value | meaning |
|---|---|---|
| `N_CLASSES` | 16 | Benign + 15 attacks — the full label space |
| `N_ATTACK_CLASSES` | 15 | attacks only |
| `N_STAGE2_CLASSES` | 14 | windowable attacks Stage 2 can name |
| `N_FAMILIES` | 5 | behavioural families — a REPORTING layer, never a model output |

**Excluded from Stage 2:** `trafficCongestionSybil`
— structurally unwindowable (every phantom identity sends ~1 message), so
it is named offline by a non-windowed relational classifier instead.

**Do not conflate these four.** A '16-way accuracy' and a '14-way macro F1'
are different metrics on the same system.

## T5 — The feature contract  [M]

| property | value |
|---|---|
| numeric features | 25 |
| categorical features | 2 |
| total per message | 27 |
| window size (Stage 2) | 15 |
| dropped V0 -> V1 | 6 |

**Dropped in V1:** `receiver_pos_x`, `receiver_pos_y`, `receiver_pos_z`, `relative_distance`, `relative_speed_diff`, `relative_heading_diff`

Removing them was a CONTROLLED TEST of the hypothesis that
pairing-dependent features were the false-positive cause (H.35). The
matched-threshold FP rate did not change, so the hypothesis was refuted —
the features stayed dropped because they were not earning their place.

**Why Stage 1 is not federated.** A gradient-boosted tree ensemble has no weight vector for Krum or FedProx to operate on. Federating it would require exchanging trees, which neither aggregation rule is defined over. Stage 1 is therefore centrally trained once and frozen; **only Stage 2 is federated.**

### 4.3 The receive path end to end

![Figure 2](benchmark/results/fig20_pipeline.png)

**Figure 2** — the receive path, annotated with the measured error split. 85.2% of all errors occur at the Stage 1 gate; 5.2% at Stage 2 naming.

<sub>`benchmark/results/fig20_pipeline.png` · dark variant at `benchmark/results/dark/fig20_pipeline.png`</sub>

### 4.4 Federated learning, and the limits that bind it

## T23 — Krum's structural limits, and which cells they bind  [M]

These are properties of the ALGORITHM, not results. They decide which
experiments are runnable at all, so they belong beside every FL number.

| constraint | form | consequence |
|---|---|---|
| client floor | `n > KRUM_F + 2`; the server uses `max(MIN_AVAIL, MIN_FIT, KRUM_F + 3)` | below it, **no round starts** — correct behaviour, never 0% validity |
| unique winner | `k = n - f - 2`; at `n = f + 3`, `k = 1` | the two mutually-closest clients ALWAYS tie, so no round can produce a unique winner. Unambiguous Krum needs `n >= f + 4` |
| Byzantine guarantee | `f < (n - 2) / 2` | **VOID** in the majority-Byzantine experiment (f=9, n=10) — T8's result is geometry, not the guarantee |
| duplicate collapse | grouping is EXACT BYTES, never a distance threshold | two clients that trained and landed close together are different clients and must both vote |
| attack-mix minimum | 3+ attack classes | a narrow mix makes replay buffers converge under Redis broadcast and ties Krum (~4.1% of rounds) |

Applied to the sweep grid:

| cell | clients | floor | runnable | valid rounds |
|---|---|---|---|---|
| 10v 0.25p | 10 | 4 (KRUM_F=1) | yes | 533/566 |
| 10v 0.50p | 10 | 4 (KRUM_F=1) | yes | 465/483 |
| 10v 0.75p | 10 | 12 (KRUM_F=9) | **no — below floor** | n/a |
| 20v 0.25p | 20 | 4 (KRUM_F=1) | yes | 240/256 |
| 20v 0.50p | 20 | 4 (KRUM_F=1) | yes | 280/317 |
| 20v 0.75p | 20 | 4 (KRUM_F=1) | yes | 236/257 |

**10v/0.75p is the one cell that starts no rounds**, and reporting it as
0% validity would be a category error — the server correctly refused to
aggregate. Refusal is the fail-safe, and T8 cell A is the same mechanism
under attack.

### 4.5 Cryptographic modes

## T24 — The two crypto modes, and what escalation costs  [M]

Read from `vehicle/crypto_switch.py`, not assumed. **Both modes are
HYBRID** — classical ECDH *and* a post-quantum KEM — so ECC is not a
fallback and there is no non-PQ mode.

|  | MODE_NORMAL (steady state, ~99% of runtime) | MODE_SECURE (transient, 20-40 s per incident) |
|---|---|---|
| per-message signature | ECDSA P-256 | **FALCON-1024** |
| payload cipher | AES-256-GCM | XChaCha20-Poly1305 |
| key agreement (**per message**) | ECDH P-256 + ML-KEM-768 | ECDH P-256 + **ML-KEM-1024** |
| BSM cadence | 0.1 s (10 Hz) | 0.5 s (2 Hz), by design |

Continuous in both modes: a **FALCON-512 epoch beacon** every 10-15 s,
endorsing this vehicle's ECDSA *and* FALCON-1024 keys. The receive path
is **not** epoch-cached — every inbound message costs verify + ECDH
exchange + KEM decapsulation.

|  | sign + encrypt | verify + decrypt | wire bytes |
|---|---|---|---|
| MODE_NORMAL | 0.110 ms | 0.147 ms | 1,982 |
| MODE_SECURE | **5.722 ms** | 0.168 ms | **6,542** |

| what escalation costs | normal | secure | ratio |
|---|---|---|---|
| send path (sign + encrypt) | 0.110 ms | 5.722 ms | **52x** |
| round trip (send + receive) | 0.257 ms | 5.890 ms | **23x** |
| wire bytes | 1,982 | 6,542 | **3.3x** |

**Quote the ratio WITH its definition.** The send path is where the
cost is; the round trip is what a vehicle pays per message exchanged
and is far smaller, because the receive path barely moves.

MEDIAN of 200 iterations after 3 warm-up calls, on `Harsha-3` (Linux-6.18.33.2-microsoft-standard-WSL2-x86_64-with-glibc2.39, x86_64), measured 2026-08-16T15:48:11Z. **See T40 before quoting any latency.**

**Three things in this table are counter-intuitive and are the**
**reportable content:**

1. **Verification is CHEAPER in secure mode.** FALCON verify beats
   ECDSA verify. The escalation cost is almost entirely SIGNING.
2. **The KEM is negligible in both modes** — sub-millisecond against a
   double-digit signature. The post-quantum key exchange is not the
   expensive part of post-quantum V2V.
3. **The asymmetry matches the workload.** A vehicle signs its own
   beacon once and verifies every neighbour's, so a scheme with a cheap
   verify is the right shape here — which is the published rationale in
   T27.

**The cost that is not latency:** MODE_SECURE's wire payload fragments
into five datagrams at a 1500 B Ethernet MTU and still fragments on
CAN-XL at 2048 B. Stated as a cost, not a defect (T36, LIM-MTU).

### 4.6 The consequence gate

A single confident verdict does not blacklist. **Three detections within 10 s** on the same `(receiver, sender)` pair are required before blacklisting, alerting or crypto escalation.

**It is consequence control only — it does not reduce the false-positive rate.** What it does is convert a noisy verdict stream into a precise action stream, and T11 measures by how much.

### 4.7 Threat model

![Figure 3](benchmark/results/fig21_threat_model.png)

**Figure 3** — the adversary defined in one place: three surfaces, what it controls on each, what it cannot do, and the measured outcome.

<sub>`benchmark/results/fig21_threat_model.png` · dark variant at `benchmark/results/dark/fig21_threat_model.png`</sub>

---

## 5. Methodology

### 5.1 Data

| property | value |
|---|---|
| dataset | VeReMi NextGen (Hermann et al., IEEE VNC 2026) |
| scenarios | urban_2AM, urban_7AM, highway_2AM, highway_7AM |
| on-disk form | flattened Parquet, ~15 GB, mounted READ-ONLY |
| training split | Train / Validation / Test, as published |
| runtime split | **Test** — the split the IDS did NOT train on |
| runtime scenario | **highway_7** |
| generation | **real recorded senders are REPLAYED**, never synthesised |

**Two data rules that are not optional.** `REPLAY_SPLIT` must never be `Train` — that would demonstrate detection on memorised data. And the runtime scenario is pinned to one map: a fleet spanning four maps 2-3 km apart has almost no senders in mutual range, and an earlier configuration drift did exactly that silently.

### 5.2 Training

| split | messages | malicious rate |
|---|---|---|
| Train | 4,496,798 | 0.1925 |
| Validation | 4,152,505 | 0.1807 |
| Test | 4,600,344 | 0.1779 |

Stage 1 is a LightGBM binary classifier with a threshold calibrated on the validation split. Stage 2 is a PyTorch temporal convolutional network over a 15-message window, trained on gated traffic only. A third, non-windowed relational classifier names `trafficCongestionSybil` offline, because that attack is structurally unwindowable — every phantom identity sends roughly one message.

### 5.3 The runtime harness

| setting | value | why it matters |
|---|---|---|
| duration | 600 s per cell | fixed, so cells are comparable |
| CPU | cpus 1.0 per container | a bandwidth limit, not a core mask — see §11.7 and Figure 19 |
| Stage 1 point | **0.995** | not the artifact's calibrated value |
| channel model | OFF | its range component gates on the CLAIMED position, so it suppresses position falsification — never enable it for a detection measurement |
| attack classes | 4 pinned | an FL claim needs 3+, or replay buffers converge and Krum ties |
| poison strength | 1.0 | s=1.0 reproduces every pre-magnitude-axis result exactly |

### 5.4 The configuration surface

**90 settings, declared once**, in `common/runtime_config.py`. `.env` is the single file an operator edits; compose is passthrough-only; no Dockerfile bakes a tunable. A test asserts that the registry default, the compose default and the Python call-site default are equal.

**This exists because of twelve recorded instances of one failure mode:** a setting present in two places, where the wrong copy silently wins. Three of those instances blocked a sweep. A thirteenth variant — the copy that was *missing entirely* — appears in T35.

### 5.5 The experiment register

## T38 — The experiment register  [M]

**Configuration is part of the result.** A cell run under different
settings is a different experiment, not a comparable row — which is why
`preflight_reproduce.py` compares a machine's settings against these
before a run starts.

| experiment | date | setup | scale | Stage 1 point | status |
|---|---|---|---|---|---|
| **Offline training (V1)** | 2026-08-04 | 4 scenarios, full VeReMi NextGen, held-out Test split | n = 4,600,344 Stage 1 test messages | Stage 1 threshold 0.9681 (calibrated) | the deployed model |
| **Penetration x fleet sweep** | 2026-08-14 | highway_7 / Test, 600 s per cell, cpus 1.0, channel model OFF, 4 pinned attack classes | 6 cells, 156,763 verdicts | 0.9950 | CURRENT — supersedes FINDINGS 18.3-18.6 |
| **Byzantine detection-margin curve** | 2026-08-14 | one cell (fleet 10, 25% penetration) swept across attack MAGNITUDE 1.0 / 0.3 / 0.1 / 0.037 / 0.01 | 3,516 scored Krum rounds | 0.9950 | CURRENT — the strongest FL result |
| **Majority Byzantine** | 2026-08-14 | 9 attackers + 1 benign, two cells at KRUM_F=9 and KRUM_F=1 | 186 rounds in the runnable cell | 0.9950 | CURRENT — quote the geometry, never the tolerance |
| **Coordinated FL poisoning** | 2026-08-14 | 9 coordinated attackers + 1 benign, collapse ON and OFF | 538 rounds across both cells | 0.9950 | CURRENT — a denial of service, not model corruption |
| **Multi-identity Sybil** | 2026-08-14 | 5 vehicles + 2 attackers, 300 phantom identities, 600 s | 1,209 verdicts, 162 phantoms flagged | 0.9950 | CURRENT — detection works, consequence does not |
| **Post-fix smoke run** | 2026-08-15 | 8 vehicles + 2 attackers, 600 s, ATTACK_MODE=random (6 classes, NOT the sweep's pinned 4) | 5,250 verdicts, 590 Krum rounds | 0.9950 | a BUILD CHECK, not a result — its verdict count and naming must not be compared with the sweep |
| **Continual-training baseline (WSL)** | 2026-08-18 | 4 vehicles + 1 attacker, 45 min, continual training ON, 9 classes | 1,114 Krum rounds, 5,424 verdicts | 0.9950 | the run that EXPOSED the output-space collapse — its naming figures are the degraded column, never a result |
| **Frozen control** | 2026-08-19 | identical fleet and host, CONTINUAL_TRAINING_ENABLED=0, 75 min, 13 classes | 4,954 rounds, 10,016 verdicts, 0 FP | 0.9950 | ISOLATES the cause. Longer on every axis than the baseline, so time, message volume and replay laps are ruled out. Its FL metrics carry NO robustness information (4,954/4,954 degenerate by construction) |
| **Anchor validation (final_anchor_001)** | 2026-08-19 | Harsha-3, 20 clients (15 benign + 5 attackers), KRUM_F=5, 10 pinned classes, 2 h, rehearsal anchor ON | 1,283 rounds, 354,605 verdicts, 6 FP | 0.9950 | CURRENT — all 9 pre-registered criteria met; 10.75 effective output labels against a 3.9-5.4 ceiling |
| **Anchor reproduction (dash_v1)** | 2026-08-19 | 15 benign + 5 attackers, 900 s, ATTACK_MODE=random (12 classes, a mix nobody chose in advance) | 164 rounds, 30,512 verdicts, 0 FP | 0.9950 | corroboration at one eighth the length — does NOT supersede the validating run and is not an improvement on it |
| **Detector-rule validation (det_v1 / det_v2)** | 2026-08-19 | 20 clients / 5 attackers, FL_ATTACK_RULE=median_mad, plus a clean-fleet cell that is structurally inconclusive | 150 rounds diffed against the recomputed rule | 0.9950 | conformance, not a result: 100% poisoner recall, 0.13% single-round false-flag rate against an offline 0.54% |

**The two operating points, once more, because it is the single easiest
mistake to make with this table:** everything offline is at **0.9681**
(Stage 1's calibrated threshold, chosen on validation); everything at
runtime is at **0.9950**. They are two operating points on one model.

**The post-fix build check, in full** — it is evidence that the shipped
build runs clean, and nothing more:

|  |  |
|---|---|
| fleet / duration | 8 vehicles + 2 attackers, 600 s |
| verdicts | 5,250 at precision 1.0000 |
| false positives | **0** |
| replay discards / LRU evictions | 0 / 0 |
| Stage 2 train-mode errors / tracebacks | 0 / 0 |
| crypto cycle | 16/16 |
| Krum | 583/590 valid |
| FL attack detector | named BOTH attackers as persistent poisoners |
| **caveat** | **ATTACK_MODE=random (6 classes), not the sweep's pinned 4 — so this is NOT the FINDINGS 20.1 cell and its verdict count and naming must not be compared to it** |

---

## 6. Offline detection results

All figures in this section are at Stage 1's calibrated threshold, on the held-out Test split.

## T15 — The cascade decomposed, and where the error budget goes  [M]

Read from `model/stage1_metrics_*.json` and `model/combined_pipeline_
metrics_*.json` — the SHIPPED artifacts, not a log.

| split | n | malicious rate | accuracy | precision | recall | F1 | ROC AUC |
|---|---|---|---|---|---|---|---|
| Train | 4,496,798 | 0.1925 | 0.9651 | 0.9994 | 0.8190 | 0.9003 | 0.9965 |
| Validation | 4,152,505 | 0.1807 | 0.9583 | 0.9628 | 0.8000 | 0.8739 | 0.9605 |
| Test | 4,600,344 | 0.1779 | 0.9437 | 0.9551 | 0.7172 | 0.8192 | 0.9283 |

Operating point: the calibrated threshold **0.9681**, chosen on validation.

**Stage 1 confusion on Test — this is the hard ceiling on everything downstream:**

|  | predicted benign | predicted malicious |
|---|---|---|
| **actual benign** | 3,754,320 | 27,599 (false positives) |
| **actual malicious** | **231,461 (missed)** | 586,964 |

**231,461 attacks pass the gate unflagged.** Stage 2 never sees them, so
no amount of naming accuracy can recover them, and every combined
per-class recall in T16 is bounded by this.

**The train -> test drop is the honest part of this table.** Recall falls
0.8190 -> 0.7172 and AUC 0.9965 -> 0.9283. The Test
split is held out and never trained on; report the Test column only.

| stage | accuracy | macro F1 | weighted F1 | what it decides |
|---|---|---|---|---|
| Stage 1 (LightGBM) | 0.9437 | — | F1 0.8192 | benign vs malicious, 2-way |
| Stage 2 (TCN) | 0.9219 | 0.8967 | 0.9214 | which attack, 14-way, on gated traffic only |
| **Combined** | **0.9563** | **0.7782** | **0.9458** | 16-way — fails if EITHER stage fails |

**Stage 2 in isolation is the strong stage** (macro F1 0.8967, zero collapsed classes). The combined
macro is far lower because Stage 1's recall gates it. Naming is not the
bottleneck; detection is.

![Figure 4](benchmark/results/fig3_threshold_operating_point.png)

**Figure 4** — Stage 1 separation and the precision/recall trade-off the operating point is chosen from.

<sub>`benchmark/results/fig3_threshold_operating_point.png` · dark variant at `benchmark/results/dark/fig3_threshold_operating_point.png`</sub>

## T16 — Full per-class results, deployed model (V1)  [M]

Combined pipeline, held-out Test split, threshold 0.9681. Precision,
recall and F1 are the COMBINED figures — a class fails here if Stage 1
misses it or Stage 2 misnames it.

| class | family | support | precision | recall | F1 |
|---|---|---|---|---|---|
| `dosAttack` | DoS_Sybil | 20,859 | 1.000 | 0.999 | **0.999** |
| `randomPositionOffset` | PositionFalsification | 7,891 | 0.999 | 0.999 | **0.999** |
| `reversedHeading` | HeadingFalsification | 6,121 | 0.999 | 0.993 | **0.996** |
| `randomSpeedOffset` | SpeedFalsification | 8,541 | 0.999 | 0.975 | **0.987** |
| `Benign` | Benign | 578,792 | 0.958 | 0.995 | **0.976** |
| `zeroSpeedReport` | SpeedFalsification | 6,217 | 0.945 | 0.968 | **0.957** |
| `accelerationMultiplication` | SpeedFalsification | 3,021 | 0.978 | 0.808 | **0.885** |
| `feignedBraking` | SpeedFalsification | 2,459 | 0.935 | 0.832 | **0.881** |
| `constantSpeedOffset` | SpeedFalsification | 7,675 | 0.917 | 0.835 | **0.874** |
| `dataReplay` | ReplayTiming | 7,850 | 0.960 | 0.792 | **0.868** |
| `suddenStop` | SpeedFalsification | 4,556 | 0.815 | 0.882 | **0.847** |
| `constantPositionOffset` | PositionFalsification | 7,865 | 0.916 | 0.726 | **0.810** |
| `trafficCongestionSybil` | DoS_Sybil | 8,000 | 0.964 | 0.462 | **0.624** |
| `suddenConstantSpeed` | SpeedFalsification | 1,113 | 0.749 | 0.468 | **0.576** |
| `positionMirroring` | PositionFalsification | 8,046 | 0.597 | 0.100 | **0.172** |
| `timeDelayAttack` | ReplayTiming | 7,894 | 0.001 | 0.000 | **0.000** |

**Read the recall column, not the precision column.** Precision is high
almost everywhere; the failures are recall failures, and they are
Stage 1's:

| class | F1 | what is actually wrong |
|---|---|---|
| `timeDelayAttack` | 0.000 | **total failure.** Stage 1 recall is effectively zero — the attack is a timing shift and the model cannot see it. CaTch is near-blind to it too (mean F1 0.068), which is corroboration, not an excuse. |
| `positionMirroring` | 0.172 | recall 0.100. Confused with `reversedHeading`, which is a DIFFERENT family, so family-level reporting does not rescue it either (T21). |
| `suddenConstantSpeed` | 0.576 | recall 0.468, and 0.0% exact naming at runtime against 90.4% family — the model sees *speed falsification* confidently and picks the wrong sibling. |
| `trafficCongestionSybil` | 0.624 | named OFFLINE by the section-8b relational classifier. Stage 2 cannot name it at all — every phantom sends ~1 message. |

**Six classes are at F1 >= 0.95** (`dosAttack`, `randomPositionOffset`,
`reversedHeading`, `randomSpeedOffset`, `zeroSpeedReport`, `Benign`),
which is what drags weighted F1 to 0.9458 while macro sits at 0.7782.
**Always print both.**

![Figure 5](benchmark/results/fig5_f1_vs_support.png)

**Figure 5** — why macro F1 and weighted F1 disagree — the two failing classes are LARGE, so a support-weighted average hides them. The 16.8 pp gap between the two lines is entirely `timeDelayAttack` and `positionMirroring`.

<sub>`benchmark/results/fig5_f1_vs_support.png` · dark variant at `benchmark/results/dark/fig5_f1_vs_support.png`</sub>

![Figure 6](benchmark/results/fig10_confusion_matrix.png)

**Figure 6** — the full 16-way confusion matrix, row-normalised. The `Benign` column is the Stage 1 miss channel.

<sub>`benchmark/results/fig10_confusion_matrix.png` · dark variant at `benchmark/results/dark/fig10_confusion_matrix.png`</sub>

## T19 — Where the errors actually go  [M]

| true class | predicted as | n | % of the true class | what kind of error |
|---|---|---|---|---|
| `timeDelayAttack` | `Benign` | 7,869 | 99.7% | **Stage 1 MISS** |
| `positionMirroring` | `Benign` | 7,031 | 87.4% | **Stage 1 MISS** |
| `trafficCongestionSybil` | `Benign` | 4,305 | 53.8% | **Stage 1 MISS** |
| `constantPositionOffset` | `Benign` | 2,100 | 26.7% | **Stage 1 MISS** |
| `dataReplay` | `Benign` | 1,584 | 20.2% | **Stage 1 MISS** |
| `constantSpeedOffset` | `Benign` | 1,189 | 15.5% | **Stage 1 MISS** |
| `Benign` | `suddenStop` | 860 | 0.1% | false positive |
| `accelerationMultiplication` | `Benign` | 569 | 18.8% | **Stage 1 MISS** |
| `Benign` | `constantSpeedOffset` | 519 | 0.1% | false positive |
| `Benign` | `constantPositionOffset` | 423 | 0.1% | false positive |
| `suddenStop` | `timeDelayAttack` | 416 | 9.1% | **Stage 2 — CROSSES a family** |
| `feignedBraking` | `Benign` | 400 | 16.3% | **Stage 1 MISS** |
| `Benign` | `positionMirroring` | 364 | 0.1% | false positive |
| `suddenConstantSpeed` | `zeroSpeedReport` | 335 | 30.1% | Stage 2 sibling — same family |
| `suddenConstantSpeed` | `Benign` | 240 | 21.6% | **Stage 1 MISS** |

**The error budget, split by kind** — this is the table's whole point:

| kind of error | n | share of all errors |
|---|---|---|
| **attack -> `Benign`** (Stage 1 missed it) | 25,553 | **85.2%** |
| `Benign` -> attack (false positive) | 2,891 | 9.6% |
| attack -> wrong attack (Stage 2 misnamed it) | 1,550 | 5.2% |

**85% of all errors are Stage 1 misses; only 5%
are Stage 2 misnamings.** That single ratio is the argument for where
any further work would go — the naming stage is not the bottleneck and
improving it cannot move the headline. Same fact as T15's missed-attack
count, resolved per class.

**The largest misnaming that crosses a family boundary is
`suddenStop` -> `timeDelayAttack` at 416.** Cross-family misnamings are the ones
family-level reporting (T21) cannot absorb, which is why T18's macro
gain is smaller than the raw sibling-confusion mass suggests.

![Figure 7](benchmark/results/fig9_error_budget.png)

**Figure 7** — the error budget split by kind, and which classes Stage 1 misses.

<sub>`benchmark/results/fig9_error_budget.png` · dark variant at `benchmark/results/dark/fig9_error_budget.png`</sub>

## T18 — The five-family collapse  [M]

> **[X] THIS IS NOT AN FL-TP COMPARISON.** FL-TP's five attacks are all
> position falsification on the original VeReMi — ONE family under this
> grouping. The families are OURS (H.37/H.38). Never present a number
> from this table as an FL-TP result.

Computed by re-indexing the SHIPPED 16x16 confusion matrix — pure
re-aggregation of real counts, no reweighting and no estimation.

| family | support | precision | recall | F1 |
|---|---|---|---|---|
| **Benign** | 578,792 | 0.958 | 0.995 | **0.976** |
| **SpeedFalsification** | 33,582 | 0.948 | 0.903 | **0.925** |
| **PositionFalsification** | 23,802 | 0.939 | 0.610 | **0.739** |
| **ReplayTiming** | 15,744 | 0.862 | 0.395 | **0.542** |
| **DoS_Sybil** | 28,859 | 0.994 | 0.850 | **0.916** |
| **HeadingFalsification** | 6,121 | 0.999 | 0.993 | **0.996** |

**Collapsed accuracy 0.9573 | macro F1 0.8491 | weighted F1 0.9530**, against the 16-way 0.9563 / 0.7782 / 0.9458.

**Macro F1 rises 0.778 -> 0.849 and accuracy barely moves.** That gap is
the whole content of the table: most of the 16-way macro penalty is
confusion BETWEEN SIBLINGS INSIDE A FAMILY, which a coarser partition
absorbs. It is a reporting layer, never a model output — the deployed
model still predicts 16 classes.

---

## 7. Comparison against the state of the art

## T2 — Per-attack F1 vs CaTch  [M] vs [P]

> Read against **Table II** of Hermann et al., VeReMi NextGen: A Dataset for Evaluating Misbehavior Detection Systems in VANETs, IEEE VNC 2026

THE like-for-like: same dataset, same 15 attacks, same Test split, and
CaTch is the dataset authors' own reference MDS with thresholds optimised
PER SCENARIO (ours is one global operating point).

**Their F1 is BINARY detection of that attack vs benign. Ours must also
NAME the attack among 15, and our combined metric fails if EITHER stage
fails.** Ours is the harder task, so a favourable comparison is
conservative — state this every time.

| attack | CaTch mean F1 | ours (V1) | delta |  |
|---|---|---|---|---|
| `feignedBraking` | 0.045 | 0.881 | +83.6 pp | **better** |
| `timeDelayAttack` | 0.068 | 0.000 | -6.8 pp | worse |
| `accelerationMultiplication` | 0.077 | 0.885 | +80.8 pp | **better** |
| `suddenStop` | 0.098 | 0.847 | +74.9 pp | **better** |
| `positionMirroring` | 0.145 | 0.172 | +2.7 pp | **better** |
| `trafficCongestionSybil` | 0.253 | 0.624 | +37.1 pp | **better** |
| `dataReplay` | 0.320 | 0.868 | +54.8 pp | **better** |
| `dosAttack` | 0.323 | 0.999 | +67.7 pp | **better** |
| `suddenConstantSpeed` | 0.330 | 0.576 | +24.6 pp | **better** |
| `constantSpeedOffset` | 0.508 | 0.874 | +36.6 pp | **better** |
| `reversedHeading` | 0.565 | 0.996 | +43.1 pp | **better** |
| `constantPositionOffset` | 0.667 | 0.810 | +14.3 pp | **better** |
| `randomSpeedOffset` | 0.748 | 0.987 | +23.9 pp | **better** |
| `zeroSpeedReport` | 0.790 | 0.957 | +16.7 pp | **better** |
| `randomPositionOffset` | 0.902 | 0.999 | +9.7 pp | **better** |
| **mean** | **0.389** | **0.765** | **+37.6 pp** |  |

**Better on 14 of 15 shared attacks.** Excluding
`trafficCongestionSybil` — defensible, since Stage 2 does not name it and
the section-8b relational classifier does — gives 13 of 14 at mean 0.775.
Quote ONE form and say which.

**The one loss is `timeDelayAttack` (0.000 vs 0.068)** — a Stage 1 recall
failure, not a naming failure. CaTch is also near-blind to it.

![Figure 8](benchmark/results/fig6_catch_per_class.png)

**Figure 8** — per-attack F1 against CaTch's mean over four scenarios.

<sub>`benchmark/results/fig6_catch_per_class.png` · dark variant at `benchmark/results/dark/fig6_catch_per_class.png`</sub>

## T30 — CaTch per scenario, not just the mean  [P] vs [M]

> Read against **Table II** of the NextGen paper. T2 compares against
> CaTch's mean over four scenarios; this resolves it.

**Why this table matters more than it looks.** CaTch's thresholds were
optimised PER SCENARIO by the dataset authors. Ours is ONE global
operating point across all four. The `highway_7AM` column is the fair
one to look at hardest, because that is the scenario every runtime
number in this project runs on.

| attack | urban_2AM | urban_7AM | highway_2AM | highway_7AM | their BEST scenario | ours (one global point) | vs their best |
|---|---|---|---|---|---|---|---|
| `feignedBraking` | 0.03 | 0.03 | 0.07 | 0.05 | 0.07 | **0.881** | **better** |
| `timeDelayAttack` | 0.06 | 0.02 | 0.13 | 0.06 | 0.13 | **0.000** | worse |
| `accelerationMultiplication` | 0.05 | 0.06 | 0.12 | 0.08 | 0.12 | **0.885** | **better** |
| `suddenStop` | 0.03 | 0.02 | 0.18 | 0.16 | 0.18 | **0.847** | **better** |
| `positionMirroring` | 0.19 | 0.11 | 0.19 | 0.09 | 0.19 | **0.172** | worse |
| `trafficCongestionSybil` | 0.26 | 0.14 | 0.37 | 0.24 | 0.37 | **0.624** | **better** |
| `dataReplay` | 0.27 | 0.34 | 0.28 | 0.39 | 0.39 | **0.868** | **better** |
| `dosAttack` | 0.35 | 0.21 | 0.50 | 0.23 | 0.50 | **0.999** | **better** |
| `suddenConstantSpeed` | 0.28 | 0.42 | 0.30 | 0.32 | 0.42 | **0.576** | **better** |
| `constantSpeedOffset` | 0.64 | 0.46 | 0.55 | 0.38 | 0.64 | **0.874** | **better** |
| `reversedHeading` | 0.59 | 0.58 | 0.51 | 0.58 | 0.59 | **0.996** | **better** |
| `constantPositionOffset` | 0.85 | 0.56 | 0.65 | 0.61 | 0.85 | **0.810** | worse |
| `randomSpeedOffset` | 0.81 | 0.77 | 0.67 | 0.74 | 0.81 | **0.987** | **better** |
| `zeroSpeedReport` | 0.91 | 0.85 | 0.77 | 0.63 | 0.91 | **0.957** | **better** |
| `randomPositionOffset` | 0.94 | 0.96 | 0.79 | 0.92 | 0.96 | **0.999** | **better** |

**Against their BEST scenario per attack — the most hostile framing
available — we are still better on 12 of 15.** That is the version to quote if a reviewer
objects that comparing against a mean flatters us.

**Their scenario spread is itself a finding.** `constantPositionOffset`
runs 0.56-0.85 across scenarios and `suddenStop` 0.02-0.18 — a
threshold-based MDS is strongly scenario-dependent, which is precisely
the fragility a learned detector at one global operating point avoids.

![Figure 9](benchmark/results/fig11_catch_scenario_spread.png)

**Figure 9** — CaTch's per-scenario RANGE against our single global operating point. The hostile framing, pre-empted.

<sub>`benchmark/results/fig11_catch_scenario_spread.png` · dark variant at `benchmark/results/dark/fig11_catch_scenario_spread.png`</sub>

## T28 — Stage 1 binary vs Roy et al.  [M] vs [P]

The only comparison where the TASKS match exactly: binary malicious-vs-
benign. Our 16-way figure must never be placed against it.

| metric | ours (Stage 1) [M] | theirs, BALANCED [P] | delta | theirs, NATURAL [P] | delta |
|---|---|---|---|---|---|
| accuracy | **0.9437** | 0.887 | +5.67 pp | 0.734 | +20.97 pp |
| precision | **0.9551** | 0.871 | +8.41 pp | 0.682 | +27.31 pp |
| recall | **0.7172** | 0.903 | -18.58 pp | 0.716 | +0.12 pp |
| f1 | **0.8192** | 0.887 | -6.78 pp | 0.698 | +12.12 pp |

**Two of their columns, and the choice matters more than the result.**
Their headline 0.887 is on a set downsampled so every category matches
the smallest. On the ORIGINAL class distribution the same model gets
0.734. **Our figures are natural-distribution**, so the like-for-like is
their 0.734 column — and neither should be quoted without saying which.

**Against the balanced column the result is MIXED, and the recall
regression must travel with the accuracy gain:**

- accuracy **+5.67 pp**, precision **+8.41 pp**
- recall **-18.58 pp**, F1 **-6.78 pp**

**Never quote the accuracy gain without the recall loss.**
`benchmark_ids.py` enforces this structurally.

**And state what their paper is.** It is a Data-in-Brief DATA ARTICLE:
the Random Forest is an illustrative baseline for a preprocessing
framework, on the ORIGINAL VeReMi, not a competitive detector. Beating
it is not a strong claim, and losing recall to it is a real one.

## T42 — vs VeMisNet, and why the 99.81% is not a target  [M] vs [P]

|  | VeMisNet [P] | this work [M] |
|---|---|---|
| dataset | VeReMi Extension (SMOTE applied POST-split) | VeReMi NextGen, natural distribution, no resampling |
| task | multi-class (20 attack categories) | 16-way (Benign + 15 attacks) |
| best model | BiLSTM | LightGBM gate + TCN cascade |
| accuracy | 0.9981 | 0.9563 |
| F1 | 0.9981 | weighted 0.9458 / macro **0.7782** |
| missed-attack rate | 0.0019 | not directly comparable — see Stage 1 recall in T15 |
| **per-message inference** | **41.76 ms** | **1.6-1.7 ms** Stage 2 under a 1-core quota |
| samples | 500,000 | 4,600,344 Stage 1 Test messages |
| runs as a system | no — offline | yes — Docker containers over Redis |

**[X] THE ACCURACY ROW MUST NOT BE READ AS A GAP.** Three reasons, and
the first is decisive:

1. **Different dataset, and the difficulty difference is MEASURED, not
   argued.** The NextGen authors ran the same detector on both (T3):
   `suddenStop` drops F1 **0.69 -> 0.02** and `constantPositionOffset`
   **0.90 -> 0.56** going from Extension to NextGen. We do not have to
   claim the gap is unfair; its authors quantified it.
2. **SMOTE applied AFTER the train/test split** puts synthesised
   neighbours of test-set points into training.
3. **They report only weighted-style aggregates.** Our macro F1 is
   0.7782 against a weighted 0.9458 — the same model, and the
   honest number is the lower one.

**The one row that IS worth citing is the latency.** VeMisNet's 41.76 ms
per message is the ONLY published per-message inference cost among all
six reference papers, which makes it the only external anchor for our
measured 1.6-1.7 ms. Different hardware, different task: cite it as
**feasibility context, never as a speed win**.

## T41 — vs Gurjar et al., the closest federated-VANET work  [M] vs [P]

> **No numeric table is transcribed from this paper ON PURPOSE.** Their
> results are reported as FIGURES (Figs. 11-16), so any per-metric value
> would be read off a chart — an estimate dressed as a published number.
> What is citable is the DESIGN and the qualitative finding, both stated
> in their text.

| dimension | Gurjar et al. 2025 [P] | this work [M] |
|---|---|---|
| dataset | VeReMi Extension | VeReMi **NextGen** — harder, and the authors measure by how much (T3) |
| framework | Flower | Flower — **the same** |
| aggregations compared | FedAvg, FedProx, FedYogi | Krum + FedProx |
| their own preference | **FedProx** | FedProx — **independently the same choice** |
| what a client IS | RSU / geographic cluster | **one vehicle**, in its own container |
| client counts | 1, 3, 5, 8, 10 | 10 and 20 vehicles |
| models | RNN, LSTM, BiLSTM, RNN-LSTM, RNN-BiLSTM | TCN (Stage 2 only; Stage 1 is frozen — a tree ensemble has no weight vector to aggregate) |
| **adversarial clients** | **NONE** | **yes — real poisoning containers** |
| **Byzantine-robust aggregation** | **NONE** | **Krum, swept across magnitude, penetration and coordination** |
| execution | simulation | Docker containers over Redis pub/sub |

**Two rows carry the whole comparison.** They have no adversarial client
and no Byzantine-robust aggregator, so **there is no baseline to beat** —
state this as a GAP WE FILL, never as a comparison we win. And the
agreement on FedProx is worth reporting precisely because it is
independent: two groups, two datasets, same conclusion.

**The row that cuts the other way:** their client is an RSU or a
geographic cluster; ours is a single vehicle. Per-vehicle federation is
a harder statistical problem (less data per client, more heterogeneity),
so their client counts and ours are not interchangeable.

## T29 — The penetration x fleet protocol, side by side  [M] vs [P]

> **[X] THE METRICS ARE NOT COMPARABLE AND ARE NOT PLACED IN ONE
> COLUMN.** FL-TP is trajectory PREDICTION; its accuracy counts an
> attack-ID prediction correct within a threshold eta, treating attack
> IDs as ORDINAL, and eta is not recoverable from the paper. What is
> shared is the EXPERIMENTAL DESIGN: penetration 0.25/0.50/0.75 across
> fleet sizes.

| penetration | fleet | FL-TP robust acc [P] | FL-TP **FedAvg** acc [P] | ours — detection [M] | ours — Krum validity [M] |
|---|---|---|---|---|---|
| 0.25 | 4 | 0.974 | 0.946 | **not run** — their fleet-4 column has no counterpart | — |
| 0.25 | 10 | 0.978 | 0.931 | precision 1.0000 | 94.2% |
| 0.25 | 20 | 0.978 | 0.938 | precision 0.9990 | 93.8% |
| 0.50 | 4 | 0.959 | 0.871 | **not run** — their fleet-4 column has no counterpart | — |
| 0.50 | 10 | 0.977 | 0.160 | precision 0.9997 | 96.3% |
| 0.50 | 20 | 0.977 | 0.160 | precision 1.0000 | 88.3% |
| 0.75 | 4 | 0.963 | 0.170 | **not run** — their fleet-4 column has no counterpart | — |
| 0.75 | 10 | 0.973 | 0.190 | precision 1.0000 | below floor |
| 0.75 | 20 | 0.979 | 0.190 | precision 0.9998 | 91.8% |

**The comparable finding is the SHAPE, and it is a strong one.** Their
plain FedAvg baseline holds at 25% penetration and **collapses to
0.160-0.190 at 50% and 75%** — a total loss of the model — while their
robust aggregation holds near 0.97. Ours holds detection precision at
0.9990-1.0000 and Krum validity at 88.3-96.3% across the same range.
**Two different systems, two different tasks, one conclusion: naive
averaging fails past the halfway point and a robust rule does not.**

Qualitative corroboration. **Never place their number beside ours in a
single column, and never compute a delta between them.**

**Fleet 4 was not run by us**, so the protocol comparison covers six of
their nine cells and must not be presented as complete.

![Figure 10](benchmark/results/fig12_fltp_protocol.png)

**Figure 10** — the shared experimental protocol, in two panels that never share an axis.

<sub>`benchmark/results/fig12_fltp_protocol.png` · dark variant at `benchmark/results/dark/fig12_fltp_protocol.png`</sub>

## T32 — Every headline number, and exactly what it may be compared to

The table to keep open while writing. If a comparison is not on this
list, it has not been checked.

| our figure | value | compare against | verdict |
|---|---|---|---|
| per-attack mean F1 vs CaTch | 0.765 | CaTch 0.389, same dataset / split / attacks | **better on 14 of 15** — and OURS IS THE HARDER TASK (they detect binary, we must also name) |
| Stage 1 binary accuracy | 0.9437 | Roy et al. 0.887 balanced / 0.734 natural | **MIXED** — better accuracy and precision, **worse recall by 18.6 pp**. Never quote one without the other (T28) |
| combined 16-way accuracy | 0.9563 | VeMisNet 0.9981 (20-class) | **[X] DO NOT COMPARE** — VeReMi Extension, which the NextGen authors MEASURE as easier (T3), with SMOTE applied post-split |
| combined macro F1 | 0.7782 | — | no external counterpart. Report beside weighted (0.9458); the gap is the result |
| runtime precision | 0.9990-1.0000 | no published counterpart at this scale | report with the configuration and the FP structure (T22) |
| runtime recall | **not derivable** | — | structural (T36, LIM-RECALL). Use Stage 1's offline Test recall (0.7172) |
| poisoners selected | **0 / 3,516 rounds** | Gurjar has NO adversarial clients | a **gap filled**, not a comparison won |
| Byzantine at 50-75% penetration | holds | FL-TP's FedAvg collapses to 0.160-0.190 | same SHAPE on a different task — qualitative corroboration only |
| PQC key sizes | exact match | Rathweg et al. Table 1 | **exact to the byte** — this is what licenses any cross-hardware projection |
| PQC latency | measured on x86 | Rathweg et al. Fig. 1/2 on four targets | **[X] SCALE ONLY.** Different silicon class; we never ran on theirs |
| Stage 2 inference | 1.6-1.7 ms (1-core quota) | VeMisNet 41.76 ms/message | the ONLY published per-message cost among the six — feasibility context, **never a speed win** |

---

## 8. Runtime detection at fleet scale

## T6 — Runtime detection: penetration x fleet size  [M]

> Protocol read against **Table II** of FL-TP. **Their ACCURACY is not
> comparable** — trajectory prediction scored with an ordinal tolerance —
> so only the experimental DESIGN is shared (see T11).

Configuration, part of every number: `highway_7` / `Test`, 600 s per cell, cpus 1.0, Stage 1 point **0.995**, channel model OFF, 4 attack classes.

| cell | benign/atk | verdicts | FP | precision | exact naming | Krum validity |
|---|---|---|---|---|---|---|
| 10v 0.25p | 8/2 | 7,482 | 0 | 1.0000 | 0.969 | 533/566 (94.2%) |
| 10v 0.50p | 5/5 | 12,065 | 4 | 0.9997 | 0.965 | 465/483 (96.3%) |
| 10v 0.75p | 2/8 | 8,360 | 0 | 1.0000 | 0.969 | n/a — below Krum's client floor |
| 20v 0.25p | 15/5 | 38,927 | 40 | 0.9990 | 0.950 | 240/256 (93.8%) |
| 20v 0.50p | 10/10 | 51,869 | 0 | 1.0000 | 0.969 | 280/317 (88.3%) |
| 20v 0.75p | 5/15 | 38,060 | 8 | 0.9998 | 0.955 | 236/257 (91.8%) |

**156,763 verdicts, 52 false positives, zero replay discards.**

**RECALL IS NOT IN THIS TABLE AND CANNOT BE.** Vehicles log verdicts, not
a denominator of attacker messages received-but-not-flagged. Use Stage 1's
offline Test recall for the DEPLOYED model (0.7172) and say that is what it is.
Per-class detection RATE *is* derivable — see T20.

> **What this table does NOT establish.** Every cell ran continual
> training without the anchor, on four pinned classes, so its SUBTYPE
> NAMING carries no information about classifier health (T45). Detection,
> precision, the false-positive counts and every Krum figure here are
> untouched by that — none of them depend on the subtype label.

**10v/0.75p starts no FL rounds** — 10 clients against a floor of 12. That
is Krum's client floor working, NOT 0% validity.

![Figure 11](benchmark/results/fig8_penetration_grid.png)

**Figure 11** — detection and FL validity across the six cells.

<sub>`benchmark/results/fig8_penetration_grid.png` · dark variant at `benchmark/results/dark/fig8_penetration_grid.png`</sub>

## T20 — Runtime detection and naming, per class  [M]

Ranges span the six sweep cells. **Per-class detection RATE is
derivable** (the attacker's campaign log supplies the denominator);
aggregate runtime recall is not, and none is stated.

| class | detection rate | exact naming | family naming |
|---|---|---|---|
| `dosAttack` | 96.0%-98.2% | 90%-93% | same as exact |
| `randomPositionOffset` | 88.3%-91.9% | 86%-89% | 1.00 |
| `reversedHeading` | 82.8%-87.1% | 95%-99% | 0.95-0.99 |
| `zeroSpeedReport` | 69.6%-92.7% | 87%-91% | see FINDINGS 20.5 |

- **`randomPositionOffset`** — residual error is entirely INSIDE the position-falsification family
- **`zeroSpeedReport`** — ONE outlier cell at 10% exact (20v/0.25p) — unexplained, closed as open. Was 16.9% detection / 1% naming before the H.74 replay fix.

**Do not quote an aggregate detection rate without the class mix.** The
aggregate moves 23 pp on class mix alone, which is why every runtime
figure in this project carries its attack configuration.

> **The NAMING columns above have no headroom, and T45 says why.**
> These cells ran continual training with no anchor and a pinned FOUR-
> class mix, and such a run emits 3.9-5.4 effective output labels. A
> model collapsed onto exactly those four classes and one that
> discriminates all sixteen produce IDENTICAL output here, so the naming
> figures are consistent with either. **The detection-rate column is
> unaffected** — it does not depend on the subtype label. Read T48 for
> naming measured where the measurement could fail.

> **And add ~0.7 pp of ordering ambiguity to the detection rates** (T50):
> these logs predate H.114.2, so cross-container order inside any one
> second is an artefact of the capture rather than a measurement.

## T21 — Exact vs family-level naming, per class  [M]

Source: run2_v9, 6 vehicles + 1 attacker, threshold 0.995, docker-logs-run2_v9_6Vehicles_Calibrated995.csv. The SAME predictions scored two
ways, `unknown` excluded.

| class | n | exact | family | gain |
|---|---|---|---|---|
| `dosAttack` | 1,709 | 97.2% | **97.2%** | +0.0 pp |
| `feignedBraking` | 874 | 96.8% | **96.8%** | +0.0 pp |
| `dataReplay` | 967 | 96.7% | **96.7%** | +0.0 pp |
| `randomSpeedOffset` | 896 | 93.3% | **93.4%** | +0.1 pp |
| `accelerationMultiplication` | 1,394 | 83.1% | **86.2%** | +3.1 pp |
| `positionMirroring` | 57 | 3.5% | **7.0%** | +3.5 pp |
| `suddenConstantSpeed` | 918 | 0.0% | **90.4%** | +90.4 pp |
| **all** | **6,815** | **79.8%** | **92.7%** | **+12.9 pp** |

**`family >= exact` is arithmetic, not a result** — a coarser partition
cannot score lower. The reportable finding is the SIZE and the
CONCENTRATION of the gap: five of seven classes are unchanged, and the
entire +12.9 pp comes from `suddenConstantSpeed` at 0.0% exact / 90.4%
family. The model is confidently seeing *speed falsification* and
picking the wrong sibling — reporting only the subtype threw that away.

**`positionMirroring` is the honest counter-example**: 3.5% -> 7.0%
changes nothing, because it fails at Stage 1 and its confusion crosses
a family boundary (T19). Family reporting does not rescue a class the
detector genuinely cannot see.

**State the denominator.** Three defensible ones exist for this run:

| figure | denominator |
|---|---|
| **84.6%** | all 7,131 verdicts as analyse_sweep.py reports them, including 193 true positives falling outside a campaign window |
| **79.8%** | 6,815 attacker-sourced verdicts attributed to the campaign in flight — USE THIS ONE (shares its denominator with the family figure, so the two are comparable) |
| **78.0%** | a pre-H.33 pass that predates campaign attribution |

Do not mix them in one sentence.

## T22 — False positives, characterised  [M]

> **L10 is CLOSED as a characterised limitation.** This table is the
> reporting record, not an open investigation.

| quantity | value |
|---|---|
| rate, per vehicle-minute | 0.55-0.71 |
| rate, per minute (6-vehicle fleet) | 0.8-3.1 |
| configuration | threshold 0.9950, 6-vehicle fleet, a FIXED attack mix |
| sweep total | 52 FP in 156,763 verdicts |
| sweep precision | 0.9990-1.0000 |

**Quote the rate as a RANGE with its configuration, never as a single
number and never as a property of the model.** The same threshold gives:

| run | FP/min | why |
|---|---|---|
| `run1_v12` | 11.0 | a flooding-heavy attack mix — the same threshold |
| `run1_v10` | 0.05 | a different mix, same threshold |

A 220x spread on attack mix alone. That is the finding.

**Attribution** — LightGBM SHAP on the shipped booster, reported as
false-positive push minus correctly-classified-benign push:

| feature group | share of the upward push |
|---|---|
| physics consistency | 29.0% |
| timing (the three dt_sender features) | 13.0% |
| road geometry | 10.0% |
| absolute position (sender_pos_x/y) | 0.9% |
| pairing-dependent (relative_*) | 0.1% |

**The two smallest rows are the load-bearing ones.** They refuted the
replay-pairing hypothesis and the memorisation hypothesis (T33), and
cancelled a planned V2 retrain plus three harness rebuilds.

**Structure, which is what makes the consequence gate work:**

| property | measured |
|---|---|
| time-correlated | yes — the 40 FPs in 20v/0.25p arrived in two fleet-wide bursts, 26 at 09:24:45 and 14 at 09:26:10, across three senders |
| singleton per (receiver, sender) pair | yes, at EVERY horizon tested out to 600 s |
| per-receiver allocation reproducible | no — r = -0.104 across identical runs |
| timing dispersion vs per-receiver FP count | r = +0.967 / +0.764 |
| shared trigger | NOT IDENTIFIED — reported as unexplained, closed as open by standing decision (FINDINGS 20.5) |

Because they never repeat a pair, requiring two detections eliminates
**all 52 at zero true-positive cost** (307 TP, 0 FP). The shipped
setting of three is margin.

## T11 — The consequence gate, swept offline  [M]

Standard attack mix, all six sweep cells:
| `min_det` | TP | FP | precision |
|---|---|---|---|
| 1 | 307 | 52 | 0.8552 |
| 2 | 307 | 0 | 1.0000 |
| 3 | 307 | 0 | 1.0000 |

Multi-identity Sybil, events by `min_det` x window (threshold 0.9950; 
0.9900 gives an identical grid, which is why this is not a confidence 
problem):

| `min_det` | 10 s | 30 s | 60 s | 120 s | 300 s | 600 s |
|---|---|---|---|---|---|---|
| 1 | 729 | 729 | 729 | 729 | 729 | 729 |
| 2 | 0 | 0 | 0 | 0 | 347 | 355 |
| 3 | 0 | 0 | 0 | 0 | 0 | 125 |
| 5 | 0 | 0 | 0 | 0 | 0 | 0 |

**A cliff, not a gradient.** Every `min_det>=2` cell is exactly zero out
to two minutes.

**Sybil wants min_det=1 (or a 600 s window, the whole run). The standard attack mix needs min_det>=2 or blacklist precision collapses to 0.118-0.212 (FINDINGS 6.9). No single value of MIN_DET serves both — but see window_is_inert_on_standard_mix: the WINDOW axis is free, so (3, 600 s) is a real if partial mitigation (FINDINGS 23.10).**

Remedy, named and NOT implemented: An AGGREGATE signal keyed on something other than the sender id — rate of distinct NEW identities per receiver per unit time (H.48.3(4)) — running ALONGSIDE the per-sender gate, not replacing it.

### 8.6 Historical run record

**Every run below predates at least one fix that invalidates it for precision or false-positive claims** (T35 lists which, with the runs each voids). They are retained because the progression is the evidence that the fixes mattered, and because a reader encountering an older number elsewhere needs to be able to place it.

| run | config | verdicts | precision | note |
|---|---|---|---|---|
| 2 | 15m55s, threshold 0.9635 | 2,601 | 0.752 | pre-gate, pre-fix baseline |
| 3 | 4m49s, strict downgrade gate | 50 | 0.800 | **the gate broke detection** — Stage 2 share fell to 16% |
| 4 | 9m29s, constrained | 844 | 0.807 |  |
| 5 | 10m39s | 2,315 | 0.579 | **threshold change failed** |
| 6 | 12m36s, threshold 0.995 | 634 | **0.929** | the threshold result, predicted then validated |
| 7 | 9m04s, 4 vehicles, no FL | 403 | **0.985** |  |
| run1_v8 | V0, 6 vehicles | 2,342 | **0.9936** | 0.81 FP/min |
| run2_v8 | V0, 6 vehicles | 5,100 | **0.9933** | 1.42 FP/min |
| run3_v8 | V0, 6 vehicles | 4,937 | 0.9838 | 3.12 FP/min |
| run1_v9 | **V1**, threshold 0.9681 | 6,417 | 0.9355 | 9.77 FP/min — **a different operating point, not a regression** |
| run2_v9 | **V1**, threshold 0.995 | 7,131 | 0.9828 | 2.92 FP/min; the naming figures in T21 come from this run |

**The comparison that must not be made from this table:** `run1_v9` against the `_v8` runs. It ran at a different threshold, and the difference is the gate, not the model.

---

## 9. Federated learning under attack

**Three experiments, and they must be reported together.** Taken singly, the first reads as an unqualified success and the third as an unqualified failure; together they describe when a Byzantine-robust aggregation rule works and what stops it when it does not.

## T7 — Byzantine detection margin vs attack magnitude  [M]

One cell (fleet 10, 25% penetration) swept across attack magnitude — NOT
penetration and magnitude jointly.

| strength | poisoner min | ratio to s=1 | benign min | separation | poisoners selected |
|---|---|---|---|---|---|
| 1.0 | 161.665 | 1.00000 | 0.017 | 9,510x | **0 / 693** |
| 0.3 | 48.514 | 0.30009 | 0.040 | 1,213x | **0 / 700** |
| 0.1 | 16.168 | 0.10001 | 0.034 | 476x | **0 / 722** |
| 0.037 | 5.988 | 0.03704 | 0.027 | 222x | **0 / 737** |
| 0.01 | 1.622 | 0.01003 | 0.131 | 12x | **0 / 664** |

**0 poisoners selected across 3,516 scored rounds**, spanning two orders of
magnitude. The ratio column reproduces the nominal strength to five
significant figures — which is what an unsquared-L2 Krum score MUST do
under a linear interpolation, so it also validates the instrument.

**The predicted parity point of s~0.037 was WRONG.** It came from the
benign MAXIMUM, where the bands touch — but Krum selects ARGMIN, so a
poisoner must beat the benign MINIMUM. True parity is near s~0.0008.

![Figure 12](benchmark/results/fig7_strength_curve.png)

**Figure 12** — Krum's separation as attack magnitude falls, log-log. The point is the LINEARITY, which also validates the instrument.

<sub>`benchmark/results/fig7_strength_curve.png` · dark variant at `benchmark/results/dark/fig7_strength_curve.png`</sub>

## T8 — Majority Byzantine: 9 attackers, 1 benign  [M]

|  | KRUM_F=9 (honest) | KRUM_F=1 |
|---|---|---|
| client floor | 12 | 4 |
| rounds | 0 | 186 |
| valid | — | 186/186 |
| poisoners selected | — | **0** |
| distinct clients selected | — | 1 |
| outcome | no round ever started; global model untouched | the lone honest client selected in every round |

Scores: honest **189.2929** (189.059, 189.5905), lowest poisoner **255.8590** (255.4353, 256.1879).

**NEVER quote as "Krum tolerates 90% Byzantine."** Its guarantee needs
`f < (n-2)/2` = 4, and f is 9 — the guarantee is VOID here. It works for a
geometric reason: independent poisoners form a SHELL of radius d about the
honest update, mutually sqrt(2)*d apart, so with k = n-f-2 = 7 the honest
score is 7d against a poisoner's 9.4853d — ratio **1.3550 predicted / 1.3517 measured**. The honest client is the CENTRE of the attack cloud.

The claim to make is the sufficient condition: *uncoordinated poisoners
cannot displace a lone honest client, at any count.*

| IDS side | KRUM_F=9 | KRUM_F=1 |
|---|---|---|
| verdicts | 3,427 | 3,543 |
| attackers found | 9/9 | 9/9 |
| false positives | 0 | 0 |

![Figure 13](benchmark/results/fig22_krum_geometry.png)

**Figure 13** — why a lone honest client wins against nine poisoners — and why it is NOT the guarantee. Independent perturbations form a SHELL about the honest update rather than a cluster, leaving it the argmin: ratio 1.3550 predicted, 1.3517 measured.

<sub>`benchmark/results/fig22_krum_geometry.png` · dark variant at `benchmark/results/dark/fig22_krum_geometry.png`</sub>

## T9 — Coordinated poisoning: the case Krum actually loses  [M]

**Validity test — 10 submissions from 2 distinct vectors in EVERY round.**
Nine independent containers produced byte-identical 291,614-parameter
updates. Without this the cells would be uninterpretable: a coordination
attempt that silently failed looks exactly like a defence that worked.

|  | collapse ON (shipped) | collapse OFF (control) |
|---|---|---|
| rounds | 255 | 283 |
| outcome | all DEGENERATE | all TIED |
| poisoner score | — | **0.0000** |
| honest score | — | 189 |
| poisoners selected | **0** | **0** |
| checkpoints written | 0 | 0 |

**With the collapse OFF, `argmin` would have selected a poisoner in every
round** — nine at exactly 0.0000 against the honest client's 189. Krum's
scoring is comprehensively defeated; the tie gate refused instead.

**NEVER quote as "Krum defeated coordinated poisoning."** The claim is:
*coordinated poisoning is a DENIAL-OF-SERVICE against the FL channel, not
a model-corruption attack.* The model cannot be corrupted this way, and
learning can be stopped completely.

![Figure 14](benchmark/results/fig17_krum_separation.png)

**Figure 14** — honest versus poisoner scores in all three regimes, including the one Krum loses.

<sub>`benchmark/results/fig17_krum_separation.png` · dark variant at `benchmark/results/dark/fig17_krum_separation.png`</sub>

## T10 — Multi-identity Sybil: detection works, consequence does not  [M]

| metric | value |
|---|---|
| identities requested | 300 |
| available in the pool | 44,408 |
| messages per identity | 1.00 |
| verdicts | 1,209 |
| `stage1_only` / `unknown` | 1,205 (99.7%) |
| phantoms flagged | 162 |
| false positives | 4 |
| **gated detections** | **0** |
| **blacklists** | **0** |
| **crypto escalations** | **0** |

**`STAGE1_ONLY_CLASSES` is TRUE at runtime for the first time** — Stage 2
never named a phantom, because no phantom filled a 15-message window. That
is the correct result, not a failure.

**Then the consequence layer did nothing.** The H.47 gate accumulates per
`(receiver, sender)` pair and the phantom identity IS the sender key:

| verdicts on one (receiver, sender) pair | pairs |
|---|---|
| 1 | 374 |
| 2 | 230 |
| 3 | 125 |

125 pairs reached three verdicts; **0 did so inside the 10 s window** — they span 443-503 s, one per replay lap.

**Scope:** this reproduces the DETECTION-SIDE structure only. The phantoms
share one process, one keypair and one Redis connection, so PROVISIONING
— obtaining many valid credentials — is not modelled. **Never aggregate
Sybil across the single- and multi-identity modes.**

![Figure 15](benchmark/results/fig18_sybil_gate.png)

**Figure 15** — the consequence-gate cliff under multi-identity Sybil. Every `min_det >= 2` cell is exactly zero out to two minutes.

<sub>`benchmark/results/fig18_sybil_gate.png` · dark variant at `benchmark/results/dark/fig18_sybil_gate.png`</sub>

---

## 9b. What continual training does to Stage 2, and the fix

**This is the most consequential negative result in the project, and it bounds a figure reported four sections earlier.** Every runtime naming number in §8 was measured with local training ON and no anchor, on sessions of at most 566 aggregation rounds. A longer session shows what those sessions could not.

### 9b.1 The observation, and why the sweep could not see it

A single 1,114-round session degraded `accelerationMultiplication` to 0.4% exact naming while its FAMILY-level accuracy stayed at 93%: the verdicts were not lost, they were relabelled onto a sibling. Detection was untouched throughout — 5,424 verdicts, zero false positives, precision 1.0000, and Krum selected zero poisoners in 1,100 rounds.

The sweep never showed it because **drift is per SESSION**: its 3,516 rounds were six separate cells, the largest 566, `MODEL_DIR` is not a volume, and the checkpoint dies with the container. §8 is not wrong; its naming figures hold for sessions of that length and must not be extrapolated to a continuously running fleet.

## T46 — The frozen control: the cause is local weight updates  [M]

Same host, same fleet, one setting changed. **The frozen run is LONGER
on every axis** — wall clock, verdicts, rounds — which is what rules out
elapsed time, message volume and replay laps and leaves local weight
updates as the single removed factor.

|  | continual training ON | FROZEN |
|---|---|---|
| duration | 45 min | **75 min** |
| Krum rounds | 1,114 | **4,954** |
| verdicts | 5,424 | **10,016** |
| false positives | 0 | 0 |
| vehicle CPU | 95-98% | **8.7-10.7%** |
| Stage 2 inference | 18.4 ms | **6.0 ms** |

Local training was **~90% of the fleet's compute** for no measured
benefit — that is the CPU and latency rows, not an inference.

**Per-class exact / family naming** (completed campaigns only, 4
receivers). Three classes collapse and recover completely; six are
unaffected, which is what makes it a collapse of the output space rather
than a general degradation:

| class | continual ON (1,114 rounds) | FROZEN (4,954 rounds) |
|---|---|---|
| **accelerationMultiplication** | 0.4% / 93% | **97% / 97%** |
| **constantPositionOffset** | 0% / 0% | **97% / 97%** |
| **dataReplay** | 0% / 0% | **97% / 97%** |
| constantSpeedOffset | 91% / 100% | 92% / 100% |
| randomPositionOffset | 95% / 95% | 99% / 100% |
| randomSpeedOffset | 98% / 100% | 96% / 100% |
| feignedBraking | 93% / 100% | 94% / 100% |
| suddenConstantSpeed | 0% / 98% | 3% / 99% |
| **suddenStop** | 11% / 100% | **36% / 40%** |

Reached only by the frozen run's wider mix, so there is no column to
compare them against: `dosAttack` 94%/98%, `reversedHeading` 100%/100%, `zeroSpeedReport` 91%/95%, `trafficCongestionSybil` 0%/0%.

**With the trainer off, the deployed Stage 2 IS the shipped artifact** —
no checkpoint, 0 selections, no vehicle's weights ever moved — so the
frozen column is the first live measurement of the model T16's offline
confusion matrix describes.

> The frozen run's FL metrics carry NO Byzantine-robustness information: unchanged weights are byte-identical, duplicate collapse folds them to one vector, and 4,954/4,954 rounds are DEGENERATE by construction. It exists to hold Stage 2 still.

![Figure 16](benchmark/results/fig28_frozen_control.png)

**Figure 16** — the control run per class, with what training cost. Three classes collapse and six do not, which is what makes this a collapse of the OUTPUT SPACE rather than a general degradation.

<sub>`benchmark/results/fig28_frozen_control.png` · dark variant at `benchmark/results/dark/fig28_frozen_control.png`</sub>

### 9b.2 It is not drift, and there is no threshold

The first framing was wrong and is recorded as such (T34). Placing every verdict on the round axis shows no monotonic decay: the one class with three or more buckets reads 85, 100, 65, 100.

![Figure 17](benchmark/results/fig24_no_threshold.png)

**Figure 17** — naming against the number of aggregation rounds completed. Dots and not a line, because joining them would draw a trend the data does not contain.

<sub>`benchmark/results/fig24_no_threshold.png` · dark variant at `benchmark/results/dark/fig24_no_threshold.png`</sub>

## T45 — The output-space ceiling under continual training  [M]

**Effective output labels** is `exp(Shannon entropy)` of the subtype
labels a run actually emits: the number of labels the model behaves as
though it has. `ratio` normalises it against the same quantity over the
classes PRESENTED, because two runs with different attack mixes are not
otherwise comparable.

| run | Krum rounds | continual training | classes shown | effective labels | ratio |
|---|---|---|---|---|---|
| sweep 10v/0.25p | 566 | ON | 4 | 4.32 | 1.10 |
| sweep 10v/0.50p | 483 | ON | 4 | 4.49 | 1.12 |
| sweep 20v/0.25p | 256 | ON | 4 | 3.89 | 0.99 |
| sweep 20v/0.50p | 317 | ON | 4 | 4.33 | 1.09 |
| sweep 20v/0.75p | 257 | ON | 4 | 4.68 | 1.17 |
| sweep 10v/0.75p | 0 | **OFF** | 4 | **4.34** | 1.10 |
| WSL nocontinual | 494 | ON | 8 | 5.41 | 0.74 |
| WSL baseline | 1,114 | ON | 9 | 4.27 | 0.51 |
| WSL frozen | 4,954 | **OFF** | 13 | **11.27** | 0.98 |
| anchored (final_anchor_001) | 1,283 | ON + anchor | 10 | **10.75** | 1.11 |
| anchored (dash_v1, 15 min) | 164 | ON + anchor | 12 | **8.46** | 0.90 |

**Every run that trained without the anchor emits between 3.89 and
5.41 effective labels — whether it was shown 4 classes, 8 or 9.**
The one run that never trained emits 11.27 from 13. It is an ABSOLUTE
ceiling on the output space, not a proportional loss: the architecture
demonstrably supports far more than five labels when left alone.

**`sweep 10v/0.75p` never trained by accident, not by design** — 7
attackers against 3 benign is below Krum's floor, no round ever started,
and the trainer fires between rounds. It removes both local fine-tuning
and aggregation, so it does not separate them (FINDINGS 31.4).

**The consequence for T6 and T20.**

§20's 86-99% runtime naming does NOT demonstrate a healthy classifier. Those cells presented 4 attack classes, and a model collapsed onto exactly those 4 emits output identical to one that discriminates all 16 — the measurement has no headroom. Detection, precision, false-positive counts and every Krum result are untouched: none of them depend on the subtype label.

![Figure 18](benchmark/results/fig23_output_ceiling.png)

**Figure 18** — effective output labels across eleven captured runs. The band is an ABSOLUTE ceiling: the same 3.9-5.4 labels whether the run was shown 4 classes, 8 or 9.

<sub>`benchmark/results/fig23_output_ceiling.png` · dark variant at `benchmark/results/dark/fig23_output_ceiling.png`</sub>

### 9b.3 The mechanism

Stage 2's continual-training labels are **Stage 2's own predictions** — at runtime a vehicle has no ground truth. The shipped mitigation was a confidence gate at 0.9, and the gate is not a mitigation: it admits exactly the confident predictions, which are the ones a collapsing model is most confident about. It selects FOR the collapse it was meant to prevent.

### 9b.4 The fix, and a criterion fixed before the run

`model/stage2_anchor_*.npz` ships 896 ground-truth windows — 64 per class across all 14 windowable classes, drawn from the Train split and scaled with the shipped scaler — and the trainer mixes them into every batch, one per class before any class repeats. A buffer holding one class now trains on all fourteen.

## T47 — The rehearsal anchor, against a criterion fixed in advance  [M]

The thresholds were registered in FINDINGS 31.10 and stated as code in
`benchmark/anchor_criterion.py` **before** the validating run, so the
verdict could not be adjusted after seeing the numbers. That is the
failure mode behind two retracted claims in this work (T34).

|  |  |
|---|---|
| run | `final_anchor_001`, Harsha-3 (24 cores) |
| fleet | 20 clients (15 benign + 5 attackers), `KRUM_F=5` |
| classes presented | 10 pinned, over 2 h |
| **effective output labels** | **10.75** (ratio 1.11) |
| criterion | >= 8 labels when >= 8 classes are presented |
| verdicts / false positives | 354,605 / **6**, precision 1.0000 |
| blacklists | 176 at precision 1.0000 |
| replay discards / crypto | 0 / 135/135 symmetric |
| Krum | 1,283/1,283 valid, **0 poisoners selected** |
| separation | **18.5x** vs the worst benign, 36.0x vs the winner |

**All nine pre-registered criteria were met.** The one above is the
load-bearing one; the rest cover detection, precision, Krum validity and
the absence of replay discards, all of which the run also satisfied.

**Why the class count is itself a gate.** A run presenting 4 classes cannot answer the question: a model collapsed onto exactly those 4 and one that discriminates all 16 emit identical output (§31.8).

> Zero ties is a CONSEQUENCE of the anchor, not an independent result: continuous attack traffic means no vehicle abstains, so no two clients submit byte-identical updates (H.71/H.73).

**Corroborated on a mix nobody chose in advance** (FINDINGS 31.11a).
`dash_v1` ran 15 minutes at `ATTACK_MODE=random`:

|  | `final_anchor_001` | `dash_v1` |
|---|---|---|
| duration | 2 hours | **15 minutes** |
| classes presented | 10, pinned | **12, `random`** |
| effective labels | **10.75** | **8.46** |
| ratio | 1.11 | 0.90 |
| Krum rounds | 1,283, all valid | 164, all valid |
| verdicts / FP | 354,605 / 6 | 30,512 / **0** |

**This does not supersede the validating run** — shorter, 8x fewer rounds, different mix — the ratio difference against final_anchor_001 is a property of the MIXES, not of the model.

## T48 — Naming recovered, on the same ten classes  [M]

**Quote this comparison, never FINDINGS 31.10's 75.4%.** That figure is
mix-dependent: it came from the frozen run, which showed 13 classes
including three weak ones, and using it as a ceiling for a
differently-mixed run is exactly the error this table prevents.

| run | exact naming on the shared 10 classes |
|---|---|
| collapsed (continual training, no anchor) | 63.1% |
| **anchored** | **90.5%** |
| frozen — the real ceiling | **95.7%** |

The anchor recovers most of the gap, not all of it. Anchor labels come
from the artifact's own training data, so it RESTORES rather than
improves — it cannot lift a class the shipped model was never good at.

**The entire shortfall is ONE class.** Nine of ten land within ~2 pp of
frozen:

|  |  |
|---|---|
| class | `constantPositionOffset` |
| anchored / frozen | **53.3%** / 97.2% |
| where the verdicts go | 41% to `positionMirroring` |
| how much of the traffic that class is | 4.15% of all verdicts |
| mechanism | a model kept able to emit all 14 classes will sometimes emit one the traffic does not contain — designed behaviour with an undesired side effect |

**CLOSED as a characterised cost** (FINDINGS 31.12).
`CONTINUAL_ANCHOR_RATIO` is the registered knob and it will NOT be
swept: a 10-minute cell buys ~1.6 campaigns per class against a collapse
that needs ~150 rounds, the minimum viable cell is ~30 minutes, and a
better operating point is not guaranteed to exist. Reopen only for a
claim that depends on this class's subtype naming.

![Figure 19](benchmark/results/fig25_anchor_recovery.png)

**Figure 19** — the recovery on the shared ten classes, and the single class the entire shortfall lives in.

<sub>`benchmark/results/fig25_anchor_recovery.png` · dark variant at `benchmark/results/dark/fig25_anchor_recovery.png`</sub>

**What the anchor cannot do.** Its labels come from the artifact's own training data, so it RESTORES rather than improves: it cannot lift a class the shipped model was never good at, and `suddenStop` sits at 36% exact with the model completely frozen against an offline F1 of 0.847.

### 9b.5 The detector rule, swept and replaced

A separate subsystem NAMES persistent poisoners from the Krum scores. It was blind at and above 20% adversarial penetration, and the reason is arithmetic rather than tuning.

![Figure 20](benchmark/results/fig27_zscore_ceiling.png)

**Figure 20** — k identical outliers among n cannot exceed a z-score of sqrt((n-k)/k), because they set the mean and the deviation they are then measured against.

<sub>`benchmark/results/fig27_zscore_ceiling.png` · dark variant at `benchmark/results/dark/fig27_zscore_ceiling.png`</sub>

## T49 — Four detector rules, on 2,801 rounds already held  [M]

**Swept, not argued** (T33's standing lesson), over every archived run
that printed its Krum scores — a genuine 20%-90% penetration ladder,
plus the coordinated case, at zero cost and with no new run.

Recall alone would crown `rank top-f`. Stripping the poisoner scores and
re-running on the benign clients alone disqualified it, which is why
both columns are shown and neither is a summary of the other:

| rule | recall 20% / 25% | recall >=50% | false accusations, honest fleet | verdict |
|---|---|---|---|---|
| mean + 2*std (shipped) | 49% / 0% | 0% | 765 | blind at and above 20% penetration |
| mean + 1*std | 100% / 100% | 50% / 0% | 4,652 | buys recall by accusing benign clients six times more often |
| **median + 5*MAD** | 100% / 100% | 0% | **357** | ADOPTED — the only candidate that beats the shipped rule on BOTH axes |
| rank top-f | 100% / 100% | 100% | 11,461 | DISQUALIFIED: flags f clients every round by construction — a ranking, not a detector; its perfect column is an artefact of every archived run having exactly k=f attackers |

**It was a parameter problem with an exact bound.** k identical
outliers among n cannot exceed a z-score of `sqrt((n - k) / k)`, because
they set the mean and the deviation they are then measured against. For
n=20 and k=5 that is **1.7321**, and the measured
step sits between 1.72 and 1.74.
A threshold of 2.0 is therefore blind whenever
**k/n >= 20%** — and the only earlier run to exercise the detector sat
at exactly 20%, where the bound equals the threshold.

**Why the replacement is structural, not lucky:** the median and the MAD each have a 50% breakdown point, so a minority of any size cannot move them.

**Two cases nothing fixes**, recorded rather than left implied:

| case | what happens |
|---|---|
| **coordinated poisoning** | identical updates sit at pairwise distance 0 and score 0.0000 while the lone honest client scores 189, so the attackers are the LOW group and every high-outlier rule accuses the honest client — 283 false accusations in 283 rounds, for all four rules. The remedy is KRUM_COLLAPSE_DUPLICATES, which already refuses the round (§23). |
| **90% independent penetration** | poisoners score 256 against the honest client's 189, a margin of 1.35x, while the natural spread within one honest fleet is about 1.9x — the signal is smaller than the noise. |

**Krum is untouched throughout: it takes an argmin, not a z-score, and selected an honest client in 1,283 of 1,283 rounds. This subsystem NAMES poisoners and does nothing else.**

> **Detector metrics from before and after H.121 are NOT comparable.**
> `FL_ATTACK_RULE=mean_sigma` reproduces every run up to H.118 exactly,
> so the earlier series stays reproducible rather than being lost.

![Figure 21](benchmark/results/fig26_detector_rules.png)

**Figure 21** — four candidate rules on 2,801 archived rounds. Two panels and not two axes: recall is a percentage of poisoner-rounds, false accusations are a count of benign client-rounds.

<sub>`benchmark/results/fig26_detector_rules.png` · dark variant at `benchmark/results/dark/fig26_detector_rules.png`</sub>

**Krum is untouched throughout: it takes an argmin, not a z-score, and selected an honest client in 1,283 of 1,283 rounds. This subsystem NAMES poisoners and does nothing else.**

---

## 10. Post-quantum cryptography

## T12 — PQC parameter sizes  [M] vs [P]

> Read against **Table 1** of Rathweg et al.

| algorithm | classical bits | public key B | private key B | signature B [P] | our measured sig B [M] |
|---|---|---|---|---|---|
| FALCON-512 | 120 | 897 | 1281 | 666 | 658 |
| FALCON-1024 | 277 | 1793 | 2305 | 1280 | 1266 |
| ECDSA P-256 | 128 | 32 | 32 | 64 | 71 |

**Public and private key sizes match the paper to the byte.** The measured
SIGNATURE length differs slightly because FALCON signatures are
variable-length (compressed encoding) and ECDSA's DER encoding varies by
a byte or two — the paper quotes the nominal maximum. This is agreement,
not a discrepancy, and should be stated that way.

## T25 — Every primitive, measured  [M]

MEDIAN of 200 iterations after 3 warm-up calls, on `Harsha-3` (Linux-6.18.33.2-microsoft-standard-WSL2-x86_64-with-glibc2.39, x86_64), measured 2026-08-16T15:48:11Z. Real operations through the shipped
libraries. **Never mocked.**

**Primitives Rathweg et al. also publish** (so T13 can compare them):

| algorithm | keygen ms | sign / encap ms | verify / decap ms |
|---|---|---|---|
| ML-KEM-768 | 0.031 | 0.034 | 0.042 |
| ML-KEM-1024 | 0.044 | 0.048 | 0.059 |
| FALCON-512 | 8.232 | 2.522 | 0.024 |
| FALCON-1024 | 23.111 | 5.509 | 0.049 |

**All medians.** The mean is kept for the sustained-LOAD projections in
T26 and fig14, where total CPU time over N messages is N x the mean —
the two statistics answer different questions and both are correct for
the one they answer.

**Primitives they do NOT publish — this is our contribution.** These are
the whole of MODE_NORMAL, both payload ciphers, and the entire receive
path, so no projection onto their hardware is complete without them:

| primitive | median ms | where it is paid |
|---|---|---|
| ECDSA P-256 keygen | 0.0077 | identity, once per process |
| ECDSA P-256 sign | 0.0164 | MODE_NORMAL, per message (tx) |
| ECDSA P-256 verify | 0.0430 | MODE_NORMAL, per message (rx) |
| ECDH P-256 keygen | 0.0077 | both modes, per-message ephemeral |
| ECDH P-256 exchange | 0.0310 | **both modes, per message (rx)** |
| AES-256-GCM encrypt | 0.0004 | MODE_NORMAL cipher |
| AES-256-GCM decrypt | 0.0003 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 encrypt | 0.0019 | MODE_SECURE cipher |
| XChaCha20-Poly1305 decrypt | 0.0019 | MODE_SECURE cipher |

**Cost placement, verified in code rather than assumed:**

| cost | frequency |
|---|---|
| signature keygen | once per process (boot) |
| KEM encapsulate | PER MESSAGE (sender) — H.12 removed epoch caching |
| signature sign | PER MESSAGE (sender) |
| signature verify | PER MESSAGE (receiver) |
| KEM decapsulate | PER MESSAGE (receiver) |
| FALCON-512 beacon | once per epoch (10-15 s) — the only per-epoch work |

The row that matters is **KEM encapsulate: per message.** Phase 8b
cached it per 10-15 s epoch; H.12 removed that caching for per-message
forward secrecy. Charging encapsulation once per epoch UNDERSTATED the
sender's cost by roughly 50x at 10 Hz — a live example of why cost
placement is read from the code and not from the design document.

**Sizes, all measured:**

| algorithm | public key B | secret key B | ciphertext / sig B |
|---|---|---|---|
| ML-KEM-768 | 1184 | 2400 | 1088 |
| ML-KEM-1024 | 1568 | 3168 | 1568 |
| FALCON-512 | 897 | 1281 | 658 |
| FALCON-1024 | 1793 | 2305 | 1266 |
| ECDSA P-256 | — | — | 71 |

![Figure 22](benchmark/results/fig13_crypto_escalation.png)

**Figure 22** — what escalation costs, decomposed by primitive, with the wire-size consequence.

<sub>`benchmark/results/fig13_crypto_escalation.png` · dark variant at `benchmark/results/dark/fig13_crypto_escalation.png`</sub>

## T13 — PQC operation cost  [M] on x86 vs [P] on four targets

> Read against **Fig. 1 / Fig. 2** of Rathweg et al. Their values are DATA
> LABELS printed on the figures, not points read off a chart — which is
> why they may be quoted at all.

| algorithm | op | ours, MEDIAN [M] | RPi4 [P] | RPi2 [P] | Aurix MCU [P] |
|---|---|---|---|---|---|
| FALCON-512 | keygen | 8.232 | 46.46 | 238.28 | 8,504 |
| FALCON-512 | sign | 2.522 | 13.74 | 62.11 | 2,338 |
| FALCON-512 | verify | 0.024 | 0.16 | 0.92 | 27 |
| FALCON-1024 | keygen | 23.111 | 138.26 | 694.45 | 24,087 |
| FALCON-1024 | sign | 5.509 | 29.75 | 132.82 | 5,121 |
| FALCON-1024 | verify | 0.049 | 0.33 | 1.75 | 54 |

Ours: MEDIAN of 200 iterations after 3 warm-up calls, on `Harsha-3` (Linux-6.18.33.2-microsoft-standard-WSL2-x86_64-with-glibc2.39, x86_64), measured 2026-08-16T15:48:11Z.

**[X] WE HAVE NEVER RUN ON AUTOMOTIVE SILICON.** The RPi columns are the
S32G A53 proxy bracket; the Aurix column is the MCU floor. Our column is
for SCALE, never as a competing result — absolute times do not transfer
between an x86 host and an automotive MCU.

**The design justification this supports:** FALCON's verify is ~68x
cheaper than its sign (49.14 ms vs 3324.37 ms on the Renesas). A V2V
receiver verifies every neighbour's beacon and signs only its own, so the
workload has exactly that asymmetry. Dilithium's sign and verify are
within ~3x of each other — the wrong shape here.

![Figure 23](benchmark/results/fig1_kem.png)

**Figure 23** — ML-KEM cost across four published targets and ours.

<sub>`benchmark/results/fig1_kem.png` · dark variant at `benchmark/results/dark/fig1_kem.png`</sub>

![Figure 24](benchmark/results/fig2_signatures.png)

**Figure 24** — FALCON cost, same layout.

<sub>`benchmark/results/fig2_signatures.png` · dark variant at `benchmark/results/dark/fig2_signatures.png`</sub>

## T27 — Why FALCON and not Dilithium  [P]

> Read against **Fig. 2** of Rathweg et al. Not used by this system —
> transcribed because the paper's own conclusion is the justification
> for our signature choice, and we were citing the choice without the
> evidence.

| scheme | sign ms [P] | verify ms [P] | sign / verify |
|---|---|---|---|
| FALCON-512 | 3,324.37 | 49.14 | **67.7x** |
| FALCON-1024 | 7,016.86 | 95.70 | **73.3x** |
| Dilithium2 | 360.30 | 127.62 | **2.8x** |
| Dilithium3 | 964.97 | 324.19 | **3.0x** |
| Dilithium5 | 1,093.92 | 564.01 | **1.9x** |

**FALCON's verify is 68x cheaper than its sign. Dilithium's are within
~3x of each other.** A V2V receiver verifies every neighbour's beacon
and signs only its own, so at 10 neighbours the workload is roughly
10:1 verify-to-sign — exactly the asymmetry FALCON is shaped for.

**The honest counterweight:** FALCON pays for that with a far more
expensive KEYGEN (15.7 s against Dilithium2's 126 ms on the same part),
which is why identity keys are generated once per process and rotated on
an epoch timescale rather than per message. The design has to hold both
facts at once.

## T26 — Projecting this system onto real automotive silicon  [M] x [P]

> **[X] WE HAVE NEVER RUN ON AUTOMOTIVE SILICON.** Every column here
> multiplies OUR measured operation counts by THEIR published
> per-operation times. It is an arithmetic projection, not a
> measurement, and must be labelled as one wherever it appears.

Load is expressed as a fraction of ONE core: a vehicle signing its own
beacons at the mode's cadence, plus verifying 10 neighbours at the same
cadence, plus one FALCON-512 epoch beacon per 10 s.

**MODE_SECURE algorithms costed at 10 Hz — the WRONG question**, shown because it is the mistake to avoid

| target | class | send ms/msg | recv ms/msg | total core load | max tx Hz | fits in one core |
|---|---|---|---|---|---|---|
| Raspberry Pi 4 | application cores | 30.07 | 0.68 | 0.37 | 33.3 | **yes** |
| Raspberry Pi 2 | application cores | 136.06 | 5.00 | 1.87 | 7.3 | no |
| Aurix TC375 LK | automotive MCU | 5242.33 | 171.05 | 69.76 | 0.2 | no |
| Renesas R7F7015032 | automotive MCU | 7139.62 | 218.73 | 93.60 | 0.1 | no |

**MODE_SECURE at its OWN cadence, 2 Hz — the honest question**

| target | class | send ms/msg | recv ms/msg | total core load | max tx Hz | fits in one core |
|---|---|---|---|---|---|---|
| Raspberry Pi 4 | application cores | 30.07 | 0.68 | 0.08 | 33.3 | **yes** |
| Raspberry Pi 2 | application cores | 136.06 | 5.00 | 0.38 | 7.3 | **yes** |
| Aurix TC375 LK | automotive MCU | 5242.33 | 171.05 | 14.14 | 0.2 | no |
| Renesas R7F7015032 | automotive MCU | 7139.62 | 218.73 | 18.99 | 0.1 | no |

**The conclusion this table exists to support.** MODE_SECURE is
TRANSIENT — 20-40 s per incident — and throttles its own cadence to
2 Hz by design. Costing it at the MODE_NORMAL 10 Hz rate overstates its
load 5x, which is exactly how an earlier version of this analysis
concluded that FALCON-1024 'does not fit'. **The cadence is part of the
design, so it must be part of the cost model.**

**Excluded, deliberately:** ECDH P-256 keygen and exchange. Rathweg et
al. publish no ECDH figures, and substituting a guess would contaminate
a table whose entire value is that every number in it is published.
**Every load figure above is therefore a LOWER BOUND.**

**The MCU columns are a floor, not the target.** The stated deployment
target is NXP S32G-class — 4x Cortex-A53 under Linux/AUTOSAR Adaptive,
architecturally BETWEEN the two Pi rows, which is why the Pi bracket is
the primary reference and the MCU rows are the conservative floor.

![Figure 25](benchmark/results/fig14_hardware_feasibility.png)

**Figure 25** — projected core load on published automotive targets, each mode at its own cadence. AN ARITHMETIC PROJECTION, NOT A MEASUREMENT.

<sub>`benchmark/results/fig14_hardware_feasibility.png` · dark variant at `benchmark/results/dark/fig14_hardware_feasibility.png`</sub>

### 10.7 The MTU consequence

MODE_SECURE's **6,542 B** payload fragments into **five datagrams** on a 1500 B Ethernet MTU, and still fragments on CAN-XL (2048 B), against 1,982 B in MODE_NORMAL.

**A stated cost, not a defect.** It is a consequence of FALCON-1024 signatures plus hybrid KEM material. The comparable precedent in the literature (a TI TM4C1294 hybrid IKEv2 deployment) deliberately kept its growth *under* the MTU; this system is well past it, and the paper should say so rather than omit it.

## T40 — The crypto latency records, and how the disagreement was resolved  [M]

**RESOLVED (H.98), and the answer was not "one of the three was
right".** For a period this project carried THREE crypto latency
records that disagreed by up to 60% on FALCON-512 sign, and none of
them recorded the machine it ran on. A fourth run, with provenance,
showed why.

|  | the SHIPPED record |
|---|---|
| source | `results/crypto_benchmark.json` |
| machine | **Harsha-3 (Linux WSL2 x86_64) — the sweep machine** |
| measured | 2026-08-16T15:48:11Z |
| iterations | 200 (after 3 warm-up calls) |
| statistic | **median** |
| pqcrypto | 0.3.4 |

**The three legacy records, now retired to**
**`benchmark/results/superseded/`:**

| record | iters | FALCON-512 sign | FALCON-1024 sign | E2E normal sign | E2E secure sign | wire B | machine |
|---|---|---|---|---|---|---|---|
| `results/crypto_benchmark.txt` | 60 | 9.648 | 20.789 | 0.089 | 21.027 | 1,953 / 6,509 | **not recorded** |
| `results/crypto_benchmark.json` | 5 | 5.998 | 13.146 | 0.308 | 13.243 | 1,982 / 6,542 | **not recorded** |
| `FINDINGS 4.3 / METRICS 4` | 60 | 7.709 | 15.893 | 0.059 | 17.557 | 1,953 / 6,517 | **not recorded** |
| **results/crypto_benchmark.json** | 200 | **2.522** | **5.509** | **0.110** | **5.722** | 1,982 / 6,542 | **Harsha-3** |

**The diagnosis.** The new run is **2-2.5x faster on EVERY primitive,
uniformly**, while every key size and both wire payloads are
byte-identical. A uniform speed-up with identical sizes is a different
MACHINE, not different code — so the old records were measured
somewhere else, and none of them said where.

**Why the old records could not have come from the sweep machine:** it
could not import FALCON at all until H.97 — its virtualenv was never
declared and had drifted off the pinned `pqcrypto`. **No crypto record
had ever been produced on it before this one.**

**The unexpected benefit, and the real reason to adopt it.**
The crypto latencies and the runtime detection numbers now describe the SAME machine for the first time. Previously the paper's crypto section and its runtime section were measured on different hosts and nobody had noticed.

**This record was NOT chosen for being faster.** It was chosen because
it is the only one that names its machine, its library versions and its
sample size — and because that machine is the one every RUNTIME number
in this report came from. Being faster is incidental, and a latency is
not a score: nothing here claims this system's crypto is fast.

**What never moved, across all four records:** every key and signature
size, both wire payloads, and every qualitative conclusion — escalation
costs orders of magnitude in SIGNING, verification is CHEAPER in secure
mode, and the post-quantum KEM is negligible in both. The disagreement
was always about the host, never about the system.

---

## 11. Negative results, corrections and limitations

**This section is a contribution, not an appendix.** A project that reports only its final numbers gives a reader no way to judge how those numbers were arrived at, and every entry below was caught by a mechanism that is now permanent.

## T33 — Hypotheses tested and refuted  [M]

A reportable methodological contribution in its own right. **6 explanations** for the runtime false positives were
proposed and MEASURED: **4 refuted outright, 1 confirmed**,
and 1 refuted in mechanism while its consequence survived.

| # | hypothesis | how it was tested | outcome |
|---|---|---|---|
| 1 | receiver-relative features are out-of-distribution because replay pairs senders and receivers that were never paired in the recording | removed the six features, RETRAINED as V1, re-ran at a matched threshold | **REFUTED** (H.35) — FP rate unchanged: 2.92/min against V0's 0.81-3.12/min |
| 2 | a frame-invariant range_rate_error would replace the pairing-dependent feature without losing detection | offline AUC per class against the existing top feature | **REFUTED** (H.31) — loses 8 classes to 2; both apparent wins confounded by receiver staleness |
| 3 | the model memorised absolute map coordinates | SHAP attribution on the shipped booster — no retrain needed | **REFUTED** (H.36) — sender_pos_x/y are 0.9% of the upward push, despite ranking #2 and #3 by SPLIT COUNT |
| 4 | the receiver's own state (staleness, queue depth) drives the false positives | per-receiver correlation across runs | **REFUTED** (H.49) — the per-receiver FP allocation does not even replicate across identical runs (r = -0.104) |
| 5 | a dt_sender train/serve clock skew drives them | both code paths read, feature importance measured, then the two distributions measured in the same buckets | **CONFIRMED — this is the cause** (H.50/H.52) — training is a metronome (99.6% in band), runtime is a smear (68-71%), and the three dt features carry 13.08% of Stage 1's split gain |
| 6 | false positives are a memoryless per-message process | timestamp analysis of all 52 sweep FPs | **REFUTED in mechanism, upheld in consequence** (H.75.8) — they arrive in fleet-wide bursts (26 + 14 seconds apart) but never repeat a (receiver, sender) pair |

**The lessons, which generalise past this project:**

1. Split count is a poor proxy for influence on the decision — `sender_pos_x/y` rank #2 and #3 by split count and contribute 0.9% of the error.
2. Cheap gates before expensive commitments — three measurements costing about two days avoided two retrains and a week of harness engineering.
3. SWEEP THE AXIS, DO NOT ARGUE ABOUT IT. Both wrong claims of the final month came from reasoning about a parameter instead of measuring it, and both were refuted by a sweep taking minutes on data already on disk.

**What the refutations cancelled:** a V2 retrain (dropping
`sender_pos_x/y/z`) and three harness rebuilds (B1/B2/B3 — scenario
pinning and spatial clustering). No feature in the deployed model
depends on sender/receiver pairing, so none of them could have changed
a verdict. Roughly two days of measurement replaced two retrains and a
week of engineering.

![Figure 26](benchmark/results/fig4_fp_attribution.png)

**Figure 26** — what actually pushes a benign message over the line. The two SMALLEST bars are the load-bearing ones: absolute position at 0.9% cancelled a planned retrain, and pairing-dependent features at 0.1% cancelled three harness rebuilds.

<sub>`benchmark/results/fig4_fp_attribution.png` · dark variant at `benchmark/results/dark/fig4_fp_attribution.png`</sub>

## T37 — The train/serve clock skew behind the false positives  [M]

The confirmed cause (T33, hypothesis 5), and the clearest single
negative result in this work: **a detector trained on simulated timing
inherits the simulator's clock discipline as a feature.**

|  | training | runtime |
|---|---|---|
| source of `rcvTime_ns` | the dataset's SIMULATED receive time (ids_gbt_tcn/feature_engineering.py) | time.time_ns() — WALL CLOCK (vehicle/vehicle.py) |
| character | a metronome | a smear — Redis queueing, CPU contention, scheduling |
| fraction in the 0.8-1.25 s band | **99.6%** | **68%-71%** |

**Both fields are called `rcvTime_ns — which is why the code does not say so`, which is why the
code does not say so.** At runtime `dt_sender` measures system load, not
the replayed data.

**The training distribution, measured per scenario** (`benchmark/dt_reference.py`, Test split):

| scenario | n | p50 s | p99 s | max s | in band |
|---|---|---|---|---|---|
| highway_2 | 18,416 | 1.0000 | 6.0000 | 190.0 | 98.458% |
| highway_7 | 42,888 | 1.0000 | 1.0015 | 170.0 | 99.643% |
| urban_2 | 112,760 | 1.0000 | 1.0009 | 127.0 | 99.425% |
| urban_7 | 86,212 | 1.0000 | 1.0014 | 73.0 | 99.920% |
| **pooled** | 260,276 | 1.0000 | 1.0013 | 190.0 | 99.557% |

**p50 is 1.0000 s to four decimal places in every scenario.** That
is not a distribution the runtime can reproduce, and it is not a
distribution a real channel produces either.

**14% of runtime observations fall in a
range training never saw**, and the three `dt_sender*` features carry
**13.08% of Stage 1's split gain**:

| feature | share of split gain | rank |
|---|---|---|
| `dt_sender_roll_mean` | 6.50% | #5 |
| `dt_sender` | 5.04% | #6 |
| `dt_sender_roll_std` | 1.54% | #19 |

**This is a limitation of SIMULATION-TRAINED misbehaviour detection,
not of this model.** ETSI EN 302 637-2 allows CAM intervals of 100-1000 ms driven by vehicle dynamics; the dataset uses a fixed 1.0 s, which is T_GenCamMax — the SLOWEST legal rate.

**Shipped mitigation:** DT_SENDER_CLIP_MAX=30.0 (H.53) — a practical no-op for the shipped model (0.152% of training and ~0% of runtime samples exceed it), retained because it bounds a tail a real channel would produce more often than this dataset does.

**Status: CLOSED as a characterised limitation. The remedy needs standards-compliant beacon schedules a fixed-rate dataset cannot supply — out of scope.**

![Figure 27](benchmark/results/fig15_dt_skew.png)

**Figure 27** — the train/serve clock skew behind the false positives. Training is a metronome; runtime is a smear.

<sub>`benchmark/results/fig15_dt_skew.png` · dark variant at `benchmark/results/dark/fig15_dt_skew.png`</sub>

## T34 — Figures published and later corrected  [M]

Kept deliberately. A project that reports only its final numbers gives
a reader no way to judge how those numbers were arrived at — and every
row here was caught by a mechanism that is now permanent.

### H.94

|  |  |
|---|---|
| **was published as** | the five-family collapse at accuracy 0.9566 / macro F1 0.8485 / weighted F1 0.9519, with SpeedFalsification at support 35,365 and DoS_Sybil at 27,076 |
| **actually is** | **accuracy 0.9573 / macro F1 0.8491 / weighted F1 0.9530, with SpeedFalsification 33,582 and DoS_Sybil 28,859** |
| cause | the confusion matrix is indexed by the ARTIFACT'S label order, which ends `... zeroSpeedReport, trafficCongestionSybil` — CLASS_NAMES ends with those two the other way round. The collapse was re-indexed with CLASS_NAMES, so it put `zeroSpeedReport` (6,217 rows, SpeedFalsification) into DoS_Sybil and `trafficCongestionSybil` (8,000 rows, DoS_Sybil) into SpeedFalsification |
| caught by | an independent second implementation, in make_tables.py, that read the artifact's own `labels` and disagreed |
| guard now in place | benchmark_ids.py now uses the artifact's labels, prints a note when the order differs, and REFUSES to collapse if they are not a permutation of each other |

### H.114

|  |  |
|---|---|
| **was published as** | Stage 2's runtime naming degrades GRADUALLY with round count, so there is a threshold somewhere between 566 and 1,114 rounds |
| **actually is** | **it is OUTPUT-SPACE COLLAPSE and there is NO threshold. Placing every verdict on the round axis shows no monotonic decay — randomSpeedOffset is 97.9% at rounds 336-448 and 99.0% at 1,008-1,114, while suddenStop is already at 11% by round 224. What differs is the SIZE of the output space: 0.51 normalised against 0.98 frozen, with four labels taking 95.5% of all verdicts** |
| cause | two runs were compared end to end without looking inside either, so a difference in KIND read as a difference in DEGREE |
| caught by | benchmark/naming_drift.py, on a log already on disk |
| guard now in place | the round-bisection run was CANCELLED rather than run; 'good at 566, collapsed at 1,114' must never be quoted as a threshold |

### H.121

|  |  |
|---|---|
| **was published as** | the FL attack detector's figures form one comparable series |
| **actually is** | **they do not. FL_ATTACK_RULE changed the default from mean+2*sigma to median+5*MAD, so detector metrics before and after H.121 measure different rules** |
| cause | a default was replaced because the old one was blind at >=20% penetration — an improvement, but still a break in the series |
| caught by | stated at the point of change rather than found later |
| guard now in place | FL_ATTACK_RULE=mean_sigma reproduces every run up to H.118 exactly, so the old series remains reproducible |

### H.143

|  |  |
|---|---|
| **was published as** | H.136's suite total began as a prediction and was dragged by two blanket substitutions; the true value is unrecoverable because no backup exists |
| **actually is** | **the total was COPIED from H.135, no substitution touched it, and a backup does exist — ~35 dated project_*.rar snapshots in the archive root** |
| cause | the corruption audit reasoned from internal arithmetic without first checking whether a version history was available |
| caught by | looking for one, three days later |
| guard now in place | the snapshot archive is recorded in CLAUDE.md's working conventions; 'not recoverable' is a measurement and must be made before it is asserted |

### H.86

|  |  |
|---|---|
| **was published as** | vs CaTch: better on 12 of 14, mean F1 0.771 |
| **actually is** | **better on 14 of 15, mean F1 0.765** |
| cause | the figure was self-consistent with FINDINGS 2.4's per-class table, but that TABLE had gone stale — 10 of its 14 rows matched neither V0 nor V1, so it came from an intermediate run (H.42's notebook-output trap) |
| caught by | regenerating the table from our_offline_results.py |
| guard now in place | tests/test_phase46_doc_currency.py recomputes the headline and diffs it against every document on every run |

### H.91.1

|  |  |
|---|---|
| **was published as** | the Krum de-duplication saves 1,485 ms/round at fleet 10 and 1.7-3.9 hours across the campaign |
| **actually is** | **82 ms at fleet 10, 426 ms at fleet 20** |
| cause | the benchmark measured a COLD first call including numpy warm-up — inflated about 8x |
| caught by | the live smoke run: 590 rounds in 600 s against 566 recorded is +4%, and a real 1.4 s saving is arithmetically impossible at that round rate |
| guard now in place | benchmark warm, or the number measures the allocator |

### H.73

|  |  |
|---|---|
| **was published as** | Krum validity 62.7% / 8.0% / 6.1% / 0% / 0% — read as Byzantine robustness failing at scale |
| **actually is** | **95.9% valid; the rejections were a HARNESS ARTEFACT** |
| cause | an attacker that declined to poison returned the unchanged global model, so all abstainers in a round were byte-identical at pairwise distance 0 and the round tied. A binomial model on ATTACKER COUNT ALONE predicts every cell within 2 pp |
| caught by | run D, at FL_POISON_ROUND_PROBABILITY=1.0 |
| guard now in place | the probability axis is RETIRED; the attacker refuses to start unless it is 1.0 (H.75.4) |

### H.75.4

|  |  |
|---|---|
| **was published as** | Krum parity with the benign cluster is predicted at attack magnitude s = 0.037 |
| **actually is** | **parity needs s ~ 0.0008, about 46x smaller** |
| cause | the prediction divided by the benign MAXIMUM, where the score bands touch — but Krum selects the ARGMIN, so a poisoner must beat the benign MINIMUM |
| caught by | sweeping the magnitude axis: 0 poisoners selected at s=0.037 |
| guard now in place | the standing lesson — sweep the axis, do not argue about it |

### H.42

|  |  |
|---|---|
| **was published as** | V0 and V1 were not comparable (16-way vs 15-way) and the real gain was +0.80 pp |
| **actually is** | **both runs are 16-way; the gain is +0.93 pp, like for like** |
| cause | transcribed from the notebook's SAVED OUTPUT CELLS, which are leftovers of an earlier PARTIAL execution — only 8 of 13 cells carry output and the Stage 1 figures do not match the shipped artifacts |
| caught by | comparing the notebook's Stage 1 line against model/stage1_metrics_*.json |
| guard now in place | a notebook's saved outputs are not a record of the deployed run — transcribe from the console log, verify against model/ |

### H.46

|  |  |
|---|---|
| **was published as** | trafficCongestionSybil at runtime: naming n/a, family accuracy 100% |
| **actually is** | **0% exact, 20% family** |
| cause | the rule assumed the runtime replay was a Sybil attack. It was not — the attacker replayed every Sybil row under ONE identity, so windows filled and Stage 2 named it, 79% into the wrong family |
| caught by | scoring every class from what was LOGGED instead of from what the taxonomy predicted |
| guard now in place | H.79 implements real multi-identity Sybil; never aggregate the two modes |

### H.82.10

|  |  |
|---|---|
| **was published as** | raising BLACKLIST_WINDOW_S destroys precision on the standard attack mix |
| **actually is** | **the window is INERT there — 10 s and 600 s are identical in all six cells (same TP, 0 FP, precision 1.0000)** |
| cause | reasoning, not measurement. False positives never repeat a (receiver, sender) pair at ANY horizon, so a longer window cannot admit one |
| caught by | a grid over 3 thresholds x 4 min_det x 6 windows, on logs already on disk |
| guard now in place | the same standing lesson |

### H.75.1/H.76

|  |  |
|---|---|
| **was published as** | benchmark_ids.py printed 'NOT RUN' for the FL-TP protocol comparison |
| **actually is** | **the sweep had run TWICE by then** |
| cause | the record and the reality disagreed and nothing checked |
| caught by | reading the output of the tool that was supposed to report it |
| guard now in place | sweep_results.py is the single home, benchmark_ids.py imports it, and test_phase41 fails if any of it stops being printed |

**Three of these eight were errors of REASONING about a parameter**
rather than measuring it (H.75.4, H.82.10, and the s~0.037 prediction),
and each was refuted by a sweep taking minutes on data already on disk.
**Two were stale TYPED tables** (H.86, H.42), which is why every table
in this document is generated. **One was a cold benchmark** (H.91.1),
which is why timing figures are now measured warm.

## T35 — Defects found, and which results each one voids  [M]

**The last column is the important one.** Several of these invalidate
earlier measurements, and a result from before a fix is not comparable
with one from after it.

### H.55 — the replay wrap artefact

|  |  |
|---|---|
| what it was | a replayed sender reaching the end of its trace wrapped to row 0 and TELEPORTED 144-1698 m — 62-470x its median step |
| **impact** | **four V1 features are per-sender position deltas, so every BENIGN vehicle manufactured a position-falsification signature 4-17 times per 20-minute run, in every run ever done** |
| why it went unnoticed | the only trace was a logger.debug call |
| fix | reset messageID at each cursor rewind and treat a decrease as a trajectory-session boundary |
| **voids** | **every run before H.55 — do not compare their FP counts with later runs** |

### H.116 — the confidence gate is not a mitigation

|  |  |
|---|---|
| what it was | continual training labels Stage 2's own predictions, gated at MIN_CONFIDENCE = 0.9 |
| **impact** | **the gate admits exactly the confident predictions, which are the ones a collapsing model is most confident about — so it SELECTS FOR the collapse it was meant to prevent, holding Stage 2 to 4-5 effective output labels whatever it is shown** |
| why it went unnoticed | Decision D1 recorded self-labelling as an accepted cost and shipped three mitigations; none of the three was ever measured against a run long enough to show the effect |
| fix | a rehearsal anchor: 896 frozen ground-truth windows mixed into every batch, one per class before any class repeats (H.117) |
| **voids** | **every runtime NAMING figure measured with training on and no anchor. Detection, precision and Krum results are untouched** |

### H.145 — the live map was not a map

|  |  |
|---|---|
| what it was | the two axes carried independent scales, heading was read as radians from +x when sender_hed is degrees on a compass bearing from +y, and two of the three legend states were produced by nothing at all |
| **impact** | **a display-only defect — no metric reads the map — but it was the panel a reader would trust most: an 11x anisotropy on highway_7, arrows at a mean 107 degrees of error, and every marker drawn 'clean' whatever had happened to that sender** |
| why it went unnoticed | the legend documented three states and nothing checked that any of them was REACHABLE |
| fix | one scale on both axes, the compass convention the feature engine already uses, blacklisted senders emitted from the analyser, per-sender staleness from the subscriber |
| **voids** | **nothing measured — the map has never fed a number** |

### H.74 — the replay trace-length defect

|  |  |
|---|---|
| what it was | senders were filtered on the PRE-dedup ROW count and the POST-dedup trace was delivered |
| **impact** | **the flat table carries one row per RECEIVING vehicle, so the inflation is the number of vehicles in range — 2.3x on highway_2 up to 69.4x on highway_7. A threshold of WINDOW_SIZE against rows therefore excluded nothing: senders delivering ONE message passed it, Stage 2 could never fill a window, and the container reported 'unknown' forever** |
| why it went unnoticed | the draw is DETERMINISTIC (id % n), so it reproduced exactly every run and looked like a stable property |
| fix | count distinct messageID, as an Arrow aggregate |
| **voids** | **every draw moved — runs before H.74 are not sender-for-sender comparable with runs after it. This, not sampling, is the real cause of zeroSpeedReport at 0-1% exact naming** |

### H.56 (1) — the FL train/serve scaling mismatch

|  |  |
|---|---|
| what it was | the replay buffer stored UNSCALED windows |
| **impact** | **federated training saw sender_pos_y around 454,574 while inference served it around 0** |
| why it went unnoticed | it was written as a requirement and never implemented; nothing compared the two paths |
| fix | one definition of Stage 2 preprocessing (_stage2_numeric_block) |
| **voids** | **ALL FL metrics from before H.56** |

### H.56 (2) — dropout on the live detector

|  |  |
|---|---|
| what it was | fit() left the shared Stage 2 model in TRAIN mode |
| **impact** | **dropout p=0.25 active on the live detector** |
| why it went unnoticed | the model is shared between the trainer and the detector and nothing asserted its mode |
| fix | guarded by ids_inference.stage2_lock(); the model stays in eval() |
| **voids** | **ALL FL metrics from before H.56** |

### H.75.10 — a passthrough with an EMPTY default

|  |  |
|---|---|
| what it was | compose rendered "${REPLAY_SUBSET:-}", which SETS the variable to an empty string, and os.environ.get(NAME, default) applies its default only when the name is ABSENT |
| **impact** | **every vehicle died at generator construction while attackers ran normally** |
| why it went unnoticed | the suite's 909 checks all passed — no test ran the real startup path under the environment COMPOSE RENDERS |
| fix | read such settings as os.environ.get(NAME) or default |
| **voids** | **nothing measured — it was caught by a smoke run before any result depended on it** |

### H.69 — PyTorch sized its thread pool from the HOST

|  |  |
|---|---|
| what it was | cpus: 1.0 is a bandwidth limit, not a CPU mask, so the container still saw 24 cores |
| **impact** | **Stage 2 at 5,077-5,354 ms instead of 2.3 ms — about 2,300x — with 877 replay discards and dosAttack detection at 0.6%** |
| why it went unnoticed | the figures looked like an honest small-CPU result rather than a misconfiguration |
| fix | common/cpu_budget.{sh,py} — a cgroup-quota read plus a thread cap |
| **voids** | **every 'constrained' column in FINDINGS 17.1** |

### H.84 — the alert path did not bind identity

|  |  |
|---|---|
| what it was | the alert consumer verified the message but did not check the signing key against the blacklist |
| **impact** | **a blacklisted vehicle's alerts were still honoured** |
| why it went unnoticed | the blacklist was keyed on the claimed sender id |
| fix | verify_and_decrypt_with_identity, gated on the signature key |
| **voids** | **nothing — no recorded result depended on the alert path** |

### H.90 — per-sender state grew without bound

|  |  |
|---|---|
| what it was | 6.53 KB retained per distinct sender_id, permanently, across five parallel maps |
| **impact** | **3.8 MB at the shipped default; 283 MB per receiver against the full 44,408-phantom pool a Sybil attacker can draw on** |
| why it went unnoticed | inert at recorded scale — the worst observed sender count at one receiver is 17 in the sweep and 148 under Sybil |
| fix | an LRU bound on COUNT (never a timeout, which could evict a live slow sender and turn a named verdict into 'unknown') |
| **voids** | **nothing** |

**The pattern across all eight:** every one was invisible to the test
suite at the time, and six were found by reading code or logs rather
than by a failing test. The suite grew a guard after each — that is what
the 1,199 checks are made of.

## T50 — Log-timestamp ordering: a bounded ambiguity  [M]

A precision limit of every runtime result captured before H.114.2, **not**
a defect the analysis introduced. Two independent causes, either alone
sufficient: the capture dropped Docker's nanosecond field, and the
parser had no fractional-second group. **Adding `-t` alone fixes
nothing** — it takes both, which is why both shipped together.

|  |  |
|---|---|
| log | `smoke_postfix.log.txt (fleet 10, 600 s, 147,837 lines)` |
| timestamped lines | 108,250 |
| sharing their second with another container | **100%** |
| busiest second | **351 lines across 11 containers** |

**Swept, not argued.** Every one-second bucket was re-interleaved at
random while preserving each container's own internal order — exactly
the freedom a nanosecond timestamp removes — over 5 seeds,
each re-analysed end to end.

**INVARIANT under every re-interleaving:**

| quantity | value |
|---|---|
| verdicts / TP / FP | **5,250 / 5,250 / 0** |
| precision | **1.0000** |
| named-subtype histogram | **identical, all five seeds** |
| campaigns total / complete | **9 / 7** |

**MOVES — campaign-attributed metrics, and only those:**

| metric | worst spread over 5 seeds | where |
|---|---|---|
| per-class detection rate | **0.71 pp** | dosAttack, 0.9054-0.9124 |
| per-class naming accuracy | **0.30 pp** | randomPositionOffset |
| dataReplay / zeroSpeedReport / trafficCongestionSybil detection | **0.00 pp** | unmoved |

**So: quote per-class RUNTIME detection rates with ~0.7 pp of ordering
ambiguity on top of their stated spread, and nothing else is affected.**
Precision, false-positive counts, verdict totals and every Krum figure
are untouched.

**Fixed, and not retrofittable.** H.114.2 — `-t` at every capture site AND a widened `RE_TS`. Either alone is a no-op, which is why both landed together. Captures from H.114.2 onward carry nanoseconds; everything before them carries this bound.

![Figure 28](benchmark/results/fig29_log_ordering.png)

**Figure 28** — what the ordering ambiguity leaves invariant and what it moves. The headline tier does not move at all; only campaign-attributed metrics do, and by under a point.

<sub>`benchmark/results/fig29_log_ordering.png` · dark variant at `benchmark/results/dark/fig29_log_ordering.png`</sub>

## T36 — The limitation register

Everything this system cannot do or cannot claim, with its status.
**Two entries are CLOSED AS OPEN**: reported as unexplained, with the
obvious hypothesis tested and ruled out. An unexplained observation
stated cleanly is stronger evidence than a speculative cause.

### L10 — runtime false positives

|  |  |
|---|---|
| status | **CLOSED as a characterised limitation** |
| what it is | 0.55-0.71 FP per vehicle-minute under a fixed attack mix. Cause measured on both sides: dt_sender comes from a simulated clock in training and wall clock at runtime. |
| consequence | mitigated by the H.47 gate, which raises blacklist precision from 0.118-0.212 to 0.40-0.55, and to 1.0000 on the sweep |
| remedy | needs standards-compliant beacon schedules the fixed-rate dataset cannot supply — OUT OF SCOPE |

### LIM-HW — no automotive hardware measurement

|  |  |
|---|---|
| status | **OPEN, and unresolvable with the equipment available** |
| what it is | every automotive figure is published, reported or estimated. We have never run on automotive silicon. |
| consequence | all hardware tables ship with [P]/[R]/[E] tags; the AURIX TC4Dx is modelled by clock-scaling the TC375 and gets NO credit for its PQC accelerator, so it is a worst-case lower bound and not a prediction |
| remedy | the accelerator's throughput is the single most valuable missing datapoint in this work — name it as future work |

### LIM-NAMING — subtype naming collapses under continual training

|  |  |
|---|---|
| status | **FIXED by the rehearsal anchor (H.117), validated (H.118), with one characterised residual** |
| what it is | local weight updates on self-labelled data hold Stage 2 to 3.9-5.4 effective output labels whatever it is shown, against 11.27 for an untrained model shown 13 classes. Per-session, so the sweep's separate cells never showed it. |
| consequence | every runtime naming figure measured before H.117 holds FOR SESSIONS OF THAT LENGTH and must not be extrapolated to a continuously running fleet. Detection, precision, FP counts and every Krum result are untouched — none depend on the subtype label |
| remedy | anchored runs reach 90.5% exact against a frozen ceiling of 95.7% on the same ten classes. The residual is ONE class, constantPositionOffset, and is CLOSED as a characterised cost — CONTINUAL_ANCHOR_RATIO will not be swept |

### LIM-DETECT — the FL attack detector has two cases nothing fixes

|  |  |
|---|---|
| status | **OPEN, bounded, and confined to NAMING poisoners** |
| what it is | under coordinated poisoning the sign INVERTS — identical updates score 0.0000 and the attackers become the LOW group, so every high-outlier rule accuses the honest client. At 90% independent penetration the poisoner margin (1.35x) is smaller than the natural benign spread (1.9x) |
| consequence | none for robustness: Krum takes an argmin, not a z-score, and selected an honest client in 1,283 of 1,283 rounds. This subsystem names poisoners and nothing more |
| remedy | the coordinated case is already refused by KRUM_COLLAPSE_DUPLICATES; the 90% case is a signal-to-noise limit, not a rule choice |

### LIM-ORDER — log ordering resolves to whole seconds before H.114.2

|  |  |
|---|---|
| status | **CHARACTERISED, and fixed for every capture from H.114.2 on** |
| what it is | the capture dropped Docker's nanosecond field and the parser had no fractional group — either alone loses it. 100% of 108,250 timestamped lines share their second with another container |
| consequence | swept over 5 seeds: the headline tier is INVARIANT (verdicts, precision, campaigns, the naming histogram) and only campaign-attributed metrics move — detection rate by <= 0.71 pp, naming by <= 0.30 pp |
| remedy | `-t` at every capture site AND a widened RE_TS, both shipped. NOT retrofittable: the nanosecond data never survived `docker compose down -v`, so older logs keep the bound |

### LIM-RECALL — runtime recall is not derivable

|  |  |
|---|---|
| status | **STRUCTURAL** |
| what it is | vehicles log verdicts, not a denominator of attacker messages received-but-not-flagged |
| consequence | no aggregate runtime recall is stated anywhere; per-class detection rate IS derivable and is reported |
| remedy | use Stage 1's offline Test recall (0.7172 for V1) and say that is what it is |

### LIM-SYBIL — the consequence layer does not fire on multi-identity Sybil

|  |  |
|---|---|
| status | **MEASURED, with a named and unscheduled remedy** |
| what it is | detection works (99.7% stage1_only) and the H.47 gate produces 0 blacklists, because it accumulates per (receiver, sender) pair and the phantom identity IS the sender key |
| consequence | no single value of MIN_DET serves both this and the standard attack mix. The window axis is free and buys a factor, not immunity |
| remedy | an AGGREGATE signal keyed on rate of distinct NEW identities per receiver per unit time, ALONGSIDE the per-sender gate |

### LIM-PROV — Sybil provisioning is not modelled

|  |  |
|---|---|
| status | **SCOPE** |
| what it is | the phantoms share one process, one keypair and one Redis connection |
| consequence | this reproduces the DETECTION-SIDE structure only; obtaining many valid credentials is out of scope |
| remedy | none planned — it is a PKI question, not a detection one |

### LIM-MTU — MODE_SECURE fragments the MTU

|  |  |
|---|---|
| status | **A STATED COST, not a defect** |
| what it is | 6,542 B wire payload against 1,982 B in normal mode — five datagrams at a 1500 B Ethernet MTU, and it still fragments on CAN-XL at 2048 B |
| consequence | the TI TM4C1294 hybrid-IKEv2 precedent deliberately kept its growth UNDER the MTU; we are well past it |
| remedy | none — it is a consequence of FALCON-1024 signatures plus hybrid KEM material, and belongs in the paper as a cost |

### LIM-ROT — identity rotation is never validated in Docker

|  |  |
|---|---|
| status | **OPEN** |
| what it is | ECDSA and FALCON-1024 rotate every 3-4 epoch beacons (30-60 s); the FALCON-512 root never rotates |
| consequence | verified by unit test, NOT by a multi-container run |
| remedy | one run with rotation instrumented |

### LIM-OPEN1 — the zeroSpeedReport naming outlier

|  |  |
|---|---|
| status | **CLOSED AS OPEN — do not reopen** |
| what it is | 10% exact naming in 20v/0.25p against 87-91% in every other cell |
| consequence | reported as unexplained, with the obvious hypothesis (the H.74 draw) tested and ruled out |
| remedy | an unexplained observation stated cleanly is stronger evidence than a speculative cause |

### LIM-OPEN2 — the shared trigger behind the FP bursts

|  |  |
|---|---|
| status | **CLOSED AS OPEN — do not reopen** |
| what it is | the 40 FPs in 20v/0.25p arrived in two fleet-wide bursts, 26 at 09:24:45 and 14 at 09:26:10, across three senders |
| consequence | fleet-wide synchronisation with singleton per-pair incidence is everything the data support |
| remedy | future work would look at fleet level rather than per receiver |

### LIM-TS — log timestamps are whole seconds, so campaign attribution carries a bounded ambiguity

|  |  |
|---|---|
| status | **CHARACTERISED — accepted for the existing corpus, fixed for future runs** |
| what it is | the capture drops Docker's nanosecond time field (no -t) and the analyser's timestamp pattern has no fractional-second group, so ordering resolves to whole seconds. Measured on the smoke log: 100% of 108,250 timestamped lines share their second with another container, the busiest second holds 351 lines across 11 containers, and 118 verdicts (2.25%) fall in a second containing a campaign boundary |
| consequence | re-interleaving within each second at random, preserving every container's own order, across 5 seeds: the verdict tier is INVARIANT (5,250 verdicts, 0 FP, precision 1.0000, identical naming histogram, 9/7 campaigns). Only campaign-attributed metrics move — per-class detection rate by at most 0.71 pp and naming accuracy by at most 0.30 pp |
| remedy | capture with -t and widen the timestamp pattern, adopted for ALL FUTURE RUNS. NOT retrofitted — the nanosecond data never survived `docker compose down -v`, and a re-run to move per-class rates by under a point is not justified |

### 11.7 Compute: one thread is optimal, and more is monotonically worse

![Figure 29](benchmark/results/fig16_thread_study.png)

**Figure 29** — Stage 2 latency against thread count at a fixed 1-core quota.

<sub>`benchmark/results/fig16_thread_study.png` · dark variant at `benchmark/results/dark/fig16_thread_study.png`</sub>

| threads | Stage 2 forward pass | throughput | throttle events |
|---|---|---|---|
| 1 | 1.6-1.7 ms | 599-621 msg/s | 0 |
| 2 | 1.6-1.9 ms | — | 0 |
| 4 | 5.7-5.9 ms | — | — |
| 24 | 136.6-560.0 ms | 84-335x slower | 41-168 events, 76-243 s stalled |

`cpus: 1.0` is a BANDWIDTH limit, not a CPU mask, so os.cpu_count() and sched_getaffinity both still report the host's 24 cores and PyTorch sized its pool from that. The model is far too small to amortise thread coordination: one thread is optimal and more is always worse, monotonically. Fixed by common/cpu_budget.{sh,py}.

**The reversal worth reporting:** with the cap in place, an *unconstrained* 24-CPU container becomes the WORST allocation (345 ms) against a 1-CPU container at 2.3 ms — a 150x gap in favour of the smaller budget. Oversubscription is worse than an honest small quota.

---

## 12. Reproducibility and validation

## T39 — What is validated, and what is not

| area | how | status |
|---|---|---|
| Automated test suite | 50 files, 1,949 checks, nothing skipped | [M] passing, measured 2026-08-21 |
| Batch-vs-streaming feature parity | 77,906 real messages replayed through BOTH engines | [M] 0 field-level mismatches |
| Configuration surface | 90 settings; the registry, compose and the Python call site are asserted equal | [M] 0 undeclared environment variables in the runtime |
| Frozen contract drift | class names, feature columns, family map and window size are each defined exactly once and identity-checked | [M] enforced at import and in tests |
| Document currency | live values recomputed from the code and diffed against every document | [M] enforced on every run (the H.86 class of error) |
| Reproduction comparability | preflight_reproduce.py compares the machine's settings against MEASURED_UNDER before a run starts | [M] 26 ok, 1 warn, 0 fail |
| Real multi-container Docker execution | every runtime number comes from containers over Redis, never a simulator | [M] |
| Stage 2 output space under continual training | effective output labels (exp of label entropy) measured over ten runs against a criterion fixed BEFORE the validating run | [M] ceiling 3.9-5.4 without the anchor; 10.75 with it |
| FL attack detector rule | four candidate rules replayed over 2,801 archived Krum rounds spanning 20-90% penetration, then a live conformance cell | [M] median+5*MAD adopted; metrics before and after H.121 are NOT comparable |
| Automotive hardware | — | [X] NEVER — see LIM-HW |
| Identity rotation end to end | unit test only | [X] not validated in Docker — see LIM-ROT |

**The two `[X]` rows are the boundary of every claim in this work.**
No automotive silicon was ever available, so every hardware figure is
published, reported or estimated and is tagged as such at the point of
use. Identity rotation is implemented and unit-tested but has never run
end to end in a multi-container run.

### 12.2 What a reader can re-run, and what they cannot

| artefact | re-runnable? | cost |
|---|---|---|
| every table and figure in this report | **yes** | two commands, about ten seconds, no Docker and no dataset |
| the offline metrics | **yes**, recomputed from the shipped confusion matrix | seconds |
| the crypto benchmark | **yes** | about four minutes on one host |
| the six-cell sweep | yes, but | hours of Docker, and re-running changes the sender draw, so it produces a NEW experiment rather than a reproduction of the recorded one |
| the adversarial FL cells | same | same |
| anything on automotive silicon | **no** | no such hardware was ever available |

### 12.3 Configuration comparability

`preflight_reproduce.py` compares a checkout's static configuration against the settings the recorded results were measured under, before a run starts. Current status: **26 ok, 1 warn, 0 fail**. It does not prove the numbers reproduce — it proves the run would be comparable.

---

## 13. Limitations and future work

### 13.1 The three limitations that bound every claim

| limitation | consequence | status |
|---|---|---|
| **No automotive hardware measurement** | every hardware figure is [P], [R] or [E]; the AURIX TC4Dx is modelled by clock-scaling and gets NO credit for its PQC accelerator, so it is a worst-case lower bound | unresolvable with the equipment available |
| **Runtime recall is not derivable** | no aggregate runtime recall is stated anywhere; per-class detection rate is derivable and is reported | structural |
| **Simulation-trained timing** | the dataset's fixed 1.0 s beacon interval is the slowest legal ETSI rate, and three features built on it carry 13.08% of Stage 1's split gain | characterised, remedy out of scope |

### 13.2 Future work, in the order the evidence supports it

1. **Standards-compliant beacon schedules.** ETSI EN 302 637-2 allows CAM intervals of 100-1000 ms driven by vehicle dynamics; the dataset uses a fixed 1.0 s. This is the named remedy for T37 and the fixed-rate dataset cannot supply it.
2. **An aggregate identity-rate signal.** Detecting multi-identity Sybil needs the rate of distinct NEW identities per receiver per unit time, running **alongside** the per-sender gate rather than replacing it. No per-sender evidence substitutes (T10).
3. **Automotive silicon**, and specifically the AURIX TC4Dx PQC accelerator's throughput — **the single most valuable missing datapoint in this work.**
4. **Identity rotation validated end to end.** Implemented and unit-tested; never exercised in a multi-container run.

### 13.3 Two observations reported as unexplained

**These are closed as open by standing decision.** Both are characterised from measured data with the obvious hypothesis tested and ruled out, and an unexplained observation stated cleanly is stronger evidence than a speculative cause.

| observation | what is known | what was ruled out |
|---|---|---|
| `zeroSpeedReport` naming outlier | 10% exact naming in one cell against 87-91% in every other | the replay draw defect, which was fixed and did not explain it |
| False-positive bursts | the 40 FPs in one cell arrived in two fleet-wide bursts, 26 and 14, across three senders | a memoryless per-message process — refuted; the bursts are time-correlated but never repeat a (receiver, sender) pair |

---

## Appendix A — Complete figure index

| figure | content | section |
|---|---|---|
| fig1_kem.png | ML-KEM cost, four published targets + ours | §10 |
| fig2_signatures.png | FALCON cost, same layout | §10 |
| fig3_threshold_operating_point.png | Stage 1 separation and the operating-point trade-off | §6 |
| **fig4_fp_attribution.png** | **SHAP attribution of the false positives — the evidence behind three refutations** | §11 |
| **fig5_f1_vs_support.png** | **per-class F1 against support, with both averages drawn** | §6 |
| fig6_catch_per_class.png | per-attack F1 vs CaTch's mean | §7 |
| fig7_strength_curve.png | Krum separation vs attack magnitude, log-log | §9 |
| fig8_penetration_grid.png | detection and FL validity across six cells | §8 |
| fig9_error_budget.png | the error budget by kind | §6 |
| fig10_confusion_matrix.png | the 16x16 confusion, row-normalised | §6 |
| fig11_catch_scenario_spread.png | CaTch's per-scenario range vs our single point | §7 |
| fig12_fltp_protocol.png | the shared protocol, two panels, no shared axis | §7 |
| fig13_crypto_escalation.png | escalation decomposed by primitive + wire size | §10 |
| fig14_hardware_feasibility.png | projected core load on four targets | §10 |
| fig15_dt_skew.png | the train/serve clock skew | §11 |
| fig16_thread_study.png | Stage 2 latency vs thread count | §11 |
| fig17_krum_separation.png | honest vs poisoner scores, three regimes | §9 |
| fig18_sybil_gate.png | the consequence-gate cliff | §9 |
| **fig19_architecture.png** | **the deployed architecture** | §1, §4 |
| **fig20_pipeline.png** | **the receive path, annotated with the error split** | §4 |
| **fig21_threat_model.png** | **the adversary by surface, with outcomes** | §4 |
| **fig22_krum_geometry.png** | **the shell geometry behind the majority-Byzantine result** | §9 |
| **fig23_output_ceiling.png** | **effective output labels across eleven runs, and the ceiling** | §9b |
| **fig24_no_threshold.png** | **naming on the round axis — no threshold, no decay** | §9b |
| **fig25_anchor_recovery.png** | **collapsed / anchored / frozen, and the one class that lags** | §9b |
| **fig26_detector_rules.png** | **four detector rules: recall, and the cost to the innocent** | §9b |
| **fig27_zscore_ceiling.png** | **why the shipped detector rule was blind by arithmetic** | §9b |
| **fig28_frozen_control.png** | **the frozen control per class, and what training cost** | §9b |
| **fig29_log_ordering.png** | **what log-ordering ambiguity moves, and what it does not** | §11 |


**All of them exist in BOTH themes**: `benchmark/results/` is the light set this report cites and papers use; `benchmark/results/dark/` is the same set restepped for a dark surface, for slides and the defence. Both palettes are validated for colour-vision deficiency against their own surface — the dark set is not an inversion of the light one.

## Appendix B — Key implementation files

| file | role |
|---|---|
| `vehicle/vehicle.py` | the vehicle process: receive path, verification, IDS dispatch |
| `vehicle/generator.py` | replays real recorded senders |
| `vehicle/ids_inference.py` | the two-stage cascade, per-sender window state, LRU bound |
| `vehicle/crypto_switch.py` | ECDSA/FALCON, ML-KEM, AEAD, hybrid agreement, epoch beacons |
| `vehicle/network_controller.py` | crypto-mode state machine, blacklist, consequence gate |
| `vehicle/continual_trainer.py` / `replay_buffer.py` | local Stage 2 training that feeds federation |
| `attacker/attacker.py` / `generator.py` | attack replay, multi-identity Sybil |
| `attacker/fl_poisoning.py` | label-flip poisoning, magnitude- and coordination-controlled |
| `fl_server/server.py` / `krum.py` / `fedprox.py` | Flower server, Krum selection with duplicate collapse, FedProx |
| `common/constants.py` | the frozen feature contract |
| `common/class_taxonomy.py` | class names, Stage-2 subset, family map — defined exactly once |
| `common/feature_engineering_online.py` | the streaming equivalent of the batch training features |
| `common/replay_source.py` | sender selection and trace delivery |
| `common/runtime_config.py` | all 90 settings, declared once |
| `common/fl_crypto.py` | application-layer FL channel encryption |
| `ids_gbt_tcn/` | training-side modules |
| `gbt-tcn_v1.ipynb` | the notebook that produced the deployed artifacts |

## Appendix C — Analysis and benchmark tooling

| tool | what it produces |
|---|---|
| `benchmark/benchmark_ids.py` | the six-paper detection and FL comparison |
| `benchmark/benchmark_crypto.py` | PQC per-operation latency and sizes, with host provenance |
| `benchmark/make_tables.py` | every numbered table |
| `benchmark/make_figures.py` | every figure, in both the light and the dark theme |
| `benchmark/make_report.py` | **this document** |
| `benchmark/analyse_sweep.py` | the log parser every consumer reuses |
| `benchmark/blacklist_grid.py` | replays the consequence gate over captured verdicts |
| `benchmark/threshold_analysis.py` | replays the Stage 1 operating point |
| `benchmark/attribute_false_positives.py` | per-receiver SHAP attribution |
| `benchmark/dashboard.py` | a self-contained HTML report from one log |
| `benchmark/target_model.py` | the per-mode hardware cost model |
| `preflight_reproduce.py` | is this checkout still comparable to the record? |

## Appendix D — Glossary of terms that are easy to conflate

| term | meaning |
|---|---|
| `N_CLASSES` = 16 | Benign + 15 attacks — the full label space |
| `N_ATTACK_CLASSES` = 15 | attacks only |
| `N_STAGE2_CLASSES` = 14 | windowable attacks Stage 2 can name |
| `N_FAMILIES` = 5 | behavioural families — a REPORTING layer, never a model output |
| exact naming | the predicted subtype equals the true subtype |
| family naming | the SAME prediction scored at family granularity; `family >= exact` is arithmetic, not a result |
| `stage1_only` | flagged by the gate, not nameable by Stage 2 |
| verdict | one logged detection on one message |
| gated detection | a verdict that survived the 3-in-10 s consequence gate |
| Krum VALID round | a round with a unique, non-degenerate, non-vacuous winner |
| degenerate round | fewer distinct vectors than Krum's floor — no selection happens |
| tied round | two or more clients at equal lowest score |
| poison strength `s` | w_out = w_global + s*(w_poisoned - w_global) |
| penetration | the fraction of the fleet that is an attacker |
