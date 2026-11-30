# Phase 9 — Benchmarking against the SIX reference papers

Implements Requirements §9. (H.41 expanded the set from three to six, in two
provenance tiers — see `paper_reference.py`.) Every number below is measured or read from a real
artifact. Where a comparison cannot honestly be made yet, this says so instead
of filling the gap.

```
THE ENTRY POINTS
benchmark_ids.py           all six papers — detection + FL comparisons     RUNS HERE
benchmark_crypto.py        PQC per-operation latency + sizes               RUNS HERE
target_model.py            per-mode cost model + S32G3 estimate            RUNS HERE
make_figures.py            16 figures: crypto, detection, FL, negative     RUNS HERE
make_tables.py             all 50 report tables -> results/TABLES.md       RUNS HERE
signoff_audit.py           the seven sign-off passes, re-runnable        RUNS HERE
                           (signoff/ holds one script per pass)
make_report.py             the COMPLETE project report -> REPORT.md        RUNS HERE
dashboard.py               one self-contained HTML report from a log       RUNS HERE
run_penetration_sweep.sh   fleet x penetration sweeps                      NEEDS DOCKER

HOST ENVIRONMENT
requirements.txt           the host venv, pinned to MATCH the image pins.
                           `pip install -r benchmark/requirements.txt`
                           A host on a different pqcrypto benchmarks a library
                           the containers do not run — benchmark_crypto.py
                           refuses to start rather than measure the wrong one.

DATA MODULES — a value lives here ONCE and is imported, never retyped
paper_reference.py         all six papers' published values (PDF-verified)
paper3_reference.py        PQC Fig.1/Fig.2/Table 1 + Dilithium + rationale
our_offline_results.py     our V0/V1 offline metrics, per class
sweep_results.py           the sweep, majority-Byzantine, coordinated
                           poisoning, Sybil and blacklist grids
project_record.py          the measurements that used to live only in
                           FINDINGS prose — runtime per-class detection,
                           the FP characterisation, refuted hypotheses,
                           corrections, defects, limitations, the
                           experiment register and validation evidence
collapse_results.py        FINDINGS 30 and 31: the output-space ceiling,
                           the frozen control, the rehearsal anchor and its
                           pre-registered criterion, the detector-rule sweep
                           and the log-ordering bound

LOG ANALYSIS
analyse_sweep.py           THE log parser — every consumer reuses it
naming_drift.py            output-space collapse + naming on the round axis
anchor_criterion.py        the PRE-REGISTERED verdict on an H.117 anchor run
detector_sigma_sweep.py    FL attack detector: parameter or structural? (H.119)
detector_rule_compare.py   candidate outlier rules across the ladder (H.120)
detector_conformance.py    did the LIVE detector obey the rule? (H.121)
blacklist_grid.py          replays the H.47 gate over captured verdicts
threshold_analysis.py      replays the Stage 1 operating point
attribute_false_positives.py   per-receiver FP attribution

RUN DRIVERS
run_anchor_validation.sh   the H.117 validating run: preflight -> verdict
run_detector_validation.sh the H.121 rule validation, ONE 15-min cell. The
                           clean-fleet second cell was removed in H.130: with
                           no attackers there is no attack traffic, so no
                           replay buffer fills, so Krum never scores and there
                           is nothing to diff. Structural, not flaky.
run_with_dashboard.sh      any validation run, with the live dashboard beside it
live_capture.sh            follow a running fleet's logs, collect on stop
collect_run.sh             provenance bundle for a hand-started run

These drivers carry PRE-REGISTERED CRITERIA and pass/fail gates; use one when a
claim depends on the answer. For an ordinary run — start a fleet, watch it,
stop it when you are done — the top-level scripts are the entry point:

    ../run.sh <tag>     start, and keep running until stopped
    ../stop.sh          capture, analyse, save the artifacts, tear down
    ../doctor.sh        can this machine run it, and does the suite pass

`../RUNNING.md` is the operating manual for all three.

DIAGNOSTICS / ONE-OFF
preflight_sweep.py         can this machine start a sweep?
constrained_sim.py         CPU-quota behaviour
diagnose_stage2_threads.py thread-count effect on Stage 2 (H.69)
dt_reference.py            dataset dt_sender reference distribution
validate_range_rate.py     H.31 feature comparison
automotive_platforms.py    target platform registry, per-field provenance
results/                   JSON + PNG output
```

