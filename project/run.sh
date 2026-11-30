#!/usr/bin/env bash
# run.sh — THE entry point: build, run a fleet, capture, analyse, serve
# =============================================================================
#     bash run.sh my_run                 # runs until you stop it
#     bash stop.sh                       # capture, analyse, tear down
#     bash run.sh my_run --duration 900  # runs 900s, then stops itself
#
# One command from a clean checkout to a captured, analysed run with the live
# dashboard beside it. Everything it does is something you would otherwise do
# by hand in the right order, and the order is where the mistakes were.
#
# WHAT IT DOES
#   1  preflight        docker, model artifacts, keys, dataset, headroom
#   2  network keys     provisioned once if absent
#   3  build            --no-cache by default (see below)
#   4  up               N benign + M attackers, FL sizing derived from them
#   5  readiness gate   refuses to start the clock until the fleet is really up
#   6  follower         container logs appended to ONE growing file, with -t
#   7  dashboard        tailing that file, BSM subscriber attached for the map
#   8  run              INDEFINITELY, reporting progress, until stopped
#
# The run does not end on its own. `bash stop.sh` captures the logs, analyses
# them, saves the artifacts and tears the fleet down; `--duration S` makes
# run.sh call stop.sh for you after S seconds. Ctrl-C does the same, so an
# interrupted run is still a saved run.
#
# WHY CAPTURE LIVES IN stop.sh. If stop.sh is what ends a run, it has to be
# what saves it — otherwise stopping the documented way would discard the
# artifacts. There is exactly one finaliser and run.sh is never it.
#
# THIS IS NOT A VALIDATION SCRIPT. run_detector_validation.sh and
# run_anchor_validation.sh carry pre-registered criteria and pass/fail gates;
# this one runs the system and reports what happened. Use those when a claim
# depends on the answer.
#
# WHY --no-cache BY DEFAULT. A cached build silently ships the previous image
# when only a COPYed file changed, and a run against a stale image is
# indistinguishable from a run against a fresh one until its numbers disagree
# with the code. Docker's layer cache is not worth that; --cache is there for
# when you know nothing changed.
#
# Stop everything:  bash stop.sh
# Check the host:   bash doctor.sh
#
# Owner: project root
set -uo pipefail

# ── arguments ────────────────────────────────────────────────────────────────
TAG="${1:-}"
# A tag that starts with `-` is an OPTION given where the tag belongs, which is
# a different mistake from calling run.sh with nothing at all — and a
# sixty-line usage dump buries which one it was.
if [ "$TAG" = "--help" ] || [ "$TAG" = "-h" ]; then
  :   # falls through to the usage block below
elif [ -n "$TAG" ] && [ "${TAG#-}" != "$TAG" ]; then
  echo "run.sh: the TAG comes first, before any options." >&2
  echo >&2
  echo "  you wrote:   bash run.sh ${TAG} ..." >&2
  echo "  you want:    bash run.sh <tag> ${TAG} ..." >&2
  echo >&2
  echo "The tag names the run directory. With --out it still names the run in" >&2
  echo "the header, the artifacts and .run/, so it is required either way." >&2
  echo >&2
  echo "Full options:  bash run.sh --help" >&2
  exit 2
fi
if [ -z "$TAG" ] || [ "$TAG" = "--help" ] || [ "$TAG" = "-h" ]; then
  cat <<'USAGE'
usage: bash run.sh <tag> [options]

FLEET
  --vehicles N          benign vehicles                 (default 15)
  --attackers M         attacker containers             (default 5)
  --duration S          stop automatically S seconds after the fleet is
                        ready. Omitted, the run continues until `bash stop.sh`.
  --krum-f F            assumed Byzantine clients       (default: = attackers, min 1)

WHAT IS REPLAYED
  --scenario NAME       REPLAY_SCENARIO                 (.env: highway_7)
  --split NAME          REPLAY_SPLIT                    (.env: Test)
  --attack-mode M       ATTACK_MODE                     (.env: random)

