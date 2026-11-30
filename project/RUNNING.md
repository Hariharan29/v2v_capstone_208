# Running this project

Everything needed to install, run, watch and stop the V2V-FL-CryptoAgility
fleet. Four artifacts do the work:

| | |
|---|---|
| `requirements.txt` | one install for running, testing and benchmarking |
| `doctor.sh` | can this machine run it, and does it still pass |
| `run.sh` | build, start the fleet, keep it running |
| `stop.sh` | **the finaliser** — capture, analyse, save, tear down |

Run every command from the `project/` directory. All four refuse to run
anywhere else — from the wrong directory they would create paths in arbitrary
places.

---

## 1. Install

```bash
cd project
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` **includes** the five per-service files with `-r` rather
than copying them:

```
vehicle/  attacker/  fl_server/  benchmark/  veremi_nextgen/
```

Restating a pin here would create a second declaration of `pqcrypto==0.3.4`,
and `tests/test_phase47_host_env.py` reads `benchmark/requirements.txt`
specifically as the host authority. Inclusion keeps one definition per pin, so
the host cannot silently drift away from what the containers run.

It adds three things no per-service file declared, each imported by real code
in this repo: **PyYAML** (three test files parse `docker-compose.yml` as data),
**pypdf** (checks transcribed paper values against the source PDFs), **psutil**
(host probing in `build_notebook.py`).

> **Do not install `benchmark/requirements.txt` on its own.** It is host
> *tooling* and deliberately omits torch, lightgbm and flwr as container
> concerns. That is true of the containers and false of the test suite, which
> imports all three on the host.

Python **3.10+** is required.

### One-time, if not already present

```bash
python3 common/generate_network_keys.py     # run.sh does this automatically
```

The dataset (`dataset/flat/`, ~15 GB) and the model artifacts (`model/`) must
be in place. `doctor.sh` tells you if they are not.

---

## 2. `doctor.sh` — check the machine

```bash
bash doctor.sh              # environment, then the whole test suite
bash doctor.sh --quick      # environment only (seconds)
bash doctor.sh --tests      # the suite only
bash doctor.sh --debug      # diagnose a stack that is up or has just failed
```

Exit 0 means everything checked passed.

### Why it exists

`preflight.py` checks Docker, model artifacts, keys, dataset and headroom, and
uses **only the standard library** so it works on a bare machine. That design
has one hole: it cannot check whether the project's Python dependencies are
installed, because checking would require them.

The hole was not theoretical. A run machine had every container dependency and
the documented host file installed, and the test suite died before its first
check on `import yaml`.

### What each mode checks

**`--quick`** — Python version and virtualenv; **the dependency list, derived**
rather than listed; the pqcrypto pin against the container pin; Docker and
Compose v2; `.env`; ports 8099 / 6379 / 8080; then `preflight.py`.

The dependency check reads every top-level import in the repo, subtracts
`sys.stdlib_module_names` and this repo's own modules and package directories,
and tries to import what remains. It cannot go stale the way a hand-written
list does. A missing module is reported **with the files that import it**:

```
  MISSING, and each one stops a real command:
    flwr    imported by attacker/fl_poisoning.py, fl_server/server.py (+5 more)

  fix:  pip install -r requirements.txt
```

**`--tests`** — all 50 test files, per-file pass counts, and the first few
failure lines of any file that fails. `test_phase10_feature_parity` replays
77,906 messages, so allow a few minutes.

**`--debug`** — for a stack that is up or has just died: container states,
anything that exited non-zero, tracebacks with context, the last errors, a
count of each "sign of life" line (server banner, vehicle init, attacker init,
Krum rounds, detections, detector rule), host process status, and the tail of
the dashboard log.

---

## 3. `run.sh` — the run

```bash
bash run.sh <tag> [options]
```

The tag names the run directory and **is never reused** — a captured run is
never overwritten.

```bash
bash run.sh dash_v2                 # runs until you stop it
bash stop.sh                        # capture, analyse, save, tear down
                                    # (safe from another terminal — run.sh
                                    #  sees it and exits within ~2 s)

bash run.sh timed --duration 1800   # runs 30 min, then stops itself
bash run.sh quick --vehicles 8 --attackers 2 --skip-build
```