**Two documents are written for the write-up, not for the code:**
`METRICS_FOR_PAPER.md` (our provenance-tagged figures) and
`RELATED_WORK_FOR_PAPER.md` (the six papers, what is comparable and what is
not). Both are prose layers over the data modules above — if they disagree with
the code, the code wins and the document is stale.

```bash
python3 benchmark/benchmark_ids.py    --json benchmark/results/ids_benchmark.json
python3 benchmark/benchmark_crypto.py --json benchmark/results/crypto_benchmark.json
python3 benchmark/target_model.py     # needs crypto_benchmark.json first
python3 benchmark/make_figures.py
python3 benchmark/analyse_sweep.py    --log <docker log>
python3 benchmark/dashboard.py        --log <docker log> -o reports/run.html
python3 benchmark/make_figures.py     --only ids     # skip the crypto charts

# Is THIS checkout still comparable to the recorded results? (seconds, no Docker)
python3 preflight_reproduce.py
python3 preflight_reproduce.py --print-smoke    # the live confirmation command
```

### Two guards worth knowing about

`tests/test_phase41_benchmark_wiring.py` fails if a result declared in
`sweep_results.py` is not printed by `benchmark_ids.py` — the stale-marker
failure has happened four times, and this closes the class rather than the
instance.

`tests/test_phase42_paper_transcription.py` re-extracts every published number
from the source PDFs on each run (56 assertions, CaTch's Table II alone is 240
values). A wrong digit there would change which attacks we claim to beat and
would survive every other test, because they all read the same transcription.

### Reading `analyse_sweep.py`'s per-class table

Columns `exact` / `family` / `fam conf` come from the family fields the vehicle
started logging in H.38. **A `-` means the log predates H.38 and carries no
family field — it does NOT mean 0%.** Every run captured before that shows `-`,
and reading it as zero would manufacture a regression. `--receivers` sets the
detection denominator; without it the count of `Initialising benign vehicle`
lines is used.

`exact` and `family` score the SAME predictions at two granularities, so
`family >= exact` always holds by construction. What is worth reporting is
where the gap is: on `run2_v9` it is 79.8% vs 92.7% overall, and almost all of
the difference is `suddenConstantSpeed` (0.0% exact / 90.4% family).

---

## The one mistake that would invalidate the evaluation

Paper 2's **88.7% accuracy** is a **binary** malicious-vs-benign result.
Our headline **95.64%** is a **16-class** result. `0.9564 > 0.887` is not a win,
it is a category error.

The only like-for-like comparison is our **Stage 1 binary gate**. That is what
§1 reports, and it is a *mixed* result. `benchmark_ids.py` enforces this
separation structurally — the 16-way number is printed in its own section
labelled "NOT comparable".

---

## 1. vs. Paper 2 (VeReMi preprocessing, Random Forest) — LIKE FOR LIKE

Stage 1 LightGBM gate, calibrated (threshold **0.9681**), held-out **Test**
split, n = 4,600,344.

| metric | ours (V1, deployed) | paper 2 | delta | |
|---|---|---|---|---|
| accuracy | **94.37%** | 88.70% | +5.67 pp | better |
| precision | **95.51%** | 87.10% | +8.41 pp | better |
| recall | 71.72% | **90.30%** | −18.58 pp | **worse** |
| F1 | 81.92% | **88.70%** | −6.78 pp | **worse** |

Confusion: TN 3,754,320 · FP 27,599 · FN 231,461 · TP 586,964

> H.94: this table previously carried **V0's** line (94.59 / 96.11 / 72.52 /
> 82.66, threshold 0.9635). V0 is superseded; V1's calibrated threshold is
> 0.9681.

**Verdict: mixed, and the recall gap is the honest headline.** The gate is
tuned for precision — it raises few false alarms but misses about 28% of
malicious messages. **231,461 attack messages pass unflagged**, and Stage 2
never sees them, so this is the hard ceiling on every downstream number.