DETECTION
  --stage1-threshold T  IDS_STAGE1_THRESHOLD            (.env: empty -> artifact 0.9681)
                        The sweep ran at 0.9950. Two different operating
                        points; a figure compares only against one taken at
                        the same one. Shown in the run header and dashboard.
  --gate-min-det N      BLACKLIST_MIN_DETECTIONS        (.env: 3)
  --gate-window S       BLACKLIST_WINDOW_S              (.env: 10)

STAGE 2 / CONTINUAL LEARNING
  --freeze-stage2       CONTINUAL_TRAINING_ENABLED=0. The deployed model is
                        then the shipped artifact and no weight ever moves.
  --no-anchor           CONTINUAL_ANCHOR_ENABLED=0 (pre-H.117 behaviour)
  --anchor-ratio R      CONTINUAL_ANCHOR_RATIO          (.env: 1.0)

ATTACK / FL
  --poison-strength S   FL_POISON_STRENGTH in (0,1]     (.env: 1.0)
  --coordinate SEED     FL_POISON_COORDINATION_SEED. Identical updates ->
                        pairwise distance 0. A DoS on the FL channel, not
                        model corruption.
  --no-collapse-dupes   KRUM_COLLAPSE_DUPLICATES=0 (pre-H.75.5 behaviour)
  --detector-rule R     FL_ATTACK_RULE                  (.env: median_mad)
  --sybil-multi         SYBIL_MULTI_IDENTITY=1. Reported separately, never
                        aggregated with the single-identity replay.

CHANNEL
  --packet-loss 0|1     V2V_PACKET_LOSS                 (.env: 1)

BUILD AND OUTPUT
  --skip-build          reuse the image already built
  --cache               build WITH the layer cache
  --no-cache            build without it                (this is the DEFAULT)
  --no-dashboard        capture only, no live page
  --keep-up             leave the stack running after capture
  --out DIR             write the run here instead of
                        benchmark/results/collected/<tag>
  --port P              dashboard port                  (default 8099)
  --bind ADDR           dashboard bind address          (default 0.0.0.0)
  --serve-for S         hold the dashboard open after the run (default 1800)

ANYTHING ELSE
  -e VAR=VALUE          passed straight to the containers. Repeatable.
                        Use this rather than asking for a new flag: .env is
                        THE configuration surface and a flag per setting would
                        make this script a second one.

The tag names the run directory and is never reused.

NOT EXPOSED ON PURPOSE
  V2V_RANGE_GATE  gates on the CLAIMED position, so it SUPPRESSES position
                  falsification. Never enable it for a detection-rate
                  measurement. Set it with -e if you know why you want it.
USAGE
  exit 2
fi
shift

VEHICLES=15
ATTACKERS=5
DURATION=""          # empty = run until stopped
SCENARIO=""
SPLIT=""
ATTACK_MODE_OVERRIDE=""
THRESHOLD_OVERRIDE=""
KRUM_F_OVERRIDE=""
GATE_MIN_DET=""
GATE_WINDOW=""
FREEZE_STAGE2=""
ANCHOR_ENABLED=""
ANCHOR_RATIO=""
POISON_STRENGTH=""
COORD_SEED=""
COLLAPSE_DUPES=""
DETECTOR_RULE=""
SYBIL_MULTI=""
PACKET_LOSS=""
# -e passthroughs, in order given.
EXTRA_ENV=()
BUILD="nocache"
DASHBOARD=1
KEEP_UP=0
OUT_OVERRIDE=""
PORT="${DASH_PORT:-8099}"
BIND="${DASH_BIND:-0.0.0.0}"
KEEP_ALIVE_S="${KEEP_ALIVE_S:-1800}"