**The run does not end on its own.** That is deliberate: a fleet meant to be
watched should not stop after a number somebody had to guess in advance.
`bash stop.sh` ends it, and **Ctrl-C in the run.sh window does the same thing**
— an interrupted run is still a saved run.

`stop.sh` can be run from **another terminal**, and `run.sh` notices within a
couple of seconds and exits on its own; no Ctrl-C is needed and nothing is
lost, because `stop.sh` has already written the artifacts. (Until H.149 it did
not notice: it watched a sentinel that `stop.sh` deletes on the way out, and
only looked once a minute, so a stop that finished inside that window was
invisible and `run.sh` had to be killed by hand.)

`--duration S` is the exception: run.sh waits S seconds after the fleet is
ready and then calls `stop.sh` itself. It calls the same script you would,
so a timed run and a hand-stopped run produce identical artifacts by
construction rather than by two code paths agreeing.

### Options

Every flag is **pure passthrough**: it sets one registered variable, and only
when you give it. A flag you do not pass leaves that variable **absent**, so
`.env` and the registry decide. That distinction is not pedantic — setting a
variable to the empty string is *not* a no-op, because
`os.environ.get(NAME, default)` applies its default only when the name is
absent. Shipping one empty passthrough once killed every vehicle at startup
while the whole test suite stayed green.

**Fleet**

| option | default | meaning |
|---|---|---|
| `--vehicles N` | 15 | benign vehicles |
| `--attackers M` | 5 | attacker containers |
| `--duration S` | *none* | stop automatically S seconds after the fleet is up. Omitted, the run continues until `bash stop.sh`. |
| `--krum-f F` | = attackers, min 1 | assumed Byzantine clients |

**What is replayed**

| option | `.env` default | sets |
|---|---|---|
| `--scenario NAME` | `highway_7` | `REPLAY_SCENARIO` |
| `--split NAME` | `Test` | `REPLAY_SPLIT` — anything but `Test` prints a loud warning |
| `--attack-mode M` | `random` | `ATTACK_MODE` |

**Detection**

| option | `.env` default | sets |
|---|---|---|
| `--stage1-threshold T` | empty → artifact **0.9681** | `IDS_STAGE1_THRESHOLD` — see section 3.1 |
| `--gate-min-det N` | 3 | `BLACKLIST_MIN_DETECTIONS` |
| `--gate-window S` | 10 | `BLACKLIST_WINDOW_S` |

**Stage 2 and continual learning**

| option | `.env` default | sets |
|---|---|---|
| `--freeze-stage2` | on | `CONTINUAL_TRAINING_ENABLED=0`. The deployed model is then the shipped artifact and no vehicle's weights ever move. |
| `--no-anchor` | on | `CONTINUAL_ANCHOR_ENABLED=0` — pre-rehearsal behaviour |
| `--anchor-ratio R` | 1.0 | `CONTINUAL_ANCHOR_RATIO` |

**Attack and FL**

| option | `.env` default | sets |
|---|---|---|
| `--poison-strength S` | 1.0 | `FL_POISON_STRENGTH`, magnitude in (0,1] |
| `--coordinate SEED` | unset | `FL_POISON_COORDINATION_SEED` — identical updates, a DoS on the FL channel rather than model corruption |
| `--no-collapse-dupes` | on | `KRUM_COLLAPSE_DUPLICATES=0` |
| `--detector-rule R` | `median_mad` | `FL_ATTACK_RULE`; `mean_sigma` reproduces pre-H.118 runs |
| `--sybil-multi` | off | `SYBIL_MULTI_IDENTITY=1`, reported separately and never aggregated |

**Channel**

| option | `.env` default | sets |
|---|---|---|
| `--packet-loss 0\|1` | 1 | `V2V_PACKET_LOSS` |

**Build and output**

