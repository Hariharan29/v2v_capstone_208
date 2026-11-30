# V2V-FL-IDS: System Requirements & Architecture Remediation Document

> ## SUPERSEDED — HISTORICAL RECORD, 2026-07-27
>
> **This is the requirements document the project was built FROM, not a
> description of what it became.** It is kept because the reasoning behind
> several design decisions lives here and nowhere else.
>
> It refers throughout to things that no longer exist: `attack_types.py`
> (renamed `class_taxonomy.py`), `feature_stats.json` and
> `attack_feature_stats.json` (deleted with the synthetic generators),
> `best_ids_model.keras` (the Keras model was replaced by a LightGBM + PyTorch
> cascade), and a 19/20-class taxonomy (now 16 labels, 14 of them windowable).
>
> **Do not implement from this document.** The current state is:
> `CLAUDE.md` for architecture and standing rules, `FINDINGS.md` for every
> measured result, `BUILD_PLAN.md` for the chronological record, and
> `RUNNING.md` for how to operate the system.

**Purpose (as written in 2026-07-27):** This document was the authoritative
requirements specification for the next implementation phase of the V2V Federated Learning Intrusion Detection System
(V2V-FL-CryptoAgility Capstone). It is written for direct hand-off to an implementation
agent (Claude Code). It captures (1) the stakeholder's stated requirements verbatim in
structured form, (2) findings from a source-level audit of the current codebase that
explain the reported symptoms, and (3) precise, testable acceptance criteria for every
change. Where the current code was inspected and a root cause was found, it is called
out explicitly as **CONFIRMED ROOT CAUSE** so it is not re-investigated from scratch.

**Ultimate project goal:** Beat the benchmark results of the three base papers this
project is built on:
1. *Federated Learning-based Vehicle Trajectory Prediction against Cyberattacks (FL-TP)* — Wang & Yan, 2023 (5-class VeReMi attacks, MrE-weighted FedAvg).
2. *Improving Internet of Vehicles Research: A Systematic Preprocessing Framework for the VeReMi Dataset* — Roy, Bhattacharjee & Krejcar, 2025 (19-class balanced VeReMi preprocessing).
3. *Impacts of Post-Quantum Cryptography on Automotive Security: A Case Study* — Rathweg et al. (Kyber/Dilithium/FALCON automotive benchmarking).

Every design decision below should be made with this benchmark target in mind, and any
change that would make it harder to fairly compare against these papers' metrics
(cyberattack detection accuracy, prediction/trajectory error, and PQC performance
overhead) should be flagged rather than silently implemented.

---

## 0. Priority Order

Implement in this order — items 1–3 are almost certainly the direct cause of the
misclassification symptoms reported ("a Sybil attack is detected as ConstPos by one
vehicle, DoS by another") and should be fixed and validated before any other work,
otherwise all downstream retraining/tuning will be built on the same broken foundation.

1. **Fix the `rcvTime` feature representation** (Section 1)
2. **Fix the continual-training data pipeline so it scales data identically to inference** (Section 6.2 — CONFIRMED ROOT CAUSE)
3. **Fix the permanent-blacklist replay-buffer stall** (Section 6.3 — CONFIRMED ROOT CAUSE)
4. Attack taxonomy expansion to 19 classes with realistic per-class behavioural logic (Section 4)
5. FL server / Krum / FedProx verification and continuous-operation redesign (Section 5)
6. Constants/config consolidation (Section 7)
7. Network controller hardening + crypto-agility (PQC) implementation (Section 8)
8. Benign generator movement-realism audit (Section 3)
9. Statistics files audit (Section 2)
10. Benchmarking harness against the three base papers (Section 9)

---

## 1. The `rcvTime` Feature — Root Cause Analysis & Required Fix

### 1.1 Finding (CONFIRMED ROOT CAUSE — highest priority)

`rcvTime` is defined in `message_schema.py` as *"POSIX timestamp of message (from
sender clock)"* and is populated at runtime via `time.time()` (see `generator.py`,
`self._rcv_time = time.time()`, incremented by small random deltas per message).

However, the model's `feature_scaler` (used both in `ids_inference.py` at inference
time and expected for training) was fit on the VeReMi/`feature_stats.json` distribution
of `rcvTime`, which is a **simulation-relative time in seconds**, not a POSIX
timestamp:

```
"rcvTime": {"mean": 49969.36, "std": 28843.16, "min": 0.75, "max": 99994.74, ...}
```

Live `time.time()` values are on the order of **1.7–1.8 billion**. When this raw value
is passed through the scaler at inference time, it produces a z-score on the order of
tens of thousands of standard deviations — a value the model never saw during training,
in a feature space where it never saw such values. This single out-of-distribution
feature will dominate the CNN+GRU+Attention model's input and is highly likely to be a
primary cause of the erratic, inconsistent classifications reported by the user
(the same Sybil attack read as `ConstPos` by one vehicle and `DoS` by another is
consistent with per-sender window timestamps landing at effectively random points in an
astronomically large, untrained input range).

This also means: **the longer the system runs, the worse it gets**, since `rcvTime`
keeps growing indefinitely and drifts further from the training distribution with every
passing second — this must be treated as a functional, not cosmetic, bug.

### 1.2 Answering the stakeholder's question: do we need a time feature at all?