while [ $# -gt 0 ]; do
  case "$1" in
    --vehicles)      VEHICLES="$2"; shift 2 ;;
    --attackers)     ATTACKERS="$2"; shift 2 ;;
    --duration)      DURATION="$2"; shift 2 ;;
    --scenario)      SCENARIO="$2"; shift 2 ;;
    --split)         SPLIT="$2"; shift 2 ;;
    --attack-mode)   ATTACK_MODE_OVERRIDE="$2"; shift 2 ;;
    # --threshold kept as an accepted spelling; "threshold" alone is ambiguous
    # in this system (Stage 1, the H.47 gate, and the FL detector all have one).
    --stage1-threshold|--threshold) THRESHOLD_OVERRIDE="$2"; shift 2 ;;
    --krum-f)        KRUM_F_OVERRIDE="$2"; shift 2 ;;
    --gate-min-det)  GATE_MIN_DET="$2"; shift 2 ;;
    --gate-window)   GATE_WINDOW="$2"; shift 2 ;;
    --freeze-stage2) FREEZE_STAGE2=0; shift ;;
    --no-anchor)     ANCHOR_ENABLED=0; shift ;;
    --anchor-ratio)  ANCHOR_RATIO="$2"; shift 2 ;;
    --poison-strength) POISON_STRENGTH="$2"; shift 2 ;;
    --coordinate)    COORD_SEED="$2"; shift 2 ;;
    --no-collapse-dupes) COLLAPSE_DUPES=0; shift ;;
    --detector-rule) DETECTOR_RULE="$2"; shift 2 ;;
    --sybil-multi)   SYBIL_MULTI=1; shift ;;
    --packet-loss)   PACKET_LOSS="$2"; shift 2 ;;
    --serve-for)     KEEP_ALIVE_S="$2"; shift 2 ;;
    -e)              EXTRA_ENV+=("$2"); shift 2 ;;
    --skip-build)    BUILD="skip"; shift ;;
    --cache)         BUILD="cache"; shift ;;
    # Accepted explicitly, though it IS the default: it is written in the docs
    # and someone will type it, and "unknown option" for the default behaviour
    # is a bad way to find that out.
    --no-cache)      BUILD="nocache"; shift ;;
    --no-dashboard)  DASHBOARD=0; shift ;;
    --keep-up)       KEEP_UP=1; shift ;;
    --out)           OUT_OVERRIDE="$2"; shift 2 ;;
    --port)          PORT="$2"; shift 2 ;;
    --bind)          BIND="$2"; shift 2 ;;
    *) echo "unknown option: $1  (bash run.sh for usage)" >&2; exit 2 ;;
  esac
done

PY="$(command -v python3 || command -v python)"
# --out lets a run be written anywhere; stop.sh reads the location from
# .run/run.env rather than reconstructing it, so it follows automatically.
OUT="${OUT_OVERRIDE:-benchmark/results/collected/${TAG}}"
LIVEDIR="benchmark/results/live"
LIVE_LOG="${LIVEDIR}/${TAG}.live.log"
STATE=".run"
STOP="${LIVEDIR}/${TAG}.stop"

