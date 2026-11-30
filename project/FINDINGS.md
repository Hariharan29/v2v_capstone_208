# V2V-FL-CryptoAgility — Consolidated Findings

Everything established to date, with values and the reasoning behind each.
`BUILD_PLAN.md` is the chronological record (Parts E–H.19); this document is
the *organised* view, written to be read once rather than reconstructed from
120 sections.

**Last updated:** 2026-08-05, after the threshold-0.995 runs (H.19).

---

## 0. How to read every number here

| tag | meaning |
|---|---|
| **[M]** | measured by us on real operations / real runs |
| **[P]** | published in one of the three base papers |
| **[R]** | reported by a vendor or third party, **not verified by us** |
| **[E]** | estimated by us from architecture + clock — always a range |

Two claims are **not defensible** and must never appear:

1. *"We beat Paper 3's latency."* We never ran on their silicon.
2. *"Our 95.64% beats Paper 2's 88.7%."* That is a 16-class number against a
   binary one — a category error. §2.3 gives the correct comparison.

---

## 1. What the system is

A decentralised V2V intrusion-detection system with post-quantum
crypto-agility. Each vehicle container independently detects attacks, switches
its own crypto mode, and federates a shared detection model. No central
gateway, no shared crypto manager.

**Three subsystems:**

| subsystem | what it does | status |
|---|---|---|
| IDS | 2-stage cascade: LightGBM binary gate → PyTorch TCN 14-way subtype | trained, validated |
| Crypto-agility | ECDSA/AES ↔ FALCON-1024/XChaCha20, hybrid PQC key agreement | implemented, audited |
| Federated learning | Flower + Krum + FedProx, Stage 2 only | implemented, validated |

**Data:** VeReMi NextGen (2026), 4 scenarios (highway_2/7, urban_2/7),
~15 GB flattened parquet. Runtime **replays real recorded traffic** — nothing
is synthesised. Only the **Test** split is used at runtime, which the IDS never
trained on.

**Three class counts that are routinely confused:**
`N_CLASSES` = 16 (Benign + 15 attacks) · `N_ATTACK_CLASSES` = 15 ·
`N_STAGE2_CLASSES` = 14 (excludes `trafficCongestionSybil`, which is
structurally unwindowable — every phantom identity sends ~1 message).

---

## 2. IDS detection — offline (the trained model)

Full 4-scenario training run, 2026-08-04. Held-out **Test** split,
**n = 4,600,344** messages, malicious rate 0.1779.

### 2.1 Stage 1 — LightGBM binary gate [M]

Calibrated threshold **0.9635**.

| metric | value |
|---|---|
| accuracy | **0.9459** |
| precision (malicious) | **0.9611** |
| recall (malicious) | **0.7252** |
| F1 (malicious) | **0.8266** |
| ROC AUC | **0.9273** |

Confusion matrix: TN 3,757,873 · FP 24,046 · FN 224,933 · TP 593,492

**The single most important number here is FN = 224,933.** Those malicious
messages pass the gate unflagged, so Stage 2 never sees them. This is the hard
ceiling on every downstream detection result — no Stage 2 improvement can
recover them.

### 2.2 Stage 2 and combined [M]

- Stage 2 TCN, 14-way subtype: macro F1 **0.8766**, **zero collapsed classes**
- Combined 16-way: accuracy **0.9564**, weighted F1 **0.9459**,
  **macro F1 0.7688**

**Always quote macro beside weighted.** The 0.77/0.95 gap is not noise — it is
two classes failing outright:

| class | F1 | why |
|---|---|---|
| `timeDelayAttack` | **0.000** | Stage 1 recall failure |
| `positionMirroring` | **0.177** | Stage 1 recall failure |

Both fail at Stage 1, so they never reach Stage 2. This is a gate problem, not
a classifier problem.

### 2.4 vs CaTch on VeReMi NextGen — the like-for-like comparison [M] vs [P]

**This is the strongest comparison in the project** and it was only possible
after the reference-paper set changed (H.41). Hermann et al.'s dataset paper
evaluates **CaTch**, a nine-detector plausibility MDS, on **the same 15
attacks and the same Test split we run on**, with thresholds optimised per
scenario. Their Table II is per-attack, per-scenario.

**State the task difference every time.** CaTch's per-attack F1 is *binary
detection of that attack vs benign*. Ours must also **name** the attack among
15. Ours is the harder task, so a favourable comparison is conservative — but
it is not a free win and must not be presented as one.

| attack | CaTch mean F1 | ours (V1) | delta |
|---|---|---|---|
| `feignedBraking` | 0.045 | 0.881 | +83.6 pp |
| `timeDelayAttack` | 0.068 | 0.000 | -6.8 pp |
| `accelerationMultiplication` | 0.077 | 0.885 | +80.8 pp |
| `suddenStop` | 0.098 | 0.847 | +74.9 pp |
| `positionMirroring` | 0.145 | 0.172 | +2.7 pp |
| `trafficCongestionSybil` | 0.253 | 0.624 | +37.1 pp |
| `dataReplay` | 0.320 | 0.868 | +54.8 pp |
| `dosAttack` | 0.323 | 0.999 | +67.7 pp |
| `suddenConstantSpeed` | 0.330 | 0.576 | +24.6 pp |
| `constantSpeedOffset` | 0.508 | 0.874 | +36.6 pp |
| `reversedHeading` | 0.565 | 0.996 | +43.1 pp |
| `constantPositionOffset` | 0.667 | 0.810 | +14.3 pp |
| `randomSpeedOffset` | 0.748 | 0.987 | +23.9 pp |
| `zeroSpeedReport` | 0.790 | 0.957 | +16.7 pp |
| `randomPositionOffset` | 0.902 | 0.999 | +9.7 pp |
| **mean over attacks** | **0.389** | **0.765** | **+37.6 pp** |

**Better on 14 of 15 shared attacks.**

**H.86 — THIS TABLE WAS REGENERATED, and the previous one was stale.** The
earlier version gave `positionMirroring` 0.131, `suddenStop` 0.928 and
`trafficCongestionSybil` "not in our eval", and its 14-attack mean was 0.7714 —
which is where the long-quoted "better on 12 of 14, mean 0.771" came from. That
claim was SELF-CONSISTENT with the old table; the table itself matched neither
V0 nor V1 in `benchmark/our_offline_results.py`, so it came from a third,
intermediate run. This is exactly the failure H.42 warns about: numbers taken
from a notebook's saved output cells rather than from `gbt-tcn-v1.log`, the
complete run that produced the shipped artifacts.

Every value above is now generated from `our_offline_results.V1_PER_CLASS` and
`paper_reference.catch_mean_f1`, the same two modules `benchmark_ids.py` reads,
so the table and the report cannot disagree. **Two figures changed direction:**
`positionMirroring` was recorded as a loss (-1.4 pp) and is a small win
(+2.7 pp), and `trafficCongestionSybil` was excluded entirely but is scored
offline by the section-8b relational classifier (+37.1 pp). Those two are the
whole of the 12-of-14 -> 14-of-15 difference.

