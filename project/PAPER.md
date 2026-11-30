# A Decentralised Two-Stage Misbehaviour Detection System for Vehicular Networks with Adversary-Tolerant Federated Learning and Post-Quantum Crypto-Agility

---

**Note on this document.** This is the full-length prose report, written to the
structure of `Report_format.md`. It is deliberately longer than any conference
submission and is intended as the base text from which shorter papers are cut.
Nothing has been omitted for length: the failed experiments, the corrected
figures, the refuted hypotheses and the claims that cannot be defended are all
present, because a shorter paper that omits them should do so as a deliberate
editorial choice rather than because the material was never written down.

Two companion documents support it. `REPORT.md` is machine-generated from the
project's data modules and holds all forty-four numbered tables and
twenty-two figures with their provenance tags; `PAPER_OUTLINE.md` maps this
material onto six-page, eight-to-twelve-page and journal budgets. Where this
document quotes a number, that number is generated into `REPORT.md` from a data
module or a shipped model artifact, so the two cannot disagree.

**Conventions used throughout.** Table captions appear *above* their tables and
figure captions *below* their figures, both numbered by chapter. Equations are
numbered by chapter. Measurements carry provenance tags: **[M]** measured by
us, **[P]** published in a reference work and transcribed after verification
against the source PDF, **[R]** reported by a vendor or third party and not
verified by us, **[E]** estimated by us from architecture and clock, and
**[X]** explicitly not comparable, or an area this work never validated at
all. Compound tags such as **[M] × [P]** denote an arithmetic combination —
one of our measurements multiplied by a published value — and are never a
measurement of the target they describe.

---

## Abstract

Vehicle-to-vehicle communication makes road safety depend on the honesty of
messages any participant can forge. Systems that police those messages have
been studied in isolation from two pressures that will reshape them: the
decentralisation of model training, and the migration of the underlying
cryptography to post-quantum primitives. This work measured one system in which all
three operated together.

A two-stage cascade detected and then named misbehaviour among fifteen attack
types on the VeReMi NextGen dataset. Against the reference detector published
by the dataset's own authors, on the same test split and attacks, it scored a
higher per-attack F1 on fourteen of fifteen, raising the mean from 0.389 to
0.765, while solving the harder problem of naming the attack rather than only
detecting it. Deployed as containers exchanging real signed and
encrypted messages, it produced 156,763 verdicts across six configurations with
fifty-two false positives. Under Byzantine attack the aggregation rule selected
a poisoned update zero times in 3,516 rounds spanning two orders of magnitude
of attack magnitude. A coordinated attack was then
constructed that defeated that rule's scoring entirely, and the failure was
characterised as denial of service against the federated channel rather than
model corruption. All post-quantum key sizes matched the published
reference exactly.

Continual on-device training was then found to be destroying the subtype
classifier it was meant to maintain. Because each vehicle fine-tunes on its own
confident predictions, a class it became unsure of was never trained on again
and was lost: every configuration that trained emitted between 3.9 and 5.4
effective output labels whatever it was shown, against 11.27 for a frozen
control. Detection was unaffected throughout, which is why the failure had gone
unnoticed. A rehearsal anchor of ground-truth windows shipped in the image
restored the output space to 10.75 effective labels against a criterion
registered before the validating run, and the result was reproduced on a
shorter run with a class mix drawn at random.

The work also recorded what failed. Of six explanations proposed for the
runtime false-positive rate, four were refuted, one confirmed a train-serve
clock skew inherited from the simulator, and one was refuted in mechanism while
its practical consequence survived. Eight defects invalidated earlier
measurements. No automotive hardware was available, so every hardware figure
was arithmetic.

# 1. Introduction

Cooperative intelligent transport systems depend on vehicles broadcasting their
own state — position, speed, heading, acceleration — to every neighbour within
radio range, several times per second, so that each vehicle can build a picture
of its surroundings that extends beyond what its own sensors can observe. The
European standard EN 302 637-2 defines these Cooperative Awareness Messages and
sets their generation interval between one hundred and one thousand
milliseconds, driven by the vehicle's own dynamics. The safety applications
built on top of them — forward collision warning, intersection movement assist,
emergency electronic brake lights — act on the assumption that what a neighbour
reports about itself is true. That assumption is the single point of failure in
the entire architecture. A vehicle that reports a position it does not occupy,
a speed it is not travelling at, or a braking event that is not happening can
cause other vehicles to brake, swerve or yield without cause, and can do so
while remaining cryptographically authenticated, because authentication proves
who sent a message and not whether its contents are true. Misbehaviour
detection is the mechanism that closes this gap, and it is therefore the trust
anchor of the whole system rather than an optional add-on.

The literature on misbehaviour detection has matured substantially around a
family of public datasets sharing the name VeReMi. The original release
provided five position-falsification attacks; a subsequent Extension broadened
this to roughly twenty attack types and became the standard benchmark for
several years; and a 2026 release, VeReMi NextGen, introduced fifteen attacks
spanning five behavioural families, three-dimensional position data, records
from both the sending and the receiving vehicle, and four distinct traffic
scenarios covering urban and highway geometry at both light and heavy traffic
density. Alongside the dataset, its authors published CaTch, a plausibility and
consistency detector composed of nine sub-detectors whose thresholds they
optimised per scenario, and they measured the same detector on both the
Extension and NextGen releases to quantify how much harder the newer attacks
are. Separately, a growing body of work has applied federated learning to
vehicular misbehaviour detection, motivated by the observation that vehicles
generate the training data but cannot lawfully or practically ship it to a
central server. In parallel again, the automotive security community has begun
to measure the cost of post-quantum cryptographic primitives on real electronic
control units, in anticipation of a migration that standards bodies have
already begun to mandate.

These three lines of work proceed largely independently, and the assumptions
each makes about the others do not survive contact. Federated learning studies
for vehicular misbehaviour detection have overwhelmingly assumed honest
clients: the closest such work to this one compares three aggregation
strategies across five model architectures and reports no adversarial client at
all, which means the field contains no measured baseline for what happens when
the vehicles contributing model updates are themselves the attackers. Studies
of Byzantine-robust aggregation exist, but on other tasks and other data.
Post-quantum cost studies measure primitives in isolation, on hardware, without
a detection workload running beside them and without the message cadence that a
real vehicular stack imposes. And detection studies, including the strongest of
them, evaluate offline on a fixed test split, which leaves open whether a
detector's behaviour survives deployment into a live message-passing system
where timing, contention and scheduling are properties of the runtime rather
than of the data. Each field's simplifying assumption is another field's
subject matter.

This work was undertaken to build the system those three literatures describe
separately and to measure what happens when they run together. The result is a
strictly decentralised deployment in which each vehicle is an identical
container that generates signed and encrypted messages from real recorded
traces, receives and verifies its neighbours' messages, runs a two-stage
detector over them, escalates its own cryptographic mode when it detects an
attack, broadcasts that escalation, and times back out on its own; a federated
learning server aggregates the naming stage of the detector and touches nothing
else; and adversarial containers, built from the same image, replay real
recorded attacks and submit real poisoned model updates. The specific
contributions are as follows.

- **A two-stage detection cascade that both detects and names fifteen attack
  types on VeReMi NextGen**, combining a gradient-boosted binary gate with a
  temporal convolutional subtype classifier and a separate non-windowed
  classifier for the one attack that is structurally unwindowable. Evaluated
  against the dataset authors' own CaTch baseline on the same test split, it
  achieves a higher F1 on fourteen of the fifteen shared attacks while solving
  the harder of the two problems.
- **A federated learning deployment measured under a real adversary across four
  independent axes** — attack magnitude, attacker penetration, attacker count
  and attacker coordination — rather than under the honest-client assumption
  that prevails in the vehicular federated learning literature.
- **The first characterisation, to our knowledge, of the regime in which the
  Krum aggregation rule's scoring is comprehensively defeated**, together with
  the reframing that follows from it: coordinated poisoning of this kind is a
  denial-of-service attack against the federated channel rather than a
  model-corruption attack, because the model cannot be corrupted this way but
  learning can be halted entirely.
- **A working hybrid post-quantum cryptographic layer inside a live vehicular
  message loop**, with exact parameter-set parity against published reference
  values, a per-mode cost decomposition, and a projection onto four published
  automotive targets that is explicitly labelled as arithmetic rather than
  measured.
- **A reproducibility and negative-results record** comprising six measured
  hypotheses of which four were refuted, eight software defects with the
  specific earlier measurements each one invalidates, nine corrected published
  figures, and a limitation register that names what this system cannot do.

The remainder of this report is organised as follows. Chapter 2 surveys the
reference literature and establishes precisely which comparisons are valid and
which are category errors. Chapter 3 describes the dataset, the preprocessing
and feature engineering, the system architecture, the detection cascade, the
federated learning and cryptographic designs, the adversary model, and the
hypotheses under test. Chapter 4 presents and discusses the results. Chapter 5
states the conclusions, the findings, the directions for further work and the
shortcomings. Chapter 6 lists the works referred to.

---

# 2. Literature Survey

Six works form the reference set for this project. They are divided into two
provenance tiers. Three are **primary**: they share this work's task, its
dataset, or its measurement target closely enough that a direct comparison is
meaningful. Three are **secondary**: each remains relevant and is cited, but
each carries a category mismatch that must be stated wherever its numbers
appear beside ours. The distinction is not a courtesy. Two of the four
comparisons that a casual reader would expect from this literature are invalid,
and stating why is part of the contribution.

## 2.1 Three datasets, one name

Half of the comparability confusion in this field derives from a single word
doing three jobs. Table 2.1 separates them.

**Table 2.1 — The three VeReMi datasets and the works that use each.**

| Dataset | Content | Works using it |
|---|---|---|
| Original VeReMi (2018) | Five position-falsification attack types, all within a single falsification family | FL-TP; Roy et al. |
| VeReMi Extension (2020) | Approximately twenty attack types spanning position and speed falsification; the standard benchmark for several years | Gurjar et al.; VeMisNet |
| **VeReMi NextGen (2026)** | Fifteen attacks across five behavioural families; three-dimensional position; sender *and* receiver records; four scenarios (urban and highway, at 2 AM and 7 AM) | **This work**; CaTch |

The consequence is that an accuracy figure reported on one of these datasets
cannot be placed beside an accuracy figure reported on another without an
argument that the two tasks are equally hard. For the Extension-to-NextGen
step, that argument does not need to be constructed, because the NextGen
authors made the measurement themselves.

## 2.2 CaTch and the NextGen difficulty measurement

Hermann et al. released VeReMi NextGen together with CaTch, a misbehaviour
detection system assembled from nine plausibility and consistency sub-detectors
whose decision thresholds the authors optimised per scenario to maximise F1.
CaTch is therefore a tuned baseline rather than a strawman, and it is the only
true like-for-like comparator available to this work: same dataset, same test
split, same fifteen attacks, produced by the people who defined the task.

Two properties of their evaluation matter for every comparison drawn in
Chapter 4. First, CaTch's per-attack F1 measures **binary detection of that
attack versus benign traffic within that scenario**. It is not multi-class
classification, and it does not require the detector to say which attack it has
found. Second, their thresholds are optimised per scenario, so their published
per-attack figure is the best of four scenario-specific configurations, whereas
the system described here runs at a single global operating point across all
four scenarios. Both asymmetries favour CaTch, which is why a favourable
comparison in Chapter 4 is conservative rather than inflated.

The same authors also ran CaTch on the VeReMi Extension and on NextGen and
published both, which supplies the difficulty bridge this work relies on when
its absolute numbers are set beside papers reporting above ninety-nine percent
on the Extension. Their measurement is summarised in Table 2.2.

**Table 2.2 — The same detector on both datasets, as measured by the dataset
authors [P]. This is the answer to the objection that our absolute figures look
low against Extension-based work.**

| Attack | F1 on VeReMi Extension | F1 on VeReMi NextGen | Change |
|---|---|---|---|
| `constantPositionOffset` | 0.90 | 0.56 | −34 pp |
| `randomSpeedOffset` | 0.91 | 0.75 | −16 pp |
| `suddenStop` | 0.69 | 0.02 | −67 pp |

The `suddenStop` row is the clearest instance: a detector that performs
respectably on the Extension is very nearly blind to the same nominal attack in
NextGen. Any comparison that crosses this boundary must carry the fact.

## 2.3 Federated learning for vehicular misbehaviour detection

Gurjar et al. present the closest existing work to the federated component of
this project. They classify misbehaviour on the VeReMi Extension using the
Flower framework — the same framework used here — comparing FedAvg, FedProx and
FedYogi across five recurrent architectures, with clients corresponding to
roadside units or geographic clusters rather than individual vehicles. Their
reported preference for FedProx is arrived at independently of ours and is
therefore worth recording as corroboration.

Their results are published as figures rather than tables. No numeric values
are transcribed into this work's reference modules as a result: reading a
per-metric value off a chart produces an estimate wearing the appearance of a
published number, and the resulting comparison would be unsound in a way that
is invisible to the reader. What is citable, and what matters most, is stated
in their text: **their evaluation contains no adversarial client and no
Byzantine-robust aggregation rule.** Every client is honest. This is not a
criticism of their work, which addresses a different question, but it does mean
that the vehicular federated learning literature contains no measured baseline
against which the adversarial results in Chapter 4 could be compared. That
absence is the gap this work fills, and the correct way to state the
contribution is as a gap filled rather than as a comparison won.

FL-TP, by Wang and Yan, is the closest work that does include adversarial
clients and a robustness mechanism. It is nonetheless secondary here, for a
reason that is easy to miss: FL-TP performs trajectory **prediction**, not
misbehaviour classification, and its reported accuracy counts a judgement
correct when the predicted attack identifier falls within a threshold η of the
true identifier, treating attack identifiers as an ordinal scale. The value of
η is not recoverable from the paper. Their accuracy is therefore not
exact-match multi-class accuracy and cannot share an axis with any figure
reported here. What does transfer is the **experimental protocol** — attacker
penetration of twenty-five, fifty and seventy-five percent, crossed with fleet
sizes of four, ten and twenty — and one qualitative finding of considerable
value: their plain FedAvg baseline holds at twenty-five percent penetration and
collapses to between 0.160 and 0.190 at fifty and seventy-five percent, while
their robust method holds near 0.97. That is the same *shape* as the result
reported in Section 4.9, on a different task, and it is cited as corroboration
of the failure mode rather than as a number to be placed alongside ours.

## 2.4 Binary detection baselines

Roy et al. published a preprocessing framework for the original VeReMi dataset
as a data article, accompanied by a Random Forest baseline. The venue and
purpose matter: the classifier is an illustrative baseline demonstrating that
the preprocessing pipeline works, not a competitive detector. It performs
binary malicious-versus-benign classification, which makes it the only work in
the reference set whose task matches the *first stage* of this work's cascade
exactly.

Their headline accuracy of 0.887 is reported on a set that was downsampled so
that every category matched the size of the smallest. On the natural class
distribution, the same model achieves 0.734. Both columns appear in their
Table 3, and quoting either without stating which is being used produces a
misleading comparison. The figures reported in Section 4.6 of this work are on
the natural distribution.

VeMisNet reports 99.81 percent accuracy on twenty attack categories of the
VeReMi Extension using a bidirectional LSTM. Three properties prevent this from
being a target. It is measured on the easier dataset, by the NextGen authors'
own measurement (Table 2.2). SMOTE oversampling was applied after the
train-test split, which places synthesised neighbours of test points into
training. And the reported metric is a weighted-style aggregate, where this
work reports macro F1 alongside weighted precisely because the two disagree.
One value from VeMisNet is genuinely useful and is cited in Section 4.10: its
reported per-message inference latency of 41.76 milliseconds is the only
published per-message inference cost in the entire reference set, and therefore
the only external anchor for this work's own measured inference cost.

## 2.5 Post-quantum cryptography in automotive systems

Rathweg et al., working at ETAS and Volkswagen, published a case study
measuring post-quantum primitives on four hardware targets: two automotive
microcontrollers (a Renesas RH850 and an Infineon AURIX TC375 running TriCore
at 300 MHz) and two application-class processors (Raspberry Pi 2 with a
Cortex-A7 at 900 MHz, and Raspberry Pi 4 with a Cortex-A72 at 1.5 GHz). Their
key and signature sizes, and their per-operation timings for ML-KEM and FALCON,
are transcribed into this work's reference module and verified against the
source.

Two constraints on that hardware set were established before the target was
chosen, and both bear on which parts could host this system at all.

**The real-time safety microcontrollers cannot run this stack on any
performance argument.** Parts such as the AURIX and RH850 families run AUTOSAR
Classic or bare metal with no POSIX layer, so a Python, PyTorch, Flower and
Redis stack is categorically excluded regardless of available compute headroom.
Application-class gateway processors are the architecturally correct host for a
workload of this kind, which matches the industry's own consolidation of
gateway, security and machine-learning functions onto a dedicated
system-on-chip rather than onto the real-time control microcontrollers.

**FALCON's floating-point requirement is a real risk on the microcontroller
tier and a non-issue on the application tier.** Its Gaussian sampling uses
double-precision arithmetic, which is uncertain on parts with limited or absent
floating-point units. ARMv8-A application-profile cores — the Cortex-A53,
Cortex-A55 and Cortex-A72 that appear in the reference set and in the intended
target — mandate a hardware double-precision unit as part of the architecture
specification, as do the x86-64 hosts used here. No integer-only FALCON variant
is therefore required for either the actual or the intended target of this
work; that class of implementation exists in the literature principally for
genuinely floating-point-less microcontrollers and for timing-side-channel
hardening, both outside this scope.

Their hardware set requires care. The stated deployment target for a vehicular
communication stack of the kind described here is an NXP S32G-class network
processor, which combines four Cortex-A53 application cores with lockstep
Cortex-M7 real-time cores. A V2X stack and its cryptography run on the A53
cores under Linux or AUTOSAR Adaptive; the M7 cores handle real-time safety
control. Architecturally those A53 cores sit *between* the Raspberry Pi 2 and
the Raspberry Pi 4. The Pi columns are therefore used as a bracket for the
intended target, and the two microcontroller columns as a conservative floor
representing a microcontroller-only electronic control unit deployment.

Their paper also supplies the design justification for this work's choice of
signature scheme. On the Renesas part, FALCON's verification operation costs
49.14 milliseconds against 3,324.37 milliseconds to sign — a ratio of roughly
sixty-eight to one — whereas CRYSTALS-Dilithium's sign and verify operations
sit within a factor of three of each other. A vehicle verifies every
neighbour's beacon and signs only its own, so at ten neighbours the workload is
approximately ten verifications per signature, and a scheme with a cheap verify
is the correct shape for it.

## 2.6 Synthesis: what is comparable, and what is not

Table 2.3 states the position of every reference work explicitly. It is
reproduced in the generated evidence pack as Table T14 and is the table to
consult before drawing any comparison.

**Table 2.3 — Comparability of each reference work with this one.**

| Work | Tier | Dataset | Task | Comparable on |
|---|---|---|---|---|
| CaTch / VeReMi NextGen | Primary | NextGen | Misbehaviour detection | **Everything** — same data, same split, same attacks |
| Gurjar et al. (2025) | Primary | Extension | Federated misbehaviour classification | Design only; results are published as figures |
| Rathweg et al. (ETAS/VW) | Primary | n/a | Automotive PQC | Parameter sizes exactly; timings by class, never absolutely |
| FL-TP (Wang & Yan) | Secondary | Original VeReMi | Trajectory prediction | The experimental protocol only |
| Roy et al. (2025) | Secondary | Original VeReMi | Binary detection | Our Stage 1 gate only |
| VeMisNet (2025) | Secondary | Extension | Twenty-class classification | Context only; inference latency |

The capability matrix in Table 2.4 makes the positioning claim of this work
concrete. Every novelty asserted in Chapter 1 is a claim about a *combination
of columns* that no existing row satisfies, rather than a claim to outperform
any single work.

**Table 2.4 — Capability matrix across the reference set.**

| Work | Misbehaviour detection | Federated | Adversarial FL | Byzantine-robust aggregation | Post-quantum crypto | Runs as a deployed system |
|---|---|---|---|---|---|---|
| CaTch / VeReMi NextGen | Yes | No | No | No | No | Offline detector |
| Gurjar et al. | Yes | Yes | **No** | **No** | No | Simulation |
| FL-TP | Trajectory prediction | Yes | Yes | Yes | No | Simulation |
| Rathweg et al. | No | No | No | No | Yes | Benchmark on ECUs |
| Roy et al. | Binary only | No | No | No | No | Offline |
| VeMisNet | Yes | No | No | No | No | Offline |
| **This work** | **Yes** | **Yes** | **Yes** | **Yes** | **Yes** | **Docker containers over Redis** |

---

# 3. Methodology

## 3.1 The dataset

### 3.1.1 Source and provenance

All training and all runtime message content derive from **VeReMi NextGen**
(Hermann, Remmers, Eisermann, Erb and Kargl, IEEE VNC 2026, DOI
10.18725/OPARU-60763). It is a secondary dataset: it was generated by its
authors using a coupled network and traffic simulator and released publicly. No
data was collected by this project. The release comprises four scenarios,
formed by crossing two road geometries with two traffic densities: `urban_2`
and `urban_7` (an urban grid at 2 AM and 7 AM respectively) and `highway_2` and
`highway_7` (a highway segment at the same two times). The 2 AM scenarios are
sparse and the 7 AM scenarios congested.

The release was flattened into columnar Parquet files organised as
`dataset/flat/<scenario>/<split>/*.parquet`, occupying approximately fifteen
gigabytes. The flattening preserves one row per *received* message, so a single
transmitted message appears once for every vehicle that received it. This
property is innocuous when the data is used for supervised training, where each
row is an independent labelled observation, but it caused a significant defect
when the same files were used to select senders for runtime replay. That defect
and its consequences are described in Section 4.12.2.

### 3.1.2 Label space and its four distinct counts

The dataset labels each message as benign or as one of fifteen attacks. Four
different counts derive from this and are routinely conflated, so they are
fixed here and used consistently throughout.

**Table 3.1 — The four class counts. These are not interchangeable: a
"sixteen-way accuracy" and a "fourteen-way macro F1" are different metrics on
the same system.**

| Symbol | Value | Meaning |
|---|---|---|
| `N_CLASSES` | 16 | Benign plus fifteen attacks — the full label space |
| `N_ATTACK_CLASSES` | 15 | Attacks only |
| `N_STAGE2_CLASSES` | 14 | Windowable attacks the subtype classifier can name |
| `N_FAMILIES` | 5 | Behavioural families the fifteen attacks group into — a reporting layer, never a model output |

The gap between fifteen and fourteen is `trafficCongestionSybil`, excluded from
the subtype classifier for a structural reason developed in Section 3.6.3. The
five behavioural families are `PositionFalsification`, `SpeedFalsification`,
`HeadingFalsification`, `ReplayTiming` and `DoS_Sybil`. This grouping is
**ours**, constructed from what each attack falsifies, and is used only for
reporting. It is never a model output, and — a point returned to in
Section 4.4 — it must never be presented as equivalent to FL-TP's five attack
classes, which are five position-falsification subtypes and collapse into a
single family under this map.

The fifteen attacks and their family assignment are listed in Table 3.2.

**Table 3.2 — The fifteen attacks, their behavioural family, and their support
in the held-out Test split.**

| Attack | Family | Test support |
|---|---|---|
| `constantPositionOffset` | PositionFalsification | 7,865 |
| `randomPositionOffset` | PositionFalsification | 7,891 |
| `positionMirroring` | PositionFalsification | 8,046 |
| `constantSpeedOffset` | SpeedFalsification | 7,675 |
| `randomSpeedOffset` | SpeedFalsification | 8,541 |
| `zeroSpeedReport` | SpeedFalsification | 6,217 |
| `suddenStop` | SpeedFalsification | 4,556 |
| `suddenConstantSpeed` | SpeedFalsification | 1,113 |
| `feignedBraking` | SpeedFalsification | 2,459 |
| `accelerationMultiplication` | SpeedFalsification | 3,021 |
| `reversedHeading` | HeadingFalsification | 6,121 |
| `dataReplay` | ReplayTiming | 7,850 |
| `timeDelayAttack` | ReplayTiming | 7,894 |
| `dosAttack` | DoS_Sybil | 20,859 |
| `trafficCongestionSybil` | DoS_Sybil | 8,000 |
| *(Benign)* | Benign | 578,792 |

