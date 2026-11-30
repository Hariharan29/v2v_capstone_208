# DASHBOARD_SPEC.md — the live view

Implementation-ready specification for the live dashboard (FINDINGS §14
"option C part B"). Decisions were taken in BUILD_PLAN **H.105**; this document
is the build contract. Nothing here is optional unless it says so.

Read first: **H.105** (why each option was chosen), **FINDINGS §30** (the
timestamp precision limit), **FINDINGS §22.3 / H.80** (the existing post-hoc
dashboard this extends).

---

## 0. Scope

**In:** a live view of a running fleet on the fleet machine, and the identical
view driven from a saved log on any machine. Six tabs, ECharts, SSE, a rebuilt
map.

**Out, explicitly:**

* No change to any container. `vehicle/`, `attacker/`, `fl_server/` and every
  image are untouched. This is the constraint that protects comparability with
  §20 / §21 / §23.
* No new Redis channel, and nothing published to any existing one.
* No second metric implementation. Every number comes from
  `analyse_sweep.analyse()`.
* The existing `benchmark/dashboard.py` (post-hoc, one static page) is **not
  deleted and not modified**. It remains the artifact generator.

---

## 1. Confirmed decisions

| Axis | Decision |
|---|---|
| Metrics source | tail the container log, parse with `analyse_sweep.analyse()` |
| Position source | read-only subscriber on `bsm:broadcast` |
| Log capture | **additive tee** — a follower writes `<tag>.live.log`; the post-run dump is byte-identical to today |
| Transport | SSE (`text/event-stream`), one endpoint |
| Charts | ECharts, **vendored** into the repo — no CDN |
| Map | rebuilt on live BSM (§8) |
| Replay | first-class; runs anywhere a log exists |
| Tabs | six, none trimmed |
| Keys | the three BSM pairs; the FL keypair **withheld** |
| Timestamps | `-t` capture adopted for future runs only; not retrofitted |

---

## 2. Architecture

Three processes, none of them a container.

```
  docker compose logs -f --no-color ──▶ <tag>.live.log ──▶ [TAIL]  ─┐
                                                                    ├─▶ [STATE] ─▶ [SSE] ─▶ browser
  redis bsm:broadcast ─────────────────────────────────▶ [SUB]  ────┘
```

* **TAIL** — byte-cursor reader over the growing log; calls `analyse()`.
* **SUB** — Redis subscriber; verifies, decrypts, keeps a position table.
* **STATE** — assembles one JSON document; owns the single-source-of-truth rule.
* **SSE** — serves the page and the event stream.

All four live in one Python process. Concurrency: `SUB` and `TAIL` on threads,
`STATE` behind a lock, `SSE` on the main loop.

---

## 3. Component — the additive tee

**File:** `benchmark/run_penetration_sweep.sh`

The single edit, at the `up -d` site (currently line ~352). Start a follower
immediately after the stack comes up, stop it before the post-run dump:

```sh
docker compose $COMPOSE_F logs -f --no-color > "$OUT/${tag}.live.log" 2>&1 &
LIVE_PID=$!

sleep "$DURATION"

kill "$LIVE_PID" 2>/dev/null || true
wait "$LIVE_PID" 2>/dev/null || true

# UNCHANGED — this is the artifact every recorded result derives from.
docker compose $COMPOSE_F logs --no-color > "$OUT/${tag}.log" 2>&1 || true
```

**Requirements**

1. The post-run dump line is **byte-identical to the current one**. A test
   asserts this (§13, check [1]).
2. `<tag>.live.log` is a by-product, never an input to `analyse_sweep.py`'s CLI
   or to any recorded result.
3. The follower must not abort the cell on failure — `|| true` semantics
   throughout.
4. When the `-t` decision lands (FINDINGS §30.5), **both** commands take the
   flag together, never one alone.

For ad-hoc runs outside the sweep, the same follower is available as
`benchmark/live_capture.sh <outfile>`.

---

## 4. Component — the log tail (`benchmark/live/tail.py`)

**Interface**

```python
class LogTail:
    def __init__(self, path: str, poll_s: float = 0.5): ...
    def text(self) -> str:      # everything read so far
    def grew(self) -> bool:     # new bytes since last analyse
```

**Requirements**