| option | default | meaning |
|---|---|---|
| `--skip-build` | off | reuse the image already built |
| `--cache` | off | build **with** the layer cache |
| `--no-cache` | on | build without it — this is the default, accepted so it can be stated explicitly |
| `--no-dashboard` | off | capture only, no live page |
| `--keep-up` | off | leave the stack running after capture |
| `--out DIR` | `benchmark/results/collected/<tag>` | write the run somewhere else. `stop.sh` reads the location from `.run/run.env`, so the artifacts follow without being told. Refused if the directory already holds files — an empty one you made is fine. |
| `--port P` | 8099 | dashboard port |
| `--bind ADDR` | 0.0.0.0 | dashboard bind address (all interfaces, so it is reachable from another machine; the page is read-only and unauthenticated) |
| `--serve-for S` | 1800 | seconds to hold the dashboard open after the run |

**Anything else**

```bash
-e VAR=VALUE      # repeatable, passed straight to the containers
```

Use this rather than asking for a new flag. `.env` is **the** configuration
surface; a named flag per setting would make `run.sh` a second one, which is
the failure `.env` exists to prevent. The named flags above exist only because
each is an axis a recorded experiment varied *per run* while `.env` stayed put.

**Deliberately not exposed:** `V2V_RANGE_GATE`. It gates on the **claimed**
position, so it suppresses position falsification — never enable it for a
detection-rate measurement. Set it with `-e` if you know why you want it.

### 3.1 The Stage 1 operating point

**This is the single setting most likely to make two runs incomparable.**

`IDS_STAGE1_THRESHOLD` is the probability above which Stage 1 calls a message
malicious. Two values matter:

| value | what it is |
|---|---|
| **0.9681** | the shipped artifact's own calibrated threshold, used when `IDS_STAGE1_THRESHOLD` is empty or unset |
| **0.9950** | what **every sweep in FINDINGS §20 ran at** |

They are different operating points. A verdict count, a false-positive rate or
a blacklist precision is only comparable against another figure taken at the
**same** one — a lower threshold flags more, so it raises both true and false
positives, and comparing across the two measures the threshold rather than the
system.

```bash
bash run.sh my_run --stage1-threshold 0.9950     # comparable to the sweep
bash run.sh my_run                               # artifact's 0.9681
```

The value in force and where it came from are printed in the run header, in
`RUN_INFO.txt`, and in the dashboard header — read it there rather than
assuming. The artifact itself is **never written**; the threshold is applied at
inference, so changing it needs no rebuild.

`--threshold` is still accepted as a spelling of `--stage1-threshold`, but the
longer name is preferred: this system has three thresholds — Stage 1's, the
H.47 blacklist gate's, and the FL attack detector's — and "threshold" alone
does not say which.

### What it does, in order

1. **preflight** — Docker, model artifacts, keys, dataset, headroom
2. **network keys** — provisioned once if absent
3. **build** — `--no-cache` by default
4. **up** — N benign + M attackers, FL sizing derived from the fleet
5. **readiness gate** — waits for the server banner and *N* vehicle-init lines
6. **follower** — container logs appended to one growing file, with `-t`
7. **dashboard** — tailing that file, BSM subscriber attached
8. **run** — indefinitely, printing verdict and round counts each minute

Capture, analysis and teardown are **not** in that list. They belong to
`stop.sh`, because if `stop.sh` is what ends a run then it has to be what saves
it — otherwise stopping the documented way would throw the artifacts away.

### Why `--no-cache` is the default

A cached build silently ships the previous image when only a COPYed file
changed, and a run against a stale image is indistinguishable from a fresh one
until its numbers disagree with the code. Use `--cache` when you know nothing
changed, `--skip-build` when you are re-running against the same image.

### Why the readiness gate exists

Container boot has been measured at **41–80 s**. Counting that as run time
makes a short run shorter than it claims, so the clock does not start until the
fleet is really up. If it does not come up within 180 s the script captures
whatever exists, tears down, and names the usual causes.

### What it refuses, before creating anything

- a non-integer count
- **zero benign vehicles** — with no IDS nothing detects anything, so the run
  would measure the harness
- **a fleet below Krum's floor** of `KRUM_F + 3`, where no round ever starts

It also **warns without refusing** when `KRUM_F >= (n-2)/2`. Rounds still run
there, but Krum's guarantee is void and the logs must not be read as Byzantine
robustness.

### Output

