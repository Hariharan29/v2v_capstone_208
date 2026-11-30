# SETUP — running this project on a fresh machine

Everything needed to build and run the V2V federated-IDS system in Docker.
Follow the sections in order. **Section 2 is the long one** — the replay
dataset is not (and cannot be) included in the repository.

At any point, run this to see exactly what is still missing:

```bash
python3 project/preflight.py
```

It uses only the Python standard library, so it works before you install
anything, and it tells you what to fix rather than just failing.

> **`project/RUNNING.md` is the operating manual** — `requirements.txt`,
> `doctor.sh`, `run.sh`, `stop.sh`, every option, and the dashboard. This file
> covers what `project/RUNNING.md` assumes is already done: what ships in the repository, and
> acquiring the replay dataset, which is the one thing not included.

---

## What you need

| | |
|---|---|
| Docker | Desktop (Windows/macOS) or engine + **compose v2** plugin (Linux) |
| Python | **3.10+** on the host. `preflight.py` needs only the standard library, but the test suite and the dashboard need `pip install -r requirements.txt` |
| Disk | ~20 GB free (images ~6–8 GB, dataset 0.1–15 GB depending on choice) |
| RAM | 16 GB comfortably runs 10 vehicles. Less → scale down, see section 4 |

---

## 1. What is included in the repository

- All source (`vehicle/`, `attacker/`, `fl_server/`, `common/`)
- **Trained IDS artifacts** in `model/` (~82 MB) — Stage 1 LightGBM booster,
  Stage 2 TCN, scalers, class list, calibrated threshold
- Dockerfiles + `docker-compose.yml`

Network key files are deliberately not tracked because they include shared
private keys. `run.sh` generates local keypairs before building the containers;
you can also provision them manually with
`python3 common/generate_network_keys.py`. You do **not** need to retrain the
IDS.

---

## 2. Get the replay dataset — the one thing missing

Both benign vehicles and the attacker replay **real recorded VeReMi NextGen
traffic**; nothing is synthesised. The flattened dataset is ~15 GB for all
four scenarios, which is why it is not in the repository.

An automated pipeline downloads → extracts → flattens it for you.

```bash
cd project
cd veremi_nextgen
pip install -r requirements.txt          # requests, pandas, pyarrow
```

**Start with the smallest scenario** (~112 MB of parquet, a few minutes):

```bash
python3 run_pipeline.py --scenarios highway_2 --out ../dataset/flat
```

That alone is enough for a complete working demo. The code discovers whatever
scenarios are on disk, so one is fine — the fleet simply spreads across fewer.