1. **Byte cursor**, opened `encoding="utf-8", errors="replace"` — matching how
   every existing consumer reads these logs.
2. **Truncation detection:** if the file's size drops below the cursor, reset
   to 0 and re-read. A restarted follower truncates.
3. **Never assume the tail is ordered.** A followed stream arrives interleaved,
   but a container that restarts re-emits history. `analyse()` calls
   `chronological()` itself — do **not** bypass it, and do **not** pre-sort.
4. **Re-analyse policy:** run `analyse()` on the whole accumulated text when
   `grew()` and at most every `DASH_ANALYSE_INTERVAL_S`. Measured cost is
   ~0.08 s/MB warm, so the interval must be a floor, not a period: if the last
   parse took longer than the interval, start the next immediately after.
5. The parse runs on a worker thread. `STATE` swaps the result in atomically;
   a parse in flight never blocks SSE.

---

## 5. Component — the BSM subscriber (`benchmark/live/bsm_sub.py`)

**Requirements**

1. Subscribe to `BSM_CHANNEL` from `common.redis_channels`. **Never** import
   or call `publish`. Never subscribe to `ALERT_CHANNEL` or `NORMAL_CHANNEL`
   for the purpose of acting — read-only if subscribed at all.
2. Decrypt with `crypto_switch.verify_and_decrypt_with_identity(payload, mode)`,
   taking `mode` from `payload["mode"]` — **the sender's mode is
   authoritative**, per that function's contract.
3. **Drop anything that fails verification**, and count it. A failed verify is
   displayed, never silently discarded (§7 rule 4).
4. **Key subset (2c).** Point the key directory at a subset containing only:

   ```
   ecdh_network_private.pem       ecdh_network_public.pem
   kyber_network_private.bin      kyber_network_public.bin
   kyber1024_network_private.bin  kyber1024_network_public.bin
   ```

   `fl_ecdh_network_*.pem` and `fl_kyber_network_*.bin` are **withheld**. If
   the process ever attempts FL-channel decryption it must fail loudly.
   Implement by symlink/copy into `benchmark/live/keys/` and setting the
   resolution path; do not edit `_network_keys_dir()` in `crypto_switch.py`.
5. **No signing identity.** The verify path never calls
   `_get_identity_keypair()`. Add a guard that asserts no identity was
   generated during the process lifetime — this is what makes "cannot publish"
   structural rather than a promise.
6. **State kept:** per `sender_id` — last position (x, y, z), heading, speed,
   `rcvTime`, wall-clock arrival, message count, current mode, and `sig_pub`.
   Bounded by an LRU of `DASH_MAX_SENDERS` (default 512).
7. **Budget:** measured `verify_and_decrypt` mean 0.1596 ms normal /
   0.1852 ms secure, so fleet 20 at 10 Hz is ~3.2% of one core. If the
   subscriber falls behind, **drop oldest and count the drops** — never queue
   without bound and never slow the parse.

---

## 6. Component — state assembly (`benchmark/live/state.py`)

This module owns the rule that H.80 exists to protect.

**The single-source-of-truth rule, stated operationally:**

1. Every panel value is a field of the most recent `analyse()` result, quoted
   by its exact key path (§9).
2. Between parses, only **pure monotonic line counts** may advance in the UI —
   verdicts seen, detections seen. Nothing derived, nothing averaged, no rate,
   no precision.
3. On every completed parse, those counters are **reset to the analyser's
   values**, not reconciled.
4. Any value advanced under (2) is flagged `interpolated: true` and the page
   renders it visibly as provisional.

**Emitted document** (`/api/state`, and the SSE `state` event):

```json
{
  "mode": "live" | "replay",
  "run": { "scenario": "...", "split": "...", "fleet": 10, "attackers": 2,
           "threshold": "0.9950", "artifact_threshold": "0.9681",
           "poison_strength": "1.0", "elapsed_s": 412, "log_bytes": 11534336 },
  "analysis": { ...verbatim analyse() result... },
  "analysis_age_s": 1.4,
  "interpolated": { "verdicts": 5251, "detections": 5251 },
  "positions": { "vehicle_01": {"x":.., "y":.., "hdg":.., "spd":..,
                                "mode":"normal", "age_s":0.2, "n":4952 } },
  "subscriber": { "verified": 49213, "failed": 0, "dropped": 0, "lru_evicted": 0 },
  "notices": [ "..." ]
}
```