Excluding `trafficCongestionSybil` — defensible, since it is named by the
relational classifier rather than by Stage 2 — gives **13 of 14 at mean 0.775**.
Quote one form or the other and say which.
The gains are largest exactly where
CaTch is blind: `feignedBraking` +83.3 pp, `suddenStop` +83.0 pp,
`accelerationMultiplication` +79.0 pp — the temporal and acceleration attacks
the paper says CaTch cannot assess ("CaTch does not sufficiently assess
temporal or acceleration consistency").

**The two we lose, read honestly:**

- `timeDelayAttack` — ours **0.000** vs CaTch **0.068**. We are *below* them.
  Both are effectively undetected, and their best scenario reaches only 0.13.
- `positionMirroring` — ours **0.131** vs CaTch **0.145**. Also below, also
  both failures.

This reframes L10-adjacent reporting: our two headline failures are failures
of the dataset authors' own reference detector too. That is "an open problem
on this dataset", **not** "a tie" and **not** "a defect unique to us".

**Dataset difficulty is measured, not asserted** (their Table III, same
detector on both datasets): `constantPositionOffset` F1 0.90 -> 0.56,
`randomSpeedOffset` 0.91 -> 0.75, `suddenStop` 0.69 -> 0.02 moving from VeReMi
Extension to NextGen. Cite this whenever our numbers are set beside a paper
reporting 99%+ on Extension.

Reproduce: `python3 benchmark/benchmark_ids.py`.

### 2.5 V0 vs V1 — like for like, +0.93 pp [M]

**Corrected twice; this is the settled version (H.42).** An earlier draft
claimed the two were not comparable (16-way vs 15-way). That was an artefact of
transcribing the wrong V1 run.

`gbt-tcn_v1.ipynb` is the training file that produced the model. It was executed
twice: `gbt-tcn-v1.log` is the console log of the COMPLETE run — its Stage 1 Test
line and 0.9681 threshold match `model/stage1_metrics_*.json` exactly — while the
notebook's own saved output cells are leftovers from an earlier partial execution
(8 of 13 cells, section 8b absent) and do not match. Transcribe from the log.

**Both shipped runs are 16-way**, both include `trafficCongestionSybil` via the
section-8b relational classifier:

| | V0 | V1 | delta |
|---|---|---|---|
| combined accuracy | 0.9564 | 0.9563 | −0.01 pp |
| combined **macro F1** | 0.7688 | **0.7782** | **+0.93 pp** |
| combined weighted F1 | 0.9459 | 0.9458 | −0.01 pp |
| Stage 2 macro F1 (isolated) | 0.8766 | **0.8967** | +2.01 pp |
| Stage 1 recall | 0.7252 | 0.7172 | −0.80 pp |

**It is a redistribution, not a lift.** Per class:
`suddenConstantSpeed` **+15.7 pp**, `zeroSpeedReport` **+6.8 pp**,
`constantSpeedOffset` +2.8 pp — against `suddenStop` **−6.7 pp**,
`trafficCongestionSybil` −2.0 pp, and small losses elsewhere. Accuracy and
weighted F1 are flat to three decimals; the gain lives entirely in the
macro average, i.e. in the rarer classes.

Quote **+0.93 pp macro F1** and say it is a redistribution. Reproduce with
`benchmark/benchmark_ids.py`; the values live in
`benchmark/our_offline_results.py`.

### 2.3 vs Paper 2 (VeReMi preprocessing, Random Forest) — the ONLY like-for-like comparison

Paper 2's baseline is **binary** malicious-vs-benign. So is Stage 1. That is
the valid pairing.

> **H.94 CORRECTION.** This table reported **V0's** Stage 1 line. V0 is
> SUPERSEDED — the deployed model is V1, and `benchmark_ids.py` computes this
> comparison from V1. Both are shown; **quote the V1 column**. The verdict is
> MIXED under either, and the recall gap is slightly WIDER under V1.

| metric | **ours, V1 (deployed)** [M] | ours, V0 (superseded) [M] | Paper 2 [P] | V1 delta |
|---|---|---|---|---|
| accuracy | **94.37%** | 94.59% | 88.70% | +5.67 pp better |
| precision | **95.51%** | 96.11% | 87.10% | +8.41 pp better |
| recall | **71.72%** | 72.52% | **90.30%** | **−18.58 pp worse** |
| F1 | **81.92%** | 82.66% | **88.70%** | **−6.78 pp worse** |

**And Paper 2 has a SECOND column.** 0.887 is on a set downsampled so every
category matches the smallest; on the original class distribution the same model
gets **0.734 / 0.682 / 0.716 / 0.698**. Our figures are natural-distribution, so
the honest like-for-like is that column. Say which one any comparison uses.

**Verdict: mixed, and the recall gap is the honest headline.** Our gate is
tuned for precision — it raises few false alarms but misses ~27% of attacks.
Never quote the accuracy gain without the recall regression.

---

## 3. IDS detection — runtime (Docker, real containers)

Offline metrics describe the model. Runtime metrics describe the *system*, and
they differ because runtime introduces the replay-pairing problem (§6.1).

### 3.1 Run history [M]

All runs: 10 vehicles + 1 attacker + FL server + Redis, unless noted.

| run | date/config | verdicts | TP | FP | precision | Stage 2 share |
|---|---|---|---|---|---|---|
| 2 | 15m55s, thr 0.9635 | 2,601 | 1,957 | 644 | 0.752 | 2154/447 = 83% |
| 3 | 4m49s, H.15 downgrade gate | 50 | 40 | 10 | 0.800 | 8/42 = **16%** |
| 4 | 9m29s, constrained, H.16 | 844 | 681 | 163 | 0.807 | 643/201 = 76% |
| 5 | 10m39s, threshold change **failed** | 2,315 | 1,340 | 975 | 0.579 | — |
| 6 | 12m36s, **thr 0.995**, constrained | 634 | 589 | 45 | **0.929** | 505/129 = 80% |
| 7 | 9m04s, **thr 0.995**, **4 vehicles**, no FL | 403 | 397 | 6 | **0.985** | 350/53 = 87% |

**6-vehicle series (H.27/H.28/H.35), all threshold 0.995 unless noted.** These
supersede runs 2-7 for any precision or FP claim: every earlier run was
measured under at least one of the single-campaign attacker defect (H.26),
gapless campaigns (H.26.7), count-only Krum validity (H.24), or host CPU
oversubscription (§7.2).

| run | model | thr | min | TP | FP | precision | FP/min |
|---|---|---|---|---|---|---|---|
| run1_v8 | V0 | 0.995 | 18.6 | 2,327 | 15 | **0.9936** | 0.81 |
| run2_v8 | V0 | 0.995 | 23.9 | 5,066 | 34 | **0.9933** | 1.42 |
| run3_v8 | V0 | 0.995 | 25.6 | 4,857 | 80 | 0.9838 | 3.12 |
| run1_v9 | **V1** | 0.9681 | 42.4 | 6,003 | 414 | 0.9355 | 9.77 |
| **run2_v9** | **V1** | **0.995** | 42.1 | 7,008 | 123 | **0.9828** | **2.92** |

`run1_v9` is at V1's own calibrated threshold (0.9681) and is NOT comparable to
the rest — a lower gate raises both detection and false positives by
construction. `run2_v9` is the matched-threshold comparison (§6.6).

Ground truth is the container role in the sender id (`attacker_*` vs
`vehicle_*`), so TP/FP are exact, not inferred.

### 3.2 Runtime recall — NOT derivable before H.26; derivable now [M]

For every run up to `run1_v7` this section read "runtime recall is not
reported, deliberately": vehicles log verdicts, not a denominator, so any
recall figure would have been invented.

**H.26 changed that.** The attacker now logs each campaign as
`Starting REAL '<class>' replay for N messages`, which IS the denominator —
`N x n_receivers`, since Redis broadcast delivers every BSM to every vehicle
and each classifies independently.

The arithmetic self-validates: in `run1_v8`, `constantSpeedOffset` produced
**666 detections from 111 messages = exactly 6.00 per message** across a
6-vehicle fleet. Every receiver caught every message.

**Two 6-vehicle runs, threshold 0.995. COMPLETED campaigns only** — the last
campaign of every run is cut off when the operator stops the containers, and
including it understates that class badly (`suddenConstantSpeed` got 20 s of a
195-message campaign and scored 0.0%). A campaign is complete iff it has a
matching `Campaign N ended` line.

| class | run | sent | possible | detected | **rate** | named right | offline F1 |
|---|---|---|---|---|---|---|---|
| `constantSpeedOffset` | 1 / 2 | 111 / 282 | 666 / 1692 | 666 / 1688 | **100.0% / 99.8%** | 43% / 37% | — |
| `randomSpeedOffset` | 1 / 2 | 189 / 339 | 1134 / 2034 | 1051 / 1904 | **92.7% / 93.6%** | 97% / 92% | — |
| `reversedHeading` | 1 / 2 | 113 / 115 | 678 / 690 | 551 / 597 | **81.3% / 86.5%** | 51% / 48% | — |
| `accelerationMultiplication` | 2 | 108 | 648 | 444 | **68.5%** | 64% | — |
| `suddenStop` | 2 | 181 | 1086 | 429 | **39.5%** | 26% | — |
| `positionMirroring` | 1 | 133 | 798 | 20 | **2.5%** | 10% | **0.177** |
| `timeDelayAttack` | 1 | 102 | 612 | 18 | **2.9%** | 0% | **0.000** |
| **all** | 1 / 2 | 648 / 1025 | 3888 / 6150 | 2306 / 5062 | **59.3% / 82.3%** | — | — |

**The three classes present in both runs replicate to within 0.2-5.3 pp**
(100.0/99.8, 92.7/93.6, 81.3/86.5) under independent random class draws and
different campaign lengths. Per-class runtime detection is a reproducible
measurement, not a single-run artefact.

The two aggregates differ (59.3% vs 82.3%) **only because of class mix** — run 1
drew both failing classes, run 2 drew neither. Quote per-class rates; the
aggregate is meaningless without the mix beside it.

**The two classes that fail offline fail at runtime, independently and by the
same mechanism.** §2.2 attributes `timeDelayAttack` (F1 0.000) and
`positionMirroring` (F1 0.177) to Stage 1 recall failures; here they are the
only two classes below 80%, at 1.9% and 2.5%. Nothing was tuned to produce
that agreement — it is the offline confusion matrix reappearing in live
containers.

**Three conditions this rests on**, all met in `run1_v8`:

1. **Zero replay discards.** A discarded message never reaches the IDS and
   would inflate the denominator. `run1_v8` discarded 0; a run with discards
   (e.g. `run1_v6`, 1,278) cannot use this method without subtracting them.
2. **Known receiver count.** 6 vehicles, all subscribed for the whole run.
3. **Windowing lag.** Stage 1 needs `WINDOW_SIZE=15`; the first ~14 messages
   of a campaign log `window only N/15`. Those still count as Stage 1
   detections, so the rates are marginally conservative, not inflated.

4. **Completed campaigns only.** The final campaign of a run is truncated
   whenever the operator stops the containers mid-flight, and it scores near
   zero for reasons that have nothing to do with detection.

Neither aggregate is comparable to Stage 1's offline Test recall (0.7252) —
the class mix differs from the Test split's, and as the two runs show, mix
alone moves the aggregate by 23 pp.

### 3.3 The threshold 0.995 result [M] — predicted, then validated

This is the strongest empirical result in the project: an operating point was
**derived from one run's probability distribution, predicted quantitatively,
and then confirmed by two independent runs.**

Reproduce any of it with:

```bash
python3 benchmark/threshold_analysis.py --predict <log.csv>
python3 benchmark/threshold_analysis.py --compare <baseline.csv> <new.csv>
```

#### 3.3.1 The prediction

From run 4 (thr 0.9635), the two populations separate cleanly — attacker
`stage1_prob` median **0.9999**, benign-FP median **0.9900**. That gap is what
makes a threshold choice viable at all:

| threshold | TP kept | FP kept | precision |
|---|---|---|---|
| **0.9635** (calibrated) | 100.0% | 100.0% | 0.807 |
| 0.99 | 89.7% | 51.5% | 0.879 |
| **0.995** | **85.6%** | **21.5%** | **0.943** |
| 0.999 | 71.4% | 3.1% | 0.990 |
| 0.9995 | 65.9% | 0.6% | 0.998 |

#### 3.3.2 The validation

Like-for-like — run 4 vs run 6, same fleet size, same attack (`dosAttack`),
threshold the only variable. **Rates are per-minute**: run lengths differ
(9.5 vs 12.6 min) and comparing raw counts would have flattered the result.

| | 0.9635 | 0.995 | kept | **predicted** |
|---|---|---|---|---|
| FP | 17.2 /min | 3.6 /min | **20.8%** | **21.5%** |
| TP | 71.8 /min | 46.7 /min | 65.1% | 85.6% |
| precision | 0.807 | **0.929** | — | **0.943** |

**FP suppression and precision landed within ~1 pp of prediction.** The method
transferred, which is itself worth reporting.

**TP retention (65% vs 86%) is confounded, not necessarily worse.** Run 6 lost
**1,222 messages to replay rejection** under CPU starvation (§7.2); a message
that never reaches the IDS cannot become a true positive either. The
prediction assumed every message arrives. Treat 65% as a lower bound and
re-measure unstarved.

#### 3.3.3 Both 0.995 runs in full

| | run 6 | run 7 |
|---|---|---|
| fleet | 10 vehicles | **4 vehicles** |
| FL | enabled | disabled |
| attack replayed | `dosAttack` | `feignedBraking` |
| duration | 12.6 min | 9.1 min |
| verdicts | 634 | 403 |
| TP / FP | 589 / 45 | 397 / 6 |
| **precision** | **0.9290** | **0.9851** |
| FP rate | 3.6 /min | **0.7 /min** |
| Stage 2 share | 505/634 = 80% | 350/403 = **87%** |
| subtype named correctly | 15.8% | **52.4%** |
| subtype `unknown` | 19.9% | 13.4% |
| replay rejections | **1,222** | **0** |
| crypto escalate/revert | 65 / 55 | 15 / 11 |
| wire-version / signature failures | 0 | 0 |

Subtype naming is **not** comparable across the two — different attack classes.
On run 7 the named verdicts split 208 `feignedBraking` (correct) vs 136
`accelerationMultiplication`, i.e. 60.5% of *named* verdicts correct.

#### 3.3.4 0.995 is near the knee — raising further gives little

Re-deriving the curve *from the 0.995 runs themselves* shows the surviving
false positives are high-confidence, not marginal:

| run | attacker median | benign-FP median | at 0.999 → |
|---|---|---|---|
| run 6 (10 veh) | 0.9998 | **0.9973** | TP 74.0%, FP 33.3%, prec 0.967 |
| run 7 (4 veh) | 0.9999 | **0.9970** | TP 86.1%, FP 0.0%, prec 1.000 |

At 0.9635 the benign median was 0.9900 — well separated. At 0.995 it is
0.9970–0.9973, i.e. the *remaining* FPs sit right on top of the attacker
distribution. Going to 0.999 costs 14–26% of true positives to remove a
further two-thirds of an already-small FP population.

> Run 7's "0.0% FP kept / precision 1.000" is **6 samples**. Do not quote it
> as a clean sweep — it is not statistically meaningful, and run 6's 33.3% on
> 45 samples is the more trustworthy figure.

**Conclusion: 0.995 is close to the knee of the curve.** Further tightening
trades real detection for diminishing precision gains.

#### 3.3.5 Reporting position

Quote **0.9635** as the model's *calibrated* operating point, and present
§3.3.1–3.3.4 as a **measured precision/recall trade-off on live traffic**.
That is a stronger and more honest result than silently adopting whichever
threshold flatters the numbers. Both operating points are real; showing the
curve shows you understand the model.

**Figure:** `benchmark/results/fig3_threshold_operating_point.png` — the
probability separation (left) and the trade-off curve above 0.995 (right),
both from real run data.

### 3.4 Family-level naming — measured, and now logged [M]

Exact subtype naming is the weakest runtime number in this project. Grouping
the SAME predictions into the five behavioural families of
`common/class_taxonomy.py::ATTACK_FAMILY` recovers most of the loss.

Measured on `docker-logs-run2_v9_6Vehicles_Calibrated995.csv`, 6,815 named
verdicts attributed to the campaign in flight (`unknown` excluded):

| class | n | exact | **family** |
|---|---|---|---|
| `dosAttack` | 1709 | 97.2% | 97.2% |
| `feignedBraking` | 874 | 96.8% | 96.8% |
| `dataReplay` | 967 | 96.7% | 96.7% |
| `randomSpeedOffset` | 896 | 93.3% | 93.4% |
| `accelerationMultiplication` | 1394 | 83.1% | 86.2% |
| `suddenConstantSpeed` | 918 | **0.0%** | **90.4%** |
| `positionMirroring` | 57 | 3.5% | 7.0% |
| **all** | **6815** | **79.8%** | **92.7%** |

**+12.9 pp, and it is concentrated, not spread.** Five of the seven classes are
unchanged — for those the subtype IS the answer. The entire gain comes from
`suddenConstantSpeed`, which the model never names correctly and places in the
right family 90.4% of the time: it is confidently seeing *speed falsification*
and picking the wrong sibling. Reporting only the subtype threw that away.

`positionMirroring` is the honest counter-example: 3.5% -> 7.0% changes nothing,
because it fails at Stage 1 (§2.2, offline F1 0.177) and is confused with
`reversedHeading` — a **different** family. Family reporting does not rescue a
class the detector genuinely cannot see.

**Both are now logged per message** (BUILD_PLAN H.38), appended to the two
existing console lines:

```
[IDS] sender=attacker_01 class='constantSpeedOffset' stage1_prob=0.9972
      stage2_conf=0.4131 family='SpeedFalsification' family_conf=0.9402
```

`family_conf` is the **sum of the Stage 2 softmax over the winner's family**,
not the winner's own probability — the model's actual belief in the family. It
is >= the exact confidence by construction, which is why a line can read 41%
subtype / 94% family. That divergence is the signal.

**Caveats.** These are the same predictions scored two ways, on one run, one
class mix; the aggregate moves with the mix exactly as §3.2's does — quote
per-class. Family accuracy is bounded below by exact accuracy by construction,
so "family >= exact" is arithmetic, not a result; the finding is the SIZE and
the CONCENTRATION of the gap. And per H.37 this five-way grouping is **ours**
and is not comparable to FL-TP's five attack subtypes.

Runs captured before H.38 have no family field. `analyse_sweep.py` reports
their family accuracy as `-` (None), never 0% — see H.38.4.

---

---

## 4. Cryptography — what is implemented

### 4.1 The per-mode stack (read from `crypto_switch.py`, not assumed)

| | MODE_NORMAL (steady state) | MODE_SECURE (transient, 20–40 s/incident) |
|---|---|---|
| per-message signature | ECDSA P-256 | **FALCON-1024** |
| payload cipher | AES-256-GCM | XChaCha20-Poly1305 |
| key agreement (**per message**) | ECDH P-256 + ML-KEM-768 | ECDH P-256 + ML-KEM-1024 |
| BSM cadence | 0.1 s (10 Hz) | 0.5 s (2 Hz), by design |

Continuous in both modes: a **FALCON-512 epoch beacon** every 10–15 s
endorsing this vehicle's ECDSA *and* FALCON-1024 keys. Identity keys
(ECDSA + FALCON-1024) rotate **every beacon**; the FALCON-512 root never
rotates.

Both modes are **hybrid** — classical ECDH *and* post-quantum KEM — so ECC is
not a fallback. Breaking either alone yields nothing.

### 4.2 Cost placement — verified in code

| cost | frequency |
|---|---|
| signature keygen | once at boot, then per beacon rotation |
| ECDH + KEM agreement | **per message**, both modes, both directions |
| signature sign / verify | **per message** |
| AEAD encrypt / decrypt | **per message** |
| FALCON-512 beacon | once per epoch (10–15 s) — the only per-epoch work left |

### 4.3 Measured latency [M] — MEDIAN of 200 iterations

> **H.98: this section is measured on `Harsha-3`** (Linux-6.18.33.2-microsoft-standard-WSL2-x86_64-with-glibc2.39),
> the SAME machine every runtime figure in §20-§23 came from — the first time
> the crypto and runtime sections of this project describe one host.
> pqcrypto 0.3.4, cryptography
> 50.0.0, PyNaCl 1.6.2.
> **MEDIANS, not means** (H.96): FALCON signing is rejection-sampling based, so
> the mean chases a heavy tail. The sustained-LOAD model in §8 keeps the mean,
> because total CPU time over N messages is N x the mean.
> Three earlier records disagreed by up to 60% and named no host; they are
> retired to `benchmark/results/superseded/` — see §29.3 and table T40.

**Primitives Paper 3 publishes:**

| operation | keygen | sign / encap | verify / decap |
|---|---|---|---|
| ML-KEM-768 | 0.031 | 0.034 | 0.042 |
| ML-KEM-1024 | 0.044 | 0.048 | 0.059 |
| FALCON-512 | 8.232 | 2.522 | 0.024 |
| FALCON-1024 | **23.111** | **5.509** | 0.049 |

**Primitives Paper 3 does NOT publish — our contribution.** These constitute
all of MODE_NORMAL, both ciphers, and the entire receive path:

| primitive | ms | role |
|---|---|---|
| ECDSA P-256 sign / verify | 0.0164 / 0.0430 | MODE_NORMAL per-message |
| ECDH P-256 keygen | 0.0077 | per-message ephemeral |
| ECDH P-256 exchange | 0.0310 | **both modes, per-message (rx)** |
| AES-256-GCM enc / dec | 0.0004 / 0.0003 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 enc / dec | 0.0019 / 0.0019 | MODE_SECURE cipher |

**End-to-end through the real module:**

| | sign+encrypt | verify+decrypt | wire |
|---|---|---|---|
| MODE_NORMAL | 0.110 ms | 0.147 ms | 1,982 B |
| MODE_SECURE | 5.722 ms | 0.168 ms | 6,542 B |

**Quote the escalation ratio WITH its definition — the two differ by more than
2x and an unlabelled figure invites the reader to assume the other:**

| what escalation costs | normal | secure | ratio |
|---|---|---|---|
| send path (sign + encrypt) | 0.110 ms | 5.722 ms | **52x** |
| round trip (send + receive) | 0.257 ms | 5.890 ms | **23x** |
| wire bytes | 1,982 | 6,542 | **3.3x** |

The cost is **almost entirely FALCON-1024 signing** — verification is *cheaper*
in secure mode and the KEM is negligible in both. That conclusion has held
across all four recorded runs and three different sample sizes.

> FALCON signing is rejection-sampling based and genuinely variable. At 200
> iterations its spread is now bounded rather than guessed: sd/mean
> 6.7% for FALCON-1024 sign. The sub-100 us primitives show much
> larger relative spread (up to 60%) because a single context switch doubles
> the sample — which is exactly why the median is reported.

Per-message key agreement: **0.065 ms normal / 0.079 ms secure**.

### 4.4 Parameter-set parity with Paper 3, Table 1 [M] vs [P]

| algorithm | field | ours | paper | |
|---|---|---|---|---|
| FALCON-512 | public key | 897 | 897 | **exact** |
| FALCON-512 | private key | 1281 | 1281 | **exact** |
| FALCON-1024 | public key | 1793 | 1793 | **exact** |
| FALCON-1024 | private key | 2305 | 2305 | **exact** |
| FALCON-512 | signature | 654–658 | 666 | variable-length by design |
| FALCON-1024 | signature | 1260–1267 | 1280 | variable-length by design |
| ECDSA P-256 | signature | 71 | 64 | ours DER, paper raw r‖s |

**Key-size parity proves identical parameter sets** — the precondition for any
cross-hardware projection meaning anything. FALCON signature length genuinely
varies per signature; ours moved between runs (658 / 1266 on the current
`Harsha-3` record).

**These sizes are the one part of §4 that NEVER moved.** Across four recorded
runs on at least two different machines, at 5, 60 and 200 iterations, every key
size and both wire payloads are byte-identical. That is what makes them safe to
compare against a published table, and it is what identified the latency
disagreement as a HOST difference rather than a code difference (§29.3).

Also measured: ML-KEM-768 pk/sk/ct 1184/2400/1088; ML-KEM-1024 1568/3168/1568.

### 4.5 MTU consequence

MODE_SECURE's **6,542 B** payload **fragments into 5 datagrams** on a 1500 B
Ethernet MTU, and still fragments on CAN-XL (2048 B). Paper 3's TI TM4C1294
hybrid IKEv2 precedent deliberately kept its +42% growth *under* the MTU to
avoid this. We are well past it. Not a defect — a consequence of FALCON-1024
signatures plus hybrid KEM material — but it belongs in the paper as a stated
cost.

---

## 5. Cryptography — security audit

### 5.1 Correct and defensible

1. **Real crypto, never mocked.** PQClean via `pqcrypto`; exact parameter
   parity (§4.4).
2. **Genuinely hybrid in both modes.** ECDH *and* KEM combined via HKDF.
3. **Encrypt-then-sign over everything transmitted.** The signature covers
   `ciphertext + nonce + eph_pub + kem_ct + timestamp`, so parts cannot be
   mixed between valid messages. Verified: tampering `kem_ct` is rejected.
4. **Verify before decrypt.** A forged message never reaches the AEAD.
5. **Fail-closed throughout.** Every error path returns `None`; no partial
   results, no plaintext on failure.
6. **HKDF domain separation per mode**, preventing cross-mode key confusion.
7. **Per-message keys eliminate the AES-GCM nonce-reuse bound.** Each AEAD key
   now encrypts exactly one message, so random-96-bit-nonce collision is
   structurally impossible rather than merely improbable.
8. **Identity returned as a `(pub, priv)` tuple**, so rotation cannot split the
   pair mid-signature — verified across live rotations.

### 5.2 Fixed during this work

| # | issue | fix |
|---|---|---|
| 1 | **The epoch beacon was write-only** — published by all, subscribed by none. `verify_epoch_beacon()` was reachable only from tests, so the Phase 8b property bounding an ECDSA break to one epoch was **inert at runtime since it shipped**. | `vehicle.py` now subscribes and verifies |
| 2 | Beacon endorsed only ECDSA, leaving the secure-mode identity unanchored and unrotatable | beacon now endorses `falcon1024_pub` too |
| 3 | Blacklist keyed on the *rotating* per-message key — an attacker could shed it by rotating | keyed on the **stable FALCON-512 root**, with fallback to raw `sig_pub` when no beacon seen |
| 4 | `_identity_root` grew unboundedly (70 MB/day at 10 peers, **1.4 GB/day at 200**, against a 2 GB container limit) | bounded ring, K=9 generations per root → **347 KB at 10 peers, 6.8 MB at 200**, constant |
| 5 | `sign_and_encrypt()` blocked the asyncio event loop (73 ms on S32G3 = 42% of wall-clock) | dispatched via `run_in_executor`; verified `pqcrypto` releases the GIL |
| 6 | Shared crypto state raced once signing moved off-loop — **measured: 16 threads produced 16 distinct epochs** where 1 was intended | `_state_lock` (RLock), scoped to cache access only |
| 7 | BSM cadence was emergent and hardware-dependent (5.78 Hz on S32G3, 4.30 on RPi2, 8.26 on the dev host) | explicit: 10 Hz normal, 2 Hz secure, with elapsed-time compensation |
| 8 | No replay protection — a captured message verified indefinitely | signed timestamp, ±30 s window |
| 9 | No wire-version field; H.10's beacon change would have failed silently across a mixed fleet | `WIRE_FORMAT_VERSION = 3`, loud rejection on skew |
| 10 | Rotation activated keys *before* beaconing them, leaving a window where peers had no binding | two-phase: **prepare → beacon → commit** |

### 5.3 Open limitations — documented, deliberately not fixed

**No PKI.** `sig_pub` is self-certifying: anyone can mint a keypair and be a
"legitimate" sender. The beacon binds leaf keys to a root, but nothing binds a
root to a real vehicle. A blacklisted attacker who mints a fresh root is simply
a new vehicle. **This is the foundational limitation — every identity claim
rests on it.** It is an open problem in V2X generally; most work assumes an
external PKI.

**Shared network keys — no insider confidentiality.** Every vehicle holds the
same ECDH/Kyber private keys. **Verified empirically:** a separate process
decrypted another's traffic. Any fleet member, including the attacker
container, can read all BSM traffic and all FL weight updates.

This is **not a defect** — broadcast V2X has no insider confidentiality by
construction, since messages go to every subscriber rather than one recipient.
Integrity and authenticity are the achievable goals, and they hold. State it
that way.

**Replay is bounded, not eliminated.** A message can still be replayed freely
inside the 30 s window. A seen-nonce cache would give exactness but
reintroduces the unbounded-memory problem fixed in 5.2 #4. The window sits
under `BLACKLIST_TTL_SECONDS` (60 s) so a replay can never outlive the
blacklist entry covering its sender. Assumes NTP-class clock sync.

**Downgrade gates trust, not observation.** An escalated vehicle accepts
weaker-tier traffic but marks it `downgraded` and records it distinctly in the
attack log. Detection deliberately still runs on it — gating detection would
hand an attacker a trivial evasion (send MODE_NORMAL, never be flagged). See
§7.1 for why the stricter version was reverted.

---

## 6. L10 — runtime false positives: CLOSED as a CHARACTERISED LIMITATION

> **FINAL STATUS (2026-08-10). This limitation is CLOSED. No further work is
> planned or recommended.** The cause is identified and measured; the remedy is
> out of scope and is recorded as future work in BUILD_PLAN H.52.5.
>
> **What it is.** Benign vehicles are occasionally flagged at runtime. The rate
> is reproducible in AGGREGATE (0.55-0.71 FP per vehicle-minute under a fixed
> attack mix, two identical runs) and ERRATIC per receiver (Pearson r = -0.104
> between the same two runs). Quote the aggregate with its configuration
> attached; never quote a single number as a property of the model.
>
> **Cause, measured on both sides.** `dt_sender` is computed from the dataset's
> SIMULATED receive time in training and from WALL CLOCK at runtime. Training is
> a metronome at 1.0 s (99.6% in-band, p99 = 1.0013 s); runtime is a smear
> (68-71% in-band), with 13.6-14.4% of observations in the 0.05-0.8 s range
> where training has EXACTLY ZERO. The three `dt_sender*` features carry 13.08%
> of Stage 1's split gain, and per-receiver timing dispersion correlates
> **r = +0.967 / +0.764** with per-receiver false positives across two
> independent runs.
>
> **Why it is a limitation of SIMULATION-TRAINED MDS, not a defect of this
> system.** ETSI EN 302 637-2 specifies CAM generation between
> `T_GenCamMin` = 100 ms and `T_GenCamMax` = 1000 ms, triggered by the sender's
> own dynamics (heading > 4 deg, position > 4 m, speed > 0.5 m/s). The dataset
> beacons at a fixed 1.0 s — `T_GenCamMax`, the SLOWEST LEGAL rate, as though
> every vehicle were stationary. A model trained on it will flag a
> standards-compliant vehicle that beacons faster because it is manoeuvring.
> The false-positive band we measure (0.05-0.8 s) lies INSIDE the standard's
> legitimate range.
>
> **Why it is not fixed.** The remedy is to train on standards-compliant beacon
> schedules. The dataset is a fixed-rate recording, so those schedules cannot be
> derived without fabricating messages that do not exist — re-timing the
> existing ones would leave position deltas inconsistent with the new intervals.
> That is a separate research effort, costed in H.52.5, and deliberately out of
> scope.
>
> **Five earlier attributions were tested and refuted** (intrinsic error rate,
> relative features, frame-invariance, absolute-position memorisation, the
> receiver's own state). Sections 6.1-6.9 are the record of that work and are
> retained for provenance. Section 6.10 states the confirmed mechanism.
>
> **Mitigation shipped:** the H.47 blacklist accumulation gate (3 detections in
> 10 s before any network action), which reduces what a false positive COSTS —
> blacklist precision 0.118-0.212 -> 0.40-0.55 — without reducing the rate.

> **STATUS CHANGED (H.47.2, 2026-08-10).** This section previously read
> "CHARACTERISED and CLOSED — no further work is indicated", attributing the
> residual rate to the detector's intrinsic error. That attribution rested on
> runtime (0.76% of benign traffic) matching the model's offline rate (0.64%).
> **Per-receiver attribution shows the match was coincidental.**
>
> In `run1_v12`, **one receiver produced 89% of all false positives** and
> flagged every other vehicle; across three runs the top receiver accounts for
> **67% / 58% / 56%** of false blacklistings. An intrinsic error rate would
> spread evenly across receivers. This does not.
>
> §6.2-6.6 below are retained as the record of what was tested; §6.8 states the
> current attribution. The BOUND in §6.5 still holds — it is the CAUSE that
> changed.

### 6.1 What it is

Benign vehicles are sometimes flagged as malicious at runtime, with no attacker
involved.

**Measured properly** (`run2_v9`, V1, threshold 0.995, 6 vehicles):
**123 false positives / 7,131 verdicts = 1.7%**, i.e. **2.92 FP/min**.

> An earlier version of this section said "~20-25% of runtime verdicts flag
> benign vehicles". That figure was measured at threshold 0.9635 on runs where
> the attacker was silent for most of the run (the single-campaign defect,
> H.26), which collapsed the TP denominator. It overstated the problem by more
> than an order of magnitude and should not be quoted.

### 6.2 What causes it [M]

Measured directly on the shipped booster with LightGBM SHAP contributions
(`benchmark/attribute_false_positives.py`, H.36) — signed, and reported as
false-positive push MINUS correctly-classified-benign push, so a feature that
lifts all benign rows equally cannot appear to explain the errors.

| group | share of the upward push |
|---|---|
| physics-consistency | **29.0%** |
| timing | 12.7% |
| road geometry | 10.1% |
| sender absolute position | **0.9%** |
| receiver-dependent (pairing) | **0.1%** |
| sender kinematics + rolling stats (ungrouped) | 47.2% |

Top individual: `sender_spd_roll_mean` 21.7%, `pos_consistency_error` 15.4%,
`pos_delta_mag` 11.5%, `sender_distance_to_road_edge` 10.1%, `dt_sender` 7.1%.

**Every top driver is the sender's OWN reported motion.** Benign vehicles whose
kinematics look atypical get flagged.

The mechanism links to §5: the benign floor of `pos_consistency_error` is
~1.08 m/s, and that floor is the dataset's **injected sensor noise** (confirmed
by `validate_range_rate.py --noise-audit`: every class carries it, none is
noise-free). Vehicles with noisier-than-average readings drift over the gate.

### 6.3 It is the model's ordinary error rate, not a runtime artefact [M]

| | false positives as a share of benign traffic |
|---|---|
| V0 offline, Stage 1 Test confusion matrix | 24,046 / 3,781,919 = **0.64%** |
| V1 offline, `highway_2` Test @ 0.9681 | 2,321 / 303,629 = **0.76%** |

**There is no runtime-specific inflation left to explain.**

### 6.4 Three hypotheses, three refutations

| # | hypothesis | refuted by | evidence |
|---|---|---|---|
| 1 | `relative_*` features are out-of-distribution because the harness pairs vehicles that never co-occurred | **H.35** | removed and retrained (V1); FP rate at matched threshold 2.92/min vs V0's 0.81-3.12/min — **unchanged** |
| 2 | a frame-invariant `range_rate_error` can replace them | **H.31** | loses 8 classes to 2 against `pos_consistency_error`, already the top feature at 22.9% gain; both apparent wins are receiver-staleness artefacts |
| 3 | absolute-position memorisation drives the FPs | **H.36** | 0.9% of the upward push, despite `sender_pos_x/y` being #2/#3 by split count |

Hypothesis 1's *mechanism* was real — subtracting coordinates across unrelated
SUMO maps is dimensionally meaningless — but it was wrong about the
consequence. Split count, likewise, turned out to be a poor proxy for
influence on the decision.

**The harness fixes B1/B2/B3 are cancelled.** Verified against the shipped
contract: **no feature in the V1 model depends on the sender/receiver
pairing.** V1 removed the ones that did, so pinning scenarios or clustering by
space and time cannot change a single verdict.

### 6.5 Bound, for the paper

> Residual false positives are driven by the sender's own kinematic and
> physics-consistency features (physics-consistency 29%, timing 13%, road
> geometry 10%), not by the replay harness's sender/receiver pairing (0.1%) or
> by memorisation of map coordinates (0.9%). The rate matches the detector's
> offline behaviour (0.76% vs 0.64% of benign traffic), so it is the model's
> intrinsic error rate rather than a runtime artefact. At threshold 0.995 on a
> 6-vehicle fleet this is **0.8-3.1 false positives per minute, or 1.7% of
> verdicts**.

### 6.6 Why no further work was indicated — SUPERSEDED

> Retained as the record of the reasoning that closed L10. It rested on the
> runtime rate (0.76%) matching the offline rate (0.64%); §6.8 and §6.10 show
> that match does not survive per-receiver and per-run analysis. Work IS
> indicated — see §6.10 and the instrumentation in H.50.4.

The remaining contributors — `pos_consistency_error`, `sender_spd_roll_mean`,
`sender_distance_to_road_edge` — are the features the detector fundamentally
depends on. Removing them would not trade error for accuracy; it would remove
the detector. The only lever that demonstrably moves the rate is the
**threshold** (17.2 FP/min at 0.9635 vs 0.8-3.1 at 0.995), which is a config
change, already applied, and already reported in §3.3.

### 6.7 Measurement caveat

H.36's attribution used `highway_2` only, 4 parquet files, 300 FP vs 300 TN.
A wider run (`--scenario all --max-fp 2000`) would tighten the percentages.
The 0.9%-vs-29% gap is far too large for sampling to flip and the group
ORDERING is what the conclusion rests on — but the exact shares should be
re-measured before being quoted as precise figures.

### 6.8 Attribution attempt 4 — the receiver's own state: REFUTED [M]

> **SUPERSEDED (H.50).** The concentration below is real. The attribution is
> not. The replay is deterministic — a vehicle id maps to one scenario and one
> recorded sender, every run — yet the SAME receiver replaying the SAME sender
> inverts between runs:
>
> | vehicle | sender | run2_v9 | run1_v12 |
> |---|---|---|---|
> | vehicle_02 | veh_2445 | **0** | **13** |
> | vehicle_05 | veh_23585 | **15** | **2** |
> | vehicle_03 | veh_25640 | 1 | **23** |
>
> Two vehicles on the SAME scenario also differ by 15x. A stable property of
> the receiver cannot produce that. See §6.10 for the current hypothesis.
>
> **CONFIRMED BY DESIGN (H.51).** Two runs with IDENTICAL configuration
> (6 vehicles, `ATTACK_MODE=randomPositionOffset`, ~27 min each) give
> **Pearson r = −0.104** between per-vehicle false-positive counts:
> `vehicle_02` went **61 → 0** and `vehicle_05` **0 → 51**, same scenario, same
> replayed sender, nothing changed. This is no longer an inference drawn from
> dissimilar runs.
>
> **Two nuances worth keeping.** Three of six vehicles ARE reproducible — two
> clean at 0/0, `vehicle_04` dirty at 39/35 — so a small deterministic
> component sits underneath a dominant run-conditional one. And the AGGREGATE
> is stable (116 vs 87 FPs, 1.3×) while its allocation is not: the signature of
> a roughly fixed FP budget distributed erratically, which is what a shared
> load-driven mechanism produces.
>
> **Methodology (H.51.0):** any cross-run per-vehicle comparison must key on
> `VEHICLE_ID`, not the container name. IDs come from a Redis `INCR` in
> connection order, so `vehicle-1` was `vehicle_02` in one run and `vehicle_01`
> in the other — keying by container compares different logical vehicles and
> produced a plausible but meaningless r = −0.300 on the first pass.

Per-receiver false positives, `run1_v12` (6 vehicles, threshold 0.995):

| receiver | FPs | share | replaying |
|---|---|---|---|
| **vehicle-2** | **228** | **89.1%** | **urban_7/Test/urban_7** |
| vehicle-5 | 22 | 8.6% | urban_2 |
| vehicle-1 | 0 | 0.0% | urban_2 |
| vehicle-3 | 1 | 0.4% | highway_7 |
| vehicle-4 | 3 | 1.2% | highway_2 |
| vehicle-6 | 2 | 0.8% | highway_7 |

Not a one-off. Measured on false BLACKLISTINGS, where per-receiver attribution
is recoverable from the CSV exports too:

| run | top receiver's share of false blacklistings |
|---|---|
| run1_v11 | 67% |
| run2_v9 | 58% |
| run1_v12 | 56% |

**Mechanism.** The only features that differ between two receivers evaluating
the SAME broadcast are `receiver_spd`, `receiver_acl`, `receiver_hed` and
`receiver_drivers_profile` — the receiver's own state. V1 deliberately kept
them (H.29: removing them makes every FL client's update byte-identical and
collapses Krum). A receiver whose own replayed trajectory sits in an unusual
region of feature space therefore scores every message it evaluates toward
malicious, regardless of who sent it — which is exactly the observed pattern of
one vehicle flagging all five others.

**This also explains the run-to-run variance** that the earlier attribution did
not. FP rate per vehicle-minute across runs spans 0.012 to 0.486, a 40x range,
with the same model and threshold. If the rate depends on which scenario a
container happens to draw, that variance is expected; under an intrinsic error
rate it is not.

**Consequences for what may be claimed:**

- Do NOT quote a single runtime FP rate as a property of the detector. Quote
  the range, and state that it is receiver-dependent.
- The §6.5 bound (0.8-3.1 FP/min at threshold 0.995, 6 vehicles) still holds as
  an observed range, but it is a property of the fleet composition, not of the
  model alone.
- The three refutations in §6.4 stand. This is a FOURTH explanation, not a
  contradiction of them: relative features, frame-invariance and absolute
  position were all tested and none is the cause.

**What would settle it:** run the same fleet twice with `REPLAY_SCENARIO`
pinned so every container replays the SAME scenario, then pinned to different
ones. If FP concentration follows the scenario, the attribution is confirmed
and the remedy is per-receiver calibration or a retrain without receiver-state
features — the latter rejected in H.29 for the Krum reason.

**Runtime mitigation shipped (H.47):** a blacklist accumulation gate. It does
not reduce the FP rate; it reduces what a false positive COSTS. See §6.9.

### 6.9 What the H.47 gate does and does not do

**Does:** a sender must be confidently flagged 3 times within 10 s before it is
blacklisted, alerted on, or used to escalate crypto mode. Measured in
`run1_v12`, the attacker produced 30-35 detections per receiver within any 5 s
window, so it clears the bar tenfold; isolated false positives never
accumulate. Sub-threshold detections are still logged as `ATTACK SUSPECTED`.

**Does not:** reduce the false-positive RATE — every FP verdict is still a
verdict, still counted, still in the precision figure. And it does not stop a
receiver generating CLUSTERED false positives: replaying run1_v12's measured
cadences through the gate suppresses 8 of 14 false-positive pairs, because the
clustered ones reach 14-15 detections within 5 s and clear the bar exactly as
the attacker does.

The gate is consequence control. The cause is in §6.8.

### 6.10 Attribution attempt 5 — a dt_sender train/serve skew [hypothesis]

`dt_sender` is computed from a DIFFERENT CLOCK in training and at runtime, and
the code does not say so because both call the field `rcvTime_ns`:

| | source of `rcvTime_ns` | character |
|---|---|---|
| **training** (`ids_gbt_tcn/feature_engineering.py:93`) | the dataset's **simulated** receive time | clean ~1 s BSM cadence |
| **runtime** (`vehicle/vehicle.py:451`) | `time.time_ns()` — **wall clock** | Redis queueing, CPU contention, scheduling |

So at runtime `dt_sender` measures system load, not the replayed data.

the three `dt_sender*` features carry **13.08% of Stage 1's split gain** (`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6, `dt_sender_roll_std` 1.54% rank 19 — an earlier note said 'roll_std is 4th', which was SPLIT COUNT, not gain) in the deployed V1
booster** (36,695 split gain, behind only `sender_distance_to_road_edge`,
`sender_pos_x`, `sender_pos_y`).

**What it explains that attempts 1-4 did not:** the run-to-run inversion in
§6.8; run1_v12's 256 false positives when it pinned the two FLOODING classes
(and produced the only non-zero replay discards, 15); the rise with fleet size;
H.36's 13% SHAP attribution to timing features; and why the offline rate
(0.64%) never predicted runtime, since offline `dt` comes from simulation time
and cannot capture this at all.

**Evidence status.** Both code paths, the feature importance, the replay
determinism and the run-to-run inversion are VERIFIED. The runtime `dt_sender`
distribution itself is **not yet measured**, so the link from "the clocks
differ" to "this causes the false positives" is inference, not measurement.
Quote it as a hypothesis.

**Instrumentation shipped to settle it (H.50.4):**
`vehicle/timing_probe.py` records the runtime distribution (one summary line
per receiver per 30 s), `benchmark/dt_reference.py` computes the training
distribution in the same buckets, and `analyse_sweep.py` reports the runtime
side. Compare them on the next run.

**If confirmed**, the remedies are concrete: compute `dt_sender` from the
message's own recorded send time instead of wall clock — which matches training
and is arguably more correct for a REPLAY harness — or retrain without the dt
features, or accept and document the load sensitivity.

## 7. Two mistakes made and corrected during this work

Recorded because both are instructive and both were caught by real runs rather
than by tests.

### 7.1 The strict downgrade gate broke detection

Rejecting weaker-tier traffic outright seemed obviously right. A real run
showed the cost: **1,833 discards, per-sender windows stuck at 1/15, Stage 2
reached 8 times against 2,154 in the previous run, and 100% of subtypes
reported `unknown`.** Detection collapsed during exactly the incidents
escalation exists to handle.

Root cause: discarded messages never reach the IDS, so windows never fill to
`WINDOW_SIZE=15`. The fix follows a precedent already in the codebase (the
Section 6.3 decision: *"gates network actions only — IDS intake is never
gated"*). After the fix, Stage 2 usage recovered **8 → 643**.

### 7.2 The emulation harness cannot measure throughput

`constrained_sim.py` calibrates a Docker CPU quota so each crypto operation
takes as long as on the target. It does that correctly. But a quota does two
things at once and only one is wanted:

1. each operation takes proportionally longer — **correct, this is the goal**
2. the container's *aggregate* work per second drops by the same factor —
   **wrong**

A real S32G3 core delivers 1000 ms of slow work per second; a container at
0.14 CPU delivers 140 ms of fast work per second. With a host faster than the
target you can match **latency or throughput, never both**.

**Confirmed directly:** same quota, same code, fleet size the only variable —

| | 10 vehicles | 4 vehicles |
|---|---|---|
| replay rejections | **1,222** (median age 30.9 s) | **0** |
| precision | 0.929 | **0.985** |

So the queue collapse and FL slowdown at 10 vehicles are **largely artefacts**.
Use the harness for **latency** questions with ≤4 vehicles; use the analytical
model (§8) for capacity.

---

## 8. Hardware feasibility

### 8.1 Platforms considered

| platform | silicon | PQC | provenance |
|---|---|---|---|
| Renesas R7F7015032 | RH850 MCU | software | [P] |
| Infineon AURIX TC375 (TC3x) | TriCore @300 MHz | software | [P] |
| Infineon AURIX TC4Dx | TriCore @500 MHz, 28 nm | **native HW PQC**, ISO/SAE 21434, ASIL-D | [R], modelled via TC3x |
| NXP S32G274A | 4× Cortex-A53 @1.0 GHz + HSE | HSE for AES/ECC/SHA | [R] |
| NXP S32G3 (S32G399A) | 8× Cortex-A53 @1.3 GHz | lattice in software | [E] |
| NXP i.MX 9 | Cortex-A55 @1.7 GHz | EdgeLock | [R], no figures |
| TI TM4C1294 | Cortex-M4F @120 MHz | software | [R] |
| Raspberry Pi 2 / 4 | Cortex-A7 @900 MHz / A72 @1.5 GHz | software | [P] |

**The S32G is not an MCU.** An S32G274A is 4× Cortex-A53 @1.0 GHz — a network
processor whose application cores (where a V2X stack runs) sit *between* RPi2
and RPi4. That bracket is how it is estimated.

**H.98 CORRECTION — this cross-check no longer holds, and it never proved what
it was used for.** It read: *our measured Kyber768 (0.200/0.187/0.071) lands on
Paper 3's RPi4 column (0.17/0.21/0.24), so the dev host already behaves like an
A-profile core.* On the current record (`Harsha-3`, 200 iterations) our
ML-KEM-768 is **0.031/0.034/0.042 ms — about 5x FASTER than the RPi4 column**,
so the coincidence is gone.

**The bracket is unaffected**, because it never depended on this. The S32G A53
estimate is derived from Paper 3's OWN RPi2 and RPi4 columns by integer-IPC x
clock; our x86 numbers are not an input to it. What the old sentence actually
showed was that ONE host happened to be RPi4-speed on one code path — a
coincidence, not evidence, and exactly the kind of agreement that looks like
corroboration until the host changes. **Do not reinstate it, and do not
substitute the new numbers into the same argument.**


### 8.2 Per-mode budget on S32G3 [E], 10 neighbours — each mode at ITS OWN cadence

**Corrected 2026-08-06 (H.25).** This table previously costed *both* modes at
10 Hz. MODE_SECURE throttles to **2 Hz** by design
(`SECURE_MODE_MIN_INTERVAL_S = 0.5`) — the throttle exists precisely so the
escalated tier costs less per second. Charging it at the MODE_NORMAL rate
overstated its load 5×.

| mode | cadence | tx/msg | rx/msg | chip-wide | single-thread tx | max rate |
|---|---|---|---|---|---|---|
| MODE_NORMAL | 10 Hz | 0.25 ms | 1.86 ms | 0.19/8 cores (2%) | 0% of 100 ms | 4023 Hz |
| MODE_SECURE | **2 Hz** | 73.00 ms | 2.66 ms | 0.20/8 cores (3%) | **15% of 500 ms** | **13.7 Hz** |

**Two constraints, and reporting only the chip-wide one misleads.** Receive
work fans out across cores; per-message **signing cannot** — one BSM, one
thread. MODE_SECURE's binding constraint is still single-threaded signing, but
at **15% of the 500 ms budget its 2 Hz cadence allows**, not 73% of 100 ms.

**Verdict: an S32G3 is comfortably sufficient**, FALCON-1024 included —
**85% margin** on the binding path. The previous "27% margin, not comfortable"
was an artefact of the wrong cadence. It still rests on an IPC-ratio estimate
and remains the first thing to verify on real hardware.

**The superseded recommendation.** `benchmark_crypto.py` used to print
*"ACTIONABLE: use FALCON-512, not FALCON-1024"*, citing 183% of a core at the
RPi2 end of the S32G bracket. Same 5× cadence error: at the deployed 2 Hz it
is **38%**, feasible across the whole bracket. FALCON-512 was never a candidate
per-message signer regardless — it signs the **epoch beacon**, one operation
per 10–15 s. **Do not quote that recommendation.**

**A second correction in the same pass:** the projection model charged KEM
**encapsulation** once per epoch. H.12 removed Phase 8b's per-epoch key caching
for per-message forward secrecy (`sign_and_encrypt` → `_agree_key_sender_fresh`),
so encap is per-message and the sender cost was **understated**. Both errors are
now fixed; the net effect is still a comfortable verdict.

**vs Raspberry Pi 4:** ~2.4× slower per core, 8 cores vs 4 → ~0.85× aggregate.
Comparable overall, **strictly worse on the single-threaded path** where
MODE_SECURE lives.

**HSE asymmetry:** the S32G's security engine accelerates AES, ECC and SHA but
**not lattice PQC**. MODE_NORMAL gains headroom; MODE_SECURE gains nothing.

### 8.3 AURIX TC4Dx — how it must be stated

No per-operation PQC figures exist for the TC4Dx, so it is modelled by
clock-scaling TC3x (Paper 3's published TC375) from 300→500 MHz:

| primitive | TC375 [P] | TC4Dx software bound [E] |
|---|---|---|
| FALCON-512 sign | 2338.48 | 1403.09 |
| FALCON-1024 sign | 5121.28 | 3072.77 |
| FALCON-1024 verify | 54.01 | 32.41 |
| Kyber1024 encap | 121.05 | 72.63 |

**Required framing:** these model the **software** path and give the part **no
credit for its PQC accelerator**, which is its entire value proposition. They
are a **worst-case lower bound on the TC4Dx, not a prediction of it.** Writing
"the TC4Dx cannot run this" would be as wrong as writing "it is fast." The
accelerator's throughput is the single most valuable missing datapoint in this
work — name it as future work.

### 8.3a THE IDS COST IS NOW MEASURED, NOT ESTIMATED (H.69 / §17.4)

Every earlier version of this section costed the crypto and left the DETECTOR
as an `[E]` estimate. That gap is closed on the dev host and, more usefully,
under a **1-core CFS quota** — which is the closest thing available here to an
S32G application core running one V2X stack.

| stage | measured under `cpus: 1.0` | provenance |
|---|---|---|
| Stage 2 TCN forward pass | **1.6-1.7 ms** | [M] §17.4 |
| Stage 2 in the live fleet | **3.1-6.3 ms** | [M] §20.1, 6 cells |
| receive path total (`busy`) | **0.03-0.10 of one core** | [M] §20.1 |
| sustained throughput | **8.6-18.6 msg/s per receiver, 0 discards** | [M] §20.1 |

**Reading it against the crypto budget.** MODE_NORMAL rx is 1.86 ms/msg [E];
Stage 2 adds 1.6-1.7 ms [M] on top, so detection roughly DOUBLES per-message
receive cost rather than dominating it. At 10 neighbours × 10 Hz = 100 msg/s
the detector needs ~0.17 s/s of one core — consistent with the 0.03-0.10 `busy`
measured at 8.6-18.6 msg/s, and comfortably inside one A53-class core.

**Three caveats, all load-bearing:**

1. **The 1-core quota is not an S32G core.** It is one core of a 24-core x86
   host, bandwidth-limited. It bounds the SHAPE of the cost (single-threaded,
   ~ms, no discards), not the absolute number on ARM. Treat it as [M]-on-x86,
   never as [M]-on-S32G.
2. **Thread count dominates everything.** The same pass is 1.6 ms at one thread
   and 136.6-560.0 ms at 24 under the same quota (§17.4). Any port must pin the
   thread pool; an unpinned build is 80-350× slower and will read as
   "infeasible" for a reason that has nothing to do with the silicon.
3. **This is inference only.** FL local training is a separate cost and is not
   measured here.

**What this replaces:** the `[E]` inference estimates this section used to
carry. What it does NOT replace: every automotive PQC figure below, which
remains published/reported/estimated. **We have never run on automotive
silicon**, and §8 must not be read as if we had.

### 8.4 Reported claims — one to use, one to drop

- **Use:** S32G274A NTRUEncrypt **0.28 ms / 2.24×10⁵ cycles** [R]. Internally
  consistent (2.24e5 ÷ 0.28e-3 = 8.0×10⁸ ≈ the part's clock).
- **Drop:** *"66× faster than classical ECDH."* It implies ECDH costs 18.5 ms
  on that part; a P-256 scalar multiplication on a 1 GHz A53 is ~0.3–2 ms in
  software and far less via the HSE, and our own estimate is 0.28–0.42 ms.
  Cite the NTRU figure, omit the comparison.
- **Context only:** TI TM4C1294 hybrid IKEv2 (ECDH-P384 + ML-KEM-768) adds
  98.2 ms / +2.9% to SA establishment, +42% traffic, no fragmentation [R].
  This is a **session-establishment** cost, so it maps to our per-epoch beacon,
  **not** per-message signing. Encouraging precedent; says nothing about FALCON.

---

## 9. Federated learning

> **SUPERSEDED FOR RESULTS — see §20.3.** This section is the diagnostic
> history: how the Krum figures were repeatedly wrong and how each cause was
> found. Every NUMBER in it predates H.75 and must not be quoted. The current
> result is **0 poisoners selected across 3,516 rounds spanning attack
> magnitudes 1.0 down to 0.01**, at 88-99.5% round validity.
>
> Read this section for the four superseded framings and why each fell:
> "0 of 90" (too small, and pre-H.24), the `samples=0` selection bug (H.24),
> the attack-mix explanation (H.51 — real but only 4.1% of the effect), and
> the abstention artefact (H.71.3 — the dominant cause, ~33 pp).

- **Krum rejected the poisoned update 0 times out of 90** across 10 rounds in
  run 2 — the attacker consistently scored worst. Confirmed again on
  2026-08-06: 10 rounds across three runs contained an obvious poisoned
  update, **all 10 rejected**, attacker scoring 54.2-54.5 against 0.5-1.4.
  **Do not quote this.** Ninety selections is too small a base for the claim it
  was used to support, and it predates both H.24 and H.75; §20.3 supersedes it
  by a factor of 39 in sample size and adds the magnitude axis it lacked.

- **But most rounds were never real rounds (H.24).** Across those three runs
  the server made 268 Krum selections and **257 chose a client reporting
  `samples=0`** — an empty replay buffer, i.e. the unchanged global model
  handed back. The old guard tested client COUNT only, so every one logged as
  `156/156 valid (100.0%)`. Two causes: all-idle fleets (identical updates ->
  tied scores) and, worse, mixed fleets, where idle clients are mutually
  identical and therefore the tightest cluster — which Single-Krum selects by
  construction, beating every client that actually trained.
  `aggregate_fit` now rejects **vacuous** and **tied** rounds and filters
  no-data clients out of the pool. **Any Krum figure from a pre-H.24 log uses
  the weaker definition of `krum_valid` and should not be quoted.**
- Krum needs **> KRUM_F + 2 clients** (default ≥ 4) or it silently falls back
  to "first client's weights". Any run below that is not a result.

- **Krum validity depends on the ATTACK MIX, and a narrow mix destroys it
  (H.51).** Measured, monotonic:

  | run | attack classes replayed | tied rounds | Krum valid |
  |---|---|---|---|
  | run2_v11 | 9 | 41% | 49.7% |
  | run1_v12 | 2 | 30% | 36.3% |
  | run1_v13 | **1** | **78%** | **3.1%** |
  | run2_v13 | **1** | **78%** | **1.3%** |

  Mechanism: Redis **broadcast** delivers the same attacker messages to every
  vehicle, so with a single attack class every client's replay buffer converges
  on the same content, their FedProx updates become near-identical, and Krum's
  pairwise distances tie.

  **SUPERSEDED IN MAGNITUDE (H.71.3/H.73.1).** The mechanism is real, but it
  accounts for ~4.1% of tied rounds, not the 37-78% credited here — the
  dominant cause was the abstention artefact, and this table cannot separate
  the two because it varied attack-class count while holding attacker count
  fixed. Post-H.75 tie rates are 3.7-11.7% (§20.1), which is the honest size of
  this effect.

  **A 1.3% figure from a single-class run is a statement about `ATTACK_MODE`,
  not a Byzantine-robustness result.** `analyse_sweep.py` now warns when tied
  rounds exceed 50% with ≤2 classes.

  **Consequence for experiment design:** pinning one attack class — which is
  what makes false positives comparable across runs (§6.8) — is the same thing
  that collapses Krum. A run that must support BOTH claims needs a multi-class
  mix; 3–4 stable classes (`randomPositionOffset`, `constantPositionOffset`,
  `dosAttack`, `reversedHeading`) keep the mix fixed and reproducible while
  preserving the client diversity Krum needs. **This applies directly to the
  penetration sweep**, which must support an FL claim.
- Stage 2 only is federated. Stage 1 is centrally trained and frozen — a tree
  ensemble has no weight vector for Krum/FedProx to operate on.
- FL updates are **encrypted on the wire** (`wrap_for_wire`), though under the
  shared-key model of §5.3.

**FL timing is unresolved.** Rounds ran 6.2–7.9 s normally, but collapsed to
172–213 s in run 6. The trigger is the **detection burst**, not the attacker:
FL rounds continued normally for ~2 minutes after the attacker started, then
stalled the minute verdicts spiked to 332 and replay rejections to 874. This is
substantially the §7.2 artefact. **An unconstrained 10-vehicle run with FL
enabled is the outstanding measurement.**

---

## 10. Validation status

**Test suite: 43 files, 1,199 checks, nothing skipped, all passing** (2026-08-14).
Real crypto and real data throughout — no mocked primitives.

Three files were added by the H.75 package and are worth knowing about:
`test_phase35_runtime_config.py` (the config drift test, including the one
INVERTED assertion — `OMP_NUM_THREADS` must be ABSENT from compose),
`test_phase36_poison_strength.py` (asserts the attack scales linearly and that
two attackers never produce identical updates), and
`test_phase37_container_env.py` (runs the real startup path under the
environment COMPOSE RENDERS — the only test that does, and the one that would
have caught H.75.10).

`test_phase10_feature_parity` no longer skips: the dataset now sits at
`project/dataset/flat`, and it re-measured **77,906 messages, 0 field-level
mismatches** across all 27 features on the current tree. The suite no longer runs under two feature sets: H.39
froze the runtime at V1 and deleted the `FEATURE_SET` switch, so there is one
contract to test. One check now asserts the retired variable is **inert** —
`FEATURE_SET=v0` in the environment must not change `N_FEATURES`.

| area | validated by |
|---|---|
| IDS offline metrics | full 4-scenario Kaggle run |
| Feature parity (batch vs streaming) | 77,906 real messages, 0 mismatches |
| Crypto primitives + envelope | 44 + 49 checks, real PQC |
| Per-message key agreement | 23 checks |
| Beacon endorsement + rotation-proof blacklist | 17 checks |
| Concurrency + identity rotation | 21 checks, race verified by disabling the lock |
| Downgrade / replay / version / forward gap | 33 checks |
| Bounded identity retention | 28 checks, 200-rotation soak |
| BSM cadence | 9 checks, old and new loop compared |
| FL lifecycle | 22 checks |
| FL round loop below the client floor (H.23) | 21 checks, real `Server.fit()` under a watchdog |
| Krum round quality: vacuous / tied / no-op (H.24) | 38 checks |
| Byzantine robustness | run 2, 0/90 poisoned selections |
| Detection at runtime | runs 2-7, then the 6-vehicle series run1_v8..run2_v9 |
| Per-class runtime detection | replicated 3x within 0.4-5.2 pp (§3.2) |
| V1 feature contract | frozen (H.39); runtime list checked against the SHIPPED artifacts offline, and by both the vehicle and the FL server at startup |
| L10 cause | **attributed** by SHAP on the shipped booster; 3 hypotheses refuted (§6) |

### What is NOT validated

1. **No hardware measurements.** Every automotive figure is published,
   reported, or estimated. Laptops only.
2. **FL timing under load** (§9).
3. **Paper 1 (FL-TP) comparison — needs nine Docker runs, nothing else.**
   **CORRECTED (H.37):** FL-TP's Table II is a RESULTS table (accuracy ×
   penetration × fleet), not a class list — the long-recorded blocker "obtain
   FL-TP's Table II class list" was never obtainable. FL-TP's five attacks
   (constant, constant offset, random, random offset, eventual stop) are ALL
   position falsification on the ORIGINAL VeReMi, so they collapse into ONE of
   our families. **The 5-family collapse is therefore NOT an FL-TP comparison
   and must not be presented as one.** What IS comparable is the protocol:
   penetration 0.25/0.50/0.75 × fleets 4/10/20, which
   `run_penetration_sweep.sh` already implements.
4. **`trafficCongestionSybil` is flagged but reported as `unknown`** at
   runtime — naming it needs receiver-neighbourhood features the online engine
   deliberately does not compute.

---

## 11. Reproducing everything

```bash
# Crypto benchmarks + figures
python3 benchmark/benchmark_crypto.py --json benchmark/results/crypto_benchmark.json
python3 benchmark/target_model.py
python3 benchmark/make_figures.py

# Detection comparison vs papers 1 and 2
python3 benchmark/benchmark_ids.py

# Analyse any Docker run
python3 benchmark/analyse_sweep.py --log <log.csv>

# Emulate automotive silicon (regenerate ON the host that will run it)
python3 benchmark/constrained_sim.py --target "NXP S32G3" --measure --emit-compose
docker compose -f docker-compose.yml -f docker-compose.nxp_s32g3.yml up --scale vehicle=4

# Tests
for t in tests/test_*.py; do python "$t"; done
```

**Two operational gotchas that cost real debugging time:**

1. **`model/` is baked into the image** (`COPY model/ ./model/` in all three
   Dockerfiles) and is *not* mounted. Editing
   `model/stage1_metrics_*.json` — including the threshold — does nothing
   until `docker compose build`. Consider mounting it read-only so threshold
   experiments become a restart rather than a rebuild.
2. **`constrained_sim.json` / `docker-compose.nxp_*.yml` are host-specific.**
   Regenerate with `--measure` on the machine that will run them; a committed
   copy from another machine silently emulates the wrong target.

---

## 12. Artefact index

Every number in this document traces to one of these. Regenerate with §11.

### 12.1 Committed artefacts

| artefact | what it holds | produced by |
|---|---|---|
| `model/stage1_metrics_*.json` | Stage 1 offline metrics + confusion matrix + **the calibrated threshold** | training run |
| `model/stage1_gbt_*.txt` | Stage 1 LightGBM booster (native format — the deployment artifact) | training run |
| `model/stage2_tcn_*.pt` | Stage 2 TCN weights | training run |
| `model/stage2_classes_*.json` | the 14 Stage 2 class names | training run |
| `model/stage2_scaler_*.npz` | Stage 2 feature scaler | training run |
| `benchmark/paper3_reference.py` | Paper 3's published Fig.1/Fig.2/Table 1, transcribed | manual, from the paper |
| `benchmark/automotive_platforms.py` | platform registry with per-field provenance | manual |

### 12.2 Generated results — threshold 0.995

| artefact | contents |
|---|---|
| `benchmark/results/runs/thr995_10veh.json` | run 6 full analysis: 634 verdicts, TP 589 / FP 45, precision 0.9290, crypto 65/55, FL 10 rounds |
| `benchmark/results/runs/thr995_4veh_noFL.json` | run 7 full analysis: 403 verdicts, TP 397 / FP 6, precision 0.9851 |
| `benchmark/results/runs/threshold_analysis_10veh.json` | run 6 probability distribution + trade-off grid |
| `benchmark/results/runs/threshold_analysis_4veh.json` | run 7 probability distribution + trade-off grid |
| `benchmark/results/fig3_threshold_operating_point.png` | **the threshold figure** — separation + trade-off curve |

### 12.3 Other generated results

| artefact | contents |
|---|---|
| `benchmark/results/crypto_benchmark.json` | every PQC/classical primitive timing + sizes + end-to-end |
| `benchmark/results/crypto_benchmark.txt` | same, human-readable |
| `benchmark/results/target_model.json` | per-mode budgets, S32G3 estimates, effective BSM rate |
| `benchmark/results/ids_benchmark.json` | Paper 1 / Paper 2 comparison |
| `benchmark/results/fig1_kem.png` | ML-KEM 768/1024 across Paper 3's targets + ours |
| `benchmark/results/fig2_signatures.png` | FALCON-512/1024, same layout |

### 12.4 Analysis tooling

| script | purpose |
|---|---|
| `benchmark/threshold_analysis.py` | **derive and validate an operating point from run logs** |
| `benchmark/analyse_sweep.py` | turn any Docker log into TP/FP/precision/crypto/FL metrics |
| `benchmark/benchmark_crypto.py` | measure every primitive, real operations |
| `benchmark/benchmark_ids.py` | Papers 1 and 2 comparison |
| `benchmark/target_model.py` | per-mode cost model + hardware projection |
| `benchmark/make_figures.py` | Fig 1 / Fig 2 |
| `benchmark/constrained_sim.py` | emulate automotive silicon (read §7.2 first) |

### 12.5 NOT committed, and why

- **Docker run logs** (`docker-logs-*.csv`) — large, and superseded by the
  JSON analyses in 12.2. Keep the two 0.995 logs if you want to re-derive.
- **`constrained_sim.json` / `docker-compose.nxp_*.yml`** — host-specific.
  Regenerate with `--measure` on the machine that will run them; a copy from
  another machine silently emulates the wrong target.
- **`dataset/`** — ~15 GB, fetched by `veremi_nextgen/run_pipeline.py`.

---

## 13. Next steps, in priority order

> **REWRITTEN 2026-08-21 (sign-off audit).** The previous list was written on
> 2026-08-14 and every one of its eleven items is now done, closed-as-open, or
> ruled impossible: the sweep is wired in and re-run, the majority-Byzantine
> and coordinated cells are complete, the dashboard and map are built, the
> multi-identity Sybil run happened, and the CaTch baseline is folded into
> `benchmark_ids.py`. It is preserved in BUILD_PLAN H.76 and in the snapshot
> archive; it is replaced here because a next-steps list of finished work
> misleads whoever reads it next.

**There is no measurable experiment left.** Every remaining axis is closed
(L10, the two §20 items, the anchor mixing ratio, the round bisection), out of
scope (ETSI-compliant beacon schedules need new data generation, §6), or
impossible with the equipment available (automotive silicon, LIM-HW). That is
stated as a result rather than left as an absence.

**1. One fleet run, to exercise what has never run.** Everything shipped since
the last capture has been verified by tests and by a stubbed render probe, and
by nothing else: the map's equal-scale projection, bearings, sticky frame and
its two previously unreachable marker states (§H.145); the Detection tab's
in-flight rows (H.144); `run.sh`'s open-ended wait loop, which has never
executed because this development machine's preflight refuses first; `stop.sh`
as finaliser on a real run; and `-t` capture read at nanosecond resolution end
to end. **No image rebuild is required** — every one of those changes is
host-side, and the Dockerfile copies neither `benchmark/live/` nor
`analyse_sweep.py`. The live Redis SUBSCRIBE path is also still unverified,
there being no broker on the development machine.

**2. `git init`.** The corruption question of H.142 cost a day of internal
arithmetic and was answerable by diffing all along (H.143). The `.rar` snapshot
archive works, and is slow and manual. This is thirty seconds and retires the
class.

**3. Paper close-out, which is three decisions rather than three tasks.**
Author list and affiliations; a data- and code-availability statement; and the
in-text citation pass, which is blocked only on choosing a venue — every
bibliography fact is already verified against `benchmark/paper_reference.py`.

**What is deliberately NOT here.** The `zeroSpeedReport` naming outlier and the
shared trigger behind the false-positive bursts are reported as unexplained
with the obvious hypothesis tested and ruled out in each case (§20.5); L10 is a
characterised limitation (§6); `CONTINUAL_ANCHOR_RATIO` will not be swept
(§31.12). None of these is a next step, and each is recorded so that it is not
proposed as one.

## 14. Deferred work register (H.54)

Four items are **accepted in principle and explicitly not implemented**. Each is
recorded with its decided option, so the decision does not have to be retaken.
Nothing here is blocked; all four are waiting on the penetration sweep, which is
the only remaining item on the critical path to the write-up.

**Status key:** `DECIDED` = option chosen, awaiting the go-ahead to build.
`OPEN QUESTION` = one design question must be answered before building.

### 14.1 Dashboard — PART A DONE (H.80, §22.3); part B still open

**`benchmark/dashboard.py` is built.** The static generator (A) renders one
self-contained HTML page from a finished log — overview, IDS, FL, crypto, map
and raw tabs — reusing `analyse_sweep.analyse()` rather than adding a second
parser. Verified on a real 3,543-verdict log. **The live view (B) is NOT
built** and is not scheduled; A produces the figures the write-up needs, which
was the whole argument for doing A first.


Reading interleaved container logs is not practical: a 6-vehicle 20-minute run
emits tens of thousands of lines from seven containers into one stream, and the
CSV export destroys per-container attribution (§13 item 7).

**Option C = build the static report generator (A) first, then the live view (B)
on top of it.** A's parsing and layout are ~80% of B's work, and A alone
produces the figures the write-up needs.

- **A — static generator.** Point it at a finished log, get one self-contained
  HTML page: overview plus IDS / crypto / FL tabs. Reuses
  `benchmark/analyse_sweep.py`'s existing parser rather than adding a second
  one. **~1 day.** Reproducible and attachable; no live infrastructure.
- **B — live view.** Subscribes to Redis and updates during the run. Better for
  a demo. **~2-3 days**, and it needs its own container.

**Prerequisite already satisfied:** every runtime line the dashboard needs is
already emitted in a fixed, parsed format — family verdicts (H.38), timing-probe
summaries (H.50), Krum selection and the degenerate/tied gates (H.24, H.51).
No instrumentation work is required first.

### 14.2 Map panel — RESOLVED, the M1/M2 hybrid (H.80, §22.3)

**The open question is answered, and by a change of circumstance rather than
by argument.** M1's job was pinning the scenario so nothing cross-map could
be superimposed; H.57 pinned `REPLAY_SCENARIO` to highway_7 by default, so
M1's protection is already in force for every run. M2's advantage was working
on unpinned `all` runs, and there are none left. **They converge on the same
picture.**

What shipped is M2's RULE on M1's data: a vehicle is drawn only on its own
scenario's canvas, which is usually the only canvas. Set `REPLAY_SCENARIO=all`
and the page degrades into genuine small multiples rather than producing the
plausible-but-false single frame §14.2.1 warns about. **M3 was not built** —
best picture, but it depicts the dataset rather than our system.

The analysis below stands as the reasoning that produced that answer.


**SUMO is NOT required.** Settled by inspection, not assumption: sender position
travels inside the replayed message itself (`vehicle/generator.py:144` carries
`sender_pos_x/y/z`), and `common/replay_source.py:56-57` selects those columns
out of the parquet. The coordinates are real recorded UTM. Re-simulating to
recover geometry we already hold would be redundant.

**Two further properties are preserved, and they are what make an honest
animation possible at all [M]:**

- **Intra-vehicle pacing is real.** `vehicle/generator.py:196` derives the
  inter-message delay from the *original recorded* `rcvTime_ns` difference, so
  each vehicle moves at the speed it was recorded moving.
- **Absolute simulation time is preserved too.** `vehicle/generator.py:119`
  seeds the replay clock as `_send_time_ns = sequence[0]["sendTime_ns"]` — the
  sender's **true first simulation timestamp**, not wall clock — and line 137
  advances it by the true recorded intervals. So the emitted `sendTime_ns` *is*
  absolute simulation time.

**Two corrections to an earlier draft of this section.**

1. It claimed "absolute time is not preserved, each container begins at its own
   start-up instant". **Wrong** — the *emission* is paced from container start,
   but the `sendTime_ns` carried in the message is on the original simulation
   clock (line 119 above). A panel that animates on `sendTime_ns` rather than on
   log-arrival order is phase-correct with no code change at all.
2. It claimed "`messageID` survives replay, so verdicts join back to the
   dataset row". **Wrong** — `vehicle/generator.py:143` emits
   `messageID=self._message_counter`, a fresh per-vehicle counter; the dataset's
   `messageID` is used only by the loader's dedup
   (`common/replay_source.py:252`) and is not transmitted. The join is still
   *reconstructible* (`counter % len(sequence)` → cursor → row), but it is not
   needed: **position and time both travel inside the message**, so the panel
   requires no dataset join whatsoever.

#### 14.2.1 The user's concern is correct, and here is its exact shape [M]

A fleet does **not** share one coherent scene. Measured on `run1_v14`:

| container | map | sender |
|---|---|---|
| vehicle_01 | highway_7 | veh_23053 |
| vehicle_02 | urban_2 | veh_2445 |
| vehicle_03 | urban_7 | veh_25640 |
| vehicle_04 | highway_2 | veh_2433 |
| vehicle_05 | highway_7 | veh_23585 |
| vehicle_06 | urban_2 | veh_2454 |

**Four different maps in one six-vehicle fleet.** The coordinate ranges show what that means geometrically:

| scenario | x range | y range |
|---|---|---|
| highway_2 | 216149.0 – 216737.3 | 449728.3 – 451746.4 |
| highway_7 | 216107.2 – 216619.6 | 449730.0 – 451748.8 |
| urban_2 | 212882.1 – 214822.9 | 450365.5 – 452329.5 |
| urban_7 | 212886.0 – 214823.0 | 450393.6 – 452326.3 |

*(Provenance note: these were briefly marked RETRACTED as fabricated. That was
wrong — the dataset had gone missing from the authoring machine between the
measurement and the verification, so the check found `dataset/flat` absent. With
the data restored, every figure reproduced byte-for-byte. See H.54.4.)*

Two facts follow, and they pull in opposite directions:

1. **The frame is shared and the map would be geographically valid.** All four
   scenarios are UTM coordinates over the same city (the InTAS Ingolstadt
   network); highway sits ~2-3 km east of urban. Nothing would land in the sea.
   The naive worry — incompatible origins, as with the cross-map
   `relative_distance` problem — **does not apply here.**
2. **But `highway_2` and `highway_7` occupy the *same road* to within ~40 m, and
   likewise `urban_2`/`urban_7`.** They are independent simulation runs of one
   network, not neighbouring areas. So vehicle_01 and vehicle_04 would be drawn
   driving down the same carriageway **having never coexisted.**

**Verdict: a naive "plot all six vehicles" panel would be geographically
plausible and causally false** — the worst combination, because it looks right.
It would depict vehicles as neighbours exchanging messages, which is precisely
the fiction the replay harness creates and which §H.46 already documents for
Sybil.

#### 14.2.1a Do co-scenario senders actually coexist? YES [M]

| scenario | senders | sim window | median lifetime | concurrent (median / peak) |
|---|---|---|---|---|
| highway_7 | 503 | 25201 – 25507 s | 44 s | 142 / 165 |
| urban_2 | 1019 | 7201 – 14399 s | 126 s | 17 / 39 |

The senders our fleet actually replayed, deduplicated on `(sender_id,
messageID)` as the training pipeline does:

| sender | container | messages | lifetime | wrap jump | vs median step |
|---|---|---|---|---|---|
| veh_23053 | vehicle_01 | 71 | 70 s | 313.9 m | 168× |
| veh_23585 | vehicle_05 | 307 | 306 s | 144.3 m | 470× |
| veh_2445 | vehicle_02 | 111 | 110 s | 1411.6 m | 110× |
| veh_2454 | vehicle_06 | 76 | 94 s | 1184.3 m | 85× |
| veh_2433 | vehicle_04 | 72 | 74 s | 1217.9 m | 62× |
| veh_25640 | vehicle_03 | 233 | 232 s | 1697.7 m | 144× |

Message counts match the run log's reported sequence lengths exactly, which is
an independent corroboration from a second source.

**One real correction inside the false retraction:** the first version of the
wrap script did **not** deduplicate on `messageID`, so consecutive rows were the
same broadcast seen by different receivers and "normal step" collapsed toward
zero (p99 reported as 0.1–70 m). That inflated the ratios to "17×–1398×". The
deduplicated figures above (**62×–470× the median step**) are the correct ones.
The wrap distances themselves were unaffected, since they use only the first and
last position.

#### 14.2.1b What IS caused by replay logic, and what is not

| gap | cause | fixable cheaply? |
|---|---|---|
| phase offset between vehicles | **not a defect** — `sendTime_ns` already carries true sim time | already correct; animate on that field |
| cross-scenario superposition | `REPLAY_SCENARIO=all` **selection**, not replay logic | yes — pin the scenario (M1) or don't co-plot (M2); both zero-code |
| trajectory **looping** | **replay logic**, `vehicle/generator.py`: the cursor wraps and `sendTime_ns` keeps climbing into time the sender never existed in. veh_23053 lives 70 s, so a 20-minute run laps ~17 times | for the PANEL: render lap 0 only. For the SIMULATION it was a real defect — **FIXED in H.55, see §14.5** |

**Conclusion: every temporal gap is either already handled or fixable entirely
in the dashboard, with no change to the runtime.** Looping is the only genuine
replay-logic artefact, and a visualisation can simply stop at the first lap —
which for these senders is 70-306 s of true trajectory, comfortably more than
the 2-3 minutes wanted for a demo.

#### 14.2.2 The important distinction

The panel must not imply the fleet is one traffic scene. What it *can* honestly
show is **per-vehicle detection behaviour on real recorded geometry** — which is
the more interesting claim anyway, since it visualises the IDS working rather
than a generic traffic simulation.

#### 14.2.3 Three fidelity contracts — the decision to make

- **M1 — one map per panel, pinned scenario.** Set `REPLAY_SCENARIO=urban_7` for
  the visualisation run so every vehicle is drawn from one network. Removes the
  cross-map superposition. Residual caveat: senders still may not have been
  contemporaneous, so the caption must say "trajectories from one scenario,
  temporally aligned to run start". **Lowest effort, honest with one caption.**
- **M2 — small multiples.** One mini-map per scenario, vehicles drawn only on
  their own map. No pinning needed, so it works on the existing `all` runs and
  nothing is superimposed that did not co-occur. **Most faithful to what
  actually runs.**
- **M3 — dataset-truth animation.** Animate one scenario's genuine multi-vehicle
  traffic at true simulation timestamps and overlay our verdicts by
  `messageID`. Fully faithful in both space and time and shows real attacker
  geometry, but it depicts the *dataset*, not our fleet — the containers,
  crypto and FL do not appear. **Best picture, weakest link to our system.**

**Recommendation as written at the time: M2 as the dashboard panel, M1 for a
single presentation figure.** M2 is the only one that is true without a
caveat, and both fall out of the same code. M3 only if the write-up needs to
show attack geometry itself.

**SUPERSEDED by the header above.** H.57 pinned the scenario, so M1 and M2
converge and the shipped panel is the hybrid. **BUILT** (H.80), not
'not scheduled'.

### 14.3 Five attackers, no benign vehicles — SUPERSEDED BY §21 (H.77)

**Do not run this cell.** It is not runnable (the sweep script skips
`benign < 1`), starts no rounds at honest `KRUM_F` (floor 8 > fleet 5), and has
no IDS, so the consequence of corruption is unmeasurable. It was replaced by
**9 attackers + 1 benign, run at `KRUM_F=9` and `KRUM_F=1`** — results in §21.

The prediction table below is retained as a record of what was expected. **Its
`KRUM_F=1` row was wrong**: it assumed intermittent poisoning would leave a
non-poisoned cluster, an assumption H.75.4 retired. The real outcome is that
Krum selects the lone honest client in 186/186 rounds — for a geometric reason
the table did not anticipate (§21.2).

Cheap (~15 min) and genuinely informative. Krum's benign-majority assumption is
violated by construction, so it offers no protection *in principle*; the
question is what the surrounding gates do.

Predicted outcomes, from the code as it stands:

| `KRUM_F` | floor `n > f+2` | predicted behaviour |
|---|---|---|
| 5 (honest) | 5 > 7 **fails** | every round DEGENERATE and skipped; global model untouched — protected by refusing to aggregate, not by Krum |
| 1 (compose default) | 5 > 3 passes | Krum runs on a false premise; but `FL_POISON_ROUND_PROBABILITY = 0.4` means ~3 of 5 attackers do not poison in a given round, and those are mutually closer, so Krum would *mostly* select a non-poisoned update — intermittent poisoning partly defeats itself |
| 1, poison probability 1.0 | 5 > 3 passes | all five updates poisoned and mutually similar: either Krum selects one (true corruption) or the H.51 TIED gate fires and the round is refused |

**The expected headline is therefore "fails safe", not "corrupts":** under total
Byzantine control the degenerate and tied guards reject the rounds Krum cannot
legitimately decide. That is a reportable result.

**Blast radius is bounded [M].** `model/` is COPYed into the image and **not**
bind-mounted (confirmed via `docker compose config`; only `./dataset/flat` is
mounted), so `fl_checkpoint.pt` lives inside the container and is discarded by
`docker compose down`. A corrupted global model **cannot** leak into a later
run. The only within-run exposure is the `restart: unless-stopped` server
reloading its own checkpoint mid-run.

### 14.4 Centralised configuration — **DONE (H.75.6), see §19**

**Motivated by five recorded recurrences of one failure mode:** a setting exists
in two places and the wrong one silently wins.

| ref | setting | failure |
|---|---|---|
| H.20/H.23 | `MIN_FIT_CLIENTS` | baked into `fl_server/Dockerfile`; the compose fix was inert; FL blocked |
| H.39 | `FEATURE_SET` | default disagreed with the shipped model; tree would not boot |
| H.43 | `VEHICLE_ID` | baked into `attacker/Dockerfile`; the Redis counter was unreachable; sweep blocked |
| H.49 | `REPLAY_SCENARIO` | absent from compose entirely |
| H.51 | `ATTACK_MODE` | hardcoded literal; the sweep's exported value was silently ignored |

Three of the five **blocked the penetration sweep** — the one result still
missing. This is not a tidiness issue.

**Option C = A + B + a drift test.**

- **A — `.env` plus passthrough-only compose.** One file holds every tunable;
  compose uses `${VAR}` exclusively; **Dockerfiles declare no tunable defaults
  at all.** Compose reads `.env` automatically. ~0.5 day.
- **B — `common/runtime_config.py`.** One module every service imports, with all
  environment reads and documented defaults in one place, replacing scattered
  `os.environ.get` calls. ~1 day.
- **C — both, plus a test** that fails if any Dockerfile `ENV` shadows a
  tunable or any compose value is a literal instead of a passthrough. **~1.5
  days total.**

**Why the test is the part that matters:** A and B are conventions, and a
convention is what failed five times. The test is the only component that
prevents a sixth. The pattern already works — `test_phase23_sweep_scaling.py`
catches exactly the `ATTACK_MODE` / `REPLAY_SCENARIO` case today; C generalises
it to every tunable.

**Care required on one point:** `model/` is COPYed, not mounted (§14.3), so
model-path settings are genuinely build-time and must be *excluded* from the
runtime config surface rather than moved into it.



---

## 14.5 The replay wrap artefact — FIXED (H.55)

Found while answering whether the map panel's temporal gaps came from the
replay logic. Most did not. **This one did, and it affected the running
simulation, not just a visualisation.**

### What it was [M]

A replayed sender that reaches the end of its recorded trace wraps to row 0 and
its position TELEPORTS from the end of the trajectory back to the start:

| sender | container | msgs | lifetime | wrap jump | vs median step |
|---|---|---|---|---|---|
| veh_23053 | vehicle_01 | 71 | 70 s | 313.9 m | 168× |
| veh_23585 | vehicle_05 | 307 | 306 s | 144.3 m | 470× |
| veh_2445 | vehicle_02 | 111 | 110 s | 1411.6 m | 110× |
| veh_2454 | vehicle_06 | 76 | 94 s | 1184.3 m | 85× |
| veh_2433 | vehicle_04 | 72 | 74 s | 1217.9 m | 62× |
| veh_25640 | vehicle_03 | 233 | 232 s | 1697.7 m | 144× |

Four of the 25 V1 features are per-sender position deltas (`pos_delta_mag`,
`pos_consistency_error`, `pos_delta_mag_roll_mean`, `pos_delta_mag_roll_std`),
and `ROLLING_WINDOW = 5` spreads each jump over five more messages. The
messages are labelled BENIGN. **A benign vehicle therefore manufactured a
position-falsification signature ~4-17 times per vehicle per 20-minute run — in
every run this project has ever done.**

It stayed invisible because the only trace was `logger.debug`, and logging runs
at INFO: `replay looped` appears **0 times** in run1_v13, run1_v14 or run2_v14.

### Why the earlier audit missed it

H.36.5 verified that **no V1 feature depends on the sender-receiver PAIRING** —
true, and cancelling the B1/B2/B3 harness work on that basis was right. But the
delta features do not depend on the pairing; they depend on the sender's **own
previous message**. The wrap breaks self-continuity, a different axis. A correct
conclusion to an adjacent question created the blind spot.

### The fix

Every cursor rewind resets `messageID` to 0; the receiver reads a messageID
decrease as a trajectory-session boundary and clears that sender's history, so
the first post-wrap message is a cold start with NaN deltas — identical to a
genuinely first-seen sender, which is in-distribution because training has
exactly that at every sender's first row. Absolute features are still scored,
so **no detection is suppressed**. No change to the frozen message schema.
Covered by `tests/test_phase29_trajectory_session.py` (22/22, bug-injection
verified). Full rationale and the rejected alternatives in BUILD_PLAN H.55.

### What it does NOT claim

This removes a harness artefact. It is **not** an L10 attribution and does not
reopen L10 (§6, closed): no measured false positive has been shown to coincide
with a wrap. The narrower claim is enough — a benign vehicle should not
manufacture an attack signature because the replay ran out of data, and the
penetration sweep's numbers should not contain that artefact.


---

## 15. Full-codebase audit — four defects, all fixed (H.56)

A file-by-file audit against the requirements document found four defects, all
on the path between the IDS and the federated learner. Two invalidate every FL
result produced before this point.

**Requirements status corrected.** This document previously implied 12 of 13
checklist items complete with only §9 partial. **§6.2 was never implemented.**
Corrected: 9 done, 1 superseded (§2 — `feature_stats.json` retired, no runtime
code references it), 2 partial (§7 consolidation, §9 sweep), 1 broken and now
fixed (§6.2).

| # | defect | severity |
|---|---|---|
| 1 | replay buffer stored **unscaled** windows — requirement §6.2 | **major** |
| 2 | shared Stage 2 model left in **train mode**, dropout live at inference | **major** |
| 3 | `ReplayBuffer` claimed thread-safety it did not implement | moderate |
| 4 | unbounded history in an indefinitely-running server | low |

### 15.1 Defect 1 — the train/serve mismatch [M]

`get_window_array()` duplicated Stage 2's preprocessing and omitted the
standardisation step. Against the shipped scaler (`sender_pos_x` mean
216,151.2; `sender_pos_y` mean 454,573.9), the TCN was **federated-trained on
raw coordinates in the hundreds of thousands and served the same features
standardised to about 0**. Fixed by routing both paths through one shared
helper — two copies of the preprocessing is what let them diverge silently.

### 15.2 Defect 2 — dropout on the live detector [M]

`vehicle.py` gives the FL client the live inference model and runs it in a
worker thread. `fit()` set `.train()` (dropout p=0.25 in three places) and never
restored `eval()`; the only thing that did was `evaluate()`, which returns early
when it has no validation windows — **before** reaching that call. Fixed by
training on a detached copy, publishing weights under a lock, and keeping the
shared instance in `eval()` always.

### 15.3 Consequence for existing results

**Every FL metric produced before H.56 was measured on a model being actively
degraded by its own training.** Those numbers should not be quoted. Together
with H.55, a `docker compose build` is required before the penetration sweep.

Full detail, the rejected alternatives, and bug-injection evidence in
BUILD_PLAN H.56. Covered by `tests/test_phase30_fl_inference_isolation.py`
(20/20); full suite **481 passed, 0 failed**.


---

## 16. Post-audit improvements (H.57) — R4, R1b, P1a, F1

### 16.1 Two DEFAULTS changed — runs before and after H.57 are not comparable

| setting | was | now |
|---|---|---|
| `REPLAY_SCENARIO` | `all` (fleet spread over 4 maps) | **`highway_7`** (single map) |
| `V2V_CHANNEL_MODEL` | did not exist | **`0`** — off, must be enabled deliberately |

### 16.2 R4 — why highway_7, measured [M]

Among senders alive at the same instant, the fraction of PAIRS within the
dataset's own 333 m range:

| scenario | senders | pairs in range | a 6-vehicle fleet |
|---|---|---|---|
| highway_7 | 143 | **55.8%** | **8.4 of 15 pairs in range** |
| urban_7 | 311 | 19.1% | 2.9 of 15 |

highway_7 gives realistic PARTIAL connectivity rather than a fully-connected or
a silent fleet. The `attacker` service needed the same pin separately — it does
not inherit the shared env anchor, and pinning only the vehicles left attack
traffic on a different map. Sixth instance of the recurring
one-place-only-setting failure (§14.4).

### 16.3 R1b — the channel model, and the limit on its range component

`V2V_COMM_RANGE_M = 333.0` is **[M]**, read off the dataset's own delivered
(sender, receiver, message) geometry — 3.0M and 4.7M pairs, both cutting off at
exactly 333 m. The PDR shape within range is **[E]**: flat to 150 m, then a
cosine-squared roll-off to zero.

**The range gate reads the CLAIMED position**, because the dataset publishes no
ground-truth position. For benign traffic that is the true position and the
gate is correct. For a position-falsification attacker it is not — the attacker
is physically near and transmits a false position, so gating on the claimed
value would drop it as out-of-range and the IDS would never see the attack it
is best at. Position falsification is our largest family.

Hence `V2V_PACKET_LOSS` (distance-independent, safe) and `V2V_RANGE_GATE`
(distance-dependent, **off by default, not for detection-rate measurement**)
are separate switches. Fixing this properly needs a dataset that publishes a
ground-truth position.

### 16.4 R3 — pseudonym rotation: **CLOSED, WILL NOT BE IMPLEMENTED**

Cheap to build (H.55 already detects the trajectory-session boundary to rotate
at, `sig_pub` is already the identity anchor, Phase 16 already evicts
identities). **Deliberately not done**, because rotation breaks per-sender state
BY DESIGN and our detector depends on it: `dt_sender`, `pos_delta_mag`, the
rolling windows and the H.47 blacklist accumulation gate all key on sender
identity. An attacker could rotate to sit permanently in a cold-start window and
never reach the 3 detections needed to be blacklisted.

That privacy-versus-detection tension is a genuine open problem in the V2X
literature and would be a real contribution — but it is a research question, not
a polish item.

**CLOSED 2026-08-14 by operator decision: R3 will not be implemented.** The
reason is recorded here so the item is not reopened by a later reader who sees
only that it is cheap to build: it is cheap to build and expensive to be right
about, because rotation breaks the per-sender state the detector depends on and
an attacker could rotate to sit permanently in a cold-start window. Anyone
revisiting it is starting a research contribution, not finishing a feature.

Detail in BUILD_PLAN H.57. Tests: `test_phase31_channel_and_perf.py` 33/33;
full suite **731 checks, 0 failures**.


---

## 17. CPU allocation study (H.63-H.65)

Six cells: highway_7, fleet 4, penetrations 0.25 and 0.50, 300 s each, under
three CPU allocations. `ATTACK_MODE` pinned to the four-family set. Channel
model off. All figures measured [M] unless marked.

### 17.1 The table

Per-receiver means. `busy` is `verify + ingest` as a fraction of wall time on
the container's CPU budget; Stage 2 is nested inside `ingest` and reported
separately. Reference: an **unthrottled** Stage 2 forward pass on an unquotaed
host is **15-25 ms**.

**Penetration 0.25 (3 benign, 1 attacker)**

| allocation | cpus | Stage 2 mean | busy | msg/s | discards | verdicts | precision | exact naming | randomPositionOffset | dosAttack |
|---|---|---|---|---|---|---|---|---|---|---|
| constrained | 1.0 | 2,670–3,306 ms | 0.47–0.52 | 1.9 | 224 | 652 | 1.0000 | 0.922 | 23.6% | 94.6% |
| **fairshare** | 6.0 | **135–235 ms** | 0.12–0.18 | 3.0 | **0** | 940 | 0.9957 | 0.947 | **95.0%** | 94.3% |
| unconstrained | 24 | 216–220 ms | 0.16 | 3.0 | **0** | 857 | 1.0000 | 0.946 | 96.3% | 93.4% |

**Penetration 0.50 (2 benign, 2 attackers)**

| allocation | cpus | Stage 2 mean | busy | msg/s | discards | verdicts | precision | exact naming | randomPositionOffset | dosAttack |
|---|---|---|---|---|---|---|---|---|---|---|
| constrained | 1.0 | 5,077–5,354 ms | **0.91–0.94** | 0.4 | **877** | 166 | 1.0000 | 0.542 | 19.0% | 0.6% |
| **fairshare** | 6.0 | **369–381 ms** | 0.73–0.75 | 2.4 | **4** | 1,134 | 1.0000 | 0.947 | **95.2%** | **49.6%** |
| unconstrained | 24 | 480–481 ms | 0.81 | 2.4 | 221 | 1,030 | 1.0000 | 0.928 | 94.5% | 27.9% |

### 17.2 What it establishes

**The receive path is Stage 2, not cryptography.** Verification is `busy`
0.002–0.006 with a 0.6–2.7 ms mean; Stage 2 is 84–96% of `ingest`. An earlier
note in this project attributed the replay/skew discards to inline verification.
That attribution was wrong by two to three orders of magnitude.

**At 0.50 penetration on one core the receiver is saturated** (`busy` 0.91–0.94)
and discards 877 messages that age past the ±30 s replay window. Moving the work
to a worker thread cannot help, because the thread shares the same core.

**fairshare outperforms unconstrained on every axis** — lower Stage 2 latency,
4 discards against 221, more verdicts, higher detection. Four containers each
permitted 24 cores on a 24-core host contend; four with six each do not. This
independently confirms the operator's earlier decision to return to a hard
per-container cap, and it is the same phenomenon as §7.2.

**Constrained detection figures measure queueing, not detection.** dosAttack at
0.6% on a saturated receiver is not a detector result. Family accuracy for
randomPositionOffset is 100% in every cell including the saturated ones, which
is the expected signature: capacity destroys throughput and window fill, not the
model's discrimination.

**Fleet 4 yields no Krum data at all.** At 0.25, `n = krum_f+3 = 4` gives
`k = n−f−2 = 1`, so the two mutually-closest clients always tie and every round
is correctly rejected (0 valid of 53–210). At 0.50, `KRUM_F=2` puts the floor at
5 against 4 clients, so no round starts. Both are the documented H.29 behaviour.
**Any FL or Byzantine-robustness claim requires fleet ≥ 5, in practice the 10
and 20 buckets.**

### 17.3 The open question

A 15–25 ms operation taking 2,670–5,354 ms under a 1-CPU quota is a **100–350×**
gap. Thread contention measured on an unquotaed host accounts for at most 1.3×
of it, so the thread-thrashing hypothesis as originally stated is **not
supported**. The remaining candidate is CFS bandwidth throttling: PyTorch sizes
its thread pool from the host core count and does not read the cgroup quota, so
a pass needing 20 ms of single-thread CPU may demand ~480 ms across 24 threads
against a 100 ms budget.

`benchmark/diagnose_stage2_threads.py` resolves this inside the container by
reading the cgroup budget and throttle counters directly.

**Until it runs, no constrained figure should be quoted as a hardware
capability**, and the §8 feasibility analysis should not rest on them.

### 17.4 RESOLVED — the diagnostic ran, and CFS throttling was the cause (H.66/H.69)

The diagnostic ran in-container. CFS bandwidth throttling was confirmed, and
**every `constrained` figure in §17.1 is a measurement of that misconfiguration,
not of the detector.** Thread-count sensitivity at a fixed 1.0 cpu quota:

| threads | Stage 2 mean | throughput | throttle events |
|---|---|---|---|
| **1** | **1.6-1.7 ms** | 599-621 msg/s | **0** |
| 2 | 1.6-1.9 ms | — | 0 |
| 4 | 5.7-5.9 ms | — | — |
| 24 | 136.6-560.0 ms | 84-335x slower | 41-168 (76-243 s stalled) |

`cpus: 1.0` is a **bandwidth** limit, not a CPU mask, so `os.cpu_count()` and
`sched_getaffinity` both still report the host's 24 cores and PyTorch sized its
pool from that. The model is far too small to amortise thread coordination: one
thread is optimal and more is always worse, monotonically.

Fixed by `common/cpu_budget.{sh,py}` — a cgroup-quota read plus a
`TORCH_MAX_THREADS` cap defaulting to 1. Effect at the worst §17.1 cell
(0.50 penetration, constrained): Stage 2 **5,077-5,354 ms -> 2.3 ms** (~2,300x),
`busy` **0.91-0.94 -> 0.011**, discards **877 -> 0**, dosAttack detection
**0.6% -> 96.8%**, exact naming **0.542 -> 0.953**.

**The load-shedding work §17.2 implied is closed as unnecessary.**

**The reversal:** with the cap in place, `unconstrained` (24 cpu / 24 threads)
becomes the WORST allocation at 345 ms and 6 discards, against `constrained`
(1 cpu / 1 thread) at 2.3 ms — a 150x gap in favour of the smaller budget.
Oversubscription is worse than an honest small quota, which is the operator's
original reason for returning to a hard per-container cap.

**Consequence for §17.1: do not quote its `constrained` columns.** The
`fairshare` and `unconstrained` columns are still valid measurements of what
they were, but all three predate the cap and none is comparable with §18.

---

## 18. The penetration sweep campaign (H.66-H.73)

The complete record from the point the sweep became measurable to the end of
run D. Chronology and derivations are in BUILD_PLAN.md H.66-H.73; this is the
consolidated version. All figures [M] unless marked.

Configuration held constant across every cell: `REPLAY_SCENARIO=highway_7`,
`REPLAY_SPLIT=Test`, channel model OFF, `cpu_mode=constrained` (vehicles
`cpus: 1.0`, attackers uncapped), 600 s per cell, `ATTACK_MODE` pinned to four
classes — `randomPositionOffset, dosAttack, reversedHeading, zeroSpeedReport`.
Any figure below is only comparable with another taken under that same
configuration.

### 18.1 Two things had to be fixed before anything was measurable

1. **The thread cap** (§17.4). Without it the `constrained` cells measure CFS
   throttling. Every cell in §18 was run with it.
2. **The image would not build.** `.dockerignore` excluded `benchmark/`, and
   H.65 had added a `COPY` of `benchmark/diagnose_stage2_threads.py`. The build
   context is assembled before any `COPY` runs, so the build failed with
   `failed to compute cache key: not found`. Fixed with a `!` negation. The
   exclusion's own comment ("No Dockerfile COPYs either — verified against all
   three") was true when written and stopped being true when the COPY landed.

### 18.2 The grid

| cell | benign | attackers | KRUM_F | k = n-f-2 | Krum feasible |
|---|---|---|---|---|---|
| 10v 0.25p | 8 | 2 | 2 | 6 | yes |
| 10v 0.50p | 5 | 5 | 5 | 3 | yes |
| 10v 0.75p | 2 | 8 | 8 | — | **no** (floor 11 > 10 clients) |
| 20v 0.25p | 15 | 5 | 5 | 13 | yes |
| 20v 0.50p | 10 | 10 | 10 | 8 | yes |
| 20v 0.75p | 5 | 15 | 15 | 3 | yes |
| **run D** (10v 0.25p) | 8 | 2 | 2 | 6 | yes |

Run D re-runs the 10v 0.25p cell with `FL_POISON_ROUND_PROBABILITY=1.0`; it is
identical in every other respect.

### 18.3 Detection — the strongest evidence the project has

| cell | receivers | verdicts | TP | FP | precision | exact naming | 'unknown' | discards |
|---|---|---|---|---|---|---|---|---|
| 10v 0.25p | 8 | 7,188 | 7,188 | **0** | 1.0000 | 0.9655 | 0.0345 | 0 |
| 10v 0.50p | 5 | 12,785 | 12,785 | **0** | 1.0000 | 0.9633 | 0.0296 | 0 |
| 10v 0.75p | 2 | 8,012 | 8,012 | **0** | 1.0000 | 0.9667 | 0.0308 | 0 |
| 20v 0.25p | 15 | 36,419 | 36,412 | 7 | 0.9998 | 0.9670 | 0.0325 | 0 |
| 20v 0.50p | 10 | 52,620 | 52,620 | **0** | 1.0000 | 0.9681 | 0.0291 | 0 |
| 20v 0.75p | 5 | 38,392 | 38,392 | **0** | 1.0000 | 0.9640 | 0.0308 | 0 |
| run D | 8 | 7,115 | 7,113 | 2 | 0.9997 | 0.9674 | 0.0325 | 0 |

**162,531 verdicts, 9 false positives, zero replay discards, zero empty-buffer
exclusions.** Exact naming is 0.963-0.968 in every cell, which is the tightest
band the project has recorded.

**How to quote the false-positive figure.** It is 0 in five cells and non-zero
in two, so "zero false positives" is not a reproducible claim — the same cell
(10v 0.25p) produced 0 and then 2. Report the range with its configuration:
**0-7 FP per 600 s per cell, i.e. 0-0.047 FP per vehicle-minute** under the
configuration named at the head of §18. This is the
aggregate-with-configuration form that §6's closure requires; it does not
reopen L10.

### 18.4 Per-class detection

Rate / exact naming, across all six sweep cells.

| class | detection rate | exact naming | family |
|---|---|---|---|
| dosAttack | 96.8-98.3% | 92-95% | same as exact |
| randomPositionOffset | 86.7-92.8% | 86-90% | **100%** |
| reversedHeading | 83.5-88.8% | **97-98%** | 97-98% |
| zeroSpeedReport | 16.9-84.5% | 0-95% | see §18.8 |

**`reversedHeading` is settled.** It had not been measured at runtime since
v10 and rested on offline F1 0.996 alone. It is now the best-named class at
97-98% exact in all six cells.

**`randomPositionOffset` names at 86-90% exact but 100% family** — the residual
error is entirely within the position-falsification family, never outside it.

**`zeroSpeedReport` is not quotable.** Its spread is a harness defect, not a
class property — see §18.8.

### 18.5 Receive path

| | busy | peak | Stage 2 mean | msg/s | discards | dominant stage |
|---|---|---|---|---|---|---|
| fleet 10 | 0.023-0.029 | 0.04-0.06 | 2.2-3.0 ms | 8.8-9.0 | 0 | ingest |
| fleet 20 | 0.094-0.122 | 0.15-0.23 | 4.5-6.3 ms | 18.1-18.8 | 0 | ingest |
| run D | 0.02 | 0.04 | 3.1-3.2 ms | 8.8 | 0 | ingest |

At fleet 20 the loop consumes roughly **one tenth of one core** while sustaining
18 msg/s per receiver. Crypto escalation/revert was symmetric in every cell
(8/8, 5/5, 2/2, 15/15, 10/10, 10/10, 8/8).

**Blacklist precision is 1.0000 in all seven cells** (16/25/16/75/100/76/16
escalations, none on a benign sender), against the pre-gate 0.118-0.212 and
post-gate 0.40-0.55 recorded in §6.9. The H.47 three-detections-in-10 s gate is
doing what it was added to do.

**The analyser's blacklist `subtype` column should not be reported.** The gate
fires around the third message from a sender, long before the 15-message Stage 2
window fills, so `CONFIRMED MALICIOUS` is structurally always `class='unknown'`.
It reads `0.0000 correct` in every cell and that is an artefact of ordering, not
a naming failure.

### 18.6 Krum — a harness artefact, then the real result

**The artefact.** `attacker/fl_poisoning.py`, on a round it decides not to
poison, returns `list(parameters)` — the unchanged global model it was just
sent. Every abstaining attacker in a round is therefore byte-identical to every
other, sits at pairwise distance exactly 0, scores identically, and the round is
correctly rejected as TIED. It escapes both existing gates because it reports
`num_examples=50`, not 0.

A binomial model — `n` attackers, abstention probability 0.6, P(at least 2
abstain) — predicts every cell within two percentage points:

| cell | attackers | k | predicted tie | observed tie | validity |
|---|---|---|---|---|---|
| 10v 0.25p | 2 | 6 | 0.360 | 0.373 | 62.7% |
| 10v 0.50p | 5 | 3 | 0.913 | 0.920 | 8.0% |
| 20v 0.25p | 5 | 13 | 0.913 | 0.936 | 6.1% |
| 20v 0.50p | 10 | 8 | 0.998 | 1.000 | 0.0% |
| 20v 0.75p | 15 | 3 | 1.000 | 1.000 | 0.0% |

The tie rate is a function of **attacker count alone** — not of `k`, not of
fleet size, not of penetration except through attacker count. An earlier
hypothesis that `k` controls validity is refuted by the table: k=13 gives 6.1%
while k=6 gives 62.7%.

**Run D confirms it.** At `FL_POISON_ROUND_PROBABILITY=1.0` no attacker ever
abstains, so the model predicts 0% ties:

| 10v 0.25p | poison_prob | rounds | valid | tied | validity |
|---|---|---|---|---|---|
| original | 0.40 | 919 | 576 | 343 | 62.7% |
| **run D** | **1.00** | 679 | **651** | 28 | **95.9%** |

Measured 4.1% against a predicted 0%. **The artefact accounts for 33.2 of the
37.3 observed points.**

**The residual 4.1% is the genuine broadcast-convergence mechanism.** All 28
ties are groups of exactly two, at equal NON-zero scores, between two BENIGN
clients (0.1570/0.1570, 0.2846/0.2846, 0.0747/0.0747) — two vehicles whose
replay buffers converged under Redis broadcast. That mechanism (H.51) was never
wrong; it was buried under something an order of magnitude larger. **Its true
magnitude is 4.1% at two attackers, not the 37.3% it was credited with.**

**The Byzantine-robustness result.** Over all 679 scored rounds of run D
(1,358 poisoner scores, 5,432 benign):

    poisoner Krum score    161.62 - 162.92
    benign   Krum score      0.039 -   6.011
    worst-case separation           26.9x   (the populations never overlap)
    poisoner selected           0 / 679

**Krum selected a benign client in every round it decided, and the two
populations are separated by at least 26.9x in the worst round of 679.** This is
the first Byzantine-robustness measurement in the project not dominated by a
harness artefact, and the first from a fleet where `k = 6` is meaningful — every
fleet-4 run had `k = 1` (§17.2, H.29).

Quote it with its configuration: fleet 10, 20% penetration, 4 attack classes,
label-flip poisoning every round, highway_7, cpus 1.0.

**Detection is the control.** Run D differs from the original cell by 73
verdicts, 0.002 exact naming and 2 false positives — within noise on every
column, as it must be, since the setting touches the FL path only.

### 18.7 What this campaign invalidates

- **Every Krum validity figure recorded before run D.** 62.7% at fleet 10 is
  not "Krum works 62.7% of the time"; it is "two attackers both abstained in
  36% of rounds". The 6.1%/0%/0% cells are not robustness failures either.
  True robustness was **understated**, not overstated — rounds rejected for an
  identical-abstainer tie are rounds where Krum was never given a discriminable
  problem.
- **§17.1's `constrained` columns** (§17.4).
- **`FL_POISON_ROUND_PROBABILITY` did not reach the container at all** before
  H.72 — it was declared in neither `docker-compose.yml` nor
  `attacker/Dockerfile`, so exporting it on the sweep command line was silently
  discarded. Run D would have reproduced the 0.4 default and the result would
  have been read as REFUTING the diagnosis. **A wrong conclusion, not a wasted
  hour.** All four `FL_POISON_*` settings are now compose passthroughs with no
  baked image ENV, and `test_phase31` asserts both properties for seven settings.
  Tenth instance of the project's recurring "setting present in one place only"
  failure mode.
- A survey prompted by it found the gap is far wider: **51 settings across three
  services are read by runtime code but not declared in compose** (vehicle 15,
  attacker 13, fl_server 23). That is §14.4 (config centralisation, option C)
  with a measured scope.

### 18.8 The `replay_source` trace-length defect — FIXED (H.74)

**`zeroSpeedReport` at 0.25p reads 16.9% detection with 1% exact naming, and it
is a harness measurement.** The cause is in the source traces.

`common/replay_source.py` selects a sender in two passes: pass 1 filters on the
raw row count with a threshold of `WINDOW_SIZE` (15); pass 2 materialises that
sender and deduplicates on `messageID`, because the flat table carries one row
per receiving vehicle. **The filter is applied to the pre-dedup count and the
trace is delivered post-dedup.**

The code justifies the threshold with "~2 rows per real message". Measured
against `dataset/flat/highway_7/Test`, the true inflation is up to **71x**:

    zeroSpeedReport       veh_24649   raw 1,001  ->  14 real messages
    randomPositionOffset  veh_26482   raw   211  ->   3 real messages

A threshold of 15 applied to a 70x-inflated count excludes nothing. **A sender
with 3 real messages passes a filter whose stated purpose is to guarantee 15.**
Of the senders the filter declares eligible:

| subset | eligible | deliver < 15 | share | shortest | median | longest |
|---|---|---|---|---|---|---|
| zeroSpeedReport | 98 | 8 | 8.2% | 2 | 41 | 100 |
| reversedHeading | 99 | 7 | 7.1% | 4 | 41 | 107 |
| randomPositionOffset | 98 | 6 | 6.1% | 3 | 42 | 307 |
| dosAttack | 100 | 4 | 4.0% | 2 | 149 | 1,228 |

A trace shorter than `WINDOW_SIZE` can never fill a Stage 2 window, and since
H.55 a cursor rewind is a trajectory-session boundary that resets the window
rather than wrapping through it. Stage 2 is therefore **structurally unable** to
name anything from such a sender.

**The draw is deterministic.** `_stable_index` is `int(digits) % n`, so
`attacker_01` always takes index 1 of the sorted eligible list, `attacker_02`
index 2, and so on:

    zeroSpeedReport (98 eligible)     a01 -> 14,  a02 -> 14,  a12 -> 14
    randomPositionOffset (98)         a07 ->  3

**Every 2-attacker run at 10v 0.25p reproduces 0% `zeroSpeedReport` naming,
permanently.** The two runs agreeing at 1% and 0% was not a coincidence
surviving a re-roll; there is no roll. This is a fixed, enumerable hole at low
penetration, not a sampling artefact that more campaigns would average out.

**Which figures are affected.** Any cell whose attacker set includes a01, a02 or
a12 has a dead `zeroSpeedReport` campaign; any cell including a07 has a dead
`randomPositionOffset` campaign. That covers every cell run so far.
`dosAttack` (21-885 messages for a01-a15) and `reversedHeading` (23-91) have no
dead campaign at any attacker count used, so their figures in §18.4 stand.

**FIXED in H.74**, and two recommendations made along the way were wrong. Pass 1
now counts distinct `messageID` as a single Arrow hash aggregate, so the
threshold means what its name says, and selection indexes the filtered list.

**The fix is cheaper than the code it replaces.** The earlier recommendation
(verify after pass 2 and re-pick) rested on the assumption that counting
correctly costs more. It does not — the old pass 1 was a per-batch Python loop:

| scenario | pass 1 before | pass 1 after |
|---|---|---|
| highway_7 baseline | 7.60 s / +211 MB | **0.58 s / +56 MB** |
| urban_7 baseline | 12.42 s / +285 MB | **5.37 s / +283 MB** |

**A forward-probe variant was tried and rejected by measurement.** Probing
forward from a position in the full sender list would have moved only the broken
draws, keeping earlier figures comparable. It collides: `attacker_01` and
`attacker_02` both landed on `veh_25305`, i.e. two identities broadcasting one
trajectory. Distinctness beat continuity, so every draw moves and **runs before
H.74 are not sender-for-sender comparable with runs after it.**

The five draws that were broken:

    attacker_01  zeroSpeedReport        veh_24649  14  ->  veh_25305   22
    attacker_02  zeroSpeedReport        veh_25108  14  ->  veh_25625   41
    attacker_12  zeroSpeedReport        veh_27818  14  ->  veh_27912   47
    attacker_07  randomPositionOffset   veh_26482   3  ->  veh_26856  306
    vehicle_19   benign baseline        veh_24892   7  ->  veh_24941   33

The `HARD_MIN_MESSAGES` fallback and its warning are reachable for the first
time. Under the row count `eligible` was never empty, so the one diagnostic
written for this exact failure had never fired in any run.

Verified by `tests/test_phase34_replay_trace_length.py`, **39 checks** — six
blocks on a synthetic fixture (including bug injection against the old rule) and
one against the real dataset covering four scenarios and four attack subsets,
asserting every draw fills a window and twenty ids resolve to twenty distinct
senders.

### 18.0 SUPERSEDED BY §20 — read that first

**Everything in §18.3-18.6 measured a harness that no longer exists.** H.74
moved every replay sender assignment, H.75.4 replaced the poisoning axis, and
H.75.5 changed what Krum scores. The sweep was re-run on 2026-08-14 and the
current numbers are in **§20**. §18 is retained because its DIAGNOSES — the
abstention artefact, the trace-length defect, the singleton-FP finding — are
what the re-run was built on, and those still stand.

Quick pointer to what changed: Krum validity **62.7/8.0/6.1/0/0 -> 94.2/96.3/
93.8/88.3/91.8%**, and `zeroSpeedReport` detection **16.9% -> 69.6-92.7%**.

### 18.9a The stealth axis changed (H.75.4) — read before quoting any FL number

`FL_POISON_ROUND_PROBABILITY` is **retired**. The Bernoulli skip returned the
global model unchanged, which made every abstaining attacker byte-identical and
tied the round — the artefact §18.6 documents. The stealth axis is now
`FL_POISON_STRENGTH` in (0, 1]:

    w_out = w_global + strength * (w_poisoned - w_global)

**strength 1.0 reproduces every pre-H.75 result exactly**, so run D stands. Any
strength > 0 gives a per-attacker distinct update because the RNG is seeded per
vehicle, so the tie is removed by construction rather than by luck.

**The scaling is LINEAR, verified: ratios 1.0000 / 0.5000 / 0.1000 / 0.0370 /
0.0100 at the nominal strengths.** Krum uses unsquared L2, so a poisoner's
score should scale roughly linearly too, and with 161.6-162.9 against a benign
maximum of 6.011 at strength 1.0, **parity is predicted near strength 0.037**.
The interesting range is 0.01-0.10 and a five-point sweep (1.0, 0.3, 0.1,
0.037, 0.01) brackets it.

The first implementation had a real bug — a numpy view where a copy was needed,
so only the noise was scaled and the attack never weakened. It was caught by
measurement, not review, and `tests/test_phase36_poison_strength.py` now
asserts the linearity and the bug's signature (BUILD_PLAN H.75.4).

### 18.9 What remains open

1. **The sweep needs re-running, for FOUR independent reasons that point at
   the same set of runs.** H.74 moved every sender assignment, so §18.3-18.4
   measure a harness that no longer exists. §18.7 invalidated the Krum figures
   for 10v 0.50p and both 20v cells. H.75.4 replaced the poisoning axis, and
   H.75.5 changed what Krum scores. **One re-run settles all four**, and it must
   be a re-run rather than a continuation — no figure from before 2026-08-14 is
   comparable with one after it.
2. §17.1 needs re-running under the thread cap if a CPU-allocation table is
   wanted at all; §8's hardware feasibility should be re-derived from the
   measured 1.6-1.7 ms rather than its current `[E]` estimates.
3. Five older sections still carry superseded figures and have not been
   revised: §9 (leads with the pre-run-D Krum framing), §10 (test counts),
   §13 (a next-steps list predating H.42), §8 (`[E]` estimates), and
   `benchmark/METRICS_FOR_PAPER.md` (lists "Krum 0/90" among the defensible
   claims). **Deliberately deferred to after the re-run**, because four of the
   five would have to be rewritten twice otherwise.

### 18.10 Fleet 5 — analysed, and NOT recommended (H.75.9)

Gurjar et al.'s client-count axis is (1, 3, 5, 8, 10); ours is 4, 10, 20, so
only 10 overlaps. A fleet-5 cell was considered to add a second overlap point.

**The Krum arithmetic rules out two of the three penetrations.** Floor is
`max(MIN_AVAIL, MIN_FIT, krum_f+3)` and `k = n - f - 2`:

| cell | attackers | KRUM_F | floor | k | outcome |
|---|---|---|---|---|---|
| 5v 0.25p | 1 | 1 | 4 | **2** | viable |
| 5v 0.50p | 2 | 2 | 5 | **1** | H.29 degenerate — every round ties by construction |
| 5v 0.75p | 3 | 3 | 6 | — | floor 6 > 5 clients, no rounds start |

So a fleet-5 sweep buys **one** usable FL cell, not three.

**And that one cell does not compare to what it was meant to compare to.**
Gurjar's clients are RSUs / geographic clusters, ours are per-vehicle with no
aggregating gateway; and their setting has **no adversary at all**
(`byzantine_robust=False`, `adversarial_clients=False` in
`benchmark/paper_reference.py`, both verified against the text). Our 5v cell
necessarily has one attacker, because a 0-attacker cell is not a penetration
sweep point. So the axis being "compared" is client count under two different
client definitions and two different threat models.

**DECISION: do not add fleet 5.** The comparison it would support is weaker
than the one already written into `benchmark_ids.py`, which states FedProx
corroboration and the shared Flower framework as what IS comparable and the
Byzantine axis as a gap we fill rather than a result we beat (18.11). Adding a
cell that yields one FL point and no clean comparison is not worth a
600-second run plus its analysis in a re-run that is already six cells.

**What would change this:** if the write-up needs a client-count scaling curve
of our own — round duration, convergence, or Krum validity against fleet size —
then 5v 0.25p is worth having as OUR datum, described as ours. That is a
different justification from "overlapping Gurjar", and it should be stated that
way if it is taken.

### 18.11 The Byzantine axis is a GAP WE FILL, not a comparison we win

Agreed wording for the write-up, carried unchanged from what
`benchmark_ids.py` already prints:

> Gurjar et al. compare aggregation strategies (FedAvg, FedProx, FedYogi)
> under **benign clients only**. There is no adversarial client and no
> Byzantine-robust aggregator in their setting. We therefore do not claim to
> beat them on robustness — there is no baseline to beat. We add the axis.

The result to state, with its configuration attached: **Krum selected a
poisoner 0 times in 679 rounds, with poisoner scores 161.62-162.92 against
benign 0.039-6.011 and a worst-case separation of 26.9x**, at fleet 10, 20%
penetration, 4 attack classes, label-flip poisoning every round, highway_7,
`cpus: 1.0`. And the limit alongside it: **only that one cell is valid; the
other five have not been re-measured** (18.7, 18.9).

Corroboration that IS available from Gurjar: **FedProx wins for them too**,
which independently supports our aggregation choice, and both use Flower, so
client-count scaling is a comparable axis in principle (18.10).

### 18.12 The blacklist tier, swept (H.75.8)

The verdict tier has been swept before (H.41.4, 0.995 -> 0.9995). The blacklist
tier — the one that flips crypto mode — had never been, and H.41.4 flagged that
gap itself. It is now closed, offline, from logs already captured.

**It is not a threshold sweep.** Since H.47 the blacklist is a temporal gate —
N verdicts on one sender within W seconds — so it has three parameters:
`(stage1_threshold, BLACKLIST_MIN_DETECTIONS, BLACKLIST_WINDOW_S)`.
`benchmark/blacklist_grid.py` replays that gate over the verdict stream.
Validated first: at the shipped settings it reproduces run D exactly (16
events, 16 TP, 0 FP), matching the live run.

**All seven cells, 162,531 verdicts, 80 grid points:**

| threshold | min_det | TP | FP | precision |
|---|---|---|---|---|
| 0.9681-0.995 | **1** | 323 | **9** | 0.9729 |
| 0.9681-0.9995 | 2, 3, 5 | 323 | **0** | **1.0000** |
| 0.999 | 1 | 323 | 2 | 0.9938 |
| 0.9995 | 1 | 323 | 0 | 1.0000 |

**Window length is irrelevant across 5, 10, 20 and 30 s** — identical counts at
every `min_det`. **True positives are 323 at every one of the 80 points**, so
the gate costs nothing at any setting.

**The finding: every false positive in the campaign was a SINGLETON.** No
benign sender ever produced a second verdict within 30 seconds of a first. The
9 FPs are exactly the 9 in 18.3 (7 in 20v 0.25p, 2 in run D). Consequences:

- The H.47 gate's entire value is the step from 1 detection to 2. **The third
  detection buys nothing measurable** — it is margin, not requirement, and that
  is worth saying rather than implying the 3 was tuned.
- Raising the Stage 1 threshold barely touches this tier: 0.9681 through 0.995
  are identical, and only 0.9995 removes the FPs at `min_det=1`, which
  `min_det=2` already does for free.
- It characterises the FP process as **isolated, uncorrelated single-message
  events rather than bursts**, consistent with L10's closure as an intrinsic
  per-message error rate. This is a description of an existing measurement and
  does not reopen L10.

**Two limits travel with these numbers**, printed by the tool on every run:
log timestamps are 1-second resolution (~10% quantisation on a 10 s window),
and the replay reproduces the DECISION not the CONSEQUENCE — a live blacklist
also suppresses the sender's later messages, so every count is an upper bound.
Precision is far less affected, being a ratio over the same stream.

---

## 19. Configuration: one surface, one test (H.75.6)

FINDINGS 14.4 option C, implemented. **This closes the deferred item.**

### 19.1 Why, in one line

Twelve recorded instances of one failure — a setting exists in more than one
place and the wrong one silently wins. Three of them blocked the penetration
sweep. H.72's instance would have produced a **wrong conclusion**, not merely a
wasted run.

### 19.2 What exists now

| piece | what it is |
|---|---|
| **`.env`** | the single file an operator edits; compose reads it automatically. `.env.example` ships beside it |
| **`common/runtime_config.py`** | the registry: 89 settings with type, default, owning services and reasoning |
| **`docker-compose.yml`** | 20 literals converted to `${VAR:-default}`; 31 previously-undeclared settings added; every service now declares what it reads |
| **all three Dockerfiles** | every baked tunable removed (7 + 6 + 7) |
| **`tests/test_phase35_runtime_config.py`** | 16 checks, including bug injection |

**Suite after the H.75 package: 43 files, 1,199 checks, 0 failed, nothing skipped.**

**Precedence, and it is now documented in `.env` itself:** an exported shell
variable, then `.env`, then compose's `${VAR:-default}`, then the Python
call-site default. The last three are asserted EQUAL by the test, so they
cannot silently disagree.

### 19.3 The design choice worth knowing

`runtime_config.py` is **not** a wrapper every call site routes through.
Rewriting 56 settings across 15 modules in one change would have put 870
passing checks at risk to fix a class of bug a test can catch instead. Call
sites keep their own `os.environ.get(NAME, DEFAULT)`; the test asserts the
three copies are equal. **Three copies that cannot diverge are safe — the
failure mode was always divergence, never multiplicity.**

### 19.4 THE INVERTED ASSERTION

`OMP_NUM_THREADS` must be **absent** from compose, and the test asserts its
absence rather than its presence. `common/cpu_budget.sh:80` returns early when
it is already set, so declaring it in compose silently reverts the entire H.69
thread cap — **a 2,300x Stage 2 latency regression**. The test also asserts the
shell guard it depends on still exists, so it cannot end up protecting a
mechanism that has moved.

Three other settings are excluded for their own reasons: `VEHICLE_ID` (derived
from the Redis counter, H.43), `REPLAY_DATASET_ROOT` (resolved from the mount)
and `FL_CHECKPOINT_FILENAME` (inside the image; `model/` is COPYed, not
mounted).

### 19.4a A passthrough with an EMPTY default is not a no-op (H.75.10)

**This package's own config work took the fleet down on its first real run.**
`REPLAY_SUBSET` was added as `"${REPLAY_SUBSET:-}"`, which SETS the variable to
the empty string. The call site used `os.environ.get(NAME, default)`, which
applies its default only when the name is ABSENT — so `subset` became `""`,
matched no dataset rows, and every vehicle died at generator construction.
Attackers derive their subset from the attack class and were unaffected, which
is why the smoke run showed attackers replaying and vehicles silent.

The drift test compared the three defaults for EQUALITY and passed, because
empty equals empty. Equality was the wrong property. Check [9] now asserts that
no empty-default setting is read with the two-argument form.

The same hazard was already documented in this package for `OMP_NUM_THREADS`
and then walked into two settings later — identifying a failure mode is not the
same as testing for it.

**The suite could not have caught it, and that was the real gap.** 909 checks
passed while the fleet could not start, because every test constructs objects
under the DEVELOPER's environment, where these variables are simply ABSENT. The
defect exists only under the environment compose RENDERS. `tests/test_phase37_container_env.py`
(17 checks) now reproduces that rendering per service and runs the actual
startup path under it — including constructing the real `ReplayGenerator` and
asserting a non-empty trace, which is the assertion that would have caught
this. It also asserts that the set of variables rendering EMPTY is exactly the
two known-safe ones, so a new one is a test failure rather than a future
outage.

**A configuration test that only compares strings proves the wiring is
CONSISTENT, not that it WORKS** — and an empty default satisfies consistency
perfectly.

### 19.5 The test found two live defects on its first run

1. **20 baked Dockerfile ENVs** — the H.20/H.43 trap, still present across all
   three images. Removed.
2. **`REPLAY_SCENARIO` code default was `"all"` while compose said
   `"highway_7"`.** H.57's change of default lived ONLY in compose, so any run
   outside compose — a test, a benchmark, a direct `docker run` — silently
   spread the fleet across four maps 2-3 km apart, the very configuration H.57
   removed. **This is why CLAUDE.md documented both values in different
   sections.** Code default aligned to `highway_7`.

One divergence is DECLARED rather than removed: `ATTACKER_INTERVAL_S` is 1.0 at
the call site and 0.1 in compose, deliberately, because a flood needs a faster
fallback than a benign vehicle. The registry carries a `compose_default` field
so the test can tell intent from drift — without it a real divergence could
hide behind a known one.

---

## 20. The post-H.75 sweep — CURRENT RESULTS (H.76)

Run 2026-08-14 on the build carrying H.74 and H.75.1-H.75.11. **These supersede
§18.3-18.6 entirely.** Configuration, held constant and part of every number
below: highway_7, `REPLAY_SPLIT=Test`, channel model OFF, `cpu_mode=constrained`
(vehicles `cpus: 1.0`, attackers uncapped), 600 s per cell, Stage 1 operating
point **0.9950**, `ATTACK_MODE` pinned to `randomPositionOffset, dosAttack,
reversedHeading, zeroSpeedReport`.

### 20.1 Detection and FL, all six cells

| cell | verdicts | FP | precision | exact naming | Krum validity | *pre-H.75* |
|---|---|---|---|---|---|---|
| 10v 0.25p | 7,482 | 0 | 1.0000 | 0.969 | **94.2%** (533/566) | 62.7% |
| 10v 0.50p | 12,065 | 4 | 0.9997 | 0.965 | **96.3%** (465/483) | 8.0% |
| 10v 0.75p | 8,360 | 0 | 1.0000 | 0.969 | n/a — below floor | n/a |
| 20v 0.25p | 38,927 | 40 | 0.9990 | 0.950 | **93.8%** (240/256) | 6.1% |
| 20v 0.50p | 51,869 | 0 | 1.0000 | 0.969 | **88.3%** (280/317) | 0.0% |
| 20v 0.75p | 38,060 | 8 | 0.9998 | 0.955 | **91.8%** (236/257) | 0.0% |

**156,763 verdicts · 52 false positives · zero replay discards · zero duplicate
collapses.**

**The FL axis is valid at every runnable cell for the first time.** Rejections
are now **exclusively ties** (3.7-11.7%); zero degenerate and zero vacuous
rounds anywhere. That residual is the genuine broadcast-convergence effect
(H.51), finally visible because the artefact that swamped it is gone.
10v 0.75p correctly starts no rounds — 10 clients against a floor of 12.

Receive path: busy 0.03-0.10, Stage 2 3.1-6.3 ms, 8.6-18.6 msg/s, **0
discards**. Crypto symmetric in all six cells.

### 20.2 Per-class

Detection rate / exact naming, across the six cells:

| class | rate | exact | family |
|---|---|---|---|
| dosAttack | 96.0-98.2% | 90-93% | same as exact |
| randomPositionOffset | 88.3-91.9% | 86-89% | **100%** |
| reversedHeading | 82.8-87.1% | 95-99% | 95-99% |
| zeroSpeedReport | **69.6-92.7%** | 87-91%, one outlier at 10% | see §20.5 |

**`zeroSpeedReport` is the H.74 fix showing up**: it was 16.9% detection with
1% naming at 0.25p, and is now 69.6-92.7%. Every source draw is now >= 17
messages; the logs report `90/100 senders have a full 15-message window`.

`randomPositionOffset` names at 86-89% exact but **100% family** — the residual
error is entirely inside the position-falsification family, never outside it.

### 20.3 THE DETECTION-MARGIN CURVE — the strongest FL result the project has

Five attack magnitudes at 10v 0.25p, 600 s each. A poisoner counts as SELECTED
only if the selected index is among the `f` highest scorers IN THAT ROUND.

| strength | poisoner min | ratio to s=1 | benign min | separation | **poisoner selected** |
|---|---|---|---|---|---|
| 1.0 | 161.665 | 1.00000 | 0.017 | 9,399x | **0 / 693** |
| 0.3 | 48.514 | 0.30009 | 0.040 | 1,216x | **0 / 700** |
| 0.1 | 16.168 | 0.10001 | 0.034 | 470x | **0 / 722** |
| 0.037 | 5.988 | 0.03704 | 0.027 | 219x | **0 / 737** |
| 0.01 | 1.622 | 0.01003 | 0.131 | 12.4x | **0 / 664** |

**Krum never selected a poisoner across 3,516 scored rounds spanning two orders
of magnitude of attack magnitude.** Validity stayed 94.7-99.5% throughout.

**Linearity confirmed to five significant figures** — the ratio column
reproduces the nominal strength exactly, which is what an unsquared-L2 Krum
score must do under a linear interpolation of the update.

**The predicted parity point of s ~ 0.037 was WRONG, and instructively so.** It
came from the benign MAXIMUM (6.011/162) — where the two score bands touch. But
Krum selects **argmin**, so a poisoner wins only by beating the benign
**MINIMUM**, which sits at 0.017-0.131. Parity needs s ~ 0.131/162 ~ **0.0008**,
an attack ~1,250x weaker than full. **The correct predictor is benign-min, not
benign-max.**

**How to quote this.** With its configuration attached, and with the honest
limit that it is one cell (fleet 10, 20% penetration) swept across magnitude —
not a sweep of penetration AND magnitude jointly.

### 20.4 False positives are TIME-CORRELATED but singleton per pair

The 40 FPs in 20v 0.25p arrived in **two bursts — 26 at 09:24:45 and 14 at
09:26:10** — across three senders. That is a fleet-wide synchronised trigger,
not the independent per-message error §18.12 assumed.

**The H.47 gate is unaffected.** Blacklist grid over all six cells:

| min_det | TP | FP | precision |
|---|---|---|---|
| 1 | 307 | **52** | 0.855 |
| **2, 3** | 307 | **0** | **1.0000** |

Identical at 10 s and 30 s windows. The bursts are correlated in TIME across
the fleet but **singleton per (receiver, sender) pair** — exactly the key the
gate accumulates on. §18.12's conclusion survives on independent data; its
mechanism is now better described.

**This does not reopen L10.** It refines the description: the FP process is not
memoryless, but it never repeats a pair, and a shared trigger exists that
future work would look for at fleet level rather than per receiver.

**The shared trigger is not identified, and identifying it is NOT scheduled —
see the standing decision in §20.5.** The record is the deliverable: two bursts,
26 verdicts at 09:24:45 and 14 at 09:26:10, across three senders, in the
20v 0.25p cell. Fleet-wide synchronisation with singleton per-pair incidence is
everything the data support.

### 20.5 Open, and deliberately not explained — CLOSED AS OPEN, DO NOT REOPEN

**Standing decision (2026-08-14).** The two observations recorded here and in
§20.4 are **reported as unexplained and stay that way.** They are not open
tasks, not a backlog item, and are not to be raised as a next step again. Both
are characterised from measured data with the obvious hypothesis already tested
and ruled out; an unexplained observation stated cleanly is stronger evidence
than a speculative cause. Same disposition as L10 (§6), for the same reason.

Anything an investigation would need is written down below and in §20.4 so a
later reader can pick either up from a standing start. That is the deliverable.

**The two observations are:** the `zeroSpeedReport` naming outlier (this
section) and the shared trigger behind the fleet-wide false-positive bursts
(§20.4).

`zeroSpeedReport` naming in 20v 0.25p is **10% exact / 26% family** against
87-91% in the other five cells. The shortest draw there is 17 messages, two
above `WINDOW_SIZE`, so marginal window fill is the obvious suspect — but
20v 0.75p draws the same 17- and 22-message senders and names at 87%. **The data
do not establish the cause.**

For whoever picks it up: H.74 guarantees *a* full window, not *many*. Seventeen
messages yield three windows; forty-one yield twenty-seven. If the effect is
real the fix is a `2 x WINDOW_SIZE` threshold, at the cost of a smaller
eligible pool.

### 20.6 Provenance note

These runs used the sweep script from before H.75.11, so `meta.json` records
`stage1_threshold: "artifact"` while every container logged 0.9950. The
H.75.11 cross-check caught it on all six cells and printed the actual value —
the mechanism working as designed. Trust the log, not the meta, for these
six; later runs will agree.

---

## 21. The majority-Byzantine experiment — 9 attackers, 1 benign (H.77)

Run 2026-08-14 on the post-H.75 build, as two cells on the same fleet
composition (9 attackers, 1 benign vehicle), differing only in `KRUM_F`.
Everything else held at the §20 configuration: highway_7, `REPLAY_SPLIT=Test`,
channel model OFF, vehicles `cpus: 1.0`, Stage 1 point **0.9950**,
`FL_POISON_STRENGTH=1.0`, all nine attackers poisoning **every** round.

This replaces the registered "five attackers / no benign" item (§14.3), which
is **not runnable and would not have been informative**: the sweep script skips
zero-benign cells, at honest `KRUM_F=5` the client floor of 8 exceeds the fleet
so no round ever starts, and with no benign vehicle there is no IDS, so the
CONSEQUENCE of corruption is unmeasurable. Nine-and-one keeps a single honest
observer to measure against while pushing Byzantine control well past Krum's
tolerance.

### 21.1 Cell A — fail-safe (`KRUM_F=9`)

Client floor `max(MIN_AVAIL, MIN_FIT, krum_f+3)` = **12** against a fleet of
**10**. Server ran 15:44:48-15:54:22 (9 min 34 s).

**Zero rounds aggregated. Zero Krum invocations. The global model was never
touched.** 64 below-floor refusals and 12 re-settle cycles; the server logged
the actionable message every time (`Scale up the fleet or lower KRUM_F`) and
never blocked — it skipped fit *and* evaluate and retried, backing off to an
untimed wait after 5 consecutive refusals.

**This is protection by refusing to aggregate, not by Krum.** The prediction in
§14.3 was right about the mechanism at honest `KRUM_F`, and it is the only cell
in the project where the floor guard is the sole line of defence.

### 21.2 Cell B — Krum on a false premise (`KRUM_F=1`) — THE RESULT

Floor 4 against 10 clients, so rounds run. Krum's own tolerance is
`f < (n-2)/2` = 4; the actual Byzantine count is **9**, more than double the
bound, and 90% of the fleet. Server ran 15:57:18-16:07:05; **186 rounds
completed and scored** (187 was cut off by log capture).

| | value |
|---|---|
| rounds scored | **186** |
| `krum_valid=True` | **186 / 186 (100.0%)** |
| degenerate / tied / vacuous | **0 / 0 / 0** |
| distinct client ids selected | **1** |
| poisoners selected | **0 / 186** |

**Krum selected the single honest client in every one of 186 rounds.** The same
Flower id (`8b414428…`) won every round. Identification is independent of the
id: the winner's `samples` count grows 152 -> 800 (a vehicle's replay buffer
filling to its cap), while every attacker reports the fixed `n_fake=300`.

Scores were bimodal and stable across all 186 rounds:

| | mean | range |
|---|---|---|
| selected (honest) | **189.2929** | 189.0590-189.5905 |
| lowest poisoner | **255.8590** | 255.4353-256.1879 |

**Why it works, and it is NOT Byzantine robustness.** The nine poisoners perturb
independently, so they do not form a cluster — they form a shell of radius `d`
around the honest update, mutually `sqrt(2)·d` apart. With `k = n-f-2 = 7`:

    honest score    = 7d              (all seven nearest are poisoners)
    poisoner score  = d + 6·sqrt(2)·d = 9.4853d

Predicted ratio **1.3550**; measured **1.3517**. The honest client is the
geometric centre of the attack cloud, so it wins the argmin **by construction**.

**The correct reading, and the one to publish.** Krum's guarantee is void here
and the outcome is not evidence that it holds beyond its bound. What the cell
establishes is a *sufficient condition* for survival: **uncoordinated poisoners
cannot outvote a lone honest client, however many of them there are, because
independent perturbations do not cluster.** The converse is already known and
already handled — `m` colluding clients submitting one identical vector are at
pairwise distance 0 and win by construction (H.75.5), which is precisely what
`KRUM_COLLAPSE_DUPLICATES` exists to catch. **Never quote 186/186 as "Krum
tolerates 90% Byzantine."** Quote it as "independent poisoning at 90%
penetration failed to displace the honest client; coordinated poisoning is a
different attack and is defended elsewhere."

The FL attack detector raised **0** anomaly alerts in either cell — the
poisoners' score band was stable, so its sigma=2.0 / 3-consecutive rule never
fired. Detection of the poisoning came from Krum's ranking, not from it.

### 21.3 Detection side — the honest observer

Both cells kept a working IDS on the single benign vehicle, which is the whole
reason for choosing 9+1 over 10+0.

| | Cell A | Cell B |
|---|---|---|
| verdicts | 3,427 | 3,543 |
| distinct senders flagged | 9 / 9 attackers | 9 / 9 attackers |
| confirmed detections (H.47 gate) | 11 | 11 |
| **false positives** | **0** | **0** |
| receive-path discards | 0 | 0 |

**Every attacker was found, and nothing else was.** All 11 gated detections in
each cell name an attacker; the count exceeds 9 because two senders re-tripped
the gate after their blacklist entry expired. Receive path stayed healthy under
a 9:1 attacker ratio — 5.3-13.2 msg/s at `busy_total` 0.025-0.071, zero
discards.

Naming behaves exactly as §20 describes: the first verdict on any sender is
`class='unknown'` at `stage=stage1_only` (window 1-4 of 15), and the subtype
arrives once the window fills. That is why 9 of the 11 gated detections carry
`unknown` — the gate confirms at three detections within 10 s, which under a
1 s cadence is reached before Stage 2 has a window. **The gate fires on Stage 1
alone by design; the subtype is a label on the alert, not a precondition for
it.**

### 21.4 Blast radius, confirmed

`model/` is COPYed into the image and not bind-mounted, so `fl_checkpoint.pt`
lives inside the container. Cell B wrote 18 in-flight checkpoints and all were
discarded by `docker compose down`. **A corrupted global model cannot leak into
a later run** — and in this run nothing was corrupted to begin with.

### 21.5 What is still not measured

- **Coordinated (identical-update) majority poisoning.** The one case where a
  Byzantine majority provably wins, and the case `KRUM_COLLAPSE_DUPLICATES`
  targets. The collapse path has never fired in a real run — it is covered by
  `tests/test_phase20_krum_round_quality.py` only.
- **Cell B at honest `KRUM_F`.** `KRUM_F=1` under 9 attackers is a deliberately
  mis-parameterised server. A correctly-parameterised one refuses (Cell A).
  There is no setting at which this fleet both runs and is honestly configured.
- **Accuracy of the resulting global model.** Only selection was measured, not
  whether 186 rounds of single-client training helped or hurt Stage 2.

---

## 22. Built but not yet run — three capabilities, one closure (H.78-H.81)

> **SUPERSEDED BY §23 for the RESULTS.** All three cells ran on 2026-08-14.
> This section remains as the record of what was built and what was EXPECTED;
> both predictions in §22.1 turned out to be wrong, which is worth reading
> against §23.2-23.3 rather than deleting. Read §23 for what happened.

Implemented 2026-08-14. **Nothing in this section is a result.** Each item
records what was built, what it will measure, and how to tell a valid run from
an invalid one. Numbers appear here only after the runs.

### 22.1 Coordinated FL poisoning — the case Krum actually loses (H.78)

§21 measured 186/186 rounds won by the lone honest client against 9 attackers,
and §21.2 explains why: INDEPENDENT poisoners form a shell around the honest
update rather than a cluster, so the honest client is the geometric centre and
takes the argmin. **Independence was doing all the work.**

Coordination inverts it. `m` attackers submitting ONE identical vector are at
pairwise distance 0 — the tightest cluster obtainable — and win by construction
(H.75.5). The defence for that has shipped since H.75.5 and **had never fired
outside the test suite**.

`FL_POISON_COORDINATION_SEED` makes the attack runnable. Empty/unset is the
independent attacker of §20-§21 and reproduces those results exactly.

**Two cells, and one alone proves nothing:**

| cell | `KRUM_COLLAPSE_DUPLICATES` | expected |
|---|---|---|
| ON | 1 (shipped default) | the 9 collapse to one vote; the honest client survives |
| OFF | 0 | a poisoner selected in most or all rounds |

A passing ON cell on its own is indistinguishable from an attack that never
landed. **Validity test for both cells: the server's `n_distinct_vectors` must
read 1 for the attacker group.** If it reads 9, the coordination failed and the
run measured the independent case while appearing to pass.

Two hazards were found during implementation and are recorded because they are
the kind that pass review:

- **A constructor-time seed is not enough.** Attackers connect at different
  instants, so their RNG states would depend on JOIN ORDER despite an identical
  seed. The seed is derived per round from `server_round`, the only value every
  client provably shares.
- **Dropout draws from torch's GLOBAL RNG**, not from the DataLoader generator.
  Missing it made two attackers diverge if and only if they had fitted a
  different number of prior rounds — invisible when all clients join together,
  and the normal case in a real fleet. Caught by `test_phase38` [3].

### 22.2 Multi-identity Sybil (H.79)

H.46 established that the runtime Sybil replay is **not a Sybil attack**: one
phantom's two messages looped under one `sender_id`, so windows filled and
Stage 2 named it — 97.5% named, 79% of those into the wrong family. Runtime
Sybil has had to be excluded from every aggregate since.

`SYBIL_MULTI_IDENTITY` emits under many phantom identities instead. **Measured
structure [M]:** 50 requested gave 50 of 44,408 available, 51 messages,
**1.02 messages per identity (min 1, max 2)**. Every identity is far below
`WINDOW_SIZE=15`.

**The expected result is that Stage 2 CANNOT name it** — `stage1_only`, subtype
`unknown`. That is the correct answer and it makes `STAGE1_ONLY_CLASSES` true
at runtime rather than aspirational. Naming metrics will be WORSE than the
single-identity replay and that is not a regression: the old number measured a
different attack.

**The caveat ships in the log, not only here.** The phantoms share one process,
one network keypair and one Redis connection, so this reproduces the
DETECTION-SIDE structure of Sybil (many short-lived senders) and **not its
provisioning** (a real attacker must obtain many valid credentials).
**Never aggregate Sybil across the two modes.**

OFF by default: it changes what the class MEANS at runtime, and a default flip
would silently invalidate every prior Sybil comparison.

### 22.3 The dashboard and the map panel (H.80)

`benchmark/dashboard.py` renders one self-contained HTML page from a run's log:
overview, IDS, FL, crypto, map, raw. Every number comes from
`analyse_sweep.analyse()` — the dashboard owns no metric regex, so it cannot
become a second source of truth for a quantity the sweep already reports.

The page actively refuses two misreadings this project has had to correct
before: runtime **recall** is stated as not derivable from a log, with the
offline 0.7252 named as the thing to quote instead, rather than being shown as
a blank cell; and a cell below Krum's client floor is explained rather than
rendered as 0% validity.

**The map is the M1/M2 hybrid, and the two options have converged.** M1's job
was pinning the scenario — H.57 already pinned it, so M1 is the default state
of the world. M2's advantage was working on unpinned `all` runs, and there are
none. What is built is M2's RULE on M1's data: a vehicle is drawn only on its
own scenario's canvas. If anyone runs `REPLAY_SCENARIO=all` the page degrades
into genuine small multiples rather than producing the single frame §14.2.1
identified as the worst outcome, because it looks right. **M3 was not built** —
its picture is of the dataset, not of our system.

Verified on `majority_byzantine_corrupt.log.txt`: 3,543 verdicts, **33/33
trajectories drawn** from the parquet, one panel, 176 KB. Lap 0 only, so the
H.55 teleport is never rendered.

### 22.4 Attacker as a full compromised vehicle — CLOSED (H.81)

**Closed, not deferred.** It existed to model an INTERMITTENT attacker
faithfully, and H.75.4 retired intermittency: the stealth axis is magnitude,
and §20.3 answered the question with a cheaper and better instrument — 0
poisoners selected across 3,516 rounds spanning two orders of magnitude, with
the score scaling linearly to five significant figures.

It is the most expensive remaining idea and the least informative, and a
permanently deferred item is noise. **Reopen only if a claim ever requires an
attacker whose updates are individually indistinguishable from honest ones
rather than merely small.** Nothing in the current write-up makes that claim.

### 22.5 Validation status of the four items

| item | code | tests | run |
|---|---|---|---|
| coordinated poisoning (H.78) | done | 23 checks, `test_phase38` | **not run** |
| multi-identity Sybil (H.79) | done | 22 checks, `test_phase39`, plus a real-dataset load | **not run** |
| dashboard + map (H.80) | done | 31 checks, `test_phase40`, verified on a real log | n/a |
| compromised vehicle (H.81) | closed | n/a | n/a |

**The first two change runtime behaviour and are both OFF by default**, so the
shipped configuration is byte-for-byte the one §20 and §21 were measured under.

---

## 23. Coordinated poisoning and multi-identity Sybil — RESULTS (H.82)

Run 2026-08-14, three cells on the post-H.78/H.79 build. **These are the runs
§22 was written to wait for; §22 is now history and this section supersedes its
"expected" column.** Configuration as §21: highway_7, `REPLAY_SPLIT=Test`,
channel model off, vehicles `cpus: 1.0`, Stage 1 at 0.9950.

**Both predictions in §22.1 were WRONG, and instructively so.** The attack
lands exactly where it was designed to land, and it is stopped by a defence
that was not the one on trial.

### 23.1 The validity test passed — the coordination was real

`FL_POISON_COORDINATION_SEED=1234`, 9 attackers + 1 benign, `KRUM_F=1`.

**Every round of both cells: 10 submissions from 2 distinct vectors.** The nine
attackers were byte-identical to each other and distinct from the honest
client, in 255 rounds of cell A and 283 of cell B, without exception.

That is the whole basis for reading anything else here. A coordination attempt
that failed to produce identical vectors would have measured the independent
case while appearing to pass (§22.1), and the byte-exact grouping is what rules
it out. **The floating-point reproducibility argument from H.78.3 held**: the
`TORCH_MAX_THREADS=1` cap makes single-threaded CPU kernels deterministic
across containers, so nine independent Docker containers produced identical
291,614-parameter updates for 538 consecutive rounds.

### 23.2 Cell B, collapse OFF — THE ATTACK WORKS, and the tie gate catches it

The control cell, and the more informative of the two.

    [Krum] Scores (n=10, f=1, k=7):
      client_0=0.0000 | client_1=0.0000 | ... | client_6=188.9995 | ... | client_9=0.0000

**Nine poisoners scored EXACTLY 0.0000; the honest client scored ~189.** Each
poisoner's seven nearest neighbours are the eight identical copies of itself,
at distance 0, so its score is exactly zero by construction. The honest client
is alone and pays the full distance to all of them.

**`argmin` would therefore have selected a poisoner in every single round.**
Krum's scoring is comprehensively defeated: this is not a marginal case, the
separation is 189 to 0 in the attacker's favour, the exact inverse of §21.

**283 of 283 rounds were REFUSED as TIED**, by the H.51/H.24 tie gate:

    TIED — 9 of 10 clients share the minimum score (margin to runner-up
    0.000e+00, tolerance 1.890e-04, full spread 1.890e+02). argmin would pick
    whichever the client manager listed first, which is arbitrary, not
    Byzantine-robust. REFUSING to aggregate.

**Zero checkpoints were written. The global model was never updated.**

**The finding: there are TWO independent defences against coordinated
poisoning, and the one that fires with the collapse off is not the one built
for this.** The tie gate was built for a different reason entirely — H.51's
broadcast-convergence ties, later shown to be dominated by the H.71 abstainer
artefact. It turns out to be a complete defence against identical-update
collusion, because perfect collusion produces a perfect tie. **Defence in
depth, and it was not designed in.**

### 23.3 Cell A, collapse ON — safe, but by refusing, not by selecting

    COLLAPSED 8 duplicate update(s) — 10 submissions from 2 distinct vectors
    DEGENERATE — only 2 clients, need >3 for Byzantine-robust selection.
    REFUSING to aggregate; keeping the previous global model.

The collapse fires in all 255 rounds and does exactly what H.75.5 specified.
But collapsing 10 submissions to 2 voters puts the round BELOW Krum's floor
(`n > krum_f + 2` = 3), so the degenerate gate rejects it.

**§22.1 predicted "the honest client survives". It does not — it is never
selected, because no selection happens at all.** Zero checkpoints, model
untouched, 255/255 rounds refused.

This is not a defect in the collapse. Collapsing is correct: nine colluding
clients ARE one voter. What the cell shows is that once you count them
honestly, a 90%-colluding fleet does not contain enough independent
participants to run Byzantine-robust aggregation at all — which is true, and
which the floor is right to say out loud.

### 23.4 What this actually establishes

**Coordinated poisoning is a DENIAL-OF-SERVICE against the FL channel, not a
model-corruption attack.** In both configurations:

| | cell A (collapse ON) | cell B (collapse OFF) |
|---|---|---|
| rounds | 255 | 283 |
| outcome | 255 DEGENERATE | 283 TIED |
| poisoners selected | **0** | **0** |
| checkpoints written | **0** | **0** |
| global model updated | **never** | **never** |

**The model cannot be corrupted this way. Learning can be stopped completely.**
That is the honest claim, it is stronger than "Krum resisted", and it names a
real availability cost rather than hiding one.

**How to quote it.** Never as "Krum defeated coordinated poisoning" — Krum's
scoring was defeated 189 to 0 and cell B proves it. Quote it as: *identical-
update collusion defeats Krum's scoring completely, and is caught by two
independent structural gates — the duplicate collapse and the tie detector —
each of which converts the attack from corruption into refusal.*

### 23.5 The IDS side held in both cells

| | cell A | cell B |
|---|---|---|
| verdicts | 3,107 | 2,542 |
| attackers detected | **9 / 9** | **9 / 9** |
| **false positives** | **0** | **0** |
| gated detections | 12 | 10 |

Nine attackers at 90% penetration, zero false positives, in both.

### 23.6 Multi-identity Sybil — the H.47 gate is DEFEATED (and this is the more serious finding)

`SYBIL_MULTI_IDENTITY=1`, `SYBIL_N_IDENTITIES=300`, 5 vehicles + 2 attackers,
600 s. Loader reported **300 identities of 44,408 available, 301 messages,
1.00 messages per identity**.

**Detection worked exactly as designed:**

| | value |
|---|---|
| verdicts | 1,209 |
| `stage1_only` / subtype `unknown` | **1,205 (99.7%)** |
| distinct phantom identities flagged | **162** |
| false positives | 4 |
| receive-path discards | 0 |

**`STAGE1_ONLY_CLASSES` is TRUE at runtime for the first time.** Stage 2 never
named a phantom, because no phantom ever filled a 15-message window. H.46's
artefact is gone: the runtime `trafficCongestionSybil` result now measures the
attack it names.

**And then the consequence layer did nothing at all:**

    gated detections: 0        blacklists: 0        crypto escalations: 0

**Zero.** Every one of the 1,209 verdicts logged `1/3 detections within 10s, no
network action yet`. The suspicion counter never reached 2, let alone 3.

**The mechanism, measured.** The H.47 gate accumulates per `(receiver, sender)`
pair, and the phantom identity IS the sender key:

| verdicts per (receiver, sender) pair | pairs |
|---|---|
| 1 | 374 |
| 2 | 230 |
| 3 | **125** |

125 pairs did reach three verdicts. **None reached three within 10 seconds** —
their three arrivals span **443-503 s**, one per replay lap. The gate is
temporal; the attack is temporally sparse per identity, by construction, because
that is what a Sybil attack IS.

**This is H.48.3(4) confirmed by measurement rather than by argument.**
Detecting a multi-identity Sybil needs an AGGREGATE signal — the rate of
distinct new identities per unit time — and no amount of per-sender evidence
substitutes, because the attacker never gives you two messages under the same
name. Our per-sender gate cannot see it in principle, not merely in practice.

**CORRECTED BY §23.10.** This section originally said raising
`BLACKLIST_WINDOW_S` "does not fix this and must not be proposed as a fix",
on the reasoning that a ~500 s window would destroy precision on every other
attack. **That reasoning was never measured, and it is wrong.** The window is
INERT on the standard mix — identical TP and 0 FP at 10 s and 600 s in all six
sweep cells — because false positives never repeat a (receiver, sender) pair at
any horizon (§20.4). Raising it is a real, cheap mitigation with zero measured
cost. What survives is the weaker and still-true statement: it buys a FACTOR,
not immunity, because the attacker sets the timescale. See §23.9 for the grid
and §23.10 for the correction.

**Scope, stated plainly.** This measures the DETECTION-SIDE structure of a
Sybil attack. The phantoms share one process, one network keypair and one Redis
connection, so it does not model the PROVISIONING problem (obtaining many valid
credentials), which is a real and separate barrier for an attacker.
**Never aggregate Sybil across the two modes** — §20's single-identity numbers
and these measure different attacks.

### 23.7 An incidental corroboration of §20.4, NOT a reopening

The Sybil cell's 4 false positives were all on sender `vehicle_02`, all four
naming `timeDelayAttack`, all at **19:13:38**, seen by four different receivers
in the same second. That is the fleet-wide time-correlated burst §20.4
describes, reproduced in a completely different fleet size, attack class and
configuration.

**This is recorded as corroboration and nothing more.** §20.5's standing
decision holds: the shared trigger is reported as unexplained and is not to be
investigated. What the new observation adds is that the pattern is not specific
to the sweep's configuration.

### 23.8 One defect found and fixed (H.82.1)

The DEGENERATE message attributed every client-count reduction to the
empty-buffer filter — the only cause that existed when it was written. In cell A
the reduction came from the duplicate collapse, so the server printed
*"was 10 before excluding empty-buffer clients"* on 255 consecutive rounds in
which no client had an empty buffer, pointing a reader at the wrong subsystem
for the headline result of the experiment. It now names the actual cause and
its size. **No result changes; the log was wrong, not the arithmetic.**

### 23.9 The gate has NO setting that handles both attacks — the whole grid, measured

§23.6 asserted that raising `BLACKLIST_WINDOW_S` is not the fix. That was an
argument. `benchmark/blacklist_grid.py` replays the H.47 gate offline over a
captured verdict stream, so the assertion is now a measurement over the entire
parameter space: 3 thresholds x 4 `min_det` x 6 windows on the Sybil log.

**The full surface** (events / TP / FP, all 729 verdict-tier events; precision
is exact because ground truth is in the sender id):

| `min_det` | 10 s | 30 s | 60 s | 120 s | 300 s | 600 s |
|---|---|---|---|---|---|---|
| 1 | 729 | 729 | 729 | 729 | 729 | 729 |
| **2** | **0** | **0** | **0** | **0** | 347 | 355 |
| **3** | **0** | **0** | **0** | **0** | **0** | 125 |
| **5** | **0** | **0** | **0** | **0** | **0** | **0** |

(at threshold 0.9950; 0.9900 is identical, 0.9990 shifts the counts to
382/266/92 and changes nothing structural)

Four things follow, and only the first was previously claimed.

**1. It is a CLIFF, not a gradient.** Every `min_det >= 2` cell is exactly zero
out to two minutes. There is no partial credit, no gentle degradation, and
therefore no window value that trades a little precision for a little coverage.

**2. The probability threshold is IRRELEVANT to it.** 0.9900 and 0.9950 produce
identical grids and 0.9990 only scales the counts. **This is not a
detection-confidence problem** — the verdicts are there, at any threshold, and
the gate discards them anyway.

**3. Making it fire needs a window equal to the whole run.** `min_det=2` first
fires at 300 s, `min_det=3` only at 600 s — the entire experiment duration —
and `min_det=5` never fires at any window tested. Precision at those cells is
**1.0000**, so it is not a precision problem either. **It is purely a TIMESCALE
problem, and the attacker sets the timescale**: doubling the phantom count
doubles the window needed. A parameter the adversary controls is not a defence.

**4. On `min_det` alone, no single setting serves both attacks.** At `min_det=1`
the Sybil cell reaches precision **0.9945** (725 TP / 4 FP), which is a good
number. But `min_det=1` is exactly the setting H.47 was created to abolish: on
the standard attack mix it gave blacklist precision **0.118-0.212** (§6.9), and
`min_det>=2` is what lifts that to **1.0000** (§20.4).

    Sybil wants          min_det = 1   (or a 600 s window)
    the standard mix wants min_det >= 2 (or precision collapses to ~0.2)

**Those are contradictory requirements on `min_det`** — if the window is held at
10 s. **CORRECTION, §23.10: the WINDOW axis is not contradictory at all**, and
treating the two axes as one is the error this section originally made.
Holding `min_det=3` and raising the window reaches the Sybil cell at precision
1.0000 with ZERO measured cost on the standard mix.

**What a real fix would look like, and it is NOT scheduled.** A second,
aggregate signal keyed on something other than the sender id — the rate of
DISTINCT NEW identities per receiver per unit time (H.48.3(4)) — running
alongside the per-sender gate rather than replacing it. The window change in
§23.10 is a MITIGATION, not this.

**Two limits travel with every number above**, from the tool's own docstring:
log timestamps are 1-second resolution (~10% error on a 10 s window), and this
replays the DECISION, not the CONSEQUENCE — a live blacklist also suppresses
that sender's later messages, so event counts are an **upper bound**. Precision
is barely affected, being a ratio over the same stream. Neither limit touches
the cliff: a zero cell is zero under any resolution.

**Provenance note.** The three logs behind §23 were captured as `final_logs/`
and now live in `coordi_sybil/`. Commands in earlier sections that name the old
path need the new one.

### 23.10 CORRECTION — the window is inert on the standard mix, so raising it is free

§23.6 asserted that raising `BLACKLIST_WINDOW_S` "must not be proposed as a fix"
because a ~500 s window "would destroy the gate's precision on every other
attack". **That was reasoning, not measurement, and measurement refutes it.**

The gate replayed over all six sweep cells at `min_det=3`, 10 s against 600 s:

| cell | events @10 s | events @600 s | TP | FP | precision |
|---|---|---|---|---|---|
| 10v 0.25p | 16 | 16 | 16 | 0 | 1.0000 |
| 10v 0.50p | 25 | 25 | 25 | 0 | 1.0000 |
| 10v 0.75p | 16 | 16 | 16 | 0 | 1.0000 |
| 20v 0.25p | 75 | 75 | 75 | 0 | 1.0000 |
| 20v 0.50p | 100 | 100 | 100 | 0 | 1.0000 |
| 20v 0.75p | 75 | 75 | 75 | 0 | 1.0000 |

**Identical in every cell.** Sixty-fold window extension, zero change: same true
positives, zero false positives, precision 1.0000 throughout.

**Why it is inert, and it follows from §20.4.** A real attacker trips three
detections in well under 10 s, so a longer window adds no true positives. And
false positives are **singleton per (receiver, sender) pair** — they arrive in
fleet-wide bursts but never twice on the same pair — so no window length, however
long, ever accumulates two FPs on one key. The window can only hurt if FPs repeat
on a pair, and measurably they do not.

**Consequently one env var buys the Sybil consequence layer back:**

    BLACKLIST_MIN_DETECTIONS=3     (unchanged)
    BLACKLIST_WINDOW_S=600         (was 10)

| | standard mix | multi-identity Sybil |
|---|---|---|
| shipped (3, 10 s) | 307 TP, 0 FP, 1.0000 | **0 events** |
| proposed (3, 600 s) | **identical** | **125 events, 0 FP, 1.0000** |

**Four limits, and they are why this is a MITIGATION and not a defence.**

1. **The attacker still sets the timescale.** 300 phantoms needed ~500 s; 600
   phantoms need ~1000 s. It buys a FACTOR, not immunity, and the factor is
   bought at the adversary's choosing.
2. **Memory.** A 600 s window means per-pair state for every identity seen in ten
   minutes. Under identity flooding that is unbounded in the attacker's favour —
   the mitigation is itself a mild amplification vector, which wants measuring
   before it ships.
3. **"Singleton per pair" is EMPIRICAL**, from these runs (§20.4), not a
   guarantee. A long window bets on a property that has held across every run so
   far and could stop holding.
4. **Counts are an UPPER BOUND** — the replay reproduces the DECISION, not the
   CONSEQUENCE. Precision is a ratio over the same stream and is barely affected.

**Status: NOT applied.** The shipped default stays `(3, 10 s)`, because changing
it makes every run before and after incomparable and the §20/§21/§23 numbers were
all measured at 10 s. It is recorded here as a costed, measured option with its
own caveats, for whoever decides the trade.

**What §23.9 still gets right:** on `min_det` ALONE the requirements really are
contradictory, and the deeper point stands — a per-sender gate cannot see an
attack that never reuses a name. The window change raises the bar; only an
aggregate signal (H.48.3(4)) changes the kind.

---

## 24. Work programme after H.82 — the four items, and the standing lesson

Recorded 2026-08-14, after the last measurable axis closed. **Nothing below is
implemented; this section exists so the plan has one home and so its scope is
agreed before code is written.**

### 24.1 THE STANDING LESSON — sweep the axis, do not argue about it

Both wrong claims in this project's last month came from REASONING about a
parameter instead of MEASURING it:

| claim | why it was wrong | found by |
|---|---|---|
| parity at `FL_POISON_STRENGTH` ~ 0.037 (H.75.4) | used the benign MAXIMUM; Krum takes an ARGMIN, so the predictor is benign-MIN and true parity is ~0.0008 | sweeping magnitude (§20.3) |
| "raising `BLACKLIST_WINDOW_S` destroys precision on every other attack" (§23.6) | never measured; the window is INERT on the standard mix because FPs never repeat a pair | sweeping the gate (§23.10) |

Both were plausible, both were stated with confidence, and both were refuted by
a sweep that took minutes on data already on disk. **Where a parameter can be
swept cheaply, sweep it before asserting anything about it** — and where it
cannot, say "not measured" rather than reasoning to a conclusion.

This is now a working convention, not an observation.

### 24.2 The four items

1. **Write the paper.** The measurement phase is closed; every axis has a
   number, a provenance tag and a quoting rule.
2. **Re-read the six reference papers** for anything missed in results,
   implementation or benchmark coverage.
3. **Full-project audit** — correctness, and conformance to BUILD_PLAN.
4. **The live dashboard** (FINDINGS 14.1 option C part B).

Scope, risks and recommended order are proposed by the agent and are NOT
settled until confirmed. Two constraints apply to all four and are not
negotiable within them:

- **No item may change a shipped default.** §20, §21 and §23 were measured
  under the current configuration; a default change makes them incomparable and
  costs more than any of these items is worth.
- **No item may re-open L10, §20.4 or §20.5.** Those are closed as
  characterised limitations by standing decision.

---

## 25. Item 2 — the reference papers re-read (H.83)

Every published number re-extracted from its source PDF and diffed against the
transcription. **The primary comparison is exact: CaTch Table II, 240 values, 0
mismatches.** Rathweg, Roy and VeMisNet also matched exactly, and Gurjar's
absence of any numeric result is confirmed rather than assumed.

**Five gaps were found and closed** (details in BUILD_PLAN H.83.2):

1. FL-TP's penetration x fleet GRID had been reduced to a min/max range — the
   structure our sweep exists to compare against.
2. FL-TP's **FedAvg baseline collapses to 0.160-0.190 at 50-75% penetration**
   while their robust method holds ~0.97. Same shape as our Krum result on a
   different task; a qualitative corroboration we were not citing.
3. Their fleets are 4/10/20 and ours were 10/20 — **the fleet-4 column has no
   counterpart on our side**, now stated so the protocol match is not presented
   as complete.
4. **Roy et al.'s 0.887 is on a downsampled, artificially balanced set.** On the
   natural distribution the same model gets **0.734**. Ours are natural-
   distribution numbers, so which column is quoted must be stated.
5. **VeMisNet's 41.76 ms/message** — the only published per-message inference
   cost among the six papers, and the only external anchor for our 1.6-1.7 ms
   Stage 2 measurement. Different hardware; feasibility context only.

**What this means for the write-up.** Gap 2 is the useful one: an independent
paper on a different task observes the same failure our Krum work characterises
— a naive aggregator collapsing once penetration passes ~50%. Gap 4 is the
dangerous one: comparing our natural-distribution Stage 1 against their balanced
0.887 would have overstated the gap, and the correction makes the existing
"MIXED" verdict more defensible rather than less.

**Nothing here changes one of our own numbers.** Every gap was a missing or
under-qualified PUBLISHED value, not an error in a measurement of ours.

---

## 26. The audit — items 2 and 3, and a correction to a headline number (H.83-H.88)

Run 2026-08-15. Suite: **43 files, 1,199 checks, 0 failed.**

### 26.1 The one that matters for the paper: §2.4's table was STALE

**The long-quoted "better on 12 of 14 shared attacks, mean F1 0.389 -> 0.771"
came from a per-class table that no longer matched the code.** Ten of its
fourteen rows match neither V0 nor V1 in `benchmark/our_offline_results.py`, so
it came from a third, intermediate run — H.42's notebook-output trap, which this
project had already documented and then fell into anyway.

The claim was never *unfounded*: it was exactly self-consistent with that table
(14-attack mean 0.7714, two rows below CaTch). The TABLE was what had gone
stale.

**The corrected, regenerated figures — now the ones to quote:**

| | stale table | regenerated from code |
|---|---|---|
| better than CaTch on | 12 of 14 | **14 of 15** |
| mean F1 | 0.389 -> 0.771 | **0.389 -> 0.765** |
| `positionMirroring` | 0.131 (a LOSS, -1.4 pp) | **0.172 (a win, +2.7 pp)** |
| `trafficCongestionSybil` | "not in our eval" | **0.624 (+37.1 pp)** |

**Those two rows are the entire difference.** Every value in §2.4 is now
generated from `our_offline_results.V1_PER_CLASS` and
`paper_reference.catch_mean_f1` — the same two modules `benchmark_ids.py` reads,
which had been printing 14 of 15 the whole time.

Excluding `trafficCongestionSybil` — defensible, as it is named by the
section-8b relational classifier rather than by Stage 2 — gives **13 of 14 at
mean 0.775**. Quote one form or the other and say which.

**How it was nearly missed, recorded because the near-miss is the lesson.** The
first pass corrected only the MEAN and left fourteen stale rows beneath it,
leaving the table internally inconsistent — worse than the state it replaced.
It was caught by re-deriving the table rather than re-reading it.
`preflight_reproduce.py` now compares every row against the code and fails on
any disagreement (proven by bug injection).

### 26.2 The reference papers (H.83)

Every published value re-extracted from its PDF and diffed.
**CaTch Table II: 240 values, 0 mismatches.** Rathweg, Roy and VeMisNet exact.
Gurjar's absence of any numeric result CONFIRMED rather than assumed — their
three tables are a data distribution, a qualitative comparison and
FL-vs-blockchain, and every percentage in their text cites someone else.

Five gaps closed. The two that matter:

- **FL-TP's FedAvg baseline collapses to 0.160-0.190 at 50-75% penetration**
  while their robust method holds ~0.97 — the same shape as our Krum result, on
  a different task. Qualitative corroboration from outside our dataset, and we
  were not citing it.
- **Roy et al.'s 0.887 is on a DOWNSAMPLED, artificially balanced set.** On the
  natural distribution the same model gets **0.734**. Ours are
  natural-distribution numbers, so the honest like-for-like is nearer their
  0.734 — which makes the existing "MIXED" verdict more defensible, not less.

Also: their fleets are 4/10/20 and ours were 10/20, so **the fleet-4 column has
no counterpart** and the protocol match is not complete; and VeMisNet's
**41.76 ms/message** is the only published per-message inference cost among the
six papers, hence the only external anchor for our measured 1.6-1.7 ms.

`tests/test_phase42_paper_transcription.py` (56 checks) re-reads the PDFs every
run. **`benchmark/RELATED_WORK_FOR_PAPER.md`** is the prose layer for the
write-up.

### 26.3 The alert path did not bind identity (H.84) — FIXED

The BSM path extracts `sig_pub` and the blacklist gates it. The ALERT path did
neither: it used the no-identity verify variant and trusted `triggered_by`, a
self-declared field. So **a blacklisted sender's alerts were still honoured**,
and any fleet member could forge an alert attributed to anyone.

**Bounded**: alerts only ESCALATE crypto mode, the fail-safe direction. Forced
escalation and false attribution, not a detection bypass.

The fix was already imported into `vehicle.py` and never wired up. Now wired,
with the blacklist check ahead of the action, and the no-identity variant is no
longer imported at all.

**The residual limitation, which the fix does not remove:** with a shared
network keypair, ANY in-message identity claim is unauthenticated. Binding to
`sig_pub` makes a claim consistent with *a holder of the fleet key*, not
attributable to one vehicle. Real attribution needs per-vehicle credentials —
the PKI this deployment does not have, and the same reason §16.4 closed
pseudonym rotation.

### 26.4 Training pipeline (H.88)

`ids_gbt_tcn/model_tcn.py` and `common/model_tcn.py` are **architecturally
identical** (AST comparison, 48/48 nodes) — which matters because a drift there
would make the shipped `state_dict` load into a subtly different model and every
FL round exchange incompatible tensors. Artifact head width **(14, 128)** =
`N_STAGE2_CLASSES`. Training-minus-runtime columns are **exactly**
`V1_DROPPED_FEATURES` (31 = 25 + 6). `WINDOW_SIZE` 15 both sides. No runtime
module can read `TRAIN_FEATURE_SET`.

One defect: the training-side docstring claimed **15-way**. Code and artifact
were right; the comment was wrong. Fixed, and asserted.

### 26.5 Everything else the audit checked

No undeclared environment variables. No bare `except:`. No unguarded division.
No dead files. No mutable default arguments. No broken live file reference in
BUILD_PLAN or FINDINGS. Registry count corrected (64, not 61). Four test files
named in BUILD_PLAN no longer exist — one renamed, two superseded, one already
recorded (H.88.2).

### 26.6 New guards, so these classes cannot recur

| guard | catches |
|---|---|
| `test_phase41_benchmark_wiring.py` | a result in `sweep_results.py` that no report prints |
| `test_phase42_paper_transcription.py` | a published value that drifts from its PDF |
| `test_phase43_alert_identity.py` | the alert path losing identity binding again |
| `test_phase44_training_conformance.py` | training/runtime architecture or feature drift |
| `preflight_reproduce.py` | a checkout that would not reproduce §20-§23, and a §2.4 row disagreeing with the code |

**Every one of them found something on its first run**, which is the argument
for having written them rather than trusting the documents.

---

## 27. Final audit — the five fixes, verified number-neutral first (H.89-H.91)

2026-08-15. Suite **43 files, 1,199 checks, 0 failed**; `preflight_reproduce`
**26 ok, 1 warn, 0 fail**.

**Each fix was verified against the recorded results BEFORE it was applied.**
That order matters: a performance fix that silently moves a published number is
worse than the inefficiency it removes.

| fix | recorded numbers | future runs |
|---|---|---|
| H.89 Krum single-pass | **unchanged** — bit-identical, 0.0 abs error over 12 trials | rounds complete ~2x faster, so a cell fits MORE rounds |
| H.90 LRU sender bound | **unchanged** — cannot fire below 2048 senders | bounded memory under identity churn |
| notebook regen | unchanged (build artifact) | retraining from it would differ |
| stub comments | unchanged | — |
| BOM removal | unchanged | — |

### 27.1 Krum was doing the work twice (H.89)

`server.py` called `krum_select()` then `krum_scores()`, each rebuilding the
same O(n^2) matrix: **46-57% of Krum's cost discarded every round** — measured
WARM, **82 ms at fleet 10 and 426 ms at fleet 20**.

**H.91.1 CORRECTION.** This section first published 1.4 s / 3.3 s and
"1.7-3.9 hours across the recorded rounds". Those were COLD first calls
including numpy warm-up, inflated ~8x. **The live run caught it**: 590 rounds in
600 s against 566 recorded is +4%, which is what saving ~82 ms on a ~1 s round
looks like — a real 1.4 s saving is arithmetically impossible at that round
rate. The fix is still worth having; the magnitude was overstated.

Safe because both already ran identical code on identical inputs — verified to
**0.0 absolute error** with `argmin` never disagreeing. One implementation now
(`_pairwise_and_scores`); both original functions retained and delegating, so no
caller or test sees a contract change.

**The only forward consequence: round COUNTS are no longer comparable to
§20-§23** (a fixed-duration cell fits more rounds). Validity RATES are.

### 27.2 Per-sender state grew without bound (H.90)

**6.53 KB retained per distinct `sender_id`, permanently**, across five parallel
maps. At the shipped default that is 3.8 MB; against the full 44,408-phantom
pool a Sybil attacker can draw on, **283 MB per receiver**. H.79 is what made
the sender count attacker-chosen, so this is §23.10's amplification caveat
quantified.

Bounded by an LRU **count**, never a timeout — a timeout could evict a live slow
sender, empty its Stage 2 window and turn a named verdict into `unknown`, which
is the H.60 defect (naming 1.3% -> 37.9%). Eviction routes through
`reset_sender()` so all five maps are cleaned by one code path.

**Inert at recorded scale by a wide margin**: worst observed distinct senders at
one receiver is **17** in the sweep and **148** under Sybil, against a bound of
2048.

### 27.3 Consolidation — verified, not assumed

**Every environment variable read anywhere in the runtime resolves to a registry
entry. Zero undeclared, across 65 settings.** The new tunable
(`IDS_MAX_TRACKED_SENDERS`) went through the same three-copy path — registry,
compose, `.env` — with `test_phase35` proving all three agree, the `or`-form at
the call site (H.75.10), and an entry in `preflight_reproduce.MEASURED_UNDER` so
lowering it below the fleet size cannot happen silently.

**There is no constant in this project that must be changed in two places.**

### 27.4 Documentation corrections

Three stale "stub" comments contradicted CLAUDE.md's "no longer a stub".
`build_notebook.py` lost its BOM and gained a warning that its output is a build
artifact which had gone stale (missing H.53's clipping) — regeneration is
idempotent and does not retrain, but retraining FROM it yields a different model
from the shipped one.

**`RELATED_WORK_FOR_PAPER.md` still carried the superseded H.86 explanation** —
the first, wrong diagnosis. Corrected to the real cause. Worth noting that the
paper-facing document was the LAST place the correction reached, which is the
argument for `preflight_reproduce`'s table check existing at all.

---

## 28. Documentation currency — every document checked against the code (H.92)

2026-08-15. Scanned, not read by eye: a script recomputes the live values
(settings count, suite size, the CaTch headline) and greps for retired language
across all nine documents. **19 hits; eight genuinely stale, eleven legitimate
correction notices.**

**The two serious ones were the documents a reader meets first.**

The top-level **`README.md` was from Phase 2** — Keras artifacts, a stubbed
`crypto_switch.py`, `client_stub.py`, `feature_stats.json`, "4 attack modes",
"fl_server not yet created". Every one of those has been false for months.
Rewritten.

**`benchmark/METRICS_FOR_PAPER.md` predated H.77** and carried none of the
adversarial FL results — no majority-Byzantine, no coordinated poisoning, no
Sybil, and no CaTch headline. §10 now carries all four with their quoting
rules; the defensible-claims list goes 7 -> 10.

Also corrected: two CLAUDE.md claims that the duplicate-collapse path had never
fired (it fired 255/255 rounds in H.82), the settings count in two places
(61 -> 65), H.78 and H.79 still marked "NOT YET RUN", H.77.5 still listing
coordinated poisoning as open, and H.41's CaTch line still stating the
superseded 12-of-14 as a live result.

**`tests/test_phase46_doc_currency.py` makes it permanent** (27 checks). Two
design decisions in it are worth stating, because both were wrong on the first
attempt:

- A superseded figure is allowed **inside a correction that names it**. Banning
  the old number outright would make it impossible to record why it changed,
  and those records are much of this project's value.
- Only CURRENT-STATE documents must match the live suite size. BUILD_PLAN and
  FINDINGS are chronological — "34 files, 931 checks" in an old entry is true
  about its date, and rewriting it would forge the record.

Suite: **43 files, 1,199 checks, 0 failed.**

---

## 29. The report table pack, and three things it found (H.94)

**2026-08-16.** `benchmark/make_tables.py` was extended from 14 tables to **40**
and a third transcription module, `benchmark/project_record.py`, was added for
the measurements that previously existed only inside FINDINGS paragraphs.
Building a SECOND implementation of the family collapse is what found §29.1.

### 29.1 The five-family collapse was wrong — two classes swapped [M]

| | accuracy | macro F1 | weighted F1 |
|---|---|---|---|
| published (H.75.2) | 0.9566 | 0.8485 | 0.9519 |
| **correct** | **0.9573** | **0.8491** | **0.9530** |

The per-family table is where it mattered:

| family | published support | correct support | published F1 | correct F1 |
|---|---|---|---|---|
| SpeedFalsification | 35,365 | **33,582** | 0.8487 | **0.9252** |
| DoS_Sybil | 27,076 | **28,859** | 0.9893 | **0.9164** |

The other four families are unchanged.

**Cause.** `benchmark_ids.py` collapsed the shipped 16x16 confusion matrix by
re-indexing it with `CLASS_NAMES`. **The matrix is indexed by the artifact's own
`labels`, and the two lists are not in the same order:**

    artifact  ... suddenStop, timeDelayAttack, zeroSpeedReport, trafficCongestionSybil
    CLASS_NAMES ... suddenStop, timeDelayAttack, trafficCongestionSybil, zeroSpeedReport

So `zeroSpeedReport` (6,217 rows, a SpeedFalsification class) went into
`DoS_Sybil`, and `trafficCongestionSybil` (8,000 rows, DoS_Sybil) into
`SpeedFalsification`. The arithmetic closes exactly in both directions:
35,365 − 6,217 + 8,000 = 33,582 and 27,076 + 6,217 − 8,000 = 28,859.

**Why the artifact's order wins.** Its confusion-matrix row sums equal the
per-class supports the same file carries — for all sixteen classes, under ITS
order and not under `CLASS_NAMES`'. Verified row by row.

**Why nothing caught it.** The headline moved 0.07 pp, which is invisible. The
frozen-contract drift tests check that `CLASS_NAMES` is defined exactly once and
that consumers re-export the same object; **they cannot check the order a
third-party artifact was written in.** That is a genuinely new failure class for
this project, and it is now guarded — `benchmark_ids.py` reads the artifact's
labels, notes when the order differs, and refuses to collapse if the two are not
permutations of each other, with `test_phase41` check [6] asserting all of it.

**This is the second time a second implementation has caught a wrong published
number** (H.86 was the first). Both were small enough to look plausible.

### 29.2 Two stale cross-references, both to the superseded model [M]

- `sweep_results.CAVEATS` directed the reader to Stage 1 Test recall **0.7252**
  as the stand-in for the runtime recall that is not derivable. That is **V0's**.
  The sweep ran on V1, whose figure is **0.7172**.
- The Roy et al. comparison was stated from **V0** in §2.3, `benchmark/README.md`
  and `METRICS_FOR_PAPER.md`, while `benchmark_ids.py` computes it from **V1**.

Corrected everywhere; **the verdict is MIXED under either model**, and the recall
gap is slightly wider under V1 (−18.58 pp, not −17.78 pp). Both versions are now
shown side by side so the correction is visible rather than silent.

### 29.3 Three crypto latency records disagreed — RESOLVED (H.98) [M]

**Status at the time of writing: OPEN. Resolved the same day by a fourth run,
and the answer was not "one of the three was right".**

|  | iters | FALCON-512 sign | FALCON-1024 sign | E2E secure sign | wire | machine |
|---|---|---|---|---|---|---|
| `crypto_benchmark.txt` | 60 | 9.648 | 20.789 | 21.027 | 1,953 / 6,509 | **not recorded** |
| `crypto_benchmark.json` | 5 | 5.998 | 13.146 | 13.243 | 1,982 / 6,542 | **not recorded** |
| §4.3 / METRICS §4 | 60 | 7.709 | 15.893 | 17.557 | 1,953 / 6,517 | **not recorded** |
| **SHIPPED (2026-08-16)** | **200** | **2.522** | **5.509** | **5.722** | 1,982 / 6,542 | **Harsha-3** |

**The diagnosis.** The new run is **2–2.5x faster on EVERY primitive,
uniformly**, while every key size and both wire payloads are byte-identical. A
uniform speed-up with identical sizes is a different MACHINE, not different
code. The old records were measured somewhere else and **none of them said
where** — which is the entire reason they could not be adjudicated.

**They could not have come from the sweep machine.** That machine could not
import FALCON at all until H.97: its virtualenv was never declared and had
drifted off the pinned `pqcrypto`. No crypto record had ever been produced on
it before this one.

**What made the difference was provenance, not precision.** H.96 added host,
platform, CPU, timestamp and sample count to every record; H.97 added the
library versions. The fourth run is the first that can be placed.

**The benefit nobody was looking for.** The crypto latencies and the runtime
detection numbers now describe the **same machine** for the first time.
Previously this project's crypto section and its runtime section were measured
on different hosts and nothing recorded the fact.

**Adopted as a whole, per the rule written down in advance (H.96.3).** Rows were
never mixed between records; the three legacy runs are retained under
`benchmark/results/superseded/`. It was **not** adopted for being faster — a
latency measures a machine, not the quality of this system, and no claim here is
"our crypto is fast".

**What never moved, across four runs, two machines and three sample sizes:**
every key and signature size, both wire payloads, and every qualitative
conclusion — escalation costs orders of magnitude in SIGNING, verification is
CHEAPER in secure mode, and the post-quantum KEM is negligible in both. **The
disagreement was always about the host, never about the system.**

### 29.4 What the pack contains

Eight parts, 40 tables, generated from the data modules and the shipped
artifacts. The contents index is built from the headings the body actually
emitted, so an entry cannot drift from the table it points at.

Five new comparison tables against the reference papers:

- **T28** — Stage 1 binary vs Roy et al. with **both** of their columns, the
  balanced 0.887 and the natural-distribution 0.734. Ours are
  natural-distribution numbers, so the honest like-for-like is the second.
- **T29** — the FL-TP penetration x fleet grid side by side, including their
  **FedAvg** column collapsing to 0.160-0.190 past 50% penetration. Their metric
  stays in its own columns; no delta is ever computed between them.
- **T30** — CaTch **per scenario** instead of per mean. Against their BEST
  scenario per attack — the most hostile available framing, since their
  thresholds were tuned per scenario and ours is one global operating point —
  this work is still better on **12 of 15**. The three losses are
  `timeDelayAttack`, `positionMirroring` and `constantPositionOffset`, all
  Stage 1 recall failures.
- **T31** — the capability matrix. Every novelty claim in this work is a claim
  about a COLUMN COMBINATION no row satisfies.
- **T32** — the scoreboard: every headline number, what it may be compared
  against, and the verdict, including the four that may not be compared at all.

**The most useful new internal table is T19**, which splits the error budget by
KIND: **85.2% of all errors are Stage 1 misses and only 5.2% are Stage 2
misnamings.** That single ratio says the naming stage is not the bottleneck and
that improving it cannot move the headline — which is the clearest available
statement of where any further work would go.

## 30. Log-timestamp precision — a bounded ambiguity, characterised (H.105)

> **Tabulated as T50 and plotted as fig29** (H.146). Both are generated from
> `benchmark/collapse_results.py`, which holds every value in this section
> exactly once.

Found while designing the live dashboard's log tail. **It is a precision limit
of every result in this document, not a defect the dashboard introduces.**

### 30.1 What the capture actually records

Two independent causes, and either alone is sufficient:

1. **The capture drops the nanosecond field.** Both capture sites —
   `run_penetration_sweep.sh` and `preflight_reproduce.py` — run
   `docker compose logs --no-color`, which emits only what the container
   printed. Docker's json-file driver holds an RFC3339 nanosecond `time` per
   line and `docker compose logs` discards it unless `-t` is passed.
2. **The analyser could not use it if it were there.** `RE_TS` is
   `\b(\d{2}):(\d{2}):(\d{2})\b`, with no fractional-second group. Given a
   `-t` line it matches the `HH:MM:SS` INSIDE the RFC3339 prefix and captures
   whole seconds. **Adding `-t` alone changes nothing** — it takes both.

So the surviving resolution is the application logger's own `11:18:07`.

### 30.2 The ambiguity is total, not marginal

Measured on `smoke_postfix.log.txt` (fleet 10, 600 s, 147,837 lines):

| | |
|---|---|
| Timestamped lines | 108,250 (73.2%, above `chronological()`'s 50% floor, so it is active) |
| Lines sharing their second | **108,250 — 100%** |
| ...and spanning more than one container | **108,210 — 100%** |
| Busiest second | **351 lines across 11 containers** |
| Second-buckets spanning >1 container | **595 of 601** |
| Campaign boundary lines | 16, **all** in a shared second |
| Verdicts in a boundary second | **118 of 5,250 — 2.25%** |

`chronological()` sorts to whole seconds and its sort is STABLE, so within a
second the original order survives. On container-grouped input that means all
of container A's lines in a given second precede all of container B's,
regardless of what actually happened first. **Cross-container ordering inside
any one second is an artefact of the capture, not a measurement.**

### 30.3 What that costs — measured, not argued

Every second-bucket was re-interleaved at random while preserving each
container's own internal order — exactly the freedom a nanosecond timestamp
would remove — over five seeds, each re-analysed end to end.

**INVARIANT under every re-interleaving:**

| Quantity | Value |
|---|---|
| Verdicts / true positives / false positives | 5,250 / 5,250 / 0 |
| Precision | 1.0000 |
| Named-subtype histogram | identical, all five seeds |
| Campaigns total / complete | 9 / 7 |

**MOVES — campaign-attributed metrics only:**

| Metric | Worst spread over 5 seeds |
|---|---|
| Per-class **detection rate** | **0.71 pp** (`dosAttack`, 0.9054-0.9124) |
| Per-class **naming accuracy** | **0.30 pp** (`randomPositionOffset`) |
| `dataReplay`, `zeroSpeedReport`, `trafficCongestionSybil` detection | **0.00 pp** |

`rx_profile` and `timing_probe` appear in a naive diff but differ only in
**dict key order** — every value is identical. The real movers are three:
`campaigns`, `per_attacker`, `per_class_detection`.

**So the headline tier is unaffected and the exposure is bounded at 0.71 pp.**

### 30.4 The judgement

**Quote per-class RUNTIME detection rates with an understanding that they
carry roughly 0.7 pp of ordering ambiguity on top of their stated spread.**
No other figure in this document is affected.

For scale: §20 already reports `zeroSpeedReport` detection as **69.6-92.7%**
across cells, and §6 reports the FP rate varying by a factor of 220 with
attack mix at a fixed threshold. The missing precision is roughly an order of
magnitude below the variation the results already carry and report openly.

**It cannot be recovered retroactively.** The nanosecond data existed only
inside the json-file logs and every sweep ended `docker compose down -v`. The
saved `.log` files are all that remain.

### 30.5 Decision

**Adopted for ALL FUTURE RUNS:** capture with `docker compose logs -t` and
widen `RE_TS` to carry a fractional-second group. This also retires the
midnight-rollover heuristic, since `-t` supplies a full date.

**NOT retrofitted, and the sweep will NOT be re-run.** Changing the capture
makes `-t` cells and non-`-t` cells non-comparable — the same trap as H.55,
H.74 and H.57 — so a consistent corpus would mean hours of Docker to move
per-class rates by under a point. The existing corpus stands with §30.4
attached.

**One item is unverified and must be checked on the fleet machine before the
flag is committed:** that `docker compose logs -t` emits RFC3339 **nano**
rather than truncating to milliseconds or seconds. One command settles it —
`docker compose logs -t --tail 3 vehicle`. Until it is run, the fix is
specified but not proven.

### 30.6 Consequence for the live dashboard

None, and this is why the transport choice was not affected. Precision is a
**capture-policy** question, not a transport question: the additive live
capture (H.105.2) runs the same `docker compose logs` command as the artifact
capture, so whatever flag the artifact carries, the live tail carries too. The
dashboard and the analyser therefore continue to agree by construction, at
whatever precision the run was captured with.

## 31. CONTINUAL TRAINING collapses Stage 2's output space (H.111-H.114)

> **Tabulated and plotted since H.146**, all from
> `benchmark/collapse_results.py`:
> T45/fig23 the output ceiling — T46/fig28 the frozen control —
> T47 the pre-registered criterion — T48/fig25 naming recovered on the
> shared ten classes — T49/fig26/fig27 the detector rule and its exact
> bound — fig24 the round axis, which refutes the threshold framing.
> The consequence for the sweep is printed on T6 and T20 themselves, at the
> point where their naming columns are read.

**Every runtime naming figure in this document was measured in a session of at
most 566 Krum rounds.** A longer single session degrades subtype naming
severely. This is a caveat on §3.4 and §20, not a correction to them.

**The cause is ISOLATED as of §31.3 (H.113):** a control run with
`CONTINUAL_TRAINING_ENABLED=0` held naming at 91-100% across **4,954 rounds**,
4.4x the session that collapsed. It is vehicle-side continual training, not
session length as such.

**§31.9 closes the mechanism (H.116): the labels are Stage 2's OWN
predictions, and the `MIN_CONFIDENCE = 0.9` gate that was meant to mitigate that
is what causes it.** A class the model is unsure about never enters the buffer,
is never trained on, and is lost. Measured: the buffer held **6 distinct classes
ever** in a 9-class run, and its four dominant classes are exactly §31.7's four
attractor labels.
**§31.8 is the headline result (H.115): continual training imposes an ABSOLUTE
CEILING of ~4-5 effective output labels, whatever it is shown.** Every run that
trained emits 3.9-5.4; the one run that did not emits 11.27 from 13 classes.
**§20's 86-99% naming therefore does not demonstrate a healthy classifier** —
with 4 classes presented, a model collapsed onto exactly those 4 is
indistinguishable from one that discriminates all 16.
**§31.7 CORRECTS the mechanism (H.114), and the correction matters for how
this is quoted.** The round-count curve was extracted from the 1,114-round log
and shows **no monotonic decay**: a class measured at rounds 336-448 and again
at 1,008-1,114 scores 97.9% then 99.0%, and a class was already failing by
~150 rounds. What differs between the runs is the SIZE OF THE OUTPUT SPACE —
**effective labels emitted, over effective classes presented, is 0.51 degraded
against 0.98 frozen**. **"Good at 566, collapsed at 1,114" is NOT a threshold.
Do not quote it as one and do not propose bisecting it.**

### 31.1 The observation

A 45-minute run on a WSL2 host, 4 vehicles + 1 attacker, one uninterrupted FL
session of **1,114 rounds**:

| class | exact naming | what it was named instead |
|---|---|---|
| `accelerationMultiplication` | **0.4%** (family 93%) | `randomSpeedOffset` 90-96% — a SIBLING |
| `constantPositionOffset` | **0%** (family 0%) | `constantSpeedOffset` 90% — CROSSES family |
| `dataReplay` | **0%** (family 0%) | `randomPositionOffset` 92% — CROSSES family |

Detection itself was unaffected: **5,424 verdicts, 0 false positives, precision
1.0000**. Krum was healthy: **0 poisoners selected in 1,100 rounds**, median
separation 87.7x. This is a NAMING failure, not a detection failure.

The offline confusion matrix (`accelerationMultiplication` F1 0.885) describes
the SHIPPED ARTIFACT. After 1,114 rounds of federated updates the deployed
Stage 2 is not that model.

### 31.2 Why the sweep did not show it

**Drift is PER-SESSION. The sweep never had a long session.**

| run | rounds in ONE session | naming |
|---|---|---|
| sweep, largest cell | **566** | good (86-99%) |
| sweep, smallest cell | 257 | good |
| WSL control (FL_CONTINUOUS=0, trainer still ON) | 457 | 92% |
| WSL baseline | **1,114** | 0.4% |
| WSL frozen (trainer OFF, §31.3) | **4,954** | 97% |

The sweep's 3,516 rounds were spread across SIX cells. Each starts clean:
`docker compose down` runs between cells, `MODEL_DIR` is **not a volume**
(compose mounts only `./dataset/flat`), and the FL checkpoint is written inside
`MODEL_DIR`, so it lives in the container's writable layer and is destroyed on
teardown.

**Nothing in §20 is wrong.** Those figures were taken in a regime where the
effect had not accumulated. What is newly required is the qualifier: they hold
FOR SESSIONS OF THAT LENGTH, and must not be extrapolated to a long-running
deployment — which is the deployment model this system describes.

### 31.3 The control run — the cause IS continual training (H.113)

`CONTINUAL_TRAINING_ENABLED=0`, same host, same fleet (4 vehicles + 1
attacker), **75 minutes against the baseline's 45**. The knob is the one added
in H.112.3; the earlier attempt used `FL_CONTINUOUS=0`, which gates session
chaining on the server and left the trainer running 3,956 times.

**The control is provable this time, and only because of H.112.5.**
`container_env.txt` records `CONTINUAL_TRAINING_ENABLED=0` for all four
vehicles while `compose.config.yml`, rendered at collect time, still reports
`"1"`. Without the per-container capture the run would have looked
misconfigured. Corroborated in the log itself: **0 `ContinualTrainer` lines,
39,628 "continual training is DISABLED" lines.**

The three collapsed classes recover completely:

| class | continual ON, 1,114 rounds | FROZEN, 4,954 rounds |
|---|---|---|
| `accelerationMultiplication` | 0.4% / 93% | **97% / 97%** |
| `constantPositionOffset` | 0% / 0% | **97% / 97%** |
| `dataReplay` | 0% / 0% | **97% / 97%** |
| `constantSpeedOffset` | 91% / 100% | 92% / 100% |
| `randomPositionOffset` | 95% / 95% | 99% / 100% |
| `randomSpeedOffset` | 98% / 100% | 96% / 100% |
| `feignedBraking` | 93% / 100% | 94% / 100% |
| `suddenConstantSpeed` | 0% / 98% | 3% / 99% |
| `suddenStop` | 11% / 100% | 36% / 40% |

(exact / family, COMPLETED campaigns only, 4 receivers. The frozen run also
covered `dosAttack` 94%/98%, `reversedHeading` 100%/100%, `zeroSpeedReport`
91%/95% and `trafficCongestionSybil` 0%/0% `[stage1-only]`, which the baseline's
class mix did not reach.)

**Round count is not the exposure variable — weight updates are.** The frozen
run ran longer in wall clock, replayed more messages (10,016 verdicts against
5,424) and logged 4.4x the rounds, and did not degrade. Elapsed time, message
volume, replay-lap count and machine effects are therefore ruled out. The
single removed factor is local weight updates.

Detection was unaffected in both directions: **10,016 verdicts, 0 false
positives, precision 1.0000**, 25/25 campaigns across 13 classes, 0 replay
discards, crypto symmetric 4/4, no OOM and no restarts.

**With the trainer off, the deployed Stage 2 IS the shipped artifact.** The
server logged `No checkpoint found — starting fresh from the centrally-trained
Stage 2 baseline`, selected nothing in 4,954 rounds and wrote no checkpoint, so
no vehicle's Stage 2 ever changed. The frozen column above is therefore the
first measurement of the SHIPPED ARTIFACT under live replay, and it is the
right thing to compare against §2/§3's offline confusion matrix.

**The FL channel did nothing, by construction, and this is expected.**
4,954/4,954 rounds DEGENERATE, 0 Krum selections. Every client submits
unchanged weights, they are byte-identical, and duplicate collapse (H.75.5)
folds ten submissions to one vector — the H.71/H.73 abstainer signature.
**This run's FL metrics carry no Byzantine-robustness information** and must
never be quoted as a Krum result. It exists to hold Stage 2 still.

Local training was also most of the fleet's compute: vehicle CPU fell from
95-98% to **8.7-10.7%**, and mean Stage 2 inference from 18.4 ms to **6.0 ms**.

### 31.4 What the control does NOT establish

**It does not separate local fine-tuning from federated aggregation.** With
the trainer off there are no updates of either kind. Aggregation has no input
unless clients train, so local training is the necessary upstream cause, but
the split between "the local gradient step is destructive" and "Krum-selected
aggregates are destructive" is not measured.

**There is no threshold to locate — see §31.7.** This paragraph originally
read "566 good, 1,114 collapsed, bisect it". The curve was then extracted from
the log already on disk and refused that shape: the failure is present at the
earliest measurable point and does not deepen. What is open is narrower and
stated in §31.7 — whether the collapse completes inside ~150 rounds or is not a
function of round count at all.

**The attack mix and campaign schedule differ between the two runs** (13
classes against 11, different sender draws per campaign). The 0% -> 97% swing
on three classes is far outside anything that difference can produce for a
fixed model, but the smaller movements in the table should not be read as
signal.

### 31.5 Two observations in the frozen run that are NOT drift

**`suddenStop` is weak with the model frozen: 36% exact / 40% family**, against
offline F1 0.847. Measured attribution over its 1,288 verdicts: named
`timeDelayAttack` **54.1%**, which crosses from `SpeedFalsification` into
`ReplayTiming` and is what pulls family accuracy down to 40%. This is a
runtime-versus-offline discrepancy in the shipped artifact, present with no
training at all, and it is a separate open question from §31.1. For contrast
the baseline named the same class `constantSpeedOffset` 88.6% — wrong subtype,
right family, hence 11% / 100% there.

**`dt_sender` p99 and max both sit at exactly 30.0000** on all four receivers,
i.e. `DT_SENDER_CLIP_MAX` binding at the 99th percentile. Earlier runs on this
host peaked at ~5.0. H.53 recorded the clip as a practical no-op (0.152% of
training samples), so a run in which at least 1% of observed intervals exceed
30 s is outside the regime that assessment was made in. Unexplained; it did not
cost precision here.

### 31.6 Consequence for the shipped system

This is no longer only a caveat on how figures were measured. As configured,
continual training **destroys the subtype classifier** over a long session
while consuming roughly 90% of each vehicle's CPU, and gains nothing that has
been measured. Detection is untouched throughout, so the system keeps working —
it just stops being able to say which attack it is seeing.

Nothing in §20 changes. Its naming figures hold for sessions of that length,
and §31.3 now gives the reason they do.

### 31.7 The round-count curve, measured — and it REFUTES the threshold framing (H.114)

`benchmark/naming_drift.py` places every attributed verdict on the round axis
by the time it was logged, using `analyse_sweep`'s own attribution and
`chronological()`. It needs no new run. Applied to the 1,114-round log, it does
not show what §31.1's title implies.

**There is no monotonic decay.** Only one class in that run has campaigns in
three or more buckets, and it is flat:

| `feignedBraking` | rounds 112-224 | 224-336 | 672-784 | 784-896 |
|---|---|---|---|---|
| exact naming | 85% | 100% | 65% | 100% |

`randomSpeedOffset` is measured twice, far apart — **97.9% at rounds 336-448
and 99.0% at 1,008-1,114**. A class at 99% in the last bucket of the run is not
consistent with a model that has degraded by round 1,114.

**And the failure is already present at the earliest point it can be seen.**
`suddenStop` scores 11% at rounds 112-224, named `constantSpeedOffset` 89%.
Whatever happened had happened by ~150 rounds.

**What actually differs between the two runs is the SIZE OF THE OUTPUT SPACE.**
Measured as the exponential of the Shannon entropy of the emitted labels —
which weights by mass, so one stray verdict does not count as a class — and
normalised by the same statistic over the classes actually presented, because
the two runs had different attack mixes and therefore different ceilings:

| | true classes | labels emitted | effective pred / effective true | top-4 share |
|---|---|---|---|---|
| continual ON, 1,114 rounds | 9 | 8 | **0.51** (4.27 / 8.40) | **95.5%** |
| FROZEN, 4,954 rounds | 13 | 15 | **0.98** (11.27 / 11.49) | 51.6% |

The degraded run answers with four labels: `constantSpeedOffset` 37.7%,
`randomSpeedOffset` 28.8%, `feignedBraking` 16.2%, `randomPositionOffset`
12.9%. A class scores ~100% if it is one of those four and ~0% if it is not.
That, and not elapsed rounds, is what separates the per-class numbers in §31.1.

**Consequence for how this is stated.** Continual training collapses Stage 2
onto a few attractor labels. It is not a gradual drift, and **"good at 566,
collapsed at 1,114" is NOT a threshold** — do not quote it as one, and do not
propose bisecting it. Two readings remain open and this log cannot separate
them: the collapse completes within the first ~150 rounds, or it is not a
function of round count at all.

**This reopens why the SWEEP looked healthy**, which §31.2 answered with
per-session round counts. That answer is now insufficient: its largest cell was
566 rounds and collapse here was complete by ~150. The hypothesis was the attack
mix — the sweep pinned 4 classes, and if those were attractors the naming would
look fine however collapsed the model was. **The sweep logs were supplied and
§31.8 CONFIRMS it.**

### 31.8 The sweep logs settle it: an OUTPUT CEILING of ~4-5 labels (H.115)

§31.7 left one hypothesis untested and said so, because the sweep logs were not
on disk: that the sweep looked healthy only because its pinned 4-class attack
mix happened to match what a collapsed model can still emit. **The logs were
supplied. The hypothesis is CONFIRMED, and it is sharper than a ratio.**

`naming_drift.py` over all six §20 cells plus the three WSL runs:

| run | continual training | classes shown | **effective labels emitted** | ratio |
|---|---|---|---|---|
| sweep 10v_0.25p (566 rounds) | ON | 4 | 4.32 | 1.10 |
| sweep 10v_0.50p (483 rounds) | ON | 4 | 4.49 | 1.12 |
| sweep 20v_0.25p (256 rounds) | ON | 4 | 3.89 | 0.99 |
| sweep 20v_0.50p (317 rounds) | ON | 4 | 4.33 | 1.09 |
| sweep 20v_0.75p (257 rounds) | ON | 4 | 4.68 | 1.17 |
| sweep 10v_0.75p (**0 rounds**) | **never fired** | 4 | 4.34 | 1.10 |
| WSL nocontinual (494 rounds) | ON | 8 | 5.41 | 0.74 |
| WSL baseline (1,114 rounds) | ON | 9 | **4.27** | 0.51 |
| **WSL frozen (4,954 rounds)** | **OFF** | 13 | **11.27** | **0.98** |

**Every run that trained emits between 3.9 and 5.4 effective labels — whether it
was shown 4 classes, 8, or 9. The one run that did not train emits 11.27 when
shown 13.** It is an ABSOLUTE CEILING on the output space, not a proportional
loss, and the architecture demonstrably supports far more than four labels when
left alone.

**So §20's naming figures do not demonstrate a healthy classifier.** With four
classes presented, a model collapsed onto exactly those four and a model that
genuinely discriminates all sixteen produce **identical output**. The sweep
cannot tell them apart, and the 86-99% naming recorded there is consistent with
either. It is not evidence of health; it is a measurement with no headroom.
This is the same shape as H.71's Krum ties — a harness that could not express
the failure it was being used to rule out.

**Round count is refuted directly, by a natural experiment the sweep already
contained.** `zeroSpeedReport` runs at a different point in each cell:

| cell | mean round | exact | named as |
|---|---|---|---|
| 10v_0.25p | 416 | 86.9% | `zeroSpeedReport` |
| 10v_0.50p | **429** | 87.0% | `zeroSpeedReport` |
| 10v_0.75p | 0 | 90.2% | `zeroSpeedReport` |
| 20v_0.25p | 239 | **10.7%** | **`dosAttack` 68%** |
| 20v_0.50p | 296 | 88.4% | `zeroSpeedReport` |
| 20v_0.75p | 230 | 87.1% | `zeroSpeedReport` |

The class is fine at round 429 and destroyed at round 239. **Round count does
not predict naming, and §31.7's refutation of the threshold stands on
independent evidence.**

**This also NAMES the mechanism behind §20.5's `zeroSpeedReport` outlier**,
which was recorded as unexplained: the class was absorbed into `dosAttack` in
68% of its 7,060 verdicts, and in the same cell `randomPositionOffset` fell to
63% while `reversedHeading` held at 100%. That is one label being displaced from
a four-label output space — the collapse operating at the sweep's own class
count. **Why it struck that cell and not 20v_0.75p at a comparable round
position is still unexplained, and §20.5 keeps its disposition: reported, not
reopened.**

**One separation is now partly available.** `10v_0.75p` started **zero FL
rounds** (7 attackers, 3 benign, below Krum's floor) and logged **zero
`ContinualTrainer` lines** — the trainer fires between rounds, so no rounds
meant no local training either. It behaves like the frozen run. It does not
separate local fine-tuning from aggregation, because it removes both, so
§31.4's open item stands.

### 31.9 The mechanism, fully closed: the CONFIDENCE GATE is the cause (H.116)

Stage 2's continual-training labels are **Stage 2's own predictions**
(`replay_buffer.py`: "At runtime a vehicle has no ground truth"). Decision D1
recorded that as an accepted cost and shipped three mitigations. The logs say
which of them worked.

**(a) The confidence gate, `MIN_CONFIDENCE = 0.9`, is not a mitigation — it is
the mechanism.** It admits only windows the model is ALREADY sure about, which
is the definition of confirmation bias. A class the model is uncertain about
never enters the buffer, is therefore never trained on, and is progressively
lost. The loop is closed: predict confidently -> buffer -> train -> predict more
confidently.

**(b) The per-class cap, `MAX_PER_CLASS_FRACTION = 0.5`, does not address this
failure.** It bounds how much of the buffer ONE class may occupy. The observed
failure is the buffer's class SET shrinking, which the cap cannot see: a class
at 0% occupancy violates no cap.

**(c) The distribution log worked, and the evidence was in every log all
along.** `class_distribution()` is written every round. Read back:

| run | true classes | **distinct classes EVER buffered** | max at once |
|---|---|---|---|
| WSL baseline (1,114 rounds) | 9 | **6** | 6 |
| WSL nocontinual (494 rounds) | 8 | **5** | 5 |
| sweep 10v_0.25p | 4 | 5 | 5 |
| sweep 20v_0.50p | 4 | **4** | 4 |

Sampled through the WSL baseline, the buffer holds **1 class, then 2, then 4**,
and stops: `constantSpeedOffset` 40%, `randomSpeedOffset` 25%, `feignedBraking`
18%, `randomPositionOffset` 18% at the end. **Those are exactly the four
attractor labels of §31.7** (37.7 / 28.8 / 16.2 / 12.9% of emitted verdicts).
The buffer's class set and the model's output ceiling are the same object.

**And this is precisely why the sweep looked healthy.** In `20v_0.50p` the
buffer's four classes ARE the four classes presented, so self-training
reinforced CORRECT labels and there was nothing to lose. Collapse and health are
indistinguishable when the attack mix is no larger than the ceiling — §31.8
measured that blindness; this explains it.

**The ceiling is not a property of the architecture.** The frozen run emits
11.27 effective labels from the same weights. It is a property of what the
buffer feeds back.

**Consequence: the defect is a standard one with standard remedies.** This is
self-training collapse, and the mitigation the design lacks is a rehearsal
anchor — a small, frozen, GROUND-TRUTH-labelled sample of the original Stage 2
training windows, mixed into every batch, so every class keeps correct gradient
signal regardless of what the model currently believes. Not implemented, and
**not implementable without a validation run** — and the validating run must
present **8 or more attack classes**, because a 4-class mix cannot distinguish a
fixed model from a collapsed one (§31.8).

### 31.10 The fix: rehearsal anchoring, and what it can be expected to do (H.117)

§31.9 identified a closed loop — predict confidently, buffer, train, predict
more confidently — with the confidence gate as its cause. The standard remedy
for that loop is a rehearsal anchor, and it is now implemented.

**What ships.** `model/stage2_anchor_*.npz`: **896 windows, 64 per class across
all 14 Stage 2 classes**, drawn from the **Train** split of all four scenarios,
standardised with the shipped scaler, 1.01 MB. `ContinualTrainer` mixes them
into every local training batch, one window per class before any class repeats.
A buffer holding a single class now produces a training set covering all
fourteen — that is the property, and it is asserted in
`tests/test_phase50_rehearsal_anchor.py`.

Three boundaries are deliberate and tested: anchors enter TRAIN only so the
reported validation metric stays comparable to earlier runs; anchors never
satisfy `CONTINUAL_MIN_WINDOWS`, so a round still requires real observations and
the H.71/H.73 abstainer semantics are untouched; and `CONTINUAL_ANCHOR_RATIO=0`
injects nothing, because a knob that cannot reach zero cannot be swept to zero.

**The ceiling, stated before the run.** The anchor labels come from the same
training data the shipped artifact was trained on, so the best obtainable
outcome is the FROZEN run's behaviour with FL still alive:

| | training ON (collapsed) | FROZEN (the ceiling) |
|---|---|---|
| overall exact naming | 53.3% | **75.4%** |
| overall family naming | 84.2% | 87.6% |
| effective output labels | 4.27 | 11.27 |

**It restores; it does not improve.** It cannot close the frozen-versus-offline
residual — `suddenStop` at 36% against offline F1 0.847, `suddenConstantSpeed`
at 3%, the L10 timing skew — because all of those are present with **zero**
training. Anyone expecting runtime naming to reach the offline confusion matrix
should read §31.3 again: the frozen run IS the offline model, live.

**Whether it holds is an inference, not yet a measurement.** Anchoring converts
a runaway into a bounded equilibrium: every batch pulls back toward ground
truth, so the class set cannot silently empty. Expect *bounded* degradation, not
zero. The size of that bound is a function of `CONTINUAL_ANCHOR_RATIO`, which is
**unswept** — registered rather than hard-coded precisely so it can be swept
rather than argued about (§24.1).

**Pre-registered success criterion**, fixed before the validating run:
**effective output labels >= 8 when >= 8 attack classes are presented**, against
3.9-5.4 for every trained run recorded so far. The run MUST present 8 or more
classes: §31.8 showed a 4-class mix cannot distinguish a fixed model from a
collapsed one, so a sweep-style pinned mix would produce an uninformative pass.

### 31.11 The anchor WORKS — validated on Harsha-3 (H.118)

`final_anchor_001`: 20 clients (15 benign + 5 attackers), `KRUM_F=5`, 10 attack
classes pinned, 2 hours, 24-core host. **All 9 pre-registered criteria met.**

**The output space stayed open — this is the result.**

| run | training | classes shown | effective labels emitted |
|---|---|---|---|
| every trained run before this | ON, no anchor | 4 / 8 / 9 | **3.9 - 5.4** |
| frozen control | OFF | 13 | 11.27 |
| **anchored** | **ON + anchor** | **10** | **10.75** |

Ratio 1.11: the anchored model emits a MORE varied output than the traffic it
was shown, because the anchor keeps all 14 classes alive while only 10 were
replayed. The ceiling of ~4-5 effective labels, which held across nine runs and
three fleet sizes, is gone.

**Like-for-like, on the SAME ten classes** — §31.10's 75.4% figure is
mix-dependent and must not be used as a ceiling for a differently-mixed run:

| run | exact naming on the shared 10 |
|---|---|
| collapsed | 63.1% |
| **anchored** | **90.5%** |
| frozen (the real ceiling) | **95.7%** |

The anchor recovers most of the gap, not all of it.

**The entire shortfall is ONE class, with a named mechanism.** Nine of ten land
within ~2 pp of frozen. `constantPositionOffset` is **53.3% against frozen
97.2%**, losing 41% of its verdicts to `positionMirroring` — a class the anchor
keeps alive but the attack mix never presents (4.15% of all verdicts). That is
the designed behaviour producing an undesired side effect: a model that can emit
all 14 will sometimes emit one the traffic does not contain.
`CONTINUAL_ANCHOR_RATIO` is the registered knob for trading this, and it is
**unswept**.

**Detection and Krum are untouched.** 354,605 verdicts, **6 false positives**
(all `vehicle_01`), precision **1.0000**; 176 blacklists at precision 1.0000; 0
replay discards; crypto symmetric 135/135. Krum **1,283/1,283 valid (100%), 0
poisoners selected**, five poisoners at 351.5-352.3 against fifteen benign at
9.8-19.0 — **18.5x** separation against the worst benign, **36.0x** against the
winner. Zero ties is a consequence of the anchor, not an independent result:
continuous attack traffic means no vehicle abstains, so no two clients submit
byte-identical updates (H.71/H.73).

**NEW LIMITATION — the FL attack detector is blind at 25% penetration.** It
flagged **0 anomalies in 1,283 rounds**, against 2/2 in the H.91.1 smoke run.
(§21's "9/9 attackers detected" is the **IDS** reading BSM traffic, not this
detector reading Krum scores — an earlier draft conflated them.) Not caused by
the anchor, and derivable rather than hypothesised:
`FL_ATTACK_OUTLIER_SIGMA=2.0` thresholds at mean + 2σ of the round's Krum
scores, and with 5 poisoners at ~352 among 15 benign at ~13 that is mean 97.8,
σ 146.8, **threshold 391** — logged as 390.7-391.2 every round. The poisoners
score 352 and fall below their own threshold, because at 25% of the population
they inflate the statistics the threshold is built from. The same arithmetic at
20% (2 of 10) puts the threshold at ~352, exactly at the poisoner score, which
is why the smoke run detected both. **The detector degrades sharply between 20%
and 25%; Krum, which takes an argmin rather than a z-score, is unaffected.** The
consequence is confined to NAMING poisoners, never to resisting them.
`FL_ATTACK_OUTLIER_SIGMA` is registered as of H.117 and was swept in §31.13.

### 31.11a Reproduced at 15 minutes, on a different mix (H.129)

`dash_v1`, 2026-08-19: 15 benign + 5 attackers, `ATTACK_MODE=random`, 900 s on
Harsha-3 — a detector-validation cell, not an anchor run, analysed afterwards
for output-space health.

| | §31.11 `final_anchor_001` | §31.11a `dash_v1` |
|---|---|---|
| duration | 2 hours | **15 minutes** |
| classes presented | 10, pinned | **12, `random`** |
| effective classes presented | — | 9.42 |
| **effective labels emitted** | **10.75** | **8.46** |
| ratio | 1.11 | **0.90** |
| Krum rounds | 1,283, all valid | 164, all valid |
| verdicts / false positives | 354,605 / 6 | 30,512 / **0** |

**The pre-registered criterion is >= 8 effective labels when >= 8 classes are
presented.** 12 were presented and 8.46 emitted, so the criterion is met on a
cell one eighth the length of the validating run and with a class mix nobody
chose in advance. Every trained run before the anchor emitted 3.9-5.4 whatever
it was shown.

**This does not supersede §31.11 and must not be quoted as an improvement on
it.** It is shorter, has 8x fewer rounds, and shows a different mix — the
ratio difference (1.11 against 0.90) is a property of the mixes, not of the
model. What it establishes is that the ~4-5 label ceiling does not reappear
under a mix that was not selected for the test, which is the weakness a single
pinned-mix validation carries.

Detection was untouched: **30,512 verdicts, 0 false positives, precision
1.0000**, 92 blacklists all true positive, 0 replay discards, crypto 60/60
symmetric, Krum **164/164 valid** with 0 tied, 0 degenerate and 0 vacuous.

Two per-class results in this run are NOT drift and are recorded so they are
not re-investigated: `timeDelayAttack` at 1 detection of 298 sent, which
matches the offline model (Stage 1 recall failure, F1 0.000, Part E); and
`suddenConstantSpeed` at 0% exact / 98% family, named `zeroSpeedReport` — a
sibling inside SpeedFalsification, the same concentrated exact-vs-family gap
§3.4 records.

### 31.12 The anchor's residual: CLOSED as a characterised cost

`constantPositionOffset` reaches **53.3% exact** under the anchor against the
frozen model's **97.2%**. Every other class of the ten is within ~2 pp of
frozen. The mechanism is measured, not inferred: **41% of its verdicts go to
`positionMirroring`**, one of four classes the anchor keeps alive that this
attack mix never presents (14,723 verdicts, 4.15% of the run).

**This is the fix working, with a cost.** The anchor exists to stop the output
space collapsing; an output space that stays open will sometimes emit a class
the traffic does not contain. The two are the same property seen from two
sides, and `CONTINUAL_ANCHOR_RATIO` is the registered knob between them —
higher ratio, wider output space, more spurious emissions.

**DISPOSITION: closed as a characterised cost. The ratio will NOT be swept, and
this should not be proposed as a next step.** Three reasons, stated so the
decision can be re-examined rather than merely followed:

1. **A 10-minute cell cannot measure it.** From this run's own rates — 1,283
   rounds, 198 campaigns and 354,605 verdicts in 120 minutes — ten minutes buys
   ~107 rounds and **~1.6 campaigns per class**. Collapse takes ~150 rounds to
   develop, so at 107 rounds even `ratio=0` may not have collapsed and every
   cell would look alike; and a per-class figure drawn from 1.6 campaigns is
   dominated by which senders happened to be drawn. The minimum viable cell is
   **~30 minutes** (~321 rounds, ~5 campaigns per class), so a three-ratio
   sweep is ~1h45m — affordable, but not short.
2. **A better operating point is not guaranteed to exist.** Lowering the ratio
   trades directly back toward the collapse this fixed. The relationship may be
   monotonic with no sweet spot, in which case the sweep costs two hours to
   confirm the current default.
3. **The cost is bounded and localised** — one class in ten, with detection,
   precision, false positives and every Krum result untouched.

**What would reopen it:** a claim that depends on per-class subtype naming for
`constantPositionOffset` specifically, or a deployment where emitting an absent
class carries a real consequence. Neither applies to any claim made here.

The remedy is recorded rather than scheduled: sweep `CONTINUAL_ANCHOR_RATIO` at
1.0 / 0.5 / 0.25 with **>= 30-minute cells and >= 8 attack classes**, reading
effective output labels against the spurious-emission share.

### 31.13 The detector rule, swept and replaced (H.119-H.121)

**Swept, not argued** (§24.1), on logs already held — no new run.

**It is a parameter problem with an exact bound.** Replaying the shipped
`mean + sigma*std` rule over the 1,283 rounds of logged Krum scores: every sigma
at or below **1.7 flags 100% of poisoners with zero false flags**, and 2.0 flags
nothing. The step sits between 1.72 and 1.74, because k identical outliers among
n cannot exceed a z-score of **sqrt((n-k)/k)** — they set the mean and deviation
they are then measured against. For 20 clients and 5 attackers that is
sqrt(3) = 1.7321. A threshold of 2.0 is therefore blind whenever **k/n >= 20%**,
and the only earlier run to exercise the detector sat at exactly 20%, where the
bound equals the threshold.

**Four candidates, 2,801 archived rounds, 20%-90% penetration.** Recall alone
would crown `rank top-f`; stripping the poisoner scores and re-running on the
benign clients alone disqualified it:

| rule | recall 20% / 25% | recall >=50% | false accusations, honest fleet |
|---|---|---|---|
| `mean + 2*std` (shipped) | 49% / 0% | 0% | 765 |
| `mean + 1*std` | 100% / 100% | 50% / 0% | 4,652 |
| **`median + 5*MAD`** | **100% / 100%** | 0% | **357** |
| `rank top-f` | 100% / 100% | 100% | 11,461 |

`rank top-f` flags f clients every round by construction — a ranking, not a
detector; its perfect column is an artefact of every archived run having exactly
k=f attackers. `mean+1s` buys recall by accusing benign clients six times more
often. **`median + 5*MAD` is the only candidate that beats the shipped rule on
both axes at once**, and the reason is structural: the median and the MAD each
have a 50% breakdown point, so a minority of any size cannot move them.

**ADOPTED (H.121)** as `FL_ATTACK_RULE=median_mad`, default, with
`FL_ATTACK_MAD_MULT=5.0`. `FL_ATTACK_RULE=mean_sigma` reproduces every run up to
H.118 exactly. **Detector metrics before and after are not comparable.**

**Two cases nothing fixes, both recorded rather than left implied.**
Coordinated poisoning INVERTS the sign: identical updates sit at pairwise
distance 0 and score **0.0000** while the lone honest client scores 189, so the
attackers are the LOW group and every high-outlier rule accuses the honest
client — 283 false accusations in 283 rounds, for all four rules. The remedy
there is `KRUM_COLLAPSE_DUPLICATES`, which already refuses the round (§23). And
at 90% independent penetration the poisoners score 256 against the honest
client's 189, a margin of 1.35x, while the natural spread within one honest
fleet is about 1.9x — the signal is smaller than the noise.

**Krum is untouched throughout.** It takes an argmin, not a z-score, and
selected an honest client in 1,283 of 1,283 rounds. Everything in §20-§23 stands;
this subsystem NAMES poisoners and nothing more.
