# Related work reference for the paper

Everything from the six reference papers that the write-up needs: what each
reports, what is comparable to us and what is not, and the sentence-level
caveats that must travel with each figure.

**Every number here was re-extracted from the source PDF and diffed against the
transcription on 2026-08-15 (H.83).** `tests/test_phase42_paper_transcription.py`
re-runs that check — 56 assertions — so this file cannot silently drift from the
papers. Values live in code (`paper_reference.py`, `paper3_reference.py`); this
document is the prose layer over them, not a second copy to maintain.

| tag | meaning |
|---|---|
| **[P]** | published, transcribed and PDF-verified |
| **[M]** | measured by us |
| **[X]** | NOT comparable — stated so explicitly at the point of use |

---

## 0. The two traps, restated

These are the two ways this evaluation can be made indefensible, and both are
easy to fall into while drafting.

**Binary vs multi-class.** Roy et al.'s 0.887 is BINARY malicious-vs-benign; our
headline combined accuracy is 16-way. `0.9564 > 0.887` is a category error, not
a win. The only like-for-like against them is our **Stage 1 binary gate**, and
that comparison is **MIXED** — better accuracy and precision, **worse recall by
18.6 pp**. Never quote the accuracy gain without the recall regression.

That figure is the DEPLOYED model's. 17.8 pp was the superseded V0 (Stage 1
recall 0.7252 against V1's 0.7172, both versus the 0.903 baseline); H.94
corrected it everywhere else and missed this file, which is exactly the drift
the rule in the sentence above exists to prevent.

**Detection vs naming.** CaTch's per-attack F1 is binary detection of that attack
versus benign. Ours must also NAME the attack. Ours is the harder task, so a
favourable comparison is *conservative* — but say so every time rather than
quietly banking the advantage.

---

## 1. PRIMARY — CaTch on VeReMi NextGen (the like-for-like)

> Hermann, Remmers, Eisermann, Erb & Kargl, *VeReMi NextGen: A Dataset for
> Evaluating Misbehavior Detection Systems in VANETs*, IEEE VNC 2026.

**This is the comparison to lead with.** Same dataset, same 15 attacks, same test
split, and it is the dataset authors' own reference MDS with thresholds
optimised per scenario.

**Headline [M] vs [P]: better on 14 of 15 shared attacks, mean F1 0.389 → 0.765.**

*(H.86: corrected from "12 of 14 / 0.771". That figure was not unfounded — it
was exactly self-consistent with FINDINGS §2.4's per-class table, whose
14-attack mean was 0.7714. The TABLE had gone stale: ten of its fourteen rows
matched neither V0 nor V1 in `our_offline_results.py`, so it came from a third,
intermediate run — H.42's notebook-output trap. The table is now regenerated
from the code, and the whole difference is two rows: `positionMirroring` was
recorded as a loss (-1.4 pp) and is a small win (+2.7 pp), and
`trafficCongestionSybil` was excluded but is scored offline by the section-8b
relational classifier (+37.1 pp). `benchmark_ids.py` computes this live and is
authoritative. Excluding `trafficCongestionSybil` — defensible, since Stage 2
does not name it — gives 13 of 14 at mean 0.775. Quote ONE of the two and say
which.)*

Their Table II is 15 attacks × 4 scenarios × (Acc, Prec, Rec, F1) — **240 values,
all verified exact**. Use `catch_mean_f1(cls)` rather than retyping any of them.

**The difficulty citation, and why it matters more than it looks.** Their Table
III runs the SAME detector on VeReMi Extension and on NextGen:

| attack | Extension F1 [P] | NextGen F1 [P] |
|---|---|---|
| Constant Position Offset | 0.90 | 0.56 |
| Random Speed Offset | 0.91 | 0.75 |
| Sudden Stop | 0.69 | **0.02** |

This is the defence against "but VeMisNet reports 99.81%". The dataset authors
themselves measured the difficulty increase, so we do not have to argue it.

**Caveats to state:** their thresholds are optimised per scenario; ours are one
global operating point. And the detection-vs-naming asymmetry above.