### 3.1.3 Splits

The dataset ships with train, validation and test splits. Their sizes and class
balance, read from the shipped model artifact, are given in Table 3.3.

**Table 3.3 — Split sizes and malicious rate, as recorded in the shipped
Stage 1 metrics artifact [M].**

| Split | Messages | Malicious rate |
|---|---|---|
| Train | 4,496,798 | 0.1925 |
| Validation | 4,152,505 | 0.1807 |
| Test | 4,600,344 | 0.1779 |

Every offline figure in Chapter 4 is computed on the **Test** split, which the
model saw neither during training nor during threshold calibration. Every
runtime experiment also replays from Test. This is not a formality: replaying
from the training split would demonstrate detection on memorised data. It is
enforced as a default in the configuration registry with a comment stating the
reason, precisely because it is the kind of setting that is easy to change for
a quick experiment and then forget.

### 3.1.4 What the migration to this dataset involved

The move to VeReMi NextGen was not a matter of changing a file path. The
release is approximately thirty-six gigabytes across the four scenarios, each
comprising a baseline capture with no attacks plus fifteen attack subsets, with
predefined, geographically separated train, validation and test splits in
roughly a 50/10/40 ratio. Four structural properties were discovered only by
downloading and inspecting the files directly, none of them documented, and
each required handling in the extract-transform-load stage.

**The two file kinds are not the same shape.** Baseline files carry no
`attacker` field at all — every message is implicitly benign — and encode every
numeric scalar as a JSON *string*. Attack-subset files carry a per-message
`attacker` flag as ground truth and encode the same scalars as native JSON
numbers. This is a genuine type inconsistency between two halves of one
release, and an ETL that assumes a uniform schema silently produces string
comparisons on numeric fields.

**Labels must be derived, never read.** Only about twenty percent of messages
inside an attack subset are actually attacker-originated: a directly counted
sample of `timeDelayAttack` gave 19,857 of 99,937, or 19.9 percent. This
follows from the generator's documented twenty-percent attacker-vehicle density
combined with each attack's own conditional-labelling thresholds. The
multi-class label is therefore a function of the subset name *and* the
per-message flag, and is never available from a single field.

**Two fields have irregular representations.** The `pos` and `pos_noise` fields
are comma-joined `"x,y,z"` strings in both file kinds, requiring parsing rather
than direct use. And `distance_to_road_edge` exists only on the sender side and
only in attack-subset files — confirmed present in one hundred percent of a
sampled attack subset and absent from one hundred percent of the matched
baseline. Since that field is one of the twenty-five features (Table 3.4), its
absence from baseline captures had to be handled explicitly rather than
imputed silently.

**The archives are doubly nested.** Each top-level download contains one inner
archive per split, which in turn contains per-vehicle JSON files. This is
undocumented and was discovered by extraction.

None of these is a criticism of the dataset, which is the best available for
this task. They are recorded because an ETL that assumes otherwise produces a
model trained on subtly wrong inputs, and because the same properties will
confront anyone repeating this work.

## 3.2 Exploratory data analysis

Three exploratory findings shaped the design materially. They are reported here
rather than in Chapter 4 because each changed the method rather than the
result.

### 3.2.1 Class imbalance

The malicious rate of roughly eighteen percent understates the imbalance,
because the fifteen attacks are not equally represented. In the Test split,
class support ranges from 1,113 messages for `suddenConstantSpeed` to 578,792
for benign traffic — a spread exceeding five hundred to one (Table 3.2).

Two consequences follow. First, a single flat multi-class classifier over this
distribution learns to predict the majority class; that is precisely what
happened to this project's first model, described in Section 3.4.1. Second,
accuracy and weighted F1 are nearly meaningless as sole summary statistics
here, because both are dominated by benign traffic. Every result in Chapter 4
therefore reports macro F1 alongside weighted F1, and Section 4.2.3 shows
graphically why the two disagree.

### 3.2.2 Inter-message timing is a metronome

The interval between consecutive messages from the same sender was measured
across all four scenarios on the Test split. Pooled over 260,276 observations,
the median interval is 1.0000020 seconds and **99.56 percent** of intervals
fall within the band from 0.8 to 1.25 seconds. Per scenario the concentration
ranges from 98.5 percent (`highway_2`) to 99.9 percent (`urban_7`).

This is a fixed one-second beacon interval, corresponding to `T_GenCamMax` —
the *slowest* interval the ETSI standard permits. A real vehicle varies its
beacon rate between one hundred and one thousand milliseconds according to its
own dynamics. The dataset therefore contains no timing variability of the kind
a real channel produces, and any feature derived from inter-message timing
encodes the simulator's clock discipline rather than vehicle behaviour. Three
of the twenty-five numeric features are derived from this quantity. The
consequence is developed in Section 4.11.2 and is the confirmed cause of this
system's principal limitation.

### 3.2.3 Concurrent-sender geometry

Because runtime experiments place a fleet of vehicles on a map and have them
exchange messages, the fraction of concurrently active sender pairs within
plausible radio range determines whether the experiment measures detection at
all. This was measured per scenario from the dataset's own delivered-message
geometry, which also yields an empirical communication range of approximately
**333 metres [M]**. In `highway_7`, 55.8 percent of concurrent sender pairs are
in range; in `urban_7`, only 19.1 percent.

An earlier configuration spread each fleet across all four scenarios
simultaneously, placing vehicles on maps two to three kilometres apart where
almost no pair is in mutual range. All runtime experiments in Chapter 4 are
pinned to `highway_7` for this reason, and runs made before the pinning are not
comparable with runs made after it.

## 3.3 Preprocessing and feature engineering

### 3.3.1 Tooling

Preprocessing and training were performed in Python 3.12. The batch feature
pipeline uses **pandas** for tabular manipulation and **PyArrow** for Parquet
access; Stage 1 uses **LightGBM** (≥ 4.0); Stage 2 uses **PyTorch** (CPU
build); scaling and the auxiliary Sybil classifier use **scikit-learn** 1.6.1.
The runtime containers use the same LightGBM and PyTorch versions, plus
**redis-py** for messaging and **Flower** (≥ 1.9) for federation. Cryptography
uses **pqcrypto** 0.3.4 for ML-KEM and FALCON, **cryptography** (≥ 44.0.2) for
ECDSA, ECDH, AES-GCM and HKDF, and **PyNaCl** (≥ 1.6.2) for
XChaCha20-Poly1305.

The choice of `pqcrypto` over `liboqs-python` is a constraint rather than a
preference. The `liboqs-python` wheel ships bindings only; importing it
triggers a first-run clone and CMake build of the underlying C library, and no
build toolchain was available in the implementation environment. The `pqcrypto`
package ships prebuilt PQClean wheels of the same reference implementations,
with the same parameter sets and therefore the same key and signature sizes —
verified in Section 4.10.1.

### 3.3.2 The feature contract

Each message is reduced to **twenty-seven engineered features**: twenty-five
numeric and two categorical. Table 3.4 groups them.

**Table 3.4 — The twenty-seven-feature contract.**

| Group | Count | Features |
|---|---|---|
| Sender kinematics | 7 | `sender_pos_x`, `sender_pos_y`, `sender_pos_z`, `sender_spd`, `sender_acl`, `sender_hed`, `sender_distance_to_road_edge` |
| Receiver kinematics | 3 | `receiver_spd`, `receiver_acl`, `receiver_hed` |
| Timing | 1 | `dt_sender` |
| Physics consistency | 4 | `pos_consistency_error`, `spd_consistency_error`, `heading_consistency_error`, `pos_delta_mag` |
| Rolling statistics | 10 | Rolling mean and standard deviation over the sender's recent history for speed, acceleration, heading, position-delta magnitude and inter-message interval |
| Categorical | 2 | `sender_drivers_profile`, `receiver_drivers_profile` |

The physics-consistency features are the analytical core of the detector. Each
compares what a sender *claims* now against what its own previous claim implies
it should be, under a constant-velocity assumption over the observed interval.
With **p** the reported position, **v** the reported velocity and Δt the
elapsed interval,

&nbsp;&nbsp;&nbsp;&nbsp;pos_consistency_error = ‖ **p**(t) − ( **p**(t−1) + **v**(t−1)·Δt ) ‖ &nbsp;&nbsp;&nbsp;&nbsp;(3.1)

with the speed and heading analogues defined equivalently over their respective
quantities, and

&nbsp;&nbsp;&nbsp;&nbsp;pos_delta_mag = ‖ **p**(t) − **p**(t−1) ‖ &nbsp;&nbsp;&nbsp;&nbsp;(3.2)

A vehicle reporting honestly produces a small residual in (3.1), bounded by its
own manoeuvring; a vehicle falsifying position produces a large one. This
family carries the largest single share of the detector's decision, quantified
in Section 4.11.1.

Six features computed by an earlier version of the contract are **deliberately
excluded** from the deployed model: `receiver_pos_x`, `receiver_pos_y`,
`receiver_pos_z`, `relative_distance`, `relative_speed_diff` and
`relative_heading_diff`. All six depend on the *pairing* of a specific sender
with a specific receiver. Their removal was a controlled test of a hypothesis
about the runtime false-positive rate (H4), reported and refuted in
Section 4.11.1; they remained removed because the test showed they were not
earning their place. The streaming engine still computes them for diagnostics
and filters them out before inference.

The feature list is a **frozen contract**. It is defined exactly once, in a
shared constants module, and both the vehicle container and the federated
server cross-check the active list against the column list stored inside the
shipped artifact at start-up. Changing the feature set is a retrain, a new
artifact and an image rebuild — not a configuration change — and an environment
variable that once allowed the set to be switched at runtime was deleted for
this reason.

### 3.3.3 Batch and streaming parity

The features above are computed twice by two independent implementations: a
batch engine over Parquet during training, and a streaming engine inside the
vehicle container that maintains per-sender state and computes each feature
incrementally as messages arrive. Any divergence would mean the deployed model
receives inputs distributed differently from those it was trained on — a
failure mode that produces plausible but wrong results and is invisible without
a specific test.

The two engines are therefore compared directly. A parity test replays **77,906
real messages** through both and asserts field-level equality across all
twenty-seven features. It reports **zero mismatches**.

### 3.3.4 Categorical encoding, and a subtle trap

The two categorical features are integer-encoded, and the two stages **do not
share an encoding**. Stage 1's follows pandas' alphabetical category ordering,
produced when the training frame was constructed; Stage 2's follows the order
in which categories are declared in the shared constants module. Both mappings
are stored side by side, with the Stage 1 mapping explicitly named for its
origin.

This is worth stating because the failure it prevents is silent. Applying the
wrong mapping raises no error; it shifts Stage 1's output probability by up to
**0.95** on affected rows, which is more than enough to invert a verdict while
leaving the system apparently healthy. It was verified empirically before being
fixed in place.

## 3.4 System architecture

### 3.4.1 The first system, and the evidence that ended it

The project's first detector was a **single-stage CNN + GRU + Attention
network** implemented in Keras, trained to classify twenty attack classes
directly, on a **synthetically generated, class-balanced dataset**
(`balanced_veremi_dataset.csv`) produced by a purpose-built generator rather
than by a traffic simulator. A full hundred-epoch training run on that
configuration produced the results in Table 3.5.

**Table 3.5 — The first system's measured failure [M]. The binary row is the
one that makes the multi-class row so damaging.**

| Metric | Result |
|---|---|
| Binary (benign versus malicious) accuracy, precision, recall, F1 | **100%** |
| Twenty-way exact attack-type accuracy | **10.5%** |
| Random-chance floor for twenty classes | 5% |
| Attack classes at exactly 0.000 precision, recall and F1 | **16 of 19** |
| Training loss, parked from early epochs | ≈ 2.80 ( ≈ ln 20 ) |

The diagnosis is contained in the last two rows. A cross-entropy loss of
ln(20) is the value obtained by predicting a uniform distribution over twenty
classes, and the loss reached it early and stayed there while the learning-rate
schedule bottomed out. Every top confused-pair entry predicted a single
position-falsification class regardless of the true label. **The model had
learned exactly one decision — benign or not — and defaulted to one guess for
everything else.** Its perfect binary score was therefore not a partial success
but the mechanism of the failure: benign traffic dominated, the binary decision
was trivially learnable, and the model was never pressured to learn anything
further.

The network's own permutation-importance ablation flagged the same problem
independently: removing the inter-message timing feature changed accuracy by
approximately zero, meaning the model was not using the timing signal that
feature had been added to supply.

**A diagnostic was then run to separate two candidate causes.** A classical
Random Forest was trained on the malicious-only nineteen-class subset, using
the same scaled and windowed features flattened, on a four-hundred-thousand-row
sample. It achieved **13.8 percent nineteen-way accuracy against a 5.3 percent
chance floor, with zero of nineteen classes at exactly 0.000 F1**. The result
is deliberately reported as a mixed signal. The Random Forest extracted more
real separability than the deep model — implicating training dynamics and
architecture — but its own ceiling of 13.8 percent is itself very low,
implicating the feature representation as well. Neither cause could be
eliminated.

**A third cause was then found in the data construction itself.** The training
set contained approximately 113,000 benign receiver identities with roughly one
row each. Windowing pooled these by class before construction, so a "benign
window" was twenty *unrelated* synthetic rows concatenated rather than a real
trajectory. Two features were exactly constant for benign traffic as a direct
consequence — the inter-message interval at 0.500 with zero standard deviation,
and the leading position delta at 0.0000 with zero standard deviation — because
most benign rows were the first message from their sender and therefore took
each feature's default fill value. This is one construction artefact producing
two independent symptoms.

With three live causes simultaneously — training dynamics, feature
representation, and a data-construction artefact, each capable of producing the
observed collapse — the decision was taken to stop debugging the synthetic
dataset and its generator, and to move to an externally generated,
peer-reviewed dataset instead. **The earlier generator work is not wasted: it
is the evidence base that justified the migration.** But no further debugging
of the synthetic corpus was attempted.

Three architectural consequences follow, and the current system rests on all
three.

**Detection and naming were separated.** One model attempting both on a heavily
imbalanced twenty-way problem learns only the easy half. The two-stage cascade
exists specifically so that the naming stage is trained on a distribution in
which it cannot coast on benign accuracy.

**The dataset was replaced** with VeReMi NextGen (Section 3.1), removing the
synthetic generator and the balanced corpus from the training path entirely.

**TensorFlow was removed** in favour of LightGBM and PyTorch. No Keras code
remains in any runtime file.

### 3.4.2 Choosing the replacement architecture

Four candidate designs were evaluated against the new dataset before the
current one was adopted: retaining CNN + GRU + Attention, or a two-stage
gradient-boosted gate followed by a GRU, a temporal convolutional network, or a
graph neural network. "Hybrid" here denotes **two-stage stacking**, not
architectural fusion.

**Gradient-boosted trees were chosen for the gate** because the attack
generator's own documentation specifies each attack's injected parameter
ranges — a constant position offset of twenty to seventy metres, for example —
which makes hand-engineered physics-consistency features (equation 3.1)
directly targetable, and tree ensembles are well suited to thresholded
decisions over such features.

**A temporal convolutional network was chosen over a GRU for the second
stage**, for two reasons. Of the fifteen attack types, nine are single-message
parameter deviations that the gate alone separates well —
`constantPositionOffset`, `randomPositionOffset`, `constantSpeedOffset`,
`randomSpeedOffset`, `zeroSpeedReport`, `reversedHeading`, `feignedBraking`,
`accelerationMultiplication` and `positionMirroring`. The remaining four with
genuinely sequential structure — `timeDelayAttack`, `dosAttack`, `suddenStop`
and `suddenConstantSpeed` — require a model that sees several messages in
sequence. Dilated causal convolutions provide that receptive field while
training more stably and faster than recurrence, which mattered directly given
that the architecture being replaced had failed through training instability.

**A graph neural network was considered and not adopted.** Only two of the
fifteen attacks are inherently relational —`trafficCongestionSybil` and
`dataReplay`, which involve cross-vehicle structure such as phantom identities
— and the implementation cost of per-timestep graph construction and batching
was judged high relative to that payoff. It remains the natural extension for
those two classes specifically, and Section 5.3 notes it as such. It is worth
recording that the one attack this decision left unaddressed,
`trafficCongestionSybil`, is precisely the one that later required a separate
non-windowed relational classifier (Section 3.6.3) and that produces the
consequence-layer limitation of Section 4.9.4. The decision was defensible on
cost and remains the clearest identified gap in the architecture.

**The target set in advance** was near-perfect binary accuracy — already
trivially achieved on the weaker dataset — and **at least fifty percent on
fifteen-way subtype classification**, judged a reasonable bar given that nine
of the fifteen classes have documented, directly engineerable signatures. The
delivered system reaches a fourteen-way Stage 2 macro F1 of 0.8967 and a
sixteen-way combined macro F1 of 0.7782 (Table 4.2), so the bar was cleared by
a substantial margin at both stages.

### 3.4.3 Deployment topology

The system deploys as Docker containers communicating over Redis
publish-subscribe. A **single image** is built for vehicles; the role — benign
or attacker — is selected by an environment variable, and the vehicle
identifier is derived at runtime from the container index. Redis was chosen
over raw sockets because vehicle-to-vehicle communication is many-to-many: with
publish-subscribe, adding a vehicle requires no connection management anywhere
else, whereas a mesh of point-to-point sockets would require every container to
track every other.

Three logical channels carry traffic: the basic safety message broadcast, the
cryptographic mode signalling, and the alert and blacklist channel.

The architecture is shown in Figure 3.1. Its central claim, and the one prose
consistently under-states, is the division between what is central and what is
not.

![Figure 3.1](benchmark/results/fig19_architecture.png)

**Figure 3.1** — The deployed architecture. A single container image serves
both roles; Redis publish-subscribe carries all three channels; the federated
learning server is the only central element, and it touches Stage 2 weights
alone. There is no shared gateway and no central cryptographic manager.

**Table 3.6 — What is central and what is per-vehicle. Every entry on the
second row is a decision each vehicle makes alone.**

| Scope | Components |
|---|---|
| **Central** | Stage 1, trained once and shipped frozen inside the image (read-only at runtime, never modified by federation); the federated server's Krum selection over Stage 2 weights |
| **Per vehicle** | Every detection verdict; every cryptographic mode escalation and its timeout; every blacklist entry; the local Stage 2 training that feeds federation |

A vehicle that detects an attack escalates its own cryptographic mode,
broadcasts that change so neighbours may follow, and times back out on its own
schedule. No component instructs it to do so and no component can prevent it.
This is a deliberate architectural constraint rather than an implementation
convenience: a shared gateway making these decisions would be a single point of
failure for the safety property the system exists to protect, and would
additionally be a target whose compromise would disable detection fleet-wide.

### 3.4.4 The receive pipeline

Figure 3.2 traces a single inbound message from arrival to consequence and
annotates each stage with the quantities developed in Chapter 4.

![Figure 3.2](benchmark/results/fig20_pipeline.png)

**Figure 3.2** — The receive path. An inbound message is verified and
decrypted, converted to twenty-seven streaming features, passed through the
Stage 1 gate and — if flagged — through the Stage 2 subtype classifier over a
fifteen-message window. Annotations are measured: 85.2 percent of all errors
occur at the Stage 1 gate against 5.2 percent at Stage 2 naming.

The pipeline in sequence is as follows. The message is received from Redis and
its signature verified against the sender's identity key; the payload is
decrypted, and the sender identity is bound to the **signing key** rather than
to the claimed identifier, so that a blacklisted vehicle cannot evade the
blacklist by changing the name it reports. The streaming feature engine updates
that sender's rolling state and emits the twenty-seven-feature vector. Stage 1
scores the vector and compares it against the operating threshold. If the
message is benign it is dropped and no further work is done — this is the common
path and it is deliberately cheap. If it is flagged, the feature vector is
appended to that sender's window; once the window holds fifteen messages,
Stage 2 produces a subtype and a family. The verdict is logged with both and
passed to the consequence gate of Section 3.9.

Two branches on this diagram carry results rather than structure. The branch
from Stage 1 marked *Stage 1 misses* is the dominant error channel, quantified
in Section 4.2.2. The branch feeding the replay buffer is the federated
learning path: windows are stored **scaled**, in exactly the form inference
consumes, for reasons given in Section 4.12.3.

## 3.5 Stage 1: the binary gate

Stage 1 is a **LightGBM** gradient-boosted decision-tree ensemble performing
binary classification — benign against malicious — over the twenty-seven
features of a single message. It does not use the window; each message is
scored independently.

Training used the full four-scenario training split of 4,496,798 messages with
early stopping on validation. The selected model stopped at iteration **2,975**,
and training took approximately **4,549 seconds** of wall-clock time.

The decision threshold is calibrated on the *validation* split, not on test,
and the calibrated value of **0.9681** is stored inside the shipped metrics
artifact. This value must be stated precisely because the deployed runtime does
not use it. Every runtime experiment in Chapter 4 runs at a threshold of
**0.9950**, supplied through the configuration registry. The two are different
operating points on the same model, chosen for different purposes: the
calibrated point maximises F1 on the offline distribution, and the higher
runtime point trades recall for the precision a live alerting system needs.
**An offline F1 and a runtime detection rate reported by this system are
therefore not two measurements of the same quantity**, and this distinction is
the single most common source of misreading in the project's own history.

Stage 1 is **frozen**. It is copied into the container image, opened read-only
and never modified by federation. The reason is structural rather than policy:
a gradient-boosted tree ensemble has no weight vector over which Krum or
FedProx are defined, so federating it would require exchanging trees, an
operation neither aggregation rule supports. The deployment artifact is the
native LightGBM text format rather than a pickled object, because a pickle is
brittle across library versions in a way that would fail at container start-up
on an upgraded base image.

## 3.6 Stage 2: the subtype classifier

### 3.6.1 Architecture

Stage 2 is a **temporal convolutional network** implemented in PyTorch. It
consumes a window of the last fifteen messages from one sender — a 15 × 25
matrix of scaled numeric features, with the two categorical features embedded —
and produces a probability distribution over fourteen attack subtypes. Dilated
causal convolutions give each output position a receptive field spanning the
whole window without recurrence, which matters because inference runs under a
one-core CPU budget inside each vehicle container.

Stage 2 sees only traffic Stage 1 has already flagged. This is what makes the
cascade tractable: the naming model is trained and evaluated on a distribution
in which attacks are common rather than eighteen percent of traffic, and the
expensive model runs on a small fraction of messages.

### 3.6.2 Window semantics

A window is per sender and is filled only with flagged messages. If a sender's
window is not yet full, no subtype is emitted and the verdict is recorded as
`unknown` with the Stage 1 flag intact. This is a correct outcome rather than a
failure, and Section 3.6.3 describes the attack for which it is the *only*
possible outcome.

The window size of fifteen was fixed early and has not been varied. It is
stated here as a design parameter that was not swept — a limitation of the
study rather than a defended choice.

### 3.6.3 The unwindowable attack

`trafficCongestionSybil` is excluded from Stage 2 entirely, for a structural
reason. In this attack the adversary fabricates a large number of phantom
identities, each transmitting approximately one message — measured across the
available pool of 44,408 phantoms, the mean is **1.02 messages per identity**.
A window keyed on sender identity can therefore never fill, however long
observation continues, because each identity vanishes after its single message.

This is handled differently in two contexts, and conflating them has produced a
published error in this project's history. **Offline**, where the full message
set is available, a separate non-windowed classifier operating on relational
features across identities names the attack; it is included in the sixteen-way
combined evaluation, which is why that evaluation is sixteen-way and not
fifteen. **At runtime** no such classifier runs, and the correct verdict for a
Sybil phantom is a Stage 1 flag with the subtype recorded as `unknown`.
Section 4.9.4 reports the runtime measurement confirming this behaviour occurs
as designed.

## 3.7 Federated learning

### 3.7.1 What is federated, and why only that

Only Stage 2 is federated. Each vehicle trains the subtype classifier on its
own replay buffer of recent windows and submits the resulting `state_dict` to a
Flower server; the server selects one client's parameters and redistributes
them. Stage 1 is frozen for the reason given in Section 3.5.

