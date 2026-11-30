# Metrics reference for the paper

Consolidated, provenance-tagged figures for V2V-FL-CryptoAgility. Every number
carries its source. **Do not move a number between provenance classes when
writing.**

| tag | meaning |
|---|---|
| **[M]** | measured by us, real operations, on x86_64 |
| **[P]** | published in Paper 3 |
| **[R]** | reported (vendor / third-party), **not verified by us** |
| **[E]** | estimated by us from architecture + clock — always a bracket |

Regenerate everything: `benchmark_crypto.py --json …` → `target_model.py` →
`make_figures.py`.

---

## 1. Claims we can defend, and the two we cannot

**Defensible:**

1. Exact PQC parameter-set parity with Paper 3 (§3) — key sizes match to the byte.
2. Stage 1 binary detection vs Paper 2's RF baseline (§6) — *mixed* result.
3. Relative cost of crypto escalation (§4) — same machine, same code, so the
   ratio is sound regardless of hardware.
4. Per-mode cost decomposition (§4) — the design's actual steady state.
5. **Byzantine robustness: Krum selected a poisoner 0 times in 3,516 rounds,
   across attack magnitudes from 1.0 down to 0.01** (§7). Supersedes the old
   "0/90", which was too small a base and predated H.24 and H.75.
6. **Runtime detection at fleet scale: 156,763 verdicts, 52 false positives,
   precision 0.9990-1.0000, zero replay discards** across six penetration ×
   fleet-size cells (§7).
7. **Stage 2 inference cost, MEASURED under a 1-core quota: 1.6-1.7 ms**
   (3.1-6.3 ms in the live fleet). This is [M] on x86 under a CFS quota — NOT
   on automotive silicon.
8. **vs CaTch on the same dataset and test split: better on 14 of 15 shared
   attacks, mean F1 0.389 -> 0.765** (§10). Corrected by H.86 from a
   long-quoted "12 of 14 / 0.771" that came from a stale table; every value is
   now generated from `our_offline_results.py`.
9. **Majority-Byzantine and coordinated poisoning, both measured** (§10) — the
   FL story is three results, not one, and they must be told together.
10. **Multi-identity Sybil: detection works, the consequence layer does not**
    (§10). A measured limitation with a named remedy, not an omission.

**THE OPERATING POINT — state it on every detection figure (H.93).**
Offline metrics (the CaTch comparison, per-class F1, the confusion matrix) are
at Stage 1's calibrated threshold **0.9681**. Every runtime figure (§20-§23:
the sweep, FL cells, Sybil) is at **0.9950**, set via `IDS_STAGE1_THRESHOLD`.
Two operating points on one model — an offline F1 and a runtime detection rate
are not two measurements of one quantity.

**Not defensible, do not claim:**

- *"We beat Paper 3's latency."* Different silicon class. We never ran on their hardware.
- *"Our 95.64% beats Paper 2's 88.7%."* 16-class vs binary. Category error. See §6.

---

## 2. The system under test

| | MODE_NORMAL (steady state, ~99% of runtime) | MODE_SECURE (transient, 20–40 s per incident) |
|---|---|---|
| per-message signature | ECDSA P-256 | FALCON-1024 |
| payload cipher | AES-256-GCM | XChaCha20-Poly1305 |
| key agreement (**per message**) | ECDH P-256 + ML-KEM-768 | ECDH P-256 + ML-KEM-1024 |
| BSM cadence | 0.1 s (10 Hz) | 0.5 s (2 Hz), by design |

Continuous in both modes: a **FALCON-512 epoch beacon** every 10–15 s,
endorsing this vehicle's ECDSA *and* FALCON-1024 keys. Receive path is not
epoch-cached — every inbound message costs verify + ECDH exchange + KEM decap.

Both modes are **hybrid** (classical ECDH *and* post-quantum KEM), so ECC is
not a fallback.

---

## 3. Size parity with Paper 3, Table 1 — exact [M] vs [P]