```
benchmark/results/collected/<tag>/
    RUN_INFO.txt         what was asked for
    <tag>.log            the capture, -t nanosecond timestamps
    ANALYSIS.txt         analyse_sweep, human readable
    analysis.json        the same numbers, machine readable
    container_env.txt    what the containers ACTUALLY received
    compose.config.yml   what compose THOUGHT it was passing
    preflight.txt  build.log  up.log  down.log
```

`container_env.txt` and `compose.config.yml` are both kept on purpose: they
disagreed for a whole run once, and only the first is the truth.

Send a run back with:

```bash
tar czf <tag>.tar.gz -C benchmark/results/collected <tag>
```

### `run.sh` is not a validation script

It runs the system and reports what happened. It has no pass/fail criterion.
For a claim that depends on the answer, use the validation runners below.

---

## 4. `stop.sh` — stop everything

```bash
bash stop.sh                 # capture, analyse, save, then tear down
bash stop.sh --keep-up       # finalise but leave the containers running
bash stop.sh --abort         # stop WITHOUT capturing (discard the run)
bash stop.sh --keep-volumes  # leave redis state behind for inspection
bash stop.sh --status        # report what is running, change nothing
```

**Teardown drops volumes by default** (`docker compose down -v`), matching
every other teardown in this project. Once a run is captured its redis state
has no further use, and the Stage 2 checkpoint dies with the container either
way because `MODEL_DIR` is not a volume. `stop.sh` then re-checks that the
containers really went — `docker compose down` can report success while one
lingers, and nothing being left running is the entire point of the script.

Safe to run twice, and safe when nothing is up.

### What it produces

```
benchmark/results/collected/<tag>/
    <tag>.log            the capture, -t nanosecond timestamps
    ANALYSIS.txt         analyse_sweep, human readable
    analysis.json        the same numbers, machine readable
    container_env.txt    what the containers ACTUALLY received
    compose.config.yml   what compose THOUGHT it was passing
    RUN_INFO.txt         what was asked for (written by run.sh)
```

### Two orderings that are load-bearing

**Capture happens before teardown.** `docker compose logs` reads from the
containers; once they are gone, so is the evidence. That is also why `--abort`
is a separate explicit flag rather than something a hurried operator does by
accident.

**A capture is never written over in place.** It lands as a `.part` file and is
promoted only if it has content and is not smaller than whatever is already
there. This is not caution for its own sake: a `stop.sh` interrupted between
capturing and marking the run finalised, then retried after the stack was down,
captured nothing and replaced a good log with an empty one. The log is the one
artifact nothing else can reconstruct.

### Why `docker compose down` is not enough

`run.sh` starts **three** things and Compose knows about one:

| | |
|---|---|
| the compose stack | `docker compose down` |
| the log follower | a background loop that **re-attaches by design** |
| the dashboard | a host Python process holding a TCP port |

…and none of that captures or analyses anything, which is the larger half of
what ending a run means.

Stopping only the stack leaves the follower spinning against a stack that no
longer exists, and the dashboard holding port 8099 — so the next run fails with
"address already in use", a failure that reads like a code fault and is a
leftover process.

Order matters: the follower is stopped **first**, or its re-attach loop treats
the teardown as a transient disconnect. The dashboard gets TERM and five
seconds before KILL, because a `-9` can leave the socket in TIME_WAIT.

A dashboard started by hand, or one whose pidfile was lost, is reported with
the exact command to stop it rather than killed by a broad pattern match.

---

## 5. The dashboard

`run.sh` starts it automatically. To run it by hand against a log:

```bash
python benchmark/live/serve.py --live benchmark/results/live/<tag>.live.log \
  --bind 0.0.0.0 --port 8099 --subscribe --redis-host 127.0.0.1
```

| flag | meaning |
|---|---|
| `--live PATH` | follow a growing log |
| `--log PATH` | replay a **complete** log at `--speed` |
| `--speed N` | replay rate multiplier; `0` releases everything at once |
| `--bind` / `--port` | default `127.0.0.1` / `8099` |
| `--subscribe` / `--no-subscribe` | tap `bsm:broadcast` for live map positions |
| `--redis-host` / `--redis-port` | broker for the position tap |
| `--interval` / `--poll` | floor between `analyse()` calls; engine poll interval |
| `--exit-when-done` | exit once a replay is parsed, instead of holding the final state |
| `--once` | tick until exhausted, print the state as JSON, exit — no server |