say()  { echo "[$(date +%H:%M:%S)] $*"; }
die()  { echo; echo "FATAL: $*" >&2; exit 1; }
# One visual grammar, shared with stop.sh:
#   phase "NAME"   a stage of the run begins — a TITLED rule, so the line says
#                  what follows rather than merely separating
#   blank line     everything else
# A bare rule between unrelated things carries no information; it is noise
# between paragraphs. 72 columns matches preflight.py's banners so a whole run
# reads as one document instead of three tools taking turns.
_RULE="========================================================================"
phase() {
  local title="$1"
  local pad=$(( 72 - ${#title} - 6 ))
  [ "$pad" -lt 3 ] && pad=3
  echo
  printf '==== %s %s\n' "$title" "$(printf '%*s' "$pad" '' | tr ' ' '=')"
}
rule() { echo "$_RULE"; }

# ── guards, before anything is created ───────────────────────────────────────
[ -f docker-compose.yml ] || die "run this from project/ — docker-compose.yml is not here"
[ -n "$PY" ] || die "no python3 on PATH"
# What this protects is a CAPTURED RUN, not a directory. An empty directory has
# nothing to lose — and with --out, pointing at one you just made is the normal
# way to use the flag.
if [ -d "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
  die "${OUT} already holds files.
       A captured run is never overwritten. Choose another tag or --out
       directory, or move the existing one aside.
       Contents: $(ls -A "$OUT" 2>/dev/null | head -4 | tr '\n' ' ')"
fi
[ -s "$LIVE_LOG" ] && die "${LIVE_LOG} exists and is not empty — two runs would interleave.
       Move it aside or choose another tag."

case "$VEHICLES$ATTACKERS" in *[!0-9]*)
  die "--vehicles and --attackers must be integers" ;;
esac
if [ -n "$DURATION" ]; then
  case "$DURATION" in
    *[!0-9]*) die "--duration must be an integer number of seconds" ;;
  esac
  [ "$DURATION" -ge 1 ] || die "--duration must be at least 1 second"
fi
[ "$VEHICLES" -ge 1 ] || die "at least one benign vehicle is needed — with none there is no IDS,
       so nothing detects anything and the run measures the harness."

# PASSTHROUGH, and absent unless asked for. H.75.10: setting a variable to ""
# is NOT a no-op — `os.environ.get(NAME, default)` applies its default only
# when the name is ABSENT, so an empty passthrough silently overrides the
# registry default with the empty string. That shipped once and killed every
# vehicle at generator construction while the suite stayed green.
OVERRIDES=()
add_override() { [ -n "$2" ] && OVERRIDES+=("$1=$2"); return 0; }
add_override REPLAY_SCENARIO          "$SCENARIO"
add_override REPLAY_SPLIT             "$SPLIT"
add_override ATTACK_MODE              "$ATTACK_MODE_OVERRIDE"
add_override IDS_STAGE1_THRESHOLD     "$THRESHOLD_OVERRIDE"
add_override BLACKLIST_MIN_DETECTIONS "$GATE_MIN_DET"
add_override BLACKLIST_WINDOW_S       "$GATE_WINDOW"
add_override CONTINUAL_TRAINING_ENABLED "$FREEZE_STAGE2"
add_override CONTINUAL_ANCHOR_ENABLED "$ANCHOR_ENABLED"
add_override CONTINUAL_ANCHOR_RATIO   "$ANCHOR_RATIO"
add_override FL_POISON_STRENGTH       "$POISON_STRENGTH"
add_override FL_POISON_COORDINATION_SEED "$COORD_SEED"
add_override KRUM_COLLAPSE_DUPLICATES "$COLLAPSE_DUPES"
add_override FL_ATTACK_RULE           "$DETECTOR_RULE"
add_override SYBIL_MULTI_IDENTITY     "$SYBIL_MULTI"
add_override V2V_PACKET_LOSS          "$PACKET_LOSS"
for kv in ${EXTRA_ENV+"${EXTRA_ENV[@]}"}; do
  case "$kv" in
    *=*) OVERRIDES+=("$kv") ;;
    *)   die "-e takes VAR=VALUE, got: ${kv}" ;;
  esac
done

CLIENTS=$(( VEHICLES + ATTACKERS ))
KRUM_F="${KRUM_F_OVERRIDE:-$ATTACKERS}"
[ "$KRUM_F" -lt 1 ] && KRUM_F=1
# Krum's client floor is f+3, and its GUARANTEE needs f < (n-2)/2. Below the
# floor no round starts at all; above the guarantee a round still runs but is
# measuring geometry rather than Byzantine robustness (H.77). Say so now
# rather than let the logs be read as a robustness result later.
FLOOR=$(( KRUM_F + 3 ))
GUARANTEE=$(( (CLIENTS - 2) / 2 ))

# Checked BEFORE anything is created: a fleet below the floor used to leave
# a half-made run directory that then blocked a retry under the same tag.
if [ "$CLIENTS" -lt "$FLOOR" ]; then
  die "fleet ${CLIENTS} is below Krum's floor of ${FLOOR} (KRUM_F+3).
       No round would ever start and the run would measure nothing.
       Raise --vehicles or lower --krum-f."
fi
if [ "$KRUM_F" -ge "$GUARANTEE" ] && [ "$ATTACKERS" -gt 0 ]; then
  say "NOTE: KRUM_F=${KRUM_F} is at or above (n-2)/2=${GUARANTEE}."
  say "      Rounds will run, but Krum's guarantee is VOID at this ratio —"
  say "      do not read the result as Byzantine robustness (H.77)."
fi