| algorithm | field | ours [M] | paper [P] | |
|---|---|---|---|---|
| FALCON-512 | public key | 897 | 897 | **exact** |
| FALCON-512 | private key | 1281 | 1281 | **exact** |
| FALCON-1024 | public key | 1793 | 1793 | **exact** |
| FALCON-1024 | private key | 2305 | 2305 | **exact** |
| FALCON-512 | signature | 654–658 | 666 | variable-length by design |
| FALCON-1024 | signature | 1260–1267 | 1280 | variable-length by design |
| ECDSA P-256 | signature | 71 | 64 | ours DER, paper raw r‖s |

Key-size parity proves identical parameter sets — the precondition for any
cross-hardware projection meaning anything. FALCON signature length genuinely
varies per signature (rejection sampling); ours moved between runs.

Also measured [M]: ML-KEM-768 pk/sk/ct 1184/2400/1088; ML-KEM-1024 1568/3168/1568.

---

## 4. Measured latency [M] — `Harsha-3`, MEDIAN of 200 iterations

> **H.98.** Measured on the SAME machine as every runtime figure in §7 — the
> first time this project's crypto and runtime numbers describe one host.
> pqcrypto 0.3.4. **Medians, not means** (H.96): FALCON
> signing is rejection-sampling based. The sustained-LOAD model in §5 keeps the
> mean by design. Three earlier records disagreed by up to 60% and named no
> host; they are retired to `benchmark/results/superseded/`.

**Primitives Paper 3 publishes:**

| operation | keygen | sign / encap | verify / decap |
|---|---|---|---|
| ML-KEM-768 | 0.031 | 0.034 | 0.042 |
| ML-KEM-1024 | 0.044 | 0.048 | 0.059 |
| FALCON-512 | 8.232 | 2.522 | 0.024 |
| FALCON-1024 | 23.111 | 5.509 | 0.049 |

**Primitives Paper 3 does NOT publish — our contribution.** These are the whole
of MODE_NORMAL, both ciphers, and the entire receive path:

| primitive | ms | role |
|---|---|---|
| ECDSA P-256 sign | 0.0164 | MODE_NORMAL per-message (tx) |
| ECDSA P-256 verify | 0.0430 | MODE_NORMAL per-message (rx) |
| ECDH P-256 keygen | 0.0077 | both modes, per-epoch ephemeral |
| ECDH P-256 exchange | 0.0310 | **both modes, per-message (rx)** |
| AES-256-GCM encrypt / decrypt | 0.0004 / 0.0003 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 encrypt / decrypt | 0.0019 / 0.0019 | MODE_SECURE cipher |

**End-to-end through the real `crypto_switch.py`:**

| | sign+encrypt | verify+decrypt | wire |
|---|---|---|---|
| MODE_NORMAL | 0.110 ms | 0.147 ms | 1,982 B |
| MODE_SECURE | 5.722 ms | 0.168 ms | 6,542 B |

**State WHICH escalation ratio you mean.** They differ by more than 2x:

| definition | ratio |
|---|---|
| send path (sign + encrypt) | **52x** |
| round trip (send + receive) | **23x** |
| bandwidth | **3.3x** |

The cost is almost entirely FALCON-1024 signing; verification is *cheaper* in
secure mode and the KEM is negligible. **This has held across all four recorded
runs, two machines and three sample sizes.**

**Cost placement** (verified in code, not assumed):

| cost | frequency |
|---|---|
| signature keygen | once per process, then rotated every 3–4 beacons (30–60 s) |
| ECDH + KEM agreement | **per message** (both modes, both directions) |
| signature sign / verify | **per message** |
| AEAD encrypt / decrypt | **per message** |
| FALCON-512 beacon | once per epoch (10–15 s) — the ONLY per-epoch work left |

Per-message key agreement: **0.065 ms normal / 0.079 ms secure**.

---

## 5. Target hardware

### 5.1 Platform table