### Browsing it

**Open `http://127.0.0.1:8099`.** `0.0.0.0` is a bind address, not a URL — a
browser will refuse it. `--bind 0.0.0.0` only makes the page reachable from
another machine (or from Windows across WSL).

### The seven tabs

| tab | what it carries |
|---|---|
| **Overview** | verdicts, TP/FP, precision, blacklists, crypto escalations, Krum rounds, replay discards; verdicts over time; named subtypes; messages per vehicle; the two verdict tiers |
| **Detection** | detection rate by class; exact vs family naming; receive-path cost by stage; the per-class table with its denominator |
| **Federated learning** | round outcomes (valid / tied / degenerate / vacuous, never rolled into one); aggregation and detector state; local training including anchor windows and classes per batch |
| **Cryptography** | escalations and reverts, cycle symmetry, which vehicles are secure right now, wire cost per message |
| **Fleet & map** | live positions per scenario at EQUAL SCALE with a metric scale bar and a north arrow, per-vehicle health, throughput and busy fraction. The map takes the full width and sizes its own height from the world it is drawing; the panels below it are reached by scrolling |
| **Attacker** | attackers, campaigns, classes replayed, poisoned rounds, poison strength; what each attacker is replaying now, or **idle** with the class it just finished, during the 15-45 s gap between campaigns; poisoning magnitude |
| **Consequences** | verdicts against gated consequences, the H.47 gate's pre-blacklist state, Sybil reported separately, blacklist events |

## Auditing the project

```bash
python benchmark/signoff_audit.py            # all seven passes
python benchmark/signoff_audit.py --pass 4   # one of them
```

Seven passes, written for the 2026-08-21 sign-off and kept because four of the
five defects they found are the kind that return the moment a document is
edited: a generated artefact left stale, a duplicated section number, a
next-steps list of finished work, and a suite total that was assembled rather
than measured.

| pass | what it checks |
|---|---|
| 1 | every cited run still exists; every artefact ships; nothing generated is older than what generates it |
| 2 | every headline recomputed **from the shipped artifact**, not from the transcription modules, and traced into every document |
| 3 | frozen contracts, no stubs, no TensorFlow, real crypto, no gateway, no baked tunable, no leaked developer path |
| 4 | no retired figure standing unmarked; no hardware cell tagged `[M]`; every registered limitation reaching the report |
| 5 | `TABLES.md` and `REPORT.md` rebuild byte-identical; figures rebuild; the harness runs; the crypto record names its host |
| 6 | no duplicated section number, no dead link, no stale next-steps list, every script documented |
| 7 | the operator surface: scripts refuse cleanly, `.env` is the one edit point, compose is passthrough, the safe defaults hold |

**Read a failure as a question, not a verdict.** In the pass that produced
these, eight of the twelve initial failures were the CHECK being wrong rather
than the project — a `.joblib` glob for an artefact that ships as `.npz`, a
substring test that matched the comment forbidding the thing it looked for, a
heading regex that truncated `31.11a` to `31.11` and invented duplicates. Check
the check first.

### Reading it correctly

- **Every number comes from `analyse_sweep.analyse()`.** The page selects and
  formats; it computes nothing. That is why it cannot become a second source of
  truth.
- **A class marked `. in flight` on the Detection tab is not a result yet.**
  Its detection rate is shown as `>= x%` because detections are still
  accumulating against a denominator fixed when the campaign started; naming is
  a ratio of two growing counts and is not bounded either way. The REPORTED
  metric, and every figure in the paper, counts completed campaigns only. The
  live view exists so the tab is not blank for the first two minutes of a run,
  which is what it used to be.
- **On the map, north is not always up.** Where the scenario is much longer
  than it is wide, the frame is rotated 90 degrees clockwise so an equal-scale
  drawing fills the panel instead of leaving 85% of it empty. The north arrow
  and the caption both say which way it is turned. The scale bar is there
  because the underlay carries no distance markings of its own.