`analysis` is passed through **verbatim**. The server must not reshape,
round, rename or derive from it. All presentation happens in the page.

---

## 7. Component — the server (`benchmark/live/server.py`)

1. Standard library `http.server` on a thread, or Flask if already a
   dependency — **no new heavyweight dependency**.
2. Endpoints:
   * `GET /` — the page.
   * `GET /events` — SSE. Events: `state` (full document), `positions`
     (position table only, higher rate), `notice`.
   * `GET /api/state` — the same document as JSON, for tests and for a client
     that cannot hold an SSE connection.
3. **Rates:** `positions` at `DASH_POSITION_HZ` (default 4). `state` on every
   completed parse. Both coalesce — never queue backlog.
4. **A stale stream must look stale.** If no `state` event has arrived within
   `3 × DASH_ANALYSE_INTERVAL_S`, or no `positions` within 5 s, the page shows
   a persistent **STALE** badge with the age. A dashboard that silently shows
   old numbers as current is worse than one that is down.
5. Bind to `127.0.0.1` by default. Binding elsewhere requires
   `DASH_BIND` to be set explicitly — this process holds fleet decryption keys.

---

## 8. The map (`benchmark/live/map.js` + panel spec)

Replaces the existing static route plot. What was wrong with it is recorded in
H.105.1: it drew a **lap-0 dataset trajectory**, not the run, from **2 log
lines** in a 600 s smoke run.

**Required**

1. One marker per live sender at its **claimed** position, from the subscriber.
2. **Heading arrow** from the message's heading field.
3. **Fading trail** of the last `DASH_TRAIL_S` seconds (default 20), opacity
   ramped by age, so motion and direction read at a glance.
4. **Verdict state on the marker ring:** clean / flagged / gated / blacklisted,
   from `analysis.blacklist` and the verdict stream. Status colours only here
   (§11).
5. **Role** from the run configuration, labelled as ground truth where shown.
6. **Per-sender physics-consistency error** drawn as a vector when the claimed
   position jumps implausibly — this is evidence the detector actually
   computes, and it is the honest substitute for the thing that cannot be
   drawn (below).
7. **One canvas per scenario.** The M1/M2 rule from H.80 is preserved: a
   vehicle is drawn only on its own scenario's canvas, and a run spanning maps
   degrades into small multiples rather than one false frame.
8. **Road underlay** only when the dataset is present. When absent, a scaled
   grid, and the panel **says** the underlay is unavailable — a silently
   missing underlay reads as "there is no road here".
   **IMPLEMENTED H.150** (`benchmark/live/road.py`, `/api/road`). Until then
   the panel printed the absent-underlay reason *unconditionally*, which
   satisfied the letter of this requirement and inverted its intent: on the run
   host the dataset is present — `preflight.py` refuses to start a run without
   it — so the panel was declining to draw something it had the data for and
   telling the reader the opposite. The underlay is the **baseline capture's
   benign positions** (`subset == <scenario>`), never an attack subset, because
   attack rows carry falsified positions and a backdrop drawn from them would
   be partly fiction. It is clipped to the frame, not folded into it, and the
   caption reports which of `waiting / building / ready / unavailable` the
   server published.
9. Panel subtitle, permanent: positions are **claimed by the sender**, not
   ground truth.

**Added H.145, after four defects that requirements 1-9 all permit**

10. **ONE SCALE ON BOTH AXES.** The projection is a map or it is nothing.
    Independent axis scales were shipped and measured at an **~11x anisotropy**
    on highway_7 (474.9 m across against 2,013.7 m along, drawn 1.90 px/m
    against 0.169 px/m): a straight road rendered as a sideways smear, and
    motion along it did not look like motion along it.
11. **`sender_hed` is DEGREES, a compass bearing from +y clockwise** — the
    convention `feature_engineering_online.py` already uses (`dx = sin h`,
    `dy = cos h`). Measured against consecutive claims of a benign sender,
    that convention is out by **7.70 degrees** and the mathematical one by
    **107.12**. Read as radians from +x, requirement 2's arrow points nowhere.