### 3.7.2 Krum

The server aggregates using **Krum**, the Byzantine-robust selection rule.
Given *n* submitted parameter vectors *w₁ … wₙ* and an assumed number of
Byzantine clients *f*, Krum computes for each client the sum of distances to
its *k* nearest neighbours, where

&nbsp;&nbsp;&nbsp;&nbsp;*k* = *n* − *f* − 2 &nbsp;&nbsp;&nbsp;&nbsp;(3.3)

and the score of client *i* is

&nbsp;&nbsp;&nbsp;&nbsp;*s*(*i*) = Σ<sub>*j* ∈ N<sub>k</sub>(*i*)</sub> ‖ *wᵢ* − *wⱼ* ‖ &nbsp;&nbsp;&nbsp;&nbsp;(3.4)

with N<sub>k</sub>(*i*) the set of *k* clients closest to *i*. The selected
update is

&nbsp;&nbsp;&nbsp;&nbsp;*w\** = *w*<sub>argmin<sub>i</sub> *s*(*i*)</sub> &nbsp;&nbsp;&nbsp;&nbsp;(3.5)

This implementation uses **unsquared** L2 distance in (3.4), a detail that
matters for the analysis in Section 4.9.1: it makes a poisoner's score scale
approximately linearly in the magnitude of its perturbation, which is what
makes the detection-margin curve interpretable and, incidentally, what allows
that curve to validate the measuring instrument.

Krum's robustness guarantee holds only when

&nbsp;&nbsp;&nbsp;&nbsp;*f* < ( *n* − 2 ) / 2 &nbsp;&nbsp;&nbsp;&nbsp;(3.6)

and a round can be scored at all only when the participating client count
exceeds the floor

&nbsp;&nbsp;&nbsp;&nbsp;*n* > *f* + 2, with the server enforcing *n* ≥ max( MIN_AVAIL, MIN_FIT, *f* + 3 ) &nbsp;&nbsp;&nbsp;&nbsp;(3.7)

A further structural limit follows from (3.3): at *n* = *f* + 3 we have *k* = 1,
and the two mutually-closest clients necessarily receive equal scores, so no
unique winner exists. Unambiguous selection therefore requires

&nbsp;&nbsp;&nbsp;&nbsp;*n* ≥ *f* + 4 &nbsp;&nbsp;&nbsp;&nbsp;(3.8)

These are properties of the algorithm rather than results, but they determine
which experimental configurations are runnable at all, and they are reported
alongside every federated result in Chapter 4.

### 3.7.3 Duplicate collapse

Krum selects the vector at the centre of the tightest cluster. It follows
immediately that *m* clients submitting **identical** vectors sit at pairwise
distance zero, form the tightest cluster obtainable, and win by construction.
This is the federated analogue of a Sybil attack, and it does not require the
poisoned update to be close to the honest one in any meaningful sense.

The server therefore groups byte-identical submissions before scoring and
treats each group as a single vote. Grouping is on **exact bytes**, computed
via a hash of the serialised parameters, and never on a distance threshold: two
clients that trained independently and happened to land close together are
genuinely different clients and must both vote. Section 4.9.3 reports what
happens when this mechanism is exercised, and what happens when it is disabled.

### 3.7.4 FedProx

FedProx is applied on the client side, adding a proximal term to the local
objective that penalises drift from the global parameters:

&nbsp;&nbsp;&nbsp;&nbsp;min<sub>*w*</sub> [ *F<sub>k</sub>*(*w*) + (μ/2)‖ *w* − *w<sup>t</sup>* ‖² ] &nbsp;&nbsp;&nbsp;&nbsp;(3.9)

where *F<sub>k</sub>* is client *k*'s local loss, *w<sup>t</sup>* the current
global parameters and μ the proximal coefficient. This stabilises training
under the statistical heterogeneity inherent to per-vehicle clients, which
observe different traffic on different parts of the map.

## 3.8 Cryptographic design

### 3.8.1 Two modes, both hybrid

Each vehicle operates in one of two cryptographic modes, summarised in
Table 3.7. Both are **hybrid**: each performs a classical elliptic-curve
Diffie–Hellman exchange *and* a post-quantum key encapsulation, deriving the
session key from both. Classical cryptography is therefore not a fallback in
this design, and there is no configuration in which the system runs without
post-quantum protection.

**Table 3.7 — The two cryptographic modes.**

| | MODE_NORMAL (steady state, ~99% of runtime) | MODE_SECURE (transient, 20–40 s per incident) |
|---|---|---|
| Per-message signature | ECDSA P-256 | **FALCON-1024** |
| Payload cipher | AES-256-GCM | XChaCha20-Poly1305 |
| Key agreement (per message) | ECDH P-256 + ML-KEM-768 | ECDH P-256 + **ML-KEM-1024** |
| Message cadence | 0.1 s (10 Hz) | 0.5 s (2 Hz), by design |

The session key is derived as

&nbsp;&nbsp;&nbsp;&nbsp;*K* = HKDF( *ss*<sub>ECDH</sub> ‖ *ss*<sub>KEM</sub>, salt, info ) &nbsp;&nbsp;&nbsp;&nbsp;(3.10)

so that an adversary must break **both** the elliptic-curve and the lattice
problem to recover it.

Continuously in both modes, each vehicle publishes a **FALCON-512 epoch
beacon** every ten to fifteen seconds, endorsing its current ECDSA and
FALCON-1024 public keys. This bounds the exposure of a compromised per-message
key to a single epoch.

### 3.8.2 Where each cost is paid

The placement of cryptographic cost was read from the implementation rather
than assumed from the design, and the two differed. Table 3.8 records the
verified placement.

**Table 3.8 — Verified cost placement. The second row is the one that changed
after inspection.**

| Operation | Frequency |
|---|---|
| Signature key generation | Once per process at boot, then rotated every three to four epoch beacons (30–60 s) |
| ECDH + KEM agreement | **Per message**, both modes, both directions |
| Signature sign / verify | **Per message** |
| AEAD encrypt / decrypt | **Per message** |
| FALCON-512 epoch beacon | Once per epoch (10–15 s) — the only remaining per-epoch work |

An earlier design cached the key encapsulation per epoch. That caching was
removed to obtain per-message forward secrecy, which moved encapsulation from
once per ten seconds to once per message. Continuing to charge it at the epoch
rate would have understated the sender's cost by roughly **fifty times** at a
ten-hertz cadence. This is the specific reason the cost model is derived from
the code rather than from the architecture document.

### 3.8.3 Escalation semantics

`MODE_SECURE` is entered by a vehicle on its own detection, is broadcast, and
expires on a timeout. It also **throttles the message cadence to two hertz by
design**, because the more expensive signature cannot be sustained at ten hertz
on the target hardware class. This throttle is part of the design and therefore
part of the cost model; Section 4.10.4 shows what happens to the feasibility
conclusion when it is ignored.

### 3.8.4 How the cryptographic design reached its current form

The cryptographic layer passed through three earlier states, and two of them
would have been misleading to report as post-quantum protection. The sequence
is recorded because the intermediate states are the ones a reader is most
likely to encounter in older material from this project, and because the second
of them is a genuine cryptographic weakness rather than merely an incomplete
implementation.

**State one: a pass-through stub.** In the first working system,
`crypto_switch.py` performed no cryptography at all. `sign_and_encrypt` and
`verify_and_decrypt` were pure pass-throughs that tagged the message dictionary
with a mode label; key generation raised `NotImplementedError`; and the mode
was hard-coded to normal. Messages were tagged as though protected and were not
protected. Any measurement of "crypto-agility" taken in this state describes a
labelling scheme.

**State two: real cryptography, but classical in the common case.** The first
implementation with real primitives introduced wholesale mode switching —
ECDSA with ECDH and AES-256-GCM in the normal mode, FALCON-512 with Kyber-768
and XChaCha20-Poly1305 in the secure mode. This is a working crypto-agility
mechanism and it was measured as such. **But `MODE_NORMAL` derived its session
key from a pure classical ECDH exchange**, and `MODE_NORMAL` is approximately
ninety-nine percent of runtime. The entire steady-state traffic of the system
was therefore protected by elliptic-curve cryptography alone.

This matters more than an ordinary incomplete feature, because of the
**harvest-now, decrypt-later** threat model that motivates post-quantum
migration in the first place. An adversary who records traffic today and waits
for a cryptographically relevant quantum computer recovers the session keys of
every normal-mode message ever sent. A system that reaches for post-quantum
primitives only after detecting an attack has already lost the traffic it sent
before the attack, which is nearly all of it. **A design of this shape should
not be described as post-quantum**, and this report does not describe the
current design that way on the strength of its secure mode alone.

The same state also shipped the federated learning channel **entirely
unencrypted**: Flower's gRPC transport ran insecure, and no reference to the
cryptographic module existed anywhere in the server code. Model updates —
which encode the training data they were derived from — crossed the network in
the clear.

**State three: hybrid everywhere, with an identity anchor.** The current design
(Section 3.8.1) closes both gaps. Every message in **both** modes derives its
key from ECDH *and* a lattice key encapsulation combined through HKDF,
equation (3.10), so the harvest-now-decrypt-later exposure is removed from the
steady state rather than from the exceptional case. The measured cost of that
change is small: the key encapsulation is a fraction of a millisecond
(Table 4.29) against a signature that dominates by two orders of magnitude,
which is why Section 4.10.3 reports that the post-quantum key exchange is not
the expensive part of post-quantum vehicle-to-vehicle communication.

The same revision introduced the **FALCON-512 epoch beacon**. Its purpose is
specific and is worth stating precisely, because it is easy to mistake for
redundancy. Per-message signing remains fast ECDSA, which a sufficiently
capable quantum adversary can forge. The beacon signs a statement endorsing the
vehicle's *current* signing keys for that epoch, using a scheme that same
adversary cannot forge. A forgery therefore requires not only breaking the
per-message signature but also producing a fresh post-quantum endorsement,
which bounds the exposure of a broken classical signature to a single epoch of
ten to fifteen seconds rather than leaving it unbounded. Real-time message
integrity does not need to be quantum-safe today; it needs to be quantum-safe
by the time real-time quantum forgery is feasible, and the beacon is what
carries that property.

Application-layer encryption of the federated channel was added at the same
time, using a dedicated key pair separate from the broadcast keys, because the
federated channel is one-sender-to-one-receiver rather than broadcast and
reusing the broadcast material would have conflated two different security
requirements.

**One later reversal is worth recording.** The hybrid revision moved key
refresh from per-message to per-epoch, to amortise the encapsulation cost. That
caching was subsequently removed from the message path to obtain **per-message
forward secrecy**, returning encapsulation to once per message. The cost model
was updated with it — this is the change described in Section 3.8.2 that
understated the sender's cost by approximately fifty times until corrected. The
security gain is concrete: each derived key now encrypts exactly one message,
which makes AES-GCM nonce reuse structurally impossible rather than merely
improbable.

### 3.8.5 Security properties of the current design

The properties below were established by inspection and by targeted tests
rather than by assumption, and each is stated in the form in which it can be
defended.

**Table 3.9 — Cryptographic properties verified in the current design.**

| Property | Basis |
|---|---|
| Real primitives, never mocked | PQClean implementations via `pqcrypto`; exact parameter parity with the published reference (Table 4.28) |
| Genuinely hybrid in both modes | ECDH and the lattice KEM combined via HKDF, equation (3.10) |
| Encrypt-then-sign over everything transmitted | The signature covers ciphertext, nonce, ephemeral public key, KEM ciphertext and timestamp together, so components cannot be recombined across valid messages. Verified: tampering with the KEM ciphertext is rejected |
| Verify before decrypt | A forged message never reaches the AEAD |
| Fail-closed throughout | Every error path returns no result; no partial output and no plaintext on failure |
| HKDF domain separation per mode | Prevents cross-mode key confusion |
| Per-message keys | Each AEAD key encrypts exactly one message, so nonce-collision is structurally impossible |
| Identity returned as an atomic key pair | Rotation cannot split the pair mid-signature; verified across live rotations |
| Replay protection | Signed timestamp with a ±30 second acceptance window |
| Wire-format versioning | Explicit version field with loud rejection on skew, so a format change cannot fail silently across a mixed fleet |

## 3.9 The consequence gate

A single confident verdict causes no action. Three detections on the same
(receiver, sender) pair within a ten-second window are required before the
receiver blacklists the sender, raises an alert, or escalates its cryptographic
mode. Formally, an action fires for pair (*r*, *s*) at time *t* when

&nbsp;&nbsp;&nbsp;&nbsp;| { *v* ∈ *V<sub>r,s</sub>* : *t* − *W* ≤ time(*v*) ≤ *t* } | ≥ *D* &nbsp;&nbsp;&nbsp;&nbsp;(3.11)

with *V<sub>r,s</sub>* the verdicts receiver *r* has issued about sender *s*,
window *W* = 10 s and minimum detections *D* = 3.

Two properties of this gate must be stated together. It substantially improves
the precision of *actions*, quantified in Section 4.7.4. It does **not** reduce
the false-positive rate of *verdicts* at all: the same verdicts are produced,
and the gate decides only which of them become consequences. Reporting the
first without the second would misrepresent the mechanism.

## 3.10 Adversary model

The adversary is a set of real containers built from the same image as benign
vehicles, not an analytical model. It operates on three surfaces, shown in
Figure 3.3.

![Figure 3.3](benchmark/results/fig21_threat_model.png)

**Figure 3.3** — The adversary defined in one place: three attack surfaces,
what the adversary controls on each, what it cannot do, and the measured
outcome per surface. The federated-learning surface is the only one on which a
defence is defeated.

**On the message surface**, the adversary controls the content of its own basic
safety messages. It does not synthesise them: it replays real recorded attack
rows from the dataset, covering all fifteen attack types. Attacker penetration
was swept at twenty-five, fifty and seventy-five percent across fleets of ten
and twenty.

**On the federated-learning surface**, the adversary controls its own Stage 2
update. It performs label-flip poisoning, governed by two parameters. The
magnitude parameter *s* ∈ (0, 1] scales the attack by linear interpolation
between the honest global model and the fully poisoned update:

&nbsp;&nbsp;&nbsp;&nbsp;*w*<sub>out</sub> = *w*<sub>global</sub> + *s* · ( *w*<sub>poisoned</sub> − *w*<sub>global</sub> ) &nbsp;&nbsp;&nbsp;&nbsp;(3.12)

so that *s* = 1 is the full attack and small *s* is a stealthy one. The second
parameter determines whether multiple attackers **coordinate**: when a shared
seed is configured, all attacker containers seed their random number
generators, their data-loader ordering and PyTorch's global generator
identically, and therefore produce byte-identical updates.

An earlier design instead varied the *probability* that an attacker poisoned in
a given round. That axis was retired, and the reason is itself a finding
reported in Section 4.12.5: an attacker that declined to poison returned the
unmodified global model, so all abstaining attackers in a round were
byte-identical and the round was rejected as tied — an artefact of the harness
being measured as though it were Byzantine robustness.

**On the identity surface**, the adversary controls how many pseudonyms it
uses, drawing up to three hundred phantom identities from the available pool.
Each phantom transmits approximately one message.

**What the adversary cannot do** bounds every claim in Chapter 4. It cannot
forge another vehicle's signature, because identity keys are generated
per-process and never shared. It cannot read the federated learning channel,
which is encrypted at the application layer. It cannot modify the frozen
Stage 1 artifact. And, most importantly for the honesty of the Sybil result,
**provisioning is not modelled**: the phantom identities share one process, one
key pair and one Redis connection, so the experiment reproduces the
detection-side structure of a Sybil attack and not the problem of obtaining
many valid credentials from a certificate authority.

## 3.11 Experimental configuration and computational resources

### 3.11.1 Training

Model training was performed in a Kaggle notebook environment with GPU
acceleration available for the PyTorch stage. The Stage 1 LightGBM training run
over 4.5 million rows took approximately 4,549 seconds of wall-clock time and
selected iteration 2,975 under early stopping.

### 3.11.2 Runtime

All runtime experiments were executed on a single Linux host, `Harsha-3`,
running Linux 6.18 under WSL2 on x86-64 with Python 3.12.3. Each vehicle
container was constrained to **one CPU** via the Docker `cpus` quota.

That constraint requires a caveat that took considerable effort to discover.
`cpus: 1.0` is a **bandwidth** limit enforced by the kernel's completely fair
scheduler, not a CPU affinity mask. Inside the container, `os.cpu_count()` and
`sched_getaffinity` both continue to report the host's full core count, and
PyTorch sizes its thread pool from that figure. The resulting oversubscription
produced a catastrophic slowdown, reported in Section 4.12.6. A thread cap
derived from the cgroup quota was added to correct it.

**Table 3.10 — Runtime configuration common to every experiment reported in
Chapter 4. A cell run under different settings is a different experiment, not a
comparable row.**

| Setting | Value | Why it matters |
|---|---|---|
| Scenario | `highway_7` | 55.8% of concurrent sender pairs in range (Section 3.2.3) |
| Split | `Test` | The split the detector never trained on |
| Duration | 600 s per cell | Fixed, so cells are comparable |
| CPU | 1.0 per container | A bandwidth limit, not a core mask |
| Stage 1 threshold | **0.9950** | Not the artifact's calibrated 0.9681 |
| Channel model | Off | Its range component gates on the *claimed* position, so it would suppress position falsification |
| Attack classes | 4 pinned | A federated claim needs three or more (Section 4.12.5) |
| Poison magnitude | 1.0 unless swept | *s* = 1 reproduces every pre-magnitude-axis result exactly |

### 3.11.3 Configuration surface

Sixty-five runtime settings are declared exactly once, in a configuration
registry recording each setting's type, default, owning services and rationale.
A single `.env` file is the only file an operator edits; the Docker Compose file
is pass-through only, and no Dockerfile bakes in a tunable value. An automated
test asserts that the registry default, the Compose default and the Python
call-site default agree for every setting.

This apparatus exists because of twelve recorded instances of one failure: a
setting present in two places, where the wrong copy silently wins. Three of
those instances blocked an experiment outright. A thirteenth variant — the copy
that was *missing entirely* — is reported in Section 4.12.7.

## 3.12 Hypotheses

The experimental programme tested the following hypotheses. Each is stated with
the assumption it rests on, because several were refuted and the refutations
are among the more useful results.

**H1 — Separating detection from naming outperforms a single flat classifier on
a heavily imbalanced multi-class problem.** *Assumed:* that the failure of the
twenty-class model (Section 3.4.1) was structural rather than a matter of
hyper-parameter search.

**H2 — A learned detector at a single global operating point outperforms a
threshold-based plausibility detector whose thresholds are tuned per
scenario.** *Assumed:* that the comparison remains meaningful despite our task
being strictly harder, and that a conservative comparison is acceptable.

**H3 — Krum with duplicate collapse resists label-flip poisoning across
realistic penetration levels.** *Assumed:* that penetration and magnitude are
the relevant axes — an assumption that Section 4.9.3 shows to be incomplete.

**H4 — The runtime false-positive rate is caused by receiver-relative features
being out of distribution**, because the replay harness pairs senders with
receivers that were never paired in the original recording. *Refuted;
Section 4.11.1.*

**H5 — Absolute position features cause the false positives through
memorisation of map coordinates.** *Refuted; Section 4.11.1.*

**H6 — The false positives arise from a train-serve skew in the inter-message
timing features.** *Confirmed; Section 4.11.2.*

**H7 — Post-quantum cryptography is affordable within a vehicular message loop,
provided the expensive mode is transient and throttles its own cadence.**

---

# 4. Results and Discussion

Every offline figure in this chapter is computed on the held-out Test split at
Stage 1's calibrated threshold of 0.9681. Every runtime figure comes from Docker
containers over Redis at a threshold of 0.9950. The two are distinct operating
points on one model and are never mixed.

## 4.1 Offline detection: the headline

The deployed model, referred to throughout as **V1**, is a twenty-seven-feature
cascade. Its predecessor **V0** used thirty-three features and is retained for
the controlled comparison of Section 4.4. Table 4.1 gives the headline for
both.

**Table 4.1 — Offline performance on the held-out Test split at threshold
0.9681 [M]. Sixteen classes: benign plus fifteen attacks.**

| Metric | V0 (superseded) | **V1 (deployed)** | Change |
|---|---|---|---|
| Accuracy | 0.9564 | **0.9563** | −0.01 pp |
| Macro F1 | 0.7688 | **0.7782** | +0.93 pp |
| Weighted F1 | 0.9459 | **0.9458** | −0.01 pp |

The most important thing this table says is not the improvement. It is the
sixteen-point gap between macro F1 at 0.7782 and weighted F1 at 0.9458. That
gap is not noise, and it is not an artefact of averaging convention; it is two
classes failing outright, and Sections 4.2 and 4.3 identify them precisely.
Reporting only the weighted figure — as is common in this literature — would
present the system as substantially stronger than it is.

Table 4.2 decomposes the cascade. Each stage is evaluated on the input
distribution it actually receives.

**Table 4.2 — The cascade decomposed [M]. Stage 2 is evaluated on gated traffic
only; the combined row fails if either stage fails.**

| Stage | Accuracy | Macro F1 | Weighted F1 | What it decides |
|---|---|---|---|---|
| Stage 1 (LightGBM) | 0.9437 | — | F1 0.8192 | Benign versus malicious, two-way |
| Stage 2 (TCN) | 0.9219 | 0.8967 | 0.9214 | Which attack, fourteen-way, on gated traffic |
| **Combined** | **0.9563** | **0.7782** | **0.9458** | Sixteen-way |

The decomposition contains a result that shapes every recommendation in
Chapter 5: **Stage 2 in isolation is the strong stage.** Its macro F1 of 0.8967
is achieved with zero collapsed classes — every one of the fourteen subtypes it
is responsible for receives a non-trivial score. The combined macro F1 is far
lower because Stage 1's recall gates it. Naming is not the bottleneck in this
system; detection is.

Table 4.3 makes the ceiling explicit. It is Stage 1's confusion matrix on Test,
read directly from the shipped artifact.

**Table 4.3 — Stage 1 confusion on the Test split at the calibrated threshold
[M]. This is the hard ceiling on every downstream number.**

| | Predicted benign | Predicted malicious |
|---|---|---|
| **Actual benign** | 3,754,320 | 27,599 (false positives) |
| **Actual malicious** | **231,461 (missed)** | 586,964 |

**231,461 attack messages pass the gate unflagged.** Stage 2 never sees them,
so no improvement in naming accuracy can recover them. Every combined per-class
recall in Section 4.2 is bounded by this figure.

The train-to-test degradation is also worth recording honestly. Stage 1's
recall falls from 0.8190 on training data to 0.7172 on test, and its ROC AUC
from 0.9965 to 0.9283. The Test split is genuinely held out, and the Test
column is the only one quoted anywhere in this report.

The operating point itself is a choice rather than a given, and Figure 4.1
shows the trade-off it is chosen from.

![Figure 4.1](benchmark/results/fig3_threshold_operating_point.png)

**Figure 4.1** — Stage 1 separation between attacker and benign traffic on live
Docker traffic at threshold 0.995, and the precision-recall trade-off available
above that point. The overlap in the left panel is why raising the threshold
further yields diminishing returns.

## 4.2 Per-class results and error analysis

### 4.2.1 Per-class performance

Table 4.4 gives combined-pipeline precision, recall and F1 for all sixteen
classes, ordered by F1.

**Table 4.4 — Per-class combined results for the deployed model V1 [M]. A class
fails here if Stage 1 misses it or Stage 2 misnames it.**

| Class | Family | Support | Precision | Recall | F1 |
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

The column to read is recall, not precision. Precision is high nearly
everywhere — the system rarely calls something an attack that is not one — and
the failures are recall failures. Four classes require individual discussion.

**`timeDelayAttack` fails completely,** at F1 0.000. The attack consists of
replaying a genuine message after an artificial delay. Every field in the
message is internally consistent, because it *was* consistent when originally
transmitted; the only signal is the timing, and the timing signal is precisely
the one this dataset does not carry (Section 3.2.2). It is worth noting that
CaTch is near-blind to it as well, with a mean F1 of 0.068 across the four
scenarios. This is corroboration that the attack is hard on this data, not an
excuse.

