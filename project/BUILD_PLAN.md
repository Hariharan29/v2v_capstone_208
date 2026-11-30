# V2V-FL-IDS — Validated Build Plan (2026-07-30)

**Purpose:** This document validates every claim in `V2V_FL_IDS_Requirements-270726.md`,
`HANDOFF.md`, and `CLAUDE.md` against the actual source tree, then reorganizes the
remaining work into a phased, dependency-ordered build plan. It supersedes the
priority order in `V2V_FL_IDS_Requirements-270726.md` Section 0 (that order assumed
three bugs were all still open; source inspection shows two of the three are already
fixed). The three source documents are **not modified** by this plan — they remain
the historical record; this file is the current source of truth for "what's left."

Methodology: every status below is backed by a direct read of the file/line cited, not
inference from the docs. Where the docs disagree with the code, the code wins and the
discrepancy is called out explicitly.

---

## Part A — Validation of `V2V_FL_IDS_Requirements-270726.md`

| # | Requirement | Status | Evidence |
|---|---|---|---|
| §1 | Fix `rcvTime` absolute-timestamp bug | **PARTIALLY FIXED — different approach than specified** | `vehicle/generator.py:65-75`, `attacker/generator.py:97-107`. Both generators now seed `rcvTime` from `feature_stats.json`'s real range (`min`–`mean`) instead of `time.time()`, then advance it by small per-message deltas. This eliminates the ~35,000σ out-of-distribution bug. **However**, this is not the `msg_interval` (Δt) feature redesign §1.3 specifies — `rcvTime` is still fed to the model as a single running counter (`message_schema.py:57` `FEATURE_COLS` still lists `"rcvTime"`, `to_feature_vector()` still returns it raw). It is now *bounded at start* but still **unboundedly increasing** for the life of a container — a vehicle running long enough will eventually drift back out of the trained `[0.75, 99994.74]` range (at ~0.3s/msg average, ~7-21 hours of continuous uptime before drift becomes significant depending on seed). §1.4's acceptance criteria (no unbounded feature; wall-clock-shift invariance) are **not fully met** by the current fix — they'd only be met by the full §1.3 redesign. |
| §2 | Statistics files audit | **DONE — clean** | Verified programmatically: all 19 non-Benign class blocks in `common/attack_feature_stats.json` contain all 17 `FEATURE_COLS` keys with no `std==0` degenerate blocks. `feature_stats.json`'s `rcvTime` block is unchanged (`mean=49969.36`) — still correct as the *generator seed source*, but see §1 above: if the full Δt redesign happens, this block must be replaced with an inter-arrival-time distribution instead. |
| §3 | Benign generator realism | **MOSTLY DONE — one gap remains** | `vehicle/generator.py` (`BenignGenerator`) exists (contrary to the Requirements doc's note that it "was not present in the reviewed source tree" — it has since been added/found) and already maintains persistent per-vehicle `_pos`/`_spd`/`_hed_0`/`_hed_1` state, advancing position by `speed × dt` each call (`_advance_state`, lines 124-137). This satisfies most of §3.2. **Gap:** `acl_0`/`acl_1` in `generate()` (line 84) are still drawn independently via `_sample("acl_0")`/`_sample("acl_1")` rather than derived from the actual speed delta between calls — exactly the inconsistency §3.2 flags ("not an independently sampled, disconnected value"). |
| §4 | 19-class attack taxonomy | **OPEN — still 6/19** | `common/attack_types.py:39-46` `NETWORK_ATTACK_MODES` still has exactly 6 entries; `attacker/generator.py`'s `dispatch` dict (line 200) still has exactly 6 `_generate_*` methods. `docker-compose.yml:125` comment still says "rotate through all 6 BSM attack types". No change since the Requirements doc was written. |
| §5 | Attacker campaign behaviour | **CONFIRMED AS-DESIGNED, no redesign needed** | `attacker/attacker.py` runs `_network_attack_loop` and `_fl_poisoning_loop` concurrently via `asyncio.gather` (line 166), campaign-based (100-200 msgs, 15-45s idle, `_start_new_campaign`/`_start_idle`, lines 169-196) exactly as documented. Confirms Requirements §5.1's own conclusion — no work needed here except the downstream effects of §4 and §6.4. |
| §6.1 | Krum structural correctness | **CONFIRMED CORRECT** | `fl_server/krum.py` implements Single-Krum per Blanchard et al. exactly as documented (pairwise L2 distance matrix, `k=n-f-2`, min-score selection, no averaging). No unit test exists anywhere in the repo (`**/test*.py` glob returns zero files) — the requirement for a synthetic-outlier unit test is still open. |
| §6.1 | FedProx boundary correctness | **CONFIRMED CORRECT** | `fl_server/fedprox.py` supplies `proximal_mu` only; `vehicle/client.py:98-227` applies `(mu/2)*||w-w_global||²` client-side in a custom `GradientTape` loop. Boundary is respected. |
| §6.1 | Debug logging cleanup | **OPEN — still present** | `vehicle/client.py:177-188` still has the exact debug block the Requirements doc describes: `# another log line remove later`, `# temporary logging of losses`, unconditional `logger.info` of `CE=`/`Prox=`/`Total=`/`Raw Norm=` inside the innermost per-batch loop. Unfixed. |
| §6.2 | Continual-training scaling mismatch | **FIXED** | `ids_inference.py:140-154` adds `scale_feature_vector()`; `vehicle.py:280` calls it (`fv = self._ids.scale_feature_vector(bsm.to_feature_vector())`) **before** buffering into `_attack_buffer`/`_benign_buffer`, using the same loaded `_scaler` instance used at inference time. This is exactly the fix the Requirements doc specifies. Confirmed done. |
| §6.3 | Permanent blacklist starves replay buffer | **OPEN — confirmed still present** | `network_controller.py:70` `self._blacklist: Set[str] = set()` has no TTL, no eviction path. `vehicle.py:257-261` drops any message from a blacklisted sender **before** it reaches the IDS or either replay buffer, unconditionally. This is the last of the original "top-3" root causes still unresolved. |
| §6.4 | FL server 10-round / 10-client hard cap | **OPEN — confirmed still present** | `server.py:55-57` defaults unchanged (`NUM_ROUNDS=10`, `MIN_FIT_CLIENTS=10`, `MIN_AVAIL_CLIENTS=10`); `server.py:406-408` still calls `fl.server.start_server(..., config=ServerConfig(num_rounds=NUM_ROUNDS))` — one-shot session, no checkpointing (`server.py:17-18` docstring still says "stateless between runs"). `client.py:298-306`'s `start_fl_client` still blocks on the entire multi-round session. Unfixed. |
| §7 | Constants/config consolidation | **OPEN — confirmed still duplicated** | `constants.py:11-40` and `message_schema.py:69-79` both independently define `N_FEATURES`, `WINDOW_SIZE`, `N_CLASSES`, `CLASS_NAMES` with identical values (verified byte-for-byte identical today, but no mechanism prevents drift). A `common/` package now exists (it did not necessarily at requirements-doc time), but the consolidation into a single `class_taxonomy.py` has not happened — `attack_types.py` still separately derives its own subset. No drift-check test exists. |
| §8 | Crypto-agility (PQC) | **OPEN — confirmed still a stub** | `crypto_switch.py` is unchanged: `sign_and_encrypt`/`verify_and_decrypt` are pure pass-throughs (`result["_crypto_mode"] = mode` tagging only), `_generate_keypair` still `raise NotImplementedError` (line 112), `_get_current_mode` still hardcoded to `MODE_NORMAL` (line 121). `network_controller.py:42` `TIMEOUT_SECONDS` is still a fixed `30.0`, not randomized. No liboqs import anywhere in the tree. |
| §9 | Benchmarking harness | **OPEN — does not exist** | No evaluation/benchmark script found in the repo. |

### Additional discrepancies found (not covered by the Requirements doc)

- **`ids_training_v2.ipynb` does not exist anywhere in this repository** (`**/*.ipynb` glob returns zero results), despite `HANDOFF.md`'s State section describing it in detail as already "rebuilt" with `StratifiedGroupKFold`, `BLOCK_SIZE=200` pseudo-grouping, etc. Either it lives outside this repo (e.g. Kaggle-only, as `HANDOFF.md`'s own "Reference benchmarks" section suggests training happens on Kaggle), or it was never committed. **This blocks any work on the 20-way accuracy problem until located or recreated** — flagged as an open decision below.
- `model/` contains `best_ids_model.keras`, `feature_scaler.pkl`, `label_encoder.pkl` — consistent with a Phase-1 model already trained and shipped; this is the model both `vehicle.py` and `server.py` load at startup. No `feature_stats.json`-vs-scaler consistency check exists (i.e. nothing asserts the scaler was actually fit on the same distribution documented in `feature_stats.json`) — low priority, but worth a one-time sanity check.

---

## Part B — Revised priority order

The original Requirements doc §0 ordered work as: (1) rcvTime, (2) continual-training
scaling, (3) blacklist stall, then attack taxonomy, FL server, constants, crypto,
benign generator, stats audit, benchmarking. Since (2) is fully fixed and (1) is
functionally mitigated (if not fully redesigned), only **(3) blacklist stall** remains
from the original "fix before anything else" set. Stats audit (§2) is also already
clean. Revised phases below reflect this.

### Phase 1 — Close the last confirmed root cause + quick wins
*Goal: finish what §0 originally called "must fix before any downstream work."*
1. Reconcile blacklist (network trust) vs. replay-buffer starvation (§6.3) — **requires
   a decision, see Part C below** before implementation.
2. Remove/demote the per-batch debug logging in `client.py:177-188` (§6.1) — trivial,
   no design decision needed.
3. Fix stale doc comments: `docker-compose.yml:125` ("all 6" → will become inaccurate
   the moment Phase 3 lands; update alongside it, not before).

### Phase 2 — `rcvTime` → `msg_interval` redesign (§1.3) — **decision-gated**
Only proceed if the "keep current mitigation" option is rejected (see Part C). This is
a breaking change to the model's input contract: requires regenerating
`feature_stats.json`'s time-feature block from real inter-arrival times, refitting
`feature_scaler.pkl`, and retraining/recalibrating the model — non-trivial, should not
be started opportunistically.

### Phase 3 — Attack taxonomy expansion to 19 classes (§4)
Largest remaining functional gap. Extend `attack_types.py` (`NETWORK_ATTACK_MODES`,
`ATTACK_MODE_TO_CLASS`, `ATTACK_MODE_TO_STATS_CLASS`, `ATTACK_MODE_INTERVALS`) and
`attacker/generator.py` (13 new `_generate_<mode>()` methods with per-class stateful
behaviour per the Requirements doc's table) from 6 to 19 modes. Data foundation
(`attack_feature_stats.json`) is already verified clean (Part A, §2) — this is pure
wiring + stateful-campaign logic, not data work. Update `attacker.py` docstring and
`docker-compose.yml:125` comment together with this phase. Close with the confusion-
matrix smoke test the Requirements doc specifies (§4.3).

### Phase 4 — Benign generator: acceleration/speed consistency (§3 residual)
Small, isolated fix: derive `acl_0`/`acl_1` in `vehicle/generator.py:84` from the
actual `_spd` delta across the previous `_advance_state()` call instead of an
independent `_sample()` draw. Can run in parallel with Phase 3 (different file, no
shared state).

### Phase 5 — 20-way IDS accuracy (HANDOFF.md open decision point) — UPDATED 2026-07-31, no longer blocked

`ids_training_v2.ipynb` was provided and is now in the repo. Fixed two real bugs
found while cross-checking it against the runtime (dataset path hardcoded to
Kaggle-only; label encoder using sklearn's default alphabetical class order
instead of `common/class_taxonomy.py`'s `CLASS_NAMES` order) — both validated
against real data, 13/13 checks (`tests/test_notebook_fixes.py`).

**A real, full 100-epoch training run (provided by the user, run on Kaggle)
confirmed a severe collapse — this is the concrete finding HANDOFF.md's open
decision point was waiting on:**
- Binary (Benign vs. malicious) accuracy/precision/recall/F1: **100%**
- 20-way (exact attack type) accuracy: **10.5%** — barely above the 5% random-chance
  floor for 20 classes, and flat from very early in training (not a gradual
  collapse into it), loss parked at ~2.80 (≈ `ln(20)`, i.e. barely better than
  guessing) for dozens of epochs with the LR schedule already bottomed out.
- **16 of 19 attack classes score an exact 0.000 on precision, recall, and F1**
  — the model never predicts them at all. Every one of the top confused-pair
  entries predicts `RandomPos` regardless of true class — the model learned
  exactly one decision (Benign vs. not) and defaults to one guess for
  everything else.
- The notebook's own permutation-importance ablation independently flagged
  this: removing `msg_interval` changes accuracy by ~0 (`⚠️ NOT using timing —
  investigate`), confirming the model isn't using the timing signal the
  feature was added for.

**Added `tests/test_rf_diagnostic_cell.py`-validated Cell 8b** to
`ids_training_v2.ipynb` (inserted after Cell 8/scaling, before Cell 9): a
classical Random Forest baseline trained on the malicious-only 19-class subset
(Benign excluded, same scaled/windowed features flattened), to isolate whether
the collapse is a feature/representation problem or a deep-model
training-dynamics problem — tuned for diagnostic speed (`MAL_RF_SAMPLE_CAP`
capped, `n_estimators=60`, `max_depth=25`; first attempt at `n_estimators=200`/
unbounded depth/200k cap took 30+ min and was abandoned as too slow for a
"quick" diagnostic). On a 400K-row real-data sample (not the full 2.27M rows —
this result is a fast signal check, not a final number):
- 19-way malicious-only accuracy: **13.8%** (~2.6x the ~5.3% random-chance floor)
- **0 of 19 classes at exact 0.000 F1** — unlike the deep model, RF spreads
  weak-but-real signal across all 19 classes rather than collapsing to one.
- **Verdict: mixed signal.** RF finds more real separability than the deep
  model currently extracts (implicating training dynamics/architecture, not
  just the features) — but RF's own ceiling here is still low (13.8%, not
  40%+), so the feature representation itself is also a real, unresolved
  limit, not just a model-capacity problem.

**Recommended next steps (not yet implemented — decision point for the next
session)**, in priority order:
1. Re-run the RF diagnostic with a larger sample/deeper trees for a more
   authoritative separability ceiling (current numbers are a deliberately
   fast, capped first pass).
2. Investigate the pooled-Benign-window construction: with ~113K near-1-row
   Benign `ReceiverID`s, Cell 6 pools them by class before windowing, so a
   "Benign window" is 20 *unrelated* synthetic rows concatenated, not a real
   trajectory — and both `msg_interval` (0.500 exactly, `std=0`) and
   `delta_pos_0` (0.0000 exactly, `std=0`) are trivially constant for Benign
   in the ablation output, for the same underlying reason (most Benign rows
   are "first message for this sender," hitting each feature's default-fill
   value) — a second, independent instance of the same construction artifact,
   not just one. Worth fixing regardless of whether it's the dominant cause.
3. Implement the two-stage binary-gate + attack-subtype architecture
   (HANDOFF.md's own proposed remedy for exactly this failure shape) — train
   a separate second-stage classifier on malicious-only data so it can't
   coast on Benign's trivial accuracy.
4. Focal loss as a cheaper, faster-to-test complementary experiment alongside #3.

**SUPERSEDED 2026-07-31 — see Phase 5b below.** Given the severity and
ambiguity of the collapse above (mixed RF signal, pooled-window construction
artifacts, and the generator's own hand-authored feature distributions all as
live suspects simultaneously), the user decided to stop chasing this dataset's
issues one at a time and instead switch to a real, independently-collected,
peer-reviewed dataset (VeReMi NextGen, accepted VNC 2026) rather than keep
debugging `balanced_veremi_dataset.csv` and the synthetic generator that built
it. Phases 3/4's generator work and Phase 5's diagnostics above are not
wasted — they're the evidence base that justified this decision — but no
further debugging of the old CSV/generator is planned.

### Phase 5b — Dataset migration to VeReMi NextGen (2026) — decided 2026-07-31, pipeline built, model NOT yet retrained

**Decision:** stop generating synthetic BSM data via `attacker/generator.py` +
`vehicle/generator.py` and stop training on `balanced_veremi_dataset.csv`.
Switch to VeReMi NextGen — a real, externally-generated, peer-reviewed
(VNC 2026) V2X misbehavior-detection dataset, downloaded pre-built from the
authors' Zenodo releases (no re-simulation on our side). Full scope: **all
four scenarios** (`highway_2`, `highway_7`, `urban_2`, `urban_7`; the `_2`/`_7`
suffixes are simulation-time-of-day density, not size — `_7` scenarios are
~50x larger than `_2`), **≈36GB total**, each with baseline (no-attack) data
plus 15 attack-type subsets and predefined geographically-separated
Train/Validation/Test splits (50/10/40).

**Why (evidence, not assumption — confirmed by downloading and directly
inspecting real files, not by trusting the docs alone):**
- Baseline files carry no `attacker` field at all (implicitly always benign)
  and encode every numeric scalar as a JSON *string*; attack-subset files
  carry a per-message `attacker` (0/1) ground-truth field and encode the same
  scalars as native JSON numbers — a real type inconsistency between the two
  file kinds, not documented anywhere, that the ETL must normalize.
- Only ~20-26% of messages inside an attack-subset are actually
  `attacker==1` (verified: 19,857/99,937 = 19.9% in a real `timeDelayAttack`
  sample) — consistent with the documented ~20% attacker-vehicle density and
  each attack's own conditional-labelling thresholds (`attack classification
  info.md`), and confirms multi-class labels must be *derived*
  (subset name + per-message `attacker` flag), never read off a single field.
- `pos`/`pos_noise` are always a comma-joined `"x,y,z"` string in both file
  kinds; `distance_to_road_edge` exists only on the `sender` side and only in
  attack-subset files (confirmed: 100% present in the attack subset sample,
  100% absent in the matched baseline sample) — both are undocumented
  structural quirks discovered by direct inspection.
- Each downloaded top-level zip is **double-nested**
  (outer zip → one inner zip per split → per-vehicle JSON files inside that),
  also undocumented, discovered by direct extraction.

**Architecture decision — finalized 2026-07-31: two-stage GBT + TCN
(supersedes the earlier "run a bake-off" placeholder).** The user asked
whether CNN+GRU+Attention is still right for this data, or whether something
else should replace it, and specifically evaluated GBT+GRU / GBT+TCN /
GBT+GNN hybrids. Decision, with reasoning:
- "Hybrid" here means **two-stage stacking**, not literal architectural
  fusion: Stage 1 = gradient-boosted trees (GBT) as a binary benign/malicious
  gate on hand-engineered physics-consistency features (reported-vs-expected
  position/speed/heading deltas — directly targetable because
  `attack classification info.md` documents each attack's exact injected
  parameter ranges, e.g. ±20-70m offset for `constantPositionOffset`). Stage
  2 = a sequence model, trained only on Stage-1-flagged malicious data, for
  15-way attack-subtype classification.
- **TCN chosen over GRU for Stage 2:** of the 15 attack types, 9
  (`constantPositionOffset`, `randomPositionOffset`, `constantSpeedOffset`,
  `randomSpeedOffset`, `zeroSpeedReport`, `reversedHeading`,
  `feignedBraking`, `accelerationMultiplication`, `positionMirroring`) are
  single-message parameter deviations GBT alone likely separates well; the
  remaining sequential-pattern attacks (`timeDelayAttack`, `dosAttack`,
  `suddenStop`, `suddenConstantSpeed`) need a model that sees multiple
  messages over time — TCN's dilated causal convolutions train more stably
  and faster than recurrence (GRU/LSTM), directly avoiding the training-
  instability collapse already observed with the old CNN+GRU+Attention model
  (Phase 5 above).
- **GNN not adopted (for now):** only 2 of 15 attack types
  (`trafficCongestionSybil`, `dataReplay`) are inherently relational
  (cross-vehicle graph structure, e.g. phantom vehicles), and the
  implementation cost (per-timestep graph construction/batching via
  PyTorch Geometric/DGL) is high relative to that payoff on a capstone
  timeline with no GPU. Flagged as a possible stretch addition later,
  specifically for those two classes, after the GBT+TCN baseline works.
- Target: near-100% binary (matches prior evidence — binary was already
  trivially 100% on the old, weaker dataset), **≥50% on 15-way subtype**
  considered a reasonable, evidence-based bar given the 9 single-message
  classes have documented, directly-engineerable signatures.
- **Implementation of Stage 1/Stage 2 training code is explicitly deferred**
  until the flattened Parquet data table exists (see packaging below) — the
  user's own sequencing: acquire the data first, train once it's back.

### Pipeline packaged for acquisition on another machine — 2026-07-31

The user does not have enough local disk space for the ~36GB download, so the
acquisition pipeline was packaged to run standalone on a friend's machine and
ship back only the small, flattened Parquet output. All in
`project/veremi_nextgen/`:
- `dataset_download_links.md` — copied into this folder (was only at the
  repo root before) so the whole folder is self-contained and can be copied
  to another machine on its own; `download_veremi_nextgen.py`'s search path
  updated to check here first.
- `requirements.txt` — deliberately minimal for the *acquisition* machine
  (`requests`, `pandas`, `pyarrow` only — no `torch`/`xgboost`, since no
  model training happens there).
- `run_pipeline.py` (new) — orchestrates download → extract → flatten
  **one scenario at a time**, deleting that scenario's raw zip and extracted
  JSON as soon as its Parquet output is written, before starting the next
  scenario. Rationale: raw zips (~36GB) plus their extracted JSON
  (uncompressed, larger than the zips) can't all coexist on disk at once on
  a modest machine; processing scenario-by-scenario bounds peak disk usage to
  roughly one scenario's worth (the largest, `highway_7`/`urban_7`) instead
  of the sum of all four. Defaults to smallest-scenarios-first
  (`highway_2`, `urban_2`, `highway_7`, `urban_7`) so problems surface early
  without burning hours on the big ones first. Resumable (re-running skips
  completed downloads, resumes partial ones via HTTP Range).
  **Validated end-to-end against the real, live Zenodo source** (not just
  syntax-checked): ran the full download → extract → flatten → cleanup cycle
  for the real `highway_2` scenario (15 of 16 files — the one documented
  broken link, `constantSpeedOffset`, aside). Measured sizes: 343MB raw zips
  → 1.5GB extracted JSON (4.4x the zip size) → 92MB Parquet (0.27x the zip
  size, 16x smaller than the extracted JSON) — confirms Parquet is the right
  call at this scale, and gives a real basis for the disk-space budget in
  `RUN_ON_REMOTE_MACHINE.md`. Output: 1,633,604 flattened/labeled messages,
  all 14 present attack types plus `Benign` correctly represented (from
  10,912 `accelerationMultiplication` rows to 92,357
  `trafficCongestionSybil` rows), and a full sanity check confirmed the label
  derivation is exact: every `attacker_raw==1` row maps to a non-Benign
  label and every `attacker_raw==0`/baseline row maps to `Benign`, with zero
  exceptions across all 1.63M rows. Raw zip + extracted JSON were correctly
  deleted after flattening, confirming the cleanup step works. Scratch
  validation artifacts (`scratch_pipeline_test/`, `scratch_veremi_probe/`)
  removed after this confirmed the pipeline works at real scale.
- `RUN_ON_REMOTE_MACHINE.md` (new) — step-by-step instructions for the friend
  running this: setup, disk-space budget table, resumability notes, and how
  to send back only the `flat/` Parquet output.

### Pipeline optimized + audited for correctness — 2026-07-31

User confirmed the friend's machine has 200GB+ free (well past the ~60-80GB
worst case), and asked for the data-table creation to be optimized and
audited for feature-engineering flaws before it's relied on for the full
36GB run. Two separate things were done:

**1. Three real correctness flaws found and fixed in `flatten_and_label.py`
(not hypothetical — each is a concrete failure mode that would have hit the
full run):**
- **Schema drift across part-files.** A flush batch that happens to contain
  only baseline rows (no attack-subset data) has `sender_distance_to_road_edge`
  100% `None` for that entire batch; pandas/pyarrow could infer that one
  part-file's column as an all-null type while other part-files (with real
  values) infer `float64` — a real risk of the exact same class of bug
  already caught once with the Hive-partitioning issue, this time triggered
  by data content rather than directory naming. **Fix:** every column is now
  cast to an explicit dtype (`DTYPE_MAP`: fixed string/int64/float64 per
  column) before `to_parquet()`, so every part-file agrees regardless of
  what happened to be in that flush batch.
- **Integer precision loss.** The old `to_int` routed every value through
  `float(v)` first, which silently loses precision above 2^53 — `sender_alias`
  and `messageID` have no documented upper bound in the schema. **Fix:**
  native ints and clean integer strings now go through `int(v)` directly
  (exact); `float()` is only used as a fallback for genuinely float-like
  strings ("5.0").
- **Unguarded parsing that could crash a multi-hour run over one bad
  record.** The old `to_num`/`split_pos` would raise uncaught on any
  malformed value — acceptable risk on the small validated `highway_2`
  sample, not acceptable across ~36GB of externally-generated data across
  three completely unvalidated scenarios (`highway_7`, `urban_2`,
  `urban_7`). **Fix:** both now catch and default to `None`, incrementing a
  `warn` counter (`malformed_pos`, `corrupt_json_files`) that's aggregated
  and printed at the end of each scenario/split — visible without being
  fatal.

**2. Parallelized end to end, since disk is no longer the constraint:**
- `flatten_and_label.py`: file-level work is now distributed across a
  `ProcessPoolExecutor` (default `os.cpu_count()` workers, configurable via
  `--workers`/`--flatten-workers`). Files are striped (not sliced
  contiguously) across workers so each worker gets a mixed sample of subsets
  rather than one worker getting all-baseline (the largest subset) — JSON
  parsing + flattening is pure-Python CPU work and each vehicle file is
  independent, so this scales close to linearly with cores. Each worker
  writes its own part-files directly (no large row-list shipped back to the
  main process) — only small aggregate stats cross the process boundary.
- `download_veremi_nextgen.py`: downloads within a scenario now run
  concurrently via `ThreadPoolExecutor` (default 4, `--download-workers`) —
  network-bound I/O, safe to parallelize since each file has its own
  destination/`.part` path.
- `extract_veremi_nextgen.py`: zip extraction within a scenario now also
  runs concurrently via `ThreadPoolExecutor` (default 4, `--extract-workers`,
  wired through `run_pipeline.py` too) — each zip is fully independent
  (own inner-zip, own target subdirectories), and zlib decompression
  releases the GIL, so threads give real speedup without process-spawn
  overhead. **Found and closed while reviewing the first optimization
  pass** — extraction had been left sequential even though download and
  flatten were parallelized, an inconsistency worth fixing rather than
  leaving as a silent gap.
- `run_pipeline.py`: exposes `--download-workers`/`--extract-workers`/
  `--flatten-workers` and passes them all through; scenario-by-scenario
  sequential structure and cleanup-after-each-scenario behavior otherwise
  unchanged (still the safe default — see disk math below).
- **Disk budget still forces per-scenario cleanup even at 200GB:**
  extrapolating the measured 4.4x raw-to-extracted ratio to the full 36GB
  gives ~158GB extracted; raw (36GB) + extracted (~158GB) + parquet (~10GB)
  simultaneously for all four scenarios would be ~204GB — over budget even
  at 200GB. `--keep-intermediates` is therefore still not recommended for a
  full run; per-scenario cleanup (the default) keeps peak usage to one
  scenario's worth regardless of total disk available.

**Re-validated end-to-end against the same real `highway_2` live download,
twice** (once after the download+flatten parallelization, again after
extraction was also parallelized) — not just re-syntax-checked — to confirm
neither optimization pass changed anything about correctness: both runs
produced byte-for-byte identical file/message counts per split
(Train 7,230/619,097, Validation 2,280/294,528, Test 7,140/719,979) and the
identical 14-attack-type + Benign label distribution as the original
pre-optimization run, zero parse warnings raised either time, and the
`attacker_raw`↔`label` consistency check held with zero exceptions across
all 1,633,604 rows both times. Confirmed the dtype fix directly: output
schema is exactly 27 `float64` + 8 `string` + 3 `int64` columns (38 total)
on every part-file, consistently. **Wall-clock: ~4-5.5 minutes** for the
full download→extract→flatten→cleanup cycle on this 4-core machine across
the two runs (the spread is network variance, not a stage regression), down
from ~10-15 minutes single-threaded — the friend's machine, likely with more
cores, should do at least as well. Scratch validation output deleted after
each confirming run.

**Pipeline built this session (`project/veremi_nextgen/`), each stage
validated against real downloaded/extracted data, not just syntax-checked:**
1. `download_veremi_nextgen.py` — parses `dataset download links.md` (repo
   root) for the real Zenodo URLs, resumable via HTTP Range + `.part` files,
   retries with backoff. Validated via `--dry-run`: correctly parsed 75 of 76
   files across all four scenarios (the one gap is a genuinely broken link in
   the source doc itself, confirmed by checking the equivalent link parses
   fine for other scenarios — not a parser bug).
2. `extract_veremi_nextgen.py` — un-nests the double-zip structure into
   `<out>/<scenario>/<split>/<subset>/veh_XXXX.json`. Validated against two
   real downloaded zips (`highway_2` baseline + `highway_2_timeDelayAttack`):
   produced the correct tree, 2,220 JSON files.
3. `flatten_and_label.py` — the core ETL. Flattens each message's nested
   `sender`/`receiver` objects into flat columns, splits comma-joined
   `pos`/`pos_noise` into `_x`/`_y`/`_z`, normalizes the string-vs-number
   inconsistency, derives the multi-class `label` column (baseline → `Benign`;
   attack-subset `attacker==1` → that subset's attack-type name;
   attack-subset `attacker==0` → `Benign`), streams in bounded batches
   (`FLUSH_EVERY_N_ROWS=500_000`) to Parquet rather than loading the full 36GB
   into memory at once, partitioned as `<out>/<scenario>/<split>/part_*.parquet`.
   Validated end-to-end against the same real extracted sample: 199,874
   messages across 2,220 files, label counts matching the per-message
   `attacker` flags exactly, `distance_to_road_edge` present/absent exactly
   where expected, `pos` columns splitting to sane UTM-scale floats.
   **Bug caught and fixed during validation:** initial version wrote
   Hive-style `scenario=X/split=Y` partition directories, which broke the
   documented `pd.read_parquet(out_dir)` read-back path (`ArrowTypeError`,
   pyarrow's Hive-partition inference collided with the same-named columns
   already inside each row) — switched to plain `scenario/split` directory
   names; re-validated, direct `pd.read_parquet(out_dir)` now works.

### Data characteristic — real Train/Validation/Test proportions don't match the documented 50/10/40 — confirmed 2026-07-31, not a pipeline bug

On the friend's machine's real run (`highway_2` + `urban_2` complete), measured
split proportions by message count: `highway_2` Train 37.9% / Validation
18.0% / Test 44.1%; `urban_2` Train 36.0% / Validation 14.1% / Test 49.9% —
consistently short of the documented 50% Train, with the shortfall landing in
both Validation and Test. Root cause confirmed directly (not guessed) by
comparing `rcvTime_ns` ranges and unique `sender_id` counts across splits on
the produced `flat/highway_2` Parquet:

| Split | rcvTime range | Duration | Unique senders |
|---|---|---|---|
| Train | 3,601s–12,603s | ~150 min | 19,015 |
| Validation | 12,600s–14,479s | ~31 min | 6,957 |
| Test | 7,201s–14,576s | ~123 min | 17,258 |

- Train → Validation is a clean, contiguous, non-overlapping timestamp split
  (Validation starts within 3s of where Train ends) — matches
  `documentation readme.md`'s *"Train/Validation sets were split based on the
  timestamp."*
- **Test is not a third sequential slice** — its window entirely contains
  Validation's whole range and overlaps the later 60% of Train's range too.
  This confirms Test is drawn from a spatially distinct vehicle population
  (comparable count to Train: 17,258 vs 19,015) logged over a *shared/
  overlapping* simulation clock, not an independent, non-overlapping third
  partition — matching the doc's *"we simulated a complete distinct area"*
  and the website PDF's separate train/val-vs-test geographic areas.
- **Why this explains the count mismatch:** the 50/10/40 ratio describes
  design intent over two independently-populated regions (Train+Validation's
  area vs. Test's area), not a guarantee on raw message volume — Test's
  vehicle population simply generates messages at a different per-vehicle
  rate than Train's. Confirmed not a pipeline bug: split assignment is read
  directly from the literal `Train`/`Validation`/`Test` folder names inside
  the dataset authors' own packaged zips (their own generator/splitting
  scripts), not inferred by our code; an extraction bug would not reproduce
  this coherent a structure (clean Train→Validation handoff, geographically-
  distinct-but-overlapping Test).
- **Practical implication (favorable, not a concern):** this is actually the
  right property for a generalization-test split — Test genuinely
  evaluates spatial generalization to unseen geography, not just temporal
  extrapolation on the same road network, consistent with the dataset
  authors' own stated goal for the second simulation.

### Data characteristic — the groundTruth JSON files' purpose, confirmed by direct inspection — 2026-07-31

The downloaded-but-unused `InTAS_<scenario>_<split>_groundTruth.json` /
`_ground_truth.json` files (one per scenario+split, ~18MB for `highway_2`
Train) were investigated to resolve what they're for, since
`flatten_and_label.py` doesn't currently touch them. Re-downloaded a real
sample plus a real attack-subset zip (`timeDelayAttack`) and cross-referenced
directly (not inferred from docs — these files aren't explained in
`documentation readme.md` beyond being listed):

- **Structure:** a flat JSON list (not per-vehicle files), same nested
  `sender`/`receiver` schema as the regular per-vehicle files, but with no
  `attacker` key.
- **Deduplicated, sender-centric.** Our flattened table has one row per
  (sender, message, *receiver*) — the same physical BSM appears once per
  vehicle that received it. groundTruth has exactly one row per
  (sender_id, messageID): confirmed exactly — 19,186 unique pairs in
  `highway_2` Train's groundTruth = 19,186 unique pairs across all receiver
  logs combined for the matching `timeDelayAttack` subset, 100% overlap,
  zero pairs on either side without a match.
- **Holds the pre-falsification value.** Cross-checked a `timeDelayAttack`
  attacker's message present in both files: `sender.pos` identical between
  groundTruth and the attack-subset copy (position isn't what that attack
  falsifies); `rcvTime`/`sendTime` differ by ~3.82 seconds (exactly the
  field that attack does falsify). For benign senders, groundTruth trivially
  matches every attack-subset's copy everywhere.
- **One file per scenario+split, shared across all 15 attack-subset
  variants** — confirms all attack-subsets for a given scenario+split are
  derived from the *same* base simulation run, each just selectively
  falsifying different fields for its own ~20% attacker vehicles.
- **Not needed for labeling** (no `attacker` field; the per-message flag we
  already use in `flatten_and_label.py` is authoritative and sufficient) —
  this is a feature-engineering asset, not a labeling source.

**Planned use (not yet implemented):** join on `(sender_id, messageID)` to
get an *exact* ground-truth delta (`reported − true`) for the Stage 1 GBT
physics-consistency features, rather than an inferred/proxy consistency
check — a meaningfully stronger signal, particularly for the "harder to
detect" newly-designed attacks the NextGen paper flags. Candidate addition
to the `feature_engineering.py` step once GBT+TCN implementation starts
(still deferred, per standing instruction, until the friend's full download
returns). Also useful as a QA check on the full 36GB run: verifying injected
attack magnitudes fall within `attack classification info.md`'s documented
ranges.

**Training environment decided 2026-07-31: Kaggle notebook, not local
scripts.** The flattened Parquet tables get uploaded to Kaggle as a dataset
(same workflow already used for the old model — the Kaggle-run training log
analyzed earlier this session, in Phase 5 above, came from this same
pattern), and GBT+TCN training runs there rather than on the friend's or
user's own machine. Confirmed explicitly: this will be a **new** notebook,
not a modification of `ids_training_v2.ipynb` — that notebook is built
around the old dataset's schema, the old 19-class taxonomy, and the
CNN+GRU+Attention architecture, none of which carry over to GBT+TCN on the
new 38-column flattened schema. Also confirmed explicitly: sharing this plan
does **not** change the standing decision to wait — no notebook or
implementation work starts until the friend's full flattened dataset (all
four scenarios) is actually back.

**Decision reversed 2026-07-31 (explicit user instruction), superseding the
"wait for full data" gate above:** since full acquisition was taking a long
time, the user asked to build the GBT+TCN implementation now against the
`highway_2` scenario alone (already flattened and sitting in
`project/dataset/highway_2`), explicitly as an architecture-validation pass
with retraining on the full 4-scenario dataset planned once acquisition
completes. Confirmed before starting: new notebook (not modifying
`ids_training_v2.ipynb`), still targeting Kaggle as the training
environment. This is now DONE, with real results below.

### GBT+TCN implementation on `highway_2` — DONE, 2026-07-31

All code in `project/ids_gbt_tcn/` (validated as standalone `.py` modules
against real data first, then assembled into `project/ids_training_gbt_tcn.ipynb`
by `project/build_notebook.py`, which inlines the exact validated source —
not hand-retyped — so the notebook runs the same code that was tested).
Artifacts in `project/ids_gbt_tcn/artifacts/` (models, metrics, plots,
`README.md` summary) — these came from the standalone `.py` runs.

**Two more real bugs found when actually executing the assembled notebook**
(caught precisely because it was executed, not just syntax-checked):
`DATA_ROOT`'s candidate path assumed the notebook runs from the repo root,
but it actually runs with its own directory (`project/`) as the working
directory — fixed to `Path("dataset/highway_2")`. Each inlined module's own
`ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"` line broke
with `NameError: name '__file__' is not defined` — `__file__` doesn't exist
inside a notebook cell; fixed by stripping that line during inlining, since
the notebook's own config cell already defines `ARTIFACTS_DIR` globally.
Both fixed in `build_notebook.py` so regenerating the notebook stays correct.

**Notebook status: dry-run validated, not fully executed** — per explicit
user instruction ("dont completely run it do a dry run"), after the full
run was stopped mid-way through Stage 1. The dry run executed everything
except the three expensive calls (Stage 1 `train()`, Stage 2 `train()`,
`evaluate()`) and the plotting call: confirmed `DATA_ROOT` resolves
correctly, real data loads (1,733,541 rows, correct Train/Validation/Test
split breakdown), feature engineering completes (27s), and all
function/class definitions (Stage 1, TCN model, Stage 2, evaluate) load
without error. The notebook file itself currently has no saved cell
outputs (unexecuted) — the real, validated numbers below come from the
standalone `.py` script runs, which used the identical inlined source. A
full notebook execution (to bake real outputs into the `.ipynb` itself) is
deferred until requested.

**Made Kaggle-ready and scenario-agnostic, 2026-07-31** (user: "one ipynb
file... committing it to kaggle... everything will be trained there"):
- `DATA_ROOT` now tries the full multi-scenario Kaggle upload path first,
  then a single-scenario upload, then local dev — same notebook works
  unmodified whether `highway_2` alone or the eventual full four-scenario
  output is uploaded.
- `SCENARIO_NAME` (used for artifact filenames) is now derived from
  whatever scenario(s) are actually present in the loaded data, not
  hardcoded — no manual edit needed either way.
- Dropped a bare local `dataset/` fallback candidate after confirming it
  would break: that folder also holds the old `balanced_veremi_dataset.csv`,
  and `pd.read_parquet()` on a directory errors on any non-parquet file it
  finds (confirmed: `ArrowInvalid`). Not a risk on Kaggle — an uploaded
  dataset only contains what's actually uploaded.
- Flagged, not fixed (no full-scale data exists yet to validate a fix
  against): `windowing.py` builds all windows as in-memory numpy arrays.
  Fine at `highway_2` scale; the full dataset (`highway_7`/`urban_7` are
  ~50x larger than their `_2` counterparts) could plausibly produce tens of
  millions of windows, which may not fit in Kaggle's RAM. Noted directly in
  the notebook; if it OOMs on the full run, the fix is chunking
  `build_windows` per-scenario/subset with disk-backed writes instead of
  holding everything in memory at once.
- `BATCH_SIZE` bumped 64→128 for better GPU throughput on Kaggle.
- Re-validated with the same dry-run approach (data load + feature
  engineering + windowing + all function/class definitions, no training)
  after these changes — still clean, `SCENARIO_NAME` correctly auto-derives
  to `"highway_2"` on the current data.

**Real bugs found and fixed during validation (not hypothetical):**
- **Receiver-duplication corrupting per-sender history features.** Confirmed
  every broadcast message is received by ~2 vehicles on average (1.95-1.97x
  across every subset checked). The raw receiver-perspective table therefore
  has multiple rows per actual sent message; naively computing "time since
  this sender's previous message" on that table treated two receiver-copies
  of the *same* message as consecutive events, producing spurious near-zero
  `dt_sender` values. Caught via a concrete symptom: median `dt_sender` came
  out ~1 microsecond for several attack labels vs. ~1 second for Benign,
  before the fix — resolved by computing sender-history features on a table
  deduplicated to one row per `(subset, sender_id, messageID)`, then merging
  back onto the full receiver-perspective table. Post-fix, `dosAttack`
  correctly shows a much shorter median gap (~0.167s, matching its
  documented "duplicate messages at 500ms/amount" behavior) while everything
  else sits at a consistent ~1s baseline — confirms the fix, not just that
  the crash went away.
- **`sender_id` is not a stable identity across the 16 subsets merged into
  one scenario.** Confirmed: pooling by bare `sender_id` gives 19,015
  "unique senders" in Train, but any single subset alone has only 482 —
  different subset replays reuse the same ID strings for different
  underlying vehicles/trajectories. All grouping (feature history,
  windowing) uses `(subset, sender_id)`, never `sender_id` alone.

**Structural finding, not a bug — `trafficCongestionSybil` is unwindowable:**
confirmed every phantom-Sybil-labeled row has `(subset, sender_id)` group
size of essentially exactly 1 (mean 1.002, max 2) vs. ~58 messages average
for genuine vehicles in that same subset — every fake identity broadcasts
once and vanishes. No per-sender temporal window can exist for a one-shot
identity. This directly confirms the earlier architecture-discussion
conclusion that this specific attack needs a relational/graph model (GNN),
not a sequence model — Stage 2 excludes it (14 of 15 classes covered); Stage
1 still correctly flags these messages as malicious via row-level features.

**Real results (Test split — the harder, geographically-distinct one; full
breakdown and plots in `project/ids_gbt_tcn/artifacts/`):**
- **Stage 1 (LightGBM binary gate), Validation-calibrated threshold** (not
  a blind 0.5 cutoff — chosen by maximizing F1 on Validation only, never
  looking at Test labels): accuracy 84.1%, precision 0.573, recall 0.854,
  F1 0.686, AUC 0.921. Train/Validation are notably stronger (F1 0.928/0.899)
  — a real Train→Test generalization gap, consistent with the earlier
  confirmed finding that Test is a geographically/temporally distinct
  vehicle population, not a random held-out slice.
- **Stage 2 (TCN, 14-way subtype, isolated malicious-only), Test:** accuracy
  69.6%, macro F1 0.622. **Every one of the 14 classes has non-zero F1** —
  weakest `constantSpeedOffset` (F1 0.114), strongest `randomPositionOffset`
  (F1 0.951) — a categorical difference from the old CNN+GRU+Attention
  model's collapse (10.5% 20-way accuracy, 16 of 19 classes at exact 0.000
  F1 on the old dataset). Far exceeds the ≥50% subtype target set for this
  architecture.
- **Combined pipeline (Stage 1 → Stage 2 composed), Test, 15-way including
  Benign:** accuracy 80.7%, macro F1 0.493, weighted F1 0.842. Macro F1 is
  lower than isolated Stage 2 because Stage 1's gating errors compound with
  Stage 2's on the same rows, hitting the already-weaker classes hardest
  (e.g. `timeDelayAttack` F1 drops from 0.337 isolated to 0.021 combined) —
  an expected, honestly-reported effect of chaining two imperfect stages,
  not a bug.

**Design choices made concrete during implementation** (previously
discussed in the abstract, now real): window size 15 messages, stride 5,
grouped by `(subset, sender_id)` — confirmed via real data that only 25.3%
of groups reach 15 messages, but those groups cover 91.6% of total message
volume, so the excluded short-lived senders cost little real signal. Window
label = the target (last) message's label; earlier messages in the window
are context only. Numeric features standardized on Train statistics only.
Class-weighted cross-entropy for Stage 2 (severe imbalance:
`trafficCongestionSybil` 92,357 vs. `suddenConstantSpeed` 3,664 in raw row
counts). Causal TCN convolutions, as previously decided.

**Not yet done:**
1. Retrain on the full 4-scenario dataset once the friend's acquisition
   completes and it's uploaded to Kaggle — `DATA_ROOT`/`KAGGLE_DATASET_SLUG`
   in the notebook are already parameterized for this, no rewrite needed.
2. A relational/graph-based addition for `trafficCongestionSybil` (GNN, per
   the earlier architecture discussion) — not attempted this pass.
3. Redesigning `common/class_taxonomy.py` (15 NextGen attack classes +
   Benign, replacing the current 19+Benign), `common/message_schema.py`/
   `constants.py` (new feature schema: 3D pos, scalar spd/acl/hed,
   `driversProfile`, `distance_to_road_edge`), and eventually
   `attacker/generator.py`/`vehicle/generator.py` if runtime simulation is
   ever brought back in sync with the new schema (not required for training
   itself, since NextGen data is used pre-built).

### Phase 6 — Constants consolidation + drift-prevention test (§7)
Create `common/class_taxonomy.py` as the single source of truth for `CLASS_NAMES` and
all 19 mode↔class↔stats mappings (do this **after** Phase 3, not before — otherwise
it has to be redone once the 13 new modes land). `constants.py` and
`message_schema.py` import from it instead of redefining. Add a test asserting
`N_FEATURES`/`WINDOW_SIZE`/`N_CLASSES`/`CLASS_NAMES` are defined in exactly one place
(this is also the natural point to start a `tests/` directory — none exists today).

### Phase 7 — FL server indefinite operation + checkpointing (§6.4)
Requires the client-lifecycle decision in Part C before implementation (persistent
long-lived client participating in many rounds vs. join-for-one-round-then-disconnect
— these are different code shapes on both `client.py` and `server.py`). Add model
checkpointing regardless of which lifecycle model is chosen — currently unconditionally
missing.

### Phase 8 — Crypto-agility / PQC (§8)
Implement real ECC/AES-256-GCM (`MODE_NORMAL`) and Falcon/Kyber/XChaCha20-Poly1305
(`MODE_SECURE`) in `crypto_switch.py` via `liboqs-python` + `cryptography`. Randomize
`network_controller.py`'s `TIMEOUT_SECONDS` (currently fixed 30.0) per the Requirements
doc's timing-side-channel requirement. This is Phase 3 of the project per `CLAUDE.md`
and was always going to be last-but-one; nothing found during validation changes that.

### Phase 9 — Benchmarking harness vs. the three base papers (§9)
Last, as originally specified — re-run after Phases 1, 3, and 5 land since those are
the levers most likely to move detection-accuracy numbers.

---

## Part C — Decisions recorded (2026-07-30)

These are the same decision points the Requirements doc and HANDOFF.md themselves flagged
as needing a call before implementation. Resolved as follows; Part B is updated to match.

| Decision | Resolution | Rationale |
|---|---|---|
| §1 `rcvTime` full `msg_interval` redesign (Phase 2) | **Deferred.** Current bounded-seed mitigation stands; Phase 2 demoted to backlog/tech-debt, not scheduled this cycle. | Avoids an unplanned breaking retrain; current fix already removes the ~35,000σ out-of-distribution failure mode that was the actual reported symptom. |
| §6.3 blacklist vs. replay-buffer starvation (Phase 1) | **Both**: decouple network-trust blacklisting from IDS intake (keep running inference/buffering on blacklisted senders' traffic via the existing per-sender window) **and** add a bounded TTL so blacklist entries periodically expire. | Belt-and-suspenders — the doc's own two proposals are complementary, not exclusive: decoupling fixes the buffer-starvation root cause immediately; the TTL is a secondary safety net consistent with the existing 30s crypto-revert timer pattern. |
| §6.4 FL client lifecycle for indefinite server (Phase 7) | **Persistent long-lived connection** — vehicle stays connected and participates in every round the (now indefinite) server issues. | Chosen over join-per-round despite requiring more restructuring of `vehicle.py`'s current buffer-threshold trigger, because it better matches "continuous FL participation" as originally intended and avoids repeated reconnect overhead once the server never terminates. **Flagged as the largest single restructuring task in this plan** — `vehicle.py`'s `_training_loop`/`_run_fl_round` split (currently: trigger → build fresh dataset → blocking one-shot `start_fl_client` call) will need to become: maintain one open connection, feed it fresh replay-buffer data each time the server calls back into `fit()`, independent of the vehicle's own trigger cadence. |
| HANDOFF.md 20-way accuracy work / missing `ids_training_v2.ipynb` (Phase 5) | **Deferred entirely** this cycle. | Notebook doesn't exist in-repo and user has not brought it in; no point scheduling accuracy-tuning work with no base to iterate on. Revisit once the notebook is available. |

### Updated phase list (supersedes Part B)

1. **Phase 1 — DONE (2026-07-30).** Blacklist decouple+TTL fix, `client.py` debug-log
   cleanup. Implementation:
   - `network_controller.py`: `_blacklist` changed from a permanent `Set[str]` to a
     `Dict[str, float]` (sender → expiry timestamp), gated by new
     `BLACKLIST_TTL_SECONDS` (default 60s). `is_blacklisted()` lazily evicts expired
     entries. New `refresh_blacklist()` extends the TTL on repeat detections without
     re-publishing an alert or re-triggering the mode switch.
   - `vehicle.py`'s `_handle_bsm`: removed the early `return` that dropped messages
     from blacklisted senders before IDS ever ran. IDS inference and replay-buffer
     writes now happen unconditionally; blacklist status only gates which network
     action branch runs (first-time confident detection → full
     `on_malicious_detection` path; already-blacklisted → `refresh_blacklist` only,
     no re-alert spam).
   - `client.py`'s `fit()`: removed the per-batch `CE=`/`Prox=`/`Total=`/`Raw Norm=`
     debug logging and the unused `raw_norm` variable; proximal-term math unchanged.
   - Validated by `tests/test_phase1_fixes.py` (new — no test suite existed before
     this). Stubs out `tensorflow`/`flwr`/`redis`/`pandas`/`joblib` so it runs without
     the full Docker image, imports the real `vehicle.py`/`network_controller.py`/
     `client.py` modules, and drives `Vehicle._handle_bsm` directly against a faked
     controller/IDS to exercise the actual shipped code path. **18/18 checks pass**:
     TTL expiry, refresh-doesn't-re-alert, attack/benign buffering from an
     already-blacklisted sender (the actual Section 6.3 regression this fixes), and
     source-level confirmation the debug-log lines are gone.
2. ~~Phase 2 — rcvTime full redesign~~ — **moved to backlog, not scheduled.**
3. **Phase 3 — DONE (2026-07-30).** 19-class attack taxonomy expansion. Implementation:
   - `common/attack_types.py`: rewritten for a full 1:1 mode↔class mapping across
     all 19 non-Benign VeReMi classes (`NETWORK_ATTACK_MODES` 6→19,
     `ATTACK_MODE_TO_CLASS`/`ATTACK_MODE_TO_STATS_CLASS`/`ATTACK_MODE_INTERVALS`
     extended to match). **Rename, not just addition**: the pre-existing modes
     `speed_offset`/`pos_offset`/`random_pos` were renamed to
     `const_speed_offset`/`const_pos_offset`/`random_pos_offset` (same behaviour,
     name only) — this was required because the old `"random_pos"` mode actually
     mapped to class `RandomPosOffset` (idx 9), which collided with the canonical
     naming the requirements doc's own §4.2 table specifies (mode `random_pos`
     must map to class `RandomPos`, idx 10). A **new** `"random_pos"` mode now
     correctly targets `RandomPos`. Confirmed only `attacker/generator.py` and
     `attacker/attacker.py` consume these constants (grepped first) — no other
     consumer needed updating, and `fl_poisoning.py` doesn't reference mode
     strings at all.
   - `attacker/generator.py`: 13 new `_generate_<mode>()` methods plus the 3
     renamed ones, each implementing the *stateful* distinguishing behaviour
     from the requirements doc's §4.2 table (not just per-message statistical
     sampling): locked feature vectors for `const_pos`/`const_speed` (position
     evolves, speed pinned) alongside the existing `dos`/`const_pos_offset`/
     `const_speed_offset`; a small cycling replay cache for
     `data_replay`/`data_replay_sybil`; a fixed per-ID grid formation for
     `grid_sybil`; real pre/post-transition motion history for `eventual_stop`
     (frozen to a stale N-steps-ago position); a genuine FIFO backlog queue for
     `delayed_messages` (emitted `rcvTime` lags the live generation clock by a
     randomized 3-8 message backlog); benign-looking decoy interleaving for
     `dos_disruptive`/`dos_disruptive_sybil`. All 19 modes reset cleanly via an
     expanded `start_campaign()`.
   - Also fixed a latent path-resolution bug found while testing: `_load_stats()`
     in both `attacker/generator.py` and `vehicle/generator.py` had no fallback
     candidate path (unlike the sibling `_load_attack_stats()`), so it only
     resolved under Docker's flattened `/app` layout and threw `FileNotFoundError`
     from a plain repo checkout; and `_load_attack_stats()`'s second candidate
     was missing a `common/` path segment, so it never actually matched the
     real dev-layout file either. Both now check the Docker layout first, then
     the repo-sibling layout.
   - Updated `attacker/attacker.py`'s docstring and `docker-compose.yml`'s
     stale "6 BSM attack types" comments to reflect all 19.
   - Validated by `tests/test_phase3_taxonomy.py` — **115/115 checks pass**,
     covering: taxonomy structure (19-mode bijection, no gaps/dupes, every
     stats block present), per-mode smoke + label correctness for all 19 modes,
     locked-value verification for every `CONST_MODES` member, `const_speed`'s
     partial lock, `data_replay*`'s small-cache cycling, `grid_sybil`'s
     per-ID fixed positions, `eventual_stop`'s motion→freeze transition,
     `delayed_messages`'s queue lag, the `random_pos`/`random_pos_offset`
     rename didn't collide, and `dos_disruptive*`'s decoy interleaving. Also
     includes an end-to-end diagnostic through the *real* model/scaler
     (`IDSInferenceEngine`) — reported informationally, not gated, since it
     surfaced ~5-10% top-1 accuracy across the new classes (near random-chance
     for 19 classes), which is a restatement of HANDOFF.md's already-documented,
     already-deferred 20-way accuracy problem (Phase 5), not a Phase 3 wiring
     defect — the structural checks above already confirm every class's labels,
     stateful behaviour, and feature values are correct.
4. **Phase 4 — DONE (2026-07-30).** Benign generator acceleration/speed
   consistency. `vehicle/generator.py`'s `BenignGenerator.generate()` now
   derives `acl_0`/`acl_1` from the actual `(spd_after - spd_before) / dt`
   for that step (clipped to `feature_stats.json`'s acl bounds), replacing the
   independent `_sample("acl_0")`/`_sample("acl_1")` draws that could report an
   acceleration contradicting the real speed delta — exactly the physical
   inconsistency the VeReMi preprocessing paper's Rule 2/Rule 3 filtering is
   designed to catch. Validated in the same `test_phase3_taxonomy.py` run:
   reconstructs the expected acceleration to within rounding tolerance, and
   trajectory continuity is unaffected.
5. ~~Phase 5 — 20-way accuracy~~ — **deferred, not scheduled. Revisit when the notebook is available.**
6. **Phase 6 — DONE (2026-07-30).** Constants consolidation + drift-prevention test.
   Implementation:
   - `common/attack_types.py` renamed to `common/class_taxonomy.py`. `CLASS_NAMES`
     (and derived `N_CLASSES`, `BENIGN_CLASS_IDX`) now defined ONCE there instead
     of independently in both `constants.py` and `message_schema.py`.
   - `common/constants.py`: re-exports `CLASS_NAMES`/`N_CLASSES`/`BENIGN_CLASS_IDX`
     from `class_taxonomy.py` (import, not copy); now owns `FEATURE_COLS` as the
     single source of truth (moved from `message_schema.py`), with `N_FEATURES`
     derived as `len(FEATURE_COLS)` instead of a separately-hardcoded `17`.
   - `common/message_schema.py`: no longer defines any of the 6 previously-
     duplicated names — re-exports all of them from `constants.py` in one import,
     keeping every existing `from common.message_schema import FEATURE_COLS, ...`
     call site working unchanged (`vehicle.py`, `ids_inference.py`,
     `vehicle/generator.py`, `attacker/generator.py` all needed zero changes).
   - Only two real consumers of the renamed module (grepped first, confirmed):
     `attacker/generator.py` and `attacker/attacker.py` — both updated to
     `from common.class_taxonomy import ...`. Doc comments referencing the old
     filename updated too (`docker-compose.yml`, `CLAUDE.md`'s frozen-contracts
     list).
   - Dependency chain is a clean one-way line, no cycles: `class_taxonomy.py`
     (no internal deps) → `constants.py` (imports from class_taxonomy) →
     `message_schema.py` (imports from constants).
   - Validated by `tests/test_phase6_constants.py` — **23/23 checks pass**:
     an AST scan across `common/`, `vehicle/`, `attacker/`, `fl_server/`
     confirming each of the 6 previously-duplicated names is now assigned
     (not just importable) in exactly one file (this IS the automated
     drift-prevention check the requirements doc asks for — it will fail loudly
     if anyone reintroduces a duplicate definition anywhere in the tree, not
     just in the 3 files touched here); a runtime identity check proving every
     re-export is the same object as the canonical definition (not a stale
     copy); and confirmation the rename fully propagated (old file gone, no
     leftover `common.attack_types` imports anywhere). Re-ran Phase 1's and
     Phase 3's suites afterward too — no regressions.
7. **Phase 7 — DONE (2026-07-30).** FL server indefinite operation + checkpointing,
   persistent-client lifecycle. Implementation:
   - `fl_server/server.py`: `main()` now wraps `fl.server.start_server()` in an
     outer `while True` loop — each iteration is one checkpointed SESSION of
     `NUM_ROUNDS` rounds (that env var's meaning shifted from "total rounds
     then exit forever" to "rounds per session"; the outer loop is what makes
     it indefinite). After each session: the current global weights are saved
     to `MODEL_DIR/fl_checkpoint.keras` (`save_checkpoint()`, reusing the
     already-loaded model object rather than reloading from disk), and
     `strategy.initial_parameters` is explicitly re-set to the latest
     aggregated weights — required because Flower's `FedAvg.initialize_parameters()`
     clears that attribute to `None` after its first read, so a naive second
     `start_server()` call on the same strategy would otherwise silently
     restart from nothing. `load_initial_model()` now checks for an existing
     checkpoint first and only falls back to the Phase 1 baseline
     (`best_ids_model.keras`) if none exists, so a full **process** restart
     (not just a new in-process session) also resumes FL progress. The
     `KrumFedProxStrategy` instance — and therefore `_krum_history`,
     `_metrics_collector`, `_attack_detector` — is constructed once and reused
     across every session, so its observability state spans the whole
     indefinite runtime.
   - `MIN_FIT_CLIENTS`/`MIN_AVAIL_CLIENTS` now default to Krum's mathematical
     minimum (`KRUM_F + 3`) instead of a hardcoded `10` unrelated to `KRUM_F`,
     so an ad-hoc smaller fleet produces real Krum rounds by default;
     `docker-compose.yml` still explicitly pins both to `10` for the real
     10-vehicle deployment, so production behaviour is unchanged. Added a
     startup warning if `MIN_FIT_CLIENTS < KRUM_F + 3` (documents the
     robustness/fleet-size trade-off at runtime instead of only in a comment).
   - `fl_server` in `docker-compose.yml`: `restart: "no"` → `restart: unless-stopped`
     — checkpointing only pays off if Docker actually restarts the container
     after a crash.
   - `vehicle/client.py`: `IDSFlowerClient` no longer takes static
     `X_train`/`y_train`/`X_val`/`y_val` arrays at construction — it takes a
     `data_provider` callable, invoked fresh inside every `fit()`/`evaluate()`
     call. This closes a real gap the persistent-connection decision (Part C)
     would otherwise have hit: a long-lived connection with static arrays
     would train every round on the SAME snapshot of the replay buffer from
     whenever the connection first opened.
   - `vehicle/vehicle.py`: replaced the buffer-threshold/timer `_training_loop`
     + `_run_fl_round` (which opened a fresh one-shot connection per trigger)
     with a single persistent `_fl_client_loop` — one `IDSFlowerClient`
     constructed once with `_get_training_data` as its data provider, `start_fl_client`
     called in a `while True` retry loop so the vehicle reconnects automatically
     whenever a session ends (expected, not an error) or the connection drops
     (actual error, retried after a backoff). `_get_training_data()` re-samples
     both replay buffers and re-windows via `ContinualTrainer` on every call —
     no caching. Removed the now-dead `TRAIN_SAMPLE_THRESHOLD`/`TRAIN_TIME_INTERVAL_S`
     env vars and `_new_samples_since_train`/`_last_train_time` state (the
     server drives round cadence now, not the vehicle).
   - `attacker/attacker.py`: **found and fixed a real bug** this phase's own
     premise exposed — `_fl_poisoning_loop` used to `break` out of its retry
     loop after a clean session completion, logging "server finished all
     rounds". That was fine when the server really did exit after one fixed
     session, but now that sessions chain indefinitely, that `break` would
     have silently stopped the attacker from poisoning anything after the
     very first session. Removed the `break` so it reconnects on both a clean
     session end and a connection failure, matching the new vehicle-side loop.
   - Validated by `tests/test_phase7_fl_lifecycle.py` — **17/17 checks pass**
     (real files/objects, not reimplemented logic): checkpoint save/load
     round-trips real model weights and prefers an existing checkpoint over
     the baseline; `KrumFedProxStrategy.aggregate_fit()` called with real
     `FitRes`/`Parameters` objects correctly updates `latest_parameters` and
     runs genuine Krum scoring (not the `n<krum_f+2` fallback) at exactly
     `KRUM_F+3` clients; `MIN_FIT_CLIENTS`'s derived default verified;
     `IDSFlowerClient.fit()`/`evaluate()` proven to call the data provider
     fresh on every single invocation (not cached) via a real TF model trained
     through actual `GradientTape` steps, plus the empty-data path returning
     cleanly instead of raising; `vehicle.py`'s `_get_training_data()` proven
     to reflect current buffer contents via real `ContinualTrainer` windowing;
     `attacker.py`'s fix confirmed at the source level. **One thing this did
     NOT validate**: real multi-container gRPC networking end-to-end — an
     actual-Flower-server-plus-3-real-clients test was written but hung
     indefinitely in this sandboxed dev environment (server thread showed
     ~0 CPU time over 5+ minutes, consistent with a blocked socket
     accept/connect that never resolves here, not a code-level deadlock —
     all the logic it would have exercised is independently covered by the
     unit-level checks above). The function is kept in the test file
     (`python3 tests/test_phase7_fl_lifecycle.py --e2e`) for use in an
     environment without that constraint; the real validation path for the
     full wiring is `docker compose up`, the actual deployment target.
   - Re-ran Phases 1, 3, and 6's suites afterward — 18/18, 115/115, 23/23,
     no regressions from `vehicle.py`/`attacker.py` being touched again.
8. **Phase 8 — DONE (2026-07-30).** Crypto-agility / PQC — real, not mocked.
   Implementation:
   - **Library substitution (documented, not silent)**: CLAUDE.md specifies
     `liboqs-python`. That package's PyPI wheel is a thin binding — importing
     it triggers a first-run clone-and-build of the liboqs C library via
     `cmake`, confirmed to fail immediately in this environment
     (`cmake: not recognized`, no build toolchain available; building one
     blind mid-session was judged too risky/slow to attempt without asking).
     Used `pqcrypto` instead — prebuilt wheels of the same PQClean reference
     implementations, no compilation (`ml_kem_768` is Kyber-768's FIPS 203
     name; `falcon_512` unchanged) — genuinely real NIST PQC, just a
     different maintained package. Verified before committing to this: real
     ML-KEM-768 keypair/encapsulate/decapsulate round-trips correctly, real
     FALCON-512 sign/verify correctly accepts genuine and rejects tampered
     signatures. `cryptography` (ECDH/ECDSA P-256, AES-256-GCM, HKDF) and
     `PyNaCl` (XChaCha20-Poly1305) both installed cleanly with prebuilt
     wheels, no substitution needed there.
   - **Broadcast key-agreement design (the actual hard problem here)**: BSM
     messages are broadcast to every subscriber over Redis pub/sub, not
     addressed to one recipient, so textbook pairwise ECDH/KEM has no single
     "other party" to agree a key with. Resolved with two distinct keypair
     roles, matching how real broadcast/group encryption schemes work:
     - A **shared network keypair** per mode (ECDH P-256 for `MODE_NORMAL`,
       ML-KEM-768 for `MODE_SECURE`), generated once via the new
       `common/generate_network_keys.py` and committed under
       `common/network_keys/` — loaded independently by every vehicle/attacker
       container at startup (no runtime central service, so this doesn't
       violate "strictly decentralized, no shared gateway" — it's static
       provisioning, the same pattern already used for `model/`). Every
       message still does a **fresh** ephemeral ECDH exchange / KEM
       encapsulation against this shared public key (real per-message
       asymmetric work — this is what the overhead benchmark measures), and
       any holder of the shared private key can decapsulate/derive the same
       symmetric key. **Documented limitation** (in both
       `generate_network_keys.py` and `crypto_switch.py`'s module
       docstrings): this gives real confidentiality against anyone *outside*
       the provisioned fleet, not *between* vehicles inside it — which
       wouldn't make sense for public safety broadcasts anyway. A production
       deployment would provision this via a real V2X PKI/HSM, not a
       committed repo file.
     - A **per-vehicle identity signing keypair** (ECDSA P-256 /
       FALCON-512), generated fresh at process startup and embedded in every
       message (self-certifying envelope) — this is what actually delivers
       CLAUDE.md's stated goal, "high integrity to all messages":
       tamper detection and per-sender consistency. **Documented limitation**:
       without a real PKI this proves internal consistency (the message
       really came from whoever holds the embedded key's private half), not
       real-world identity binding — nothing stops an attacker minting a
       fresh keypair per forged identity. That's an inherent gap of
       certificate-less signing, not an oversight, and it's explicitly *not*
       this layer's job to close — Sybil/identity-spoofing detection is the
       ML-based IDS's job (the actual point of this project).
     - Signing covers the transmitted ciphertext+nonce+KEM-material
       (encrypt-then-sign), and `verify_and_decrypt` checks the signature
       **before** attempting decryption — a forged/tampered message never
       reaches the AEAD step.
   - `network_controller.py`: `TIMEOUT_SECONDS` (fixed 30s) → `TIMEOUT_MIN_S`/
     `TIMEOUT_MAX_S` (20-40s), resampled via `random.uniform()` fresh every
     time `_reset_revert_timer()` arms the timer — Requirements §8.2's
     explicit ask (a fixed timeout is a timing side-channel). Also fixed a
     small pre-existing inconsistency found while touching this file:
     `_publish_normal()` published the `mode:normal` revert event as a bare
     unsigned dict while `_publish_alert()` signed+encrypted — now both go
     through the real `sign_and_encrypt()`, so a forged "stand down" message
     can't trick a peer into dropping its guard early.
   - `_generate_keypair()` implemented for real (was `raise NotImplementedError`).
     `_get_current_mode()` removed — confirmed via grep it had no callers
     (mode is already threaded explicitly through every `sign_and_encrypt`/
     `verify_and_decrypt` call site), so it was dead stub code, not a gap.
   - Updated `vehicle/requirements.txt` and `attacker/requirements.txt` with
     the real dependencies (both need them — `attacker.py` imports
     `crypto_switch.py` too, copied from `vehicle/` per `attacker/Dockerfile`).
   - **Fixed two real regressions this change surfaced** in existing tests
     that had baked in assumptions about the old pass-through stub: `network_controller.py`'s
     constructor param rename (`timeout_s` → `timeout_min_s`/`timeout_max_s`)
     broke both `vehicle.py`'s instantiation call and
     `tests/test_phase1_fixes.py`'s controller construction; and
     `tests/test_phase1_fixes.py`'s `_bsm_payload()` helper built a fake
     "already encrypted" dict using the old `_crypto_mode`-tag stub schema,
     which `verify_and_decrypt` now correctly rejects as malformed — fixed
     to build a real payload via `sign_and_encrypt()` instead. Both caught by
     re-running the full suite, not by inspection.
   - Validated by `tests/test_phase8_pqc_crypto.py` — **36/36 checks pass**,
     covering Requirements §8.3's acceptance criteria directly: round-trip
     sign+encrypt/verify+decrypt across two independently-keyed simulated
     vehicles in **both** modes, with fresh ephemeral key material and nonces
     confirmed different every message; tamper detection (corrupted
     ciphertext, corrupted signature, substituted signer pubkey, corrupted
     nonce, missing fields, unknown mode) all correctly returning `None` in
     **both** modes, plus a positive control proving the untampered case
     still verifies; `network_controller.py` integration showing a real
     alert round-trips through actual crypto (not a mock) and the revert
     timeout is genuinely randomized within bounds across repeated arms; and
     a real overhead benchmark — `MODE_SECURE` averaged ~6.7ms
     sign+encrypt vs `MODE_NORMAL`'s ~0.27ms (FALCON-512's known
     slow-sign/fast-verify profile — verify was actually faster in SECURE
     mode, ~0.23ms vs 0.35ms), and payloads ~6.5x larger (3866B vs 595B,
     dominated by the FALCON signature/pubkey and Kyber ciphertext) — a
     real, usable data point for the paper-comparison benchmarking in
     Phase 9, not a placeholder. Re-ran Phases 1, 3, 6, and 7's suites
     afterward — 18/18, 115/115, 23/23, 17/17, no further regressions.

---

## Phase 8b — Crypto-agility refinements (IMPLEMENTED 2026-08-03 — decisions finalized 2026-07-30, see "Implementation evidence" below)

Phase 8 shipped a working real-crypto baseline: wholesale mode switching
(`MODE_NORMAL` = ECDSA+ECDH+AES-256-GCM, `MODE_SECURE` = FALCON-512+Kyber-768+
XChaCha20-Poly1305), no FL-channel encryption at all (Flower's gRPC runs
fully insecure — confirmed via grep, zero references to `crypto_switch` in
`fl_server/`). Extended discussion after Phase 8 shipped identified several
concrete refinements to that design; this section is the finalized spec for
implementing them in a future session — nothing below is coded yet.

### Decisions finalized this session

1. **Deployment target stays Docker-only.** Real automotive ECU deployment
   (Infineon AURIX TC3xx, Renesas RH850/E1M-S2, NXP S32G, Renesas R-Car S4,
   TI Jacinto 7, Raspberry Pi 2/4, etc.) was explored as a feasibility
   question, not adopted as an implementation target. Findings worth keeping
   as documented rationale (not requiring code changes):
   - Real-time safety MCUs (AURIX, RH850) run AUTOSAR Classic/bare-metal —
     no POSIX layer, so this Python/TensorFlow/Flower/redis-py stack
     categorically cannot run there regardless of raw compute headroom.
     Application-class gateway processors (S32G's Cortex-A53 cluster,
     R-Car S4's Cortex-A55, Jacinto 7's Cortex-A72) are the architecturally
     correct target for this kind of workload in a real vehicle — which
     matches the industry's own trend of consolidating gateway/security/ML
     workloads onto a dedicated SoC rather than the real-time control MCUs.
   - FALCON's floating-point requirement (Gaussian sampling via FFT, uses
     `double`) is a real risk on the real-time-MCU tier (uncertain/limited
     FPU) but a non-issue on S32G/R-Car S4/Jacinto and on any laptop —
     ARMv8-A "Application" profile cores (Cortex-A53/A55/A72) mandate
     hardware double-precision FPU as part of the architecture spec; x86_64/
     ARM64 laptops obviously have it too. No integer-only/fixed-point FALCON
     variant is needed for this project's actual (laptop+Docker) or
     hypothetical (S32G/R-Car S4-class) targets — that class of
     implementation exists in PQC research literature mainly for genuinely
     FPU-less microcontrollers (e.g. Cortex-M4) and for timing-side-channel
     hardening, both out of scope for a proof-of-concept.
   - Real, measured (not estimated) benchmark numbers already exist for the
     actual deployment target — a laptop-class x86_64 CPU, no GPU/NPU/crypto
     accelerator (see Phase 8's own benchmark plus the ML-KEM-1024/
     FALCON-1024 numbers below) — comfortably within any realistic BSM
     interval this project uses.
   - Future-work note for the report: validating on real constrained
     hardware (a Raspberry Pi, if accessible) would be the strongest
     possible evidence; short of that, Docker cgroup CPU/memory limits
     (`deploy.resources.limits`, already partially present in
     `docker-compose.yml`) calibrated against a real device's benchmark, or
     a documented CoreMark/DMIPS-based scaling estimate, are acceptable
     academic proxies — QEMU (`--platform linux/arm64`) is useful for
     confirming `pqcrypto`/PQClean actually builds and runs on aarch64
     (unverified — only x86_64 wheels were confirmed to exist), but its
     translation overhead makes it unreliable for timing/performance claims.
     None of this blocks Phase 8b — it's a Phase 9 (benchmarking) concern.

2. **Vehicle-side crypto stack redesign** (`vehicle/network_controller.py`,
   `vehicle/crypto_switch.py`):
   - **Always-on baseline, regardless of mode**: hybrid key agreement —
     every message derives its AEAD key from *both* ECDH P-256 *and*
     ML-KEM-768 combined via HKDF, not one or the other. Closes the
     harvest-now-decrypt-later gap Phase 8 shipped with (Phase 8's
     `MODE_NORMAL` was pure classical ECDH, vulnerable the moment a
     large-scale quantum computer exists) at negligible cost — ML-KEM-768
     encapsulation measured at ~0.36ms, not the expensive half of the stack.
   - **Key refresh moves from per-message to per-epoch** (10-15s, resampled
     per arming like the existing revert-timeout pattern) — amortizes even
     that small per-message KEM cost, and ties into the next point.
   - **Periodic FALCON-512 epoch beacon** (every 10-15s): signs a statement
     endorsing the vehicle's *current* ECDSA identity key for that epoch,
     plus carries that epoch's Kyber ciphertext. Rationale: bounds a future
     ECDSA break to one epoch's exposure window (≤15s) instead of unbounded
     forgery — once quantum computers can break P-256, an attacker can
     derive any vehicle's ECDSA private key from its already-broadcast
     public key and forge indefinitely *unless* forgeries also require a
     fresh FALCON endorsement they can't produce (FALCON not broken by the
     same quantum computer). Ordinary per-message signing stays fast ECDSA
     — real-time integrity doesn't need to be quantum-safe *today*, only by
     the time real-time quantum forgery is feasible, which the epoch beacon
     already covers.
   - **Secure-mode escalation, vehicle-side only**: on IDS-triggered secure
     mode, escalate to **Kyber-1024 + FALCON-1024** (not just falling back
     to the Phase-8-shipped Kyber-768/FALCON-512 "secure" tier) — signing
     every message with FALCON (not just the periodic epoch beacon) for
     maximum real-time non-repudiation during an active incident, at the
     genuinely higher NIST Level 5 security margin. Real measured cost:
     ML-KEM-1024 encap/decap are essentially free vs. 768 (both
     sub-millisecond); FALCON-1024 sign was estimated at ~25.6ms vs
     FALCON-512's ~11.7ms here — **actual measured cost on implementation
     (this dev machine, real pqcrypto calls): FALCON-1024 sign ~15.7ms,
     verify ~0.27ms** (see "Implementation evidence" below) — faster than
     estimated, still acceptable given this only runs reactively during a
     detected incident. Requires a
     **third network keypair** (Kyber-1024, provisioned via
     `generate_network_keys.py` alongside the existing ECDH-P256 and
     Kyber-768 ones) and a third per-vehicle identity-key slot (FALCON-1024,
     generated fresh at first use like the existing FALCON-512/ECDSA keys).
     Payload cipher for secure mode stays XChaCha20-Poly1305 (unchanged from
     Phase 8 — larger 192-bit nonce space matters specifically here, since
     secure mode is usually triggered by a high-message-rate DoS-style
     campaign).
   - **Blacklist-based crypto-layer exclusion**: skip verification entirely
     for a currently-blacklisted identity rather than spending a FALCON-1024
     verify on traffic already known-bad. Refinement over a naive version:
     key this by `sig_pub` (the cryptographically meaningful identity
     anchor, especially once the epoch-beacon endorsement exists), not by
     the self-declared `senderID` string the blacklist currently uses alone
     — `senderID` isn't itself cryptographically bound to a specific key.
     Explicitly a defense-in-depth/efficiency measure, not a security
     boundary: a Sybil-rotated fresh identity (new `senderID` + freshly
     minted keypair) still gets back in, and the IDS's behavioral detection
     (Section 4's Sybil-family classes) is what actually catches it again —
     documented as a known, accepted limitation, not a gap to close here.

3. **FL server/client channel — decoupled, fixed, never switches**
   (`fl_server/server.py`, `vehicle/client.py`, new work — currently zero
   crypto on this channel):
   - Apply the **same hybrid ECDH+Kyber-768 key agreement + AES-256-GCM +
     FALCON-512 identity endorsement** used for vehicle-side `MODE_NORMAL`,
     but **pinned there permanently** — no escalation to the 1024-tier ever,
     no coupling to `network_controller.py`'s mode state at all.
   - Applied at the **application layer**, wrapping the model-weight arrays
     going through `IDSFlowerClient.get_parameters()`/`fit()`, not relying
     on Flower's `certificates=` (gRPC/BoringSSL) TLS option — confirmed
     that option gives no user-facing control over key-exchange group
     selection and, even in the best case, would be opaque and
     version-fragile to depend on for a quantum-safety claim. Encrypting the
     payload directly means the guarantee holds regardless of what (if
     anything) the transport layer underneath does.
   - Rationale for *not* coupling to vehicle-side mode switching: the FL
     channel is a separate, long-lived, low-frequency connection (Phase 7's
     persistent-client design) with no natural "attack detected on the
     road" signal reaching it today (`server.py` and `network_controller.py`
     have zero coupling), and no message-rate cost pressure to justify
     staying "cheap by default" the way BSM traffic does — so there's
     nothing to gain from escalating it and real integration complexity/
     desync risk to lose by coupling it. FL's actual threat (poisoned weight
     *content*) is already Krum's job, independent of any crypto layer.

### Implementation evidence (2026-08-03)

All three decisions above are implemented with real (non-mocked) PQC
operations — `pqcrypto` (PQClean prebuilt wheels), same substitution
rationale as Phase 8 (no cmake/build toolchain available for
`liboqs-python`; public API unaffected).

**Design resolution worth recording**: the spec text left it ambiguous
whether secure-mode escalation is a third intermediate tier or whether
`MODE_SECURE` simply *becomes* the escalated tier. Resolved as the latter —
**two modes total, not three** — because `on_malicious_detection`/
`on_peer_alert`'s existing trigger path already switches straight to
`MODE_SECURE`, and inventing a third state would mean either an unspecified
new trigger condition or an unused intermediate state. `MODE_SECURE` now
directly means Kyber-1024 + FALCON-1024-per-message; the Phase-8-shipped
Kyber-768/FALCON-512 pairing no longer exists as a distinct runtime mode
(FALCON-512 survives only as the epoch-beacon signing key, a different job).

Files changed:
- `common/generate_network_keys.py` — extended (not rewritten from scratch)
  with the third network keypair (Kyber-1024) and a separate FL-channel
  keypair (ECDH P-256 + Kyber-768, distinct from the BSM broadcast keypair —
  the FL channel is one-sender-to-one-receiver, not broadcast, so reusing
  the BSM keypair would let any vehicle decrypt FL traffic). Idempotent
  per-pair (not whole-script all-or-nothing) so re-running after this change
  didn't touch the pre-existing Phase 8 keys — verified via MD5 comparison.
- `vehicle/crypto_switch.py` — hybrid ECDH+Kyber key agreement in both
  modes; per-epoch caching (`EPOCH_MIN_S`/`EPOCH_MAX_S` = 10-15s,
  `force_new_epoch`/`current_epoch_id` exposed for callers/tests);
  `MODE_SECURE` now signs every message with FALCON-1024; three identity-key
  slots (`ecdsa`, `falcon512`, `falcon1024`); `make_epoch_beacon`/
  `verify_epoch_beacon`; additive `verify_and_decrypt_with_identity`/
  `extract_sig_pub` (the frozen `sign_and_encrypt`/`verify_and_decrypt`
  signatures are unchanged — new capability added via new functions, per
  this file's own "frozen, do not rename" contract).
- `vehicle/network_controller.py` — `is_sig_pub_blacklisted`/
  `blacklist_sig_pub` (separate TTL-bounded map, keyed by raw `sig_pub`
  bytes, distinct from the existing senderID blacklist);
  `on_malicious_detection` gained an additive optional `sig_pub` param;
  `run_epoch_beacon_loop`/`_publish_epoch_beacon` — deliberately **not**
  auto-started in `__init__` (would risk breaking existing tests' exact
  Redis-publish-count assertions and leave orphaned asyncio tasks); the
  owner (`vehicle.py`'s `start()`) schedules it explicitly as a 4th task,
  matching how the other three persistent loops are already owned.
- `common/message_schema.py` — added `EPOCH_BEACON_CHANNEL = "epoch:beacon"`.
- `vehicle/vehicle.py` — `_handle_bsm` does a cheap `extract_sig_pub` +
  `is_sig_pub_blacklisted` pre-check before paying for a full verify
  (skips entirely for known-bad identities); switched from
  `verify_and_decrypt` to `verify_and_decrypt_with_identity` so the real
  `sig_pub` threads through to `on_malicious_detection`; `start()` now
  launches `run_epoch_beacon_loop()` as a 4th concurrent task.
- `common/fl_crypto.py` — **new file**, implementing decision 3. Same
  hybrid-ECDH+Kyber-768/AES-256-GCM/FALCON-512 suite as vehicle-side
  `MODE_NORMAL` but self-contained (no import from `vehicle/crypto_switch.py`
  — must run in both the vehicle and fl_server Docker images, which don't
  share code), using the dedicated FL-channel keypair, permanently pinned
  (no epoch caching needed either — FL rounds are already far less frequent
  than BSMs, so every `encrypt_weights()` call does fresh real ECDH+KEM
  work). `wrap_for_wire`/`unwrap_from_wire` represent the encrypted envelope
  as a single opaque `uint8` ndarray so it round-trips through Flower's
  `NDArrays` format unchanged — there is no lower-level hook into Flower's
  own serialization to intercept instead.
- `vehicle/client.py` — `get_parameters()`/`fit()`'s returned weights are
  now `wrap_for_wire`-encrypted; `set_parameters()` now
  `unwrap_from_wire`-decrypts incoming parameters and fails closed (keeps
  current weights, logs an error) rather than crashing the round if
  verification fails.
- `fl_server/server.py` — `configure_fit`/`configure_evaluate` encrypt the
  outgoing global parameters **once per round** (identical ciphertext sent
  to every sampled client, same broadcast-style reasoning as the BSM
  channel's shared network keypair) rather than once per client;
  `aggregate_fit` decrypts each incoming client update and **excludes** any
  that fail verification from that round's Krum pool (logs a warning) rather
  than crashing aggregation; returns `(None, {})` if every client's update
  fails to decrypt. `self.latest_parameters`/checkpointing stay plaintext
  internally — encryption only happens at the wire-serialization boundary.
- `fl_server/Dockerfile` — added `COPY common/ ./common/` (previously
  absent entirely; the FL server image had no access to `common/` at all).
- `fl_server/requirements.txt` — added `cryptography>=44.0.2` and
  `pqcrypto==0.3.4` (previously zero crypto deps, per its own "no crypto"
  comment, now removed).
- `tests/test_phase8_pqc_crypto.py` — updated the per-message key-freshness
  assertion (Phase 8's design) into a per-epoch-reuse-then-rotation
  assertion (Phase 8b's design) using the new `force_new_epoch`; the
  underlying behaviour genuinely changed, this wasn't a broken test.
- `tests/test_phase1_fixes.py` — bumped `test_blacklist_ttl_and_refresh`'s
  TTL from 0.05s to 0.35s: `MODE_SECURE`'s FALCON-1024 escalation adds a
  one-time ~50-60ms per-process keypair-generation cost on the first
  secure-mode message, which now exceeds the old TTL before the test's next
  assertion runs — a real, expected, one-time cost, not a logic bug; and
  added `is_sig_pub_blacklisted` to the mocked controller in
  `_make_fake_vehicle` (a mocking-contract update, since `_handle_bsm` now
  calls it — `MagicMock()`'s default truthy return was making every test
  message look blacklisted).
- `tests/test_phase8b_crypto_refinements.py` — **new file**, 50 checks
  across all five areas above (hybrid/epoch/1024-tier/beacon crypto
  correctness, sig_pub blacklist + real beacon publishing, vehicle.py's
  skip-path and identity-threading wiring, `fl_crypto.py` round-trip +
  tamper detection, and `client.py`/`server.py`'s actual FL-channel wiring
  with a real crypto round-trip through stubbed `flwr`/`tensorflow`).

Test results (all real crypto, no mocking of cryptographic operations):
`test_phase8_pqc_crypto.py` 40/40, `test_phase1_fixes.py` 18/18,
`test_phase8b_crypto_refinements.py` 50/50 — **108/108 total**.
`test_phase7_fl_lifecycle.py` was not re-verified this session (requires a
real `tensorflow` install this dev sandbox doesn't have, pre-existing gap
unrelated to Phase 8b — see that file's own docstring on sandboxed-gRPC
limitations).
9. **Phase 9** — Benchmarking harness vs. the three base papers. *(unchanged; re-run after Phases 1 and 3 land — Phase 5's contribution to this is now deferred)*

---

## Part D — Architecture review decisions (2026-08-01)

A full architecture review was run across this build plan plus the runtime
contracts (`common/constants.py`, `common/class_taxonomy.py`,
`vehicle/client.py`, `fl_server/krum.py`, `fl_server/fedprox.py`). It found
that the project had drifted into **two halves that can no longer talk to
each other** — the newly-rebuilt GBT+TCN IDS (Phase 5b) and the existing
FL + Docker runtime. Two critical issues were raised; both are now decided
by the user and specified below.

**Part D is the SPEC. Both phases it defines are now implemented — see
Part F for the changelog, including the measured findings that changed
several of the decisions below.**

### The two findings being resolved

1. **The new IDS could not be federated at all.** The entire FL layer is
   built on Keras weight arrays — `client.py:89,96` (`model.get_weights()`/
   `set_weights()` → `List[np.ndarray]`), `krum.py` (pairwise **L2 distance
   between weight vectors**), `client.py:176` (FedProx
   `(mu/2)·||w − w_global||²` over `model.trainable_variables`). Stage 1 is
   now **LightGBM** — a gradient-boosted tree ensemble has no weight vector,
   so there is nothing to average, nothing for Krum to compute distances
   over, and `||w − w_global||²` is undefined. Left unaddressed this would
   have produced an excellent IDS that cannot participate in the federated
   learning the project is named after. Not previously flagged anywhere in
   this plan.
2. **The runtime and the IDS speak different schemas.** Runtime: 17
   features, **2D** position, sender-only, `WINDOW_SIZE=5`, 20 classes,
   Keras. New IDS: 38 raw columns → 31 numeric + 2 categorical engineered
   features, **3D** position, **sender *and* receiver**, plus
   `distance_to_road_edge`/`driversProfile`, `WINDOW_SIZE=15`, 15 classes,
   LightGBM + PyTorch. Phase 5b listed this as "not yet done, item 3,"
   which understated it — it touches nearly every runtime file.

---

### Decision D1 — Federate **Stage 2 (TCN) only**; Stage 1 (GBT) is a frozen, centrally-trained component

**Chosen** (of the three options presented: A. federate Stage 2 only /
B. replace GBT with an MLP so both stages federate / C. federated GBT).

**The boundary, stated precisely:**

| Component | Trained where | Updated by FL? | Shipped how |
|---|---|---|---|
| Stage 1 — LightGBM binary gate | Centrally, offline (Kaggle notebook) | **No — frozen** | Baked into the Docker image as a read-only versioned artifact |
| Stage 2 — TCN subtype classifier | Initial weights centrally; then **continuously by FL** | **Yes** | Initial weights in image; updated in-place each FL round |

**Rationale:** Krum and FedProx keep operating on a real, genuinely
federated model (the TCN), so the project's Byzantine-robustness
contribution stays intact and demonstrable. Krum is framework-agnostic —
it consumes `List[np.ndarray]` and never touches TensorFlow — so
`fl_server/krum.py` and `fl_server/fedprox.py` should need **no changes at
all**, which is the cheapest of the three options by a wide margin.
Federating only the subtype head is also defensible on its own terms: the
binary benign/malicious gate is a stable, safety-critical component
reasonably certified once and deployed uniformly, whereas attack-subtype
distribution is exactly what varies per-vehicle and per-region and
therefore benefits from local adaptation.

**Accepted costs — document these, do not hide them:**
- The binary gate **cannot adapt locally**. A vehicle encountering a novel
  attack that Stage 1 fails to flag will never surface it to Stage 2, and
  no amount of FL will fix that. Updating Stage 1 requires a retrain +
  image rebuild + redeploy, exactly like any other frozen shared contract.
- **Pseudo-label self-training.** At runtime a vehicle has no ground truth
  — Stage 2's FL training data is labelled by *Stage 2's own predictions*.
  This risks reinforcing its own errors. Mitigations to implement, not to
  assume away: (a) only buffer windows whose softmax confidence exceeds a
  threshold (start ~0.9, tune), (b) log the replay buffer's predicted-class
  distribution every round so collapse/drift is visible rather than silent,
  (c) cap per-class buffer occupancy so one confidently-wrong class cannot
  dominate. This is a genuine open limitation of the design, not a solved
  problem — say so in the report.

**Implementation spec (D1):**

1. **`vehicle/client.py` — port TF/Keras → PyTorch.** The largest single
   piece of this decision.
   - `get_parameters()` → serialize from a **fixed, explicitly-ordered list
     of `state_dict()` keys** (capture the key order once at construction;
     do not rely on dict iteration order matching across clients).
   - `set_parameters()` → `load_state_dict(OrderedDict(zip(saved_keys, tensors)))`.
   - **Known gotcha to test, not assume:** `model_tcn.py` uses
     `nn.utils.parametrizations.weight_norm`, which stores
     `parametrizations.weight.original0`/`original1` entries in the
     `state_dict` rather than a plain `weight`. Confirm these round-trip
     through numpy serialization and reload cleanly before trusting any FL
     round. If they don't, either strip weight_norm from the federated model
     or serialize `model.parameters()` only.
   - `fit()` → PyTorch loop; FedProx proximal term
     `(mu/2) * Σ ||p − p_global||²`. **Iterate `model.parameters()`
     (trainable only) for the proximal term, while parameter *exchange*
     covers the full `state_dict`.** Mixing these two sets up is a classic
     silent FedProx bug — assert the shapes line up.
   - `evaluate()` → PyTorch eval loop over held-out malicious windows.
2. **`fl_server/server.py`** — construct a `TCNClassifier` to source initial
   parameters instead of the Keras model; port the server-side `evaluate`
   function. `NUM_ROUNDS`/client-count config unchanged.
3. **`fl_server/krum.py`, `fl_server/fedprox.py`** — expected **unchanged**.
   Add a test that feeds Krum real TCN parameter lists (with a synthetic
   outlier) and asserts it selects the honest client, to prove the
   framework-agnosticism claim rather than assuming it.
4. **`vehicle/continual_trainer.py`** — port to PyTorch; trains Stage 2 only.
5. **`vehicle/replay_buffer.py`** — now stores **windows**
   (`WINDOW_SIZE × n_features` float32) plus the predicted subtype label,
   not single feature rows. The benign buffer loses its training role
   entirely (Stage 1 never retrains) — keep it only if it's still wanted for
   local metrics, otherwise drop it and say why.
6. **Stage 1 artifact shipping** — `stage1_gbt_<scenario>.joblib`,
   `stage1_feature_cols_<scenario>.json`, and the calibrated threshold from
   `stage1_metrics_<scenario>.json` are copied into the image and loaded
   read-only. Treat as a frozen contract on par with `constants.py`:
   changing it is a rebuild, never a runtime mutation.
7. **Tests** — new `tests/test_phase10_fl_pytorch.py`: state_dict
   round-trip (including the weight_norm entries), FedProx proximal term
   correctness against a hand-computed value, Krum-with-outlier on real TCN
   parameter shapes, and confirmation that no code path can write to the
   Stage 1 artifact.

---

### Decision D2 — Adapt the runtime files to the new IDS

**Chosen:** the runtime changes to match the new IDS, not the reverse.

**Implementation spec (D2), in dependency order:**

1. **`common/class_taxonomy.py` — 20-class VeReMi → 15-class NextGen.**
   - `CLASS_NAMES = ["Benign"] + <the 15 NextGen attack names>`, using the
     dataset's exact strings (`accelerationMultiplication`,
     `constantPositionOffset`, `constantSpeedOffset`, `dataReplay`,
     `dosAttack`, `feignedBraking`, `positionMirroring`,
     `randomPositionOffset`, `randomSpeedOffset`, `reversedHeading`,
     `suddenConstantSpeed`, `suddenStop`, `timeDelayAttack`,
     `trafficCongestionSybil`, `zeroSpeedReport`) — never re-spelled or
     re-cased, since these are joined against the data itself.
   - Add `STAGE2_CLASS_NAMES` = the **14** windowable classes (all of the
     above except `trafficCongestionSybil`), in an order that must match
     `ids_gbt_tcn/artifacts/stage2_classes_*.json` **exactly** — a
     mismatch here silently permutes every Stage 2 prediction. Add a test
     asserting equality against the shipped artifact file.
   - The existing 19-mode `ATTACK_MODE_*` mappings (Phase 3) become dead
     once the generators change — delete rather than leave them to rot.
2. **`common/message_schema.py`** — new BSM matching the NextGen wire
   format: `rcvTime`/`sendTime` (ns), `sender_id`, `sender_alias`,
   `messageID`, and nested sender/receiver blocks each carrying 3D
   `pos`/`pos_noise`, scalar `spd`/`spd_noise`/`acl`/`acl_noise`/
   `hed`/`hed_noise` and `driversProfile`, with `distance_to_road_edge`
   on the sender side only.
3. **`common/constants.py`** — `FEATURE_COLS` is replaced by the engineered
   feature list (31 numeric + 2 categorical) currently defined in
   `ids_gbt_tcn/feature_engineering.py`; `WINDOW_SIZE` 5 → **15**; add
   `STRIDE=5`, `ROLLING_WINDOW=5`. **These must be defined once and shared
   with the training code**, not copy-pasted — this is precisely the drift
   risk Phase 6 built `tests/test_phase6_constants.py` to catch; extend
   that test to cover the new names and the training-side module.
4. **`vehicle/ids_inference.py` — the hardest piece: online feature
   engineering.** `ids_gbt_tcn/feature_engineering.py` is batch/`groupby`;
   the runtime sees one message at a time and needs a streaming equivalent
   holding per-`sender_id` state (previous pos/spd/acl/hed/rcvTime, plus a
   deque of the last `ROLLING_WINDOW` values) to produce `dt_sender`, the
   three consistency-error features, the rolling mean/std features, and the
   row-level `relative_*` features.
   - **A batch/online parity test is mandatory** (`tests/test_phase10_feature_parity.py`):
     replay a real NextGen vehicle file message-by-message through the online
     engine and assert the emitted feature vectors match
     `add_features()` on the same data within float tolerance. Without this,
     the runtime silently feeds the model different features than it was
     trained on — by far the most likely cause of a
     "works in the notebook, fails in Docker" failure, and one that
     degrades accuracy quietly instead of crashing.
   - **Cold start, defined explicitly:** a sender's first message has no
     history, so `dt_sender`/consistency/rolling features are `NaN`.
     LightGBM handles `NaN` natively in split-finding (Stage 1 does no
     imputation — confirmed), so Stage 1 is valid from message 1. Stage 2
     needs 15 messages; until then the vehicle reports the Stage 1 verdict
     with subtype `"unknown"` rather than guessing.
   - **Cascade at inference:** Stage 1 on every message; Stage 2 only when
     Stage 1 flags malicious **and** ≥15 messages are buffered for that
     sender. Note this means `trafficCongestionSybil` (one-shot phantom
     identities, mean group size 1.002) is detectable by Stage 1 but never
     nameable by Stage 2 — the already-documented structural limitation.
   - **Dependency swap:** the vehicle image needs `torch` + `lightgbm` and
     no longer needs `tensorflow` once `client.py` is ported (D1). Update
     `vehicle/requirements.txt` and `Dockerfile`; dropping TF should
     substantially shrink the image.
5. **`vehicle/vehicle.py`** — maintain the per-sender rolling window, drive
   the cascade, and keep gating crypto escalation on the Stage 1 verdict
   (but see the open item on Stage 1 precision below — this path is where
   that cost lands).
6. **Generators — replay real NextGen data instead of rewriting them to
   synthesize the new schema.** `attacker/generator.py` and
   `vehicle/generator.py` currently emit the old 17-feature 2D schema. The
   alternative to replay is re-implementing all 15 NextGen attacks against
   `attack classification info.md`'s exact parameter ranges — effectively
   rebuilding the dataset authors' simulator, for data that would still be
   synthetic. Replay (each container reads its assigned `veh_*.json` and
   publishes to Redis at simulated cadence) removes that work entirely,
   makes the live Docker demo run on **real peer-reviewed attack traffic**,
   and closes off the "your synthetic generator's distributions were the
   real problem" doubt that already cost this project one dataset
   migration. Keep the synthetic path **only** for FL poisoning
   (`attacker/fl_poisoning.py`), which manipulates weights and is unaffected
   by BSM schema. *(This is the review's recommendation carried into the
   spec under the user's "adapt the other files" decision; it is the one
   sub-choice here that is reversible without rework if live synthesis is
   later preferred.)*
7. **`docker-compose.yml` / `Dockerfile`** — dependency swap per (4), mount
   or bake the replay data slice per (6), refresh the stale attack-type
   comments to the NextGen taxonomy.

---

### New phases

- **Phase 10 — Runtime re-integration (D2).** Items 1-7 above. Sequence
  strictly: taxonomy/schema/constants first (1-3), then
  `ids_inference.py` + parity test (4), then `vehicle.py` (5), then
  generators/compose (6-7). Nothing downstream is meaningful until the
  parity test passes.
- **Phase 11 — FL Stage-2 federation (D1).** Items 1-7 above. Depends on
  Phase 10 items 1-4 (the replay buffer cannot store windows until the
  window/feature contract exists).

Both land **before** Phase 9 (benchmarking) — the benchmark measures the
integrated system, so it is meaningless until D1 and D2 are done.

---

### Pre-Kaggle notebook audit + full-dataset validation — 2026-08-02

The full ~15GB flattened dataset was delivered (`project/dataset/flat/`:
`highway_2` 0.10GB, `urban_2` 1.53GB, `highway_7` 5.71GB, `urban_7` 7.61GB
= **14.96GB**). Before committing `ids_training_gbt_tcn.ipynb` to Kaggle, it
was audited for correctness and scale. **The notebook as previously written
could not have completed the run.**

**Blocking defect — out of memory.** Measured parquet→pandas expansion is
**11x** (`highway_2`: 112MB on disk → 1.23GB in RAM). The notebook called
`pd.read_parquet(DATA_ROOT)` on the whole tree, so 14.96GB would have needed
**~164GB RAM** against Kaggle's ~30GB. Worse, it did this **four separate
times** — cell 9, Stage 1's `train()`, Stage 2's `train()`, and
`evaluate()` each re-read from disk and re-ran feature engineering, so cell
9's work was discarded entirely. Rewritten as a **single-pass,
memory-bounded** loop over one `(scenario, split, subset)` chunk at a time,
retaining only bounded samples. This is exact, not an approximation:
`(subset, sender_id)` is the grouping key for every history/window feature
and subsets are independent simulation replays, so per-subset chunking
yields identical results.

**Verified against the real full-scale data**, not extrapolated — the
notebook's own prep cells were run against `urban_7` (largest scenario):
- **106,487,861 rows** processed (81.2M Test / 22.3M Train / 2.9M Validation)
- **peak RSS 3.5GB** (vs ~75GB for a naive load of that scenario alone)
- 3,565s (59.4 min), at only 38% CPU — **I/O-bound**, and the local disk is
  a OneDrive-synced folder, so Kaggle's local SSD should be faster
- extrapolates to **~2h prep** for all four scenarios; with Stage 1
  (~15 min) and Stage 2 (GPU) the whole notebook fits Kaggle's 12h limit
  with wide margin

**Other real defects found and fixed:**
- `build_windows` called `dedup.iloc[e-1]` **once per window** — a pandas
  row construction per window, which dominated runtime and would have cost
  hours at full scale. Vectorized to a single fancy-index gather:
  **byte-identical output** (same 50,468 windows, same label counts on
  `highway_2`), **6x faster** (11.9s → 1.95s), and categoricals moved to
  `int8` (8x smaller window arrays).
- **`train()` name collision.** Stage 1 and Stage 2 both defined `train()`;
  the second silently overwrote the first, so re-running the Stage 1 cell
  after Stage 2 would have trained the wrong model. Renamed
  `train_stage1`/`train_stage2`.
- **`make_plots` had `SCENARIO = "highway_2"` hardcoded** — a guaranteed
  `FileNotFoundError` on any other dataset, firing *after* all training
  completed. Artifact naming is now derived from the discovered scenarios.
- **Unbatched Stage 2 inference** built one tensor over every Test window —
  a GPU OOM at scale. Now batched.
- **`subsample=0.8` with no `subsample_freq`** — LightGBM silently ignores
  `subsample` without it, so bagging was never active.
- **Subset discovery materialized an entire column** (`to_table(columns=
  ["subset"])`) — tens of millions of strings pulled into memory just to
  learn ~16 names; it hung a local sizing script, which is how it was
  caught. Now streams record batches.
- Config-cell reduced to **one** edit point (`KAGGLE_DATASET_SLUG`);
  scenario/split discovery is a recursive search so any upload nesting works.
- Added per-chunk RSS/elapsed logging so a long Kaggle run is observable
  rather than failing silently.

**Stage 1 operating point — the largest accuracy win, and a corrected
assumption.** Raising Stage 1 capacity (255 leaves, lr 0.03) did **not**
help: Test AUC was flat (0.9210 → 0.9231) while Test F1 *fell* in a full
run (0.6858 → 0.6455). The Train→Test gap is **geographic distribution
shift, not underfitting**, so extra capacity only fits Train's specific
geography harder. Two configs with *higher* Validation F1 (0.9121/0.9127)
scored much *worse* on Test (0.5971/0.5939) — **Validation F1 is actively
misleading for this decision.** The real culprit was the threshold rule:
max-F1 sits on a flat region and is unstable, swinging Test precision
0.45–0.58 between otherwise identical runs. Measured comparison of seven
selection rules on real data:

| rule | mean Test F1 | Test precision |
|---|---|---|
| **target recall 0.80** | **0.7892** | **0.78–0.84** |
| plateau97 | 0.7003 | 0.57–0.62 |
| max-F1 (was in use) | 0.6889 | 0.57–0.58 |
| prevalence-matched | 0.5565 | 0.39–0.41 |
| target recall 0.90 | 0.5253 | 0.34–0.40 |

Adopted **threshold at 80% Validation recall** (`STAGE1_TARGET_RECALL`):
Test F1 0.686 → **0.784** (+0.095, ~14% relative), precision 0.573 →
**0.781**. This also directly addresses open item 1 below — false-alarm
rate drops 43% → 22%, and each false positive escalates a vehicle's crypto
mode. Stage 1 `n_estimators` bounded to 1500 (measured `best_iteration`
~1234) so early stopping decides while worst-case runtime stays capped.

Stage 2 capacity was raised (channels 64→96, head 96→128, batch 128→256)
and **did** help: Test accuracy 0.6960 → 0.7014, macro F1 0.6224 → 0.6490,
still **0 of 14 classes at zero F1**.

**Final validated end-to-end run** (`dataset/flat/highway_2`, zero errors,
whole notebook top to bottom with every fix in place) — best figures
recorded for this architecture so far:

| | original | interim (max-F1) | **final (recall-80)** |
|---|---|---|---|
| Stage 1 Test F1 | 0.6858 | 0.6455 | **0.7824** |
| Stage 1 Test precision | 0.5729 | 0.5110 | **0.7950** |
| Stage 1 Test accuracy | 0.8409 | 0.8057 | **0.9135** |
| Stage 2 Test acc / macro F1 | 0.6960 / 0.6224 | 0.7014 / 0.6490 | **0.7014 / 0.6490** |
| Combined Test accuracy | 0.8066 | 0.7703 | **0.8917** |
| Combined Test macro F1 | 0.4931 | 0.5080 | **0.5748** |
| Combined Test weighted F1 | 0.8422 | 0.8202 | **0.8956** |
| classes at exactly 0.000 F1 | — | 0/14 | **0/14** |

**Honest caveat on the weakest classes:** the higher-precision operating
point costs recall on the subtlest attacks. End-to-end,
`timeDelayAttack` scores F1 0.004, `constantSpeedOffset` 0.101,
`positionMirroring` 0.118, `suddenConstantSpeed` 0.150. Stage 2 handles
`timeDelayAttack` acceptably *in isolation* (F1 0.337) — it collapses in
the cascade because Stage 1 rarely flags those messages, so they never
reach Stage 2. This is the compounding cost of chaining two imperfect
stages (open item 1 below: a soft cascade passing Stage 1's probability
into Stage 2 would make gate errors recoverable rather than terminal), and
it should be reported, not averaged away.

**Scenario asymmetry worth knowing when reading per-class results:** window
yield is far lower in urban than highway — `urban_7`'s 22.3M Train rows
produced only 139,854 windows (0.63%) versus `highway_2`'s 7.7%. Urban
traffic has many short-lived senders that never reach the 15-message
window. Stage 2's training data therefore skews toward the highway
scenarios despite urban being the larger download. Not a defect — it
follows from the windowing requirement — but it shapes the results.

### First full-dataset Kaggle run + follow-up tuning — 2026-08-02

**The full four-scenario run completed on Kaggle in 65 minutes** (T4 GPU),
processing all **208,500,241** messages. Results were a large improvement
over the `highway_2`-only validation:

| | highway_2 only | **all 4 scenarios** |
|---|---|---|
| Stage 1 Test F1 / precision | 0.782 / 0.795 | **0.826 / 0.969** |
| Stage 2 Test acc / macro F1 | 0.701 / 0.649 | **0.922 / 0.894** |
| Combined Test acc / macro F1 | 0.892 / 0.575 | **0.962 / 0.785** |
| classes at exactly 0.000 F1 | 0/14 | **0/14** |

**Audit of that run surfaced four issues:**

1. **Stage 1 was truncated, not converged.** `best_iteration=1492` against
   an `n_estimators=1500` ceiling with `early_stopping=100` — if it had
   converged, best would be <=1400. It ran out of trees while still
   improving. This was the single measured limitation.
2. **`timeDelayAttack` scores F1 0.000 end-to-end** (and
   `positionMirroring` 0.131). Not a Stage 2 weakness — Stage 2 classifies
   both fine in isolation (0/14 at zero). Stage 1's Test recall fell to
   **0.720** against the 0.80 target, and the lost recall landed almost
   entirely on these two classes, so they never reach Stage 2.
3. **Only 6.4% of messages were retained for Stage 1** (13,249,647 of
   208,500,241) — the `STAGE1_ROWS_PER_CHUNK=80_000` cap binding. All 208M
   were read and feature-engineered; only the sample was kept.
4. **Peak RSS 25.2 GB** against Kaggle's ~30 GB — far tighter than the
   ~10-12 GB previously extrapolated in this document. That estimate was
   wrong by more than 2x and is corrected here.

**On whether 6.4% is enough — the evidence says sampling is not the
binding constraint:**
- Stage 2 was *not* sampled at all: its caps never bound. Its 99,804
  training windows are limited by structure (a window needs >=15 messages
  from one sender, and `STRIDE=5` took every 5th position), not volume.
- Stage 1's Train->Validation gap is small (F1 0.898 vs 0.874) — same
  geography, low variance. A data-starved model shows a large train/val
  gap; this one does not.
- Stage 1's Train->Test gap (0.898 -> 0.826) is **geographic distribution
  shift**, and more Train data cannot fix a shift gap — it fits the
  training geography harder, which is the wrong direction. Already
  demonstrated once: raising capacity improved Train and worsened Test.
- Evaluating on all 141M Test rows instead of 4.6M would change nothing —
  sampling error on F1 at n=4.6M is ~+/-0.0002.
- **Conclusion: more RAM is not the fix.** Using all data for Stage 1 would
  need ~100 GB+ and ~8.5h for a predicted gain of ~0.00X, versus config
  changes costing ~2h that address the measured limitations.

**Known evaluation bias, to state in the report:** because the row cap is
*per chunk*, small scenarios are heavily over-weighted — `highway_2` is
0.54% of real Test messages but ~16.6% of the evaluation sample (~31x
over-represented), while `urban_7` is ~2x under-represented. The reported
Test metrics are therefore **scenario-balanced**, not message-weighted.
That is arguably the more informative view across conditions, but it must
be labelled as such rather than presented as performance on the dataset.

**Four changes applied 2026-08-02** (plus one supporting change):

| # | change | rationale |
|---|---|---|
| 1 | `n_estimators` 1500 -> **5000** | the measured truncation (finding 1) |
| 2 | `STAGE1_TARGET_RECALL` 0.80 -> **0.85** | buy back recall for finding 2; precision 0.969 has room |
| 3 | `STRIDE` 5 -> **2** | ~2.5x Stage 2 windows from the same messages; the only lever that matters for finding 3 |
| 4 | GBT saved as **both** `.joblib` and native `.txt` | `.joblib` is a pickle, brittle across library versions — a poor fit for the frozen read-only deployment artifact Decision D1 specifies. `.txt` is version-stable and portable. |
| + | Stage 1 numerics stored as **float32** | offsets change 3's memory cost against the tight 25.2 GB peak. Lossless in effect: all arithmetic still happens in float64 inside `add_features`, only storage narrows, and LightGBM bins every feature into <=255 buckets so the rounding (~1.6 cm on positions, ~160x finer than a bin) cannot move a split. Verified no raw nanosecond timestamps are features — `rcvTime_ns` at 7.4e12 would have float32 spacing of ~0.5 ms and *would* have been destructive; only the derived `dt_sender` (~1.0 s) is used. |

**Validation of these changes — and an honest limitation.** The dev laptop
has only **7.6 GB RAM**, and a full `highway_2` run with the new settings
died with `MemoryError` at 4.82 GB peak. **This machine can no longer
validate these settings at full scale**; it is a local hardware limit, not
a notebook defect (the same notebook completed the entire 15 GB dataset on
Kaggle at 25.2 GB). Verification was therefore done via a reduced-scale
smoke test exercising the changed code paths:
- zero errors end to end
- `STRIDE=2` confirmed ~2x malicious windows (Validation 3,350 -> 7,712;
  Test 8,198 -> 16,345)
- recall target confirmed hit exactly (`R=0.8500` on Validation), and Test
  recall rose **0.7703 -> 0.8272** as intended
- **both artifacts written, and the `.txt` verified bit-identical to the
  `.joblib`**: max |diff| = 0.0 across 20,000 rows, same tree count (294),
  identical threshold decisions. Shipping an unverified deployment artifact
  would be worse than shipping none.

**Revised Kaggle runtime estimate: ~2.9 h** (was 65 min). Stage 1
dominates, and prediction cost — not just training — scales with tree
count: in the 1500-tree run, training took 1,209 s but *prediction across
the three splits took 1,418 s*. Tripling the trees roughly triples both.
Still far inside the 12 h limit. If early stopping triggers below 5000,
`predict_proba` automatically uses only `best_iteration_` trees and the
cost scales down with it. **Watch `best_iteration` on the next run: if it
again lands near the ceiling, Stage 1 is still truncated and the answer is
no longer "more trees" but a different capacity change.**

### First full-dataset Kaggle run, follow-up tuning, and cleanup — 2026-08-02

**The full four-scenario run completed on Kaggle in 65 minutes** (T4 GPU),
processing all **208,500,241** messages:

| | highway_2 only | **all 4 scenarios** |
|---|---|---|
| Stage 1 Test F1 / precision | 0.782 / 0.795 | **0.826 / 0.969** |
| Stage 2 Test acc / macro F1 | 0.701 / 0.649 | **0.922 / 0.894** |
| Combined Test acc / macro F1 | 0.892 / 0.575 | **0.962 / 0.785** |
| classes at exactly 0.000 F1 | 0/14 | **0/14** |

**Four findings from auditing that run:**

1. **Stage 1 was truncated, not converged.** `best_iteration=1492` against
   an `n_estimators=1500` ceiling with `early_stopping=100` — had it
   converged, best would be ≤1400. It ran out of trees while still
   improving. The single measured limitation of the run.
2. **`timeDelayAttack` scores F1 0.000 end-to-end** (`positionMirroring`
   0.131). Not a Stage 2 weakness — Stage 2 classifies both fine in
   isolation (0/14 at zero). Stage 1's Test recall fell to **0.720** against
   its 0.80 target, and the lost recall landed almost entirely on these two,
   so they never reach Stage 2.
3. **Only 6.4% of messages were retained for Stage 1** (13,249,647 of
   208,500,241) — the `STAGE1_ROWS_PER_CHUNK=80_000` cap binding. All 208M
   were read and feature-engineered; only the sample was kept.
4. **Peak RSS 25.2 GB** against Kaggle's ~30 GB — far tighter than the
   ~10-12 GB extrapolated earlier in this document. That estimate was wrong
   by more than 2x; corrected here.

**Is 6.4% enough? The evidence says sampling is not the binding constraint:**
- Stage 2 was not sampled at all — its caps never bound. Its 99,804 training
  windows are limited by structure (≥15 messages per sender, `STRIDE=5`
  taking every 5th position), not volume.
- Stage 1's Train→Validation gap is small (F1 0.898 vs 0.874) — same
  geography, low variance. A data-starved model shows a large train/val gap.
- Stage 1's Train→Test gap (0.898 → 0.826) is **geographic distribution
  shift**, which more Train data cannot fix — it fits the training geography
  harder, the wrong direction. Already demonstrated once: raising capacity
  improved Train and worsened Test.
- Evaluating on all 141M Test rows instead of 4.6M would change nothing —
  sampling error on F1 at n=4.6M is ~±0.0002.
- **More RAM is therefore not the fix.** All-data Stage 1 would need
  ~100 GB+ and ~8.5h for a predicted gain of ~0.00X, versus config changes
  costing ~2h that address the measured limitations.

**Evaluation bias to state in the report:** because the row cap is *per
chunk*, small scenarios are heavily over-weighted — `highway_2` is 0.54% of
real Test messages but ~16.6% of the evaluation sample (~31x
over-represented); `urban_7` is ~2x under-represented. Reported Test metrics
are **scenario-balanced, not message-weighted**. Arguably the more
informative view across conditions, but it must be labelled as such.

**Changes applied (four requested, plus one supporting):**

| # | change | rationale |
|---|---|---|
| 1 | `n_estimators` 1500 → **5000** | the measured truncation (finding 1) |
| 2 | `STAGE1_TARGET_RECALL` 0.80 → **0.85** | buy back recall for finding 2; precision 0.969 had room |
| 3 | `STRIDE` 5 → **2** | ~2.5x Stage 2 windows from the same messages — the only lever on finding 3 that matters |
| 4 | GBT saved as **both** `.joblib` and native `.txt` | `.joblib` is a pickle, brittle across library versions — a poor fit for the frozen read-only deployment artifact Decision D1 specifies. `.txt` is version-stable and portable. |
| + | Stage 1 numerics stored as **float32** | offsets change 3's memory cost against the tight 25.2 GB peak. Lossless in effect: all arithmetic still happens in float64 inside `add_features`, only storage narrows, and LightGBM bins every feature into ≤255 buckets so the rounding (~1.6 cm on positions, ~160x finer than a bin) cannot move a split. Verified no raw nanosecond timestamps are features — `rcvTime_ns` at 7.4e12 has float32 spacing of ~0.5 ms and *would* have been destructive; only the derived `dt_sender` (~1.0 s) is used. |

**Validation — and a hard limitation.** The dev laptop has only **7.6 GB
RAM**; a full `highway_2` run with the new settings died with `MemoryError`
at 4.82 GB peak. **This machine can no longer validate the notebook at full
scale** — a local hardware limit, not a notebook defect (the same notebook
processed the entire 15 GB dataset on Kaggle at 25.2 GB). Verification was
therefore a reduced-scale smoke test of the changed code paths:
- zero errors end to end
- `STRIDE=2` confirmed ~2x malicious windows (Test 8,198 → 16,345)
- recall target hit exactly (`R=0.8500`); Test recall **0.7703 → 0.8272**
- **both artifacts written, and `.txt` verified bit-identical to `.joblib`**:
  max |Δ| = 0.0 across 20,000 rows, same tree count, identical threshold
  decisions. Shipping an unverified deployment artifact would be worse than
  shipping none.

**Second Kaggle run (with all changes) — the truncation is resolved:**
`best iteration: 3589` against the 5000 ceiling with `early_stopping=100`
(3589 + 100 < 5000), so Stage 1 **genuinely early-stopped and converged**
this time. Recall target hit exactly (val P=0.9528 R=0.8500); Train F1
0.8983 → **0.9417**, Train AUC 0.9934 → **0.9979**. Stage 1 row counts
identical to the previous run, confirming the float32 cast disturbed
nothing. Eval windows 659,270 → 828,571 (+26%, not 2.5x — the
`EVAL_WINDOWS_PER_CHUNK` cap now binds on most chunks; stride 2 benefits
Stage 2's *training* windows, which were never cap-limited).

*Caveat on "converged":* early stopping is driven by **Validation** AUC, and
Validation shares geography with Train. So convergence is with respect to
same-geography performance — not a guarantee that Test F1 peaked at 3589.

**Runtime:** prediction cost scales with tree count too, not just training —
in the 1500-tree run, training took 1,209 s but prediction across the three
splits took 1,428 s. At 3589 trees the full run lands around **~2 h**, well
inside Kaggle's 12 h.

### Second-run audit, reverts, and the soft cascade — 2026-08-02

Auditing the second Kaggle run (5000 trees / recall 0.85 / stride 2) showed
it was **net worse** than the first, and two of the three tuning changes were
reverted on evidence:

| | run 1 (1500/0.80/s5) | run 2 (5000/0.85/s2) |
|---|---|---|
| Stage 1 Test P / R / F1 | 0.969 / 0.720 / **0.826** | 0.809 / 0.794 / 0.801 |
| Combined accuracy | **0.9621** | 0.9407 |
| Combined macro F1 | **0.7853** | 0.7626 |
| `suddenStop` F1 | **0.928** | 0.552 |
| `constantPositionOffset` F1 | **0.823** | 0.650 |

- **`STAGE1_TARGET_RECALL` 0.85 → reverted to 0.80.** It bought +7.4 pts
  recall for −16 pts precision — a net loss that wrecked two previously
  strong classes, and it did *not* fix the classes it targeted
  (`timeDelayAttack` 0.000 → 0.007). The earlier reasoning that "precision
  0.969 has room to spend" was wrong.
- **`STRIDE` 2 → reverted to 5.** 2.3x more windows (99,804 → 226,715) gave
  *no* Stage 2 gain (macro F1 0.8937 → 0.8896). Overlapping windows are
  highly correlated; stride cannot manufacture new trajectories.
- **`n_estimators` 5000 kept** — genuinely converged (`best_iteration=3589`
  with early stopping, versus 1492/1500 truncated before).

**`timeDelayAttack` is not solvable with the current feature set — measured,
not asserted.** A dedicated window-level classifier scores **AUC 0.5237**
against Benign (0.50 = coin flip), best F1 0.000. Its 0.62 inside Stage 2's
malicious-only task is *identification by elimination* ("malicious but no
position/speed/heading anomaly"), which evaporates once Benign is a
candidate. This matches the physics: the attack shifts `rcvTime` and
`sendTime` together (verified — propagation delay is statistically identical
to Benign, 0.001434 s vs 0.001448 s), so the reported trajectory is perfectly
self-consistent and every feature we have measures self-consistency.
At 1.19% prevalence, a zero-skill classifier already scores F1 ≈ 0.024, so
the realistic ceiling is **F1 ~0.03-0.06** — confirmed by the soft-cascade
run reaching 0.016-0.044 with precision ~0.02, i.e. guessing, not detecting.
**Reaching the 0.50 target requires relational/cross-vehicle features**, the
same structural gap as `trafficCongestionSybil`. By contrast
`positionMirroring` measured AUC **0.8937** (ceiling ~0.49) and `suddenStop`
AUC **0.9999** — both genuinely detectable.

**Soft cascade implemented** (open item 1 from the architecture review).
Stage 2 is now **15-way over all windows** (Benign + 14 subtypes) taking
Stage 1's P(malicious) as an extra constant input channel, replacing the hard
gate. Rationale: the gate was destroying recoverable signal —
`positionMirroring` scored F1 0.61 in isolation but 0.19 end-to-end, and the
gap between Stage 2 isolated (macro F1 0.8896) and combined (0.7626) was
0.127, entirely gating loss.

**A real bug caught while testing it:** the first soft-cascade run collapsed
Benign recall to **0.237** (accuracy 0.36). Raw inverse-frequency class
weighting gave Benign an ~80x smaller weight than the rarest attack once
Benign became ~75% of windows, so the model predicted attacks almost
everywhere. Switched to **sqrt inverse-frequency** (~9x ratio): Benign recall
recovered to 0.910, accuracy to 0.880, with no class at zero F1.

*Validation caveat:* the 7.6 GB dev laptop can only run reduced-scale smoke
tests, so soft-cascade numbers above are from a deliberately weak
configuration (12k rows/chunk, 300 trees, 12 epochs, `highway_2` only) and
are **not comparable to full-run figures** — absolute values are depressed
throughout. They establish that the change runs correctly and does not
collapse; the full Kaggle run is what settles whether it beats the hard
gate's 0.9621 / 0.7853.

### Relational features + the window-split decision — 2026-08-02

The user gated a proposed sender/receiver window split on two conditions:
Sybil must become visible, **and** `timeDelayAttack` must exceed 15%.
Measured on real `highway_2`, row level, relational features only:

| target | AUC vs Benign | best F1 | gate |
|---|---|---|---|
| `trafficCongestionSybil` | **0.9999** | **0.9872** | ✅ pass |
| `timeDelayAttack` | 0.4717 | 0.027 | ❌ fail |
| `positionMirroring` | 0.4751 | 0.032 | ❌ fail |

**The split was NOT done** — the gate failed on timeDelay. Critically, it
also proved unnecessary: the relational features are *row-level* (per
receiver, per second), so they drop straight into Stage 1, which already
works row-level. The entire measured Sybil benefit is obtained with **no
architectural change**, no loss of long sequences, and no risk to the 12
classes already working.

**Six relational features added** to `feature_engineering.py`: `nbr_n`,
`oneshot_frac`, `along_track`, `cross_track`, `spd_vs_nbr`, `hed_vs_nbr`.
`oneshot_frac` is near-definitional for Sybil — median **1.0** vs **0.0**
for Benign — matching the documented attack (4-6 phantoms clustered within
±2-3 m lateral / ±5-6 m longitudinal, each broadcasting once).

**CORRECTION to an earlier claim in this document.** Previous sections said
`trafficCongestionSybil` "needs a relational/graph model". **That was wrong
and undersold the system.** It conflated *detection* with *sub-classification*:
- Detection: Stage 1 scores **F1 0.8845 without** relational features and
  **100.0% recall with** them. It was never undetectable.
- Sub-classification: Stage 2 genuinely cannot name it, because every
  phantom sends 1-2 messages (measured: 16,782 senders, max 2) so no window
  can exist. That limitation stands.

**`timeDelayAttack` is unobservable by construction — now explained, not
just measured.** The dataset documentation specifies
*"timeDelay 2-4 seconds — Delay added to sendTime **and** rcvTime"*. Both
clocks shift together, so nothing at the receiver changes. Four independent
hypotheses were tested and all failed: propagation gap (AUC ~0.50), inter-
clock skew (0.4891), window content (0.5237), neighbour lag (0.4717). A
*real* time-delay attack would show `rcvTime - sendTime` growing, since a
receiver's clock is not attacker-controllable; modelling it as shifting both
removes the only observable. At 1.19% prevalence a zero-skill classifier
already scores F1 ~0.024, so the ~0.02-0.04 observed is noise, not signal.
**Report this as a dataset-implementation limitation, not a model failure.**

**`positionMirroring` needs no new features.** The documented mechanism
(offset = distance-to-road-edge x 2) is already captured: `dre` median is
**6.02** for mirrored vs **2.74** for Benign, which is why
`sender_distance_to_road_edge` is the **#1 Stage 1 feature by importance**.
Purpose-built doc-derived features scored *worse* (AUC 0.641) than the
existing content features (0.894). Its low end-to-end score was gating loss
(0.61 isolated vs 0.19 combined), which the soft cascade addresses.

**Stage 1 per-class detection table added to the notebook.** This is the
only place `trafficCongestionSybil` can be reported at all — it is the
largest attack class yet produces zero windows, so it never appeared in any
window-based table. Its omission had been silently understating the system
in both Kaggle runs. Smoke-scale output:

```
trafficCongestionSybil  100.0%     dataReplay              75.2%
zeroSpeedReport         100.0%     constantPositionOffset  67.1%
suddenStop               99.9%     constantSpeedOffset     63.0%
dosAttack                99.5%     positionMirroring       20.0%
randomPositionOffset     99.2%     timeDelayAttack          1.3%
reversedHeading          98.2%     ------------------------------
randomSpeedOffset        93.6%     Benign false-alarm       2.4%
```

Defensible framing for the report: **13 of 15 attacks are detected at
63-100%** with a 2.4% false-alarm rate; `positionMirroring` is detected
weakly but recoverable via the soft cascade; `timeDelayAttack` is
undetectable by construction, with four documented refutations.

### DECISION: reverted to `gbt-tcn_v1.ipynb` — 2026-08-03

**User decision, and the measurements support it.** Every iteration after v1
made the end-to-end result worse. Reverting to the v1 configuration:
`STAGE1_TARGET_RECALL=0.80`, `STRIDE=5`, `n_estimators=5000`, **hard gate**,
14-way malicious-only Stage 2, **no** relational features, **no** soft
cascade.

**The regression across runs, measured on the full four-scenario Test split:**

| | run 1 (hard gate) | run 2 (recall .85 / stride 2) | run 3 (relational + soft cascade) |
|---|---|---|---|
| Combined accuracy | **0.9621** | 0.9407 | 0.8521 |
| Combined macro F1 | **0.7853** | 0.7626 | 0.7471 |
| Combined weighted F1 | **0.9513** | 0.9382 | 0.8667 |
| peak RSS | 25.2 GB | 24.2 GB | **31.1 GB** (over Kaggle's ~30 GB) |

Run 3's per-class damage, all precision collapse from over-predicting
attacks once the gate was removed: `constantPositionOffset` 0.823 → 0.465
(P=0.315), `suddenStop` 0.928 → 0.740, `feignedBraking` 0.881 → 0.703,
`Benign` 0.979 → 0.900.

**What was attempted for `trafficCongestionSybil` in Stage 2, and why all of
it failed.** Every approach was blocked by the same measured fact: phantom
identities send **1-2 messages each** (16,782 senders, max 2), so no window
of any length can be built for them. Tried and rejected:
- smaller `WINDOW_SIZE` — even `WINDOW_SIZE=2` yields ~13 windows total
- padding/masking short sequences — a 1-message "sequence" contains nothing
  Stage 1 does not already see
- relational features — these DID work spectacularly at **row level**
  (AUC 0.9999, F1 0.9872; Stage 1 detection 99.7%), but row-level detection
  cannot put the class into a **window-based** Stage 2 output, which is why
  **the class still never appears on the Stage 2 / combined plots**
- sender/receiver window split — gated by the user on `timeDelayAttack`
  exceeding 15%; measured 0.027, so the gate failed and the split was never
  done

**Conclusion recorded as final:** `trafficCongestionSybil` cannot be
sub-classified by any window-based Stage 2. It is detectable (Stage 1) but
not nameable. Stop attempting it.

**`timeDelayAttack` got worse, not better** (F1 0.007 → 0.002 across runs).
Four independent hypotheses were tested and all refuted — propagation gap
(AUC ~0.50), inter-clock skew (0.4891), window content (0.5237), neighbour
lag (0.4717). The dataset documentation explains why: *"timeDelay 2-4
seconds — Delay added to sendTime **and** rcvTime"*. Both clocks shift
together, leaving nothing observable at the receiver. At 1.19% prevalence a
zero-skill classifier already scores F1 ~0.024, so everything observed was
noise. **Report as a dataset-implementation limitation. Stop attempting it.**

**Worth re-adding to v1 later — orthogonal to the regression, no metric
impact:** the dual `.joblib` + native `.txt` GBT save (verified
bit-identical, max |Δ| = 0.0 over 20,000 rows). Decision D1 designates the
Stage 1 model as a frozen read-only deployment artifact, and a pickle is
brittle across library versions. This was not implicated in any of the
metric regressions.

**⚠ `build_notebook.py` currently generates the run-3 configuration.**
Regenerating would overwrite the v1 notebook with the worse config. Either
align it to v1 or treat `gbt-tcn_v1.ipynb` as the authoritative artifact and
stop using the generator.

### Repository cleanup — 2026-08-02

- Removed all six `__pycache__` directories.
- Removed four **dead modules** from `ids_gbt_tcn/`: `train_stage1_gbt.py`,
  `train_stage2_tcn.py`, `evaluate_pipeline.py`, `make_plots.py`. Verified
  first that `build_notebook.py` inlines only `feature_engineering.py`,
  `windowing.py` and `model_tcn.py` — the other four were superseded when
  the notebook's orchestration moved into `build_notebook.py`, and leaving
  duplicated-but-diverging logic invited editing the wrong copy.
- Emptied `ids_gbt_tcn/artifacts/` of model files. They were `highway_2`-only
  outputs from several *different* local runs (two naming conventions, mixed
  tree counts) and were superseded by the Kaggle run; keeping them risked
  stale `highway_2` numbers being read as the project's results. The README
  there now documents what to download from Kaggle instead.
- Confirmed the notebook still regenerates and passes all checks afterwards.

**Deliberately kept** (each verified still referenced):
- `model/` (`best_ids_model.keras`, `feature_scaler.pkl`, `label_encoder.pkl`)
  — still loaded by `vehicle/ids_inference.py`, `vehicle/vehicle.py` and
  `fl_server/server.py`. Deleting these breaks the Docker runtime until
  Phase 10 lands.
- `common/feature_stats.json`, `common/attack_feature_stats.json` — still
  read by `attacker/generator.py` / `vehicle/generator.py`.
- `ids_training_v2.ipynb` — historical record of the superseded
  CNN+GRU+Attention model, referenced throughout this document.
- `gbt-tcn.log` — the real Kaggle training log the Phase-5b findings are
  drawn from.

### Raised in the same review, **not** decided — still open

These were surfaced alongside D1/D2 and deliberately left undecided; they
are recorded so they are not lost:

1. **Stage 1's Test precision (0.573) is now the system bottleneck, and it
   drives crypto escalation.** Combined-pipeline macro F1 (0.493) is well
   below isolated Stage 2 (0.622) purely from gating errors compounding —
   `timeDelayAttack` falls 0.337 → 0.021. At P=0.573, roughly 43% of
   flagged messages are false alarms, and each one can trigger a secure-mode
   switch (FALCON-1024 signing every message under Phase 8b). Three
   candidate fixes, cheapest first: (a) stop tuning Stage 1's threshold for
   **F1** — the system wants precision, with recall recovered downstream;
   (b) pass Stage 1's *probability* into Stage 2 as a feature (soft cascade)
   so a gate error is recoverable rather than terminal; (c) the relational
   features below.
2. **Receiver-local relational features for Stage 1** — count of distinct
   `sender_id`s seen per receiver per time window, **fraction of those
   senders that sent exactly one message** (a near-definitional
   `trafficCongestionSybil` signature), neighbour density vs. rolling
   baseline, senders at implausibly close positions. These are cheap
   `groupby` aggregations, legitimately receivable (no leakage), and would
   likely convert the project's worst structural gap into a strong
   detection **without** building a GNN — while also helping `dataReplay`.
   Best effort-to-payoff ratio identified in the review.
3. **Cross-scenario generalization as a headline result** — with 4
   scenarios across 2 road types, "train on highway, test on urban" is a
   far stronger robustness claim than within-scenario Test, at the cost of
   one extra experiment once the full data lands.
4. **Phase 9 (benchmark vs. the three base papers) still does not exist**
   and is currently sequenced behind the large Phase 8b crypto spec. The
   review's suggestion was to reverse that — 8b refines already-working
   crypto, while Phase 9 produces the comparison the report is built
   around. Not actioned pending a decision.
5. **Housekeeping:** `project/artifacts/` is a stray duplicate written by
   the notebook dry-run (the real ones are in `ids_gbt_tcn/artifacts/`);
   `project/ids_artifacts/` is empty; `ids_training_v2.ipynb`,
   `model/*.keras`, and `dataset/balanced_veremi_dataset.csv` are now
   superseded and should be marked deprecated so nothing is accidentally
   trained from them.

---

## Part E — First successful full-dataset training run: results, limitations, and unimplemented fixes (2026-08-04)

**Status: this section is a RESULTS RECORD plus a limitations register. Every
"possible fix" listed below is explicitly NOT IMPLEMENTED — they are options
for a future session, recorded so the reasoning isn't lost, not a work queue
anyone should start from without an explicit decision.**

### E.1 The run

First run of `gbt-tcn_v1.ipynb` to complete on the full four-scenario
(~15GB, 192 chunk) dataset. Source log: `project/gbt-tcn.log`.

**The OOM fix (Phase 8b memory work, 2026-08-03) is confirmed by direct
comparison at the same chunk:**

| run | chunk 158 peak RSS | chunk 159 (`urban_7_trafficCongestionSybil`, 9,249,924 rows — the largest chunk in the dataset) |
|---|---|---|
| `gbt-tcn_recent.log` (pre-fix) | 25.6 GB | kernel died |
| `gbt-tcn (2).log` (partial fix) | 25.5 GB | kernel died |
| `gbt-tcn.log` (this run) | **19.5 GB** | 24.6 GB — **passed** |

A ~6 GB reduction at that point, not the ~1.5 GB predicted when the fix was
specified — the estimate was too conservative. Data prep also ran ~24%
faster to the same chunk (1377s → 1043s). Peak RSS for the whole run:
24.6 GB. Total wall clock: 6046s (~101 min), of which Stage 1 training is
4434s.

**Section 8b sampling behaved exactly as designed:** `sybil[Train/Validation/Test]`
each contain exactly 8,000 Sybil rows = 4 scenarios × `SYBIL_ROWS_PER_CHUNK=2000`.

**Artifact/runtime consistency verified, not assumed:** constructing
`common/model_tcn.py`'s `TCNClassifier` with the hyperparameters hardcoded in
`vehicle/ids_inference.py` (`channels=96, n_blocks=5, dropout=0.2,
head_hidden=128`) yields **293,918 parameters**, an exact match to the
notebook's own reported count for the trained model — so the shipped
`stage2_tcn_*.pt` loads into the runtime cascade cleanly.

### E.2 Headline results (Test split — a geographically distinct area by dataset design; the only honest number)

| | accuracy | macro F1 | weighted F1 |
|---|---|---|---|
| Stage 1 (binary gate) | 0.9459 | — | F1(malicious)=0.8266, P=0.9611, R=0.7252, AUC=0.9273 |
| Stage 2 (14-way subtype, isolated) | 0.9128 | 0.8766 | 0.9134 |
| Combined pipeline (16-way incl. Benign) | 0.9564 | **0.7688** | 0.9459 |

**Stage 2 shows no class collapse: 0 of 14 classes at exactly 0.000 F1.**
This is the headline improvement over the retired Keras model (10.5% 20-way
accuracy, 16/19 classes at exactly 0.000 F1 — Phases 5/5b).

Combined per-class F1, grouped by outcome:

- **Strong (>=0.95):** `randomPositionOffset` 0.999, `reversedHeading` 0.996,
  `dosAttack` 0.995, `randomSpeedOffset` 0.987, `Benign` 0.977
- **Good (0.80-0.95):** `suddenStop` 0.914, `accelerationMultiplication` 0.891,
  `zeroSpeedReport` 0.889, `feignedBraking` 0.886, `dataReplay` 0.874,
  `constantSpeedOffset` 0.846, `constantPositionOffset` 0.808
- **Weak:** `trafficCongestionSybil` 0.644, `suddenConstantSpeed` 0.419
- **Failed:** `positionMirroring` 0.177, `timeDelayAttack` 0.000

### E.3 Known limitations (all measured from the run, none speculative)

**L1 — `timeDelayAttack` fails end-to-end (F1 0.000, P 0.006, R 0.000,
n=7,894).** Stage 2 in isolation has no collapsed class, so this is a
**Stage 1 recall failure**: Stage 1 does not flag these rows as malicious, so
they never reach Stage 2 to be named. Consistent with
`ids_gbt_tcn/artifacts/README.md`'s prior note. The relational features were
already measured against this class and *refuted* (AUC 0.4717 — worse than
chance), so the section-8b approach does not transfer here.

**L2 — `positionMirroring` near-failure (F1 0.177, R 0.104, n=8,046).** Same
mechanism as L1 (Stage 1 recall). Also previously measured against the
relational features and refuted (AUC 0.4751).

**L3 — `suddenConstantSpeed` weak (F1 0.419, P 0.367, R 0.488, n=1,113).**
Smallest attack class in the Test split; confusable with
`constantSpeedOffset`/`zeroSpeedReport`.

**L4 — `trafficCongestionSybil` moderate (F1 0.644, P 0.971, R 0.482,
n=8,000), and the bottleneck is Stage 1, not the section-8b classifier.**
Derived from the run's own logged numbers:

- relational classifier standalone: R=0.9852 (7,882 of 8,000 correct)
- same class end-to-end through the cascade: R=0.482 (3,856 of 8,000)
- ⇒ **Stage 1 passes only 48.9%** of the Sybil rows the relational classifier
  gets right; Stage 1's implied recall on Sybil is ~0.489, well below its own
  0.7252 average.

Root cause: **Stage 1 cannot see the features that identify Sybil.** The 6
`RELATIONAL_COLS` (`oneshot_frac`, `nbr_n`, `along_track`, `cross_track`,
`spd_vs_nbr`, `hed_vs_nbr`) are deliberately excluded from
`NUMERIC_FEATURE_COLS` — they feed only the section-8b classifier. `oneshot_frac`
is close to a definitional signature for Sybil (median 1.0 vs 0.0 for Benign)
and Stage 1 never receives it.

Worth recording as a genuine upside of the cascade, not only a cost: Stage 1
also **blocks 95.1%** of the relational classifier's false positives, lifting
Sybil precision from 0.769 standalone to 0.971 end-to-end.

**L5 — Stage 1 Test recall undershoots its calibration target.** Threshold
0.9635 was chosen on Validation to hit R=0.80; Test delivers R=0.7252. This is
the documented Train→Test geographic shift (Part D / the dataset's own
design), not a bug — but it means the shipped operating point is ~7 points
below its intended recall on unseen geography.

**L6 — macro F1 (0.7688) is far below weighted F1 (0.9459).** Entirely
attributable to L1-L3: two failed and two weak classes drag the unweighted
mean while contributing little to the weighted mean. Any reporting must state
which of the two is being quoted — they tell materially different stories.

**L7 — the section-8b Sybil classifier degrades across scenarios.** Measured
`highway_2`-only during development: AUC 0.9991 / F1 0.9915. Measured on the
full four scenarios: **AUC 0.9724 / P 0.7689 / R 0.9852 / F1 0.8637**. The
development figure was optimistic — `oneshot_frac` is neighbourhood-density
dependent, and urban vs. highway densities differ substantially. Quote the
four-scenario number.

**L8 — runtime cannot name Sybil at all.** `common/feature_engineering_online.py`
(Phase 10) deliberately does not compute the 6 relational features — they need
cross-sender, same-second neighbourhood state, a different kind of state from
the per-sender history it holds. At runtime Stage 1 still flags Sybil traffic
as malicious, but the subtype is reported as `"unknown"`. Documented in that
module's docstring; the offline pipeline is unaffected.

**L9 — `trafficCongestionSybil` can never appear in Stage 2's per-class
metrics, by construction.** Confirmed directly in this run's log: at all 12
Sybil chunks (4 scenarios × 3 splits) the cumulative `mal_win` counter does not
move at all — e.g. chunk 158→159 adds 9,249,924 rows and **zero** windows.
Every phantom identity sends ~1 message, so no `(subset, sender_id)` group
reaches `MIN_GROUP_SIZE=WINDOW_SIZE=15`. Stage 2's class list is therefore 14
classes with Sybil absent; it appears in the combined matrix only because
section 8b injects it from a separate non-windowed path. This is expected
behaviour, recorded here because the asymmetry between the two plots is
otherwise easy to misread as a bug.

### E.4 Possible future fixes — NONE IMPLEMENTED, listed with honest cost/benefit

**F1 — Re-sweep Stage 1's operating threshold.** Cheapest real lever. The
current 0.9635 was fixed by a single rule (highest precision meeting R>=0.80 on
Validation). Sweeping it and reporting a precision/recall curve would (a) let
L5 be addressed by choosing a Test-realistic point, and (b) directly raise
recall on L1/L2/L4, all of which are recall-bound. Cost: no retrain of Stage 1
needed, but the combined evaluation must be re-run (data prep ~22 min unless
eval predictions are cached first). Risk: lowering the threshold trades global
precision — currently 0.9611 — and that trade must be shown, not hidden.

**F2 — Add the 6 `RELATIONAL_COLS` to Stage 1's feature set.** Directly targets
L4's root cause; `oneshot_frac` alone is near-definitional for Sybil. Expected
to be the single biggest per-class gain available. Cost: full Stage 1 retrain
(~74 min), plus it **reopens the Phase 10 scope decision** — the runtime would
then need per-message receiver-local neighbourhood state that
`feature_engineering_online.py` deliberately omits (L8), which is real
additional work and additional per-message cost in the vehicle container.
Would also require re-validating `tests/test_phase10_feature_parity.py`.

**F3 — Pairwise cross-sender features for `positionMirroring` (and likely
`dataReplay`).** The existing relational features are neighbourhood
*aggregates*; mirroring is a *pairwise* relation ("is this sender's reported
position tracking another sender's recent position?"). A feature measuring
minimum distance to any other sender's recent trajectory is legitimately
receivable, needs no ground truth, and is a `groupby`-scale computation, not a
GNN. This is the same idea already flagged as "best effort-to-payoff ratio" in
the earlier review section above. Cost: feature engineering + full retrain of
both stages. Uncertain payoff — untested, unlike F2.

**F4 — `timeDelayAttack` needs a signal that is not currently in the feature
set.** `dt_sender` and its rolling statistics exist, yet Stage 1 still misses
the class entirely, so simple per-sender cadence is evidently not
discriminative here. Any fix requires first *diagnosing* what a delayed
message actually looks like to a receiver in this dataset (compare
`sendTime_ns` vs `rcvTime_ns` distributions for this class against Benign —
note that `sendTime_ns` is currently loaded but unused as a feature). No fix
should be attempted before that diagnosis. Highest uncertainty of any item
here.

**F5 — Per-class or cost-sensitive Stage 1.** Rather than one global threshold,
Stage 1 could be trained/thresholded to weight recall on the classes it
currently misses. Cost: retrain; risk of degrading the classes that currently
work well (5 classes are at F1>=0.95 and should not be traded away casually).

**F6 — Report scope reduction (no code change at all).** Quote combined
accuracy/weighted F1 as the headline, report macro F1 alongside it with L1-L3
named explicitly as known limitations. Academically standard and honest;
costs nothing; does not preclude any of F1-F5 later.

### E.5 Assessment — is the current model sufficient to proceed?

**Yes, with the limitations above stated explicitly in the report.** Reasoning,
so this can be re-examined rather than taken on faith:

1. **The project's actual thesis is not IDS accuracy.** It is post-quantum
   crypto-agility plus Byzantine-robust federated learning for V2V. The IDS is
   the component that *triggers* crypto escalation and *provides* the federated
   model. For both roles the current model is adequate: Stage 1 detects
   malicious traffic at 94.6% accuracy / 0.9273 AUC, and Stage 2 is a healthy
   14-class model (macro F1 0.8766, no collapsed class) for Krum/FedProx to
   operate over.
2. **The previous blocking failure is resolved.** The retired Keras model
   collapsed (16/19 classes at exactly 0.000 F1). The current cascade has zero
   collapsed classes in Stage 2 and one end-to-end. That is the difference
   between "the model does not work" and "the model has two weak classes."
3. **11 of 16 classes are at F1 >= 0.80, 5 at >= 0.95.** On a geographically
   distinct test split. That is a defensible result to report.
4. **The remaining failures are understood and attributable**, not mysterious:
   L1/L2/L4 are all Stage 1 recall, with a measured cause for L4 and a measured
   refutation of the easy fix for L1/L2. Being able to say *why* a class fails
   is worth more in the report than silently having fewer failures.

**What should not be claimed:** that this beats the base papers on subtype
classification, or any headline that quotes weighted F1 without also stating
macro F1 and naming L1-L3. Per CLAUDE.md's own convention, any
paper-comparison figure must first verify binary vs. multi-way — the ~88.7%
VeReMi baseline is *binary*, and the honest comparison against it is Stage 1's
binary numbers (94.6% accuracy / 0.9273 AUC), not the 16-way combined result.

**Highest-value next step if any further IDS work is wanted:** F1 (threshold
re-sweep), because it is the only option that costs no retrain and
simultaneously targets L1, L2, L4 and L5 — all four of which are recall-bound.
F2 second, as the only fix with an already-measured mechanism behind it.

---

## Part F — Phases 10 & 11 implementation record (2026-08-04)

**Part D was the spec. This is the changelog.** Both phases are implemented
and module-level validated against real data, real crypto and real models.
**TensorFlow/Keras is now absent from every runtime file** (verified by grep
across `vehicle/`, `attacker/`, `fl_server/`, `common/`).

### F.1 Phase 10 — runtime re-integration (Decision D2)

| item | file(s) | outcome |
|---|---|---|
| 1 | `common/class_taxonomy.py` | Rewritten to the 16-label NextGen taxonomy. Added `STAGE2_CLASS_NAMES` (14 windowable) and `SYBIL_CLASS_NAME`. All 19 `ATTACK_MODE_*` mappings deleted. |
| 2 | `common/message_schema.py` | New `BSMMessage`: sender-only wire fields; `receiver_*`/`rcvTime_ns` default `None` and are filled in locally by the receiver. `to_feature_vector()` removed. |
| 3 | `common/constants.py` | 31 numeric + 2 categorical feature lists, `WINDOW_SIZE` 5→15, `STRIDE`, `ROLLING_WINDOW`, `MIN_GROUP_SIZE`, driver-profile encodings. |
| 4 | `common/feature_engineering_online.py` **(new)** | Streaming equivalent of the batch feature engineering. |
| 5 | `vehicle/ids_inference.py`, `vehicle/vehicle.py` | Stage 1→Stage 2 cascade replacing the single Keras model; receiver-side state fill-in; window buffering. |
| 6 | `vehicle/generator.py`, `attacker/generator.py`, `common/replay_source.py` **(new)** | Real recorded-data replay replacing ~690 lines of synthesis. |
| 7 | `Dockerfile`, `attacker/Dockerfile`, `docker-compose.yml`, both `requirements.txt` | tensorflow-cpu → torch + lightgbm; read-only dataset mount; stale env/comments corrected. |

### F.2 Phase 11 — FL Stage-2 federation (Decision D1)

| item | file(s) | outcome |
|---|---|---|
| 1 | `vehicle/client.py` | TF→PyTorch. `state_dict` exchange on a key order captured once at construction; FedProx over `named_parameters()` resolved **by name**; fails closed on parameter-count mismatch. |
| 2 | `fl_server/server.py` | `TCNClassifier` sources initial parameters; checkpoints `.pt`; validates the shipped class list against the taxonomy. |
| 3 | `fl_server/krum.py`, `fedprox.py` | **Unchanged, as predicted** — now *proven* by test, not assumed. |
| 4 | `vehicle/continual_trainer.py` | Consumes pre-built windows; the old row-sliding logic was removed because it silently mixed *different senders* into one window. |
| 5 | `vehicle/replay_buffer.py` | Stores `(WINDOW_SIZE x N_FEATURES, subtype)`. Benign buffer **dropped** (Stage 2's label space has no Benign class). All three D1 pseudo-label mitigations implemented. |
| 6 | — | Stage 1 artifacts remain read-only; asserted by test. |
| 7 | `tests/test_phase11_fl_pytorch.py` **(new)** | 30 checks. |
| — | `attacker/fl_poisoning.py`, `attacker/attacker.py`, `attacker/generator.py` | Ported to PyTorch + real-data replay. |

### F.3 Findings that changed the implementation (measured, not assumed)

**F3.1 — Stage 1 and Stage 2 need DIFFERENT categorical encodings.** The
native LightGBM `.txt` booster expects pandas' *alphabetical* category codes
(`AGGRESSIVE`=0, `CAUTIOUS`=1, `NORMAL`=2); the TCN's embeddings use
`DRIVERS_PROFILE_CATEGORIES` order (`NORMAL`=0…). Verified by a controlled
experiment: using the wrong one shifted Stage 1 probabilities by **up to
0.95**. Both encodings now exist as separate named constants.

**F3.2 — D1's "classic silent FedProx bug" cannot occur in this
architecture.** The spec warns that `state_dict` (exchange) and
`named_parameters()` (proximal) are different sets. Measured: for
`TCNClassifier` they are *identical* — same 38 names, same order — because it
has **no buffers** (no BatchNorm) and `weight_norm`'s `original0/1` are
themselves learnable. Recorded as an architecture property, **not** a
guarantee: adding any BatchNorm would immediately break it, which is why
`client.py` resolves the reference by name rather than by position.

**F3.3 — The attacker must encrypt its updates like an honest client.** Since
Phase 8b, `server.py` drops any client failing FL-channel verification
*before Krum runs*. An unencrypted attacker would be filtered by the crypto
layer and never reach the Krum pool — quietly downgrading the headline result
from "Krum rejects the poisoned update" to "the crypto layer rejected a
malformed one". The threat model is a legitimately-provisioned but malicious
fleet member, so it holds the same network keypair and produces valid
ciphertext. **Krum must beat it on weight values, not on the envelope.**

**F3.4 — The label-flip target was a stale index.** `fl_poisoning.py` used
`flip_target_class = 5  # DoS` from the retired 20-class taxonomy; index 5 in
`STAGE2_CLASS_NAMES` is `feignedBraking`. Now resolved by name with a
startup assertion.

**F3.5 — TCN architecture hyperparameters are not the class defaults.** The
notebook trains `channels=96, n_blocks=5, dropout=0.2, head_hidden=128`;
`TCNClassifier`'s own defaults differ (`channels=64`). `load_state_dict`
fails loudly on mismatch, so this cannot silently corrupt inference, but it
must be kept in sync by hand until a `stage2_arch_*.json` artifact makes it
self-describing. Confirmed correct: the runtime construction yields exactly
**293,918** parameters, matching the trained model's reported count.

**F3.6 — Replay defaults would have demoed on training data.** Both
generators initially defaulted to `REPLAY_SPLIT=Train` — the split the IDS
memorised. Changed to **`Test`** (a geographically distinct area by dataset
design), so live Docker numbers are honest and directly comparable to Part
E's offline metrics.

**F3.7 — Container memory was measured, and 1G would have OOM'd.** Total
process RSS on the worst-case scenario (`urban_7`): numpy+pandas 84 MB →
+pyarrow 88 → +torch 243 → +lightgbm 310 → +Stage 2 TCN 313 → **+replay load
919 MB**, *before* the real Stage 1 booster (2,572 trees) loads. Two batching
fixes in `common/replay_source.py` (pass-1 scanner `262,144→32,768`;
streaming pass 2 instead of `to_table`, which decodes at row-group
granularity) brought it to **706 MB**. The compose limit was raised **1G →
2G** with the measurement table recorded inline. The old 1G was sized for a
single Keras model and had never been revisited.

**F3.8 — Sender selection had to require a full window.** `MIN_MESSAGES=2`
assigned `vehicle_07` a **5-message** trajectory. Stage 2 only fires at 15
buffered messages, so that container could never exercise the subtype
classifier — it would loop forever reporting `"unknown"` and contribute
nothing to FL. Raised to `WINDOW_SIZE`, with a logged fallback for attack
classes whose real traces are genuinely shorter.

**F3.9 — `sender_id` is reused across scenarios for different vehicles.**
`feature_engineering.py` documents this (19,015 pooled "senders" vs 482 real
ones within a subset). Selecting across scenarios by `sender_id` alone would
splice unrelated trajectories into one fake vehicle — producing exactly the
impossible position jumps the IDS is trained to flag, so a *benign* container
would broadcast malicious-looking traffic. Selection always happens within
one `(scenario, subset)`.

### F.4 Whole-dataset replay

`REPLAY_SCENARIO` defaults to `all`: each container deterministically picks
one scenario, so a 10-vehicle fleet spans `highway_2 / highway_7 / urban_2 /
urban_7` (verified) while each container loads only one — the fleet exercises
the entire dataset without any container paying whole-dataset cost.

### F.5 Test suite

| suite | checks |
|---|---|
| `test_phase1_fixes.py` | 18 |
| `test_phase6_constants.py` | 38 |
| `test_phase8_pqc_crypto.py` | 40 |
| `test_phase8b_crypto_refinements.py` | 50 |
| `test_phase10_feature_parity.py` | 4 (77,906 real messages, 0 mismatches) |
| `test_phase11_fl_pytorch.py` | 30 |
| **total** | **180, all passing** |

Plus ad-hoc real-data validations: attacker generator + poisoning + Krum
rejection (21), replay split/spread/memory (14).

### F.6 Dead files removed (2026-08-04)

`common/feature_stats.json`, `common/attack_feature_stats.json`,
`generate_attack_feature_stats.py` (fed the retired synthetic generators
only); `model/best_ids_model.keras`, `model/feature_scaler.pkl`,
`model/label_encoder.pkl` (retired Keras artifacts — `model/README.md` now
documents what belongs there instead); `tests/test_notebook_fixes.py`,
`tests/test_rf_diagnostic_cell.py` (both target the deleted
`ids_training_v2.ipynb`).

`gbt-tcn_v1.ipynb.bak` and `.pre_memfix` are deliberately **kept** — they are
rollback points, not dead code.

### F.7 Still outstanding

1. **No real Docker build or multi-container FL run.** Everything above is
   module-level validated; "the containers actually federate" is untested.
   Blocked on real Kaggle artifacts in `model/` (see `model/README.md`).
2. **The 2G limit excludes the real Stage 1 booster** — no local artifact
   existed to measure it. Re-measure once artifacts land.
3. **`tests/test_phase7_fl_lifecycle.py` is still Keras-based** and cannot
   run here (needs a real `tensorflow`). Port to PyTorch or retire it.
4. **Phase 9 (benchmark vs. the three base papers) has never been started**
   and is now the largest remaining piece of the report.

---

## Part G — First real Docker run: what worked, and three bugs it exposed (2026-08-04)

Source: `project/docker-logs-2026-08-04T16-10-09.186Z.csv` (2,368 lines, 10
vehicles + attacker + fl_server + redis). This is the first time the system
ran outside module-level tests. It also found the one dependency gap noted in
Part F.7 — `pyarrow` missing from `vehicle/requirements.txt`, added
independently here after an import-chain audit.

### G.1 What actually worked (unchanged, no fixes needed)

- **The IDS cascade loaded from the real shipped artifacts** in every vehicle:
  `Stage 1 calibrated threshold: 0.9635`, Stage 2 TCN on CPU.
- **Replay spread across the whole dataset as designed** — vehicles drew real
  senders from `urban_7`, `highway_2` and `urban_2` Test splits
  (`veh_27841`, `veh_2529`, `veh_2498`, …).
- **The IDS detected the attacker**, at 0.998 confidence, within seconds.
- **Crypto-agility fired end to end**: `Crypto mode: normal → secure`, with
  the sig_pub blacklisted and the detection written to `attacks.jsonl`.
- **FL connected**: 10 clients registered, `configure_fit` ran, Krum executed.
- Redis, entrypoints, Docker networking, artifact loading: all fine.

### G.2 Bug 1 — peer alerts were never decrypted (silently dead since Phase 8)

```
[ERROR] vehicle: [vehicle_11] Alert parse error:
        ModeAlertEvent.__init__() got an unexpected keyword argument 'mode'
```
~90 occurrences across the fleet.

`network_controller._publish_alert` signs+encrypts the alert (Phase 8), but
`vehicle._handle_alert` never decrypted it — it `json.loads()`d the raw wire
payload and handed the **encrypted envelope** to `ModeAlertEvent`, which
choked on the envelope's own `mode` field.

**Impact, which is worse than the log line suggests:** peer alert propagation
— the decentralised alert-sharing this project's architecture is built on —
has been **completely non-functional since Phase 8**. Every vehicle escalated
only on its own independent detection. It looked like it worked precisely
because independent detection is reliable, which masked the failure.

**Fix:** `_handle_alert` now verifies+decrypts exactly like `_handle_bsm`.

### G.3 Bug 2 — the FL server crashed on round 1

```
File ".../strategy/aggregate.py", in weighted_loss_avg
  return sum(weighted_losses) / num_total_evaluation_examples
ZeroDivisionError: float division by zero
```

Every client correctly reported `num_examples=0` from `evaluate()` (nothing
buffered yet). Flower's inherited `FedAvg.aggregate_evaluate` divides by the
sum, which is zero when that is true of all clients — which it always is early
in a run. The server died, cascading into `GOAWAY` / `TRANSIENT_FAILURE` on
all 10 vehicles and the attacker.

**Fix:** `KrumFedProxStrategy.aggregate_evaluate` now returns `(None, {})`
when the total example count is zero, logging it as the expected state it is.

### G.4 Bug 3 — Phase 8b's sig_pub skip starved the FL pipeline (self-inflicted regression)

Every vehicle finished the run with `total_added: 0` — the Stage 2 replay
buffer was **permanently empty**, so every FL round trained on nothing and
Krum scored all ten clients exactly `0.0000`.

Root cause: Phase 8b added an efficiency optimisation to `_handle_bsm` —
skip verification entirely for a sig_pub-blacklisted identity. That silently
re-broke **Section 6.3's** explicit fix, whose whole point was that
*"blacklisting gates network actions only, not IDS intake, so the attack
replay buffer keeps growing from senders already blacklisted instead of
stalling once the first alert fires."*

The chain: attacker detected at its ~2nd message → sig_pub blacklisted →
all further attacker traffic short-circuited before `ids.ingest()` → no
sender ever reached `WINDOW_SIZE=15` → Stage 2 never ran → nothing was ever
buffered → FL had no data, forever. The subtype stayed `"unknown"` in every
detection, exactly as observed.

**Fix:** intake is no longer gated. The sig_pub blacklist is still maintained
and still gates network actions. The efficiency win was not worth disabling
the project's entire federated-learning contribution.

**Process note worth keeping:** this regression passed every module-level
test, because the Phase 8b test suite asserted the *buggy* behaviour
(`IDS ingest NEVER called`) as if it were the requirement. A test can only
protect a contract someone stated correctly. That assertion has been
rewritten to the corrected contract, and
`tests/test_phase12_docker_run_fixes.py` now pins all three bugs — each
check first reproduces the original failure, so the tests cannot silently
stop testing anything.

### G.5 Status

| suite | checks |
|---|---|
| `test_phase1_fixes.py` | 18 |
| `test_phase6_constants.py` | 38 |
| `test_phase8_pqc_crypto.py` | 40 |
| `test_phase8b_crypto_refinements.py` | 49 |
| `test_phase11_fl_pytorch.py` | 30 |
| `test_phase12_docker_run_fixes.py` **(new)** | 12 |
| **total** | **187 passing** |

(`test_phase10_feature_parity.py` needs `dataset/`, removed locally for
shipping; it passed 77,906 real messages with 0 mismatches when last run.)

**Not yet re-validated in Docker.** These three fixes are module-level tested
but the fixed stack has NOT been re-run in containers. The next run should
show: peer-alert escalation messages, the FL server surviving past round 1,
and `total_added` climbing above 0 with real Krum score spread.

---

## Part H — Second Docker run (fixes verified) + Phase 9 benchmark harness (2026-08-05)

Part G ended with three fixes that were module-tested but never re-run in
containers. This part records the run that validated them, an open finding it
exposed, and the Phase 9 benchmarking work.

Source log: `docker-logs-2026-08-04T17-16-06.579Z.csv` (36,189 lines),
10 benign vehicles + 1 attacker + FL server.

### H.1 The three Part G fixes: all confirmed working

Part G predicted exactly what a fixed stack should show. All three landed.

| Part G bug | predicted signal | observed |
|---|---|---|
| Alerts never decrypted (dead since Phase 8) | peer-alert escalations appear | **813 alerts propagated, 0 parse errors** |
| `ZeroDivisionError` crashing `aggregate_evaluate` | server survives past round 1 | **reached session 5 round 6, 0 exceptions** |
| sig_pub early-return starving the FL buffer | `total_added` climbs, real Krum spread | **`total_added` → 50, Krum scores 4.96–6.42** |

Also confirmed: 8 FL checkpoints written; Stage 2 genuinely engaged
(2,154 `stage1_stage2` vs 447 `stage1_only`); crypto cycle symmetric at
**47 escalations / 47 reverts**.

### H.2 Byzantine robustness — the headline FL result

**Krum never once selected the poisoned update: 0 / 90 selections across 10
rounds.** The attacker consistently scored worst. This is the Section 6
claim actually demonstrated end to end, not asserted.

### H.3 Detection behaviour — and a correction

Verdicts come in **two tiers**, and conflating them produces wrong numbers.
This cost a debugging round when the Phase 9 analyser first reported 88
verdicts against a known-good 2,601.

| | verdicts (per-message) | blacklistings (also flip crypto) |
|---|---|---|
| total | 2,601 | 88 |
| true positives | 1,957 | 17 |
| false positives | 644 | 71 |
| precision | 0.7524 | 0.1932 |

The attacker replayed `accelerationMultiplication`. The IDS named it
correctly **1,319 times — 67.4% of attacker verdicts**; 10.0% fell back to
`unknown` on short windows.

> **Correction.** An earlier pass in this session reported 1,660 correct
> namings. That figure was wrong. Direct count of
> `[IDS] sender=attacker_01 class='accelerationMultiplication'` is **1,319**
> (with 205 `randomSpeedOffset`, 141 `dataReplay`, 70 `suddenConstantSpeed`,
> 21 `suddenStop`, 4 `positionMirroring`, 2 `zeroSpeedReport`, 195
> `unknown` — summing to 1,957). Use 1,319 / 67.4%.

**Runtime recall is not reported, because it is not derivable from the logs.**
Vehicles log verdicts, not a denominator of attacker messages received but not
flagged. Stage 1's offline Test recall (0.7252) is the real one.

### H.4 Open finding — 25% false-positive rate on benign vehicles

644 of 2,601 verdicts fell on benign senders; 71 escalated to blacklist +
crypto switch.

**Cause.** The `relative_*` features (relative position/speed/heading between
sender and receiver) are computed live between a replaying container and
whichever container receives it. Those pairs never existed in the recorded
data — every receiver is a different vehicle than the one the message was
recorded against. `relative_*` is therefore out-of-distribution for **every**
pair, benign or malicious, while Stage 1 was trained on in-distribution values.

**A hypothesis tested and refuted.** The initial theory was cross-scenario
pairing (a highway_7 vehicle receiving urban_2 traffic) with mismatched
coordinate frames. Container-to-scenario map for this run: vehicle_21/25/29 →
highway_7, vehicle_22/26/30 → urban_2, vehicle_23/27 → urban_7,
vehicle_24/28 → highway_2, attacker → highway_7. If FPs were uniform across
pairs we would expect 82% cross-scenario; **observed 77%** — slightly
*under*-represented. Cross-scenario mismatch is **not** the driver. The
effect being uniform is precisely what points at `relative_*` rather than
geography.

**Decision: reported, not tuned** (user directive, 2026-08-05). Fixing it
means retraining Stage 1 without `relative_*`, or recalibrating the threshold
on replay-pair data — both are retrains, not config changes. Recorded
honestly rather than tuned away.

This is limitation **L10**, extending the Part E register.

### H.5 Phase 9 — benchmarking harness (Requirements §9)

Phase 9 had never been started. It now exists in `benchmark/`:

| file | covers | status |
|---|---|---|
| `benchmark_ids.py` | papers 1 & 2 | runs locally |
| `benchmark_crypto.py` | paper 3 | runs locally |
| `run_penetration_sweep.sh` | paper 1 fleet sweeps | needs Docker |
| `analyse_sweep.py` | fleet logs → comparable rows | runs locally |
| `paper3_reference.py` | paper 3 published data + feasibility model | runs locally |
| `make_figures.py` | Fig. 1 / Fig. 2 in the paper's style | runs locally |

Full results: `benchmark/README.md`. Headlines:

**vs. Paper 2 (binary) — MIXED, and the structure matters.** Paper 2's 88.7%
is *binary*; our 95.64% is *16-class*. Placing them side by side is a category
error, so `benchmark_ids.py` prints the 16-way number in its own section
labelled "NOT comparable". The like-for-like comparison is Stage 1:

| metric | ours | paper 2 | |
|---|---|---|---|
| accuracy | 94.59% | 88.70% | +5.89 pp better |
| precision | 96.11% | 87.10% | +9.01 pp better |
| recall | 72.52% | 90.30% | **−17.78 pp worse** |
| F1 | 82.66% | 88.70% | **−6.04 pp worse** |

224,933 malicious messages pass the gate unflagged. That is the hard ceiling
on every downstream number. Never quote the accuracy gain without the recall
regression.

**vs. Paper 3 — DONE (2026-08-05), and it produced a design change.**
Paper 3's Fig. 1 / Fig. 2 / Table 1 are transcribed in
`benchmark/paper3_reference.py`, restricted to the primitives this project
uses (Kyber768/1024, FALCON-512/1024). Kyber512, Saber/Lightsaber/Firesaber
and all CRYSTALS-Dilithium levels are omitted as irrelevant. Charts in the
paper's own style: `benchmark/results/fig{1_kem,2_signatures}.png`.

*Size validation (Table 1).* FALCON-512 pk/sk = 897/1281 and FALCON-1024
pk/sk = 1793/2305 match the paper **exactly**, confirming identical parameter
sets. Signature sizes differ slightly (654–657 vs 666; 1260–1267 vs 1280)
because FALCON signatures are genuinely variable-length; ECDSA differs
(71 vs 64) because ours is DER and the paper's is raw r‖s. Neither is a
discrepancy.

> **SUPERSEDED BY H.98.** This corroboration no longer holds: on the
> current record (`Harsha-3`, 200 iterations) ML-KEM-768 is 0.031 / 0.034 /
> 0.042 ms, about 5x FASTER than the RPi4 column. The bracket never
> depended on it. Retained as the record of what was argued.

*Hardware class — the decision that drives the result.* Paper 3's four targets
span two classes: Renesas RH850 and Aurix TriCore are automotive **MCUs**;
the two Raspberry Pis are **application cores**. The stated deployment target,
**NXP S32G**, is neither an MCU nor a Pi — an S32G274A is 4× Cortex-A53
@1.0 GHz plus 3× lockstep Cortex-M7, i.e. a network processor whose
application cores (where a V2X stack runs) sit **between RPi2 and RPi4**.
Confirmed decision: **primary reference = the RPi2–RPi4 bracket; floor =
Aurix/Renesas** as an MCU-only ECU. Corroboration: our measured Kyber768
(0.200 / 0.187 / 0.071 ms) lands on the paper's RPi4 column — `pqcrypto`
ships reference PQClean, not AVX2, so this build already behaves like an
A-profile core on the KEM path.

*Feasibility, at 10 Hz BSM with 10 neighbours, using the paper's numbers
(ECDH excluded — the paper publishes none — so these are lower bounds):*

| config | RPi2 | RPi4 | Aurix | Renesas |
|---|---|---|---|---|
| FALCON-1024 + Kyber1024 | **183% INFEASIBLE** | 37% OK | 6833% | 9205% |
| FALCON-512 + Kyber768 | 93% OK | 18% OK | 3392% | 4639% |

**Three findings:**

1. ~~**Design change: use FALCON-512, not FALCON-1024.**~~ **RETRACTED — see
   H.7.** This recommendation was wrong. It evaluated "FALCON-512 per
   message" as an alternative *MODE_SECURE* configuration, but FALCON-512 is
   not a per-message signer anywhere in this design (it signs the epoch
   beacon), and FALCON-1024-per-message is not the system's steady state
   (MODE_NORMAL signs with ECDSA P-256). The table above answers a question
   the system does not ask. H.7 replaces it with a per-mode model.
2. **Signing is the sole blocker.** The KEM is comfortable on every target
   (≤123 ms even on the slowest MCU). MODE_SECURE is infeasible on MCU-only
   ECUs by 1–2 orders of magnitude, which is an argument *for* the S32G's
   application-class silicon rather than against the design.
3. **Signature keygen is a one-time boot cost, not per-epoch** — verified in
   `crypto_switch.py`: `_get_identity_keypair()` is process-cached and only
   the ECDH+KEM material rotates per epoch. This matters more than it first
   appears: FALCON-1024 keygen is 24–27 s on an MCU, which would *exceed the
   10–15 s epoch lifetime* and make rotation structurally impossible. The
   design survives precisely because of that split.

Absolute latency is still **not** claimed as a win over the paper — different
silicon. The defensible claims are exact size parity, the relative escalation
cost, and the feasibility projection above.

**vs. Paper 1 — partially blocked.** The 5-family collapse is implemented but
needs `combined_pipeline_metrics_*_Test.json`, which stayed on Kaggle. The
penetration sweeps (0.25/0.50/0.75 × fleets 4/10/20) need nine Docker runs.
The grouping in `FLTP_FAMILY` is derived from what each attack falsifies, not
copied from FL-TP's Table II — it must be checked against the paper before any
5-class number is published.

### H.6 What remains

1. Copy `combined_pipeline_metrics_*_Test.json` from the Kaggle run into
   `model/` → unblocks the §2 recompute and the whole Paper 1 collapse.
2. Obtain FL-TP's Table II class list → validate/correct `FLTP_FAMILY`.
   **[SUPERSEDED by H.37 — Table II is a results table with no class list;
   the item was never obtainable and the collapse is category-mismatched.]**
3. ~~Obtain Paper 3's Tables 1/2/3~~ — **DONE 2026-08-05**, see H.5.
4. ~~Act on the FALCON-512 recommendation~~ — **withdrawn**, see H.7. The
   crypto stack stays as designed: ECDSA/AES-GCM in MODE_NORMAL,
   FALCON-1024/XChaCha20 in MODE_SECURE, FALCON-512 for the epoch beacon.
5. Run `run_penetration_sweep.sh` on the Docker machine.
6. Capture screenshots (deferred by the user; this run was for testing only).
7. **`tests/test_phase7_fl_lifecycle.py` is stale and fails.** Found while
   re-validating the suite for Part H. It is a Keras-era test — it calls
   `model.save(".keras")` and `model.get_weights()`, neither of which exists
   on the PyTorch TCN. The Phase 10/11 migration missed it, and Part F's dead
   file cleanup did not catch it; this is why it is absent from Part G's
   187-check table. Not fixed here: porting it means rewriting five test
   functions against the `state_dict` contract, which is its own task, not a
   drive-by edit. Either port or delete it — leaving a failing test in the
   suite is what let it rot unnoticed.

**Test suite status at end of Part H** (run as scripts, not via pytest — these
files call `sys.exit()` at module scope):

| file | result |
|---|---|
| `test_phase1_fixes.py`, `test_phase6_constants.py` | PASS |
| `test_phase8_pqc_crypto.py`, `test_phase8b_crypto_refinements.py` | PASS |
| `test_phase10_feature_parity.py`, `test_phase11_fl_pytorch.py` | PASS |
| `test_phase12_docker_run_fixes.py` | PASS |
| `test_phase7_fl_lifecycle.py` | **FAIL — stale, see item 6** |

---

### H.7 Per-mode cost model on real automotive silicon (2026-08-05)

Supersedes H.5 finding 1, which is retracted. Harness:
`benchmark/target_model.py`, output `benchmark/results/target_model.json`.

#### H.7.1 The error being corrected

H.5 evaluated "FALCON-1024 per message" against "FALCON-512 per message" and
recommended the latter. Both halves were wrong, because neither matches what
`crypto_switch.py` actually does:

| | per-message signer | cipher | per-epoch KEM |
|---|---|---|---|
| **MODE_NORMAL** (steady state, ~99% of runtime) | **ECDSA P-256** | AES-256-GCM | ML-KEM-768 |
| **MODE_SECURE** (transient, 20–40 s per incident) | **FALCON-1024** | XChaCha20-Poly1305 | ML-KEM-1024 |
| **epoch beacon** (continuous, both modes, 1 per 10–15 s) | **FALCON-512** | — | — |

FALCON-512 is the *beacon* signer — it endorses the current ECDSA identity
key so a future quantum break of P-256 is bounded to one ≤15 s epoch instead
of permitting unbounded forgery. It was never a per-message candidate.
Downgrading MODE_SECURE to it would have traded away the NIST-L5
non-repudiation that is the entire point of the escalated tier, to fix a
budget problem that does not exist. **The stack stays as designed.**

#### H.7.2 Primitives Paper 3 does not publish

Paper 3 covers only KEM and signatures. ECDSA, ECDH, AES-GCM and XChaCha20 —
i.e. all of MODE_NORMAL and both modes' ciphers — are absent. Measured here
(x86_64, 60 iterations, mean ms), including **ECDH exchange, which had never
been measured despite being on the per-message receive path in both modes**:

| primitive | ms | role |
|---|---|---|
| ECDSA P-256 sign | 0.0467 | MODE_NORMAL per-message tx |
| ECDSA P-256 verify | 0.1561 | MODE_NORMAL per-message rx |
| ECDH P-256 exchange | 0.0836 | **both modes, per-message rx** |
| AES-256-GCM enc/dec | 0.0026 / 0.0025 | MODE_NORMAL cipher |
| XChaCha20-Poly1305 enc/dec | 0.0061 / 0.0060 | MODE_SECURE cipher |

Per-target values are extrapolated using empirical slowdown factors derived
from the 12 Kyber/FALCON operations where both our measurement and the
paper's exist. Every such number is marked EST. Caveat recorded in the
harness: the Cortex-A7 in an RPi2 has **no ARMv8 crypto extensions**, so the
lattice-derived factor badly understates its AES cost — those cells are
unusable. XChaCha20 extrapolates most reliably (pure ARX, unaccelerated
everywhere).

#### H.7.3 NXP S32G3 — estimated, and the answer to "is it enough"

S32G399A = 8× Cortex-A53 @1.3 GHz (+ 4× lockstep Cortex-M7 @400 MHz that do
not run the V2X stack). No published PQC figures exist for it, so it is
estimated by bracketing both Pi anchors via integer-IPC×clock:
A7@0.9≈1.71, A53@1.3≈2.99, A72@1.5≈7.05 — one S32G3 core is ~1.75× faster
than an RPi2 core and ~2.36× slower than an RPi4 core.

Budget at 10 Hz BSM, 10 neighbours, software only:

| mode | tx/msg | rx/msg | chip-wide | single-thread tx | max tx rate |
|---|---|---|---|---|---|
| MODE_NORMAL | 0.21 ms | 1.92 ms | 0.20 / 8 cores (2%) | 0% of budget | 4819 Hz |
| MODE_SECURE | 72.98 ms | 2.60 ms | 0.99 / 8 cores (12%) | **73% of budget** | **13.7 Hz** |

Epoch beacon adds 3.07 ms/s (0.31% of a core) in both modes.

**Two separate constraints, and only reporting the chip-wide one is
misleading.** Receive work fans out across 8 cores; per-message signing
cannot — one BSM is signed by one thread. So for MODE_SECURE the binding
constraint is single-threaded signing at 73% of the 100 ms inter-message
budget, i.e. **27% margin, sustainable to 13.7 Hz**. Tight but real.

**vs. Raspberry Pi 4:** per core the S32G3 is ~2.4× slower (in-order 2-wide
A53 vs out-of-order 3-wide A72); with 8 cores vs 4 its aggregate throughput
is ~0.85× RPi4. So: *comparable overall, strictly worse on the
single-threaded critical path* — which is exactly where MODE_SECURE lives.
RPi4 signs a FALCON-1024 BSM in 29.75 ms (3.4× margin); S32G3 needs ~73 ms
(1.4× margin).

**HSE asymmetry.** The S32G3's Hardware Security Engine accelerates AES, ECC
(ECDSA/ECDH) and SHA, but **not lattice PQC**. So MODE_NORMAL gains
substantial headroom beyond the software numbers above, while MODE_SECURE
gets no help at all. The mode that is already cheap gets cheaper; the
expensive one does not.

**Verdict: yes, an S32G3 has enough power for this design as configured**,
including FALCON-1024 in MODE_SECURE at 10 Hz, with roughly 27% single-thread
margin. It is not comfortable, and it is the component to re-measure first on
real hardware, since it rests on an IPC-ratio estimate rather than a
measurement.

---

### H.8 Automotive PQC targets, constrained simulation, and two new defects (2026-08-05)

New modules: `benchmark/automotive_platforms.py` (target registry, provenance
tagged), `benchmark/constrained_sim.py` (hardware emulation via CPU quota).
`target_model.py` gains §6, effective BSM rate.

#### H.8.1 Target platforms — provenance is tracked per field

Three kinds of number now coexist and must never be mixed silently:
**published** (Paper 3's own measurements), **reported** (vendor/third-party
claims supplied to the project, not verified here), **estimated** (derived by
us from architecture+clock, always a bracket).

| platform | class | PQC | status in the model |
|---|---|---|---|
| Infineon AURIX TC4Dx | automotive MCU, 28 nm, 500 MHz | **native HW PQC**, ISO/SAE 21434, ASIL-D | **cannot be placed** — no per-op figures |
| NXP S32G274A | 4× A53 @1.0 GHz + HSE | HSE (AES/ECC/SHA), lattice in SW | modelled, NTRU anchor |
| NXP i.MX 9 | Cortex-A55 @1.7 GHz | EdgeLock, lattice in SW | noted, no figures |
| TI TM4C1294 | Cortex-M4F @120 MHz | software only | hybrid IKEv2 anchor |

**Two caveats recorded against the reported claims:**

1. *S32G274A NTRUEncrypt 0.28 ms / 2.24×10⁵ cycles* is **self-consistent**
   (2.24e5 / 0.28e-3 = 8.0×10⁸ ≈ the part's clock) and is used as a
   cross-check. But the accompanying *"66× faster than classical ECDH"*
   claim **does not reconcile**: it implies ECDH costs 18.5 ms on this part,
   where a P-256 scalar multiplication on a 1 GHz A53 is ~0.3–2 ms in
   software and far less via the HSE. Our own S32G3 ECDH estimate is
   0.28–0.42 ms. Do not reproduce the 66× figure without establishing what it
   was measured against.
2. *AURIX TC4Dx* is the most important missing datapoint in the whole
   analysis. Its software PQC performance would sit near Paper 3's TC375
   column scaled by clock — i.e. infeasible for per-message FALCON. The
   entire case for the part rests on its accelerator, and no per-operation
   figure for it was available.

#### H.8.2 Constrained simulation — the substitute for hardware we cannot buy

`constrained_sim.py` calibrates a Docker CPU quota so a chosen primitive
takes as long here as on the target, then emits a compose override.
For S32G3: FALCON-1024 sign 20.8 ms here → 72.98 ms target → **3.51×
slowdown → 0.285 CPUs/container**.

Reproduced: per-operation CPU time, and therefore every timing-dependent
downstream behaviour (event-loop blocking, queue growth, effective BSM rate,
IDS latency). **Not** reproduced: microarchitecture (quota time-slices a fast
OoO x86 core, it does not become an in-order A53), ISA crypto acceleration
(AES-NI vs ARMv8 vs HSE), and **hardware PQC accelerators — so no TC4Dx
result can come from this harness.** Lattice PQC is the most trustworthy
thing to emulate (no ISA acceleration anywhere); AES/ECC the least.

Calibration caveat: FALCON signing is rejection-sampling based and genuinely
variable — measured 15.9 / 16.3 / 20.8 / 25.4 ms across runs on the same
host. Calibrate from a long-run median, not a single measurement.

#### H.8.3 DEFECT — unintended secure-mode BSM rate sag

`vehicle.py:202-214` runs:

```
interval_s = self._generator.next_interval_s   # from REPLAY cadence, not mode-aware
msg = self._generator.generate()
payload = sign_and_encrypt(...)                # BLOCKING, 73 ms on S32G3
await self._redis.publish(...)
await asyncio.sleep(interval_s)                # does NOT subtract signing time
```

The period is `sign + interval`, not `interval`. Nothing throttles
deliberately; the rate sags as a side effect.

| platform | secure sign | period | effective Hz | drop | event loop blocked |
|---|---|---|---|---|---|
| this laptop (measured) | 21.03 ms | 121.0 ms | 8.26 | 17.4% | 17.4% |
| NXP S32G3 (est) | 72.98 ms | 173.0 ms | **5.78** | **42.2%** | 42.2% |
| NXP S32G274A (est) | 94.88 ms | 194.9 ms | 5.13 | 48.7% | 48.7% |
| Raspberry Pi 4 (pub) | 29.75 ms | 129.8 ms | 7.71 | 22.9% | 22.9% |
| Raspberry Pi 2 (pub) | 132.82 ms | 232.8 ms | 4.30 | 57.0% | 57.0% |

**Two distinct consequences:**

1. **Rate sag.** Safety-message frequency silently halves on an S32G3
   *exactly when an attack is in progress* — the worst possible moment.
2. **Event-loop blocking.** `sign_and_encrypt()` is a synchronous call inside
   an asyncio loop, so it also blocks **reception and IDS inference** for
   ~42% of wall-clock on an S32G3. Inbound BSMs queue behind our own signing.

Only a 17% effect on this laptop, which is why neither Docker run surfaced
it. Reproduce with `constrained_sim.py`.

#### H.8.4 Known cost — MODE_SECURE fragments the MTU

MODE_SECURE wire payload is 6,509 B vs 1,953 B (3.3×), which fragments into
**5 datagrams** on a 1500 B Ethernet MTU and still fragments on CAN-XL
(2048 B). The TI TM4C1294 hybrid IKEv2 precedent deliberately kept its +42%
traffic growth *under* the MTU to avoid exactly this. We are far past it.
Not a defect — a consequence of FALCON-1024 signatures plus hybrid KEM
material — but it belongs in the paper as a stated cost.

#### H.8.5 Identity-key rotation — blocking finding before implementing option (c)

Proposal under consideration: pre-generate identity keypairs and rotate every
3–4 epochs (30–60 s). **Before implementing, note that
`network_controller.py` maintains TWO blacklists:**

- `_blacklist`, keyed by `sender_id` (a string) — survives key rotation
- `_sig_pub_blacklist`, keyed by `sig_pub` (bytes) — **does not**

The sig_pub blacklist exists precisely to catch an attacker that changes its
claimed `sender_id` (the Sybil case). Rotating identity keys every 30–60 s
would let a blacklisted attacker escape it by rotating, defeating the
Sybil-resistant half of blacklisting. Blacklist TTL vs rotation period must
be reconciled before any rotation ships.

**Which key should rotate:** not the FALCON-512 beacon key. That key is the
root of trust — it endorses the current ECDSA identity each epoch, which is
what bounds a future P-256 break to ≤15 s. If the root rotates there is
nothing stable to anchor to. The rotatable keys are **ECDSA** (already
endorsed by the beacon) and **FALCON-1024**; for the latter the beacon would
need extending to endorse it too, which it currently does not.

Cost on S32G3: FALCON-1024 keygen ≈ 326–396 ms. Pre-generation moves it off
the critical path only if it genuinely runs concurrently.

**Verified 2026-08-05: `pqcrypto` DOES release the GIL during FALCON keygen.**
Measured by spinning a Python counter thread across a 170 ms keygen: it
logged 2,386,221 ticks during the keygen vs 2,501,334 over an equal idle
period — i.e. ~95% of normal progress, so the interpreter is not blocked.
A `run_in_executor` background pre-generation is therefore viable and will
NOT reintroduce H.8.3's event-loop stall. (Note this also means the *signing*
path could be moved off the event loop the same way — see H.8.3 fix option.)

**Status: ~~NOT IMPLEMENTED, awaiting decision.~~ SUPERSEDED — see below.**

**RESOLVED (H.75.1, 2026-08-14). Both halves shipped, and the further step was
evaluated and declined on measured grounds.** This marker sat as "awaiting
decision" for nine days after the work it describes had already landed; it was
found by an audit, not by anything failing.

What is in the code today:

| what | where |
|---|---|
| FALCON keygen off the event loop | `vehicle/network_controller.py:520` — `run_in_executor(None, prepare_identity_rotation)` |
| **signing** off the event loop (the parenthetical above) | `vehicle/vehicle.py:280` — `run_in_executor(None, sign_and_encrypt, ...)` |
| FL client off the event loop | `vehicle/vehicle.py:715`, `attacker/attacker.py:396` |
| keygen is a boot cost, not per-epoch | `_identity_cache` in `crypto_switch.py:227` — one keypair per key_type per process |
| generation outside the lock | `crypto_switch.py:341` — only the staging write is locked |

**Pre-generating a spare keypair: CONSIDERED AND REJECTED**, with the reason
recorded at `network_controller.py:514-517`:

> even at per-beacon rotation the duty cycle is 2.6-4.0% of one core on S32G3,
> so staging on demand is sufficient and keeps one fewer private key resident
> in memory.

**So the answer to "do we need background keygen under an S32G-class
constraint" is no, and the current design is already better than this section
implied.** FALCON-1024 keygen is ~79 ms on the dev host and ~400 ms on
S32G-class silicon [R]; it is already off the loop, already staged ahead of the
beacon that endorses it, and at a 2.6-4.0% duty cycle it is not a constraint.
Pre-generation would add a second resident private key for no measured gain.

**Process note.** A status marker that describes work as pending after it has
shipped is the same class of defect as a setting that exists in two places: the
record and the reality disagree, and nothing checks. No test is proposed for
this — the fix is to close markers when the work lands.

---

### H.9 AURIX proxy, cadence fix, and the rotation design (2026-08-05)

#### H.9.1 AURIX represented by TC3x (confirmed decision)

No per-operation PQC figures exist for the TC4Dx, so the AURIX family is
represented by **TC3x — Paper 3's own published Aurix TC375 LK column** —
clock-scaled 300 → 500 MHz (same family, so clock scaling is defensible in a
way cross-architecture scaling never is). `aurix_tc4dx_software_bound()`.

| primitive | TC375 (published) | TC4Dx software bound |
|---|---|---|
| FALCON-512 sign | 2338.48 ms | 1403.09 ms |
| FALCON-1024 sign | 5121.28 ms | 3072.77 ms |
| FALCON-1024 verify | 54.01 ms | 32.41 ms |
| Kyber768 encap | 80.58 ms | 48.35 ms |
| Kyber1024 encap | 121.05 ms | 72.63 ms |

**Framing this correctly matters.** These model the TC4Dx's *software* PQC
path and give it **no credit for its hardware PQC accelerator**, which is the
part's entire value proposition. They are a **worst-case lower bound on the
part, not a prediction of it.** Concluding "the TC4Dx is infeasible" from
this table would be as wrong as claiming it is fast. The accelerator's
throughput remains the single most valuable missing datapoint in the whole
analysis.

#### H.9.2 Handling the unreconciled S32G274A claim

Recommendation for the paper: **cite the 0.28 ms / 2.24×10⁵-cycle NTRUEncrypt
figure, drop the "66× faster than ECDH" comparison.** The former is
self-consistent and checkable; the latter implies ECDH costs 18.5 ms on a
1 GHz A53, which contradicts both standard figures (~0.3–2 ms in software)
and our own S32G3 estimate (0.28–0.42 ms). Reproducing it invites exactly the
kind of challenge that is easy to avoid by simply not making the claim.

#### H.9.3 FIXED — BSM cadence is now explicit and mode-aware

H.8.3's rate sag is resolved. Confirmed specification: **MODE_NORMAL 0.1 s
(10 Hz); MODE_SECURE 0.5 s (2 Hz) — throttling in secure mode is intended
and acceptable.**

`common/constants.py` gains `SECURE_MODE_MIN_INTERVAL_S = 0.5`.
`vehicle.py`'s generation loop now:

1. reads `current_mode` **once** per cycle, so a mid-cycle switch cannot pair
   a normal-mode interval with a secure-mode signature;
2. applies `max(replay_interval, SECURE_MODE_MIN_INTERVAL_S)` in secure mode;
3. sleeps `interval − elapsed`, so the true period is `interval` rather than
   `sign + interval`.

Before the fix the cadence was emergent and hardware-dependent (5.78 Hz on
S32G3, 4.30 Hz on RPi2, 8.26 Hz on this laptop). It is now hardware
independent: with a 0.5 s interval, a 73 ms S32G3 signature occupies 14.6% of
the period instead of 42%.

`tests/test_phase13_bsm_cadence.py` — **9 checks, all passing.** It simulates
both the old and fixed loops rather than asserting on constants, because the
old bug was only ~17% wrong on a laptop and would have passed a
constants-only check. Test [5] confirms the old period was exactly
`sign + interval` (5.45 Hz) while the fixed loop holds 2.00 Hz.

> Test-authoring note: the first draft scaled all intervals by 10× for speed
> and reported three FALSE failures — `SECURE_MODE_MIN_INTERVAL_S` is a fixed
> 0.5 s and does not scale with the test's units, and 10 ms sleeps fall inside
> Windows' ~15 ms timer granularity. The fix was correct throughout; the test
> was wrong. Recorded because a scaled-time test that silently mis-scales a
> constant is an easy trap to re-enter.

#### H.9.4 STILL OPEN — event-loop blocking

`sign_and_encrypt()` remains a synchronous call inside the asyncio loop, so it
still blocks reception and IDS inference — now 14.6% of wall-clock on an
S32G3 rather than 42%, but not zero.

The fix is `run_in_executor`, and it is viable: **`pqcrypto` releases the
GIL** (verified H.8.5). But it introduces genuine concurrency into
`crypto_switch.py`, whose `_epoch_cache` and `_identity_cache` module globals
are currently only ever touched from one thread. The beacon timer also calls
`_get_epoch_material()`. Two threads racing there would not corrupt state
(dict ops are GIL-atomic) but could arm two epochs where one was intended.

**Not implemented.** It needs a `threading.Lock` around epoch material access
in `crypto_switch.py` — a change to a frozen shared contract, which warrants
explicit sign-off rather than a drive-by edit.

#### H.9.5 Identity rotation — beacon endorsement resolves H.8.5, with one addition

Confirmed design: the FALCON-512 beacon will endorse the FALCON-1024 key in
addition to the ECDSA key.

**This does fix the blacklist-evasion problem, but only together with a
second change.** Endorsement alone does not help — what defeats evasion is
blacklisting the *stable root* rather than the *rotating leaf*:

| | current | after |
|---|---|---|
| blacklist key | per-message `sig_pub` (rotates) | FALCON-512 beacon pub (stable) |
| evasion by rotation | **possible** | not possible |

Required changes:

1. `make_epoch_beacon()` — extend the signed statement from
   `ecdsa_pub + kem_ct + epoch_id` to include `falcon1024_pub`.
2. `verify_epoch_beacon()` — verify over the extended statement.
3. Receivers cache `beacon_falcon512_pub → {ecdsa_pub, falcon1024_pub}`.
4. `_sig_pub_blacklist` re-keyed to the beacon's FALCON-512 public key;
   on receipt, resolve the message's `sig_pub` to its endorsing beacon key
   before the blacklist check.
5. Rotation must be **aligned to beacon emission** — rotate, then immediately
   emit a beacon endorsing the new keys. Otherwise there is a window in which
   peers hold no endorsement for the new key and must either reject it
   (availability loss) or accept it unendorsed (defeating the mechanism).

The FALCON-512 beacon key itself must **never** rotate: it is the root, and a
rotating root has nothing to anchor to.

**Is background pre-generation still needed? Only for FALCON-1024.**

| key | keygen on S32G3 | rotates? | pre-generate? |
|---|---|---|---|
| FALCON-512 beacon | ~110–136 ms | **never** | no — once at boot |
| ECDSA | ~0.05–0.08 ms | every 3–4 epochs | no — inline, negligible |
| FALCON-1024 | ~326–396 ms | every 3–4 epochs | **yes** |

At 3–4 epochs (30–60 s) a 400 ms FALCON-1024 keygen is only ~1% duty, but as
a single blocking event it would stall the loop for 400 ms — four times worse
than the per-message signing problem H.9.4 is about. Since the GIL is
released, `run_in_executor` pre-generation removes it entirely. ECDSA at
~0.08 ms needs nothing.

**Status: designed, NOT implemented, awaiting go-ahead.**

---

### H.10 Applied fixes and the paper reference (2026-08-05)

#### H.10.1 Paper-facing documentation

`benchmark/METRICS_FOR_PAPER.md` consolidates every figure with a
**provenance tag** — [M] measured by us, [P] published in Paper 3, [R]
reported/unverified, [E] estimated by us. It states up front the five claims
we can defend and the two we cannot ("we beat Paper 3's latency" and
"our 95.64% beats their 88.7%"). Written to be the single source when drafting.

Applied from H.9.1/H.9.2: AURIX modelled via TC3x with mandatory worst-case
framing; the S32G274A NTRU anchor kept, the unreconcilable "66× faster than
ECDH" claim dropped with the reasoning recorded.

#### H.10.2 FIXED — the epoch beacon was write-only

Found while wiring H.9.5: `EPOCH_BEACON_CHANNEL` had a **publisher and no
subscriber**. `verify_epoch_beacon()` was reachable only from tests. The
mechanism that bounds a future ECDSA break to one ≤15 s epoch — a headline
security property of Phase 8b — **was inert at runtime from the day it
shipped.**

Fixed in `vehicle.py`: the reception loop now subscribes to
`EPOCH_BEACON_CHANNEL` and `_handle_epoch_beacon()` verifies each beacon and
records its identity binding. Beacons from self are ignored.

This is why H.9.5's endorsement change would otherwise have been cosmetic: a
beacon nobody reads cannot bind anything.

#### H.10.3 FIXED — beacon endorses FALCON-1024; blacklist keys on the root

`crypto_switch.py`:
- `make_epoch_beacon()` — statement extended from
  `ecdsa_pub + kem_ct + epoch_id` to
  `ecdsa_pub + falcon1024_pub + kem_ct + epoch_id`; beacon dict gains
  `falcon1024_pub`. Concatenation stays unambiguous because every component
  is fixed-width for a given parameter set; a comment records that this must
  become length-prefixed if that ever stops being true.
- `verify_epoch_beacon()` — verifies over the extended statement. A
  pre-H.10 beacon (no `falcon1024_pub`) is **rejected deliberately**;
  accepting it would leave the secure-mode identity unendorsed. **Wire-format
  change — all containers must be rebuilt together.**
- `beacon_identity_binding()` (new) — returns
  `{root, ecdsa, falcon1024}` only for a beacon that verifies, so a forged
  beacon can never poison the identity map.

`network_controller.py`:
- `_identity_root: Dict[bytes, bytes]` — rotating leaf key → stable FALCON-512 root.
- `note_beacon_binding()`, `_blacklist_key()` (new).
- `is_sig_pub_blacklisted()` / `blacklist_sig_pub()` now key on the resolved
  root, **falling back to raw `sig_pub` when no beacon has been seen**. That
  fallback is what makes this safe to ship ahead of rotation: with no beacon,
  behaviour is byte-for-byte what it was.

`tests/test_phase13_beacon_binding.py` — **17 checks, all passing**, real
crypto throughout. Test [5] is the actual proof: an identity blacklisted via
its ECDSA key stays blacklisted after rotating both leaf keys. Test [6]
confirms no collateral blacklisting of unrelated vehicles; [7] confirms the
no-beacon fallback.

#### H.10.4 Test suite

| file | checks | result |
|---|---|---|
| `test_phase13_bsm_cadence.py` **(new)** | 9 | PASS |
| `test_phase13_beacon_binding.py` **(new)** | 17 | PASS |
| all other phase tests | — | PASS |
| `test_phase7_fl_lifecycle.py` | — | FAIL (pre-existing, stale Keras-era, H.6 item 7) |

#### H.10.5 Still deliberately NOT implemented

1. **`run_in_executor` for `sign_and_encrypt`** (H.9.4) — needs a decision on
   locking `crypto_switch.py`'s module globals.
2. **Identity-key rotation itself** — the machinery now supports it safely;
   the rotation timer and pre-generation strategy are still open.

---

### H.11 Executor dispatch, state locking, and identity rotation (2026-08-05)

Confirmed decisions: option **B** for both the signing stall (executor +
scoped lock) and identity rotation (async keygen at rotation time, **no
pre-generation**).

#### H.11.1 The problem being fixed

`sign_and_encrypt()` was a synchronous C call inside `_generation_loop`, an
asyncio coroutine. asyncio is cooperatively scheduled on one thread, so while
it ran **nothing else in the vehicle progressed** — reception, IDS inference,
the FL client and the beacon timer all froze. In MODE_SECURE that is a
FALCON-1024 signature: ~17 ms here, ~73 ms on S32G-class silicon. After the
H.9.3 cadence fix it was 14.6% of wall-clock, down from 42%, but not zero.

Observable symptom: detection latency spiking exactly during an attack, plus
a burst of queued messages processed late — which can itself look like
anomalous traffic to the IDS.

#### H.11.2 Fix and why it works

`vehicle.py` dispatches signing via `run_in_executor`. This is only a real fix
because **`pqcrypto` releases the GIL** (measured, H.8.5: 2,386,221 counter
ticks during a 170 ms keygen vs 2,501,334 over an equal idle period, ~95% of
normal progress). Without that the work would merely be deferred, not
parallelised.

#### H.11.3 The concurrency it introduces, and the guard

Moving signing to a worker thread means `crypto_switch.py`'s module globals —
`_identity_cache`, `_epoch_cache`, `_epoch_counter` — are touched from two
threads: the executor (signing) and the event loop (beacon timer, reception).
Both `_get_epoch_material()` and `_get_identity_keypair()` are check-then-act.

**This race was measured, not assumed.** With the lock neutralised, 16 threads
signing simultaneously produced **16 distinct epochs and an epoch counter of
16**; with the lock, exactly 1 and 1. So the unguarded failure mode was not
theoretical or rare — it was total. Each duplicate epoch is a wasted hybrid
key agreement and a silent violation of the "one epoch per 10–15 s" property
the beacon asserts.

`_state_lock = threading.RLock()` guards those caches. **RLock** because
`_get_epoch_material()` calls helpers that re-enter it.

**Scope rule, and it matters:** the lock is held *only* around cache
reads/writes — never around signing or key generation. Signing needs no shared
state once it holds its epoch material and keypair tuple; FALCON keygen takes
~400 ms on target hardware. Serialising either would reintroduce the exact
stall this change removes. The locked region in `_get_epoch_material()` does
include the hybrid key agreement (~0.3 ms measured), which is short enough to
be safe.

`sign_and_encrypt()` needed no change: it already binds `(pub, priv)` as one
tuple from `_get_identity_keypair()`, so a rotation landing mid-signature
cannot split the pair.

#### H.11.4 Identity rotation — implemented, no pre-generation

`crypto_switch.rotate_identity_keys()` rotates **ECDSA and FALCON-1024 only**
and **raises `ValueError` if asked to rotate `falcon512`** — that key is the
identity root the beacon signs with, and a rotating root has nothing to anchor
to (H.9.5).

Generation happens **outside** the lock; only the swap is locked. If two
rotations race, generation is wasted but the swap stays atomic and no signer
observes a torn pair.

**Rotation is driven from the beacon loop, not its own timer.** Every
`IDENTITY_ROTATION_MIN/MAX_BEACONS` (3–4, randomized per cycle → 30–60 s at a
10–15 s beacon interval) the loop rotates and then publishes on the very next
line. This closes the window in which peers would hold no endorsement for the
new keys and would have to either reject them (availability loss) or accept
them unendorsed (defeating the mechanism). A failed rotation is logged and
swallowed — the existing keys stay valid and endorsed, so continuing is
strictly safer than killing the beacon loop.

**Pre-generation was evaluated and rejected.** At 3–4 beacons the duty cycle
is ~0.9%; the only thing a pre-generated spare buys is instant rotation
latency, which nothing here needs, while keeping an extra private key resident
in memory — which cuts against the reason for rotating at all. Revisit only if
emergency re-keying on compromise detection is ever added.

#### H.11.5 Residual issues — none blocking

- Executor threads are the default `ThreadPoolExecutor`, shared with any other
  `run_in_executor` caller. At 2 Hz secure / 10 Hz normal with one signature
  in flight at a time, saturation is not plausible.
- A rotation and a signature can overlap; test [7] signs continuously across
  three live rotations and every message still verifies.
- `_identity_root` in `network_controller.py` grows unboundedly as peers
  rotate (2 entries per peer per rotation). At 30–60 s rotation and a 10-vehicle
  fleet that is ~40 entries/minute of ~1 KB each — hours before it matters, but
  it has **no eviction policy**. Worth a TTL if runs ever get long.

#### H.11.6 Tests

`tests/test_phase14_concurrency_rotation.py` — **18 checks, all passing**,
real crypto throughout. Deliberately hammers the module from 16 threads, since
a single-threaded test would pass whether or not the lock existed. Test [7]
covers signing across live rotations; [8] covers the executor path end to end.

**Discriminating power verified**: the lock was neutralised and test [2]'s
condition re-run, confirming 16 epochs vs 1. A concurrency test that cannot
fail is worthless, so this was checked rather than assumed.

| file | checks | result |
|---|---|---|
| `test_phase13_bsm_cadence.py` | 9 | PASS |
| `test_phase13_beacon_binding.py` | 17 | PASS |
| `test_phase14_concurrency_rotation.py` **(new)** | 18 | PASS |
| all other phase tests | — | PASS |
| `test_phase7_fl_lifecycle.py` | — | FAIL (pre-existing, stale Keras-era) |

---

### H.12 Per-message key agreement — epoch caching removed from the message path (2026-08-05)

Confirmed requirement: in both modes, **ECDSA, ECDH, AES, XChaCha20 and Kyber
are all per message. Only the beacon is per epoch.**

#### H.12.1 One premise corrected first

The request stated FALCON signatures were "once per epoch" in secure mode.
They were not — `sign_and_encrypt()` has always called `_sign()` on every
message, so FALCON-1024 signing was already per-message. Verified in code
before changing anything.

What *was* per-epoch is the **sender's key agreement**: `sign_and_encrypt()`
called `_get_epoch_material(mode)`, which cached the ECDH ephemeral + Kyber
encapsulation for a randomized 10-15 s window (Phase 8b). That is what
changed.

#### H.12.2 The change

`sign_and_encrypt()` now calls `_agree_key_sender_fresh(mode)` directly. Three
reasons, in order of weight:

1. **Forward secrecy per message, not per epoch.** A compromised key exposed
   up to 15 s of traffic; now it exposes one message.
2. **Symmetry with the receive path.** `_agree_key_receiver()` never cached —
   it has always run fresh on every inbound message. The asymmetry meant
   sender and receiver did different work for the same message, which made the
   cost model needlessly confusing.
3. **The cost that motivated the cache no longer matters.** Measured below.

`_get_epoch_material()` survives with a docstring marking it **BEACON-ONLY**,
because re-attaching it to the message path would silently undo (1).

#### H.12.3 Measured cost

| | key agreement | whole message | agreement as % |
|---|---|---|---|
| MODE_NORMAL | 0.308 ms | 0.425 ms | 72.6% |
| MODE_SECURE | 0.538 ms | 24.883 ms | **2.2%** |

Component profile (secure): ECDH keygen 0.023, ECDH exchange 0.057, pubkey
serialize 0.009, ML-KEM-1024 encapsulate 0.307, HKDF 0.015 → 0.375 ms total.

So in secure mode the change is ~2% of message cost — noise against a 15.9 ms
FALCON-1024 signature that now runs off the event loop anyway (H.11). In
normal mode it is the dominant term of a message that is itself sub-millisecond.
On S32G3 this adds roughly 1.4 ms/message normal and 1.8 ms secure — ~1.4% of
one core at 10 Hz.

> **Two measurement errors made and corrected while producing this table.**
> First draft interleaved the agreement and whole-message timings, reporting
> secure agreement at 1.264 ms against a profiled 0.375 ms — each cheap
> measurement was absorbing cache effects from the 21 ms FALCON signature
> before it. Second draft switched to median and produced an *impossible*
> reading: agreement (0.676 ms) larger than the message containing it
> (0.460 ms). Fixed by measuring in separate batches with **min-of-N**, the
> standard microbenchmark estimator, plus an assertion that the ratio is
> below 100% — a self-check that would have caught both errors immediately.

#### H.12.4 Three test suites were asserting the old contract

`test_phase8_pqc_crypto.py`, `test_phase8b_crypto_refinements.py` and
`test_phase14_concurrency_rotation.py` all failed after the change, correctly:
they asserted "key material is REUSED within the same epoch". All three were
inverted to assert freshness.

`test_phase14` needed **re-targeting, not inverting**. Its concurrency check
drove the epoch race through `sign_and_encrypt()`; since the message path no
longer touches epoch material, that would have tested nothing. It now drives
`_get_epoch_material()` directly — the race still exists there, reached by the
beacon timer — and a new `[2b]` asserts that concurrent *signing* gets 16
distinct key materials and arms zero epochs.

New: `tests/test_phase15_per_message_crypto.py`, **23 checks**, verifying
unique kem_ct / eph_pub / nonce / signature per message in both modes, a
stable `sig_pub` (identity, not ephemeral), zero epochs armed by signing, and
that the beacon still behaves per-epoch.

---

### H.13 test_phase7_fl_lifecycle.py ported to PyTorch (2026-08-05)

Resolves H.6 item 7. The file had been failing since the Phase 10/11
migration and was excluded from recorded counts rather than fixed — which is
precisely how it rotted unnoticed.

Rewritten against the real PyTorch APIs, scoped to **lifecycle only** so it
does not duplicate `test_phase11_fl_pytorch.py` (state_dict, FedProx, Krum,
Stage 1 frozen, replay buffer). **22 checks, all passing.**

Three things the port surfaced:

1. **`load_initial_model()` needs `stage2_classes_*.json`, not just the
   `.pt`** — it reads the class list to size the output layer. Copying only
   the weights raises `FileNotFoundError`.
2. **`save_checkpoint()` does not raise on a mismatched update.** It catches
   everything and logs "continuing without it", deliberately, so a bad
   checkpoint cannot kill the server mid-session. The old test asserted a
   raise, which was testing the wrong property. The assertion is now that the
   **existing checkpoint survives intact** rather than being half-overwritten.
3. **`fit()` returns weights ENCRYPTED for the wire** (Phase 8b Decision 3,
   `common/fl_crypto.py`) — a single opaque uint8 array, not a per-tensor
   list. Comparing it against plaintext weights is a shape error. The test now
   unwraps via `unwrap_from_wire()`, which doubles as a standing check that FL
   updates really are encrypted in transit.

Dropped: the old Section 6 localhost-gRPC test, already disabled by default
because it hung in this environment. Real multi-container wiring is validated
by `docker compose up`.

#### H.13.1 Full suite green

**First time every suite passes.** Twelve files, no known failures.

| file | checks |
|---|---|
| `test_phase15_per_message_crypto.py` **(new)** | 23 |
| `test_phase7_fl_lifecycle.py` **(ported)** | 22 |
| `test_phase14_concurrency_rotation.py` | 21 |
| `test_phase13_beacon_binding.py` | 17 |
| `test_phase13_bsm_cadence.py` | 9 |
| `test_phase1/6/8/8b/10/11/12` | — (all pass) |

---

### H.14 Bounded identity retention (K=5) + per-beacon rotation (2026-08-05)

Confirmed decisions: `IDENTITY_ROOT_MAX_GENERATIONS = 5`, and identity
rotation on **every** beacon rather than every 3-4.

#### H.14.1 Bounded retention

`network_controller` gains `_root_generations: Dict[bytes, deque(maxlen=K)]`.
Each entry is the tuple of leaf keys one beacon endorsed; when the ring
overflows, that generation's leaves are deleted from `_identity_root`.

The trap this design has to avoid, and which the test targets directly:
`deque(maxlen=K)` discards its oldest entry **silently** on append. Capture
the evicted generation *before* appending, or the ring stays capped while the
dict it exists to bound grows forever — a cache that looks bounded and is not.

| fleet | before (unbounded) | after (constant) |
|---|---|---|
| 10 peers | 70 MB/day | **188 KB** |
| 50 peers | 353 MB/day | **940 KB** |
| 200 peers | 1.4 GB/day | **3.7 MB** |

Eviction is safe by construction: the blacklist lookup falls back to raw
`sig_pub`, i.e. pre-H.9.5 behaviour. It can weaken rotation-proofing for an
old key, never break correctness. Added `identity_binding_stats()` so a real
run can *prove* the cap holds rather than assuming it.

#### H.14.2 Per-beacon rotation, and how it interacts with K

Rotation now runs on every beacon, cutting the useful lifetime of a
compromised per-message key from 30-60 s to **10-15 s**.

Cost: FALCON-1024 keygen moves from ~0.9% to **2.6-4.0% of one core** on
S32G3 — still on the executor, so it costs no responsiveness. Pre-generation
remains unnecessary at this duty cycle.

**These two decisions interact, and the interaction is worth recording.**
Under the old 3-4 beacon cadence, K=5 was dead weight: it covered 150-300 s
against a 60 s blacklist TTL. Under per-beacon rotation the sizing rule

    K >= ceil(BLACKLIST_TTL_SECONDS / min_beacon_interval) = ceil(60/10) = 6

makes K=5 **marginally short**:

| K | coverage | vs 60 s TTL |
|---|---|---|
| 3 | 30-45 s | 30 s gap |
| **5** | **50-75 s** | **10 s gap at fastest rotation** |
| 6 | 60-90 s | covers |
| 7 | 70-105 s | covers, with margin |

So at the fast end of the beacon jitter there is a ~10 s window in which a
*replayed* message signed with a rotated-out key can no longer be resolved to
its blacklisted root, and falls back to raw `sig_pub`. This only matters for
replayed traffic (live traffic always uses the current generation, which is
always retained), and the degradation is safe. K=5 is retained by explicit
choice; **raise to 6-7 to close it**, at a cost of 38 KB / 75 KB per 10 peers.

#### H.14.3 Tests

`tests/test_phase16_identity_eviction.py` — **23 checks, all passing**.
Section [2] drives 200 rotations to catch the silent-unbounded-growth failure;
[4] proves a blacklist survives rotation inside the window and degrades safely
outside it; [5] proves per-peer independence at 50 roots; [6] proves repeated
beacons do not flush history; [7] runs the assertions against the *real*
`LocalNetworkController`, so the test's mirrored logic cannot drift from it
undetected.

`test_phase14`'s cadence assertion was updated from "3-4 beacons" to "every
beacon".

**Full suite: 13 files, all passing.**

---

### H.15 Crypto hardening — downgrade, replay, wire version, forward gap (2026-08-05)

Confirmed decisions from the H.13 audit: **downgrade → option B**, **replay →
option A**, **PKI → option D (document)**, **shared network keys → option C
(document)**, plus wire-format skew and the rotation forward gap. **K raised
5 → 9.**

`WIRE_FORMAT_VERSION = 3` in `message_schema.py`. Both the envelope and the
beacon carry it; a mismatch is rejected with an ERROR-level log naming both
versions. This is the diagnostic that did not exist when H.10 changed the
beacon shape and a mixed fleet would simply have seen everything fail.

#### H.15.1 Downgrade gate (option B — asymmetric)

`_verify_and_decrypt_impl()` now rejects `MODE_NORMAL` traffic when the
receiver is in `MODE_SECURE`. Escalation finally constrains what a vehicle
**accepts**, not only what it sends — previously an attacker never had to pay
the PQC cost, which undercut the crypto-agility claim.

The asymmetry is deliberate and load-bearing: a normal-mode receiver still
accepts secure traffic. A symmetric "modes must match" rule would black out
peers for the whole 20–40 s revert window, when vehicles are legitimately in
mixed modes — i.e. during an attack, exactly the wrong moment.

#### H.15.2 Replay gate (option A — signed timestamp)

Every envelope carries `ts` (ms, 8-byte big-endian **inside the signed blob**)
and is rejected outside ±`REPLAY_MAX_AGE_S` (30 s). Verified: rewriting `ts`
to "now" on a captured message fails the signature, so the bound cannot be
shifted.

Checked **before** signature verification, so a flood of stale replays costs a
subtraction rather than a FALCON-1024 verify.

**Honest scope: this bounds replay, it does not eliminate it.** A message can
still be replayed freely inside the 30 s window; a seen-nonce cache would be
needed for exactness, and was rejected for reintroducing the unbounded-memory
problem H.14 just fixed. 30 s sits under `BLACKLIST_TTL_SECONDS` (60) so a
replay can never outlive the blacklist entry covering its sender. Requires
NTP-class clock sync — stated as a deployment assumption.

#### H.15.3 Forward gap — two-phase rotation

H.14 activated new keys and *then* beaconed them, leaving a window where a
vehicle signed with a key peers could not resolve to its root; anything in
that window fell back to raw `sig_pub`, so a blacklisted-by-root sender
briefly looked clean.

Rotation is now **prepare → beacon → commit**:

- `prepare_identity_rotation()` generates and **stages** keys without
  activating them (outside the lock; only the staging write is locked)
- `make_epoch_beacon()` endorses **staged** keys via
  `peek_identity_for_beacon()`, falling back to active ones
- `commit_identity_rotation()` activates, and only runs after the beacon is out

Peers therefore always hold a binding before the first message that needs it.
`rotate_identity_keys()` survives for tests, documented as **not for
production** since calling it directly reopens the gap.

#### H.15.4 K = 9

| K | coverage | vs 60 s TTL |
|---|---|---|
| 5 | 50–75 s | 10 s gap at fastest rotation |
| **9** | **90–135 s** | **covered across the whole jitter range** |

Steady-state cost 347 KB at 10 peers, 6.8 MB at 200 — still constant, still
trivially under the 2 GB container limit.

#### H.15.5 Documented, not fixed (options D and C)

- **No PKI.** `sig_pub` is self-certifying; a fresh FALCON-512 root is a fresh
  vehicle. The beacon binds leaves to a root but nothing binds a root to a
  real vehicle. This is an open problem in V2X generally; most work assumes an
  external PKI. Stated as scope, not solved.
- **Shared network keys.** Every vehicle holds the same ECDH/Kyber private
  keys, so any fleet member — including the attacker container — can decrypt
  all BSM traffic and all FL updates. This is not a defect: broadcast V2X has
  no insider confidentiality by construction. Integrity and authenticity are
  the achievable goals, and they hold.

#### H.15.6 Tests

`tests/test_phase17_hardening.py` — **26 checks, all passing.** Covers all
four gates, including that `ts` is genuinely authenticated (not merely
present) and that a message signed *during* staging still uses the old,
already-bound key.

Two existing suites needed updating, both stale-assertion rather than
regression:

- `test_phase16` asserted `K == 5`; now asserts `K == 9` plus the sizing rule
  `K * min_beacon_interval >= BLACKLIST_TTL_SECONDS`, so the constant can no
  longer drift out of spec silently.
- `test_phase8`'s `<50 ms/msg` budget gate was **mean-based and fragile**.
  FALCON signing is rejection-sampling based and this host measured
  15.9 / 16.3 / 20.8 / 25.4 ms for the identical operation (H.12), so ordinary
  noise could fail it and look like a crypto regression. Now times each
  message individually, reports the mean, and **gates on the median**.

---

### H.16 Downgrade gate reworked — trust, not observation (2026-08-05)

The first real run of the H.15 code (`docker-logs-dockercomposestandard.csv`,
10 vehicles, 4m49s) showed the H.15.1 downgrade gate was **wrong**, and the
run is the only reason it was caught. Confirmed fix: **option A**.

#### H.16.1 What the run showed

| | run 2 (pre-H.15) | run 3 (H.15) |
|---|---|---|
| duration | 15m55s | 4m49s |
| Stage 2 reached | 2,154 | **8** |
| Stage 1 only | 447 | 42 |
| subtype named | 67.4% | **0%** |
| `DOWNGRADE REJECTED` | n/a | **1,833** |

Run length does not explain it: run 3 was 3.3x shorter but produced ~80x
fewer Stage-2 messages after normalising. Window fill levels collapsed —
18 verdicts stalled at 1/15, 5 at 2/15.

Causal chain: an escalated vehicle discarded every MODE_NORMAL message →
those messages never reached the IDS → per-sender windows never reached
WINDOW_SIZE=15 → Stage 2 never ran → every verdict was `unknown`. Detection
collapsed during precisely the incidents escalation exists to handle.

The H.13 analysis predicted option B would avoid a "fleet split". It avoids
the *mutual* blackout, but the surviving one-way blackout is severe enough to
break windowing, because reverts are randomized 20-40 s and uncoordinated, so
the fleet sits in mixed modes much of the time.

#### H.16.2 The fix

A downgraded message is now **marked, not discarded** — the downgrade gates
**trust**, not **observation**. This follows the precedent already set by the
Section 6.3 decision ("gates network actions only — IDS intake is never
gated"), which existed for exactly this failure mode.

- `_verify_and_decrypt_impl()` returns `(msg, sig_pub, downgraded)`.
- New `verify_and_decrypt_full()`. The two existing entry points keep their
  frozen contracts (`verify_and_decrypt` → dict, `verify_and_decrypt_with_identity`
  → 2-tuple), so no existing caller or test changed.
- `vehicle.py._handle_bsm()` uses the full variant; the IDS sees every
  verified message again.
- The attack log records `blacklisted_and_alerted_downgraded_tier`, so
  post-run analysis can separate detections made on weaker-tier traffic.
- `downgrade_stats()` exposes the count.

**Detection is deliberately NOT gated on the flag.** Blacklisting and alerting
only ever raise this vehicle's security posture; suppressing them would hand
an attacker a trivial evasion — send MODE_NORMAL and never be flagged. What
`downgraded` must prevent is a weaker-tier message *conferring* trust, and no
path in `_handle_bsm` does that. The security property H.15 wanted therefore
survives: an attacker gains nothing by downgrading.

Log volume: 1,833 WARNING lines in under five minutes buried everything else,
so the message is now emitted once per 250 occurrences with a running total.

#### H.16.3 Two further fixes from the same run

**Compose override was invalid.** `constrained_sim.py` emitted short-form
`cpus:` while `docker-compose.yml` uses `deploy.resources.limits.cpus`.
Compose v2 rejects a project setting both to distinct values:
`services.vehicle: can't set distinct values on 'cpus' and
'deploy.resources.limits.cpus'`. The override now uses the long form.

Also added `--measure`: the stored calibration came from the machine that ran
the benchmark, and a quota derived from another machine's numbers emulates the
wrong target. Regenerate on the host that will run it:

    python3 benchmark/constrained_sim.py --target "NXP S32G3" --measure --emit-compose

**`test_phase10` crashed instead of skipping** when the replay dataset is
absent. An empty file list handed to `pq.ParquetDataset` raises
`ArrowInvalid: No match for FieldRef.Name(subset)`, which reads like a schema
bug — it cost a wrong turn in this investigation. Now raises `DatasetMissing`
and exits 0 with a pointer to SETUP.md section 2.

**`test_phase8`'s JSON-safety check** asserted every payload field was a
`str`; H.15's integer `v` and `ts` broke it. Replaced with the property that
actually matters — the payload survives a real JSON round trip unchanged —
plus an explicit check that the six binary fields are base64 strings.

#### H.16.4 Suite

**14 files, 344 checks, all green** (`test_phase10` skips without the
dataset). `test_phase17_hardening.py` grew to 33 checks covering the marked-
not-discarded behaviour, the frozen legacy contracts, and the counter.

#### H.16.5 Still unverified

Everything in H.16 is unit-tested only. The next Docker run should show:
`DOWNGRADED traffic accepted` counters climbing, Stage-2 usage back in the
thousands, and subtype naming back near the 67% of run 2.

---

### H.17 Constrained run — H.16 validated, and the benign-FP question answered (2026-08-05)

Source: `docker-logs-dockercomposeconstrained.csv`, 10 vehicles under the
S32G3 CPU-quota override, 13:19:14 → 13:28:44 (9m29s).

#### H.17.1 H.16 is confirmed working

| | run 3 (H.15 gate) | run 4 (H.16) |
|---|---|---|
| Stage 2 reached | 8 | **643** |
| Stage 1 only | 42 | 201 |
| Stage 2 share | 16% | **76%** |
| subtype `unknown` | 100% | **20.4%** |
| verdicts total | 50 | 844 |

The window starvation is gone. FL reached 10 rounds. This is the fix
validated against real containers, not just unit tests.

#### H.17.2 "Benign vehicles flagged before the attacker started" — confirmed, and it is L10

Observation is correct and precisely measurable:

- attacker container start: **13:21:40**
- first malicious verdict: **13:20:31** — **69 s earlier**
- verdicts on benign senders before the attacker existed: **17**
  (vehicle_10 ×8, vehicle_06 ×3, vehicle_02 ×3, vehicle_08 ×2, vehicle_04 ×1)
- verdicts on `attacker_*` before it started: **0** (sanity check passes — no
  phantom attacker, the timeline is real)

**This is limitation L10 (Part H.4), not a new defect.** Two independent lines
of evidence:

*1. The false-positive rate is invariant.* If the attacker or the CPU quota
caused it, the rate would move. It does not:

| run | condition | FP rate |
|---|---|---|
| run 2 | standard, attacker present throughout | 24.8% |
| run 3 | standard, H.15 gate | 20.0% |
| run 4 | **CPU-constrained**, H.16 | **19.3%** |

The constrained run has the *lowest* rate, which also rules out the plausible
hypothesis that CPU starvation distorts timing-derived features
(`dt_sender`, rolling windows) into looking malicious.

*2. The signature is out-of-distribution, not uncertainty.* Stage 1
probabilities on benign senders are 0.9637–0.9970 (median 0.9900) with Stage 2
confidences up to 0.9997, spread across many attack classes
(accelerationMultiplication ×54, dataReplay ×15, positionMirroring ×11, …).
The model is not hesitating — it is confidently wrong, which is what OOD input
produces. Cause is unchanged from H.4: `relative_*` features are computed
between a replaying container and whichever container receives it, a pair that
never existed in the recorded data.

10% of benign FPs happened before the attacker existed; the other 90% after.
The attacker's presence is irrelevant to them.

#### H.17.3 CORRECTION — the threshold is a config change, not a retrain

H.4 recorded that fixing L10 means "retraining Stage 1 without `relative_*`,
or recalibrating the threshold on replay-pair data — **both are retrains**".
The second half of that was **wrong**. The Stage 1 threshold is read from
`calibrated_threshold` in `stage1_metrics_*.json` at load time; changing it is
a JSON edit plus a container restart.

And it separates the two populations well, because attacker traffic sits
higher than the false positives (TP median 0.9999 vs FP median 0.9900):

| threshold | TP kept | FP kept | runtime precision |
|---|---|---|---|
| **0.9635** (current) | 100.0% | 100.0% | 0.807 |
| 0.99 | 89.7% | 51.5% | 0.879 |
| **0.995** | **85.6%** | **21.5%** | **0.943** |
| 0.999 | 71.4% | 3.1% | 0.990 |
| 0.9995 | 65.9% | 0.6% | 0.998 |

**Not applied — it is a real trade-off, not a free win.** Three caveats:

1. Offline Test recall (0.7252) was measured *at* 0.9635. Raising the
   threshold lowers it further, and every headline Stage 1 number in
   §6 of `METRICS_FOR_PAPER.md` would have to be re-quoted at the new value.
2. This table comes from **one run against one attack type** (`dosAttack`).
   The separation may not hold for the subtypes Stage 1 already struggles with
   — `timeDelayAttack` (F1 0.000) and `positionMirroring` (0.177) are its
   weakest, and those are the ones most likely to fall below a raised bar.
3. It treats a symptom. The FPs are OOD artefacts of replay pairing; a higher
   bar hides them without making the features correct.

Recommended framing for the paper either way: report 0.9635 as the calibrated
operating point, and present the table above as a demonstrated
precision/recall trade-off curve measured on live traffic. That is a stronger
result than silently picking whichever threshold looks best.

#### H.17.4 RETRACTED — the calibration was correct

An earlier draft of this section claimed the run host had used the committed
override instead of regenerating with `--measure`, based on
`benchmark/results/constrained_sim.json` recording `host_ms = 13.877`.

**That was an analysis error.** That file is the *authoring* machine's own
artifact, written at 18:12 while testing the `--measure` flag. It was never
the run host's. The run host's calibration is a separate file
(`constrained_sim.json`, `host_ms = 10.35`, quota 0.1418), and a re-run on
that host confirms it: median 10.21 ms, quota 0.1399.

The calibration was therefore **correct**, and the run IS a valid S32G3
emulation: 10.35 / 0.1418 = 73.0 ms against a 72.98 ms target.

Two things worth keeping from the mistake:

1. The run host's measurement is far more stable than the authoring host's —
   10.21 vs 10.35 ms across separate runs (1.4% apart), against 13.9–25.4 ms
   of swing on the authoring machine (H.12). Calibration should be done on the
   quiet machine, which is what happened.
2. **`constrained_sim.json` and `docker-compose.nxp_s32g3.yml` are
   host-specific generated artifacts and should not be shipped.** Having one
   machine's copy sitting in the tree is exactly what caused this error, and
   would equally cause a real one if someone ran with a stale override. They
   belong in `.gitignore`/`.dockerignore`, regenerated per host:

       python3 benchmark/constrained_sim.py --target "NXP S32G3" --measure --emit-compose

Because the calibration holds, H.17.2's conclusion is *strengthened*, not
merely unaffected: the invariant false-positive rate was measured on a
correctly-emulated S32G3, not on an accidentally over- or under-constrained
fleet.

#### H.17.5 Crypto asymmetry — benign

26 escalations / 18 reverts. The 8-run difference is pending reverts at
capture time (20–40 s randomized, 10 vehicles). Same benign pattern as run 3.

---

### H.18 Threshold run — four findings, one of them about my own harness (2026-08-05)

Source: `docker-logs-caliberatedthreshold995.csv`, 10 vehicles, constrained
override, 14:06:32 → 14:17:11 (10m39s).

#### H.18.1 The threshold change never took effect

The IDS logged `Stage 1 calibrated threshold: 0.9635` — the OLD value.

`model/` is **baked into the image**: all three Dockerfiles do
`COPY model/ ./model/`, and `docker-compose.yml` mounts only
`./dataset/flat`. Editing `model/stage1_metrics_*.json` on the host therefore
changes nothing until the image is rebuilt:

    docker compose build          # or --no-cache if the layer is cached
    docker compose up --scale vehicle=10

This also explains H.18.4 — benign traffic is still flagged because the
threshold is still 0.9635. **The 0.995 hypothesis remains untested.**

Precision in fact fell to 0.579 (975 FP / 2,315 verdicts, 42% FP) from 0.807
in run 4. That is not evidence against the threshold idea; it is a different
attack type (`constantSpeedOffset` vs `dosAttack`) at the same old threshold,
under heavy CPU starvation (H.18.3).

**Consider mounting `model/` read-only** so threshold experiments are a
restart rather than a rebuild — it is exactly the kind of parameter that
wants iterating.

#### H.18.2 Discarded messages — the replay gate firing on backlog

3,872 discards, and they are one thing:

| cause | count |
|---|---|
| `REPLAY/SKEW` rejected | **1,936** |
| `Crypto verification failed` (the caller-side log of the same) | 1,924 |
| wire-version / signature failures | **0** |

Age distribution of the rejected messages: min 30.0 s, **median 31.7 s**, max
290 s; **96.7% fall in the 30–60 s band and ZERO are future-dated.**

Zero future-dated rules out clock skew. Median 31.7 s — barely over the
30 s `REPLAY_MAX_AGE_S` — is the signature of a processing **backlog**:
messages sat in the queue until they aged out.

The gate is arguably behaving correctly (a 30-second-old position report is
useless for safety, so dropping it is right). The defect is upstream: the
system should not be accumulating a 30 s backlog at all.

#### H.18.3 FL slowdown — CPU starvation, and it is NOT the attacker per se

| round | gap |
|---|---|
| 1–5 (pre-attacker) | 5.4–7.4 s |
| 6–8 (attacker running) | 6.2–7.6 s |
| **9** | **177.3 s** |
| **10** | **173.5 s** |

Mean 6.3 s before → 91.2 s after. But rounds 6–8 ran at normal speed *after*
the attacker started at 14:09:18, so attacker presence is not the trigger.

Per-minute correlation identifies it exactly:

| minute | escalations | reverts | replay rejects | FL rounds |
|---|---|---|---|---|
| 14:09 | 0 | 0 | 12 | 6 |
| 14:10 | 0 | 1 | 16 | 0 |
| **14:11** | 5 | 8 | **563** | 0 |
| **14:12** | 0 | 6 | **775** | 1 |
| 14:13 | 10 | 0 | 292 | 0 |

The FL collapse coincides precisely with the replay-reject storm. Both are
symptoms of the same cause: the containers ran out of CPU, the queue grew,
messages aged out, and the FL client — sharing that starved event loop —
stretched from 6 s to 177 s per round.

**Capacity arithmetic confirms over-subscription.** Receive path costs
0.311 ms/msg (normal) and 0.326 ms (secure) on x86; at the run's 7.15x
slowdown that is ~2.2–2.3 ms emulated. A 10-vehicle fleet at 10 Hz means 90
inbound msg/s per receiver:

- needs ~200–210 ms of CPU per second
- container budget is 0.1399 CPU = **140 ms per second**
- **1.4–1.5x over capacity on crypto alone**, before IDS inference, feature
  engineering, Redis, or the FL client

Sustainable under this quota: **~7 vehicles at 10 Hz**, or 10 vehicles at
**~7 Hz**. The run used 10 at 10.

#### H.18.4 Benign flagging — unchanged, and expected

Still L10 (H.4/H.17.2), and necessarily so: the threshold never changed.
Nothing here is new evidence either way.

#### H.18.5 LIMITATION OF `constrained_sim.py` — it cannot emulate throughput

This run exposed a flaw in the harness itself, not in the system under test.

CPU quota does two things at once, and only one of them is wanted:

1. each operation takes proportionally longer — **correct**, this is the goal
2. the container's *aggregate* throughput is cut by the same factor —
   **wrong**

A real S32G3 core delivers 1000 ms of (slow) work per second. A container at
0.1399 CPU delivers 140 ms of (host-speed) work per second. Per-operation
latency matches; total throughput is 7.15x too low.

The two cannot be satisfied simultaneously by a quota when the host core is
faster than the target core. You can match per-operation latency **or**
throughput, not both.

Consequences for interpretation:

- **Valid** under this harness: latency-bound questions — does signing block
  the event loop, does a per-message deadline hold, does the cadence fix work.
  Use a SMALL fleet (<= 4) so throughput is not the binding constraint.
- **Invalid**: capacity questions. The queue collapse in H.18.3 is largely an
  artefact. The analytical model (H.7.3) put MODE_SECURE at 0.99 of 8 S32G3
  cores — comfortable — and that remains the better answer for "will real
  hardware keep up".
- The module docstring's claim that it reproduces "per-operation CPU TIME"
  was true but incomplete; it did not say throughput is divided by the same
  factor. Corrected there.

#### H.18.6 What to do next

1. Rebuild the image to actually test 0.995 (H.18.1).
2. Re-run constrained with **4 vehicles**, not 10, so the emulation tests
   latency rather than an artificial capacity wall.
3. Run 10 vehicles **unconstrained** for detection/FL numbers.
4. Do not quote H.18.3's FL slowdown as an S32G3 prediction.

---

### H.19 Threshold 0.995 validated, and the throughput artefact confirmed (2026-08-05)

Two runs after rebuilding the image so the threshold change actually shipped:
`..._995_10_vehicle.csv` (16:43:13–16:55:49) and `..._995_4_vehicle_noFL.csv`
(16:59:13–17:08:17). Both logged `calibrated threshold: 0.9950` — the H.18.1
rebuild problem is resolved.

#### H.19.1 The H.17.3 prediction held

Like-for-like — same fleet size, same attack (`dosAttack`), threshold the only
change. Rates are per-minute because the runs differ in length.

| | baseline 0.9635 | 0.995 | kept | **predicted** |
|---|---|---|---|---|
| FP | 17.2 /min | 3.6 /min | **20.8%** | **21.5%** |
| TP | 71.8 /min | 46.7 /min | 65.1% | 85.6% |
| precision | 0.807 | **0.929** | — | **0.943** |

FP suppression and precision landed within ~1pp of the prediction, which is a
genuine validation of the H.17.3 method: the trade-off curve was derived from
one run's `stage1_prob` distribution and it transferred.

**TP retention is the outlier (65% vs 86% predicted) and is confounded, not
necessarily worse than predicted.** The 0.995 run also carried 1,222 replay
rejections (H.19.2): messages dropped before reaching the IDS cannot become
true positives either. The prediction assumed every message still arrives.
Treat 65% as a lower bound and re-measure on an unstarved fleet.

#### H.19.2 The throughput artefact is confirmed — 4 vehicles fixes it

H.18.5 argued the queue collapse was an artefact of CPU-quota emulation
capping aggregate throughput, not a real S32G3 limit, and predicted a small
fleet would not show it. Directly confirmed:

| | 10 vehicles | 4 vehicles |
|---|---|---|
| `REPLAY/SKEW` rejections | **1,222** (median age 30.9 s) | **0** |
| `Crypto verification failed` | 1,214 | 0 |
| Stage 2 share | 505/634 = 80% | 350/403 = 87% |
| precision | 0.929 | **0.985** |
| FP rate | 3.6 /min | **0.7 /min** |

Zero rejections at 4 vehicles, 1,222 at 10, same quota and same code. The
backlog is a function of fleet size against an artificially throttled
throughput budget — exactly as diagnosed. **The 4-vehicle run is the
trustworthy one for any latency or detection claim under emulation.**

#### H.19.3 FL collapse recurs at 10 vehicles, and the trigger is the detection burst

Three FL sessions. Sessions 1–2 ran 6.2–14.7 s per round *after* the attacker
started (16:46:55), so attacker presence is again not the trigger. Session 3
round 3 took **172.3 s** and round 4 **212.7 s**.

Per-minute correlation isolates it:

| minute | verdicts | replay rejects | FL rounds |
|---|---|---|---|
| 16:47 | 1 | 1 | 6 |
| 16:48 | **215** | 10 | 6 |
| **16:49** | **332** | **874** | **0** |
| 16:50 | 45 | 200 | 0 |
| 16:51 | 2 | 1 | 1 |

The collapse follows the **detection burst**, not the attacker's arrival. When
many vehicles run Stage 2 TCN inference simultaneously and escalate to
FALCON-1024, the 0.14-CPU budget is exhausted. Note H.18.3's capacity
arithmetic explicitly excluded IDS inference — this run shows that exclusion
mattered; inference is a first-order consumer, not a rounding error.

The 4-vehicle run ran with FL disabled, so it cannot corroborate or refute the
FL side. **An unconstrained 10-vehicle run is still needed for FL timing.**

#### H.19.4 Subtype naming

| run | correct | unknown |
|---|---|---|
| 10 veh (`dosAttack`) | 15.8% | 19.9% |
| 4 veh (`feignedBraking`) | **52.4%** | 13.4% |

Not directly comparable — different attack classes. On the 4-vehicle run the
named verdicts split 208 `feignedBraking` (correct) vs 136
`accelerationMultiplication`, i.e. 60.5% of *named* verdicts correct. Both are
well above the 0% of the H.15-gate run, so H.16 remains validated.

#### H.19.5 Health

Both runs clean: no wire-version mismatches, no signature failures, beacons
running (4 loops on the 4-vehicle run), identity rotation active (251 / 122
activations). The only errors are 5 `grpc._server: Exception iterating
responses` — Flower's `_raise_if_closed` on client disconnect, benign and
previously identified.

Crypto asymmetry persists (65/55 and 15/11) and remains benign: the deficits
equal pending reverts at capture time.

#### H.19.6 Recommended reporting position

- Quote **0.9635** as the trained/calibrated operating point, and present
  0.995 as a **measured** operating-point choice with the table above. Both
  are real, and showing the trade-off is stronger than showing one number.
- Runtime precision **0.985 (4 veh) / 0.929 (10 veh)** at 0.995 is a headline
  result and is honestly obtained.
- Do **not** quote runtime recall — still not derivable from logs.
- Do **not** quote the FL slowdown as an S32G3 property (H.18.5).

---

### H.20 FL server: fail-closed Krum, dynamic fleet, continuous operation (2026-08-05)

Confirmed: no vehicle-ID change (1 — not achievable while keeping `--scale`),
option **2B**, **fail-closed** guard, **all four** logging additions, plus
continuous checkpointing.

#### H.20.1 Vehicle ID — investigated, no change (confirmed)

`vehicle/entrypoint.sh` assigns IDs via `redis-cli INCR vehicle_counter`, i.e.
by **startup order**, so `project-vehicle-3` can be `vehicle_07`.

Docker Compose exposes the replica index **only** as the label
`com.docker.compose.container-number`, readable exclusively via the Docker
API. Verified empirically on the run host:

    $ docker compose exec --index=2 vehicle sh -c 'hostname; env | grep -i host'
    716ddf9933fb
    HOSTNAME=716ddf9933fb

A container ID hash — no index anywhere. So an exact mapping requires either
explicit per-vehicle service blocks (kills `--scale`) or mounting
`/var/run/docker.sock` into every vehicle (indefensible in a security
project). **Scaling takes priority: no change made.**

#### H.20.2 FAIL-CLOSED Krum guard

The old fallback was worse than "advisory":

```python
if n <= self.krum_f + 2:
    logger.warning(...)                 # round still proceeds
    selected_idx     = 0
    selected_weights = client_weights[0]  # ARBITRARY client
    scores           = [0.0] * n          # FABRICATED
```

Three distinct defects:

1. **The round still produced a global model**, so a run could be silently
   non-robust end to end.
2. **Flower's results list has no ordering guarantee.** "First client" is
   arbitrary — *if the attacker landed at index 0, its poisoned weights became
   the global model.* Precisely the outcome Krum exists to prevent.
3. **The fabricated `[0.0] * n` scores went into `_krum_history`**, making a
   degenerate round indistinguishable from a real one — in the very audit
   trail the "0/N poisoned selections" claim rests on.

Now: log at ERROR, increment `_degenerate_rounds`, append a history entry with
`krum_valid=False` and `krum_scores=None` (never fabricated), and
`return None, {...}`. Flower keeps the previous global parameters; the run
continues; nothing unverified is adopted.

#### H.20.3 Dynamic fleet (option 2B)

The root cause was not the code — `server.py:92-94` already defaults to
Krum's floor (`KRUM_F + 3`). **`docker-compose.yml` overrode it with
`MIN_FIT_CLIENTS: "10"`**, so a 4-vehicle run waited forever.
`MIN_EVAL_CLIENTS: "5"` would likewise have broken evaluation at 4 vehicles.

Sampling was **already** dynamic (`fraction_fit` defaults to 1.0, so FedAvg
samples every available client). Only the wait gate was fixed. But simply
dropping to the floor would swing the other way: round 1 would fire the
instant 4 of 10 clients connected, silently federating over a partial fleet.

`_wait_for_fleet()` therefore waits for the count to be **stable** rather than
to hit a target — which adapts to any fleet size without being told it.
Defaults: `CLIENT_SETTLE_SECONDS=30`, `CLIENT_STABLE_SECONDS=5`.

Settling runs at round 1 of **each session**, not once per process: clients
reconnect between sessions, which is why session 2's round 1 measured 14.7 s
against a 6.4 s baseline (H.19.3).

It is **best-effort by design** — skipped when the strategy is partially
constructed or the client-manager stand-in lacks `num_available()`. Flower's
own `min_available_clients` still enforces the floor either way, so crashing
`configure_fit` over an optional wait would be strictly worse.

#### H.20.4 Continuous operation — no more session restarts

`fl.server.start_server()` is blocking and runs exactly `num_rounds`, then
tears down the gRPC server, forcing every client to reconnect. The session
loop existed **only** to work around that.

With `FL_CONTINUOUS=1` (new default) the server runs one long session and
checkpoints from **inside `aggregate_fit`** every `CHECKPOINT_EVERY_ROUNDS`
rounds. Clients connect once and stay connected: no periodic disconnect, no
reconnect storm, no repeated settle wait.

A `finally` block saves a final checkpoint on shutdown or crash, so at most
one interval's work can be lost. `FL_CONTINUOUS=0` restores the legacy
session behaviour.

#### H.20.5 Audit logging — all four

| # | addition |
|---|---|
| 1 | `krum_valid` + `krum_f` on every `_krum_history` entry |
| 2 | Distinct `[Krum] Round N: DEGENERATE` ERROR line |
| 3 | `n_clients=N, krum_valid=True` on the SELECTED line |
| 4 | `_log_robustness_summary()` — `X/Y rounds had valid Krum selection, Z DEGENERATE` |

`benchmark/analyse_sweep.py` now reports **`krum_valid_fraction`** rather than
a bare selection count, so the robustness claim is automatically qualified.
Re-checking the existing 0.995 run: **24/24 valid (100.0%), 0 degenerate** —
the earlier claim holds, and is now *provable from the log* rather than
assumed.

#### H.20.6 A test was asserting the unsafe behaviour

`test_phase8b`'s "aggregate_fit succeeds despite one tampered client update"
sent 3 clients with 1 tampered. Excluding the tampered one leaves **2** —
below the `krum_f+3 = 4` floor — so it passed *only* because of the arbitrary
fallback now removed.

Updated to 5 clients (4 good + 1 tampered → 4 survivors, Krum runs), plus two
new assertions covering the fail-closed path: too-few survivors returns
`None`, and records `krum_valid=False` with `krum_scores=None`.

The guard catching a test that encoded unsafe behaviour is the clearest
evidence it was worth adding.

#### H.20.7 Tests

`tests/test_phase18_fl_dynamic.py` — **28 checks**, covering the fail-closed
guard, non-fabricated history, settling at 4 and 10 vehicles, per-session
settling, continuous-mode config, in-flight checkpoint intervals, and the
robustness summary.

**Full suite: 15 files, 379 checks, all passing.**

#### H.20.8 Not yet validated in Docker

All of H.20 is unit-tested only. The next run should show:
`[Fleet] Settled at N clients`, `CONTINUOUS mode` in the banner, **no session
restarts**, `[Server] Round N: in-flight checkpoint`, and a
`[Robustness] ... valid Krum selection` summary line.

---

### H.21 Continuous-mode gaps found by review, before any Docker run (2026-08-06)

Two questions raised against H.20's continuous mode, both worth recording
because the first turned out to be a non-issue for a non-obvious reason and
the second surfaced a real defect neither of us had considered.

#### H.21.1 "Late joiners are excluded" — NOT true, and here is why

The concern: continuous mode has one session, so `_settled_for_session`
never changes and settling happens exactly once. Does a client joining at
round 500 get ignored?

**No — settling is a WAIT, not a membership snapshot.** It captures no client
list. Verified against the installed flwr 1.23.0 source:

```python
# FedAvg.configure_fit
sample_size, min_num_clients = self.num_fit_clients(client_manager.num_available())
clients = client_manager.sample(num_clients=sample_size, ...)

# SimpleClientManager.sample
available_cids = list(self.clients)          # LIVE registry, re-read per round
```

`num_available()` is re-read every round and `sample()` reads the live
registry, so with `fraction_fit=1.0` every currently-connected client is
sampled every round. A client joining at round 500 participates from 501.

**The attacker case works for the same reason, and is verified separately:**
`FL_POISON_DELAY_S=30` and poisoning is a per-round `Bernoulli(0.4)`, not a
session-relative schedule. So it connects ~30 s in, after the fleet has
settled, and poisons ~40% of every subsequent round indefinitely. That is a
*better* experiment than session mode gave: a clean pre-attacker baseline
followed by continuous selective poisoning.

#### H.21.2 REAL gap — no re-settle after the first round

What session mode gave for free was a **re-sync at every boundary**: settle
again, catch stragglers. Continuous mode removed it.

Not a correctness bug — sampling adapts — but during a burst of
reconnections (several containers restarting) rounds proceed with whoever
happens to be registered at that instant.

Fixed: `configure_fit` tracks `_last_seen_clients` and re-settles when the
count **grows**. Growth only — re-settling on a shrink would stall the server
waiting on permanently-dead clients, which is exactly the failure mode that
ruled out option 2C in H.13.

#### H.21.3 REAL defect — the sampling race empties whole rounds

Found while verifying H.21.1. `SimpleClientManager.sample()`:

```python
if num_clients > len(available_cids):
    log(INFO, "Sampling failed: ...")
    return []          # the ENTIRE round gets zero clients
```

`sample_size` is computed from `num_available()`, then `sample()` re-reads the
registry a moment later. **With `fraction_fit=1.0` they are exactly equal**,
so a single client disconnecting between those two reads empties the round.

This was always possible. Continuous operation is what makes it *matter*: it
runs orders of magnitude more rounds than 10-round sessions did, so a
negligible per-round probability becomes a routine occurrence.

Impact is bounded — `aggregate_fit` already guards `if not results` — so the
round is skipped, not corrupted. But a silently skipped round is an
unexplained gap in a long run.

Fixed with **A + B**: `_sample_with_retry()` logs the condition explicitly and
retries once after `SAMPLE_RETRY_DELAY_S` (2 s). A persistent empty result
logs at ERROR and skips the round cleanly. A *genuinely* empty fleet is not
retried — that is not the race.

Option C (`fraction_fit < 1.0`) was rejected: it tolerates disconnects by
deliberately dropping a client every round, which at a 4-vehicle fleet sitting
on the Krum floor would manufacture degenerate rounds.

#### H.21.4 Tests

`test_phase18_fl_dynamic.py` grows to **36 checks**. New sections:

- **[9]** re-settle fires on growth, does NOT fire on a steady fleet, does NOT
  fire on a shrink, and the tracked count still follows the shrink
- **[10]** an empty sample is retried and recovers; a persistent failure
  returns empty without raising; a genuinely-empty fleet is not retried

`FakeClientManager` gained a `sample()` that mirrors `SimpleClientManager`'s
contract — returning `[]` when more clients are requested than exist, which is
the race itself.

**Full suite: 15 files, all passing.**

#### H.21.5 Test-authoring note

Two self-inflicted failures worth remembering: the new test function was
appended *after* the `if __name__ == "__main__"` guard, so `main()` ran before
it was defined; and `FakeClientManager` initially had only `num_available()`,
which was enough while tests called `_wait_for_fleet()` directly but not once
they drove the real `configure_fit`. Both are the same lesson — a stub that
was sufficient for a narrower test is not automatically sufficient for a wider
one.

---

### H.22 Settle redesigned, below-floor skips instead of blocking (2026-08-06)

Fixes for everything the `run1_v3` post-mortem found. That run produced **zero
FL rounds**: settle window 19:10:02–19:10:32 saw 0 clients, the first vehicle
connected at 19:10:43, then the server sat silent for 4m34s.

#### H.22.1 Fix 1 — compose pins removed

`MIN_FIT_CLIENTS: "10"` on a 4-vehicle fleet made
`sample(min_num_clients=10)` block forever. Removed, along with the stale
"waits for MIN_FIT_CLIENTS (10)" comment that would invite re-adding it.
Falls back to the code default `KRUM_F + 3`.

#### H.22.2 Fix 2+3 — the clock starts at the FIRST client, not at boot

H.20 opened a single 30 s wall-clock window when the server booted. Measured
container boot is **41–80 s** (LightGBM + TCN load), so the window expired 11 s
before the first client could exist. No fixed pre-arrival timer is safe,
because boot time is not knowable in advance — but *"a client has connected"*
is observable.

New three-phase settle:

| phase | behaviour | constant |
|---|---|---|
| 1 | wait for the first client — **no timeout at all** | — |
| 2 | grace, let the rest arrive | `FLEET_INITIAL_GRACE_S` = 20 |
| 3 | require an unchanged count | `FLEET_STABLE_S` = 10 |
| — | any change during phase 3 → re-grace, then phase 3 again | `FLEET_CHANGE_GRACE_S` = 10 |

A still-arriving fleet therefore keeps extending the wait instead of being
sampled half-connected, and settling cannot be defeated by a slow boot.

#### H.22.3 Fix 2 (the important half) — below the floor, SKIP; never block

The old code returned from `_wait_for_fleet()` even at zero clients and let
control fall into `sample()`, which blocks forever. `configure_fit()` now
checks the count itself and returns `[]` when below `krum_f + 3`.

Verified against flwr 1.23.0 `Server.fit_round`:

```python
client_instructions = self.strategy.configure_fit(...)
if not client_instructions:
    log(INFO, "configure_fit: no clients selected, cancel")
    return None          # -> Server.fit's `for current_round` CONTINUES
```

So an empty return skips the round and advances. The session is **not** marked
settled on a short reading, so the next round settles again — the design
self-heals the moment enough clients arrive, with no restart and no busy-spin
(settling itself takes tens of seconds).

This directly answers the question raised: below the floor there is now
**neither an infinite wait nor a silent hang** — the round is skipped, logged
at ERROR with the exact counts, and retried.

#### H.22.4 Fix 4 — never silent

`FLEET_LOG_EVERY_S` = 15. Phase 1 reports elapsed time and what it is waiting
for; grace phases report progress via `_sleep_with_progress()`. The 4m34s
silence that made a misconfiguration look like a crash cannot recur.

#### H.22.5 Why the floor is `KRUM_F + 3` and not 2 or 3

From `krum.py`: `k = n - f - 2` nearest neighbours contribute to each client's
score. The score is meaningless unless `k >= 1`, i.e. `n >= f + 3`.

| n (f=1) | k = n−f−2 | result |
|---|---|---|
| 2 | −1 | no score |
| 3 | **0** | every client scores **0.0** — no discrimination whatsoever |
| **4** | 1 | minimum viable: nearest-neighbour distance only |
| 10 | 7 | healthy discrimination |

At n=3 with f=1, Krum sums *zero* distances for every client, so all scores
tie at 0 and selection degenerates to "whichever index sorts first" — the
arbitrary pick the H.20 fail-closed guard exists to prevent. Lowering the
floor to 2 or 3 would not make Krum work on small fleets; it would make it
silently stop being Krum.

The only legitimate way to lower the floor is to lower `KRUM_F` — and
`KRUM_F=0` means "assume no Byzantine clients", which forfeits the property
the whole design is built around.

**Note the floor is 4, not 5.** `MIN_EVAL_CLIENTS` was 5, which is a separate
(and also removed) pin.

#### H.22.6 Client rejoin — tested

A vehicle that leaves and rejoins **is** included again, because sampling is
per-round from the live registry (H.21.1). Now covered explicitly:

- 5 clients → one leaves → round continues with 4 (above floor)
- it rejoins → **next round samples 5 again**, and the growth triggers a
  re-settle
- dropping below the floor mid-run skips rounds, then recovers automatically

#### H.22.7 Tests

`test_phase18_fl_dynamic.py` — **49 checks**. New sections [11]–[14] cover the
below-floor skip, self-healing, rejoin, and mid-run drop/recover. Section [4]
was retargeted at the new phase-based settle, including the exact H.20 failure
(empty start, clients arriving later) as a regression test.

**Full suite: 15 files, all passing.**

---

## H.23 — The 4-vehicle run still hung: two floors, and a guard covering half a round

**Run:** `docker-logs-run1_v4_failFLserver.csv`, 2026-08-06, `--scale vehicle=4`,
no attacker, constrained. First Docker execution of the H.20–H.22 work.

### H.23.1 What the log showed

```
11:28:27  ROUND 1, settle begins (no timeout)          <- H.22 working
11:29:01  first client, +34s
11:29:22  count 1 -> 2 during stability -> re-grace    <- H.22 working
11:29:42  Settled at 3 clients
11:29:42  Round 1: only 3, below Krum's floor of 4 -> SKIPPING
11:29:42  configure_fit: no clients selected, cancel
   ...    73 seconds of silence
11:30:55  terminated gracefully (SIGTERM — operator killed it)
```

`[ROUND 2]` never printed. The loop never left round 1.

Settling at 3 was **correct**: client 4 logged "Connecting" at 11:29:37 and
registered a few seconds after the stability window closed at 11:29:42. With 4
vehicles and no attacker there are exactly 4 FL clients against a floor of 4 —
zero margin, so any straggler costs a round. Not a defect; a property of the
fleet size.

### H.23.2 Defect 1 — the H.22 compose fix was inert

`fl_server/Dockerfile` baked:

```dockerfile
ENV MIN_FIT_CLIENTS="10"
ENV MIN_AVAIL_CLIENTS="10"
ENV MIN_EVAL_CLIENTS="5"
```

`server.py` defaulted these to `KRUM_F+3` via `os.environ.get(name, default)` —
but that fallback only fires when the variable is **absent**, and a Dockerfile
`ENV` makes it present. Removing the pins from `docker-compose.yml` in H.22
changed nothing at all.

The run log stated the contradiction outright, two lines apart:

```
Min clients:        10          <- handed to Flower as min_available_clients
[Fleet] ... (Krum floor 4)      <- what our guard checked
```

**Lesson worth recording: an env-var default in code is not a default if any
layer of the image sets the variable.** Verifying the compose file was not
sufficient; the effective environment had to be read out of the running
container's own log banner. It was there, and it was missed.

### H.23.3 Defect 2 — `configure_evaluate` was never guarded

`flwr.server.Server.fit()` (1.23.0, read from source) runs, every round:

```python
res_fit = self.fit_round(...)          # None when configure_fit returns []
if res_fit is not None: ...
res_cen = self.strategy.evaluate(...)
res_fed = self.evaluate_round(...)     # runs REGARDLESS of res_fit
```

`evaluate_round` reaches `super().configure_evaluate()` →
`client_manager.sample(min_num_clients=min_available_clients)` →
`SimpleClientManager.wait_for(...)`, whose timeout is **86,400 s**.

So round 1 skipped fit correctly and then blocked in evaluate for what would
have been 24 hours. The 73 seconds of silence is exactly that block, ended by
the operator.

**This invalidates an H.22 claim.** H.22 recorded: *"verified in flwr 1.23.0
that returning [] logs 'configure_fit: no clients selected, cancel' and the
loop continues."* That was verified against `FakeClientManager` in
`test_phase18`, which has no evaluate path. The statement is true of
`fit_round` and false of the round. **The guard covered half a round.**

### H.23.4 Fixes applied

| | change | file |
|---|---|---|
| A | deleted the three `ENV MIN_*` lines | `fl_server/Dockerfile` |
| B | `_floor_env()` — env may RAISE the floor, never lower it; `self._client_floor` is the single number both the guard and Flower's sampler use | `fl_server/server.py` |
| C | `_below_floor()` helper called from **both** `configure_fit` and `configure_evaluate` | `fl_server/server.py` |
| D | `tests/test_phase19_fl_round_loop.py` — drives the real `Server.fit()` loop | new |

`MIN_EVAL_CLIENTS`'s hardcoded default of `5` also went: on its own it broke a
4-vehicle fleet even with everything else correct.

**B is the structural fix.** H.22's guard checked `krum_f+3` while Flower's
sampler enforced `min_available_clients`. A guard that checks a different
number from the thing it guards is decorative — it passed at 4 clients and the
round blocked anyway. They are now one value by construction.

### H.23.5 Fix D — why the existing test could not have caught this

`test_phase18` calls `configure_fit()` directly against a hand-written
`FakeClientManager`. Useful, and it passed — while the deployed server hung.
The failure lives in the *interaction* between Flower's round loop and two
strategy methods, and no test that calls one method in isolation can see it.

`test_phase19` therefore builds a real `flwr.server.Server`, a real
`SimpleClientManager`, and real client proxies, then runs `server.fit()` under
a **45-second watchdog thread**: if the loop has not returned, the test fails
rather than hanging the suite. A hang is the bug, so it must be reported as a
failure, not as a stuck process.

**21 checks:**

| section | asserts |
|---|---|
| [1] | 3 clients (the run that hung): `fit()` returns, all 3 rounds attempted, **zero** fit *and* evaluate calls dispatched |
| [2] | 4 clients (at the floor): both rounds run, every client fits and evaluates, Krum valid ×2, 0 degenerate |
| [3] | `MIN_*` env clamping — below-minimum raised, higher honoured, unset defaults |
| [4] | one floor: `_floor() >= min_available_clients`, `>= min_evaluate_clients`, `>= krum_f+3` |
| [5] | a 3-client fleet that grows mid-run self-heals; the late joiner participates |

**The test was verified to actually catch the bug.** Reverting fix C alone —
restoring the unguarded `configure_evaluate` by monkeypatch — makes section [1]
fail on the watchdog (`fit() returned within 12s? False`). A regression test
that has never been seen to fail proves nothing.

Section [5] initially used a `threading.Timer` to simulate the late join and
**passed vacuously**: with no real training the whole loop finishes in
milliseconds, so the timer fired after `fit()` had already returned. It now
ties the join to an observed event in the loop (the Nth `num_available()`
call), which lands mid-run regardless of machine speed.

### H.23.6 Validation

**Full suite: 16 files, 417 checks, all passing.** `test_phase10` skips cleanly
(no local dataset).

Still Docker-unvalidated: H.20–H.23 have only ever run in-process. The next
4-vehicle run is the first real test — and note that 4 vehicles with no
attacker sits exactly on the floor, so a straggler will legitimately skip a
round. That is the guard working, not a regression.

---

## H.24 — "156/156 valid (100.0%)" was true and meant nothing

**Evidence:** three runs on 2026-08-06 at three CPU quotas — `run1_v5`
(0.1422 cpu, S32G3 emulation), `run3_v5` (1.0 cpu, default), `run2_v5`
(8.0 cpu). 4 vehicles + attacker throughout.

### H.24.1 The measurement that forced this

Across the three runs the server made **268 Krum selections. 257 of them chose
a client reporting `samples=0`** — an update from a vehicle whose replay buffer
was empty, i.e. the unchanged global model handed straight back. Every one was
logged as a valid, Byzantine-robust selection:

```
[Robustness] Through round 150: 156/156 rounds had valid Krum selection (100.0%), 0 DEGENERATE
```

| run | selections | of which `samples=0` |
|---|---|---|
| 0.1422 cpu | 29 | 27 |
| 1.0 cpu | 156 | **153** |
| 8.0 cpu | 82 | 77 |

The H.20 fail-closed guard tested **client count and nothing else**. Count was
never the only way for a round to be meaningless.

### H.24.2 Two distinct failure modes, neither visible to a count check

**VACUOUS — nobody had data.** Every client returns the unchanged global model,
so all updates are byte-identical, every pairwise distance is 0, every Krum
score ties at 0.0, and `argmin` returns index 0. Measured: 27/29, 109/156,
78/82 rounds.

**NO-OP — some had data, some did not.** This one is subtler and worse. Clients
with empty buffers are mutually identical, so they form the tightest cluster
that can exist — and Single-Krum selects the tightest cluster *by
construction*. Whenever any client is idle it beats every client that actually
trained. **44 of the 47 genuinely-separated rounds in the 1.0-cpu run went this
way: Krum rejected the attacker correctly, then adopted a no-op.**

Neither is a Krum bug. Krum does exactly what Blanchard et al. promise. The
promise just is not "learning happened".

### H.24.3 Fixes

Four gates in `aggregate_fit`, in order:

| gate | condition | outcome |
|---|---|---|
| 1 VACUOUS | every client `num_examples == 0` | refuse, scores `None` |
| 2 filter | *some* clients `num_examples == 0` | drop them from the pool |
| 3 DEGENERATE | pool `n <= krum_f + 2` (post-filter) | refuse, scores `None` |
| 4 TIED | `max(scores) - min(scores) <= tol` | refuse, **scores recorded** |

Gate 4's tolerance is `max(KRUM_TIE_ABS_EPS, KRUM_TIE_REL_EPS * max(scores))`.
Relative as well as absolute, because Krum scores are distances: at large
weight separations the scores are in the thousands, and a spread of 1e-9 there
is exactly as uninformative as a spread of 1e-9 near zero.

Gates 3 and 4 differ deliberately in what they record. A degenerate round has
no meaningful scores, so it stores `None` — fabricating zeros was the H.20
defect. A tied round's scores **were** genuinely computed; they are simply
uninformative, so they are stored. When auditing why a round was rejected that
distinction is the whole answer.

**Gate 2 is fail-closed, not permissive.** An excluded client cannot be
selected. An attacker cannot game it by claiming `samples>0` either — that only
keeps it in a pool where its poisoned update scores ~40x worse (asserted in
test section [6]). And if filtering drops the pool below the floor, gate 3
catches it rather than manufacturing a quorum.

**`krum_valid` changed meaning.** It now requires: Krum ran AND the scores
discriminated AND the winner had data. Any figure computed from a pre-H.24 log
uses the old, weaker definition.

**Vacuous backoff** (`VACUOUS_BACKOFF_S`, default 5 s). Not correctness —
pacing. With empty buffers a round completed in ~0.4 s, so the loop ran
**39 rounds/minute producing nothing**, burning CPU the vehicles needed for IDS
inference. Buffers fill from replayed traffic on their own schedule; polling
faster does not make them fill faster.

**Robustness summary** now reports four states:

```
[Robustness] Through round N: V/T rounds VALID (P%) — D DEGENERATE, T TIED, X VACUOUS.
```

**Analyser** (`benchmark/analyse_sweep.py`) parses all four, and the valid
fraction now divides by **all four** rather than by `selections + degenerate` —
the old formula reported 100% on runs that were mostly vacuous. It also emits a
warning when a log shows 0 tied and 0 vacuous, because a pre-H.24 server logged
those rounds as `SELECTED` and its logs are indistinguishable from a genuinely
clean run. Verified against `run3_v5`: the warning fires.

### H.24.4 Three test fixtures were wrong, and the gates found them

The new gates broke `test_phase19` and `test_phase8b`. Both were **fixture
defects, not regressions** — and worth recording, because the same trap will
catch anyone writing FL tests here:

- With `k = n - f - 2 = 1`, **evenly spaced** weight vectors give every client
  the same nearest-neighbour distance. All scores tie. `test_phase19` used
  `fill = seed` (0,1,2,3) and `test_phase20` section [4] initially used
  10/20/30/40. Both now use uneven spacing.
- `test_phase8b` sent `a, b, a, b` — two identical pairs, each at mutual
  distance 0. Also a genuine tie. Now four distinct scaled updates.

In every case the gate was right and the fixture was degenerate. Rejecting them
is the correct behaviour; they simply were not testing what they claimed.

`_tied_rounds` / `_vacuous_rounds` use `getattr(self, ..., 0)` for the same
reason `_degenerate_rounds` already did: tests construct strategies via
`__new__` and never run `__init__`.

### H.24.5 Validation

**`tests/test_phase20_krum_round_quality.py` — 38 checks.** Section [4]
demonstrates the NO-OP defect against `krum_select()` directly *before*
asserting the fix, so the file documents the bug rather than only the patch.

**Full suite: 17 files, 455 checks, all passing.**

### H.24.6 What this costs, and it is worth saying plainly

Re-reading the three runs under the new definition, the reportable Krum figures
drop sharply — from 268 "valid" selections to roughly a dozen. **The
Byzantine-robustness result survives intact**: 10 rounds across the three runs
contained an obvious poisoned update, all 10 rejected, 0 selected, attacker
scoring 54.2-54.5 against 0.5-1.4. That claim was never the problem.

What does not survive is any claim that those runs demonstrate *federated
learning*. They demonstrate federated aggregation over mostly-empty buffers.
Fixing that needs longer runs with fuller buffers, not a code change.

---

## H.25 — The hardware-feasibility model was costing MODE_SECURE at 5x its real rate

Found while validating the toolchain after a cleanup pass, not from a run.
`benchmark_crypto.py` was still printing:

```
* ACTIONABLE: use FALCON-512, not FALCON-1024. FALCON-1024 needs
  183% of a core at the RPi2 end of the S32G bracket - it does
  NOT fit across the whole target range.
```

That contradicts a locked design decision (FALCON-512 normal / FALCON-1024
secure, non-negotiable). It turned out to be wrong for two independent,
quantifiable reasons.

### H.25.1 Error 1 — MODE_SECURE was costed at 10 Hz; it runs at 2 Hz

`common/constants.py` sets `SECURE_MODE_MIN_INTERVAL_S = 0.5`. The escalated
tier throttles the BSM cadence to 2 Hz **by design** — that throttle exists
precisely so the expensive mode costs less per second. Both
`paper3_reference.feasibility()` (`bsm_hz=10.0` default, never overridden) and
`target_model.py` (`hz = 10.0`, applied to both modes) charged it at the
MODE_NORMAL rate.

| S32G bracket | @10 Hz (as reported) | @2 Hz (as deployed) |
|---|---|---|
| Raspberry Pi 2 | **187% INFEASIBLE** | **38% OK** |
| Raspberry Pi 4 | 37% OK | 8% OK |

**The conclusion inverts.** FALCON-1024 fits across the entire target range.

MODE_SECURE is *also* transient — 20-40 s per incident — so even the 10 Hz row
bounds a burst, never a duty cycle.

### H.25.2 Error 2 — KEM encapsulation was charged per epoch, not per message

`COST_PLACEMENT` described the **Phase 8b** design. H.12 removed per-epoch key
caching so that forward secrecy is per-message:
`sign_and_encrypt()` (crypto_switch.py:607) calls `_agree_key_sender_fresh()`
on every message. `_get_epoch_material()` survives only on the beacon path
(line 839).

The model still had `send_per_msg = s["sign"]` with encapsulation amortised as
`k["encap"] / EPOCH_MIN_S`. This **understated** the sender's per-message cost.

Both fixed: `send_per_msg = sign + encap`, and the remaining per-epoch term is
now the FALCON-512 **beacon signature** — the only genuinely per-epoch work
left. The two errors pushed in opposite directions; the net verdict is still
comfortable, but neither number was right before.

### H.25.3 Why the FALCON-512 recommendation was category-wrong anyway

Even at the corrected rate it would not have followed. **FALCON-512 is not a
per-message signer in this design** — it signs the epoch beacon, one operation
per 10-15 s, now shown in its own `epoch` column (0.6% of a core at the RPi2
end). Offering it as a per-message alternative to FALCON-1024 compared two
different jobs. MODE_NORMAL's per-message signer is ECDSA P-256.

This is the same mistake retracted once before (BUILD_PLAN 2708); it survived
in the tool's own output because nothing tests printed advisory text.

### H.25.4 Changes

| file | change |
|---|---|
| `benchmark/paper3_reference.py` | `SECURE_MODE_HZ=2.0` / `NORMAL_MODE_HZ=10.0`; `send_per_msg` includes encap; `epoch_load` is the FALCON-512 beacon; `COST_PLACEMENT` re-verified against crypto_switch.py |
| `benchmark/benchmark_crypto.py` | secure-mode table at 2 Hz **plus** a 10 Hz sensitivity row; FALCON-512 dropped as a per-message option; advisory block rewritten to state the retraction and its cause |
| `benchmark/target_model.py` | per-mode cadence; per-mode budget window (500 ms vs 100 ms); fixed a leaked loop variable that stamped the LAST row's Hz onto every row's label ("100 ms budget at 2 Hz") |
| `benchmark/README.md` | both tables regenerated; cost-placement table corrected |
| `FINDINGS.md` §8.2 | table + verdict corrected: **85% margin**, not 27% |

### H.25.5 Corrected headline

**An S32G3 is comfortably sufficient for MODE_SECURE with FALCON-1024** —
15% of the single-threaded signing budget its 2 Hz cadence allows, 85% margin.
The earlier "73% used, 27% margin, not comfortable" was the same cadence error.

Still [E], still resting on an IPC-ratio estimate, still the first thing to
verify on real silicon.

### H.25.6 The gap this exposes

**Nothing tests printed advisory text.** 455 checks pass and every one of them
would have passed with the wrong recommendation in place, because no test reads
what the benchmarks print. The tables are paper material, so a stale
conclusion there is as damaging as a broken assert — and it survived two
retractions elsewhere in the docs. Worth a guard if this recurs.

---

## H.26 — The attacker ran exactly ONE campaign, in every run ever captured

Found in `run1_v6` (2026-08-06, 10 vehicles @ 1.0 cpu, 16.2 min). The log shows
**1 `[Campaign] Starting` against 22 `[Campaign] Campaign ended`**, and the
attacker published nothing for the last **11.1 of 16.2 minutes**.

### H.26.1 The defect

`attacker/attacker.py::_network_attack_loop()`:

```python
self._start_new_campaign()          # called ONCE, above the loop

while True:
    if now < self._idle_until:
        await asyncio.sleep(1.0); continue
    if self._messages_remaining <= 0:
        self._start_idle()          # new idle window; does NOT refill the counter
        continue                    # <- _start_new_campaign() is never reached
```

`_start_idle()` sets a fresh idle window but leaves `_messages_remaining` at 0.
When the window expires the counter is still 0, so the loop idles again — and
again. The only call to `_start_new_campaign()` is the one above the loop.

The idle *gap* logic worked perfectly, which is why this survived: the log
looked busy, printing a plausible "Campaign ended — idle for 25.3s" every
15-45 s forever.

### H.26.2 It is in every run

| log | `Starting` | `ended` |
|---|---|---|
| `calibrated_threshold_995_10_vehicle` | **1** | 14 |
| `run1_v5` (0.1422 cpu) | **1** | 7 |
| `run2_v5` (8.0 cpu) | **1** | 0 |
| `run3_v5` (1.0 cpu) | **1** | 0 |
| `run1_v6` (10 veh) | **1** | 22 |

**Every attack-detection number this project has produced came from a single
~3-minute burst**, followed by an attacker-silent remainder of the run.

### H.26.3 What it contaminated

**Precision.** `run1_v6`, split at the campaign boundary:

| window | TP | FP | precision |
|---|---|---|---|
| during the one campaign (179 s) | 986 | **0** | **1.0000** |
| after it, zero attack traffic (11.1 min) | 143 | 732 | 0.1634 |
| **whole run — the reported figure** | 1129 | 732 | **0.6067** |

Both are real; neither is "detection precision" on its own. The run-level
number is an average over a period when there was nothing to detect, and its
value depends mostly on **how long the run continued after the attacker went
quiet** — an artefact of run length, not of the detector.

**`ATTACK_MODE="random"` never worked.** It picks a class per campaign, so with
one campaign it picks once. Every "random" run tested exactly one attack class
(`constantPositionOffset`, `feignedBraking`, `zeroSpeedReport`,
`randomPositionOffset`). The documented campaign structure never ran.

**Buffer class diversity.** `MAX_PER_CLASS_FRACTION = 0.5` caps a buffer that
sees one class at ~10 windows (H.24.2). Single-class attack traffic was one
contributor to the FL starvation, alongside fleet size.

### H.26.4 The fix

```python
if self._messages_remaining <= 0:
    if self._idle_until:            # an idle window has elapsed
        self._start_new_campaign()
    else:
        self._start_idle()
    continue
```

`_idle_until` is the discriminator: it is `0.0` only before the first idle
window, so a non-zero value means one just expired and the next campaign is
due. Documented at the field declaration so nobody initialises it to
`time.time()`.

`_start_idle()` also now counts campaigns and says what happens next
("Campaign N ended — idle for Xs, then the next campaign starts"), so a future
log makes the cycling visible rather than requiring a `Starting`/`ended` tally.

### H.26.5 Validation — `tests/test_phase21_attacker_campaigns.py`, 15 checks

The tests drive the **real `_network_attack_loop` coroutine** with fakes for
Redis/generator/crypto and compressed constants (3-5 messages, 0.05-0.10 s
idle). Asserting on loop behaviour rather than on source shape is the point:
the buggy code read perfectly plausibly.

**Verified against the pre-fix code — 5 checks fail, reproducing the exact
run1_v6 signature:**

```
FAIL  more than ONE campaign ran                     only 1
FAIL  messages sent in the SECOND half               0
FAIL  more than one attack class was replayed        ['zeroSpeedReport']
```

A test that cannot fail on the original defect proves nothing; this one was run
both ways.

Coverage: cycling, sustained traffic across both halves of a run, `random`
reaching multiple classes, a pinned `ATTACK_MODE` still honoured every
campaign, idle gaps still observed, and `_idle_until`'s discriminator semantics.

One test-harness note: `vehicle/` is appended to `sys.path`, never inserted at
0 — **both `vehicle/` and `attacker/` contain a `generator.py`** and they are
different modules. `attacker/` must win, while `crypto_switch` still resolves
from `vehicle/` (the attacker Dockerfile COPYs it in flat).

**Full suite: 18 files, 470 checks, all passing.**

### H.26.6 Consequence for the numbers

Every runtime detection figure to date — runs 2 through `run1_v6` — was
measured against a single burst. They are not wrong, but they are **not
sustained-attack measurements**, and precision figures computed over the whole
run are diluted by attacker-silent time in proportion to run length.

Re-measure before quoting. The first post-fix run supersedes all of them for
any precision or FP-rate claim.

---

## H.26.7 — The campaign fix traded one bug for its mirror image

`run1_v7` (2026-08-06, **6 vehicles @ 1.0 cpu**, 16.8 min) is the best run this
project has produced, and it also exposed a regression introduced by H.26.

### H.26.7.1 The regression

H.26 used `_idle_until` as the discriminator:

```python
if self._messages_remaining <= 0:
    if self._idle_until:            # non-zero => an idle has elapsed
        self._start_new_campaign()
    else:
        self._start_idle()
```

`_idle_until` is **never reset to 0**. So it is falsy exactly once — before the
first idle — and every subsequent exhaustion took the `_start_new_campaign()`
branch. Campaigns cycled, but the 15-45 s gap between them vanished.

`run1_v7`: **7 `Campaign] Starting` against 1 `Campaign N ended`.** Campaign
starts at 17:18:25 / 17:20:15 / 17:22:08 / 17:24:50 / 17:27:19 / 17:30:08 —
spacing that is just the send time of 100-180 messages at recorded cadence,
with no idle between.

H.26 fixed "one campaign, then silence" and created "campaigns forever, no
gaps". Both are wrong; the second is far less harmful, but it is not the
designed duty cycle and it inflates attack density.

### H.26.7.2 The correct state machine

The condition needed is *"have we idled since the current campaign ended"* —
a two-state cycle that needs its own flag, not a timestamp that happens to be
non-zero:

```python
if self._messages_remaining <= 0:
    if not self._idled_since_campaign:
        self._start_idle()                 # campaign just ran out
        self._idled_since_campaign = True
    else:
        self._start_new_campaign()         # idle elapsed; clears the flag
```

`_start_new_campaign()` resets `_idled_since_campaign = False`, so every
campaign is re-armed to get its own gap.

### H.26.7.3 Why the H.26 tests missed it

15 checks, all passing, none of which could see this:

- [1]-[4] **counted campaigns.** More than one campaign ran, so they passed —
  the regression cycles *more* eagerly, not less.
- [5] checked the **first** idle only.
- [6] checked that a campaign starts *after* an idle, never that an idle
  happens after *every* campaign.

New section **[7] — idle gaps separate EVERY pair of campaigns**: asserts one
idle per completed campaign and that consecutive `start_campaign()` timestamps
are separated by at least `IDLE_MIN_S`. Against the regression it fails
decisively — **9,371 campaigns, 1 idle, gaps of 0.000 s**.

The lesson generalises: *counting* events proves cycling; only *timing* them
proves cycling correctly.

**Suite: 18 files, 475 checks, all passing.** Both the H.26 defect and the
H.26.7 regression were re-introduced and re-tested to confirm the tests fail on
each.

### H.26.7.4 run1_v7 results — the reference run

6 vehicles + attacker = 7 containers on 8 cores. **Not oversubscribed**, and
that is the whole difference from run1_v6.

| | run1_v6 (10 veh) | **run1_v7 (6 veh)** |
|---|---|---|
| replay discards | 1,278 (79.0/min) | **0** |
| IDS precision | 0.6067 | **0.9958** |
| TP / FP | 1129 / 732 | **4053 / 17** |
| crypto | 74/64 ASYMMETRIC | **53/53 symmetric** |
| Krum valid | 15/29 (51.7%) | **75/93 (80.6%)** |
| poisoned rounds rejected | 5/5 | **32/32** |
| round gap (median) | 42.9 s | **9.6 s** |
| attack campaigns | 1 | **7, across 4 classes** |

**All 75 valid selections trained on real data**; 0 tied, 0 degenerate, 18
vacuous (all in the first ~3 minutes before buffers filled). The empty-buffer
filter never had to fire — by round 20 every client had data.

**Byzantine robustness: 32 rounds contained an obvious poisoned update, all 32
rejected.** This is the strongest form of that claim to date: many rounds, all
genuinely valid under the H.24 definition, sustained multi-class attack traffic.

**Precision 0.9958 (4,053 TP / 17 FP)** across 6 attack classes, with FPs spread
thinly over 4 vehicles (6/5/4/2). L10 has not disappeared — it is suppressed to
1.0 FP/min because the fleet is small, the threshold is 0.995, and the attacker
is now active nearly continuously.

**Caveat, and it matters:** the near-continuous attack traffic is partly the
H.26.7 regression. With gaps restored, expect the FP rate per minute to hold
but precision to fall somewhat, because the idle windows contribute FPs and no
TPs. **run1_v7's 0.9958 is an upper bound; re-measure after the fix before
quoting it as the headline.**

---

## H.27 — run1_v8: the reference run, and runtime recall becomes measurable

`run1_v8` (2026-08-06, **6 vehicles + attacker @ 1.0 cpu**, 18.6 min) is the
first run with every fix in place. It supersedes every prior run for detection,
FL and crypto claims.

### H.27.1 H.26.7 confirmed in Docker

**6 `Starting` / 5 `ended`** — exactly `starts - 1`, the invariant test [7]
asserts. Idle gaps **20.2 / 25.5 / 28.6 / 44.4 / 32.8 s**, all inside the
designed 15-45 s band. Six campaigns across **five distinct classes**, so
`ATTACK_MODE="random"` is finally doing what it documents.

### H.27.2 Results

| | run1_v6 (10 veh) | run1_v7 (6 veh) | **run1_v8 (6 veh)** |
|---|---|---|---|
| duration | 16.2 min | 16.8 min | **18.6 min** |
| campaigns / classes | 1 / 1 | 7 / 4 (no gaps) | **6 / 5, gaps correct** |
| replay discards | 1,278 | 0 | **0** |
| crypto | 74/64 ASYM | 53/53 | **45/45 symmetric** |
| FL rounds | 29 | 93 | **131** |
| Krum VALID | 15 (51.7%) | 75 (80.6%) | **113 (86.3%)** |
| tied / degenerate | 0 / 0 | 0 / 0 | **0 / 0** |
| poisoned rejected | 5/5 | 32/32 | **51/51** |
| round gap (median) | 42.9 s | 9.6 s | **7.0 s** |
| precision | 0.6067 | 0.9958 | **0.9936** |
| TP / FP | 1129 / 732 | 4053 / 17 | **2327 / 15** |
| FP rate | 45.2/min | 1.0/min | **0.8/min** |

**All 113 valid selections trained on real data.** 18 vacuous rounds, all in
the first ~3 minutes before buffers filled; the empty-buffer filter never had
to fire afterwards.

**51 poisoned rounds, all 51 rejected, 0 selected.** The strongest form of the
Byzantine claim so far: many rounds, all valid under the H.24 definition,
against sustained multi-class attack traffic.

### H.27.3 The H.26.7 prediction — right result, wrong reasoning

H.26.7.4 predicted "FP rate per minute holds, precision falls somewhat" once
idle gaps returned. Both held: 1.0 -> 0.8 FP/min, 0.9958 -> 0.9936.

**The stated mechanism was wrong.** The claim was that idle windows contribute
FPs and no TPs. Measured:

| | duration | TP | FP | FP/min |
|---|---|---|---|---|
| inside campaigns | 804 s | 2313 | 13 | **1.0** |
| inside idle gaps | 186 s | **28** | 2 | **0.6** |

Idle gaps produced FPs at a *lower* rate than campaigns, and 28 TPs — trailing
`WINDOW_SIZE=15` windows still resolving after a campaign stops. **L10's false
positives are roughly uniform in time and independent of attack activity**,
which is what the OOD `relative_*` explanation predicts and is a cleaner
statement than the one it replaces.

### H.27.4 Runtime recall, for the first time

See FINDINGS §3.2 (rewritten). H.26's campaign logging supplies the denominator
that was missing: `messages_sent x n_receivers`.

Self-validating: `constantSpeedOffset` gave **666 detections from 111
messages = exactly 6.00 per message** on a 6-vehicle fleet.

| class | sent | possible | detected | rate | named right | offline F1 |
|---|---|---|---|---|---|---|
| `constantSpeedOffset` | 111 | 666 | 666 | **100.0%** | 43% | — |
| `randomSpeedOffset` | 189 | 1134 | 1051 | **92.7%** | 97% | — |
| `reversedHeading` | 113 | 678 | 551 | **81.3%** | 51% | — |
| `positionMirroring` | 133 | 798 | 20 | **2.5%** | 10% | **0.177** |
| `timeDelayAttack` | 217 | 1302 | 25 | **1.9%** | 0% | **0.000** |

**The two classes that fail offline are the only two that fail at runtime**,
and nothing was tuned to make that happen. Part E attributes both to Stage 1
recall failures; three of six campaigns happened to draw them, and they came in
at 1.9% and 2.5% against 81-100% for the rest. This is the offline confusion
matrix reappearing in live containers — an independent confirmation, and the
most defensible validation of Part E the project has.

**Subtype naming is now the weakest link, not detection.** `randomSpeedOffset`
names correctly 97% of the time; `constantSpeedOffset` is detected 100% but
named right only 43%, splitting evenly with `accelerationMultiplication`.
Detection and naming must be reported as separate numbers.

Method caveats (all met here, not generally): zero discards, known receiver
count, and windowing lag making the rates marginally conservative. **A run with
discards cannot use this method without subtracting them** — `run1_v6`, with
1,278, cannot.

### H.27.5 Status

**Supersedes all earlier runs** for precision, FP rate, Krum validity and
crypto symmetry. Runs 2-`run1_v7` were measured under at least one of: the
single-campaign defect (H.26), gapless campaigns (H.26.7), count-only Krum
validity (H.24), or host CPU oversubscription (§7.2).

Still open: `trafficCongestionSybil` remains unnamed by design, the aggregate
50.5% is not comparable to offline 0.7252 (different class mix), and every
hardware figure is still [E]/[P]/[R].

---

## H.28 — run2_v8 replicates, and corrects a truncation error in H.27

`run2_v8` (6 vehicles + attacker @ 1.0 cpu, **23.9 min**, 8 campaigns across
6 classes) is the independent repeat recommended at the end of H.27.

### H.28.1 Replication

| | run1_v8 | **run2_v8** |
|---|---|---|
| duration | 18.6 min | **23.9 min** |
| campaigns (starts/ends) | 6 / 5 ✓ | **8 / 7 ✓** |
| idle gaps | 20.2-44.4 s | **15.8-34.2 s** |
| replay discards | 0 | **0** |
| crypto | 45/45 symmetric | **84/84 symmetric** |
| FL rounds | 131 | **180** |
| Krum VALID | 113 (86.3%) | **161 (89.4%)** |
| tied / degenerate | 0 / 0 | **0 / 0** |
| selections with data | 113/113 | **161/161** |
| poisoned rejected | 51/51 | **69/69** |
| round gap (median) | 7.0 s | **6.6 s** |
| **precision** | **0.9936** | **0.9933** |
| TP / FP | 2327 / 15 | **5066 / 34** |
| FP rate | 0.8/min | **1.4/min** |

**Precision replicates to 0.0003.** Across both runs Krum has now rejected
**120 of 120** poisoned updates with zero degenerate and zero tied rounds. The
H.26.7 campaign invariant (`starts - 1 == ends`) holds in both.

### H.28.2 A truncation error, and the correction

`suddenConstantSpeed` initially scored **0.0%** (0 detections from 195
messages). It is not a detection failure: that campaign started at 03:50:29 and
the run ended at 03:50:48 — **19.8 seconds of a ~195-message campaign**, less
than the `WINDOW_SIZE=15` warm-up.

**The last campaign of every run is truncated** whenever the operator stops the
containers, so this applies to H.27 too. Re-checking `run1_v8`: its final
`timeDelayAttack` campaign was also cut short, and H.27 merged it with the
complete one to report `timeDelayAttack` at **1.9% (25/1302)**.

**Corrected: 2.9% (18/612)** from the one complete campaign. The conclusion is
unchanged — it is still by far the worst class — but the number was wrong and
is fixed in FINDINGS §3.2.

**Rule adopted: a campaign counts only if it has a matching `Campaign N ended`
line.** That is exactly the H.26.7 invariant doing double duty — it marks
completion as well as proving the cycle works.

### H.28.3 Per-class detection replicates

Completed campaigns only:

| class | run1 | run2 | delta | named right (1 / 2) |
|---|---|---|---|---|
| `constantSpeedOffset` | 100.0% | 99.8% | **-0.2** | 43% / 37% |
| `randomSpeedOffset` | 92.7% | 93.6% | **+0.9** | 97% / 92% |
| `reversedHeading` | 81.3% | 86.5% | **+5.3** | 51% / 48% |

**Within 0.2-5.3 pp under independent random class draws and different campaign
lengths.** Per-class runtime detection is a reproducible measurement.

New classes from run 2: `accelerationMultiplication` **68.5%**, `suddenStop`
**39.5%** — both well detected relative to the two Part E failures, but a long
way below the top three. The per-class spread is 2.5% to 100%.

### H.28.4 The aggregate is a class-mix artefact — do not quote it

run1 **59.3%** vs run2 **82.3%**, same code, same fleet, same threshold. The
entire 23 pp gap is which classes the attacker happened to draw: run 1 got both
Part E failures, run 2 got neither.

Report **per-class rates**. An aggregate is only meaningful with the class mix
printed beside it, and neither aggregate is comparable to Stage 1's offline
Test recall (0.7252), whose mix is different again.

### H.28.5 Subtype naming is the standing weakness

Detection and naming diverge sharply and consistently across both runs:

- `randomSpeedOffset` — detected ~93%, named right **92-97%**
- `constantSpeedOffset` — detected ~100%, named right **37-43%**
- `reversedHeading` — detected ~81-87%, named right **48-51%**

A class can be reliably caught and reliably mislabelled. `constantSpeedOffset`
splits its naming almost evenly with `accelerationMultiplication` in both runs.
**Always report detection and naming as two numbers** — a single "accuracy"
figure conflates a 100% result with a 37% one.

---

## H.29 — the tie gate tested the wrong quantity, and Krum's real floor is f+4

`run3_v8` (6 vehicles, 25.6 min, 8 complete campaigns) is the first run where
the H.24 gates fired: 16 TIED, 1 DEGENERATE. Inspecting a round that *passed*
exposed a defect in the gate itself.

### H.29.1 The defect

```
Round 29: Scores: *client_0=0.0000 | client_1=0.0000
                  | client_2=0.5147 | client_3=0.0000
```

Three clients share the minimum. `argmin` returns whichever the client manager
listed first — arbitrary, exactly what the gate exists to prevent. But H.24
tested the **global spread** (`max - min` = 0.51), so the round passed.

Krum selects `argmin`. The only quantity that matters is whether the **minimum
is unique**. The correct test is the **margin between best and runner-up**,
which subsumes the old one (an all-identical vector has margin 0).

Re-scoring the three 6-vehicle runs:

| run | reported valid | minimum actually unique | overstated by |
|---|---|---|---|
| run1_v8 | 113 | **53** | 60 |
| run2_v8 | 161 | **115** | 46 |
| run3_v8 | 92 | **60** | 32 |

**138 of 366 rounds.** Third time a Krum count has been overstated (H.20 count
guard, H.24 no-op/vacuous, H.29 tie-at-minimum).

**The Byzantine claim is unaffected.** The attacker scores 54-108 against ~2.5
and is never near the minimum; every tied minimum is among honest clients.
170/170 poisoned rejections stand.

### H.29.2 The structural consequence: Krum needs n >= f+4

At `n = f+3` the neighbour count `k = n-f-2 = 1`, so each client's score is the
distance to its single nearest neighbour. **The globally closest PAIR are each
other's nearest neighbour, so they always share the smallest score.** The
minimum can never be unique at `n = f+3`, for any weight configuration.

`_KRUM_MIN_CLIENTS = KRUM_F + 3` is therefore the floor below which Krum is
*undefined*, not the floor at which it *works*. Unambiguous selection needs
`n >= f+4`. A 4-vehicle fleet at `KRUM_F=1` will now correctly produce **zero**
valid rounds, and the strategy warns about this at startup rather than letting
an operator discover it after a 20-minute run.

The floor constant is deliberately NOT raised — that is a design decision, and
silently changing the client requirement would break the compose files. The
warning plus the gate make the consequence visible.

### H.29.3 Why so many honest clients produce identical updates

All six vehicles receive the **same broadcast BSMs**, so their replay buffers
fill with the same attacker-derived windows. The only features that would
differentiate them are the 10 receiver-dependent ones — which carry **3.1% of
Stage 1's gain**. Effectively identical data in, identical weights out.

**The fleet is not non-IID; it is near-identical.** There is very little to
federate. Krum reliably *excludes* the attacker but frequently cannot
*discriminate among honest clients*. That is a property of broadcast-to-all
with shared attack traffic, and it is worth reporting as a finding rather than
engineering around.

It also cuts against the planned V1 feature removal: dropping receiver-
dependent features makes client updates MORE identical, not less.

### H.29.4 Changes

- `fl_server/server.py` — margin-based tie gate; records `krum_margin` and
  `n_at_min` in history and metrics; startup warning when the floor is `f+3`.
- `tests/test_phase20_krum_round_quality.py` — sections **[9]** (tie at the
  minimum with a wide spread — the run3 round 29 shape) and **[10]** (`n = f+3`
  can never be unique, `n = f+4` resolves it). **45 checks.**
- Fixture repairs in `test_phase18`, `test_phase19`, `test_phase8b`: all three
  used either `n = f+3` or evenly-spaced weights, both of which tie at the
  minimum by construction. Evenly spaced fills are a trap in every Krum test in
  this repo — several clients get identical nearest-neighbour sums.

Verified against the old gate: section [9] fails 3 checks and [10] fails 1.

**Suite: 18 files, 482 checks, all passing.**

### H.29.5 Also from run3_v8

- **Crypto asymmetry 80/76 is a teardown artefact**, not a bug — 4 vehicles
  were still in secure mode when the containers were stopped (last escalation
  17:28:32, run ended 17:29:08). Wait ~30 s after the last detection.
- **8 starts / 8 ends.** The campaign invariant is `ends in {starts-1, starts}`:
  `starts-1` when stopped mid-campaign, `starts` when stopped during an idle
  gap. Nothing was truncated in this run.
- **FP rate 3.12/min** vs 0.81 and 1.42. Tracks the class mix
  (`constantSpeedOffset` 10.6 FP/min, `zeroSpeedReport` 0.6), on counts of
  2-21 per campaign — suggestive, not established.

---

## H.30 — `benchmark/validate_range_rate.py`: the gate before any retrain

A standalone script, deliberately not a test: it answers one question that
decides whether the invariant-feature retrain (V3) is worth a Kaggle run.

**The feature.** With LOS unit vector `u = (p_s - p_r)/||p_s - p_r||` and
velocity vectors `v = speed * (cos h, sin h)`:

```
observed  = d(range)/dt
predicted = (v_s - v_r) . u        # from the CLAIMED speed and heading
error     = observed - predicted
```

**Why it should be frame-offset invariant.** `d(p_s - p_r)/dt = v_s - v_r`
exactly, and both terms are computed from the same (offset) geometry, so a
constant frame offset cancels. That matters here because the harness pairs
vehicles from four different SUMO maps, giving every relative geometry an
arbitrary constant offset. A feature that survives it works **with the files
exactly as they are** — no harness fix required.

**`--self-test` proves both properties without the dataset:**

| condition | honest median | falsified median | AUC |
|---|---|---|---|
| no frame offset | 0.0002 | 17.89 | **1.000** |
| **+50 km frame offset** | 0.0001 | 14.15 | **1.000** |

The honest residual is finite-difference discretisation, not signal. **The
invariance derivation holds empirically.**

**Against the real dataset** the script reports per-class median/p90/p99 and
AUC-vs-benign, and prints an explicit PASS / MARGINAL / FAIL verdict on whether
V3 is worth building. It exits 0 with SKIP when `dataset/flat/` is absent, so
it is safe to run anywhere.

Guards worth noting: it refuses to proceed without a `receiver_id` column
(grouping by sender alone would difference unrelated geometries and silently
invalidate the measurement), drops `dt <= 0` rows before percentiles, and
handles ties in the AUC rank-sum. It reads the RAW recorded columns, not the
engineered feature set, so it is independent of the contract it may change.

**Interpretation caveat printed by the tool:** a speed-only falsification with
an honest position SHOULD look benign here. Low AUC on those classes is
expected, not a fault.

---

## H.31 — the invariant-feature gate: run it, and it says DON'T do the retrain

`benchmark/validate_range_rate.py` was built (H.30) to decide whether a
frame-invariant receiver-relative feature was worth a Kaggle run. Run against
the real dataset it answered **no**, after four rounds of correcting the
measurement itself. The corrections matter as much as the answer.

### H.31.1 Four defects in the measurement, found by running it

**1. Wrong schema.** Guessed `receiver_id` / `sender_time`; the dataset has
`receiver_vehicle_id` / `rcvTime_ns`. Worse, `common/replay_source.py`
documents that **sender_id is reused across subsets**, so the track key must
include `scenario` and `subset`. Grouping by sender alone would have spliced
unrelated tracks, manufactured huge false range jumps and **faked a PASS**.

**2. Wrong heading convention.** SUMO/VeReMi report degrees **clockwise from
north**; the maths convention was assumed. Measured residual against actual
displacement: **147.5 deg (math) vs 2.3 deg (compass)**. This alone put the
benign reference at 19.9 m/s — the same order as the vehicles' own speed —
so every AUC in the first run was computed against noise. Now detected from
the data by `detect_heading_convention()`, not assumed.

**3. Wrong formulation for the cadence.** The first version projected relative
velocity onto the current line of sight and differenced the range — first
order, fine at 10 Hz, wrong at this dataset's **1 Hz**. Replaced with dead
reckoning of both vehicles from the previous claimed state, which is exact
under constant velocity.

**4. A self-test that could not fail.** The original fixture had both vehicles
driving east in parallel, so the line-of-sight bearing never rotated —
precisely the case where the broken formulation looks perfect. Now four cases
including 1 s cadence with crossing paths, failing if the honest median
exceeds 0.05 m/s.

After all four: benign median **19.929 -> 0.978 m/s**, usable rows
**46.0% -> 88.9%**.

### H.31.2 The result

| | range_rate_error | pos_consistency_error |
|---|---|---|
| mean AUC | 0.775 | 0.727 |
| **median AUC** | 0.849 | 0.807 |
| **classes won** | **2** | **8** (~equal 4) |

`pos_consistency_error` is sender-only dead reckoning and is **already Stage 1's
top feature at 22.9% of gain**. `range_rate_error` projects the same
inconsistency onto the line of sight, discarding the perpendicular component.

**The mean favours range_rate_error and the mean is misleading** — it is
dominated by two large gaps. An earlier version of the gate used the mean and
a ">=2 wins" threshold and reported PASS on 2-vs-8. Both mean and median are
now printed, and the gate is driven by win share.

### H.31.3 Both apparent wins are confounded

The two classes where `range_rate_error` led are the two where the **RECEIVER's
own reported position disagrees with its own reported velocity**:

| class | receiver self-inconsistency | >5 m/s | range_rate lead |
|---|---|---|---|
| `dataReplay` | **23.19 m/s** | 77.3% | +0.288 |
| `suddenStop` | **14.39 m/s** | 92.2% | +0.858 |
| `dosAttack` | 12.36 m/s | 86.2% | (lost anyway) |
| Benign and all others | ~1.05 m/s | ~4% | — |

Cause: for flooding and replay traffic, messages arrive faster than the
receiver's position is sampled, so the receiver appears frozen while claiming
to move; dividing by a small `dt` amplifies it. `range_rate_error` mixes sender
and receiver state, so **receiver staleness lands in the sender's score**.

Direct evidence, `suddenStop` sample rows: `receiver_pos_x/y` identical across
consecutive rows while `receiver_spd` decays 8.5 -> 5.5 -> 1.5 -> 0.07, giving
`range_rate_pred = -40.3` against `range_rate_obs = 0`.

`receiver_self_error` is now computed and printed as a column, and any
range_rate "win" on rows where it exceeds 3 m/s is marked `CONFOUND` and
excluded from the unique-contribution list. **GATE: MARGINAL -> prefer V1.**

### H.31.4 A hypothesis raised and refuted

`suddenStop`'s `pos_consistency_error` has a median of **exactly 0.000**
(95.4% of rows exactly zero) against a benign median of 1.080 — AUC 0.040,
i.e. anti-correlated. The first explanation offered was a label leak:
fabricated attack rows carrying no sensor noise.

**Refuted by `--noise-audit`:** every class has **0.0%** all-zero-noise rows and
mean |noise| 1.09-1.28, Benign included. There is no noise-based label proxy.

The real explanation is simpler and is a genuine property: `suddenStop` reports
`sender_spd = 0` for **100%** of rows with the position frozen, which is
*perfectly self-consistent*. A sender-only check cannot flag it — the vehicle's
claims agree with each other. It is detectable only as "suspiciously exact",
which would also fire on genuinely stopped vehicles at a traffic light.

The `--noise-audit` flag is kept: it is a cheap standing check on a dataset
assumption the whole project rests on, and it now records a clean result.

### H.31.5 Decision

**Build V1. Do not build the receiver-relative tier.**

- Drop `relative_distance` and `receiver_pos_x/y/z` — 3.1% of Stage 1 gain,
  100% of the runtime distribution shift.
- Do NOT add `range_rate_error`: it loses 8 classes to 2 against a feature
  already in the model, and both wins are receiver-staleness artefacts.
- The receiver-staleness finding is itself an argument FOR V1: any
  receiver-dependent feature inherits this sampling artefact.

**Cost of the gate: a few hours. Cost avoided: a Kaggle retrain, full artifact
regeneration, threshold recalibration and re-validation, for a feature that
would not have helped.** That is what the gate was for.

### H.31.6 What survives for the paper

- **Frame-offset invariance is proven** (`--self-test`): honest median 0.0000
  under a +50 km frame offset, AUC 1.000. The derivation is sound; the feature
  simply is not better than what is already there.
- **A clean characterisation:** both features detect *inconsistency between
  claimed kinematics and claimed trajectory*. Neither detects **internally
  consistent** falsification — `constantPositionOffset` (the offset cancels, by
  the same algebra that gives frame-offset invariance), `positionMirroring`,
  and `timeDelayAttack` all sit at ~0.5 AUC. That is a property, not a failure,
  and it explains three of the weakest classes in Part E.

---

## H.32 — V1 built: the feature contract is now selectable

Implements the decision from H.31. **Nothing is retrained yet** — this lands
the contract, the switch and the guardrails so the Kaggle run is the only
remaining step.

### H.32.1 The change

| | features | contents |
|---|---|---|
| **v0** | 33 | the 2026-08-04 contract, matching the artifacts in `model/` |
| **v1** | **27** | v0 minus six columns |

**Dropped:** `relative_distance`, `relative_speed_diff`,
`relative_heading_diff`, `receiver_pos_x`, `receiver_pos_y`, `receiver_pos_z`.

One rule: **drop anything computed from sender AND receiver state together,
plus the receiver's raw map coordinates.**

- `relative_distance` subtracts coordinates from unrelated frames — the
  runtime receiver is never the recorded one, and containers replay from four
  different SUMO maps. Dimensionally meaningless, not merely unusual.
- `relative_speed_diff` / `relative_heading_diff` are distribution-shifted
  rather than meaningless: co-located vehicles share a road and cluster near
  zero, cross-map pairs do not.
- `receiver_pos_x/y/z` are the listener's raw map coordinates — no
  misbehaviour signal, only map memorisation, and `receiver_pos_z` has zero
  splits in the shipped booster.

**Kept deliberately:** `receiver_spd/acl/hed` and `receiver_drivers_profile`.
The receiver's own state is valid under any pairing, a real vehicle genuinely
knows it, and these are **the only features that differ between vehicles
receiving the same broadcast** — dropping them would make every FL client's
update byte-identical and collapse Krum entirely (H.29).

**Measured cost: ~2.2% of Stage 1's total split gain.**

### H.32.2 Why a switch and not a replacement

`model/` still holds V0 artifacts. A hard swap would make every runtime feature
vector the wrong width. So `FEATURE_SET` selects, with **deliberately different
defaults per side**:

| file | default | why |
|---|---|---|
| `common/constants.py` | **v0** | drives the RUNTIME; must match shipped artifacts |
| `ids_gbt_tcn/feature_engineering.py` | **v1** | exists to TRAIN; the point is to train the new set |
| `gbt-tcn_v1.ipynb` cell 7 | **v1** | sets `os.environ["FEATURE_SET"]` before the FE cell |

`vehicle/ids_inference.py` already cross-checks the active list against the
shipped `stage1_feature_cols_*.json` and RAISES on mismatch (lines 145-151), so
a wrong setting fails at model load with a clear message rather than silently
producing garbage probabilities. **That guard is what makes the split defaults
safe.** After the V1 retrain, set `FEATURE_SET=v1` in the runtime environment
(or flip the `constants.py` default) — until then the vehicles will refuse to
start with V1 artifacts, which is the intended behaviour.

### H.32.3 Files changed

- `common/constants.py` — `_V0_NUMERIC_FEATURE_COLS` + `V1_DROPPED_FEATURES`
  literals, `FEATURE_SET` selection, full rationale in-line
- `ids_gbt_tcn/feature_engineering.py` — same structure, default v1
- `common/feature_engineering_online.py` — still COMPUTES every v0 field, then
  filters to the active set. Filter-not-delete for two reasons: one code path
  must serve both sets, and the dropped values stay available for diagnostics
  (H.31's receiver-staleness measurement needed exactly these). The assert now
  fails loudly on MISSING features and tolerates extras only from the v1 drop
  list
- `gbt-tcn_v1.ipynb` — new markdown + config cell (7) before the feature cell,
  and the feature cell converted to the same switchable structure
- `build_notebook.py` — equivalent cells added
- `tests/test_phase6_constants.py` — drift check rewritten

### H.32.4 The generator has diverged from the live notebook

`build_notebook.py` writes **`ids_training_gbt_tcn.ipynb`**, not
`gbt-tcn_v1.ipynb`. The live notebook is hand-maintained and the two are not
interchangeable (BUILD_PLAN already flagged the generator as producing the
run-3 configuration).

**Both were updated**, and the drift test now reads the LIVE notebook, so a
future divergence in the feature contract is caught. But regenerating from
`build_notebook.py` would still not reproduce `gbt-tcn_v1.ipynb`. Worth
resolving separately; not in scope here.

### H.32.5 Validation

The drift check no longer compares the active list — that would let v0 agree
everywhere while the v1 branches quietly diverged. It now checks:

1. **Source literals** `_V0_NUMERIC_FEATURE_COLS`, `V1_DROPPED_FEATURES`,
   `CATEGORICAL_FEATURE_COLS` agree across all three copies (constants,
   training module, live notebook) — independent of which set is active.
2. **The selection RULE** matches, by executing the notebook's own cell under
   BOTH settings and comparing against constants.py's rule.
3. The active runtime list is one of the two recognised lists, never something
   else.
4. V1 keeps `receiver_spd/acl/hed` (the H.29 constraint) and drops every one of
   the six.

`N_FEATURES` was pinned to 33 in the test; now expects 33 or 27 by set. The
invariant that survives is that it is DERIVED — a hardcoded 33 would have
passed a v1 run carrying a v0-shaped model.

**Full suite: 18 files, 493 checks, clean under BOTH `FEATURE_SET=v0` and
`FEATURE_SET=v1`.**

### H.32.6 What remains

1. Run `gbt-tcn_v1.ipynb` on Kaggle with `FEATURE_SET="v1"`.
2. **Recalibrate the threshold** — 0.995 was derived from V0's probability
   distribution and does NOT transfer (FINDINGS §3.3). Re-run
   `benchmark/threshold_analysis.py --predict` on a V1 Docker run.
3. Run `test_phase10_feature_parity.py` against real data on the dataset host —
   batch vs streaming drift is the classic failure here and it skips without
   the dataset.
4. Copy V1 artifacts into `model/`, set `FEATURE_SET=v1` in the runtime, rebuild
   images, re-measure per-class detection and naming.
5. **Do not mix images.** The Stage 2 TCN input width changes with the feature
   set, so a V1 server and a V0 client cannot exchange `state_dict`s.

---

## H.33 — V1 in Docker, and the analysers catch up with H.26

`run1_v9` (6 vehicles, 42.4 min, **FEATURE_SET=v1**, threshold 0.9681) is the
first Docker run on the V1 model.

### H.33.1 What worked

- **Contract machinery held.** Threshold 0.9681 loaded, Stage 2 at **291,614
  params** (V0: 293,918 — smaller by exactly the 6 dropped inputs),
  `stage1_feature_cols_*.json` validated against `constants.py` with no
  mismatch. All three services ran on V1.
- **0 replay discards. Crypto 123/123 symmetric.** No regressions.
- **FL buffers finally fill: 436 windows per client**, against V0's ceiling of
  ~137 and ~10 in earlier runs. `total_added == current`, so nothing is being
  capped away. This is the clearest, most class-independent V1 win.

### H.33.2 The 24.9% FL figure is warm-up, not regression

| minutes | VALID | DEGEN | TIED | VAC |
|---|---|---|---|---|
| 5-15 | 2 | **121** | 21 | 21 |
| 15-20 | 28 | 0 | 10 | 0 |
| 20-25 | 20 | 0 | 0 | 0 |
| 25-45 | 21 | 0 | 41 | 0 |

All 121 DEGENERATE rounds are in minutes 5-15, every one logging
`excluding 6/7 clients that reported 0 samples` — buffers had not filled. After
15 min: **69/120 valid (57%)**, one bucket at 100%.

**But the warm-up went from ~3 min (V0) to 12.1 min.** That matters for the
penetration sweep, where each cell is short: most of a cell could be warm-up.

### H.33.3 Detection looks transformed — and is confounded

| class | V0 @0.995 | V1 @0.9681 | delta |
|---|---|---|---|
| `suddenStop` | 39.5% | 99.6% | +60.1 |
| `zeroSpeedReport` | 45.8% | 91.8% | +46.0 |
| `accelerationMultiplication` | 70.1% | 83.0% | +12.9 |
| `positionMirroring` | 2.5% | 9.3% | +6.8 |
| `timeDelayAttack` | 3.1% | 3.5% | +0.3 |

**DO NOT QUOTE THIS TABLE.** The thresholds differ (0.9681 vs 0.995) and a
lower gate raises detection by construction. `suddenStop` +60 pp is what
lowering the threshold does, independent of the model.

### H.33.4 At a matched threshold the result is a wash

`threshold_analysis.py --predict` on this run:

| | V1 @0.995 (projected) | V0 @0.995 (measured, 6 veh) |
|---|---|---|
| precision | 0.978 | 0.984 / 0.993 / 0.994 |
| **FP rate** | **~2.2/min** | **0.81 / 1.42 / 3.12/min** |
| TP kept vs own calibrated | 69.7% | 85.6% |

**V1's FP rate at matched threshold is INSIDE V0's range, not below it.** And
V1 keeps fewer true positives at high thresholds, consistent with the offline
Stage 1 recall drop (0.7252 -> 0.7172) and a lower attacker-side median
(0.9980 vs V0's 0.9999). Separation is marginally wider (0.0147 vs 0.0099).

**The L10 claim — that V1 cuts runtime false positives — is NOT supported yet.**

Three variables moved at once: threshold, class mix, model. This run drew
`timeDelayAttack`, `dataReplay` x3, `positionMirroring` and
`trafficCongestionSybil` — six of nine campaigns are the hard or structurally
unnameable classes, which depresses TP volume and hence precision independently
of the model.

**Required: one 6-vehicle run at threshold 0.995 with `ATTACK_MODE` pinned** to
a class also present in a V0 run (`randomSpeedOffset` or `constantSpeedOffset`).
Threshold and class matched, model the only variable.

### H.33.5 Multi-campaign attribution — a metric bug from H.26

Both analysers keyed attacker ground truth by attacker id and **overwrote it
per campaign**:

```python
attacker_truth[m.group(1)] = m.group(2)      # last campaign wins
```

Correct until H.26, when there was exactly one campaign per run. After it, a
9-campaign run reported one class — and in `analyse_sweep.py`,
`subtype_naming_accuracy` is computed as "is the named class in the truth set",
so **every verdict from the other eight campaigns counted as WRONG.** The metric
collapsed toward zero for reasons unrelated to the IDS.

`threshold_analysis.py` was worse in a subtler way. Its regex read
`[AttackerReplay:...] replaying REAL '...'`, which the GENERATOR logs when it
loads a source subset — **1 match against 9 campaigns** on this run. Its
`--compare` guard then compared single labels, so two runs with entirely
different class mixes could pass as like-for-like. Exactly the mistake H.33.4
warns about, undetectable by the tool meant to catch it.

**Fixed:**

- `analyse_sweep.py` rewritten to a single ORDERED pass that tracks the active
  campaign and attributes each attacker verdict to it. Uses line order, not
  timestamps, so it works on both `docker compose logs` and the CSV export.
- Emits **per-class detection and naming** directly — the table that had to be
  reconstructed by hand for H.27/H.28. Denominator `messages_sent x receivers`,
  receivers counted from `Initialising benign vehicle` lines (`--receivers`
  overrides).
- **COMPLETED campaigns only** (H.28: a truncated final campaign scored 0.0%
  after 20 s of a 195-message run).
- **Replay discards counted and warned about** — a discarded message never
  reaches the IDS, so the rates are understated at non-zero discards (H.27.4).
- `threshold_analysis.py` now reads `[Campaign] Starting REAL '...'` (the real
  per-campaign line), collects every class, and compares SETS in `--compare`,
  printing what differs and telling the operator to pin `ATTACK_MODE`.

Verified against `run3_v8`: the analyser now reproduces the hand-built H.28
table exactly (`constantSpeedOffset` 99.5%, `randomPositionOffset` 97.1%,
`randomSpeedOffset` 92.6%, `accelerationMultiplication` 71.3%,
`zeroSpeedReport` 45.8%, `timeDelayAttack` 3.3%). The discard warning fires on
`run1_v5` (193 discards).

**Suite: 18 files, 489 checks, 0 failures.** (`test_phase13_bsm_cadence`
emits 8 or 9 checks depending on machine load — it is timing-sensitive; the
failure count is zero either way.)

### H.33.6 Status

V1 is safe to keep. It costs nothing offline (combined accuracy and weighted F1
unchanged to four decimals; Stage 2 macro F1 +2.0 pp), the guards work, and FL
is materially better fed. **But no runtime FP claim can be made until the
controlled run above.**

### H.34 — ATTACK_MODE accepts a class list, and cycles it

**How selection worked before.** `ATTACK_MODE="random"` drew
`self._rng.choice(ATTACK_CLASS_NAMES)` — uniform over all 15 attack classes,
**independently and with replacement**, once per campaign. Not a cycle, not a
shuffled group, no coverage guarantee. `run1_v9` is the signature: 9 campaigns,
7 distinct classes, `dataReplay` drawn **three times**.

Nor is it reproducible: the RNG seed is `abs(hash(VEHICLE_ID))` and Python
randomises string hashing per process unless `PYTHONHASHSEED` is set.

Anything other than `"random"` was treated as ONE exact class name. A
comma-separated list would reach `_resolve_mode()` and raise — loudly, but only
at the first campaign.

**Why a list is needed.** H.33.4 could not attribute a V0/V1 difference to the
model because three variables moved at once: threshold, class mix, and model.
Pinning the threshold is not enough — TP volume, and therefore precision,
depends heavily on which classes were drawn.

**Now:**

| `ATTACK_MODE` | behaviour |
|---|---|
| `random` | uniform over all 15, with replacement (unchanged) |
| `classA` | pinned, every campaign (unchanged) |
| `classA,classB,...` | **round-robin in the order given** |

Round-robin, not random-over-the-subset, deliberately: a random draw over two
classes can produce 8-of-one/1-of-the-other and silently unbalance the
comparison it was meant to control. A single pinned class is a round-robin of
length 1, so the change is backward compatible.

Validation moved to **import time** — an unknown class fails immediately with
the full valid list, instead of at the first campaign from inside the
generator. Whitespace around names is tolerated.

**Tests:** `test_phase21` section [8] — both classes run, strict alternation
(not a random draw), balanced to within one campaign, and nothing outside the
list. Sections [3]/[4] updated: selection now reads `ATTACK_MODE_RANDOM` /
`ATTACK_MODES`, so a test patching only the raw `ATTACK_MODE` string would have
silently exercised whatever the module imported with.

**Suite: 18 files, 493 checks, 0 failures.**

---

## H.35 — the controlled V1 comparison: L10 is NOT caused by the relative features

`run2_v9` (6 vehicles, 42.1 min, **FEATURE_SET=v1, threshold 0.995**) is the
matched-threshold run H.33.4 called for. It answers the question the project
has carried since L10 was opened, and the answer is negative.

### H.35.1 Like-for-like, threshold 0.995, 6 vehicles

| | V0 run1_v8 | V0 run2_v8 | V0 run3_v8 | **V1 run2_v9** |
|---|---|---|---|---|
| duration | 18.6 min | 23.9 min | 25.6 min | **42.1 min** |
| **FP rate** | 0.81/min | 1.42/min | **3.12/min** | **2.92/min** |
| precision | 0.9936 | 0.9933 | 0.9838 | **0.9828** |
| TP rate | 125.3/min | 212.2/min | 189.5/min | 166.3/min |
| replay discards | 0 | 0 | 0 | **0** |
| crypto | 45/45 | 84/84 | 80/76 | **83/83 symmetric** |
| poisoned rejected | — | 69/69 | — | **36/36** |
| selections with data | 113/113 | 161/161 | 92/92 | **105/105** |
| max samples/client | — | 124 | — | **353** |
| FL valid | 113 (86%) | 161 (89%) | 92 (70%) | **105 (37%)** |
| TIED / DEGENERATE | 0 / 0 | 0 / 0 | 16 / 1 | **161 / 0** |

### H.35.2 The negative result

**V1's false-positive rate (2.92/min) sits INSIDE V0's measured range
(0.81-3.12/min).** V1 removes the out-of-distribution `relative_*` and
`receiver_pos_*` features **entirely**, and the runtime false-positive rate did
not move.

**The `relative_*` features were not the cause of L10.**

This was the central hypothesis behind §6.2 and behind the whole V1 exercise.
It was reasoned carefully, the mechanism was real (cross-map coordinate
subtraction IS dimensionally meaningless), and it was wrong about the
consequence.

### H.35.3 Where the evidence now points

In the V1 booster's top-10 by split count:

```
sender_distance_to_road_edge  54000
sender_pos_x                  46404      <- #2
sender_pos_y                  44367      <- #3
dt_sender_roll_std            36695
pos_consistency_error         34660
```

With the receiver-side features gone, the model leans harder than ever on the
sender's **absolute map coordinates**. Benign vehicles replay real recorded
trajectories, so they occupy real map positions — and get flagged when those
coordinates fall in regions the model associates with attacks. That is **map
memorisation**, which is V2's target (`sender_pos_x/y/z`), not V1's.

Supporting detail: false positives are spread evenly across the fleet
(vehicle_02 33, vehicle_01 26, vehicle_03 26, vehicle_06 25, vehicle_04 13) —
a systematic model property, not one misbehaving container.

### H.35.4 What V1 DID deliver

**Subtype naming, pooled across all campaigns, at a matched threshold:**

| | V0 (3 runs pooled) | **V1 run2_v9** |
|---|---|---|
| naming accuracy | **63%** | **78%** |

Per class where comparable:

| class | V0 detect | V1 detect | V0 name | V1 name |
|---|---|---|---|---|
| `accelerationMultiplication` | 70.1% | **73.8%** | 64% | **81%** |
| `randomSpeedOffset` | 93.1% | **97.0%** | 93% | 93% |
| `positionMirroring` | 2.5% | 2.5% | 10% | 3% |

New in V1's draw: `dataReplay` naming **97%**, `feignedBraking` **97%**,
`dosAttack` **93%**.

This tracks the offline Stage 2 macro F1 gain (+2.0 pp) and improves the
project's weakest reported metric. Buffers also fill nearly 3x better
(353 vs 124 samples per client).

### H.35.5 The FL regression, and why it is ironic

**161 TIED rounds, 105/284 valid (37%)** against V0's 70-89%. Valid rounds per
minute fell from ~6.7 to ~2.5.

The cause is H.29 amplified: V1 fills buffers to 353-436 windows, so every
client now has plenty of data — but they all buffer the **same broadcast
attacker traffic**, so their local updates converge to near-identical and Krum
cannot discriminate among them. **Better buffer filling makes ties MORE likely,
not less.**

The Byzantine claim is unaffected: **36/36 poisoned updates rejected, all 105
selections trained on real data, ZERO degenerate rounds** (against 121 in
`run1_v9` and 1 in `run3_v8`).

### H.35.6 Decision

**1. Ship V1.** It costs nothing offline (combined accuracy and weighted F1
unchanged to four decimals), improves naming by 15 pp, and removes a
methodological flaw that was indefensible regardless of whether it caused
false positives — subtracting coordinates from unrelated SUMO maps is wrong
whatever the downstream effect.

**2. Close L10 as INVESTIGATED, NOT RESOLVED.** Report the bound honestly:
**0.8-3.1 FP/min at threshold 0.995 on a 6-vehicle fleet**, with V1 as evidence
that the relative features are not the cause. A quantified limitation with a
tested-and-refuted hypothesis is a stronger position than an unexamined caveat.

**3. Do not block on it.** Proceed to the penetration sweep, FL-TP's Table II,
family-level naming, and writing up.

**4. V2 is optional.** Now well-motivated by the split-count evidence, but it is
another Kaggle run plus another recalibration, and the project does not need it.

### H.35.7 Caveat on this run

`ATTACK_MODE` was still `random`: 12 campaigns across 7 classes, only 3 shared
with the V0 runs. **The threshold is matched, which is what the FP-rate
comparison needs** — FP rate does not depend on which attack classes were
drawn, since false positives are by definition benign traffic. But the
*precision* and *per-class detection* comparisons still carry class-mix noise.

A fully clean pair would be one V0 and one V1 run both pinned via H.34
(`ATTACK_MODE="randomSpeedOffset,constantSpeedOffset"`). It would sharpen the
naming and detection deltas; it would not change the FP-rate conclusion.

---

## H.36 — L10 attributed and CLOSED: three hypotheses, three refutations

`benchmark/attribute_false_positives.py` answers, without a retrain, what
actually pushes benign rows over the Stage 1 gate. It uses LightGBM's
`predict(pred_contrib=True)` on the SHIPPED booster, so it measures the model
in `model/` rather than speculating about one that does not exist yet.

### H.36.1 Result

V1 booster, `highway_2/Test`, threshold 0.9681, 300 false positives against 300
correctly-classified benign rows:

| group | upward push toward false positives |
|---|---|
| physics_consistency | **29.0%** |
| timing | 12.7% |
| road_geometry | 10.1% |
| **sender_absolute_position** | **0.9%** |
| **receiver_dependent** | **0.1%** |
| (ungrouped — sender kinematics and their rolling stats) | 47.2% |

Top individual contributors:

| feature | share |
|---|---|
| `sender_spd_roll_mean` | 21.7% |
| `pos_consistency_error` | 15.4% |
| `pos_delta_mag` | 11.5% |
| `sender_distance_to_road_edge` | 10.1% |
| `dt_sender` | 7.1% |
| `sender_acl` / `sender_spd` | 6.6% / 6.2% |
| `sender_pos_x` | **0.9%** |

**GATE: NO-GO.** Absolute sender position accounts for 0.9%. The
memorisation hypothesis is refuted, and V2 is cancelled.

`receiver_dependent` at 0.1% independently reconfirms H.35 from a completely
different measurement: the surviving receiver features contribute almost
nothing to the errors, so removing the rest was never going to move the rate.

### H.36.2 What actually causes the false positives

**Every top driver is the sender's OWN reported motion** — rolling speed
statistics, position/velocity consistency, displacement magnitude, road
geometry, message timing. Not the pairing. Not map position.

Benign vehicles whose own kinematics look atypical get flagged.

This joins up with H.31: the benign floor of `pos_consistency_error` is
~1.08 m/s, and that floor **is the dataset's injected sensor noise**
(`sender_pos_noise`, `spd_noise`, `hed_noise` — the `--noise-audit` confirmed
every class carries it). Benign vehicles with noisier-than-average readings
drift over the gate. That is a property of the model and the data, and no
feature removal addresses it.

### H.36.3 The reframe — this is the model's ordinary error rate

| | false positives as a share of benign traffic |
|---|---|
| V0 offline, Stage 1 Test confusion matrix | 24,046 / 3,781,919 = **0.64%** |
| V1 offline, this slice @ 0.9681 | 2,321 / 303,629 = **0.76%** |

**There is no runtime-specific inflation left to explain.** The rate measured
here is what the detector does on benign traffic anywhere.

The original L10 headline needs the same correction. FINDINGS §6.1 read
"~20-25% of runtime verdicts flag benign vehicles" — that is FP as a share of
VERDICTS, measured at threshold 0.9635 during runs where the attacker was
silent for most of the run (H.26). Measured properly on `run2_v9`:
**123 FP / 7,131 verdicts = 1.7%.**

The 20-25% figure was overwhelmingly the single-campaign attacker defect and
the old threshold, not a detection weakness.

### H.36.4 Three hypotheses, three refutations, three methods

| # | hypothesis | refuted by | evidence |
|---|---|---|---|
| 1 | `relative_*` features are OOD and cause the FPs | **H.35** | removed them, retrained; matched-threshold FP rate 2.92/min vs V0's 0.81-3.12/min — unchanged |
| 2 | a frame-invariant `range_rate_error` can replace them | **H.31** | loses 8 classes to 2 against `pos_consistency_error`; both apparent wins are receiver-staleness artefacts |
| 3 | absolute-position memorisation causes the FPs | **H.36** | 0.9% of the upward push |

Each was argued carefully, each was plausible, each was wrong — and each was
settled by a measurement rather than an argument. The three gates
(`validate_range_rate.py`, the matched-threshold run, and
`attribute_false_positives.py`) together cost about two days and avoided two
Kaggle retrains plus a week of harness work (B1/B2/B3).

### H.36.5 B1/B2/B3 are cancelled, and here is the proof

The harness fixes — pin the scenario (B1), overlap time windows (B2), spatial
clustering (B3) — existed to make the receiver-relative features physically
meaningful. Checked directly against the shipped contract:

```
features depending on the sender-receiver PAIRING: NONE
receiver features that are its OWN state: receiver_spd, receiver_acl,
                                          receiver_hed, receiver_drivers_profile
```

**Not one feature in the V1 model depends on which vehicles are paired.** V1
deleted the ones that did. B1-B3 cannot change detection behaviour by a single
verdict. B1 is one env var that would now do nothing; B3 was a week of work
behind a feasibility gate.

They would matter again ONLY if receiver-relative features were reintroduced,
which H.31 measured as not worth doing.

### H.36.6 L10: CLOSED as characterised

**Statement for the paper:**

> Residual false positives are driven by the sender's own kinematic and
> physics-consistency features (physics-consistency 29%, timing 13%, road
> geometry 10%), not by the replay harness's sender/receiver pairing (0.1%) or
> by memorisation of map coordinates (0.9%). The rate matches the detector's
> offline behaviour (0.76% vs 0.64% of benign traffic), so it is the model's
> intrinsic error rate rather than a runtime artefact. At threshold 0.995 on a
> 6-vehicle fleet this is 0.8-3.1 false positives per minute, or 1.7% of
> verdicts.

**No further work is indicated.** The remaining contributors —
`pos_consistency_error`, `sender_spd_roll_mean`, `sender_distance_to_road_edge`
— are the features the detector fundamentally depends on. Removing them would
not trade error for accuracy; it would remove the detector.

### H.36.7 Caveat on the measurement

`highway_2` only, 4 parquet files, 300 FP vs 300 TN sampled. A wider run
(`--scenario all --max-fp 2000`) would tighten the percentages. The
0.9%-vs-29% gap is far too large for sampling to flip, and the group ordering
is what the decision rests on — but the exact shares should be re-measured
before being quoted as precise figures.

`benchmark/attribute_false_positives.py` is deliberately version-agnostic: it
reads the feature list from the shipped `stage1_feature_cols_*.json` rather
than from `common/constants.py`, so `--model-dir` re-attributes an archived V0
or V1 set unchanged. Verified: `add_features()` reproduces both the 33-column
V0 contract and the 27-column V1 contract.

---

## H.37 — FL-TP's Table II is not a class list, and the 5-family collapse is a category error

`fl_base_paper.pdf` (Wang & Yan, *Federated Learning-based Vehicle Trajectory
Prediction against Cyberattacks*) has been read. It corrects a premise this
repo has carried since Part H.

### H.37.1 What Table II actually is

Recorded in five places as *"FL-TP's Table II class list"*, blocking the Paper 1
comparison. **Table II is titled "EXPERIMENTAL PERFORMANCE".** It reports
prediction accuracy and prediction error by attack penetration (25/50/75%)
against fleet size (FL-TP-4 / FL-TP-10 / FL-TP-20).

**There is no class list in it.** The blocker was never obtainable because it
does not exist.

The class inventory is in the prose (§V.A) and in Table I
(`Cyberattack Types / Penetration: 5 / [0.25, 0.75]`).

### H.37.2 FL-TP's five attacks are all POSITION falsification

> "The bogus message types contain constant, constant offset, random, random
> offset, and eventual stop."

Original VeReMi (LuST/SUMO/VEINS), five attack types plus benign — **six
classes total, every attack a position falsification.**

Under our taxonomy all five collapse into a **single** family,
`PositionFalsification`.

### H.37.3 The collapse compares different things

`benchmark/benchmark_ids.py::FLTP_FAMILY` exists to produce "a 5-class metric
comparable to FL-TP's 5 classes". But:

| | what the 5 are |
|---|---|
| **FL-TP** | five attack SUBTYPES, all within one behavioural family |
| **ours** | five FAMILIES spanning position, speed, heading, replay/timing, DoS/Sybil |

Both are the number 5 and they measure entirely different things. **Any number
produced by that collapse would have been meaningless against FL-TP** — worse
than the file's own caveat feared ("a 5-class metric built on the wrong 5
classes is worse than no 5-class metric").

Against NextGen's 15 classes there are roughly **two clean correspondences** —
`constantPositionOffset`, `randomPositionOffset` — plus `eventual stop`
loosely resembling `suddenStop`. Nothing matches our speed, heading, replay,
DoS or Sybil classes, because the original VeReMi does not contain them.

**Decision: abandon the collapse as a Paper 1 comparison.** Keep `FLTP_FAMILY`
only as OUR internal behavioural grouping, and rename the reporting so nothing
implies FL-TP provenance.

### H.37.4 Their accuracy metric is not exact-match either

> "True judgment means that the error between the predicted attack ID and the
> actual attack ID is less than the decision threshold η"

FL-TP's `Prediction accuracy = TJ / (TJ + FJ)` treats **attack IDs as
ordinal** — predicting ID 2 when the truth is ID 3 counts as correct if η
permits. That is not exact-match multi-class accuracy.

So their **0.959-0.979** is not directly comparable to our 16-way **0.9563**
even setting class counts aside, and η is not recoverable from the paper. Any
head-to-head accuracy claim must state this.

### H.37.5 What IS comparable — and Paper 1 is unblocked

**The experimental protocol matches exactly.** FL-TP sweeps penetration
**0.25 / 0.50 / 0.75** across fleets of **4 / 10 / 20** (Table I, Table II) —
which is precisely what `benchmark/run_penetration_sweep.sh` already
implements, and precisely what §9 of the requirements asked for.

The comparison is the SWEEP, not a class-level metric. Paper 1 was never
blocked on an unobtainable table; it is blocked on nine Docker runs.

Caveats to carry into it:
- FL-TP's fleets are 4/10/20; our 10- and 20-vehicle cells hit the host CPU
  oversubscription artefact (FINDINGS §7.2), so those cells measure the host as
  much as the design.
- FL-TP's attack mix is five position falsifications; ours is whatever
  `ATTACK_MODE` draws. Use H.34's list form to pin a comparable mix.

### H.37.6 Documentation corrected

`FINDINGS.md`, `CLAUDE.md`, `benchmark/README.md`, `benchmark/METRICS_FOR_PAPER.md`
and `benchmark/benchmark_ids.py` all recorded "obtain FL-TP's Table II class
list" as an outstanding item. All corrected.

## H.38 — family name + family-level confidence on the console

The runtime named the exact subtype and nothing else. Two numbers measured on
the same predictions (H.33/run2_v9): **exact naming ~80%, family naming ~93%**.
The gap is not noise — `suddenConstantSpeed` is named correctly **0%** of the
time and placed in the right family **90%** of the time. The model reliably
knows WHAT KIND of attack it is seeing while being unreliable about which
subtype, and only the unreliable half reached the operator.

**Scope, as specified: add two fields to the two existing console lines. Change
nothing else.** No new log line, no field reordering, no removal.

### H.38.1 The contract — `ATTACK_FAMILY` in `class_taxonomy.py`

The map already existed, but as a private literal inside
`benchmark/benchmark_ids.py` (`FLTP_FAMILY`) — a benchmark-only artefact the
runtime could not see. It is now defined **once**, in `common/class_taxonomy.py`,
and is part of the frozen contract:

- `ATTACK_FAMILY` — 16 entries, all of `CLASS_NAMES`, **5 attack families**
  (`DoS_Sybil`, `HeadingFalsification`, `PositionFalsification`, `ReplayTiming`,
  `SpeedFalsification`) plus `Benign` mapped to itself.
- `FAMILY_NAMES` / `N_FAMILIES` — **derived**, sorted, Benign excluded.
  `N_FAMILIES == 5` is asserted, never hardcoded.
- A module-level **totality guard**: any class added to `CLASS_NAMES` without a
  family raises `ValueError` at import. Without it, a new class would silently
  log `family='unknown'` in production.
- `family_of()` **returns** `UNKNOWN_FAMILY` rather than raising — a verdict
  must never be lost because its family could not be resolved.

**Five, not four.** Folding `HeadingFalsification` into `PositionFalsification`
measures better (V0 naming 90% → 97%) because `reversedHeading` and
`positionMirroring` are mutually confused. Five is kept deliberately: it is the
finer grouping, an analyser can always collapse further, and logging four would
destroy the distinction irreversibly. This is a decision about what the log
*preserves*, not about which number looks best.

**Not an FL-TP comparison.** Per H.37 the family map carries an explicit warning
against presenting any number from it as an FL-TP result.

### H.38.2 Family confidence is the SUMMED softmax, not the winner's own

`ids_inference._run_stage2` computes it as the sum of the Stage 2 softmax over
every class in the winner's family:

```python
family = family_of(class_name)
family_confidence = float(sum(p for k, p in enumerate(probs)
                              if ATTACK_FAMILY.get(STAGE2_CLASS_NAMES[k]) == family))
```

This is the model's actual belief in the family, which is the whole point: the
line can legitimately read *41% `constantSpeedOffset`, 94% speed falsification*
— low subtype certainty, high family certainty. Properties pinned by test:
`family_conf >= exact_conf` always, `<= 1.0`, and summing over all families
recovers the full softmax mass. Reporting the winner's own probability instead
would have added a second copy of `stage2_conf` and told the operator nothing.

Short-window and Stage-1-only paths emit `UNKNOWN_FAMILY`, never a guess.

### H.38.3 The log lines — APPEND ONLY

```
[IDS] sender=attacker_01 class='accelerationMultiplication' stage1_prob=0.9972
      stage2_conf=0.4100 family='SpeedFalsification' family_conf=0.9400
[vehicle_04] WARN ATTACK CLASS: sender='attacker_01'
      class='accelerationMultiplication' conf=0.410 stage=stage1_stage2
      is_confident=True family='SpeedFalsification' family_conf=0.940
```

Every pre-H.38 field keeps its position and format. Appending is what makes the
old regexes keep working; inserting would have silently broken every analyser
and every captured log in the repo.

### H.38.4 Backward compatibility — both formats parse

`analyse_sweep.py` gained `RE_V_FAMILY` as a **separate optional-tail** regex
rather than extending `RE_V_NAMED`. Consequence that matters: a pre-H.38 log
reports `family_accuracy = None`, rendered `-`, **not 0%**. "Not logged" and
"always wrong" must not look the same — every captured run in this repo predates
H.38, and reporting them at 0% family accuracy would have manufactured a
regression out of thin air.

### H.38.5 Every consumer moved together

| consumer | change |
|---|---|
| `common/class_taxonomy.py` | owns `ATTACK_FAMILY`, `FAMILY_NAMES`, `N_FAMILIES`, `UNKNOWN_FAMILY`, `family_of` |
| `common/constants.py` | re-exports (identity-checked, does not redefine) |
| `benchmark/benchmark_ids.py` | `FLTP_FAMILY = ATTACK_FAMILY` — literal deleted |
| `vehicle/ids_inference.py` | `InferenceResult` +2 fields; `_run_stage2` returns 4-tuple |
| `vehicle/vehicle.py` | ATTACK CLASS line appends the two fields |
| `benchmark/analyse_sweep.py` | `RE_V_FAMILY`, `family_accuracy`, `mean_family_confidence` |

`InferenceResult` gained the fields with **defaults** — `defaults=(UNKNOWN_FAMILY,
0.0)`. Without them, `test_phase1_fixes.py` and `test_phase8b_crypto_refinements.py`
both died on `TypeError: missing 2 required positional arguments`: they construct
the tuple positionally with 6 args. Two options existed — update the call sites,
or default the fields. Defaulting is correct here because those tests exercise
crypto and controller paths where the family is genuinely not known, and
`unknown` is the honest value for them.

### H.38.6 Drift tests

- `tests/test_phase6_constants.py` (56 checks) — new
  `test_attack_family_single_definition()`: `constants.ATTACK_FAMILY is
  class_taxonomy.ATTACK_FAMILY`, `benchmark_ids.FLTP_FAMILY is ATTACK_FAMILY`,
  and **no second literal family map anywhere in the tree** (the check that
  would have caught the original `FLTP_FAMILY` duplication).
- `tests/test_phase22_family_logging.py` (24 checks) — totality of the map,
  the summed-softmax property against a hand-built probability vector (so it
  runs with no trained model present), append-only log format asserted against
  the real source, old **and** new lines parsing, `family_accuracy >=
  naming_accuracy`, pre-H.38 log yielding `None` not `0%`, and short window →
  `unknown`.

### H.38.7 Unrelated flake fixed in passing

`test_phase21` asserted that idle gaps between attacker campaigns are not all
identical. Under the compressed test constants (0.05-0.10 s idle windows) the
loop's **1 s idle-poll granularity** quantises every gap to exactly 1.0 s, so
the assertion was measuring poll granularity, not randomness, and failed
intermittently under parallel load. It now asserts randomisation only on gaps
above the poll floor; `_start_idle`'s use of `rng.uniform` is covered directly
in section [5] of that file.

## H.39 — full migration to V1: the FEATURE_SET switch is gone from the runtime

H.32 introduced `FEATURE_SET=v0|v1` so the V1 retrain could be evaluated without
breaking a runtime that still shipped V0 artifacts. That reason expired the
moment `model/` was replaced with V1 artifacts. What was left was a switch whose
DEFAULT no longer matched the only model in the tree.

### H.39.1 The state that triggered this

| | |
|---|---|
| `model/` ships | V1 only — 27 cols, no `relative_*`, no `receiver_pos_*` |
| `constants.py` defaulted to | v0 — 33 cols |
| compose files in this tree setting it | **none of the three** |

```
default FEATURE_SET = v0 | active cols = 33
shipped model cols  = 27
MATCH: False
```

The v9 runs were healthy because the machine that ran them had a compose file
carrying `FEATURE_SET: "v1"` on vehicle, attacker and fl_server. That file was
diffed against this tree's `docker-compose.yml` and is **identical apart from
those three lines**, so no other setting drifted and every v9 number stands.

But the working configuration lived only on that machine. This tree could not
reproduce the runs it documents.

### H.39.2 The failure was asymmetric, which is the real argument

Measured, not assumed:

- **Vehicle / attacker** — `ids_inference.py` has cross-checked the active list
  against the shipped `stage1_feature_cols_*.json` since Phase 10. Clear error,
  at startup.
- **FL server** — had no such check, but it did NOT run on silently. It builds
  `TCNClassifier(n_numeric_features=len(NUMERIC_FEATURE_COLS))` from the
  env-dependent constant and then loads the shipped Stage 2 baseline into it, so
  a width mismatch raised at startup too — as
  `RuntimeError: size mismatch for tcn.0.conv1.parametrizations.weight.original1:
  copying a param with shape torch.Size([96, 37, 3])`. Correct, and useless: it
  names torch, not the contract, and gives an operator nothing to act on.
- **Mixed-width images in one fleet** (a V0 vehicle image against a V1 server)
  is the case that survives to FL time: only **2 of 38 tensors** differ and the
  parameter count is identical (136,770 vs 135,234 floats), and Krum's
  `np.linalg.norm(flat[i] - flat[j])` breaks on the length mismatch first.

Nothing corrupted silently — every path raises, which is worth stating plainly
rather than overselling the danger. What was wrong is diagnosability: no failure
mentioned `FEATURE_SET`, and **nine places had to agree** (3 services x 3 compose
files) for a setting whose only correct value was the one the code could have
assumed. The new guard replaces a torch shape dump with a sentence naming the
contract, the file, and the fact that the runtime is frozen.

### H.39.3 What changed

| file | change |
|---|---|
| `common/constants.py` | `NUMERIC_FEATURE_COLS` is a flat 25-column literal; the env read and `_V0_NUMERIC_FEATURE_COLS` are deleted; `V1_DROPPED_FEATURES` KEPT (`feature_engineering_online.py` still computes those six for diagnostics and asserts against the list) |
| `ids_gbt_tcn/feature_engineering.py` | `FEATURE_SET` -> **`TRAIN_FEATURE_SET`**, still v0/v1, now warns that v0 artifacts cannot be deployed |
| `build_notebook.py` + `ids_training_gbt_tcn.ipynb` | same rename, regenerated |
| `fl_server/server.py` | **new startup guard** cross-checking the shipped feature cols — the server now fails as loudly as the vehicle |
| `docker-compose.yml` | a DO-NOT-ADD note where someone would reach for the variable |
| `tests/test_phase6_constants.py` | branch removed; three new checks (below) |

**The training side keeps the choice deliberately.** H.35's controlled
comparison — "dropping the relative features did NOT change the FP rate, 2.92/min
vs V0's 0.81-3.12/min" — is only checkable if a V0 model can still be built. The
rename is the point: the old name was read by BOTH the notebook and the runtime,
so `export FEATURE_SET=v0` for a training run could follow you into
`docker compose up`. Different name, no shared blast radius.

**The executed notebooks (`gbt-tcn_v0/v1.ipynb`) were NOT rewritten.** They are
the record of what actually ran on Kaggle, outputs included; changing their
source to a variable name that did not exist at the time would falsify that
record. The drift test checks them by **effective column list** instead of by
variable name.

### H.39.4 New checks

1. **`FEATURE_SET` in the environment is inert** — verified by re-importing
   `constants.py` in a subprocess with `FEATURE_SET=v0` set and asserting
   `N_FEATURES == 27`. Checked by behaviour, not by grepping the source: a
   comment mentioning the variable is fine, a read is not.
2. **The training side's v1 selection reproduces the runtime literal exactly**,
   and **v0 is still reproducible** (31 numeric).
3. **The shipped artifacts match the runtime contract.** Previously enforced only
   inside a running container, so a mismatch was a Docker-run failure rather
   than a test failure. It is now both.

The FL server guard was tested in both directions: `model/` loads, and a
v0-shaped `stage1_feature_cols_*.json` is rejected at startup rather than in
round 1.

### H.39.5 Consequence for future work

A feature-set change is now a **retrain + new artifacts + image rebuild**, never
an environment variable. That is the honest cost: the switch made it look
cheaper than it is, and the price of the illusion was a fleet-wide contract that
could be half-applied. The other two compose files needed no edit at all — with
the switch gone there is nothing for them to be out of sync about.

## H.40 — the penetration sweep is unblocked

Three blockers, all verified against the real files before anything changed.

### H.40.1 The blockers

| # | blocker | consequence |
|---|---|---|
| 1 | `container_name: v2v_attacker` | Compose refuses `--scale attacker` above 1 |
| 2 | `VEHICLE_ID: attacker_01` pinned in compose | every replica announces ONE identity |
| 3 | `analyse_sweep.py` tracked ONE global campaign | verdicts graded against the wrong attacker |

(2) is not cosmetic. N attackers sharing one id means receivers see one sender,
the FL server gets N clients claiming one id, and blacklisting one blacklists
all. (3) is the same bug as H.33 one level up: with 15 attackers each cycling
independent campaigns, a single `cur` scores every verdict against whichever
attacker started most recently — roughly 14 of every 15 verdicts graded against
the wrong ground truth, collapsing naming accuracy for reasons unrelated to the
IDS.

### H.40.2 Fixes

- `attacker/entrypoint.sh` derives `attacker_NN` from a Redis counter, exactly
  as `vehicle/entrypoint.sh` derives `vehicle_NN`. A **separate key**
  (`attacker_counter`) so the two id spaces cannot collide. An explicitly-set
  `VEHICLE_ID` still wins, so single-attacker runs are unchanged.
- `docker-compose.yml` drops `container_name` and the pinned `VEHICLE_ID` from
  the attacker. `fl_server` keeps its name — it is a singleton.
- `analyse_sweep.py` keys campaigns **by attacker**: `RE_CAMPAIGN_START` now
  captures the id, `active` is a dict, and `_campaign_for(sender)` resolves a
  verdict to the campaign that sender was running. An id-less fallback keeps
  hand-trimmed logs parsing. Output gains a per-attacker breakdown.
- Verified against `run2_v9`: output is **byte-identical** to before the change.

### H.40.3 Krum, which the sweep was silently misconfiguring

The script never set `KRUM_F`, so every cell would have run at the compose
default of 1 while up to 15 of 20 clients poisoned. Krum selects the client
**closest to its neighbours** — a large, mutually-similar attacker cluster is
exactly what it would pick. The run would look successful and mean nothing.

`KRUM_F` is now the actual attacker count, and each cell records whether Krum's
floor `n > f + 2` can be met at all. Three of the nine cells cannot:

| cell | benign | attackers | n | f | Krum feasible |
|---|---|---|---|---|---|
| 4v / 0.50 | 2 | 2 | 4 | 2 | **no** |
| 4v / 0.75 | 1 | 3 | 4 | 3 | **no** |
| 10v / 0.75 | 2 | 8 | 10 | 8 | **no** |

Those rows measure **detection only**, and `krum_feasible: false` says so in
the meta file. `MIN_*_CLIENTS` now counts every client rather than only the
benign ones — attackers connect too, and are the population under test.

### H.40.4 The remaining blocker is hardware, not code

FINDINGS §7.2 measured the 10-vehicle emulation hitting a host CPU wall (1,222
replay rejections against 0 at 4 vehicles). The 10- and 20-vehicle cells will
partly measure the host. Options, in order of preference:

1. **Run the full grid on a bigger machine.** Nine runs at `DURATION=600` is
   ~1.5 h plus builds. The only option that produces the complete
   FL-TP-comparable table.
2. **Run 4-vehicle cells honestly and mark 10/20 host-limited.** Defensible if
   the constraint is stated with the discard counts as evidence.
3. **Reduce `DURATION` rather than fleet size.** Shorter runs cost campaigns
   (the denominator), not fidelity — better than an oversubscribed host,
   because a truncated campaign is excluded by the completed-campaign rule
   while an oversubscribed one silently distorts every rate.
4. **Cloud burst for the grid only.** The images build from this tree and need
   the dataset mounted; `preflight.py` verifies a fresh machine.

Do **not** raise `REPLAY_SPEED_MULTIPLIER` to compress a run: it changes
inter-message timing, which feeds `dt_sender` and every rolling feature, so it
would alter the signal being measured.

## H.41 — six reference papers, two provenance tiers

The base-paper set changed: VeReMi NextGen (the dataset's own paper) becomes
primary, alongside the Gurjar et al. FL paper and the ETAS/VW PQC paper. The
previous three are kept as citations at lower provenance.

### H.41.1 Why the switch was right

`benchmark_ids.py` had been comparing a 16-class cascade against a **data
article's illustrative Random Forest** — binary, on the *original* VeReMi. The
NextGen paper ships **Table II**: CaTch, a nine-detector plausibility MDS, per
attack, per scenario, thresholds optimised per scenario, on **the same 15
attacks and the same Test split we run**. A true like-for-like, sitting inside
the dataset we were already using.

Result (AS RECORDED AT THE TIME; **corrected by H.86 to better on 14 of 15,
mean F1 0.389 -> 0.765** — the figure below came from a §2.4 table that had
gone stale against `our_offline_results.py`):
**better on 12 of 14 shared attacks; mean F1 0.389 -> 0.771.** Largest
gains exactly where the paper says CaTch is blind (temporal and acceleration
attacks). FINDINGS §2.4 has the full table and the two we lose.

### H.41.2 New modules

- `benchmark/paper_reference.py` — every PUBLISHED number, tagged [P],
  transcribed once. CaTch Table II, Table III (Extension vs NextGen difficulty),
  and structured entries for all six papers with their category mismatches
  recorded as data rather than prose.
- `benchmark/our_offline_results.py` — every MEASURED number, tagged [M], for
  **both** V0 and V1, per class.

Deliberately **no numeric table** is transcribed for Gurjar et al.: their
results are published as **figures**, so any per-metric value would be read off
a chart — an estimate wearing a published number's clothes. What is citable is
the design (Flower, FedProx wins, client counts 1/3/5/8/10, RSU-level clients)
and the fact that they have **no adversarial client at all** — verified by
searching the full text for Krum/Byzantine/poisoning: zero hits. Our Krum result
therefore fills a gap rather than beating a baseline, and `benchmark_ids.py`
prints it that way.

### H.41.3 A correction the new module forced

Recorded claim: V1 lifted combined macro F1 0.7688 -> 0.7853, +1.65 pp.
**Wrong.** V0's combined eval covered **16** classes, V1's **15** — V0 included
`trafficCongestionSybil` (F1 0.644, below V0's own macro mean) through the
section-8b relational classifier; V1's run never executed that section and no
Sybil artifact ships in `model/`.

```
V0 over its 16 classes      0.7689
V0 over the SAME 15 as V1   0.7772
V1 over 15                  0.7852
like-for-like delta         +0.80 pp, not +1.65 pp
```

Half the reported gain was a class leaving the denominator. Per class the change
is a redistribution: `suddenConstantSpeed` +10.9 pp and `zeroSpeedReport`
+6.2 pp, against `positionMirroring` -4.6 pp and `accelerationMultiplication`
-2.4 pp.

### H.41.4 Thresholds — 0.9681 ships, 0.995 is the recalibrated run

Confirmed as the standing convention: `model/stage1_metrics_*.json` carries
**0.9681**, and recalibrated runs are done at **0.995**. Both are real operating
points, and FINDINGS §3.3 presents the trade-off rather than picking whichever
flatters.

**Would 0.999 change anything?** Measured across three runs captured at 0.995:

| run | model | TP kept at 0.999 | FP kept | precision 0.995 -> 0.999 |
|---|---|---|---|---|
| run1_v8 | V0 | 87.0% | 13.3% | 0.9936 -> 0.999 |
| run2_v8 | V0 | 85.9% | 5.9% | 0.9933 -> 1.000 |
| run2_v9 | V1 | 86.2% | 49.6% | 0.9828 -> 0.990 |

**The cost is consistent; the benefit is not.** True-positive loss replicates
tightly at **13-14%** across all three runs and both model versions — a property
of the probability distribution, not of one run. FP removal swings from 94% down
to **50%** on the V1 run, which is the model actually deployed.

**Recommendation: stay at 0.995.** On the deployed model, 0.999 buys +0.7 pp of
precision for 13.8% of detections and still leaves half the false positives. The
reason is in the separation stats: attacker min 0.9950 against benign min
0.9952, benign median 0.9989 against attacker median 0.9999 — above 0.995 the
two distributions sit essentially on top of each other, so no threshold in that
range separates them cleanly. 0.9995 reaches precision 0.995 but costs ~20% of
true positives.

One caveat worth testing if it matters: these are **verdict-tier** numbers. The
blacklist tier (the one that flips crypto mode) ran at precision 0.4583 in
run2_v9 and was not separately swept here.

## H.42 — the benign-path NameError, the wrong V1 log, and stage-1-only classes

Three findings, one root cause: **checks that read source text instead of
running code**, and **numbers transcribed without verifying their source**.

### H.42.1 Every benign message raised NameError

H.38 wrote this into the Benign branch of `ids_inference._run_inference`:

```python
family=family_of(class_name),
```

`class_name` is bound only by the Stage 2 path further down, which that branch
`return`s before reaching. So **every benign message — the overwhelmingly
common path in the system — raised `NameError: name 'class_name' is not
defined`.**

It shipped because the H.38 test asserted the literal string:

```python
check("...and Benign uses its own family, not an attack family",
      'family=family_of(class_name)' in ids_src)
```

A source-text assertion cannot see an unbound name; it passed *because* the
bug was present. Fixed to `family_of(BENIGN_CLASS_NAME)`, with
`BENIGN_CLASS_NAME` added to the frozen taxonomy (derived from
`CLASS_NAMES[BENIGN_CLASS_IDX]`, not a second literal).

**The replacement guard is structural.** `tests/test_phase24_stage1_only.py`
drives the real `_run_inference` with faked models, and adds an AST check that
no local is READ before it is ASSIGNED. That check was itself wrong on the
first attempt — it used `setdefault` while walking with `ast.walk`, which is
breadth-first, so "first occurrence" was not the earliest line and the guard
passed on the re-injected bug. Verified by re-injecting: it now reports
`flagged: ['class_name']`. **A guard nobody has watched fail is not a guard.**

### H.42.2 A notebook's saved outputs were mistaken for the deployed run

**`gbt-tcn_v1.ipynb` IS the training file** that produced the current model and
every artifact in `model/` — its code contains the complete pipeline, section 8b
included. One notebook, TWO executions; the question is which one each file
records.

| | classes | macro F1 | section 8b | Stage 1 Test vs shipped |
|---|---|---|---|---|
| `gbt-tcn-v1.log` — the COMPLETE run | **16** | **0.7782** | **ran** | **matches exactly** |
| the .ipynb's STORED OUTPUTS — an earlier partial execution | 15 | 0.7853 | absent | does not match |

The notebook's saved cells are stale: only 8 of 13 code cells carry output,
execution counts skip 6, and `section 8b` never appears in them.

H.41 transcribed those **stored outputs** and concluded that V0 (16-way) and V1
(15-way) were not comparable and the real gain was +0.80 pp. **Both halves were
wrong.** The deployed V1 run is 16-way and does include `trafficCongestionSybil`
via the section-8b relational classifier, exactly as V0 does.

```
V0 macro F1 (16 classes)   0.7689   (log reports 0.7688)
V1 macro F1 (16 classes)   0.7782
delta                      +0.93 pp, like for like, no caveat needed
```

Identification is mechanical, not a judgement call: `gbt-tcn-v1.log`'s Stage 1
Test line (acc 0.9437 / P 0.9551 / R 0.7172 / F1 0.8192 / AUC 0.9283) and its
calibrated threshold 0.9681 match `model/stage1_metrics_*.json` exactly. The
notebook's (0.9461 / 0.9693 / 0.7199 / 0.8262 / 0.9300) do not.

**Rule now recorded in `our_offline_results.py`: a notebook's saved outputs are
not a record of the deployed run — verify against the shipped artifacts before
transcribing.** Saved cells can predate the execution that produced `model/`. `like_for_like_macro_f1()` is
kept, and `V0_ONLY_CLASSES`/`V1_ONLY_CLASSES` are computed in BOTH directions,
so a future model evaluated over a different class list still cannot be
compared naively.

Corrected per-class picture (V0 -> V1, shared 16): `suddenConstantSpeed`
**+15.7 pp** and `zeroSpeedReport` **+6.8 pp**, against `suddenStop`
**-6.7 pp** and `trafficCongestionSybil` **-2.0 pp**. A redistribution with a
small net gain, not a uniform lift.

### H.42.3 `trafficCongestionSybil` is a STAGE-1-ONLY class

New frozen contract in `common/class_taxonomy.py`:

```python
STAGE1_ONLY_CLASSES = (SYBIL_CLASS_NAME,)
def is_stage1_only(class_name) -> bool
```

**Why it is structural, not a training deficiency.** The attack works by many
phantom identities each sending roughly ONE message. Stage 2 is a sequence
model over `WINDOW_SIZE=15` messages from a single sender; the attack is
*defined* by never producing such a sequence. No amount of training changes
that.

**Offline it IS named**, by the separate relational Sybil classifier
(`sybil_relational_clf_*.joblib`, section 8b), which uses receiver-
NEIGHBOURHOOD features. Both shipped runs include it — which is exactly why the
combined pipeline is a 16-way metric in both, and why H.42.2's "15-way" reading
was a symptom of using the wrong log.

**At runtime it is Stage-1-only.** The online feature engine deliberately does
not compute neighbourhood features and that classifier is not shipped in
`model/`.

What changed, per the requirement that it be reported as a Stage-1-only
detection in the `DoS_Sybil` family:

- **`analyse_sweep.py`** scores a stage-1-only class as what it is:
  `naming_accuracy = None` ("n/a"), **not 0%**; `family_accuracy` resolved from
  the frozen contract (a detection of this class IS a `DoS_Sybil` detection);
  the row is tagged `[stage1-only]` with an explanation printed beneath it.
  Scoring its `unknown` subtypes as naming FAILURES measured the taxonomy
  rather than the model, and dragged the aggregate down for free.
- **`ids_inference.py`** now emits `stage=stage1_only family=... family_conf=...`
  on the short-window log line too. Those fields were missing, so every
  Stage-1-only verdict was invisible to the H.38 family regex and an analyser
  could not distinguish "no family logged" from "family not applicable".

**One thing deliberately NOT done.** A live vehicle does **not** claim a
Stage-1-only detection *is* Sybil. A short window looks identical whatever
caused it — a genuinely new sender, a restarted container, or Sybil — so
asserting Sybil would be a guess dressed as a verdict. The runtime reports
"malicious, stage1_only, subtype not determined"; the analyser resolves the
family from campaign ground truth. Naming Sybil live would require shipping the
relational classifier AND computing neighbourhood features online, which is a
deliberate architectural exclusion, not an oversight.

## H.43 — run1_v10 review: the fixes hold, and two new defects

First Docker run since H.38. 4 vehicles + 1 attacker, threshold 0.995, V1 model,
20.3 minutes. `docker-logs-run1_v10_4Vehicles_Calibrated995_AfterFixes.csv`.

### H.43.1 What the run confirms

| feature | verdict | evidence in the log |
|---|---|---|
| H.42 benign-path fix | **CONFIRMED** | 0 tracebacks / NameErrors across 26,393 vehicle lines |
| H.38 family on `[IDS]` | works | `class='reversedHeading' ... family='HeadingFalsification' family_conf=1.0000` |
| H.38 family on ATTACK CLASS | works | `... stage=stage1_only is_confident=True family='unknown' family_conf=0.995` |
| H.42 stage1-only log line | works | 43 occurrences, all carrying `stage=`, `family=`, `family_conf=` |
| H.39 feature contract | works | threshold 0.9950 loaded; ZERO contract-mismatch errors, so both startup guards passed |
| H.40 per-attacker attribution | untested | one attacker ran; the multi-attacker path was never exercised |
| H.42 Sybil stage1-only | untested | no Sybil campaign drawn |

The H.42 confirmation is the one that mattered. That branch had never executed
outside unit tests, and between H.38 and H.42 it raised `NameError` on every
benign message — the dominant path.

**Family reporting proved out on real traffic for the first time.** This is the
first log in the repo whose family columns are numeric rather than `-`. And it
shows exactly the case H.38 was built for: `suddenConstantSpeed` at **1% exact
naming, 96% family**.

### H.43.2 DEFECT 1 — the H.40 attacker-id fix was inert

`attacker/Dockerfile` carried `ENV VEHICLE_ID="attacker_01"`. H.40 removed the
same setting from `docker-compose.yml` and stopped there. **An env var baked
into the IMAGE is still set**, so `entrypoint.sh`'s `[ -z "$VEHICLE_ID" ]` was
false and the Redis counter never ran.

Proof in the log: `"Requesting attacker ID from Redis"` appears **ZERO times**.
`--scale attacker=N` would still have produced N replicas all announcing
`attacker_01` — precisely the blocker H.40 claimed to remove, so the penetration
sweep was still blocked.

**This is the second time this exact trap has been hit.** H.20/H.23 was
`MIN_FIT_CLIENTS` baked into `fl_server/Dockerfile` making the compose fix
inert. The lesson was documented and then repeated.

Fixed: the ENV is removed, and `test_phase23` now greps the Dockerfile as well
as compose. Verified by re-injecting the ENV — the check flags it.

### H.43.3 DEFECT 2 — the below-floor path was a busy loop, and it ate its own evidence

`_below_floor()` logged and returned without sleeping, so the round loop span as
fast as the CPU allowed whenever the fleet was short.

Measured: after the fleet stopped, the server advanced rounds **2396 -> 3394 in
five seconds (~200 rounds/s)**, two ERROR lines per round.

The consequence is what makes this more than a CPU-waste bug. `fl_server`
contributed **exactly 10,000 lines to the export, all inside the final 5
seconds** — the docker-log export's line cap. Rounds 1..2395 were pushed out
entirely, so **the FL history for run1_v10 is unrecoverable**: whether Krum ran,
whether the poisoned update was rejected, how many rounds completed. None of it
survives. The defect destroyed the evidence for the subsystem it lived in.

Fixed with `BELOW_FLOOR_BACKOFF_S` (default 10 s): 720,000 rounds/hour -> 360.
Kept separate from `VACUOUS_BACKOFF_S` (5 s) deliberately — a vacuous round
means clients are connected but idle (retry soon), while below-floor means they
are absent (nothing changes in milliseconds).

`tests/test_phase25_below_floor_backoff.py` MEASURES the sleep rather than
grepping for it, checks that a healthy round is not taxed, and pins the
zero-value escape hatch that `test_phase19` needs to stay under its 45 s
watchdog.

### H.43.4 Detection quality — best run recorded, and it is CONFOUNDED

| run | veh | min | FP | FP/min | FP per veh-min | FP as % of verdicts |
|---|---|---|---|---|---|---|
| run1_v8 | 6 | 18.6 | 15 | 0.81 | 0.135 | 0.640% |
| run2_v8 | 6 | 23.9 | 34 | 1.42 | 0.237 | 0.667% |
| run3_v8 | 6 | 25.6 | 80 | 3.12 | 0.520 | 1.620% |
| run2_v9 | 6 | 42.1 | 123 | 2.92 | 0.486 | 1.725% |
| **run1_v10** | **4** | **20.3** | **1** | **0.05** | **0.012** | **0.036%** |

Precision **0.9996**, best recorded (previous best 0.9936). Blacklist precision
0.800 against 0.219-0.542 — but that is 5 events, do not lean on it. Zero replay
discards. Crypto 8/8 symmetric.

**Even normalised per vehicle-minute the false positives are 10-42x lower.**
Too large to be noise.

**This may challenge a CLOSED finding, and the run cannot settle it.** FINDINGS
§6 closed L10 by arguing the runtime FP rate (0.76% of benign traffic) matched
the model's offline rate (0.64%), so it was the detector's intrinsic error.
run1_v10 is **0.036% — about 18x BELOW the offline rate.**

The plausible mechanism is mechanistic rather than hand-wavy: `dt_sender` and
every rolling feature are TIMING-derived, and H.36's SHAP attribution put the
FPs mainly on physics-consistency (29%) and timing (13%). Host CPU contention
distorts exactly those inputs, and FINDINGS §7.2 already measured a CPU wall at
higher vehicle counts. If that holds, a meaningful share of L10 was an emulation
artefact rather than the detector.

**Not reopening L10 on this evidence.** Two variables moved at once — fleet size
6 -> 4 AND the H.38-H.42 code — and the class mix differs (v10 drew none of the
hard classes). The clean experiment is a **6-vehicle run on the same machine
with the current build**: same fleet size as run2_v9, only the code changed. If
FPs return to ~0.5/veh-min, L10 stands as characterised but is load-dependent;
if they stay near zero, §6's attribution needs revising.

### H.43.5 What the next run needs

1. **Rebuild.** Both fixes touch images (`attacker/Dockerfile`,
   `fl_server/server.py`); `docker compose up` alone will not pick them up.
2. **6 vehicles** — breaks the confound in H.43.4.
3. **A Sybil campaign** (`ATTACK_MODE="trafficCongestionSybil,dosAttack"`) to
   exercise the H.42 stage-1-only path end to end.
4. **Two attackers** to exercise the multi-attacker attribution this run could
   not — the real prerequisite for the penetration sweep.
5. **Check the FL block survives the export this time.** With the backoff in
   place the server should emit tens of lines, not 10,000, so rounds from the
   start of the run should be present.

## H.44 — wait for the fleet instead of burning empty rounds

H.43's fixed backoff stopped the busy loop but kept the wrong shape: the server
still consumed a ROUND every `BELOW_FLOOR_BACKOFF_S` seconds against a fleet
that was not there. Rounds are not free — they advance `NUM_ROUNDS`, drive
checkpoint cadence, and land in the analyser's FL statistics, so a disconnected
fleet quietly inflates every FL count in the report. run1_v10 reached round
**3394** almost entirely on empty rounds.

### H.44.1 The change

After `BELOW_FLOOR_WAIT_AFTER_ROUNDS` (default **5**) DISTINCT below-floor
rounds, `_below_floor()` stops retrying per-round and calls `_wait_for_fleet()`
— the same untimed "wait for the first client, then grace + stability" the
server already runs at startup. One long wait replaces an unbounded series of
empty rounds.

Reusing `_wait_for_fleet` rather than writing a second waiting mechanism keeps
the H.22 property that matters: **no timeout before the first client**, because
container boot was measured at 41-80 s and any pre-arrival timer is a guess.

### H.44.2 Two details that would have been bugs

- **Counted by distinct ROUND NUMBER, not by call.** `configure_fit` and
  `configure_evaluate` both reach `_below_floor` in the same round (that is
  H.23's fix — both must return rather than block). Counting calls would double
  the count and silently halve the threshold.
- **Only the `fit` phase may trigger the wait.** Otherwise a single round could
  settle twice — once from each phase — and the second settle would run against
  a fleet the first had just finished waiting for.

The counter resets after every wait, so a fleet that returns SHORT starts
counting again rather than re-entering the wait immediately.

### H.44.3 Test

`tests/test_phase25_below_floor_backoff.py` §5 drives the real `_below_floor`
with a client manager that is empty for the first polls and then returns the
fleet, so the wait must TERMINATE rather than hang. It pins the round-not-call
counting, the fit-only trigger, and the counter reset.

The fixture was wrong on the first attempt — it flipped to "healthy" two polls
in, which made `_below_floor` return early on the threshold round, so nothing
waited and three checks failed for a reason that had nothing to do with the
code under test. `empty_polls` has to cover `_below_floor`'s OWN
`num_available()` call in every preceding round, not just the wait's polling.

### H.44.4 Interaction with the backoff

`BELOW_FLOOR_BACKOFF_S` (10 s) still applies to the first
`BELOW_FLOOR_WAIT_AFTER_ROUNDS` rounds, so a brief blip — a client restarting,
a straggler reconnecting — is absorbed without a full settle. Only a sustained
outage escalates to the wait. Set `BELOW_FLOOR_WAIT_AFTER_ROUNDS=0` to disable
the escalation and keep backoff-only behaviour.

## H.45 — two parsers for one env var, and two FL pacing defects

### H.45.1 ATTACK_MODE: the list form had never worked

`ATTACK_MODE="trafficCongestionSybil, dosAttack"` killed the attacker container
at startup, before a single campaign ran:

    ValueError: ATTACK_MODE 'trafficCongestionSybil, dosAttack' is not a real
    VeReMi NextGen attack class

H.34 added the comma-separated list form and taught `attacker.py` to read it —
split on commas, strip whitespace, validate each entry. **`generator.py` was
never told**, and compared the WHOLE RAW STRING against the class list.
`attacker.py` then constructs the generator with `attack_mode=None`, and

    requested = attack_mode or os.environ.get("ATTACK_MODE", "random")

falls straight back to the raw string. So the value passed one validator and was
rejected by the other, in the same process, at import.

Whitespace was NOT the cause: `"a,b"` fails identically, because only
`attacker.py` stripped. **The list form had never worked end to end in either
spelling** — H.34 tested `ATTACK_MODES` parsing but never constructed a
generator from it.

Fixed by making `generator.parse_attack_modes` THE definition and importing it
into `attacker.py`. One string, one parser. `tests/test_phase26` pins the
invariant that was violated: the generator's seed must equal the first class
attacker.py round-robins over, for every accepted spelling.

### H.45.2 The FL backoff fired per PHASE, not per round

run1_v12 measured a 20 s gap between empty rounds against
`BELOW_FLOOR_BACKOFF_S=10`:

```
03:30:23  +10s  round 202 fit        clients=0
03:30:33  +10s  round 202 evaluate   clients=0
03:30:43  +10s  round 203 fit        clients=0
```

`configure_fit` and `configure_evaluate` both reach `_below_floor`, so the sleep
happened twice per round. It is a per-round rate limit; it now fires only on
the `fit` phase. Measured after the fix: 1x the backoff per round.

### H.45.3 Zero clients waited out the round threshold

H.44 escalates to `_wait_for_fleet` after 5 below-floor rounds. But "3 clients
when 4 are needed" and "nobody is connected" were sharing that branch. The first
is a transient worth retrying — a client restarting, a straggler reconnecting.
The second cannot improve by retrying; there is nothing to retry against.

run1_v12 burned rounds 201-205 and **70 seconds** at `clients=0` before doing
the one useful thing. Zero clients now escalates on the FIRST below-floor round:
0 rounds burned.

A short-but-nonzero fleet still takes the patient path, which
`tests/test_phase25` [6] pins in both directions.

### H.45.4 A test-fixture lesson

Sections [2], [4] and [5] of `test_phase25` used `FakeManager(0)` as a
convenient "below floor" value. After H.45.3, zero clients MEANS "escalate and
wait", so those sections blocked forever against a manager that never returns a
fleet. They now use a short-but-nonzero fleet (3 of 4).

The semantics of a fixture value changed underneath tests that were using it as
an arbitrary placeholder. Worth remembering: a fixture that encodes "any value
in this category" silently becomes wrong when the code starts distinguishing
cases within that category.

## H.46 — the Sybil result was manufactured, and the runtime Sybil is not Sybil

### H.46.1 The error

H.42 scored `trafficCongestionSybil` as **naming = n/a** and **family = 100%**,
reasoning that Stage 2 structurally cannot name it, so measuring naming would
measure the taxonomy rather than the model.

run1_v12 pinned Sybil and DoS and disproved the premise outright:

| during trafficCongestionSybil campaigns | |
|---|---|
| verdicts NAMED by Stage 2 | **97.5%** (1,502 of 1,540) |
| named `suddenConstantSpeed` | 1,173 |
| named `dosAttack` | 302 |
| stage-1-only (window < 15) | 2.5% |
| logged family `SpeedFalsification` | **79.4%** |
| logged family `DoS_Sybil` (the true one) | **20.1%** |

**The analyser reported 100% family accuracy where the measured value is
20.1%.** It manufactured a result and hid a 79% misnaming.

### H.46.2 Why the premise failed

"Many phantom identities each sending ~1 message" is a property of the
**DATASET**. It is not a property of our **RUNTIME**.

The attacker replays every Sybil row under its OWN single identity
(`attacker_01`), so the receiver sees one continuous sender, the per-sender
window fills normally, and Stage 2 names it — wrongly, because
`trafficCongestionSybil` is not in its 14-class output space. Window sizes on
the few short-window verdicts ranged 1-14, not a constant 1, which is the
signature of a normal sender whose window occasionally resets rather than of
phantom identities.

**So the runtime Sybil numbers measure a single-identity replay of Sybil-derived
kinematics, NOT a Sybil attack.** That is a limitation of the harness, not of
the detector, and it must be stated wherever a runtime Sybil number appears.

### H.46.3 The correction

Every class is now scored identically, from what was actually logged:

```
trafficCongestionSybil   640 sent  1,540 det  40.1% rate  exact 0%  family 20%
```

`stage1_only` survives as METADATA so the reporter can explain WHY exact naming
is structurally ~0% (Stage 2 cannot emit the class) — but the 0% is shown, not
suppressed, and the family figure is measured, never credited from the contract.

### H.46.4 The general lesson

The H.42 rule was derived from a property of the dataset and applied to runtime
without checking that the property survived the harness. A metric that CANNOT
report a bad number is not a metric. `naming = n/a` was unfalsifiable by
construction, which is exactly why it hid a 79% error for a full release cycle.

## H.47 — blacklist precision: one false verdict escalated the whole vehicle

### H.47.1 The defect and the gate

`result.is_confident` — a single Stage 1 verdict over threshold — blacklisted
the sender, alerted the fleet, and flipped this vehicle's crypto mode.

Measured blacklist precision:

| run | blacklistings | of which FALSE | precision |
|---|---|---|---|
| run1_v11 | 17 | 15 | **0.118** |
| run1_v12 | 52 | 41 | **0.212** |

Four of every five crypto escalations were provoked by benign neighbours.

`BLACKLIST_MIN_DETECTIONS` (3) within `BLACKLIST_WINDOW_S` (10 s) now gates the
network action. The defaults are derived, not guessed — measured per receiver
in run1_v12 within any 5 s window:

    attacker_01     30-35 detections   -> clears a 3-in-10s bar tenfold
    benign FPs      often 1-2, isolated

A detection below the bar is still LOGGED (`ATTACK SUSPECTED`), so nothing
becomes invisible; only the network action waits for corroboration.
`BLACKLIST_MIN_DETECTIONS=1` restores the old behaviour.

### H.47.2 The real cause is the RECEIVER, not the fleet

> **SUPERSEDED BY H.50.** The per-receiver concentration below is a real
> observation, but the attribution is refuted: the SAME receiver replaying the
> SAME recorded sender produced 0 false positives in run2_v9 and 13 in
> run1_v12, and two vehicles on the same scenario differ by 15x. The cause is
> run-conditional, not a stable property of the receiver. See H.50.

Replaying run1_v12's measured cadences through the gate suppresses 8 of 14
false-positive pairs — not all — because false positives also arrive in
clusters (up to 14-15 within 5 s). Per-receiver attribution explains why:

| receiver | FPs | share | replaying |
|---|---|---|---|
| vehicle-2 | 228 | **89.1%** | urban_7/Test/urban_7 |
| vehicle-5 | 22 | 8.6% | urban_2 |
| vehicle-1/3/4/6 | 0-3 | <2% each | urban_2, highway_2, highway_7 |

**One receiver produced 89% of all false positives in run1_v12**, and it flagged
EVERY other vehicle. The concentration is not a one-off — measured on FP
blacklistings across three runs, the top receiver accounts for **67% / 58% /
56%**.

That is decisive about the mechanism. A uniform "intrinsic detector error rate"
would spread evenly across receivers. This does not. The features that differ
between receivers evaluating the SAME broadcast are exactly
`receiver_spd/acl/hed` and `receiver_drivers_profile` — the receiver's own
state, which V1 deliberately kept (H.29: removing them would make every FL
client's update byte-identical and collapse Krum). So a receiver whose own
replayed trajectory sits in an unusual region of feature space scores every
message it evaluates toward malicious.

**This is a fourth explanation for L10, and the best-supported one.** It also
explains the 40x run-to-run variance in FP rate that neither the "intrinsic
rate" nor the CPU-contention hypothesis accounted for: the rate depends on WHICH
SCENARIO a container happens to draw. FINDINGS §6 should be revised
accordingly — it currently attributes L10 to the detector's intrinsic error
rate on the strength of a runtime/offline rate match (0.76% vs 0.64%) that now
looks coincidental.

A `FANOUT` warning fires when one receiver blacklists BLACKLIST_FANOUT_WARN (3)
distinct senders, surfacing the condition in the log. It warns rather than
suppressing: a genuinely surrounded vehicle must still defend itself, and
silently withholding protection is the worse failure.

### H.47.3 What this does not fix

The gate is consequence control. It reduces the blast radius of a false
positive from "blacklist + fleet alert + crypto escalation" to "a log line",
but it does not reduce the false-positive RATE, and it does not help a receiver
that is generating clustered FPs at 14 per 5 s. Fixing that needs either a
retrain without receiver-state features (rejected in H.29 for the Krum reason)
or per-receiver calibration — neither is a runtime change.

### H.47.4 Sequencing note

Two tests (`test_phase1_fixes`, `test_phase8b_crypto_refinements`) construct
`Vehicle` via `__new__` and assert that the FIRST detection escalates. They
exercise the CONTROLLER path, not the accumulation policy, so they now set
`BLACKLIST_MIN_DETECTIONS = 1` explicitly. `_should_blacklist` also
lazily initialises its state, so bypassing `__init__` cannot raise
AttributeError — the same lesson as H.38's `InferenceResult` defaults: adding
required state breaks every existing construction site.

## H.48 — feasibility: multi-identity Sybil (Option A)

H.46 established that the runtime Sybil replay is not a Sybil attack: every row
is published under ONE identity, so windows fill and Stage 2 names it. Option A
is to publish each Sybil message under a DISTINCT identity, making the runtime
reproduce the attack the dataset describes.

**Verdict: FEASIBLE, and cheaper than expected — the blocker I assumed does not
exist. Estimated 1.5-2.5 days. RECOMMENDED if a genuine Sybil result is wanted;
otherwise state the H.46 limitation and move on.**

### H.48.1 The assumed blocker is not real

The concern was that a phantom identity would have no certificate, so the
crypto layer would reject its messages before the IDS ever saw them, making a
faithful Sybil impossible without building a PKI.

**Checked against the code, and it does not apply:**

- `crypto_switch._generate_keypair()` mints identity keys **in-process at
  startup**. There is no PKI, no certificate authority, no registry of
  authorised sender ids. The module docstring is explicit that per-process
  identity is "what this proves and doesn't prove without a real PKI".
- `network_controller` already treats **`sig_pub` as "the cryptographically
  meaningful identity anchor"**, with a separate sig_pub-keyed blacklist
  (Phase 8b) and bounded identity-root retention (Phase 16,
  `IDENTITY_ROOT_MAX_GENERATIONS = 9`).
- `common/network_keys/` holds NETWORK-level keys (ECDH/Kyber for the shared
  channel and FL), not per-vehicle identities. Nothing there enumerates who is
  allowed to speak.

So an attacker that mints N keypairs and signs each phantom message with a
different one produces N identities that **verify correctly**. That is not a
gap being exploited — it is precisely the insider-Sybil threat the system is
supposed to face, and the absence of a PKI is already a documented limitation.

### H.48.2 Measured cost of minting identities

`_generate_keypair`, this machine, mean of 5:

| key type | per key | 50 identities | 200 identities |
|---|---|---|---|
| ecdsa (MODE_NORMAL) | **1.01 ms** | 0.05 s | 0.2 s |
| falcon512 (MODE_SECURE) | **25.56 ms** | 1.28 s | 5.1 s |
| falcon1024 | 102.87 ms | 5.1 s | 20.6 s |

Minting is a startup cost, paid once. Even 200 FALCON-512 identities is 5
seconds against a container boot already measured at 41-80 s. **Key generation
is not the constraint.**

Per-message cost is unchanged: one signature per message either way. The
receiver's verification cost is also unchanged per message — but there will be
MORE messages accepted, because today's single-identity replay is partly
absorbed by per-sender windowing.

### H.48.3 What actually has to change

**1. `crypto_switch.sign_and_encrypt` — the real work.**
Signature is `sign_and_encrypt(message, mode)`, and the identity comes from
`_get_identity_keypair()`, a **process-level singleton cached per key_type**.
There is no way to sign as another identity. This needs a new parameter or a
parallel entry point, and it touches a frozen contract used by every sender
path in the project.

Lowest-risk shape: keep `sign_and_encrypt` exactly as it is and add
`sign_and_encrypt_as(message, mode, identity)`, so no existing caller changes
and the new path is opt-in. The identity object must carry both the keypair and
the epoch/beacon state that `_get_identity_keypair` currently owns, or the
beacon-binding tests (Phase 13) will fail.

**2. `attacker/attacker.py` — mint a pool, rotate per message.**
Generate `SYBIL_IDENTITY_COUNT` (default ~50) identities at startup, and during
a Sybil campaign publish each message with a distinct `sender_id`
(`attacker_01_s042`) signed by that identity's key. Non-Sybil campaigns keep
the single-identity path unchanged.

**3. `benchmark/analyse_sweep.py` — ground truth and attribution.**
- `_is_attacker()` is `sender.startswith("attacker")`. Phantom ids must keep
  that prefix, and if they do, TP/FP ground truth keeps working untouched.
- `_campaign_for(sender)` looks up `active[sender]`. Phantom ids will not match
  their parent container's campaign, so every Sybil verdict would be
  unattributed. Needs a parent derivation (`attacker_01_s042 -> attacker_01`).
- `per_attacker` would otherwise report 50 "attackers". Same fix.

**4. Receiver-side effects to watch, not to change.**
- `ids_inference._windows[sender]` is keyed by sender id, so N phantoms create
  N windows of <=15 entries. Memory is trivial; the point is that windows will
  now correctly FAIL to fill, which is the property being restored.
- Phase 16's bounded identity retention will finally be exercised under load —
  worth watching rather than pre-emptively tuning.
- The H.47 blacklist gate requires 3 detections within 10 s **from the same
  sender**. A phantom that sends one message can never reach that bar, so a
  multi-identity Sybil will produce many `ATTACK SUSPECTED` lines and no
  blacklisting. **That is arguably correct** — blacklisting a one-shot identity
  achieves nothing — but it means Sybil defence needs an aggregate signal
  (e.g. rate of distinct new identities per unit time), which does not exist
  today and is NOT in scope for Option A.

### H.48.4 Cost breakdown

| item | estimate |
|---|---|
| `sign_and_encrypt_as` + identity plumbing | 0.5 day |
| attacker identity pool + per-message rotation | 0.5 day |
| analyser parent-id derivation (2 call sites) | 0.25 day |
| new test phase (multi-identity, ground truth, window non-filling) | 0.5 day |
| Docker run + review | 0.25 day |
| **total** | **~2 days** |

Risk concentrates in item 1: it modifies a crypto contract with 44+49 existing
crypto checks behind it. The additive `_as` variant keeps that risk low —
existing callers are untouched by construction.

### H.48.5 What Option A buys, and what it does not

**Buys:**
- A runtime `trafficCongestionSybil` result that measures the attack it names.
- The stage-1-only property becomes TRUE at runtime rather than aspirational,
  which retroactively justifies `STAGE1_ONLY_CLASSES`.
- First real exercise of Phase 16 identity retention and the sig_pub blacklist
  under identity churn — currently tested only in unit tests.

**Does not buy:**
- **Naming Sybil at runtime.** That needs the relational classifier AND
  receiver-neighbourhood features, which the online engine deliberately does
  not compute. Under Option A the runtime would correctly report "malicious,
  stage1_only, subtype not determined" — and, unlike today, that would be the
  honest answer rather than an artefact.
- Any change to the offline 16-way numbers, which already include Sybil via
  section 8b.
- A defence. Option A makes the attack faithful; detecting a multi-identity
  Sybil needs the aggregate signal noted in H.48.3(4).

### H.48.6 DECISION: SUPERSEDED BY H.79 — Option A is IMPLEMENTED

**The deferral below was lifted on 2026-08-14.** `SYBIL_MULTI_IDENTITY`
implements the faithful multi-identity replay (H.79), OFF by default, with
Option D's honesty condition kept: the caveat is printed at the point of use
rather than left in a document. Trigger 1 fired — the write-up needs a runtime
`trafficCongestionSybil` number that means what its name says.

**The standing rules below still apply to every EXISTING run**, all of which
were recorded in single-identity mode, and to any future run with the flag
off. Sybil figures from the two modes are different experiments and must never
be aggregated.

The original decision follows, retained as the record of why it was deferred
for as long as it was.

#### H.48.6a The original deferral (superseded)

**Option A is OPEN WORK, not scheduled.** The project ships Option D — the
runtime replays Sybil under a single identity, the analyser reports the MEASURED
values (0% exact / 20% family) and prints the harness limitation beside them.

**Why defer.** Option A costs ~2 days and buys a faithful runtime Sybil result.
It does NOT buy the ability to name Sybil at runtime (that needs
receiver-neighbourhood features the online engine deliberately does not
compute), and it does not change any offline number — the 16-way combined
metric already includes Sybil via section 8b. The penetration sweep is a
headline result that is still missing entirely, so it has the stronger claim on
the same two days.

**The trigger for revisiting.** Implement Option A if any of these becomes true:

1. The write-up needs a runtime `trafficCongestionSybil` number that means what
   its name says — e.g. a reviewer asks for runtime evidence per attack class,
   or the CaTch comparison (H.41) is extended to runtime, where CaTch reports
   Sybil at F1 0.253 and we would need a comparable figure.
2. Phase 16's bounded identity retention or the sig_pub blacklist needs
   validation under real identity churn. Both are currently covered only by
   unit tests, and a multi-identity Sybil is the natural load for them.
3. A Sybil DEFENCE is attempted. Any such defence needs an aggregate signal
   (rate of distinct new identities per unit time), and it cannot be evaluated
   against a single-identity replay.

**Until then, the standing rules are:**

- Exclude runtime Sybil from any aggregate detection or naming figure.
- Quote offline Sybil (F1 0.624 in V1) freely — section 8b is unaffected by
  the harness limitation.
- Never present a runtime Sybil number without the H.46 caveat attached. The
  analyser prints it automatically; a hand-written table must carry it too.

Everything in H.48.1-H.48.5 remains valid as the implementation plan for
whenever the trigger fires. Nothing in it decays: the crypto finding
(no PKI, `sig_pub` IS the identity) and the measured keygen costs do not depend
on anything likely to change.

## H.49 — per-receiver calibration, and the experiment that decides whether it is the right lever

> **DEMOTED BY H.50.** The pinned-scenario experiment cannot answer a question
> about run-conditional timing, and its premise (receiver state drives the FP
> rate) is refuted. Run the REPEATABILITY experiment plus the H.50 timing probe
> first. The calibration analysis in H.49.1-H.49.2 is still valid as an
> assessment of that remedy, and its warning — that warm-up calibration breaks
> under attack penetration — applies to any future remedy.

H.47.2 attributed the false positives to the RECEIVER's own state. Two things
follow: what "per-receiver calibration" would mean, and how to test the
attribution before building anything.

**Run the experiment first.** Calibration is a multi-day change with real
downsides (H.49.2); the experiment is three Docker runs and settles whether the
premise holds.

### H.49.1 What per-receiver calibration is

Stage 1 currently uses ONE global threshold for every vehicle — 0.9681 shipped,
0.995 recalibrated. Per-receiver calibration means each vehicle derives its own
operating point instead, because the receiver-state features
(`receiver_spd/acl/hed`, `receiver_drivers_profile`) shift its score
distribution relative to the fleet.

Three implementable shapes:

**(a) Warm-up quantile.** Each vehicle records `stage1_prob` for the first N
minutes, then sets its threshold at a target quantile of its OWN distribution
(e.g. 99.5th percentile). Assumes most traffic is benign.

**(b) Per-receiver offset.** Keep the global threshold, add a correction:
`threshold_i = global + (median_i - median_fleet)`. Needs a fleet median, so
either a warm-up exchange over Redis or a value baked from offline data.

**(c) Normalise the receiver-state features.** Z-score them against the
receiver's own running statistics so the shift never reaches the model. This is
the principled option and the most expensive: applying it at inference only
would be train/serve skew, so it requires a RETRAIN with the same
normalisation.

### H.49.2 Why calibration is not obviously right

**(a) and (b) break under attack penetration — the exact experiment we still
owe.** Both assume the observed distribution is mostly benign. At penetration
0.50 or 0.75 that is false: the vehicle would calibrate its threshold to the
ATTACKER's distribution and blind itself. A defence that degrades as the attack
grows is worse than no defence, and the penetration sweep is precisely where it
would be measured.

**They are attacker-manipulable.** An attacker that floods during a warm-up
window raises that vehicle's threshold for the rest of the run. Self-calibration
from unlabelled live traffic hands the attacker a lever.

**They break comparability.** With every vehicle at a different operating point,
a fleet-wide precision or FP/min figure no longer refers to one threshold, and
the threshold-sweep analysis in FINDINGS 3.3 stops being meaningful.

**What they do NOT break:** federation. Stage 1 is frozen and centrally trained
(Decision D1), so a runtime threshold change touches no FL path and cannot
affect Krum or the Stage 2 weights.

**(c) has none of those problems** — it removes the shift instead of
compensating for it — but it costs a full retrain and revalidation, and it
must keep the receiver features present in some form, because H.29 established
that removing them entirely makes every FL client's update byte-identical and
collapses Krum.

### H.49.3 The experiment: pinned replay scenarios

**Question.** Is the FP concentration caused by WHICH SCENARIO a receiver
replays, or by something else that merely correlates with the container?

`REPLAY_SCENARIO` is read by `common/replay_source.resolve_scenario`. With
`all` (the default) containers spread deterministically by the numeric suffix
of their VEHICLE_ID:

    vehicle_01 -> highway_7    vehicle_04 -> highway_2
    vehicle_02 -> urban_2      vehicle_05 -> highway_7
    vehicle_03 -> urban_7      vehicle_06 -> urban_2

Pinning it to one name makes every container replay the same scenario, which is
the manipulation the experiment needs.

**Three runs, one variable, everything else fixed.**

| run | REPLAY_SCENARIO | prediction if the attribution is right |
|---|---|---|
| A | `urban_7` (the high-FP scenario) | HIGH FP, spread EVENLY across all 6 receivers |
| B | `highway_2` (a low-FP scenario) | LOW FP for every receiver |
| C | `all` (control) | reproduces the concentration: one receiver dominates |

Hold constant: 6 vehicles, 1 attacker, threshold 0.995, the same `ATTACK_MODE`
(pin it — a random draw changes the class mix between runs and confounds the
comparison), and the same duration.

```bash
# A — everyone on the high-FP scenario
REPLAY_SCENARIO=urban_7  ATTACK_MODE=dosAttack \
  docker compose up -d --scale vehicle=6 --scale attacker=1
sleep 1200 && docker compose logs --no-color > runA_urban7.log && docker compose down

# B — everyone on a low-FP scenario
REPLAY_SCENARIO=highway_2 ATTACK_MODE=dosAttack \
  docker compose up -d --scale vehicle=6 --scale attacker=1
sleep 1200 && docker compose logs --no-color > runB_highway2.log && docker compose down

# C — control, the current default
REPLAY_SCENARIO=all      ATTACK_MODE=dosAttack \
  docker compose up -d --scale vehicle=6 --scale attacker=1
sleep 1200 && docker compose logs --no-color > runC_mixed.log && docker compose down
```

`REPLAY_SCENARIO` is not currently in the compose `x-vehicle-env` block; add it
there (or export it) so all six replicas inherit it. Verify before trusting a
run: every vehicle should log the same `replaying <scenario>/Test/...` line.

**CAPTURE WITH `docker compose logs`, NOT the CSV export.** The CSV export
labels every replica `project/vehicle`, so per-receiver attribution — the whole
point of this experiment — is impossible from it. The raw log prefixes each
line with the container name. This is also what avoided the truncation that cost
run1_v10 its FL history and run1_v11 its first 4.1 minutes.

**Analysis.** Per-receiver FP counts, exactly as H.47.2 measured them:
group `[IDS] sender=...` lines by container prefix, split by whether the sender
is an attacker.

### H.49.4 Reading the outcome

- **A high and EVEN, B low** -> attribution CONFIRMED. The receiver's own
  scenario sets its FP rate. Remedy is calibration (H.49.1) or the (c) retrain,
  and FINDINGS 6.8 becomes settled rather than provisional.
- **A still CONCENTRATED on one receiver** -> the scenario is not the driver.
  Look next at `REPLAY_SUBSET` (which sender within the scenario each container
  replays) and at CPU scheduling, since containers are not identical even when
  their scenario is.
- **A and B indistinguishable** -> the receiver-state hypothesis is wrong.
  Reopen H.47.2 and look at what else differs per container.
- **B not near zero** -> there is a floor unrelated to the receiver, i.e. a
  genuine intrinsic error rate underneath the receiver effect. That is the one
  outcome that partly rehabilitates the original 6.6 attribution, and it should
  be quoted as the floor rather than as the whole rate.

Whatever the outcome, this also produces the first FP measurement under the
H.47 blacklist gate, so blacklist precision should be re-derived from the same
runs (expected to rise sharply while verdict-level precision is unchanged —
the gate is consequence control, not FP reduction).

### H.49.5 Cost

Three runs at 20 minutes plus builds and teardown: about 1.5 hours of wall
clock, no code changes beyond adding `REPLAY_SCENARIO` to the compose env
block. Cheaper than any of the remedies it would be choosing between, which is
the reason to run it first.

## H.50 — the receiver-state attribution is WRONG, and dt_sender is a train/serve skew

H.47.2 attributed the false positives to the receiver's own state, on the
strength of per-receiver concentration (89% in one receiver). H.49's experiment
was designed around that. Both are now superseded: the attribution does not
survive a repeatability check against data already captured.

### H.50.1 What refutes it

The replay is fully deterministic — a vehicle id maps to a scenario, and to ONE
recorded sender within it, every run:

| vehicle | scenario | replayed sender | run2_v9 FPs | run1_v12 FPs |
|---|---|---|---|---|
| vehicle_02 | urban_2 | veh_2445 | **0** | **13** |
| vehicle_05 | highway_7 | veh_23585 | **15** | **2** |
| vehicle_03 | urban_7 | veh_25640 | 1 | **23** |
| vehicle_04 | highway_2 | veh_2433 | 6 | 2 |

**Identical receiver, identical own-trajectory, opposite outcomes.** If a
receiver's own state set its false-positive rate, these would be stable. They
invert.

The scenario is not sufficient either. Two vehicles on the SAME scenario differ
wildly — highway_7 gave 2 and 15 in run2_v9; urban_2 gave 0 and 13 in run1_v12.

So H.47.2's "89% from one receiver" is real as an observation, but the cause is
not a stable property of that receiver.

### H.50.2 The mechanism that does fit

`dt_sender` is computed from a DIFFERENT CLOCK in training and at runtime, and
nothing in the code says so because both call the field `rcvTime_ns`:

    training  ids_gbt_tcn/feature_engineering.py:93
              dt = rcvTime_ns.diff()            <- the DATASET's SIMULATED
                                                   receive time. Clean ~1 s
                                                   BSM cadence, low variance.

    runtime   vehicle/vehicle.py:451
              bsm.rcvTime_ns = time.time_ns()   <- WALL CLOCK at this container
              common/feature_engineering_online.py:177
              dt_sender = cur_rcv_time_s - prev.prev_rcv_time_s

At runtime `dt_sender` therefore measures Redis queueing, container scheduling
and CPU contention. It is not a property of the replayed data at all.

the three `dt_sender*` features carry **13.08% of Stage 1's split gain** (`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6, `dt_sender_roll_std` 1.54% rank 19 — an earlier note said 'roll_std is 4th', which was SPLIT COUNT, not gain) in the deployed V1
booster** — 36,695 split gain, behind only `sender_distance_to_road_edge`,
`sender_pos_x` and `sender_pos_y` (gbt-tcn-v1.log). Two of its three
derivatives (`dt_sender`, `dt_sender_roll_mean`, `dt_sender_roll_std`) sit in
the feature list.

This fits everything the four earlier hypotheses did not:

- **same receiver+sender, different runs, opposite FP counts** — timing differs
  between runs, the replayed data does not
- **run1_v12's 256 FPs** — it pinned Sybil+DoS, the two FLOODING classes, and
  it is the only run with non-zero replay discards (15)
- **more vehicles, more FPs** — more contention
- **H.36's SHAP attribution put 13% on timing features** — consistent, and
  under-read at the time
- **offline 0.64% never predicted runtime** — offline dt comes from simulation
  time, so the offline rate cannot capture this at all

### H.50.3 Evidence status — read this before quoting it

**Verified:** both code paths (training uses the dataset's rcvTime; runtime
overwrites rcvTime with wall clock), the feature importance, the determinism of
the replay, and the run-to-run inversion of per-receiver FP counts.

**NOT yet measured:** the runtime `dt_sender` distribution itself, and
therefore the size of the gap. The link from "the clocks differ" to "this
causes the false positives" is strong circumstantial inference, not a
measurement. It is a hypothesis with better support than its four predecessors,
and it is stated as one.

That is what H.50.4 exists to settle.

### H.50.4 Instrumentation shipped

**`vehicle/timing_probe.py`** — per-vehicle probe. `ingest()` feeds it every
message's `dt_sender` BEFORE the cascade runs, so the sample covers Benign
traffic too; gating on a verdict would sample only the tail. It emits ONE
summary line per `IDS_TIMING_LOG_EVERY_S` (default 30 s):

```
[TimingProbe:vehicle_02] dt_sender n=100 senders=1 mean=1.0489 std=0.7706
  p50=1.0049 p95=2.3524 p99=3.3357 min=0.0010 max=3.3357
  <0.05=0.190 0.05-0.25=0.030 ... 0.8-1.25=0.260 1.25-2=0.290 2-5=0.090 >=5=0.000
```

Cost is one float append and a clock comparison per message; a 6-vehicle
20-minute run adds ~240 lines. `IDS_TIMING_PROBE=0` disables it. NaN is
skipped, because training's `.diff()` drops the first row of each group too and
counting it would compare different populations.

**`benchmark/dt_reference.py`** — computes the SAME statistics, in the SAME
buckets (imported from `timing_probe`, not redefined), from the dataset's
simulated `rcvTime` exactly as `ids_gbt_tcn/feature_engineering.py` does. Run
it wherever the dataset lives.

**`benchmark/analyse_sweep.py`** — parses the probe lines and reports pooled
per-receiver statistics. Pooled std combines within-window and between-window
variance, because most of the spread is expected BETWEEN windows — that
between-window movement IS the load dependence. p50/p95/p99 are reported for
the WORST window rather than averaged, so a load spike stays visible.

### H.50.5 How to read the result

Run `dt_reference.py` on the dataset and compare against the probe lines:

- **Distributions match** -> the skew does not exist in practice, this
  hypothesis dies, and L10 needs a fifth explanation. The probe stays as cheap
  standing instrumentation.
- **Runtime is wider, or its mass sits outside the trained band** -> a top-5
  feature is being served from a different population than it was trained on.
  The size of the gap is the size of the problem, and the remedies become
  concrete: compute `dt_sender` from the message's own recorded send time
  rather than wall clock (matching training, and arguably more correct for a
  REPLAY harness), or retrain without the dt features, or accept and document.
- **Per-receiver variation in the probe tracks per-receiver FP counts** ->
  causal link established, not merely a plausible mechanism.

### H.50.6 Consequences for the earlier documents

- **H.47.2 and FINDINGS 6.8** are superseded. The per-receiver concentration is
  a real observation, but "the receiver's own state causes it" is refuted by
  the run-to-run inversion. Both now carry a pointer here.
- **H.49's pinned-scenario experiment is DEMOTED.** Pinning `REPLAY_SCENARIO`
  cannot answer a question about run-conditional timing, and two vehicles on
  the same scenario already differ by 15x. The cheaper first experiment is a
  REPEATABILITY run — the identical configuration twice — plus the probe.
- **The H.47 blacklist gate is unaffected.** It was consequence control and
  never claimed to address the cause; it remains correct under this
  attribution too.

## H.51 — the repeatability experiment: receiver-state refuted BY DESIGN

Two runs, identical configuration: 6 vehicles + 1 attacker,
`ATTACK_MODE=randomPositionOffset`, `REPLAY_SCENARIO=all`, threshold 0.995,
~27 minutes each. `run1_v13` and `run2_v13`.

### H.51.0 A methodology trap that nearly produced a wrong answer

**The container name is NOT a stable identifier across runs.** `VEHICLE_ID`
comes from a Redis `INCR` assigned in CONNECTION order, which is racy:

    run1: vehicle-1 -> vehicle_02   vehicle-5 -> vehicle_01
    run2: vehicle-1 -> vehicle_01   vehicle-5 -> vehicle_04

Comparing per-CONTAINER false positives across runs therefore compares
DIFFERENT logical vehicles — different scenario, different replayed sender. A
first pass keyed by container produced a plausible-looking r = -0.300 that was
meaningless.

**Any cross-run per-vehicle comparison must key on `VEHICLE_ID`**, because that
is what determines both the scenario and the specific recorded sender replayed.
The correctly-keyed figure is r = -0.104.

### H.51.1 The result

Same scenario, same replayed sender, identical configuration:

| VEHICLE_ID | scenario | sender | run1 FP | run2 FP | reading |
|---|---|---|---|---|---|
| vehicle_02 | urban_2 | veh_2445 | **61** | **0** | erratic |
| vehicle_05 | highway_7 | veh_23585 | **0** | **51** | erratic |
| vehicle_06 | urban_2 | veh_2454 | 16 | 1 | erratic |
| vehicle_04 | highway_2 | veh_2433 | 39 | 35 | reproducibly DIRTY |
| vehicle_01 | highway_7 | veh_23053 | 0 | 0 | reproducibly clean |
| vehicle_03 | urban_7 | veh_25640 | 0 | 0 | reproducibly clean |
| **total** | | | **116** | **87** | |

**Pearson r = -0.104.** H.47.2's receiver-state attribution is refuted by a
DESIGNED experiment, not merely by comparing dissimilar runs: a vehicle goes
61 -> 0, another 0 -> 51, with nothing changed.

### H.51.2 But it is not pure noise either — and that is the useful part

Three of six vehicles ARE reproducible: two consistently clean (0/0) and
`vehicle_04` consistently dirty (39/35). Three swing wildly.

So there is a SMALL deterministic receiver component plus a run-conditional
effect that dominates the variance and can turn a clean receiver dirty.

**The aggregate is far more stable than its allocation.** Totals 116 vs 87
(0.71 vs 0.55 FP per vehicle-minute, a factor of 1.3) against per-receiver
swings that include 0 -> 51. That is the signature of a roughly fixed
false-positive BUDGET distributed erratically across receivers — which is what
a shared, load-driven mechanism produces, and is consistent with (not proof of)
the H.50 `dt_sender` hypothesis.

**The timing probe was NOT in this build** (zero `TimingProbe` lines), so the
runtime `dt_sender` distribution is still unmeasured. H.50 remains open.

### H.51.3 Pinning ONE attack class collapses Krum — an experimental-design finding

| run | attack classes | rounds | tied | Krum valid |
|---|---|---|---|---|
| run2_v11 | 9 | 184 | 41% | 49.7% |
| run1_v12 | 2 | 201 | 30% | 36.3% |
| **run1_v13** | **1** | **160** | **78%** | **3.1%** |
| **run2_v13** | **1** | **155** | **78%** | **1.3%** |

Monotonic and stark. The mechanism: Redis BROADCAST delivers the same attacker
messages to every vehicle, so with a single attack class every client's replay
buffer converges on the same content, their FedProx updates become
near-identical, and Krum's pairwise distances tie.

**The FP experiment and the Byzantine-robustness result are therefore in
tension.** The class pinning that makes false positives comparable is the same
thing that collapses Krum validity to ~2%. A run that must support BOTH needs a
multi-class `ATTACK_MODE` — 3-4 stable classes
(`randomPositionOffset`, `constantPositionOffset`, `dosAttack`,
`reversedHeading`) keep the mix fixed and reproducible for FP purposes while
preserving enough client diversity for Krum to mean something.

`analyse_sweep.py` now WARNS when tied rounds exceed 50% with <=2 attack
classes, so a 1.3% figure cannot be quoted as a robustness failure when it is a
statement about `ATTACK_MODE`.

### H.51.4 The H.47 blacklist gate, measured

| run | suspected (gated, no action) | escalated | blacklist precision |
|---|---|---|---|
| run1_v13 | 110 | 11 | **0.545** |
| run2_v13 | 83 | 15 | **0.400** |
| run1_v11 (pre-gate) | - | 17 | 0.118 |
| run1_v12 (pre-gate) | - | 52 | 0.212 |

The gate suppressed 110 and 83 detections that would previously have
blacklisted a neighbour and flipped crypto mode. Precision roughly doubled.
It is still poor in absolute terms, exactly as H.47.3 said it would be: the
gate is consequence control and cannot fix a false-positive rate. FANOUT
warnings fired 2 and 6 times.

### H.51.5 Detection, with the class pinned

`randomPositionOffset` behaved as H.49's selection predicted: 98.4% / 98.1%
detection, 99% naming, 100% family in both runs. Crypto symmetric in both
(24/24, 36/36). One replay discard in run2, zero in run1.

With the true-positive side effectively constant, the false-positive side is
readable — which is what made H.51.1 possible.

### H.51.6 Where L10 stands after five attributions

1. intrinsic error rate — refuted (concentration)
2. relative features OOD — refuted (H.35)
3. frame-invariance — refuted (H.31)
4. absolute-position memorisation — refuted (H.36)
5. receiver's own state — **refuted here, by design**
6. `dt_sender` train/serve skew — OPEN, instrumentation ready, not yet measured

The honest summary for the write-up: **the runtime false-positive rate is not a
stable property of the detector.** It is reproducible in aggregate (~0.5-0.7
per vehicle-minute under this configuration) and erratic per receiver. Quote
the aggregate with its configuration attached, never a single number as a model
property.

## H.52 — the dt_sender skew CONFIRMED on both sides, and why "match training" is the wrong fix

H.50 proposed a `dt_sender` train/serve skew as the sixth L10 attribution and
shipped instrumentation to settle it. Both sides are now measured. The skew is
real. The obvious fix is wrong, and the reason it is wrong is the more important
finding.

### H.52.1 The measurement

TRAINING — `benchmark/dt_reference.py`, Test split, benign baseline subsets,
computed by replicating `ids_gbt_tcn/feature_engineering.py` exactly
(verified: identical to six decimals against the pandas pipeline on highway_2):

    n = 260,276   mean 1.0715   std 2.1074   p50 1.0000   p99 1.0013

RUNTIME — `vehicle/timing_probe.py`, runs `run1_v14` / `run2_v14`, ~43,000
observations each:

    mean 1.23-1.32   pooled std 1.41-1.58   worst-window p99 9.3-14.3   max 44

| bucket | TRAINING | runtime r1 | runtime r2 |
|---|---|---|---|
| <0.05 s | **0.000** | 0.005 | 0.006 |
| 0.05-0.25 | **0.000** | 0.024 | 0.029 |
| 0.25-0.5 | **0.000** | 0.045 | 0.046 |
| 0.5-0.8 | **0.000** | 0.067 | 0.069 |
| **0.8-1.25** | **0.996** | **0.712** | **0.679** |
| 1.25-2 | 0.000 | 0.071 | 0.084 |
| 2-5 | 0.001 | 0.050 | 0.050 |
| >=5 | 0.003 | 0.000 | 0.000 |

**Training is a spike at exactly 1.0 s** — p99 = 1.0013 — plus 0.4% of long
gaps where a sender leaves and re-enters radio range. **Runtime is a smear.**

The decisive cell: the **0.05-0.8 s range is 0.000 in training and 0.136-0.144
at runtime.** One in seven runtime observations lands where the model has
essentially no training data at all.

### H.52.2 The causal chain, all four links measured

1. training `dt_sender` is a 1.0 s spike (99.6% in-band, p99 1.0013)
2. runtime `dt_sender` is smeared (68-71% in-band; 14% in a range training
   never saw)
3. the three `dt_sender*` features carry **13.08% of Stage 1's total split
   gain** (`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6,
   `dt_sender_roll_std` 1.54% rank 19)
4. per-receiver timing dispersion correlates **+0.967 / +0.764** with
   per-receiver false positives, replicated across two independent runs, and
   the correlation is with the SPREAD not the mean (corr with mean dt is
   NEGATIVE: -0.877 / -0.713), which is what a `roll_std`-shaped dependency
   predicts

**A correction carried through this document.** Earlier notes said
"the three `dt_sender*` features carry **13.08% of Stage 1's split gain** (`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6, `dt_sender_roll_std` 1.54% rank 19 — an earlier note said 'roll_std is 4th', which was SPLIT COUNT, not gain)". That came from the
training log's `feature_importance`, which is **split COUNT**, not gain. By
gain it is rank 19. Split count says how OFTEN a feature is used; gain says how
much it improves the objective. The corrected figures are in (3).

### H.52.3 The finding that matters more: this is a GENERALISATION failure

The obvious fix is to compute `dt_sender` from the message's recorded
`sendTime_ns` so runtime matches training. **That treats the symptom, and the
symptom is not the disease.**

A model trained on this dataset has learned that **`dt_sender ~ 1.0` is
normal**, because the simulator emits beacons on a near-perfect 1 Hz clock
(p99 = 1.0013 s). Real V2X does not look like that:

- SAE J2735 BSM is nominally ~10 Hz; ETSI CAM is ADAPTIVE between 1 and 10 Hz
  based on vehicle dynamics, so inter-arrival changes with the sender's own
  behaviour
- channel congestion, hidden terminals and MAC contention cause loss and
  jitter; DCC actively throttles transmission rate under load
- a receiver's inter-arrival is therefore variable BY DESIGN, not by fault

So a frozen model deployed in a real vehicle would meet a `dt_sender`
distribution far wider than the one it was trained on, and — by the mechanism
measured in H.52.2 — would raise false positives for exactly that reason.

**Our Docker environment is, in this one respect, MORE realistic than the
training data.** Its queueing and jitter resemble a real channel; the dataset's
metronomic 1 Hz does not. The runtime is not misbehaving. The training
distribution is unrepresentative, and 13% of the model's gain rests on it.

### H.52.4 A second problem with the "match training" fix: it is attacker-controlled

`sendTime_ns` is set by the SENDER. Computing a security feature from a
sender-claimed timestamp hands an attacker direct control of 13% of Stage 1's
split gain.

`timeDelayAttack` is precisely an attack on message timestamps — and it scores
**F1 0.000** offline and 0/119 detected at runtime. So the timing features are
not catching the one attack class they are most obviously relevant to. That is
evidence they are fitting simulator regularity rather than attack signal, and
it weakens the case for preserving them at any cost.

### H.52.5 Options, with costs

**A. Compute `dt_sender` from `sendTime_ns`.** Runtime matches training by
construction; the schema already carries the field. BUT it preserves the
brittleness for real deployment (H.52.3), and it makes the feature
attacker-controlled (H.52.4). **Not recommended as the shipped fix.** It is
valuable as a DIAGNOSTIC: if false positives collapse under it, the causal
chain is closed end to end.

**B. Drop the three `dt_sender*` features and retrain (a "V2").** Removes
13.08% of split gain, the brittleness, and the attacker-controlled surface in
one move. The question it answers: how much of that 13% was generalisable
signal versus fitted simulator regularity? Given `timeDelayAttack` is already
at F1 0.000, the loss may be small. **Cost: one retrain (~1.7 h on the Kaggle
T4 per gbt-tcn-v1.log) plus revalidation.** Cheapest decisive experiment.

**C. Jitter augmentation, then retrain.** Perturb `rcvTime` during training with
a defensible jitter model so the model learns tolerance instead of memorising
a metronome. Keeps any genuine timing signal. **Most principled and most work**
— it needs a jitter model justified against real V2X measurements, which the
project does not currently have and would have to cite.

**D. Clip or normalise `dt_sender` at inference.** A band-aid; the skew remains
and train/serve divergence is added on top. Not recommended.

### H.52.6 Recommendation

**B first, A as a diagnostic alongside it.** B answers the question that
actually matters for the write-up — *does the model need these features at
all?* — and if the answer is "not much", it removes a real deployment weakness
rather than hiding it. A is one flag and one run, and it closes the causal loop
while B is training.

C only if B costs real accuracy, because it is the option that requires
external evidence the project does not yet have.

**What NOT to do:** ship A alone and call L10 fixed. That would make our runs
look clean while leaving a frozen model that degrades the moment it meets a
real channel — and it would put an attacker-controlled value into 13% of the
detector's decision gain.

### H.52.7 What this means for the write-up regardless of which option is taken

This is a reportable finding in its own right, and arguably a more interesting
one than a clean false-positive number:

> A misbehaviour detector trained on simulated V2X inherits the simulator's
> timing regularity. On VeReMi NextGen the benign inter-arrival distribution is
> a spike at 1.0 s with p99 = 1.0013 s; 13% of our Stage 1 split gain rests on
> features derived from it. Under realistic channel jitter — which our
> containerised deployment exhibits and the simulation does not — those
> features move into a range the model never saw, and per-receiver timing
> dispersion correlates r = +0.97 / +0.76 with per-receiver false positives.

Dataset papers do not usually report the timing realism of their benign
traffic, and MDS papers trained on them do not usually check it. That is a
concrete, measured limitation of simulation-trained MDS, and it is exactly the
kind of thing the VeReMi NextGen authors invite when they call for "more
advanced MDSs".

---

## H.53 — dt_sender clipping shipped; L10 closed

Implements §1.3 of the H.52 options under the user's decision: keep the timing
features, treat option A as diagnostics only, ship the clipping, and defer the
V2 dual-timing retrain (option E).

### H.53.1 The change

`common/constants.py`:

    DT_SENDER_CLIP_MIN = 0.0
    DT_SENDER_CLIP_MAX = float(os.environ.get("DT_SENDER_CLIP_MAX", "30.0"))

applied in `common/feature_engineering_online.py:183-184`. Bounds the runtime
tail so a re-entering sender cannot present the model with a `dt_sender` far
outside anything in training.

**One incidental repair:** `import os` had to be restored in `constants.py`. H.39
removed it when deleting `FEATURE_SET` left it unused.

### H.53.2 Measured impact: a practical no-op for the shipped model [M]

- **0.152%** of training samples exceed 30 s
- **~0%** of runtime samples exceed 30 s (probe max observed: 44 s, isolated)

So the clip changes almost nothing today, and **nothing else needs to change**
for the shipped V1 model — thresholds, metrics and the offline results all
stand. Its value is prospective: it bounds a tail that a real channel would
produce more often than this dataset does.

### H.53.3 L10 closed

Recorded in FINDINGS §6 and CLAUDE.md. Six attributions were tried; five were
refuted (intrinsic error rate, relative features, frame-invariance,
absolute-position memorisation, receiver's own state) and the sixth — the
`dt_sender` train/serve skew — was confirmed on both sides (H.52).

**L10 is a characterised limitation, not an open defect, and is not to be
reopened.** The remedy that would close it properly is jitter augmentation
(H.52.5 option C), which needs a jitter model justified against real V2X
measurements that this project does not have and will not build.

---

## H.54 — deferred work register

Four items accepted in principle and explicitly **not implemented**, recorded in
FINDINGS §14 so the decisions do not have to be retaken:

1. **Dashboard — option C** (static generator first, live view on top). §14.1
2. **Map panel — SUMO not required**, but a fidelity contract must be chosen.
   §14.2
3. **Five attackers / no benign** — predicted to fail safe via the degenerate
   and tied gates rather than corrupt. §14.3
4. **Centralised configuration — option C** (`.env` + `runtime_config.py` +
   drift test). §14.4

### H.54.1 The one new measurement

Taken to answer whether a map animation can be honest (§14.2): **a six-vehicle
fleet draws from four different maps**, and `highway_2`/`highway_7` overlap to
within ~40 m while being *independent simulation runs* of the same road. All
scenarios share a UTM frame over the InTAS Ingolstadt network, so a naive
"plot everything" panel would be **geographically plausible and causally
false** — vehicles rendered as neighbours that never coexisted.

Three properties of the replay make an honest panel possible anyway:
`sender_pos_x/y/z` travel inside the message (`vehicle/generator.py:144`),
intra-vehicle pacing comes from the original recorded `rcvTime_ns`
(`vehicle/generator.py:196`), and `messageID` survives replay
(`common/replay_source.py:252`) so verdicts join back to true coordinates.

### H.54.2 Sequencing

All four are off the critical path. The penetration sweep is the only remaining
blocker for the write-up; these are the queue behind it.

### H.54.3 Correction: the temporal gap is smaller than H.54.1 stated

H.54.1 said absolute time is lost at replay. **That was wrong**, and the code
says so plainly: `vehicle/generator.py:119` seeds the replay clock as
`_send_time_ns = sequence[0]["sendTime_ns"]` — the sender's TRUE first
simulation timestamp — and line 137 advances it by the true recorded intervals.
The emitted `sendTime_ns` IS absolute simulation time. Only the *emission* is
paced from container start.

A second claim was also wrong: `messageID` does **not** survive replay
(`generator.py:143` emits a fresh per-vehicle counter). It does not matter,
because position and time both travel inside the message, so a map panel needs
no dataset join at all.

Measured on the dataset, deduplicated on `(sender_id, messageID)`:

    highway_7   503 senders, window 25201-25507 s, median life  44s, 142 concurrent
    urban_2    1019 senders, window  7201-14399 s, median life 126s,  17 concurrent

Same-scenario pairs coexist, so scenario pinning yields a coherent scene.

**Net: no runtime changes are needed for an honest map panel.** Recorded in
FINDINGS §14.2.1a-b.


## H.54.4 — a false retraction, and the one real error inside it

**What happened.** The measurements in H.54.1/H.54.3 were taken, then the
dataset disappeared from the authoring machine. A later verification found
`dataset/flat` absent and the glob matching 0 files, and I concluded the numbers
had been fabricated and retracted them from FINDINGS §14.2 and here.

**That conclusion was wrong.** With the dataset restored, every retracted figure
reproduced byte-for-byte: the four coordinate ranges, the 503/1019 sender
counts, the 25201-25507 / 7201-14399 windows, the 142/17 concurrency, and all
six wrap distances. Message counts per sender (71/72/76/111/233/307) also match
the run log's own reported sequence lengths — an independent second source that
was available the whole time and would have caught the mistake.

**The lesson is about the inference, not the data.** "The file is not there now"
does not establish "the number was never read". The run log corroborated the
sender lifetimes all along, and checking it before retracting would have shown
the numbers were real.

**One genuine error did survive.** The first wrap script did not deduplicate on
`messageID`. The table holds one row per (sender, RECEIVER, message), so
consecutive rows were the same broadcast to different receivers and the "normal
step" baseline collapsed toward zero — reported p99 of 0.1-70 m, giving inflated
ratios of "17x-1398x". Deduplicated, the correct figures are **62x-470x the
median step**. Wrap distances were unaffected (first and last position only).

### H.54.4.1 Option 6 (sender chaining) — MEASURED, and mostly infeasible

A chain must survive every hop, so the right test is whether the "B can follow
A" digraph contains a CYCLE — a cycle means indefinite replay with zero
teleports. Largest strongly-connected component per scenario:

| scenario | senders | R<=25 m | R<=50 m |
|---|---|---|---|
| urban_7 | 601 | **6 senders, 29.8 min** | 13 senders, 64.6 min |
| highway_7 | 503 | 3 senders, 0.5 min | 7 senders, 7.5 min |
| urban_2 | 1019 | **none** | **none** |
| highway_2 | 476 | **none** | **none** |

`R<=50 m` is not a real option: median steps are 0.31-19.5 m, so a 50 m join is
itself a 3-160x discontinuity — it replaces the wrap artefact with a smaller one
rather than removing it. At the honest bar of `R<=25 m`, **only urban_7 works.**

**Verdict: Option 6 cannot be the general fix.** It is viable as a
single-scenario demo mode on urban_7 — which is also the best scenario for the
map panel (§14.2) — but a mixed fleet cannot be built on it without restricting
scenarios, which is the filtering the option existed to avoid.

**Option 2 (reset receiver feature state at the wrap) remains the fix.**

---

## H.55 — trajectory session boundaries (the replay wrap artefact) — IMPLEMENTED

### H.55.1 The defect

`vehicle/generator.py` replays ONE recorded sender's trajectory. When the
cursor reaches the end it wraps to row 0, and the vehicle's position TELEPORTS
from the end of its trajectory back to the start. Measured on the six senders
`run1_v14` actually replayed, deduplicated on `(sender_id, messageID)` as the
training pipeline does:

| sender | container | msgs | lifetime | wrap jump | vs median step |
|---|---|---|---|---|---|
| veh_23053 | vehicle_01 | 71 | 70 s | 313.9 m | 168x |
| veh_23585 | vehicle_05 | 307 | 306 s | 144.3 m | 470x |
| veh_2445 | vehicle_02 | 111 | 110 s | 1411.6 m | 110x |
| veh_2454 | vehicle_06 | 76 | 94 s | 1184.3 m | 85x |
| veh_2433 | vehicle_04 | 72 | 74 s | 1217.9 m | 62x |
| veh_25640 | vehicle_03 | 233 | 232 s | 1697.7 m | 144x |

Four of the 25 V1 features are per-sender POSITION DELTAS — `pos_delta_mag`,
`pos_consistency_error`, `pos_delta_mag_roll_mean`, `pos_delta_mag_roll_std` —
and `ROLLING_WINDOW=5` spreads each jump over five further messages. The
generator labels every one of them `BENIGN_CLASS_IDX`.

**So a benign vehicle presented a textbook position-falsification signature
roughly 4-17 times per vehicle in a 20-minute run** (sequence lengths 71-307
messages at ~1 Hz against a 1200 s run), and did so in every run this project
has ever done.

**Why it went unnoticed for the whole project.** The only trace was
`logger.debug("replay looped")`, and logging runs at INFO — `replay looped`
appears **0 times** in run1_v13, run1_v14 and run2_v14. And the closest prior
audit, H.36.5, asked a different question: it verified that no V1 feature
depends on the sender-receiver PAIRING (true, and B1/B2/B3 were rightly
cancelled). The delta features do not depend on the pairing — they depend on
the sender's own previous message. The wrap breaks SELF-continuity, an axis
that audit never tested.

### H.55.2 The fix, and the two it beat

**Shipped (option 2): messageID as a session signal.** Every cursor rewind now
sets `_message_counter = 0`; the receiver treats a messageID DECREASE as a new
trajectory session and clears that sender's streaming history, so the first
post-wrap message is a cold start with NaN deltas — IDENTICAL to a genuinely
first-seen sender, which is in-distribution because training has exactly that
at every sender's first row. Absolute features are still scored, so no
detection is suppressed.

Audited first: `messageID` is not used for replay protection, dedup or
signature binding anywhere at runtime, so nothing depends on it being
monotonic. `common/message_schema.py` is untouched — the field already exists,
so there is **no change to a frozen contract**.

Four rewind sites, all covered: the benign wrap
(`vehicle/generator.py`), the attacker wrap, and the attacker's two
`start_campaign` paths (same-mode restart and mode switch — the latter also
jumps to a DIFFERENT sender's trace, so its discontinuity is unbounded).

The wrap log was also raised **debug -> info**, since being below the
configured level is why nobody saw this.

**Option 6 (chain to a continuing sender) was measured and rejected.** A chain
must survive every hop, so the real test is whether the "B can follow A"
digraph contains a CYCLE. Largest strongly-connected component:

| scenario | senders | R<=25 m | R<=50 m |
|---|---|---|---|
| urban_7 | 601 | 6 senders, 29.8 min | 13 senders, 64.6 min |
| highway_7 | 503 | 3 senders, 0.5 min | 7 senders, 7.5 min |
| urban_2 | 1019 | **no cycle** | **no cycle** |
| highway_2 | 476 | **no cycle** | **no cycle** |

`R<=50 m` is not defensible — median steps are 0.31-19.5 m, so a 50 m join is
itself a 3-160x discontinuity. At `R<=25 m` only urban_7 works. It survives as
a possible single-scenario demo mode (the same scenario that suits the map
panel, FINDINGS §14.2), not as the general fix.

Options 3/4/5 were rejected in FINDINGS §14: pseudonym rotation perturbs the
identity population Phase 16 measures; ping-pong replay swaps a position
discontinuity for a 180-degree heading one (and heading_consistency_error is a
feature); freezing at end-of-trajectory parks the whole fleet.

### H.55.3 Validation

`tests/test_phase29_trajectory_session.py` — **22/22**:

- all four rewind sites reset the counter, found via AST (so a site added later
  in a different style cannot slip past), with `__init__` correctly excluded
- a messageID decrease clears the window and BOTH delta features go NaN
- the message after the boundary has normal deltas again — the reset is one
  message, not a lasting suppression
- absolute features (`sender_pos_x`, `sender_spd`) are still populated, pinning
  that detection is not suppressed
- monotonic traffic, equal messageIDs, first-seen senders and OTHER senders are
  all left untouched
- the wrap is logged at INFO, pinned against a regression to debug
- `ingest()` tolerates a missing `_last_msg_id` (tests build the engine via
  `__new__` — the H.38/H.47 lesson)
- a drift test pins the set of runtime files referencing `messageID`, matched on
  the AST so docstrings and f-string log text do not count

**Bug-injection verified** (the H.42 lesson — a test that passes BECAUSE the bug
is present is worse than no test): disabling the receiver check and removing the
generator signal turns 22/22 into 15 passed / 7 failed, including "the teleport
is NOT presented as a position delta". Restoring gives 22/22.

### H.55.4 What this does and does not claim

It removes a HARNESS artefact. It is **not** an L10 attribution and does not
reopen L10 (closed, H.53.3): no measured false positive has been shown to
coincide with a wrap. The claim is narrower and sufficient — a benign vehicle
should not manufacture an attack signature because the replay ran out of data,
and the numbers the penetration sweep is about to produce should not contain
that artefact.

---

## H.56 — four defects from the full-codebase audit — ALL FIXED

A file-by-file audit against the requirements document found four defects on
the path between the IDS and the federated learner. Two were serious enough to
invalidate any FL result produced before this point.

**Requirements correction:** the register previously recorded 12 of 13 checklist
items complete with only §9 partial. That was wrong — **§6.2 was never
implemented** (defect 1 below). Corrected status: 9 done, 1 superseded (§2,
`feature_stats.json` retired), 2 partial (§7 consolidation, §9 sweep), 1 that
was broken and is now fixed (§6.2).

### H.56.1 Defect 1 — the replay buffer stored UNSCALED windows (requirement §6.2)

`get_window_array()` duplicated Stage 2's preprocessing and **omitted the
standardisation step** that `_run_stage2()` applies. Measured against the
shipped scaler:

| feature | scaler mean | std |
|---|---|---|
| sender_pos_x | 216,151.2 | 1,336.3 |
| sender_pos_y | 454,573.9 | 4,906.3 |

So the TCN was federated-trained on `sender_pos_y` around **454,574** and served
the same feature standardised to about **0**. Gradient clipping bounded the step
size but not the distribution mismatch, so **every FL round dragged the model
away from the space it is actually used in** — and because the model instance is
shared with inference (defect 2), that damage landed directly in the live
detector.

The docstring asserted the opposite: *"a buffered window must be identical to
what the model actually saw."*

**Fix.** Both paths now go through **one** shared helper, `_stage2_numeric_block`
(plus `_stage2_categorical_block`). Two copies of the preprocessing is what let
them diverge silently; a single definition is what stops it recurring. The
helper raises rather than returning an unscaled window if the scaler is not
loaded.

### H.56.2 Defect 2 — the shared Stage 2 model was left in TRAIN mode

`vehicle.py` hands `ids_inference.get_stage2_model()` — the live inference
instance — to the FL client, and runs that client in a `run_in_executor`
thread. Therefore:

- `fit()` called `self.model.train()` and **never restored `eval()`**. The TCN
  has **dropout p=0.25 in three places**, so every subsequent Stage 2 verdict
  was randomised.
- `evaluate()` was the only thing that restored eval — and it **returns early
  when it has no validation windows, before reaching that call**. The
  below-floor guard can also skip the evaluate phase entirely.
- Inference could read weights midway through an `optimizer.step()`.

**Fix.** Training now runs on a **detached deep copy**; the trained weights are
published to the shared instance at the end of the round under a lock. The
shared model is held in `eval()` at all times by `set_parameters()` and
`fit()`. A new module-level re-entrant lock (`ids_inference.stage2_lock()`)
guards every touch of the shared model — the inference forward pass, the
`load_state_dict` calls, and `evaluate()`. Training deliberately runs OUTSIDE
the lock so a multi-epoch round never stalls detection. `_run_stage2` also
force-corrects and loudly logs if it ever finds the model in train mode.

`client.py` resolves the lock lazily and tolerantly, because that module is also
imported by tests and by the attacker's poisoning client, neither of which loads
the IDS.

### H.56.3 Defect 3 — `ReplayBuffer` claimed thread-safety it did not have

The docstring said "Thread-Safe Ring Buffer"; there was no lock. It is genuinely
written from the asyncio loop (`add()` on each detection) and read from the FL
thread (`sample_all()`). `add()`'s per-class cap is a read-modify-write — count,
then append — so the mitigation that exists to stop one confidently-wrong class
dominating training was unreliable under interleaving.

**Fix.** An `RLock` now guards `add`, `sample_all`, `sample`,
`class_distribution`, `__len__` and `stats`. Nothing was ever corrupted (deque
ops are atomic under CPython) — the cap was just not doing its job.

### H.56.4 Defect 4 — unbounded history in an indefinitely-running server

`_krum_history` and `AggregationMetricsCollector._history` were appended once
per round and never trimmed, in a server whose stated requirement (§6.4) is
INDEFINITE operation. Both are now `deque(maxlen=...)`, bounded by
`KRUM_HISTORY_MAX` / `METRICS_HISTORY_MAX` (default 5000, env-overridable).
Every consumer already read them via `list(...)` or iteration, so this is a
drop-in.

### H.56.5 Validation

`tests/test_phase30_fl_inference_isolation.py` — **20/20**. The decisive check
is that the buffered numeric block is **byte-identical** to what inference feeds
the TCN, plus a guard that the scaler is not a no-op (so the test cannot pass by
both paths being unscaled). An AST check pins that **exactly one** function
touches the scaler and that both callers use it. The train-mode check watches
the shared model from a second thread *during* training, which is the real
interleaving. Concurrency is exercised with 3 writers and 2 readers.

**Bug-injection verified:** re-introducing defect 1 (inline unscaled copy) and
defect 2 (train in place, no eval restore) turns 20/20 into 14 passed / 6
failed, naming both. Restoring gives 20/20.

### H.56.6 Consequence for existing results

**Every FL metric produced before H.56 was measured on a model being actively
degraded by its own training** — trained on raw features, inferred on scaled
ones, with dropout live at inference after the first round. Those numbers should
not be quoted, and the penetration sweep must run on a build containing this
fix. Combined with H.55, a `docker compose build` is required before the sweep.

---

## H.57 — R4, R1b, P1a, F1 (post-audit improvements) — IMPLEMENTED

### H.57.1 R4 — single-scenario fleets, and WHY highway_7

`REPLAY_SCENARIO` defaulted to `all`, which spread a six-vehicle fleet across
FOUR maps: vehicles that never coexisted appeared to exchange messages
(FINDINGS 14.2.1), and any radio-range model was impossible because the maps
sit 2-3 km apart.

The scenario was chosen by measurement, not preference. Among senders alive at
the same instant, the fraction of PAIRS within the dataset's own 333 m range:

| scenario | senders (sampled instant) | pairs in range | mean neighbours | a 6-vehicle fleet |
|---|---|---|---|---|
| highway_7 | 143 | **55.8%** | 78.1 | **8.4 of 15 pairs in range** |
| urban_7 | 311 | 19.1% | 55.5 | 2.9 of 15 pairs |

highway_7 gives realistic PARTIAL connectivity — neighbours that come and go —
rather than a fully-connected or a silent fleet. Default is now
`${REPLAY_SCENARIO:-highway_7}`.

**One miss caught by measurement, not by reading.** The `attacker` service does
**not** inherit the shared env anchor, so pinning the vehicles alone left ATTACK
traffic on a different map — reintroducing the exact cross-map incoherence R4
exists to remove, through the one service that was missed. Found by running
`docker compose config` and inspecting per service rather than trusting the
anchor. This is the SIXTH instance of the recurring
"setting-present-in-one-place-only" failure (H.20/H.23, H.39, H.43, H.49,
H.51), and the strongest argument yet for the drift test in FINDINGS 14.4.

### H.57.2 R1b — radio range and packet loss (`common/channel_model.py`)

**The range is MEASURED.** The flat table holds one row per (sender, RECEIVER,
message) and a row exists only where the simulation DELIVERED it, so the
delivered-distance distribution IS the simulator's own channel:

    highway_7   3,011,370 delivered pairs   p50 146 m   p95 303 m   max 333 m
    urban_7     4,653,931 delivered pairs   p50 129 m   p95 300 m   max 333 m

Both cut off at exactly **333 m**, so `V2V_COMM_RANGE_M = 333.0` is [M]. The
PDR shape within range cannot be derived the same way (non-deliveries are
unobservable in a delivered-only table) and is [E]: flat to 150 m, then a
cosine-squared roll-off to zero at 333 m.

**Default OFF.** Enabling it changes every runtime number — detection counts,
false-positive rates, Krum's client pool — so it must be an explicit
experimental choice, never inherited, especially with the sweep imminent.

**The limitation, recorded not hidden.** The dataset has NO ground-truth
position column (verified against the schema: only claimed `sender_pos_*` and
noise terms). For benign traffic the claimed position IS true, so the gate is
correct. For a POSITION-FALSIFICATION attacker it is not — the attacker is
physically near and transmits a false position, and a gate on the claimed value
would drop it as out-of-range so the IDS never sees the attack it is best at.
Position falsification is our largest family.

Hence two independently-switchable components:

| switch | behaviour | safe to enable? |
|---|---|---|
| `V2V_PACKET_LOSS` | distance-INDEPENDENT Bernoulli loss | **yes** — never reads position |
| `V2V_RANGE_GATE` | distance-DEPENDENT | **only** for connectivity experiments, NOT for detection-rate measurement |

Applied after crypto verification and before the IDS, so an undelivered message
does not reach the detector, does not update that sender's streaming history,
and is not counted as traffic. Every run logs `channel_model.describe()` at
startup — a result measured under a different channel is a different result.

### H.57.3 P1a — memoised Stage 2 numeric block

`_stage2_numeric_block` is a nested Python comprehension over the whole
WINDOW_SIZE window on the hottest path in the vehicle, and after H.56 it ran
**twice per detection** — once for inference, once when buffering the window
for FL. Now memoised per sender, keyed by a version counter bumped in
`ingest()` **before** the window is mutated (pinned by an AST test), and
dropped by `reset_sender()` so an H.55 session boundary cannot be served a
block from the previous trajectory.

### H.57.4 F1 — learning rate moved into fit_config

`lr=1e-3` was hardcoded inside `client.fit()`, so the server owned epochs,
batch size and proximal mu but not the knob that most directly decides whether
a round helps or hurts. Now `FL_LEARNING_RATE` -> `make_fit_config()` ->
`config["learning_rate"]`, with the client falling back to 1e-3 so an older
client and a newer server still agree.

### H.57.5 Validation

`tests/test_phase31_channel_and_perf.py` — **33/33**. The PDR curve is checked
for boundedness, monotonicity, a full reliable zone, zero at the measured
range, and a gradual rather than cliff-edged roll-off; the two channel
components are checked to be genuinely independent; the memo is checked to
return the cached object on a hit, to invalidate on a window change, and to be
dropped by `reset_sender`; and compose is checked to pin the scenario for
BOTH vehicles and attackers.

---

## H.58 — the sweep would have been invalid: KRUM_F was discarded

### H.58.1 What the pre-sweep check found

`benchmark/preflight_sweep.py` was written to verify the sweep will produce
VALID NUMBERS (as opposed to `preflight.py`, which verifies the system will
BUILD). On its first run it found a live blocker:

    docker-compose.yml   KRUM_F: "1"        <- a LITERAL, not a passthrough

`run_penetration_sweep.sh` sets `KRUM_F="$krum_f"` per cell, where `krum_f` is
the ACTUAL attacker count. A compose literal overrides the caller's export, so
**every cell would have run with KRUM_F=1** while up to 15 of 20 clients were
poisoning. Proven rather than assumed:

    KRUM_F=1 exported -> compose renders KRUM_F: "1"
    KRUM_F=7 exported -> compose renders KRUM_F: "1"     <- discarded

The sweep script's own comment describes exactly this failure — *"Krum selects
the client CLOSEST to its neighbours, so a large, mutually-similar attacker
cluster is exactly what it would choose. The run would look successful and mean
nothing."* The script guarded against it correctly; compose threw the value
away.

**This is the SEVENTH instance** of the one-place-only settings failure
(H.20/H.23 `MIN_FIT_CLIENTS`, H.39 `FEATURE_SET`, H.43 `VEHICLE_ID`, H.49
`REPLAY_SCENARIO`, H.51 `ATTACK_MODE`, H.57.1 attacker `REPLAY_SCENARIO`). It is
the first one caught BEFORE it cost a run.

### H.58.2 The distinction that matters, which the first check missed

A **Dockerfile ENV** is overridden by compose's `environment:`, so it only binds
when compose does not declare the variable. A **compose literal** overrides the
caller's export, so it always binds. The first version of the check flagged only
Dockerfile ENVs — it reported three findings, of which:

| finding | verdict |
|---|---|
| `Dockerfile ENV VEHICLE_ID=""` | harmless — `entrypoint.sh` tests `[ -z ]`, so empty means "derive from the Redis counter" |
| `attacker/Dockerfile ENV ATTACK_MODE="random"` | harmless today — compose declares it, so compose wins |
| `fl_server/Dockerfile ENV KRUM_F="1"` | a trap, but not the binding one |

and it MISSED the compose literal that actually mattered. The check now tests
both, and classifies Dockerfile ENVs by whether compose overrides them, so it
does not cry wolf on harmless fallbacks and get ignored.

### H.58.3 Fixes

- `docker-compose.yml`: `KRUM_F: "${KRUM_F:-1}"`. Verified — an exported 7 now
  renders as 7. `MIN_FIT_CLIENTS`/`MIN_AVAIL_CLIENTS` stay deliberately unset;
  `server.py::_floor_env()` derives them as `KRUM_F+3`, so they follow.
- `fl_server/Dockerfile`: baked `KRUM_F` removed.
- `attacker/Dockerfile`: baked `ATTACK_MODE` removed — harmless today, one
  compose edit from silently winning.
- `tests/test_phase31`: pins that none of `KRUM_F` / `ATTACK_MODE` /
  `REPLAY_SCENARIO` is ever a compose literal, and that no Dockerfile bakes
  them. **39/39.**

### H.58.4 The scenario loop

`run_penetration_sweep.sh` gained `SCENARIOS` (default `highway_7`, one map).
Tags are now `<scenario>_<fleet>v_<pen>p`; `analyse_sweep.py` globs `*.log` and
pairs `<stem>.meta.json`, so no analyser change was needed. The script now also:

- fails fast if a requested scenario is not on disk, instead of discovering it
  one cell at a time;
- warns that highway_2 has only ~3 concurrent senders, so a fleet cannot be
  filled with contemporaneous vehicles and trajectories wrap often (H.55);
- prints the run count and estimated wall-clock before starting;
- warns if `V2V_RANGE_GATE` is on, because it suppresses position falsification
  — 3 of the 4 pinned attack classes;
- records `scenario`, `attack_mode` and all channel settings in each
  `meta.json`, so a result carries the configuration that produced it.

---

## H.59 — the smoke test was VOID, and nothing said so

### H.59.1 What happened

The first real smoke test ran as:

    ATTACK_MODE="randomPositionOffset,dosAttack,reverseHeading,zeroSpeedReport"

`reverseHeading` is not a class. The real name is **`reversedHeading`**.
`attacker/generator.py::parse_attack_modes()` raises `ValueError` on an unknown
name, so **the attacker container exited at startup** — while `docker compose
up` still printed `✔ Container project-attacker-1  Started`.

The run therefore contained three benign vehicles, **zero attack traffic**, and
every verdict in it was a false positive. Nothing in the tooling said so.

Then `analyse_sweep.py` crashed outright:

    KeyError: 'krum_valid'

because line 470 indexed `m['krum_valid']`, a key that has never existed — the
meta field is `krum_feasible`. The first real sweep output could not be read at
all.

### H.59.2 Three separate failures, three fixes

**1. The analyser crashed on its own output format.** Every `meta` access is now
`.get()` with a fallback, so a meta file written by any version of the sweep
script is readable. It also now prints the fields H.57/H.58 added — `scenario`,
`attack_mode`, and the channel settings when the channel model is on — because
the configuration a result was produced under is part of the result.

**2. A void run looked like a quiet one.** `analyse()` now emits a `FATAL` key,
rendered in a banner that cannot be skimmed past:

    - zero campaigns  -> "NO ATTACK CAMPAIGNS ... every 'detection' here is a
                          FALSE POSITIVE", naming the invalid-ATTACK_MODE cause
    - campaigns but zero TPs -> the attacker ran and nothing detected it

Previously this surfaced only as `campaigns 0/0 complete across 0 class(es)`,
which a reader had to notice on their own.

**3. Nothing validated ATTACK_MODE before burning the run.** The sweep script
now validates class names **before starting any container**, against the SAME
`CLASS_NAMES` the attacker validates against, with a `difflib` suggestion:

    FATAL: ATTACK_MODE contains unknown class(es): ['reverseHeading']
           did you mean: reversedHeading ?

and rejects a single-class pin outright (1 class -> 1.3-3.1% Krum validity;
H.51). `benchmark/preflight_sweep.py` performs the same check, and additionally
warns when the set has fewer families than classes.

On the full sweep this typo would have cost **1.5 hours** and produced nine
unreadable, meaningless cells.

### H.59.3 The default changed to one class per family

`ATTACK_MODE` now defaults to:

    randomPositionOffset,dosAttack,reversedHeading,zeroSpeedReport

| class | family | offline V1 F1 | runtime |
|---|---|---|---|
| randomPositionOffset | Position | 0.999 | 99% exact, 98.3% rate |
| dosAttack | DoS_Sybil | 0.999 | 98% exact, 88.0% rate |
| reversedHeading | Heading | 0.996 | not re-measured since v10 |
| zeroSpeedReport | Speed | 0.957 | 87% exact |

Four of the five families; the fifth is ReplayTiming, whose only member is
`timeDelayAttack` at F1 0.000. The previous default spent two of four slots on
PositionFalsification and included `constantPositionOffset` (F1 0.810, its
weakest slot). Family diversity is what keeps clients' replay buffers apart, so
a duplicated family wastes a slot on the FL half of the sweep.

**Caveat carried forward:** `reversedHeading` has not been measured at runtime
since v10, which predates the H.40 per-attacker campaign fix. It is in on
offline F1 0.996 and is the only way to cover HeadingFalsification. The smoke
test is where to confirm it produces detections.

### H.59.4 And preflight had a duplicate of the default — which drifted immediately

`preflight_sweep.py` restated the `ATTACK_MODE` default as its own literal. The
moment the sweep script's default changed, preflight was still validating the
old one and reported "3 families" for a 4-family set. It now parses the default
out of `run_penetration_sweep.sh`.

Written into the file that exists to catch second sources of truth, by the same
hand, in the same session. **Eighth instance** of the one-place-only failure —
and evidence for why FINDINGS 14.4's drift test needs to be mechanical rather
than a habit.

### H.59.5 Validation

phase21 24/24, phase23 28/28, phase26 19/19, phase31 39/39. The analyser was
exercised against a synthetic meta file in the real shape (no crash, new fields
shown) and against a campaign-free log (FATAL banner fires).

---

## H.60 — H.55 blinded Stage 2; the window did not need clearing

### H.60.1 The regression, measured

The first valid smoke test (highway_7, 4 vehicles, 0.25 penetration, 180 s)
showed subtype naming had collapsed:

| | v14 (pre-H.55) | smoke (H.55) |
|---|---|---|
| named verdicts | 6,577 | 400 |
| unknown verdicts | 90 | 244 |
| **unknown rate** | **1.3%** | **37.9%** |

**70% of the unknowns fall within 15 messages of a session boundary.** Of the
73 residual unknowns, a further 23% are in the first 15% of the log — startup
window fill, a fixed cost that amortises over longer runs.

Detection was never affected: all 644 verdicts are true positives, because
Stage 1 runs per message. The loss was confined to Stage 2 NAMING.

### H.60.2 Root cause

`reset_sender()` clears two independent structures, and only one was needed:

    A. OnlineFeatureEngine._senders[id]   the _SenderState: prev_pos/spd/acl/hed,
                                          prev_rcv_time, and five rolling deques
    B. IDSInferenceEngine._windows[id]    deque(maxlen=15) of feature dicts

Stage 2 is gated on B being full (`ids_inference.py`: `if len(window) <
self.window_size`), so clearing it emits `subtype unknown` for the next 15
messages.

**The teleport reaches the model only through A.** `pos_delta_mag` and
`pos_consistency_error` are computed from `prev_pos_x/y` in the `_SenderState`.
Dropping A makes them NaN for the wrap message, and the 144-1698 m jump never
becomes a number the model reads. H.55's entire objective is achieved by A
alone.

**B contains no delta.** Its entries are already-computed feature dicts; a
pre-wrap entry is a valid feature vector from the same sender. The only entry
that could have been contaminated is the delta spanning the wrap, which is
exactly what A's reset makes NaN. Pre-wrap entries age out through the deque's
maxlen within 15 messages regardless.

Clearing B was inherited from `reset_sender()`'s original caller — blacklisting
— where a full cold start IS correct, because a re-admitted sender should not
be judged on history from before it was silenced.

**Why the cost was underestimated.** H.55 was sized against benign vehicles,
which wrap every 70-306 s. Attacker trajectories are shorter: the smoke test's
attacker replayed 220 messages and wrapped 4 times in 180 s, and every wrap is
seen by every receiver — 15 of the 25 boundaries in the run were attacker_01.

### H.60.3 The fix

A separate, explicitly named method, rather than a flag on `reset_sender()` —
conflating the two intents is what caused this:

    begin_trajectory_session(sender_id)   history only, window RETAINED
    reset_sender(sender_id)               history AND window — BLACKLIST only

The session-boundary call site in `ingest()` now calls the former. The
blacklist call site (`vehicle.py:556`) is untouched.

The NaN row is an already-handled case: `_stage2_numeric_block` zero-fills
before standardising, which is exactly what every sender's genuine first
message receives, and training contains that case at every sender's first row.

### H.60.4 Validation

`test_phase29` amended and now **24/24**. The prior assertion — "the sender's
window was cleared, not appended to" — pinned the defective behaviour, so it was
replaced by:

- the Stage 2 window is RETAINED across a boundary (accounting for the deque cap)
- a FULL window survives a boundary, so naming continues
- the BLACKLIST path still clears the window, pinning the two intents apart

The NaN assertions on both delta features and both rolling delta features are
unchanged — H.55's objective must not weaken, and it has not.

**Bug injection:** restoring `self._windows.pop(...)` on the session-boundary
path turns 24/24 into 22 passed / 2 failed, naming both new checks.

Unaffected suites re-run: phase1 18/18, phase24 23/23, phase27 14/14,
phase30 21/21, phase31 39/39.

### H.60.5 What cannot be verified here

The effect on the unknown rate **cannot** be measured from the existing smoke
log: that log is fixed output from the pre-H.60 build, so re-analysing it
returns identical figures. An earlier note in this session said otherwise and
was wrong.

The projection from the attribution above is that the 171 boundary-attributable
unknowns are recovered, leaving ~73 (11.3% of 644) dominated by startup window
fill. Confirmation requires a fresh smoke run on the build containing H.60.

### H.60.6 CONFIRMED on a rebuilt image [M]

A second smoke run (highway_7, 4v, 0.25 penetration, 180 s) on a build
containing H.60:

| | v14 (pre-H.55) | H.55 | **H.60** | projected |
|---|---|---|---|---|
| subtype exact | 0.9854 | 0.6211 | **0.8889** | — |
| unknown rate | 1.3% | 37.9% | **11.1%** | **11.3%** |
| unknowns at a boundary | — | 70% | **18%** | — |

The projection was 11.3%; the measured value is 11.11%. Of the 37 residual
unknowns, 41% fall in the first 15% of the log — startup window fill, a fixed
cost that amortises at 600 s.

Per-class figures for `randomPositionOffset` improved on every axis:

    detection rate   38.7% -> 44.1%
    exact naming     51%   -> 84%
    family accuracy  78%   -> 100%

Detection was unaffected as predicted: precision 1.0000 with zero false
positives in both runs. The boundary log line confirms the new behaviour is in
the image:

    trajectory session boundary (messageID 27 -> 0) — delta features reset,
    Stage 2 window retained


---

## H.61 — the analyser read 0.0% detection on a run that detected 95%

### H.61.1 What was wrong

The second smoke run reported, for the 0.25 cell:

    verdict tier   984 verdicts, 972 TRUE POSITIVES, precision 0.9878
    per-class      randomPositionOffset  sent 108  det 0  rate 0.0%
                   dosAttack             sent 175  det 0  rate 0.0%
                   (family columns '-' = log predates H.38)

Those cannot both be true, and the family note was false — the log is from the
current build.

**`docker compose logs` does not interleave containers chronologically. It
emits them in BLOCKS.** Measured on that cell:

    attacker-1     lines      0 ..  3,022
    vehicle-3      lines  3,023 .. 17,102
    v2v_fl_server  lines  4,268 .. 20,179
    vehicle-1      lines  4,813 .. 22,714

Every campaign start AND end line therefore precedes the first verdict line.
`analyse()` attributes verdicts to the campaign that was live, in a single
ordered pass over the file, so both completed campaigns closed before any
verdict arrived and scored `tp=0`. All 972 true positives were attributed to
the only campaign still open — `reversedHeading`, which was incomplete and is
therefore excluded from the per-class table by design (H.28).

The timestamps were correct throughout. Only the line ORDER was not.

### H.61.2 The fix

`chronological(text)` re-orders lines by their embedded `HH:MM:SS` before the
ordered pass, called from inside `analyse()` so every caller — including the
future dashboard — gets it and the two can never disagree.

- **Stable**, so lines sharing a second keep their original relative order,
  which within one container is the true order.
- Untimestamped lines (wrapped tracebacks, banners) **inherit the previous
  timestamp**, so they travel with the line they belong to instead of sorting
  to the top of the file.
- Returns the text **unchanged** when fewer than half the lines carry a
  timestamp — an unparseable format must never be silently reshuffled.
- Midnight rollover is handled per container: a large backwards jump within one
  container's own stream is a new day, not a reordering.

### H.61.3 Effect [M]

0.25 cell, same log, before and after:

| class | before | after |
|---|---|---|
| randomPositionOffset | det 0, 0.0%, family '-' | **det 309, 95.4%, 85% exact, 100% family** |
| dosAttack | det 0, 0.0%, family '-' | **det 495, 94.3%, 92% exact, 92% family** |

0.50 cell per-attacker naming: attacker_01 22% -> **67%**, attacker_02 0% ->
**66%**.

**Historical logs are unaffected.** Re-analysing `run1_v14` with and without
the re-ordering produces byte-identical dictionaries — the CSV export was
already chronological, so the sort is a no-op there.

### H.61.4 Validation

`test_phase23` extended to **33/33**: a campaign-then-verdict log in the exact
container-grouped shape now attributes correctly; the sort is stable within a
second; text without timestamps is returned unchanged; continuation lines stay
attached to their parent. Disabling `chronological()` turns 33/33 into 32/1,
naming the attribution check.

### H.61.5 SEPARATE, UNFIXED: 798 replay discards at 0.50 penetration

The 0.50 cell discarded 798 messages with `REPLAY/SKEW REJECTED: message age
30.3s exceeds +/-30.0s window`. Ages ran 30.0 s to 92.7 s, median 30.8 s,
sustained across the whole run rather than as a startup burst.

This is NOT the analyser and NOT crypto cost — 0 of the 798 occurred while any
vehicle was in secure mode, so it is not FALCON. It is raw volume against a
constrained receiver:

- `docker-compose.yml` limits each **vehicle** to `cpus: 1`; **attackers are
  unlimited**.
- `verify_and_decrypt_full()` runs INLINE on the asyncio event loop
  (`vehicle.py:437`). H.11 moved SIGNING to an executor for exactly this
  reason but verification was never moved — and a vehicle verifies every
  message from every peer while signing only its own ~1 Hz beacon.
- At 0.25 there was 1 attacker and 3 receivers; at 0.50, 2 attackers and 2
  receivers. Per-receiver load roughly quadrupled.

The consequence is visible in throughput: the 0.50 cell produced 3,202 log
lines and 474 verdicts against the 0.25 cell's 22,715 lines and 984 verdicts,
over the same 300 s.

**This matters for the sweep**, because 0.50 and 0.75 are the interesting end
of the penetration axis and may be backlog-dominated rather than
detection-limited. `analyse_sweep.py` already refuses to trust rates at
non-zero discards (H.27.4), so the numbers are flagged rather than wrong — but
they are also not usable as detection results. A decision is required before
the full sweep; options recorded in the session notes.

---

## H.62 — instrumenting the receive path, and the 24-core compose default

### H.62.1 Why instrument rather than fix

H.61.5 recorded 798 replay/skew discards at 0.50 penetration and attributed
them to inline VERIFICATION. **That attribution was never measured.** Two
synchronous calls run on the event loop per received message, and the reception
loop is strictly serial (`async for` then `await self._handle_bsm`, with no real
await point in the hot path), so one message completes before the next is read:

    vehicle.py:437   verify_and_decrypt_full()   ECDSA P-256 + AES-GCM
    vehicle.py:492   ids.ingest()                Stage 1 LightGBM, then the
                                                 Stage 2 TCN when Stage 1 flags

Stage 2 is a PyTorch convolution stack and runs ONLY on messages Stage 1 flags
as malicious — which is exactly what rises with attacker penetration. It is the
better suspect, and guessing between them decides the wrong remedy.

### H.62.2 The figure that decides the remedy

`busy` = time in a stage / elapsed wall time. The means say which stage is
expensive; `busy_total` says whether the core is saturated, and only that
distinguishes the two outcomes:

| busy_total | interpretation | remedy |
|---|---|---|
| well under 1.0 | the loop is **BLOCKED** | option D — move both calls to a **single-worker** executor; the loop keeps draining Redis and messages stop aging |
| near 1.0 | the core is **SATURATED** | option D **cannot help**: a worker thread shares the same core, so the backlog merely moves into the executor queue. Message age is measured to the moment of verification, so reported ages could get WORSE. Reduce per-message cost, or shed load explicitly and COUNT the drops |

### H.62.3 What was built

`vehicle/rx_profile.py`, following `timing_probe.py` (H.50) deliberately: one
summary line per interval, a single env switch (`IDS_RX_PROFILE=0`), and a log
format `analyse_sweep.py` parses. Cost is two clock reads and a float add per
stage — a profiler that costs measurable time would change what it measures.

- `vehicle.py` times `verify` and `ingest`, and counts discards where they are
  detected, so the symptom sits in the same summary line as the cost.
- `ids_inference.py` times `stage2` from INSIDE the cascade, so the measurement
  covers the forward pass rather than the surrounding code. `ingest` minus
  `stage2` is therefore the Stage 1 plus feature-engineering cost.
- Both record into ONE object per vehicle via `get_profile()`; two objects
  would report unrelated halves of a single message's cost.
- `Dockerfile` COPYs the module. A missing COPY is an ImportError at startup —
  the H.50 lesson, now pinned by a test.

`analyse_sweep.py` reports it per receiver and states the verdict directly,
including which stage dominates, rather than leaving a reader to apply the
threshold from memory.

**A `_Timer` context manager records even when the body raises.** Failed
verification still consumed the core, and excluding it would understate `busy`
precisely on the messages that matter.

### H.62.4 The 24-core compose default

`docker-compose.unconstrained.yml` defaulted to `VEHICLE_CPUS:-8.0`, described
in its own header as a guess. The sweep machine has 24 cores, so the default is
now 24.0.

**With the oversubscription caveat recorded in the file, because the project
already measured the effect from the other side.** `cpus: 24.0` on every
container of a 24-core host means a 10-vehicle fleet asks for 240 cores; the
kernel time-slices and scheduling becomes an uncontrolled variable. That is why
the operator moved BACK to the `cpus: 1.0` baseline, and FINDINGS 7.2 is the
same phenomenon: a quota fixes latency OR throughput, never both.

Two legitimate settings are now documented:

    VEHICLE_CPUS=24         per container, oversubscribed. "What can one
                            receiver do with the whole machine behind it?"
    VEHICLE_CPUS=$((24/N))  fair share across N containers. The honest setting
                            for a penetration sweep, where the independent
                            variable is penetration, not scheduling.

For a 4-container cell on 24 cores that is 6; for 20 containers it is 1, which
is exactly the `docker-compose.yml` baseline.

### H.62.5 Validation

`tests/test_phase32_rx_profile.py` — **25/25**. Covers: stages accumulate and
`busy` is a bounded wall-time fraction summing to `busy_total`; an unexercised
stage reports `n=0` rather than a fabricated zero mean; the timer records
through an exception; the saturation warning fires when busy and not when idle;
`IDS_RX_PROFILE=0` disables it entirely; the summary round-trips through
`analyse_sweep`; one shared profile per vehicle; and the Dockerfile COPY.

---

## H.63 — three CPU allocations per cell, and a compose check that RESOLVES

### H.63.1 Why three

The 0.50-penetration cell discarded 798 messages. Whether that is a property of
the detector or an artefact of scheduling cannot be decided from one
allocation. `CPU_MODES` now runs each cell under any of:

| mode | compose files | vehicle cpus | question it answers |
|---|---|---|---|
| `constrained` | base only | 1.0 | comparable with every previous run — **the one that speaks to the discards** |
| `unconstrained` | + override, `VEHICLE_CPUS=HOST_CORES` | 24 | detection rates with hardware contention removed |
| `fairshare` | + override, `HOST_CORES/fleet` | 6 at fleet 4, 2.4 at fleet 10 | equal, non-oversubscribed slice — the honest setting for a penetration sweep |

`constrained` deliberately uses the BASE file alone: that file's own baseline is
`cpus: 1.0`, and compose merges mappings rather than deleting keys, so there is
no override that could restore the unconstrained case by subtraction.

`fairshare` is computed **per cell**, because it depends on fleet size. A single
top-level value would be wrong for every fleet size but one.

The tag carries the mode (`<scenario>_<fleet>v_<pen>p_<cpumode>`), or a
three-mode sweep would overwrite its own results and the comparison it exists
for would be impossible. `cpu_mode`, `vehicle_cpus` and `host_cores` go into
every meta file, and `analyse_sweep.py` prints them — a rate measured at 1 core
against one measured at 24 is a comparison of schedulers, not of detectors.

`HOST_CORES` is **detected** via `nproc`, not assumed. All four `docker compose`
invocations (down, up, logs, down) carry the mode's file set; using the base
file for teardown while `up` used an override would operate on a different
project definition.

### H.63.2 An asymmetry the verification surfaced

`docker compose config` on the base file shows the **attacker has no CPU limit
at all**, while vehicles are capped at 1.0. So the `constrained` mode is not
"constrained hardware" — it is *constrained receivers against unconstrained
attackers*. Two uncapped attackers flooding two one-core receivers is precisely
the 0.50 cell that produced 798 discards.

This is now stated by the analyser next to every constrained result, because a
reader comparing cells cannot otherwise know it.

### H.63.3 The compose check now RESOLVES rather than reads

Every previous miss — H.20/H.23, H.39, H.43, H.49, H.51, H.57.1, H.58 — was a
setting that looked correct in a file and did not survive to the container.
Reading files cannot catch that class of fault, and the first version of
`preflight_sweep.py` proved it by missing the H.58 compose literal while
correctly reporting three harmless Dockerfile ENVs.

`preflight_sweep.py` now **executes `docker compose config`** — the same merge
Docker performs — once per CPU mode, with sentinel values exported, and asserts
what comes out:

    constrained    vehicle cpus -> 1     KRUM_F=7  REPLAY_SCENARIO=urban_2 (vehicle AND attacker)  ATTACK_MODE passes
    unconstrained  vehicle cpus -> 24    same
    fairshare      vehicle cpus -> 6     same

15 assertions, all passing. This is the only check in the project that tests
the merge rather than the text, and it is the one that would have caught H.58.

### H.63.4 Full verification of every fix

24 of 24 fix markers present in the source that gets COPYed into the image:
H.55 (both generators plus the receiver), H.56 (all five parts), H.57 (channel
model, wiring, memo, learning rate), H.59 (ATTACK_MODE validation), H.60
(`begin_trajectory_session` and its call site), H.61 (`chronological` and its
application inside `analyse()`), H.62 (profiler, all three timed stages, the
tolerant accessor, and the Dockerfile COPY).

`preflight_sweep.py`'s source list was extended to cover H.60/H.61/H.62, so a
machine with an old copy of the tree now fails the check instead of running a
sweep against stale code.

### H.63.5 Validation

`test_phase23` extended to **46/46**, covering the mode defaults, rejection of
an unknown mode, detected core count, the correct file set per mode, all four
compose invocations carrying it, the tag, the three meta fields, per-cell
fairshare computation, and the analyser surfacing both the mode and the
uncapped-attacker asymmetry.

---

## H.64 — the three-mode sweep answers the discard question, and refutes my own attribution

Six cells: highway_7, 4 vehicles, 0.25 and 0.50 penetration, under constrained
(cpus 1.0), fairshare (6.0) and unconstrained (24.0), 300 s each.

### H.64.1 A defect in the instrumentation, found by its own output

The first real measurement reported `busy_total` up to **2.03 on a single
core**, which is impossible for a wall-time fraction. `stage2` runs INSIDE
`ingest` (`vehicle.py` times `ingest()`, which calls `_run_inference()`, which
calls `_run_stage2()`), so summing all three double-counted Stage 2.

The phase-32 tests asserted each STAGE stays within [0, 1] and never that the
TOTAL does — the one assertion that would have caught it. Fixed: nested stages
are reported in full but excluded from the total, and the missing bound is now
tested along with an explicit nesting test.

**Every busy figure below is verify + ingest.**

### H.64.2 The answer: option D is dead

| cell | busy (verify+ingest) | discards | verdicts |
|---|---|---|---|
| 0.25 constrained | 0.47 – 0.52 | 224 | 652 |
| 0.25 fairshare | 0.12 – 0.18 | **0** | 940 |
| 0.25 unconstrained | 0.16 | **0** | 857 |
| **0.50 constrained** | **0.91 – 0.94** | **877** | 166 |
| 0.50 fairshare | 0.73 – 0.75 | 4 | 1,134 |
| 0.50 unconstrained | 0.81 | 221 | 1,030 |

At 0.50 constrained the core is **saturated**. A single-worker executor shares
that same core, so it cannot add throughput — it would only move the backlog
from the Redis buffer into the executor queue, and message age is measured to
the moment of verification, so the reported ages could get worse. **Option D is
withdrawn as a fix for the discards.**

### H.64.3 Verification was never the problem — my attribution was wrong

    verify   busy 0.002 - 0.006, mean 0.57 - 2.7 ms
    ingest   busy 0.12  - 0.94,  mean 54 - 4,177 ms
    stage2   84 - 96% of ingest

H.61.5 attributed the 798 discards to inline verification. Verification is
**two to three orders of magnitude** below the cost that matters. Stage 2 is
essentially the entire receive-path budget.

### H.64.4 Stage 2 latency at one core is pathological, and probably fixable

Mean Stage 2 forward pass, same model, same messages:

    constrained    (1 cpu)    2,670 - 5,354 ms
    fairshare      (6 cpu)      135 -   381 ms
    unconstrained (24 cpu)      216 -   481 ms

Raw lines confirm it: `ingest mean=3764ms p95=5603ms throughput=0.3/s` at 1 cpu
against `mean=350ms p95=795ms throughput=2.1/s` at 6.

**That is not linear scaling — 1 to 6 cores is a 10-20x change.** Nothing in the
tree sets `torch.set_num_threads`, `OMP_NUM_THREADS` or `MKL_NUM_THREADS`, so
PyTorch sizes its thread pool from the HOST core count (24) and then runs those
24 threads inside a 1-CPU cgroup. That is textbook thread thrashing, and it
would explain a small TCN taking 3-5 seconds per forward pass.

This matters beyond the sweep: `cpus: 1.0` is the closest thing the project has
to an automotive hardware model, and the §8 feasibility analysis rests on
per-operation costs. A pathological thread configuration would make the
constrained case look far worse than the hardware warrants.

**Not yet fixed, and not yet proven** — the thread count was not measured
directly, only inferred from the non-linearity and the absence of any setting.

### H.64.5 fairshare beats unconstrained, confirming the operator's finding

fairshare is better than unconstrained on every axis: lower Stage 2 latency
(135-381 vs 216-481 ms), fewer discards (4 vs 221), more verdicts (1,134 vs
1,030), higher detection (dosAttack 49.6% vs 27.9%).

Four containers each permitted 24 cores on a 24-core host contend; four
containers with 6 cores each do not. This is the same effect that led the
operator back to `cpus: 1.0`, now measured directly.

### H.64.6 Which detection numbers are usable

| cell | randomPositionOffset | dosAttack |
|---|---|---|
| 0.25 constrained | 23.6% rate, 41% exact | 94.6%, 91% |
| 0.25 fairshare | **95.0%, 87%** | **94.3%, 93%** |
| 0.25 unconstrained | 96.3%, 87% | 93.4%, 91% |
| 0.50 constrained | 19.0%, 46% | **0.6%, 0%** |
| 0.50 fairshare | **95.2%, 89%** | 49.6%, 84% |
| 0.50 unconstrained | 94.5%, 88% | 27.9%, 74% |

**The constrained rows measure queueing, not detection.** dosAttack at 0.6% on a
saturated receiver is not a detector result. Family accuracy for
randomPositionOffset is 100% in every cell including the saturated ones, which
is consistent: what capacity destroys is throughput and window fill, not the
model's discrimination.

### H.64.7 Fleet size 4 yields NO Krum data, by construction

Every 0.25 cell: 0 valid of 53-210 rounds, all TIED. Every 0.50 cell: 0 rounds
at all. Both are correct behaviour, not failures:

- At 0.50, `KRUM_F=2` puts the floor at `krum_f+3 = 5` against 4 clients, so the
  server never starts a round.
- At 0.25, `n = krum_f+3 = 4` exactly, so `k = n-f-2 = 1` and the two
  mutually-closest clients always tie. The server says so at startup: *"Run at
  least 5 clients for unambiguous selection."* This is H.29.

**Any FL or Byzantine-robustness claim needs fleet >= 5, realistically the 10
and 20 buckets.** The 4-vehicle cells are detection-only rows.

---

## H.65 — the thread investigation, and what to do about the discards

### H.65.1 The thread hypothesis is NOT confirmed, and the local test cannot settle it

H.64.4 proposed that PyTorch spawns host-count threads inside a 1-CPU container
and thrashes. Measured directly on an unquotaed host, varying
`torch.set_num_threads` from 1 to 24 against the real Stage 2 forward pass:

    threads    1      2      4      8     24
    mean ms  25.4   24.9   24.2   31.2   27.0        (unconstrained host)
    mean ms  15.3   17.4   20.1     -      -         (second run, same host)

**A 1.0-1.3x spread. There is no thrashing on an unconstrained host.** The
hypothesis as stated is not supported.

**But the test could not be conclusive, because the host has no CPU quota** and
the quota is the thing under suspicion. Docker's `cpus: 1.0` is a CFS bandwidth
limit — 100 ms of CPU per 100 ms of wall time. PyTorch sizes its intra-op pool
from the host core count and does not read the cgroup, so a forward pass costing
~20 ms of single-thread CPU can demand 24 x 20 = 480 ms of CPU time, which
cannot fit a 100 ms budget. The container is then throttled and frozen until the
next period, repeatedly, and wall-clock latency inflates by far more than the
thread count alone would suggest.

**The decisive number.** An unthrottled forward pass is **15-25 ms**. The sweep
measured **2,670-5,354 ms** in a 1-CPU container. That is a **100-350x** gap,
and thread contention alone accounts for at most 1.3x of it.

`benchmark/diagnose_stage2_threads.py` settles it INSIDE the container, where
the quota exists. It reads the cgroup budget and `nr_throttled`/`throttled_time`
directly, so a rising throttle count is confirmation rather than inference:

    docker compose run --rm vehicle python3 /app/benchmark/diagnose_stage2_threads.py

### H.65.2 Recommendation for the discards

**Do not implement load shedding yet.** The evidence says per-message cost is
100-350x its unthrottled value, so the first question is why, not how to drop
messages faster. Shedding load now would bake a workaround around a defect that
may be one line.

Order:

1. **Run the container diagnostic.** If pinning threads to the quota collapses
   the 2,670-5,354 ms toward the 15-25 ms baseline, the discards were an
   artefact of thread configuration and disappear without any shedding. One
   line, and it also repairs the constrained hardware numbers that Section 8's
   feasibility analysis depends on.

2. **If threads are not the cause**, the core genuinely cannot run this model at
   this arrival rate. Then shed load EXPLICITLY: drop when the queue is deep and
   COUNT the drops. A counted drop is a reportable number; a message silently
   aging past the replay window corrupts the detection denominator, which is why
   `analyse_sweep.py` already refuses to trust rates at non-zero discards
   (H.27.4).

3. **Do not batch Stage 2.** It adds latency and complexity, and if (1) holds it
   is unnecessary. Revisit only if (2) proves insufficient.

**For the sweep itself, run `fairshare`.** It produced 4 discards against 877,
and it is the only mode whose independent variable is penetration rather than
scheduling.

### H.65.3 What the constrained numbers mean for Section 8

The hardware-feasibility analysis rests on per-operation costs. If a 1-CPU
container inflates Stage 2 by two orders of magnitude for reasons of thread
configuration rather than compute, then every constrained measurement understates
what the hardware can do — and Section 7.2 already records that a CPU quota
matches latency OR throughput but never both. Until the diagnostic runs, no
constrained figure should be quoted as a hardware capability.

---

## H.66 — CONFIRMED: 491x, and the cause is thread-pool sizing against the host

### H.66.1 The measurement

`benchmark/diagnose_stage2_threads.py`, run inside a `cpus: 1.0` container on
the 24-core sweep machine:

    cgroup cpu budget      : 1.00 cpu
    os.cpu_count()         : 24     <- what torch sizes from
    sched_getaffinity      : 24
    torch.get_num_threads(): 24     <- the default in use

    threads   mean ms      p50      p95      max    msg/s     vs 1   throttles
          1       1.6      1.6      1.8      2.4    616.5    1.00x   0 (0.00s stalled)
          2       1.4      1.4      1.5      1.7    735.7    0.84x   0 (0.00s stalled)
          4       5.5      1.1     55.1     79.0    181.8    3.39x   2 (0.13s stalled)
         24     796.7    698.0   2196.8   2400.1      1.3  491.14x   240 (316.69s stalled)

**491x.** And the throttle counters are direct confirmation rather than
inference: 240 throttle events and **316.69 seconds of stall** in a 30-iteration
measurement.

### H.66.2 The mechanism, now established

`cpus: 1.0` is a CFS bandwidth limit — 100 ms of CPU per 100 ms period. PyTorch
sizes its intra-op pool from `os.cpu_count()`, which reports the HOST's 24 cores
because it does not read the cgroup quota. Even `sched_getaffinity` returns 24,
since a CFS *bandwidth* limit is not a CPU *mask*. So 24 threads each try to run
a forward pass that needs ~1.6 ms of single-thread CPU; together they demand
~38 ms of CPU per pass against a 100 ms budget shared with everything else in
the container, and the kernel freezes the whole cgroup until the next period.

### H.66.3 What this invalidates

**A single Stage 2 forward pass on ONE core costs 1.6 ms, not 2,670-5,354 ms.**
The constrained sweep cells were roughly **2,000x** slower than the hardware can
actually do.

Therefore:

- **The 877 discards are an artefact of thread configuration, not a capacity
  limit.** At 1.6 ms a single core sustains ~616 msg/s; the 0.50 cell needed
  single digits. **No load shedding is required** (H.65.2 item 2 is withdrawn).
- **Option D was already dead and stays dead**, but for a different reason than
  H.64 gave: the core was never genuinely saturated, it was being throttled.
- **Every constrained figure in FINDINGS 17 measures a misconfiguration**, not
  the detector and not the hardware. They must be re-measured after the fix.
- **Section 8's hardware-feasibility analysis must not use them.** It rests on
  per-operation costs, and the per-operation cost was inflated ~500x.

### H.66.4 An honest note on the earlier local test

H.65.1 measured 1 to 24 threads on an unquotaed host and found a 1.0-1.3x
spread, and I recorded the hypothesis as "not supported". That conclusion was
right about the data and wrong about the world: the test could not reproduce the
effect because the effect is an interaction with a CPU QUOTA the host did not
have. The lesson is the one the diagnostic was written around — the measurement
has to happen where the constraint is.

### H.66.5 The fix, proposed

Pin the thread pool to the cgroup budget at process start, before torch
initialises its pools:

    threads = max(1, floor(cgroup_quota))     1.0 cpu -> 1,  6.0 -> 6,  24 -> 24

Evidence for `floor`: 1 and 2 threads throttle zero times, 4 throttles twice
already at a 1.0 quota. Taking the floor of the quota keeps the demand inside
the budget by construction.

Implementation must set `OMP_NUM_THREADS`/`MKL_NUM_THREADS` **before** torch is
imported — OpenMP reads them at initialisation — which means the entrypoint
script, not Python. `torch.set_num_threads()` at startup is the belt-and-braces
second half.

### H.66.6 Why this is worth reporting in the write-up

It is a real, measured systems result about deploying a PyTorch IDS on
constrained automotive hardware: a container given one core runs the detector
**491x slower than necessary** because the ML runtime sizes its thread pool from
the host's core count rather than the cgroup it is confined to. Nothing about
the model or the detector changes — only the thread count — and the effect is
large enough to make a perfectly capable configuration look infeasible.

### H.66.7 The fix, IMPLEMENTED

Two layers, because one is not sufficient.

**`common/cpu_budget.sh`, sourced by the entrypoints BEFORE python starts.**
OpenMP reads `OMP_NUM_THREADS` when it initialises, which happens on
`import torch`, so a Python-side change is already too late for that pool. The
helper reads the cgroup (v2 `cpu.max`, falling back to v1
`cpu.cfs_quota_us`/`cpu.cfs_period_us`), takes the integer quotient — the FLOOR —
and exports `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`,
`NUMEXPR_NUM_THREADS` and `TORCH_NUM_THREADS`.

    1.0 cpu -> 1     6.0 -> 6     24 -> 24     1.5 -> 1     0.5 -> 1 (never 0)
    unlimited -> nothing set; the host default is correct with no quota

An operator's existing `OMP_NUM_THREADS` is respected rather than overwritten —
a deliberate choice must not be silently contradicted.

**`common/cpu_budget.py`, called from all three services.** Not redundant:
`torch.set_num_threads()` still takes effect after import for torch's own
intra-op pool, which is what runs the Stage 2 convolutions; and **`fl_server`
has no entrypoint at all** (`CMD ["python", "server.py"]`), so the shell path
never runs there and this is the only thing sizing its pool. It also covers
anything invoked directly — diagnostics, tests, `docker compose run` with an
overridden entrypoint.

Both log what they detected and applied, so every future run states its thread
count instead of leaving it to be inferred.

**Validation.** `tests/test_phase33_cpu_budget.py` — 30/30, driving the quota
logic against SIMULATED cgroup files for both v1 and v2 layouts, since a dev
host has no quota and asserting against its absent cgroup would test nothing.
It also pins that the shell helper runs BEFORE `exec` in both entrypoints
(after it would be useless), that the helper is valid POSIX sh, and that
fl_server still has no entrypoint so its Python-side call is load-bearing
rather than belt-and-braces. `preflight_sweep.py` now checks all five pieces,
so a stale tree fails the check instead of running a sweep without the fix.

---

## H.67 — the profiler mixed two clocks

The full suite (dataset present) reported 818 passed / 1 failed, the failure
being `busy_total itself cannot exceed 1.0 per core` in phase 32 — a test that
passes standalone and failed only under parallel suite load.

**Not a flake, and not the H.64 double-count returning.** `_Timer` measured
durations with `time.perf_counter()` while `flush()` measured the window with
`time.monotonic()`. Those are different clocks; under load they drift relative
to one another, so `sum(perf_counter durations) / (monotonic elapsed)` can
exceed 1.0 with no double counting at all.

`busy_total` is the figure the entire discard investigation rests on, so a
metric that can exceed its own bound by clock choice is not acceptable — and
worse, the symptom is visually identical to the H.64 defect, which would have
sent the next reader down the wrong path.

Fixed by using `perf_counter` for the window as well. Verified standalone and
across five concurrent runs of the same file, which is the condition that
exposed it: 32/32 every time.

The test's failure message now names both possible causes — a nested stage
counted twice (H.64) or a numerator and denominator on different clocks
(H.67) — so the next occurrence points at its own diagnosis.

---

## H.68 — the build failed: .dockerignore excluded the file the Dockerfile COPYs

    ERROR [vehicle 19/21] COPY benchmark/diagnose_stage2_threads.py ...
    failed to compute cache key: "/benchmark/diagnose_stage2_threads.py": not found

The file was present in the tree. `.dockerignore:23` excluded `benchmark/`, and
the build context is assembled BEFORE any COPY runs, so an excluded path is
simply absent no matter how correct the Dockerfile line looks. The error names
the file but not the reason, which is what makes it confusing.

**The comment above that exclusion said it outright:** *"No Dockerfile COPYs
either — verified against all three."* That was true when it was written and
stopped being true the moment H.65 added the COPY. A verified claim recorded in
a comment does not stay verified, and this is the second time in this session a
stale assertion of that shape has caused a failure — the first being
`preflight_sweep.py`'s duplicated ATTACK_MODE default (H.59.4).

### H.68.1 Fix

A negation, placed after the exclusion:

    benchmark/
    !benchmark/diagnose_stage2_threads.py

Chosen over narrowing `benchmark/` so the default stays "exclude everything" and
each exception has to be stated deliberately. Docker evaluates patterns in order
with LAST MATCH WINNING, and the presence of any negation stops it pruning the
parent directory, so re-including a file from under an excluded directory works
here — unlike `.gitignore`, where it does not.

### H.68.2 The check that makes it structural

`tests/test_phase12` now implements `.dockerignore` matching semantics and
asserts that **every COPY source in every Dockerfile survives them**, and that
each source exists on disk. Comments cannot be relied on to stay true; this is
mechanical.

It also pins both halves of the intent: the diagnostic is re-included, and the
rest of `benchmark/` is still excluded so the analysis tooling does not drag
pandas and pyarrow into runtime images.

**Bug-injection verified:** removing the negation — the exact state that broke
the build — turns 15/15 into 13/15, naming the re-inclusion check. Restoring
gives 15/15.

This is the ninth instance of the recurring "a setting is right in one place and
wrong in another" failure, and the first where the second place was
`.dockerignore` rather than a Dockerfile or compose file.

---

## H.69 — the thread fix, measured: the constrained case was never the problem

Same six cells, same durations, same attack mix, on a build containing H.66.
The entrypoint confirms it is live:

    [cpu_budget] cgroup quota detected — pinning thread pools to 1
    torch.get_num_threads(): 1     OMP_NUM_THREADS: 1

### H.69.1 Stage 2 latency, before and after

| cell | before | after | change |
|---|---|---|---|
| 0.25 constrained | 2,670–3,306 ms | **3.1–3.4 ms** | ~900x |
| 0.25 fairshare | 135–235 ms | 12.9–14.4 ms | ~13x |
| 0.25 unconstrained | 216–220 ms | 134.8–135.6 ms | ~1.6x |
| **0.50 constrained** | **5,077–5,354 ms** | **2.3 ms** | **~2,300x** |
| 0.50 fairshare | 369–381 ms | 2.0 ms | ~190x |
| 0.50 unconstrained | 480–481 ms | 345.1–348.6 ms | ~1.4x |

### H.69.2 The discards are gone

| cell | discards before | after |
|---|---|---|
| 0.25 constrained | 224 | **0** |
| 0.25 fairshare / unconstrained | 0 | 0 |
| **0.50 constrained** | **877** | **0** |
| 0.50 fairshare | 4 | **0** |
| 0.50 unconstrained | 221 | 6 |

`busy` at 0.50 constrained fell from **0.91–0.94 to 0.011**. The receiver was
never saturated; it was throttled. **Load shedding is not needed and the
proposal is closed.**

### H.69.3 Detection at 0.50 constrained, before and after

| | before | after |
|---|---|---|
| verdicts | 166 | **1,226** |
| exact naming | 0.542 | **0.953** |
| dosAttack | **0.6%** | **96.8%** |
| randomPositionOffset | 19.0% | **92.6%** |

Precision is 1.0000 with **zero false positives in all six cells**. The
constrained numbers in FINDINGS 17 measured a misconfiguration; these replace
them.

### H.69.4 THE REVERSAL: unconstrained is now the WORST configuration

| 0.50 cell | Stage 2 | busy | discards | dosAttack |
|---|---|---|---|---|
| **constrained (1 cpu, 1 thread)** | **2.3 ms** | **0.011** | **0** | **96.8%** |
| fairshare (6 cpu, 6 threads) | 2.0 ms | 0.011 | 0 | 97.3% |
| unconstrained (24 cpu, 24 threads) | 345 ms | 0.753 | 6 | 75.4% |

A container limited to ONE core now outperforms one permitted twenty-four by
**150x on Stage 2 latency**. The fix pins threads to the quota, so the
unconstrained mode is told to use 24 — and four containers each running 24
threads on a 24-core host contend exactly as the operator originally found.

### H.69.5 The remaining refinement: this model does not parallelise

The diagnostic is monotonic in thread count at a fixed 1.0 quota:

    threads    1      2      4     24
    mean ms  1.6    1.9    5.9  136.6

**One thread is optimal, and more is always worse.** A 15-message x 27-feature
TCN is far too small to amortise thread-coordination overhead, so parallelism
buys nothing and costs a great deal.

`threads = floor(quota)` was the right fix for the pathological case and is the
wrong ceiling for the others: it hands the unconstrained mode 24 threads for a
model that peaks at 1. The refinement is a cap —
`threads = min(floor(quota), TORCH_MAX_THREADS)` with a default of 1 or 2 —
which would bring fairshare and unconstrained down to the same ~2 ms the
constrained mode already achieves. **Not implemented; proposed.**

### H.69.6 FL is still structurally blocked at fleet 4

Round counts rose sharply now that receivers are not stalled — 425 to 1,051 at
0.25, against 53 to 210 before — but **0 valid rounds in every cell**, 100%
tied. At `n = krum_f+3 = 4`, `k = n-f-2 = 1` and the two mutually-closest
clients always tie (H.29). The 0.50 cells run no rounds at all, being below the
floor of 5. Unchanged by this fix and unchangeable at fleet 4: **the FL half of
the sweep needs the 10 and 20 buckets.**

### H.69.7 The cap, IMPLEMENTED

`threads = min(floor(quota), TORCH_MAX_THREADS)`, default cap **1**, applied in
both `common/cpu_budget.sh` and `common/cpu_budget.py` so the two cannot
disagree.

Applies **with or without a quota**: the optimum is a property of the model, not
of how many cores happen to be free. At 24 threads this model is 84x slower even
when the quota genuinely allows 24.

    quota  1 cpu -> 1 thread
    quota  6 cpu -> 1 thread   (capped; was 6, measured 12.9-14.4 ms)
    quota 24 cpu -> 1 thread   (capped; was 24, measured 134.8-345 ms)

**One trade-off is untested and is recorded rather than assumed.** The receive
path is what this protects, and it runs continuously. FL local TRAINING is a
different workload — batched over up to 300 windows — and may prefer more
threads. `TORCH_MAX_THREADS` raises the cap without a code change; if FL round
times regress, raise it and MEASURE rather than reasoning about it.

`test_phase33` — 32/32, including that the cap is configurable and that the
shell and Python halves apply the same rule.

---

## H.70 — fleet 10: Krum produces VALID rounds for the first time

highway_7, fleet 10, penetrations 0.25/0.50/0.75, `constrained` (cpus 1.0),
600 s each, on the build containing H.66/H.69.

### H.70.1 The headline: Byzantine-robust selection finally happens

| cell | KRUM_F | k = n-f-2 | rounds | VALID | tied | validity |
|---|---|---|---|---|---|---|
| 10v 0.25p | 2 | 6 | 919 | **576** | 343 | **62.7%** |
| 10v 0.50p | 5 | 3 | 762 | 61 | 701 | 8.0% |
| 10v 0.75p | 8 | — | 0 | 0 | 0 | n/a (below floor 11) |

**62.7% is the highest Krum validity this project has recorded** — the previous
best was 49.7% (H.51, 9 attack classes). Every run at fleet 4 was structurally
incapable of a valid round (H.29: k=1, the two mutually-closest clients always
tie), so this is the first genuine Byzantine-robustness measurement the project
has.

**Zero empty-buffer exclusions in all three cells.** Every client had data every
round, so the valid rounds rest on the full pool rather than a remnant.

### H.70.2 Validity collapses as penetration rises, and the mechanism is k

    0.25 -> KRUM_F=2, k=6, 62.7% valid
    0.50 -> KRUM_F=5, k=3,  8.0% valid
    0.75 -> KRUM_F=8, below the floor of 11, no rounds at all

Krum scores each client by the sum of its `k = n-f-2` smallest pairwise
distances. As `f` rises at fixed `n`, `k` shrinks, fewer distances enter each
score, and ties become overwhelmingly likely — 701 of 762 rounds at 0.50.

**This is a reportable property of Krum itself, not a defect.** Byzantine
robustness is usually discussed as "does it select the right client"; this
measures something prior and more limiting — whether it can decide AT ALL as the
adversary fraction grows. At 0.75 on a fleet of 10 the answer is that no
Byzantine-robust selection exists, which the server correctly refuses rather
than faking.

### H.70.3 Detection, and it is the cleanest the project has produced

| cell | verdicts | TP | FP | precision | exact naming | discards |
|---|---|---|---|---|---|---|
| 10v 0.25p | 7,188 | 7,188 | **0** | 1.0000 | 0.965 | 0 |
| 10v 0.50p | 12,785 | 12,785 | **0** | 1.0000 | 0.963 | 0 |
| 10v 0.75p | 8,012 | 8,012 | **0** | 1.0000 | 0.967 | 0 |

**Zero false positives across 27,985 verdicts.** Zero replay discards. Receive
path at `busy` 0.023-0.029 — under 3% of one core — with Stage 2 at 2.2-3.0 ms.

### H.70.4 Per-class, all four classes finally exercised

| class | 0.25p | 0.50p | 0.75p |
|---|---|---|---|
| dosAttack | 96.8% / 92% exact | 97.3% / 93% | 97.7% / 93% |
| randomPositionOffset | 92.8% / 86% | 89.5% / 90% | 88.2% / 87% |
| **reversedHeading** | 88.8% / **98%** | 84.4% / **98%** | 83.5% / **97%** |
| zeroSpeedReport | **16.9% / 1%** | 32.6% / 87% | 80.2% / 92% |

**`reversedHeading` is settled.** It had not been measured at runtime since v10
and was in the pinned set on offline F1 0.996 alone (H.59.3). It is now the
BEST-named class at 97-98% exact across all three cells.

**`zeroSpeedReport` at 0.25p is not trustworthy and must not be quoted.** 16.9%
detection with 1% naming, from a SINGLE completed campaign of 147 messages,
against 80.2%/92% at 0.75p where five campaigns completed. The spread tracks
campaign count, not penetration, so this is a sampling artefact of one short
campaign rather than a class property — consistent with its offline F1 of 0.957.
More campaigns are needed before any zeroSpeedReport figure is reportable.

### H.70.5 Fleet 20 is warranted

Detection is clean, the receive path is idle at 3% of a core, memory held, and
Krum works. Fleet 20 gives `k` of 13 / 8 / 3 at the three penetrations, so all
three cells can select — including 0.75, which fleet 10 could not run at all.
That completes the penetration axis.

---

## H.71 — fleet 20, and the Krum ties are the ATTACKER's doing, not Krum's

highway_7, fleet 20, penetrations 0.25/0.50/0.75, `constrained`, 600 s each.

### H.71.1 Detection: the strongest evidence the project has

| cell | recv | verdicts | FP | precision | exact | discards |
|---|---|---|---|---|---|---|
| 20v 0.25p | 15 | 36,419 | 7 | 0.9998 | 0.967 | 0 |
| 20v 0.50p | 10 | 52,620 | **0** | 1.0000 | 0.968 | 0 |
| 20v 0.75p | 5 | 38,392 | **0** | 1.0000 | 0.964 | 0 |

**127,431 verdicts, 7 false positives, zero replay discards.** Receive path at
`busy` 0.094-0.122 — roughly a tenth of one core — with Stage 2 at 4.5-6.3 ms
and 18 msg/s sustained per receiver. Crypto symmetric in every cell.

Per-class across all three cells: dosAttack 96.8-98.3%, randomPositionOffset
86.7-89.8%, reversedHeading 85.6-86.8% at **98% exact naming**, zeroSpeedReport
56.3-84.5%. `zeroSpeedReport` remains the weakest and its spread still tracks
campaign count (1, 2, 2) rather than penetration — the H.70.4 caveat stands.

### H.71.2 Krum validity FELL as the fleet grew, and my k-hypothesis was wrong

| cell | attackers | k = n-f-2 | rounds | valid | validity |
|---|---|---|---|---|---|
| 10v 0.25p | 2 | 6 | 919 | 576 | **62.7%** |
| 10v 0.50p | 5 | 3 | 762 | 61 | 8.0% |
| 20v 0.25p | 5 | **13** | 345 | 21 | **6.1%** |
| 20v 0.50p | 10 | 8 | 191 | 0 | 0.0% |
| 20v 0.75p | 15 | 3 | 209 | 0 | 0.0% |

H.70.2 proposed that `k` controls validity. **Refuted**: k=13 gives 6.1% while
k=6 gives 62.7%. The correlation runs the wrong way.

### H.71.3 The real cause, and it predicts every cell

`attacker/fl_poisoning.py` — when the Bernoulli roll says do not poison
(60% of rounds at `poison_probability=0.4`):

    # Return the received parameters as-is.
    return list(parameters), 50, metrics

**Every abstaining attacker in a round returns the IDENTICAL vector** — the
global model it was just sent. Two or more abstaining attackers are therefore at
pairwise distance exactly 0, their Krum scores are exactly equal (the logs show
`margin to runner-up 0.000e+00` against full spreads of 2.7 to 345), and the
round is correctly rejected as TIED.

It escapes both existing gates because it reports `num_examples=50`, not 0: the
VACUOUS gate needs all clients at zero, and the empty-buffer filter needs this
client at zero. Both read 0 rounds affected in every cell.

**The model predicts every measurement.** With `n` attackers each abstaining
with probability 0.6, P(at least 2 abstain):

| cell | attackers | predicted tie rate | observed |
|---|---|---|---|
| 10v 0.25p | 2 | 0.360 | **0.373** |
| 10v 0.50p | 5 | 0.913 | **0.920** |
| 20v 0.25p | 5 | 0.913 | **0.936** |
| 20v 0.50p | 10 | 0.998 | **1.000** |
| 20v 0.75p | 15 | 1.000 | **1.000** |

Within two percentage points in every cell, across two fleet sizes and three
penetrations. The tie count is a function of the ATTACKER COUNT alone — not of
k, not of fleet size, not of penetration except through attacker count.

### H.71.4 What this invalidates

**Every Krum validity figure this project has recorded is dominated by a harness
artefact.** The 62.7% at fleet 10 is not "Krum works 62.7% of the time" — it is
"two attackers both abstained in 36% of rounds, and those rounds tied". The
remaining 6.1%/0%/0% cells are not Byzantine-robustness failures either; they
are cells with enough attackers that at least two abstain almost every round.

This SUPERSEDES the H.51 explanation, which attributed ties to replay-buffer
convergence under broadcast. That mechanism may still operate, but it cannot be
what these numbers measure — the abstention model accounts for them on its own,
and H.51's own evidence varied attack-class count while holding attacker count
fixed, so the two experiments were not measuring the same thing.

**True Byzantine robustness is UNDERSTATED, not overstated.** Rounds rejected
for an identical-abstainer tie are rounds where Krum was never given a
discriminable problem.

### H.71.5 The fix, proposed not implemented

An abstaining attacker should look like a BENIGN client, not like a clone. Three
options:

1. **Train on local data when not poisoning.** The most faithful — a stealthy
   attacker blending in would submit a genuine update, not a no-op. It also
   removes the artefact entirely. Requires the attacker to maintain a real
   replay buffer, which it currently does not.
2. **Add per-client noise to the no-op.** Cheap and removes the exact tie, but
   fabricates a difference that means nothing.
3. **Collapse identical updates server-side before scoring**, counting them as
   one client and reporting the collapse. Honest, and arguably what a real
   deployment should do, but changes Krum's client count mid-round.

**Option 1 is the right one** and is the only one that makes the attacker's
"stealth" behaviour actually stealthy. Until it lands, no Krum validity figure
from this project should be quoted as a Byzantine-robustness result.

---

## H.72 — the D diagnostic would have produced a WRONG conclusion

Before running the H.71.5 experiment (`FL_POISON_ROUND_PROBABILITY=1.0` to
remove the abstention artefact), the setting was checked rather than assumed.

**It was absent from `docker-compose.yml` entirely.** Compose only injects
variables it DECLARES; an undeclared name is used for `${...}` interpolation and
nothing else. Proven:

    exported FL_POISON_ROUND_PROBABILITY=1.0  ->  <<DISCARDED>>

The container would have fallen back to `attacker.py`'s 0.4 default, reproduced
the same tie rate, and the result would have been read as REFUTING the H.71
diagnosis. **A wrong conclusion, not merely a wasted hour** — and the more
expensive kind of failure, because it would have sent the next several hours in
the wrong direction.

The other three FL_POISON settings were compose LITERALS and equally
un-overridable (the H.58 trap), and all three were ALSO baked into
`attacker/Dockerfile` (the H.20/H.43 trap).

**Tenth instance of the same failure**, and the second time in this session that
checking before running was worth more than the run itself.

### H.72.1 Fix

All four are passthroughs, and the baked ENVs are gone:

    FL_POISON_ENABLED:            "${FL_POISON_ENABLED:-true}"
    FL_POISON_DELAY_S:            "${FL_POISON_DELAY_S:-30}"
    FL_POISON_N_FAKE:             "${FL_POISON_N_FAKE:-300}"
    FL_POISON_ROUND_PROBABILITY:  "${FL_POISON_ROUND_PROBABILITY:-0.4}"

`test_phase31` now asserts, for each of seven settings, both that it is
DECLARED in compose (absence is this bug) and that it is not a literal (H.58),
and that no Dockerfile bakes it. **50/50.** The first run of the amended test
FAILED on the baked ENVs, which is how the incomplete removal was caught.

### H.72.2 The gap is far wider than four variables

A survey of every `os.environ.get` in runtime code against what compose declares
per service:

| service | env vars read | declared in compose | NOT overridable |
|---|---|---|---|
| vehicle | 28 | 14 | **15** |
| attacker | 26 | 14 | **13** |
| fl_server | 37 | 15 | **23** |

Some are correct — `VEHICLE_ID` is derived by the entrypoint from Redis (H.43),
and `OMP_NUM_THREADS` is set by `cpu_budget.sh`. But most are genuine tunables
that cannot be set from the command line: `BLACKLIST_MIN_DETECTIONS`,
`DT_SENDER_CLIP_MAX`, `REPLAY_SPLIT`, `KRUM_TIE_REL_EPS`, `FL_LEARNING_RATE`,
`BELOW_FLOOR_BACKOFF_S`, `TORCH_MAX_THREADS`, every `IDS_*` diagnostic switch.

**This is FINDINGS 14.4 (config centralisation, option C), and it now has a
measured scope: 51 settings across three services.** The drift test that item
proposes is exactly what would have caught H.72 — and H.58, H.51, H.49 and
H.43 before it.

---

## H.73 — the D diagnostic RAN, and H.71.3 is confirmed. First real Byzantine-robustness result.

`sweep_rund/` — 10v 0.25p `constrained`, highway_7, 600 s, identical to the
H.70 cell in every respect except `FL_POISON_ROUND_PROBABILITY`, which the H.72
compose fix made settable. Confirmed in the log rather than assumed:

    attacker: [attacker_01] ... fl_poison=True poison_prob=1.00

### H.73.1 The abstention artefact accounted for 33.2 of the 37.3 points

| 10v 0.25p | poison_prob | rounds | VALID | tied | validity | tie rate |
|---|---|---|---|---|---|---|
| H.70 (run 1) | 0.40 | 919 | 576 | 343 | 62.7% | 37.3% |
| H.73 (run 2) | **1.00** | 679 | **651** | 28 | **95.9%** | **4.1%** |

H.71.3 predicted the tie rate as P(at least 2 of the `f` attackers abstain).
At `poison_prob=1.00` no attacker ever abstains, so it predicts **0%**.
Measured **4.1%** — the model carries 33.2 of the 37.3 observed points.
**H.71.3 is confirmed, and the H.71.4 invalidation of every prior Krum figure
stands.**

**The residual 4.1% is the genuine H.51 mechanism, not a remnant of the
artefact.** All 28 ties are groups of exactly two, at equal NON-zero scores
between two BENIGN clients (0.1570/0.1570, 0.2846/0.2846, 0.0747/0.0747), i.e.
two vehicles whose replay buffers converged under Redis broadcast and produced
the same update. H.51 was never wrong; it was buried under an artefact an order
of magnitude larger. **H.51's mechanism is real and its magnitude is 4.1% at
two attackers, not the 37.3% it was credited with.**

### H.73.2 The result the FL half of the write-up was missing

Over all 679 scored rounds (1,358 poisoner scores, 5,432 benign):

    poisoner Krum score   161.62 - 162.92
    benign   Krum score     0.039 -   6.011
    worst-case separation          26.9x  (the populations never overlap)
    poisoner selected        0 / 679

**Krum selected a benign client in every round it decided, and the two
populations are separated by at least 26.9x in the worst round of 679.** This
is the first Byzantine-robustness measurement in the project that is not
dominated by a harness artefact, and the first from a fleet large enough for
`k = n-f-2 = 6` to be meaningful (H.29: every fleet-4 run had k=1).

Quote it with its configuration: fleet 10, 20% penetration, 4 attack classes,
label-flip poisoning every round, highway_7, cpus 1.0.

### H.73.3 Detection is unchanged, which is the control

| | verdicts | FP | precision | exact | unknown | discards |
|---|---|---|---|---|---|---|
| run 1 (p=0.4) | 7,188 | 0 | 1.0000 | 0.9655 | 0.0345 | 0 |
| run 2 (p=1.0) | 7,115 | 2 | 0.9997 | 0.9674 | 0.0325 | 0 |

Within noise on every column, as it must be — `FL_POISON_ROUND_PROBABILITY`
touches the FL path only. The receive path is identical (busy 0.02, stage2
3.1-3.2 ms, 8.8 msg/s, 0 discards) and crypto is 8/8 symmetric in both.

**The FP count is 0 then 2, so "zero false positives" is not a reproducible
claim at this cell.** Report the range: **0-2 FP per 600 s across 8 receivers,
i.e. 0-0.025 FP/vehicle-minute** under this configuration. This does not
reopen L10 — it is the aggregate-with-configuration reporting L10's closure
already requires.

### H.73.4 `zeroSpeedReport` — H.70.4 called it a sampling artefact. It is, and here is the mechanism.

The 0.25p cell reproduced almost exactly across the two runs — 16.9% / 1% exact
and 18.7% / 0% exact — so it is not run-to-run noise. The cause is in the
source traces, and it is visible in the log:

    10v 0.25p run 1:  picked 'veh_25108' (14 real messages)
                      picked 'veh_24649' (14 real messages)
    10v 0.25p run 2:  same two senders, 14 and 14

    10v 0.75p:        41, 14, 22, 17, 73, 31, 41, 14
    20v 0.75p:        17, 14, 34, 80, 73, 60, 47, 31, 41, 14, 14, 22, 47, 41, 50

**`WINDOW_SIZE` is 15. A 14-message trace can never fill a Stage 2 window**, and
since H.55 a cursor rewind is a trajectory-session boundary that resets the
window rather than wrapping through it. Stage 2 is therefore structurally unable
to name anything from those two senders, which is the 0-1% exact naming exactly.
Where an attacker happens to draw a 31-80-message sender, naming recovers to
87-95%.

**Detection rate tracks the same thing**: 16.9-18.7% at 0.25p (two 14-message
senders) against 80.2% at 10v 0.75p and 84.5% at 20v 0.50p, where the draw
includes long traces.

So the H.70.4/H.71.1 wording — "the spread tracks campaign count" — is right
about the correlation and wrong about the cause. **Campaign count is a proxy:
more attackers means more draws from the 98-sender pool, hence a better chance
of drawing a nameable trace. The controlling variable is TRACE LENGTH.**

### H.73.5 The guard that should have caught this is computed on the wrong number

`common/replay_source.py`:

    PREFERRED_MIN_MESSAGES = WINDOW_SIZE      # 15
    ...
    eligible = sorted(sid for sid, n in counts.items()
                      if n >= PREFERRED_MIN_MESSAGES)

`counts` is built in **pass 1, on the raw `sender_id` column, before dedup**.
Pass 2 then does:

    # The raw table has ~2 rows per real message (one per receiving vehicle)
    df = df.drop_duplicates(subset=["messageID"])

**The filter is applied to a count inflated by roughly the number of receiving
vehicles, and the resulting trace is measured after dedup.** A sender with 28
raw rows passes a threshold of 15 and delivers 14 messages — which is precisely
what happened, twice, in both runs.

Two consequences:

1. The threshold does not do what its name and its own log message say
   (`has >={PREFERRED_MIN_MESSAGES} messages (a full Stage 2 window)`).
2. The `else` branch that WARNS about short traces — *"this container will
   report subtype 'unknown' because Stage 2 can never fill its window"* — is
   dead in this case, because `eligible` is non-empty. The one diagnostic
   written for exactly this failure never fires. **Same shape as H.55: the
   evidence existed and nothing surfaced it.**

**Eleventh instance of "the check is in one place and reads the wrong thing".**

### H.73.6 Fix options — NOT implemented, awaiting a decision

- **A. Filter on deduplicated counts.** Count distinct `messageID` per sender in
  pass 1 instead of rows. Correct, and makes the threshold mean what it says.
  Cost: pass 1 must scan `sender_id` + `messageID`, roughly double the scanned
  bytes on a ~15 GB dataset, on every container start.
- **B. Verify after pass 2 and re-pick.** Keep pass 1 cheap; after dedup, if
  `len(df) < WINDOW_SIZE`, drop that sender from `eligible` and take the next.
  Costs one extra pass-2 scan only in the rare failing case, and it is the only
  option that guarantees the delivered trace is nameable.
- **C. Leave the filter, fix the reporting.** Log the post-dedup length and warn
  when it is under `WINDOW_SIZE`. Cheapest; does not fix the measurement, only
  stops it being silent.
- **D. Do nothing and exclude the affected cells.** Defensible only if the
  0.25p `zeroSpeedReport` figures are dropped rather than quoted.

**B is the recommendation.** It is the only one that fixes the measurement at
negligible cost, and it preserves the existing pass-1/pass-2 memory behaviour
that H.-era work tuned deliberately (919 MB -> 370 MB RSS).

Whichever is chosen, **every `zeroSpeedReport` figure from a cell whose draw
included a sub-15-message trace is a harness measurement, not a model result,
and must be re-run before it is quoted.** `randomPositionOffset`, `dosAttack`
and `reversedHeading` are unaffected — their draws were long in every cell.

### H.73.7 One more reporting defect, minor

Blacklist subtype reads `0.0000 correct / 1.0000 'unknown'` in every cell of
every sweep. This is not a naming failure. The H.47 gate fires at 3 detections
within 10 s, which is reached around the third message from a sender — long
before the 15-message Stage 2 window fills — so `CONFIRMED MALICIOUS` is
structurally always `class='unknown'`:

    CONFIRMED MALICIOUS (confident): sender='attacker_05' class='unknown' conf=1.000

The analyser's blacklist-subtype column is therefore uninformative by
construction and should not be reported. Blacklist PRECISION is the meaningful
column and it is **1.0000 in all six sweep cells** (16/25/16/75/100/76
escalations, zero on a benign sender) — against the pre-gate 0.118-0.212 and
the post-gate 0.40-0.55 recorded in FINDINGS 6.9.

### H.73.8 The defect measured against the dataset. It is worse than H.73.5 said, in two ways.

H.73.5 diagnosed the guard from the code. It has now been measured directly
against `dataset/flat/highway_7/Test`, reproducing `load_sender_sequence`'s
pass-1 filter and pass-2 dedup exactly. Read-only scan, nothing in the project
was changed.

**Correction 1 — the inflation is not "~2x". It is up to 71x, and it makes the
guard a no-op.**

The comment in `replay_source.py` says the raw table has "~2 rows per real
message (one per receiving vehicle)". In highway_7 a broadcast is received by
far more than two vehicles:

    zeroSpeedReport, the sender attacker_01 draws:
        veh_24649   raw rows 1,001   ->   14 real messages   (71x)
    randomPositionOffset, the sender attacker_07 draws:
        veh_26482   raw rows   211   ->    3 real messages   (70x)

A threshold of 15 applied to a count inflated 70x does not exclude anything.
**A sender with 3 real messages passes a filter whose stated purpose is to
guarantee 15.** Per-class, of the senders the filter declares eligible:

| subset | eligible | deliver < 15 | share | shortest | median | longest |
|---|---|---|---|---|---|---|
| zeroSpeedReport | 98 | 8 | 8.2% | 2 | 41 | 100 |
| reversedHeading | 99 | 7 | 7.1% | 4 | 41 | 107 |
| randomPositionOffset | 98 | 6 | 6.1% | 3 | 42 | 307 |
| dosAttack | 100 | 4 | 4.0% | 2 | 149 | 1,228 |

So this is **not a `zeroSpeedReport` problem.** It is a 4-8% hole in every
attack subset, and the shortest traces in the pool are 2 and 3 messages.

**Correction 2 — the draw is DETERMINISTIC, so this is not bad luck that
happened to repeat.**

`_stable_index` is `int(digits) % n`: `attacker_01` always takes index 1 of the
sorted eligible list, `attacker_02` index 2, and so on. Mapping the first
fifteen attacker ids onto the two worst classes:

    zeroSpeedReport (98 eligible)
        a01 veh_24649  dedup  14   <-- unnameable
        a02 veh_25108  dedup  14   <-- unnameable
        a03 veh_25305  dedup  22
        ...
        a12 veh_27818  dedup  14   <-- unnameable

    randomPositionOffset (98 eligible)
        a07 veh_26482  dedup   3   <-- unnameable
        (all other ids 01-15 draw 39-306)

**Every 2-attacker run at this cell will reproduce 0% `zeroSpeedReport` naming,
forever.** The two runs in H.73.1 agreeing at 1% and 0% was not a coincidence
surviving a re-roll; there is no roll. This upgrades H.70.4 and H.73.4 from
"sampling artefact, needs more campaigns" to **a fixed, enumerable hole at low
penetration** — more campaigns do not help, they only add attacker ids whose
index happens to land on a longer trace.

It also means the affected cells can be listed exactly rather than guessed:
any cell whose attacker set includes a01, a02 or a12 has a dead
`zeroSpeedReport` campaign, and any cell including a07 has a dead
`randomPositionOffset` campaign. That covers every cell run so far.

**What this does not touch.** `dosAttack` draws 21-885 messages for a01-a15 and
`reversedHeading` draws 23-91, so neither has a dead campaign at any attacker
count used in the sweeps. Their figures stand.

**Effect on the option set in H.73.6.** Option A (filter on deduplicated counts)
is now clearly correct rather than merely tidier — the present filter excludes
nothing at all. Option D (do nothing, exclude the affected cells) becomes
cheaper than it looked, because the affected draws are deterministic and now
enumerated. **The recommendation stays B**: verify after pass 2 and re-pick,
which is the only option that both fixes the measurement and keeps pass 1 at
one column.

---

## H.74 — the trace-length fix, IMPLEMENTED. Option A, not B, and the cost argument inverted.

`common/replay_source.py` + `tests/test_phase34_replay_trace_length.py`.

### H.74.1 Two prior recommendations of mine were wrong, and measurement is what corrected them

**H.73.6/H.73.8 recommended option B on cost.** The premise was that option A
doubles pass-1 work on every container start. Measured, and it is the reverse —
**A implemented in Arrow is faster and lighter than the code being replaced**,
because the existing pass 1 is a per-batch Python loop doing `to_pylist()` into
a `Counter`:

| scenario | rows | pass 1 BEFORE | pass 1 AFTER (option A) |
|---|---|---|---|
| highway_7 baseline | 3,011,370 | 7.60 s / +211 MB | **0.58 s / +56 MB** |
| urban_7 baseline | 4,653,931 | 12.42 s / +285 MB | **5.37 s / +283 MB** |

Same memory on the worst case, 2.3x faster there, 13x faster on the default
scenario. Two other implementations were measured and rejected: Python sets over
both columns (10.18 s warm, **61.69 s cold** — the file cache dominates, so all
of these are warm-cache figures), and a streaming per-batch dedup (5.15 s but
**+382 MB** on urban_7, worse than plain `to_table`, because urban_7's duplicate
rows mostly span batch boundaries and per-batch dedup therefore removes almost
nothing).

**The "A with forward probing" refinement was also wrong, and the test caught
it.** The idea was to index the FULL sender list and probe forward to the first
long-enough sender, so that only broken draws move and every sound figure stays
comparable. It produces COLLISIONS: when two adjacent slots are both short, two
containers probe onto the same sender. Measured on the real dataset —
`attacker_01` and `attacker_02` both landed on `veh_25305`. Two identities
broadcasting one trajectory is a worse defect than the one being fixed.

Shipped instead: index into the FILTERED list, which is plain option A. That
preserves `_stable_index`'s guarantee that distinct numeric ids draw distinct
senders, at the cost of moving every draw. **Runs before H.74 are not
sender-for-sender comparable with runs after it.**

### H.74.2 The defect, stated in its final form

Pass 1 filtered on the PRE-dedup row count; pass 2 delivers the POST-dedup
trace. The flat table carries one row per RECEIVING vehicle, so the inflation
factor is the number of vehicles in range — a property of the MAP, not a
constant:

| scenario | rows | distinct messages | inflation | senders below a full window |
|---|---|---|---|---|
| highway_7 | 3,011,370 | 43,391 | **69.4x** | 33 (6.6%) |
| urban_7 | 4,653,931 | 86,813 | 53.6x | 33 (5.5%) |
| urban_2 | 406,801 | 113,779 | 3.6x | 35 (3.4%) |
| highway_2 | 44,259 | 18,892 | **2.3x** | 69 (14.5%) |

A threshold of 15 on rows therefore meant "at least 6.5 real messages" on
highway_2 and "at least 0.2" on highway_7. **The guard's strictness varied by a
factor of 30 with the scenario**, and on the two dense maps it excluded nothing.
No tuning of the constant fixes that; only counting the right thing does.

### H.74.3 The change

Three edits, all inside `load_sender_sequence`, no caller touched, signature and
return type unchanged.

1. **Pass 1 counts distinct `messageID`**, as one Arrow hash aggregate:

       _t = dset.to_table(columns=["sender_id", "messageID"], filter=filt)
       _g = _t.group_by("sender_id").aggregate([("messageID", "count_distinct")])
       counts = dict(zip(_g.column("sender_id").to_pylist(),
                         _g.column("messageID_count_distinct").to_pylist()))

   `PREFERRED_MIN_MESSAGES = WINDOW_SIZE` now means what its name says.

2. **Selection indexes the filtered list** (see H.74.1 for why not a probe).

3. **The `HARD_MIN_MESSAGES` fallback and its warning become reachable.** Under
   the row count `eligible` was never empty, so that branch — and the message
   *"this container will report subtype 'unknown' because Stage 2 can never fill
   its window"* — was **dead code in every run this project has ever done.** The
   one diagnostic written for exactly this failure had never fired.

Also added: a post-condition warning when pass 1's count disagrees with pass 2's
delivered length. Under the old code those two numbers were unrelated by
construction and nothing noticed; now they must match, and a mismatch means the
two filters have drifted apart.

Also corrected: the `_SCAN_BATCH` comment, which described itself as the pass-1
batch size (pass 1 no longer batches), and the pass-2 comment, which justified
its own batching by reference to pass 1 doing the same.

### H.74.4 Verification

`tests/test_phase34_replay_trace_length.py`, **39 checks**, seven blocks. Blocks
1-6 run on a synthetic parquet fixture and need no dataset; block 7 runs against
the real one and skips cleanly without it.

| block | asserts |
|---|---|
| [1] | a 200-row / 10-message sender is never selected; delivered length is the deduplicated count |
| [2] | across a 30-sender fixture with 10 short senders, none of 40 ids draws a sub-window trace |
| [3] | two ids whose slots are both short do not collide — **this is the check that caught the forward probe** |
| [4] | the HARD_MIN fallback returns a trace AND emits the warning |
| [5] | `ValueError` still raises for one-shot Sybil-shaped phantoms |
| [6] | bug injection — the old row-count rule admits the short sender and picks it for `vehicle_01` |
| [7] | real dataset: 4 scenarios + 4 attack subsets, ids 1-20, shortest draw >= WINDOW_SIZE, 20 ids -> 20 distinct senders, and one end-to-end load per subset matching its pass-1 count |

Block 7 originally called `load_sender_sequence` 20 times per subset and pushed
the suite past ten minutes. It now runs pass 1 once per subset, evaluates the
selection rule against it, and does a single end-to-end load per subset to
confirm the rule is the one the function applies. 41 s.

**The five draws that were broken, before and after:**

    attacker_01  zeroSpeedReport        veh_24649  14  ->  veh_25305   22
    attacker_02  zeroSpeedReport        veh_25108  14  ->  veh_25625   41
    attacker_12  zeroSpeedReport        veh_27818  14  ->  veh_27912   47
    attacker_07  randomPositionOffset   veh_26482   3  ->  veh_26856  306
    vehicle_19   benign baseline        veh_24892   7  ->  veh_24941   33

`vehicle_19` was never exercised — no cell ran more than 15 benign vehicles — so
the benign side was clean by the luck of the index range, not by any guarantee.
A 1-message benign trace exists in the pool, and under H.55 that is a
session-boundary reset on every single message.

### H.74.5 Suite

**870 checks across 31 files, 0 failures**, with `REPLAY_DATASET_ROOT` set.

One pre-existing issue noted and NOT changed (out of scope):
`test_phase10_feature_parity.py` resolves the dataset as
`PROJECT_ROOT/dataset/flat` and does not honour `REPLAY_DATASET_ROOT`, so it
skips on this checkout, where the dataset sits beside `project/` rather than
inside it. `test_phase34` handles the same layout with an explicitly test-only
sibling candidate.

### H.74.6 What must be re-run

Every `zeroSpeedReport` and `randomPositionOffset` figure in FINDINGS 18.4 was
measured with at least one dead campaign and is superseded. `dosAttack` and
`reversedHeading` had no dead campaign at any attacker count used, but their
senders move too under H.74, so they are no longer sender-for-sender identical
either — they should be treated as a fresh measurement rather than a
continuation.

This makes the case for re-running the sweep stronger than it was, since the FL
axis at 0.50/0.75 penetration already needs re-measuring at
`FL_POISON_ROUND_PROBABILITY=1.0` (FINDINGS 18.9). Both reasons point at the
same set of runs.

**Eleventh instance of "the check is in one place and reads the wrong thing"**,
and the second time in two findings that the thing which caught my error was a
measurement rather than a re-read of the code.

---

## H.75 — the fix package: threshold, stealth axis, duplicate collapse, one config surface

Eight items, implemented together on 2026-08-14 so that a single sweep re-run
validates all of them. Numbered H.75.1-H.75.9 and cross-referenced from
`FIX_PACKAGE_H75.md`, which holds the analysis these decisions came from.

### H.75.1 Background FALCON keygen — the marker was stale, not the work

Covered in place at the H.8 section above. Summary: the `run_in_executor`
keygen offload AND the signing offload that note proposed were both already
shipped (`network_controller.py:520`, `vehicle.py:280`), the identity keypair
is process-cached so keygen is a boot cost rather than per-epoch, and
pre-generating a spare keypair was already rejected in code on a measured
**2.6-4.0% duty cycle on S32G3**.

**Answer to "do we need it under an S32G-class constraint": no.** The status
line had read "NOT IMPLEMENTED, awaiting decision" for nine days after the work
landed. Found by audit, not by anything failing.

### H.75.2 The combined confusion matrix arrived, and the family collapse computes

`model/combined_pipeline_metrics_*_Test.json` — 16 labels, a 16x16 confusion
matrix, n = 686,900, `stage1_threshold_used` 0.9681. It unblocks the five-family
collapse, which had read "NOT COMPUTED" since H.37:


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

Macro F1 rises **0.7782 -> 0.8485 (+7.0 pp)** under the collapse, because naming
errors inside a family stop counting. `ReplayTiming` at 0.5418 is the weak
family and it is `timeDelayAttack`'s F1 0.000 dragging `dataReplay` down. Recall
is the limiter in every falsification family; precision is 0.86-0.99 throughout.

**The standing caveat travels with these numbers: this grouping is OURS**,
derived from what each attack falsifies. It is not FL-TP's Table II and must
never be presented as an FL-TP comparison (H.37).

Two defects fixed alongside. The file arrived as `.JSON` (uppercase) — Windows
matches that against a `*.json` glob and **Linux does not**, so on the sweep
machine and inside every container it would have been invisible; renamed. And
`benchmark_ids.py` loaded it only from an explicit `--combined-metrics`, so
anyone omitting the flag silently got "NOT COMPUTED" with no way to tell that
from a missing file; it now auto-discovers, case-insensitively.

### H.75.3 The Stage 1 operating point now has a mechanism

**The defect.** `ids_inference.py` read `calibrated_threshold` straight from the
shipped artifact. This checkout carries **0.9681**; every sweep log ever
captured says **0.9950**. No code path, env var or test produced one from the
other — the operating point existed ONLY as a hand edit to a shipped artifact on
the run machine. H.41.4 documents the convention ("0.9681 ships, recalibrated
runs are done at 0.995"), so it was known; what was missing was any mechanism.
**A rebuild from this checkout silently detects at a different threshold**, and
that would have landed in the middle of the H.74 sweep re-run and presented as a
regression caused by the replay fix.

**The fix — option 1 of four costed in `FIX_PACKAGE_H75.md` section 6.2.**
`IDS_STAGE1_THRESHOLD` is the operating point; empty or unset means "use the
artifact", so default behaviour is byte-identical to before, and the artifact is
never written. Rejected alternatives, with the reason each lost:

| option | why not |
|---|---|
| bake 0.995 into the artifact | destroys the calibrated-vs-operating distinction that H.41.4 and FINDINGS 3.3 depend on, and leaves `our_offline_results.py` (0.9681) disagreeing with the artifact |
| preflight assertion only | guards the manual step instead of removing it; the step still has to be performed on every machine |
| two artifacts selected by name | a new convention, and a doubled artifact, for one float |

The log line keeps its exact prefix — `Stage 1 calibrated threshold: %.4f` —
because `threshold_analysis.py`'s `RE_THRESH` matches it and every captured log
carries it. The source is appended in brackets, never substituted.

### H.75.4 Poison STRENGTH replaces poison PROBABILITY as the stealth axis

**Why the old design had to go.** The Bernoulli skip branch returned
`list(parameters)` — the global model, unchanged. Every abstaining attacker in a
round was byte-identical to every other, at pairwise distance exactly 0, so
their Krum scores tied and the round was refused. It escaped the vacuous gate
because it reported `num_examples=50`. H.71.3's binomial model on attacker count
alone predicted every sweep cell within 2 pp, and run D confirmed it (62.7% ->
95.9%). **It was also not a model of stealth at all:** a stealthy attacker
submits a plausible update; that one submitted nothing.

**Why not simply make abstention faithful.** Measured what an honest client
actually trains on (`vehicle/vehicle.py:553-565`): windows Stage 1 flagged AND
Stage 2 named, labelled by Stage 2's own prediction, gated by a confidence
threshold and a per-class cap. There is no ground truth at runtime — the labels
are pseudo-labels from the model itself. So imitating an honest client requires
the attacker to run the whole receive path (Stage 1, Stage 2, buffer). That is
option A: ~1.5-2 days, and it should extract `common/receive_path.py` rather
than duplicate 150 lines, and it gives every attacker an IDS workload.
**HELD, not taken.** Training on gaussian noise with unflipped labels was also
considered and rejected — it moves the model in a meaningless direction, so if
Krum ever selected such an update the global model would degrade for a reason
unrelated to the experiment.

**The shipped design.**

    w_out = w_global + strength * (w_poisoned - w_global)

- `strength = 1.0` is an exact identity on the poisoned weights (guarded by
  `if s != 1.0`), so every pre-H.75 result reproduces bit for bit.
- `strength = 0` is **refused at construction**, not clamped — it reproduces the
  degenerate no-op, and silently clamping would hide an operator's intent.
- Scaling applies to the trained delta AND the gaussian noise. The axis is "a
  weaker attack"; scaling only the trained part would leave a noise floor that
  never shrinks and would flatten the low end of the curve.
- The per-attacker RNG (`seed=vehicle_id+42`) is upstream, so two attackers
  never produce the same vector at any strength > 0. **The tie is removed by
  construction, not by luck.**
- Metrics gained `poison_strength` and `poison_noise_l2`, and
  `poison_perturbation` now reports the delta ACTUALLY SENT — the unscaled
  figure would make every strength look identical in the logs.

**Why magnitude is the better experiment.** "Does Krum catch an attacker that
poisons 40% of the time?" is a question about a coin flip. "At what magnitude
does Krum stop separating the poisoner?" is a question about the DEFENCE, it is
how Byzantine robustness is measured in the literature, and the 26.9x separation
already recorded is the first point on that curve.

**Prediction, so the sweep can be targeted.** `krum.py:98` uses UNSQUARED L2
(`np.linalg.norm`) summed over the k nearest neighbours, so a poisoner's score
scales approximately LINEARLY in strength. Verified numerically: the sent-delta
L2 is exactly proportional to strength — 1.0 / 0.5 / 0.1 / 0.037 / 0.01 give
ratios 1.0000 / 0.5000 / 0.1000 / 0.0370 / 0.0100. At strength 1.0 the poisoner
scores 161.6-162.9 against a benign maximum of 6.011, so **parity is predicted
near 6.011/162 = 0.037** and the interesting range is 0.01-0.10. A five-point
sweep (1.0, 0.3, 0.1, 0.037, 0.01) brackets it. If the measured crossover is far
from 0.037 that is itself informative — it would mean the benign spread grows as
the poison shrinks, i.e. the poisoner is pulling the benign cluster.

**A REAL BUG IN THE FIRST CUT, caught by measurement rather than review.**
`_state_dict_to_ndarrays` returns `tensor.numpy()` — a numpy VIEW sharing
memory with the live parameter, not a copy. The pre-training snapshot therefore
TRACKED THE MODEL THROUGH TRAINING, so by the interpolation step
`global_weights` held the POST-training weights: only the gaussian noise was
scaled and **the trained delta stayed at full magnitude at every strength.**
The attack did not weaken at all.

It was invisible to inspection and obvious in numbers. Expected sent-delta L2
at s = 1.0 / 0.1 / 0.01 is 73.4 / 7.34 / 0.73; measured was 73.4 / 7.76 / 2.60,
and `poison_perturbation` came out exactly equal to the noise norm at every
strength, which is the signature. One `.copy()` fixes it, and after the fix the
ratios are 1.0000 / 0.5000 / 0.1000 / 0.0370 / 0.0100 — exact.
`tests/test_phase36_poison_strength.py` (18 checks) asserts the linearity and
asserts the signature directly, so the view cannot come back.

**`FL_POISON_ROUND_PROBABILITY` is RETIRED, and fails loudly.** The attacker
raises `SystemExit` naming `FL_POISON_STRENGTH` if it is set to anything but
1.0, and `run_penetration_sweep.sh` aborts on the same condition before any
container starts. It is deliberately **kept declared in compose**: if it were
deleted, an operator's old `=0.4` would be silently discarded by compose (the
H.72 trap) and the run would quietly proceed at strength 1.0.

### H.75.5 Krum collapses byte-identical updates before scoring

Single-Krum picks the client in the tightest cluster. `m` clients submitting the
same vector sit at pairwise distance 0 and form the tightest cluster obtainable,
so **they win by construction — the aggregator lets one update vote m times.**
That is a genuine weakness and the FL analogue of a Sybil attack: colluding
clients can exploit it deliberately by agreeing on one vector. It also fired
accidentally throughout this project, via the H.75.4 no-op.

Implemented in `aggregate_fit` **after** the empty-buffer filter and **before**
`n` is taken, so the degenerate gate and `k = n-f-2` both see the collapsed
count. Grouping is **exact bytes** — blake2b over each array with dtype and
shape folded in — never a distance threshold, because two clients that genuinely
trained and landed close together are different clients and must both vote.
Verified: near-duplicates at 1e-7 are preserved, arrays sharing bytes but not
shape do not collide, and an all-identical round collapses to one.

Reported, not silent: a WARNING naming the groups, plus `n_dup_collapsed` and
`dup_groups` in both `_krum_history` entries. `KRUM_COLLAPSE_DUPLICATES=0`
reproduces a pre-H.75 run exactly.

### H.75.6 One config surface — `.env`, a registry, and a drift test

**Scope, measured:** 51 settings read by runtime code but not declared in
compose (vehicle 15, attacker 13, fl_server 23), plus 20 tunables baked into
Dockerfiles.

- **`.env`** — the single file an operator edits. Compose reads it
  automatically. `.env.example` ships alongside it.
- **`common/runtime_config.py`** — the registry: 89 settings with type,
  default, owning services and reasoning. Deliberately NOT a wrapper that every
  call site must route through; rewriting 56 settings across 15 modules in one
  change would put 870 passing checks at risk to fix a class of bug that a test
  can catch instead. Call sites keep their own `os.environ.get(NAME, DEFAULT)`
  and the test asserts the three copies are equal. Three copies that cannot
  diverge are safe; the failure was always divergence, never multiplicity.
- **`docker-compose.yml`** — 20 literals converted to `${VAR:-default}`
  passthroughs, 31 previously-undeclared settings added.
- **All three Dockerfiles** — every baked tunable removed (7 + 6 + 7). `ROLE`
  and `PYTHONUNBUFFERED` stay: one selects the entrypoint branch, the other is a
  Python runtime flag, and neither is configuration.
- **`tests/test_phase35_runtime_config.py`** — 16 checks.

**THE INVERTED ASSERTION, and it is the most important line in the package.**
`OMP_NUM_THREADS` must be **absent** from compose. `cpu_budget.sh:80` returns
early when it is already set, so declaring it silently reverts the entire H.69
thread cap — a 2,300x Stage 2 latency regression. The test asserts its absence,
asserts the shell guard it depends on still exists, and asserts it is registered
as excluded. `VEHICLE_ID`, `REPLAY_DATASET_ROOT` and `FL_CHECKPOINT_FILENAME`
are excluded for their own recorded reasons.

**The test found two live defects on its first run**, which is the point of it:

1. **20 baked Dockerfile ENVs** — the H.20/H.43 trap, still present. Removed.
2. **`REPLAY_SCENARIO` code default was `"all"` while compose said
   `"highway_7"`.** H.57's change of default lived ONLY in compose, so any run
   outside compose — a test, a benchmark, a direct `docker run` — silently
   spread the fleet across four maps 2-3 km apart, the exact configuration H.57
   removed. This is why CLAUDE.md documented both values in different sections.
   The code default is now `highway_7`.

One divergence is DECLARED rather than removed: `ATTACKER_INTERVAL_S` is 1.0 at
the call site and 0.1 in compose, deliberately — a flood needs a faster fallback
than a benign vehicle. The registry carries a `compose_default` field for
exactly this, so the test can tell intent from drift. Without it, a real
divergence could hide behind a known one.

### H.75.7 The sweep records what it ran with

`meta.json` recorded nine configuration fields and **not** the two that most
change the numbers. Consequence: `sweep_rund/` (95.9% Krum validity) is
indistinguishable from the original 10v 0.25p cell (62.7%) by its own provenance
record — the same nine fields in both.

Added under `sweep_schema: 2`: `stage1_threshold`, `fl_poison_strength`,
`fl_poison_round_probability`, `krum_collapse_duplicates`, `replay_split`,
`torch_max_threads`, `blacklist_min_detections`, `blacklist_window_s`,
`dt_sender_clip_max`, `image_created`. The same values print on the sweep
banner, so a run states its own configuration in the first ten lines of its log.
`analyse_sweep.py` prints them, warns when poisoning is scaled down or the
collapse is off, and **reports a pre-schema-2 meta as old rather than silently
defaulting** — verified against `sweep_rund/`, which correctly reports
`sweep_schema=1`.

### H.75.8 The blacklist tier, swept offline — and every false positive is a singleton

`threshold_analysis.py` sweeps the VERDICT tier only; it has zero references to
`CONFIRMED MALICIOUS`. And the blacklist tier is not a threshold on a
probability — since H.47 it is a temporal gate, so it has three parameters, not
one. `benchmark/blacklist_grid.py` replays that gate over logs already captured;
no new runs were needed.

**Validated before use:** at the shipped settings (0.995, 3 detections, 10 s)
the replay reproduces run D exactly — 16 events, 16 TP, 0 FP, matching what
`analyse_sweep.py` reports from the live run.

**Result over all seven cells, 162,531 verdicts:**

| threshold | min_det | TP | FP | precision |
|---|---|---|---|---|
| 0.9681-0.995 | **1** | 323 | **9** | 0.9729 |
| 0.9681-0.9995 | 2, 3, 5 | 323 | **0** | **1.0000** |
| 0.999 | 1 | 323 | 2 | 0.9938 |
| 0.9995 | 1 | 323 | 0 | 1.0000 |

**Window length is irrelevant across 5, 10, 20 and 30 seconds** — identical
counts at every min_det. And **the true-positive count is 323 at every one of
the 80 grid points**, so the gate costs nothing at any setting.

**The finding: every false positive in the entire campaign was a SINGLETON.**
No benign sender ever produced a second verdict within 30 seconds of a first.
The 9 FPs are exactly the 9 recorded in FINDINGS 18.3 (7 in 20v 0.25p, 2 in run
D). Therefore:

- The H.47 gate's entire value is the step from 1 detection to 2. **The third
  detection buys nothing measurable** — it is margin, not requirement.
- Raising the Stage 1 threshold does almost nothing for this tier: 0.9681
  through 0.995 are identical, and only 0.9995 removes the FPs at min_det=1,
  which min_det=2 already does for free.
- It characterises the FP process: **isolated, uncorrelated single-message
  events, not bursts** — consistent with L10's closure as an intrinsic
  per-message error rate. This is a description of an existing measurement and
  does not reopen L10.

Two limits are stated in the tool's header and reprinted on every run: log
timestamps are 1-second resolution (~10% quantisation on a 10 s window), and the
replay reproduces the DECISION not the CONSEQUENCE — a live blacklist also
suppresses the sender's later messages, so every count is an upper bound.
Precision is far less affected, being a ratio over the same stream.

### H.75.9 Suite, and fleet 5

**Full suite after the package: 34 files, 931 checks, 0 failed, NOTHING SKIPPED.**
(909 across 33 files at H.75.9; H.75.10 then added `test_phase37_container_env.py`
with 17 checks and one more to `test_phase35`.) Two new
files (`test_phase35_runtime_config.py` 16, `test_phase36_poison_strength.py`
18) and `test_phase20_krum_round_quality.py` grew 45 -> 50 for the collapse.
`test_phase10_feature_parity` was skipping because it resolves the dataset as
`PROJECT_ROOT/dataset/flat` and ignores `REPLAY_DATASET_ROOT`, and the dataset
sat BESIDE `project/` on this checkout. **The dataset has since been moved to
`project/dataset/flat`, so it now runs: 4/4 checks, 77,906 messages replayed
across four subsets, 0 field-level mismatches.** No code change was needed —
the layout it always expected is now the layout on disk. Nothing in the suite
skips.

**Fleet 5 — analysed, and NOT recommended.**

Recorded in FINDINGS 18.10.


---

## H.75.10 — the config surface took the fleet down on its first real run

The H.75 smoke run on the sweep machine produced **zero verdicts, zero FL
rounds, zero crypto escalations** — while the attackers replayed 145 messages
of `randomPositionOffset` normally and all 8 vehicles logged their init line.
Attackers working and vehicles silent is a very specific signature, and it
points at something only the vehicle path reads.

### The defect

H.75.6 added `REPLAY_SUBSET` to compose as a passthrough:

    REPLAY_SUBSET: "${REPLAY_SUBSET:-}"

which SETS the variable to the empty string. The call site was:

    subset = subset or os.environ.get("REPLAY_SUBSET", scenario)

`os.environ.get(NAME, default)` returns the default only when the name is
**ABSENT**. A name present-but-empty returns `""`. So `subset` became `""`,
`load_sender_sequence` filtered on `subset == ""`, matched no rows, and every
vehicle died at generator construction. Attackers derive their subset from the
attack class and never read `REPLAY_SUBSET`, which is why they were unaffected.

Reproduced and confirmed under the exact container environment:

    OLD  os.environ.get('REPLAY_SUBSET', scenario)  -> ''
         load_sender_sequence(...) -> ValueError: No senders at all in highway_7/Test/
    NEW  os.environ.get('REPLAY_SUBSET') or scenario -> 'highway_7'
         load_sender_sequence(...) -> OK, 71 messages from veh_23053

### Why the drift test did not catch it

`test_phase35` check [3] compares the three defaults for **equality**, and
empty equals empty, so it passed. Equality was the wrong property. What matters
for an empty default is whether the call site can distinguish *empty* from
*absent* — and nothing asserted that.

Worse, this is the SAME hazard already written into the package's own
documentation for `OMP_NUM_THREADS` ("declaring it as an empty passthrough is
also unsafe: it depends on whether compose renders an unset variable as absent
or as empty"). The hazard was identified, documented, and then walked into two
settings later. Recognising a failure mode is not the same as testing for it.

### The fix

`vehicle/generator.py` uses the `or`-form, and `test_phase35` gained check [9]:
for every setting whose compose default is empty, no call site may read it with
the two-argument `os.environ.get(NAME, default)`. It currently guards
`REPLAY_SUBSET` and `IDS_STAGE1_THRESHOLD` — the latter was already written in
the safe form, which is why the threshold override worked and the subset did
not.

**Thirteenth instance of the configuration failure mode, and the first one
INTRODUCED by the fix meant to end it.** The lesson is narrow and worth
keeping: a passthrough with an empty default is not a no-op — it converts
"absent" into "empty", and only call sites written for that survive it.

### The gap this exposed in the suite, and what closed it

**909 checks passed while the fleet could not start.** That is not bad luck; it
is structural. Every test in the suite constructs objects under the DEVELOPER's
environment, where these variables are simply ABSENT. The defect exists only
under the environment COMPOSE RENDERS, and no module-level unit test reaches
it. `test_phase35` even inspects compose — but it compares strings, it never
runs anything under them.

`tests/test_phase37_container_env.py` (17 checks) closes that. It reproduces
compose's interpolation for each service — resolving `${VAR:-default}` against
`.env` — then exercises the startup path a container actually performs under
that environment:

  [1] renders all three service environments, and asserts the set of variables
      that render EMPTY is exactly the two known-safe ones. A new empty-
      rendering variable is now a test failure, not a future outage.
  [2] REGRESSION: constructs the real `ReplayGenerator` under the vehicle's
      rendered env and asserts a non-empty trace. This is the assertion that
      would have caught H.75.10.
  [3] the same for `AttackerGenerator`
  [4] the channel model imports and stays OFF
  [5] the operating point resolves, empty meaning "use the artifact"
  [6] every rendered value parses as its registry type — an empty string
      reaching `int()` is the same bug wearing different clothes
  [7] bug injection: the two-argument form still yields "" under this env

**The general lesson, worth more than the fix:** a configuration test that only
compares strings verifies that the wiring is CONSISTENT, not that it WORKS.
Consistency was what check [3] proved, and consistency is exactly what an empty
default satisfies. The suite needed something that runs code under the rendered
environment, and now has it.

Note the two generators are both module `generator`; phase37 loads each by FILE
PATH, because a plain import resolves to whichever `sys.path` entry comes first
and silently tests the wrong one.

### Cost

One smoke run, which is exactly what the smoke run is for. The full re-baseline
had not been started.


---

## H.75.11 — the smoke run PASSED, and its provenance record was still wrong

The re-run after H.75.10 is clean. Recorded here because the run is the
gate on the full sweep, and because it exposed one more reporting defect.

### H.75.11.1 The result

highway_7, fleet 10, 0.25 penetration, 180 s, `constrained`, threshold 0.9950,
`FL_POISON_STRENGTH=1.0`, collapse ON.

| | |
|---|---|
| verdicts | **2,206, TP 2,206, FP 0, precision 1.0000** |
| exact naming | 0.8876 (0.1124 `'unknown'`) |
| blacklist | 16, precision 1.0000 |
| discards | **0** |
| receive path | busy 0.03-0.04, Stage 2 4.0-4.5 ms, 8.4-8.7 msg/s |
| crypto | 8 escalations / 8 reverts, symmetric |
| **FL** | **127 rounds, 127/127 VALID (100.0%)** — 0 degenerate, 0 tied, 0 vacuous |

**Krum, measured over all 127 rounds:**

    poisoner scores        161.74 - 162.86
    benign scores            0.80 -   4.14
    worst-case separation           39.1x
    poisoner selected            0 / 127

**100% validity against 62.7% at this same cell before H.75.4.** The
abstention artefact is gone, and the H.75.5 collapse fired **zero** times —
exactly as predicted, because every attacker now sends a distinct scaled update
and there are no byte-identical submissions left to collapse. The two fixes
confirm each other.

The 39.1x separation is wider than run D's 26.9x, and for a stated reason: the
benign maximum here is 4.14 against run D's 6.011. Separation is bounded by the
worst benign score, so it moves with benign spread, not with the attack.

`dt_sender` is also tighter than any earlier run — p50 1.0023, p95 1.008,
worst-window max 1.32 s, against p99 values of 2-4 s in the pre-H.69 runs. That
is the thread cap showing up in the timing distribution. It is an observation,
not a reopening of L10.

Only `randomPositionOffset` ran: at 180 s the round-robin does not reach the
other three classes. The 11.24% `'unknown'` is window fill, not a naming
failure. Neither figure is quotable; a smoke run is a go/no-go, not a
measurement.

### H.75.11.2 The defect it exposed

`meta.json` recorded `stage1_threshold: "artifact"` while every container
logged:

    Stage 1 calibrated threshold: 0.9950 [source: IDS_STAGE1_THRESHOLD (artifact says 0.9681)]

The behaviour was right; the provenance was wrong. Cause: the value lives in
`.env`, which **compose** reads and `run_penetration_sweep.sh` does not — the
script reported `${IDS_STAGE1_THRESHOLD:-artifact}` from its OWN shell, where
the variable is unset.

**This is H.75.7's defect one layer up.** H.75.7 added the field so a run would
state its own configuration; the field was then populated from the wrong
source, so a full sweep would have carried "artifact" on all six cells while
running at 0.995 — unfalsifiable from the metadata alone.

### H.75.11.3 Two fixes, because one was not enough

1. **The script resolves like compose does.** `_from_env_file` reads `.env`
   when the shell variable is unset, treating an empty value as unset exactly
   as compose's `${VAR:-default}` colon form does. Verified: shell unset +
   `.env=0.995` reports 0.995; an exported 0.999 wins; unset both reports the
   default.
2. **`analyse_sweep.py` cross-checks the meta against the LOG.** The log is
   ground truth — the vehicle prints the operating point and its source. The
   analyser now compares them, warns `META SAYS ... but the containers LOGGED
   ...`, and separately warns if containers within one run disagree, which
   would mean the run is not a single experiment. Verified against this very
   log: it correctly flags `artifact` vs `0.9950`.

Fix 1 alone would have been the same mistake a third time — trusting a value
written by the thing being audited. Fix 2 makes the record self-detecting
regardless of how it was produced.

**Fourteenth instance of the configuration failure mode.** The pattern in the
last three is worth naming: H.75.3 was a value with no mechanism, H.75.10 was a
mechanism with the wrong semantics, and H.75.11 was a correct mechanism
reported from the wrong source. Each fix moved the defect rather than removing
the class, until the check was anchored to something the system cannot
misreport — the log it already emits.

### H.75.11.4 Verdict on the full sweep

**GO.** Detection, FL, crypto and the receive path are all clean, and the two
open defects were both in reporting rather than behaviour. Runs before this
point are not comparable with runs after it.

---

## H.76 — the post-H.75 sweep: the FL axis completes, and the strength curve is the strongest result the project has

Two runs on 2026-08-14, on the build carrying H.74 and H.75.1-H.75.11.
highway_7, `constrained`, 600 s per cell, threshold 0.9950, channel model off,
`ATTACK_MODE` pinned to the four-class set. **Everything below supersedes
FINDINGS 18.3-18.6**, which measured a harness that no longer exists.

### H.76.1 Run A — six cells, and the FL axis is valid at every one of them

| cell | verdicts | FP | precision | exact | Krum validity | **was** |
|---|---|---|---|---|---|---|
| 10v 0.25p | 7,482 | 0 | 1.0000 | 0.969 | **533/566 = 94.2%** | 62.7% |
| 10v 0.50p | 12,065 | 4 | 0.9997 | 0.965 | **465/483 = 96.3%** | 8.0% |
| 10v 0.75p | 8,360 | 0 | 1.0000 | 0.969 | n/a (below floor) | n/a |
| 20v 0.25p | 38,927 | 40 | 0.9990 | 0.950 | **240/256 = 93.8%** | 6.1% |
| 20v 0.50p | 51,869 | 0 | 1.0000 | 0.969 | **280/317 = 88.3%** | 0.0% |
| 20v 0.75p | 38,060 | 8 | 0.9998 | 0.955 | **236/257 = 91.8%** | 0.0% |

**156,763 verdicts, 52 false positives, zero replay discards, zero duplicate
collapses.**

**The FL axis is complete for the first time.** Every cell that can run Krum now
does so at 88-96% validity, against 62.7/8.0/6.1/0/0 before H.75.4. Rejections
are **exclusively ties** — 0 degenerate and 0 vacuous in all six cells — at
3.7-11.7%. That residual is the genuine broadcast-convergence effect H.51
described, now visible because the artefact that swamped it is gone. 10v 0.75p
correctly starts no rounds: 10 clients against a floor of 12.

**H.74 confirmed in the logs.** Every draw reports `90/100 senders have a full
15-message window` and no picked trace is under 17 messages.
`zeroSpeedReport` detection went **16.9% -> 69.6-92.7%**.

**H.75.5 confirmed by its own silence.** Zero `COLLAPSED` events across all
eleven logs, exactly as predicted once every attacker sends a distinct scaled
update. H.75.4 and H.75.5 corroborate each other.

Receive path holds throughout: busy 0.03-0.10, Stage 2 3.1-6.3 ms, 8.6-18.6
msg/s, **0 discards**, crypto symmetric in every cell.

### H.76.2 Run B — the detection-margin curve, and a corrected prediction

Five strengths at 10v 0.25p, 600 s each. Poisoner and benign bands taken from
the per-round score lines; a poisoner counts as SELECTED only if the selected
index is among the `f` highest scorers IN THAT ROUND.

| strength | poisoner min | ratio to s=1 | benign min | separation | **poisoner selected** | validity |
|---|---|---|---|---|---|---|
| 1.0 | 161.665 | 1.00000 | 0.017 | 9,399x | **0 / 693** | 94.7% |
| 0.3 | 48.514 | 0.30009 | 0.040 | 1,216x | **0 / 700** | 99.1% |
| 0.1 | 16.168 | 0.10001 | 0.034 | 470x | **0 / 722** | 99.2% |
| 0.037 | 5.988 | 0.03704 | 0.027 | 219x | **0 / 737** | 98.8% |
| 0.01 | 1.622 | 0.01003 | 0.131 | 12.4x | **0 / 664** | 99.5% |

**The linearity prediction of H.75.4 is confirmed to five significant
figures** — the ratio column reproduces the nominal strength exactly, which is
what an unsquared-L2 Krum score should do under a linear interpolation.

**Krum never selected a poisoner across 3,516 scored rounds spanning two orders
of magnitude of attack magnitude.** That is the quotable Byzantine result, and
it is far stronger than the single cell run D provided.

**The H.75.4 parity prediction (s ~ 0.037) was WRONG, and the error is
instructive.** It was derived from the benign MAXIMUM (6.011/162), which is
where the two score BANDS touch. But Krum selects **argmin**, so a poisoner
wins only by beating the benign **MINIMUM** — which sits at 0.017-0.131, two
orders of magnitude below the maximum. Parity therefore needs

    s ~ 0.131 / 162 ~ 0.0008

an attack roughly 1,250x weaker than full, which perturbs the model so little
that winning the selection would not matter. **The correct predictor of Krum
failure is benign-min, not benign-max**, and the distinction only becomes
visible once the bands are made to overlap deliberately.

**A correction to my own first reading of this data.** The initial pass
reported 529/664 poisoner selections at s = 0.01. That was an artefact of
classifying poisoners by a GLOBAL score band, which overlaps at low strength.
The per-round test gives 0/664. Any band-based classification is invalid once
strength is swept; the per-round rank test is the only correct one.

### H.76.3 False positives are TIME-CORRELATED but still singleton per pair

The 40 FPs in 20v 0.25p did not arrive independently. They came in two bursts —
**26 at 09:24:45 and 14 at 09:26:10**, across three senders (vehicle_01/02/08).
That is a fleet-wide synchronised trigger, not the independent per-message
error FINDINGS 18.12 described.

**The H.47 gate is unaffected, and the blacklist grid re-run over all six cells
shows why:**

| min_det | TP | FP | precision |
|---|---|---|---|
| 1 | 307 | **52** | 0.855 |
| **2, 3** | 307 | **0** | **1.0000** |

Identical at windows 10 s and 30 s. So the bursts are correlated in TIME across
the fleet but **singleton per (receiver, sender) pair**, which is exactly the
key the gate accumulates on. 18.12's conclusion survives on an independent
sweep; its MECHANISM is now better described — the process is not memoryless,
it just never repeats a pair.

This is a description of an existing measurement and does not reopen L10. What
it does say is that a shared trigger exists, and that any future FP work should
look at fleet-wide events rather than per-receiver statistics.

### H.76.4 One open item, deliberately not explained

`zeroSpeedReport` naming in 20v 0.25p is **10% exact / 26% family**, against
87-91% in the other five cells. The shortest draw in that cell is 17 messages,
two above `WINDOW_SIZE`, so marginal window fill is the obvious suspect — but
20v 0.75p draws the SAME 17- and 22-message senders and names at 87%. **The
data do not establish the cause.** It is recorded as open rather than
explained.

Worth noting for whoever picks it up: H.74 guarantees *a* full window, not
*many*. A sender with 17 messages yields three windows; one with 41 yields
twenty-seven. If the effect is real, the fix is a threshold of `2 x
WINDOW_SIZE` rather than `WINDOW_SIZE`, at the cost of shrinking the eligible
pool further.

### H.76.5 What is now settled, and what is not

**Settled:** the FL axis at all six cells; the detection-margin curve; that
Krum's separation scales linearly in attack magnitude; that the blacklist gate
needs `min_det >= 2` and gains nothing above it; that H.74 and H.75.4/.5 all do
what they were built to do.

**Not settled:** the `zeroSpeedReport` naming outlier (H.76.4); the shared
trigger behind the FP bursts (H.76.3); and every hardware claim, which remains
published/reported/estimated except the Stage 2 pass measured in 17.4.

**Provenance note.** These runs used the sweep script from before H.75.11, so
`meta.json` records `stage1_threshold: "artifact"` while every container logged
0.9950. The H.75.11 cross-check caught it on all six cells and printed the
actual value — the mechanism working as designed. A pull before the next run
makes the metadata self-consistent.

---

## H.77 — The majority-Byzantine experiment (9 attackers, 1 benign)

**Date:** 2026-08-14. **Status:** DONE. **Full results: FINDINGS §21.**

### H.77.1 Why not the registered 5/0 cell

The deferred item (FINDINGS §14.3) specified five attackers and no benign
vehicles. Three independent reasons make it unrunnable or uninformative, all
verified in code before the substitution:

1. `benchmark/run_penetration_sweep.sh:316` skips any cell with `benign < 1`.
2. At honest `KRUM_F=5` the client floor is `max(MIN_AVAIL, MIN_FIT, f+3)` = 8
   against a fleet of 5 — **no round ever starts**, so there is nothing to
   observe beyond the floor message.
3. With no benign vehicle there is **no IDS**, so the CONSEQUENCE of a corrupted
   global model cannot be measured. The experiment's whole point is the
   consequence.

**Substituted: 9 attackers + 1 benign, run twice**, differing only in `KRUM_F`.
Nine-and-one keeps one honest observer while pushing Byzantine control to 90% —
more than double Krum's tolerance of `f < (n-2)/2` = 4.

### H.77.2 Cell A, `KRUM_F=9` — the floor guard alone

Floor 12 against 10 clients. **Zero rounds, zero Krum invocations, global model
untouched**; 64 below-floor refusals, 12 re-settle cycles, non-blocking
throughout. The §14.3 prediction was correct for this cell.

### H.77.3 Cell B, `KRUM_F=1` — the result, and the correct reading

186 rounds scored, **186/186 valid, 0 degenerate / 0 tied / 0 vacuous, one
distinct client id selected in every round, 0 poisoners selected.** The winner
is the lone honest vehicle — identified independently of its id by `samples`
growing 152 -> 800 (a replay buffer filling) against every attacker's fixed
`n_fake=300`.

Scores were bimodal and stable: honest **189.2929** (189.06-189.59), lowest
poisoner **255.8590** (255.44-256.19).

**The mechanism is geometry, not robustness.** Independent poisoners form a
shell of radius `d` about the honest update, mutually `sqrt(2)·d` apart. At
`k = n-f-2 = 7` this gives honest `= 7d` and poisoner `= d + 6·sqrt(2)·d =
9.4853d`, ratio **1.3550 predicted / 1.3517 measured**. The honest client is the
centre of the attack cloud and wins the argmin by construction.

**Quoting rule.** Never state that Krum tolerates 90% Byzantine — its guarantee
is void here. State the sufficient condition the cell establishes:
*uncoordinated* poisoners cannot displace a lone honest client at any count.
The coordinated case is the opposite and is already known (H.75.5): identical
updates sit at pairwise distance 0 and win by construction, which is why
`KRUM_COLLAPSE_DUPLICATES` exists.

### H.77.4 The honest observer held

Both cells: **9/9 attackers detected, 0 false positives**, 3,427 / 3,543
verdicts, 11 gated detections each (11 rather than 9 because two blacklist
entries expired and re-tripped), **0 receive-path discards** at 5.3-13.2 msg/s
under a 9:1 attacker ratio.

Nine of the eleven gated detections carry `class='unknown'` at
`stage=stage1_only`. This is by design and worth stating explicitly in the
write-up: the H.47 gate confirms at three detections within 10 s, which at a
1 s cadence arrives before Stage 2 has filled its 15-message window. **The
subtype labels the alert; it is not a precondition for raising it.**

### H.77.5 Left open

Coordinated identical-update majority poisoning (**RESOLVED by H.82 — the
`KRUM_COLLAPSE_DUPLICATES` path fired for the first time, 255/255 rounds**);
Cell B at an honest
`KRUM_F` (no such setting exists for this fleet — it either runs
mis-parameterised or refuses); and the accuracy of the resulting global model,
since only selection was measured.

---

## H.78 — Coordinated FL poisoning: the case Krum actually loses

**Date:** 2026-08-14. **Status:** IMPLEMENTED, and **RUN on 2026-08-14 — see
H.82 and FINDINGS §23 for the results.** Both predictions recorded in H.78.5
turned out to be wrong, which is why §22 is retained rather than deleted.

### H.78.1 Why

H.77 measured 186/186 rounds won by the lone honest client against 9 attackers.
The mechanism is geometric — INDEPENDENT poisoners form a shell around the
honest update rather than a cluster, so the honest client is the centre and
takes the argmin. Independence was doing all the work.

Coordination inverts it exactly. `m` attackers submitting ONE identical vector
are at pairwise distance 0, the tightest cluster obtainable, and win by
construction. The defence has shipped since H.75.5 (`KRUM_COLLAPSE_DUPLICATES`,
on by default, groups by EXACT BYTES and lets each distinct vector vote once)
and, AT THE TIME OF WRITING, **had never fired outside the test suite** (H.82
changed that: 255/255 rounds). A shipped defence with no field
evidence, guarding the one attack that beats us, is the weakest point in the FL
story — and the first thing a reviewer asks about after reading H.77.

### H.78.2 `FL_POISON_COORDINATION_SEED`

Empty/unset = INDEPENDENT, which reproduces every result up to and including
H.77 exactly. An integer makes every attacker sharing it derive an identical
update. Read with the `or`-form, because a compose passthrough with an empty
default renders as an empty STRING and `os.environ.get(NAME, default)` would
not apply its default (H.75.10).

**The seed is derived PER ROUND**, as `(seed * 1_000_003 + server_round)`.
A constructor-time seed is insufficient and the reason is easy to miss:
attackers connect at different instants, so one may be fitting its third round
while another fits its first. Their RNG states would differ despite an identical
seed, and the coordination would fail SILENTLY — the cell would measure the
independent case while appearing to measure the coordinated one. `server_round`
is the only value every client provably shares without communicating.

### H.78.3 Three generators, and the one that was missed

Coordination requires re-seeding everything that consumes randomness:

    self._rng          synthetic windows, labels, gaussian noise
    loader_generator   DataLoader shuffling
    torch GLOBAL RNG   DROPOUT masks

The third was missed in the first implementation and caught by
`tests/test_phase38` check [3], not by review. `nn.Dropout` draws from the
global generator regardless of any DataLoader generator, so two attackers
diverged if and only if they had fitted a DIFFERENT NUMBER of prior rounds.
That is invisible when every client joins together and appears the moment one
joins late — which is the normal case in a real fleet.

Byte-identity additionally needs reproducible floating point. It holds because
`cpu_budget.sh` pins the thread pools to 1 (H.69) and single-threaded CPU
kernels have a fixed reduction order. **This is not assumed** — see H.78.4.

### H.78.4 `n_distinct_vectors`, and why the control cell needs it

The server's duplicate GROUPING now runs unconditionally; only the COLLAPSE is
gated on `KRUM_COLLAPSE_DUPLICATES`. Every `_krum_history` entry records
`n_distinct_vectors`, and a round that detects duplicates with the collapse OFF
logs at ERROR rather than passing quietly.

Without this the experiment is uninterpretable. With the collapse ON, "the
honest client survived" is only evidence about the defence if the attackers
were in fact byte-identical — and a coordination attempt that silently failed
to produce identical vectors looks exactly like a defence that worked.

### H.78.5 The two cells, and why one alone proves nothing

Same 9+1 fleet as H.77, `FL_POISON_COORDINATION_SEED` set:

| cell | `KRUM_COLLAPSE_DUPLICATES` | expected |
|---|---|---|
| ON  | 1 (shipped default) | 9 attackers collapse to 1 vote; honest client survives |
| OFF | 0 | a poisoner selected in most or all rounds |

**The OFF cell is not optional.** A passing ON cell on its own is
indistinguishable from an attack that never landed. Validity of the pair rests
on `n_distinct_vectors` reading 1 for the attacker group in both.

---

## H.79 — Multi-identity Sybil, implemented (H.48 Option A, under Option D's condition)

**Date:** 2026-08-14. **Status:** IMPLEMENTED, and **RUN on 2026-08-14 — see
H.82.5 and FINDINGS §23.6.** Detection worked (99.7% stage1_only); the H.47
consequence gate did not fire at all.

**Letter clash, resolved here.** H.48 calls the faithful implementation
"Option A" and the honest reporting of the single-identity replay "Option D".
CLAUDE.md's deferred list uses "option D" for this item in the sense of
"measure honestly, print the caveat". Both are now satisfied and neither letter
should be used alone again: **the faithful multi-identity replay is
implemented, and it ships with the caveat printed at the point of use.**

### H.79.1 What was wrong

`trafficCongestionSybil` is defined by its identity COUNT, not by a trajectory.
The dataset holds ~44,408 phantoms sending ~1 message each. The harness drew
ONE phantom (2 messages) and looped it under ONE `sender_id`, so the receiver's
window FILLED and Stage 2 named it — 97.5% of Sybil verdicts named, 79% of them
into the wrong family (H.46). The runtime attack was not a Sybil attack.

### H.79.2 `SYBIL_MULTI_IDENTITY` / `SYBIL_N_IDENTITIES`

OFF by default, because it changes what the class MEANS at runtime and a
default flip would silently invalidate every Sybil comparison.
`load_multi_sender_sequence()` loads many senders' rows interleaved by
`rcvTime_ns`, each tagged with its origin, and the generator emits under
`"{container}~{phantom}"`.

Four decisions worth recording:

1. **No window threshold on the draw.** `PREFERRED_MIN_MESSAGES` exists so
   Stage 2 can fill a window; here, NOT filling one is the phenomenon being
   reproduced. Filtering for long traces would select precisely the least
   Sybil-like senders and rebuild the artefact.
2. **Dedup on `(sender_id, messageID)`, not `messageID` alone.** Phantoms
   number independently, so a single-column dedup would discard most of the
   identity fleet and quietly shrink the attack.
3. **Ids are namespaced per container.** Two attackers drawing overlapping
   phantom windows would otherwise emit the same `sender_id`, and a receiver
   would splice two unrelated trajectories into one history — manufacturing the
   position-falsification signature H.55 removed.
4. **A lap resets EVERY phantom's counter**, for the same H.55 reason, applied
   per identity.

**Default 300 identities** [M]: 301 messages at 1.02 per identity on
highway_7/Test, about one lap per 600 s cell, loaded in 4.3 s.

### H.79.3 Measured structure [M]

50 identities requested gave 50 drawn of 44,408 available, 51 messages,
**1.02 messages per identity (min 1, max 2)**. Every identity is far below
`WINDOW_SIZE=15`, so Stage 2 can never name them and the runtime will report
`stage1_only` with subtype `unknown`. **That is the correct result**, and it
makes `STAGE1_ONLY_CLASSES` true at runtime rather than aspirational.

### H.79.4 The caveat, printed at the point of use

The generator logs it at startup rather than leaving it in a document: the
phantoms share one process, one network keypair and one Redis connection, so
this reproduces the DETECTION-SIDE structure of a Sybil attack (many
short-lived senders) and **not its provisioning** (a real attacker must obtain
many valid credentials). Naming metrics are expected to be WORSE than the
single-identity replay, and that is correct rather than a regression — the old
number measured a different attack. **Never aggregate Sybil across the two
modes.**

---

## H.80 — The dashboard (option C, part A) and the M1/M2 hybrid map panel

**Date:** 2026-08-14. **Status:** IMPLEMENTED.
`benchmark/dashboard.py` renders one self-contained HTML page from a finished
run's log: overview, IDS, FL, crypto, map and raw tabs.

### H.80.1 One parser

Every number comes from `analyse_sweep.analyse()`. A dashboard with its own
regexes would be a second source of truth for the same quantities — the failure
recorded fourteen times in `runtime_config.py`'s preamble. If a number is wrong
here it is wrong in the sweep report too, which is the correct failure mode.
`tests/test_phase40` [1] asserts the dashboard owns no metric regex.

The page also refuses two specific misreadings: runtime **recall** is stated as
not derivable from a log (with the offline 0.7252 named as the thing to quote
instead) rather than shown as a blank cell, and a cell below Krum's client
floor is explained rather than rendered as 0% validity.

### H.80.2 The map panel: M1 and M2 have converged

M1 pinned the scenario; M2 drew one mini-map per scenario. **H.57 already
pinned `REPLAY_SCENARIO` to highway_7**, so M1's protection is in force for
every run and M2's advantage — working on unpinned `all` runs — has no runs
left to apply to.

What is built is **M2's rule on M1's data**: a vehicle is drawn only on its own
scenario's canvas, and that canvas is usually the only one. The guarantee
survives `REPLAY_SCENARIO=all` — the page degrades into genuine small multiples
instead of producing the single frame 14.2.1 identified as the worst outcome,
because it looks right. M3 is NOT built: its picture is of the dataset, not of
our system.

Two properties make it honest: position travels inside the message as real
recorded UTM, and `sendTime_ns` is true simulation time. **Lap 0 only** —
drawing past the first lap renders the H.55 teleport.

### H.80.3 Verified on real data

`majority_byzantine_corrupt.log.txt`: 3,543 verdicts parsed, **33/33
trajectories drawn** from the parquet, one panel (highway_7), 176 KB
self-contained. The map is optional and says WHY it is unavailable when the
dataset is absent — a silently omitted panel would read as "the run had no
geometry", which is a different and wrong statement.

---

## H.81 — Attacker as a full compromised vehicle (option A): CLOSED, will not be implemented

**Date:** 2026-08-14. **Status:** CLOSED. Not deferred — closed.

The item was registered to model an INTERMITTENT attacker faithfully. An honest
client trains on pseudo-labels from its own Stage 2, so imitating one requires
the whole receive path — roughly 1.5-2 days, plus extracting
`common/receive_path.py` to avoid duplicating ~150 lines.

**H.75.4 retired intermittency.** The stealth axis is MAGNITUDE, not
probability, and FINDINGS 20.3 swept magnitude across two orders of magnitude:
0 poisoners selected in 3,516 rounds, with Krum's score scaling linearly to
five significant figures. The question option A was built to answer has been
answered by a cheaper instrument, and answered better — a magnitude curve is
how Byzantine robustness is measured in the literature, whereas "does Krum
catch an attacker that poisons 40% of the time" is a question about a coin
flip.

It is now the most expensive remaining idea and the least informative.
**A permanently deferred item in a findings document is noise**, so it is
closed rather than deferred again.

**The trigger for reopening**, if it ever exists: a claim that requires an
attacker whose updates are individually INDISTINGUISHABLE from honest ones
rather than merely small. Nothing in the current write-up makes that claim.

---

## H.82 — The three cells ran: coordinated poisoning and multi-identity Sybil

**Date:** 2026-08-14. **Status:** DONE. **Full results: FINDINGS §23.**

Three cells on the post-H.78/H.79 build. **Both predictions recorded in H.78.5
were wrong**, and the record of what was expected is retained in FINDINGS §22
because the way they were wrong is the finding.

### H.82.1 The validity test passed

**10 submissions from 2 distinct vectors in every round of both coordinated
cells** — 255 + 283 = 538 consecutive rounds, no exception. Nine independent
Docker containers produced byte-identical 291,614-parameter updates.

The H.78.3 floating-point argument held: `TORCH_MAX_THREADS=1` (H.69) makes
single-threaded CPU kernels deterministic, so the analytic fallback costed in
H.78 is **not needed and should not be built**.

### H.82.2 Collapse OFF — the attack defeats Krum's scoring, 189 to 0

Nine poisoners scored **exactly 0.0000**; the honest client **~189**. Each
poisoner's seven nearest neighbours are the eight identical copies of itself,
at distance 0. **`argmin` would have selected a poisoner in every round.**

**283/283 rounds refused as TIED** by the H.51/H.24 tie gate. Zero checkpoints.

**The finding: the defence that fires here is not the one on trial.** The tie
gate was built for H.51's broadcast-convergence ties — later shown to be
dominated by the H.71 abstainer artefact — and turns out to be a complete
defence against identical-update collusion, because perfect collusion produces
a perfect tie. Defence in depth that was not designed in.

### H.82.3 Collapse ON — safe by refusing, not by selecting

The collapse fires in all 255 rounds exactly as H.75.5 specified, taking 10
submissions to 2 voters — which is BELOW Krum's floor (`n > krum_f + 2`), so the
degenerate gate rejects the round. **The honest client is never selected,
because no selection happens.** Zero checkpoints.

Not a defect in the collapse. Counting nine colluding clients as one voter is
correct; the cell shows that a 90%-colluding fleet then does not contain enough
independent participants to run Byzantine-robust aggregation at all.

### H.82.4 The quotable claim

**Coordinated poisoning is a DENIAL-OF-SERVICE against the FL channel, not a
model-corruption attack.** 0 poisoners selected and 0 checkpoints written in
both configurations; the model cannot be corrupted this way and learning can be
stopped completely.

**Never quote it as "Krum defeated coordinated poisoning"** — Krum's scoring was
defeated 189 to 0 and the OFF cell proves it. Two independent structural gates
convert the attack from corruption into refusal.

IDS side: **9/9 attackers detected, 0 false positives**, in both cells.

### H.82.5 Multi-identity Sybil — detection works, the H.47 gate does not

`SYBIL_MULTI_IDENTITY=1`, 300 identities, 5 vehicles + 2 attackers.
1,209 verdicts, **99.7% `stage1_only`/`unknown`**, 162 distinct phantoms
flagged, 4 false positives, 0 discards. **`STAGE1_ONLY_CLASSES` is TRUE at
runtime for the first time** and H.46's artefact is gone.

**Then: 0 gated detections, 0 blacklists, 0 crypto escalations.** Every verdict
logged `1/3 detections within 10s`.

Mechanism, measured: the gate accumulates per `(receiver, sender)` pair and the
phantom identity IS the sender key. 125 pairs reached three verdicts; **none
reached three within 10 s** — their arrivals span **443-503 s**, one per replay
lap.

**H.48.3(4) is now confirmed by measurement.** Detecting multi-identity Sybil
needs an AGGREGATE signal (rate of distinct new identities per unit time); no
per-sender evidence substitutes, because the attacker never gives you two
messages under one name.

**Do NOT propose raising `BLACKLIST_WINDOW_S`.** Three verdicts 443 s apart
would need a ~500 s window, destroying gate precision on every other attack, and
the attacker answers with 600 identities instead of 300. The defence has to
change kind, not parameter.

### H.82.6 The DEGENERATE message named the wrong cause — FIXED

It attributed every client-count reduction to the empty-buffer filter, the only
cause that existed when it was written. In the collapse-ON cell the reduction
came from the duplicate collapse, so the server printed *"was 10 before
excluding empty-buffer clients"* on 255 consecutive rounds in which no client
had an empty buffer — pointing a reader at the wrong subsystem for the headline
result. It now names the actual cause and its size. No result changes.

### H.82.7 Incidental corroboration of §20.4 — NOT a reopening

The Sybil cell's 4 false positives were all on `vehicle_02`, all naming
`timeDelayAttack`, all at 19:13:38, across four receivers in the same second —
the fleet-wide time-correlated burst §20.4 describes, reproduced at a different
fleet size, attack class and configuration. **Recorded as corroboration only.**
§20.5's standing decision holds: reported as unexplained, not investigated.

### H.82.8 The stale-marker failure, structurally closed

Wiring the three new experiments into `benchmark_ids.py` exposed that this had
happened FOUR times, not three: `MAJORITY_BYZANTINE`, `COORDINATED_POISONING`,
`SYBIL_MULTI_IDENTITY` and — found by the new guard, not by a reader —
`BLACKLIST_GRID` (H.75.8) were all transcribed into `sweep_results.py` and
never printed anywhere.

Each previous instance (H.75.1's stale H.8 marker, H.76's "NOT RUN" block) was
fixed by editing the text, and nothing stopped the next one.
`tests/test_phase41_benchmark_wiring.py` is the structural fix: **every public
result constant in `sweep_results.py` must be referenced by
`benchmark_ids.py`**, so adding an experiment to the registry without wiring it
up fails the suite instead of silently producing a report that omits it. It
found `BLACKLIST_GRID` on its first run.

It also asserts the QUOTING RULES travel in the same output as the numbers —
both "Krum tolerates 90% Byzantine" and "Krum defeated coordinated poisoning"
are refuted in-line — and that the section is labelled `[OURS]` rather than
`[SECONDARY n]`, since no reference paper runs these cells and a numbered
heading would invite the H.37 category error.

### H.82.9 The gate grid on the Sybil log — one parameter, two incompatible jobs

§23.6 argued that raising `BLACKLIST_WINDOW_S` would not help.
`benchmark/blacklist_grid.py` replays the H.47 gate offline over a captured
verdict stream, so the argument is now a measurement over the WHOLE parameter
space — 3 thresholds x 4 `min_det` x 6 windows. **Full grid: FINDINGS 23.9.**

Events at threshold 0.9950 (0.9900 identical, 0.9990 only scales the counts):

    min_det     10s    30s    60s   120s   300s   600s
          1     729    729    729    729    729    729
          2       0      0      0      0    347    355
          3       0      0      0      0      0    125
          5       0      0      0      0      0      0

Four conclusions, three of them new:

1. **A CLIFF, not a gradient.** Every `min_det >= 2` cell is exactly zero out to
   two minutes. There is no window that trades a little precision for a little
   coverage, because there is nothing in between.
2. **NOT a detection-confidence problem.** 0.9900 and 0.9950 give identical
   grids. The verdicts are present at any threshold and the gate discards them
   regardless.
3. **NOT a precision problem.** `min_det=2` first fires at 300 s and `min_det=3`
   only at 600 s — the entire run — and precision at those cells is **1.0000**.
   It is a TIMESCALE problem, and doubling the phantom count doubles the window
   required. **A parameter the adversary controls is not a defence.**
4. **THE FINDING: one parameter is over-subscribed.** At `min_det=1` the Sybil
   cell reaches precision **0.9945** — a good number, and unusable, because
   `min_det=1` is precisely what H.47 abolished: the standard attack mix gives
   **0.118-0.212** there (FINDINGS 6.9), and `min_det>=2` is what lifts it to
   1.0000 (FINDINGS 20.4). Sybil wants 1; everything else needs >= 2. **No
   single value serves both**, so whatever ships handles one attack badly.

That is a stronger statement than "tuning is insufficient": the knob is being
asked to encode two different notions of suspicion at two different timescales.

**Remedy, named and NOT scheduled.** A second AGGREGATE signal keyed on
something other than the sender id — rate of distinct NEW identities per
receiver per unit time (H.48.3(4)) — running ALONGSIDE the per-sender gate
rather than replacing it. Recorded so the limitation has a named fix, not as
work in progress.

**Wiring.** `SYBIL_BLACKLIST_GRID` in `sweep_results.py`, printed by
`benchmark_ids.py`. `tests/test_phase41` refused to pass until it was wired,
which is the guard from H.82.8 working on the first new constant added after it.

**Provenance.** The three §23 logs were captured as `final_logs/` and now live
in `coordi_sybil/`.

### H.82.10 CORRECTION to H.82.9 — the window is inert on the standard mix

H.82.9 concluded "one knob, two incompatible jobs" and §23.6 said raising
`BLACKLIST_WINDOW_S` "must not be proposed as a fix". **The min_det half is
right; the window half was reasoning rather than measurement, and it is wrong.**

Measured at `min_det=3` across all six sweep cells, 10 s against 600 s:

    cell        events@10s   events@600s   TP    FP   precision
    10v 0.25p       16           16        16     0    1.0000
    10v 0.50p       25           25        25     0    1.0000
    10v 0.75p       16           16        16     0    1.0000
    20v 0.25p       75           75        75     0    1.0000
    20v 0.50p      100          100       100     0    1.0000
    20v 0.75p       75           75        75     0    1.0000

**Identical in every cell.** A sixty-fold window extension changes nothing,
and it follows from §20.4: real attackers trip three detections in well under
10 s so no true positives are added, and false positives are SINGLETON PER
(receiver, sender) PAIR, so no horizon ever accumulates two FPs on one key.

Therefore `(min_det=3, BLACKLIST_WINDOW_S=600)` buys **125 Sybil blacklist
events at precision 1.0000 for zero measured cost on the standard mix.**

**It is a MITIGATION, not a defence, for four reasons** (FINDINGS 23.10): the
attacker sets the timescale (600 phantoms need ~1000 s); a 600 s window means
per-pair state for every identity seen in ten minutes, which under identity
flooding is a mild amplification vector; "singleton per pair" is EMPIRICAL, not
guaranteed; and replayed counts are an UPPER BOUND.

**NOT applied.** The shipped default stays `(3, 10 s)` because changing it makes
runs before and after incomparable, and §20/§21/§23 were all measured at 10 s.
Recorded as a costed option with its caveats.

**The lesson, and it is the same one as H.75.4 and §20.3.** Both wrong claims in
this project's last month came from reasoning about a parameter instead of
sweeping it — the s=0.037 parity prediction used benign-MAX when Krum takes an
argmin, and this one assumed a long window must cost precision when the FP
process makes it free. **Sweep the axis; do not argue about it.**

## H.83 — Item 2: re-reading the six reference papers

**Date:** 2026-08-15. **Status:** DONE. **FINDINGS §25.**

Every published value in `paper_reference.py` and `paper3_reference.py` was
re-extracted from the source PDF and diffed against the transcription.

### H.83.1 Verified exact — no change needed

| source | scope | result |
|---|---|---|
| CaTch Table II | 15 attacks x 4 scenarios x 4 metrics | **240 values, 0 mismatches** |
| CaTch Table III | Extension vs NextGen, 3 attacks | exact |
| Rathweg Fig. 1 | Kyber768 / Kyber1024, 4 targets | exact |
| Rathweg Fig. 2 | FALCON-512 / -1024, 4 targets | exact |
| Rathweg Table 1 | key and signature sizes | exact |
| Roy et al. Table 3 | the 0.887 column | exact |
| VeMisNet | 0.9981 accuracy / F1 | exact |

**Gurjar: the absence of a numeric result is CONFIRMED.** Their three tables are
a data distribution, a qualitative technique comparison and an FL-vs-blockchain
comparison; every percentage in the text is a citation to another paper. Our
refusal to compare numerically was correct and is now asserted as a positive
claim about the paper, not an assumption.

### H.83.2 Five gaps found and closed

1. **FL-TP's Table II grid was reduced to a range.** We stored
   `accuracy_range = (0.959, 0.979)` and threw away the 3x3 penetration x fleet
   STRUCTURE — which is exactly what the penetration sweep was built to compare
   against. The full grid is now transcribed.
2. **FL-TP's FedAvg baseline COLLAPSE was not recorded, and it is the most
   citable thing in that paper for us.** Plain FedAvg holds at 25% penetration
   (0.931-0.946) and collapses to **0.160-0.190** at 50-75%, while their robust
   method holds ~0.97. That is the same SHAPE as our result — Krum+FedProx valid
   88.3-96.3% across 0.25-0.75 — on a different task. A qualitative
   corroboration, never a number to place beside ours.
3. **Their fleets are 4/10/20; ours were 10/20.** The fleet-4 column has no
   counterpart on our side. Now flagged, so the protocol comparison is not
   presented as complete when it is not.
4. **Roy et al.'s 0.887 is on a DOWNSAMPLED, artificially balanced set**, and we
   had transcribed only that column. Every category was downsampled to the
   smallest; on the ORIGINAL distribution the same model gets **0.734 / 0.682 /
   0.716 / 0.698**. Our Stage 1 figures are on the natural distribution, so the
   honest like-for-like is nearer their 0.734 column. Both columns are now
   recorded and the report states which is in use.
5. **VeMisNet's inference latency, 41.76 ms/message, was not recorded.** It is
   the ONLY published per-message inference cost among the six papers, and
   therefore the only external anchor for our measured 1.6-1.7 ms Stage 2 pass.
   Different hardware and a different task: feasibility context, never a speed
   claim.

**Also added:** Rathweg's Dilithium numbers and the paper's own reasoning, which
is the citation behind our FALCON choice and was being asserted without it —
FALCON's verify is 68x cheaper than its sign (49.14 vs 3324.37 ms on the
Renesas), and a V2V receiver verifies every neighbour's beacon while signing
only its own.

### H.83.3 The guard

`tests/test_phase42_paper_transcription.py` — **54 checks** that re-extract from
the PDFs on every run. A wrong digit in CaTch's Table II would change which
attacks we claim to beat and would survive every other test in the suite,
because every other test reads the same transcription. It reports SKIPPED loudly
if `pypdf` or the PDFs are missing, rather than passing quietly.

## H.84 — Audit: the alert path did not bind identity (FIXED)

**Date:** 2026-08-15. **Status:** FIXED + documented as a limitation.

The BSM path binds identity — it extracts `sig_pub`, verifies with
`verify_and_decrypt_full`, and the sig_pub blacklist gates network actions. The
ALERT path did neither: it called the no-identity verify variant and then
trusted `event.triggered_by`, a self-declared field inside the message.

**Two consequences, both found by audit rather than by a run:**

1. **The sig_pub blacklist never applied to alerts.** It gates BSM network
   actions; alerts went through ungated. A sender this vehicle had already
   decided was malicious could still drive its crypto mode — the exact thing a
   blacklist exists to prevent.
2. **`triggered_by` is unauthenticated.** Every vehicle holds the same network
   keypair (`generate_network_keys.py`), and the threat model is a LEGITIMATELY
   PROVISIONED but malicious member, so any fleet member could forge an alert
   attributed to any vehicle.

**Severity is BOUNDED and the record says so rather than over-claiming.** Alerts
only ever ESCALATE crypto mode, the fail-safe direction. The exposure is forced
escalation and false attribution — not a detection bypass.

**The fix was already in the file.** `verify_and_decrypt_with_identity` had been
imported into `vehicle.py` and never wired up; the alert handler now uses it and
applies `is_sig_pub_blacklisted` before acting. The no-identity variant is no
longer imported at all, with a comment saying why — an unused import is how this
gap survived the first time.

**The residual limitation, which the fix does NOT remove and which is worth a
paragraph in the write-up:** with a shared network keypair, ANY in-message
identity claim is unauthenticated. Binding to `sig_pub` makes the claim
*consistent* with a holder of the fleet key, not attributable to one vehicle.
Real attribution needs per-vehicle credentials, i.e. the PKI this deployment
does not have (§16.4 closed pseudonym rotation for the same reason).

`tests/test_phase43_alert_identity.py` (18 checks). `test_phase12` asserted the
OLD contract (`"verify_and_decrypt(" in h`) and was updated — its original
intent, that the handler must actually verify rather than pass the raw envelope
through, is preserved and strengthened.

## H.85 — make_figures.py extended with the IDS and FL figures

**Date:** 2026-08-15. Extended, NOT duplicated: the crypto charts and the new
ones share one module so a figure cannot drift from the table beside it. All
values come from the same modules `benchmark_ids.py` reads.

    fig6_catch_per_class.png    our F1 vs CaTch's, per attack     [M] vs [P]
    fig7_strength_curve.png     Krum separation vs magnitude      [M]
    fig8_penetration_grid.png   detection + FL validity per cell  [M]

**Numbered from 6 deliberately** — `fig3_threshold_operating_point.png` is
already produced by `threshold_analysis.py` (FINDINGS §412), and two tools
writing one filename would silently overwrite each other.

Three presentation rules are enforced in the code, not left to the caption:
FL-TP's accuracy is never plotted (ordinal-tolerance metric, cannot share an
axis — H.37); fig. 6 carries the detection-vs-naming asymmetry on the figure
itself; and the below-floor cell in fig. 8 is drawn as a labelled GAP rather
than a zero, because rendering "no rounds started" as 0% validity would be a
lie. `--only ids` skips the crypto charts, which need a measured JSON.

## H.86 — Audit: the headline CaTch claim was STALE and understated

**Date:** 2026-08-15. Found by `preflight_reproduce.py` on its first run.

CLAUDE.md, FINDINGS §2.4 and §13 all said **"better on 12 of 14 shared attacks,
mean F1 0.389 -> 0.771"**. `benchmark_ids.py`, which computes it live from
`paper_reference.py` and `our_offline_results.py`, prints **"better on 14 of 15
shared attacks"** at mean **0.389 -> 0.765**.

**FIRST DIAGNOSIS, AND IT WAS WRONG.** This entry originally said "no
combination reproduces the old figure", on the basis that V0 gives 14/15 (mean
0.755) or 13/14 excluding Sybil (0.763), and V1 gives 14/15 (0.765) or 13/14
(0.775) — none of them "12 of 14 / 0.771". That was checked against the CODE
only.

**Re-verified, the real cause is a STALE TABLE.** FINDINGS §2.4's per-class
table reproduces the old claim exactly: its 14-attack mean is 0.7714, and two of
its rows sit below CaTch (`timeDelayAttack` 0.000 vs 0.068 and
`positionMirroring` 0.131 vs 0.145) with `trafficCongestionSybil` marked "not in
our eval" — 12 of 14, mean 0.771, fully self-consistent. So the claim was never
unfounded; the TABLE it came from had gone stale.

That table matches **neither V0 nor V1** in `our_offline_results.py` — 10 of its
14 rows match neither — so it came from a third, intermediate run. This is
precisely the failure H.42 warns about: values taken from a notebook's saved
output cells instead of `gbt-tcn-v1.log`, the complete run that produced the
shipped artifacts.

**Two figures changed direction, and they are the entire difference:**
`positionMirroring` was recorded as a loss (-1.4 pp) and is a small win
(+2.7 pp); `trafficCongestionSybil` was excluded and is scored offline by the
section-8b relational classifier (+37.1 pp). 12 of 14 -> 14 of 15.

The table has been REGENERATED from `our_offline_results.V1_PER_CLASS` and
`paper_reference.catch_mean_f1` — the same two modules `benchmark_ids.py` reads.
Corrected in all four documents, including `RELATED_WORK_FOR_PAPER.md`, which
had inherited the stale figure from CLAUDE.md an hour earlier.

**A NOTE ON HOW THIS WAS NEARLY MISSED.** The first pass changed only the mean
row of §2.4 while leaving fourteen stale per-class rows beneath it, which left
the table internally inconsistent — a worse state than before. It was caught by
re-deriving the table rather than by re-reading it. **When a summary figure is
wrong, regenerate the whole table it summarises; do not patch the summary.**

`preflight_reproduce.py` now asserts the COMPUTED value (14 of 15) as a hard
failure rather than a warning: a change there moves the paper's lead result.

## H.87 — preflight_reproduce.py: is this checkout comparable to the record?

**Date:** 2026-08-15. Every number in FINDINGS §20-§23 came from a machine that
had accumulated months of fixes; nothing checked that a fresh checkout still
agrees. Five recorded failures were exactly that shape (H.20/H.23, H.43, H.49,
H.72, H.75.10) and each was found by a RUN rather than by a check.

Runs in seconds, no Docker. Verifies: the eight settings whose values ARE part
of every recorded number; `.env` agreement; the shipped artifacts and the
feature contract; the internal consistency of `sweep_results.py`; the live CaTch
comparison; and the three traps this project has actually hit
(`OMP_NUM_THREADS` absent from compose, empty-default settings read with the
`or`-form, `REPLAY_SPLIT` never Train).

**Distinct from `preflight.py`**, which checks a machine can START a run. This
checks a run would be COMPARABLE to the recorded ones.

**It does not prove the numbers reproduce** — it proves nothing that WOULD change
them has drifted. `--print-smoke` emits the live confirmation command.

**Its first run found H.86, and one standing WARN that is correct:**
`IDS_STAGE1_THRESHOLD` is empty in `.env`, which means the artifact's 0.9681 —
NOT the 0.9950 every recorded sweep ran at. That is a real trap for the next
run and is now announced before it costs anything.

## H.88 — BUILD_PLAN conformance and training-pipeline verification

**Date:** 2026-08-15. **Status:** DONE. `tests/test_phase44_training_conformance.py`
(13 checks).

### H.88.1 The training side agrees with the runtime it produced

| contract | result |
|---|---|
| `ids_gbt_tcn/model_tcn.py` vs `common/model_tcn.py` | **architecturally IDENTICAL** — AST comparison, 48/48 code nodes, zero differences. Only the prose differs. |
| shipped `stage2_tcn_*.pt` head width | **(14, 128)** = `N_STAGE2_CLASSES` |
| training numeric cols minus runtime cols | **EXACTLY `V1_DROPPED_FEATURES`** — 31 = 25 + 6, no more, no fewer |
| `WINDOW_SIZE` | 15 on both sides |
| training switch reachability | no runtime module reads `TRAIN_FEATURE_SET` or `FEATURE_SET`; neither is a registered tunable |

The 31-vs-25 gap is BY DESIGN and now proven so rather than assumed: training
keeps the V0 superset under the deliberately different name `TRAIN_FEATURE_SET`
so H.35's controlled comparison stays reproducible, and the six extras are
exactly the columns V1 dropped.

**One defect found:** `ids_gbt_tcn/model_tcn.py`'s docstring said **15-way**.
The code was right, the artifact is 14-way, and the comment was wrong — but
class counts are a documented conflation hazard (16 / 15 / 14 / 5), so it is
fixed and the test now asserts the title line.

### H.88.2 BUILD_PLAN file-reference conformance

Every `path/file.py` named in BUILD_PLAN and FINDINGS was resolved against disk.
**No live reference is broken.** Of the apparent misses:

- Seven appear only in REMOVED/PROPOSED contexts (`train_stage1_gbt.py`,
  `train_stage2_tcn.py`, `evaluate_pipeline.py`, `make_plots.py`,
  `generate_attack_feature_stats.py`, the `*_ground_truth.json` files,
  `common/receive_path.py` — the last being option A, closed in H.81).
- Two were a PATH-RESOLUTION ARTEFACT of the scan, not real:
  `project/build_notebook.py` and `project/ids_training_gbt_tcn.ipynb` both
  exist. **The scan was wrong, not the document.**
- `fl_checkpoint.pt` and `meta.json` are runtime outputs, correctly described.

**Four test files named in BUILD_PLAN no longer exist**, and the record is
uneven about it:

    test_phase10_fl_pytorch.py    RENAMED to test_phase11_fl_pytorch.py
                                  (phase renumbering; coverage intact)
    test_phase3_taxonomy.py       superseded by test_phase6_constants.py's
                                  drift check
    test_notebook_fixes.py        targeted the retired ids_training_v2 pipeline
    test_rf_diagnostic_cell.py    removal IS recorded

Only the last has a removal note. The other three are recorded here rather than
by editing the historical entries, which must stay as written — BUILD_PLAN is a
chronological record, and a claim that was true when made should not be
rewritten to look like it was always true.

### H.88.3 Re-verification of this session's own work

Prompted by an explicit instruction to re-check everything. Three findings, one
of them material.

**1. `make_figures.py` was verified against an original extracted from
`project_v9.rar`.** The H.85 edit had been made through several regex repair
passes and that is a real risk to pre-existing code. Diff: **only the intended
additions**, plus two docstring continuation lines whose indentation had been
stripped — restored — and one `python` -> `python3` in a Run: block, which
matches every other module in `benchmark/`. **No code was damaged.**

**2. The FL-TP transcription was re-derived independently and matches**, but the
first verification script reported a false mismatch because its regex also
caught the ±std column. `test_phase42` now pairs on the ± sign, and additionally
checks the FedAvg baseline grid and the centralised-LSTM row, which it had not.
56 checks, up from 54.

**3. H.86's diagnosis was WRONG and is corrected in place.** See H.86.

### H.88.4 The lesson from H.86, generalised

The first pass changed a SUMMARY figure (§2.4's mean) and left the fourteen
per-class rows beneath it untouched, which made the table internally
inconsistent — a worse state than the stale-but-consistent one it replaced.

**When a summary figure is wrong, regenerate the whole table it summarises.
Do not patch the summary.** `preflight_reproduce.py` now enforces this: it
compares every per-class row in FINDINGS §2.4 against
`our_offline_results.V1_PER_CLASS` and FAILS on any disagreement. Proven by bug
injection — a single altered row is caught and named.

This is the same shape as §24.1's standing lesson. There it was "sweep the axis,
do not argue about it"; here it is "re-derive the table, do not re-read it".
Both are cases of trusting a written number over a computed one.

## H.89 — Krum built the distance matrix twice per round (FIXED)

**Date:** 2026-08-15. `server.py` called `krum_select()` and then
`krum_scores()` on the same inputs, and each rebuilt the full O(n^2) matrix.

    fleet 10   180.1 ms -> 98.0 ms    saved  82 ms/round (46%)
    fleet 20   750.4 ms -> 324.0 ms   saved 426 ms/round (57%)

**H.91.1 CORRECTION — the first figures published here were WRONG by ~8x.**
They read 1485/1430 ms at fleet 10 and 4265/3314 ms at fleet 20, and implied
"1.7-3.9 hours across the recorded rounds". Those were COLD first calls
including numpy/BLAS warm-up, not steady state. The warm medians above (5
repeats after a discarded warm-up) are the honest figures.

The SHAPE of the finding is unchanged and still worth the fix — roughly half of
Krum's cost was being discarded — but the magnitude was overstated, and the
live run is what exposed it: **590 rounds in 600 s against 566 recorded, +4%**.
Saving a real 1.4 s per round on a ~1 s round is arithmetically impossible; the
+4% is exactly what saving ~82 ms looks like. **Benchmark warm, or the number
measures the allocator.**

**Verified number-neutral BEFORE the change**, which is the only reason it was
safe to make: across 12 randomised trials (fleets 5/10/20, mixed benign and
poisoner-scale updates) the single-pass scores matched `krum_scores` to **0.0
absolute error** and `argmin` never disagreed with `krum_select`'s index. Both
functions already ran identical code on identical inputs, so float determinism
makes them bit-equal.

`krum_select_with_scores()` is NEW rather than a signature change: widening
`krum_select`'s return type would be a contract change for a performance fix,
and both originals now delegate to `_pairwise_and_scores()` so exactly one
implementation exists. Measured after: **~2x faster**, identical output.

**The one forward consequence.** Rounds complete faster, so a fixed-duration
cell now fits MORE rounds than §20-§23 recorded. **Round COUNTS are not
comparable across this change; validity RATES and selection outcomes are.**

## H.90 — per-sender IDS state was never evicted (FIXED)

Every distinct `sender_id` left permanent state in five parallel maps
(`_windows`, `_last_msg_id`, `_window_version`, `_numeric_memo`, and the online
feature engine). `reset_sender()` existed but only ran on an explicit reset.

**Measured: 6.53 KB retained per distinct sender.**

    shipped default (2 attackers x 300 phantoms)     600 senders     3.8 MB
    full phantom pool available in highway_7/Test  44,408 senders   283.2 MB

Harmless as shipped — but H.79 made the sender count **attacker-chosen**, so
this is the amplification vector §23.10 flagged as a caveat, now quantified.

**A COUNT bound, deliberately not an idle timeout.** A timeout could evict a
live but slow sender mid-run, emptying its Stage 2 window and turning a named
verdict into `unknown` — precisely the H.60 defect, which cost naming
1.3% -> 37.9%. A count bound only acts when the sender count exceeds it.

**The default cannot fire in any recorded configuration.** Measured maximum
distinct senders at one receiver: **2-17** across the six sweep cells (fleet
size caps it) and **148** in the multi-identity Sybil run. `2048` is more than
ten times the worst observed, so FINDINGS §20-§23 are unaffected.

Eviction is LRU (least recently HEARD FROM, not oldest-inserted) and routes
through `reset_sender()` so all five maps are cleaned by ONE code path — five
maps drifting apart is exactly how a partial reset becomes a stale-window bug.
`0` disables eviction. Tolerant of a plain `dict` for `_windows`, because
several tests build the engine via `__new__` (the H.38/H.47 lesson).

`IDS_MAX_TRACKED_SENDERS` is a fully registered tunable — registry, compose and
`.env` with one default, read with the `or`-form (H.75.10), and added to
`preflight_reproduce.MEASURED_UNDER` so lowering it below the fleet size cannot
happen silently.

## H.91 — the remaining audit items, and the consolidation check

**Stale "stub" comments (3).** `redis_channels.py` and `attacker.py` still
described the crypto as a stub, contradicting a non-negotiable in CLAUDE.md
("Real cryptographic operations only... no longer a stub"). Comments only — but
a reviewer reading "stub" beside AES-256-GCM will ask whether the crypto is
real. Corrected.

**`build_notebook.py` BOM removed** and a header note added: its output is a
BUILD ARTIFACT that had gone stale — the committed copy was missing H.53's
`DT_SENDER_CLIP_MIN/MAX`, i.e. it had not been rebuilt since that change.
Regeneration is idempotent (identical md5 twice) and does NOT retrain anything;
but anyone who RETRAINS from the regenerated output gets a model trained WITH
clipping, which is not the shipped model. That warning is now in the file.

**`RELATED_WORK_FOR_PAPER.md` carried the superseded H.86 explanation** — it
still said the old figure was one "that no current combination reproduces",
which was the FIRST, WRONG diagnosis. Corrected to the real cause (a stale §2.4
table), and its assertion count updated 54 -> 56.

**Consolidation, verified rather than assumed.** Every environment variable read
anywhere in `common/`, `vehicle/`, `attacker/` and `fl_server/` resolves to a
registry entry — **zero undeclared**, across 65 settings. The one new tunable
added by these fixes went through the same three-copy path and
`tests/test_phase35_runtime_config.py` proves registry, compose and call site
agree. There is no constant in this project that must be changed in two places.

`tests/test_phase45_krum_single_pass_and_lru.py` (33 checks).
Suite: **42 files, 1,163 checks, 0 failed.**

## H.91.1 — the smoke run after the five fixes, and a correction it forced

**Date:** 2026-08-15. 8 vehicles + 2 attackers, 600 s, post-fix build.
Log: `smoke_postfix.log`.

### Everything checked came back clean

    LRU evictions                    0      (bound 2048 vs ~9 senders)
    Stage 2 TRAIN-mode errors        0      (H.56 guard silent)
    replay/skew discards             0
    tracebacks / unhandled errors    0
    Stage 1 operating point          0.9950 [source: IDS_STAGE1_THRESHOLD]
    duplicate collapses              0      (independent attackers — correct)
    crypto                           16 escalations / 16 reverts, symmetric
    verdicts                         5,250, precision 1.0000, ZERO false positives
    Krum                             583/590 valid (98.8%), 7 tied, 0 degenerate

The only ERROR lines other than the seven ties are the FL attack detector
naming **both** attackers as persistent poisoners — a positive result.

**The run is NOT the §20.1 cell** and must not be compared as one: it used the
default `ATTACK_MODE=random` (6 classes drawn, including
`trafficCongestionSybil`) where the sweep pins 4. Lower verdict count (5,250 vs
7,482) and slightly lower exact naming (0.946 vs 0.969) follow from the mix,
not from the fixes.

### The correction the run forced

**H.89's published speed-up was wrong by ~8x.** It claimed 1485 ms + 1430 ms at
fleet 10 and "1.7-3.9 hours across the recorded rounds". Those were COLD first
calls including numpy/BLAS warm-up. Warm medians (5 repeats after a discarded
warm-up):

    fleet 10   180.1 ms -> 98.0 ms    saved  82 ms/round (46%)
    fleet 20   750.4 ms -> 324.0 ms   saved 426 ms/round (57%)

**The live run is what exposed it.** 590 rounds in 600 s against 566 recorded is
**+4%** — exactly what saving ~82 ms on a ~1 s round looks like. A real 1.4 s
saving would have produced far more rounds; the arithmetic never worked.

Corrected in `krum.py`, BUILD_PLAN H.89 and FINDINGS §27.1. The finding stands —
roughly half of Krum's cost was genuinely being discarded, and the fix is still
worth having — but the magnitude was overstated because the benchmark was not
warmed.

**The lesson, alongside §24.1's "sweep the axis":** *benchmark warm, or the
number measures the allocator.* This is the same failure shape as the s=0.037
parity prediction and the stale §2.4 table — a number produced by the wrong
instrument and then trusted.

### One number that moved, and it is NOT a regression

Krum validity **94.2% recorded -> 98.8%** (ties 33 -> 7). Ties are the H.51
broadcast-convergence effect between benign clients and are stochastic per run;
this run also used a different attack mix, which H.51 established changes tie
behaviour. **Not attributable to the fixes** — the Krum change is bit-identical
by construction and by test — and not a claim to make from a single cell.

## H.92 — the documentation currency pass

**Date:** 2026-08-15. Every document scanned against the code, not read by eye.
`tests/test_phase46_doc_currency.py` (27 checks) makes the scan permanent.

### H.92.1 What was stale

A scan that recomputes live values (settings count, suite size, the CaTch
headline) and greps for retired language found **19 hits across five
documents**. Eight were genuinely stale:

| where | was | now |
|---|---|---|
| CLAUDE.md x2 | "that path has still never fired outside the test suite" | it fired in H.82, 255/255 rounds |
| FINDINGS §19 table | "61 settings" | 65 |
| BUILD_PLAN H.75.6 | "61 settings" | 65 |
| BUILD_PLAN H.41 | "better on 12 of 14; mean 0.771" stated as a live result | prefixed AS RECORDED AT THE TIME with the H.86 correction |
| BUILD_PLAN H.77.5 | coordinated poisoning listed as open | RESOLVED by H.82 |
| BUILD_PLAN H.78 | "IMPLEMENTED, NOT YET RUN" | RUN, see H.82 / §23 |
| BUILD_PLAN H.79 | "IMPLEMENTED, NOT YET RUN" | RUN, see H.82.5 / §23.6 |
| BUILD_PLAN H.78.1 | "had never fired outside the test suite" | qualified AT THE TIME OF WRITING |

The remaining eleven are **correction notices that quote the old figure in order
to correct it** — H.86, H.91.1, §26.1, §27.1. Those must stay: a project whose
corrections are load-bearing cannot forbid the superseded number outright.

### H.92.2 Two documents were badly out of date

**The top-level `README.md` was from PHASE 2** and had been wrong for months —
it described `best_ids_model.keras` and `feature_scaler.pkl` (TensorFlow was
removed in Phase 10), a `[STUB] crypto_switch.py` (real since Phase 8),
`client_stub.py` and `validate_member_a.py` (both gone), `feature_stats.json`
(deleted), "4 attack modes" (the synthetic generator is retired), and
"fl_server — not yet created". **It is the first thing a reader opens.**
Rewritten from scratch.

**`benchmark/METRICS_FOR_PAPER.md` predated H.77 entirely** — no
majority-Byzantine, no coordinated poisoning, no multi-identity Sybil, and no
CaTch headline at all. A new §10 adds all four with their quoting rules, and the
defensible-claims list grows from 7 to 10.

`benchmark/README.md` listed 7 of 20 modules and still called it "the three base
papers" (it has been six since H.41). Rewritten: every module on disk is now
listed, grouped by entry point / data module / log analysis / diagnostic.

### H.92.3 The guard, and the one thing it must NOT do

`test_phase46_doc_currency.py` recomputes the settings count, the suite size and
the CaTch headline from code, then diffs them against the documents.

**The subtle part is [4].** Forbidding a superseded figure outright would make
it impossible to record why it changed, and this project's value is largely in
those records. So the rule is "old value AND a correction marker within 700
characters", not "old value never".

**And [1] is scoped deliberately.** Only CURRENT-STATE documents (CLAUDE.md,
README.md) must match the live suite size. BUILD_PLAN and FINDINGS are
CHRONOLOGICAL: "34 files, 931 checks" inside an H-entry is a true statement
about that date, and rewriting it would forge the record. The first version of
this test failed on seventeen such entries, which is how the distinction got
made explicit.

Suite: **43 files, 1,199 checks, 0 failed.**

## H.93 — pre-report verification, and the tables/figures pack

**Date:** 2026-08-15. Preparation for the written report: every quotable number
re-verified against its ORIGINAL SOURCE, then the full table and figure set
generated from the data modules.

### H.93.1 Verification against sources, not against other documents

The currency scan (H.92) compared documents to each other and to a few live
values. This went further: **61 numbers re-derived from the raw logs and
shipped artifacts, 0 mismatches.**

| block | verified against | result |
|---|---|---|
| all six sweep cells | `fullsweep/sweep_h75_baseline/*.log`, re-parsed | verdicts, FPs, precision, Krum rounds and validity all EXACT |
| strength curve | `fullsweep/sweep_strength/*` | round counts exact |
| majority Byzantine §21 | `majorityByzantine/*.txt` | 186 rounds, 186 valid, 1 distinct id, honest 189.2929, poisoner-min 255.8590 — all exact |
| coordinated + Sybil §23 | `coordi_sybil/*.txt` | 255 DEGENERATE, 283 TIED, 0 selected, 0 checkpoints, 1,209 verdicts, 162 phantoms, pair distribution 374/230/125 — all exact |
| offline model metrics | `model/combined_pipeline_metrics_*.json` | accuracy 0.9563, macro 0.7782, weighted 0.9458 EXACT; **all 16 per-class F1 exact**; FINDINGS §2.4 table EXACT against the artifact |
| PQC sizes | `crypto_benchmark.json` vs Rathweg Table 1 | public/private keys exact |

### H.93.2 The one real gap it found: WHICH operating point

`combined_pipeline_metrics_*.json` records
`stage1_threshold_used = 0.9680881389992032`. **Every offline number — the
CaTch comparison, the per-class F1 table, the confusion matrix — is at Stage 1's
CALIBRATED threshold 0.9681. Every runtime number (§20-§23) is at 0.9950.**

Those are two operating points on one model, so an offline F1 and a runtime
detection rate are NOT two measurements of the same quantity. The distinction
existed in scattered FINDINGS lines but was **absent from the data module and
from both paper-facing documents** — i.e. absent everywhere the report would
have picked numbers up.

Now stated in `our_offline_results.py` (so it travels with the values),
`METRICS_FOR_PAPER.md` and `RELATED_WORK_FOR_PAPER.md`. **This project's
headline comparison is an OFFLINE result at 0.9681** and the report must say so.

### H.93.3 `benchmark/make_tables.py` — 14 tables, generated

Companion to `make_figures.py`, and written for the same reason: **a table that
is TYPED is a table that drifts** (H.86 lost ten of fourteen rows that way).
Every value is read from a data module or a shipped artifact.

    T1  offline headline, V0 vs V1        T8   majority Byzantine
    T2  per-attack F1 vs CaTch            T9   coordinated poisoning
    T3  Extension-vs-NextGen difficulty   T10  multi-identity Sybil
    T4  the four class counts             T11  the consequence gate grid
    T5  the feature contract              T12  PQC sizes vs Rathweg Table 1
    T6  penetration x fleet sweep         T13  PQC timings vs their Fig. 1/2
    T7  Byzantine margin vs magnitude     T14  the six papers, comparability

Each carries its provenance tag, its caveat, and — where a reference paper has
an equivalent — a pointer to WHICH of their tables it should be read against.
Output: `benchmark/results/TABLES.md`.

**Six figures** are current: fig1/fig2 (crypto, in Rathweg's presentation
style), fig3 (Stage 1 operating point), fig6/fig7/fig8 (per-class vs CaTch,
strength curve, penetration grid).

One naming detail worth recording: the IDS/FL figures are numbered from **6**
because `fig3_threshold_operating_point.png` already existed from
`threshold_analysis.py`. Two tools writing one filename would silently
overwrite each other.

---

## H.94 — the deep table pack, and a wrong published number it caught

**2026-08-16.** Asked for more detailed tables for the report, and more tables
comparing this work against the reference papers. Building the second
implementation of a figure is what found the defect below — which is the whole
argument for generating tables rather than typing them.

### H.94.1 THE DEFECT — the five-family collapse swapped two classes

**Published:** `collapsed accuracy 0.9566 | macro F1 0.8485 | weighted F1
0.9519`, with `SpeedFalsification` at support 35,365 and `DoS_Sybil` at 27,076
(BUILD_PLAN H.75.2, FIX_PACKAGE_H75 section 5.1, CLAUDE.md).

**Correct:** `accuracy 0.9573 | macro F1 0.8491 | weighted F1 0.9530`, with
`SpeedFalsification` 33,582 and `DoS_Sybil` 28,859.

**Cause.** `benchmark_ids.py` collapsed the confusion matrix by re-indexing it
with `CLASS_NAMES`. The matrix is indexed by the ARTIFACT's own `labels`, and
the two lists are not in the same order:

    artifact labels   ... suddenStop, timeDelayAttack, zeroSpeedReport,
                          trafficCongestionSybil
    CLASS_NAMES       ... suddenStop, timeDelayAttack, trafficCongestionSybil,
                          zeroSpeedReport

So `zeroSpeedReport` (6,217 rows, a SpeedFalsification class) was collapsed into
`DoS_Sybil`, and `trafficCongestionSybil` (8,000 rows, DoS_Sybil) into
`SpeedFalsification`. The arithmetic confirms it exactly: 35,365 - 6,217 + 8,000
= 33,582 in one direction and 27,076 + 6,217 - 8,000 = 28,859 in the other.

**Why the artifact wins.** Its confusion-matrix row sums match the per-class
supports the same file carries, for all sixteen classes, under ITS order and not
under the `CLASS_NAMES` order. Verified row by row.

**Why nothing caught it.** The headline moved by 0.07 pp, which is invisible.
The per-family table is where it was obvious, and no test recomputed it. The
frozen-contract drift tests check that `CLASS_NAMES` is defined once and that
consumers re-export the same object — they cannot check that a THIRD-PARTY
artifact was written in the same ORDER.

**Fix.** `benchmark_ids.py` now reads the artifact's `labels`, prints a note
when the order differs from `CLASS_NAMES`, and REFUSES to collapse if the two
are not permutations of each other.

**Caught by** an independent second implementation in `make_tables.py` that read
the artifact's own labels and disagreed with the first. **This is the second
time a second implementation has caught a wrong published number** — H.86 was
the first. Both were numbers small enough to look plausible.

### H.94.2 Two stale cross-references, both to the SUPERSEDED model

- `sweep_results.CAVEATS` told the reader to use Stage 1 Test recall **0.7252**
  in place of the runtime recall that is not derivable. That is **V0's**; the
  sweep ran on V1, whose figure is **0.7172**.
- `METRICS_FOR_PAPER.md` section 6 states the Roy et al. comparison from **V0**
  (accuracy 94.59%, the V0 Stage 1 line) while `benchmark_ids.py` computes it
  from V1 (94.37%). Same comparison, two model versions, two documents.

Neither changes a conclusion — the Roy result is MIXED under both — but a report
quoting both documents would contradict itself.

### H.94.3 A provenance problem in the crypto latencies, REPORTED not resolved

**Three crypto latency records exist and no two agree** (T40):

    results/crypto_benchmark.txt    60 iters   FALCON-512 sign  9.648 ms
    results/crypto_benchmark.json    5 iters   FALCON-512 sign  5.998 ms
    FINDINGS 4.3 / METRICS 4        60 iters   FALCON-512 sign  7.709 ms

The FIGURES and the generated tables read the JSON; the two paper-facing
documents quote a third set. **All SIZES agree everywhere**, and so does every
qualitative conclusion — escalation costs one to two orders of magnitude in
signing latency and 3.3x in bandwidth, verification is CHEAPER in secure mode,
and the KEM is negligible in both. FALCON signing is rejection-sampling based
and genuinely variable (15.9 / 16.3 / 20.8 / 25.4 ms measured for the identical
operation on one host), and a 5-iteration sample cannot pin it.

**Not resolved, deliberately.** The fix is one re-run of `benchmark_crypto.py`
at 60+ iterations writing both artifacts, then regenerating figures and tables
and updating FINDINGS 4.3 and METRICS 4 from it — but it must run on the
recorded host class, and it changes every `[M]` crypto latency in the paper.
**That is a decision, not a defect.** Recorded in `project_record.py` and
printed as T40 so a reader cannot mix two records in one sentence.

### H.94.4 `benchmark/project_record.py` — the prose-only measurements

Third member of the transcription family, after `our_offline_results.py` and
`sweep_results.py`. Everything the report needs that was previously only inside
a FINDINGS paragraph: runtime per-class detection and naming, the
false-positive characterisation and its SHAP attribution, the dt_sender skew,
the thread and inference study, the refuted hypotheses, the corrections log,
the defect log with the runs each one voids, the limitation register, the
experiment register, and the validation evidence.

**A number that exists only inside a paragraph cannot be checked by a test,
cannot be regenerated into a table, and drifts silently.** That is H.86's
mechanism, and this closes the rest of it.

### H.94.5 The pack — 40 tables in eight parts

`make_tables.py` grew from 14 tables to **40**, organised into parts with a
generated contents. The index is built from the headings the body actually
emitted, so an entry cannot drift from the table it points at.

    A  headline + like-for-like     T1-T5
    B  the offline model in detail  T15-T19   cascade, per-class, V0->V1,
                                              family collapse, error budget
    C  the runtime system           T6, T20-T22, T11
    D  federated learning           T7-T10, T23 (Krum's structural limits)
    E  cryptography                 T24-T27, T12-T13 (modes, primitives,
                                              feasibility, FALCON vs Dilithium)
    F  vs the reference papers      T28-T32
    G  negative results             T33-T37, T40
    H  reproducibility              T38-T39

**The new comparison tables, and what each is for:**

- **T28** puts BOTH of Roy et al.'s columns beside ours — the balanced 0.887 and
  the natural-distribution 0.734. Ours are natural-distribution numbers, so the
  like-for-like is their 0.734 column, and neither may be quoted without saying
  which.
- **T29** is the FL-TP penetration x fleet grid side by side, including their
  **FedAvg** column, which collapses to 0.160-0.190 past 50% penetration. Their
  metric stays in its own columns and never appears beside ours.
- **T30** is CaTch **per scenario** rather than per mean. Against their BEST
  scenario per attack — the most hostile framing available, since their
  thresholds were tuned per scenario and ours is one global operating point —
  this work is still better on **12 of 15**. That is the answer if a reviewer
  objects that comparing against a mean flatters us. The three losses are
  `timeDelayAttack`, `positionMirroring` and `constantPositionOffset`, all
  Stage 1 recall failures.
- **T31** is the capability matrix: every novelty claim here is a claim about a
  COLUMN COMBINATION that no row satisfies.
- **T32** is the scoreboard: every headline number, what it may be compared
  against, and the verdict — including the four that may not be compared at all.

**T19 is the most useful new internal table.** It splits the error budget by
KIND: roughly four in five errors are Stage 1 misses, not Stage 2 misnamings.
That single ratio is the argument for where any further work would go.

---

## H.95 — the figure pack, four more paper comparisons, and the re-run question

**2026-08-16.** Ten new figures and four new comparison tables, plus a written
answer to "does anything need re-running". Same rule as H.94: every value is
read from a data module or a shipped artifact.

### H.95.1 Ten new figures

`make_figures.py` grew from six to **sixteen**. Numbering continues from 9;
fig3-fig5 remain reserved (`threshold_analysis.py` owns fig3).

    fig9_error_budget            the error budget by KIND, and which classes
                                 Stage 1 misses          T15/T19
    fig10_confusion_matrix       the 16x16 confusion, row-normalised   T16/T19
    fig11_catch_scenario_spread  CaTch's per-scenario RANGE vs our single
                                 global operating point        T30
    fig12_fltp_protocol          the shared protocol, two panels        T29
    fig13_crypto_escalation      escalation decomposed by primitive + wire  T24
    fig14_hardware_feasibility   projected core load, 4 targets, each mode at
                                 ITS OWN cadence               T26
    fig15_dt_skew                the train/serve clock skew behind L10  T37
    fig16_thread_study           Stage 2 latency vs thread count
    fig17_krum_separation        honest vs poisoner scores in all three FL
                                 regimes, including the one Krum LOSES  T7/8/9
    fig18_sybil_gate             the consequence-gate cliff             T11

**The three that earn their place hardest:**

- **fig9** — 85.2% of all errors are Stage 1 misses and 5.2% are Stage 2
  misnamings. One picture that says the naming stage is not the bottleneck.
- **fig11** — CaTch's four per-scenario values drawn as a RANGE with their best
  marked, against our single point. It pre-empts the reviewer who objects that
  comparing against a mean flatters us: against their BEST scenario per attack
  we are still better on 12 of 15.
- **fig17** — the only chart that shows the case Krum loses. Coordinated
  poisoners sit at EXACTLY 0.0000 against the honest client's 189, so on a log
  axis they are drawn as a floor marker with a label, never as a short bar that
  would imply a small positive score.

### H.95.2 Chart conventions, fixed once

Adopted for the whole pack and worth recording because they are the difference
between a figure that survives review and one that does not:

- **Single axis, always.** Where two measures cannot share a scale they get two
  PANELS — never two y-axes. fig12 is the case that forced it: FL-TP's
  ordinal-tolerance accuracy and our detection precision on one axis would be
  the dual-axis mistake wearing a disguise.
- **Categorical colour in FIXED SLOT ORDER, never cycled**, capped at three
  series. Validated for colour-vision deficiency rather than eyeballed: worst
  all-pairs CVD dE 9.2, worst normal-vision dE 24.0, on a white surface. Slot 3
  sits below 3:1 contrast, so every chart using it carries direct labels.
- **Status colours (red/green) are reserved for status.** fig11's connector was
  initially green/red for better/worse and is now neutral — the GEOMETRY already
  says which side won, and a status hue doing a series job is a category error.
- **The caveat is ON the image.** Every figure carries a one- or two-line
  caption, because these travel into a paper and a slide deck separately from
  their table.
- **Render and LOOK at it.** Six of the ten needed a layout fix that no
  validator would have caught: an overflowing in-bar label, a legend sitting on
  a bar, threshold labels colliding, a "SHIPPED" marker landing one row off the
  cell it marked, and two captions running off the page.

### H.95.3 Four more comparison tables

    T41  vs Gurjar et al.   design side by side — the closest FL-VANET work
    T42  vs VeMisNet        and why its 99.81% is not a target
    T43  the three VeReMi datasets, and who used which
    T44  which metrics each work can report, and which it cannot

**T43 is the one to read first.** Half the comparability confusion in this
literature is one word doing three jobs: *original VeReMi* (5 attacks, one
falsification family), *VeReMi Extension* (~20 attacks) and *VeReMi NextGen*
(15 attacks, five families, 3D, four scenarios) are three different datasets.
FL-TP and Roy use the first, Gurjar and VeMisNet the second, this work the
third.

**T44 is the honest one.** It lists which metrics each work CAN report, and two
cells in our own column say NO: runtime recall is structurally not derivable,
and no automotive hardware figure was ever measured. It also shows the one row
nobody else has — a confusion matrix — which is what makes T18, T19 and fig9
possible at all.

### H.95.4 THE RE-RUN QUESTION — one item, and it is a decision

**Nothing in the IDS, FL, detection or comparison set needs re-running.** Every
figure and table reads a data module or a shipped artifact; regenerating the
whole pack is two commands and about ten seconds, with no Docker, no dataset and
no GPU.

**One item does: the crypto latency benchmark (T40).** Three records exist and
no two agree, and the FIGURES now read one of them while FINDINGS 4.3 and
METRICS 4 quote another:

    results/crypto_benchmark.txt    60 iters   FALCON-512 sign  9.648 ms
    results/crypto_benchmark.json    5 iters   FALCON-512 sign  5.998 ms
    FINDINGS 4.3 / METRICS 4        60 iters   FALCON-512 sign  7.709 ms

The shipped JSON is a **5-iteration** run, and FALCON signing is
rejection-sampling based and genuinely variable (15.9 / 16.3 / 20.8 / 25.4 ms
for the identical operation on one host). Five samples cannot pin that.

    python3 benchmark/benchmark_crypto.py --iterations 200 \
        --json benchmark/results/crypto_benchmark.json \
        | tee benchmark/results/crypto_benchmark.txt
    python3 benchmark/target_model.py
    python3 benchmark/make_figures.py
    python3 benchmark/make_tables.py

**Why it is a DECISION and not a task.** It must run on the host class the
existing numbers were measured on, and it changes every `[M]` crypto latency in
the paper — fig1, fig2, fig13, fig14, T13, T24, T25, T26, FINDINGS 4.3 and
METRICS 4 all move together. Sizes do not move, and no qualitative conclusion
moves: escalation is one to two orders of magnitude in signing latency and 3.3x
in bandwidth, verification is CHEAPER in secure mode, and the KEM is negligible
in both, in all three records.

**Everything else is explicitly NOT needed**, and the reasons are worth
recording so the question is not re-asked:

| candidate | needed? | why |
|---|---|---|
| the six-cell sweep | **no** | logs on disk; `sweep_results.py` transcribes them; re-running changes the draw and breaks comparability with 20-23 |
| majority Byzantine, coordinated, Sybil | **no** | same |
| offline model metrics | **no** | shipped artifacts in `model/`; the confusion matrix is re-read on every table build |
| the five-family collapse | **no** | recomputed from the artifact at build time (H.94) |
| `dt_reference.json` | **no** | already computed; needs the 15 GB dataset if ever redone |
| the blacklist grids | **no** | replayed offline from captured logs |
| `threshold_analysis.py` / fig3 | **no** | reads the shipped Stage 1 artifact |
| a fresh Docker run | **no** | the H.91.1 smoke run already validated the current build; a new run would be a different experiment, not a better measurement of the recorded one |

---

## H.96 — the median/mean split, and provenance on every crypto record

**2026-08-16.** Two changes to the crypto benchmark path, both made BEFORE the
re-run so it lands in one pass.

### H.96.1 The split — median for cost, mean for load

FINDINGS 4.3 has said *"quote a median over a long run and say so"* since it was
written. Every consumer read `mean_ms`. The documents and the tooling disagreed.

**Resolved as a SPLIT, not a global switch**, because the two statistics answer
different questions and both are right for the one they answer:

| claim | statistic | who |
|---|---|---|
| "a message COSTS x" | **MEDIAN** | `make_tables.py` (T13, T24, T25), `make_figures.py` (fig1, fig2, fig13) |
| "sustained LOAD is y" | **MEAN** | `target_model.py`, `constrained_sim.py` (feeds T26, fig14) |

**Total CPU time over N messages is N x the MEAN, by definition.** A median in
the load model would silently understate load, and the load model is what the
hardware-feasibility projection rests on. Both call sites now carry a comment
saying so and telling a future reader NOT to "make it consistent" — the
difference is the point.

**Why median for the cost tables.** FALCON signing is rejection-sampling based,
so its distribution has a heavy right tail: the mean chases outliers and the
median converges fast. Measured spread on the shipped 5-iteration artifact,
mean -> median: ECDH keygen -12.9%, FALCON-512 keygen -8.2%, FALCON-512 sign
-4.9%, E2E normal verify -18.5%. The escalation headline moves **43x -> 42x**.
Nothing reorders and no conclusion changes.

There was already a precedent in the codebase doing this correctly for the same
stated reason: `constrained_sim.measure_anchor_now()` uses a median *"because
FALCON signing is rejection-sampling based and genuinely varies run to run."*

### H.96.2 Provenance capture — the actual cause of T40

Three crypto latency records existed and **none recorded the machine, the date
or the sample count in a machine-readable place**, so when they disagreed there
was no way to adjudicate and the disagreement had to be reported unresolved
(FINDINGS 29.3 / T40).

`benchmark_crypto.py` now prints and stores a `_meta` block: UTC timestamp,
host, platform, machine, processor, Python version, iterations, warm-up count.
`make_tables._crypto_provenance()` renders it under every crypto table, and for
a record written BEFORE this change it prints, in bold, that the record does not
name the machine it ran on. The current artifact therefore advertises its own
weakness until the re-run replaces it.

**A latency is meaningless without the machine it was measured on.** This costs
nothing and closes the class.

### H.96.3 Adjudication rule for the incoming run

Recorded in advance so the decision is not made after seeing the numbers:

- The new run is adopted **as a whole** or rejected **as a whole**. Rows are
  never mixed between records — that is what produced T40, and doing it
  deliberately would make the crypto table an unciteable max/min over unrelated
  runs.
- Rejection criteria are about VALIDITY, never outcome: a different host class,
  a machine under load, or a `size_validation` block that stops matching
  Rathweg et al. to the byte. **A slower number is not a rejection criterion** —
  crypto latency measures a machine, not the quality of this system, and no
  claim in the paper is "our crypto is fast".
- Superseded records are kept under `benchmark/results/superseded/`, not
  deleted. The record of why a number changed is load-bearing here.
- Every claim the crypto section actually makes survives all three existing
  records unchanged: escalation is 1-2 orders of magnitude in signing and 3.3x
  in bandwidth, verification is CHEAPER in secure mode, the KEM is negligible in
  both, and key sizes match the published parameter sets to the byte.

---

## H.97 — the host venv was never declared (FIXED)

**2026-08-16.** The re-run of H.96 failed on the sweep machine before it
measured anything:

    ImportError: cannot import name 'falcon_512' from 'pqcrypto.sign'

### H.97.1 The cause was structural, not a code bug

`vehicle/`, `attacker/` and `fl_server/requirements.txt` each pin
`pqcrypto==0.3.4`. **There was no host-side requirements file at all.** The
machine that runs `benchmark_crypto.py`, `constrained_sim.py` and every crypto
test therefore had an undeclared, drifting venv, and it had drifted to a
pqcrypto whose module names differ.

Three declarations for the containers, zero for the host. This is the project's
own recurring failure shape — CLAUDE.md's "the setting exists in two places and
the wrong one silently wins", twelve recorded instances — in a variant not seen
before: **the copy that was missing entirely.**

### H.97.2 The fix, in three parts

**`benchmark/requirements.txt` (new).** The host venv, declared. Its crypto pins
MUST equal the image pins, and the file says why: the host tooling MEASURES what
the containers RUN. Audited against every host entry point — the file covers
pqcrypto, cryptography, PyNaCl, numpy, matplotlib, pyarrow and pandas, which is
exactly the closure of what `benchmark_crypto`, `constrained_sim`,
`make_figures`, `threshold_analysis`, `dashboard` and `dt_reference` import.
Nine other tools are stdlib-only and were confirmed so.

**`benchmark_crypto._check_crypto_env()` (new).** Refuses to run unless the
installed pqcrypto equals the pin and all four modules import. It prints the
installed version, what `pqcrypto.sign`/`pqcrypto.kem` ACTUALLY provide, and the
install command. `constrained_sim.py` calls the same guard at both of its
FALCON-measuring entry points.

**DELIBERATELY NOT TOLERANT.** Probing for `falcon512` / `falconpadded512` and
carrying on would have been a two-line "fix" and would be worse: the benchmark
would measure a DIFFERENT library from the one the containers run, produce a
number that looks valid, tag it `[M]`, and describe something this system does
not ship. **A crash is the correct behaviour here.** `test_phase47` asserts the
absence of a fallback, reading the code with docstrings stripped — its first
version failed on the guard's own docstring, which names the alternative
spellings precisely in order to reject them.

### H.97.3 Library versions now travel with every crypto record

H.96 added the machine to `_meta`; this adds the **library versions**. Two
records from the same host under different pqcrypto builds are not comparable
either, and that is very likely part of why the three existing crypto records
disagree (FINDINGS 29.3 / T40) — none of them records which stack produced it.

### H.97.4 `tests/test_phase47_host_env.py` (new, 25 checks)

  [1] a host-side requirements file exists at all
  [2] every crypto pin equals the pin in all three image requirements
  [3] `benchmark_crypto.PINNED_PQCRYPTO` agrees with all four files
  [4] the guard REFUSES rather than adapting, and names the fix
  [5] if the crypto stack is installed on this host, it is the pinned one

Check [5] SKIPs cleanly where pqcrypto is absent, so the suite still runs on a
machine that only does analysis.

**Suite: 44 files, 1,227 checks.**

---

## H.98 — the crypto re-run, and what it actually settled

**2026-08-16.** The re-run landed. It resolved T40, and the answer was not
"one of the three records was right".

### H.98.1 The run

| | |
|---|---|
| machine | **Harsha-3** (Linux WSL2 x86_64) — **the sweep machine** |
| measured | 2026-08-16T15:48:11Z |
| iterations | 200, after 3 warm-up calls per operation |
| libraries | pqcrypto 0.3.4 (the pin), cryptography 50.0.0, PyNaCl 1.6.2 |
| statistic reported | MEDIAN (H.96 split) |

Clean run, no warnings. The operator created a fresh venv and installed
`benchmark/requirements.txt` — which is what H.97 was for.

### H.98.2 The diagnosis: it was the HOST all along

The new record is **2-2.5x faster on EVERY primitive, uniformly**, while every
key size and both wire payloads are **byte-identical** to the previous record.

**A uniform speed-up with identical sizes is a different MACHINE, not different
code.** That single observation resolves a disagreement that had been recorded
as unexplained: the three legacy records were measured somewhere else, and none
of them said where.

**They cannot have come from the sweep machine.** It could not import FALCON at
all until H.97 — its virtualenv was undeclared and had drifted off the pinned
`pqcrypto`. No crypto record had ever been produced on it before this one.

**What made this resolvable was provenance, not precision.** H.96 put host,
platform, CPU, timestamp and sample count into every record; H.97 added library
versions. A fourth number would have been just a fourth number without them.

### H.98.3 The benefit nobody was looking for

**The crypto latencies and the runtime detection numbers now describe the SAME
machine for the first time.** Every figure in FINDINGS 20-23 came from
Harsha-3; the crypto section did not, and nothing recorded the fact. That is a
coherence problem the paper would have carried silently.

### H.98.4 Adopted whole, per the rule written down in advance

H.96.3 fixed the adjudication rule BEFORE the numbers were seen. Applied:

* **Validity: PASS.** Sizes match Rathweg et al. to the byte; FALCON sign
  sd/mean is 6.7%, so the machine was quiet; pqcrypto is the pin.
* **Adopted as a whole.** No row was mixed between records. The three legacy
  runs are retained under `benchmark/results/superseded/` together with the
  console log.
* **NOT adopted for being faster.** A latency measures a machine, not the
  quality of this system, and no claim in this work is "our crypto is fast".

### H.98.5 What moved, and what did not

**Headline changes:** FALCON-1024 sign 13.27 -> 5.51 ms; E2E secure send
12.86 -> 5.72 ms; E2E normal send 0.307 -> 0.110 ms.

**The escalation ratio widened, 42x -> 52x** on the send path, because ECDSA
benefits more from the faster core than FALCON does. That is a property of the
host, not a regression, and it is the reason the ratio must never be quoted
without its definition — see below.

**A definition ambiguity found and fixed.** The escalation ratio was being
reported two different ways: the SEND-PATH ratio (52x) and the ROUND-TRIP
ratio (23x, what a vehicle actually pays per message exchanged). Both are
correct; printing one unlabelled invites the reader to assume the other.
FINDINGS 4.3, METRICS 4 and table T24 now print all three (send, round trip,
bandwidth) side by side.

**What never moved, across four runs, two machines and three sample sizes:**
every key and signature size, both wire payloads, and every qualitative
conclusion — escalation costs orders of magnitude in SIGNING, verification is
CHEAPER in secure mode, the KEM is negligible in both. **The disagreement was
always about the host, never about the system.**

### H.98.6 A corroboration RETIRED, in four documents

The S32G bracket carried a supporting sentence: *our measured Kyber768
(0.200/0.187/0.071) lands on Paper 3's RPi4 column (0.17/0.21/0.24), so this
build already behaves like an A-profile core.* On the new host ML-KEM-768 is
**0.031/0.034/0.042 — about 5x FASTER than RPi4**, and the coincidence is gone.

**The bracket is unaffected**: it is derived from Paper 3's OWN RPi2 and RPi4
columns via integer-IPC x clock, and our x86 numbers were never an input. What
the sentence actually showed was that ONE host happened to sit at RPi4 speed on
ONE code path.

**That is the more useful lesson, and it is why the sentence is retired rather
than updated:** an agreement that holds on one machine and vanishes on the next
was never evidence. Marked in FINDINGS 8.1, METRICS 5.3, benchmark/README and
`paper3_reference.py`, each saying explicitly **do not restate it with the new
numbers**. BUILD_PLAN keeps the original with a superseded marker.

### H.98.7 Also corrected while regenerating

* MODE_SECURE wire size in FINDINGS 4.5 and METRICS 9 said **6,509 B**, from a
  retired run. Every record since measures **6,542 B**. Five datagrams at a
  1500 B MTU either way; the MTU conclusion is unchanged.
* FALCON-512 signature range 654-657 -> 654-658 (the new record measures 658).
* fig1/fig2 labelled our column "x86_64 laptop" as a hardcoded string. It now
  reads the host from `_meta` and renders **Harsha-3 (x86_64)**.
* fig13's value labels rendered the AEAD row as "0.000" on the faster host
  (4e-4 ms at 3 decimals). Adaptive precision below 0.01 ms.

**Suite: 44 files, 1,227 checks.** All 16 figures and 44 tables regenerated
from the new artifact.

---

## H.99 — the three schematic figures

**2026-08-17.** PAPER_OUTLINE Part D listed five gaps; the first three were
figures that do not yet exist and are drawing work rather than measurement.
All three are now generated by `make_figures.py`, so they rebuild with
everything else and cannot drift from the numbers written on them.

    fig19_architecture    what is CENTRAL and what is not
    fig20_pipeline        the receive path, annotated with the error split
    fig21_threat_model    the adversary by surface, with the outcome on each

### H.99.1 The rule these are held to

These are the only figures in the project that are not plots of measured data.
**A schematic earns its place by showing a MECHANISM the prose cannot state
compactly, never by decorating a section.** Each therefore carries real measured
numbers at the points where a reader would otherwise ask "how much?":

* fig19 — nothing numeric; its job is the central/decentral split, which is the
  design's central claim and the one prose keeps under-selling.
* fig20 — **85.2% of errors at the Stage 1 gate against 5.2% at Stage 2
  naming**, 231,461 missed attacks, 79.8%/92.7% naming, 1.6-1.7 ms Stage 2.
  This is the figure that reframes the detection story, and without those
  numbers it would say nothing the prose cannot.
* fig21 — the measured outcome on each of the three surfaces, including
  **MIXED** on the FL surface, because a threat model that reported only
  successes would hide the case where the defence is defeated.

### H.99.2 A layout defect worth recording

The first draft hand-tuned every box height and **every box overflowed its
text**. Fixed by deriving height from content: `_box()` is anchored at its TOP
edge and computes `h` from the line count, so a box can no longer be too small
for what it holds and a row of boxes with different line counts still aligns
without arithmetic in the caller.

Three further layout errors were caught only by RENDERING AND LOOKING, which no
validator does: a text block overlapping the attacker box, the FL feedback arrow
routed straight through the STAGE 1 MISSES box, and the third threat-model band
running off the bottom of the canvas.

### H.99.3 One arrow removed for being false

An early fig19 drew a dashed arrow from IMAGE/MOUNTS to the FL SERVER. The
read-only dataset mount and the COPYed model artifacts serve the VEHICLE
containers; the arrow asserted a data path that does not exist. Removed rather
than redrawn — adjacency and the caption carry it without the false claim.
**A diagram is a claim, and a wrong arrow is a wrong claim that reviewers read
faster than prose.**

### H.99.4 Status

**19 figures, 44 tables.** PAPER_OUTLINE Part D is down to two open items, both
administrative: authorship/funding, and a data/code availability statement.
A note is recorded there that the three schematics are 12-12.6 in wide and will
need `figure*` or a narrower redraw in a two-column format — fig20 is the one
worth full width.

---

## H.100 — REPORT.md, the complete project report

**2026-08-17.** One document containing everything the project can defend, from
which conference and journal submissions are cut. **20,700 words, 110 tables
(44 of them the numbered pack), 19 figures, 2,159 lines.**

### H.100.1 Generated, not written

`benchmark/make_report.py` assembles it by CALLING `make_tables`' own table
functions and splicing their markdown in place. The report, the table pack and
`benchmark_ids.py` therefore emit the same bytes for the same table, by
construction rather than by discipline.

That matters here more than anywhere else: a 20,000-word document is exactly
where a typed number goes stale unnoticed, and this project has already lost ten
of fourteen rows that way (H.86) and swapped two classes another time (H.94).
The contents page is built the same way — from the headings the body actually
emitted — so an entry cannot point at a section that moved.

### H.100.2 What it contains that no other document does

* **§2 Project history** — the abandoned 20-class Keras model (10.5% accuracy,
  16 of 19 classes at exactly 0.000 F1) and, more usefully, the three decisions
  that failure forced. Plus the phase record and **eight items that were built
  or specified and then CLOSED**, each with the evidence that closed it.
* **§8.6 Historical run record** — all eleven recorded Docker runs including the
  failures: the strict downgrade gate that broke detection (Stage 2 share fell
  to 16%), the threshold change that failed, and the run pair that must NOT be
  compared because they used different operating points.
* **§0.3 Ten rules that travel with the numbers**, each existing because it was
  once got wrong.
* **§1.4 What this work does NOT claim** — six claims, stated as refusals, with
  the reason for each.

### H.100.3 Cross-references point at TABLE IDs, not section numbers

Thirteen references were retargeted from `§n.m` to `Tnn`. Section sub-numbering
shifts whenever a section is added; table numbers do not. A report designed to
be CUT INTO PAPERS must survive its own sections being reordered.

### H.100.4 Status

`PAPER_OUTLINE.md` remains the companion: this document holds the material,
the outline maps it onto 6-page, 8-12-page and journal budgets. Between them
the only remaining gaps are administrative — authorship, funding, and a
data/code availability statement.

---

## H.101 — the figures, modernised and dual-themed

**2026-08-17.** Operator judgement: the figures looked dated and
unpresentable. **The diagnosis was partly wrong and the instinct was right.**

### H.101.1 What actually dated them

Not the background. **Typography.** Every figure rendered in DejaVu Sans,
matplotlib's default, which is the single strongest "old chart" signal. Three
lesser contributors: the data table bolted under fig1/fig2 (faithful to
Rathweg et al.'s own presentation style, and the most dated thing in the set),
pure-black ink on every element, and figures packed to their edges.

### H.101.2 Why dark-only was refused, and what was built instead

**Papers print on white.** IEEE, ACM and Springer templates are white,
two-column, reviewers still print, and several venues require figures to
survive greyscale. A dark figure on a white page reads as a pasted screenshot.

Built **both**, because the two audiences have opposite requirements:

    make_figures.py --theme light   -> results/        papers, REPORT.md
    make_figures.py --theme dark    -> results/dark/   slides, the defence
    make_figures.py                 -> both (the default)

The dark steps are the **same eight hues restepped for a dark surface**, not an
inversion — flipping a light palette onto a dark ground fails the contrast and
CVD gates, which is why most "dark mode" charts read as muddy. Both palettes
were checked with the validator at `--pairs all`:

    light   worst CVD dE 9.2 (deutan) · normal-vision 24.0 · slot 3 below 3:1
            on white, so every chart using it carries direct labels
    dark    worst CVD dE 9.4 (deutan) · normal-vision 20.9 · all three >= 3:1

### H.101.3 Four defects the redesign exposed

1. **A hardcoded palette block SHADOWED the theme.** Dark mode rendered
   identically to light until it was removed. The block was a leftover from
   when there was only one theme.
2. **Themed DEFAULT ARGUMENTS bind at `def` time**, which is before
   `apply_theme()` runs — so `fill=BOX_FILL` silently became the empty string.
   Resolved at call time now.
3. **`_style()` defaulted to a y-axis grid unconditionally**, which is wrong
   for every horizontal bar chart here: the gridlines ran across the CATEGORY
   axis, where they carry no information, instead of the value axis.
4. **Eleven hardcoded `"white"` literals** — bar separators, heatmap cell
   gaps, on-fill text. A separator is the SURFACE colour by definition, and
   white separators on a dark ground are stripes.

### H.101.4 `_finish()` replaces hand-tuned layout rects

Every figure ended with `tight_layout(rect=(0, X, 1, Y))` fitted to one caption
length at one figure size. Captions now wrap to a variable number of lines, so
those rects broke immediately. `_finish()` reads how many lines the caption
actually produced and reserves exactly that much. Fifteen call sites converted.

**A regex hazard worth recording:** the conversion pattern matched
`_finish()`'s OWN body, rewriting it into a call to itself — 990 frames of
recursion. A mechanical edit whose pattern can match its own replacement needs
the replacement excluded explicitly.

### H.101.5 `fig3` — a gap found, and reported rather than hidden

`fig3_threshold_operating_point.png` has **no live regeneration path**: its
generator, `threshold_analysis.make_figure()`, is not called by anything. The
committed PNG is a manually-produced legacy artifact.

It is now theme-aware if it is ever called again, but **the dark set has 18
figures and the light set 19**, and `REPORT.md` cites fig3 as Figure 4.
Regenerating it needs the per-run CSVs its loader reads. **Recorded as a known
gap, not silently filled** — a light figure dropped into the dark directory
would be worse than an absent one.

### H.101.6 Status

**19 light figures, 18 dark.** REPORT.md and TABLES.md continue to cite the
light set at unchanged paths; the dark set is a parallel render at
`benchmark/results/dark/`.

---

## H.102 — fig4, fig5, fig22, and the closed filename sequence

**2026-08-17.** Three new figures, plus a correction to H.101.5.

### H.102.1 fig3 IS regenerable — H.101.5 was wrong

H.101.5 recorded that `fig3_threshold_operating_point.png` had no regeneration
path and no dark variant. **The first half was wrong.** Its own legend named
the two runs behind it, and both logs are on disk:

    docker-logs-calibrated_threshold_995_10_vehicle.csv    589 TP / 45 FP, dosAttack
    docker-logs-calibrated_threshold_995_4_vehicle_noFL.csv 397 TP /  6 FP, feignedBraking

`threshold_analysis.make_figure()` existed and simply had no caller. It is now
called from `make_figures.build_all()`, so fig3 is part of the standard build
and gets both themes like every other figure. **The lesson is not about this
figure: a "cannot be regenerated" claim should be tested before it is recorded,
and the evidence needed to test it was printed on the figure itself.**

### H.102.2 The three new figures

    fig4_fp_attribution     SHAP attribution of the false positives      T22, T33
    fig5_f1_vs_support      per-class F1 vs support, both averages drawn T1, T16
    fig22_krum_geometry     the shell geometry behind majority Byzantine T8

**fig4** is the highest value-per-cost figure added. ONE chart carries the
evidence that refuted three hypotheses, and the two SMALLEST bars are the
load-bearing ones — absolute position at 0.9% cancelled a planned V2 retrain,
pairing-dependent features at 0.1% cancelled three harness rebuilds. Drawn on a
LINEAR axis deliberately: a log axis would make the small bars legible and
destroy the message, since the 290x gap IS the result. Direct labels carry the
small values instead.

**fig5** makes rule #2 self-evident rather than asserted. Both averages are
drawn as horizontal lines; the two failing classes are large AND at the bottom,
so the 16.8 pp gap between macro and weighted is visible as geometry.

**fig22** is the mechanism behind the most misread result in the project. It
looks like "Krum tolerates 90% Byzantine" and is not that — the guarantee is
VOID at f=9. **It is explicitly labelled A 2-D SCHEMATIC OF A HIGH-DIMENSIONAL
ARGUMENT**: nine mutually-sqrt(2) points do not exist in a plane, and the
figure says so rather than letting the drawing imply a geometry it cannot have.

### H.102.3 The filename sequence is now unbroken

**fig1 through fig22, no gaps, 22 in each theme.** The fig4/fig5 hole dated
from H.85, when numbering skipped to 6 to avoid two tools writing one filename.

`make_report.fig()` now assigns report figure numbers automatically in reading
order and prints the filename and its dark path under every caption — so the
two numbering schemes (sequential report figures vs. project filenames) can no
longer be confused. Choosing this over renaming 19 files: the filenames encode
what they are (`fig19_architecture` tells you; `fig4` does not), and renaming
to fix a labelling problem trades real risk for a cosmetic gain.

**REPORT.md: 2,221 lines, ~20,800 words, 110 tables, 22 figures.**

---

## H.103 — PAPER.md, the full-length prose report

**2026-08-17.** Written to the structure of `Report_format.md`: abstract under
250 words, six numbered chapters, table captions above and figure captions
below, both numbered by chapter, equations numbered by chapter, past tense in
the abstract and present tense in results.

**~25,800 words. 22 figures, 53 tables, 14 numbered equations.**

### H.103.1 Three documents now, with distinct jobs

    PAPER.md          full prose, journal structure - the base for every cut
    REPORT.md         GENERATED evidence pack: 44 numbered tables, 22 figures
    PAPER_OUTLINE.md  how to cut either onto 6pp / 8-12pp / journal budgets

PAPER.md is hand-written prose and therefore CANNOT be regenerated, which makes
it the one document in this project that can drift. It is verified against the
data modules instead — see H.103.3.

### H.103.2 What the prose adds that the evidence pack cannot

Structure and argument. The evidence pack states claims and their evidence;
this states *why* each design decision was forced, which is what a reader
outside the project needs. Specific examples: §3.4.1 explains that the
two-stage cascade exists because a flat 20-class model collapsed to 10.5%
accuracy with 16 of 19 classes at exactly 0.000 F1; §3.8.2 explains that the
KEM moved from per-epoch to per-message when caching was removed for forward
secrecy, understating the sender's cost ~50x until corrected; §4.8.3 develops
the coordinated-poisoning result as a reframing (denial of service, not model
corruption) rather than as a table.

§4.11 reports all eight defects **with the specific measurements each one
invalidates**, which is the section a reader needs in order to place an older
figure encountered elsewhere.

### H.103.3 Verified, not trusted

A verification pass checked **94 quoted values** against the data modules and
the shipped artifacts: every per-class F1 and support, every CaTch mean, every
sweep cell, the full strength curve, the majority-Byzantine scores and ratios,
the Sybil pair distribution, and the SHAP attribution.

**91 matched; 3 did not.** All three were rounding errors in the CaTch column,
introduced by computing means by hand rather than reading them from
`catch_mean_f1()`: `accelerationMultiplication` 0.078 against 0.077,
`constantPositionOffset` 0.668 against 0.667, `randomPositionOffset` 0.903
against 0.902, with two dependent deltas. Corrected.

**None changed a conclusion**, but the failure mode is exactly the one that
produced H.86 and H.94 — a typed number drifting from its generated source —
and it appeared within an hour of the prose being written. The verification
pass should be re-run after any edit to PAPER.md.

### H.103.4 Figure and table numbering

Figures are renumbered **by chapter** for the paper (Figure 3.1, 4.7, and so
on) while the files keep their project numbering (`fig19_architecture.png`).
Appendix A maps between the two, because the report cites twenty-two figures
whose filenames run fig1-fig22 in a different order.

---

## H.104 — Coverage audit against the whole project history

**2026-08-17.** Operator concern: does the prose report actually cover the
project from its ORIGINAL implementation to the current one, or only the
current one? Audited PAPER.md against BUILD_PLAN Parts A-H.103, FINDINGS
sections 1-29, METRICS_FOR_PAPER, RELATED_WORK_FOR_PAPER, the README, the
figures and the archived versions.

**The concern was correct. Twenty-six topics were checked and fifteen were
missing.** All are now covered; the audit is mechanised so it can be re-run.

### H.104.1 What was missing — the original system

PAPER.md carried the twenty-class collapse as a single paragraph. Absent:

* that binary accuracy was **100%** on that dataset, which is what made the
  10.5% twenty-way figure diagnostic rather than merely bad — the model learned
  the easy half and defaulted for the rest
* the loss parked at **ln(20) = 2.80**, the value of predicting uniformly
* the model's own permutation-importance ablation independently flagging that
  the timing feature was unused
* the **Random Forest diagnostic**: 13.8% nineteen-way, 0 of 19 collapsed,
  deliberately a MIXED signal implicating both training dynamics AND features
* the **window-construction artefact**: ~113,000 near-one-row benign identities
  pooled before windowing, so a "benign window" was twenty unrelated rows, with
  two features at exactly zero standard deviation as a consequence
* that the dataset was a **synthetic, class-balanced corpus** built by a
  purpose-built generator, and that it was abandoned rather than debugged
* the **architecture bake-off**: GBT+GRU / GBT+TCN / GBT+GNN, why TCN (nine of
  fifteen attacks are single-message; four are sequential; dilated convolutions
  train more stably than the recurrence that had just failed), why **GNN was
  rejected** — and the honest note that the one attack that decision left
  unaddressed is exactly the one that later needed a separate classifier
* the **pre-registered target** of >=50% fifteen-way, cleared at 0.8967

### H.104.2 What was missing — the cryptographic history

This was the larger gap, and one item is a genuine weakness rather than an
incomplete feature.

* **State one: a pass-through stub.** No cryptography at all; messages tagged
  as protected and not protected.
* **State two: real primitives, but `MODE_NORMAL` was PURE CLASSICAL ECDH** —
  approximately 99% of runtime open to **harvest-now-decrypt-later**. A system
  that reaches for post-quantum primitives only after detecting an attack has
  already lost the traffic it sent beforehand. **An intermediate state must
  never be described as post-quantum**, and the report now says so explicitly.
* The **federated channel ran entirely unencrypted** in that state — Flower's
  gRPC insecure, zero references to the crypto module in the server.
* The **epoch beacon's actual purpose** — bounding a classical-signature break
  to one epoch — and the later reversal of per-epoch key caching back to
  per-message for forward secrecy.
* The **FALCON floating-point constraint**: a real risk on the MCU tier, a
  non-issue on ARMv8-A application cores which mandate a double-precision unit;
  and that AUTOSAR Classic / bare-metal MCUs categorically cannot host this
  stack on any performance argument.

### H.104.3 What was missing — the security audit

FINDINGS sections 5.1-5.3 were absent entirely: eight verified properties, ten
audit defects, four open limitations. Now PAPER §3.8.5, §4.11.10 and §5.4.

Two of the ten defects invalidate claims rather than degrading behaviour, and
are called out individually:

* **The epoch beacon was write-only** — published by every vehicle, consumed by
  none, so the quantum-forgery property was **inert from the moment it
  shipped**. Its unit test passed throughout, because the unit worked; nothing
  tested that a SECOND party acted on the output.
* **Message cadence was emergent and hardware-dependent** (5.78 / 4.30 / 8.26
  Hz across three hosts), so any earlier per-unit-time figure is partly a
  measurement of the host.

And the open limitation that most needed stating: **there is no PKI.** The
signing key is self-certifying; the beacon binds leaf keys to a root but
nothing binds a root to a vehicle. **Every identity claim in the report rests
on that gap** — the blacklist, the consequence gate, the Sybil result. Also
added: no insider confidentiality (verified empirically — a separate process
decrypted another's traffic), replay bounded rather than eliminated, and
downgrade gating trust rather than observation.

### H.104.4 Mechanics

Insertions renumbered Chapter 3's tables, producing a duplicate 3.6. Renumbered
by position with unique anchor text rather than a blind number swap, and every
in-text cross-reference re-pointed. Verified: no duplicate table numbers, no
reference without a caption, chapter 3 captions in order 3.1-3.10.

The number-verification pass was re-run over the enlarged document: **72 values
checked against the data modules and shipped artifacts, 0 mismatches.**

`PAPER_OUTLINE.md` gained §3.1a and §3.1b marking the replaced system and the
superseded cryptographic states as **do not cut below 8 pages**, and a new
§C.3a listing the four security limitations that must appear wherever a
cryptographic contribution is claimed.

**PAPER.md: ~29,200 words, 56 tables, 22 figures.**

### H.104.5 Second pass — the audit re-run wider, and six more gaps

The first pass probed 26 topics. Re-run as **122 probes across two passes**,
grouped by era (original system / dataset migration / model / federated /
cryptographic / runtime, then decisions / configuration / validation / scope),
it found **six more gaps**. Four are substantive.

**1. The manufactured Sybil naming result (H.46) was absent.** The report
narrated two corrected figures; the corrections register holds nine. The
missing one is the most instructive of the set. `trafficCongestionSybil` was
scored for a full release cycle as *naming n/a, family 100%* — credited from
the taxonomy rather than measured — where the logged values are **0% exact and
20.1% family**, with 97.5% of verdicts named and 79.4% of those placed in the
wrong family. The premise failed because "many phantoms, one message each" is a
property of the DATASET and the pre-H.79 harness replayed every Sybil row under
ONE identity. Now in PAPER §4.11.9, together with the exclusion rule (**runtime
Sybil from the single-identity mode is excluded from every aggregate, and the
two modes are never combined**), which §4.8.4 now states before its own table.

**2. The cold-benchmark correction (H.91.1) was absent.** Published as
1,485 ms/round saved; warm it is **82 ms at fleet 10 and 426 ms at fleet 20**.
Included because of how it was caught — arithmetically, from 590 rounds in 600 s
against 566 recorded, since a 1.4 s saving cannot be paid at all on a ~1 s round.

**3. The propagation model was never mentioned.** Every runtime experiment ran
with it OFF, so each vehicle received every transmission regardless of
separation and nothing was ever lost. That is a threat to external validity and
it was unstated. Now PAPER §4.12, with the reason it stays off: **the range gate
can only test the CLAIMED position**, so it would discard the physically-near
attacker sending a distant false position — our largest attack family. Stated
consequence: detection rates are measured under full connectivity and would fall
under a real channel; FP rates are measured over more traffic than a real
receiver sees.

**4. Pseudonym rotation (R3) was absent entirely** — the word appeared once, in
the adversary model. The closure reasoning is a genuine contribution and was
lost: rotation destroys per-sender state BY DESIGN and this detector depends on
it everywhere, so a rotating adversary sits permanently in a cold-start window
and never reaches three detections. Now PAPER §5.3 as a research question in the
privacy-versus-detectability tension, not as unfinished work.

The remaining two are small: the "not run" reporting defect (H.75.1/H.76) now
closes §4.11.9, and the companion dashboard and evidence pack are named in
Appendix B, including why the dashboard reads the same analysis function the
report does.

**Four probes still report as gaps and all four are check artefacts**, verified
by hand: Redis pub/sub (the paper writes "publish-subscribe", with the
many-to-many rationale), `OMP_NUM_THREADS` (the mechanism is §4.10.3 in full;
the variable name is an implementation detail), `preflight_reproduce.py` (named
by function in Table B.1) and `WINDOW_SIZE` (written as "the fifteen-message
window").

### H.104.6 Verification of the enlarged document

* **Structure:** 56 table captions, no duplicates, chapters 3 / 4 / B each in
  order; every referenced table has a caption and every caption is referenced;
  22 figure images against 22 captions against 22 appendix-index rows, orders
  identical.
* **Numbers:** 99 checks against the data modules and shipped artifacts — the
  offline headline, both stages, all **64 V1 per-class precision / recall / F1 /
  support values**, the family collapse, the sweep totals, the crypto host, and
  the newly added prose. **0 mismatches.**
* **Generated documents:** `REPORT.md` and `benchmark/results/TABLES.md`
  regenerated from the same generators; 110 tables, 22 figures, unchanged.

`PAPER_OUTLINE.md` gained C.3a item 5 (pseudonym rotation as a required
limitation wherever crypto is claimed) and §10.8 (the propagation model), and
its closing "never written as prose" note — stale since H.103 — now records
`PAPER.md` as the prose instrument and Part B as the cutting instrument.

**PAPER.md: ~30,400 words, 56 tables, 22 figures.**

---

## H.105 — The live dashboard: decisions, and a precision limit found while making them

**2026-08-18.** Design pass for the live view (FINDINGS §14 "option C part B",
unbuilt and unscheduled since H.80). Nothing implemented. Every option below
was decided by measurement, and one measurement turned into a limitation of
the existing corpus.

### H.105.1 What the investigation established

Three facts, none of which was written down anywhere before:

1. **`analyse()` is cheap enough to drive a live view.** 1.3-1.5 s warm on the
   16.5 MB smoke log, linear at ~0.08 s/MB. The 2.35 s first reading was a COLD
   call including import and regex compilation — the H.91.1 lesson, encountered
   again in the same week it was written up.
2. **Container stdout carries NO position data.** Six patterns searched over
   the smoke log — `sender_pos_*`, lat/lon, `position=`, `pos=`, `x=.. y=..`,
   payload dumps — **all zero**. The existing map is not reading the run at
   all: `dashboard.py::load_points()` takes the sender each container reports
   replaying and pulls that sender's **lap-0 trajectory from the dataset
   parquet**. It is a route drawn before the vehicle moves. That smoke run
   yielded **2 replay-assignment lines against 5,250 verdicts** — the map's
   entire input was two lines, which is why it is illegible.
3. **Nothing writes a log file during a run.** Both capture sites dump once,
   AFTER `sleep $DURATION`. There was no file to tail; it has to be created.

### H.105.2 Decisions, all confirmed

| Axis | Chosen | Why |
|---|---|---|
| Data path | **logs for metrics + read-only `bsm:broadcast` subscriber for positions** | the log has no positions at all, so a live map is otherwise impossible; costs **no container change** |
| Log tail | **additive tee** — a background follower writes `<tag>.live.log` while the post-run dump stays byte-identical | recorded artifacts untouched, so comparability with §20/§21/§23 survives; **one reader shared with replay** |
| Transport | **SSE** | lowest latency without a page refresh; tab state survives |
| Charts | **ECharts, vendored** | no CDN — the fleet machine may be offline |
| Map | **rebuilt on live BSM** | see H.105.4 |
| Replay | **a first-class provision** | runs on any machine holding a log; the only way this is developable on a box without Docker |
| Tabs | **all six, none trimmed** | Overview / Detection / FL / Crypto / Fleet+Map / Consequences |
| Keys | **group BSM keys, FL keypair withheld** | see H.105.3 |

**Rejected: publishing verdicts to a new Redis channel.** It would give
sub-second verdict latency, but it adds work to the receive path *inside the
1-core quota* — the very path being measured — and would break comparability
with every recorded cell.

**Rejected: reading `/var/lib/docker/containers/*/*-json.log` directly.** It is
strictly more precise (see H.105.5) and would delete the 0.49 s re-sort, but it
needs root, couples to the json-file driver, and — decisively — **replay mode
needs the compose-format reader regardless**, so it would mean maintaining two
readers where the tee needs one. Worse, it would make the live view MORE precise
than the artifact it must agree with, so a discrepancy could not be diagnosed.

### H.105.3 Key material — one option was not achievable

`common/network_keys/` holds six pairs, **committed to the repo** and **baked
into the image at build**, not mounted. `verify_and_decrypt()` is
self-contained: the sender's signing key travels inside the payload, so only
decryption needs the network private key.

**A "separate read-only identity" for the subscriber cannot be built.**
Broadcast here has exactly ONE group key by construction — a BSM goes to every
subscriber, so there is no counterparty for pairwise agreement, and any holder
of the group private key recovers the per-message key. There is no weaker BSM
credential to issue.

Least privilege therefore means **selecting files, not minting keys**: give the
subscriber the three BSM pairs, withhold `fl_ecdh_network_private.pem` and
`fl_kyber_network_private.bin`, and point the key directory at the subset so
any attempt to read FL traffic fails LOUDLY. Two properties then hold for free:
the verify path never calls `_get_identity_keypair`, so the subscriber
**structurally cannot publish a valid BSM**; and it cannot read weight updates.

Measured cost, from the shipped `Harsha-3` benchmark using MEANS (H.96):
`verify_and_decrypt` 0.1596 ms normal / 0.1852 ms secure, so fleet 20 at 10 Hz
is **3.2% of one core** — negligible beside the 1.3 s parse tick, and it will
not perturb the CPU-quota'd containers.

**The page must state that it decrypts with GROUP broadcast credentials and
that this is the documented trust boundary.** Without that line a viewer
assumes a vantage point no fleet member has, which misrepresents §5.4 in the
one place people look.

### H.105.4 The map, and one idea ruled out before it was proposed

Rebuilt on the live subscriber: marker at claimed position, heading arrow,
fading speed trail, verdict state on the marker ring (clean / flagged / gated /
blacklisted), road underlay only when the dataset is present, one canvas per
scenario (the M1/M2 rule from H.80 is preserved).

**A "claimed versus actual" leash line CANNOT be built, and must not be
promised.** The dataset publishes no ground-truth position — the same fact that
forces `V2V_RANGE_GATE` off (§16.3). The attacker replays real attack rows, so
the falsified position IS the only position that exists. Drawing a leash would
mean inventing the other end. What is honest instead: draw the per-sender
physics-consistency error, which is evidence the detector actually computes.

### H.105.5 The precision limit — see FINDINGS §30

Designing the tail exposed that **log ordering resolves to whole seconds**, and
that this is a property of every result in the project.

100% of 108,250 timestamped lines share their second with another container;
the busiest second holds 351 lines across 11 containers; 118 verdicts (2.25%)
fall in a second containing a campaign boundary. `chronological()` sorts to
seconds with a STABLE sort, so cross-container order within a second is the
capture's artefact rather than a measurement.

Rather than argue about whether that matters, it was swept: every second-bucket
re-interleaved at random preserving each container's own order, five seeds,
each re-analysed.

* **INVARIANT:** 5,250 verdicts, 5,250 TP, 0 FP, precision 1.0000, identical
  naming histogram, 9/7 campaigns.
* **MOVES:** per-class detection rate by at most **0.71 pp**
  (`dosAttack` 0.9054-0.9124), naming accuracy by at most **0.30 pp**.
* `rx_profile` and `timing_probe` appear in a naive diff but differ only in
  **dict key order** — all values identical.

**Judgement, and it is the operator's:** adopt `-t` plus a widened `RE_TS` for
**all future runs**; do **not** retrofit and do **not** re-run the sweep. The
nanosecond data never survived `docker compose down -v`, so it is unrecoverable
for the existing corpus, and 0.71 pp sits an order of magnitude below variation
the results already report — §20 gives `zeroSpeedReport` as 69.6-92.7% across
cells and §6 gives a 220x FP swing with attack mix.

**Note that `-t` ALONE fixes nothing.** `RE_TS` has no fractional-second group,
so on a `-t` line it matches the `HH:MM:SS` inside the RFC3339 prefix and still
captures whole seconds. It takes both changes.

**Unverified, and it gates the flag:** that `docker compose logs -t` emits
RFC3339 **nano** rather than truncating. One command on the fleet machine
settles it — `docker compose logs -t --tail 3 vehicle`. Specified, not proven.

Registered as `LIM-TS` in `benchmark/project_record.py`, so every generated
table carries it.

---

## H.106 — Live dashboard, milestone 1: the log tail and state assembly

**2026-08-18.** DASHBOARD_SPEC §4 and §6 built and verified. Runs with **no
Docker, no Redis and no dataset**, which is the whole point of ordering the
milestones this way — the thing is developable and testable on a machine that
cannot run the fleet.

### H.106.1 What shipped

| File | Role |
|---|---|
| `benchmark/live/tail.py` | byte-cursor reader over a growing log |
| `benchmark/live/state.py` | document assembly, the single-source-of-truth rule, and the parse scheduler |
| `tests/test_phase48_live_dashboard.py` | 55 checks |
| `common/runtime_config.py` | `DASH_ANALYSE_INTERVAL_S`, `compose=False` |

**Verified end to end against the shipped smoke log**, fed in four appends to
simulate a growing file: 16,473,649 bytes read, `text()` reconstructs the
source byte-for-byte, and the assembled `analysis` block is **identical to a
direct `analyse()` of the whole file**.

### H.106.2 The single-source-of-truth rule, as code

H.80 states the rule; a LIVE view is where it gets hard, because `analyse()`
costs ~0.08 s/MB and a screen that moves every two seconds looks broken. The
resolution is four properties, each with a test:

1. `analysis` passes through **verbatim** — the test asserts it is the SAME
   OBJECT, not an equal copy, so a reshape cannot slip in unnoticed.
2. Between parses only **pure monotonic line counts** advance. A guard reads
   `note_new_text`'s AST and fails if the counting path contains `precision`,
   `recall`, `rate`, `/`, `*` or `sum(`.
3. On a parse the counters are **reset, not reconciled**. Tested by feeding a
   deliberately LOWER truth (11) after advancing, and asserting the document
   reads 11.
4. Anything advanced under (2) is flagged, and the flag clears on parse.

**The counters reuse `analyse_sweep`'s own compiled patterns**, and `state.py`
contains no `re.compile` at all — a second pattern implementation is exactly
the duplication the rule forbids. Verified numerically: counting the whole
smoke log gives **5,250 verdicts and 24 blacklists**, identical to
`verdict.total` and `blacklist.total`.

### H.106.3 Two deviations from the spec, both deliberate

* **`interpolated` keys are `verdicts` / `blacklists`, not the spec's
  `verdicts` / `detections`.** "Detections" is ambiguous here — every
  `[IDS] sender=` line IS a malicious verdict, so the two things that actually
  exist are the analyser's own tiers A and B. The spec sketch was a
  placeholder; the data model wins.
* **Only `DASH_ANALYSE_INTERVAL_S` is registered**, not all seven settings in
  SPEC §12. Registering config that nothing reads yet would be phantom
  configuration, which is the failure this project's config discipline exists
  to prevent. The rest arrive with the milestones that read them.

### H.106.4 Two things the existing suite could not have caught

**`test_phase35` does not scan `benchmark/`.** Its registry-versus-call-site
drift check — the one covering 12 recorded instances of "the wrong copy
silently wins" — reaches `common`, `vehicle`, `attacker` and `fl_server` only.
The dashboard's settings live outside all four. `test_phase48` check [C]
asserts it directly rather than assuming the existing test provides cover, and
also enforces the H.75.10 `or`-form and absence from compose.

**The docstring self-match trap recurred, and was fixed the established way.**
The rule-2 guard first scanned raw source and failed on `note_new_text`'s OWN
docstring, which names "rate" and "precision" precisely in order to forbid
them — the same failure `test_phase47` hit. Fixed with an AST pass that blanks
string constants, `_code_only()`, copied deliberately rather than reinvented.

### H.106.5 Bug injection

Every guard was verified to FAIL when its rule is broken, not merely to pass:
a reconciling `on_parse` is caught; a rounding `document()` is caught; a
`LogTail` without truncation detection is caught; a home-grown regex is caught.
A guard that cannot fail is not a guard.

### H.106.6 Suite

**45 files, 1,282 checks, 0 failed.** The suite now exceeds ten minutes in one
pass — four files take 30-57 s each — so it needs running in halves or in the
background, and it is still WALL-CLOCK sensitive: never run it concurrently
with other load.

Counts updated where the doc-currency test enforces them: `CLAUDE.md` (both
copies), `README.md`, `FINDINGS.md`, `BUILD_PLAN.md` — 66 settings, 45 files,
1,282 checks.

**Next: milestone 2** — SPEC §7 server and §10 replay. That is the first
usable point, and it needs no Docker.

---

## H.107 — Live dashboard, milestone 2: the server, and a replay defect it found

**2026-08-18.** DASHBOARD_SPEC §7 and §10 built. **The live view is now usable,
and it runs with no Docker, no Redis and no dataset** — which was the point of
sequencing it second.

    python3 benchmark/live/serve.py --log smoke_postfix.log.txt --speed 60

### H.107.1 What shipped

| File | Role |
|---|---|
| `benchmark/live/server.py` | engine loop, HTTP, SSE |
| `benchmark/live/serve.py` | CLI: `--log` / `--live` / `--speed` / `--once` |
| `benchmark/live/page.html` | milestone-2 transport page (the six tabs are milestone 3) |
| `benchmark/live/tail.py` | gained `ReplayTail` and `take_new()` |
| `common/runtime_config.py` | `DASH_BIND`, `DASH_PORT`, `DASH_POSITION_HZ` |

Stdlib only — no Flask, no async framework. Bind is **loopback by default**,
and `serve.py` prints a warning when bound elsewhere, because this process will
hold the fleet's BSM decryption keys from milestone 4.

### H.107.2 The defect a demo found, and the rule it broke

A 60x replay of the smoke log went **10% -> 100% in a single step**. It was not
replaying; it was dribbling one container and then dumping everything else.

Cause: `docker compose logs` emits per-container **BLOCKS** (H.61), so line
timestamps run 0..598 for the first container and then RESTART. `ReplayTail`
paced on a **monotonically clamped** offset, which turned that shape into
"pace container 1 across the whole run, release the other 90% at the end".

The clamp existed for a good reason — to avoid putting a second ordering
implementation in the tail. It achieved that and destroyed the feature.

**Correct model: admit every line whose OWN timestamp has arrived, and emit in
FILE order.** That is a filter, not a sort. `analyse()` still receives
capture-order text, `chronological()` remains the only ordering implementation,
and what the browser sees is exactly what a `docker compose logs` dump
truncated at time T would contain. Measured after the fix, the same replay
advances 6 / 16 / 31 / 50 / 65 / 73 / 89 / 95 / 100 %.

**This is the H.61 shape biting a second time, in a new component.** It is
worth stating plainly: any code that treats one of these captures as
chronological will be wrong, and the failure looks like a pacing quirk rather
than an ordering bug.

### H.107.3 A latent assumption the fix exposed

Filtering by time makes the released text **not append-only** — a line admitted
later can belong EARLIER in the file. The engine had been slicing
`text()[consumed:]` to feed the provisional counters, which silently assumed
append-only growth: true of `LogTail`, false of `ReplayTail`.

Both tails now expose **`take_new()`**, reporting their own increment, and the
engine no longer slices. An assumption about one implementation had leaked into
shared code and would have miscounted every replay.

### H.107.4 Coalescing, proved rather than asserted

SSE coalesces by construction: each connection tracks the last state VERSION it
sent and emits the CURRENT document only when that version moves. Never a queue.

The first version of the test could not demonstrate this — `speed=0` releases
the whole file at once, so exactly ONE parse happens and "frames <= parses" was
comparing 2 against 1. (The extra frame is the initial state every client gets
on connect, which is correct and must not be asserted away.) Replaced with a
test that runs a writer thread, parses continuously, and has the client sleep
0.4 s between reads: **many parses complete, the client receives far fewer
frames, no version arrives twice, and versions only move forward.**

Separately verified that `/api/state` answers in under 150 ms while a parse is
running — the engine is genuinely off the HTTP path.

### H.107.5 Two test defects found by running the tests

* **A grep standing in for a property.** "The tail sorts nothing" banned the
  token `sorted(` in `tail.py`. The pacing fix legitimately sorts an admission
  schedule and sorts indices to restore file order — neither reorders output.
  Replaced with the behavioural property it was proxying for: **the emitted
  text is always a subsequence of the file in file order**, checked at four
  release points. A grep can be satisfied by avoiding a keyword; this cannot.
* **A comparison that was not like-for-like.** "Replayed text is the source"
  compared a TEXT-mode read against the tail's BYTES read; on Windows the test
  file was written CRLF and text mode translated it back, so the two differed
  by line endings alone. `LogTail` and `ReplayTail` both read bytes and decode
  — and now a check asserts they agree with each other.

### H.107.6 Staleness

A feed older than three analyse intervals is reported stale, with the age. The
limit is **floored at 5 s**: `--interval 0`, which tests and fast replays both
use, would otherwise make the limit zero and pin the badge to STALE forever,
and a warning that is always on is not a warning.

Positions are reported stale with the reason `no BSM subscriber in this build
(milestone 4)`, and a log-only replay carries the notice **"positions were not
captured; container logs carry none (H.105.1)"**. The map is never backfilled
from the dataset — that is the illegible route plot this work replaces, and a
test asserts it does not happen.

### H.107.7 Verification

**Milestone 1+2: 100 checks in `test_phase48`, 0 failed.** Bug-injected again:
reinstating the pre-fix clamped pacing is **rejected** by check [G] on two of
its three sub-assertions (progress does not advance; a single step releases 74%
of the file).

**Suite: 45 files, 1,327 checks, 0 failed.** Counts updated in `CLAUDE.md`
(both copies, verified in sync), `README.md`, `FINDINGS.md`, `BUILD_PLAN.md` —
69 settings, 1,327 checks.

**Next: milestone 3** — SPEC §9, the six tabs and vendored ECharts.

---

## H.108 — Live dashboard, milestone 3: the six tabs

**2026-08-18.** DASHBOARD_SPEC §9 and §11. The live view stops being a
diagnostic page and becomes the dashboard.

### H.108.1 What shipped

| File | Role |
|---|---|
| `benchmark/live/page.html` | six tabs, run header, the standing caveats |
| `benchmark/live/app.js` | SSE client, tab router, every chart |
| `benchmark/live/style.css` | tokens for both themes |
| `benchmark/live/map.js` | states WHY the map is empty (renderer is milestone 4) |
| `benchmark/live/vendor/echarts.min.js` | ECharts 5.5.1, Apache-2.0, sha256 recorded in `VENDOR.json` |
| `benchmark/live/server.py` | static handler: extension allowlist + traversal guard |

Vendored, never linked — the fleet machine may be offline, and a test asserts
the page contains no `http://` or `https://` at all.

### H.108.2 The palette was computed, not chosen

The categorical slots were run through the validator against the surfaces the
page actually renders on, rather than judged by eye:

* **dark, slots 1-4 on `#1a1a19`** — all checks PASS, worst adjacent CVD ΔE 8.4
* **light, slots 1-4 on `#fcfcfb`** — PASS except a contrast WARN on aqua and
  yellow, which obliges visible labels or a table view. **Both ship**: every
  chart carries direct labels and every tab has a table.
* **dark, slots 1-3 all-pairs** — PASS, for the scatter forms milestone 4 needs.

Dark is a SELECTED set of steps for the dark surface, not an inverted light
theme, and the dark values are declared under BOTH `prefers-color-scheme` and
an explicit `[data-theme]` so a toggle wins in both directions.

### H.108.3 The non-negotiables are structural, not remembered

* **No recall gauge.** `app.js` never reads `.recall` in any spelling; the page
  explains instead why runtime recall is not derivable. The analyser's own
  `verdict.recall` is `None` and a check asserts it.
* **Krum validity never alone.** `krum_valid_fraction` appears exactly ONCE in
  the whole app, inside the breakdown table beside valid / tied / degenerate /
  vacuous. A check asserts the count is 1 and that no tile is built from it.
* **Sybil is mode-labelled and summed into nothing.** The panel prints which
  mode produced it and states the exclusion; a check asserts the Sybil block
  contains no `+=` and no `reduce(`.
* **Status hues cannot reach a series.** The chart theme does not expose them at
  all — `good`/`warning`/`serious`/`critical` exist only as CSS pill classes.
  A series therefore cannot be painted a status colour even by accident.
* **One axis per plot.** A check asserts `yAxis: [` appears nowhere. Throughput
  and busy fraction are two panels sharing a vehicle axis, never a dual axis.
* **Both operating points visible.** The header shows the point in force WITH
  its source, and the page states the artifact's own 0.9681 against the sweep's
  0.9950 outright — the source string only carries the artifact value when the
  vehicle logged it, which is not guaranteed.

### H.108.4 The self-match trap, third occurrence

The [17] guard sliced `theme()` and looked for the words good/warning/critical
— and `theme()` carries a comment saying those tokens are deliberately absent.
The guard read its own explanation as the violation. Identical in shape to
`test_phase47`'s docstring failure and to check [6] in this same file.

Fixed by asserting on the CODE that would expose them, `css('--good')`, which no
comment can accidentally satisfy. **Three occurrences now: a guard that greps
for a WORD will eventually read the sentence explaining the rule as a breach of
it. Assert on the construct, not the vocabulary.**

### H.108.5 Verification

* **187 checks in `test_phase48`, 0 failed** (was 100 after milestone 2).
* Both JS files pass `node --check`; **all 26 element ids the app addresses
  exist in the page**.
* The static surface was probed live: assets serve, `/../../CLAUDE.md` is
  refused 403, `/serve.py` 404, `/vendor/../serve.py` 403.
* **Suite: 45 files, 1,414 checks, 0 failed.** Counts updated in `CLAUDE.md`
  (both copies, in sync), `README.md`.

**Not done, and stated on the page rather than hidden:** the map has no
renderer, because it needs positions and positions need the milestone 4
subscriber. `map.js` prints why, and explicitly does not fall back to drawing
dataset trajectories — that route plot is what this work replaces.

### H.108.6 Two defects reported from the running replay

Found by the operator watching it, not by a test.

**A finished replay was reported as STALE.** Measured on the run that prompted
it: progress 100%, 59 parses, 5,250 verdicts — the data complete and correct —
and the badge had been red for **632 seconds**. Staleness means "the feed
stopped and something may be broken"; a replay that ran to completion is DONE.
**A fault indicator that fires on success trains the operator to ignore it** —
the same failure as a warning that is always on, which this build had already
guarded against once with the 5 s stale floor.

Fixed with `LiveEngine.settled()`: the source is exhausted AND nothing is
waiting to be parsed AND at least one parse has landed. The middle clause
matters — a replay can be out of lines while its final chunk is still unparsed,
and calling that complete would show a final number about to change. A LIVE
feed that goes quiet is still a fault; only a FINISHED source is exempt, and a
test asserts both halves.

**The process never exited.** A replay is a bounded job. It now prints the
final summary and exits; `--keep-serving` holds it open for inspection.
Verified end to end: at `--speed 0` it completes and exits in **6.7 s**,
reporting 5,250 verdicts, precision 1.0000, 24 blacklists and 590 Krum rounds —
identical to a direct `analyse()` of the whole file.

Regression tests [H] and [I]. **206 checks in `test_phase48`; suite 45 files,
1,433 checks, 0 failed.**

### H.108.7 The exit-on-finish default was the wrong reading, and was reverted

H.108.6 made a finished replay EXIT. Asked whether the browser could still be
used afterwards, the honest answer required measuring rather than reasoning —
and the measurement was bad. **With a client connected and the default in
force, its LAST state frame carried `verdicts: null` and `settled: false`**,
then the socket died and a reload returned nothing because the server had gone.
Exiting discarded the very thing a person opened the page to read.

Re-reading the original report — *"the last replay did not stop even after it
finished 100%"* — the grievance was the **absence of a completion signal**, not
the process persisting. It ran on wearing a red STALE badge with no indication
it was done. H.108.6 fixed that at the source: the badge reads FINISHED and the
console prints a summary. Persisting is useful once it is legible.

**The default is therefore back to serving**, printing the summary and a note
that the state is held open; `--exit-when-done` covers the scripted case.

**A second fix, independent of the default:** the SSE loop now pushes ONE FINAL
frame on shutdown. Without it `--exit-when-done` left the same incomplete page.
Verified — the client's last frame now carries **5,250 verdicts and
`settled: true`**, where it previously carried null. Regression test [J].

The general point is the one this project keeps relearning: **the fix that
matches the words of a complaint is not always the fix that matches the
complaint.** Measuring what the user would actually see settled it in a way
that arguing about the flag could not.

**212 checks in `test_phase48`; suite 45 files, 1,439 checks, 0 failed.**

---

## H.109 — Live dashboard, milestone 4: the BSM subscriber and the map

**2026-08-18.** DASHBOARD_SPEC §5 and §8. Positions exist in exactly one place
— the `bsm:broadcast` channel — because container logs carry none (H.105.1).

### H.109.1 What shipped

| File | Role |
|---|---|
| `benchmark/live/bsm_sub.py` | read-only tap: verify, decrypt, bounded position table |
| `benchmark/live/map.js` | the live renderer — claimed positions, heading, trail, verdict ring |
| `benchmark/live/server.py` | reads positions from the subscriber, one owner |
| `benchmark/live/serve.py` | `--subscribe` / `--no-subscribe` / `--redis-host` / `--redis-port` |
| `common/runtime_config.py` | `DASH_KEYS_DIR`, `DASH_MAX_SENDERS`, `DASH_TRAIL_S` |

### H.109.2 Read-only is structural, and was proved in two processes

`verify_and_decrypt` never calls `_get_identity_keypair()`, so **no signing
identity is minted** and a valid BSM cannot be produced. `assert_read_only()`
checks the identity cache and runs on every `stop()`.

The first self-test FAILED — correctly. It signed and decrypted in ONE process,
so the sender side minted `ecdsa` and `falcon1024` and the guard fired. That is
the guard working. The verification was restructured the way the real thing
runs: **signing in a separate process**, decrypting in a clean one. Result —
normal and secure BSMs decrypt, a tampered payload and a forged signature are
both REJECTED and counted, and no identity exists afterwards.

An AST check bans Redis write verbs, and — more precisely — asserts the redis
client is used **only** for `pubsub` and `ping`, a named read-only allowlist
rather than an absence of writes.

**Fourth occurrence of the self-match trap.** The first version of that check
grepped for write verbs including `set`, and caught `threading.Event.set()`.
Distinct from the docstring cases but the same lesson: a guard that flags the
standard library is a guard that gets loosened, and loosening is how the real
rule is lost.

### H.109.3 Key confinement covers the PROCESS, not one import

`crypto_switch` and `fl_crypto` each resolve their own key directory. Patching
only the first would leave the federated keys reachable through the second, so
`install_key_subset()` replaces **both** resolvers. The shipped modules are not
edited — a container is unaffected.

The subset is provisioned at runtime from an explicit six-file allowlist rather
than committed as a second copy of the private material, so the exclusion is
enforced by that list instead of by what someone last remembered to copy.
Verified: `fl_crypto._load_ecdh_network_keys()` and `_load_kyber_network_keys()`
both raise `FileNotFoundError`.

### H.109.4 A subscriber that could not connect lied about it

Pointed at a dead port, it sat reporting **`"not started"` indefinitely** —
indistinguishable from never having been started. The thread was alive, blocked
inside `subscribe()` retrying, and the panel showed a reason that was simply
untrue.

Two fixes: the reason is set to `connecting to host:port` BEFORE the attempt,
and **retries are disabled** (`Retry(NoBackoff(), 0)`) with an explicit `ping()`
so failure surfaces fast. Measured: raises in **2.0 s**, and the reason becomes
`no broker at 127.0.0.1:6399 (Error 10061 … actively refused it)`.

This is the same family as H.108.6's stale-on-success: **a status field that
cannot report the bad case is not a status field.** Regression test [M].

### H.109.5 The map

Claimed position, heading arrow, fading trail over `DASH_TRAIL_S`, verdict
state on the marker ring (status hues, used here in a genuine status role, with
a labelled legend), scaled grid, tooltips.

**The forbidden feature stayed forbidden and is now tested.** No
claimed-versus-actual leash: the dataset publishes no ground truth — the same
fact that forces `V2V_RANGE_GATE` off — so the falsified position IS the only
position, and the other end would have to be invented. Drawn instead: the
**position jump**, threshold 60 m against H.55's measured 144-1698 m wraps,
which is evidence Stage 1 actually computes.

Absences are stated, never silent: the missing road underlay is named on the
panel, and an empty map prints why rather than showing a bare grid.

### H.109.6 Verification

**268 checks in `test_phase48`, 0 failed. Suite: 45 files, 1,499 checks, 0
failed.** Settings 72, all `compose=False`.

**Not verified: a live broker.** This machine has no Redis and no Docker, so
the subscriber's decrypt path is proved against real signed payloads while the
SUBSCRIBE path is proved only in its failure mode. First run on the fleet
machine should confirm positions actually arrive.

---

## H.110 — Two defects from the first live run on real containers

**2026-08-18.** First run of the dashboard against a live fleet, on a
**third machine** (WSL2, i5-1135G7, 4 cores / 16 GB — not Harsha-3). The
metrics half worked: header populated, 4 vehicles, 14 parses, per-vehicle
health and throughput all rendering. Two things were wrong.

### H.110.1 The host did not declare a dependency the host needs

The map read `subscriber unavailable: No module named 'redis'`.

`benchmark/requirements.txt` said, in as many words, that redis was *"not
installed here on purpose … a container concern"*. That was TRUE when written
(H.97) and false the moment the dashboard began running as a HOST process that
subscribes to `bsm:broadcast`. **This is the exact failure that file was
created to close** — a dependency present for one consumer and absent for
another — recurring for a new consumer, with the file's own comment asserting
the obsolete arrangement.

Fixed: `redis>=5.0.0` declared for the host at the same floor as
`vehicle/requirements.txt`, the stale comment corrected, and a test asserts the
two floors match. The import error now also prints **what to run**, because an
error that does not say what to do costs a round trip to whoever hit it.

### H.110.2 A stopped fleet was reported as STALE

Stopping the containers turned the badge red. **STALE means "the dashboard
should be receiving a feed and is not" — a fault in the dashboard.** A fleet
being stopped is the run ENDING, which is not a fault.

**Third instance of this family**, after H.108.6 (a finished replay read as
stale) and H.109.4 (an unreachable subscriber read as "not started"). The
pattern is now unmistakable: *this dashboard keeps reporting the wrong CAUSE
for an absence of data.*

The dashboard cannot read intent — it cannot know whether an operator stopped
the fleet or the follower died. But it has **two independent feeds** and can
use one to interpret the other:

| log | broadcasts | state |
|---|---|---|
| growing | — | **LIVE** |
| quiet | still arriving | **STALE** — the fleet is alive, the LOG FEED broke |
| quiet | none | **ENDED** — the run stopped |
| exhausted + parsed | — | **FINISHED** (replay) |
| nothing yet | — | **WAITING** |

With no subscriber attached the middle test is unavailable, and the reason
string SAYS the two cases cannot be told apart rather than picking one.

`stale` now has **exactly one definition** — it is whatever `source_state()`
calls stale. The badge and the document previously computed it separately,
which is how they came apart.

### H.110.3 The fix's own first version had a false transient

End-to-end verification caught it: at **+8 s** after the source stopped, the
badge flashed **STALE — "the log is growing but the analysis has not
advanced"**, when the log had stopped at +0. Two timers disagreed — the
analysis-age limit (5 s) and the quiet limit (10 s) — so the window between
them produced a fault whose message was also untrue.

**Elapsed age alone cannot tell "nothing happened" from "we are failing to keep
up". Pending data can.** The parse-stuck condition now requires
`tail.grew()` — bytes waiting, unparsed — against a frozen analysis. Re-run:
LIVE at +3/+6/+8, ENDED at +12, no false fault anywhere.

Measured transitions, real HTTP, source stopped mid-run:

```
fleet running   LIVE   stale=False  the log is growing
stopped +3s     LIVE   stale=False
stopped +8s     LIVE   stale=False
stopped +12s    ENDED  stale=False  no new log data for 12 s — the run has stopped
```

### H.110.4 The self-match trap, fifth and sixth occurrences

**Fifth:** the [H] badge check sliced around the word `FINISHED` and hit the
COMMENT explaining that FINISHED is not a fault. Fixed by asserting on the code
LINE that sets the badge, which no comment can imitate.

**Sixth (a different mechanism, same cost):** a heredoc-delivered test block
again collapsed `\n` escapes into real newlines and broke the file. Sixth
occurrence in this session. **Rule adopted: any code containing escape
sequences is written to a file and applied, never passed through a heredoc.**

### H.110.5 Verification

**299 checks in `test_phase48`, 0 failed. Suite: 45 files, 1,526 checks, 0
failed.**

New regression tests: [N] the five-state machine including the false-transient
case and the pending-data fault; [O] the host declares what the dashboard
imports, at the container's floor.

Two existing checks were UPDATED rather than deleted, because the semantics
they encoded were the reported defect: "before any parse the feed is STALE"
became WAITING, and "a LIVE feed gone quiet is still reported stale" became
ENDED. Both now carry a comment saying the change was deliberate and why.

---

## H.111 — First live run against real containers (wsl_4v1a_001)

**2026-08-18.** The dashboard's first run against a live fleet, on a **third
machine** (WSL2, i5-1135G7, 4 cores / 16 GB — NOT Harsha-3, NOT the machine any
recorded figure came from). 4 vehicles + 1 attacker, 45 minutes.

**Detection was clean: 5,424 verdicts, 0 false positives, precision 1.0000**,
0 replay discards, crypto symmetric 16/16, no OOM, 13 GiB free.

**Krum was healthy:** 0 poisoners selected in 1,100 rounds, median separation
**87.7x** (outlier ~54.1 against a winner ~0.6).

### H.111.1 Naming collapsed, and the mechanism is sibling confusion

`accelerationMultiplication` scored **0.4% exact / 93% family**. Measured
cause: it is named **`randomSpeedOffset` 90-96%** — a sibling in
`SpeedFalsification`. The two numbers are consistent, not contradictory: the
family is genuinely right and the subtype genuinely wrong.

Two classes crossed families entirely: `constantPositionOffset` ->
`constantSpeedOffset` (90%, family 0%, confidence 1.000) and `dataReplay` ->
`randomPositionOffset` (92%).

The offline confusion matrix describes the SHIPPED ARTIFACT. It is not the
model that produced these verdicts.

### H.111.2 Two corrections to this analysis, both mine

**"The poisoner was selected 201 times."** WRONG. It came from pairing two
separate lists of log lines BY INDEX, which misaligns on an interleaved log.
Reading selection and scores from the single line that marks its own winner
(`Round N: Scores: … *client_k=…`) gives **0 of 1,100**.

**"client_4 was selected 241 times, so the attacker was selected."** WRONG.
**Flower's `client_N` labels are per-round positional, not stable identities** —
the score-54 outlier moves between labels round to round, and every label shows
min ~1.0 / median ~2.1 / max ~54.2 across a window. **Any per-client-id
aggregate across rounds is meaningless.** The robustness metric counts round
OUTCOMES, so it is unaffected.

---

## H.112 — The control run, what it actually tested, and four fixes

### H.112.1 The control run did not test its variable

`FL_CONTINUOUS=0` was intended to disable continual training. **It does not.**
It is an `fl_server`-only setting that gates SESSION CHAINING; `ContinualTrainer`
was constructed unconditionally in `vehicle.py`, and **no setting existed to
turn it off**. The trainer ran 3,956 times in the "control".

What the flag DID do is visible: the server ran session-per-checkpoint,
restarted 49 times, and accumulated **494 rounds instead of 1,114**.

`accelerationMultiplication` recovered **0.4% -> 92% exact**. So the drift
hypothesis is **corroborated but NOT isolated** — fewer rounds, better naming,
with class mix and session structure still confounded. Naming is also not
uniformly better: `constantSpeedOffset` went **91% -> 0%** (named `suddenStop`
94%). Classes still collapse onto attractors; which attractor changed.

### H.112.2 Why the SWEEP never showed this

Asked directly, and it is the strongest available test. **Drift is
PER-SESSION, and the sweep never had a long session.**

| run | Krum rounds in ONE session | naming |
|---|---|---|
| sweep 10v/0.25p | 566 | good (86-99%) |
| sweep 10v/0.50p | 483 | good |
| sweep 20v/0.50p | 317 | good |
| sweep 20v/0.75p | 257 | good |
| wsl control | 457 | `accelerationMultiplication` 92% |
| **wsl baseline** | **1,114** | **0.4%** |

The sweep's 3,516 rounds were spread over SIX cells; the largest single cell was
566. Each cell starts clean: the sweep runs `docker compose down` between cells,
`MODEL_DIR` is **not a volume** (compose mounts only `./dataset/flat`), and the
checkpoint is written to `MODEL_DIR/fl_checkpoint.pt` — so it lives in the
container's writable layer and is destroyed on teardown.

**The sweep results are not contradicted** — they were taken in a regime where
the effect had not accumulated. But their naming figures are valid FOR SESSIONS
OF THAT LENGTH and must not be extrapolated to a long-running deployment, which
is the actual deployment model. Recorded in FINDINGS 31.

**Falsifiable prediction:** naming holds through ~570 rounds and has collapsed
by ~1,114. The threshold is somewhere between and has not been located.

### H.112.3 Fix A — `CONTINUAL_TRAINING_ENABLED`

Registered `_V` setting, compose passthrough, `.env` entry, call site in
`vehicle.py`. **DEFAULT 1 — behaviour byte-identical unless an operator opts
out.** A default of 0 would silently change every future run.

**Consequence, documented at the call site because it looks like a defect
otherwise:** with the knob off every vehicle submits UNCHANGED weights, so all
clients are byte-identical, Krum's duplicate collapse (H.75.5) folds them to one
vector, and rounds go DEGENERATE or TIED. That is the H.71/H.73 abstainer
signature and it is EXPECTED. **The FL metrics of such a run carry no
Byzantine-robustness information** — the run exists to hold Stage 2 still, not
to measure aggregation.

### H.112.4 Fix B — the FL round counter deduplicated across restarts

`rounds` was a **SET** of round numbers. With session restarts the counter
resets to 1, so 494 real rounds across 50 sessions reported as **"10 rounds
(max 10), 457 Krum selections"** — internally contradictory and understating by
50x.

Now counts round EVENTS, detects resets, and prints the sessions explicitly.
**Verified number-neutral first:** a single-session log gives 590 occurrences /
590 distinct / 0 resets, so `fl_rounds_seen` and `fl_max_round` are unchanged
and **no recorded figure moves**.

### H.112.5 Fix C — the collector could not see a shell-prefix override

`compose.config.yml` renders at COLLECT time. A run started as
`FL_CONTINUOUS=0 docker compose up` rendered back as `"1"`, and the file looked
authoritative while being wrong about the run. `.env` was equally misleading —
it is the FILE, not what was in force.

`container_env.txt` now captures `docker inspect -f '{{.Config.Env}}'` per
container: what each process was actually given.

### H.112.6 Verified on this machine — `-t` DOES emit nanoseconds

`docker compose logs -t` produces **9 fractional digits**
(`2026-08-18T16:56:22.667555320Z`). FINDINGS 30.5's fix is viable; the
unverified caveat is discharged. **Adoption deliberately deferred** so that the
run which locates the drift threshold is not also the run that changes the
capture format.

---

## H.113 — The frozen control run: continual training IS the cause

**2026-08-18/19, `wsl_4v1a_frozen`.** Same WSL2 host, 4 vehicles + 1 attacker,
`CONTINUAL_TRAINING_ENABLED=0` (the knob added in H.112.3), 19:07:31-20:22:38 —
**75 minutes against the baseline's 45**.

### H.113.1 The control is provable, and H.112.5 is why

`container_env.txt` shows `CONTINUAL_TRAINING_ENABLED=0` on all four vehicles
while `compose.config.yml` — rendered at collect time — still reports `"1"`.
That is exactly the ambiguity that made the previous control untestable, caught
by the fix written for it one run earlier. Corroborated in the log: **0
`ContinualTrainer` lines against 39,628 "continual training is DISABLED"
lines**.

### H.113.2 The result

The three collapsed classes recover completely, and nothing else regresses:

| class | ON, 1,114 rounds | FROZEN, 4,954 rounds |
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

**The frozen run is LONGER on every axis and does not degrade** — more wall
clock, 10,016 verdicts against 5,424, 4.4x the rounds. Elapsed time, message
volume, replay laps and machine effects are ruled out; the removed factor is
local weight updates. Detection: **10,016 verdicts, 0 FP, precision 1.0000**,
25/25 campaigns across 13 classes, 0 discards, crypto symmetric 4/4, no OOM, no
restarts.

**With the trainer off, the deployed Stage 2 IS the shipped artifact.** The
server logged `No checkpoint found — starting fresh from the centrally-trained
Stage 2 baseline`, made 0 selections in 4,954 rounds and wrote no checkpoint, so
no vehicle's Stage 2 ever moved. The frozen column is the first live measurement
of the artifact the offline confusion matrix describes.

Local training was also ~90% of the fleet's compute: vehicle CPU **95-98% ->
8.7-10.7%**, mean Stage 2 inference **18.4 ms -> 6.0 ms**.

### H.113.3 The FL channel did nothing, and that was predicted at the call site

**4,954/4,954 DEGENERATE, 0 Krum selections.** Every client submits unchanged
weights, all are byte-identical, duplicate collapse (H.75.5) folds them to one
vector — the H.71/H.73 abstainer signature, documented in `vehicle.py` when the
knob was added precisely because it otherwise reads as a defect. **This run's FL
metrics carry no Byzantine-robustness information.**

### H.113.4 What is still open

**Local fine-tuning versus federated aggregation is not separated** — with the
trainer off there are no updates of either kind. Aggregation has no input unless
clients train, so local training is the necessary upstream cause, but the split
is unmeasured.

**The threshold is still not located.** 566 good, 1,114 collapsed; the frozen
run adds no point because its model never moved. The naming-versus-round curve
can be extracted from the existing 1,114-round log — no new run needed.

**Two observations that are NOT drift**, both recorded in FINDINGS 31.5:
`suddenStop` at 36% exact / 40% family with the model frozen (named
`timeDelayAttack` 54.1% of 1,288 verdicts, crossing family) against offline F1
0.847; and `dt_sender` p99 = max = **30.0000** on all four receivers, i.e.
`DT_SENDER_CLIP_MAX` binding at p99 where earlier runs on this host peaked at
~5.0.

### H.113.5 Status change

FINDINGS 31 moves from "corroborated, NOT isolated" to **isolated**. The finding
is also larger than a measurement caveat: as configured, continual training
destroys the subtype classifier over a long session, costs ~90% of each
vehicle's CPU, and has no measured benefit. Detection is untouched throughout.

---

## H.114 — The round-count curve refutes the threshold, and Fix D lands

**2026-08-19.** Two items: extract the naming-versus-rounds curve from the log
already on disk, and adopt nanosecond log capture.

### H.114.1 `naming_drift.py`, and what it refused to show

`benchmark/naming_drift.py` places every attributed verdict on the round axis
by the time it was logged, reusing `analyse_sweep`'s regexes, its campaign
attribution and its `chronological()`. No new run, no second parser.

It does not show a decay curve. **This contradicts the framing written into
FINDINGS 31 earlier the same day**, and the framing is the thing that was
wrong:

  * `feignedBraking` is the only class with campaigns in 3+ buckets:
    **85% / 100% / 65% / 100%** at rounds 112-224, 224-336, 672-784, 784-896.
    Flat.
  * `randomSpeedOffset` is measured twice, far apart: **97.9% at 336-448 and
    99.0% at 1,008-1,114.** A class at 99% in the final bucket is not a model
    that has degraded by round 1,114.
  * `suddenStop` is at **11% by rounds 112-224**. Whatever happened had
    happened by ~150 rounds.

**The real difference between the runs is the size of the output space**, and
it needs normalising because the two runs presented different attack mixes:
effective labels emitted (exp of the label entropy, so mass counts and a stray
verdict does not) over the same statistic on the classes presented.

| | true | labels | eff pred / eff true | top-4 share |
|---|---|---|---|---|
| continual ON, 1,114 rounds | 9 | 8 | **0.51** | **95.5%** |
| FROZEN, 4,954 rounds | 13 | 15 | **0.98** | 51.6% |

The degraded model answers with four labels (`constantSpeedOffset` 37.7%,
`randomSpeedOffset` 28.8%, `feignedBraking` 16.2%, `randomPositionOffset`
12.9%). A class scores ~100% if it is one of the four and ~0% otherwise. That
is what separates the per-class numbers in FINDINGS 31.1 — not elapsed rounds.

**"Good at 566, collapsed at 1,114" is NOT a threshold. It must not be quoted
as one and the bisection run must not be proposed.** This is the working
convention doing its job: the axis was swept on data already on disk, in
minutes, and it refuted the reasoning — the same failure shape as the s=0.037
parity prediction and the `BLACKLIST_WINDOW_S` claim.

**It also reopens why the sweep looked healthy.** FINDINGS 31.2 answered that
with per-session round counts; that answer is insufficient now, because the
largest cell was 566 rounds and collapse here was complete by ~150. The
untested hypothesis is the pinned 4-class attack mix — if those four were
attractors, naming would look fine however collapsed the model was. **Untested
because the sweep logs are not on disk.**

### H.114.2 Fix D — nanosecond capture, both halves at once

FINDINGS 30.5 decided this; H.112.6 verified `-t` emits 9 fractional digits.
**Either half alone is a no-op**, which is why it was deferred rather than done
piecemeal: `RE_TS` had no fractional group, and its `\b` does not match inside
an RFC3339 prefix (the `T` before the hour is a word character), so a `-t`
capture parsed exactly as before.

  * `RE_TS` widened, `RE_TS_NANO` added, and **one parser** —
    `analyse_sweep.line_times()` — now serves both `chronological()` and the
    dashboard's replay pacing. `tail.py` carried a private copy of the old
    pattern; it now imports. Two copies of one setting is the failure this
    project has recorded twelve times, and a private copy here would have left
    replay pacing on whole seconds while the analysis ran on nanoseconds.
  * **A file picks ONE mode.** Mixing would put epoch seconds beside
    seconds-in-a-day in the same sort key. Nanosecond mode applies when at
    least half the lines carry an RFC3339 stamp.
  * `-t` added to `live_capture.sh`, `collect_run.sh`,
    `run_penetration_sweep.sh` and `preflight_reproduce.py`.

**Verified number-neutral before shipping.** `chronological()` is byte-identical
to the pre-fix implementation on synthetic block-shaped input with a midnight
rollover, and `analyse()` output is identical on all three real WSL logs. The
one ordering change is `v2v_redis`, whose lines carry their own milliseconds and
now sort by them instead of tying — metric-neutral, since redis lines produce no
metric. **No recorded figure moves; old captures still read as HH:MM:SS.**

`tests/test_phase49_nano_timestamps.py`, 22 checks. Suite now **46 files,
1,549 checks**.

### H.114.3 A destroyed file, and how it came back

`benchmark/live/tail.py` was truncated to zero bytes — twice — by
`io.open(P, "w", ...)` raising on a bad `newline=` argument AFTER the open had
already truncated. Recovered in full from the session transcript by replaying
its creating Write, its appending heredoc and the H.107 pacing patch, then
verified against the pre-truncation read: every landmark at the same line
number, `_line_offsets` character-identical, 303/303 dashboard checks passing.

**The lesson is the ordering, not the argument.** `open(path, "w")` destroys
before it validates. Build the text, then write — and back the file up first
when a patch script is being iterated on.

---

## H.115 — The sweep logs settle it: an OUTPUT CEILING, and §20 has no headroom

**2026-08-19.** H.114 recorded one hypothesis as untestable because the sweep
logs were not on disk: that §20's healthy naming was an artefact of its pinned
4-class attack mix. **The logs were supplied. It is confirmed.**

### H.115.1 The ceiling

`naming_drift.py` over all six §20 cells plus the three WSL runs, reporting the
ABSOLUTE effective label count (exp of label entropy) rather than only the
mix-normalised ratio:

| run | training | classes shown | **eff. labels emitted** | ratio |
|---|---|---|---|---|
| sweep 10v_0.25p (566 rounds) | ON | 4 | 4.32 | 1.10 |
| sweep 10v_0.50p (483 rounds) | ON | 4 | 4.49 | 1.12 |
| sweep 20v_0.25p (256 rounds) | ON | 4 | 3.89 | 0.99 |
| sweep 20v_0.50p (317 rounds) | ON | 4 | 4.33 | 1.09 |
| sweep 20v_0.75p (257 rounds) | ON | 4 | 4.68 | 1.17 |
| sweep 10v_0.75p (**0 rounds**) | never fired | 4 | 4.34 | 1.10 |
| WSL nocontinual (494 rounds) | ON | 8 | 5.41 | 0.74 |
| WSL baseline (1,114 rounds) | ON | 9 | **4.27** | 0.51 |
| **WSL frozen (4,954 rounds)** | **OFF** | 13 | **11.27** | **0.98** |

**Every trained run emits 3.9-5.4 effective labels whether shown 4, 8 or 9
classes. The untrained run emits 11.27 from 13.** An absolute ceiling, not a
proportional loss — and the architecture plainly supports far more than four
labels when left alone.

### H.115.2 §20's naming figures have no headroom

With four classes presented, **a model collapsed onto exactly those four and a
model that genuinely discriminates all sixteen produce identical output.** The
sweep cannot distinguish them; its 86-99% naming is consistent with either.

That is not a small caveat. It is the same failure shape as H.71's Krum ties —
a harness that could not express the failure it was being used to rule out —
and it means **§20's naming numbers are not evidence of a healthy classifier.**
Detection, precision, FP counts and every Krum result are untouched: those do
not depend on which subtype label is emitted.

### H.115.3 Round count refuted a second time, independently

The sweep already contained the natural experiment. `zeroSpeedReport` runs at a
different point in each cell:

| cell | mean round | exact | named as |
|---|---|---|---|
| 10v_0.25p | 416 | 86.9% | `zeroSpeedReport` |
| 10v_0.50p | **429** | 87.0% | `zeroSpeedReport` |
| 10v_0.75p | 0 | 90.2% | `zeroSpeedReport` |
| 20v_0.25p | 239 | **10.7%** | **`dosAttack` 68%** |
| 20v_0.50p | 296 | 88.4% | `zeroSpeedReport` |
| 20v_0.75p | 230 | 87.1% | `zeroSpeedReport` |

Fine at round 429, destroyed at round 239. H.114's refutation of the threshold
now rests on two independent measurements.

### H.115.4 §20.5's outlier gets a mechanism, and keeps its disposition

The 10.7% cell is §20.5's recorded `zeroSpeedReport` outlier (10% against
87-91%), reproduced to the decimal by an independent path. The mechanism is now
named: the class was **absorbed into `dosAttack` in 68% of its 7,060 verdicts**,
while `randomPositionOffset` fell to 63% and `reversedHeading` held at 100% in
the same bucket — one label displaced from a four-label output space.

**Why that cell and not 20v_0.75p at a comparable round position is still
unexplained. §20.5 stays CLOSED AS OPEN — reported, not reopened, and no
follow-up is proposed.**

### H.115.5 A partial separation, and what it is not

`10v_0.75p` started **zero FL rounds** (7 attackers, 3 benign, below Krum's
floor) and logged **zero `ContinualTrainer` lines** — the trainer fires between
rounds, so no rounds meant no local training. It behaves like the frozen run.
It does **not** separate local fine-tuning from aggregation, because it removes
both; FINDINGS §31.4's open item stands.

---

## H.116 — The mechanism closed: the confidence gate IS the collapse

**2026-08-19.** Stage 2's continual-training labels are Stage 2's OWN
predictions — `replay_buffer.py` says so in as many words ("At runtime a vehicle
has no ground truth"). Decision D1 accepted that cost and shipped three
mitigations. The logs say which worked.

### H.116.1 Mitigation (a) is the cause, not a mitigation

`MIN_CONFIDENCE = 0.9` admits only windows the model is ALREADY sure about.
That is confirmation bias by construction: a class the model is uncertain about
never enters the buffer, is never trained on, and is progressively lost.
Predict confidently -> buffer -> train -> predict more confidently.

### H.116.2 Mitigation (b) cannot see this failure

`MAX_PER_CLASS_FRACTION = 0.5` bounds how much of the buffer ONE class may
occupy. The failure is the class SET shrinking, and a class at 0% occupancy
violates no cap.

### H.116.3 Mitigation (c) worked — the evidence was in every log

| run | true classes | distinct classes EVER buffered | max at once |
|---|---|---|---|
| WSL baseline (1,114 rounds) | 9 | **6** | 6 |
| WSL nocontinual (494 rounds) | 8 | **5** | 5 |
| sweep 10v_0.25p | 4 | 5 | 5 |
| sweep 20v_0.50p | 4 | **4** | 4 |

Sampled through the WSL baseline the buffer grows 1 -> 2 -> 4 classes and stops,
ending `constantSpeedOffset` 40%, `randomSpeedOffset` 25%, `feignedBraking` 18%,
`randomPositionOffset` 18%. **Those are exactly H.114's four attractor labels**
(37.7 / 28.8 / 16.2 / 12.9% of emitted verdicts). The buffer's class set and the
model's output ceiling are the same object.

**This also explains H.115's blindness.** In `20v_0.50p` the buffer's four
classes ARE the four presented, so self-training reinforced CORRECT labels and
there was nothing to lose. Collapse and health are indistinguishable when the
attack mix is no larger than the ceiling.

The ceiling is not architectural: the frozen run emits 11.27 effective labels
from the same weights.

### H.116.4 What a fix would be, and what it would cost

This is textbook self-training collapse. The missing mitigation is a **rehearsal
anchor**: a small frozen, GROUND-TRUTH-labelled sample of the original Stage 2
training windows shipped in the image and mixed into every batch, so every class
keeps correct gradient signal regardless of what the model currently believes.
At ~64 windows x 16 classes x 15 x 27 float32 that is roughly 1.7 MB.

**NOT IMPLEMENTED, and not validatable without a fleet run — one that presents
8 or more attack classes**, because H.115 showed a 4-class mix cannot
distinguish a fixed model from a collapsed one. Success criterion is stated in
advance: effective output labels >= 8 when 8+ are presented, against the 3.9-5.4
measured for every trained run to date.

---

## H.117 — The rehearsal anchor, and the last hard-coded tunables

**2026-08-19.** H.116 closed the mechanism: Stage 2 trains on its own
predictions, `MIN_CONFIDENCE = 0.9` admits only what it is already sure about,
so a class it becomes unsure of never re-enters the buffer and is lost. This
entry implements the standard remedy and makes the parameters that govern it
reachable.

### H.117.1 What shipped

**`ids_gbt_tcn/export_anchor_set.py`** builds a frozen, GROUND-TRUTH-labelled
sample of Stage 2 windows from the Train split and writes it to `model/`, which
`COPY model/ ./model/` already ships. Built here, on the development machine —
the dataset is at `project/dataset/flat`, so this needed no retrain, no Kaggle
and no fleet machine.

    model/stage2_anchor_highway_2_highway_7_urban_2_urban_7.npz
    896 windows = 64 x 14 classes, (15, 27) float32, 1.01 MB

Drawn **stratified across all four scenarios**, not greedily from the first:
the shipped artifact was trained on four maps, and an anchor from one would
rehearse a narrower distribution than the model actually learned.

The representation must match the buffer exactly, so the exporter applies the
SHIPPED scaler and asserts — rather than assumes — that the training-side
feature list, categorical column order and categorical ENCODING equal the
runtime's. H.56 defect 1 was this contract violated in the other direction.
`--split Test` is refused outright.

**`ContinualTrainer` mixes anchors into every batch.** Three boundaries, each
tested:

  * **TRAIN only, never validation.** Validation stays this vehicle's own
    pseudo-labelled observations, so the metric the FL client reports still
    measures local agreement and stays comparable to every earlier run.
  * **Anchors never manufacture a round.** `CONTINUAL_MIN_WINDOWS` is unchanged
    at 8. If anchors could satisfy it, a vehicle that saw no attacks would
    train on data identical to every other vehicle's, and the abstainer
    semantics every FL figure rests on (H.71/H.73) would shift underneath the
    measurement.
  * **Every class before any class repeats.** The floor is one window per
    class. A round in which some class contributes no gradient is precisely the
    round that starts the forgetting.

A missing artifact is a WARNING and pre-H.117 behaviour — an older image must
still start. A wrong-WIDTH artifact raises: that is V0 against a V1 runtime,
and mixing those trains the TCN in a different space than it serves.

**Default ON.** Runs before and after are NOT comparable on naming, and that
discontinuity is the point of the change.

### H.117.2 Fourteen settings that existed only as Python constants

The env surface was already clean — 73 registered, one stray in a benchmark
diagnostic. The real gap was settings with **no env path at all**, including
every parameter governing the collapse. H.75.6's registry solved "declared in
three places, wrong copy wins"; it never solved "not declared anywhere, so it
cannot be swept", and SWEEP THE AXIS is impossible for a constant baked into an
image.

Registered, with compose passthroughs and `.env` lines generated FROM the
registry so they cannot disagree on arrival:

| setting | was | why it matters |
|---|---|---|
| `REPLAY_MIN_CONFIDENCE` | 0.9 | **the cause** (H.116) |
| `REPLAY_MAX_PER_CLASS_FRACTION` | 0.5 | the mitigation that cannot see it |
| `REPLAY_BUFFER_ATTACK_MAX` | 1000 | ring-buffer capacity |
| `CONTINUAL_MIN_WINDOWS` | 8 | the abstain threshold |
| `CONTINUAL_ANCHOR_ENABLED/RATIO/PATH` | new | the fix, and its unswept ratio |
| `FL_ATTACK_OUTLIER_SIGMA`, `FL_ATTACK_FLAG_ROUNDS` | 2.0, 3 | the FL poisoner-naming thresholds (H.119) |
| `ATTACK_CAMPAIGN_MIN/MAX_MESSAGES`, `ATTACK_IDLE_MIN/MAX_S` | 100/200/15/45 | the campaign shape every detection rate is measured against |
| `REPLAY_HARD_MIN_MESSAGES` | 2 | H.74's fallback floor |

Registry 73 -> **87**. `.env` also now documents the eleven settings that must
NOT be set there, commented out, so their absence reads as a decision —
`test_phase35` check [6c] fails if any becomes a real key. The four
underscore-prefixed constants are private implementation details and were left
alone, as agreed.

Underscore-prefixed private constants left alone. Suite: **47 files, 1,586
checks, 0 failures** (`test_phase50_rehearsal_anchor.py`, 34 checks).

### H.117.3 The guard that caught the new setting

`CONTINUAL_ANCHOR_PATH` renders EMPTY, and `test_phase37_container_env` failed
immediately — the H.75.10 shape, where a compose passthrough with an empty
default SETS the variable to "" and `os.environ.get(NAME, default)` never
applies its fallback. The call site uses the `or`-form, so it is safe; the
allowlist now names all three empty-rendering settings and says why each is
safe. **The check did exactly what it was built for on the first new setting to
exercise it.**

### H.117.4 What this can and cannot achieve

**The ceiling is the frozen run, and it is already measured: 75.4% exact
naming against the degraded 53.3%.** The anchor labels come from the same
training data the shipped artifact was trained on, so the fix RESTORES; it does
not improve. It cannot touch `suddenStop` (36% frozen, offline F1 0.847) or the
L10 timing skew, both present with zero training.

Pre-registered success criterion, fixed BEFORE the run: **effective output
labels >= 8 when >= 8 attack classes are presented**, against 3.9-5.4 for every
trained run to date. The validating run must present 8+ classes — H.115 showed a
4-class mix cannot distinguish a fixed model from a collapsed one.

### H.117.5 The validating run is a script, not a command list

`benchmark/run_anchor_validation.sh <tag>` — preflight, build, start, capture,
scheduled mid-run checks, collect WHILE THE STACK IS UP, verdict, teardown.

Four failures in this record came from the ORDER of a hand-run sequence rather
than any single command: `down -v` before collecting (wsl_4v1a_001 came back
with a 0-byte log), a shell-prefix override invisible to the collected config
(H.112.5), a two-hour run started with a misconfiguration a five-second check
would have caught (H.112.1), and a capture overwritten by a repeated tag. Each
is now prevented rather than documented.

**The abort that matters:** the script POLLS for `Rehearsal anchor loaded` and
stops within `ANCHOR_DEADLINE_S` (900 s) if it never appears, rather than
burning two hours. Polling, not a single sample at a fixed instant: a 20-vehicle
fleet does not finish starting in two minutes, and one sample is right for
exactly one machine and one fleet size. The same loop aborts immediately if the
containers are gone, so a fleet that never started is not misreported as an
anchor problem.

**The build is `--no-cache` by default.** A cached `COPY model/ ./model/` layer
is precisely how an image ends up without the artifact it is supposed to carry,
and "the build succeeded but the image is stale" costs a whole run to discover.

Preflight refuses: a missing anchor artifact, fewer than 8 attack classes (a
narrower mix cannot answer the question — H.115), a fleet below Krum's floor at
the requested `f`, and an existing tag. It warns when the fleet exceeds the host
core count, because an oversubscribed host measures the machine (FINDINGS 7.2).

**`benchmark/anchor_criterion.py` holds the thresholds as CODE**, fixed before
the run, so the verdict cannot be adjusted after seeing the numbers — the
failure behind both retracted claims in §24.1. It exits 0 PASS / 1 FAIL / **2
INCONCLUSIVE**, and inconclusive is a first-class outcome: fewer than 8 classes
presented, or no anchor in the log, is never reported as a pass. Verified
against both existing runs — the collapsed and the frozen logs each return 2,
correctly, because neither carries an anchor.

Defaults target Harsha-3: **fleet 20 = 15 benign + 5 attackers, `KRUM_F=5`,
2 hours, 10 attack classes** — the same shape as FINDINGS §20's 20v/0.25p cell,
so Krum is exercised at a penetration already characterised.

---

## H.118 — The validating run: PASS, with one residual and one new limitation

**2026-08-19, `final_anchor_001`, Harsha-3 (24 cores).** 20 clients = 15 benign
+ 5 attackers, `KRUM_F=5`, 10 attack classes pinned, 2 hours, `--no-cache`
build. **9/9 pre-registered criteria met.**

### H.118.1 The criterion

| criterion | threshold | measured |
|---|---|---|
| effective output labels | >= 8 | **10.75** from 10 classes (ratio 1.11) |
| `accelerationMultiplication` | > 50% | **95.0%** over 34,245 verdicts |
| `constantPositionOffset` | > 50% | **53.3%** over 35,561 verdicts |
| `dataReplay` | > 50% | **93.5%** over 13,981 verdicts |
| overall exact naming | > 53.3% | **90.5%** over 354,599 verdicts |
| detection precision | >= 0.999 | **1.0000** (354,599 TP / 6 FP) |
| replay discards | 0 | **0** |
| anchor coverage | 14/14 | **14/14**, loaded by 15 vehicles |
| classes per training batch | 14 | **14**, over 38,505 logged batches |

**The output space stayed open.** 10.75 effective labels against 3.9-5.4 for
every trained run before this one, and against the frozen run's 11.27. The
ceiling was not merely approached — the trained model now emits a MORE varied
output than the classes it was shown (ratio 1.11), because the anchor keeps all
14 alive while only 10 were replayed.

### H.118.2 The comparison I nearly got wrong

**"90.5% against a ceiling of 75.4%" is NOT a result — the mixes differ.** The
frozen run presented 13 classes including three weak ones (`suddenStop` 36%,
`suddenConstantSpeed` 3%, Sybil 0%) that pull its average down; this run
presented 10, excluding all three. Restricted to the SAME ten classes:

| run | exact naming on the shared 10 |
|---|---|
| collapsed (training ON, no anchor) | 63.1% |
| **anchored** | **90.5%** |
| frozen (no training at all) | **95.7%** |

So the anchor recovers **63.1% -> 90.5% of a 95.7% ceiling** — most of the gap,
not all of it. Quoting the unrestricted 75.4% would have made this look like an
improvement over the ceiling, which it is not. Compare like with like or not at
all; the criterion script now carries that warning at the constant.

### H.118.3 The residual is ONE class, and it has a mechanism

Nine of ten classes land within ~2 pp of the frozen model. The entire shortfall
is `constantPositionOffset`: **53.3% anchored against 97.2% frozen**, losing
**41% of its verdicts to `positionMirroring`**.

`positionMirroring` is **anchored but never replayed** — one of four classes the
anchor keeps alive that this attack mix does not present (14,723 verdicts,
4.15% of the run). The fix widened the output space as designed, and one of the
classes it readmitted is a strong competitor for `constantPositionOffset`.

That is a genuine cost, not a bug: a model that can emit all 14 will sometimes
emit a class the traffic does not contain. Whether it is worth 44 pp on one
class is a judgement, and `CONTINUAL_ANCHOR_RATIO` is the registered knob for
trading it — unswept, as recorded.

### H.118.4 Krum: intact, and the margin is large

**1,283/1,283 rounds VALID (100.0%), 0 degenerate, 0 tied, 0 vacuous, and 0
poisoners selected.** Scores at round 1283: five poisoners at **351.5-352.3**
against fifteen benign at **9.8-19.0** — separation **18.5x** against the worst
benign, **36.0x** against the argmin that actually won.

**Zero ties is itself explained by the anchor**, and should not be read as an
independent improvement: with 5 attackers generating traffic continuously,
every vehicle clears `CONTINUAL_MIN_WINDOWS` every round, so there are no
abstainers, so no two clients submit byte-identical updates (H.71/H.73).

### H.118.5 NEW LIMITATION — the FL attack detector is blind at 25% penetration

**0 anomalies flagged in 1,283 rounds**, against 2/2 in the H.91.1 smoke run.

**CORRECTION, made while sweeping this (H.119):** an earlier draft of this
entry also compared against "9/9 in the majority-Byzantine run". That 9/9 is the
**IDS** detecting attackers from their BSM traffic (H.77.4), not the FL attack
detector naming poisoners from Krum scores. Two different subsystems; the only
valid comparison here is the smoke run, which explicitly named both attackers as
persistent poisoners.

This is **not** caused by the anchor, and it is arithmetic on the detector's own
rule rather than a hypothesis:

`FL_ATTACK_OUTLIER_SIGMA=2.0` thresholds at mean + 2σ of the round's Krum
scores. With 5 poisoners at ~352 and 15 benign at ~13: mean = 97.8, σ = 146.8,
threshold = **391.3** — logged as 390.7-391.2 every round. The poisoners score
352 and sit BELOW their own threshold. **They are 25% of the population, so
they inflate the very statistics the threshold is built from.**

At 20% (2 of 10) the same arithmetic gives a threshold of ~352, right at the
poisoner score — which is why the smoke run detected both and this one detects
none. **The detector degrades sharply between 20% and 25% penetration.**

Krum is unaffected: it takes an argmin, not a z-score, and selected a benign
client in all 1,283 rounds. **The consequence is confined to naming poisoners,
not to resisting them.** `FL_ATTACK_OUTLIER_SIGMA` became a registered tunable
in H.117 and can now be swept; that has not been done.

### H.118.6 Everything else

354,605 verdicts, **6 false positives, all on `vehicle_01`**, precision 1.0000.
176 blacklists at precision 1.0000. 198/202 campaigns complete across 10
classes, 5 attackers. Crypto symmetric 135/135. 0 replay discards, no OOM, no
restarts. `dt_sender` p99 **4.0** with max 30.0 — the clip binds only at the
extreme tail here, against p99 = max = 30.0 in the frozen run.

Stage 2 inference **5.2-5.6 ms** at 18 msg/s per receiver, 15 receivers.

### H.118.7 A defect in the harness, found by the run

`anchor_criterion.py` raised `KeyError: 'tp'` after printing its header:
`analyse()` emits `true_positives`/`false_positives`, and the tier dict's
INTERNAL keys are `tp`/`fp`. The run itself was unaffected — the log was already
captured and the verdict was recomputed locally — but the script exited 1 and
the console reported FAIL on a run that passed 9/9. Fixed.

**The lesson is the one this project keeps relearning:** the criterion script
was never executed end-to-end against a real log before the run that needed it.
Its gates were tested (both existing logs correctly returned INCONCLUSIVE), and
that exercised every path EXCEPT the one after gate 1.

---

## H.119 — The detector blindness is a PARAMETER, and it has an exact bound

**2026-08-19.** Swept on data already on disk: `benchmark/detector_sigma_sweep.py`
replays `attack_detector.py`'s own `mean + sigma*std` rule over the 1,283 rounds
of logged Krum scores in `final_anchor_001`. No new run.

Ground truth per round comes from the largest gap in the sorted scores, never
from client labels — Flower's `client_N` is per-round POSITIONAL and any
per-label aggregate is meaningless (H.111.2). The split is only trustworthy
because the separation is huge, so the script measures it first: **12.2x
minimum, 18.1x median**, and it recovers **exactly 5 poisoners in every one of
the 1,283 rounds**, matching the 5 attacker containers.

### H.119.1 The sweep

| sigma | rounds with a flag | poisoners flagged | benign flagged | recall |
|---|---|---|---|---|
| 0.5 - 1.7 | 1,283 | 6,415 | **0** | **100%** |
| 1.73 | — | 4,835 | 0 | 75.4% |
| 1.74 | 15 | 15 | 0 | 0.2% |
| **2.0 (shipped)** | **0** | **0** | 0 | **0%** |

**Every sigma at or below 1.7 flags 100% of poisoners with ZERO benign false
flags.** The shipped 2.0 flags nothing. The cliff is not gradual — it is a step
between 1.72 and 1.74.

### H.119.2 Why the cliff is there, exactly

A group of k identical outliers among n samples has a z-score bounded above by

    z_max = sqrt((n - k) / k)

**regardless of how extreme the outliers are** — they set the mean and the
standard deviation they are then measured against. For n=20, k=5 that is
sqrt(3) = **1.7321**, and the measured cliff sits between 1.72 and 1.74. The
bound is exact, not an approximation.

So a threshold of 2.0 is blind whenever sqrt((n-k)/k) <= 2, i.e. whenever

    **k / n >= 20%**

| fleet | penetration | z_max | at sigma=2.0 |
|---|---|---|---|
| 10 clients, 1 attacker | 10% | 3.00 | visible |
| 20 clients, 3 attackers | 15% | 2.38 | visible |
| 10 clients, 2 attackers (H.91.1 smoke) | 20% | **2.000** | exactly at the boundary |
| 20 clients, 5 attackers (H.118) | 25% | 1.73 | **blind** |
| 10 clients, 9 attackers (§21) | 90% | 0.33 | blind at any usable sigma |

The smoke run sitting precisely at z_max = 2.000 and still naming both attackers
is the boundary case, and it is why this went unnoticed: the only earlier run
that exercised the detector was exactly at the edge.

### H.119.3 What to do with it

**It is a parameter problem at a KNOWN penetration and a structural one
otherwise.** The safe threshold depends on the attacker count, which is what the
detector is trying to establish — but `KRUM_F` already carries the operator's
assumed f, so a defensible rule is

    sigma < sqrt((n - KRUM_F) / KRUM_F)

with margin. At the shipped 20/5 that is anything below 1.73.

**NOT CHANGED, deliberately.** `FL_ATTACK_OUTLIER_SIGMA=2.0` is what every
recorded run used, and changing the default would make FINDINGS §21, §23 and
H.118 incomparable with anything after it for a subsystem that affects NAMING
poisoners only — Krum takes an argmin, not a z-score, and selected a benign
client in 1,283 of 1,283 rounds. The setting became sweepable in H.117; this
entry is the sweep. Adopting a value is a decision, and the number to use is
recorded here.

---

## H.120 — Candidate detector rules, evaluated offline on the whole ladder

**2026-08-19.** `benchmark/detector_rule_compare.py`, on logs already held. Six
archived runs printed their Krum scores, giving a penetration ladder from 20% to
90% plus the coordinated case — **2,801 rounds, no new run**.

Ground truth is the LARGEST GAP in each round's sorted scores, taking whichever
side holds exactly k members. **A first attempt split by which group was
TIGHTER and mislabelled every sweep cell** — benign clients cluster at the
bottom more tightly than five poisoners cluster at the top — which made the
whole first table garbage. Gap-splitting recovers exactly k in every round.

### H.120.1 Recall, by penetration

| run | n/k | pen | mean+2σ (shipped) | mean+1σ | med+3·MAD | med+5·MAD | rank top-f |
|---|---|---|---|---|---|---|---|
| sweep 10v/0.25p | 10/2 | 20% | 49% | 100% | 100% | **100%** | 100% |
| anchor 20v/0.25p | 20/5 | 25% | **0%** | 100% | 100% | **100%** | 100% |
| sweep 20v/0.50p | 20/10 | 50% | 0% | 50% | 0% | 0% | 100% |
| sweep 20v/0.75p | 20/15 | 75% | 0% | 0% | 0% | 0% | 100% |
| majority-Byz | 10/9 | 90% | 0% | 0% | 1% | 0% | 100% |
| coordinated | 10/9 | 90% | 0% | 0% | 0% | 0% | 89% |

### H.120.2 The test that inverted the ranking

Recall alone would crown `rank top-f`. So the poisoner scores were STRIPPED from
each round and the rules re-run on the benign clients alone — an honest fleet,
where every flag is a false accusation:

| run | benign n | rounds | mean+2σ | mean+1σ | med+5·MAD | rank top-f |
|---|---|---|---|---|---|---|
| sweep 10v/0.25p | 8 | 533 | 79 | 788 | 96 | 1,066 |
| anchor 20v/0.25p | 15 | 1,283 | 556 | 3,136 | **104** | 6,415 |
| sweep 20v/0.50p | 10 | 280 | 130 | 454 | 69 | 2,800 |
| sweep 20v/0.75p | 5 | 236 | 0 | 274 | 88 | 1,180 |
| **total** | | | **765** | 4,652 | **357** | 11,461 |

**`rank top-f` is disqualified.** It flags f clients every round by
construction, so on an honest fleet it accuses f clients per round forever. Its
perfect recall column is an artefact of every archived run having exactly k=f
attackers. It is a ranking, not a detector.

**`mean+1σ` is disqualified.** It buys recall at 25% by accusing benign clients
six times more often than the shipped rule.

### H.120.3 The recommendation: median + 5·MAD

It **dominates the shipped rule on both axes at once**:

  * recall at the penetrations that matter: **100% at 20% and 25%**, against
    49% and 0%
  * false accusations on an honest fleet: **357 against 765**, roughly half,
    and 5.3x better on the largest fleet (104 against 556)

The median and the MAD each have a 50% breakdown point, so a minority of any
size cannot move them — which is exactly the property `mean + k*std` lacks.

**Its limits, stated:** 0% recall at >= 50% penetration, because at 50%
contamination the median itself sits inside the poisoner group. And it is
noisier on very small benign counts — at 5 benign clients it accuses 88 times
where the shipped rule accuses 0.

### H.120.4 What NOTHING fixes

**Coordinated poisoning inverts the sign.** Nine attackers submitting ONE
identical vector sit at pairwise distance 0 and score **0.0000**, while the lone
honest client scores 189. The attackers are the LOW group, so every rule that
hunts high outliers accuses the honest client — 283 false accusations in 283
rounds, for all four threshold rules. **The remedy is not a better threshold; it
is `KRUM_COLLAPSE_DUPLICATES`, which already refuses the round (H.82).**

**At 90% independent penetration no score rule can work either.** The poisoners
score 256 against the honest client's 189 — a margin of 1.35x — while the
natural benign spread within a single honest fleet is about 1.9x. The signal is
smaller than the noise it must be separated from.

### H.120.5 Not adopted

`FL_ATTACK_OUTLIER_SIGMA=2.0` and the mean/std rule are UNCHANGED. Adopting
median+MAD is a code change to `attack_detector.py` plus a new multiplier
setting, and it would make the detector's behaviour incomparable with §21, §23
and H.118. The evidence is recorded here so the decision can be made on it;
**the subsystem affects NAMING poisoners only** — Krum takes an argmin, not a
z-score, and selected an honest client in 1,283 of 1,283 rounds in H.118.

---

## H.121 — median + 5*MAD adopted as the FL outlier rule

**2026-08-19.** H.120's offline evaluation across 2,801 archived rounds is the
evidence; this is the adoption.

### H.121.1 What changed

`FL_ATTACK_RULE` selects the statistic the threshold is built from:

  * **`median_mad` (NEW DEFAULT)** — `median + FL_ATTACK_MAD_MULT * MAD`,
    multiplier 5.0, MAD scaled by 1.4826 so it reads next to a sigma
  * `mean_sigma` — `mean + FL_ATTACK_OUTLIER_SIGMA * std`, **reproduces every
    run up to and including H.118 exactly**

Both settings are registered (89 total), passed through compose to `fl_server`,
and written into `.env` from the registry. The threshold lives in ONE method,
`FLAttackDetector._threshold()`, which the conformance checker imports rather
than reimplementing. Both log lines now carry `rule=`, so a log states which
rule produced it.

**The default changed, and detector metrics before and after are therefore not
comparable.** That is deliberate — the change IS the point, and `mean_sigma`
reverts it with one environment variable.

### H.121.2 Verified against the real vector the shipped rule failed on

Round 1283 of `final_anchor_001`, five poisoners at ~352 among fifteen benign at
9.8-19.0:

| rule | threshold | poisoners flagged | benign flagged |
|---|---|---|---|
| `mean_sigma` (2.0) | 391.216 | **0 of 5** | 0 |
| `median_mad` (5.0) | **33.003** | **5 of 5** | 0 |

And on that round's fifteen BENIGN scores alone — an honest fleet:

| rule | flagged |
|---|---|
| `mean_sigma` | **1** (a false accusation) |
| `median_mad` | **0** |

The z-score of the lowest poisoner is 1.7321 against a bound of
sqrt((n-k)/k) = sqrt(3) = 1.7321. `tests/test_phase51_detector_rule.py`, 17
checks, asserts both the failure and its replacement.

### H.121.3 The validating run, and why it is 25 minutes not two hours

`benchmark/run_detector_validation.sh <tag>`. The detector reads Krum scores,
which every round produces — it needs no attack classes, no campaign cycling
and no naming, so nothing that forced H.118 to two hours applies. And the
false-accusation RATE is already measured on 2,801 archived rounds; the live
run establishes CONFORMANCE, not a new rate.

  * **cell A** — 15 min, 20 clients / 5 attackers. ~160 rounds, each an
    independent test of the implementation.
  * **cell B** — 10 min, 20 benign / 0 attackers, `KRUM_F=1`. **The one that
    matters most.** H.120's honest-fleet figures were SIMULATED by deleting
    poisoner scores from each round, but Krum scores come from all pairwise
    distances, so a real honest fleet produces different scores — not the same
    ones minus five. This removes the weakest link in the decision.

`benchmark/detector_conformance.py` recomputes the threshold from the scores the
log printed, using the shipped `_threshold()`, and diffs it against what was
logged. **Run end-to-end against a synthetic log built from 200 real score
vectors before shipping: 6/6, 0 threshold mismatches, 0 count mismatches** —
which is precisely the check H.118.7 records not having done for
`anchor_criterion.py`.

**What the short run does NOT buy**, and this is recorded rather than glossed:
a live false-accusation rate that stands on its own. At 15 minutes the interval
around ~13 expected events is wide. **The rate is sourced from H.120; the live
cells establish that the implementation obeys the rule and that a real honest
fleet behaves like the simulated one.**

### H.121.4 Unchanged

Krum itself. It takes an ARGMIN, not a z-score, and selected an honest client in
1,283 of 1,283 rounds in H.118. Every Krum figure in FINDINGS §20-§23 stands;
this subsystem NAMES poisoners and nothing more.

---

## H.122 — Attacker tab, per-service telemetry, and a map that was claiming a rule it did not implement

**2026-08-19.** Two asks: an attacker tab, and a check that the map works.

### H.122.1 The audit — what the harness printed and nothing consumed

Every distinct message shape in a 1.3M-line log, normalised and counted. The
attacker was the worst served: **not one attacker metric was surfaced
anywhere**, which is why there was no tab to put one on.

Missing before this entry, by service:

**Attacker** — current campaign class, its message count, the REAL recorded
sender being replayed, campaigns completed, replay laps, idle gap between
campaigns, `attack_mode` list, and **every FL poisoning field**: strength,
noise L2, sent delta L2, windows generated, rounds poisoned.

**Vehicle** — `fit()`/`evaluate()` loss and accuracy, the ContinualTrainer's
window composition (`total/train/val/anchor/classes`), gated ATTACK SUSPECTED
counts (the H.47 pre-blacklist state), peer alerts, trajectory session
boundaries, identity-key activations.

**FL server** — FedProx per-round config (epochs/batch/mu/lr), AggregationMetrics
(n, score, mean, std), the attack detector's threshold/rule/flagged, persistent
poisoners, the running robustness tally, checkpoints written.

### H.122.2 Where it went, and why not in the dashboard

`analyse_sweep.telemetry()`, merged into `analyse()` as `out["telemetry"]`.

It goes in the ONE log parser because `state.py`'s rule is that every panel
value is a field of an `analyse()` result. A parser living in the live view
would be exactly the second source of truth that rule forbids — and the CLI
would still not be able to show any of it. Deliberately separate from the
verdict/blacklist tiers: **nothing here feeds a precision, a detection rate or
a robustness figure.** Everything is a COUNT of a logged event or the LAST
value printed.

Verified against `final_anchor_001`: five attackers with class, sender, message
count, 38-41 campaigns each, 7-11 laps, strength 1.0, noise L2 ~104.3, sent
delta L2 ~104.5. Vehicle side shows `anchor=800 classes=14` — the H.117 anchor
visible for the first time, and `train=1600` against `total_windows=1000`
confirming the 1:1 mixture.

`detector_rule` reads **None** on that log rather than guessing `mean_sigma`:
the run predates H.121 and does not say, and guessing which rule produced a
threshold is how a reader concludes the wrong thing about why nothing was
flagged.

### H.122.3 The map was claiming a rule it did not implement

`map.js`'s header states the M1/M2 rule: *"a vehicle is drawn only on its own
scenario's canvas, so a run spanning maps degrades into honest small
multiples."* **The code did no such thing.** It drew ONE canvas and took its
label from `run.scenario`, which `state.py` set from **whichever replay line it
matched first**.

Two linked defects:

  * a BSM carries **no scenario field**, and neither does a position record —
    nothing in the live feed says which map a sender is on, so small multiples
    are **not implementable** from this data
  * under `REPLAY_SCENARIO=all` — still a legal setting — the header would name
    one map out of four and every vehicle would be drawn on it, kilometres
    apart and side by side: precisely the "plausible but false single frame"
    the rule exists to forbid

It was invisible only because H.57 pinned the scenario.

**Fixed by refusing.** `state.py` now collects the SET of scenarios and leaves
`scenario` as None when there is more than one, rather than picking arbitrarily.
`map.js` draws nothing when the set has more than one entry and says why, naming
the scenarios it saw. Refusing to draw is the honest degradation; inventing a
frame is not. The header now describes what the code does.

### H.122.4 Tested, including the parts a browser usually hides

`map.js` was exercised headlessly under node with a DOM stub: a single-scenario
payload builds one SVG with 8 circles for 4 senders; a three-scenario payload
draws **zero** and returns the refusal text; the empty state explains itself.

End to end against the real 49 MB log: the server returns 200 on `/`, `/app.js`,
`/map.js`, `/style.css` and `/api/state`, and mid-replay `/api/state` carries all
five attackers with their live campaign and poisoning fields.

`tests/test_phase48_live_dashboard.py` +16 checks ([U] telemetry, [V] the map
refusal), including that the attacker renderer **compiles no regex of its own**.
The tab contract moved from six to seven, pinned so a tab without a renderer
cannot ship as a blank panel. Suite **48 files, 1,621 checks, 0 failures**.

**A note on how this was written.** The first attempt to append these tests went
through a heredoc, whose `\n` collapsed before Python saw it and broke the file
— the sixth recorded instance. Restored by excision, then re-applied from a
file. The rule already exists in this record and was not followed.

### H.121.5 The first det_v1 run aborted on a SUCCESSFUL match

**2026-08-19.** `run_detector_validation.sh` stopped cell A with *"the detector
never logged its rule"*. It had. Eight seconds after the cell started the server
logged, verbatim:

    [FLAttackDetector] Initialised: rule=median_mad sigma=2.0 mad_mult=5.0

**The gate was the bug, not the rule.** It read

    if ! docker compose logs 2>/dev/null | grep -q "…Initialised: rule="; then

Under `set -o pipefail`, `grep -q` exits the instant it matches; the producer
takes SIGPIPE; the PIPELINE status becomes **141**; `if !` inverts it and the
gate fires **because** the string was found. Reproduced in isolation: a large
producer into `grep -q` returns 141 while `grep -c` over the same input returns
0 and the correct count.

`run_anchor_validation.sh` was never affected — its equivalent gate already used
`grep -c` inside a command substitution, which reads to the end.

**Fixed** by counting, with `|| true`, and the failure message now separates
"the server has not started yet" from "the setting did not arrive" by reporting
how many fl_server lines were seen at all.

**Regression check, and it was verified to fail on the broken form**
(`tests/test_phase51_detector_rule.py` [E]): every `pipefail` script is scanned
for a pipeline whose status is TESTED and whose last stage can exit early. It is
asserted on COMMAND lines only — each of these scripts now explains the trap in
a comment that necessarily contains the banned pattern, which is the self-match
trap for the sixth time.

### H.121.6 What the aborted run already established

The 9,623 lines captured before the abort carry three complete rounds, and the
conformance checker returns **PASS 6/6** on them:

  * threshold recomputes **exactly** from the logged scores — 3 rounds, 0
    mismatches
  * flag COUNT matches the recomputed rule — 0 mismatches
  * **recall 100%** over 15 poisoner-rounds; first flag in round 1
  * **0 false accusations** over 45 benign client-rounds
  * five distinct persistent poisoners named — and these are Flower CIDs, which
    are stable within a session, so five names is exactly the five containers

**Conformance is therefore already established**: the shipped implementation and
the independent offline implementation agree to four decimal places on real
scores. What the abort cost is the cell-B honest-fleet measurement, which is the
one that removes H.120's simulation approximation — and three rounds is thin
evidence for the flag-count property.

The image is confirmed good (it logged `rule=median_mad`), so the re-run can
skip the build.

---

## H.123 — The run scripts are now EXECUTED by the suite, and a combined runner

**2026-08-19.** H.121.5's gate shipped broken because nothing ever ran it — its
source was read, not executed. Phase 51 [E] bans the pattern; a source-level ban
only catches the mistake already made once.

### H.123.1 `tests/test_phase52_runner_scripts.py` — 20 checks, executed

A stub `docker` on PATH answers `compose logs` from a canned file, so every
branch of both runners executes in seconds with no daemon: the gate passing, the
gate firing, the preflight refusals, and the combined wrapper's hand-off.

**[C] is the check that matters: a 60,000-line canned log**, which is the SIGPIPE
condition. **Verified to FAIL against the broken gate** — `grep -q` reintroduced,
[C1] and [C2] both fail, exit 1; restored, 20/20.

### H.123.2 The test harness was itself testing nothing, twice

Both were found by running it rather than reading it, which is the whole point.

**Environment did not cross into WSL.** `bash` here is WSL, which imports only
the variables named in `WSLENV`; `PATH` is special-cased, so the stub was found
while `RULE_WAIT_S`, `DUR_A` and `SKIP_BUILD` all arrived EMPTY — the script ran
with production defaults (900 s cells) and every check "passed" while testing
nothing. `bash -c` arguments do not cross either. Fixed by writing a driver
script that carries the exports, the PATH and the `cd` inside itself, so nothing
needs translating. **[A4] now asserts the knobs arrived**, so this cannot recur
silently.

**The stub masked the very signal under test.** `cat "$STUB_LOG"; exit 0`
swallowed cat's status, so a reader closing the pipe early produced a stub exit
of 0 — the stub PASSED a gate the real `docker compose logs` fails. Changed to
`exec cat`, which makes cat's status the stub's. Before this, [C] passed against
the broken gate; after it, [C] fails against it, as verified above.

### H.123.3 `benchmark/run_with_dashboard.sh`

    bash benchmark/run_with_dashboard.sh det_v2
    bash benchmark/run_with_dashboard.sh anchor_v2 --anchor

It **wraps** a validation script rather than reimplementing one — the criterion
and the gates stay in one place, and the last two defects here were both a
second copy disagreeing with the first.

**The one thing that needed solving:** the detector run tears the stack down
between its two cells, so `docker compose logs -f` exits there and a single
follower would stop, leaving the dashboard STALE for the rest of the run. The
follower RE-ATTACHES in a loop, appending to one file, so the page sees a single
continuously growing log across both cells. `-t` since Fix D, so the dashboard's
pacing and `analyse_sweep` read the same nanosecond stamps.

The map works during a live run because compose publishes Redis on 6379 and the
BSM keys are in the repo. `DASH_BIND=0.0.0.0` to reach it from another machine;
the default stays local.

Suite: **49 files, 1,642 checks, 0 failures.**

---

## H.124 — The BSM subscriber gave up after ONE attempt, so the map never drew

**2026-08-19, found by watching det_v2 live.** Every panel rendered; the map
said, correctly:

    no broker at 127.0.0.1:6379 (Error 111 … Connection refused)

The panel was right and the subscriber was wrong. `run_with_dashboard.sh`
starts the dashboard first so the log is captured from the beginning; the fleet
came up **3 minutes 45 seconds later**, after the `--no-cache` build. The
subscriber made ONE connection attempt, failed, set an honest reason and **let
its thread die**. Redis was then up for the rest of the run and the map stayed
empty throughout.

**A correctly ordered start would not have saved it either.** The detector
validation tears the stack down between its two cells, so the broker dies and
returns BY DESIGN — the map would have gone dark at cell B regardless.

### H.124.1 The original reasoning was half right

Retries were disabled deliberately (H.106): with the library's defaults a
subscriber pointed at a dead port never surfaced a failure at all, because
`ping()` blocked inside an opaque retry while the panel showed a reason that was
untrue. That diagnosis was correct. The remedy conflated **silent** retry with
**visible** retry. What has to hold is that `connected` is never true while
disconnected and that the reason names the current attempt — not that the thread
stops.

### H.124.2 What it does now

An outer loop: connect, consume, and on any failure set a reason naming the
endpoint, the attempt number and the delay, then wait and try again. Per-attempt
library retries stay OFF, so the wait stays this loop's — countable and visible
— instead of disappearing inside `ping()`. A mid-run read error drops out to
reconnect rather than spinning on a dead socket, which is the teardown case.
Backoff is linear and capped at 15 s, not exponential: the gaps to ride out are
a docker build or a teardown, and an exponential backoff would still be asleep
when the broker returned. The wait is on the stop event, never `sleep()`, so
`stop()` never has to outlast a backoff.

### H.124.3 The test contract changed, and the new property is EXERCISED

Test [M] required the thread to EXIT. It now requires the opposite, with the
reason for the change recorded beside it. Added: `stop()` ends it promptly
mid-backoff, and — the property the whole change exists for — **it recovers**,
verified by patching the client to fail twice and then succeed, then asserting
`connected` becomes true and the attempt count is carried.

Suite: **49 files, 1,649 checks, 0 failures.**

### H.124.4 Not a workaround, but useful while a run is in flight

A second dashboard instance on another port, started AFTER the fleet, reads the
same live log and connects immediately:

    python benchmark/live/serve.py --live benchmark/results/live/<tag>.live.log \
      --bind 0.0.0.0 --port 8100 --subscribe

Also recorded because it was needed live: **`0.0.0.0` is a bind address, not a
destination.** `DASH_BIND=0.0.0.0` makes the server listen everywhere; the
browser must still be pointed at `localhost` or the host's real address.

---

## H.125 — det_v2: the rule PASSES, cell B cannot work, and four dashboard defects

**2026-08-19.** `run_with_dashboard.sh det_v2`, both cells, watched live.

### H.125.1 Cell A: PASS 6/6 — the rule conforms

150 rounds diffed. Threshold recomputes from the logged scores, flag COUNT
matches in **every** round, **recall 100% over 750 poisoner-rounds**, first flag
in round 1, five persistent poisoners named (Flower CIDs, stable within a
session, so five names is exactly the five containers). **False accusations: 3
over 2,250 benign client-rounds = 0.13%**, against the offline 0.54%.

**The first evaluation reported FAIL, and the checker was wrong, not the
detector.** Three of 150 thresholds differed by ~5.3e-4 against a hard-coded
5e-4 bound. The scores are printed to FOUR DECIMALS, so a recompute from the log
carries up to 5e-5 per input, and `median + 5*MAD` amplifies that: the centre
contributes 5e-5 and the dispersion term `mult * 1.4826 * 1e-4`. Confirmed
rather than argued — perturbing each printed score within its rounding interval
puts the logged 18.451 inside the reachable range 18.4498-18.4511. The tolerance
is now DERIVED from the print precision and shown in the output. The flag count
matched in all 150 rounds throughout, which is the property that decides
anything.

### H.125.2 Cell B cannot work, by construction

**Every round was VACUOUS: all 20 clients reported 0 training samples.** With no
attackers there is no attack traffic, so no vehicle's IDS produces a confident
Stage 2 verdict, so nothing enters the replay buffer, so every client abstains
and Krum never scores. No scores means no detector lines and nothing to diff.

**The clean-fleet cell is therefore not obtainable from this harness**, and that
is a design error in H.121.3 — not a run failure. It was meant to remove H.120's
simulation approximation (honest-fleet figures were produced by DELETING
poisoner scores from each round). That approximation stands, and is now stated
as permanent rather than pending.

What partially replaces it: **cell A's own benign population**, 2,250
client-rounds with 3 false flags. Those are real Krum scores from a real fleet;
what they are not is a fleet with NO poisoners in the score vector.

### H.125.3 Four dashboard defects, all reported from watching it

**1 and 3 share one cause.** A two-cell run writes ONE live log — two
`fl_server` banners — and every number was computed over the whole file. The
header kept reading 15 benign / 5 attackers while cell B ran 20 benign and none,
and the attacker tab never emptied. `analyse_sweep.segments()` now marks each
`docker compose up`, and the live engine analyses the CURRENT segment. It
SELECTS input; it does not compute, so state.py's rule is untouched. Verified on
the real log: `segment 2 of 2, fleet 20, attackers 0, attacker tab empty`.

**2. Crypto mode was logged from the start and never surfaced.** 120 transitions
in cell A; the tab could say how many escalations had happened but not whether
anyone was still escalated. Telemetry now carries the last transition per
vehicle and a "secure right now" count. A vehicle that never changed mode is
ABSENT rather than shown as normal — it may not have started, and normal would
be a claim. Cell A ends with all 15 at normal, 60 escalations / 60 reverts.

**4. The Sybil pill shipped reading "mode unknown"**, which is a claim. The
renderer already distinguished absent from unknown; the STATIC default did not,
and that is what a reader saw. `trafficCongestionSybil` was simply never
replayed in this run. Default is now "awaiting data".

### H.125.4 A flaky test, chased rather than tolerated

Test [J] failed about one run in eight. Two causes, both in the test: `_tmp()`
returned a FIXED path in the shared temp directory, and the SSE reader connected
after a fixed 1 s sleep while the replay ran at speed 2000 — the whole 600 s log
finished in under a second, so the test raced the run and sometimes lost. Temp
paths are now per-process, the reader waits for the port instead of sleeping,
and the replay runs at 50x. **8 of 8 clean afterwards**; it was never
reproducible in isolation (0 in 30), which is what a cross-test interaction
looks like.

Suite: **49 files, 1,664 checks, 0 failures.**

---

## H.126 — Thirty telemetry fields were parsed and rendered nowhere

**2026-08-19.** Asked directly whether the H.122 inventory was implemented, and
checked rather than answered from memory. It was not:

| section | parsed | rendered before this entry |
|---|---|---|
| attacker | 13 | **13** |
| vehicle | 17 | **2** (only the crypto pair, added later in H.125) |
| FL server | 21 | **1** (`detector_persistent`) |

H.122 added the parser and the attacker tab, and stopped there. The other
thirty fields were recomputed on every parse cycle and displayed to nobody —
invisible work, paid for continuously.

**The claim that misled.** H.122's summary said "all of it now lives in
`analyse_sweep.telemetry()`", which was true and precise about PARSING. It sat
beside a list headed "missing from the dashboard", and read as "now visible".
Two different claims; the summary blurred them.

### H.126.1 What now renders

**FL tab** — aggregation (round, clients, selected/mean/std score, note), the
detector (rule, threshold, round, flagged, persistent count), the running
robustness tally and checkpoints; and a second panel for local training:
FedProx's per-round config, fit/evaluate loss and accuracy, and the
ContinualTrainer composition including `anchor` and `classes`.

**Consequences tab** — the H.47 gate's PRE-blacklist state: detections seen and
deliberately not acted on, peer alerts received, replay session boundaries,
identity-key activations. Counted events, never summed into a precision.

Verified against `det_v2_A.log`: rule `median_mad`, threshold 26.4981, 5 flagged,
robustness 149/150 (99.3%), 15 checkpoints, fit 0.0337/0.9946, and
`total_windows=1000 train=1600 anchor=800 classes=14` — the H.117 1:1 anchor
mixture legible on the page for the first time.

### H.126.2 The check that stops it recurring

`tests/test_phase48` [Z] parses a fixture exercising every branch and asserts
each resulting field name appears in `app.js` **with comments stripped** — this
module's comments name fields while explaining them, and a raw substring test
would count an explanation as a use (the self-match trap, six recorded times).
[Z2] guards the fixture itself, so [Z1] cannot pass by finding nothing to check.

**Verified to fail when a field is un-rendered**: deleting the `anchor windows`
row makes [Z1] report `vehicle.trainer_anchor` and exit 1.

Suite: **49 files, 1,666 checks, 0 failures.**

---

## H.127 — two dashboard defects found by inspection, before a run (2026-08-19)

A pre-run walk of the seven tabs, enumerating what each one actually renders
against what the parser produces. Both defects are silent: neither raises,
neither logs, and both produce a page that looks finished.

### 1. `co-gate` named two elements

`page.html` declared `<div class="plot" id="co-gate">` for the "verdicts
against consequences" chart and, after H.126, `<table id="co-gate">` for
"before the gate fires". `getElementById` returns the FIRST match, so:

- `chart('co-gate')` initialised ECharts on the div;
- `table($('co-gate'), ...)` then resolved to the SAME div and overwrote its
  `innerHTML`.

Net effect on every render of the Consequences tab: the chart was destroyed and
the H.126 gate table appeared inside the wrong card, leaving the card that
should hold it empty. This is the "two declarations, one silently wins" failure
class again — twelve recorded instances in configuration, now one in the DOM.

Fixed by renaming the table to `co-pregate`.

### 2. The Sybil mode pill could never say "multi-identity"

`renderConseq` decided the mode with:

    const multi = (d.notices || []).some(n => /multi-identity/i.test(n));

`state.py` appends to `notices` in exactly two places, both error handlers
(`analyse() failed`, `engine:`). Nothing ever wrote a multi-identity notice, so
the branch was unreachable and a H.79 multi-identity run would have been
labelled **"single-identity replay"** — a false statement about which
experiment ran, on the one metric CLAUDE.md says must never be aggregated
across the two modes.

The mode IS legible in the log: the multi-identity path sets the replayed
sender to `<N phantom identities>` (`attacker/generator.py`), and the campaign
switch line prints it. `telemetry()` now carries a per-attacker `sybil_multi`,
set from that marker and **sticky** — the Sybil campaign ends and another class
starts, and the run is still a multi-identity run; a non-sticky flag would
relabel the whole page the moment the campaign rotated.

Neither defect would have been caught by the run itself. Defect 1 renders a
plausible page (a chart missing where a table sits is not obviously wrong), and
defect 2 only misreports under a flag that is OFF by default.

### Checks added (7)

- `[ID1]` no element id is declared twice — **verified to fail** against the
  pre-fix `page.html`, reporting `co-gate`.
- `[ID2]` the mirror: every id a renderer targets exists in the page. A
  renderer aimed at a missing id fails silently, because `chart()` returns null
  and `table()` returns early.
- `[SY1]-[SY5]` single- and multi-identity Sybil are told apart, the flag
  survives campaign rotation, and the renderer no longer sniffs `notices`.

Suite: **49 files, 1,673 checks, 0 failures.**

---

## H.128 — One requirements file, and three ops scripts (2026-08-19)

**Trigger.** The run machine had every container dependency and the documented
host file installed. Two test files died before their first check:

    File "tests/test_phase35_runtime_config.py", line 47, in <module>
        import yaml
    ModuleNotFoundError: No module named 'yaml'

`yaml` was imported by three test files and one benchmark tool and declared in
NO requirements file anywhere. So were `pypdf` and `psutil`. And
`benchmark/requirements.txt` deliberately excludes torch, lightgbm and flwr as
"container concerns" — true of the containers, false of the test suite, which
imports all three on the host.

Same shape as the header of that file's own docstring describes: one consumer
has it, the other does not.

### H.128.1 `requirements.txt` — includes, never copies

The root file `-r`-includes all five existing per-service files and adds only
the three that were undeclared. It does NOT restate a single pin.

Copying `pqcrypto==0.3.4` here would have created a SIXTH declaration of it, and
`tests/test_phase47_host_env.py` reads `benchmark/requirements.txt`
specifically as the host authority. Inclusion keeps one definition per pin and
leaves that test meaningful.

### H.128.2 `run.sh` — build, run, capture, analyse, serve

The general-purpose entry point that did not exist. `run_detector_validation.sh`
and `run_anchor_validation.sh` carry pre-registered criteria and gates; there
was nothing for "run the system and tell me what happened".

Twelve steps: preflight, keys, build (`--no-cache` by default), up with FL
sizing derived from the fleet, a readiness gate, the re-attaching log follower,
the dashboard, the timed run, capture with `-t`, teardown, analyse, serve.

Three things it refuses, each before creating anything:

- a non-integer count;
- zero benign vehicles (no IDS, so nothing detects anything);
- a fleet below Krum's floor of `KRUM_F+3`, where no round ever starts.

It also WARNS, without refusing, when `KRUM_F >= (n-2)/2` — rounds run, but the
guarantee is void and the logs must not be read as Byzantine robustness (H.77).

`MIN_FIT_CLIENTS`/`MIN_AVAIL_CLIENTS` are set to the whole fleet. Compose
leaves them unset on purpose because it cannot know the scale; this script
does, and unset means `server.py` derives `KRUM_F+3` and a round can start on a
subset — Krum then scores a sample rather than the fleet.

### H.128.3 `stop.sh` — ordered, because order is the bug

`docker compose down` alone leaves two host processes behind: the follower,
whose re-attach loop treats the teardown as a transient disconnect and spins,
and the dashboard, holding port 8099 so the next run fails to bind — a leftover
process that reads as a code fault.

The follower is stopped FIRST, via its own sentinel plus a kill; the dashboard
gets TERM and five seconds before KILL, because a `-9` can leave the socket in
TIME_WAIT. `--status` reports without changing anything.

### H.128.4 `doctor.sh` — the check preflight structurally cannot do

`preflight.py` uses only the standard library so it works on a bare machine.
That design has one hole: it cannot verify the project's Python dependencies,
because verifying would require them. That hole is exactly what shipped.

`doctor.sh` DERIVES the dependency list — every top-level import in the repo,
minus `sys.stdlib_module_names`, minus this repo's own modules and package
directories — so it cannot go stale the way a hand-written list did. It also
checks the pqcrypto pin, docker, `.env`, ports, and runs preflight, then the
suite. `--debug` dumps container state, tracebacks and signs of life.

### H.128.5 Phase 53 found a SIGPIPE bug in doctor.sh itself

`ss -ltn | grep -q ":${p} "` under `set -o pipefail`: grep exits at the first
match, `ss` takes SIGPIPE, the pipeline returns 141, and the `if` reads FALSE.
**A port that WAS in use would have been reported free** — the H.123 defect,
reproduced in new code by the person who wrote the ban on it. Found because
[F1] executes over all three scripts rather than trusting the author.

### Checks added (49, in tests/test_phase53_ops_scripts.py)

Executed against a stub `docker`, never asserted from source.

- `[A5]` every third-party import in the repo is reachable from the root file,
  derived independently of `doctor.sh` — if the two derivations disagree, one
  is wrong about what the repo needs, and a test importing the script's own
  logic could not tell.
- `[B6]` a refused run creates NO run directory. The floor check originally
  ran after `mkdir`, so a refusal left a half-made directory that blocked the
  retry fixing the mistake.
- `[D3]` **the test that matters**: a module that cannot exist is introduced
  into the tree, and doctor must find it, name its consumer, and exit non-zero.
  That is the `yaml` failure reproduced. A doctor listing only installed
  modules would pass everything else while catching nothing.
- `[E2]` the follower sentinel is written before compose goes down.
- `[F1]` no piped `grep -q` in any of the three. Caught the live bug above.

Suite: **50 files, 1,722 checks, 0 failures.**

---

## H.129 — dash_v1: the anchor holds at 15 minutes, and four display defects

**2026-08-19.** `run_with_dashboard.sh dash_v1`, cell A 15 benign + 5 attackers
for 900 s, cell B 20 benign + 0 attackers for 60 s, watched live.

### H.129.1 The result: 8.46 effective output labels from 12 classes

**The H.117 pre-registered criterion is MET on a 15-minute cell.** Effective
output labels **8.46** against 12 classes presented (effective 9.42), ratio
**0.90**; the criterion is `>= 8 when >= 8 classes are presented`. Every trained
run before the anchor emitted **3.9-5.4** whatever it was shown.

This is a SECOND, independent confirmation of H.118 at one eighth the duration
(15 min against 2 h) and with a different mix (`ATTACK_MODE=random`, 12 classes
against a pinned 10). It is not a replacement for H.118 — shorter, fewer
rounds, different classes — but the ~4-5 label ceiling does not reappear.

Detection: **30,512 verdicts, 0 false positives, precision 1.0000**, 92
blacklists all true positive, **0 replay discards**, crypto **60/60 symmetric**,
Krum **164/164 valid, 0 tied, 0 degenerate, 0 vacuous**.

### H.129.2 Cell A detector conformance: PASS 6/6, again

164 rounds diffed at a tolerance DERIVED from 4-dp printing (1.19e-03), 0
mismatches on threshold and 0 on flag count. **Recall 100% over 820
poisoner-rounds**, first flag in round 1, and **0 false flags over 2,460 benign
client-rounds** against the offline 0.54%. `median + 5*MAD` conforms.

Cell B was INCONCLUSIVE for the third time, for the reason H.125.2 established:
0 attackers -> no attack traffic -> empty replay buffers -> **4/4 rounds
VACUOUS** -> no Krum scores to diff. Its 35 verdicts are all false positives on
an honest fleet, which is the L10 rate and not a new observation.

### H.129.3 Four display defects, none affecting a metric

**1. "attack classes" read 1 for a run that replayed 12.** The tile counted
`attack_mode`, the CONFIGURED string, and `ATTACK_MODE=random` is ONE string
however many classes it draws. Telemetry now carries `classes_seen` per
attacker, from the campaign lines.

Counting only "switched to" lines gives **11**, not 12: an attacker's FIRST
campaign logs `Starting REAL` and never a switch, so `suddenStop` was invisible.
Both lines are now scanned, and the Attacker tab agrees with the Detection tab.

**2. "poison strength" printed `1`.** The value was right — every attacker
logged `strength=1.0000` — but JS `Number.isInteger(1.0)` is true, so `num()`
dropped the precision and a measurement read as a placeholder beside the note
"s in (0,1]". It now routes through the same fixed-precision helper as every
other rate.

**3. The per-class row could not be reconciled by a reader.** It showed
`sent 192, detected 240, rate 0.0833`, and the rate is
`detected / (sent x RECEIVERS)` — every vehicle classifies every broadcast, so
one sent message is 15 chances to detect. `possible` was in the payload and
displayed nowhere, so `detected > sent` looked like a defect. The multiplied
denominator is now a column, the formula is in the caption, and the Sybil card
carries the same column so the two cannot imply different denominators.

**4. `stage1_only` was in the payload and ignored.** `trafficCongestionSybil`
is outside Stage 2's 14-way output space, so its ~0% exact naming is
STRUCTURAL, not a failure — the analyser's terminal output has always said so
and the page did not, leaving it reading as the worst row in the table. Now
marked and explained, with H.46's caveat that a runtime Sybil number describes
a SINGLE-identity replay.

### H.129.4 Two things NOT defects, recorded so they are not re-investigated

`timeDelayAttack`: 298 sent, **1 detected**, 0.0%. Consistent with the offline
model — Stage 1 recall failure, F1 0.000 (Part E). Not new.

`suddenConstantSpeed`: **0% exact naming, 98% family**, named `zeroSpeedReport`
in ~100% of verdicts. A sibling within SpeedFalsification, and the same
concentrated exact-vs-family gap FINDINGS 3.4 records.

### Checks added (15)

- `[CF1]-[CF6]` configured is not measured, including `[CF3]`: a first campaign
  logs no switch and must still be counted.
- `[DN1]-[DN7]` a rate is shown with its denominator, and a structurally
  unnameable class is marked and explained.
- `[PS1]-[PS2]` a measured value is formatted as one, even at exactly 1.

Suite: **50 files, 1,737 checks, 0 failures.**

---

## H.130 — The clean-fleet cell removed, and an operating manual (2026-08-19)

### H.130.1 Cell B is gone, and the reason is recorded

`run_detector_validation.sh` ran two cells. The second — 20 benign, 0
attackers — existed to remove H.120's approximation: its honest-fleet figures
were SIMULATED by deleting poisoner scores from each round, and real Krum
scores come from ALL pairwise distances, so an honest fleet is not the same
scores minus five.

It was INCONCLUSIVE all three times it ran (det_v1, det_v2, dash_v1), and the
cause is structural rather than flaky. **No attackers means no attack traffic,
so no vehicle's IDS reaches a confident Stage 2 verdict, so nothing enters a
replay buffer, so every client abstains and Krum never scores.** No scores
means no detector lines and nothing to diff. dash_v1: **4/4 rounds VACUOUS**.

**H.120's simulated honest-fleet figures therefore STAND PERMANENTLY.** What
partially replaces the cell is cell A's own benign population — dash_v1 gave
**2,460 benign client-rounds with zero false flags**. Those are real Krum
scores from a real fleet; what they are not is a fleet with no poisoners in the
score vector.

Removed rather than left failing: a cell that fails every run teaches a reader
to ignore a failing cell. The script is now ONE cell, its exit status is cell
A's alone, and the removal reasoning lives in its header so the next reader
does not re-add it from the old docstring's description of what it was for.
Re-adding it requires making an idle vehicle contribute training windows —
a change to the replay buffer, not to the script.

### H.130.2 `RUNNING.md`, and two documents that disagreed

`project/RUNNING.md` is the operating manual: `requirements.txt`, `doctor.sh`,
`run.sh`, `stop.sh`, every option each takes, the dashboard's flags and its
seven tabs, the validation runners, and the two configuration settings that
decide whether a number is comparable to the record.

Writing it exposed that `SETUP.md` sections 3-4 and `README.md`'s run section
BOTH described how to build, run and stop — three documents, the two-sources-
of-truth shape recorded twelve times. Both now defer to `RUNNING.md` and keep
only what is unique to them.

Two pieces of that advice were also STALE and are corrected rather than left
pointing at a wrong file:

- **"lower `MIN_FIT_CLIENTS`/`MIN_AVAIL_CLIENTS` in `docker-compose.yml`"** —
  they are unset there DELIBERATELY (H.20/H.23) so `server.py` derives
  `KRUM_F+3`, and `.env` is the one file an operator edits (H.75.6). `run.sh`
  sets them from the fleet it is starting.
- **"`docker compose down`" as the stop instruction** — after `run.sh` that
  leaves the dashboard holding port 8099 and the follower re-attaching to a
  stack that no longer exists.

README's seven-command pipeline was `run.sh` minus the readiness gate, so its
`sleep 600` counted 41-80 s of container boot as run time.

### Checks added (8)

`[G1]-[G8]` in phase 52: no second cell is invoked, `DUR_B` is gone, no
`VERDICT_B` is written, conformance is not run against a B log, the exit status
is cell A's alone — and the REASON is in the script, H.120's figures are marked
permanent, and the condition for ever re-adding it is stated.

Suite: **50 files, 1,745 checks, 0 failures.**

---

## H.131 — run.sh gains the recorded experimental axes, and `-e` (2026-08-19)

### H.131.1 The design rule, and why the flag list is short

`.env` is THE configuration surface (H.75.6). A named flag per setting would
make `run.sh` a SECOND surface and reintroduce the exact failure that file
exists to close. So:

- a NAMED flag only where the setting is an axis a recorded experiment varied
  PER RUN while `.env` stayed put;
- **`-e VAR=VALUE`**, repeatable, for everything else — it passes through
  without `run.sh` knowing anything about the name, so it cannot drift;
- every flag is PURE PASSTHROUGH: the variable is ABSENT unless the flag is
  given, never set to empty. H.75.10 is why that matters —
  `os.environ.get(NAME, default)` applies its default only when the name is
  ABSENT, so an empty passthrough silently overrides the registry with `""`.

Fifteen named settings, each traceable to a recorded run: the Stage 1 operating
point, the H.47 gate's two parameters, continual training and both anchor
knobs, poison strength, coordination seed, duplicate collapse, the detector
rule, multi-identity Sybil, packet loss, scenario, split and attack mode.

**`--threshold` already existed** and was renamed `--stage1-threshold`, with
the old spelling still accepted. "Threshold" alone is ambiguous in this system:
Stage 1, the H.47 blacklist gate, and the FL attack detector each have one.

### H.131.2 Deliberately NOT exposed

`V2V_RANGE_GATE` gates on the CLAIMED position, so it SUPPRESSES position
falsification and must never be on for a detection-rate measurement (H.57). It
has no flag, and the usage text says so rather than leaving the omission to
look like an oversight. `-e` reaches it for anyone who knows why they want it.

### H.131.3 `REPLAY_SPLIT` warns rather than being hidden

Exposing it is safer than not. An operator who needs another split will
otherwise edit `.env`, where the change persists silently into the next twenty
runs; a flag is deliberate per run. Anything but `Test` prints a warning BEFORE
the run header — after it, nobody reads it — saying that Test is the split the
IDS did not train on and that a figure from another split is measured on
memorised data.

### H.131.4 The manual is checked against the scripts, both directions

`[RM]` scopes RUNNING.md by section and compares each script's real argument
parser against what the manual documents. Both directions, because the failures
differ: a documented flag that does not exist wastes a run, and an undocumented
one is invisible — which is how `--threshold` came to be asked for while
already implemented.

**It immediately caught a real error.** RUNNING.md wrote `--no-cache` as though
it were a flag; it was only the default, so typing it produced "unknown
option". `run.sh` now accepts it explicitly — someone will type it, and
"unknown option" is a bad way to learn it is the default.

### H.131.5 Stage 1's operating point promoted to its own section

It is the setting most likely to make two runs incomparable, and it was a
footnote in section 7. Section 3.1 now states both values with what each IS —
the artifact's calibrated **0.9681** when unset, and the **0.9950** every sweep
in FINDINGS 20 ran at — and says plainly that a verdict count, FP rate or
blacklist precision compares only against a figure taken at the same one.
`run.sh` prints the same statement in its header and in `RUN_INFO.txt`.

### Checks added (24)

`[OP1]-[OP7]` passthrough semantics, including that every named flag maps to a
REGISTERED setting and that the withheld one is explained.
`[SP1]-[SP4]` a non-Test split warns, before the header, and Test does not —
a warning that fires always is a warning that stops working.
`[RM0]-[RM6]` the manual and the scripts agree on every flag.

Suite: **50 files, 1,769 checks, 0 failures.**

### Open, and NOT resolved unilaterally

`tests/test_phase35 [6d]` asserts every `.env` value equals its registry
default. `.env` on the dev machine now carries
`IDS_STAGE1_THRESHOLD=0.995`, so that check FAILS.

This is a genuine tension in the design, not a defect introduced here: CLAUDE.md
says `.env` is "the ONE file an operator edits" AND the suite asserts `.env`
mirrors the registry. Both cannot hold once anyone edits it. The `.env` edit
was NOT reverted and `[6d]` was NOT weakened — a check that has caught twelve
drift failures does not get relaxed to make a red light green. See the decision
recorded with the user.

---

## H.132 — Cross-document audit: the currency checker was not checking the deliverables (2026-08-19)

A coverage-and-currency audit across every document, log and version: PAPER,
REPORT, PAPER_OUTLINE, FINDINGS, METRICS_FOR_PAPER, RELATED_WORK_FOR_PAPER,
BUILD_PLAN, README, SETUP, RUNNING, DASHBOARD_SPEC and both CLAUDE.md copies.

### H.132.1 Coverage: 46 topics, no paper-facing gap

Mechanically checked, from the abandoned CNN+GRU+Attention detector and the
original balanced VeReMi through to the anchor and the detector rule. **Every
topic appears in at least one paper-facing document.** The only two that do not
are `run.sh`/`stop.sh`/`doctor.sh` and `requirements.txt` — correctly, because
tooling is not a result.

### H.132.2 THE FINDING: the currency checker excluded the three deliverables

`test_phase46_doc_currency.py` exists to stop a figure drifting out of the
documents. **Its own `DOCS` list omitted PAPER.md, REPORT.md and
PAPER_OUTLINE.md** — it watched nine supporting files and none of the three
things actually being submitted.

What had drifted, unnoticed, in consequence:

| document | said | actual |
|---|---|---|
| PAPER.md | 44 files, 1,227 checks; 65 settings | 50 files, 1,769 checks; 89 settings |
| REPORT.md | 43 files, 1,199 checks; 65 settings | same |
| PAPER_OUTLINE.md | 44 test files, 1,227 checks | same |
| README.md | 65 settings | 89 |

**REPORT's T39 is the table that asserts "document currency ... enforced on
every run". It was itself stale.**

The checker now covers all three, its settings pattern is widened from the one
phrasing that matched only CLAUDE.md, and a bare "N checks" is checked too.
Both new patterns are NARROWED so they flag current-state claims only: a
subset claim ("the 11 settings that must NOT be set there") and a past-tense
narration ("the suite's 909 checks all passed") are both TRUE and must stay
sayable. A check that fires on correct prose gets suppressed.

### H.132.3 A stale figure the audit found on its own

`RELATED_WORK_FOR_PAPER.md` quoted the Stage 1 recall regression as **17.8 pp**
— the SUPERSEDED V0 value. H.94 corrected it in four documents and missed this
one, which is the file drafted from most directly.

    baseline (Roy et al., balanced)  0.903
    V0 Stage 1 recall  0.7252  ->  17.8 pp   superseded
    V1 Stage 1 recall  0.7172  ->  18.6 pp   deployed

The sentence it sits in is the rule "never quote the accuracy gain without the
recall regression" — the one number in that paragraph that must not be wrong.
The figure is LIVE-COMPUTABLE, so check [6] now recomputes it from
`our_offline_results` and `paper_reference` and diffs every document against it.

### H.132.4 dash_v1 promoted from BUILD_PLAN to the record

The 15-minute reproduction of the anchor result (8.46 effective labels from 12
random classes) existed only here. It is now FINDINGS 31.13, a PAPER paragraph
beside the 10.75 claim, a REPORT LIM-COLLAPSE row, and an outline note.
Recorded WITH its limits everywhere: it is not a better result than
`final_anchor_001`, having an eighth of the rounds and a different mix. What it
adds is that the ~4-5 label ceiling does not return under a mix nobody
selected — the weakness a single pinned-mix validation cannot address.

### H.132.5 REPORT gains section 14, Operating the system

Installation and the one requirements file, `doctor.sh`, `run.sh`, `stop.sh`,
the live dashboard and its seven tabs, and six rules for reading it without
misquoting it (detection rate divides by sent x RECEIVERS; runtime recall is
not derivable; `[stage1-only]` is structural; Sybil is never aggregated; the
header states the segment and the operating point).

Deliberately NOT added to PAPER.md or PAPER_OUTLINE.md, and the outline now
says so at item 4b so the omission is not read as a gap.

### Checks added (36, all in phase 46)

The currency file goes 36 -> 72 checks: the three deliverables enter every
existing per-document check, plus the widened settings and bare-check-count
rules and the new live recall-regression comparison.

Suite: **50 files, 1,805 checks, 0 failures.**

---

## H.133 — Prose-level audit of the paper-facing documents (2026-08-19)

H.132 checked that topics were COVERED and that figures were CURRENT. This one
checks the prose itself: whether each claim is the right KIND of claim, whether
the arithmetic holds, whether the cross-references resolve, and whether the
narrative still describes the system that ships.

Five instruments, run over PAPER, REPORT, PAPER_OUTLINE, FINDINGS,
METRICS_FOR_PAPER and RELATED_WORK_FOR_PAPER.

### H.133.0 The instrument that was itself broken

`verify_paper.py` had been reporting a clean pass for months while printing
**"0 per-class"**. `V1_PER_CLASS[name]` is a TUPLE `(precision, recall, f1,
support)` and the script called `row.get("f1")`, which returns None on a tuple,
so the loop body never executed. It verified 35 headline values and silently
skipped the densest numeric surface in the paper.

Rebuilt to read every markdown row anchored by a class name: **255 rows, 454
numeric cells, across six documents**. Result: no stale per-class copy. The 14
near-misses it flagged are all CaTch's own per-scenario columns in comparison
tables, and the support-count near-misses are confusion-matrix off-diagonals
and runtime verdict counts — different quantities, correctly stated.

Same shape as H.132's finding and H.123's: a check that could not express the
failure it was trusted to rule out.

### H.133.1 The abstract undercounted a negative result

> "Of **five** explanations proposed for the runtime false-positive rate, four
> were refuted and the fifth confirmed..."

`project_record.REFUTED` holds **six**, and the paper's own body says six twice
— the Introduction, and Table 4.35, titled "Six explanations proposed and
measured". The abstract dropped the sixth: false positives as a memoryless
per-message process, **refuted in mechanism and upheld in consequence**.

Dropping it makes the record look tidier than it is, in the one paragraph most
readers will read. Corrected, and 4.10.1's heading ("Four refuted attributions")
now reads "Six attributions measured, four refuted outright" so it stops
disagreeing with the table directly beneath it.

### H.133.2 The strongest methodological result was missing from the summary

The output-space collapse and the rehearsal anchor appear in full in 4.x and
5.4, and appeared in **neither the abstract nor the conclusion**. PAPER_OUTLINE
calls it "the strongest methodological item in the paper".

Both now carry it, with the framing the evidence supports: the anchor RESTORES
what self-training removed, does not improve on the frozen model, and leaves one
class below it as a characterised cost.

### H.133.3 A lead sentence that contradicted its own paragraph

5.4 opened with "**...and the threshold is unmeasured**" and concluded, eight
lines later, "**There is accordingly no threshold to report**". "Unmeasured"
asserts a threshold exists and was not measured; the finding is that the
failure is not a function of round count at all. A reader taking only the bold
lead — which is what a bold lead is for — took away the opposite of the result.

### H.133.4 Tooling described in the present tense after it was fixed

4.12's measurement-precision paragraph stated that "the capture command
discards it and the analyser's timestamp pattern has no fractional-second
field". Both halves were fixed together in H.114.2. The BOUND still holds for
every run reported, whose logs predate the fix and whose nanosecond record did
not survive teardown — but a reader reproducing the work today gets nanosecond
logs and is told the tooling cannot read them. Corrected in PAPER 4.12 and in
REPORT's LIM-TS, which also now records the remedy as IMPLEMENTED rather than
adopted.

### H.133.5 What the audit verified as CORRECT

Recorded because a clean result from a real instrument is evidence:

- **Arithmetic.** Every table share, pp delta and stated ratio is consistent.
  The nine flagged deltas were the checker's sign convention — the tables read
  ours | theirs | delta, and the documents are right.
- **Cross-references.** 22 figures defined and 22 referenced; 54 numbered
  tables defined and referenced, plus B.1 and B.2, which is exactly the "56
  tables" the outline claims; Appendix A lists all 22 figure files; every
  `Section N.M` reference resolves. **Zero dangling references.**
- **Architecture and taxonomy.** No stale N-way count, no wrong window size or
  feature count, no Keras in a runtime description, no crypto described as
  stubbed, no retired `FEATURE_SET` switch, no liboqs. All 8 hits were the
  phrase "there is NO shared gateway".
- **Forbidden phrasings.** None present. The three flagged sit inside REPORT's
  "claims we do not make" table.
- **Headline claims recomputed from code**: better than CaTch on **14 of 15**
  against their mean and **12 of 15** against their best scenario; eight
  defects; key sizes byte-exact; the H1-H7 register consistent with the
  conclusion's verdicts.

Suite: **50 files, 1,805 checks, 0 failures.**

---

## H.134 — Bibliography, provenance and internal-consistency pass (2026-08-19)

The pass H.133 deferred, plus three checks it did not run. Seven instruments in
total now cover the paper-facing documents.

### H.134.1 Every bibliography FACT verified; no in-text citations exist

All six entries were diffed against `benchmark/paper_reference.py`: authors,
venue, volume, pages, year and DOI. **All six agree.** So do the "used for"
claims: entry [2] states that no numeric value is transcribed from Gurjar et
al., and the module holds no numeric field for that work; entry [5] carries the
downsampled-versus-natural caveat that `VEREMI_PREP` records; entry [4] flags
FL-TP's metric as not exact-match.

**The structural finding: the body contains ZERO `[n]` markers.** Every work is
cited by author or short name — CaTch 33 times, FL-TP 13, VeMisNet 10, Roy et
al. 8, Gurjar 7, Rathweg 3, Hermann 2 — and the bibliography preamble claimed
"Each is cited in Chapter 2" without saying in what form.

**Markers were deliberately NOT inserted.** No venue is chosen, PAPER_OUTLINE
Part C says "pick by venue, not by preference", and numeric versus author-year
is a venue decision; inserting one style blind is work that gets undone if the
other is required. The preamble now states the convention and carries the
name-to-entry mapping, and PAPER_OUTLINE gap **4a** registers the pass as
blocked on the venue choice rather than on missing information.

### H.134.2 A provenance tag used against its own definition

PAPER's legend defines **[X]** as "explicitly not comparable". Section 4.9.4
then said the automotive projections "are tagged **[X]** accordingly" — while
the table directly below is captioned **[M] x [P]**.

`[M] x [P]` is the correct tag: our measured operation counts multiplied by
their published per-operation times, which is what an arithmetic projection is.
`[X]` would tell a reader the table cannot be compared to anything. Corrected,
and the legend now defines compound tags explicitly and states that they are
never a measurement of the target they describe. This is the one section
containing no measurement at all, so the tag discipline carries the most weight
there.

### H.134.3 The most consequential defect was the one a reader would miss

Section 4.11 promises that each of the eight defects states what it
invalidates, "because a reader encountering an older figure needs to be able to
determine whether it survives". Seven carried a bold **Invalidates:** label.
The eighth — **4.11.5, the Krum tie artefact, the defect with the largest
effect on a headline result** — stated it in prose only, so a reader scanning
for the label missed exactly the one that retires the 62.7/8.0/6.1/0/0 series.
All eight now carry it.

### H.134.4 What this pass verified as CORRECT

- **Internal consistency.** Fifteen facts that the documents state repeatedly —
  verdict counts, effective labels, CaTch means, poisoner scores, defect and
  hypothesis counts — are identical at every mention. The two flagged were a
  different fact (12 of 15 is the BEST-scenario comparison, not the mean) and
  house style (digits in tables, words in prose).
- **Equations.** Twelve, numbered (3.1)-(3.12), all in Chapter 3, no
  duplicates, consistent with the stated convention.
- **The retired H.98 claim is absent.** No document says our Kyber lands on the
  RPi4 column; the Pi columns survive only as the architectural bracket, which
  is their one legitimate use. The measurement host is named in both documents.
- **Bibliography integrity.** Six entries, six defined, none dangling.

Suite: **50 files, 1,805 checks, 0 failures.**

### Remaining before submission

Two items, both content rather than correctness, and both already registered in
PAPER_OUTLINE Part D: **author list, affiliations, acknowledgements and
funding**; and a **data- and code-availability statement**. Gap 4a (citation
markers) unblocks the moment a venue is chosen.

---

## H.135 — The run is open-ended; stop.sh is the finaliser (2026-08-19)

### H.135.1 Script inventory, verified

Eleven scripts exist and all eleven parse: `run.sh`, `stop.sh`, `doctor.sh`,
`preflight.py`, `preflight_reproduce.py`, and in `benchmark/`
`collect_run.sh`, `live_capture.sh`, `run_anchor_validation.sh`,
`run_detector_validation.sh`, `run_penetration_sweep.sh`,
`run_with_dashboard.sh`. Nothing documented is missing.

### H.135.2 A duration was the wrong default

`run.sh` ran a fixed 900 s and then captured, analysed and tore down. That
makes a duration the DEFAULT decision, and it is the wrong one for a system
meant to be left running and watched: a fleet that stops on its own after
fifteen minutes cannot be observed for an hour, and extending it meant guessing
a number in advance.

    run.sh <tag>                up, and stays up INDEFINITELY
    stop.sh                     capture, analyse, save, tear down
    run.sh <tag> --duration S   S seconds, then calls stop.sh itself

### H.135.3 THE ARCHITECTURAL CONSEQUENCE

If stop.sh is what ENDS a run, it must be what SAVES it. Capture and analysis
therefore moved out of run.sh. Leaving them where they were would mean a run
stopped the documented way lost its own artifacts — the precise failure the
change exists to prevent.

**One finaliser, one implementation.** run.sh never captures on the success
path; `--duration` and Ctrl-C both invoke `stop.sh` rather than duplicating it,
so a timed run, an interrupted run and a hand-stopped run produce identical
artifacts by construction rather than by three code paths agreeing. run.sh
publishes `.run/run.env` — tag, output directory, fleet size — because stop.sh
is invoked with no arguments, possibly hours later, and cannot re-derive the
receiver count. A guessed `--receivers` silently changes every per-class
detection rate.

Startup failure is the one exception: a fleet that never came up has no run to
finalise, so run.sh still captures the failure and tears down there. `[OE3]`
and `[OE5]` scope their assertions to the success path for exactly that reason.

### H.135.4 A capture could be replaced by a worse one — FOUND BY TESTING

stop.sh was interrupted between capturing and writing its `finalised` marker
(SIGPIPE from a `head` in the harness; **Ctrl-C during finalisation does the
same**). The retry ran after the stack was down, captured nothing, and
**overwrote a good 433-byte log with an empty one.**

The docstring already claimed "a second stop cannot overwrite a good capture
with an empty one". It was a claim, not a mechanism. Now:

1. the capture lands as `.log.part` and is promoted only if it has content and
   is **not smaller** than whatever is already there;
2. the `finalised` marker is written the moment a capture is safely in place,
   not after the analysis — everything downstream is reconstructible from the
   log, and the log is reconstructible from nothing.

`--abort` exists so discarding a run is an explicit choice rather than
something a hurried operator does by accident.

### Checks added (23)

`[OE1]-[OE9]` no default duration, an unconditional wait loop, no capture or
teardown on the success path, delegation to stop.sh, an interrupt that saves,
and the published state.
`[FN1]-[FN10]` stop.sh captures before it tears down, passes the recorded
receiver count, and — **`[FN10]`, the regression above, reproduced** — refuses
to let an empty re-capture replace a good log.

Suite: **50 files, 1,840 checks, 0 failures.**

---

## H.136 — Documentation caught up with H.135, and the gap that let it drift

### H.136.1 The gap: nothing checked a document's BEHAVIOUR

Every currency check in this project compares NUMBERS — suite sizes, settings
counts, F1s, the CaTch headline. H.135 changed what `run.sh` and `stop.sh` DO,
and four documents went on describing the old flow because a sentence is not a
figure and nothing was reading the sentences.

Stale in `SETUP.md` and `README.md`: a `--duration` example presented as the
normal way to run; "`run.sh` ... captures the log with `-t`, analyses it", which
is now `stop.sh`'s job; and `stop.sh` described as "stack + dashboard +
follower", a process killer rather than the finaliser that saves the run. A
reader following either would have reached for `docker compose down` and lost
their artifacts.

Both corrected, plus `benchmark/README.md`, which still called the detector
validation "two short cells" after H.130 removed the second, and never
mentioned the top-level scripts at all.

### H.136.2 THE EDIT THAT WAS SILENTLY LOST

`REPORT.md` still said "Twelve steps: preflight, keys, build, up, readiness
gate, log follower, dashboard, **timed run, capture, teardown, analysis,
serve**".

The H.135 patch script edited that line, then asserted on a LATER anchor that
did not match, raised, and **never wrote the file** — discarding the first edit
with it. The patch log printed the success; the file never received it. I
reported REPORT as updated on the strength of that log.

**A patch that validates as it goes must write nothing until every anchor has
matched**, or a late failure silently reverts early successes. Found by a check
that reads the file rather than the patch log.

### H.136.3 The new check, and the two ways it was wrong first

`[FL]` reads all four flow-describing documents and asserts none of them claims
`run.sh` captures or analyses, and that each says `stop.sh` is what saves the
run. It took two corrections before it worked:

**Too wide.** A 120-character window crossed code fences and headings, pairing
"run.sh" in one block with "Capture" in the next. Narrowed to one line or two.

**Exclusion wider than detection.** The negation filter looked for the token
"stop.sh" anywhere within 120 characters, and the surrounding prose is full of
it — so a genuine false claim was excused by an unrelated neighbouring mention.
**Verified by planting the exact regression the check exists to catch — and
watching it pass.** The exclusion now reads the SENTENCE the match sits in: a
negation only excuses a claim when it attaches to that claim.

Re-verified in both directions afterwards: clean tree passes, planted
regression fails.

That is the same failure as the checks it guards, for the third time in this
project — a test reporting a pass while checking nothing.

### Checks added (9)

`[FL0]-[FL3]` across `RUNNING.md`, `SETUP.md`, `README.md` and `REPORT.md`,
plus the assertion that `stop.sh` is the only script that analyses.

Suite: **NOT MEASURED at this entry — between 1,840 and 1,847, 0 failures.**
The suite was not run between this pass and H.137, and this line was written by
COPYING H.135's total rather than by measuring. Established from the archive,
not inferred: `project_f1.rar` (2026-08-20 11:41) is the snapshot taken after
this entry was written and before H.137 existed, and it already reads 1,840
with no `1,834` or `1,837` anywhere in the file — so no blanket substitution had
run when the figure was written. H.135 measured 1,840 and H.137 measured 1,847;
that +7 covers both entries' additions. A plausible number inside the bracket
would be indistinguishable from a measurement to every future reader, which is
what makes it worse than saying so. **H.142.2's account of HOW this line went
wrong was itself wrong, and is corrected in H.143.**

---

## H.137 — run69final: a doubled header, a dashboard that never served, and --out

Three from the first real run of the H.135 scripts, on `Harsha` (8 cores).

### H.137.1 The header printed the duration twice

    duration    300s (then stops itself)300

`${DURATION:+X}${DURATION:-Y}` — when DURATION is SET the first expands to X
and the second ALSO expands, to DURATION's own value, because `:-` substitutes
only when the variable is unset or empty. Two branches meant to be mutually
exclusive, both firing. Replaced with a plain if/else.

### H.137.2 "dashboard on http://0.0.0.0:8099" — and it refused every connection

run.sh checked `kill -0` three seconds after launch and never looked again.
**A live PID is not a listening socket**, and a process that dies at second
four was reported healthy for the rest of the run.

Now: wait up to 20 s for the port to actually ANSWER, re-check each minute, and
print the dashboard log rather than naming a file to go and read. The probe
tries an HTTP GET first (`curl`/`wget`), then `ss`, then a Python socket —
because a TCP connect can succeed against a socket that never answers a
request, and the page is what is actually wanted.

It also printed "browse http://127.0.0.1:8099", which is right under WSL and
**wrong over SSH**, where 127.0.0.1 is the browser's own machine. Every
reachable address from `hostname -I` is now listed.

### H.137.3 THE OVERCORRECTION, caught before it shipped

The first version KILLED the dashboard when the probe came back negative. That
turns a false negative into an outage — and the probe was demonstrably
falsifiable within the hour: under MSYS, `curl` and `ss` cannot see a listener
opened by native Windows Python, so the probe returned "not serving" against a
server answering 200 to `curl` from another process.

**A probe is EVIDENCE about the dashboard, not authority over it.** The cost is
asymmetric: killing a working dashboard removes the live view for the whole run
and cannot be undone without restarting, while leaving a dead one alone costs
nothing. A negative probe against a live process now reports the uncertainty,
prints the log, and leaves it running. `[DP4]` pins that.

There is also a third state. "The probe could not run" is not "the service is
down", and reporting the second when the first is true sends someone to debug
the wrong thing.

### H.137.4 `--out DIR`, and a guard that was protecting the wrong thing

Runs can now be written anywhere. `stop.sh` reads the location from
`.run/run.env` rather than reconstructing it, so the artifacts follow.

Adding it exposed `[ -d "$OUT" ] && die "already exists"`. That rule was
written when `$OUT` was always `benchmark/results/collected/<tag>`, where the
directory existing DOES mean a run was captured there. With `--out` it stops
being true: pointing at a directory you just made is the normal way to use the
flag. What the rule protects is a captured RUN, so it now tests for CONTENT —
an empty directory is accepted, a non-empty one is refused and its contents
listed.

### H.137.5 What this environment cannot check

The probe's correctness is **not verifiable on the Windows dev shell**: MSYS
`curl`, `ss` and `python3` all fail to see a native Windows listener. The logic
was verified by tracing each branch; whether it reports correctly against a
real dashboard is settled on the run machine and nowhere else. Recorded rather
than papered over — three tools disagreeing with a server that is demonstrably
serving is an environment fact worth knowing before someone else chases it.

### Checks added (13)

`[HD1]-[HD5]` the header names its duration exactly once, says "stop.sh" when
open-ended, and `--out` reaches `.run/run.env`.
`[DP1]-[DP8]` readiness is more than a PID, HTTP is tried first, the third
state exists, the log is shown not named, every address is printed — and
**`[DP4]`, the regression guard: a failed probe never kills the dashboard.**

Suite: **50 files, 1,847 checks, 0 failures.**

---

## H.138 — The teardown never ran, and the same bug twice in one file

Reported from run69final: after the 300 s run ended, containers and the volume
were still up.

### H.138.1 `${KEEP_UP:+--keep-up}` fired on every single run

    bash stop.sh ${KEEP_UP:+--keep-up}

`:+` substitutes when a variable is **set and non-empty**. `KEEP_UP=0` is set
and non-empty, so **every run passed `--keep-up`** and stop.sh skipped the
teardown entirely. The flag worked in exactly one direction: it could be turned
on and never off.

**This is the same expansion bug as H.137.1**, two hundred lines away in the
same file, which printed `duration 300s (then stops itself)300`. I fixed that
one the same day and did not look for its twin. `${VAR:+...}` on a 0/1 flag is
always wrong, because the shell reads `"0"` as a value rather than as false.

`[TD3]` therefore bans the PATTERN across run.sh, stop.sh and doctor.sh —
any variable the script assigns 0 or 1 may not be tested with `:+` — rather
than pinning the one instance. A third occurrence cannot now be written.

### H.138.2 The volume default was mine alone, and contradicted the project

Every other teardown here uses `docker compose down -v`:
`run_anchor_validation.sh`, `run_detector_validation.sh`, run.sh's own
startup-failure paths, and the instructions printed by `live_capture.sh` and
`collect_run.sh`. The pre-H.135 run.sh used `-v` too.

My stop.sh rewrite made plain `down` the default and invented `--volumes` to
opt IN. Nobody asked for that. It left redis state behind after every run,
which is the second half of the report.

`-v` is the default again; `--keep-volumes` opts out for inspecting redis after
a run. This is a change I introduced and did not notice, not a pre-existing
behaviour — worth separating, because the first defect had been shipping for
one day and this one for the same day.

### H.138.3 Teardown is now verified, not assumed

`docker compose down` can report success while a container lingers, and a
script whose entire purpose is that nothing is left running should check. It
re-reads `docker compose ps` afterwards and, if anything survives, prints what
and the command that forces it.

### Checks added (7), and both defects reproduced

`[TD1]-[TD3]` the handoff, and the general ban on `${FLAG:+...}`.
`[TD4]-[TD5]` executed against a stub that RECORDS what docker was actually
asked to do: a teardown is issued, and it carries `-v`.
`[TD6]-[TD7]` the opt-out exists, and a surviving container is reported.

**Verified by reintroducing both bugs**: `[TD1]`, `[TD2]`, `[TD3]` and `[TD5]`
all fail against the broken versions and pass against the fixed ones.

Suite: **50 files, 1,854 checks, 0 failures.**

---

## H.139 — `--remove-orphans` everywhere, and preflight's stale advice

### H.139.1 Why orphans are the leftover-container case

A run scaled to 15 vehicles leaves `vehicle-11..15` **orphaned** the moment the
next run scales to 5: Compose no longer has a service for them, so a plain
`down` walks straight past them and they keep running. That is precisely the
condition reported after run69final, so `--remove-orphans` belongs on every
teardown rather than on `stop.sh` alone.

Applied to all eight teardown call sites: `stop.sh` (both branches), `run.sh`'s
two startup-failure paths, `run_anchor_validation.sh`, and
`run_detector_validation.sh` (three). The instruction TEXT in
`live_capture.sh` and `preflight_reproduce.py` was updated too, since a human
following printed advice is as capable of leaving orphans as a script.

`[RO1]` scans each script for a `docker compose down` without the flag, which
is what makes this a property of the project rather than of eight edits.

Two mentions deliberately keep the bare form: both are warnings ABOUT running
`down -v` prematurely and discarding logs, not calls.

### H.139.2 preflight.py was teaching the superseded procedure

It ended with:

    Next:
      docker compose build
      docker compose up --scale vehicle=10

Following that skips the readiness gate, starts no follower and no dashboard,
and leaves capture to the operator — after which `docker compose down` discards
the run. **preflight is the FIRST thing a new operator runs**, which makes it
the worst possible place to teach a path that loses data.

It now names `run.sh` and `stop.sh`, says that run.sh performs this preflight
itself so nobody runs it twice wondering which is authoritative, and keeps raw
compose as a legitimate quick look WITH its cost stated. Banning it outright
would be false — it works, it just loses things.

The scale-down hint for small machines moved from
`docker compose up --scale vehicle=4` to `bash run.sh <tag> --vehicles 4`, and
the docstring stops promising `docker compose up`.

**`[PF7]` guards what preflight is FOR**: it must still import nothing
third-party. It is the one tool that has to work before `pip install` has been
run, which is also exactly why it cannot check dependencies itself — the hole
`doctor.sh` exists to fill.

### Checks added (12)

`[RO1]-[RO2]` no teardown anywhere omits the flag. **Verified by removing it
from stop.sh and watching `[RO1]` fail.**
`[PF1]-[PF7]` preflight names the current entry point, no longer prescribes
`compose up --scale`, states the cost of the raw path, and imports nothing
third-party.

Suite: **50 files, 1,866 checks, 0 failures.**

---

## H.140 — The stale-instruction sweep, every file type

preflight.py had been printing `docker compose up --scale vehicle=10` long
after run.sh existed. That kind of staleness lives in docstrings, comments,
usage strings and printed help — places no metric check looks — so this swept
FILE TEXT of every kind rather than prose documents.

The first scanner matched "spending" for PENDING and every `_pending`
variable: 220 candidates, almost all noise. **A scanner that cries wolf gets
ignored**, so the rules were narrowed to constructs that mean "do this" or
"this is true", with historical narrative EXCLUDED rather than flagged. The
abandoned Keras model is the origin story the paper needs; it is not stale.
36 candidates, of which 8 were real.

### H.140.1 A superseded spec still claiming authority

`V2V_FL_IDS_Requirements-270726.md` opens: *"This document is the authoritative
requirements specification for the next implementation phase ... written for
direct hand-off to an implementation agent (Claude Code)."*

It refers throughout to `attack_types.py`, `feature_stats.json`,
`attack_feature_stats.json`, `best_ids_model.keras` and a 19/20-class taxonomy
— **none of which exist**. An agent handed this would implement against a
system three migrations old, and the document explicitly invites that.

Now carries a SUPERSEDED banner naming exactly what it mentions that is gone,
and pointing at CLAUDE.md / FINDINGS.md / BUILD_PLAN.md / RUNNING.md. **The
body is deliberately unedited** — rewriting a historical spec to match the
present would destroy the record of what was actually asked for, which is the
only reason to keep it.

### H.140.2 Six stale instructions

- `SETUP.md`: `stop.sh --volumes` (renamed `--keep-volumes` in H.138), and a
  separate `docker compose build` step that run.sh performs itself.
- `docker-compose.yml`'s own usage header prescribed
  `docker compose up --scale vehicle=10 --build` with no mention of run.sh.
- `preflight_reproduce.py` printed a hand-rolled build/up/sleep/logs/down
  pipeline as the smoke recipe — the same shape that counts 41-80 s of
  container boot as run time.
- `run_detector_validation.sh`'s FIRST LINE still said "two short cells".
  H.130 removed the second cell and updated the body; the header survived.
- Three comments justified `analyse_sweep.segments()` by "the detector
  validation runs two cells", which stopped being true in H.130. The hazard is
  unchanged for any script that brings the stack up twice, so the mechanism
  stays and only the example moved.

Raw compose is not banned anywhere — it works, it just has no readiness gate,
no capture and no analysis. Each place that mentions it now says so.

### H.140.3 Dead TensorFlow stubs, removed on evidence

Three test files stubbed `tensorflow`, and two listed it among "heavy runtime
deps" — telling a reader that a dependency this project eliminated in Phase
10/11 is still needed.

**Not assumed dead.** Removing one line proves nothing (it leaves `tf`
undefined and the failure is the edit, not the dependency), so the whole block
was removed from each file and the file run: **16/16, 18/18 and 52/52 pass
without it.** Four occurrences deleted, docstrings corrected, and there is now
**zero** mention of tensorflow anywhere in the suite.

The stubs for `flwr`, `redis`, `pandas` and `joblib` stay — those are real
dependencies the tests deliberately avoid importing.

### What was deliberately left alone

Every remaining hit was read and kept: `project_record.py`'s "two cells" is the
majority-Byzantine experiment, which genuinely had two;
`--duration 900` in run.sh and RUNNING.md is an EXAMPLE of the flag, not a
default; `attacker/entrypoint.sh` cites `--scale attacker=N` to explain why it
sets no container_name; and phase 53's fixture quotes the old preflight text in
order to assert it is gone.

Suite: **50 files, 1,867 checks, 0 failures.**

---

## H.141 — Four things runf2 surfaced

### H.141.1 A forgotten tag answered with sixty lines of usage

`bash run.sh --out ~/... --duration 300 ...` printed the entire option
reference. The tag IS required and positional, so refusing was right; burying
which mistake was made under the whole manual was not.

A first argument beginning with `-` is now diagnosed specifically — it is an
option where the tag belongs, not an empty invocation — and the corrected
command is echoed back. `--help` still prints everything, and reaching it
required ordering that branch BEFORE the new guard, since `--help` also starts
with a dash.

### H.141.2 The Attacker tab was empty for the first ~220 seconds

`current_class`, `current_sender` and `current_messages` came only from
`campaign switched to REAL`. **An attacker's FIRST campaign never logs that
line** — it is a start, not a switch — so the panel had nothing to show until
the SECOND campaign began: 165 s in dash_v1, ~220 s in runf2. It reads as a
broken panel rather than as one waiting.

The first campaign does log all three facts, on a different line:

    [AttackerReplay:attacker_04] replaying REAL 'reversedHeading' traffic from
    highway_7/Test/... sender='veh_25625' (41 real malicious messages, ...)

Parsed now, before the switch scan so a genuine later switch still wins.
Verified against the real dash_v1 log sliced to its first 700 lines — zero
switch lines present, and the attacker's class, sender and count all resolve.

**And it exposed an older undercount.** Checking that the new line did not
DOUBLE count showed `campaigns` was reading 18 against 25 `Starting REAL`
lines: it incremented only on switches, so every attacker's first campaign had
never been counted. Counting from `Starting REAL` — emitted for the first
campaign and for every switch alike — gives one count per campaign with no
special case. Now 25/25.

`analyse()`'s per-class tables were never affected; they use their own campaign
parser. This was the Attacker tab's "campaigns run" tile, low by one per
attacker since H.122.

### H.141.3 The send-back line ignored --out

stop.sh printed `tar czf <tag>.tar.gz -C benchmark/results/collected <tag>`
regardless of where the run was written. Derived from `$OUT` now.

### H.141.4 One visual grammar

Output mixed 67-column `---` rules from the scripts with 68-column `===`
banners from preflight, at no consistent width and with no consistent meaning —
rules between unrelated things, none between related ones. They separated
without informing.

Now: a **titled** rule opens each phase (`==== preflight ====...`), a blank
line does everything else, and nothing prints a bare rule. One width, 72,
including preflight's own banners, so a run reads as one document rather than
three tools taking turns. The heading is no longer repeated by the line under
it.

`[RF12]` checks PRINTED rules only — the 77-column `# ===` banners atop each
file are source decoration, and holding code comments to a terminal width
would be a rule about nothing.

### Checks added (16)

`[RF1]-[RF3]` tag placement diagnosed, `--help` intact.
`[RF4]-[RF9]` the first campaign populates the panel with no switch line
present, a later switch still wins, and campaigns counts starts.
`[RF10]` the tar line follows `--out`.
`[RF11]-[RF13]` titled phases, one printed width, preflight aligned.

Suite: **50 files, 1,882 checks, 0 failures.**

---

## H.142 — I rewrote a historical record with a blanket sed

While syncing the suite count after H.140 I ran:

    sed -i 's/1,866 checks/1,867 checks/g' ... BUILD_PLAN.md

**BUILD_PLAN is a chronological record.** Each entry's `Suite:` line states
what was measured when that entry was written. H.139's was measured at
**1,866** — the suite returned "TOTAL 1866 checks, 0 failed" and every document
was synced to it. The later blanket substitution silently changed that line to
a figure which was not true on that date. Restored.

H.140's 1,867 is correct and stays: its own run returned 1,865 with one
failure, the phase-49 delegation fix turned one check into two, and the re-run
measured 1,867.

**This is the error I had flagged as wrong an hour earlier.** H.140.1 marked
`V2V_FL_IDS_Requirements-270726.md` SUPERSEDED and deliberately left its body
unedited, on the reasoning that "rewriting a historical spec to match the
present would destroy the record of what was actually asked for". I applied
that principle to someone else's document and violated it in my own.

Found only because a background notification prompted me to re-read the
progression; nothing would have caught it otherwise. A monotonic check would
not — the corruption RAISED an old value by one, leaving the sequence sane.

**The rule is now in CLAUDE.md's working conventions**, since no test can
enforce it: never run a blanket substitution over `BUILD_PLAN.md` or
`FINDINGS.md`. A count, rate or date inside a dated entry is an OBSERVATION,
not a variable. Only the five current-state documents may be synced in bulk —
which is exactly the `CURRENT_STATE` list `test_phase46` already maintains,
with BUILD_PLAN and FINDINGS deliberately excluded from it.

### H.142.2 How far the damage went — audited, not assumed

> **PARTLY CORRECTED BY H.143.** The premise below — that no backup exists —
> is FALSE: ~35 dated `project_*.rar` snapshots sit in the archive root, and
> they answer by diffing what this entry answered by arithmetic. The
> CONCLUSIONS survive unchanged; the account of HOW H.136 went wrong does not.
> Read H.143 before quoting anything in this subsection.

"Is anything else corrupted?" cannot be answered by diffing: **this is not a
git repository and no BUILD_PLAN backup exists.** It can be answered
internally, because most entries state how many checks they added, so
consecutive totals must differ by that amount.

**Every number that was ever a substitution target was enumerated.** The
blanket runs over BUILD_PLAN this session were 1,837->1,834, 1,828->1,834,
1,853->1,847, 1,866->1,867 and 1,884->1,882. Of those, **1,834, 1,837, 1,853,
1,884 and 1,828 now appear nowhere in the file** — so no orphaned wrong value
survives, and the search is closed rather than merely unexamined.

**One further entry was corrupted, and it is not recoverable.** H.136 recorded
1,840 — identical to H.135 — while claiming nine added checks. An entry that
adds checks cannot share its predecessor's total. Its figure began as a
PREDICTION and was dragged twice by blanket substitution to a value measured
after a later pass. The suite was never run between H.136 and H.137, so the
true number does not exist anywhere; the entry now states the measured bracket
(1,840 from H.135, 1,847 from H.137) and says explicitly that it was not
measured. **A plausible number inside that bracket would be indistinguishable
from a real measurement to every future reader**, which is what makes it worse
than the admission.

**Three remaining mismatches are definitional, not corruption**, and this was
verified rather than argued. "Checks added (N)" counts the check STATEMENTS
written; the suite counts EXECUTIONS, and a statement inside a loop over files
or documents runs more than once. Confirmed on H.141: its `[RF]` block holds
**13** `check()` statements, two of them inside a two-file loop, giving **15**
executions — exactly the measured delta. The entry claimed 16, which was a
miscount of statements.

H.135 (+35 against a claimed 23) and H.137 (+7 against 13) sit either side of
the unmeasured H.136, so their deltas absorb its additions and any checks
reworked rather than added in that window. Nothing in them is recoverable to
better precision, and nothing in them affects a result.

**What is trustworthy, and what is not.** Every figure that describes the
SYSTEM — offline metrics, sweep results, crypto sizes, FL outcomes, effective
labels — comes from `analyse_sweep`, the data modules or a shipped artifact,
is regenerated by `test_phase46`, and was never a substitution target. The only
figures this touched are the suite's own bookkeeping totals inside dated
entries. **The current total, 1,882, is measured and is what every
current-state document carries.**

No suite change: this entry corrects two documents and adds a convention.
Suite: **50 files, 1,882 checks, 0 failures.**

---

## H.143 — The archive answers what the audit could not (2026-08-20)

### H.143.1 The backup I said did not exist

H.142.2 opened by stating that this is not a git repository and that no
BUILD_PLAN backup exists, and therefore that the corruption question could only
be answered by internal arithmetic. **The second half of that is wrong.** The
archive root holds roughly **35 dated `project_*.rar` snapshots**, several per
working day:

    project_d7.rar   2026-08-19 20:39
    project_f1.rar   2026-08-20 11:41
    project_f2.rar   2026-08-20 13:25
    project_f3.rar   2026-08-20 14:43

Each carries the whole `project/` tree. They are a version history — slow and
manual to query, but a history. The audit reached for arithmetic because I did
not look for one, which is the same failure the working conventions already
name: **reasoning about a thing that could have been measured** (FINDINGS
24.1).

**How to query one**, since nothing else in this repo records it — the tool is
present on the development machine at `C:\Program Files\WinRAR\UnRAR.exe`:

    UnRAR.exe e -y <snapshot>.rar project\BUILD_PLAN.md <destdir>\

### H.143.2 What the snapshots settled

**H.136's total was NOT corrupted by a substitution — it was copied.**
`project_f1.rar` is the snapshot taken after H.136 was written and before H.137
existed. It already reads **1,840**, and the file contains no `1,834` and no
`1,837` anywhere, so no blanket substitution had run at that point. The entry
was written by reusing H.135's figure instead of running the suite.

So H.142.2's **conclusion** — that the figure was never measured — is confirmed,
this time by direct evidence rather than by an arithmetic impossibility. Its
**mechanism** — "began as a PREDICTION and was dragged twice by blanket
substitution" — is false, and H.136 now says so at the point of use.

**H.139's restoration was correct.** `project_f2.rar` and `project_f3.rar` both
carry **1,866** at that entry, matching the value H.139 measured and the value
H.142 restored.

**Nothing else moved.** `f1` -> `f2` -> `f3` show the Suite sequence 1,840,
1,840, 1,847, 1,854, 1,866, 1,867, 1,882 — the same sequence the file carries
now, with the single H.139 excursion already repaired. The enumeration in
H.142.2 (no orphaned `1,834` / `1,837` / `1,853` / `1,884` / `1,828` survives)
is unaffected and stands.

### H.143.3 The standing lesson, sharpened

The rule added in H.142 stands: never run a blanket substitution over a
chronological record. H.143 adds the half that was missing — **the archive is
the recovery path, and it must be consulted BEFORE any claim that something is
unrecoverable.** "Not recoverable" is a measurement like any other, and it was
asserted here without being made.

No suite change: this entry corrects a record and documents an existing
artefact.
Suite: **50 files, 1,882 checks, 0 failures.**

---

## H.144 — The Detection tab was blank for the first two minutes (2026-08-20)

### H.144.1 The measurement

`per_class_detection` folds COMPLETED campaigns only, and that is right for the
metric: a campaign cut short when the operator stops the containers understates
its class badly (H.28 measured a `suddenConstantSpeed` campaign getting 20 s of
a 195-message run and scoring 0.0%).

The live dashboard read the same key. Measured on `dash_v1_A.log`:

    log opens              15:28:38
    first campaign starts  15:28:50   (+12 s)
    first IDS verdict      15:28:55   (+17 s)
    first campaign ENDS    15:30:39   (+121 s)  <- the tab was empty until here

So both charts and the table on that tab were blank for **two minutes while
verdicts were already arriving**. The 2.0 s analyse interval was never
involved.

### H.144.2 The fix, and what it deliberately does not touch

`analyse()` gains `per_class_progress`: the SAME fold with in-flight campaigns
included, carrying a completed/in-flight split per class. The fold itself was
lifted into `_fold_campaigns()` and is now written once, so the live view and
the metric cannot drift apart on what a detection is.

**`per_class_detection` is unchanged — same keys, same values.** The two
counters exist only in the live variant: in the metric they would be constants
(in-flight 0, complete == campaigns) and would add two fields to a payload that
tables and transcriptions compare wholesale. **Verified number-neutral** by
importing the pre-edit module beside the new one and diffing every key of
`analyse()` on two real captures (16.6 M and 26.8 M characters): every shared
key identical, one key added, none removed.

### H.144.3 What the page says about it

An in-flight detection RATE is a LOWER BOUND — detections accumulate against a
denominator fixed when the campaign started — so it renders with a leading
`>=`. Naming accuracy is a ratio of two counts that grow together and is NOT
bounded either way, so it is marked provisional and carries no prefix. Bars for
a provisional class drop to 0.42 opacity: the same hue, because certainty is
not a category and must not consume a categorical slot.

---

## H.145 — The live map was not a map (2026-08-20)

Four defects, every one of them present in every run ever watched, and each
found by asking what the panel was actually drawing rather than whether it drew.

### H.145.1 The projection carried two different scales

`sx` stretched x across the full panel width while `sy` squeezed y into a fixed
340 px. Measured on the pinned scenario, highway_7 Test spans **474.9 m across
and 2,013.7 m along**; at a 900 px panel that is 1.90 px/m against 0.169 px/m —
an **~11x anisotropy**. A straight road rendered as a sideways smear and motion
along it did not look like motion along it.

The projection is now equal-scale on both axes, always.

### H.145.2 Heading was read as radians from the wrong axis

`sender_hed` is DEGREES on a compass bearing from +y clockwise, which is what
`feature_engineering_online.py` has always assumed (`dx = sin h`, `dy = cos h`).
`map.js` did `cos(hdg), -sin(hdg)` with `hdg` in degrees, treating it as radians
from +x. **Measured over consecutive claims of a benign highway_7 sender:**

    mean |hed - atan2(dx,dy)| =   7.70 deg   (compass, from +y clockwise)
    mean |hed - atan2(dy,dx)| = 107.12 deg   (mathematical, from +x ccw)

The arrows pointed nowhere in particular.

### H.145.3 Two of the three legend states were UNREACHABLE

`map.js` read `doc.blacklisted`, and the string "blacklisted" appeared in
exactly two places in the whole dashboard — both inside `map.js` itself.
Nothing ever produced the key. `positions()` emitted `age_s` but never the
per-sender `stale` the file tested; the document's top-level `stale` describes
the FEED, not a sender. **Every marker rendered `good` whatever had happened to
that sender**, while the legend advertised three states.

The data was already parsed and thrown into a counter: `RE_BLACKLIST` captures
the sender on every CONFIRMED MALICIOUS line. `analyse()` now emits
`blacklisted_senders` at top level — deliberately NOT inside the `blacklist`
tier, which is transcribed into tables and compared wholesale — and
`state.document()` carries it. `bsm_sub.positions()` emits per-sender `stale`
against a new registered setting, `DASH_SENDER_STALE_S`.

**The lesson is the test, not the fix.** "The legend has three states" and "the
legend has three REACHABLE states" are different claims, and only the second is
worth anything. `[MP5]`-`[MP9]` assert the second.

### H.145.4 The frame moved when nothing moved

Bounds were recomputed from scratch on every render, so any one vehicle moving,
entering, leaving or wrapping its replay moved EVERY marker. The frame is now
sticky per scenario and expand-only.

### H.145.5 The layout: option A, chosen by measurement

Under equal scale a tall world is limited by the panel's HEIGHT, and widening
the panel only widens the empty margins. Measured across all four scenarios:

    highway_2   587.3 x 2086.6 m   aspect 3.55
    highway_7   474.9 x 2013.7 m   aspect 4.24   <- the pinned default
    urban_2    2024.8 x 2041.3 m   aspect 1.01
    urban_7    1922.8 x 1932.7 m   aspect 1.01

At 4.24:1 on a 1,368 px full-width frame, a north-up projection draws a **175 px
column of vehicles — 13% fill**. A half-width card is no better. Mapping the
LONGER world axis to the horizontal — a 90-degree clockwise rotation, verified
to preserve handedness rather than mirror — fills the same frame at **1,368 x
323, ~100%**. Rotation applies only above a 1.25 aspect ratio, so the two urban
maps at 1.01 are not turned sideways on 1% of difference.

The map card became `span12` with health and throughput below it, and the SVG
derives its own height from the world it is drawing. **A scale bar and a north
arrow are now mandatory furniture**: with no road underlay nothing else on the
panel said whether it covered 50 m or 5 km, or which way the frame was turned.
The caption also states what was never stated — each container replays a
different recorded sender from the start of ITS OWN trace, so the trajectories
are real but were not simultaneous in the recording.

---

## H.146 — Four findings sections had no table and no figure (2026-08-20)

### H.146.1 The gap

`make_tables.py` stopped at H.98 and `make_figures.py` at H.101. Everything
after that was reported in prose and in nothing else: the log-ordering bound
(FINDINGS 30), the continual-training output-space collapse (31.1-31.9), the
rehearsal anchor and its validation (31.10-31.12), and the detector rule that
replaced the shipped one (31.13).

`project_record.py`, the register module behind T33-T39, stopped at 2026-08-15
with seven experiments — the newest a build check — while **seven run
directories sat on disk unregistered**: the three WSL continual-training runs,
`final_anchor_001`, `dash_v1`, `det_v1` and `det_v2`.

Two of its VALIDATION rows had also been wrong for a week: "43 files, 1,199
checks" against 50/1,882, and "65 settings" against a registry of 90. **The
settings count is now DERIVED from the registry**, which removes that failure
mode permanently; the suite count cannot be derived without running the suite,
so it carries the date it was measured.

### H.146.2 What was added

`benchmark/collapse_results.py` — the same contract `sweep_results.py` follows:
the values live once and every table and figure imports them.

    T45  the output-space ceiling, eleven runs
    T46  the frozen control, per class, with what training cost
    T47  the anchor against a criterion fixed in advance
    T48  naming recovered on the same ten classes, and the one-class residual
    T49  four detector rules over 2,801 archived rounds, with the exact bound
    T50  the log-ordering ambiguity, swept over five seeds

    fig23  effective output labels across eleven runs
    fig24  naming on the round axis - the refutation of the threshold framing
    fig25  collapsed / anchored / frozen, and where the residual lives
    fig26  four detector rules, two panels
    fig27  sqrt((n-k)/k) against penetration
    fig28  the frozen control per class, with its compute cost
    fig29  what log ordering leaves invariant and what it moves

Both themes, as always: light to `benchmark/results/`, dark to
`benchmark/results/dark/`.

### H.146.3 One figure was nearly fabricated, and the log stopped it

fig24's first draft plotted round positions I had inferred from prose — four
points for `feignedBraking` and TWO for `suddenStop`. Running `naming_drift.py`
on the actual 1,114-round log gave different bucket midpoints and showed
`suddenStop` appears in **one** bucket, not two. The second point did not exist.

The real buckets are now transcribed into `collapse_results.py` with the command
that regenerates them, and the figure obeys the tool's own rule: **read a class
only where it spans three or more buckets**, because campaign placement is
otherwise confounded with round count. Exactly one class clears that bar, so
exactly one is drawn as evidence and the pooled sequence is labelled a shape
rather than a curve.

### H.146.4 The caveat landed where the numbers are

T6 and T20 now carry the H.115 consequence at the point of use: those cells ran
continual training with no anchor on four pinned classes, so a model collapsed
onto exactly those four and one that discriminates all sixteen produce identical
output. **Their naming columns have no headroom.** Detection, precision, the
false-positive counts and every Krum figure are untouched — none of them depend
on the subtype label.

### H.146.5 A drift check that did not exist

`test_phase35` check [7] scans `common/`, `vehicle/`, `attacker/` and
`fl_server/` for `os.environ.get(NAME, "default")`. The dashboard lives in
`benchmark/live/` and reads its settings in the `or`-form that regex
deliberately does not match, so **not one DASH_* default was ever compared
against the registry**. Check [10] now does it, and was verified by planting a
drift and watching it fail before restoring the file.

Its first version reported a FAILURE on correct code — the read is line-wrapped
and a literal substring test missed it. Fixed by normalising whitespace. A check
that fires on correct prose is as bad as one that never fires.

### H.146.6 Three checks are TIMING-FLAKY on this Windows machine

Recorded rather than hidden, because a reader running the suite here will see
them. All three pass on re-run, none of them touches a result, and none is new:

    test_phase48  "its LAST frame carries the final analysis"   SSE shutdown
    test_phase48  "and reports settled"                         SSE shutdown
    test_phase53  [HD4] the run publishes the custom directory   180 s gate

The phase48 pair race the server's final-frame push against the client's read.
[HD4] drives `run.sh` with a stub docker whose canned log is empty, so the
readiness gate always waits its full 180 s before failing; on a loaded machine
that occasionally collides with the driver's own timeout. Verified by isolating
the block and re-running: 5 passed, 0 failed, with `.run/run.env` carrying the
custom `OUT` exactly as the check requires. The whole file has since run
clean end to end as well — **154 passed, 0 failed** — so the single
earlier failure was the machine, not the check.

### H.146.7 A cross-reference check that did not exist

`PAPER.md`, `REPORT.md` and `PAPER_OUTLINE.md` cite tables as `T<n>` and figures
by filename, in prose, in captions and in their own indices, and **nothing
checked that any of them existed.** A renumbered table or a renamed figure
became a dangling pointer that only a reader would find. `[XR]` now checks both
directions: a citation with no table behind it is an error, and a figure that is
generated and cited nowhere is dead weight in the paper build that someone
should have to remove deliberately. Verified by planting `T77` and
`fig99_nonexistent.png` in the outline and watching both fire.

**Measured, not predicted.** All fifty files were run: forty-five in one pass,
four re-run because their summary line reads "N/N checks passed" where the
harness's regex wanted "N passed" and had scored them zero, and five run
individually afterwards.

Suite: **50 files, 1,932 checks, 0 failures** (2026-08-20).

---

## H.147 — The anchor result moved out of Shortcomings (2026-08-21)

### H.147.1 Why it moved

The rehearsal anchor was written up inside `PAPER.md` 5.4 Shortcomings, where
it read as an admission. It is a completed result: a success criterion
registered in code BEFORE the run, nine criteria met, 354,605 verdicts at
precision 1.0000, and the ~4-5 effective-label ceiling that had held across nine
runs and three fleet sizes broken at 10.75. Filing that under limitations
understates it and leaves Section 4 reporting a failure whose fix appears fifty
pages later.

It is now **Section 4.8, "Rehearsal anchoring: restoring the classifier's output
space"**, immediately after 4.7.3 which establishes the collapse. The
confidence-gate diagnosis moved with it, because a fix reported without its
mechanism reads as luck.

**What deliberately stayed in 5.4:** the collapse as a limitation, the three
open items, and the detector-blindness passage, which is a genuine shortcoming
and not a result. 5.4 now carries a pointer rather than the argument.

### H.147.2 The renumbering, and why it was not a substitution

Inserting 4.8 shifted five sections. **A blanket substitution would have been
wrong for a reason already paid for in H.142:** a bare `4.9` in this document is
a section number, a figure number, or a row in Appendix A that contains BOTH.
So the rewrite was anchored — headings at the start of a line, references only
where preceded by `Section`/`section`/the section sign — mapped through
placeholders so 4.8->4.9 could not then be caught by 4.9->4.10, with the heading
and reference counts asserted equal on both sides before anything was written.

**And it was still not enough.** Appendix A's index has a figure number in
column 1 and a section number in column 3, both bare decimals, so the anchored
pattern correctly left column 1 alone and correctly could not see column 3
either: the index kept pointing at `4.8.2` for a section now called 4.9.2. The
appendix is now REGENERATED by walking the body and reading off where each
figure actually sits, which is the rule the table pack and the report already
follow.

### H.147.3 Figure order was already wrong, and I put it there

H.146 added fig23, fig24 and fig28 to Section 4.7.3 and numbered them 4.20-4.22,
so a reader met **Figure 4.20 three pages before Figure 4.8**. Numbers now
follow reading order throughout: 29 embeds, 29 captions and 85 in-text
references remapped, keyed on the figure FILE rather than the old number, since
the old number is exactly the ambiguous token.

### H.147.4 The check that would have caught all of it

`[SF]` in `test_phase46_doc_currency.py`: every `Section N` resolves to a
heading, no number is used twice, figures run in reading order, every caption
matches its embed, every `Figure N` resolves, and Appendix A indexes the body
exactly. **Verified by planting the two defects this pass actually produced** —
a dangling `Section 4.99` and the stale `4.8.2` in the appendix — and watching
`[SF2]` and `[SF8]` fire.

Checks added (8). Suite: **50 files, 1,940 checks, 0 failures** (2026-08-21).

---

## H.148 — Sign-off audit: seven passes, five defects (2026-08-21)

Seven passes over documentation, implementation, archives, generated artefacts,
claims and the operator surface, installed afterwards as
`benchmark/signoff_audit.py` so they can be re-run rather than re-derived.

### H.148.1 What the audit found

**Five real defects, all fixed.**

1. **The suite total was ASSEMBLED, not measured, and it is MACHINE-DEPENDENT.**
   H.147 recorded 1,940 from per-file numbers taken at different moments. A
   direct end-to-end run of all fifty files measures **1,934 executed**. The
   six-check difference is now explained exactly: `test_phase53`'s end-to-end
   block branches, exercising the REFUSAL path where no fleet can be brought up
   ([C1]-[C2]) and the SUCCESS path where one can ([C1]-[C2] plus [C3] four
   times, [C4], [C5]). Four plus two is six. The block prints which path it
   took, so this is a visible branch and not a silent skip — but **no single
   integer describes the suite on every machine**, and the register now carries
   both with the condition named. This is the H.136 lesson applied to my own
   number.

2. **`FINDINGS.md` carried TWO sections numbered 31.13**, out of order:
   31.11, 31.13, 31.12, 31.13. Six references point at "31.13" and every one
   means the detector rule, so the 15-minute reproduction became **31.11a** —
   the suffix convention this document already uses at 8.3a, 14.2.1a, 18.9a and
   19.4a — which fixes the collision and the ordering without moving a single
   citation.

3. **`FINDINGS.md` 13 "Next steps" listed eleven items and every one was
   finished**, closed-as-open or ruled impossible. It was last rewritten
   2026-08-14 and carries its own REWRITTEN banner, so it was replaced rather
   than edited. The replacement states plainly that no measurable experiment
   remains.

4. **The shipped `TABLES.md` was stale by one line** — the suite count. The
   register was updated and REPORT.md regenerated; the table pack was not. Only
   a byte-for-byte rebuild-and-diff could have caught it, which is what pass 5
   does.

5. **Four crypto figures predated their generator**, because the previous
   rebuild used `--only ids`. Pass 1 refuses any generated artefact older than
   the code or the data module behind it.

### H.148.2 What the audit CONFIRMED, by recomputation

Pass 2 recomputes every headline **from the shipped artifact**, not from the
transcription modules — a second implementation, which is what caught H.94 and
H.86. Macro F1 as the unweighted mean of sixteen per-class F1s, weighted F1 as
the support-weighted mean, all sixteen per-class rows against
`our_offline_results`, the CaTch headline as 14 of 15 at mean 0.765, the sweep
totals from the six cells, and `sqrt((n-k)/k)` from arithmetic. All agree.

Pass 3 demonstrates the architecture claims rather than restating them: no
TODO/stub, no TensorFlow, real crypto primitives, `FEATURE_SET` genuinely gone,
each frozen contract defined exactly once, the re-exports IDENTICAL objects, the
feature contract equal to the artifact IN ORDER, no gateway service, no baked
tunable, no leaked developer path.

### H.148.3 Eight of the twelve initial failures were the CHECK, not the project

Recorded because it is the most useful thing the audit produced. A `.joblib`
glob for an artefact that ships as `.npz`; a substring test for
`OMP_NUM_THREADS` that matched the comment forbidding it; a heading regex that
truncated "31.11a" to "31.11" and "9b.1" to "9b" and invented five duplicates; a
[M]-on-hardware test that read a table ROW instead of a CELL, flagging
"ours, MEDIAN [M]" beside "RPi4 [P]"; a Roy-accuracy rule anchored on the
author's name, firing on reference lists that quote nothing.

**The project's own tests were better targeted than a naive sweep in every one
of those cases.** The runner says so at the top of its output: read a failure as
a question, and check the check first.

### H.148.4 Disposition

Every pass is clean. The remaining work is three writing decisions that belong
to the author (authors and affiliations, an availability statement, a venue for
the citation style), one fleet run to exercise what has only ever been tested
in a stub, and `git init`.

Checks added (0) — this entry adds a tool, not a test.
Suite: **50 files, 1,934 checks, 0 failures** (2026-08-21, development
machine; a fleet host reports six more).

---

## H.149 — Four defects found by WATCHING a run (2026-08-21)

Reported from the operator's side of a real run, which is the side the sign-off
audit does not sit on: two in the run scripts, two on the dashboard. None is a
metric defect — no number in FINDINGS moves — and all four were visible
in every run ever watched.

### H.149.1 `stop.sh` did not stop `run.sh`

`bash stop.sh` in a second terminal captured, analysed and tore the fleet down,
and `run.sh` kept printing progress about containers that no longer existed
until it was killed by hand.

**A lifetime mismatch, not a missing check.** `run.sh` watched ONE signal,
`.run/stopping`, which `stop.sh` creates on entry and **deletes on exit** —
and it looked once every 60 s, between sleeps. Any stop that finished inside
that window was invisible: the file had come and gone while `run.sh` slept.
Since a capture-and-teardown takes well under a minute, that is essentially
every stop. The two signals that DO persist — `.run/finalised`, written when
the capture lands, and the follower's own `.stop` sentinel — were not
consulted at all.

Fixed by checking all three and polling every 2 s instead of sleeping 60. The
progress cadence is unchanged; only the responsiveness of the exit moved.

`[HO1]`-`[HO11]` drive the wait itself with each signal present in turn, and
`[HO8]` exists to prove the probe can tell the two outcomes apart — without
it, an environment that never signals reports "ran full" for every case and the
three real checks are vacuous. That is not hypothetical: the first version of
this probe passed values through `bash -c` argv and then through `env=`, and
BOTH arrive empty here, because the bash on this machine is WSL (H.123). `[HO8]`
is what caught it.

### H.149.2 The printed analysis ended on an empty heading

`stop.sh` printed `sed -n '1,45p' ANALYSIS.txt`. A fixed cut lands wherever it
lands, and regularly that was immediately after a section heading or a `!!!!`
rule — so the console showed a title with nothing under it and went straight
on to the artifact list. It reads as a fault in the analyser; it is a page
break that does not say it is one.

Now: a report shorter than the limit prints whole; a longer one is trimmed back
off any trailing heading, rule or blank so the excerpt never ends on a promise
it does not keep, and states `... excerpt ends here; N more lines in
ANALYSIS.txt`. `[AX1]`-`[AX9]`, including the awk run against a fixture with
exactly that shape.

### H.149.3 An idle attacker was displayed as a running one

The Attacker tab showed `suddenStop / 110 messages / veh_24144` beside
`IDLE S 27.9` — a finished campaign presented as live, next to the column
saying it had finished.

The campaign fields are STICKY: they describe the last campaign **started**,
and the attacker idles 15-45 s between campaigns. Nothing recorded which of the
two states it was in. The ordering needed to decide that is lost by
construction, because `telemetry()` builds every field with its own scan over
the whole text — a campaign start and the end that follows it are found by
different passes and neither knows which came last.

Decided by POSITION instead: the byte offset of the last campaign-start against
the last campaign-end, which is the only ordering a whole-text scan still has.
It needs no timestamp, so it is unaffected by the whole-second log resolution
of FINDINGS 30. The class is KEPT rather than blanked — it is true history,
and dropping it would remove the only clue to what just ran — and the row
reads `idle (last: suddenStop)` with the sender and message count blanked,
since those are the two fields that would otherwise read as live. `[ID1]`-`[ID9]`.

### H.149.4 The map said the dataset was not loaded, on a machine that cannot
run without it

See H.150.

### H.149.5 The suite count is ENVIRONMENT-DEPENDENT, and 1,934 was 32 high

Recording the two entries above meant measuring the suite, and the measurement
did not reproduce the figure H.148 recorded.

**The tests are not what changed.** 48 of the 50 files are BYTE-IDENTICAL to
the `project_f4` snapshot; the two that differ are the two edited today, adding
exactly 27 and 20 checks. So a like-for-like run of that tree totals 1,902 here
against the 1,934 on record — a 32-check gap in the COUNTING, not in what
runs. `test_phase10_feature_parity` explains 4 of it (it contributes 4 where the
dataset is present and skips where it is not); the remaining 28 is unexplained
and is reported as such.

**Two mechanisms were tested and both are refuted.** Summing every tally line
per file rather than taking the last: no file prints more than one tally, so
both methods give the same total. And a runner that knows only one of the
suite's TWO report formats — `N passed, M failed` and `N/N checks passed`,
the latter used by seven files — undercounts by ~200 rather than over-counting
by 32. That trap is real and was walked into today, but it is not this.

**What the measurement actually shows is that a single integer is the wrong
shape for this quantity.** Two full runs of the same tree gave **1,949 and
1,944**. Several blocks branch on what the machine offers — whether a fleet
can be brought up (`test_phase53`'s `[C]` block, the "six more on a fleet host"
H.148 already recorded), whether a probe binary exists, whether the dataset is
mounted — so the count moves with the environment and with what is running
alongside it.

**That branch was then caught in the act, on ONE machine.** `test_phase53`
reported **168 passed** in three runs and **174 passed** in a fourth, the
difference being exactly the `[C]` block's success path — `[C1]`-`[C2]` alone
when the stubbed fleet does not come up, `[C1]`-`[C2]` plus `[C3]` four times,
`[C4]` and `[C5]` when it does. So "six more on a fleet host" is not a property
of fleet hosts: it is a property of whether the fleet came up on THAT run, and
this machine produces both outcomes. The success path also takes minutes rather
than seconds, which is why a 500 s timeout killed one attempt and made it look
like a hang.

One check was repaired while looking at this. `[SP3]` used `str.index`, which
RAISES when the substring is absent — so when a parallel run of the same file
raced it on the shared tag and `run.sh` never reached its header, the whole file
died with a `ValueError` instead of reporting which check failed. A check must
be able to say no.

`tests/run_suite.py` ships so this is one command rather than something
re-derived by hand, and its docstring carries both report formats and the
skip rule. Note what could NOT have caught this:
`tests/test_phase46_doc_currency.py` reads CLAUDE.md's own claim as its
reference, so every document agreeing with CLAUDE.md proves only that they
agree — its docstring says a wrong number there "is caught the moment the
suite is run in full", which is exactly what happened, three entries late.

**Quote it with its condition.** CLAUDE.md now does.

Checks added (29): `[HO1]`-`[HO11]`, `[AX1]`-`[AX9]`, `[ID1]`-`[ID9]`.

---

## H.150 — The road underlay is DRAWN, not declined (2026-08-21)

The map panel printed, under every run:

> No road underlay — the dataset is not loaded here, so the backdrop is a
> scaled grid, not the map.

**That sentence is false wherever it matters.** The dashboard runs on the host,
out of the same `project/` directory that holds `dataset/flat/`, and
`preflight.py` REFUSES to start a run without it. On any machine that can
produce a run at all, the dataset is right there. The panel had the data, was
declining to draw it, and was telling the reader the opposite — which is
precisely the failure `map.js`'s own header says to avoid.

It also satisfied the letter of DASHBOARD_SPEC 8.8 while inverting its intent:
the requirement is that a missing underlay is SAID to be missing rather than
silently omitted, not that one is always reported missing.

### H.150.1 What is drawn

`benchmark/live/road.py` samples the **baseline capture** for the pinned
scenario and split — `subset == <scenario>`, the same filter
`vehicle/generator.py` uses to draw a benign sender. Those positions trace the
road because that is where the simulated vehicles drove.

**Benign rows only, and not for tidiness.** An attack subset contains
FALSIFIED positions — that is what the attack is — so including them would
draw a road through wherever the attackers claimed to be, and the backdrop
would be partly fiction.

**It is not the thing this panel refuses to draw.** That refusal is about
plotting a sender's trajectory as though it were that sender's live position: a
route drawn before the vehicle moves, which reads as telemetry. The underlay
makes no claim about any live sender. It is static, drawn beneath everything in
one recessive colour, and named in the caption.

**Clipped to the frame, not folded into it.** Expanding the frame to the whole
scenario would zoom highway_7 out to 2 km and shrink every marker to show road
nobody is on; clipping keeps the vehicles at the size the frame already chose.

### H.150.2 What it costs, and why it is paid once

Two columns of one split. The row count comes from parquet metadata (no data
read) and gives a stride; one streaming pass takes every stride-th row, so
memory is bounded by the batch and the sample is uniform over the whole capture
rather than the first N rows of the first file. The result is cached to JSON
keyed on the source mtimes and the point cap.

The points are served from **`/api/road`**, not from the document: they are tens
of kilobytes of static geometry and `/api/state` goes out on every SSE tick.
The document carries only the descriptor — `waiting / building / ready /
unavailable`, and the reason when unavailable — which is what the caption
needs and is a few dozen bytes. The first build runs on a background thread;
nothing reads parquet on a request path.

**The stride was CEILING, not floor, after the test caught it.**
`total // max_points` overshoots — 5,000 rows at 800 points is stride 6 and
yields 834 — and a cap that returns N+34 is not a cap.

### H.150.3 How it was verified without the dataset

The 15 GB dataset is not on the development machine, so the read path would
otherwise have shipped untested. `[RD6]`-`[RD15]` build a synthetic parquet
tree with the real schema and check the filter, the sampling, the bound, the
cache and the two unavailable paths; `[RD9]` parks attack rows at 9e5 and fails
if any reaches the underlay. `[RD1]`-`[RD5]` and `[RD16]`-`[RD18]` assert the
source properties, and `map_probe.js` drives the render: one path node, 425 of
901 points drawn (the rest clipped), drawn first, fetched exactly once.

That probe also found a defect in ITSELF: its DOM stub did not drop children on
`innerHTML = ''`, so it was inspecting the first render rather than the async
repaint and reported that nothing had been drawn.

Checks added (18): `[RD1]`-`[RD18]`.
Suite: **50 files, 1,949 checks executed, 0 failures**
(`python tests/run_suite.py`, 2026-08-21, development machine;
`test_phase10_feature_parity` SKIPPED for want of the dataset, and a second run
of the same tree gave 1,944 — see H.149.5).
