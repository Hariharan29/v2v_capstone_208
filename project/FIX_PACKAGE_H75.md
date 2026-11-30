# FIX PACKAGE H.75 — analysis and implementation spec

**Status: IMPLEMENTED 2026-08-14. This document is the ANALYSIS behind the
package; the record of what shipped is BUILD_PLAN.md H.75.1-H.75.9, and the
consolidated results are FINDINGS.md 18.10-18.12 and 19.**

Kept as-is rather than rewritten, because it holds the options that were
weighed and REJECTED — which is the part a later session cannot reconstruct
from the code. Where the shipped answer differs from what this document
recommended, the difference is noted inline below and explained in H.75.

Two recommendations here were overtaken by measurement during implementation:
- 10 said "add fleet 5"; it was analysed and **NOT** taken (FINDINGS 18.10).
- 14.6 recommended E + C with A held; that is what shipped, but the reason
  sharpened — an honest client trains on PSEUDO-LABELS from its own Stage 2, so
  option A is the ONLY faithful abstention and the cheap variants were not
  merely weaker but wrong (H.75.4).

Every number below is measured on this machine unless tagged otherwise.

Suite at time of writing: **31 files, 870 checks, 0 failed.**

---

## 0. Disposition of the fifteen items raised

| # | item | disposition |
|---|---|---|
| 1 | Dashboard, map panel, 5-attacker run, multi-identity Sybil, R3 | Scheduling decisions recorded in §1. **R3 CLOSED — will not be implemented.** |
| 2 | Centralised config | Spec in §2. Not implemented. |
| 3 | Background FALCON keygen | **Already implemented and the further step already rejected on measured grounds.** §3. No work needed; one stale marker to close. |
| 4 | Paper 3 hardware tables | Deferred to after the new sweep. No action now. |
| 5 | `combined_pipeline_metrics` added | **Received and verified. It unblocks a NEW RESULT** — §5. Two defects in how it is picked up. |
| 6 | Threshold mechanism | Four options with implications, §6. **Decision required.** |
| 7 | Sweep settings/metrics capture | Spec in §7. |
| 8 | CLAUDE.md changes | Spec in §8. |
| 9 | Wire sweep into `benchmark_ids.py` | Deferred until the new sweep. No action now. |
| 10 | Gurjar fleet-5 cell | Spec in §10, **with a constraint that limits it to one penetration.** |
| 11 | Blacklist-tier sweep | §11. It is **not** a threshold grid and cannot be done with the existing tool. |
| 12 | Byzantine axis as a filled gap | Wording fixed in §12 for the write-up. |
| 13 | Reconcile stale docs | §13. |
| 14 | Attacker stealth | §14. **A fourth option neither of us had named, and it is the recommendation.** |
| 15 | Document everything | This file. |

---

## 1. Deferred register, updated

- **Dashboard (§14.1) and map panel (§14.2)** — deferred until the sweep is
  passing and the fixes are in. Option C stands for the dashboard; the map
  panel's fidelity contract is still the open question and does not need
  answering until then.
- **Five attackers / no benign (§14.3)** — runs after the sweep. ~15 min.
  Predicted headline "fails safe", not "corrupts".
- **Multi-identity Sybil (§13 item 7 / H.48)** — **remains deferred, option D
  stands** (measure honestly, print the caveat). Revisit only if another part
  of the work creates a need.
- **R3 pseudonym rotation (§16.4) — CLOSED. Will not be implemented.**
  Record the reason with the closure so it is not reopened: rotation breaks
  per-sender state by design, and `dt_sender`, `pos_delta_mag`, the rolling
  windows and the H.47 blacklist gate all key on sender identity. The
  privacy-versus-detection tension is a research question, not a polish item.

---

## 2. Centralised configuration — implementation spec (§14.4 option C)

### 2.1 Measured surface

Re-measured for this spec, service by service, comparing every
`os.environ.get` / `os.environ[...]` reachable from each service against what
`docker-compose.yml` declares for it:

| service | env names read | declared in compose | not overridable |
|---|---|---|---|
| vehicle | 28 | 14 | **15** |
| attacker | 26 | 14 | **13** |
| fl_server | 37 | 15 | **23** |