**Yes — a time feature is valuable and should be kept, but it must be a bounded,
stationary, *relative* signal, not an absolute clock reading.** Several attack classes
are fundamentally defined by their timing behaviour and lose detectability without a
time-derived feature:
- `DoS` / `DoSRandom` / `DoSDisruptive` (and their Sybil variants) are characterized by abnormally high message *frequency*.
- `DelayedMessages` is characterized by abnormally large gaps between messages.
- `EventualStop` / `ConstPos` interact with elapsed time (how long a position has been held).

### 1.3 Required change

Replace the raw `rcvTime` feature with **inter-message interval (Δt)**: the time
delta between the current message and the previous message from the same sender,
computed identically wherever features are built (generation, reception/inference,
continual training, attacker generation). Concretely:

- Add a new derived feature, e.g. `msg_interval` (float, seconds), computed as
  `current_rcvTime - previous_rcvTime_for_this_sender`, clipped to a sane range
  (e.g. `[0, 30]` s) and defaulting to the benign per-vehicle publish interval
  (`GENERATION_INTERVAL_S`, currently 0.5s) for the first message from a sender.
- Update `FEATURE_COLS`, `N_FEATURES`, `BSMMessage.to_feature_vector()`, the Phase-1
  training pipeline, `feature_stats.json` (regenerate the `rcvTime`/`msg_interval`
  entry), `attack_feature_stats.json`, `feature_scaler.pkl`, and the model's expected
  input shape consistently — this is a frozen team-wide contract
  (`message_schema.py`) and must be changed in lock-step across every consumer.
- Keep `rcvTime` itself in the message payload (still useful for window ordering in
  `IDSInferenceEngine.ingest`, which already sorts by `rcvTime` — this ordering logic
  can remain, it is only the *feature fed to the model* that must change).
- Retrain/refit the scaler and the model on the new feature after this change — this
  is a breaking change to the model's input contract, not a config toggle.
- Regenerate `feature_stats.json` / `attack_feature_stats.json` for the new feature
  from real inter-arrival times in the source dataset (VeReMi messages already have a
  natural per-sender time ordering that can be used to compute this from raw data,
  rather than needing a synthetic assumption).

### 1.4 Acceptance criteria

- No feature fed into the model is an unbounded, ever-increasing quantity.
- A unit test exists asserting that `IDSInferenceEngine._run_inference` output does not
  change materially if the wall-clock the test is run at is shifted by e.g. one year
  (proves the model is no longer sensitive to absolute time).
- DoS-mode and DelayedMessages-mode synthetic messages produce measurably different
  `msg_interval` distributions than benign traffic, and this is verified in a script/test.

---

## 2. Statistics Files (`feature_stats.json`, `attack_feature_stats.json`)

### 2.1 Findings
- `attack_feature_stats.json` already contains real per-class statistical blocks
  (mean/std/min/max) for **all 19 attack classes** (`DoSRandomSybil`,
  `DoSDisruptiveSybil`, `DoSRandom`, `DoSDisruptive`, `DoS`, `DataReplaySybil`,
  `DataReplay`, `GridSybil`, `RandomPosOffset`, `RandomPos`, `ConstPosOffset`,
  `ConstPos`, `RandomSpeed`, `RandomSpeedOffset`, `ConstSpeedOffset`, `ConstSpeed`,
  `EventualStop`, `DelayedMessages`, `Disruptive`) — this data foundation is **already
  sufficient**; the gap is entirely in the wiring layer (`attack_types.py`,
  `generator.py`, `attacker.py` — see Section 4). Do not regenerate this file unless
  the `rcvTime` → `msg_interval` change (Section 1) requires it, or an audit (below)
  finds statistical errors.
- `feature_stats.json`'s `rcvTime` block (0–100k range) must be regenerated once the
  feature is changed to `msg_interval` (Section 1.3).

### 2.2 Required audit
Run `generate_attack_feature_stats.py` against the current source data and diff its
output against the committed `attack_feature_stats.json` to confirm:
- No class block has `std == 0` or a degenerate range that would make `_sample()` in
  `generator.py` always return a constant (this would make an attack trivially
  distinguishable by variance alone, which is unrealistic).