**`positionMirroring` reaches only 0.172,** with recall 0.100. Its confusion is
analysed in Section 4.2.2 and it fails at Stage 1 rather than at Stage 2.

**`suddenConstantSpeed` reaches 0.576** with recall 0.468, and it is the class
that produces this project's most interesting naming behaviour: at runtime it
achieves 0.0 percent exact naming and 90.4 percent family-level naming
(Section 4.7.3). The model is confidently identifying *speed falsification* and
selecting the wrong sibling within that family.

**`trafficCongestionSybil` reaches 0.624** through the separate non-windowed
classifier described in Section 3.6.3. This figure exists only offline.

Six classes reach F1 at or above 0.95, and their combined support — dominated
by the 578,792 benign messages — is what raises weighted F1 to 0.9458 while
macro sits at 0.7782.

Figure 4.2 makes the relationship between class size and class performance
visible, and with it the reason the two averages disagree.

![Figure 4.2](benchmark/results/fig5_f1_vs_support.png)

**Figure 4.2** — Per-class F1 against class support on a logarithmic support
axis, with both averages drawn. The two failing classes are diamonds at the
bottom of the plot and are *large*, which is exactly why a support-weighted
average conceals them while a macro average does not.

### 4.2.2 Where the errors go

Table 4.5 splits every off-diagonal entry of the sixteen-way confusion matrix
by kind. This single table is the most decision-relevant result in the offline
evaluation.

**Table 4.5 — The error budget by kind, computed from the shipped confusion
matrix [M]. Total errors: 29,994 in 686,900 evaluated messages.**

| Kind of error | Count | Share of all errors |
|---|---|---|
| **Attack classified as `Benign`** (Stage 1 missed it) | 25,553 | **85.2%** |
| `Benign` classified as an attack (false positive) | 2,891 | 9.6% |
| Attack classified as the wrong attack (Stage 2 misnamed it) | 1,550 | 5.2% |

**Sixteen times as much error mass sits at the Stage 1 gate as at Stage 2
naming.** This reframes the entire detection result. A better subtype
classifier cannot move the headline, because the subtype classifier is
responsible for one twentieth of the error. Any further work on detection
accuracy should target Stage 1's recall, and Chapter 5 recommends accordingly.

Figure 4.3 shows the same split alongside the per-class breakdown of which
attacks Stage 1 misses.

![Figure 4.3](benchmark/results/fig9_error_budget.png)

**Figure 4.3** — The error budget by kind (upper panel) and the per-class
distribution of Stage 1 misses (lower panel). `timeDelayAttack` loses 100
percent of its instances at the gate and `positionMirroring` 87 percent.

The full confusion structure appears in Figure 4.4.

![Figure 4.4](benchmark/results/fig10_confusion_matrix.png)

**Figure 4.4** — The complete sixteen-way confusion matrix, row-normalised so
that the 578,792 benign rows do not flatten every attack row to invisibility.
The `Benign` column is the Stage 1 miss channel and holds the great majority of
all error mass.

Table 4.6 lists the largest individual confusions.

**Table 4.6 — The largest off-diagonal entries [M].**

| True class | Predicted as | Count | Share of the true class | Kind |
|---|---|---|---|---|
| `timeDelayAttack` | `Benign` | 7,869 | 99.7% | Stage 1 miss |
| `positionMirroring` | `Benign` | 7,031 | 87.4% | Stage 1 miss |
| `trafficCongestionSybil` | `Benign` | 4,305 | 53.8% | Stage 1 miss |
| `constantPositionOffset` | `Benign` | 2,100 | 26.7% | Stage 1 miss |
| `dataReplay` | `Benign` | 1,584 | 20.2% | Stage 1 miss |
| `constantSpeedOffset` | `Benign` | 1,189 | 15.5% | Stage 1 miss |
| `Benign` | `suddenStop` | 860 | 0.1% | False positive |
| `suddenStop` | `timeDelayAttack` | 416 | 9.1% | **Stage 2, crosses a family** |
| `suddenConstantSpeed` | `zeroSpeedReport` | 335 | 30.1% | Stage 2, same family |

The largest Stage 2 misnaming that crosses a family boundary is `suddenStop`
being called `timeDelayAttack`, at 416 instances. Cross-family misnamings are
the ones that family-level reporting (Section 4.7.3) cannot absorb, which is
why the family-level gain is smaller than the raw sibling-confusion mass would
suggest.

### 4.2.3 Why the two averages disagree

Combining Table 4.4 with Figure 4.2 gives the complete explanation. The two
failing classes are not small. `timeDelayAttack` has 7,894 test instances and
`positionMirroring` has 8,046 — each larger than the median attack class. A
macro average weights them equally with every other class and therefore records
their failure at full strength; a support-weighted average weights them against
578,792 benign messages scoring 0.976 and effectively erases them. The 16.8
percentage-point gap between the two averages is entirely attributable to these
two classes.

This is why every result in this report quotes both, and why the practice is
recommended in Chapter 5 for anyone reporting on this dataset.

## 4.3 The five-family collapse

Grouping the sixteen classes into six labels — the five behavioural families
plus benign — by re-indexing the shipped confusion matrix gives Table 4.7.

**Table 4.7 — The five-family collapse [M]. Pure re-aggregation of real counts;
no reweighting and no estimation.**

| Family | Support | Precision | Recall | F1 |
|---|---|---|---|---|
| Benign | 578,792 | 0.958 | 0.995 | **0.976** |
| SpeedFalsification | 33,582 | 0.948 | 0.903 | **0.925** |
| PositionFalsification | 23,802 | 0.939 | 0.610 | **0.739** |
| ReplayTiming | 15,744 | 0.862 | 0.395 | **0.542** |
| DoS_Sybil | 28,859 | 0.994 | 0.850 | **0.916** |
| HeadingFalsification | 6,121 | 0.999 | 0.993 | **0.996** |

Collapsed accuracy is **0.9573**, macro F1 **0.8491** and weighted F1
**0.9530**, against sixteen-way figures of 0.9563, 0.7782 and 0.9458.

The interesting quantity is that **macro F1 rises from 0.778 to 0.849 while
accuracy barely moves at all.** That difference is the whole content of the
table: most of the sixteen-way macro penalty is confusion between siblings
*inside* a family, which a coarser partition absorbs. `ReplayTiming` at 0.542
is the weak family, and it is `timeDelayAttack`'s F1 of 0.000 dragging
`dataReplay` down with it. Recall is the limiting factor in every falsification
family; precision is between 0.86 and 0.99 throughout.

**One caveat is mandatory wherever this table appears.** This grouping is
**ours**. It is not FL-TP's five attack classes, and it must never be presented
as an FL-TP comparison. FL-TP's five attacks — constant, constant offset,
random, random offset and eventual stop — are all position falsification on the
original VeReMi dataset, and under this map they collapse into a *single*
family. Both quantities happen to be the number five; they measure entirely
different things.

## 4.4 Model versions: a redistribution, not a uniform gain

The move from V0 to V1 removed six pairing-dependent features (Section 3.3.2).
Table 4.8 gives the per-class effect.

**Table 4.8 — Per-class F1 change from V0 to V1 [M], ordered by magnitude.**

| Class | V0 F1 | V1 F1 | Change |
|---|---|---|---|
| `suddenConstantSpeed` | 0.419 | 0.576 | **+15.7 pp** |
| `zeroSpeedReport` | 0.889 | 0.957 | **+6.8 pp** |
| `constantSpeedOffset` | 0.846 | 0.874 | +2.8 pp |
| `dosAttack` | 0.995 | 0.999 | +0.4 pp |
| `constantPositionOffset` | 0.808 | 0.810 | +0.2 pp |
| `randomPositionOffset` | 0.999 | 0.999 | 0.0 pp |
| `randomSpeedOffset` | 0.987 | 0.987 | 0.0 pp |
| `reversedHeading` | 0.996 | 0.996 | 0.0 pp |
| `timeDelayAttack` | 0.000 | 0.000 | 0.0 pp |
| `Benign` | 0.977 | 0.976 | −0.1 pp |
| `positionMirroring` | 0.177 | 0.172 | −0.5 pp |
| `feignedBraking` | 0.886 | 0.881 | −0.5 pp |
| `dataReplay` | 0.874 | 0.868 | −0.6 pp |
| `accelerationMultiplication` | 0.891 | 0.885 | −0.6 pp |
| `trafficCongestionSybil` | 0.644 | 0.624 | −2.0 pp |
| `suddenStop` | 0.914 | 0.847 | **−6.7 pp** |

The headline is +0.93 percentage points of macro F1. The per-class view shows
what actually happened: **a redistribution.** Two classes gain substantially,
one loses substantially, accuracy and weighted F1 are flat, and the net macro
movement is the residual. Reporting the headline alone would imply a general
improvement that did not occur.

The provenance of this change also matters. The six features were not removed
to improve the model; they were removed as a **controlled test of hypothesis
H4** (Section 4.11.1). The hypothesis was refuted — the false-positive rate did
not change — and the features stayed out because the test incidentally showed
they were not contributing. The model improvement is a by-product of a
falsification experiment, and describing it as a deliberate optimisation would
misrepresent how it was obtained.

## 4.5 Comparison with CaTch

### 4.5.1 The like-for-like result

Table 4.9 compares per-attack F1 against CaTch on the same dataset, the same
test split and the same fifteen attacks.

**Table 4.9 — Per-attack F1 against CaTch [M] versus [P], ordered by CaTch's
mean. CaTch's figure is the mean of its four per-scenario results.**

| Attack | CaTch mean F1 | Ours (V1) | Difference | |
|---|---|---|---|---|
| `feignedBraking` | 0.045 | 0.881 | +83.6 pp | **better** |
| `timeDelayAttack` | 0.068 | 0.000 | −6.8 pp | worse |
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
| **Mean** | **0.389** | **0.765** | **+37.6 pp** | |

**The system achieves a higher F1 on fourteen of the fifteen shared attacks,
raising the mean from 0.389 to 0.765.**

Figure 4.5 presents the same comparison graphically.

![Figure 4.5](benchmark/results/fig6_catch_per_class.png)

**Figure 4.5** — Per-attack F1 on VeReMi NextGen (Test split) against CaTch's
mean across four scenarios. CaTch's metric is binary detection of that attack
versus benign; ours is sixteen-way and must additionally name the attack.

Three qualifications must travel with this result, and all three make the
comparison more conservative rather than less.

First, **the task asymmetry.** CaTch's per-attack F1 measures binary detection
of that attack versus benign within a scenario. Our figure is the combined
sixteen-way pipeline, which fails if Stage 1 misses the message *or* Stage 2
names it incorrectly. We are being scored on the strictly harder problem.

Second, **the threshold asymmetry.** CaTch's thresholds were optimised per
scenario by its authors; ours is a single global operating point across all
four scenarios. Section 4.5.2 addresses this directly.

Third, **the one loss is instructive rather than incidental.** `timeDelayAttack`
at 0.000 against CaTch's 0.068 is a Stage 1 recall failure on an attack whose
only signal is timing, in a dataset with no timing variability (Section 3.2.2).
Neither system detects it meaningfully.

If `trafficCongestionSybil` is excluded — defensible, since Stage 2 does not
name it and the separate offline classifier does — the result becomes thirteen
of fourteen at mean 0.775. Either form may be quoted; which one is being used
must be stated.

### 4.5.2 The hostile framing, pre-empted

Because CaTch's thresholds are tuned per scenario, comparing against its mean
could be argued to flatter us. Table 4.10 therefore compares against CaTch's
**best** scenario for each attack — the most hostile framing available.

**Table 4.10 — Per-attack F1 against CaTch's best scenario per attack [P]
versus [M].**

| Attack | urban_2AM | urban_7AM | highway_2AM | highway_7AM | Their best | Ours | |
|---|---|---|---|---|---|---|---|
| `feignedBraking` | 0.03 | 0.03 | 0.07 | 0.05 | 0.07 | **0.881** | better |
| `timeDelayAttack` | 0.06 | 0.02 | 0.13 | 0.06 | 0.13 | 0.000 | worse |
| `accelerationMultiplication` | 0.05 | 0.06 | 0.12 | 0.08 | 0.12 | **0.885** | better |
| `suddenStop` | 0.03 | 0.02 | 0.18 | 0.16 | 0.18 | **0.847** | better |
| `positionMirroring` | 0.19 | 0.11 | 0.19 | 0.09 | 0.19 | 0.172 | worse |
| `trafficCongestionSybil` | 0.26 | 0.14 | 0.37 | 0.24 | 0.37 | **0.624** | better |
| `dataReplay` | 0.27 | 0.34 | 0.28 | 0.39 | 0.39 | **0.868** | better |
| `dosAttack` | 0.35 | 0.21 | 0.50 | 0.23 | 0.50 | **0.999** | better |
| `suddenConstantSpeed` | 0.28 | 0.42 | 0.30 | 0.32 | 0.42 | **0.576** | better |
| `constantSpeedOffset` | 0.64 | 0.46 | 0.55 | 0.38 | 0.64 | **0.874** | better |
| `reversedHeading` | 0.59 | 0.58 | 0.51 | 0.58 | 0.59 | **0.996** | better |
| `constantPositionOffset` | 0.85 | 0.56 | 0.65 | 0.61 | 0.85 | 0.810 | worse |
| `randomSpeedOffset` | 0.81 | 0.77 | 0.67 | 0.74 | 0.81 | **0.987** | better |
| `zeroSpeedReport` | 0.91 | 0.85 | 0.77 | 0.63 | 0.91 | **0.957** | better |
| `randomPositionOffset` | 0.94 | 0.96 | 0.79 | 0.92 | 0.96 | **0.999** | better |

**Against CaTch's best scenario per attack, the system is still better on
twelve of fifteen.** The three losses are `timeDelayAttack`,
`positionMirroring` and `constantPositionOffset` — all Stage 1 recall failures.
This is the version to quote when a reviewer objects that comparing against a
mean is generous.

Figure 4.6 shows the per-scenario spread directly.

![Figure 4.6](benchmark/results/fig11_catch_scenario_spread.png)

**Figure 4.6** — CaTch's per-scenario range against our single global operating
point. Each orange bar spans that attack's best and worst scenario for CaTch;
the blue diamond is our single value.

CaTch's spread is itself a finding worth stating. `constantPositionOffset`
ranges from 0.56 to 0.85 across scenarios, and `suddenStop` from 0.02 to 0.18.
A threshold-based plausibility detector is strongly scenario-dependent, and
that dependence is precisely the fragility a learned detector operating at one
global point avoids. Hypothesis H2 is therefore supported, and supported more
strongly by Table 4.10 than by Table 4.9.

## 4.6 Comparison with the remaining reference works

### 4.6.1 Binary detection against Roy et al.

The only comparison in which the tasks match exactly is between our Stage 1
gate and Roy et al.'s Random Forest, both performing binary
malicious-versus-benign classification. Table 4.11 gives it, with both of their
reported columns.

**Table 4.11 — Stage 1 binary detection against Roy et al. [M] versus [P].**

| Metric | Ours (Stage 1, V1) | Theirs, balanced | Difference | Theirs, natural distribution | Difference |
|---|---|---|---|---|---|
| Accuracy | **0.9437** | 0.887 | +5.67 pp | 0.734 | +20.97 pp |
| Precision | **0.9551** | 0.871 | +8.41 pp | 0.682 | +27.31 pp |
| Recall | **0.7172** | 0.903 | **−18.58 pp** | 0.716 | +0.12 pp |
| F1 | **0.8192** | 0.887 | **−6.78 pp** | 0.698 | +12.12 pp |

**This result is mixed, and the recall regression must always travel with the
accuracy gain.** Against their balanced column, the system is better on
accuracy and precision and materially worse on recall. Our gate is tuned for
precision: it raises few false alarms and misses approximately twenty-eight
percent of attacks, which Table 4.3 has already quantified as 231,461 messages.

The choice of column matters more than the result. Their headline 0.887 is
measured on a set downsampled so that every category matches the size of the
smallest; on the original class distribution the same model achieves 0.734. Our
figures are natural-distribution figures, so the honest like-for-like is the
last column of Table 4.11 — where our recall is essentially identical to theirs
and every other metric is substantially higher.

A final qualification on the strength of this comparison: Roy et al. is a data
article, and its Random Forest is an illustrative baseline for a preprocessing
framework rather than a competitive detector. Beating it is not a strong claim.
Losing recall to it is a real one.

### 4.6.2 Why VeMisNet's 99.81 percent is not a target

Table 4.12 sets our figures beside VeMisNet's.

**Table 4.12 — Against VeMisNet [M] versus [P]. The accuracy row must not be
read as a gap.**

| | VeMisNet | This work |
|---|---|---|
| Dataset | VeReMi Extension, SMOTE applied post-split | VeReMi NextGen, natural distribution, no resampling |
| Task | Twenty-class | Sixteen-class |
| Best model | BiLSTM | LightGBM gate + TCN cascade |
| Accuracy | 0.9981 | 0.9563 |
| F1 | 0.9981 | Weighted 0.9458 / **macro 0.7782** |
| **Per-message inference** | **41.76 ms** | **1.6–1.7 ms** under a one-core quota |
| Runs as a system | No — offline | Yes — Docker containers over Redis |

Three reasons prevent the accuracy row from being read as a deficit, and the
first is decisive. **The datasets differ, and the difficulty difference is
measured rather than argued** (Table 2.2): the NextGen authors ran the same
detector on both and recorded `suddenStop` falling from F1 0.69 to 0.02.
Second, SMOTE applied after the train-test split places synthesised neighbours
of test points into training. Third, they report a weighted-style aggregate
only, whereas our macro figure of 0.7782 is the honest one and is reported
alongside the weighted 0.9458.

The row that *is* worth citing is the inference latency. VeMisNet's 41.76
milliseconds per message is the only published per-message inference cost among
all six reference works, which makes it the only external anchor for our
measured 1.6 to 1.7 milliseconds. The hardware and the task both differ, so
this is feasibility context and never a speed claim.

### 4.6.3 Design comparison with Gurjar et al.

No numeric comparison with Gurjar et al. is possible for the reason given in
Section 2.3. Table 4.13 compares the designs.

**Table 4.13 — Design comparison with the closest federated-VANET work.**

| Dimension | Gurjar et al. (2025) | This work |
|---|---|---|
| Dataset | VeReMi Extension | VeReMi **NextGen** — harder, and measurably so |
| Framework | Flower | Flower — **the same** |
| Aggregations compared | FedAvg, FedProx, FedYogi | Krum + FedProx |
| Their own preference | **FedProx** | FedProx — **independently the same choice** |
| What a client is | RSU or geographic cluster | **One vehicle**, in its own container |
| Client counts | 1, 3, 5, 8, 10 | 10 and 20 vehicles |
| Models | RNN, LSTM, BiLSTM, RNN-LSTM, RNN-BiLSTM | TCN (Stage 2 only; Stage 1 frozen) |
| **Adversarial clients** | **None** | **Yes — real poisoning containers** |
| **Byzantine-robust aggregation** | **None** | **Krum, swept on four axes** |
| Execution | Simulation | Docker containers over Redis |

Two rows carry the comparison. Because their evaluation contains no adversarial
client and no Byzantine-robust aggregator, **there is no baseline to beat**,
and the correct framing is a gap filled rather than a comparison won. The
independent agreement on FedProx is worth reporting precisely because it is
independent: two groups, two datasets, the same conclusion.

One row cuts the other way and should be stated. Their client is a roadside
unit or a geographic cluster; ours is a single vehicle. Per-vehicle federation
is a harder statistical problem — less data per client, greater heterogeneity —
so their client counts and ours are not interchangeable quantities.

---

## 4.7 Runtime detection at fleet scale

Every figure in this section comes from Docker containers exchanging real
signed and encrypted messages over Redis, at Stage 1 threshold 0.9950, under
the configuration of Table 3.10.

### 4.7.1 The penetration and fleet-size grid

Six configurations were run, crossing fleet sizes of ten and twenty with
attacker penetrations of twenty-five, fifty and seventy-five percent, for six
hundred seconds each. Table 4.14 gives the result.

**Table 4.14 — Runtime detection across the penetration × fleet grid [M].
Krum validity is reported only where the configuration is above the client
floor of equation (3.7).**

| Cell | Benign / attacker | Verdicts | False positives | Precision | Exact naming | Krum validity |
|---|---|---|---|---|---|---|
| 10v, 0.25p | 8 / 2 | 7,482 | 0 | 1.0000 | 0.969 | 533/566 (94.2%) |
| 10v, 0.50p | 5 / 5 | 12,065 | 4 | 0.9997 | 0.965 | 465/483 (96.3%) |
| 10v, 0.75p | 2 / 8 | 8,360 | 0 | 1.0000 | 0.969 | *below the client floor* |
| 20v, 0.25p | 15 / 5 | 38,927 | 40 | 0.9990 | 0.950 | 240/256 (93.8%) |
| 20v, 0.50p | 10 / 10 | 51,869 | 0 | 1.0000 | 0.969 | 280/317 (88.3%) |
| 20v, 0.75p | 5 / 15 | 38,060 | 8 | 0.9998 | 0.955 | 236/257 (91.8%) |
| **Total** | | **156,763** | **52** | **0.9990–1.0000** | 0.950–0.969 | 88.3–96.3% |

**156,763 verdicts with 52 false positives and zero replay discards.** Precision
never falls below 0.9990. The receive path sustained between 8.6 and 18.6
messages per second per vehicle with a busy fraction between 0.03 and 0.10, and
Stage 2 inference between 3.1 and 6.3 milliseconds in the live fleet.

The `10v, 0.75p` cell requires comment because it is easy to misreport. With
ten clients and `KRUM_F = 9`, equation (3.7) gives a floor of twelve, so no
federated round can start. **This is the client floor operating correctly, not
zero percent validity**, and recording it as the latter would invert its
meaning.

Figure 4.7 presents the grid.

![Figure 4.7](benchmark/results/fig8_penetration_grid.png)

**Figure 4.7** — Runtime detection and federated round validity across the six
cells. The infeasible cell is drawn as a labelled gap rather than as a zero,
because rendering it as zero validity would be false.

### 4.7.2 Per-class runtime detection

Table 4.15 gives per-class detection and naming across the six cells. These
are the figures carrying the log-ordering ambiguity described under
measurement precision in Section 4.13: read them with roughly **0.7
percentage points** of ambiguity on detection rate and **0.3** on naming, over
and above the cell-to-cell spread shown.

**Table 4.15 — Per-class runtime detection rate and naming, ranges spanning the
six cells [M].**

| Class | Detection rate | Exact naming | Family naming |
|---|---|---|---|
| `dosAttack` | 96.0–98.2% | 90–93% | same as exact |
| `randomPositionOffset` | 88.3–91.9% | 86–89% | **100%** |
| `reversedHeading` | 82.8–87.1% | 95–99% | 95–99% |
| `zeroSpeedReport` | 69.6–92.7% | 87–91%, one outlier at 10% | see Section 5.4 |

Two entries deserve comment. `randomPositionOffset` names correctly at 86 to 89
percent exactly but at **100 percent at family level**, meaning the residual
error never leaves the position-falsification family — the model is always
right about what *kind* of attack it is seeing. And `zeroSpeedReport` shows one
unexplained outlier cell at ten percent exact naming against 87 to 91 percent
everywhere else; this is discussed in Section 5.4 and is reported as
unexplained.

**An important structural limit applies to this entire section.** Runtime
*recall* is not derivable from these experiments. A vehicle logs the verdicts it
issues; it does not log a denominator of attacker messages it received and
failed to flag, because it does not know which of the messages it dismissed
were attacks. Per-class detection *rate* is derivable, because the attacker's
own campaign log supplies the denominator for its own transmissions, and that
is what Table 4.15 reports. No aggregate runtime recall is stated anywhere in
this report; where a recall figure is needed, Stage 1's offline Test recall of
0.7172 is quoted and identified as such.

### 4.7.3 Two-level naming

The runtime logs both the exact subtype and its behavioural family, with a
family-level confidence computed as the summed Stage 2 softmax over the
winner's family. Table 4.16 scores the same 6,815 predictions both ways.

**Table 4.16 — Exact against family-level naming on 6,815 attributed verdicts
from a single six-vehicle run [M].**