**vehicle (15):** `BLACKLIST_FANOUT_WARN`, `BLACKLIST_MIN_DETECTIONS`,
`BLACKLIST_WINDOW_S`, `DT_SENDER_CLIP_MAX`, `IDS_RX_PROFILE`,
`IDS_RX_PROFILE_EVERY_S`, `IDS_TIMING_LOG_EVERY_S`, `IDS_TIMING_PROBE`,
`OMP_NUM_THREADS`, `REPLAY_DATASET_ROOT`, `REPLAY_SPLIT`, `REPLAY_SUBSET`,
`TORCH_MAX_THREADS`, `V2V_CHANNEL_SEED`, `VEHICLE_ID`

**attacker (13):** `DT_SENDER_CLIP_MAX`, `OMP_NUM_THREADS`,
`REPLAY_DATASET_ROOT`, `REPLAY_SPLIT`, `TORCH_MAX_THREADS`,
`V2V_CHANNEL_MODEL`, `V2V_CHANNEL_SEED`, `V2V_COMM_RANGE_M`,
`V2V_PACKET_LOSS`, `V2V_PDR_BASE`, `V2V_PDR_FULL_RANGE_M`, `V2V_RANGE_GATE`,
`VEHICLE_ID`

**fl_server (23):** `BELOW_FLOOR_BACKOFF_S`, `BELOW_FLOOR_WAIT_AFTER_ROUNDS`,
`CONTINUOUS_MAX_ROUNDS`, `DT_SENDER_CLIP_MAX`, `FL_CHECKPOINT_FILENAME`,
`FL_LEARNING_RATE`, `KRUM_HISTORY_MAX`, `KRUM_TIE_ABS_EPS`,
`KRUM_TIE_REL_EPS`, `METRICS_HISTORY_MAX`, `MU_FINAL`, `OMP_NUM_THREADS`,
`REPLAY_DATASET_ROOT`, `SAMPLE_RETRY_DELAY_S`, `TORCH_MAX_THREADS`,
`V2V_CHANNEL_MODEL`, `V2V_CHANNEL_SEED`, `V2V_COMM_RANGE_M`,
`V2V_PACKET_LOSS`, `V2V_PDR_BASE`, `V2V_PDR_FULL_RANGE_M`, `V2V_RANGE_GATE`,
`VACUOUS_BACKOFF_S`

### 2.2 THE HAZARD — `OMP_NUM_THREADS` MUST NOT BE ADDED TO COMPOSE

`common/cpu_budget.sh` line 80 begins:

    if [ -n "${OMP_NUM_THREADS:-}" ]; then
        echo "[cpu_budget] OMP_NUM_THREADS=$OMP_NUM_THREADS already set — leaving it alone"
        return 0
    fi

Declaring `OMP_NUM_THREADS` in compose with any non-empty value makes the
helper no-op, which **silently reverts the entire H.69 thread cap** — the fix
worth a 2,300x latency improvement. Declaring it as an empty passthrough is
also unsafe: it depends on whether compose renders an unset variable as absent
or as empty, and that is a behaviour we would be relying on rather than
controlling.

**Rule: `OMP_NUM_THREADS` is EXCLUDED from the config surface, and the drift
test must assert it is NOT declared in compose for any service.** This
inverts the direction of the test for one variable, and that inversion is the
single most important line in this section.

### 2.3 Classification of the 51

**Excluded — derived or build-time, must never become tunables:**

| name | why |
|---|---|
| `VEHICLE_ID` | derived from the Redis counter (H.43). A value in compose or a Dockerfile defeats it. |
| `OMP_NUM_THREADS` | §2.2. |
| `REPLAY_DATASET_ROOT` | resolved from the mount; a container never needs the dev layout. |
| `FL_CHECKPOINT_FILENAME` | inside the image; `model/` is COPYed, not mounted (§14.3). |

**Included — genuine tunables, 47 of them.** All become `${VAR:-default}`
passthroughs in compose and all move behind `common/runtime_config.py`.

### 2.4 The three parts

- **A — `.env` plus passthrough-only compose.** One file holds every tunable.
  Compose uses `${VAR:-default}` exclusively. **No Dockerfile declares any
  tunable ENV.** Compose reads `.env` automatically. ~0.5 day.
- **B — `common/runtime_config.py`.** One module every service imports. Every
  environment read and every documented default in one place, replacing the
  scattered `os.environ.get` calls. Values are read ONCE at import and frozen,
  so a late read cannot see a different value than an early one. ~1 day.
- **C — the drift test**, `tests/test_phase35_runtime_config.py`:
  1. every tunable in `runtime_config.py` is DECLARED in compose for each
     service that reads it;
  2. no compose value is a literal — all are `${VAR:-...}` (the H.58 trap);
  3. no Dockerfile sets any tunable ENV (the H.20/H.43 trap);
  4. **`OMP_NUM_THREADS` is NOT declared anywhere in compose** (§2.2);
  5. no runtime module outside `runtime_config.py` calls `os.environ.get` for
     a name on the tunable list — this is what stops the surface re-scattering;
  6. bug injection: removing any one passthrough fails the test by name.

