# CLAUDE.md — V2V-FL-CryptoAgility

Federated Learning IDS with post-quantum crypto-agility for V2V communication. This file anchors any coding agent (Claude, Antigravity, Cursor) working on the project.

## Start here

**`FINDINGS.md` is the consolidated findings document** — every result,
measurement, limitation and correction to date, organised by topic with the
reasoning behind each number. Read it before quoting anything.
`BUILD_PLAN.md` (Parts E–H.19) is the chronological record behind it;
`benchmark/METRICS_FOR_PAPER.md` is the provenance-tagged metrics subset.

## Architecture (non-negotiable)

- **Strictly decentralized.** No shared gateway container, no central crypto manager. Each vehicle container independently detects attacks, switches its own crypto mode via `network_controller.py`, broadcasts the change over Redis, and times out back to normal mode on its own. Any design referencing a shared gateway is wrong — reject it.
- **Redis pub/sub**, not raw TCP sockets, for BSM broadcast and crypto-mode signaling (V2V is many-to-many; Redis avoids per-vehicle connection management).
- **Single Docker image** for vehicles, role selected via `ROLE` env var (benign/attacker). `VEHICLE_ID` is runtime-derived from container index.
- **Real cryptographic operations only.** PQC (FALCON/ML-KEM/XChaCha20-Poly1305)
  must be functional, never mocked. Implemented and tested in
  `vehicle/crypto_switch.py` and `common/fl_crypto.py` (Phases 8/8b) — no
  longer a stub.

## Stack

- **IDS model: two-stage cascade on VeReMi NextGen (2026) data** — Stage 1
  LightGBM binary gate (Benign vs. malicious), Stage 2 PyTorch TCN 14-way
  attack-subtype classifier, plus a small non-windowed logistic-regression
  classifier for `trafficCongestionSybil` (which is structurally unwindowable
  — every phantom identity sends ~1 message). Replaces the previous
  CNN+GRU+Attention 20-class Keras model, which collapsed (10.5% 20-way
  accuracy, 16/19 classes at exact 0.000 F1) — see BUILD_PLAN.md Phases 5/5b.