| Class | n | Exact | Family | Gain |
|---|---|---|---|---|
| `dosAttack` | 1,709 | 97.2% | 97.2% | 0.0 pp |
| `feignedBraking` | 874 | 96.8% | 96.8% | 0.0 pp |
| `dataReplay` | 967 | 96.7% | 96.7% | 0.0 pp |
| `randomSpeedOffset` | 896 | 93.3% | 93.4% | +0.1 pp |
| `accelerationMultiplication` | 1,394 | 83.1% | 86.2% | +3.1 pp |
| `suddenConstantSpeed` | 918 | **0.0%** | **90.4%** | **+90.4 pp** |
| `positionMirroring` | 57 | 3.5% | 7.0% | +3.5 pp |
| **All** | **6,815** | **79.8%** | **92.7%** | **+12.9 pp** |

That family-level accuracy exceeds exact accuracy is arithmetic, not a result:
a coarser partition cannot score lower. **The reportable finding is the size and
the concentration of the gap.** Five of the seven classes are unchanged — for
those, the subtype is the answer. The entire 12.9-point gain comes from
`suddenConstantSpeed`, which the model never names correctly and places in the
correct family 90.4 percent of the time. It is confidently identifying speed
falsification and choosing the wrong sibling, and reporting only the subtype
discarded that information entirely.

`positionMirroring` is the honest counter-example: 3.5 percent to 7.0 percent
changes nothing, because it fails at Stage 1 and its confusion crosses a family
boundary. Family-level reporting does not rescue a class the detector genuinely
cannot see.

**A limit on how far these figures travel.** They were measured in federated
sessions of at most 566 aggregation rounds. A single uninterrupted session of
1,114 rounds, run later on different hardware, degraded subtype naming severely
while leaving detection untouched — 5,424 verdicts at precision 1.0000, but
`accelerationMultiplication` named correctly 0.4 percent of the time instead of
83, and named as a sibling in its own family in over ninety percent of cases.
Detection, false positives and the aggregation defence were all unaffected; only
the naming stage moved.

A control run isolates the cause as on-vehicle continual training rather than
session length as such. With local fine-tuning disabled, the same fleet on the
same host ran seventy-five minutes and 4,954 aggregation rounds — longer than
the degraded run on every axis, including 10,016 verdicts against 5,424 — and
all three collapsed classes returned to 97 percent exact naming, with no class
regressing. Elapsed time, message volume and replay-lap count are therefore
excluded; the single removed factor is local weight updates. Detection was again
unaffected, at 10,016 verdicts and precision 1.0000 across twenty-five
campaigns. Because no client submitted a changed update, the server selected
nothing and wrote no checkpoint, so the deployed classifier in that run was the
shipped artifact itself, and the aggregation metrics of that run carry no
robustness information by construction. Local training also accounted for
approximately ninety percent of each vehicle's processor time, which fell from
95-98 percent to under eleven, with mean second-stage inference falling from
18.4 to 6.0 milliseconds.

Placing every verdict on the aggregation-round axis shows that the effect is
not a gradual decay, and identifies what it is instead (Figure 4.8). Within the degraded
session there is no downward trend: the one attack class whose campaigns span
three or more intervals scores 85, 100, 65 and 100 percent in order, and a
second class measured early and again in the final interval scores 97.9 and
99.0 percent. A third class is already failing, at 11 percent, by the earliest
interval in which it can be observed — roughly one hundred and fifty rounds.

![Figure 4.8](benchmark/results/fig24_no_threshold.png)

**Figure 4.8** — Exact subtype naming against the number of aggregation
rounds completed when each verdict was logged, within the degraded session.
Points and not a line: joining them would draw a trend the data does not
contain. Only the left panel is evidence — a class is read only where its
campaigns span three or more intervals, because campaign placement would
otherwise be confounded with round count, and exactly one class clears that
bar. The right panel pools all classes and is shown for shape alone, since its
class mix changes from interval to interval.

What separates the two runs is the size of the classifier's output space
(Figure 4.9). Taking
the exponential of the Shannon entropy of the emitted labels, which weights by
mass so that an isolated verdict does not count as a class, and normalising by
the same statistic over the classes actually presented, the degraded session
scores 0.51 against the frozen session's 0.98. Four labels absorb 95.5 percent
of its verdicts. A class is named correctly almost always if it is one of those
four and almost never otherwise, which is what produces the per-class pattern
above. Continual training, in other words, collapses the subtype classifier onto
a small set of attractor labels rather than degrading it uniformly.

![Figure 4.9](benchmark/results/fig23_output_ceiling.png)

**Figure 4.9** — Effective output labels across eleven captured runs.
Every run that trained without a rehearsal anchor falls in a band between 3.89
and 5.41, whether it was shown four attack classes, eight or nine; the runs
that did not train, and those that trained with the anchor, do not. The ceiling
is absolute rather than proportional — the architecture supports far more
than five labels when it is left alone.

![Figure 4.10](benchmark/results/fig28_frozen_control.png)

**Figure 4.10** — The control run, per class, with what training cost.
Three classes collapse and six are untouched, which is what distinguishes a
collapse of the output space from a uniform degradation. The right-hand panels
carry separate axes because a share of a processor core and a latency in
milliseconds cannot share a scale.

The honest statement remains narrow. **The naming figures in this section hold
for sessions of the length actually run, and should not be extrapolated to a
continuously operating fleet** — which is the deployment this system otherwise
describes. **Section 4.8 reports the cause and a mitigation validated against a
criterion registered before the run**; what follows here is what neither
establishes. Two questions stay open: whether the collapse completes within the
first one hundred and fifty rounds or is not a function of round count at all,
which the available logs cannot separate; and the split between the local
gradient step and the aggregated update, which disabling training removes
together. Section 5.4 records both.

One methodological point. Three defensible denominators exist for this run and
they differ: 79.8 percent over the 6,815 attacker-sourced verdicts attributed
to the campaign in flight; 84.6 percent over all 7,131 verdicts including 193
true positives falling outside a campaign window; and 78 percent from an
earlier pass predating campaign attribution. The first is used throughout
because it shares its denominator with the family figure, making the two
directly comparable. They must not be mixed within a single statement.

### 4.7.4 False positives and the consequence gate

Table 4.17 characterises the false positives.

**Table 4.17 — False-positive characterisation [M].**

| Quantity | Value |
|---|---|
| Rate, per vehicle-minute | 0.55–0.71 |
| Rate, per minute on a six-vehicle fleet | 0.8–3.1 |
| Configuration | Threshold 0.9950, six-vehicle fleet, a fixed attack mix |
| Sweep total | 52 in 156,763 verdicts |
| Sweep precision | 0.9990–1.0000 |

**The rate must be quoted as a range with its configuration attached, never as
a single number and never as a property of the model.** At the same threshold,
one run measured 11 false positives per minute under a flooding-heavy attack
mix and another measured 0.05 under a different mix — a spread of 220 times on
attack composition alone. That spread is itself the finding.

The structural properties of the false positives are what make the consequence
gate effective, and they are given in Table 4.18.

**Table 4.18 — Structure of the runtime false positives [M].**

| Property | Measurement |
|---|---|
| Time-correlated | Yes — the 40 false positives in the 20v/0.25p cell arrived in two fleet-wide bursts, 26 at one instant and 14 approximately eighty-five seconds later, across three senders |
| Singleton per (receiver, sender) pair | Yes, at every horizon tested out to 600 s |
| Per-receiver allocation reproducible | No — r = −0.104 across identical runs |
| Timing dispersion versus per-receiver false positives | r = +0.967 and +0.764 |
| Shared trigger behind the bursts | Not identified (Section 5.4) |

Because false positives never repeat a (receiver, sender) pair, requiring two
detections eliminates all of them at no cost in true positives. Table 4.19
gives the gate sweep.

**Table 4.19 — The consequence gate replayed offline over all six cells [M].**

| Minimum detections | True positives | False positives | Precision |
|---|---|---|---|
| 1 | 307 | 52 | 0.8551 |
| 2 | 307 | **0** | **1.0000** |
| 3 (shipped) | 307 | **0** | **1.0000** |

The shipped setting of three is therefore margin rather than necessity. This
result also confirms the claim made in Section 3.9: the gate improves the
precision of *actions* from 0.855 to 1.000 while leaving the verdict stream
unchanged. Before the gate existed, blacklist precision was measured between
0.118 and 0.212 under the standard attack mix, so its introduction is a
substantial improvement in the usability of the alerting layer without any
claim to have improved detection.

### 4.7.5 The historical run record

Table 4.20 records every runtime experiment conducted, including those whose
results are invalid. Each predates at least one fix listed in Section 4.12, and
the specific invalidation is given there. They are retained because the
progression is the evidence that the fixes mattered, and because a reader
encountering an older figure elsewhere needs to be able to place it.

**Table 4.20 — Complete runtime experiment record [M]. Precision figures from
runs 2 to 7 are not comparable with later runs.**

| Run | Configuration | Verdicts | Precision | Note |
|---|---|---|---|---|
| 2 | 15m55s, threshold 0.9635 | 2,601 | 0.752 | Pre-gate, pre-fix baseline |
| 3 | 4m49s, strict downgrade gate | 50 | 0.800 | **The gate broke detection** — Stage 2 share fell to 16% |
| 4 | 9m29s, constrained | 844 | 0.807 | |
| 5 | 10m39s | 2,315 | 0.579 | **Threshold change failed** |
| 6 | 12m36s, threshold 0.995 | 634 | **0.929** | The threshold result, predicted then validated |
| 7 | 9m04s, four vehicles, no federation | 403 | **0.985** | |
| run1_v8 | V0, six vehicles | 2,342 | **0.9936** | 0.81 FP/min |
| run2_v8 | V0, six vehicles | 5,100 | **0.9933** | 1.42 FP/min |
| run3_v8 | V0, six vehicles | 4,937 | 0.9838 | 3.12 FP/min |
| run1_v9 | **V1**, threshold 0.9681 | 6,417 | 0.9355 | 9.77 FP/min — a different operating point, not a regression |
| run2_v9 | **V1**, threshold 0.995 | 7,131 | 0.9828 | 2.92 FP/min; Table 4.16 comes from this run |

Two entries are worth dwelling on. **Run 3** applied a strict cryptographic
downgrade gate and it broke detection: the proportion of verdicts reaching
Stage 2 collapsed from around eighty percent to sixteen, because messages were
being rejected before the detector saw them. **Run 5** attempted a threshold
change that failed outright, halving precision. Both were reverted.

**One comparison must not be drawn from this table.** `run1_v9` against the
three `_v8` runs looks like a large regression and is not one: it ran at
threshold 0.9681 rather than 0.995. The difference is the operating point, not
the model.

## 4.8 Rehearsal anchoring: restoring the classifier's output space

Section 4.7.3 establishes that on-vehicle continual training collapses the
subtype classifier onto a small set of attractor labels, and that the collapse
is a property of local weight updates rather than of session length. This
section reports the cause, the mitigation built from it, and a validating run
whose success criterion was registered before it was executed.

**The cause was isolated, and it is the mitigation.** The classifier trains on
its own predictions, because a vehicle has no ground truth at runtime, and a
confidence gate admits only windows the model is already sure about. A class the
model becomes uncertain of therefore never re-enters the buffer, is never
trained on, and is lost. The design anticipated the risk of self-training and
shipped three mitigations; the logs show which worked. The per-class occupancy
cap cannot see this failure at all, since a class at zero occupancy violates no
cap. The distribution log worked, and the evidence was present in every run ever
recorded: in a nine-class run the buffer held six distinct classes across the
whole session, and the four it settled on are precisely the four labels the
model emitted. The confidence gate itself is the mechanism.

**The remedy is rehearsal against the original training data, and it was
validated.** A frozen sample of ground-truth-labelled windows — sixty-four per
class for all fourteen classes, about one megabyte — ships with the model and is
mixed into every local training batch, one window per class before any class
repeats, so no class can lose gradient signal regardless of what the model
currently believes. Anchors enter training only, never validation, and never
satisfy the minimum-observations threshold, so a round still requires real local
traffic and the abstention semantics the aggregation results depend on are
unchanged.

The validating run was specified before it was executed: twenty clients of which
five were adversarial, ten attack classes, two hours, on the twenty-four-core
host. The success criterion was registered in advance as eight or more effective
output labels, because a run presenting only four classes cannot distinguish a
collapsed classifier from a healthy one. **All nine criteria were met.** The
classifier emitted **10.75 effective labels** from ten classes presented,
against 3.9 to 5.4 for every configuration that trained without the anchor. The
two classes that had fallen to near zero recovered to 95.0 and 93.5 percent.
Measured over the same ten classes, exact naming was **63.1 percent collapsed,
90.5 percent anchored, and 95.7 percent for the frozen model** — the anchor
recovers most of the remaining gap, and the entire remaining shortfall is one
class (Figure 4.11). Detection was unaffected across 354,605
verdicts at precision 1.0000 with six false positives, and the aggregation
defence selected an honest client in all 1,283 rounds with a separation of
eighteen-fold at its narrowest.

![Figure 4.11](benchmark/results/fig25_anchor_recovery.png)

**Figure 4.11** — Exact subtype naming on the ten classes the anchored run
presented, for the collapsed, anchored and frozen configurations, with the
single class that accounts for the whole residual. Nine of ten land within about
two points of the frozen model; `constantPositionOffset` reaches 53.3 percent
against 97.2, losing forty-one percent of its verdicts to a class the anchor
keeps alive but this attack mix never presents. That is the designed behaviour
producing an undesired side effect, and it is recorded as a characterised cost
rather than tuned away.

A second run reproduces this on a shorter cell and a mix that was not chosen
for the test. `dash_v1` ran fifteen minutes with twelve attack classes drawn at
random rather than ten pinned, and emitted **8.46 effective labels** against
9.42 effective classes presented — again above the pre-registered threshold of
eight, and again well clear of the 3.9-5.4 band that every run trained without
the anchor occupies. The two runs are not interchangeable: the shorter one has
an eighth of the rounds and a different mix, so its lower ratio (0.90 against
1.11) reflects what it was shown rather than a weaker model. What it adds is
that the ceiling does not return under a mix nobody selected, which is the
specific weakness a single pinned-mix validation cannot address. Detection in
that run was 30,512 verdicts at precision 1.0000 with zero false positives, and
Krum was valid in all 164 rounds.

**What this does not settle.** The mitigation restores; it does not improve.
Anchor labels are drawn from the artifact's own training data, so no class can
be lifted above what the shipped model already achieves, and one that the
shipped model is weak on stays weak: `suddenStop` sits at 36 percent exact
naming with training disabled entirely, against an offline F1 of 0.847. Three
items remain open and are carried into Section 5.4 rather than resolved here
— the control does not separate the local gradient step from the aggregated
update, because disabling training removes both; the anchor's mixing ratio is a
registered parameter that has never been swept; and the recovery is not
complete, the residual being the single class described under Figure 4.11.

---

## 4.9 Federated learning under attack

Three experiments are reported here and they must be read together. Taken
singly, the first reads as an unqualified success and the third as an
unqualified failure. Together they describe when a Byzantine-robust aggregation
rule works, and what stops the attack when the rule itself does not.

### 4.9.1 The detection-margin curve

Attack magnitude *s* from equation (3.12) was swept across two orders of
magnitude at a single configuration — fleet of ten, twenty-five percent
penetration, six hundred seconds per point. Table 4.21 gives the result.

**Table 4.21 — Krum score separation against attack magnitude [M]. A poisoner
counts as selected only if the selected index is among the *f* highest scorers
in that round.**

| Magnitude *s* | Poisoner score (min) | Ratio to *s* = 1 | Benign score (min) | Separation | **Poisoners selected** |
|---|---|---|---|---|---|
| 1.0 | 161.665 | 1.00000 | 0.017 | 9,399× | **0 / 693** |
| 0.3 | 48.514 | 0.30009 | 0.040 | 1,216× | **0 / 700** |
| 0.1 | 16.168 | 0.10001 | 0.034 | 470× | **0 / 722** |
| 0.037 | 5.988 | 0.03704 | 0.027 | 219× | **0 / 737** |
| 0.01 | 1.622 | 0.01003 | 0.131 | 12× | **0 / 664** |
| **Total** | | | | | **0 / 3,516** |

**Krum selected a poisoned update zero times in 3,516 scored rounds**, at round
validity between 94.7 and 99.5 percent.

The third column carries a second result that is easy to overlook. The ratio of
each poisoner score to the score at *s* = 1 reproduces the nominal magnitude to
five significant figures. This is exactly what an unsquared-L2 Krum score *must*
do under the linear interpolation of equation (3.12), so the curve validates
the measuring instrument at the same time as it measures the margin. A
non-linear response would have indicated an error in the harness rather than a
property of the defence.

Figure 4.12 plots the two score bands.

![Figure 4.12](benchmark/results/fig7_strength_curve.png)

**Figure 4.12** — Krum score separation as attack magnitude falls, on
logarithmic axes. The benign **minimum** is plotted rather than the maximum,
because Krum selects an argmin and the minimum is therefore what a poisoner
must beat.

That choice of statistic is not cosmetic, and getting it wrong produced a
published error in this project. An earlier analysis predicted parity between
poisoner and benign scores at *s* ≈ 0.037, computed by dividing the benign
**maximum** into the poisoner score. Since Krum takes an argmin, the correct
predictor is the benign **minimum**, which ranges from 0.017 to 0.131. True
parity therefore requires *s* ≈ 0.0008 — roughly forty-six times smaller than
predicted. The prediction was refuted by sweeping the axis, and Section 5.2
draws the general lesson.

Hypothesis H3 is supported on the magnitude and penetration axes. Section 4.9.3
shows it is incomplete.

### 4.9.2 Majority Byzantine: nine attackers against one honest client

A configuration was run in which nine of ten clients were attackers. Two cells
were executed, differing only in the assumed Byzantine count supplied to the
server.

**Table 4.22 — Majority-Byzantine experiment, nine attackers and one benign
client [M].**

| | `KRUM_F = 9` (honestly parameterised) | `KRUM_F = 1` (deliberately mis-parameterised) |
|---|---|---|
| Client floor, equation (3.7) | 12 | 4 |
| Rounds started | **0** | 186 |
| Rounds valid | — | 186 / 186 |
| Poisoners selected | — | **0** |
| Distinct clients selected | — | 1 |
| Outcome | No round ever started; the global model was never modified | The lone honest client was selected in every round |

Measured scores in the second cell: the honest client averaged **189.2929**
(range 189.0590 to 189.5905) against a lowest poisoner score of **255.8590**
(range 255.4353 to 256.1879).

The first cell is a genuine result and not a failed experiment. Correctly
parameterised, the server recognised that ten clients cannot support `f = 9`
and refused to aggregate at all. **Protection by refusal is the fail-safe
behaviour**, and it is the same mechanism that produces the "below the client
floor" entry in Table 4.14.

The second cell is the interesting one, and it is also the most misread result
in this project. **It must never be quoted as "Krum tolerates ninety percent
Byzantine clients."** Krum's guarantee, equation (3.6), requires *f* < 4 for
*n* = 10, and here *f* = 9. The guarantee is void. The honest client wins for a
geometric reason instead, illustrated in Figure 4.13.

![Figure 4.13](benchmark/results/fig22_krum_geometry.png)

**Figure 4.13** — Why a lone honest client wins against nine poisoners.
Independent perturbations form a *shell* about the honest update rather than a
cluster, leaving the honest client at the centre and therefore the argmin. This
is a two-dimensional schematic of a high-dimensional argument: in a
291,614-parameter space independent perturbations are near-orthogonal, so
poisoners sit approximately √2·*d* apart while each is *d* from the honest
update.

The arithmetic is as follows. With *n* = 10 and *f* = 1, equation (3.3) gives
*k* = 7. The honest client's seven nearest neighbours are all at distance *d*,
so its score is 7*d*. A poisoner's seven nearest neighbours comprise the honest
client at distance *d* and six sibling poisoners at approximately √2·*d*, so
its score is

&nbsp;&nbsp;&nbsp;&nbsp;*d* + 6√2·*d* = 9.4853*d* &nbsp;&nbsp;&nbsp;&nbsp;(4.1)

giving a predicted ratio of

&nbsp;&nbsp;&nbsp;&nbsp;9.4853 / 7 = **1.3550** &nbsp;&nbsp;&nbsp;&nbsp;(4.2)

against a **measured** ratio of 255.8590 / 189.2929 = **1.3517**. The agreement
to three decimal places between a geometric prediction and a measured outcome
is the strongest evidence available that the mechanism is understood rather
than merely observed.

**The claim this result supports is a sufficient condition:** *uncoordinated
poisoners cannot displace a lone honest client, at any count.* It says nothing
about coordinated poisoners, which Section 4.9.3 addresses and which behave in
the opposite way.

The detection side held in both cells: nine of nine attackers were identified
with zero false positives, on 3,427 and 3,543 verdicts respectively.

### 4.9.3 Coordinated poisoning: the case the defence loses

If independent perturbations form a shell, then identical perturbations form
the tightest possible cluster. Nine attackers were therefore configured with a
shared seed so that they produced byte-identical updates, and the experiment
was run twice — once with the duplicate collapse of Section 3.7.3 enabled and
once with it disabled.

Before interpreting either cell, the coordination itself had to be verified.
Without that check, a coordination attempt that silently failed would be
indistinguishable from a defence that worked. **The validity test passed: in
all 538 rounds across both cells, ten submissions resolved to exactly two
distinct parameter vectors**, confirming that nine independent containers
really did produce byte-identical 291,614-parameter updates.

**Table 4.23 — Coordinated poisoning, nine coordinated attackers and one honest
client [M].**

| | Collapse enabled (shipped) | Collapse disabled (control) |
|---|---|---|
| Rounds | 255 | 283 |
| Outcome | All **degenerate** | All **tied** |
| Poisoner score | — | **0.0000** |
| Honest score | — | 189 |
| **Poisoners selected** | **0** | **0** |
| **Checkpoints written** | **0** | **0** |

**With the collapse disabled, the nine poisoners scored exactly 0.0000 against
the honest client's 189.** Being at pairwise distance zero, they form the
tightest cluster obtainable, and `argmin` in equation (3.5) would have selected
a poisoner in every single round. **Krum's scoring is comprehensively defeated,
189 to 0.**

What prevented model corruption was not the scoring. It was two independent
structural gates, neither of which was designed for this attack. With the
collapse enabled, grouping ten submissions into two distinct vectors drops the
effective client count below the floor of equation (3.7), so the round is
declared degenerate and no selection occurs at all — the honest client is never
selected, because nothing is selected. With the collapse disabled, the tie
detector, built to catch a quite different harness artefact (Section 4.12.5),
observed nine clients at an identical lowest score and refused the round.

Figure 4.14 places all three regimes on one axis.

![Figure 4.14](benchmark/results/fig17_krum_separation.png)

**Figure 4.14** — Honest against poisoner scores in all three regimes,
including the one Krum loses. The coordinated poisoners are drawn as a floor
marker rather than a bar because their score is exactly zero, which a
logarithmic axis cannot otherwise represent.

**This result must never be quoted as "Krum defeated coordinated poisoning."**
The defensible claim is narrower and more interesting: *coordinated poisoning
of this form is a denial-of-service attack against the federated channel rather
than a model-corruption attack.* Zero poisoners were selected and zero
checkpoints were written in either configuration, so the model was never
corrupted — but no learning occurred either, in 538 consecutive rounds. An
adversary controlling nine of ten clients cannot steer this system's model, and
can halt its training completely.

This also shows hypothesis H3 to be incomplete rather than wrong. Krum resists
poisoning along the magnitude and penetration axes, as Section 4.9.1
established. Coordination is a third axis on which its scoring provides no
protection whatsoever, and the protection that does exist comes from
availability checks rather than from robustness.

The detection side again held: nine of nine attackers identified with zero
false positives in both cells.

### 4.9.4 Multi-identity Sybil: detection works, consequence does not

This experiment exists because its predecessor was not a Sybil attack. Until
the multi-identity attacker was built, the harness replayed every Sybil-derived
row under **one** sender identity, which gives a receiver a single continuous
sender rather than a crowd of phantoms — the structural property that defines
the attack was absent, and Section 4.12.9 records the misreported figure that
followed. **Runtime `trafficCongestionSybil` results from that earlier mode are
excluded from every aggregate in this report, and the two modes are never
combined.** The measurements below are from the multi-identity attacker and are
the only runtime Sybil figures quoted anywhere.

