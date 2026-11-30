#!/usr/bin/env bash
# stop.sh — end a run: capture, analyse, save, tear down
# =============================================================================
#     bash stop.sh              finalise the current run and stop everything
#     bash stop.sh --keep-up    finalise, but leave the containers running
#     bash stop.sh --abort      stop WITHOUT capturing (discard the run)
#     bash stop.sh --keep-volumes  leave redis state behind for inspection
#     bash stop.sh --status     report what is running, change nothing
#
# THIS IS THE FINALISER. `run.sh` starts a fleet and stays up indefinitely; it
# never captures, analyses or tears down. Ending a run is this script's job, so
# ending a run and SAVING a run are the same action and cannot come apart.
#
# `run.sh --duration S` and Ctrl-C both call this rather than duplicating it,
# which is why a timed run and a hand-stopped run produce identical artifacts
# by construction rather than by two implementations agreeing.
#
# WHY compose down IS NOT ENOUGH. run.sh starts three things and Compose knows
# about one:
#
#   the compose stack     docker compose down
#   the log follower      a background loop that RE-ATTACHES by design
#   the dashboard         a host python process holding a TCP port
#
# Stopping only the stack leaves the follower spinning against a stack that no
# longer exists and the dashboard holding port 8099, so the next run fails to
# bind — a failure that reads like a code fault and is a leftover process.
#
# ORDER IS LOAD-BEARING. Capture happens BEFORE teardown, because
# `docker compose logs` has nothing to read once the containers are gone. The
# follower is stopped before the stack, or its re-attach loop treats the
# teardown as a transient disconnect.
#
# Safe to run twice: a finalised run is not captured again, so a second stop
# cannot overwrite a good capture with an empty one.
#
# Owner: project root
set -uo pipefail

VOLUMES=1        # -v by default, as everywhere else in this project
STATUS=0
QUIET=0
ABORT=0
KEEP_UP=0
for a in "$@"; do
  case "$a" in
    --volumes|-v) VOLUMES=1 ;;          # accepted; already the default
    --keep-volumes) VOLUMES=0 ;;
    --status)     STATUS=1 ;;
    --quiet)      QUIET=1 ;;
    --abort)      ABORT=1 ;;
    --keep-up)    KEEP_UP=1 ;;
    *) echo "usage: bash stop.sh [--keep-up] [--abort] [--keep-volumes] [--status]" >&2
       exit 2 ;;
  esac
done