**For the full dataset** (all four scenarios, ~15 GB out, needs ~50 GB free
while it works — it cleans up each scenario's intermediates before the next):

```bash
python3 run_pipeline.py --out ../dataset/flat
```

When finished you should have:

```
project/dataset/flat/highway_2/{Train,Validation,Test}/*.parquet
                     highway_7/... urban_2/... urban_7/...
```

> Only the **Test** split is used at runtime — that is deliberate. It is a
> geographically distinct area the IDS never trained on, so live detection
> numbers are honest. Never set `REPLAY_SPLIT=Train`.

---

## 3. Build

```bash
cd ..                        # back to project/
pip install -r requirements.txt
bash doctor.sh --quick       # should say HEALTHY
```

`run.sh` builds for you, so there is no separate build step. To build alone —
to get the download out of the way before a run, say — `docker compose build`
still works.

First build takes a while — PyTorch is a large download. Later builds are
cached, which is why `run.sh` defaults to `--no-cache`: a cached build ships
the previous image when only a COPYed file changed.

`doctor.sh` supersedes running `preflight.py` alone. Preflight uses only the
standard library, so it cannot check whether the project's Python dependencies
are installed — and that gap is what put a fresh machine into a
`ModuleNotFoundError` on its first test run. **See `project/RUNNING.md` section 2.**

> `dataset/` is excluded from the Docker build context via `.dockerignore`.
> It reaches the containers as a read-only bind mount at runtime, never baked
> into an image. Do not remove that line — without it every build would try
> to upload 15 GB.

---

## 4. Run

**Use `run.sh` to start and `stop.sh` to finish. See `project/RUNNING.md` section 3
for every option.**

```bash
bash run.sh my_run --vehicles 15 --attackers 5
#   ... the fleet runs; browse http://127.0.0.1:8099 ...
bash stop.sh
```

`run.sh` runs preflight, provisions keys, builds, brings the fleet up, waits
until it is genuinely up, starts the live dashboard — **and then keeps
running**. It does not stop on its own.

`stop.sh` is the finaliser: it captures the container logs with `-t`, analyses
them, writes the artifacts and tears the fleet down. Ending a run and saving a
run are therefore the same action and cannot come apart. **Ctrl-C in the
`run.sh` window does the same thing**, so an interrupted run is still a saved
run.

If you want a bounded run, `--duration S` makes `run.sh` call `stop.sh` for you
after S seconds:

```bash
bash run.sh timed --duration 1800     # 30 minutes, then stops itself
```

On a machine with less than ~16 GB RAM, scale down:

```bash
bash run.sh small --vehicles 4 --attackers 1
```

Krum's client floor is **`KRUM_F + 3`** — below it no round starts at all, and
`run.sh` refuses the configuration rather than letting the run produce nothing.
Its Byzantine guarantee separately needs `f < (n-2)/2`; above that rounds still
run but measure geometry, not robustness, and `run.sh` warns.

> **Do not set `MIN_FIT_CLIENTS` / `MIN_AVAIL_CLIENTS` in
> `docker-compose.yml`.** They are unset there deliberately (H.20/H.23) so
> `server.py` derives them as `KRUM_F+3`; `run.sh` sets them from the fleet it
> is starting. `.env` is the one file an operator edits (H.75.6).

Raw compose still works for a quick look:

```bash
docker compose up --scale vehicle=10
docker compose logs -f fl_server
docker compose down -v --remove-orphans
```

That path has no readiness gate, no capture and no analysis: it is for looking
at the system, not for producing a result. Anything you want to keep should go
through `run.sh` and `stop.sh`.

Finish the run:

```bash
bash stop.sh              # capture, analyse, save, then tear down
bash stop.sh --abort      # discard this run WITHOUT capturing
bash stop.sh --keep-volumes  # keep redis state for inspection
```

Artifacts land in `benchmark/results/collected/<tag>/`: the capture, the
analysis in both readable and machine forms, what the containers actually
received, and what compose thought it was passing.

> `docker compose down` alone is **not** enough after `run.sh`: it leaves the
> dashboard holding port 8099 and the log follower re-attaching to a stack that
> no longer exists. The next run then fails to bind, which reads like a code
> fault and is a leftover process. `project/RUNNING.md` section 4 has the detail.

---

## 5. What you should see

**Vehicles** — load the cascade, then replay real traffic:

```
[IDS] Loading Stage 1 (LightGBM) from /app/model/stage1_gbt_....txt
[IDS] Stage 1 calibrated threshold: 0.9635
[IDS] Loaded Stage 2 (TCN) ... device=cpu
[ReplayGenerator:vehicle_03] replaying urban_7/Test/urban_7 sender='veh_...'
```

**Per-message verdicts** — exact subtype *and* behavioural family:

```
[IDS] sender=attacker_01 class='constantSpeedOffset' stage1_prob=0.9972
      stage2_conf=0.4131 family='SpeedFalsification' family_conf=0.9402
```

A low `stage2_conf` beside a high `family_conf` is normal and informative: the
model is sure it is speed falsification and unsure which subtype. Family naming
measures 92.7% against 79.8% exact on the same verdicts (FINDINGS §3.4).

**Detection → crypto escalation** (the crypto-agility result):

```
[vehicle_05] ⚠ CONFIRMED MALICIOUS (confident): sender='attacker_01' class='dosAttack' — blacklisting
[Controller:vehicle_05] Crypto mode: normal → secure
```
…then ~20–40 s later, `Published mode:normal (timeout revert)`.

**FL server** — Krum rejecting the attacker (the Byzantine-robustness result):

```
[Strategy] Round 3: received updates from 11 clients
[Krum] Round 3: SELECTED client_7 (id=..., samples=...)
[Krum] Round 3: Scores: client_0=... | *client_7=... | client_10=<much higher>
```
The attacker should consistently score worst and never be selected.

**Attacker**:

```
[AttackerReplay:attacker_01] replaying REAL 'dosAttack' traffic from ...
[FLPoison:1] Round 3 — POISONING: generating 300 label-flipped synthetic windows
```

---

## Troubleshooting

**`FileNotFoundError: Replay dataset not found`** — section 2 not completed,
or `dataset/flat` is in the wrong place. `preflight.py` will confirm.

**`No artifact matching 'stage1_gbt_*.txt'`** — `project/model/` is empty or the
checkout is missing it. See `project/ids_gbt_tcn/artifacts/README.md`.

**Vehicles get OOM-killed** — lower the replica count, or raise the `memory:`
limit under the `vehicle` service. Measured usage is ~354 MB for the models
plus ~130 MB while loading replay data; the 2 G limit has headroom, but ten
of them at once needs real RAM.

**FL rounds never start** — the server waits for `MIN_FIT_CLIENTS` (default
10). Either scale to 10 vehicles or lower that value; see section 4.

**Build uploads gigabytes** — `.dockerignore` is missing or `dataset/` was
moved inside a copied directory.

---

## Known limitations

**See `FINDINGS.md` for the full, explained findings register.** Summary:

- `timeDelayAttack` and `positionMirroring` are essentially undetected
  end-to-end (Stage 1 recall failures). Combined macro-F1 is 0.769 against
  weighted-F1 0.946 — quote both.
- `trafficCongestionSybil` is flagged malicious but reported as subtype
  `"unknown"` at runtime: naming it needs receiver-neighbourhood features the
  online engine deliberately does not compute.
- **Exact subtype naming is ~80%; family naming is ~93%** on the same verdicts.
  `suddenConstantSpeed` in particular is named correctly 0% of the time while
  landing in the right family 90% of the time — so read the `family=` field,
  not just `class=`. Logs captured before H.38 have no family field, and the
  analyser reports those as `-`, not 0%.
- **Docker-validated** across six multi-container runs, including
  **Krum never selecting the poisoned update (0/90)**.
- **Benign vehicles get flagged occasionally** (L10 — now characterised and
  closed, FINDINGS §6). **1.7% of verdicts / 0.8-3.1 per minute** at threshold
  0.995 on a 6-vehicle fleet. Attributed to the sender's own kinematic and
  physics-consistency features, NOT to the replay harness's sender/receiver
  pairing (0.1% of the effect) — the rate matches the model's offline
  behaviour (0.76% vs 0.64% of benign traffic), so it is the detector's
  intrinsic error rate. Expect to see benign vehicles occasionally
  blacklisted — known, attributed, not a new bug.
- **Changing the threshold needs a rebuild.** `model/` is COPYed into the
  image, not mounted, so editing `model/stage1_metrics_*.json` does nothing
  until `docker compose build`.
- **There is no `FEATURE_SET` to set (H.39).** The runtime is frozen at the
  27-feature V1 contract (25 numeric + 2 categorical); the variable is
  ignored wherever you put it. If you
  have an older compose file carrying `FEATURE_SET: "v1"` on vehicle/attacker/
  fl_server, those lines are now inert and can be deleted. A different feature
  set means retraining, new `model/` artifacts and a rebuild — the vehicle and
  the FL server both refuse to start if `model/` disagrees with the code.
- **Use 4 vehicles for CPU-constrained runs.** At 10 the emulation hits an
  artificial throughput wall (1,222 replay rejections vs 0 at 4 vehicles) —
  see FINDINGS.md §7.2.

## Benchmarks (Phase 9)

```bash
python3 benchmark/benchmark_ids.py      # vs. papers 1 and 2
python3 benchmark/benchmark_crypto.py   # vs. paper 3 — real PQC timings
```

Both run without Docker or the dataset. See `benchmark/README.md`. If you do
have Docker and the dataset, `bash benchmark/run_penetration_sweep.sh` drives
the fleet sweeps (start with `DURATION=180`).