# REPLAY_SPLIT=Train would demonstrate detection on data the IDS was trained
# on. Warned at the point of use rather than trusted to a reader of .env,
# because a flag is deliberate per run where an .env edit persists silently
# into the next twenty.
if [ -n "$SPLIT" ] && [ "$SPLIT" != "Test" ]; then
  say ""
  say "WARNING: REPLAY_SPLIT=${SPLIT}, not Test."
  say "         Test is the split the IDS did NOT train on. Any detection"
  say "         figure from another split is measured on memorised data and"
  say "         is not comparable to anything in FINDINGS."
  say ""
fi

mkdir -p "$OUT" "$LIVEDIR" "$STATE"
rm -f "$STOP"
: > "$LIVE_LOG"
# Everything stop.sh needs to finalise this run WITHOUT re-deriving it.
# stop.sh is invoked with no arguments, from any shell, possibly hours later —
# it cannot reconstruct the receiver count or the output directory, and a
# guessed `--receivers` silently changes every per-class detection rate.
echo "$TAG" > "${STATE}/tag"
{
  echo "TAG=${TAG}"
  echo "OUT=${OUT}"
  echo "LIVE_LOG=${LIVE_LOG}"
  echo "STOP_SENTINEL=${STOP}"
  echo "VEHICLES=${VEHICLES}"
  echo "ATTACKERS=${ATTACKERS}"
  echo "PORT=${PORT}"
  echo "STARTED=$(date -Is 2>/dev/null || date)"
} > "${STATE}/run.env"
rm -f "${STATE}/stopping" "${STATE}/finalised"

{
  echo "tag         ${TAG}"
  echo "started     $(date -Is 2>/dev/null || date)"
  echo "host        $(hostname 2>/dev/null || echo '?')  $(nproc 2>/dev/null || echo '?') cores"
  echo "fleet       ${VEHICLES} benign + ${ATTACKERS} attackers = ${CLIENTS} FL clients"
  if [ -n "$DURATION" ]; then
    echo "duration    ${DURATION}s, then stops itself"
  else
    echo "duration    until \`bash stop.sh\` (no automatic stop)"
  fi
  echo "KRUM_F      ${KRUM_F}   (client floor ${FLOOR}, guarantee holds to f<${GUARANTEE})"
  echo "build       ${BUILD}"
  for kv in "${OVERRIDES[@]}"; do echo "override    ${kv}"; done
  echo
  echo "Everything not listed as an override comes from .env, which is THE"
  echo "configuration surface (H.75.6). Read it there, not from this file."
  echo
  echo "Stage 1 operating point: an empty IDS_STAGE1_THRESHOLD means the"
  echo "artifact's own calibrated 0.9681. Every sweep in FINDINGS 20 ran at"
  echo "0.9950. They are different operating points and a verdict count or FP"
  echo "rate compares only against another taken at the same one."
} > "${OUT}/RUN_INFO.txt"
cat "${OUT}/RUN_INFO.txt"
phase "preflight"

# ── 1. preflight ─────────────────────────────────────────────────────────────
"$PY" preflight.py > "${OUT}/preflight.txt" 2>&1
pf=$?
tail -14 "${OUT}/preflight.txt"
[ $pf -eq 0 ] || die "preflight failed — see ${OUT}/preflight.txt"
phase "network keys and build"

# ── 2. network keys ──────────────────────────────────────────────────────────
if [ ! -d common/network_keys ] || [ -z "$(ls -A common/network_keys 2>/dev/null)" ]; then
  say "provisioning network keys (one time)"
  "$PY" common/generate_network_keys.py > "${OUT}/keys.log" 2>&1 \
    || die "key generation failed — see ${OUT}/keys.log"
else
  say "network keys present"
fi

# ── 3. build ─────────────────────────────────────────────────────────────────
case "$BUILD" in
  skip)    say "build skipped (--skip-build) — the image on disk is what runs" ;;
  cache)   say "building WITH cache"
           docker compose build > "${OUT}/build.log" 2>&1 \
             || die "build failed — see ${OUT}/build.log" ;;
  nocache) say "building --no-cache (several minutes)"
           docker compose build --no-cache > "${OUT}/build.log" 2>&1 \
             || die "build failed — see ${OUT}/build.log" ;;
esac
phase "starting the fleet"