**Why C is the part that matters:** A and B are conventions, and a convention
is what failed **twelve** times (H.20/H.23, H.39, H.43, H.49, H.51, H.58,
H.68, H.72, H.74, plus the threshold in §6). The test is the only component
that prevents a thirteenth.

**Total ~1.5 days.** Full suite must pass after, and the expectation is that
`test_phase23_sweep_scaling` and `test_phase31_channel_and_perf` will need
their assertions re-pointed at `runtime_config` rather than at raw env reads.

---

## 3. FALCON background keygen — ALREADY DONE, no work required

BUILD_PLAN line ~2995 carries **"Status: NOT IMPLEMENTED, awaiting decision."**
That marker is **stale**. Verified in code:

- `vehicle/network_controller.py:520` already runs keygen off the event loop:

      new_pubs = await asyncio.get_running_loop().run_in_executor(
          None, prepare_identity_rotation)

- `vehicle/vehicle.py:280` already runs **signing** off the loop, which is the
  other half the same note flagged.
- `vehicle/vehicle.py:715` and `attacker/attacker.py:396` run the FL client
  off the loop.
- The identity keypair is **process-cached** (`_identity_cache`), so keygen is
  a one-time boot cost plus one per rotation, not per epoch.

**The further step — pre-generating a spare keypair — was already considered
and rejected, with the measurement recorded in the code**
(`network_controller.py:514-517`):

> Pre-generating a spare keypair was considered and rejected: even at
> per-beacon rotation the duty cycle is 2.6-4.0% of one core on S32G3, so
> staging on demand is sufficient and keeps one fewer private key resident in
> memory.

**Answer to the question as asked: what we have is enough, including under the
S32G-class constraint.** FALCON-1024 keygen is ~79 ms on this host and ~400 ms
on S32G-class silicon [R], it is already off the loop, already staged ahead of
the beacon that endorses it, and at 2.6-4.0% duty cycle it is not a
constraint. Pre-generation would add a resident private key for no measured
gain.

**Action: none, except to change the stale BUILD_PLAN marker to
"IMPLEMENTED — see network_controller.py:520; pre-generation rejected on
measured duty cycle."**

---

## 5. `combined_pipeline_metrics` — received, and it produces a new result

File present: `model/combined_pipeline_metrics_highway_2_highway_7_urban_2_urban_7_Test.JSON`

Contents verified: 16 labels, accuracy 0.9563, macro F1 0.7782, weighted F1
0.9458, n = 686,900, `stage1_threshold_used` 0.9681, `n_sybil_rows_added`
27,630, and a full **16x16 confusion matrix** — which is the part that could
not be reconstructed from per-class metrics.

### 5.1 NEW RESULT — the five-family collapse now computes


> **SUPERSEDED BY H.94 — the block below is WRONG and is retained as the
> record of what was published.** The collapse was re-indexed with
> `CLASS_NAMES`, but the confusion matrix is indexed by the ARTIFACT's label
> order, and the two differ in their last two entries. `zeroSpeedReport`
> (6,217 rows) and `trafficCongestionSybil` (8,000 rows) were therefore swapped
> between `SpeedFalsification` and `DoS_Sybil`. Correct values:
> **accuracy 0.9573 | macro F1 0.8491 | weighted F1 0.9530**, with
> SpeedFalsification 0.9479 / 0.9035 / 0.9252 over 33,582 and
> DoS_Sybil 0.9942 / 0.8498 / 0.9164 over 28,859. The other four families are
> unchanged.

    collapsed accuracy 0.9566 | macro F1 0.8485 | weighted F1 0.9519

    family                      prec   recall      F1     support
    Benign                    0.9575   0.9950  0.9759     578,792
    SpeedFalsification        0.9336   0.7780  0.8487      35,365
    PositionFalsification     0.9386   0.6099  0.7394      23,802
    ReplayTiming              0.8617   0.3951  0.5418      15,744
    DoS_Sybil                 0.9870   0.9917  0.9893      27,076
    HeadingFalsification      0.9992   0.9930  0.9961       6,121

**Reading it:** macro F1 rises 0.7782 -> 0.8485 (+7.0 pp) under the collapse,
because naming errors inside a family stop counting. `ReplayTiming` at 0.5418
is the weak family and it is `timeDelayAttack`'s F1 0.000 dragging
`dataReplay` down. Recall is the limiter in every falsification family;
precision is 0.86-0.99 throughout.