**WHICH operating point (H.93).** This comparison is entirely OFFLINE and is
computed at Stage 1's calibrated threshold **0.9681** (recorded in
`combined_pipeline_metrics_*.json` as `stage1_threshold_used`). Every RUNTIME
number in this project — the sweep, the FL cells, the Sybil run — is at
**0.9950**. Those are two operating points on one model, so an offline F1 and
a runtime detection rate are not two measurements of the same thing. Say which
any figure is.

---

## 2. PRIMARY — Gurjar et al. (federated misbehaviour classification)

> Gurjar, Grover, Kheterpal & Vasilakos, *J. Intelligent Information Systems*
> 63:807–830, 2025.

**NO NUMERIC COMPARISON IS POSSIBLE, and that is a verified fact rather than an
omission.** Their results are published as figures; their three tables are a data
distribution, a qualitative technique comparison, and FL-vs-blockchain. Every
percentage in their text is a citation to another paper. Reading a value off
their charts would be an estimate wearing a published number's clothes.

**What IS citable, and it is worth citing:**

- Same framework (**Flower**), so the client-count axis is a genuine design
  parallel.
- **FedProx beat FedAvg and FedYogi for them too** — an independent corroboration
  of our aggregation choice, on a different dataset.
- Their clients are **RSU / geographic clusters**, not vehicles. Ours are
  vehicles. State this: it changes what a "client" means in both papers.
- **No adversarial clients, no Byzantine robustness.** This is the gap our work
  fills relative to the closest FL-VANET paper, and it is the cleanest
  positioning sentence available to us.

---

## 3. PRIMARY — Rathweg et al. (automotive PQC)

> Rathweg, Osman, Fleig, Katsigianni & Tschache (ETAS GmbH / Volkswagen AG),
> *Impacts of Post-Quantum Cryptography on Automotive Security: A Case Study*.

**Size parity is exact [M] vs [P]** — our FALCON-512/1024 and ECDSA P-256 key,
private-key and signature sizes match their Table 1 to the byte.

**Their timings are DATA LABELS printed on Figs. 1–2**, not points read off a
chart — which is why they may be quoted at all. Four targets: Renesas
R7F7015032 and Aurix TC375 LK (automotive MCUs), Raspberry Pi 2 and 4
(application cores, used as the S32G A53 proxy bracket).

**The FALCON design justification, which we were asserting without citing:**

> FALCON's Verify() is dramatically cheaper than its Sign() — **49.14 ms vs
> 3324.37 ms** on the Renesas — so the paper judges FALCON more suitable where
> verification dominates.

A V2V receiver verifies every neighbour's beacon and signs only its own, so this
system has exactly that asymmetry. Dilithium's sign and verify are within ~3× of
each other, which is the wrong shape for this workload. `FALCON_RATIONALE` in
`paper3_reference.py` holds the quotable form.

**[X] What we must NOT claim:** any latency comparison against their hardware.
**We have never run on automotive silicon.** Every hardware figure of ours is
`[P]`/`[R]`/`[E]`-tagged, and the Stage 2 measurement is
[M]-on-x86-under-a-1-core-quota — never [M]-on-S32G.

---

## 4. SECONDARY — FL-TP (Wang & Yan)

> *Federated Learning-based Vehicle Trajectory Prediction against Cyberattacks*.

**[X] Their accuracy is NOT comparable to ours.** It is trajectory PREDICTION
scored with an ordinal tolerance — a judgement counts as correct when the
predicted attack ID is within η of the true ID, and η is not recoverable from the
paper. Never print their accuracy beside ours.

**What IS comparable is the PROTOCOL**: attack penetration × fleet size. Their
Table II [P]:

| penetration | FL-TP-4 | FL-TP-10 | FL-TP-20 | FedAvg-10 |
|---|---|---|---|---|
| 0.25 | 0.974 | 0.978 | 0.978 | 0.931 |
| 0.50 | 0.959 | 0.977 | 0.977 | **0.160** |
| 0.75 | 0.963 | 0.973 | 0.979 | **0.190** |