Do not quote the accuracy improvement without the recall regression.

## 2. 16-way combined — reported, not compared

V1, the deployed model: accuracy 0.9563 · **macro F1 0.7782** · weighted F1
0.9458. (V0, superseded: 0.9564 / 0.7688 / 0.9459.)

`benchmark_ids.py` now RECOMPUTES these from the shipped confusion matrix —
`combined_pipeline_metrics_*_Test.json` arrived and is in `model/`.

Always quote macro alongside weighted. The 0.77 / 0.95 gap is two classes
failing outright (`timeDelayAttack` F1 0.000, `positionMirroring` 0.172), not
noise.

## 3. vs. Paper 1 (FL-TP) — unblocked; it needs runs, not a table

**CORRECTED (BUILD_PLAN H.37), after reading `fl_base_paper.pdf`.**

> **The 5-class collapse is NOT an FL-TP comparison.** FL-TP's five attacks are
> *constant, constant offset, random, random offset, eventual stop* — **all
> five are position falsification**, on the ORIGINAL VeReMi. Under
> `FLTP_FAMILY` they collapse into a SINGLE family, `PositionFalsification`.
> Our five are behavioural families spanning position/speed/heading/replay/DoS.
> Both are the number 5; they measure different things.
>
> FL-TP's **Table II is "EXPERIMENTAL PERFORMANCE"** — accuracy and error by
> penetration × fleet size. It contains **no class list**, so the long-recorded
> blocker "obtain FL-TP's Table II class list" was never obtainable.
>
> `FLTP_FAMILY` is retained ONLY as our own behavioural grouping for internal
> family-level reporting. Do not present a number from it as an FL-TP result.

Also note FL-TP's accuracy counts a judgement correct when the predicted attack
ID is within a threshold η of the true ID — attack IDs treated as ordinal, not
exact-match multi-class accuracy. Their 0.959-0.979 is therefore not directly
comparable to our 16-way 0.9563, and η is not recoverable from the paper.

**What IS comparable: the protocol.** FL-TP sweeps penetration 0.25/0.50/0.75
across fleets of 4/10/20 (Table I and II) — exactly what
`run_penetration_sweep.sh` implements.

**Penetration sweeps (0.25/0.50/0.75) × fleet sizes (4/10/20): not run.**
Nine full multi-container runs; needs Docker and the dataset.
`run_penetration_sweep.sh` drives them. Note fleets ≤ 3 make Krum fall back to
"first client's weights" — the script flags those rows as not comparable.

## 4. vs. Paper 3 (PQC automotive)

Paper 3's published data is transcribed in `paper3_reference.py` — Fig. 1
(KEM), Fig. 2 (signatures), Table 1 (sizes). Only the primitives this project
uses are carried; **Kyber512, Lightsaber/Saber/Firesaber and all three
CRYSTALS-Dilithium levels are omitted as irrelevant.**

Charts in the paper's own style: `results/fig1_kem.png`,
`results/fig2_signatures.png` (`python3 benchmark/make_figures.py`).

### 4.1 Hardware classes — the distinction that drives everything

Paper 3's four targets are **not one class**:

| target | silicon | class |
|---|---|---|
| Renesas R7F7015032 | RH850 | automotive **MCU** |
| Aurix TC375 LK | TriCore @300 MHz | automotive **MCU** |
| Raspberry Pi 2 | Cortex-A7 @900 MHz | application cores |
| Raspberry Pi 4 | Cortex-A72 @1.5 GHz | application cores |

The deployment target is **NXP S32G-class**. An S32G274A is 4× **Cortex-A53
@1.0 GHz** plus 3× lockstep Cortex-M7 — a *network processor*, not an MCU. A
V2X stack and its crypto run on the A53 application cores; the M7s do
real-time safety control. Those A53s sit **between RPi2 and RPi4**.

So: **primary reference = the RPi2–RPi4 bracket** (S32G A53 proxy);
**floor = Aurix/Renesas** (an MCU-only ECU deployment).