**The standing caveat still applies and must travel with these numbers:** this
grouping is OURS, derived from what each attack falsifies. It is **not**
FL-TP's Table II and must never be presented as an FL-TP comparison (H.37).

### 5.2 Two defects to fix when the package lands

1. **The extension is `.JSON`, uppercase.** `benchmark_ids.py` documents
   `combined_pipeline_metrics_*.json`. Windows is case-insensitive so it works
   here; **on Linux — the sweep machine, and every container — a `*.json` glob
   will not match it.** Rename to lowercase `.json`.
2. **There is no auto-discovery.** It only loads via the explicit
   `--combined-metrics PATH` flag. Add a default that globs
   `model/combined_pipeline_metrics_*_Test.json` case-insensitively, so the
   family collapse is not silently skipped by anyone who forgets the flag.

---

## 6. Threshold mechanism — four options, with implications

### 6.1 The problem, precisely

    local model/stage1_metrics_*.json   calibrated_threshold = 0.9681
    every sweep log ever captured       "Stage 1 calibrated threshold: 0.9950"

`vehicle/ids_inference.py:175` is the sole reader and takes the value straight
from the artifact. **There is no code path, env var, or test that produces
0.995 from 0.9681.** H.41.4 documents the convention — *"0.9681 ships, and
recalibrated runs are done at 0.995"* — so this is known, not secret. What is
missing is any mechanism enforcing it.

**Consequence today: a rebuild from this checkout silently runs at 0.9681.**
Since the sweep must be re-run anyway (H.74), this would land in the middle of
the re-run and present as a regression caused by the replay fix.

### 6.2 The options

**Option 1 — env passthrough with artifact fallback. RECOMMENDED.**

    IDS_STAGE1_THRESHOLD: "${IDS_STAGE1_THRESHOLD:-}"   # empty = use the artifact

`ids_inference.py` reads the env; if empty or unset it uses
`calibrated_threshold` from the artifact, exactly as today. Logs which source
won. The sweep script exports it and records it in `meta.json`.

- *Implications:* the manual artifact edit disappears; the operating point
  becomes reproducible from the command line; provenance lands in metadata;
  the default behaviour is byte-identical to today for anyone who sets
  nothing. Adds one tunable to the surface in §2 (and the drift test covers
  it automatically). ~1 hour.
- *Risk:* one more env var to get wrong — which is precisely what §2.4's test
  exists to catch.

**Option 2 — re-export the artifact with 0.995 baked in.**

- *Implications:* no code change at all; one number, one place. But it
  **destroys the distinction between the model's calibrated threshold and the
  chosen operating point**, which H.41.4 deliberately keeps separate and
  FINDINGS §3.3 presents as a trade-off. It also makes any future
  recalibration a re-export rather than a flag, and `our_offline_results.py`
  would then disagree with the artifact (it records 0.9681 for V1).
- *Verdict:* cheapest, and the worst for the write-up.

**Option 3 — keep the manual edit, add a preflight assertion.**
`preflight.py` already reads the threshold; make it FAIL when the value is not
the expected one for the intended run, driven by an expected-value file.

- *Implications:* preserves the current convention exactly; catches the
  0.9681-by-accident case loudly at container start. But it is a guard around
  a manual step rather than a removal of it, so the manual step remains and
  must still be performed on every machine. ~30 min.
- *Verdict:* strictly better than today, strictly worse than option 1.

**Option 4 — two artifacts, selected by name.** Ship
`stage1_metrics_*_calibrated.json` and `stage1_metrics_*_operating.json`, pick
by env.

- *Implications:* explicit and auditable; both operating points are versioned
  in the repo. But it doubles an artifact for one float, and it is a new
  convention where option 1 uses the existing one.
- *Verdict:* over-engineered for a scalar.

### 6.3 Recommendation

**Option 1**, with the value logged at startup, recorded in the sweep
`meta.json` (§7), and covered by the §2.4 drift test. It removes the manual
edit, keeps the calibrated-versus-operating distinction that the write-up
depends on, and costs about an hour.

---

## 7. Sweep instrumentation — what to add

### 7.1 Metadata

`benchmark/run_penetration_sweep.sh` currently writes nine configuration
fields to `meta.json`: scenario, fleet_size, penetration_requested/actual,
attackers, benign, duration_s, krum_f, n_clients, krum_feasible, attack_mode,
channel_model, range_gate, packet_loss, comm_range_m, cpu_mode, vehicle_cpus,
host_cores.

