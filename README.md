# V2V-FL-CryptoAgility

A decentralised misbehaviour-detection system for vehicle-to-vehicle networks:
a two-stage IDS, federated learning with a real adversary, and post-quantum
crypto-agility — all running as Docker containers over Redis pub/sub.

> **This README was rewritten on 2026-08-15.** The previous version described
> Phase 2 (Keras artifacts, a stubbed `crypto_switch.py`, "fl_server not yet
> created", four synthetic attack modes) and had been wrong for months. If
> anything below disagrees with the code, **the code wins** — start from
> `project/CLAUDE.md`.

## Where to read first

| document | what it is |
|---|---|
| **`project/FINDINGS.md`** | **every result, measurement, limitation and correction**, organised by topic. Read this before quoting any number. |
| `project/CLAUDE.md` | the anchor: architecture, frozen contracts, standing rules |
| `project/BUILD_PLAN.md` | the chronological record (Parts A–H.91) behind FINDINGS |
| `project/benchmark/METRICS_FOR_PAPER.md` | our figures, provenance-tagged, for the write-up |
| `project/benchmark/RELATED_WORK_FOR_PAPER.md` | the six reference papers: what is comparable, what is not |
| `project/RUNNING.md` | the operating manual: requirements, run.sh, stop.sh, doctor.sh, dashboard |
| `SETUP.md` | a fresh machine: repository contents and getting the dataset |

## What it does

**Detection.** A two-stage cascade on VeReMi NextGen (2026): a LightGBM binary
gate, then a PyTorch TCN naming the attack subtype among 14, plus a
non-windowed classifier for `trafficCongestionSybil`. 16 labels total.

**Federated learning.** Flower with Krum + FedProx. Stage 2 only is federated;
Stage 1 is centrally trained and frozen. Attacker containers really do poison,
and the results characterise what that does.

**Crypto-agility.** Real ECDSA/ECDH/AES-256-GCM and FALCON/ML-KEM/
XChaCha20-Poly1305, hybrid key agreement, per-epoch rotation. Each vehicle
escalates its own mode on detection and times out back — **no central manager**.

## Architecture
<img width="1376" height="768" alt="208_1" src="https://github.com/user-attachments/assets/c6c37f6c-5235-4238-bf7a-88ff98dac1ee" />


## Headline results

All measured, all with their caveats stated at the point of use.

- **Detection vs CaTch** (the dataset authors' own MDS, same split, same 15
  attacks): better on **14 of 15**, mean F1 **0.389 → 0.765**. Their metric is
  binary per-attack detection; ours must also *name* the attack, so the
  comparison is conservative.
- **Fleet scale**: 156,763 verdicts across six penetration × fleet-size cells,
  **52 false positives**, precision 0.9990–1.0000, zero replay discards.
- **Byzantine robustness**: **0 poisoners selected in 3,516 rounds** spanning
  attack magnitudes 1.0 → 0.01.
- **Majority Byzantine** (9 attackers, 1 benign): 186/186 rounds valid, the
  honest client selected every time — *by geometry, not by Krum's guarantee,
  which is void at that f.*
- **Coordinated poisoning**: defeats Krum's scoring 189-to-0, and is converted
  into refusal by two independent gates. **A denial-of-service against the FL
  channel, not model corruption.**
- **Multi-identity Sybil**: detection works (99.7% stage1-only); the
  consequence layer does not fire at all. A measured limitation with a named
  remedy.

**Never quote any of these without the rule attached** — `FINDINGS.md` states
each one, and `benchmark_ids.py` prints them alongside the numbers.

## Layout

```
project/
├── common/          frozen shared contracts — constants, taxonomy, schema,
│                    the TCN architecture, the streaming feature engine,
│                    replay source, FL crypto, the config registry
├── vehicle/         the benign container: generation, receive path, IDS
│                    cascade, crypto switch, network controller, FL client
├── attacker/        the malicious container: real recorded attack replay,
│                    FL poisoning (magnitude- and coordination-controlled)
├── fl_server/       Flower server, Krum, FedProx, aggregation metrics
├── ids_gbt_tcn/     training-side modules (assembled into the notebook)
├── benchmark/       comparisons, log analysis, figures, dashboard
├── tests/           50 files, 1,949 checks, 0 failures
├── model/           shipped artifacts (COPYed into the image, never mounted)
└── dataset/flat/    the VeReMi NextGen replay source (~15 GB, not in the repo)
```

## Running it

Full instructions are in **`project/RUNNING.md`**; `SETUP.md` covers a fresh
machine and getting the dataset. The short version, once the dataset is in
place:

```bash
cd project
pip install -r requirements.txt
bash doctor.sh                    # can this machine run it, and does it pass?

bash run.sh my_run --vehicles 8 --attackers 2
#   the fleet keeps running; browse http://127.0.0.1:8099
bash stop.sh                      # capture, analyse, save, tear down
```

`run.sh` builds, brings the fleet up, **waits until it is actually up**, starts
the live dashboard, and then keeps running — it has no default duration.
`stop.sh` is the finaliser: it captures with `-t`, analyses, saves the artifacts
and tears down, so ending a run and saving one are the same action. `--duration
S` makes run.sh call stop.sh itself after S seconds, and Ctrl-C does the same.

Doing those steps by hand is how a `sleep 600` ends up counting 41-80 s of
container boot as run time.

Still useful on their own:

```bash
python3 preflight_reproduce.py                       # would a run be COMPARABLE to the record?
python3 benchmark/analyse_sweep.py --log <run>.log   # re-analyse a capture
python3 benchmark/dashboard.py --log <run>.log -o reports/run.html   # static report
```

**One file configures everything.** `project/.env` is the only place an
operator edits a value; `docker-compose.yml` is passthrough-only and no
Dockerfile bakes a tunable. All 90 settings are declared once in
`common/runtime_config.py`, and a test asserts the registry, compose and the
Python call site agree — this project has recorded twelve instances of "the
setting exists in two places and the wrong one silently wins".

## Two things that will bite you if unread

**The dataset split.** `REPLAY_SPLIT` defaults to `Test`, the split the IDS was
not trained on. Never set it to `Train` — that would demo detection on
memorised data.

**The Stage 1 operating point.** `IDS_STAGE1_THRESHOLD` is the operating point
and is *not* the artifact's calibrated threshold (0.9681). Every recorded
result ran at **0.9950**. Leave it empty and your run is not comparable to
anything in FINDINGS; `preflight_reproduce.py` warns about exactly this.