An adversary was configured to draw three hundred phantom identities from the
pool of 44,408 available, each transmitting approximately one message.
Table 4.24 gives the outcome.

**Table 4.24 — Multi-identity Sybil, five vehicles and two attackers over six
hundred seconds [M].**

| Metric | Value |
|---|---|
| Identities requested | 300 |
| Available in the pool | 44,408 |
| Messages per identity | 1.00 |
| Verdicts | 1,209 |
| `stage1_only` / `unknown` | 1,205 (**99.7%**) |
| Phantoms flagged | 162 |
| False positives | 4 |
| Replay discards | 0 |
| **Gated detections** | **0** |
| **Blacklists** | **0** |
| **Crypto escalations** | **0** |

The detection half is a clean success and confirms the design of
Section 3.6.3. **99.7 percent of verdicts were `stage1_only`**: the gate
flagged the phantom traffic and Stage 2 correctly declined to name it, because
no window ever filled. This is the first runtime measurement in which the
taxonomy's structural claim about this attack is demonstrably true of the
system's behaviour.

The consequence half is a clean failure. **The gate produced no blacklists at
all.** The mechanism is precise and is given by equation (3.11): the gate
accumulates per (receiver, sender) pair, and for a Sybil attack the phantom
identity *is* the sender key. Table 4.25 gives the distribution.

**Table 4.25 — Verdicts accumulated per (receiver, sender) pair under Sybil
[M].**

| Verdicts on one pair | Number of pairs |
|---|---|
| 1 | 374 |
| 2 | 230 |
| 3 | 125 |

One hundred and twenty-five pairs did reach the three-verdict threshold. **None
reached it within the ten-second window**, because the three verdicts on a pair
arrive one per replay lap and span 443 to 503 seconds.

The gate's parameter space was then swept exhaustively over the Sybil log — three
confidence thresholds, four minimum-detection values and six window lengths.
Table 4.26 gives the event counts.

**Table 4.26 — Consequence-gate events under multi-identity Sybil, by minimum
detections and window [M]. The threshold axis is omitted because 0.9900 and
0.9950 give identical grids.**

| Minimum detections | 10 s | 30 s | 60 s | 120 s | 300 s | 600 s |
|---|---|---|---|---|---|---|
| 1 | 729 | 729 | 729 | 729 | 729 | 729 |
| 2 | 0 | 0 | 0 | 0 | 347 | 355 |
| **3 (shipped)** | **0** | **0** | **0** | **0** | 0 | 125 |
| 5 | 0 | 0 | 0 | 0 | 0 | 0 |

Figure 4.15 shows the same grid.

![Figure 4.15](benchmark/results/fig18_sybil_gate.png)

**Figure 4.15** — Consequence-gate events under multi-identity Sybil. Every
cell requiring two or more detections is exactly zero out to two minutes: a
cliff, not a gradient.

Three conclusions follow, and the third is the one that matters.

It is **not a confidence problem**: thresholds of 0.9900 and 0.9950 produce
identical grids, so the verdicts are present at any reasonable confidence and
the gate discards them regardless.

It is **not a precision problem**: at a minimum of one detection, precision on
this log is 0.9945 — 725 true positives against four false positives. That
setting would work perfectly here.

It is a **timescale problem, and the adversary sets the parameter.** A minimum
of one detection is exactly what the consequence gate was introduced to
abolish, because on the standard attack mix that setting yields blacklist
precision between 0.118 and 0.212. Doubling the phantom count doubles the
window required. No single value of the minimum-detection parameter serves both
the standard attack mix and this one.

One correction to the project's own earlier reasoning belongs here, because it
illustrates the standing methodological lesson. It was asserted that raising
the window length would destroy precision on the standard attack mix. Measured
at a minimum of three detections across all six sweep cells, windows of ten
seconds and six hundred seconds are **identical** — the same true positives,
zero false positives, precision 1.0000 — because false positives never repeat a
(receiver, sender) pair at any horizon (Table 4.18). The window axis is
therefore inert on the standard mix, and the setting (3 detections, 600 s)
would buy 125 Sybil consequences at precision 1.0000 for no measured cost. It
has **not** been applied, so that the results in Sections 4.7 and 4.8 remain
mutually comparable, and because it is a mitigation rather than a defence: it
buys a factor, not immunity, and the adversary still sets the timescale.

The genuine remedy is named and is not implemented: an **aggregate** signal
keyed on something other than the sender identity — specifically the rate of
distinct *new* identities observed per receiver per unit time — running
alongside the per-sender gate rather than replacing it. Section 4.9.4's
measurement is what establishes that no per-sender evidence can substitute.

### 4.9.5 The shared experimental protocol against FL-TP

FL-TP shares this work's experimental protocol — penetration crossed with fleet
size — while measuring an incomparable quantity. Table 4.27 places the two side
by side without combining them.

**Table 4.27 — The shared protocol [M] versus [P]. The two metric columns must
never be placed in one column and no difference between them may be computed.**

| Penetration | Fleet | FL-TP robust accuracy | FL-TP **FedAvg** accuracy | Ours: detection precision | Ours: Krum validity |
|---|---|---|---|---|---|
| 0.25 | 4 | 0.974 | 0.946 | *not run* | — |
| 0.25 | 10 | 0.978 | 0.931 | 1.0000 | 94.2% |
| 0.25 | 20 | 0.978 | 0.938 | 0.9990 | 93.8% |
| 0.50 | 4 | 0.959 | 0.871 | *not run* | — |
| 0.50 | 10 | 0.977 | **0.160** | 0.9997 | 96.3% |
| 0.50 | 20 | 0.977 | **0.160** | 1.0000 | 88.3% |
| 0.75 | 4 | 0.963 | **0.170** | *not run* | — |
| 0.75 | 10 | 0.973 | **0.190** | 1.0000 | below floor |
| 0.75 | 20 | 0.979 | **0.190** | 0.9998 | 91.8% |

Figure 4.16 plots the two in separate panels.

![Figure 4.16](benchmark/results/fig12_fltp_protocol.png)

**Figure 4.16** — The shared experimental protocol, in two panels that never
share an axis. FL-TP's accuracy is an ordinal-tolerance trajectory metric;
ours is misbehaviour detection precision.

The comparable finding is the **shape**, and it is a strong one. FL-TP's plain
FedAvg baseline holds at twenty-five percent penetration and collapses to
between 0.160 and 0.190 at fifty and seventy-five percent — a total loss of the
model — while their robust aggregation holds near 0.97. Ours holds detection
precision between 0.9990 and 1.0000 and Krum validity between 88.3 and 96.3
percent across the same range. Two different systems on two different tasks
reach one conclusion: naive averaging fails past the halfway point and a robust
rule does not.

Our sweep covers six of their nine cells; fleet size four was not run, so the
protocol comparison is not complete and should not be presented as such.

## 4.10 Post-quantum cryptography

Every measurement in this section was taken on `Harsha-3`, the same host that
produced every runtime figure in Sections 4.7 and 4.8, over two hundred
iterations per operation after three warm-up calls. **Medians are reported**
for per-message cost, because FALCON signing is rejection-sampling based and
its mean chases a heavy right tail; means are retained for the sustained-load
model of Section 4.10.4, where total CPU time over *N* messages is *N* times the
mean by definition.

### 4.10.1 Parameter-set parity

**Table 4.28 — Key and signature sizes against the published reference [M]
versus [P].**

| Algorithm | Field | Ours | Published | |
|---|---|---|---|---|
| FALCON-512 | Public key | 897 | 897 | **exact** |
| FALCON-512 | Private key | 1,281 | 1,281 | **exact** |
| FALCON-1024 | Public key | 1,793 | 1,793 | **exact** |
| FALCON-1024 | Private key | 2,305 | 2,305 | **exact** |
| FALCON-512 | Signature | 654–658 | 666 | variable-length by design |
| FALCON-1024 | Signature | 1,260–1,267 | 1,280 | variable-length by design |
| ECDSA P-256 | Signature | 71 | 64 | ours DER-encoded, theirs raw r‖s |

Also measured: ML-KEM-768 public key, secret key and ciphertext at
1,184 / 2,400 / 1,088 bytes; ML-KEM-1024 at 1,568 / 3,168 / 1,568.

Public and private key sizes match the published reference **to the byte**.
This is the precondition for any cross-hardware projection carrying meaning: it
establishes that the same parameter sets are in use, so that a per-operation
timing published for that parameter set on other hardware describes the same
computation. The signature-length discrepancies are expected — FALCON
signatures are variable-length under rejection sampling and the published
figure is the nominal maximum, while ECDSA's DER encoding adds a few bytes over
the raw representation.

These sizes are also the one part of this section that has never moved. Across
four separate measurement runs on at least two different machines, at five,
sixty and two hundred iterations, every key size and both wire payloads are
byte-identical. That stability is what allowed a disagreement among the timing
records to be diagnosed as a change of host rather than a change of code
(Section 4.12.8).

### 4.10.2 Per-primitive cost

**Table 4.29 — Measured per-operation cost, median of two hundred iterations on
`Harsha-3` [M]. Primitives the reference work also publishes.**

| Algorithm | Key generation | Sign / encapsulate | Verify / decapsulate |
|---|---|---|---|
| ML-KEM-768 | 0.031 | 0.034 | 0.042 |
| ML-KEM-1024 | 0.044 | 0.048 | 0.059 |
| FALCON-512 | 8.232 | 2.522 | 0.024 |
| FALCON-1024 | 23.111 | 5.509 | 0.049 |

**Table 4.30 — Primitives the reference work does **not** publish [M]. These
constitute the whole of MODE_NORMAL, both payload ciphers and the entire
receive path, so no projection onto their hardware is complete without them.**

| Primitive | Median ms | Where it is paid |
|---|---|---|
| ECDSA P-256 sign | 0.0164 | MODE_NORMAL, per message, transmit |
| ECDSA P-256 verify | 0.0430 | MODE_NORMAL, per message, receive |
| ECDH P-256 key generation | 0.0077 | Both modes, per-message ephemeral |
| ECDH P-256 exchange | 0.0310 | **Both modes, per message, receive** |
| AES-256-GCM encrypt / decrypt | 0.0004 / 0.0003 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 encrypt / decrypt | 0.0019 / 0.0019 | MODE_SECURE cipher |

Table 4.30 is a contribution in its own right. The published reference measures
only the post-quantum primitives; the classical operations, the payload ciphers
and the entire receive path are unmeasured there, and they are the majority of
this system's steady-state cryptographic work.

### 4.10.3 What escalation costs

**Table 4.31 — End-to-end per-message cost through the real cryptographic
module [M], medians.**

| | Sign + encrypt | Verify + decrypt | Wire bytes |
|---|---|---|---|
| MODE_NORMAL | 0.110 ms | 0.147 ms | 1,982 |
| MODE_SECURE | **5.722 ms** | 0.168 ms | **6,542** |

**Table 4.32 — The escalation ratio, with its definition. The two latency
ratios differ by more than a factor of two, so an unlabelled figure invites the
wrong reading.**

| Definition | Ratio |
|---|---|
| Send path (sign + encrypt) | **52×** |
| Round trip (send + receive) | **23×** |
| Bandwidth | **3.3×** |

Figure 4.17 decomposes the cost by primitive.

![Figure 4.17](benchmark/results/fig13_crypto_escalation.png)

**Figure 4.17** — What escalation costs, decomposed by primitive, with the
wire-size consequence. The vertical axis is logarithmic; the escalation is
almost entirely the signature.

Three properties of this result are counter-intuitive and constitute the
reportable content.

**Verification is cheaper in secure mode.** FALCON-1024 verification at 0.049
milliseconds beats ECDSA P-256 verification at 0.043 — marginally — and both
are dwarfed by signing. The escalation cost is almost entirely a signing cost.

**The post-quantum key encapsulation is negligible in both modes**, at three to
six hundredths of a millisecond against a double-digit-millisecond signature.
The lattice key exchange is not the expensive part of post-quantum
vehicle-to-vehicle communication, which is the opposite of the intuition most
readers bring to the problem.

**The asymmetry matches the workload.** A vehicle signs its own beacon once and
verifies every neighbour's, so at ten neighbours the workload is approximately
ten verifications per signature. A signature scheme with a cheap verify is
therefore the correct shape, which is precisely the published rationale for
preferring FALCON to Dilithium (Table 4.33).

**Table 4.33 — Sign against verify cost on the Renesas RH850, from the
published reference [P]. This is the design justification for the signature
choice.**

| Scheme | Sign (ms) | Verify (ms) | Sign / verify |
|---|---|---|---|
| FALCON-512 | 3,324.37 | 49.14 | **67.7×** |
| FALCON-1024 | 7,016.86 | 95.70 | **73.3×** |
| Dilithium2 | 360.30 | 127.62 | 2.8× |
| Dilithium3 | 964.97 | 324.19 | 3.0× |
| Dilithium5 | 1,093.92 | 564.01 | 1.9× |

The honest counterweight is that FALCON pays for its cheap verify with a far
more expensive key generation — 15.7 seconds against Dilithium2's 126
milliseconds on the same part — which is why identity keys are generated once
per process and rotated on an epoch timescale rather than per message. The
design has to hold both facts simultaneously.

### 4.10.4 Projection onto automotive hardware

**No automotive hardware was available to this project at any point.** The
figures in this subsection multiply our measured operation counts by the
reference work's published per-operation times. They are arithmetic
projections, not measurements, and are tagged **[M] × [P]** accordingly — a
measured quantity of ours combined with a published one of theirs, with no
measurement of the target hardware anywhere in the product. No figure in this
subsection may be quoted as a measurement on automotive silicon.

**Table 4.34 — Projected MODE_SECURE load as a fraction of one core [M] × [P].
A vehicle signing its own beacons at the stated cadence, verifying ten
neighbours at the same cadence, plus one FALCON-512 epoch beacon per ten
seconds.**

| Target | Class | Send (ms/msg) | Receive (ms/msg) | Load at 10 Hz | Load at 2 Hz | Fits in one core at 2 Hz |
|---|---|---|---|---|---|---|
| Raspberry Pi 4 | Application cores | 30.07 | 0.68 | 0.37 | **0.08** | **yes** |
| Raspberry Pi 2 | Application cores | 136.06 | 5.00 | 1.87 | **0.38** | **yes** |
| Aurix TC375 LK | Automotive MCU | 5,242.33 | 171.05 | 69.76 | 14.14 | no |
| Renesas R7F7015032 | Automotive MCU | 7,139.62 | 218.73 | 93.60 | 18.99 | no |

Figure 4.18 presents the same projection.

![Figure 4.18](benchmark/results/fig14_hardware_feasibility.png)

**Figure 4.18** — Projected core load on four published automotive targets,
each mode costed at its own cadence. An arithmetic projection, not a
measurement.

**The conclusion this table exists to support is about the cadence, not the
hardware.** MODE_SECURE is transient — twenty to forty seconds per incident —
and throttles itself to two hertz by design. Costing it at the MODE_NORMAL ten
hertz overstates its load by a factor of five, and that is exactly how an
earlier version of this analysis concluded that FALCON-1024 "does not fit". At
the cadence the design actually uses, both application-core targets fit
comfortably within a single core; neither microcontroller does, which is why
the stated deployment target is an S32G-class network processor whose
Cortex-A53 cores sit between the two Pi rows.

One exclusion must be stated. ECDH key generation and exchange are omitted from
these projections, because the reference work publishes no ECDH figures and
substituting an estimate would contaminate a table whose entire value is that
every input is published. **Every load figure in Table 4.34 is therefore a
lower bound.**

Figures 4.19 and 4.20 give the full per-operation comparison across all four
targets and ours.

![Figure 4.19](benchmark/results/fig1_kem.png)

**Figure 4.19** — ML-KEM cost across the four published targets and our
reference build. Logarithmic scale spanning five decades.

![Figure 4.20](benchmark/results/fig2_signatures.png)

**Figure 4.20** — FALCON cost, same layout. Our column is present for scale
and never as a competing result; absolute times do not transfer between
hardware classes.

### 4.10.5 The maximum transmission unit consequence

MODE_SECURE's wire payload of **6,542 bytes** fragments into five datagrams on
a 1,500-byte Ethernet MTU, and still fragments on CAN-XL at 2,048 bytes, against
1,982 bytes in MODE_NORMAL.

This is a stated cost rather than a defect. It is the arithmetic consequence of
a FALCON-1024 signature plus hybrid key encapsulation material, and it cannot
be engineered away without changing the signature scheme. It is worth reporting
because the closest comparable precedent in the literature — a hybrid IKEv2
deployment on a TI TM4C1294 — deliberately kept its growth *under* the MTU to
avoid exactly this, and this system is well past it. Hypothesis H7 is therefore
supported on latency and load, and qualified on bandwidth.

---

## 4.11 Negative results: hypotheses tested and refuted

This section reports experiments that did not confirm what they were designed
to confirm. They are placed in the results chapter rather than an appendix
because they constitute a methodological contribution: four of the six were
refuted, and the refutations cancelled substantially more planned work than the
confirmations created.

### 4.11.1 Six attributions measured, four refuted outright

The runtime false-positive rate described in Section 4.7.4 was the subject of a
sustained attribution effort. Table 4.35 records every hypothesis, how it was
tested, and the outcome.

**Table 4.35 — Six explanations proposed and measured [M].**

| # | Hypothesis | How it was tested | Outcome |
|---|---|---|---|
| H4 | Receiver-relative features are out of distribution, because replay pairs senders and receivers never paired in the recording | Removed the six features, retrained as V1, re-ran at a matched threshold | **Refuted** — the false-positive rate was unchanged: 2.92/min against V0's 0.81–3.12/min |
| — | A frame-invariant `range_rate_error` would replace the pairing-dependent feature without losing detection | Offline AUC per class against the existing top feature | **Refuted** — loses eight classes to gain two; both apparent wins confounded by receiver staleness |
| H5 | The model memorised absolute map coordinates | SHAP attribution on the shipped booster, no retrain required | **Refuted** — `sender_pos_x/y` contribute 0.9% of the upward push despite ranking second and third by *split count* |
| — | The receiver's own state (staleness, queue depth) drives the false positives | Per-receiver correlation across runs | **Refuted** — the per-receiver allocation does not replicate across identical runs (r = −0.104) |
| H6 | A train-serve clock skew in `dt_sender` drives them | Both code paths read; feature importance measured; both distributions measured in identical buckets | **Confirmed** — Section 4.11.2 |
| — | False positives are a memoryless per-message process | Timestamp analysis of all 52 sweep false positives | **Refuted in mechanism, upheld in consequence** — they arrive in fleet-wide bursts but never repeat a pair |

The attribution that settled four of these is shown in Figure 4.21.

![Figure 4.21](benchmark/results/fig4_fp_attribution.png)

**Figure 4.21** — SHAP attribution of the false positives, measured on the
shipped booster and reported as false-positive push minus
correctly-classified-benign push. The two smallest bars are the load-bearing
ones.

**Table 4.36 — Share of the upward push on a false positive, by feature group
[M].**

| Feature group | Share |
|---|---|
| Physics consistency | 29.0% |
| Timing (the three `dt_sender` features) | 13.0% |
| Road geometry | 10.0% |
| Absolute position (`sender_pos_x/y`) | **0.9%** |
| Pairing-dependent (`relative_*`) | **0.1%** |

The two smallest entries in Table 4.36 did the most work. Absolute position at
0.9 percent refuted H5 and cancelled a planned V2 retrain that would have
dropped those features. Pairing-dependent features at 0.1 percent, combined
with the retrain result in the first row of Table 4.35, refuted H4 and
cancelled three planned harness rebuilds — scenario pinning and spatial
clustering — none of which could have changed a verdict, because no feature in
the deployed model depends on the sender-receiver pairing at all.

Two lessons generalise beyond this project.

**Split count is a poor proxy for influence on the decision.**
`sender_pos_x` and `sender_pos_y` rank second and third in the booster by the
number of splits they appear in, and contribute nine parts in a thousand of the
error. A feature-importance ranking based on split count would have sent this
investigation in exactly the wrong direction, and did, until SHAP was applied.

**Cheap gates before expensive commitments.** Three measurements costing
approximately two days of work replaced two model retrains and roughly a week
of harness engineering. The retrains would have produced a model; they would
not have produced an answer.

### 4.11.2 The confirmed cause: a train-serve clock skew

The `dt_sender` feature — the interval since that sender's previous message —
is computed from a **different clock** in training and at runtime, and the code
does not say so because both fields carry the name `rcvTime_ns`.

**Table 4.37 — The two clocks [M].**

| | Training | Runtime |
|---|---|---|
| Source of `rcvTime_ns` | The dataset's **simulated** receive time | `time.time_ns()` — **wall clock** |
| Character | A metronome | A smear: Redis queueing, CPU contention, scheduling |
| Fraction in the 0.8–1.25 s band | **99.6%** | **68–71%** |

At runtime, `dt_sender` therefore measures **system load**, not the replayed
data. Fourteen percent of runtime observations fall in a range training never
saw at all.

This would be a curiosity if the affected features were peripheral. They are
not. Table 4.38 gives their share of Stage 1's split gain.

**Table 4.38 — The three timing features in the deployed Stage 1 booster [M].**

| Feature | Share of split gain | Rank |
|---|---|---|
| `dt_sender_roll_mean` | 6.50% | 5 |
| `dt_sender` | 5.04% | 6 |
| `dt_sender_roll_std` | 1.54% | 19 |
| **Total** | **13.08%** | |

Figure 4.22 shows both distributions.

![Figure 4.22](benchmark/results/fig15_dt_skew.png)

**Figure 4.22** — The train-serve clock skew. Training is a metronome with 99.6
percent of intervals in a single bucket and a median of 1.0000 seconds; runtime
is a smear at 68 to 71 percent.

**This is a limitation of simulation-trained misbehaviour detection rather than
of this model.** The ETSI standard permits Cooperative Awareness Message
intervals between one hundred and one thousand milliseconds driven by vehicle
dynamics; the dataset uses a fixed one second, which is the slowest legal rate.
Any model trained on it will learn that inter-message timing is nearly
constant, and any deployment will violate that assumption immediately.

A mitigation was shipped — clipping `dt_sender` at thirty seconds — and it is
reported honestly as a practical no-op for the current model: 0.152 percent of
training samples and approximately zero percent of runtime samples exceed the
clip. It was retained because it bounds a tail that a real channel would
produce more often than this dataset does.

The remedy requires standards-compliant beacon schedules that a fixed-rate
dataset cannot supply, and is out of scope for this work. The limitation is
therefore reported as characterised rather than resolved, and is listed in
Section 5.4.

### 4.11.3 Compute: one thread is optimal, and more is monotonically worse

**Table 4.39 — Stage 2 forward-pass latency against PyTorch thread count at a
fixed one-CPU quota [M].**

| Threads | Stage 2 forward pass | Throughput | Throttle events |
|---|---|---|---|
| **1** | **1.6–1.7 ms** | 599–621 msg/s | **0** |
| 2 | 1.6–1.9 ms | — | 0 |
| 4 | 5.7–5.9 ms | — | — |
| 24 | 136.6–560.0 ms | 84–335× slower | 41–168 events, 76–243 s stalled |

![Figure 4.23](benchmark/results/fig16_thread_study.png)

**Figure 4.23** — Stage 2 latency against thread count at a fixed one-CPU
quota, on logarithmic axes. More threads is monotonically worse.

The cause is the one described in Section 3.11.2: `cpus: 1.0` is a bandwidth
limit rather than a CPU mask, so the container continued to report the host's
twenty-four cores and PyTorch sized its thread pool accordingly. The model is
far too small to amortise thread coordination, so one thread is optimal and
every increase is worse.

The magnitude at the worst affected configuration is severe: Stage 2 latency
fell from 5,077–5,354 milliseconds to 2.3 milliseconds, a factor of
approximately **2,300**; the busy fraction fell from 0.91–0.94 to 0.011; replay
discards fell from 877 to zero; and `dosAttack` detection rose from 0.6 percent
to 96.8 percent. **Every measurement taken under the misconfiguration is a
measurement of the misconfiguration and not of the detector**, and the affected
runs are identified in Section 4.12.6.