| platform | silicon | PQC | provenance |
|---|---|---|---|
| Renesas R7F7015032 | RH850 MCU | software | [P] |
| Infineon AURIX TC375 (TC3x) | TriCore @300 MHz | software | [P] |
| Infineon AURIX TC4Dx | TriCore @500 MHz, 28 nm | **native HW PQC**, ISO/SAE 21434, ASIL-D | [R], modelled via TC3x |
| NXP S32G274A | 4× Cortex-A53 @1.0 GHz + HSE | HSE for AES/ECC/SHA; lattice in SW | [R] |
| NXP S32G3 (S32G399A) | 8× Cortex-A53 @1.3 GHz | as above | [E] |
| NXP i.MX 9 | Cortex-A55 @1.7 GHz | EdgeLock | [R], no figures |
| TI TM4C1294 | Cortex-M4F @120 MHz | software | [R] |
| Raspberry Pi 2 / 4 | Cortex-A7 @900 MHz / A72 @1.5 GHz | software | [P] |

### 5.2 AURIX TC4Dx — how to state it

No per-operation PQC figures exist for the TC4Dx, so it is modelled by
clock-scaling **TC3x** (Paper 3's published TC375 column) from 300→500 MHz.
Same family, so clock scaling is defensible; cross-architecture scaling never is.

| primitive | TC375 [P] | TC4Dx software bound [E] |
|---|---|---|
| FALCON-512 sign | 2338.48 | 1403.09 |
| FALCON-1024 sign | 5121.28 | 3072.77 |
| FALCON-1024 verify | 54.01 | 32.41 |
| Kyber768 encap | 80.58 | 48.35 |
| Kyber1024 encap | 121.05 | 72.63 |

**Required phrasing.** These model the **software** path and give the part
**no credit for its PQC accelerator**, which is its entire value proposition.
They are a **worst-case lower bound on the TC4Dx, not a prediction of it.**
Writing "the TC4Dx cannot run this" would be as wrong as writing "it is fast."
The accelerator's throughput is the single most valuable missing datapoint in
this work — name it as future work.

### 5.3 S32G3 estimate [E]

Bracketed from both Pi anchors via integer-IPC × clock (A7@0.9≈1.71,
A53@1.3≈2.99, A72@1.5≈7.05): one S32G3 core is ~1.75× faster than an RPi2
core and ~2.36× slower than an RPi4 core.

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


### 5.4 Reported claims — one to use, one to drop

- **Use:** S32G274A NTRUEncrypt **0.28 ms / 2.24×10⁵ cycles** [R]. Internally
  consistent (2.24e5 ÷ 0.28e-3 = 8.0×10⁸ ≈ the part's clock).
- **Drop:** *"66× faster than classical ECDH."* It implies ECDH costs 18.5 ms
  on that part; a P-256 scalar multiplication on a 1 GHz A53 is ~0.3–2 ms in
  software and far less via the HSE, and our own S32G3 estimate is
  0.28–0.42 ms. Cite the NTRU figure, omit the comparison.
- **Context, not evidence:** TI TM4C1294 hybrid IKEv2 (ECDH-P384 + ML-KEM-768)
  adds 98.2 ms / +2.9% to SA establishment, +42% traffic, no IP fragmentation
  [R]. This is a **session-establishment** cost, so it maps onto our
  **per-epoch** key agreement, *not* per-message signing. Good precedent for
  epoch rotation; says nothing about FALCON.

---

## 6. Detection metrics

**vs. Paper 2 (VeReMi RF) — the only like-for-like comparison, and it is MIXED:**

> **H.94 CORRECTION.** This table previously reported **V0's** Stage 1 line
> (94.59 / 96.11 / 72.52 / 82.66) while `benchmark_ids.py` computed the same
> comparison from **V1**, the DEPLOYED model. Both are shown; quote the V1 row.
> The verdict is MIXED under either.

| metric | **ours, V1 (deployed)** [M] | ours, V0 (superseded) [M] | paper 2, BALANCED [P] | v1 vs balanced | paper 2, NATURAL [P] |
|---|---|---|---|---|---|
| accuracy | **94.37%** | 94.59% | 88.70% | +5.67 pp better | 73.40% |
| precision | **95.51%** | 96.11% | 87.10% | +8.41 pp better | 68.20% |
| recall | **71.72%** | 72.52% | 90.30% | **−18.58 pp worse** | 71.60% |
| F1 | **81.92%** | 82.66% | 88.70% | **−6.78 pp worse** | 69.80% |

Test split, n = 4,600,344. V1 confusion: TN 3,754,320 · FP 27,599 ·
FN 231,461 · TP 586,964. **231,461 attacks pass the gate unflagged** — the hard
ceiling on every downstream number. Never quote the accuracy gain without the
recall loss.

**Their headline 0.887 is on a DOWNSAMPLED, artificially balanced set.** On the
original class distribution the same model gets 0.734, and our figures are
natural-distribution — so the honest like-for-like is the last column. Say
which column any comparison uses.

**16-way combined (report, do not compare):** accuracy 0.9564, macro F1
**0.7688**, weighted F1 0.9459. Always quote macro beside weighted — the gap
is two classes failing outright (`timeDelayAttack` F1 0.000,
`positionMirroring` 0.177).

**Runtime, second Docker run:** 2,601 verdicts, precision 0.752; 88
blacklistings, precision 0.193. Attacker's `accelerationMultiplication` named
correctly 1,319× (67.4%). Crypto cycle symmetric 47/47. **Runtime recall is
not derivable from logs** — do not state one.

**Known limitation (L10):** 25% of runtime verdicts land on benign vehicles,
because `relative_*` features are out-of-distribution for every replay pair.
Reported, deliberately not tuned. The cross-scenario explanation was **tested
and refuted** (77% observed vs 82% expected under uniformity).

---

## 7. Federated learning and runtime detection

**REWRITTEN 2026-08-14 (H.76). The old "0 out of 90" is withdrawn** — 90
selections is too small a base for the claim it carried, and it predates both
H.24 (which found that 257 of 268 selections had chosen an empty-buffer client)
and H.75 (which found that the tie rate was dominated by a harness artefact).

### Byzantine robustness — the quotable result

Fleet 10, 20% penetration, 4 attack classes, highway_7, `cpus: 1.0`,
label-flip poisoning every round, 600 s per cell:

| attack magnitude | poisoner score | benign min | **poisoner selected** |
|---|---|---|---|
| 1.0 | 161.665 | 0.017 | **0 / 693** |
| 0.3 | 48.514 | 0.040 | **0 / 700** |
| 0.1 | 16.168 | 0.034 | **0 / 722** |
| 0.037 | 5.988 | 0.027 | **0 / 737** |
| 0.01 | 1.622 | 0.131 | **0 / 664** |

**0 poisoners selected across 3,516 scored rounds**, at 94.7-99.5% round
validity. Krum's score scales LINEARLY with attack magnitude (ratios reproduce
the nominal strength to five significant figures), which is what an unsquared-L2
score must do under a linear interpolation of the update.

**State it as a gap we FILL, not a comparison we win.** Gurjar et al. compare
aggregation strategies under benign clients only — no adversarial client, no
Byzantine-robust aggregator. There is no baseline to beat.

### Runtime detection at fleet scale

Six cells (fleet 10 and 20 × penetration 0.25/0.50/0.75):

| | |
|---|---|
| verdicts | **156,763** |
| false positives | **52** (precision 0.9990-1.0000) |
| exact subtype naming | 0.950-0.969 |
| replay discards | **0** |
| blacklist precision at `min_det>=2` | **1.0000** (307 TP, 0 FP) |

**Every false positive is a singleton per (receiver, sender) pair**, so
requiring two detections eliminates all 52 at zero true-positive cost. They do
arrive in fleet-wide time-correlated bursts, which is a shared trigger not yet
identified.

### Structural limits that must travel with any FL number

- Krum needs > `KRUM_F + 2` clients, and the server floor is
  `max(MIN_AVAIL, MIN_FIT, KRUM_F + 3)`. Below it no round starts — at
  10v/0.75p that is correct behaviour, not a failure.
- At `n = KRUM_F + 3` the neighbour count `k = n-f-2 = 1` and the two
  mutually-closest clients ALWAYS tie, so no round can produce a unique winner
  (H.29). Unambiguous Krum needs `n >= f + 4`.
- Any run supporting an FL claim needs **3+ attack classes**: a narrow mix
  makes replay buffers converge under Redis broadcast and ties Krum (H.51,
  ~4.1% of rounds at the current settings).
- **Runtime RECALL is not derivable from logs.** Vehicles log verdicts, not a
  denominator of attacker messages received-but-not-flagged. Use Stage 1's
  offline Test recall (0.7252) and say so.

---

## 8. Figures

| file | content |
|---|---|
| `results/fig1_kem.png` | ML-KEM 768/1024 across Paper 3's four targets + ours, log scale |
| `results/fig2_signatures.png` | FALCON-512/1024, same layout |

Both restricted to primitives we use — Kyber512, Saber/Lightsaber/Firesaber
and all Dilithium levels are excluded as irrelevant. Our column is visually
separated and labelled a different hardware class: it is there **for scale,
not as a competing result**.

**The full set is twenty-nine figures and fifty tables**, indexed in
`results/TABLES.md` and in REPORT.md Appendix A. The seven added for FINDINGS
30 and 31 are listed here because those sections had no figure at all until
H.146 and a reader looking for them would not have found them:

| file | table | content |
|---|---|---|
| `results/fig23_output_ceiling.png` | T45 | effective output labels across eleven runs; the ~4-5 ceiling continual training imposes |
| `results/fig24_no_threshold.png` | T45 | naming on the round axis — the refutation of the threshold framing |
| `results/fig25_anchor_recovery.png` | T48 | collapsed / anchored / frozen on the same ten classes, and the one class the residual lives in |
| `results/fig26_detector_rules.png` | T49 | four detector rules, in two panels that never share an axis |
| `results/fig27_zscore_ceiling.png` | T49 | sqrt((n-k)/k) against penetration: why the shipped rule was blind by arithmetic |
| `results/fig28_frozen_control.png` | T46 | the frozen control per class, with what training cost in CPU and latency |
| `results/fig29_log_ordering.png` | T50 | what the ordering ambiguity leaves invariant, and what it moves |

**Every figure exists in both themes**: `results/` for print,
`results/dark/` for presentation. Two selected palettes, not one palette and
an inversion.

**Provenance for all seven is [M]**, from
`naming_drift.py`, `anchor_criterion.py` and `detector_rule_compare.py` over
logs already on disk. None of them required a new run, and
`benchmark/collapse_results.py` holds every value exactly once so a figure
cannot disagree with the table beside it.

---

## 9. Honest limitations to state explicitly

1. **No hardware measurements.** Every automotive figure is published,
   reported, or estimated. We had laptops only. `constrained_sim.py` emulates
   CPU *time* via Docker quota but cannot reproduce microarchitecture, cache,
   ISA crypto acceleration, or hardware PQC accelerators.
2. **MODE_SECURE fragments the MTU.** 6,542 B vs 1,982 B → 5 datagrams at
   1500 B; still fragments on CAN-XL (2048 B). The TM4C1294 precedent
   deliberately stayed under the MTU.
3. **Paper 1 (FL-TP).** CORRECTED in H.37 — see FINDINGS §10. The 5-family collapse is
   implemented but needs the combined confusion matrix; penetration sweeps
   need nine Docker runs. **The family grouping is OURS and is NOT comparable
   to FL-TP's five classes**, which are five position-falsification subtypes on
   the original VeReMi — one family under our grouping. FL-TP's Table II is a
   results table, not a class list. The valid comparison is the PROTOCOL.
4. **Identity rotation is implemented but never validated in Docker.** ECDSA
   and FALCON-1024 rotate every 3-4 epoch beacons (30-60 s); the FALCON-512
   root never rotates. Verified by unit test, not by a multi-container run.
5. **Beacon consumption is new.** The epoch beacon was write-only until
   2026-08-05 — published by every vehicle, subscribed by none. The
   Phase 8b claim that it bounds an ECDSA break to one epoch was therefore
   not operational in either recorded Docker run. Any beacon-dependent
   result must come from a NEW run.
6. **The two recorded Docker runs predate every fix in H.9-H.11.** Cadence,
   beacon consumption, endorsement, rotation-proof blacklisting, executor
   dispatch and locking all landed afterwards. Detection and Krum figures
   still stand; anything touching crypto timing or identity does not.

---

## Runtime detection — the current, supersedent numbers [M]

**Use these, not the earlier run 2-7 figures.** Every run before the 6-vehicle
series was measured under at least one defect since fixed: the single-campaign
attacker (H.26), gapless campaigns (H.26.7), count-only Krum validity (H.24),
or host CPU oversubscription (FINDINGS §7.2).

All 6 vehicles + 1 attacker, threshold 0.995, zero replay discards.

| run | model | precision | FP/min | subtype naming | family naming |
|---|---|---|---|---|---|
| run1_v8 | V0 (33 feat) | 0.9936 | 0.81 | — | — |
| run2_v8 | V0 | 0.9933 | 1.42 | — | — |
| run3_v8 | V0 | 0.9838 | 3.12 | — | — |
| V0 pooled | | | **0.8-3.1** | **63%** | — |
| **run2_v9** | **V1 (27 feat)** | **0.9828** | **2.92** | **79.8%** | **92.7%** |

> **State the naming denominator.** Three defensible ones exist for `run2_v9`
> and they differ: **79.8%** over the 6,815 attacker-sourced verdicts
> attributed to the campaign in flight (the figure above, and FINDINGS §3.4);
> **84.6%** over all 7,131 verdicts as `analyse_sweep.py` reports it, which
> includes 193 true positives falling outside a campaign window; and the
> earlier **78%** from a pre-H.33 pass that predates campaign attribution. Use
> 79.8% — attributed, attacker-only, one denominator shared with the family
> number so the two are comparable. Do not mix them in one sentence.
>
> **Family naming is measured, not free.** 92.7% vs 79.8% is +12.9 pp, and it
> comes almost entirely from one class: `suddenConstantSpeed`, 0.0% exact /
> 90.4% family. Five of seven classes are unchanged. `family >= exact` is
> arithmetic (a coarser partition cannot score lower); the *reportable* result
> is the size and concentration of the gap. **Not comparable to FL-TP's five
> attack subtypes** — H.37.

### What to claim

- **Precision ~0.98-0.99** at threshold 0.995 on a 6-vehicle fleet. [M]
- **Subtype naming 79.8%** under V1, up from 63% under V0 at the same
  threshold, **and family-level naming 92.7%** on those same verdicts. [M]
  Both are logged per message at runtime since H.38, so this is a property of
  the deployed system and not a post-hoc regrouping.
  **Qualify with continual training.** Every naming figure here was measured in
  a federated session of at most 566 aggregation rounds. Continual training
  collapses Stage 2's OUTPUT SPACE — three classes fell to ~0% exact in a
  1,114-round session, and a control with local fine-tuning disabled held them
  at 97% across 4,954 rounds (FINDINGS §31, H.113/H.114). It is NOT a gradual
  drift and **the two session lengths are not a threshold** (§31.7): four labels
  absorbed 95.5% of the degraded run's verdicts, normalised output diversity
  0.51 against the control's 0.98. Detection, precision and Krum are unaffected
  in both directions. Do not extrapolate naming to a continuously running
  fleet.
  **SUPERSEDED (H.118): quote naming from `final_anchor_001`**, the 10-class
  validating run — 20 clients, 5 attackers, 2 h, 354,605 verdicts.
  **10.75 effective output labels** (vs 3.9-5.4 for every earlier trained run),
  and on the same 10 classes: collapsed 63.1% / **anchored 90.5%** / frozen
  95.7%. Detection precision 1.0000 with 6 FP. The residual is one class,
  `constantPositionOffset` 53.3% vs frozen 97.2%.
  **§20's naming figures have NO HEADROOM (H.115).** The sweep pinned 4 attack
  classes, and continual training holds Stage 2 to ~4-5 effective output labels
  whatever it is shown (3.9-5.4 across every trained run; 11.27 for the one
  untrained run, from 13 classes). A model collapsed onto exactly those 4 and
  one that discriminates all 16 emit IDENTICAL output on that traffic, so
  §20's 86-99% is consistent with either. **Detection, precision, FP counts and
  every Krum result are unaffected** — none depends on the subtype label.
- **Per-class runtime detection replicates within 0.4-5.2 pp** across three
  independent runs. [M] Report per class — the aggregate moves 23 pp on class
  mix alone (FINDINGS §3.2).
- **Byzantine robustness: 170/170 poisoned updates rejected** across all runs,
  attacker scoring 54-108 against ~2.5. [M] Applies ONLY to rounds marked
  VALID under the H.24/H.29 definition.

### What NOT to claim

- **Do NOT claim V1 fixed the runtime false positives.** It did not: 2.92/min
  against V0's 0.81-3.12/min at a matched threshold. The relative-feature
  hypothesis is refuted (BUILD_PLAN H.35).
- **Do NOT compare across thresholds.** `run1_v9` at 0.9681 shows 9.77 FP/min
  and far higher detection; that is the gate, not the model.
- **Do NOT quote an aggregate detection rate** without the class mix beside it.
- **Do NOT quote runtime recall** from any run with non-zero replay discards.

### The residual false-positive rate, stated for the paper [M]

> Residual false positives are driven by the sender's own kinematic and
> physics-consistency features (physics-consistency 29%, timing 13%, road
> geometry 10%), not by the replay harness's sender/receiver pairing (0.1%) or
> by memorisation of map coordinates (0.9%). The rate matches the detector's
> offline behaviour (0.76% vs 0.64% of benign traffic), so it is the model's
> intrinsic error rate rather than a runtime artefact. At threshold 0.995 on a
> 6-vehicle fleet this is **0.8-3.1 false positives per minute, or 1.7% of
> verdicts**.

Attribution measured with LightGBM SHAP contributions on the shipped booster
(`benchmark/attribute_false_positives.py`), signed and reported as
false-positive push minus correctly-classified-benign push.

### Three refuted hypotheses — a reportable methodological contribution [M]

| # | hypothesis | method that refuted it | headline |
|---|---|---|---|
| 1 | receiver-relative features are OOD | retrain + matched-threshold run | FP rate unchanged: 2.92/min vs 0.81-3.12/min |
| 2 | a frame-invariant replacement helps | offline AUC vs the existing top feature | loses 8 classes to 2; both wins confounded by receiver staleness |
| 3 | absolute-position memorisation | SHAP attribution, no retrain | 0.9% of upward push, despite being #2/#3 by split count |

Two lessons worth stating explicitly:

- **Split count is a poor proxy for influence on the decision.**
  `sender_pos_x/y` are #2 and #3 by split count and contribute 0.9% of the
  error.
- **Cheap gates before expensive commitments.** Three measurements costing
  ~2 days avoided two Kaggle retrains and a week of harness engineering
  (B1/B2/B3).

### Do NOT claim

- Do NOT claim V1 fixed the false positives. It did not (hypothesis 1).
- Do NOT quote "~20-25% of verdicts" — superseded, see FINDINGS §6.1.
- Do NOT compare across thresholds; `run1_v9` at 0.9681 is not comparable.
- Do NOT quote an aggregate detection rate without the class mix beside it.
- Do NOT quote runtime recall from a run with non-zero replay discards.


---

## 10. The adversarial FL results, and the two comparisons that need care

Added 2026-08-15. Everything here is [M] and lives once in
`benchmark/sweep_results.py`; `benchmark_ids.py` prints it and
`tests/test_phase41_benchmark_wiring.py` fails if any of it stops being
printed. **Do not retype a number from this section — import it.**

### 10.1 vs CaTch — the like-for-like, and the correction

**Better on 14 of 15 shared attacks, mean F1 0.389 -> 0.765** [M] vs [P].

**H.86 correction.** This was quoted as "12 of 14, mean 0.771" for a long time.
That figure was self-consistent with FINDINGS §2.4's per-class table, but the
TABLE had gone stale — ten of its fourteen rows matched neither V0 nor V1 in
`our_offline_results.py`, so it came from an intermediate run (H.42's
notebook-output trap). The whole difference is two rows: `positionMirroring`
was recorded as a loss (-1.4 pp) and is a small win (+2.7 pp), and
`trafficCongestionSybil` was excluded but is scored offline by the section-8b
relational classifier (+37.1 pp).

Excluding `trafficCongestionSybil` gives **13 of 14 at mean 0.775**. Quote one
form or the other and say which.

**State the task difference every time:** CaTch's per-attack F1 is BINARY
detection of that attack vs benign; ours must also NAME it among 15, and our
combined metric fails if EITHER stage fails. Ours is the harder task, so a
favourable comparison is conservative.

### 10.2 Majority Byzantine — 9 attackers, 1 benign [M]

`KRUM_F=9`: client floor 12 against a fleet of 10 — **zero rounds, global model
untouched**. Protection by refusing to aggregate.

`KRUM_F=1`: **186/186 rounds valid, 0 poisoners selected**, the lone honest
client selected every round (score 189.29 vs lowest poisoner 255.86).

**NEVER quote as "Krum tolerates 90% Byzantine."** Its guarantee needs
`f < (n-2)/2` = 4 and f is 9. The mechanism is geometry: independent poisoners
form a SHELL around the honest update rather than a cluster, so the honest
client is the centre and wins the argmin by construction (ratio 1.3550
predicted / 1.3517 measured). The claim to make is the sufficient condition:
*uncoordinated poisoners cannot displace a lone honest client at any count.*

### 10.3 Coordinated poisoning — the case Krum actually loses [M]

Validity test: **10 submissions from 2 distinct vectors in all 538 rounds**, so
nine containers really did produce byte-identical updates.

| cell | outcome | poisoners selected | checkpoints |
|---|---|---|---|
| collapse ON | 255/255 DEGENERATE | 0 | 0 |
| collapse OFF | 283/283 TIED | 0 | 0 |

With the collapse OFF, nine poisoners scored **exactly 0.0000** against the
honest client's 189 — **`argmin` would have picked a poisoner every round**.
Krum's scoring is comprehensively defeated; two independent structural gates
(the duplicate collapse and the tie detector) convert the attack into refusal.

**NEVER quote as "Krum defeated coordinated poisoning."** The claim is:
*coordinated poisoning is a DENIAL-OF-SERVICE against the FL channel, not a
model-corruption attack* — the model cannot be corrupted this way, and learning
can be stopped completely. IDS side: 9/9 attackers detected, 0 FPs, both cells.

### 10.4 Multi-identity Sybil — detection works, consequence does not [M]

300 identities of 44,408 available, **1.00 messages per identity**.

    verdicts                     1,209
    stage1_only / 'unknown'      99.7%      <- STAGE1_ONLY_CLASSES true at runtime
    phantoms flagged             162
    false positives              4
    gated detections             0
    blacklists                   0
    crypto escalations           0

**The mechanism, measured.** The H.47 gate accumulates per `(receiver, sender)`
pair and the phantom identity IS the sender key. 125 pairs reached three
verdicts; **none within 10 s** — they span 443-503 s, one per replay lap.

Raising `BLACKLIST_WINDOW_S` is measurably free on the standard mix (identical
TP and 0 FP at 10 s and 600 s in all six cells) and would buy 125 Sybil
consequences at precision 1.0000 — but it is a MITIGATION, not a defence: the
attacker sets the timescale. **NOT applied**, so §20-§23 stay comparable.

**Scope:** this reproduces the DETECTION-SIDE structure only. The phantoms
share one process, one keypair and one Redis connection, so PROVISIONING is not
modelled. **Never aggregate Sybil across the single- and multi-identity modes.**

### 10.5 The positioning claim these support

Nobody in the six reference papers combines misbehaviour detection, federated
learning **with a real adversary**, and post-quantum crypto-agility on the
current dataset. Gurjar is the closest FL-VANET work, shares our framework, and
independently prefers FedProx — but has **no adversarial clients at all**.
FL-TP shows a naive aggregator collapsing to 0.160-0.190 past 50% penetration
on a different task, which is qualitative corroboration of the failure our
Byzantine work characterises directly.

See `benchmark/RELATED_WORK_FOR_PAPER.md` for the per-paper detail and the
sentence-level caveats.