# ── 4. up ────────────────────────────────────────────────────────────────────
# MIN_FIT_CLIENTS / MIN_AVAIL_CLIENTS are set to the WHOLE fleet on purpose.
# Left unset, server.py derives them as KRUM_F+3 and a round can start with a
# subset, so Krum scores a sample rather than the fleet. Compose leaves them
# unset because it cannot know the scale; this script does know it.
say "${VEHICLES} benign + ${ATTACKERS} attackers"
env_args=(
  "KRUM_F=${KRUM_F}"
  "MIN_FIT_CLIENTS=${CLIENTS}"
  "MIN_AVAIL_CLIENTS=${CLIENTS}"
)
for kv in "${OVERRIDES[@]}"; do env_args+=("$kv"); done

env "${env_args[@]}" docker compose up -d \
  --scale vehicle="$VEHICLES" --scale attacker="$ATTACKERS" \
  > "${OUT}/up.log" 2>&1 || {
    docker compose down -v --remove-orphans >/dev/null 2>&1
    die "docker compose up failed — see ${OUT}/up.log"
  }

# What the containers ACTUALLY received. compose.config.yml renders what compose
# THINKS it is passing, and the two disagreed for a whole run once (H.112.5).
docker compose config > "${OUT}/compose.config.yml" 2>/dev/null || true
{
  for c in $(docker compose ps -q 2>/dev/null); do
    echo "=== $(docker inspect --format '{{.Name}}' "$c" 2>/dev/null) ==="
    docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$c" 2>/dev/null
  done
} > "${OUT}/container_env.txt" 2>/dev/null || true

# ── 5. readiness gate ────────────────────────────────────────────────────────
# The clock must not start before the fleet is up: container boot has been
# measured at 41-80s, and counting that as run time makes short runs shorter
# than they claim.
say "waiting for the fleet (up to 180s)"
ready=0
for i in $(seq 1 36); do
  sleep 5
  srv=$(docker compose logs 2>/dev/null | grep -c "V2V IDS Federated Learning Server" || true)
  veh=$(docker compose logs 2>/dev/null | grep -c "Initialising benign vehicle" || true)
  if [ "${srv:-0}" -ge 1 ] && [ "${veh:-0}" -ge "$VEHICLES" ]; then
    ready=1; say "  fleet up after $((i * 5))s (server + ${veh} vehicles)"; break
  fi
done
if [ "$ready" -ne 1 ]; then
  docker compose logs -t --no-color > "${OUT}/${TAG}_startup_failure.log" 2>&1 || true
  docker compose down -v --remove-orphans >/dev/null 2>&1
  die "the fleet did not come up within 180s.
       Captured what there was: ${OUT}/${TAG}_startup_failure.log
       Usual causes: a stale image (drop --skip-build), the dataset not mounted,
       or model artifacts missing — preflight.txt covers the last two."
fi
phase "log follower and dashboard"

# ── 6/7. follower and dashboard ──────────────────────────────────────────────
# The follower re-attaches: `docker compose logs -f` exits on a teardown, and a
# single attach would leave the dashboard STALE for the rest of the run.
# -t since Fix D, so the dashboard and analyse_sweep read the same nanosecond
# timestamps (FINDINGS 30).
follow() {
  while [ ! -f "$STOP" ]; do
    docker compose logs -f -t --no-color >> "$LIVE_LOG" 2>/dev/null || true
    [ -f "$STOP" ] && break
    sleep 2
  done
}
follow &
FOLLOW_PID=$!
echo "$FOLLOW_PID" > "${STATE}/follower.pid"
say "follower attached -> ${LIVE_LOG}"