12. **The frame is sticky and expand-only, per scenario.** Recomputing bounds
    each render moved every marker whenever any one vehicle moved, entered,
    left or wrapped its replay.
13. **A scale bar and a north arrow are mandatory furniture.** Requirement 8
    already forbids a silently missing road underlay; without one, nothing
    else on the panel says whether it covers 50 m or 5 km. The long world axis
    is mapped to the horizontal where the aspect exceeds 1.25 — a rotation,
    never a mirror — so the north arrow is what states the orientation.
14. **Every state in requirement 4's list must be REACHABLE, and a test must
    say so.** `doc.blacklisted` was read by the map and produced by nothing;
    per-sender `stale` was tested and never emitted. Every marker rendered
    clean while the legend advertised three states. "The legend has three
    states" and "the legend has three reachable states" are different claims.
15. **The panel says the traces are not time-aligned.** Each container replays
    a different recorded sender from the start of ITS OWN trace, so the
    trajectories are real but were never simultaneous in the recording.

**Forbidden — do not implement, and do not accept as a change request**

A "claimed versus actual" leash line. **The dataset publishes no ground-truth
position** — the same fact that forces `V2V_RANGE_GATE` off (FINDINGS §16.3).
The attacker replays real attack rows, so the falsified position *is* the only
position that exists. Drawing a leash means inventing the other end.

---

## 9. Tabs and panels

Persistent header on every tab — this is what makes any number on screen
quotable: scenario, split, fleet, attackers, **threshold in force against the
artifact's 0.9681**, poison strength, elapsed, mode (LIVE / REPLAY), and the
STALE badge.

### Tab 1 — Overview

| Panel | Source |
|---|---|
| KPI: verdicts / TP / FP / precision | `verdict.total`, `.true_positives`, `.false_positives`, `.precision` |
| KPI: blacklists | `blacklist.total`, `blacklist.precision` |
| KPI: crypto escalations / reverts / symmetric | `crypto_escalations`, `crypto_reverts`, `crypto_symmetric` |
| KPI: Krum rounds | `krum_rounds_total`, `krum_selections` |
| KPI: replay discards | `replay_discards` |
| Verdicts over time, stacked by class | interpolated counter + `verdict.named_subtypes_on_attackers` |
| Verdict split donut | `verdict.named_subtypes_on_attackers`, `unknown` bucket explicit |
| Per-vehicle activity | `rx_profile.<vehicle>.messages` |
| Recent verdicts table | tail of the verdict lines |

### Tab 2 — Detection

| Panel | Source |
|---|---|
| Per-class detection rate | `per_class_detection.<cls>.detection_rate` |
| Exact vs family naming, grouped | `.naming_accuracy` vs `.family_accuracy` |
| Family confidence | `.mean_family_confidence` |
| Stage 1 → Stage 2 → named funnel | `.detected`, `.named_correct`, `stage1_only` |
| Receive-path latency by stage | `rx_profile.<v>.stages` |
| Throughput / busy fraction | `.mean_throughput_per_s`, `.mean_busy_total`, `.peak_busy_total` |

**Required annotations on this tab:** the ±0.7 pp ordering ambiguity on
detection rate and ±0.3 pp on naming (FINDINGS §30); that the five-family
grouping is ours and never an FL-TP result; that `family_conf` is the summed
softmax over the winner's family and therefore ≥ `stage2_conf` by construction.

### Tab 3 — Federated Learning

| Panel | Source |
|---|---|
| Round outcome, stacked | `krum_rounds_total`, `krum_tied_rounds`, `krum_degenerate_rounds`, `krum_vacuous_rounds` |
| Valid fraction | `krum_valid_fraction` — **shown beside the breakdown, never alone** |
| Rounds seen / max | `fl_rounds_seen`, `fl_max_round` |
| Poisoners selected | big tile; expected 0 |
| Clients excluded, empty buffer | `clients_excluded_empty_buffer`, `rounds_with_empty_buffer_clients` |

### Tab 4 — Cryptography

Per-vehicle mode timeline strip; escalation/revert counters and the symmetry
flag; subscriber verify/fail/drop counts; observed wire sizes against the
benchmark medians (1,982 B normal / 6,542 B secure).