**THE CITABLE FINDING — their naive baseline collapses.** Plain FedAvg holds at
25% penetration and falls to **0.160–0.190** at 50–75%, while their robust method
holds ~0.97. That is the same SHAPE as our result (Krum+FedProx valid 88.3–96.3%
across 0.25–0.75) on a different task and dataset. **Use it as qualitative
corroboration that naive aggregation fails past ~50% penetration — never as a
number beside ours.**

**Two honesty notes.** Their fleets are 4/10/20; **ours were 10/20, so the
fleet-4 column has no counterpart** and the protocol match is not complete. And
H.37: FL-TP's five "cyberattack types" are ALL position falsification on the
original VeReMi, so they collapse into ONE of our five families — our
family-collapsed metric is **our** grouping and is **not** an FL-TP result.

---

## 5. SECONDARY — Roy et al. (the preprocessing data article)

> Roy, Bhattacharjee & Krejcar, *Improving internet of vehicles research: a
> systematic preprocessing framework for the VeReMi dataset*, Data in Brief
> 60:111599, 2025.

**Their Table 3 has TWO columns and only one is usually quoted [P]:**

| metric | original distribution | balanced (downsampled) |
|---|---|---|
| Accuracy | 0.734 | **0.887** |
| Precision (malicious) | 0.682 | 0.871 |
| Recall (malicious) | 0.716 | 0.903 |
| F1 (malicious) | 0.698 | 0.887 |

**The 0.887 headline is on an artificially balanced set** — every category was
downsampled to the size of the smallest. **Our Stage 1 numbers are on the natural
class distribution**, so state which column any comparison uses. The honest
like-for-like sits nearer their 0.734.

**Also state the venue:** this is a *data article*. The RF is an illustrative
baseline for a preprocessing framework, not a competitive detector. Citing it as
a state-of-the-art target would misrepresent the paper.

---

## 6. SECONDARY — VeMisNet

> *VeMisNet: Enhanced Feature Engineering for Deep Learning-Based Misbehavior
> Detection in VANETs*, J. Sensor and Actuator Networks 14(5):100, 2025.

**The number a reviewer will raise: 99.81% accuracy and F1** (BiLSTM, 500 K
samples, 20 attack categories, >99.5% at 2 M samples) [P].

**Do NOT set it beside our combined accuracy.** Different dataset — VeReMi
Extension, which the NextGen authors themselves measure as easier (§1's Table III
block). SMOTE is applied post-split on per-message rows. **Cite it as where the
field sits on Extension, not as a target we missed.**

**One number of theirs IS worth citing: 41.76 ms per-message inference latency**
[P]. It is the only published per-message inference cost among all six papers,
and therefore the only external anchor for our measured **1.6–1.7 ms** Stage 2
pass under a 1-core quota [M]. **Different hardware and a different task — cite
as feasibility context, never as a speed win.** Their reported 0.19% missed-
attack and <0.05% false-alarm rates are on that same easier dataset.

---

## 7. The positioning paragraph, in one place

The gap this work fills, stated against the six papers rather than in the
abstract:

- **CaTch** is the reference MDS on our dataset and we beat it on 14 of 15
  shared attacks — while solving the harder task (naming, not just detecting).
- **Gurjar** is the closest FL-VANET work, shares our framework, and independently
  prefers FedProx — but has **no adversarial clients at all**.
- **FL-TP** shows a naive aggregator collapsing past 50% penetration on a
  different task, which is the failure our Byzantine work characterises directly.
- **Rathweg** supplies the automotive PQC cost model and the FALCON rationale;
  we match their parameter sizes exactly but have never run on their silicon.
- **Roy** and **VeMisNet** are context, each with a stated category mismatch —
  binary-on-balanced-data and easier-dataset respectively.

**So: nobody in this set combines misbehaviour detection, federated learning with
a real adversary, and post-quantum crypto-agility on the current dataset.** That
is the claim, and every clause of it is supported by a paper in this file.