**It does not record the two settings that most change the numbers.** Add:

    "stage1_threshold":            "${IDS_STAGE1_THRESHOLD:-artifact}",
    "fl_poison_round_probability": "${FL_POISON_ROUND_PROBABILITY:-0.4}",
    "fl_poison_strength":          "${FL_POISON_STRENGTH:-1.0}",     # §14
    "replay_split":                "${REPLAY_SPLIT:-Test}",
    "torch_max_threads":           "${TORCH_MAX_THREADS:-1}",
    "blacklist_min_detections":    "${BLACKLIST_MIN_DETECTIONS:-3}",
    "blacklist_window_s":          "${BLACKLIST_WINDOW_S:-10}",
    "dt_sender_clip_max":          "${DT_SENDER_CLIP_MAX:-30.0}",
    "image_built_at":              "<docker image inspect .Created>",
    "git_describe":                "<or 'not a git repo'>",
    "sweep_schema":                2

Without `fl_poison_round_probability`, `sweep_rund/`'s metadata is
indistinguishable from the original cell's — the two runs that produced 62.7%
and 95.9% Krum validity are not separable by their own provenance records.

`sweep_schema` lets `analyse_sweep.py` tell an old meta from a new one instead
of guessing.

### 7.2 Analyser

`analyse_sweep.py` should print the new fields in its header block and warn
when they are absent, in the same style as its existing `krum_feasible` and
`cpu_mode` warnings. A missing field means an old run, and it should say so
rather than defaulting silently.

---

## 8. CLAUDE.md — required changes

1. **Fix the `REPLAY_SCENARIO` self-contradiction.** Line ~253 says the
   default is now `highway_7` (H.57); line ~318 in "Data sources" still says
   `REPLAY_SCENARIO=all`. Compose passes `${REPLAY_SCENARIO:-highway_7}`, so
   behaviour is right and only the second sentence is wrong. Note in it that
   the *code* fallback is `all`, which is what runs outside compose.
2. **Add V1's Stage 1 numbers.** The file quotes V0's (acc 0.9459 / AUC 0.9273
   / R 0.7252) and correctly labels them superseded, but the deployed model's
   are nowhere prominent: **acc 0.9437 / AUC 0.9283 / R 0.7172**, n =
   4,600,344, malicious rate 0.1779, from the shipped artifact.
3. **Record the threshold mechanism** once §6 is decided, in the frozen-
   contracts section, since it becomes a shared contract.
4. **Add the family-collapse result** (§5.1) with its "this grouping is ours,
   not FL-TP's" caveat attached.
5. **Close R3** — state that it will not be implemented, and why.
6. **Update the deferred list** to match §1.
7. **Test count** after the package lands.

---

## 10. Gurjar fleet-5 cell — with a constraint

Gurjar's client-count axis is (1, 3, 5, 8, 10); ours is 4, 10, 20, so only 10
overlaps today. Adding fleet 5 gives a second overlap point.

**Krum arithmetic decides which penetrations are worth running.** Floor is
`max(MIN_AVAIL, MIN_FIT, krum_f+3)`; `k = n - f - 2`:

| cell | attackers | KRUM_F | floor | k | verdict |
|---|---|---|---|---|---|
| 5v 0.25p | 1 | 1 | 4 | **2** | **viable** |
| 5v 0.50p | 2 | 2 | 5 | **1** | k=1 — the H.29 degenerate case, every round ties by construction. Detection only. |
| 5v 0.75p | 3 | 3 | 6 | — | floor 6 > 5 clients, **no rounds start** |

**Run 5v 0.25p only** for the FL comparison. If the detection axis is wanted
at fleet 5 as well, 0.50p is fine for that purpose provided its Krum column is
reported as n/a rather than as 0%.

**Framing caveat for the write-up:** Gurjar's clients are RSUs / geographic
clusters and their setting has **no adversary at all**
(`byzantine_robust=False`, `adversarial_clients=False`). The comparison is
client-count scaling of a Flower-based FL system, not a head-to-head on
robustness. See §12.

---

## 11. Sweeping the blacklist tier — how

### 11.1 It is not a threshold sweep

`benchmark/threshold_analysis.py` parses only
`[IDS] sender=... stage1_prob=...` and contains **zero** references to
`CONFIRMED MALICIOUS`. It cannot touch the blacklist tier today.