### Tab 5 — Fleet & Map

The map (§8); blacklist matrix receiver × sender; per-vehicle health —
messages, discards, throughput, busy fraction — from `rx_profile`.

### Tab 6 — Attacker

Added H.122; specified here retrospectively, which is how it came to ship a
panel nothing described. Per-attacker campaign state, poisoning magnitudes and
the classes actually sent, all from `telemetry.attackers`.

**Running or idle is part of the state, and must be rendered (H.149).** The
campaign fields are sticky — they describe the last campaign *started* — and
the attacker idles 15–45 s between campaigns. Reporting the class, sender and
message count unchanged across that gap presents a finished campaign as a live
one, beside an `idle s` column already reporting the gap. The analyser
therefore emits `idle`, decided by comparing the position of the last campaign
**start** against the last campaign **end**; an idle row names the state, keeps
the finished class as context, and blanks the sender and message count.

### Tab 7 — Consequences

Raw verdicts against gated blacklists, so the H.47 gate is visible; blacklist
events with running precision from `blacklist.*`; alert stream; **a separate
Sybil panel** carrying its mode label.

---

## 10. Replay mode

**Invocation**

```
python benchmark/live/serve.py --log benchmark/results/sweep/<tag>.log
python benchmark/live/serve.py --log <file> --speed 4
python benchmark/live/serve.py --live <tag>.live.log        # fleet machine
```

**Requirements**

1. Replay feeds `LogTail` from a file at a wall-clock-scaled rate derived from
   the embedded `HH:MM:SS`, so the run unfolds as it did.
2. With no BSM capture available, the map panel shows **no markers and states
   why** — "replay from log only; positions were not captured". It must not
   fall back to the dataset route plot; that is the illegible thing being
   replaced.
3. Optional `--bsm-capture <file>` replays a recorded position stream if one
   was taken. Recording it is **not** part of this work.
4. Replay must run with **no Docker, no Redis, no dataset**. This is what makes
   the dashboard developable and demoable off the fleet machine.

---

## 11. Colour and chart discipline

1. **Status hues (red / amber / green) are reserved** for verdict state,
   severity and the STALE badge. They are never categorical series colours.
2. Categorical series use a fixed slot order, never cycled, capped at three
   visible series plus an explicit "other".
3. Single axis per chart. Two related quantities are two stacked panels sharing
   an x-axis, **never** a dual y-axis.
4. Light and dark both defined; the page follows the viewer.
5. Vendored ECharts is committed under `benchmark/live/vendor/` with its
   version and licence recorded.

---

## 12. Configuration

Every new setting is registered in `common/runtime_config.py` as a
`Setting(...)`, with `compose=False` — these are host-process settings and must
**not** appear in compose. `tests/test_phase35_runtime_config.py` enforces the
registry/compose/call-site agreement.

| Name | Default | Purpose |
|---|---|---|
| `DASH_BIND` | `127.0.0.1` | bind address; anything else must be explicit |
| `DASH_PORT` | `8099` | HTTP port |
| `DASH_ANALYSE_INTERVAL_S` | `2.0` | floor between parses |
| `DASH_POSITION_HZ` | `4` | position push rate |
| `DASH_TRAIL_S` | `20` | map trail length |
| `DASH_SENDER_STALE_S` | `5.0` | per-SENDER staleness for the marker ring, distinct from the feed-level staleness in the header |
| `DASH_MAX_SENDERS` | `512` | subscriber LRU bound |
| `DASH_KEYS_DIR` | `benchmark/live/keys` | the BSM-only key subset |

Read every one as `os.environ.get(NAME) or default` — **H.75.10**: a
passthrough with an empty default is not a no-op.

---

## 13. Tests — `tests/test_phase48_live_dashboard.py`

Follow the house format exactly: numbered checks, `N passed, 0 failed`, exit 1
on failure. Must run **without Docker, Redis or the dataset**.

1. **The post-run capture line in `run_penetration_sweep.sh` is unchanged** —
   compare against the recorded literal. This is the comparability guard.
2. The tee writes to `.live.log` and is killed before the post-run dump.
3. `LogTail` byte cursor: append, read, append, read — no duplication, no loss.
4. `LogTail` truncation resets the cursor.
5. State assembly on the shipped smoke log reproduces `analyse()` **field for
   field** — no reshaping.