> **H.98 — this corroboration is RETIRED.** It read: *our measured Kyber768
> (0.200 / 0.187 / 0.071 ms) lands on the paper's RPi4 column
> (0.17 / 0.21 / 0.24).* On the current record (`Harsha-3`, 200 iterations)
> ML-KEM-768 measures 0.031 / 0.034 / 0.042 ms — about **5x faster** than RPi4.
> The bracket never depended on it (it is derived from the paper's own RPi2 and
> RPi4 columns), and the agreement was a property of one host, not evidence.
> Do not restate it with the new numbers.

### 4.2 Size validation vs. Table 1 — exact match

Sizes are the one axis that transfers exactly across hardware.

| algorithm | field | ours | paper | |
|---|---|---|---|---|
| FALCON-512 | public key | 897 | 897 | **exact** |
| FALCON-512 | private key | 1281 | 1281 | **exact** |
| FALCON-1024 | public key | 1793 | 1793 | **exact** |
| FALCON-1024 | private key | 2305 | 2305 | **exact** |
| FALCON-512 | signature | ~654–657 | 666 | variable-length by design |
| FALCON-1024 | signature | ~1260–1267 | 1280 | variable-length by design |
| ECDSA P-256 | signature | 71 | 64 | ours DER, paper raw r‖s |

Key sizes matching exactly **confirms identical FALCON parameter sets** —
the precondition for the latency projection below meaning anything. FALCON
signature length genuinely varies per signature; ours moved between runs.

### 4.3 Measured latency (x86_64, 60 iterations, mean ms)

| operation | keygen | sign / encap | verify / decap |
|---|---|---|---|
| ML-KEM-768 | 0.200 | 0.187 | 0.071 |
| ML-KEM-1024 | 0.240 | 0.274 | 0.124 |
| FALCON-512 | 24.505 | 7.709 | 0.071 |
| FALCON-1024 | 79.087 | 15.893 | 0.118 |
| ECDSA P-256 | 0.019 | 0.029 | 0.066 |

**End-to-end per message, through the real `crypto_switch.py`:**

| | sign+encrypt | verify+decrypt | wire |
|---|---|---|---|
| MODE_NORMAL | 0.059 ms | 0.431 ms | 1,953 B |
| MODE_SECURE | 17.557 ms | 0.539 ms | 6,517 B |

Escalation costs roughly **21–37× latency** (run-to-run jitter is large on the
sub-millisecond normal path) and **3.3× bandwidth**. The cost is almost
entirely **FALCON-1024 signing**; verification is *cheaper* in secure mode and
the KEM is negligible.

### 4.4 Deployment feasibility — the actionable result

Cost placement, verified in `crypto_switch.py` (not assumed):

| cost | frequency |
|---|---|
| signature keygen | **once per process (boot)** |
| KEM encapsulate | **per message** (sender) — H.12 removed epoch caching |
| signature sign | **per message** (sender) |
| signature verify + KEM decapsulate | **per message** (receiver) |
| FALCON-512 epoch beacon | once per epoch (10–15 s) — the only per-epoch work |

Load = fraction of one core with 10 neighbours, **at each mode's own cadence**,
using *the paper's* numbers. Excludes ECDH P-256 (the paper publishes none), so
these are **lower bounds**.

> **Corrected 2026-08-06 (H.25).** These tables previously costed MODE_SECURE
> at 10 Hz. It runs at **2 Hz** by design (`SECURE_MODE_MIN_INTERVAL_S = 0.5`)
> — a 5× overstatement that flipped the RPi2 verdict from OK to INFEASIBLE.
> The cost placement above was also two revisions stale: encapsulation is
> per-message since H.12, not per-epoch, which *understated* the sender.

**MODE_SECURE, FALCON-1024 + Kyber1024 @ 2 Hz — THE DEPLOYED CONFIGURATION**

| target | boot keygen | tx/msg | send | recv | epoch | total | max Hz | verdict |
|---|---|---|---|---|---|---|---|---|
| Raspberry Pi 2 | 0.7 s | 136.06 ms | 27% | 10% | 0.6% | **38%** | 7.3 | **OK** |
| Raspberry Pi 4 | 0.1 s | 30.07 ms | 6% | 1% | 0.1% | **8%** | 33.3 | **OK** |
| Aurix TC375 LK | 24.1 s | 5242 ms | 1048% | 342% | 23.4% | 1414% | 0.2 | INFEASIBLE |
| Renesas R7F7015032 | 27.1 s | 7140 ms | 1428% | 437% | 33.2% | 1899% | 0.1 | INFEASIBLE |