More importantly, the blacklist tier **is not a threshold on a probability**.
Since H.47 it is a temporal gate: *three verdicts on one sender within 10
seconds*. So it has three parameters, not one:

    (stage1_threshold, BLACKLIST_MIN_DETECTIONS, BLACKLIST_WINDOW_S)

### 11.2 The method — offline replay, no new runs needed

Every verdict line already carries sender, `stage1_prob` and a timestamp, and
ground truth is in the sender id (`attacker_*` vs `vehicle_*`). So the gate can
be re-run offline against logs already captured:

1. Parse every `[IDS] sender=X ... stage1_prob=P` line into
   `(receiver, sender, t, p)`. The receiver is the compose replica prefix
   (`vehicle-8 |`), which is why **`docker compose logs --no-color` must be
   used and not the CSV export** — the export labels every replica
   `project/vehicle` and destroys the attribution this depends on.
2. For each candidate `(thr, min_det, window_s)`: keep verdicts with
   `p >= thr`, then per `(receiver, sender)` slide a `window_s` window and emit
   a blacklist event at the `min_det`-th verdict inside it.
3. Score events against the sender-id ground truth: blacklist precision, and
   blacklist events per vehicle-minute (rate, not count — runs differ in
   length).
4. Grid: `thr` in (0.9681, 0.99, 0.995, 0.999, 0.9995) x `min_det` in (1, 2,
   3, 5) x `window_s` in (5, 10, 20, 30). 80 cells, all offline, seconds to
   run.

### 11.3 Known limits, to state with the result

- Log timestamps are **1-second resolution**, so a 10 s window carries up to
  ~10% quantisation error. Acceptable, but it must be stated rather than
  discovered later.
- This replays the *decision*, not the *consequence*. A blacklist also
  suppresses later messages from that sender in the live system, so the real
  verdict stream under a different `min_det` would differ slightly from the
  captured one. The replay is therefore an **upper bound on event count**, and
  the write-up should say so.
- Baseline for comparison: pre-gate precision 0.118-0.212, post-gate
  0.40-0.55 (FINDINGS §6.9), and **1.0000 in all seven sweep cells** at the
  current settings.

### 11.4 Deliverable

A new mode in `threshold_analysis.py` (`--blacklist-grid`) or a small sibling
script. Either way it needs its own test with a synthetic verdict stream where
the correct answer is known by construction.

---

## 12. The Byzantine axis — agreed wording for the write-up

Keep it as **a gap we fill, not a comparison we win.** The exact framing,
which `benchmark_ids.py` already prints and which should be carried into the
paper unchanged:

> Gurjar et al. compare aggregation strategies (FedAvg, FedProx, FedYogi)
> under **benign clients only**. There is no adversarial client and no
> Byzantine-robust aggregator in their setting. We therefore do not claim to
> beat them on robustness — there is no baseline to beat. We add the axis.

The result to state, with its configuration attached: **Krum selected a
poisoner 0 times in 679 rounds, with poisoner scores 161.62-162.92 against
benign 0.039-6.011 and a worst-case separation of 26.9x**, at fleet 10, 20%
penetration, 4 attack classes, label-flip poisoning every round, highway_7,
`cpus: 1.0`. And the honest limit alongside it: **only that one cell is valid;
the other five have not been re-measured** (FINDINGS §18.7, §18.9).

Corroboration that IS available from Gurjar: **FedProx wins for them too**,
independently supporting our aggregation choice, and both use Flower, so the
client-count axis is comparable (§10).

---

## 13. Stale documentation to reconcile

| location | problem |
|---|---|
| `FINDINGS.md` §8 | Hardware feasibility rests on `[E]` estimates. Re-derive from the measured **1.6-1.7 ms** Stage 2 pass under a 1-core quota (§17.4). |
| `FINDINGS.md` §9 | Leads with "Krum rejected the poisoned update 0 of 90" and carries the H.51 attack-mix table as the explanation for ties. Both superseded by §18.6. |
| `FINDINGS.md` §10 | "Test suite: 25 files, 651 checks." Actual: 31 files, 870 checks. Evidence table predates H.55-H.74. |
| `FINDINGS.md` §13 | Item 1 reads "Nothing has been run in Docker since H.38... a short 4-vehicle run confirms...". Seven sweep cells and 162,531 verdicts have happened since. Whole list predates H.42. |
| `benchmark/METRICS_FOR_PAPER.md` lines 28, 225 | Lists "Krum rejected the poisoned update 0/90" as defensible claim 5. Replace with the run-D result (§12). Highest-risk of the five — it is the paper-facing document. |
| `CLAUDE.md` | Two drifts, §8 above. |
| `BUILD_PLAN.md` ~2995 | "NOT IMPLEMENTED, awaiting decision" for background keygen — stale, §3. |
| `FINDINGS.md` §16.4 | R3 marked "IDENTIFIED, NOT IMPLEMENTED" — change to CLOSED per §1. |