STATE=".run"
LIVEDIR="benchmark/results/live"
PY="$(command -v python3 || command -v python)"
say()  { [ "$QUIET" = "1" ] || echo "[$(date +%H:%M:%S)] $*"; }
# The same grammar as run.sh — see its header.
_RULE="========================================================================"
phase() {
  [ "$QUIET" = "1" ] && return 0
  local title="$1"
  local pad=$(( 72 - ${#title} - 6 ))
  [ "$pad" -lt 3 ] && pad=3
  echo
  printf '==== %s %s\n' "$title" "$(printf '%*s' "$pad" '' | tr ' ' '=')"
}
rule() { [ "$QUIET" = "1" ] || echo "$_RULE"; }

[ -f docker-compose.yml ] || { echo "run this from project/" >&2; exit 1; }

# ── what run.sh published ───────────────────────────────────────────────────
TAG=""; OUT=""; LIVE_LOG=""; STOP_SENTINEL=""; VEHICLES=""; ATTACKERS=""; PORT=""
if [ -f "${STATE}/run.env" ]; then
  # shellcheck disable=SC1090
  . "${STATE}/run.env"
elif [ -f "${STATE}/tag" ]; then
  TAG="$(cat "${STATE}/tag" 2>/dev/null)"
  OUT="benchmark/results/collected/${TAG}"
fi

# ── --status: report, change nothing ────────────────────────────────────────
if [ "$STATUS" = "1" ]; then
  echo "tag:        ${TAG:-<none recorded>}"
  [ -n "$OUT" ] && echo "artifacts:  ${OUT}"
  if [ -f "${STATE}/finalised" ]; then
    echo "state:      FINALISED $(cat "${STATE}/finalised" 2>/dev/null)"
  elif [ -f "${STATE}/stopping" ]; then
    echo "state:      stopping"
  elif [ -n "$TAG" ]; then
    echo "state:      running (bash stop.sh to finalise)"
  else
    echo "state:      no run recorded"
  fi
  echo
  echo "containers:"
  docker compose ps 2>/dev/null | sed 's/^/  /' || echo "  (compose unavailable)"
  echo
  for name in dashboard follower; do
    pid=""
    [ -f "${STATE}/${name}.pid" ] && pid="$(cat "${STATE}/${name}.pid" 2>/dev/null)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      echo "${name}:  RUNNING  pid ${pid}"
    elif [ -n "$pid" ]; then
      echo "${name}:  recorded pid ${pid} is gone (stale pidfile)"
    else
      echo "${name}:  not running"
    fi
  done
  exit 0
fi

mkdir -p "$STATE"
# Written FIRST: an open-ended run.sh watches for it and exits rather than
# printing progress about a fleet being torn down underneath it.
touch "${STATE}/stopping"

# ── 1. the follower, FIRST ──────────────────────────────────────────────────
# Its loop re-attaches on disconnect, so stopping compose first would make it
# spin. The sentinel is what its own loop tests; the kill is the backstop for a
# follower already blocked inside `docker compose logs -f`.
[ -n "$STOP_SENTINEL" ] && touch "$STOP_SENTINEL" 2>/dev/null
[ -n "$TAG" ] && touch "${LIVEDIR}/${TAG}.stop" 2>/dev/null
if [ -f "${STATE}/follower.pid" ]; then
  pid="$(cat "${STATE}/follower.pid" 2>/dev/null)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null
    say "follower stopped (pid ${pid})"
  fi
  rm -f "${STATE}/follower.pid"
fi

# ── 2. CAPTURE, before anything is torn down ────────────────────────────────
# `docker compose logs` reads from the containers. Once they are gone so is the
# evidence, which is why this precedes teardown and why --abort is a separate,
# explicit choice rather than something a hurried operator does by accident.
CAPTURED=0
if [ "$ABORT" = "1" ]; then
  say "--abort: discarding this run WITHOUT capturing"
elif [ -f "${STATE}/finalised" ]; then
  say "already finalised $(cat "${STATE}/finalised" 2>/dev/null) — not capturing again"
elif [ -z "$TAG" ] || [ -z "$OUT" ]; then
  say "no run recorded in ${STATE}/ — stopping without capturing"
else
  mkdir -p "$OUT"
  say "capturing container logs"
  # To a .part first. A capture is the one artifact nothing can reconstruct, so
  # it is never written over in place: an interrupted stop that is retried
  # after teardown would otherwise replace a good log with an empty one. Found
  # by testing exactly that sequence, not by reading the code.
  docker compose logs -t --no-color > "${OUT}/${TAG}.log.part" 2>&1 || true
  new_bytes=$(wc -c < "${OUT}/${TAG}.log.part" 2>/dev/null || echo 0)
  old_bytes=0
  [ -f "${OUT}/${TAG}.log" ] && old_bytes=$(wc -c < "${OUT}/${TAG}.log" 2>/dev/null || echo 0)
  lines=$(wc -l < "${OUT}/${TAG}.log.part" 2>/dev/null || echo 0)

  if [ "${new_bytes:-0}" -eq 0 ]; then
    rm -f "${OUT}/${TAG}.log.part"
    say "  WARNING: captured nothing — was the stack already down?"
    [ "${old_bytes:-0}" -gt 0 ] && say "  keeping the existing ${old_bytes}-byte capture"
  elif [ "${new_bytes:-0}" -lt "${old_bytes:-0}" ]; then
    rm -f "${OUT}/${TAG}.log.part"
    say "  new capture (${new_bytes} B) is SMALLER than the existing one"
    say "  (${old_bytes} B) — keeping the larger. Nothing was lost."
  else
    mv -f "${OUT}/${TAG}.log.part" "${OUT}/${TAG}.log"
    say "  ${lines} lines -> ${OUT}/${TAG}.log"
    CAPTURED=1
    # Marked NOW, not after the analysis. Everything downstream can be redone
    # from this file; this file cannot be redone from anything.
    date -Is > "${STATE}/finalised" 2>/dev/null || date > "${STATE}/finalised"
  fi
  # What the containers ACTUALLY received, while they still exist to be asked.
  {
    for c in $(docker compose ps -q 2>/dev/null); do
      echo "=== $(docker inspect --format '{{.Name}}' "$c" 2>/dev/null) ==="
      docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$c" 2>/dev/null
    done
  } > "${OUT}/container_env.txt" 2>/dev/null || true
fi

# ── 3. the dashboard ────────────────────────────────────────────────────────
# TERM first and a moment to close the port; a dashboard killed with -9 can
# leave the socket in TIME_WAIT and the next run cannot bind it.
if [ -f "${STATE}/dashboard.pid" ]; then
  pid="$(cat "${STATE}/dashboard.pid" 2>/dev/null)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null
    for _ in 1 2 3 4 5; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 1
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -9 "$pid" 2>/dev/null
      say "dashboard did not exit on TERM; killed (pid ${pid})"
    else
      say "dashboard stopped (pid ${pid})"
    fi
  fi
  rm -f "${STATE}/dashboard.pid"
fi
# A dashboard started by hand, or one whose pidfile was lost, still holds the
# port. Named explicitly rather than by a broad pattern — `pkill -f python`
# here would take out anything else the user is running.
leftover="$(pgrep -f "benchmark/live/serve.py" 2>/dev/null | tr '\n' ' ')"
if [ -n "${leftover// /}" ]; then
  say "another serve.py is running: ${leftover}"
  say "  stop it with:  kill ${leftover}"
fi

# ── 4. the stack ────────────────────────────────────────────────────────────
if [ "$KEEP_UP" = "1" ]; then
  say "containers left UP (--keep-up).  bash stop.sh   again to tear down"
elif [ "$VOLUMES" = "1" ]; then
  # -v is the default, matching every other teardown in this project. Once a
  # run is captured its redis state has no further use, and MODEL_DIR is not a
  # volume anyway (H.111), so the checkpoint dies with the container either
  # way — the only thing -v adds is dropping redis.
  say "docker compose down -v --remove-orphans"
  docker compose down -v --remove-orphans 2>&1 | sed 's/^/  /'
else
  say "docker compose down --remove-orphans  (--keep-volumes: redis kept)"
  docker compose down --remove-orphans 2>&1 | sed 's/^/  /'
fi

# Did it actually go? `docker compose down` can report success while a
# container lingers, and the whole point of this script is that nothing is
# left running.
left="$(docker compose ps -q 2>/dev/null | grep -c . || true)"
if [ "${left:-0}" -gt 0 ]; then
  say "WARNING: ${left} container(s) still present after teardown:"
  docker compose ps 2>/dev/null | sed 's/^/    /'
  say "  they survived \`docker compose down -v --remove-orphans\`, so"
  say "  something is holding them: check \`docker ps\` and the daemon."
else
  say "all containers stopped"
fi

# ── 5. analyse what was captured ────────────────────────────────────────────
if [ "$CAPTURED" = "1" ] && [ -n "$PY" ]; then
  phase "analysis"
  RECV="${VEHICLES:-}"
  # analyse_sweep counts 'Initialising benign vehicle' lines when --receivers is
  # omitted. Passing the real fleet size is better, and GUESSING it would be
  # worse than omitting it: the receiver count is the denominator of every
  # per-class detection rate.
  if [ -n "$RECV" ]; then
    "$PY" benchmark/analyse_sweep.py --log "${OUT}/${TAG}.log" --receivers "$RECV" \
      > "${OUT}/ANALYSIS.txt" 2>&1 || say "  analyse_sweep exited non-zero"
    "$PY" benchmark/analyse_sweep.py --log "${OUT}/${TAG}.log" --receivers "$RECV" \
      --json "${OUT}/analysis.json" > /dev/null 2>&1 || true
  else
    "$PY" benchmark/analyse_sweep.py --log "${OUT}/${TAG}.log" \
      > "${OUT}/ANALYSIS.txt" 2>&1 || say "  analyse_sweep exited non-zero"
  fi
  docker compose config > "${OUT}/compose.config.yml" 2>/dev/null || true
  echo
  # An EXCERPT, and it says so. `sed -n '1,45p'` cut the report at line 45
  # wherever that fell, which was regularly immediately after a heading or a
  # !!!! rule — so the console showed a section title with nothing under it and
  # then went straight on to the artifact list. That reads as a bug in the
  # analyser rather than as a page break.
  #
  # Two changes: back off any trailing heading, rule or blank so the excerpt
  # never ends on a promise it does not keep, and state how much was left out.
  ANALYSIS_HEAD=45
  atotal=$(wc -l < "${OUT}/ANALYSIS.txt" 2>/dev/null || echo 0)
  if [ "${atotal:-0}" -le "$ANALYSIS_HEAD" ]; then
    cat "${OUT}/ANALYSIS.txt" 2>/dev/null
  else
    head -n "$ANALYSIS_HEAD" "${OUT}/ANALYSIS.txt" 2>/dev/null | awk -v tot="$atotal" '
      { buf[NR] = $0 }
      END {
        last = NR
        while (last > 0) {
          l = buf[last]
          if (l ~ /^[[:space:]]*$/)                  { last--; continue }  # blank
          if (l ~ /^[[:space:]]*[=!*_-]+[[:space:]]*$/) { last--; continue }  # a rule
          if (l ~ /:[[:space:]]*$/)                  { last--; continue }  # "Heading:"
          if (l ~ /^[[:space:]]*\[[^]]+\][^0-9]*$/)  { last--; continue }  # "[tier] blurb"
          break
        }
        for (i = 1; i <= last; i++) print buf[i]
        printf("\n  ... excerpt ends here; %d more lines in ANALYSIS.txt\n",
               tot - last)
      }'
  fi
  phase "artifacts"
  say "artifacts in ${OUT}"
  echo "    RUN_INFO.txt        what was asked for"
  echo "    ${TAG}.log          the capture, -t timestamps"
  echo "    ANALYSIS.txt        analyse_sweep, human readable"
  echo "    analysis.json       the same numbers, machine readable"
  echo "    container_env.txt   what the containers actually received"
  echo "    compose.config.yml  what compose thought it was passing"
  echo
  # Follows --out. The old line always named benchmark/results/collected,
  # which is wrong the moment a run is written anywhere else.
  parent="$(dirname "$OUT")"
  base="$(basename "$OUT")"
  echo "send back:  tar czf ${base}.tar.gz -C ${parent} ${base}"
fi

rm -f "${STATE}/stopping"
say "stopped"