6. Interpolated counters are reset, not reconciled, on a completed parse.
7. No panel spec references a key absent from `analyse()`'s output.
8. **No recall gauge:** the page source contains no recall panel, and
   `verdict.recall` is `None` in the shipped log.
9. Krum validity is never rendered without its four-way breakdown.
10. The Sybil panel carries a mode label and is not summed into any aggregate.
11. The subscriber module contains **no `publish` call** (AST check, not grep —
    docstrings must not trip it, per the `_code_only()` precedent in
    `test_phase47_host_env.py`).
12. `DASH_KEYS_DIR` contents exclude every `fl_*` key file.
13. Attempting FL-channel decryption under the subset raises.
14. Every new setting is in the registry with `compose=False`, and absent from
    compose.
15. Replay mode starts and serves `/api/state` from the smoke log with no
    Redis.
16. The map panel reports the absent-underlay reason rather than rendering a
    bare grid silently — and, when the dataset IS present, draws the underlay
    rather than reporting a reason that is not true (H.150).
17. Status colours appear only in status roles in the stylesheet.

---

## 14. File manifest

```
benchmark/live/__init__.py
benchmark/live/tail.py          §4
benchmark/live/bsm_sub.py       §5
benchmark/live/state.py         §6
benchmark/live/server.py        §7
benchmark/live/serve.py         CLI entry (§10)
benchmark/live/page.html        §9
benchmark/live/app.js           tabs, panels
benchmark/live/map.js           §8
benchmark/live/road.py          §8.8 — the road underlay
benchmark/live/style.css        §11
benchmark/live/vendor/echarts.min.js
benchmark/live/keys/            BSM subset only (§5.4)
benchmark/live_capture.sh       ad-hoc follower (§3)
tests/test_phase48_live_dashboard.py
```

Modified: `benchmark/run_penetration_sweep.sh` (§3),
`common/runtime_config.py` (§12).

**Not modified:** anything under `vehicle/`, `attacker/`, `fl_server/`,
`common/` except the registry, `benchmark/dashboard.py`,
`benchmark/analyse_sweep.py`.

---

## 15. Build order

**Milestone 1 is DONE (H.106).** `tail.py`, `state.py`,
`tests/test_phase48_live_dashboard.py` — 55 checks, verified against the
shipped smoke log fed in four appends. Two deliberate deviations recorded in
H.106.3: `interpolated` carries `verdicts`/`blacklists` rather than the
placeholder `verdicts`/`detections`, and only `DASH_ANALYSE_INTERVAL_S` is
registered so far — the remaining §12 settings arrive with the milestones that
read them, since config nothing reads is phantom config.

1. ~~§4 tail + §6 state + §13 checks 3–7~~ — **DONE (H.106).**
2. ~~§7 server + §10 replay + checks 15~~ — **DONE (H.107).** Usable now:
   `python3 benchmark/live/serve.py --log smoke_postfix.log.txt --speed 60`.
   Replay pacing was rebuilt during this milestone: admission is by each line's
   OWN timestamp with emission in file order, because the monotonic-clamp
   version paced one container across the whole run on a container-BLOCKED
   capture. Both tails gained `take_new()` — slicing `text()` assumed
   append-only growth, which time-filtered replay is not.
3. ~~§9 tabs and panels + checks 8-10, 17~~ — **DONE (H.108).** ECharts 5.5.1 vendored; palette validated against both surfaces; the four non-negotiables are enforced structurally rather than by review.
4. ~~§5 subscriber + §8 map + checks 11-13, 16~~ — **DONE (H.109).** Read-only proved across two processes; key confinement covers both resolvers; the map draws position JUMPS rather than the impossible leash. Live SUBSCRIBE path unverified — no broker on the dev machine.
5. §3 tee + check 1–2. Last, because it touches the sweep harness.

Milestone 2 is the first point the thing is usable, and it needs no Docker.

---

## 16. Acceptance

* Full suite: 45 files, 0 failed.
* Replay serves the shipped smoke log on a machine with no Docker, no Redis and
  no dataset.
* Every panel value traceable to an `analyse()` key path.
* Non-negotiables (§9, §13) enforced by test, not by review.