---

## 14. The attacker and stealth — full analysis

### 14.1 Why the current design fails, restated precisely

When the Bernoulli roll says do not poison, `fl_poisoning.py` returns
`list(parameters)` — the global model it was just handed. Abstainers are
therefore byte-identical to each other, at pairwise distance exactly 0, and
the round ties. It escapes the vacuous gate because it reports
`num_examples=50`, not 0.

**The deeper problem is not the branch. It is that the attacker has no data.**
An honest client cannot be imitated without one.

### 14.2 What an honest client actually trains on — measured, and it changes the answer

From `vehicle/vehicle.py:553-565` and `vehicle/replay_buffer.py`:

    if result.stage == "stage1_stage2" and result.class_name in STAGE2_CLASS_NAMES:
        window = self._ids.get_window_array(sender)
        if window is not None:
            self._attack_buffer.add(window=window,
                                    label=STAGE2_CLASS_NAMES.index(result.class_name),
                                    confidence=result.confidence)

So an honest client's FL training set is: **windows where Stage 1 flagged the
sender AND Stage 2 named a subtype, labelled by Stage 2's own prediction,
gated by a confidence threshold and a per-class cap.** There is no ground
truth at runtime — the labels are pseudo-labels from the model itself.

This is why the half-measures do not work:

- Training on **gaussian noise with unflipped labels** (the earlier "option
  B") produces an update trained on data that resembles nothing. Your
  objection is correct: it moves the model in a meaningless direction, and if
  Krum ever selects it the global model degrades for a reason unrelated to the
  experiment.
- Subscribing but **skipping Stage 1** would buffer *every* window rather than
  only flagged ones, giving the attacker a systematically different training
  distribution from every honest client. Krum might then separate the
  abstaining attacker — which would look like a finding and would in fact be a
  harness artefact.

**Therefore: any faithful "honest-looking" abstention requires the attacker to
run the full receive path — Stage 1, Stage 2, buffer.** That is the real cost
of option A, and it is why the cheap variants are unsatisfying.

### 14.3 Option A — attacker becomes a compromised vehicle

**What it needs.** The attacker image already has `common/`, `model/` and
`crypto_switch.py`, but not `ids_inference.py` or `replay_buffer.py`, and
`attacker.py` never subscribes to any channel — it only publishes.

The honest way to do it is **not** to copy the receive path into the attacker.
That path is ~150 lines of decrypt / verify / feature-engineer / Stage 1 /
Stage 2 / buffer, and duplicating it is the exact failure this project keeps
recording. Extract it into `common/receive_path.py` and have both `vehicle.py`
and `attacker.py` call it.

- **Cost: ~1.5-2 days**, most of it the extraction and re-testing of the
  vehicle path, not the attacker.
- **Runtime cost:** every attacker gains a full IDS workload. At 15 attackers
  on a 24-core host that is a real change, and attackers are currently
  uncapped. Stage 2 is 1.6-1.7 ms under a 1-core quota, so it is affordable —
  but the sweep's CPU accounting changes and is no longer comparable.
- **Gain:** the abstain path becomes genuinely indistinguishable from an
  honest client, and the intermittent-attacker question becomes measurable.

### 14.4 Option C — server-side collapse of identical updates

Group byte-identical parameter vectors before scoring, score one
representative, report the collapse count. Recompute `k = n-f-2` and the floor
on the collapsed `n`, and refuse the round if collapsing drops it below the
floor.

- **Cost: ~2-3 hours.** No attacker change.
- **It is a real defence, not a workaround:** an aggregator that lets one
  update vote `m` times is exploitable by exactly this — submit the same
  vector from `m` colluding clients to become the tightest cluster and win
  Krum by construction. Collapsing duplicates is Sybil-resistance for FL and
  is worth reporting in its own right.
- **Your objection stands:** it stops the tie without making the attacker
  faithful. It should be taken *as well as*, not *instead of*, a fix to the
  attacker.

### 14.5 Option E — poison STRENGTH instead of poison PROBABILITY. **RECOMMENDED.**

Replace the Bernoulli abstain/poison switch with a continuous magnitude.
Always run the poisoning path; then interpolate toward the global model:

    w_out = w_global + strength * (w_poisoned - w_global)

- `strength = 1.0` reproduces today's poisoned update **exactly**, so run D
  remains valid and comparable.
- `strength = 0` is the current degenerate no-op and is **excluded by
  configuration**, with a startup guard that refuses it.
- Any `strength > 0` gives a distinct update per attacker, because the
  per-client RNG (`seed=vehicle_id + 42`) is already in the pipeline. **The tie
  is removed by construction, not by luck.**

**Why this is the better experiment.** "Does Krum catch an attacker that
poisons 40% of the time?" is a question about a Bernoulli draw. "At what
attack magnitude does Krum stop separating the poisoner?" is a question about
the defence, it is the standard way Byzantine robustness is measured in the
literature, and **the 26.9x separation figure is already the first point on
that curve.**

**A quantitative prediction, so the sweep can be targeted.** `krum.py:98` uses
**unsquared** L2 (`np.linalg.norm`), summed over the `k` nearest neighbours,
so the poisoner's score scales approximately **linearly** in strength. With
poisoner 161.6-162.9 against benign max 6.011 at strength 1.0, parity is
predicted at

    strength ≈ 6.011 / 162 ≈ 0.037

so the interesting range is **strength 0.01 to 0.10**, and a five-point sweep
(1.0, 0.3, 0.1, 0.037, 0.01) should bracket the crossover. If the measured
crossover is far from 0.037, that itself is informative — it would mean the
benign spread grows as the poison shrinks, i.e. the poisoner is pulling the
benign cluster.

- **Cost: ~2-3 hours.** One interpolation, one env var
  (`FL_POISON_STRENGTH`), one compose passthrough, one metadata field, one
  startup guard, one test.
- **Limitation to state:** strength is not the same axis as stealth-over-time.
  It models *a weaker attacker every round*, not *a strong attacker that hides
  in some rounds*. If the write-up specifically needs the intermittent case,
  option A is the only faithful answer.

### 14.6 Recommendation

**Take E and C together. Do not take the earlier B. Hold A.**

- **E** removes the tie by construction, keeps run D valid at strength 1.0,
  and upgrades the FL experiment from a Bernoulli artefact to a
  detection-margin curve — for a few hours' work.
- **C** is a genuine defence contribution, independent of the attacker, and
  protects against the colluding-duplicate case that E does not address.
- **A** stays available and correctly costed at ~1.5-2 days. Take it only if
  the write-up needs the intermittent-attacker claim specifically. If it is
  ever taken, extract `common/receive_path.py` rather than copying the path.

**Scheduling constraint: E and C must land BEFORE the sweep re-run.** Changing
the attacker or the aggregator afterwards means running the sweep a third
time.

---

## 15. Proposed order of work

Everything below is one package. Nothing starts without confirmation.

**Stage 1 — mechanisms that change what the sweep measures. Must precede it.**
1. §6 option 1 — threshold passthrough.
2. §14.5 option E — poison strength.
3. §14.4 option C — server-side duplicate collapse.
4. §7 — sweep metadata and analyser fields.
5. §2 — centralised config, `.env` + `runtime_config.py` + drift test.
6. Full suite. Expect assertion churn in phase 23 and phase 31.

**Stage 2 — the runs.**
7. Re-run 6 cells + the new 5v 0.25p cell (§10).
8. Five attackers / no benign (§14.3 of FINDINGS).

**Stage 3 — analysis and documentation, after the runs.**
9. Wire the sweep into `benchmark_ids.py` (item 9).
10. Blacklist-tier grid (§11) — offline, can run on old logs at any time.
11. Paper 3 hardware tables (item 4).
12. §13 documentation reconciliation, §8 CLAUDE.md, §5.2 the two
    `combined_pipeline_metrics` defects.

**Documented at each stage as H.75.1 … H.75.n in BUILD_PLAN.md, with the
FINDINGS sections updated as each lands rather than at the end.**

---

## 16. Decisions still required before Stage 1 starts

1. **§6 — threshold mechanism.** Recommendation: option 1.
2. **§14 — attacker.** Recommendation: E + C now, A held.
3. **§10 — fleet 5.** Confirm 0.25p only, or 0.25p + 0.50p with the Krum
   column reported as n/a.
4. **§14.5 — strength grid.** Confirm (1.0, 0.3, 0.1, 0.037, 0.01) or choose
   another.
5. **§2 — whether the config work lands before the re-run.** Recommendation:
   yes. It is the same class of defect that has blocked the sweep three times,
   and a six-cell 600-second re-run is exactly when it would bite again.