# Is the dashboard actually SERVING? A live PID is not a listening socket:
# run69final reported "dashboard on http://0.0.0.0:8099" and then refused every
# connection, because the only check was `kill -0` three seconds after launch.
#
# Returns 0 serving, 1 not serving, 2 COULD NOT CHECK. The third state matters:
# the first version of this probe could not run its own Python leg on one shell
# and reported a healthy service as dead, which sends someone to debug the
# wrong thing.
dash_serving() {
  local checked=0

  # An HTTP GET is the strongest evidence — the page is what we want, and a
  # TCP connect can succeed against a socket that never answers a request.
  if command -v curl >/dev/null 2>&1; then
    checked=1
    curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/" >/dev/null 2>&1 && return 0
  elif command -v wget >/dev/null 2>&1; then
    checked=1
    wget -q -T 3 -O /dev/null "http://127.0.0.1:${PORT}/" 2>/dev/null && return 0
  fi

  if command -v ss >/dev/null 2>&1; then
    checked=1
    [ "$(ss -ltn 2>/dev/null | grep -c ":${PORT} " || true)" -gt 0 ] && return 0
  fi

  if [ -n "$PY" ] && "$PY" -c "import socket" >/dev/null 2>&1; then
    checked=1
    "$PY" - "$PORT" <<'PYPORT' >/dev/null 2>&1 && return 0
import socket, sys
s = socket.socket()
s.settimeout(2.0)
sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PYPORT
  fi

  [ "$checked" = "0" ] && return 2
  return 1
}

DASH_PID=""
if [ "$DASHBOARD" = "1" ]; then
  "$PY" benchmark/live/serve.py --live "$LIVE_LOG" --bind "$BIND" --port "$PORT" \
    --subscribe --redis-host 127.0.0.1 \
    > "${LIVEDIR}/${TAG}.dashboard.log" 2>&1 &
  DASH_PID=$!
  echo "$DASH_PID" > "${STATE}/dashboard.pid"

  # Up to 20s: importing torch and echarts is not instant, and a fixed 3s
  # sleep was both too short to be reliable and too weak to prove anything.
  ok=0
  for _ in $(seq 1 20); do
    if ! kill -0 "$DASH_PID" 2>/dev/null; then break; fi
    dash_serving
    case $? in
      0) ok=1; break ;;
      2) ok=2; break ;;   # no usable probe on this host; do not claim failure
    esac
    sleep 1
  done

  if [ "$ok" = "2" ]; then
    # Honest third state. Claiming either health or failure here would be a
    # guess, and one of the two guesses wastes somebody's afternoon.
    say "dashboard started (pid ${DASH_PID}); could NOT verify it is serving —"
    say "  no curl, wget, ss or working python socket on this host."
    say "  Try:  http://127.0.0.1:${PORT}"
  elif [ "$ok" = "1" ]; then
    say "dashboard SERVING on port ${PORT}"
    say "  on this machine:  http://127.0.0.1:${PORT}"
    if [ "$BIND" = "0.0.0.0" ]; then
      # Over SSH, 127.0.0.1 is the BROWSER's machine, not this one. Under WSL
      # the Windows side forwards localhost and it works. Naming both removes
      # the guess.
      for ip in $(hostname -I 2>/dev/null || true); do
        case "$ip" in 127.*) continue ;; esac
        say "  from another machine:  http://${ip}:${PORT}"
      done
      say "  (0.0.0.0 is a bind address, never a URL)"
    fi
  elif kill -0 "$DASH_PID" 2>/dev/null; then
    # Process alive, probe negative. The probe is EVIDENCE, not authority: it
    # has been observed wrong for environmental reasons, and killing a working
    # dashboard costs the whole run's live view while leaving a dead one
    # running costs nothing. So it stays up and the uncertainty is stated.
    say "dashboard process is alive (pid ${DASH_PID}) but did not answer on"
    say "  port ${PORT} within 20s. It is being LEFT RUNNING — try the URL"
    say "  yourself; the probe can be wrong where loopback is restricted."
    say "  on this machine:  http://127.0.0.1:${PORT}"
    for ip in $(hostname -I 2>/dev/null || true); do
      case "$ip" in 127.*) continue ;; esac
      say "  from another machine:  http://${ip}:${PORT}"
    done
    echo
    say "  --- ${LIVEDIR}/${TAG}.dashboard.log (last 15 lines) ---"
    tail -15 "${LIVEDIR}/${TAG}.dashboard.log" 2>/dev/null | sed 's/^/         /'
  else
    say "WARNING: the dashboard EXITED. The run continues without a live page."
    echo
    say "  --- ${LIVEDIR}/${TAG}.dashboard.log (last 15 lines) ---"
    tail -15 "${LIVEDIR}/${TAG}.dashboard.log" 2>/dev/null | sed 's/^/         /'
    echo
    say "  usual causes: port ${PORT} already in use (bash stop.sh), or a"
    say "  dependency missing on the host (bash doctor.sh --quick)."
    DASH_PID=""
    rm -f "${STATE}/dashboard.pid"
  fi