**Sensitivity — the same work @ 10 Hz, i.e. if the throttle were removed**

| target | send | recv | total | verdict |
|---|---|---|---|---|
| Raspberry Pi 2 | 136% | 50% | 187% | INFEASIBLE |
| Raspberry Pi 4 | 30% | 7% | 37% | OK |
| Aurix TC375 LK | 5242% | 1710% | 6976% | INFEASIBLE |
| Renesas R7F7015032 | 7140% | 2187% | 9360% | INFEASIBLE |

> **FALCON-1024 fits across the whole S32G bracket** — 38% at the RPi2 end.
> An earlier version of this file recommended switching MODE_SECURE to
> FALCON-512 on the strength of the 187% figure. **Retracted twice over:** that
> figure is the wrong cadence, *and* FALCON-512 is not a per-message signer in
> this design (it signs the epoch beacon, one operation per 10–15 s, shown in
> the `epoch` column above). MODE_NORMAL signs with ECDSA P-256, so
> FALCON-1024-per-message is not the steady state either. MODE_SECURE is
> additionally **transient** — 20–40 s per incident — so even the 10 Hz row
> bounds a burst, not a duty cycle. See §4.5 for the per-mode model.

**Conclusions:**

1. **MODE_SECURE is infeasible on MCU-only ECUs** by 1–2 orders of magnitude.
   **Signing is the sole blocker** — the KEM is comfortable everywhere
   (≤123 ms even on the slowest MCU). A PQC V2V design of this shape needs
   application-class silicon, which is exactly what the S32G provides.
2. **Signature keygen is a one-time boot cost, not per-epoch.** This matters:
   FALCON-1024 keygen is 24–27 s on an MCU, which would *exceed the 10–15 s
   epoch lifetime* and make rotation impossible. Because the identity keypair
   is process-cached, it does not. (Note the ECDH+KEM material no longer
   rotates *per epoch* either — since H.12 it is regenerated **per message**
   for forward secrecy, which is why encapsulation now appears in the sender
   column above.)
3. **The parameter set is not the constraint on application-class silicon.**
   FALCON-1024 at the deployed 2 Hz uses 38% of one core at the slowest end of
   the S32G bracket. What makes MODE_SECURE affordable is the **cadence
   throttle plus its transience**, not a weaker signature.

Stack/code-size overhead remains out of scope — it needs cross-compilation to
an MCU toolchain, and the deployment target is application-class silicon.

---

## 5. Runtime behaviour, second Docker run

`analyse_sweep.py` against `docker-logs-2026-08-04T17-16-06.579Z.csv`.
**Two tiers, and conflating them gives wrong numbers:**

| | verdicts (per-message) | blacklistings (also flip crypto) |
|---|---|---|
| total | 2,601 | 88 |
| true positives | 1,957 | 17 |
| false positives | 644 | 71 |
| precision | 0.7524 | 0.1932 |

- Attacker replayed `accelerationMultiplication`; the IDS named it correctly
  **1,319 times (67.4%** of attacker verdicts), 10.0% fell back to `unknown`
  for short windows, the remainder were other subtypes.
- Crypto cycle **symmetric: 47 escalations / 47 reverts**.
- FL reached round 10, 90 Krum selections, **never selected a poisoned
  update**.

**Runtime recall is not reported because it is not derivable from logs** —
vehicles log verdicts, not a denominator of attacker messages received but not
flagged. Any runtime recall figure would be invented. Stage 1's offline Test
recall (0.7252) is the real one.

### The false positives — reported, not tuned

644 of 2,601 verdicts (25%) fell on benign vehicles, 71 escalating to
blacklist + crypto switch.