One further result is worth recording because it inverts an intuition. With the
thread cap in place, an *unconstrained* twenty-four-CPU container becomes the
**worst** configuration at 345 milliseconds, against a one-CPU container at 2.3
milliseconds — a hundred-and-fifty-fold gap in favour of the smaller budget.
Oversubscription is worse than an honest small quota.

## 4.12 Defects found, and the measurements they invalidate

Eight software defects were found during the project, each of which
invalidates some earlier measurement. They are reported in full because a
reader encountering an older figure from this project needs to be able to
determine whether it survives.

### 4.12.1 The replay wrap artefact

A replayed sender reaching the end of its recorded trace wrapped to row zero
and **teleported between 144 and 1,698 metres** — sixty-two to four hundred and
seventy times its median inter-message step.

Four of the V1 features are per-sender position deltas. Consequently **every
benign vehicle manufactured a position-falsification signature four to
seventeen times per twenty-minute run, in every run ever conducted** up to that
point. The defect was invisible because the only trace of a wrap was a
debug-level log line.

It was fixed by resetting the message identifier at each cursor rewind and
treating a decrease in that identifier as a trajectory-session boundary.
**Invalidates:** the false-positive counts of every run before the fix.

### 4.12.2 The replay trace-length defect

Senders were filtered for eligibility on their **pre-deduplication row count**
and the **post-deduplication trace** was then delivered. Because the flattened
table carries one row per receiving vehicle (Section 3.1.1), the inflation
factor equals the number of vehicles in range — a property of the map, measured
between 2.3× on `highway_2` and **69.4× on `highway_7`**.

A threshold of fifteen rows therefore excluded nothing on the dense scenarios.
Senders delivering as few as **one** message passed it, Stage 2 could never
fill a window for them, and the container reported subtype `unknown` forever.
The sender draw is deterministic, so this reproduced exactly on every run and
looked like a stable property of the system rather than a defect.

**This, and not sampling variance, is the real cause of `zeroSpeedReport`
naming at zero to one percent** in earlier runs. **Invalidates:** every run
before the fix is not sender-for-sender comparable with any run after it.

### 4.12.3 The federated scaling mismatch

The replay buffer stored **unscaled** feature windows, so federated training
saw `sender_pos_y` values around 454,574 while inference served the same
feature at approximately zero. The scaling step had been specified in the
design and never implemented, and nothing compared the two paths.

Fixed by giving Stage 2 preprocessing exactly one definition, shared by the
trainer and the detector. **Invalidates: all federated learning metrics
recorded before the fix.**

### 4.12.4 Dropout on the live detector

Calling `fit()` left the shared Stage 2 model in training mode, so dropout at
probability 0.25 remained active on the live detector. Fixed by guarding the
shared model behind a lock and keeping it in evaluation mode permanently.
**Invalidates: all federated learning metrics recorded before the fix**, the
same set as Section 4.12.3.

### 4.12.5 The Krum tie artefact

This is the defect with the largest effect on a headline result.

An attacker configured not to poison in a given round returned
`list(parameters)` — the unmodified global model. All abstaining attackers in a
round therefore submitted byte-identical vectors, sat at pairwise distance
zero, and the round was rejected as tied. A binomial model on **attacker count
alone** predicts every observed sweep cell within two percentage points, which
is the signature of an artefact rather than a phenomenon.

**Invalidates: every Krum validity figure recorded before the diagnosis**, all
of which are dominated by the artefact rather than by Byzantine robustness. The
previously published validity series of 62.7, 8.0, 6.1, 0 and 0 percent **must
not be quoted**. Re-run
with the probability axis removed, validity is **95.9 percent** with zero
poisoners selected in 679 rounds. **True robustness had been understated, not
overstated**, which is an unusual direction for a measurement error and worth
recording as such.

The axis itself was retired in consequence: the attacker now refuses to start
unless it poisons in every round, and stealth is expressed through the
magnitude parameter of equation (3.12) instead.

A secondary finding survives the correction. A genuine broadcast-convergence
effect does tie rounds when the attack mix is narrow, because replay buffers
converge across vehicles under Redis broadcast; it accounts for approximately
**4.1 percent** of rounds at current settings, not the 37.3 percent it was
originally credited with. Any experiment supporting a federated claim therefore
requires at least three distinct attack classes, which is why Table 3.10 pins
four.

### 4.12.6 PyTorch thread pool sizing

Described in Section 4.11.3. **Invalidates:** every measurement taken under the
`constrained` CPU allocation before the thread cap was added.

### 4.12.7 A pass-through with an empty default

A Docker Compose pass-through rendered as `"${REPLAY_SUBSET:-}"`, which **sets**
the variable to an empty string rather than leaving it unset. Python's
`os.environ.get(NAME, default)` applies its default only when the name is
**absent**, so the empty string was passed through and every vehicle container
died at generator construction while attacker containers, which took a
different code path, ran normally.

The test suite's nine hundred and nine checks all passed, because no test
executed the real start-up path under the environment that Compose actually
renders. Fixed by reading such settings as `os.environ.get(NAME) or default`,
by a test that asserts the pattern, and by a further test that runs the real
start-up path under the rendered Compose environment.

**Invalidates:** nothing measured — the defect was caught by a smoke run before
any result depended on it. It is reported because it is the thirteenth instance
of the configuration-duplication failure described in Section 3.11.3, in a
variant not previously seen: the copy that was *missing entirely*.

### 4.12.8 Unrecorded measurement provenance

Three separate records of cryptographic latency existed simultaneously,
disagreeing by up to sixty percent on FALCON-512 signing, and **none recorded
the machine it was measured on**. They could not be adjudicated.

A fourth run with full provenance resolved it. That run is **2 to 2.5 times
faster on every primitive, uniformly**, while every key size and both wire
payloads are byte-identical to the previous record. A uniform speed-up with
identical sizes is a different *machine*, not different code. The earlier
records were measured elsewhere and did not say where.

The shipped record is now the run described in Section 4.10, on `Harsha-3`,
which is the same host that produced every runtime figure in this report — the
first time this project's cryptographic and runtime sections describe one
machine. The three earlier records are retained rather than deleted, since a
number whose source cannot be checked is precisely the failure being corrected.

**Invalidates:** the earlier crypto latency figures, though notably **no
qualitative conclusion changed**. Escalation costs one to two orders of
magnitude in signing latency and 3.3× in bandwidth, verification is cheaper in
secure mode, and the key encapsulation is negligible, in all four records. The
disagreement was always about the host and never about the system.

### 4.12.9 Five published figures corrected after publication

Five further corrections arose not from software defects but from figures that
were wrong at the point of reporting. Two came from typed tables drifting from
their sources; the remaining three came from a measurement taken under the
wrong conditions, a metric that could not report a bad number, and a record
that disagreed with reality while nothing checked.

The **CaTch comparison** was quoted for a considerable period as "better on
twelve of fourteen, mean F1 0.771". That figure was internally consistent with
a per-class table that had itself gone stale: ten of its fourteen rows matched
neither V0 nor V1, having been transcribed from an intermediate training run.
Regenerating the table from the data module gives the figures in Table 4.9. The
entire difference is two rows — `positionMirroring`, recorded as a loss and
actually a small win, and `trafficCongestionSybil`, excluded entirely and
actually a 37.1-point gain through the offline classifier.

The **five-family collapse** was published as accuracy 0.9566, macro F1 0.8485
and weighted F1 0.9519. Those figures were computed by re-indexing the
confusion matrix with the canonical class-name ordering, but the matrix is
indexed by the **artifact's own label ordering**, and the two differ in their
final two entries. `zeroSpeedReport` (6,217 rows, a speed-falsification class)
was therefore collapsed into `DoS_Sybil`, and `trafficCongestionSybil` (8,000
rows) into `SpeedFalsification`. The arithmetic closes exactly in both
directions. The corrected figures are those in Table 4.7. The error moved the
headline by 0.07 percentage points, which is why it survived; it moved two
family supports by thousands of messages, which is where it was eventually
visible.

Both were caught by building a **second implementation** that read the source
independently and disagreed with the first. That is the general remedy adopted
in consequence: every table in the companion evidence pack is now generated
from a data module rather than typed, and the report and the pack call the same
generator.

The **runtime naming of `trafficCongestionSybil`** was reported for a full
release cycle as *naming not applicable, family accuracy 100 percent*. The
reasoning was that Stage 2 structurally cannot emit the class (Section 3.6.3),
so measuring exact naming would measure the taxonomy rather than the model, and
that the family assignment was therefore correct by construction. Both halves
were wrong, for one reason. **"Many phantom identities, one message each" is a
property of the dataset, not of the harness.** In every run before the
multi-identity attacker of Section 4.9.4 existed, the attacker replayed every
Sybil-derived row under its *own single identity*, so the receiver saw one
continuous sender, the per-sender window filled normally, and Stage 2 named the
traffic — 97.5 percent of verdicts were named, and 79.4 percent of those were
placed in `SpeedFalsification` against the true family `DoS_Sybil`. The
measured values are **0 percent exact and 20.1 percent family**, against a
reported 100 percent. Two consequences follow and both are load-bearing. Every
class is now scored from what was actually logged, with the structural
explanation carried as metadata rather than substituted for the measurement.
And **runtime `trafficCongestionSybil` figures are excluded from every
aggregate in this report**, because they describe a single-identity replay of
Sybil-derived kinematics and not a Sybil attack; the two modes are never
combined. The general fault is worth naming: a metric that *cannot* report a
bad number is not a metric, and this one was unfalsifiable by construction,
which is exactly why it concealed a 79 percent misnaming for so long.

The **Krum de-duplication speed-up** was published as 1,485 milliseconds saved
per round at fleet ten, and 1.7 to 3.9 hours across the sweep campaign. The
benchmark measured a **cold first call**, including library and allocator
warm-up, and was inflated roughly eightfold. Measured warm, the saving is
**82 milliseconds per round at fleet ten and 426 milliseconds at fleet twenty**
— the latter still 46 to 57 percent of Krum's own cost, so the optimisation is
real and only its magnitude was wrong. It was caught arithmetically rather than
by re-measurement: the live run completed 590 rounds in 600 seconds against 566
recorded, a 4 percent improvement, and a saving of 1.4 seconds on a round of
roughly one second cannot produce a 4 percent change because it cannot be paid
at all. The guard is a rule rather than a test — **benchmark warm, or the
number measures the allocator**.

The last is the smallest and the most ordinary. The benchmark harness printed
**"not run"** for the shared-protocol comparison of Section 4.9.5 at a point
when that sweep had already been executed twice. The record and the reality had
diverged and nothing compared them. It was caught by reading the output of the
tool whose job was to report it. The remedy was structural: the sweep results
have a single home module, the harness imports it rather than restating it, and
a test fails if any of those figures stops being printed.

### 4.12.10 The cryptographic hardening pass

A dedicated security audit of the cryptographic layer found ten further
defects, all fixed. They are reported together because several are of a kind
that a functional test cannot reach: the system worked correctly throughout,
and in three cases the property being claimed was simply not operative.

**Table 4.40 — Ten cryptographic defects found by audit and fixed [M].**

| # | Defect | Consequence | Fix |
|---|---|---|---|
| 1 | **The epoch beacon was write-only** — published by every vehicle, subscribed to by none. The verification routine was reachable only from tests | The property bounding a classical-signature break to one epoch was **inert from the moment it shipped** | Vehicles now subscribe and verify |
| 2 | The beacon endorsed only the classical signing key | The secure-mode identity was unanchored and could not be rotated | The beacon now endorses the post-quantum signing key as well |
| 3 | The blacklist was keyed on the *rotating* per-message key | An attacker could shed a blacklist entry simply by rotating | Keyed on the stable post-quantum root, falling back to the raw signing key where no beacon has been seen |
| 4 | Per-identity state grew without bound | 70 MB per day at ten peers, **1.4 GB per day at two hundred**, against a 2 GB container limit | Bounded ring of nine generations per root — 347 KB at ten peers, 6.8 MB at two hundred, constant |
| 5 | Signing blocked the asyncio event loop | 73 ms on the modelled target, or 42 percent of wall-clock time | Dispatched to an executor; verified that the library releases the interpreter lock |
| 6 | Shared cryptographic state raced once signing moved off the loop | **Measured: sixteen threads produced sixteen distinct epochs** where one was intended | A reentrant lock scoped to cache access |
| 7 | Message cadence was emergent and hardware-dependent | 5.78 Hz on one modelled target, 4.30 on another, 8.26 on the development host — the cadence was a property of the hardware rather than the design | Explicit 10 Hz normal and 2 Hz secure, with elapsed-time compensation |
| 8 | No replay protection | A captured message verified indefinitely | Signed timestamp with a ±30 second window |
| 9 | No wire-format version field | A beacon format change would have failed silently across a mixed fleet | Explicit version with loud rejection on skew |
| 10 | Rotation activated keys *before* beaconing them | A window existed in which peers had no binding for the key in use | Two-phase: prepare, beacon, then commit |

Defects 1 and 7 deserve individual comment because both invalidate claims
rather than merely degrading behaviour.

**Defect 1 is the most instructive in this report.** The epoch beacon exists to
bound the exposure of a broken classical signature (Section 3.8.4). Every
vehicle published one correctly and none consumed one, so the mechanism was
present, tested in isolation, and doing nothing. Any claim about
quantum-forgery resistance made before this fix was describing code that ran
but had no consumer. A unit test passed throughout, because the unit worked;
what was missing was any test that a *second* party acted on the output.

**Defect 7 changes how earlier throughput figures must be read.** Before the
cadence was made explicit, the message rate was whatever the hardware happened
to sustain, which differed by nearly a factor of two between modelled targets.
Any earlier measurement of load or of detection rate per unit time is therefore
partly a measurement of the host.

## 4.13 Threats to validity

**Construct validity.** The offline and runtime evaluations use different
operating points, and a reader who conflates them will draw a false conclusion
about degradation from bench to deployment. Every figure in this report is
labelled accordingly. Runtime recall is not derivable at all (Section 4.7.2),
so no aggregate recall claim is made anywhere.

**Internal validity.** Eight defects were found that invalidated earlier
measurements, and there is no guarantee that a ninth does not remain. The
mitigations are the parity test of Section 3.3.3, the configuration-agreement
tests of Section 3.11.3, and a suite of 1,949 automated checks across 50 files.
The most useful of these is the least glamorous: six of the eight defects were
found by reading code or logs rather than by a failing test, so the suite grew
a guard *after* each rather than preventing it.

**External validity.** All results derive from one dataset, generated by one
simulator, on four scenarios, with the runtime experiments pinned to a single
scenario. The timing artefact of Section 4.11.2 is direct evidence that at
least one property of the deployment environment is inherited from the
simulator rather than from vehicular reality. Nothing in this report should be
read as a claim of generalisation beyond VeReMi NextGen.

**Channel validity, and a deliberate choice behind it.** Every runtime
experiment ran with the propagation model **disabled**, so each vehicle
received every other vehicle's transmissions regardless of separation and no
packet was ever lost. A channel model was built and is available: its
communication range of **333 metres is measured**, read off the dataset's own
delivered sender-receiver-message geometry, where three million and 4.7 million
pairs both cut off at exactly that distance; the packet-delivery shape within
range — flat to 150 metres, then a cosine-squared roll-off — is estimated
rather than measured. It is off by default for a reason that is not
conservatism. **The range gate can only test the position a sender claims,
because the dataset publishes no ground-truth position.** For benign traffic
the claimed position is the true one and the gate behaves correctly. For a
position-falsification attacker it does not: such an attacker is physically
close and transmits a distant false position, so a gate reading the claim would
discard exactly the traffic the detector is best at identifying, and position
falsification is this work's largest attack family. Enabling the range gate
would therefore silently suppress the attacks being measured. The two
components are consequently separate switches — distance-independent packet
loss is safe to enable, distance-dependent range gating is not — and correcting
this properly requires a dataset that publishes ground-truth positions
alongside claimed ones. The practical consequence for this report is that the
runtime detection rates are measured under full connectivity and would fall
under a realistic channel, while the false-positive rates are measured over
more received traffic than a real receiver would see.

**Conclusion validity.** The runtime false-positive rate varies by a factor of
220 with attack mix at a fixed threshold (Section 4.7.4), so it is reported as
a range with its configuration and never as a scalar property of the model. The
federated results derive from a single scenario at a fixed poison strategy
(label flip); other poisoning strategies were not tested.

**Measurement precision.** Runtime evidence is reconstructed from container
logs, and for every run reported here those logs are timestamped to **whole
seconds** by the application logger. The container platform records a
nanosecond timestamp per line, but the capture command discarded it and the
analyser's timestamp pattern had no fractional-second field, so either alone
was sufficient to lose it — which is why both were corrected together, the
capture now requesting timestamps and a single shared parser reading them at
nanosecond resolution. That correction was verified to change no reported
figure, and it does not retrofit: the runs below predate it. The
consequence is that ordering *between* containers inside any one second is an
artefact of how the log was captured rather than a measurement — and the
condition is universal, not marginal: **every one of the 108,250 timestamped
lines in the reference run shares its second with lines from another
container**, the busiest second holds 351 lines across eleven containers, and
118 verdicts, 2.25 percent of the total, fall in a second containing a campaign
boundary.

The exposure was measured rather than assumed. Each second was re-ordered at
random while preserving every container's own internal sequence — exactly the
freedom a finer timestamp would remove — across five independent seeds, with
the full analysis repeated each time. **The headline tier does not move at
all**: verdict count, true positives, false positives, precision and the
naming histogram are identical under every re-ordering, as are the campaign
counts. Only campaign-attributed quantities shift, and they shift by
**at most 0.71 percentage points** on per-class detection rate and **0.30
percentage points** on naming accuracy. Per-class runtime detection rates in
Table 4.15 should be read with that ambiguity in mind; no other figure in this
report is affected. For scale, the same table already reports a spread of 69.6
to 92.7 percent across cells for a single class, and Section 4.7.4 reports the
false-positive rate varying by a factor of 220 with attack mix — the
measurement ambiguity sits an order of magnitude below variation the results
already carry. The precision cannot be recovered for the runs reported here,
since the nanosecond record existed only inside the container platform's own
log store and did not survive teardown.

![Figure 4.24](benchmark/results/fig29_log_ordering.png)

**Figure 4.24** — What the ordering ambiguity leaves untouched, and what
it moves. The ambiguity is total rather than marginal — every one of the
108,250 timestamped lines shares its second with another container — and its
consequence is nonetheless confined to campaign-attributed quantities and
bounded below one percentage point.

**Hardware validity.** No automotive hardware was ever available. Every figure
in Section 4.10.4 is arithmetic, and the AURIX TC4Dx — the part whose
post-quantum accelerator is most relevant to this workload — is modelled by
clock-scaling a different part in the same family and receives **no credit for
its accelerator at all**, which makes that column a worst-case lower bound
rather than a prediction.

---

# 5. Concluding Remarks

## 5.1 Conclusion

This work built and measured a vehicular misbehaviour detection system in which
three concerns normally studied in isolation operate simultaneously: a
two-stage learned detector, federated training of that detector under a real
adversary, and hybrid post-quantum cryptography protecting every message the
detector examines. The system runs as Docker containers over Redis
publish-subscribe, with no shared gateway and no central cryptographic manager;
every detection verdict, every cryptographic escalation and every blacklist
entry is a decision an individual vehicle makes alone.

On the detection task, the cascade achieves a higher per-attack F1 than the
dataset authors' own reference detector on **fourteen of fifteen attacks**,
raising the mean from 0.389 to 0.765, while solving the strictly harder problem
of naming the attack rather than merely detecting it, and while operating at a
single global threshold against a baseline whose thresholds were tuned per
scenario. Against that baseline's *best* scenario for each attack — the most
hostile framing available — it remains better on twelve of fifteen. Deployed
across six penetration and fleet-size configurations, it produced 156,763
verdicts with fifty-two false positives, precision between 0.9990 and 1.0000,
and no dropped messages.

On the federated task, Krum selected a poisoned update **zero times in 3,516
scored rounds** spanning two orders of magnitude of attack magnitude, and the
score separation scaled linearly with that magnitude to five significant
figures. Against nine uncoordinated attackers and a single honest client, the
honest client was selected in all 186 rounds — not because Krum's guarantee
holds, which at that attacker count it does not, but because independent
perturbations form a shell about the honest update, leaving it the argmin. The
geometric prediction of 1.3550 for the score ratio was measured at 1.3517.

The system's most informative federated result, however, is a failure. Nine
attackers configured to produce byte-identical updates scored **exactly 0.0000
against the honest client's 189**, and Krum's selection rule would have chosen a
poisoner in every round. What prevented model corruption was not the robustness
rule but two structural availability checks, neither designed for this attack.
The correct characterisation is therefore that coordinated poisoning of this
form is a **denial-of-service attack against the federated channel rather than
a model-corruption attack**: the model cannot be steered this way, and learning
can be halted completely.

The learned half of the system contained a failure of its own, and finding it
required a control run rather than a better metric. Continual on-device
training silently destroyed the classifier it was meant to maintain: because a
vehicle has no ground truth, Stage 2 fine-tunes on its own confident
predictions, so a class it became uncertain of never re-entered the replay
buffer, was never trained on again, and was lost. The effect is a **collapse of
the output space, not a gradual drift** — every configuration that trained
emitted between 3.9 and 5.4 effective labels whether it was shown four attack
classes, eight or nine, against 11.27 for a frozen control. Detection,
precision, false-positive counts and every aggregation result were unaffected
throughout, which is precisely why it went unnoticed, and it also means the
penetration sweep's naming figures cannot distinguish a collapsed classifier
from a healthy one. A rehearsal anchor of ground-truth windows shipped in the
image restores the output space to **10.75 effective labels** against a
criterion registered before the validating run, reproduced independently on a
shorter run with a class mix drawn at random. The anchor restores what
self-training removed; it does not improve on the frozen model, and one class
remains below it as a characterised cost.

On the cryptographic task, every primitive is real rather than simulated, key
sizes match the published reference to the byte, and the measured cost
decomposition contradicts the usual intuition in three ways — verification is
cheaper in the post-quantum mode than in the classical one, the lattice key
encapsulation is negligible in both modes, and the entire escalation cost is
signing. Projected onto published automotive hardware at the cadence the design
actually uses, both application-core targets fit within a single core.

Hypotheses H1, H2, H6 and H7 are supported. H3 is supported on two axes and
shown to be incomplete on a third. H4 and H5 are refuted.

## 5.2 Findings

Seven findings from this work are stated separately because each is
transferable beyond it.

**Detection, not naming, is the bottleneck in a cascade of this shape.**
Eighty-five percent of all classification errors occur at the binary gate and
five percent at the subtype classifier. A sixteen-fold asymmetry of this kind
determines where further effort should go, and it is invisible in any headline
accuracy figure.

**Macro and weighted averages disagree by 16.8 points on this data, and the
disagreement is the result.** Two attack classes fail outright, both are large,
and a support-weighted average conceals them behind 578,792 benign messages.
Any evaluation on VeReMi NextGen that reports only a weighted figure is
overstating its detector.

**A Byzantine-robust aggregation rule can be defeated by coordination without
being defeated by magnitude or penetration.** Krum's score separation is
enormous against independent poisoners at every magnitude tested, and exactly
zero against coordinated identical ones. Robustness measured along one axis
does not transfer to another, and the axis that matters here is one the
original robustness analysis does not consider.

**A detector trained on simulated timing inherits the simulator's clock
discipline as a feature.** The dataset's fixed one-second beacon interval
places 99.6 percent of intervals in a single bucket; deployment produces 68 to
71 percent, with fourteen percent of observations in a range training never
saw. Three features built on that quantity carry 13.08 percent of the gate's
split gain. This is a general hazard for any misbehaviour detection system
trained on simulator output, not a property of this model.

**Split count is a poor proxy for a feature's influence on the decision.** The
two features ranking second and third by split count contribute nine parts in a
thousand of the false-positive push. Acting on the split-count ranking would
have prompted a retrain that could not have helped, and the SHAP measurement
that established this cost approximately two days against the week of work it
cancelled.