- Per-class `min`/`max` bounds are physically plausible (e.g. speed values are not
  negative unless direction-signed, position bounds match the simulation's region of
  interest, heading values fall in the expected unit-vector/degree range consistent
  with `hed_0`/`hed_1`'s definition).
- Every class block contains all 17 (or 18, post Section 1) feature keys used by
  `BSMMessage` — a missing key will raise a `KeyError` in `_sample()`/`_s()` at
  runtime for that class, silently falling back to hand-offset generation
  (`_get_attack_block` already logs a warning for this — check logs for any such
  warnings across all 19 classes once wired up).

---

## 3. Benign Message Generation Realism

### 3.1 Scope note
The benign-vehicle generator class (`BenignGenerator`, imported in `vehicle.py` via
`from generator import BenignGenerator`) was **not present in the reviewed source
tree** — only the attacker-side `generator.py` (defining `AttackerGenerator`) was
available for audit. The vehicle-side generator lives in a separate file (per
`docker-compose.yml`, the `vehicle` service and `attacker` service build from
different Dockerfiles/contexts and each has its own `generator.py`). **This file must
be located and audited as part of this work** — it was not possible to confirm or
deny the suspected bug from the current source set.

### 3.2 Required behaviour
Whatever the current implementation, `BenignGenerator` must produce **temporally
coherent, kinematically consistent** trajectories per vehicle, not independent
i.i.d. samples per message. Concretely, for a given `vehicle_id`, message *N+1* must
be a physically plausible evolution of message *N*:
- `pos_0, pos_1` at t+Δt = `pos_0, pos_1` at t + `spd_0, spd_1` × Δt (within noise),
  not redrawn from the population distribution each call.
- `spd_0, spd_1` should change gradually and be bounded by a plausible acceleration
  limit (`acl_0, acl_1` should be consistent with the actual speed delta between
  consecutive messages, not an independently sampled, disconnected value).
- `hed_0, hed_1` (heading) should evolve smoothly and stay consistent with the
  direction of travel implied by consecutive position deltas.
- Each simulated vehicle should maintain its own persistent kinematic state
  (position, velocity, heading) across calls to `generate()`, updated using a simple
  motion model (e.g. constant-velocity or constant-acceleration with small Gaussian
  process noise), seeded from the benign statistics in `feature_stats.json` only for
  *initialisation*, not for every message.
- This directly supports the Rule 2/Rule 3 filtering logic described in the VeReMi
  preprocessing base paper (speed/acceleration uniformity, positional alignment with
  speed) — benign synthetic data that fails those same physical-consistency checks is
  not representative of real benign traffic and will make the "benign vs malicious"
  boundary the model learns weaker than it should be.

### 3.3 Acceptance criteria
- A script that plots a single benign vehicle's `pos_0, pos_1` trajectory over N
  generated messages should show a smooth, continuous path (not point-cloud noise).
- Consecutive `spd_0`/`spd_1` values for one sender should have bounded first
  differences consistent with a defined max acceleration constant.

---

## 4. Attack Message Generation — Extend to All 19 Classes with Realistic Distinguishing Logic

### 4.1 Findings
- `attack_types.py` and `generator.py`'s `AttackerGenerator` currently implement only
  **6 of 19** possible attack classes: `dos`, `speed_offset`, `pos_offset`, `sybil`,
  `random_speed`, `random_pos` (mapped to `DoS`, `ConstSpeedOffset`, `ConstPosOffset`,
  `DoSRandomSybil`, `RandomSpeed`, `RandomPosOffset`).
- The other 13 classes (`DoSRandomSybil` is covered; missing: `DoSDisruptiveSybil`,
  `DoSRandom`, `DoSDisruptive`, `DataReplaySybil`, `DataReplay`, `GridSybil`,
  `ConstPos`, `RandomPos`, `ConstSpeed`, `EventualStop`, `DelayedMessages`,
  `Disruptive`) have **no generator implementation and no attacker.py campaign
  mode**, even though their statistical distributions already exist in
  `attack_feature_stats.json` (Section 2.1).
- The 6 implemented classes are generated by drawing **one independent sample per
  message** from the class's stats block. This produces messages with statistically
  correct marginal distributions but **no persistent, stateful behaviour** — several
  attack types are only meaningfully realistic when the generator remembers state
  across messages within a campaign (e.g. `ConstPos` must repeat the *same* position
  across many consecutive messages, not resample a "constant-looking" position each
  time; `DelayedMessages` must actually delay message emission, not merely carry a
  `rcvTime` field that looks delayed).

### 4.2 Required: implement all 19 classes with class-specific stateful logic

Each attack mode's generator must maintain any state needed to make its *distinguishing
behaviour* real, not just statistically plausible in isolation. Suggested per-class
logic (to be refined against the real stats blocks, which should be used as the source
of truth for magnitude/bounds — this list defines the *behavioural pattern*, the stats
blocks define the *numeric ranges*):

| Mode | Class | Required distinguishing behaviour |
|---|---|---|
| `dos` | DoS | High-frequency flood from one real sender ID (already implemented — verify interval realism against stats). |
| `dos_random` | DoSRandom | High-frequency flood with randomly varying position/speed content per message (vs. DoS's more repetitive payload). |
| `dos_disruptive` | DoSDisruptive | High-frequency flood specifically targeting disruption of a spatial/temporal pattern (e.g. interleaved with plausible benign-looking messages to evade naive rate-limiting). |
| `sybil` | DoSRandomSybil | Rotate through a fixed pool of fake sender IDs — already implemented, extend interval/randomness per stats block. |
| `dos_disruptive_sybil` | DoSDisruptiveSybil | Combine Sybil ID rotation with DoSDisruptive's flood/interleave pattern. |
| `data_replay` | DataReplay | Literally **replay** a previously captured real (or previously generated) message verbatim (or with minimal staleness) instead of sampling fresh — this requires a small replay cache of prior legitimate-looking messages. |
| `data_replay_sybil` | DataReplaySybil | Data replay behaviour, sent under rotating fake Sybil IDs. |
| `grid_sybil` | GridSybil | Multiple fake IDs broadcasting from fixed, evenly-spaced ("grid") fake positions simultaneously, simulating a phantom platoon rather than one ghost vehicle. |
| `const_pos` | ConstPos | Hold **one fixed position** (sampled once at campaign start) for the entire campaign — "vehicle at the same position for an unnatural amount of time." Must persist across many consecutive messages, not resample. |
| `const_pos_offset` | ConstPosOffset | Fixed offset added to the attacker's real position, held constant for the campaign (already implemented as `pos_offset` — verify it truly holds the offset constant across the whole campaign rather than per-message). |
| `random_pos` | RandomPos | Already implemented — uniform random position per message with no spatial continuity. |
| `random_pos_offset` | RandomPosOffset | Random offset from the real position each message (distinct from `random_pos`'s fully unconstrained random position). |
| `const_speed` | ConstSpeed | Report a **constant, unrealistic** speed value regardless of what the position trace implies (e.g. claim 0 speed while `pos` is changing, or a nonzero constant speed while stationary) — this is exactly the "vehicle says it's stationary while having a speed reading" case the stakeholder described, and its inverse. |
| `const_speed_offset` | ConstSpeedOffset | Already implemented as `speed_offset` — fixed additive offset to real speed, held constant. |
| `random_speed` | RandomSpeed | Already implemented — speed resampled per message with no continuity. |
| `random_speed_offset` | RandomSpeedOffset | Random (not fixed) offset applied to real speed each message. |
| `eventual_stop` | EventualStop | Simulate genuine motion, then at a random point in the campaign transition to broadcasting **stale/frozen position** (the position from N steps ago) as a false "vehicle stopped/crashed" signal, per the FL-TP base paper's definition (`Loc_stop(t)`, probabilistic mix of current vs. previous position). |
| `delayed_messages` | DelayedMessages | Genuinely hold messages in an internal queue and emit them with an abnormally large, variable delay relative to their nominal generation time — the interval feature (Section 1) must reflect a real elapsed delay, not a synthetic label. |
| `disruptive` | Disruptive | General-purpose erratic behaviour: rapid, large jumps across multiple features simultaneously (position, speed, heading) in a way that's inconsistent with any single coherent physical trajectory. |

### 4.3 Implementation requirements
- Extend `attack_types.py`'s `NETWORK_ATTACK_MODES`, `ATTACK_MODE_TO_CLASS`,
  `ATTACK_MODE_TO_STATS_CLASS`, and `ATTACK_MODE_INTERVALS` to cover all 19 modes
  above (currently only 6 entries each).
- Extend `AttackerGenerator` in `generator.py` with one `_generate_<mode>()` method
  per new mode, following the existing pattern (sample from
  `attack_feature_stats.json` block when available, hand-offset fallback otherwise),
  **plus** the persistent per-campaign state described in the table above (e.g. a
  `self._campaign_fixed_pos`, `self._campaign_start_time`, `self._replay_cache`,
  etc., reset at the start of each new campaign in `attacker.py`'s
  `_start_new_campaign()`).
- Update `attacker.py`'s docstring/comments (currently claim only 6 modes) and
  `docker-compose.yml`'s `ATTACK_MODE` comment ("rotate through all 6 BSM attack
  types") to reflect 19.
- Ensure the model can actually discriminate the extended set: after implementation,
  run a quick per-class confusion check (generate N messages per class, run through
  the current/newly-trained IDS model, confirm diagonal-dominant confusion matrix) as
  a smoke test before considering this item complete.

---

## 5. Attacker Campaign Behaviour (Stealth, Concurrency, Indefinite Operation)

### 5.1 Findings
`attacker.py` already runs `_network_attack_loop()` and `_fl_poisoning_loop()` **as two
concurrent asyncio tasks** (`asyncio.gather(*tasks)`), and the network loop already
picks a random mode from `NETWORK_ATTACK_MODES`, runs a campaign of 100–200 messages,
then idles 15–45s before starting a new (possibly different) random campaign,
indefinitely (`while True`). This already satisfies most of "must run randomly and
stealthily... regardless of how many rounds of FL training there are" — **this is not
a sequential "network attack first, then FL poisoning" design; both loops run
concurrently for the container's entire lifetime.** Confirm this understanding is
correct before assuming a redesign is needed here; the primary gap is the attack-mode
coverage (Section 4), not the campaign scheduler itself.

### 5.2 Remaining gaps to address
- `FL_POISON_ROUND_PROBABILITY` (default 0.4) means the FL-poisoning loop only
  actually poisons ~40% of rounds it participates in — confirm this probability, and
  the campaign idle/active timing constants (`CAMPAIGN_MIN/MAX_MESSAGES`,
  `IDLE_MIN/MAX_S`), are tuned deliberately for "stealthy" behaviour and not
  arbitrary; document the reasoning or adjust based on desired attack permeability
  (the FL-TP base paper sweeps attack penetration 0.25–0.75 — align these constants
  with a comparable definition of "penetration" so results are comparable).
- The FL-poisoning loop currently blocks on `start_fl_poisoning_client`, which (via
  Flower's client API) runs until the **server** completes all of its configured
  rounds, then exits and reconnects. If the FL server is changed to run indefinitely
  (Section 6), verify `_fl_poisoning_loop`'s retry/reconnect behaviour still makes
  sense in a long-running-server context (it currently assumes a finite session that
  "ends" and logs "server finished all rounds").
- Extend `_fl_poisoning_loop`/`FLPoisoningClient` (`fl_poisoning.py`) coverage
  alongside Section 4's expanded attack taxonomy so that poisoned local models are
  trained on/mislabel the newly-added attack classes too, not just the original 6.

---

## 6. Federated Learning Server: Krum, FedProx, Continuous Operation, Replay Buffers

### 6.1 Krum & FedProx — audit result
- **Krum (`krum.py`)**: The Single-Krum algorithm implementation is **structurally
  correct** per Blanchard et al. — pairwise L2 distance matrix, `k = n - f - 2`
  nearest-neighbour distance sum per client, selection of the minimum-score client,
  no averaging. This matches the documented design intent. No functional bug found.
  Recommended verification only: add a unit test with a synthetic poisoned outlier
  client to confirm it is never selected, and confirm behaviour at the `n <= f+2`
  boundary (`server.py` currently falls back to "first client's weights" when there
  aren't enough clients for Krum — verify this fallback is acceptable or should
  instead skip aggregation that round).
- **FedProx (`fedprox.py` + `client.py`)**: The boundary is implemented as documented
  — server sends `proximal_mu` via `fit_config`, does not apply any correction
  itself; client applies `(mu/2) * ||w_local - w_global||²` added to the
  cross-entropy loss inside a custom `tf.GradientTape` training loop. This is
  structurally correct. **Required cleanup**: `client.py`'s `fit()` contains leftover
  debug code — an unconditional `logger.info` call inside the innermost batch loop
  printing `CE=`, `Prox=`, `Total=`, `Raw Norm=` on **every batch, every epoch,
  every round, every vehicle** (see the comment `# temporary logging of losses` /
  `# another log line remove later`). This will flood logs at scale and should be
  removed or demoted to `logger.debug` gated behind a verbosity flag before this is
  considered production-ready.

### 6.2 Continual Training Data Pipeline — Scaling Mismatch (CONFIRMED ROOT CAUSE)

**This is a critical bug and very likely explains model degradation/misclassification
after any local retraining round.**

- At **inference** time (`ids_inference.py`, `_run_inference`), raw feature vectors
  are explicitly passed through `_scaler.transform(...)` (the `feature_scaler.pkl`
  fit during Phase 1) before being fed to the model.
- At **training** time, `vehicle.py._run_fl_round()` pulls raw feature vectors
  straight out of the replay buffers (`self._benign_buffer.sample_all()` /
  `self._attack_buffer.sample_all()` — these store the *unscaled* feature vector
  from `bsm.to_feature_vector()`, per `_handle_bsm`) and passes them directly into
  `ContinualTrainer.prepare_training_data(...)`, which builds windows from these raw
  arrays with **no call to the scaler anywhere in `continual_trainer.py`**. The
  resulting `X_train`/`X_val` are fed straight into `IDSFlowerClient.fit()` and
  trained on with raw, unscaled values (including, currently, the raw `rcvTime`
  POSIX timestamp — compounding the Section 1 bug).
- **Effect**: every local training round trains the model on a completely different
  input distribution than the one it is evaluated/inferred on, which will actively
  degrade the model with every FL round rather than improve it. This is consistent
  with the user's report that continual training doesn't seem to be working
  correctly and detection quality is poor/unstable.

**Required fix**: `ContinualTrainer` (or the call site in `vehicle.py`) must apply the
exact same `feature_scaler.transform(...)` used at inference time to every feature
vector before windowing, using the *same loaded scaler instance* (do not re-fit a new
scaler locally — that would cause every vehicle to learn a different feature space).
The scaler artifact must be loaded once (already is, in `ids_inference.py`'s module
globals) and made accessible to `ContinualTrainer`/`vehicle.py`'s training path,
e.g. by exposing it from `IDSInferenceEngine` or loading it independently from the
same `MODEL_DIR/feature_scaler.pkl` path. Labels must continue to come from
`IDSInferenceEngine`'s predicted `class_idx` (already correct per `_handle_bsm`) —
the "must be labelled using the ... labeller" requirement refers to keeping label
provenance consistent with the encoder (`label_encoder.pkl`) used at inference, which
should also be verified: confirm `class_idx` integers stored in the replay buffer
correspond 1:1 with the same indexing the label encoder/`CLASS_NAMES` use, with no
off-by-one or reordering risk if the encoder's class order ever differs from
`CLASS_NAMES`.

### 6.3 Attack Replay Buffer Stalling at ~20 Samples (CONFIRMED ROOT CAUSE)

**Root cause**: `LocalNetworkController.on_malicious_detection()` (`network_controller.py`)
permanently adds a sender to `self._blacklist` (a `Set[str]` that is **never cleared or
expired** — there is no TTL, no un-blacklist path, and it is scoped for the container's
entire lifetime). `vehicle.py`'s `_handle_bsm` then unconditionally drops **any** future
message from a blacklisted sender before it ever reaches the IDS
(`if self._controller.is_blacklisted(sender): ... return`), meaning:

1. As soon as one vehicle confidently detects and blacklists an attacker, that
   specific vehicle will **never again** add a sample from that attacker to its
   `attack_buffer` — no matter how many more attack messages that attacker sends.
2. Given campaigns are 100–200 messages and confidence-gated blacklisting typically
   triggers within the first handful of confidently-classified messages, each vehicle
   only ever contributes a small number of attack samples (consistent with the
   reported ~20-message ceiling) before permanently silencing that attacker for
   itself, even though the buffer's configured capacity is 1000
   (`REPLAY_BUFFER_ATTACK_MAX`).
3. Because the attacker also rotates through multiple modes/campaigns and (with
   `sybil`/other Sybil-style modes) rotates sender IDs, some further trickle of
   samples is possible from *new* sender IDs, but the fundamental ceiling-per-sender
   behaviour remains.

**This is very likely by design at the network-security layer** (you want to stop
processing a known-malicious peer's traffic for trust/safety reasons) **but it directly
conflicts with the continual-learning requirement** that attack samples keep
accumulating for retraining. These two goals must be reconciled explicitly, not left
as an implicit bug. Recommended resolution (confirm with stakeholder before
implementing): decouple "trust/response" blacklisting from "IDS inference intake":
- Continue to drop blacklisted senders' messages for the purposes of *network
  actions* (no further alerts, no further mode switches) — this is the desired
  security behaviour.
- But still run inference on / buffer feature vectors from blacklisted senders'
  messages (or a sampled subset of them) purely for continual-learning purposes, so
  the attack buffer keeps growing toward its configured capacity. This can reuse the
  existing per-sender IDS sliding window (`IDSInferenceEngine._windows`) without
  re-adding the sender's traffic to the "trusted" network layer.
- Alternatively/additionally, give blacklist entries a bounded TTL consistent with
  the existing crypto-mode revert timer (`TIMEOUT_SECONDS = 30`) so senders are
  periodically re-evaluated rather than permanently silenced — needs a decision on
  whether this is acceptable from a security standpoint, since it means a confirmed
  attacker's traffic is periodically reprocessed.

### 6.4 FL Server: Minimum-10-Clients / 10-Rounds Limitation

**Findings**:
- `server.py` defaults (`docker-compose.yml`): `NUM_ROUNDS=10`, `MIN_FIT_CLIENTS=10`,
  `MIN_AVAIL_CLIENTS=10`. The Flower server is started with
  `fl.server.start_server(..., config=fl.server.ServerConfig(num_rounds=NUM_ROUNDS), ...)`
  — this is a **hard, one-shot session**: after 10 rounds the server process
  completes `main()` and exits (it never accepts new rounds after that point).
- Separately, `vehicle.py`'s `_run_fl_round()` calls `start_fl_client(...)`
  (`client.py`), which uses `fl.client.start_numpy_client(...)`. This call **blocks
  until the server's entire configured session (all `NUM_ROUNDS`) completes**, not
  just a single round. This means each vehicle's `_training_loop` trigger (every 60s
  or 500 new samples) calls a function that, on its first invocation, will block for
  the whole 10-round FL session; subsequent trigger firings while that call is still
  in-flight are effectively no-ops until it returns. This is a structural mismatch
  between "continuous, trigger-based per-vehicle FL participation" and Flower's
  finite-session client/server model as currently wired.

**Required change** — the server and client must be redesigned for indefinite
operation:
- Server: replace the fixed `ServerConfig(num_rounds=NUM_ROUNDS)` one-shot run with
  either (a) a very large/unbounded round count with server-side checkpointing so it
  can be restarted without losing state, or (b) restructure around Flower's
  `driver`/long-running-server APIs (or a custom loop that repeatedly calls
  `start_server` for one round at a time against persisted `initial_parameters`
  reloaded from the last checkpoint) so the system can run indefinitely rather than
  stopping after a fixed count.
- Server: `MIN_FIT_CLIENTS`/`MIN_AVAIL_CLIENTS` currently gate **every** round on 10
  clients being simultaneously available, which is fragile in a fleet that scales up
  and down. Requirement: the server should be able to run useful rounds with fewer
  clients present (down to Krum's mathematical minimum, `f + 3`, given
  `KRUM_F`), while still supporting scaling up to larger fleets. Make
  `MIN_FIT_CLIENTS` configurable independently from the Krum-minimum and document
  the trade-off (fewer clients per round = weaker Byzantine-robustness guarantees).
- Client: reconcile the "one call blocks for the whole multi-round server session"
  behaviour with `vehicle.py`'s per-trigger design — either move to a model where a
  vehicle's persistent connection participates in as many rounds as the (now
  long-running) server issues, updating local buffers/threshold logic accordingly,
  or move to a "join for exactly one round, then disconnect" pattern if Flower's API
  version in use supports it. This needs an explicit design decision recorded before
  implementation — flag this as an open design question requiring the
  implementer/stakeholder to confirm the intended client lifecycle model.
- Checkpointing: `server.py`'s docstring already notes "stateless between runs — no
  persistence of weights to disk between sessions... For a real deployment, add model
  checkpointing here." This must now be implemented as part of enabling indefinite
  operation — the server should periodically persist the current global model
  (weights + `best_ids_model.keras` format) so a restart does not lose FL progress.

---

## 7. Constants & Configuration Consolidation

### 7.1 Findings
Numeric/name constants relevant to the system are currently split, and in some cases
duplicated with different values or subsets, across at least:
- `constants.py` — `N_FEATURES=17`, `WINDOW_SIZE=5`, `N_CLASSES=20`, `CLASS_NAMES`
  (20 entries incl. Benign), replay buffer sizes, FL-poisoning constants.
- `message_schema.py` — **also** defines its own `FEATURE_COLS`, `N_FEATURES=17`,
  `WINDOW_SIZE=5`, `N_CLASSES=20`, and its own copy of `CLASS_NAMES` (20 entries) —
  this is a duplicate definition of the same conceptual values as `constants.py`,
  with no single source of truth. Both files are marked "frozen — team-wide
  contract," so a future edit to one and not the other is a realistic drift risk.
- `attack_types.py` — imports `CLASS_NAMES` from `constants.py` (not
  `message_schema.py`), builds its own reverse lookup and a **6-of-19** subset of
  named class indices and mode-string mappings.
- `attacker.py`/`docker-compose.yml`/`generator.py` — attack campaign timing/pool
  size constants (`CAMPAIGN_MIN/MAX_MESSAGES`, `IDLE_MIN/MAX_S`, `SYBIL_POOL_SIZE`,
  `ATTACK_MODE_INTERVALS`) live in code rather than a shared constants module.

### 7.2 Required restructuring
Consolidate into a small set of purpose-scoped, non-overlapping files under a single
shared package (e.g. `common/`), each owning exactly one concern, with every other
module importing from these rather than redefining values:
- `common/constants.py` — pure numeric/structural constants only (`N_FEATURES`,
  `WINDOW_SIZE`, `N_CLASSES`, buffer sizes, timing constants, campaign parameters).
- `common/class_taxonomy.py` (rename/refactor `attack_types.py`) — the single source
  of truth for `CLASS_NAMES`, class-index constants, and **all 19** attack-mode ↔
  class-index ↔ stats-class-name ↔ interval mappings (Section 4). Both
  `constants.py` and `message_schema.py` should import `CLASS_NAMES` from here
  instead of each defining their own copy.
- `common/message_schema.py` — message/dataclass definitions and channel names only;
  remove its duplicated `FEATURE_COLS`/`N_FEATURES`/`WINDOW_SIZE`/`N_CLASSES`/
  `CLASS_NAMES` constants and import them from the two files above.
- Add an automated check (simple test or lint rule) that fails CI if `N_FEATURES`,
  `WINDOW_SIZE`, `N_CLASSES`, or `CLASS_NAMES` are ever defined in more than one
  place in the codebase, to prevent this drift from recurring.

---

## 8. Network Controller & Crypto-Agility (PQC)

### 8.1 Current state (confirmed)
- `network_controller.py` (`LocalNetworkController`) currently only: blacklists a
  sender (permanently — see Section 6.3), flips an in-memory `self._current_mode`
  string between `"normal"`/`"secure"`, publishes a JSON alert/normal event over
  Redis pub/sub, and reverts to normal after a fixed 30s timeout with no
  malicious detections. There is no peer discovery, no acknowledgement/consensus
  protocol, no handling of partial-partition scenarios (e.g. a peer that doesn't
  receive the alert), and no real cryptographic operation of any kind.
- `crypto_switch.py` is **entirely a pass-through stub**: `sign_and_encrypt()`
  returns the input dict unchanged with a `_crypto_mode` tag added;
  `verify_and_decrypt()` strips the tag and returns the payload unchanged. No
  signing, no encryption, no key exchange is implemented for either `MODE_NORMAL`
  or `MODE_SECURE`. `_generate_keypair()` explicitly raises `NotImplementedError`.

This matches the stakeholder's description of the intended design (ECC + AES-256-GCM
normally; Falcon + Kyber + XChaCha20-Poly1305 when secure mode is triggered by any
vehicle's network controller detecting malicious traffic; revert to normal after a
random idle period to avoid timing side-channels) but **none of the cryptographic
mechanism is implemented yet** — only the mode-string bookkeeping and event
propagation scaffolding exists.

### 8.2 Required implementation

**Key distribution / signing / encryption (`crypto_switch.py`)**:
- `MODE_NORMAL`: ECC-based key distribution (e.g. ECDH over P-256, consistent with
  the PQC base paper's classical baseline comparison) for session-key agreement, ECDSA
  (P-256) for message signing, AES-256-GCM for payload encryption.
- `MODE_SECURE`: Kyber (per the PQC base paper, Kyber-768 is a reasonable
  balance of security/performance for constrained ECUs — confirm against Table 1/2/3
  benchmarks in the base paper for the target hardware class) for key encapsulation,
  FALCON-512 (chosen over CRYSTALS-Dilithium specifically because the base paper
  shows FALCON has smaller signatures/public keys and 2.6–10.5× lower memory/stack
  consumption — appropriate for resource-constrained V2V use, matching the
  stakeholder's explicit requirement that this mode be "compact" and work in
  resource-constrained environments) for signing, XChaCha20-Poly1305 for payload
  encryption.
- Use a maintained PQC library (e.g. `liboqs`/`liboqs-python`, already referenced in
  the stub's internal helper docstrings) for Kyber/FALCON; a standard crypto library
  (e.g. `cryptography` package) for ECC/AES/ChaCha20-Poly1305.
- Implement real keypair generation/session-key derivation (`_generate_keypair`
  currently raises `NotImplementedError` — must be filled in for both modes) and wire
  it to `_get_current_mode()`/`LocalNetworkController` so the actual active mode
  (not a hardcoded `MODE_NORMAL` default) determines which primitives are used.
- `verify_and_decrypt()` must return `None` on any signature-verification failure
  (already documented in the docstring as the contract) so callers can discard and
  optionally blacklist — implement this failure path, it currently always succeeds.

**Network controller robustness (`network_controller.py`)**:
- Given the added computational cost of PQC operations noted in the base paper
  (FALCON key generation and Dilithium signing can be orders of magnitude slower than
  classical schemes on constrained hardware — see the base paper's Figure 2/Table 3
  benchmarks), verify the 30s revert timeout and the random idle-before-revert
  requirement remain sensible once real crypto latency is added — this should be
  re-tuned empirically rather than left at its current placeholder value once real
  PQC round-trip costs are measurable in this system.
- The "return to normal after a *random* time" requirement (to prevent timing-based
  attacks) is **not yet implemented** — `TIMEOUT_SECONDS` is a fixed constant
  (`30.0`), not randomized. Change `_revert_after_timeout` to draw from a
  randomized interval (e.g. uniform in `[20, 40]` s) each time the timer is (re)armed.
- Consider whether blacklist/alert state needs to reach eventual consensus across the
  fleet (current design is "fire and forget" pub/sub — a vehicle that misses the
  Redis message due to a transient disconnect will not switch modes) — at minimum,
  document this as a known limitation if not addressed, since it affects the
  security guarantee the stakeholder is relying on ("providing high integrity to all
  messages on the network").

### 8.3 Acceptance criteria
- Round-trip test: a message signed+encrypted in `MODE_NORMAL` by one party can be
  verified+decrypted by another party using the ECC/AES pipeline; same for
  `MODE_SECURE` with Falcon/Kyber/XChaCha20-Poly1305.
- A tampered ciphertext or invalid signature causes `verify_and_decrypt` to return
  `None` in both modes.
- Mode-switch propagation test: when one vehicle detects malicious traffic, all
  other subscribed vehicles + the FL server switch to secure mode within a bounded
  time window, and later revert to normal after a randomized (not fixed) idle
  period.
- Benchmark the real overhead of `MODE_SECURE` vs. `MODE_NORMAL` in this system (message
  latency, CPU) and compare against the PQC base paper's per-operation timings to sanity check the implementation is in the expected ballpark for the chosen algorithms.

---

## 9. Benchmarking Against the Three Base Papers

To make "beat the base papers' results" a concrete, checkable deliverable rather than
an aspiration, implement an evaluation harness that reports, at minimum:

- **Vs. FL-TP (paper 1)**: cyberattack prediction accuracy and trajectory/prediction
  error, ideally under comparable attack-penetration sweeps (0.25/0.50/0.75) and
  comparable vehicle-count buckets (4/10/20), matching Table II of that paper as
  closely as the current 19-class (vs. their 5-class) taxonomy allows — report both
  a directly-comparable 5-class-collapsed metric and the full 19-class metric.
- **Vs. the VeReMi preprocessing paper (paper 2)**: overall accuracy,
  precision/recall/F1 on malicious traffic, using their reported baseline
  (Random Forest on the balanced 19-class-plus-Benign dataset: 88.7% accuracy, 87.1%
  precision, 90.3% recall, 88.7% F1) as the number to beat with the CNN+GRU+Attention
  FL model.
- **Vs. the PQC automotive paper (paper 3)**: per-operation latency and
  memory/stack/code-size overhead for the chosen Kyber/FALCON parameter sets on the
  actual target deployment profile, compared against their Table 1/2/3 and Figure
  1/2/3 benchmark numbers for comparable hardware classes.

This harness should be re-run after each major fix in this document (especially
Sections 1 and 6.2) to track whether detection accuracy is actually improving, since
those are the two most likely levers for closing the gap with the base papers'
reported numbers.

---

## 10. Summary Checklist

- [ ] Replace absolute `rcvTime` with bounded relative `msg_interval`; retrain scaler/model (Section 1)
- [ ] Regenerate/audit `feature_stats.json` and `attack_feature_stats.json` post-feature-change (Section 2)
- [ ] Locate and audit `BenignGenerator`; enforce persistent, kinematically consistent per-vehicle state (Section 3)
- [ ] Implement all 19 attack modes with stateful, distinguishing behavioural logic in `generator.py`/`attacker.py`/`attack_types.py` (Section 4)
- [ ] Confirm/tune attacker campaign stealth parameters; verify FL-poisoning loop against a long-running server (Section 5)
- [ ] Remove debug logging spam in `client.py`; add Krum/FedProx unit tests (Section 6.1)
- [ ] Fix continual-training pipeline to apply `feature_scaler` before windowing (Section 6.2)
- [ ] Resolve blacklist-vs-continual-learning conflict causing attack-buffer stall (Section 6.3)
- [ ] Redesign FL server/client for indefinite operation + checkpointing; decouple from fixed `NUM_ROUNDS`/`MIN_FIT_CLIENTS=10` (Section 6.4)
- [ ] Consolidate constants into non-overlapping `common/` modules; add drift-prevention test (Section 7)
- [ ] Implement real ECC/AES-256-GCM and Falcon/Kyber/XChaCha20-Poly1305 in `crypto_switch.py`; randomize revert timeout (Section 8)
- [ ] Build benchmarking harness against all three base papers' reported metrics (Section 9)