- **Reference papers (H.41): SIX, in two provenance tiers.** PRIMARY —
  VeReMi NextGen (Hermann et al., IEEE VNC 2026: our dataset, and its CaTch
  baseline is the only true like-for-like), Gurjar et al. JIIS 2025 (federated
  misbehaviour classification), Rathweg et al. ETAS/VW (automotive PQC).
  SECONDARY, each with a stated category mismatch — FL-TP (trajectory
  prediction, protocol-only), Roy et al. Data in Brief (binary, data article),
  VeMisNet (VeReMi Extension, the easier dataset). Published values live once
  in `benchmark/paper_reference.py`; ours in `benchmark/our_offline_results.py`.
  **vs CaTch on the same test split: better on 14 of 15 shared attacks, mean
  F1 0.389 -> 0.765** (FINDINGS §2.4). H.86 CORRECTED this from
  "12 of 14 / 0.771", which came from a STALE FINDINGS §2.4 table (10 of its
  14 rows match neither V0 nor V1 — H.42's notebook-output trap). The table
  is regenerated from `our_offline_results.py`; the difference is entirely
  `positionMirroring` (recorded as a loss, actually +2.7 pp) and
  `trafficCongestionSybil` (excluded, actually +37.1 pp via the section-8b
  classifier). Excluding Sybil gives 13 of 14 at mean 0.775.
- **Deployed model is V1, trained by `gbt-tcn_v1.ipynb`.** Quote numbers from
  `gbt-tcn-v1.log` (the complete run), NOT from the notebook's saved output
  cells — those are stale leftovers of an earlier partial execution and do not
  match the shipped artifacts (H.42). Both V0 and V1 are **16-way** (both include `trafficCongestionSybil`
  via the section-8b relational classifier). V0 -> V1 combined macro F1
  **0.7688 -> 0.7782, +0.93 pp**, and it is a REDISTRIBUTION —
  `suddenConstantSpeed` +15.7 pp and `zeroSpeedReport` +6.8 pp against
  `suddenStop` −6.7 pp; accuracy and weighted F1 are flat (FINDINGS §2.5).
- **`trafficCongestionSybil`: the RUNTIME replay is NOT a Sybil attack (H.46).**
  `STAGE1_ONLY_CLASSES` in `class_taxonomy.py` is right about the DATASET —
  many phantom identities, ~1 message each, so Stage 2 cannot name it, and
  offline the relational Sybil classifier does. It is WRONG about our harness:
  the attacker replays every Sybil row under ONE identity, so windows fill and
  Stage 2 names it. Measured in run1_v12: **97.5% of Sybil verdicts were named**,
  79% of them into the wrong family.
  **H.42's `naming=n/a, family=100%` rule is REVERTED** — it reported 100%
  family accuracy where the measured value is 20.1%. Every class is now scored
  from what was LOGGED; the real values are **0% exact / 20% family**.
  Exclude runtime Sybil from any aggregate, and never claim a short-window
  detection IS Sybil — a short window looks the same whatever caused it.
- **A single confident verdict no longer blacklists (H.47).** Three detections
  within 10 s are required before blacklisting / alerting / crypto escalation.
  Blacklist precision was **0.118-0.212** before the gate. It is consequence
  control only — it does not reduce the FP rate (FINDINGS §6.9).
- **Trained results — V0, superseded (full 4-scenario run, 2026-08-04 — Part E):**
  Stage 1 Test acc 0.9459 / AUC 0.9273 / R 0.7252; Stage 2 Test macro F1
  0.8766 with **zero collapsed classes**; combined 16-way Test acc 0.9564 /
  weighted F1 0.9459 / **macro F1 0.7688**. Always quote macro alongside
  weighted — the gap is real and is explained by two failing classes
  (`timeDelayAttack` F1 0.000, `positionMirroring` 0.177, both Stage 1 recall
  failures). **Read Part E before quoting any number from this project.**
- FL: Flower (Flwr), Krum + FedProx aggregation. **Stage 2 only is federated;
  Stage 1 is centrally trained and frozen** (BUILD_PLAN.md Decision D1) — a
  tree ensemble has no weight vector for Krum/FedProx to operate on.
- **Krum ties were a HARNESS ARTEFACT, and run D proved it (H.71/H.73,
  FINDINGS §18.6).** An attacker that declines to poison returned
  `list(parameters)` — the unchanged global model — so all abstainers in a
  round were byte-identical, at pairwise distance 0, and the round tied. A
  binomial model on ATTACKER COUNT ALONE predicts every sweep cell within 2 pp.
  **Every Krum validity figure recorded before run D is dominated by this, not
  by Byzantine robustness** — do not quote 62.7%/8.0%/6.1%/0%. True robustness
  was UNDERSTATED. Re-run at `FL_POISON_ROUND_PROBABILITY=1.0`: **95.9% valid
  (651/679)**, poisoner scores 161.6-162.9 against benign 0.04-6.01, worst-case
  separation **26.9x**, and a poisoner selected **0/679**. That is the
  quotable result, at fleet 10 / 20% penetration / 4 classes / highway_7.
  **10v 0.50p and both 20v cells have NOT been re-measured** — the FL axis has
  one valid point, not six.
  H.51's attack-mix mechanism is real but SMALL: it is the residual **4.1%**
  (28 ties, all two benign clients at equal non-zero scores), not the 37.3% it
  was credited with. Any run supporting an FL claim still needs 3+ classes.
- **The stealth axis is MAGNITUDE, not probability (H.75.4).**
  `FL_POISON_ROUND_PROBABILITY` is RETIRED and the attacker refuses to start if
  it is set to anything but 1.0. `FL_POISON_STRENGTH` in (0,1] scales the
  attack: `w_out = w_global + s*(w_poisoned - w_global)`. **s=1.0 reproduces
  every pre-H.75 result exactly.** Krum uses UNSQUARED L2, so a poisoner's
  score scales ~linearly in s, and parity with the benign cluster is predicted
  near **s = 0.037** (6.011 / 162). Sweep 1.0 / 0.3 / 0.1 / 0.037 / 0.01.
- **Krum collapses byte-identical updates before scoring (H.75.5).** m clients
  submitting one vector are at pairwise distance 0, form the tightest cluster
  obtainable, and win by construction — the FL analogue of a Sybil attack.
  Grouping is EXACT BYTES, never a distance threshold: two clients that trained
  and landed close together are different clients and must both vote.
  `KRUM_COLLAPSE_DUPLICATES=0` reproduces a pre-H.75 run.
- Messaging: Redis pub/sub
- Crypto: **pqcrypto** (ML-KEM-768/1024, FALCON-512/1024) + `cryptography`
  (ECDSA/ECDH P-256, AES-256-GCM, HKDF) + PyNaCl (XChaCha20-Poly1305).
  NOT liboqs-python — its wheel needs a cmake build this environment lacks;
  `pqcrypto` ships prebuilt PQClean wheels with the same primitives. Both
  modes are hybrid (classical ECDH **and** post-quantum KEM), so ECC/AES is
  not a "fallback" — see `vehicle/crypto_switch.py`.
  **Crypto latencies were RE-MEASURED on 2026-08-16 (H.98)** — 200 iterations
  on `Harsha-3`, the SAME machine every runtime number in §20-§23 came from,
  which is the first time the crypto and runtime sections describe one host.
  MEDIANS are reported for per-message cost; the sustained-LOAD model keeps the
  MEAN (H.96 — total CPU time over N messages is N x the mean). Three earlier
  records disagreed by up to 60% and **named no host**; they are retired to
  `benchmark/results/superseded/`. The new record is 2-2.5x faster on every
  primitive with **byte-identical sizes** — a different MACHINE, not different
  code. **Quote the escalation ratio WITH its definition:** send path **52x**,
  round trip **23x**, bandwidth **3.3x**. Sizes, and every qualitative
  conclusion (signing dominates, verify is CHEAPER in secure mode, the KEM is
  negligible), held across all four runs.
  **RETIRED (H.98):** "our Kyber768 lands on Paper 3's RPi4 column" — the new
  host is ~5x faster than RPi4 and the coincidence is gone. The S32G bracket
  never depended on it; do not restate it with the new numbers.
- Deployment: Docker + docker-compose

**Migration status (BUILD_PLAN.md Part D): Phases 10 and 11 are both DONE
(2026-08-04). TensorFlow/Keras is fully removed from every runtime file.**
The runtime speaks the new contract end to end: **27 engineered features
(25 numeric + 2 categorical), matching the V1 artifacts in `model/`. This is
now the only feature set — the `FEATURE_SET` switch was removed in H.39.**
3D position, sender+receiver,
`WINDOW_SIZE=15`, LightGBM Stage 1 + PyTorch TCN Stage 2, real recorded-data
replay instead of synthetic generation, and federated Stage 2 via
`state_dict` exchange.

**Validated:** the sweep was RE-RUN post-H.75 on 2026-08-14 and **FINDINGS §20
supersedes §18.3-18.6**. Six cells: **156,763 verdicts, 52 false positives,
precision 0.9990-1.0000, zero replay discards**. **The FL axis is valid at every
runnable cell for the first time — 88.3-96.3%**, against 62.7/8.0/6.1/0/0 before
H.75.4; rejections are now exclusively ties (3.7-11.7%), zero degenerate and
zero vacuous. And the detection-margin curve: **0 poisoners selected across
3,516 rounds** spanning attack magnitude 1.0 down to 0.01, with Krum's score
scaling linearly to five significant figures (§20.3).
**The H.75.4 parity prediction of s≈0.037 was WRONG** — it used benign-MAX,
where the bands touch, but Krum selects ARGMIN, so the predictor is benign-MIN
(0.017-0.131) and true parity needs s≈0.0008.
**False positives are TIME-CORRELATED but singleton per (receiver, sender)
pair.** The 40 FPs in 20v/0.25p arrived in two fleet-wide bursts (26 at
09:24:45, 14 at 09:26:10) — a shared trigger, NOT the memoryless process §18.12
assumed. The gate is unaffected: `min_det>=2` gives blacklist precision
**1.0000 at zero true-positive cost** (307 TP, 0 FP), identical at 10 s and
30 s, so the shipped 3 is margin. The shared trigger is unidentified (§20.4).
The five-family collapse now computes from the shipped confusion matrix:
**collapsed accuracy 0.9573 / macro F1 0.8491 / weighted F1 0.9530**
(H.94 CORRECTED these from 0.9566 / 0.8485 / 0.9519 — the collapse was
re-indexed with `CLASS_NAMES`, whose last two entries are the reverse of
the artifact's, so `zeroSpeedReport` and `trafficCongestionSybil` were
swapped between families) — but it
is OUR grouping, never an FL-TP result (H.37).
Test suite: 50 files, **1,949 checks executed, 0 failures**
(`python tests/run_suite.py`, 2026-08-21).
**The count is ENVIRONMENT-DEPENDENT and a single integer is the wrong shape
for it (H.149.5).** Two full runs of a byte-identical tree gave 1,949 and
1,944, and `test_phase53` alone reported 168 in three runs and 174 in a fourth
— the `[C]` block's success path, taken only when the stubbed fleet actually
comes up. Several blocks branch on what the machine offers — whether a fleet
can be brought up, whether a probe binary exists — and
`test_phase10_feature_parity` contributes 4 checks where the ~15 GB dataset is
present and SKIPS where it is not, which is the case on the development
machine. Its last full run: **77,906 messages replayed, 0 field-level
mismatches** between the batch and streaming feature engines. Quote the figure
with its condition, never as a property of the suite.
**Still unvalidated:** any hardware claim — every automotive figure is
published/reported/estimated, and **we have never run on automotive silicon**.
Stage 2 inference IS measured: **1.6-1.7 ms** under a 1-core quota (§17.4),
3.1-6.3 ms in the live fleet, which replaces the `[E]` estimates in §8 —
but that is [M]-on-x86-under-a-quota, never [M]-on-S32G (§8.3a).
Two items are open and deliberately unexplained: the `zeroSpeedReport` naming
outlier in 20v/0.25p (10% exact against 87-91% elsewhere, §20.5) and the shared
trigger behind the FP bursts (§20.4).
**Log ordering resolves to WHOLE SECONDS, and it bounds one table (H.105,
FINDINGS §30).** The capture drops Docker's nanosecond `time` (no `-t`) and
`RE_TS` has no fractional group — either alone loses it, so **`-t` ALONE fixes
nothing**. 100% of 108,250 timestamped lines share their second with another
container. Swept, not argued: re-interleaving within each second preserving
per-container order, 5 seeds, leaves the headline tier **INVARIANT** (5,250
verdicts, 0 FP, precision 1.0000, 9/7 campaigns) and moves only
campaign-attributed metrics — per-class detection rate by **≤0.71 pp**, naming
by **≤0.30 pp**. `rx_profile`/`timing_probe` differ in dict KEY ORDER only.
**Quote per-class RUNTIME detection rates with ~0.7 pp of ordering ambiguity on
top of their stated spread; nothing else is affected.** NOT retrofittable — the
nanosecond data never survived `docker compose down -v`. **Decided: `-t` plus a
widened `RE_TS` for ALL FUTURE RUNS; the sweep will NOT be re-run.** Unverified
until one command runs on the fleet machine: that `-t` emits RFC3339 *nano*
rather than truncating.
**POST-FIX SMOKE RUN, 2026-08-15 (H.91.1):** 8 vehicles + 2 attackers, 600 s on
the build carrying H.84-H.91. **5,250 verdicts, precision 1.0000, ZERO false
positives, 0 replay discards, 0 LRU evictions, 0 Stage-2 train-mode errors, 0
tracebacks**, crypto symmetric 16/16, Krum 583/590 valid, and the FL attack
detector named BOTH attackers as persistent poisoners. It ran
`ATTACK_MODE=random` (6 classes) not the sweep's pinned 4, so it is **not** the
§20.1 cell and its verdict count and naming must not be compared to it.
That run also CORRECTED H.89: the published Krum speed-up (1485 ms) was a COLD
first call inflated ~8x; warm it is **82 ms/round at fleet 10, 426 ms at fleet
20** (46-57% of Krum's cost). 590 rounds vs 566 recorded (+4%) is what saving
82 ms on a ~1 s round looks like. **Benchmark warm, or the number measures the
allocator.**

**CONTINUAL TRAINING collapses Stage 2's OUTPUT SPACE, and the frozen
control run ISOLATED it (H.111-H.115, FINDINGS §31).** Every runtime naming figure was
measured in a session of **at most 566 Krum rounds**. A single 1,114-round
session degraded `accelerationMultiplication` to **0.4% exact / 93% family** —
named `randomSpeedOffset` 90-96%, a SIBLING — and pushed
`constantPositionOffset` and `dataReplay` across family boundaries.
**Detection was untouched: 5,424 verdicts, 0 FP, precision 1.0000, and Krum
selected 0 poisoners in 1,100 rounds at 87.7x separation.** This is a NAMING
failure only. The sweep never showed it because **drift is PER-SESSION**: its
3,516 rounds were six separate cells (largest 566), `MODEL_DIR` is not a volume,
and the checkpoint dies with the container on `down`. **§20 is not wrong — its
naming figures simply hold FOR SESSIONS OF THAT LENGTH and must not be
extrapolated to a continuously running fleet.**
**H.113 settled the cause.** `CONTINUAL_TRAINING_ENABLED=0`, same host, same
fleet, **75 minutes and 4,954 rounds** (against 45 min / 1,114): all three
collapsed classes recover to **97% exact**, and nothing regresses. The frozen
run is LONGER on every axis — wall clock, 10,016 verdicts vs 5,424, 4.4x the
rounds — so elapsed time, message volume and replay laps are ruled out; the
removed factor is local weight updates. Detection **10,016 verdicts, 0 FP,
precision 1.0000**, 25/25 campaigns, 0 discards. Vehicle CPU **95-98% ->
8.7-10.7%**, Stage 2 inference **18.4 -> 6.0 ms** — training was ~90% of the
fleet's compute for no measured benefit. The control was only provable because
`container_env.txt` (H.112.5) showed the knob reaching the containers while
`compose.config.yml` still rendered `"1"`.
**With the trainer off the deployed Stage 2 IS the shipped artifact** — no
checkpoint, 0 selections, no vehicle's weights ever moved — so the frozen
column is the first live measurement of the model the offline confusion matrix
describes. **That run's FL metrics carry NO robustness information**:
4,954/4,954 DEGENERATE by construction (unchanged weights -> byte-identical ->
duplicate collapse, H.75.5), documented at the call site in `vehicle.py`.
Default stays **1**, unchanged behaviour; `FL_CONTINUOUS` gates SESSION CHAINING
on the fl_server and was never the right knob.
**H.114 CORRECTED the mechanism: it is OUTPUT-SPACE COLLAPSE, not gradual
drift, and there is NO threshold.** `benchmark/naming_drift.py` places every
verdict on the round axis from a log already on disk. The 1,114-round run shows
**no monotonic decay**: `feignedBraking`, the only class spanning 3+ buckets,
runs 85/100/65/100%; `randomSpeedOffset` is **97.9% at rounds 336-448 and 99.0%
at 1,008-1,114**; and `suddenStop` is already at 11% by rounds **112-224**. What
differs is the SIZE OF THE OUTPUT SPACE — effective labels emitted over
effective classes presented (exp of label entropy, normalised because the two
runs had different mixes) is **0.51 degraded against 0.98 frozen**, with four
labels taking **95.5%** of all verdicts. A class scores ~100% if it is an
attractor and ~0% if it is not. **"Good at 566, collapsed at 1,114" is NOT a
threshold — never quote it as one, and do not propose the bisection run.** Open:
whether collapse completes inside ~150 rounds or is not a function of rounds at
all. **H.115 CONFIRMED the attack-mix hypothesis from the sweep logs, and it is an
ABSOLUTE CEILING: continual training holds Stage 2 to ~4-5 effective output
labels whatever it is shown.** Measured over all six §20 cells plus the three
WSL runs — every run that TRAINED emits **3.9-5.4** effective labels (shown 4,
8 or 9 classes); the one run that did NOT emits **11.27** from 13. Not a
proportional loss; the architecture supports far more when left alone.
**CONSEQUENCE: §20's 86-99% naming does NOT demonstrate a healthy classifier.**
With 4 classes presented, a model collapsed onto exactly those 4 and one that
discriminates all 16 produce IDENTICAL output — the sweep cannot tell them
apart, so its naming figures are consistent with either. Same failure shape as
H.71's Krum ties: a harness that could not express the failure it was used to
rule out. **Detection, precision, FP counts and every Krum result are
untouched** — none of them depend on the subtype label.
**Round count is refuted a second time, independently:** `zeroSpeedReport` runs
at a different point in each cell and scores **86.9% at mean round 416, 87.0% at
429, and 10.7% at 239**. Fine late, destroyed early — rounds do not predict it.
That 10.7% cell IS §20.5's recorded outlier, reproduced to the decimal by an
independent path, and its mechanism is now named (absorbed into `dosAttack` in
68% of 7,060 verdicts). **Why that cell and not 20v_0.75p at a comparable
position is still unexplained; §20.5 stays CLOSED AS OPEN — do not reopen it.**
**THE FIX IS IMPLEMENTED (H.117, §31.10): a REHEARSAL ANCHOR, default ON.**
`model/stage2_anchor_*.npz` ships 896 ground-truth windows (64 x 14 classes,
Train split, all four scenarios, scaled with the shipped scaler, 1.01 MB) and
`ContinualTrainer` mixes them into every batch, one per class before any class
repeats — so a buffer holding ONE class now trains on all fourteen. Three
boundaries are deliberate: anchors enter TRAIN only (validation stays
comparable to earlier runs); anchors never satisfy `CONTINUAL_MIN_WINDOWS`, so a
round still needs real observations and H.71/H.73 abstainer semantics are
untouched; `CONTINUAL_ANCHOR_RATIO=0` injects nothing. A missing artifact warns
and reverts to pre-H.117 behaviour; a wrong-WIDTH one raises (V0 vs V1).
**Runs before and after are NOT comparable on naming — deliberate.**
**THE CEILING IS THE FROZEN RUN: 75.4% exact vs the collapsed 53.3%.** Anchor
labels come from the artifact's own training data, so this RESTORES, it does not
improve; it cannot touch `suddenStop` (36% frozen, offline F1 0.847) or the L10
skew, both present with ZERO training. **Pre-registered criterion: effective
output labels >= 8 when >= 8 attack classes are presented** (3.9-5.4 for every
trained run to date). The validating run MUST present 8+ classes — a 4-class mix
cannot tell a fixed model from a collapsed one (§31.8).
**Configuration: 14 settings that existed ONLY as Python constants are now
registered (73 -> 87)**, including every parameter governing the collapse
(`REPLAY_MIN_CONFIDENCE`, `REPLAY_MAX_PER_CLASS_FRACTION`,
`CONTINUAL_MIN_WINDOWS`, `CONTINUAL_ANCHOR_*`), the FL detector's thresholds and
the attacker's campaign schedule. `.env` is generated FROM the registry and also
documents the 11 settings that must NOT be set there. Underscore-prefixed
private constants left alone.
**THE ANCHOR IS VALIDATED (H.118, §31.11): `final_anchor_001` on Harsha-3,
20 clients (15 benign + 5 attackers), KRUM_F=5, 10 classes, 2 hours — ALL 9
pre-registered criteria met.** **Effective output labels 10.75** (ratio 1.11)
against 3.9-5.4 for every trained run before it: the ~4-5 label ceiling that
held across nine runs and three fleet sizes is GONE. `accelerationMultiplication`
0.4% -> **95.0%**, `dataReplay` 0% -> **93.5%**.
**Quote the LIKE-FOR-LIKE comparison, never §31.10's 75.4%** — that figure is
mix-dependent (the frozen run showed 13 classes including three weak ones). On
the SAME ten classes: collapsed **63.1%**, anchored **90.5%**, frozen **95.7%**.
The anchor recovers most of the gap, not all of it.
**The entire shortfall is ONE class:** `constantPositionOffset` 53.3% vs frozen
97.2%, losing 41% of its verdicts to `positionMirroring` — a class the anchor
keeps alive but this mix never presents (4.15% of verdicts). Designed behaviour
with an undesired side effect. **CLOSED as a characterised cost (§31.12) — the
ratio will NOT be swept and this is not a next step:** a 10-min cell buys ~1.6
campaigns/class against a collapse needing ~150 rounds, the minimum viable cell
is ~30 min, and a better operating point is not guaranteed to exist. Reopen only
for a claim depending on that class's subtype naming. Detection untouched: **354,605 verdicts, 6 FP, precision 1.0000**, 176
blacklists at 1.0000, 0 discards, crypto 135/135. Krum **1,283/1,283 valid,
0 poisoners selected**, separation **18.5x** vs worst benign / **36.0x** vs the
winner. Zero ties is a CONSEQUENCE of the anchor (no abstainers -> no
byte-identical updates), not an independent result.
**NEW LIMITATION — the FL attack detector is BLIND at 25% penetration.**
0 anomalies in 1,283 rounds, against 2/2 in the H.91.1 smoke run (§21's 9/9 is
the IDS reading BSM traffic, NOT this detector — do not conflate them). Not the
anchor's doing, and
arithmetic rather than hypothesis: mean+2σ over 5 poisoners at ~352 and 15
benign at ~13 gives threshold **391**, so poisoners fall below their own
threshold because they ARE 25% of the population. At 20% the same sum gives
~352, exactly at the poisoner score — which is why the smoke run caught both.
**It degrades sharply between 20% and 25%; Krum takes an ARGMIN, not a z-score,
and is unaffected.** Confined to NAMING poisoners, never to resisting them.
**FIXED (H.120/H.121): `median + 5*MAD` is now the default rule
(`FL_ATTACK_RULE`).** Chosen by evaluating four candidates over **2,801
archived rounds spanning 20-90% penetration** — it is the only one that beats
the shipped rule on BOTH axes: **100% recall at 20% and 25%** (against 49% and
0%) and **roughly half the false accusations on an honest fleet** (357 vs 765).
`rank top-f` was disqualified (it flags f clients every round by construction —
a ranking, not a detector) and `mean+1σ` too (6x the false accusations).
**Nothing fixes two cases and both are recorded:** coordinated poisoning INVERTS
the sign (identical updates → pairwise distance 0 → score **0.0000**, so
attackers are the LOW group and every high-outlier rule accuses the honest
client — the remedy is `KRUM_COLLAPSE_DUPLICATES`, which already refuses the
round); and at 90% independent penetration the poisoner margin (1.35x) is
smaller than the natural benign spread (1.9x). **`FL_ATTACK_RULE=mean_sigma`
reproduces every run up to H.118 exactly — detector metrics before and after
are NOT comparable.** Validation is `run_detector_validation.sh`: 15 min at
20/5 plus **10 min at 20 benign / 0 attackers**, the cell that matters most
because H.120's honest-fleet figures were SIMULATED by deleting poisoner scores
and real Krum scores come from all pairwise distances.
**Also still open:** local fine-tuning vs federated aggregation is NOT separated
(no updates of either kind when frozen); and two frozen-run observations are NOT
drift — `suddenStop` at 36% exact / 40% family with the model frozen (named
`timeDelayAttack` 54.1%, crossing family) against offline F1 0.847, and
`dt_sender` p99 = max = **30.0000**, i.e. `DT_SENDER_CLIP_MAX` binding at p99
where earlier runs peaked at ~5.0.

**Fix D is DONE (H.114.2): logs are captured with `-t` and read at nanosecond
resolution.** Both halves landed together because either alone is a no-op —
`RE_TS` had no fractional group, and its `\b` does not match inside an RFC3339
prefix, so a `-t` capture used to parse exactly as before. There is now **ONE
timestamp parser**, `analyse_sweep.line_times()`, used by `chronological()` and
by the dashboard's replay pacing (`tail.py` carried a private copy and now
imports). **A file picks ONE mode** — nanosecond when >=half its lines carry an
RFC3339 stamp — because mixing would put epoch seconds beside seconds-in-a-day
in one sort key. `-t` added to `live_capture.sh`, `collect_run.sh`,
`run_penetration_sweep.sh`, `preflight_reproduce.py`. **Verified number-neutral:
`analyse()` is identical on all three real WSL logs and `chronological()` is
byte-identical to the old implementation on synthetic block-shaped input; the
only ordering change is `v2v_redis`, which carries its own milliseconds and now
sorts by them.** Old captures still read as HH:MM:SS, so FINDINGS §30's ~0.7 pp
of ordering ambiguity applies to them and to nothing captured from here on.

**Class-count terminology — three different numbers, do not conflate:**
`N_CLASSES`=16 (Benign + 15 attacks, the full label space),
`N_ATTACK_CLASSES`=15, `N_STAGE2_CLASSES`=14 (windowable attacks only —
excludes `trafficCongestionSybil`), `N_FAMILIES`=5 (behavioural families the
15 attacks group into — H.38, a reporting layer, never a model output).

**Naming is reported at two levels since H.38.** The runtime logs the exact
subtype AND its family with a family-level confidence. Measured on the same
6,815 verdicts: **79.8% exact vs 92.7% family** (FINDINGS §3.4). The gain is
concentrated, not diffuse — `suddenConstantSpeed` is 0.0% exact / 90.4%
family. `family_conf` is the SUMMED Stage 2 softmax over the winner's family,
not the winner's own probability, so it is >= `stage2_conf` by construction.

## Frozen shared contracts

Do not casually modify — any change requires updating every consumer:

- `constants.py` — **ONE feature set, frozen at V1 (H.39).** The `FEATURE_SET`
  env switch from H.32 is **deleted**: `NUMERIC_FEATURE_COLS` is a flat
  25-column literal and the environment is ignored entirely. Setting
  `FEATURE_SET` anywhere — compose, Dockerfile, shell — does nothing. Both
  `ids_inference.py` (vehicle) and `server.py` (FL server) cross-check the
  active list against the shipped `stage1_feature_cols_*.json` at startup, and
  `tests/test_phase6_constants.py` checks the same thing offline.
  `V1_DROPPED_FEATURES` stays — the online engine still computes those six for
  diagnostics and filters them out.
  **Changing the feature set is a retrain + new artifacts + image rebuild, not
  an env var.** The training side keeps a v0/v1 choice under the deliberately
  different name `TRAIN_FEATURE_SET` (`ids_gbt_tcn/feature_engineering.py`), so
  H.35's controlled comparison stays reproducible and a training `export`
  cannot reach a container. Do not mix V0 and V1 images — the Stage 2 TCN input
  width differs, so their FL `state_dict`s are incompatible.
- **`common/runtime_config.py` + `.env` (H.75.6) — THE configuration surface.**
  90 settings with type, default, owning services and reasoning. `.env` is the
  ONE file an operator edits; compose is passthrough-only; no Dockerfile bakes
  a tunable. `tests/test_phase35_runtime_config.py` asserts the three defaults
  (registry / compose / Python call site) are equal — 12 recorded instances of
  the "wrong copy silently wins" failure, three of which blocked the sweep.
  **`OMP_NUM_THREADS` must be ABSENT from compose** — `cpu_budget.sh` no-ops
  when it is preset, so declaring it reverts the H.69 thread cap (2,300x
  regression). The test asserts its absence, which is the one inverted
  assertion in the suite.
  **A passthrough with an EMPTY default is NOT a no-op (H.75.10).**
  `"${VAR:-}"` SETS the variable to an empty string, and
  `os.environ.get(NAME, default)` applies its default only when the name is
  ABSENT. `REPLAY_SUBSET` shipped that way and killed every vehicle at
  generator construction while attackers ran normally — the suite's 909 checks
  all passed. Read such settings as `os.environ.get(NAME) or default`;
  `test_phase35` check [9] enforces it and
  `tests/test_phase37_container_env.py` runs the real startup path under the
  environment COMPOSE RENDERS, which is what no other test does.
- **The Stage 1 OPERATING POINT is `IDS_STAGE1_THRESHOLD` (H.75.3), and it is
  NOT the artifact's `calibrated_threshold`.** The artifact ships **0.9681**;
  every sweep to date ran at **0.9950**, reachable until now only by hand-
  editing the shipped artifact on the run machine. Empty/unset = use the
  artifact. The artifact is never written.
- `redis_channels.py`
- `message_schema.py`
- `class_taxonomy.py` (renamed from `attack_types.py` — BUILD_PLAN.md Phase 6;
  rewritten 20-class VeReMi → 16-label NextGen under Phase 10, DONE).
  **Also owns the behavioural family map since H.38**: `ATTACK_FAMILY` (all 16
  classes → 5 attack families + Benign), `FAMILY_NAMES`/`N_FAMILIES` (derived,
  never hardcoded), `UNKNOWN_FAMILY`, `family_of()`. A class added to
  `CLASS_NAMES` without a family raises at import. `constants.py` and
  `benchmark_ids.py::FLTP_FAMILY` re-export the same object — identity is
  drift-tested. **Never present a number from this map as an FL-TP result**
  (H.37: FL-TP's five attacks are all one family of ours).
- Stage 1 GBT artifacts — **the deployment artifact is `stage1_gbt_*.txt`
  (native LightGBM format), not the `.joblib`** (a pickle, brittle across
  library versions; both are written, `ids_inference.py` loads the `.txt`) —
  plus `stage1_feature_cols_*.json` and the calibrated threshold inside
  `stage1_metrics_*.json`. Frozen per Decision D1: read-only at runtime,
  never mutated by FL; changing them is a retrain + image rebuild.
- Stage 1's categorical encoding is **not** the same as Stage 2's:
  `STAGE1_DRIVERS_PROFILE_TO_CODE` (pandas' alphabetical category order) vs
  `DRIVERS_PROFILE_TO_CODE` (declared order). Verified empirically —
  using the wrong one shifts Stage 1 probabilities by up to 0.95. Both live
  in `constants.py`.

Resolved (BUILD_PLAN.md Phase 6, 2026-07-30): `CLASS_NAMES`/`N_CLASSES`/`BENIGN_CLASS_IDX` are now defined exactly once, in `class_taxonomy.py`; `FEATURE_COLS`/`N_FEATURES`/`WINDOW_SIZE` are defined exactly once, in `constants.py`. `constants.py` and `message_schema.py` re-export rather than redefine — see `tests/test_phase6_constants.py` for the automated drift check.

## Project phases

BUILD_PLAN.md is authoritative; this is the short version.

- **IDS training** — complete. Two-stage GBT+TCN, full 4-scenario run
  2026-08-04 (results + limitations: **Part E**).
- **PQC crypto-agility** — complete (Phases 8 / 8b): real ECDSA/ECDH/
  AES-256-GCM and FALCON/Kyber/XChaCha20-Poly1305, hybrid key agreement,
  per-epoch rotation, epoch beacons, and application-layer FL-channel
  encryption. `crypto_switch.py` is no longer a stub.
- **Runtime re-integration (Phase 10)** — complete.
- **FL Stage-2 federation (Phase 11)** — complete.
- **Docker validation** — done. Two real multi-container runs (Part G, Part H).
  Second run confirmed all three Part G fixes, **Krum rejected the poisoned
  update 0/90 selections**, crypto cycle symmetric 47/47.
- **Phase 9 (benchmark vs. the three base papers)** — harness built in
  `benchmark/` (**Part H**). Paper 2 done and it is a MIXED result. Papers 1
  and 3 are partially blocked on artifacts/paper values, not on code.
- **The fleet sweep is DONE** (FINDINGS §20, H.76) — re-run post-H.75 and
  wired into `benchmark_ids.py` via `benchmark/sweep_results.py`.
  **Remaining:** nothing measurable. Paper 3's hardware-tagged tables ship
  AS-IS with their `[P]`/`[R]`/`[E]` tags — there is no path to `[M]` without
  automotive silicon.
- **The two open items in §20 are CLOSED AS OPEN (§20.5). Do not reopen, do
  not propose them as a next step.** The `zeroSpeedReport` naming outlier and
  the shared trigger behind the FP bursts are REPORTED as unexplained, with
  the obvious hypothesis tested and ruled out in each case. Same disposition
  as L10, for the same reason.
- **The majority-Byzantine experiment is DONE** (FINDINGS §21, H.77) — run as
  **9 attackers + 1 benign**, NOT the registered 5/0, which is unrunnable (the
  sweep script skips zero-benign cells), starts no rounds at honest `KRUM_F`,
  and has no IDS so the consequence of corruption is unmeasurable.
  `KRUM_F=9`: floor 12 vs fleet 10 — **zero rounds, global model untouched**.
  `KRUM_F=1`: **186/186 rounds valid, 0 poisoners selected**, the lone honest
  client won every round (honest score 189.29 vs lowest poisoner 255.86), and
  **9/9 attackers detected with 0 false positives**.
  **Never quote this as "Krum tolerates 90% Byzantine"** — its guarantee is void
  at f=9 > (n-2)/2. The mechanism is geometry: independent poisoners form a
  shell around the honest update rather than a cluster, so the honest client is
  the centre and wins the argmin by construction (ratio 1.3550 predicted /
  1.3517 measured). Coordinated identical updates are the opposite case and win
  by construction — that is what `KRUM_COLLAPSE_DUPLICATES` is for (H.75.5).
  **That path HAS now fired (H.82): 255/255 rounds collapsed 10 submissions to
  2 distinct vectors** — see the coordinated-poisoning entry below.
  **FL-TP's "Table II class list" is NOT outstanding — it never existed**
  (H.37): Table II is a results table, and FL-TP's five attacks are all
  position falsification on the original VeReMi, so our 5-family collapse is
  category-mismatched and is not an FL-TP comparison. The real comparison is
  the penetration × fleet-size protocol.

**L10 — runtime false positives: CLOSED as a CHARACTERISED LIMITATION.**
**Do not reopen. No further investigation is planned or wanted.**
Cause measured on both sides (FINDINGS §6): `dt_sender` comes from the dataset's
SIMULATED clock in training and WALL CLOCK at runtime. Training is a metronome
at 1.0 s (99.6% in-band, p99 = 1.0013); runtime is a smear (68-71% in-band),
with 14% of observations in a range training never saw. The three `dt_sender*`
features carry 13.08% of Stage 1's split gain, and per-receiver timing
dispersion correlates **r = +0.967 / +0.764** with per-receiver false positives.
This is a limitation of SIMULATION-TRAINED MDS: ETSI EN 302 637-2 allows CAM
intervals of 100-1000 ms driven by vehicle dynamics, and the dataset uses a
fixed 1.0 s — `T_GenCamMax`, the slowest legal rate. Remedy needs
standards-compliant beacon schedules the fixed-rate dataset cannot supply;
out of scope, costed in BUILD_PLAN H.52.5.
**Quote the AGGREGATE with its configuration** (0.55-0.71 FP/vehicle-minute
under a fixed attack mix) — never a single number as a model property; the
per-receiver allocation is erratic (r = -0.104 across identical runs).
Mitigated by the H.47 gate: blacklist precision 0.118-0.212 -> 0.40-0.55.
H.53 shipped `DT_SENDER_CLIP_MAX=30.0` — a practical no-op for the shipped model
(0.152% of training and ~0% of runtime samples exceed it), retained because it
bounds a tail a real channel would produce more often than this dataset does.

**H.55 — the replay wrap artefact, FIXED (FINDINGS §14.5).** A replayed sender
reaching the end of its trace wrapped to row 0 and TELEPORTED 144-1698 m
(62-470× its median step). Four V1 features are per-sender position deltas, so
every benign vehicle manufactured a position-falsification signature ~4-17 times
per 20-minute run, in every run ever done — invisible because the only trace was
`logger.debug`. Fixed by resetting `messageID` at each cursor rewind and
treating a decrease as a trajectory-session boundary. **Runs before H.55 carry
this artefact; do not compare their FP counts against later runs.**

**H.74 — the replay trace-length defect, FIXED (FINDINGS §18.8).**
`replay_source.py` filtered senders on the PRE-dedup ROW count and delivered the
POST-dedup trace. The flat table carries one row per RECEIVING vehicle, so the
inflation is the number of vehicles in range — a property of the MAP, measured
at **2.3x (highway_2) to 69.4x (highway_7)**. A threshold of `WINDOW_SIZE`
against rows therefore excluded nothing on the dense scenarios: senders
delivering as few as ONE message passed it, Stage 2 could never fill a window,
and the container reported subtype `'unknown'` forever. The draw is
DETERMINISTIC (`_stable_index` is `id % n`), so it reproduced exactly every run
— this is the real cause of `zeroSpeedReport` at 0-1% exact naming, not a
sampling artefact. Pass 1 now counts distinct `messageID` (as an Arrow
aggregate, which is FASTER and lighter than the Python loop it replaces), and
the `HARD_MIN` fallback warning is reachable for the first time.
**Every draw moved, so runs before H.74 are not sender-for-sender comparable
with runs after it — the sweep needs re-running.**

**H.57 — TWO DEFAULTS CHANGED (FINDINGS §16). Runs before and after are not
comparable.** `REPLAY_SCENARIO` is now **`highway_7`**, not `all` — a fleet no
longer spans four maps. Chosen by measurement: 55.8% of concurrent sender pairs
are in range there vs 19.1% in urban_7. A V2V channel model exists
(`common/channel_model.py`, range **333 m [M]** from the dataset's own
delivered-message geometry) but is **OFF by default** — enabling it changes
every runtime number. Its RANGE component gates on the CLAIMED position, so it
suppresses position falsification: never enable `V2V_RANGE_GATE` for a
detection-rate measurement. `V2V_PACKET_LOSS` is the safe component.

**H.56 — four audit defects, FIXED (FINDINGS §15).** Two were major: the replay
buffer stored UNSCALED windows, so FL trained the TCN on `sender_pos_y` around
454,574 while inference served it about 0 (this was requirement §6.2, never
implemented); and the shared Stage 2 model was left in TRAIN mode by `fit()`,
putting dropout p=0.25 on the live detector. **FL metrics from before H.56 are
invalid — do not quote them.** Stage 2 preprocessing now has exactly ONE
definition (`_stage2_numeric_block`); the shared model is guarded by
`ids_inference.stage2_lock()` and stays in eval() always.

**Deferred work is registered in FINDINGS §14.** Status as of 2026-08-14:
- **Centralised configuration — DONE** (H.75.6, FINDINGS §19).
- **R3 pseudonym rotation — CLOSED, will not be implemented** (§16.4).
- **Dashboard (option C part A) and map panel — DONE** (H.80, FINDINGS 22.3).
  `benchmark/dashboard.py`, one self-contained HTML page, every number from
  `analyse_sweep.analyse()` so it cannot become a second source of truth. The
  map is the **M1/M2 HYBRID**: M1 and M2 CONVERGED once H.57 pinned the
  scenario, so a vehicle is drawn only on its own scenario's canvas and a run
  spanning maps degrades into genuine small multiples instead of the
  plausible-but-false single frame. M3 was not built. The LIVE view (part B) is
  not built and not scheduled.
- **Five attackers / no benign — SUPERSEDED**, see the majority-Byzantine entry
  above (9 attackers + 1 benign, H.77).
- **The H.47 gate has NO setting that serves both attacks** (H.82.9, FINDINGS
  §23.9) — the grid, measured over 3 thresholds x 4 `min_det` x 6 windows on the
  Sybil log. Every `min_det>=2` cell is **exactly zero out to 120 s**; `min_det=2`
  first fires at 300 s and `min_det=3` only at 600 s, the whole run, at precision
  1.0000. So it is **not** a confidence problem (0.9900 and 0.9950 give identical
  grids) and **not** a precision problem — it is a TIMESCALE problem, and
  doubling the phantom count doubles the window needed, so **the adversary sets
  the parameter**. Sybil wants `min_det=1` (precision 0.9945 there); the standard
  mix needs `>=2` or precision collapses to 0.118-0.212 (§6.9) — so on `min_det`
  ALONE the two requirements are contradictory.
  **CORRECTION (§23.10): the WINDOW axis is NOT contradictory, and §23.6's
  "do not propose raising `BLACKLIST_WINDOW_S`" was reasoning, not
  measurement.** Measured at `min_det=3` across all six sweep cells, 10 s and
  600 s are IDENTICAL (same TP, 0 FP, precision 1.0000) — the window is inert on
  the standard mix, because FPs never repeat a (receiver, sender) pair at any
  horizon (§20.4). So `(min_det=3, window=600 s)` buys **125 Sybil consequences
  at precision 1.0000 for zero measured cost**. It is a MITIGATION, not a
  defence: the attacker sets the timescale (600 phantoms need ~1000 s), the
  per-pair memory grows, and "singleton per pair" is empirical rather than
  guaranteed. **NOT applied** — the shipped default stays `(3, 10 s)` so §20/§21/
  §23 stay comparable. The real remedy is unchanged and NOT scheduled: an
  AGGREGATE signal on rate of distinct NEW identities per receiver per unit time
  (H.48.3(4)), alongside the per-sender gate rather than replacing it.
- **Multi-identity Sybil — IMPLEMENTED** (H.79, FINDINGS 22.2), OFF by default
  via `SYBIL_MULTI_IDENTITY`. Resolves H.48's Option A while keeping Option D's
  condition: the caveat is printed at the point of use. Measured structure
  **1.02 messages per identity** across 44,408 available phantoms, so Stage 2
  CANNOT name it. **RUN 2026-08-14 (H.82, FINDINGS §23.6): 1,209 verdicts,
  99.7% `stage1_only`/`unknown`, 162 phantoms flagged, 4 FPs, 0 discards —
  `STAGE1_ONLY_CLASSES` is TRUE at runtime for the first time and H.46's
  artefact is gone.** Then the consequence layer did **nothing: 0 gated
  detections, 0 blacklists, 0 crypto escalations.** The H.47 gate accumulates
  per (receiver, sender) pair and the phantom identity IS the sender key — 125
  pairs reached three verdicts, **none within 10 s** (they span 443-503 s, one
  per replay lap). **The "do NOT raise `BLACKLIST_WINDOW_S`" rule is CORRECTED
  in §23.10** — raising it is measurably free on the standard mix and does help
  here, but it buys a factor rather than immunity. H.48.3(4) is confirmed by
  measurement —
  detecting this needs an AGGREGATE signal (rate of distinct new identities per
  unit time), and no per-sender evidence substitutes.
  **Never aggregate Sybil across the two modes.**
- **Coordinated FL poisoning — DONE, both cells** (H.82, FINDINGS §23).
  Validity test passed: **10 submissions from 2 distinct vectors in all 538
  rounds**, so nine containers really did produce byte-identical updates.
  **Collapse OFF: the attack DEFEATS Krum's scoring** — nine poisoners at
  EXACTLY 0.0000 against the honest client's 189, so argmin would have picked a
  poisoner every round — and **283/283 rounds were refused as TIED** by the
  H.51/H.24 gate, which was built for something else entirely.
  **Collapse ON: 255/255 DEGENERATE** — collapsing 10 voters to 2 drops below
  Krum's floor, so the honest client is never selected because no selection
  happens. **0 poisoners selected and 0 checkpoints written in both.**
  **Never quote this as "Krum defeated coordinated poisoning".** The claim is:
  coordinated poisoning is a **denial-of-service against the FL channel, not a
  model-corruption attack** — the model cannot be corrupted this way, and
  learning can be stopped completely. IDS side: 9/9 attackers, 0 FPs, both.
- **Attacker as a full compromised vehicle (option A) — CLOSED, will not be
  implemented** (H.81). It existed to model an INTERMITTENT attacker, and
  H.75.4 retired intermittency: the stealth axis is magnitude, and FINDINGS
  §20.3 answered the question with a cheaper, better instrument (0 poisoners in
  3,516 rounds across two orders of magnitude). Reopen only if a claim requires
  updates individually indistinguishable from honest ones rather than small.

Five earlier attributions were tested and refuted, and the record is retained
in FINDINGS §6.1-6.9. The three ORIGINAL hypotheses below were correctly
refuted: and still stand as
refutations — they are not contradicted by the above:

1. `relative_*` features OOD from replay pairing → **refuted** (H.35): removed
   and retrained as `FEATURE_SET=v1`, matched-threshold FP rate unchanged
   (2.92/min vs V0's 0.81-3.12/min).
2. A frame-invariant `range_rate_error` replacement → **refuted** (H.31): loses
   8 classes to 2 against `pos_consistency_error`, both wins confounded.
3. Absolute-position memorisation → **refuted** (H.36): SHAP attribution puts
   `sender_pos_x/y` at **0.9%** of the upward push.

**H.36's SHAP split still holds as a description of WHICH features push a
benign message over the line:** physics-consistency 29%, **timing 13%**, road
geometry 10%, pairing-dependent features 0.1%. What no longer holds is the
conclusion drawn from it — that a runtime rate of 0.76% matching the offline
0.64% proved an intrinsic error rate. That match now looks coincidental, since
the rate spans 40x across runs. Note that the 13% timing share is the same
feature family H.50 implicates.

**Bound: 0.8-3.1 FP/min at threshold 0.995 on a 6-vehicle fleet** — an OBSERVED
RANGE across runs, not a property of the model. run1_v12 measured 11 FP/min
under a flooding attack mix and run1_v10 measured 0.05, both at the same
threshold. The earlier "~20-25% of verdicts" figure was measured at 0.9635 with
the single-campaign attacker defect and should not be quoted.

**Cancelled as a result:** V2 (drop `sender_pos_x/y/z`) and the harness fixes
B1/B2/B3 — no feature in the V1 model depends on sender/receiver pairing, so
scenario pinning or spatial clustering cannot change a verdict.

## Data sources

- **`dataset/flat/<scenario>/<split>/*.parquet`** — the flattened VeReMi
  NextGen dataset (~15GB, four scenarios). Both generators REPLAY real
  recorded senders from it rather than synthesizing (Part D item 6), via
  `common/replay_source.py`. Mounted read-only into containers.
  Defaults: `REPLAY_SPLIT=Test` (the split the IDS did **not** train on —
  never default this to Train, that would demo detection on memorised data)
  and **`REPLAY_SCENARIO=highway_7`** (H.57 — a fleet no longer spans four
  maps). H.75.6 fixed a live drift here: the CODE fallback was still `all`
  while compose said `highway_7`, so any run outside compose silently spread
  the fleet across maps 2-3 km apart. Both now say `highway_7`.
- `feature_stats.json` / `attack_feature_stats.json` — **deleted.** They fed
  the retired synthetic generators only.

## Key files

Runtime: `vehicle.py`, `generator.py`, `ids_inference.py`, `attack_logger.py`,
`client.py`, `server.py`, `krum.py`, `fedprox.py`, `crypto_switch.py`,
`continual_trainer.py`, `replay_buffer.py`, `network_controller.py`,
`attacker.py`, `fl_poisoning.py`.

Shared (`common/`): `constants.py`, `class_taxonomy.py`, `message_schema.py`,
`model_tcn.py` (Stage 2 architecture, shared by vehicle + server + attacker),
`feature_engineering_online.py` (streaming equivalent of the batch training
features), `replay_source.py`, `fl_crypto.py`, `generate_network_keys.py`.

Training: `gbt-tcn_v1.ipynb` (the live notebook — `ids_training_v2.ipynb` is
retired and deleted), `ids_gbt_tcn/`.

## Working conventions

- **SWEEP THE AXIS, DO NOT ARGUE ABOUT IT (FINDINGS §24.1).** Both wrong
  claims of the last month came from reasoning about a parameter instead of
  measuring it: the s=0.037 parity prediction (used benign-MAX where Krum
  takes an ARGMIN; true parity ~0.0008) and "raising `BLACKLIST_WINDOW_S`
  destroys precision" (the window is INERT on the standard mix — measured
  identical at 10 s and 600 s in all six cells). Both were refuted by a sweep
  taking minutes on data already on disk. Where a parameter can be swept
  cheaply, sweep it before asserting; where it cannot, say "not measured".
- **NEVER run a blanket substitution over `BUILD_PLAN.md` or `FINDINGS.md`.**
  Both are CHRONOLOGICAL records: a count, a rate or a date inside a dated
  entry is an OBSERVATION of that day, not a variable to be kept current. A
  `sed -i 's/1,866/1,867/g'` after H.140 silently rewrote H.139's suite count
  to a figure that was not true when it was written (H.142). Only the
  current-state documents — CLAUDE.md, README.md, PAPER.md, REPORT.md,
  PAPER_OUTLINE.md — may be synced in bulk, and that is exactly the
  `CURRENT_STATE` list `tests/test_phase46_doc_currency.py` maintains.
- **There IS a version history: ~35 dated `project_*.rar` snapshots in the
  archive root**, several per working day, each holding the whole `project/`
  tree. Consult it BEFORE claiming anything is unrecoverable — H.142.2 asserted
  "no backup exists" and answered a corruption question by arithmetic that the
  snapshots answer by diffing (H.143). Extract with
  `"C:\Program Files\WinRAR\UnRAR.exe" e -y <snap>.rar project\<file> <dir>\`.
  It is not a substitute for `git init`, which is still worth doing.
- Minimal token usage, direct technical fixes, no explanatory scaffolding.
- Debug from real Docker logs and Kaggle training logs — evidence-driven, not speculative.
- Specs for AI coding agents must be exhaustive and implementation-ready; do not oversimplify.
- Any paper-comparison accuracy figures: verify binary vs. 20-way before comparing (VeReMi baseline ~88.7% is binary, not 20-way). `benchmark/benchmark_ids.py` now enforces this structurally — the like-for-like comparison is **Stage 1 binary**, and it is MIXED (better accuracy/precision, **worse recall by 18.6 pp** on the deployed V1 model — 17.8 pp under the superseded V0, which several documents used to quote until H.94). Never quote the accuracy gain without the recall regression.