fi
phase "the run"

# ── 8. the run ───────────────────────────────────────────────────────────────
# Everything below hands off to stop.sh. run.sh does not capture, analyse or
# tear down: one finaliser, so a run stopped by hand and a run stopped by
# --duration produce the same artifacts by construction rather than by two
# implementations agreeing.
finalise() {
  echo
  say "finalising via stop.sh"
  # NOT ${KEEP_UP:+--keep-up}: `:+` fires when a variable is set and
  # NON-EMPTY, and "0" is non-empty, so that passed --keep-up on every run and
  # nothing was ever torn down. The flag worked in one direction only.
  if [ "$KEEP_UP" = "1" ]; then
    bash stop.sh --keep-up
  else
    bash stop.sh
  fi
  exit $?
}
trap 'echo; say "interrupted — saving the run"; finalise' INT TERM

if [ -n "$DURATION" ]; then
  say "running for ${DURATION}s, then stopping automatically"
else
  say "running until stopped.  bash stop.sh   saves and tears down"
  say "  (Ctrl-C here does the same thing)"
fi

STEP=60
POLL=2               # how often the stop signals are checked, in seconds
elapsed=0

# Has stop.sh taken this run over? THREE signals, because they have different
# lifetimes and the shortest-lived one used to be the only one checked:
#
#   .run/stopping     exists only WHILE stop.sh runs, and stop.sh deletes it on
#                     the way out. A 60s sleep between checks therefore missed
#                     it whenever stop.sh finished first, which is every run
#                     that is not enormous — so run.sh sat there reporting
#                     progress about a fleet that was already gone and had to
#                     be killed by hand.
#   .run/finalised    written when the capture lands and never removed.
#   $STOP             the follower's sentinel, touched early and never removed.
#
# Any one of them means this run is over. Checking all three means the answer
# does not depend on catching stop.sh mid-flight.
stop_signalled() {
  [ -f "${STATE}/stopping" ] || [ -f "${STATE}/finalised" ] || [ -f "$STOP" ]
}

# sleep, but wake early if the run is being finalised.
sleep_until_stop() {
  local left="$1" step
  while [ "$left" -gt 0 ]; do
    stop_signalled && return 1
    step="$POLL"; [ "$left" -lt "$step" ] && step="$left"
    sleep "$step"
    left=$(( left - step ))
  done
  stop_signalled && return 1
  return 0
}

while :; do
  if [ -n "$DURATION" ]; then
    left=$(( DURATION - elapsed ))
    [ "$left" -le 0 ] && break
    [ "$left" -lt "$STEP" ] && STEP="$left"
  fi
  if ! sleep_until_stop "$STEP"; then
    say "stop.sh is finalising this run — run.sh exiting"
    say "  artifacts are stop.sh's to write; nothing here is lost"
    exit 0
  fi
  elapsed=$(( elapsed + STEP ))

  # A dashboard that dies at minute three was previously reported healthy for
  # the rest of the run, because nothing looked again.
  if [ -n "$DASH_PID" ] && ! kill -0 "$DASH_PID" 2>/dev/null; then
    say "  WARNING: the dashboard has exited — see ${LIVEDIR}/${TAG}.dashboard.log"
    DASH_PID=""
    rm -f "${STATE}/dashboard.pid"
  fi

  v=$(grep -c "ATTACK DETECTED\|ATTACK SUSPECTED" "$LIVE_LOG" 2>/dev/null || echo 0)
  r=$(grep -c "AggregationMetrics" "$LIVE_LOG" 2>/dev/null || echo 0)
  if [ -n "$DURATION" ]; then
    say "  ${elapsed}/${DURATION}s   verdict lines ${v}   krum rounds ${r}"
  else
    say "  ${elapsed}s elapsed   verdict lines ${v}   krum rounds ${r}"
  fi
done
echo
finalise