**Cause:** the `relative_*` features (relative position, speed, heading between
sender and receiver) are computed live between a replaying container and
whichever container receives it. In the recorded dataset those pairs never
existed — every receiver is a different vehicle than the one the message was
recorded against. So `relative_*` is out-of-distribution for **every** pair,
benign or not, and Stage 1 was trained on in-distribution values.

**A hypothesis that was tested and refuted:** that FPs came from
cross-scenario pairs (a highway_7 vehicle receiving urban_2 traffic) with
mismatched coordinate frames. If FPs were uniform we would expect 82%
cross-scenario; observed was **77%**, i.e. slightly *under*-represented.
Cross-scenario mismatch is **not** the driver — the effect is uniform, which
is what points at `relative_*` rather than at geography.

**Not fixed, deliberately.** Correcting it means either retraining Stage 1
without `relative_*` features or recalibrating the threshold on replay-pair
data — both are retrains. Recorded here honestly rather than tuned away.

### 4.5 Per-mode model on real silicon — `target_model.py`

`python3 benchmark/target_model.py` (needs `crypto_benchmark.json` first).

**The actual stack**, read from `crypto_switch.py`:

| | per-message signer | cipher | per-epoch KEM |
|---|---|---|---|
| **MODE_NORMAL** (steady state, ~99% of runtime) | **ECDSA P-256** | AES-256-GCM | ML-KEM-768 |
| **MODE_SECURE** (transient, 20–40 s/incident) | **FALCON-1024** | XChaCha20-Poly1305 | ML-KEM-1024 |
| **epoch beacon** (both modes, 1 per 10–15 s) | **FALCON-512** | — | — |

Receive path has no epoch cache: every inbound message costs verify + ECDH
exchange + KEM decapsulate.

**Primitives Paper 3 omits** (measured here, x86_64, 60 iter, mean ms) —
note ECDH exchange, which is on the per-message receive path in *both* modes
and had never previously been measured:

| primitive | ms | role |
|---|---|---|
| ECDSA P-256 sign / verify | 0.0467 / 0.1561 | MODE_NORMAL per-message |
| ECDH P-256 exchange | 0.0836 | **both modes, per-message rx** |
| AES-256-GCM enc / dec | 0.0026 / 0.0025 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 enc / dec | 0.0061 / 0.0060 | MODE_SECURE cipher |

Per-target values are extrapolated with empirical slowdown factors derived
from the 12 Kyber/FALCON ops where both sides exist, and marked EST.
**RPi2 AES cells are unusable** — the Cortex-A7 has no ARMv8 crypto
extensions, so the lattice-derived factor badly understates it.

**NXP S32G3** (8× Cortex-A53 @1.3 GHz; the 4 lockstep M7s don't run the V2X
stack). Estimated by bracketing both Pi anchors — one A53 core is ~1.75×
faster than an RPi2 core, ~2.36× slower than an RPi4 core.

| mode | tx/msg | rx/msg | chip-wide | single-thread tx | max rate |
|---|---|---|---|---|---|
| MODE_NORMAL | 0.21 ms | 1.92 ms | 0.20/8 cores (2%) | 0% | 4819 Hz |
| MODE_SECURE | 72.98 ms | 2.60 ms | 0.99/8 cores (12%) | **73%** | **13.7 Hz** |

Two constraints, and reporting only the chip-wide one misleads: receive work
fans out across cores, per-message **signing cannot** — one BSM, one thread.
MODE_SECURE's binding constraint is single-threaded signing at 73% of the
100 ms budget.

**vs. RPi4:** ~2.4× slower per core, 8 cores vs 4 → ~0.85× aggregate.
Comparable overall, **strictly worse on the single-threaded path** where
MODE_SECURE lives (RPi4 29.75 ms / 3.4× margin vs S32G3 ~73 ms / 1.4×).

**HSE asymmetry:** the S32G3's security engine accelerates AES, ECC and SHA
but **not lattice PQC** — MODE_NORMAL gains headroom, MODE_SECURE gains
nothing.

**Verdict: an S32G3 is sufficient for the design as configured**, FALCON-1024
MODE_SECURE included, at 10 Hz with ~27% margin. Not comfortable, and the
first thing to re-measure on real hardware — it rests on an IPC-ratio
estimate, not a measurement.