**Sweep a parameter rather than reasoning about it.** Two incorrect claims in
this project's history were produced by argument where measurement was
available and cheap: a predicted parity point for the poison magnitude that was
wrong by a factor of forty-six because it used the wrong tail statistic, and an
assertion that lengthening the consequence-gate window would destroy precision,
when measurement showed the window to be entirely inert on the standard attack
mix. Both were refuted by sweeps taking minutes on data already on disk.

**A measurement without recorded provenance cannot be adjudicated against
another.** Three cryptographic latency records disagreed by up to sixty percent
and none named its host; the disagreement was resolvable only once a fourth run
recorded the machine, the library versions and the sample count. The resolution
was not that one record had been right.

## 5.3 Further study and research

Four directions are supported by the evidence in this report, listed in the
order that evidence supports them.

**Standards-compliant beacon schedules.** The confirmed cause of the runtime
false-positive rate (Section 4.11.2) is a timing distribution that the dataset
cannot produce. Repeating this evaluation on traffic generated with ETSI-
compliant variable beacon intervals would establish whether the detector's
timing features are genuinely informative or are an artefact of the
simulator's metronome. This is the single highest-value experiment not
performed here, and it requires new data generation rather than new modelling.

**An aggregate identity-rate signal.** Section 4.9.4 establishes by exhaustive
parameter sweep that no setting of a per-sender consequence gate defends
against multi-identity Sybil, because the adversary sets the timescale. The
named remedy is a signal keyed on something other than the sender identity —
specifically the rate of distinct *new* identities observed per receiver per
unit time — operating alongside the per-sender gate rather than replacing it.
The measurement that shows per-sender evidence cannot substitute is already in
hand; the mechanism is not implemented.

**Measurement on automotive silicon.** Every hardware figure in Section 4.10.4
is arithmetic. The single most valuable missing datapoint in this work is the
throughput of the AURIX TC4Dx's hardware post-quantum accelerator, because that
part's entire value proposition is the accelerator and this work's projection
gives it no credit for it. A measured figure would either confirm the
feasibility argument on real automotive hardware or refute it, and no amount of
further modelling can substitute.

**Byzantine robustness beyond label-flip poisoning.** All federated results
here use a single poisoning strategy. Gradient-inversion, backdoor and
model-replacement attacks exercise different properties of an aggregation rule,
and the coordination result of Section 4.9.3 suggests that the axes along which
a rule is robust are not obvious in advance.

**Privacy-preserving identity rotation, which this design cannot currently
accommodate.** Real deployments rotate pseudonyms so that a passive observer
cannot track a vehicle across a journey, and this system does not. The omission
is deliberate rather than unfinished: the components needed to build it are
already present — the trajectory-session boundary detected for the replay fix
of Section 4.12.1 supplies a natural rotation point, the signing key already
serves as the identity anchor, and identity eviction already exists. It was not
built because **rotation destroys per-sender state by design, and this detector
depends on per-sender state throughout**. The inter-message interval, the
position deltas, the fifteen-message window and the accumulation of the
consequence gate all key on sender identity, so an adversary who rotated
frequently would sit permanently inside a cold-start window and would never
accumulate the three detections that a consequence requires. This is not an
implementation obstacle but a genuine tension between privacy and detectability
in vehicular networks, and resolving it — a detector whose evidence survives a
pseudonym change, or a rotation schedule that preserves enough continuity to be
detectable while remaining unlinkable to an observer — is a research question
in its own right rather than a task remaining in this one.

Two further directions are noted as available but lower value. Stage 1 recall
is the binding constraint on every downstream number (Section 4.2.2), so any
architecture change should target it rather than the subtype classifier. And
the fifteen-message window of Stage 2 was fixed early and never varied; a sweep
would establish whether it is near-optimal or merely adequate.

## 5.4 Shortcomings

The limitations of this work are stated in full, including two observations
that are reported as unexplained.

**On-vehicle continual training collapses the classifier's output space, and
the collapse is not a function of session length.** Every runtime naming figure
in this report comes from a session of at most 566 aggregation rounds. A 1,114-round session
degraded exact naming to near zero on three classes while detection, precision
and the aggregation defence held. A control run with local fine-tuning disabled
identifies the cause: at 4,954 rounds, four and a half times the degraded
session, all three classes held at 97 percent exact naming and none regressed.
Elapsed time and message volume are therefore excluded.

The mechanism is a collapse of the output space rather than a gradual drift.
Measured on the round axis, the degraded session shows no downward trend, and
one class is already failing at the earliest interval in which it can be
observed; what distinguishes it is that four labels absorb 95.5 percent of its
verdicts, against a normalised output diversity of 0.51 versus 0.98 for the
frozen control. **There is accordingly no threshold to report, and the two
session lengths should not be read as bounding one.**

The effect is an absolute ceiling on the output space, and the penetration
sweep's own logs establish it. Measured across all six sweep cells and the three
later runs, every configuration in which vehicles fine-tuned locally emits
between 3.9 and 5.4 effective labels, whether it was shown four attack classes,
eight, or nine; the single configuration in which they did not emits 11.27 from
thirteen. The classifier does not lose a proportion of its vocabulary, it is
held to roughly four or five labels regardless of what it is asked to
distinguish.

**This bounds what the sweep's naming figures can support, and they are
accordingly superseded.** Those runs pinned four attack classes. A classifier
collapsed onto exactly those four and one that genuinely discriminates all
sixteen emit the same labels on that traffic, so the 86 to 99 percent naming
recorded there is consistent with either and does not by itself demonstrate a
healthy classifier. **The naming figures quoted in this work therefore come from
the ten-class validating run of Section 4.8, not from the penetration
sweep.** The sweep's detection rates, precision, false positive counts and
aggregation results are unaffected and stand as reported, since none of them
depends on which subtype label is attached to a verdict.

Round count is separately refuted by a natural experiment the sweep already
contained. One attack class occupies a different position in each cell, and
scores 86.9 percent at a mean of 416 rounds, 87.0 percent at 429, and 10.7
percent at 239 — healthy late, destroyed early. In the cell where it failed it
was absorbed into a neighbouring class in 68 percent of its verdicts, which is
one label being displaced from a four-label output space; why that cell and not
another at a comparable position is not explained here.

**The mitigation, and what it does not reach.** The cause is the confidence
gate on self-labelled training data, and the remedy is rehearsal against the
original training set; both are reported in Section 4.8, together with the
validating run and its pre-registered criterion. What belongs here is the
residue. The control does not separate the local gradient step from the
aggregated update, because disabling training removes both. The anchor's mixing
ratio is a registered parameter that has never been swept. And the recovery is
not complete: one class reaches 53.3 percent exact naming against 97.2 for the
frozen model, losing 41 percent of its verdicts to a class the anchor keeps
available but which that attack mix never presents — the intended widening of
the output space producing an unintended competitor, reported as a
characterised cost rather than resolved.

**The federated attack detector is blind above twenty percent adversarial
penetration, and the bound is exact.** It names a client adversarial when that
client's aggregation score exceeds the round mean by two standard deviations. A
group of k identical outliers among n samples has a z-score bounded above by the
square root of (n-k)/k, however extreme those outliers are, because they set the
mean and the deviation they are then measured against. At twenty clients and
five adversaries that bound is 1.73, below the threshold of two, and the
detector flagged nothing in 1,283 rounds. Replaying the rule over the recorded
scores confirms a step: every threshold at or below 1.7 flags 100 percent of
adversaries with no false flags, and the transition sits between 1.72 and 1.74,
matching the analytic bound to three decimals. The earlier run that did name its
adversaries sat at exactly twenty percent, where the bound equals the threshold
— the boundary case, which is why this went unnoticed. **The remedy was chosen by measurement rather than argument.** Four candidate
rules were replayed over 2,801 rounds of recorded scores spanning twenty to
ninety percent penetration. Ranking the clients and flagging the top f achieves
perfect recall everywhere and is nonetheless useless, because it flags f clients
every round by construction — its perfect score is an artefact of every recorded
run having exactly as many adversaries as the assumed count. Thresholding on the
median plus five scaled median-absolute-deviations (Figures 5.1 and 5.2) is
the only candidate that
beats the shipped rule on both axes at once: full recall at twenty and
twenty-five percent, where the shipped rule reaches 49 and 0, with roughly half
the false accusations on an honest fleet. The reason is structural — the median
and the deviation-of-deviations each tolerate up to half the sample being
corrupt, which is exactly the property a mean and a standard deviation lack.
That rule is now the default; the previous one remains selectable so earlier
results can be reproduced exactly, and detector figures from before and after
the change are therefore not comparable.

![Figure 5.1](benchmark/results/fig27_zscore_ceiling.png)

**Figure 5.1** — Why the shipped rule was blind by arithmetic rather than
by mistuning. *k* identical outliers among *n* clients cannot exceed a z-score
of √((*n*—*k*)/*k*), because they set the mean and the deviation against
which they are then measured. At twenty clients and five adversaries that bound
is 1.7321, below the shipped threshold of 2.0, so the detector cannot fire at
all. The only earlier run to exercise it sat at exactly twenty percent
penetration, where the bound equals the threshold — which is why it caught
two of two there and none of five at twenty-five percent.

![Figure 5.2](benchmark/results/fig26_detector_rules.png)

**Figure 5.2** — Four candidate rules replayed over 2,801 archived
aggregation rounds spanning twenty to ninety percent penetration, at no
experimental cost. Two panels rather than two axes: recall is a proportion of
adversary-rounds and false accusations are a count of honest client-rounds, and
placing them on one scale would let the ranking rule appear to win. That rule is
disqualified rather than merely expensive — it flags a fixed number of
clients every round by construction, so its perfect recall is an artefact of
every archived run containing exactly that many adversaries.

Two cases resist any threshold and are reported as such. Coordinated poisoning
inverts the sign: adversaries submitting one identical update sit at zero
pairwise distance and score zero, so they are the low group and every
high-outlier rule accuses the honest client instead. That case is already
refused structurally, by the duplicate-collapse guard, before any threshold is
consulted. And at ninety percent penetration the adversarial margin over the
honest client is smaller than the natural spread within an honest fleet, so no
score-based rule can separate them.

**This affects only the naming of adversaries, never resistance to them:** the
aggregation rule selects a minimum rather than testing a z-score, and it
selected an honest client in every round of every run reported here.

**No automotive hardware measurement exists.** Every figure describing
automotive targets is published, reported by a vendor, or estimated by
arithmetic, and each is tagged accordingly. The system has never executed on
automotive silicon. The AURIX TC4Dx column in particular is modelled by
clock-scaling a different part of the same family, with no credit given for its
post-quantum accelerator, making it a worst-case lower bound rather than a
prediction.

**Runtime recall is not derivable.** Vehicles log the verdicts they issue, not
a denominator of attacker messages they received and failed to flag. Per-class
detection rate is derivable and is reported; no aggregate runtime recall is
stated anywhere, and where a recall figure is required, Stage 1's offline test
recall of 0.7172 is quoted and identified as offline.

**The runtime false-positive rate is characterised but not resolved.** It
ranges from 0.55 to 0.71 per vehicle-minute under a fixed attack mix, and
varies by a factor of 220 with attack composition at a fixed threshold. Its
cause is measured on both sides (Section 4.11.2) and its remedy is out of
scope. The consequence gate mitigates its effect on actions without reducing
the verdict rate at all.

**The consequence layer does not defend against multi-identity Sybil.**
Detection works — 99.7 percent of verdicts were correctly reported as
gate-only — and the consequence layer produced zero blacklists. This is a
measured limitation with a named and unimplemented remedy, not an omission.

**Sybil provisioning is not modelled.** The phantom identities share one
process, one key pair and one Redis connection. The experiment reproduces the
detection-side structure of the attack only; obtaining many valid credentials
from a certificate authority is a public-key-infrastructure problem that this
work does not address.

**MODE_SECURE fragments the maximum transmission unit.** Its 6,542-byte payload
requires five datagrams at a 1,500-byte Ethernet MTU and still fragments on
CAN-XL. This is a stated cost of the FALCON-1024 signature plus hybrid key
material rather than a defect, and it cannot be removed without changing the
signature scheme.

**Identity rotation is implemented and unit-tested but never validated end to
end.** ECDSA and FALCON-1024 identity keys rotate every three to four epoch
beacons; the FALCON-512 root does not rotate. The mechanism has never been
exercised in a multi-container run.

**Generalisation is unestablished.** All results derive from one dataset, one
simulator and four scenarios, with runtime experiments pinned to a single
scenario. The timing artefact is direct evidence that at least one property of
the deployment environment is inherited from the simulator.

**There is no public-key infrastructure, and this is the foundational
limitation.** The signing key is self-certifying: anyone can mint a key pair
and be a "legitimate" sender. The epoch beacon binds leaf keys to a root, but
nothing binds a root to a real vehicle. A blacklisted attacker who mints a
fresh root is, to this system, simply a new vehicle. **Every identity claim in
this report rests on that gap**, including the blacklist, the consequence gate
and the Sybil result. It is an open problem in vehicular networking generally
and most work assumes an external certificate authority; this work does the
same, and states it rather than assuming it silently. It is also the reason the
Sybil provisioning limitation above is a scope boundary rather than an
oversight — with no PKI, provisioning is not a modelled cost.

**There is no insider confidentiality, by construction.** Every vehicle holds
the same broadcast key material, so any fleet member — including an attacker
container — can decrypt all basic safety message traffic and all federated
weight updates. This was **verified empirically**: a separate process decrypted
another's traffic. This is not a defect. Broadcast vehicle-to-vehicle
communication has no insider confidentiality available to it, since messages go
to every subscriber rather than to one recipient; integrity and authenticity
are the achievable goals and they hold. The claim must be stated that way and
never as confidentiality.

**Replay is bounded rather than eliminated.** A message can be replayed freely
within the thirty-second acceptance window. A seen-nonce cache would give
exactness but reintroduces the unbounded-memory defect fixed in Table 4.40. The
window sits below the blacklist entry lifetime, so a replay can never outlive
the blacklist covering its sender, and the mechanism assumes NTP-class clock
synchronisation across the fleet.

**Cryptographic downgrade gates trust, not observation.** A vehicle in the
escalated mode accepts weaker-tier traffic but marks it as downgraded and
records it distinctly in the attack log. Detection deliberately continues to
run on downgraded traffic, because gating detection on the cryptographic tier
would hand an attacker a trivial evasion: transmit in the weaker mode and never
be examined. A stricter variant that refused downgraded traffic outright was
implemented and **reverted after it broke detection** — the proportion of
verdicts reaching the naming stage collapsed from approximately eighty percent
to sixteen (run 3 in Table 4.20).

**Two observations are reported as unexplained**, and deliberately so. In one
of the six sweep cells, `zeroSpeedReport` names at ten percent exact against 87
to 91 percent in every other cell; the obvious candidate explanation, the
replay draw defect of Section 4.12.2, was fixed and did not account for it.
And the forty false positives in one cell arrived in two fleet-wide bursts
across three senders, which indicates a shared trigger; the memoryless-process
hypothesis was tested and refuted, and the trigger itself has not been
identified. In both cases the obvious hypothesis was tested and ruled out, and
an unexplained observation stated cleanly is stronger evidence than a
speculative cause offered in its place.

---

# 6. Bibliography

The six works below are the reference set for this project. Each is used in a
specific, bounded way that is stated at the point of use.

**Citation convention.** This draft refers to each work by author or short name
at the point of use — Hermann et al. and its CaTch baseline, Gurjar et al.,
Rathweg et al., FL-TP, Roy et al., VeMisNet — and carries no numbered in-text
markers, because the marker style is a venue decision and the venue is not yet
fixed. Inserting one style before that choice would have to be undone if the
other is required. The mapping for that pass is: **[1]** Hermann et al. and
CaTch, **[2]** Gurjar et al., **[3]** Rathweg et al., **[4]** FL-TP / Wang and
Yan, **[5]** Roy et al., **[6]** VeMisNet.

**[1]** Hermann, D., Remmers, F., Eisermann, T., Erb, B. and Kargl, F.
"VeReMi NextGen: A Dataset for Evaluating Misbehavior Detection Systems in
VANETs." *IEEE Vehicular Networking Conference (VNC)*, Montreal, 2026.
DOI 10.18725/OPARU-60763.
*Used for:* the dataset itself; the CaTch baseline (Tables 4.9, 4.10); and the
Extension-versus-NextGen difficulty measurement (Table 2.2). This is the only
true like-for-like comparison available to this work.

**[2]** Gurjar, S., Grover, J., Kheterpal, V. and Vasilakos, A. V.
"Federated learning-based misbehavior classification system for VANET
intrusion detection." *Journal of Intelligent Information Systems*,
63:807–830, 2025. DOI 10.1007/s10844-025-00920-0.
*Used for:* the design comparison of Table 4.13, and the independent preference
for FedProx. **No numeric value is transcribed**, because their results are
published as figures and reading values from a chart would produce an estimate
presenting as a measurement.

**[3]** Rathweg, C., Osman, A., Fleig, T., Katsigianni, V. and Tschache, A.
(ETAS GmbH and Volkswagen AG). "Impacts of Post-Quantum Cryptography on
Automotive Security: A Case Study."
*Used for:* published key and signature sizes (Table 4.28); per-operation
timings on four hardware targets (Tables 4.33, 4.34, Figures 4.19, 4.16); and
the FALCON-over-Dilithium design rationale.

**[4]** Wang, X. and Yan, Z. "Federated Learning-based Vehicle Trajectory
Prediction against Cyberattacks" (FL-TP).
*Used for:* the experimental protocol of Table 4.27 and Figure 4.16 only. Its
accuracy metric counts an attack-identifier prediction correct within a
threshold on an ordinal scale and is **not** exact-match accuracy; it is never
placed on an axis with any figure from this work.

**[5]** Roy, P., Bhattacharjee, S. and Krejcar, O. "Improving internet of
vehicles research: a systematic preprocessing framework for the VeReMi
dataset." *Data in Brief*, 60:111599, 2025.
*Used for:* the binary detection comparison of Table 4.11. Both of their
reported columns are quoted, because their headline figure is measured on a
downsampled, artificially balanced set and the natural-distribution figure
differs substantially.

**[6]** "VeMisNet: Enhanced Feature Engineering for Deep Learning-Based
Misbehavior Detection in VANETs." *Journal of Sensor and Actuator Networks*,
14(5):100, 2025.
*Used for:* context in Table 4.12, and specifically for its reported
per-message inference latency of 41.76 milliseconds, which is the only
published per-message inference cost in the reference set. Its accuracy figure
is **not** compared with ours, for the three reasons given in Section 4.6.2.

**Standards and specifications referenced**

**[S1]** ETSI EN 302 637-2. *Intelligent Transport Systems (ITS); Vehicular
Communications; Basic Set of Applications; Part 2: Specification of
Cooperative Awareness Basic Service.*
*Used for:* the permitted Cooperative Awareness Message interval range of one
hundred to one thousand milliseconds, which establishes that the dataset's
fixed one-second interval is the slowest legal rate (Sections 3.2.2, 4.10.2).

**[S2]** NIST FIPS 203, *Module-Lattice-Based Key-Encapsulation Mechanism
Standard* (ML-KEM), and the NIST Post-Quantum Cryptography standardisation
outputs for FALCON.
*Used for:* the parameter sets implemented in Section 3.8 and verified in
Table 4.28.

**Software and libraries**

`pqcrypto` 0.3.4 (PQClean reference implementations of ML-KEM and FALCON);
`cryptography` ≥ 44.0.2 (ECDSA, ECDH, AES-GCM, HKDF); `PyNaCl` ≥ 1.6.2
(XChaCha20-Poly1305); LightGBM ≥ 4.0; PyTorch (CPU); scikit-learn 1.6.1;
Flower ≥ 1.9; pandas ≥ 2.0; PyArrow ≥ 14.0; redis-py ≥ 5.0; matplotlib ≥ 3.7.

---

# Appendix A — Index of figures

All figures exist in both a light theme, cited above and intended for print,
and a dark theme at `benchmark/results/dark/` intended for presentation. Both
palettes were validated for colour-vision deficiency against their own
background rather than one being an inversion of the other.

| Figure | File | Section |
|---|---|---|
| 3.1 | `fig19_architecture.png` | 3.4.3 |
| 3.2 | `fig20_pipeline.png` | 3.4.4 |
| 3.3 | `fig21_threat_model.png` | 3.10 |
| 4.1 | `fig3_threshold_operating_point.png` | 4.1 |
| 4.2 | `fig5_f1_vs_support.png` | 4.2.1 |
| 4.3 | `fig9_error_budget.png` | 4.2.2 |
| 4.4 | `fig10_confusion_matrix.png` | 4.2.2 |
| 4.5 | `fig6_catch_per_class.png` | 4.5.1 |
| 4.6 | `fig11_catch_scenario_spread.png` | 4.5.2 |
| 4.7 | `fig8_penetration_grid.png` | 4.7.1 |
| 4.8 | `fig24_no_threshold.png` | 4.7.3 |
| 4.9 | `fig23_output_ceiling.png` | 4.7.3 |
| 4.10 | `fig28_frozen_control.png` | 4.7.3 |
| 4.11 | `fig25_anchor_recovery.png` | 4.8 |
| 4.12 | `fig7_strength_curve.png` | 4.9.1 |
| 4.13 | `fig22_krum_geometry.png` | 4.9.2 |
| 4.14 | `fig17_krum_separation.png` | 4.9.3 |
| 4.15 | `fig18_sybil_gate.png` | 4.9.4 |
| 4.16 | `fig12_fltp_protocol.png` | 4.9.5 |
| 4.17 | `fig13_crypto_escalation.png` | 4.10.3 |
| 4.18 | `fig14_hardware_feasibility.png` | 4.10.4 |
| 4.19 | `fig1_kem.png` | 4.10.4 |
| 4.20 | `fig2_signatures.png` | 4.10.4 |
| 4.21 | `fig4_fp_attribution.png` | 4.11.1 |
| 4.22 | `fig15_dt_skew.png` | 4.11.2 |
| 4.23 | `fig16_thread_study.png` | 4.11.3 |
| 4.24 | `fig29_log_ordering.png` | 4.13 |
| 5.1 | `fig27_zscore_ceiling.png` | 5.4 |
| 5.2 | `fig26_detector_rules.png` | 5.4 |

# Appendix B — Reproducibility

**Table B.1 — Validation evidence [M].**

| Area | Method | Status |
|---|---|---|
| Automated test suite | 50 files, 1,949 checks | Passing |
| Batch-versus-streaming feature parity | 77,906 real messages replayed through both engines | **0 field-level mismatches** |
| Configuration surface | 90 settings; registry, Compose and call-site defaults asserted equal | 0 undeclared environment variables in the runtime |
| Frozen contract drift | Class names, feature columns, family map and window size each defined once and identity-checked | Enforced at import and in tests |
| Document currency | Live values recomputed from code and diffed against every document | Enforced on every run |
| Reproduction comparability | Static configuration compared against recorded settings before a run starts | 26 pass, 1 warning, 0 failures |
| Real multi-container execution | Every runtime number from containers over Redis, never a simulator | Confirmed |
| **Automotive hardware** | — | **Never** |
| **Identity rotation end to end** | Unit test only | **Not validated in Docker** |

**Table B.2 — What can and cannot be re-run.**

| Artefact | Re-runnable | Cost |
|---|---|---|
| Every table and figure in this report | **Yes** | Two commands, approximately ten seconds; no Docker, no dataset |
| Offline metrics | **Yes**, recomputed from the shipped confusion matrix | Seconds |
| The cryptographic benchmark | **Yes** | Approximately four minutes on one host |
| The six-cell runtime sweep | Yes, with a caveat | Hours of Docker; re-running changes the sender draw, producing a *new* experiment rather than a reproduction |
| The adversarial federated cells | As above | As above |
| Anything on automotive silicon | **No** | No such hardware was available |

Two companion artefacts accompany the report and are generated rather than
written. The evidence pack contains every table in this report plus the
supporting per-experiment detail, emitted by the same generator the report
calls, so the two cannot disagree. A single-page interactive dashboard renders
the sweep from one analysis function — deliberately the same function, so that
the dashboard cannot become a second source of truth — including a positional
panel that draws each vehicle only on the scenario canvas it actually ran on,
so a run spanning several maps degrades into honest small multiples rather than
one plausible but false frame.

---

*End of report.*