- **The grey backdrop is the road**, sampled from the scenario's baseline
  capture — the recorded benign positions, which trace the road because that is
  where the simulated vehicles drove. It is static geometry clipped to the
  frame, not live telemetry, and no attack rows are in it: those carry
  falsified positions, so a backdrop drawn from them would be partly fiction.
  It is built once per scenario on a background thread and cached, and the
  caption says so when it is still building or genuinely unavailable.
- **The map's trajectories are real but not simultaneous.** Each container
  replays a different recorded sender from the start of its own trace, so the
  fleet was never together on that road in the recording.
- **Detection rate is `detected / (sent x receivers)`.** Every vehicle
  classifies every broadcast independently, so one sent message is as many
  chances to detect as there are receivers — **detected can exceed sent**, and
  the multiplied denominator is shown in its own column.
- **Runtime recall is not derivable** and appears nowhere. A vehicle logs the
  verdicts it issues; it has no denominator of attacker messages it received
  and failed to flag.
- **A class marked `[stage1-only]`** is outside Stage 2's 14-way output space,
  so its ~0% exact naming is structural, not a failure.
- **Sybil is never summed into any aggregate.** The single-identity replay and
  the multi-identity attacker are different experiments.
- **The header says which run segment** the panels describe. A script that
  brings the stack up twice writes both into one log.
- **`FINISHED` is not `STALE`.** A feed that ended is not a feed that failed.

---

## 6. Validation runners

These carry **pre-registered criteria** and pass/fail gates. Use them when a
claim depends on the answer.

```bash
bash benchmark/run_detector_validation.sh <tag>      # ~15 min + build
bash benchmark/run_anchor_validation.sh <tag>        # ~2 h + build
bash benchmark/run_with_dashboard.sh <tag>           # either, with the live page
bash benchmark/run_with_dashboard.sh <tag> --anchor
```

**The detector runner is a single cell** (20 clients / 5 attackers, 15 min).
A second cell at 20 benign / 0 attackers was removed: it was inconclusive all
three times it ran, for a structural reason — with no attackers there is no
attack traffic, so no confident Stage 2 verdict, so nothing enters a replay
buffer, so every client abstains and Krum never scores. H.120's simulated
honest-fleet figures therefore stand permanently.

The anchor runner **requires a mix of 8+ attack classes** and refuses fewer: a
4-class mix cannot distinguish a healthy classifier from one collapsed onto
exactly those four.

---

## 7. Configuration

**`.env` is the one file to edit.** 78 settings, generated from
`common/runtime_config.py`, which registers 89 and documents the 11 that must
**not** be set in `.env`. Compose is passthrough-only; no Dockerfile bakes a
tunable.

Two settings worth knowing before reading any result:

- **`IDS_STAGE1_THRESHOLD`** — the operating point. See **section 3.1**; it is
  the setting most likely to make two runs incomparable.
- **`CONTINUAL_TRAINING_ENABLED`** — default 1. With it on, the rehearsal
  anchor (`CONTINUAL_ANCHOR_*`) is what keeps Stage 2's output space from
  collapsing onto ~4–5 effective labels. `--freeze-stage2` turns training off
  entirely, which makes the deployed Stage 2 the shipped artifact — the only
  configuration in which a live naming figure can be compared directly with the
  offline confusion matrix.

Anything in the registry can be set for one run with `-e VAR=VALUE` without
editing `.env`, which keeps a one-off experiment from persisting silently into
the next twenty runs.

---

## 8. Quick reference

```bash
# first time on a new machine
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
bash doctor.sh

# a run that stays up until you end it
bash run.sh my_run
#   browse http://127.0.0.1:8099
bash stop.sh                       # in another shell: saves, then stops

# or bounded, stopping itself
bash run.sh my_run --duration 900

# comparable to the FINDINGS 20 sweep
bash run.sh sweeplike --stage1-threshold 0.9950

# the frozen control: deployed Stage 2 IS the shipped artifact
bash run.sh frozen --freeze-stage2

# anything else in the registry, for one run only
bash run.sh custom -e V2V_PACKET_LOSS=0 -e LOCAL_EPOCHS=1

# something is wrong
bash doctor.sh --debug
bash stop.sh --status

# stop
bash stop.sh
```
