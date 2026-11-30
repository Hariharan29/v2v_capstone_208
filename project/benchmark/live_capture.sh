#!/usr/bin/env bash
# live_capture.sh — follow a running fleet's logs to a file, collect on stop
# =============================================================================
# WHY. A hand-started run captures its log only at the end, with
# `docker compose logs`. If the stack is torn down first, that command returns
# NOTHING — measured: the wsl_4v1a_001 run's post-run dump was 0 bytes and the
# only surviving copy was a follower someone had started by hand. A 45-minute
# run should not depend on remembering to do that.
#
# So: `start` attaches a follower that writes continuously, and `stop` kills it
# and immediately runs `collect_run.sh` — WHILE THE STACK IS STILL UP, which is
# the whole point. Tear down afterwards.
#
#     bash benchmark/live_capture.sh start  wsl_4v1a_nocontinual
#     ... run the fleet ...
#     bash benchmark/live_capture.sh stop   wsl_4v1a_nocontinual
#     docker compose down -v --remove-orphans   # only now
#
# `-t` IS ON, and both halves of that change are in place (Fix D).
# FINDINGS 30.5 decided nanosecond capture for all future runs. `-t` ALONE
# would have changed nothing: `RE_TS` had no fractional group, and its  guard
# does not even match inside an RFC3339 prefix, so a `-t` log parsed exactly as
# before. The parser was widened in the same change (`analyse_sweep.line_times`,
# the one timestamp implementation) and `docker compose logs -t` was verified on
# the fleet host to emit 9 fractional digits, not a truncated stamp (H.112.6).
#
# Logs captured BEFORE this change carry whole seconds and are unaffected: the
# parser picks its mode per file, so old captures still read as HH:MM:SS and
# every recorded number stands. FINDINGS 30's ~0.7 pp of ordering ambiguity
# applies to those, and not to anything captured from here on.
#
# Owner: benchmark
set -uo pipefail

# Seam for tests: the follower command is overridable so the script can be
# exercised with no Docker daemon present.
CAPTURE_CMD="${LIVE_CAPTURE_CMD:-docker compose logs -f -t --no-color}"
OUTDIR="${LIVE_CAPTURE_DIR:-benchmark/results/live}"
COLLECT="${LIVE_CAPTURE_COLLECT:-benchmark/collect_run.sh}"

ACTION="${1:-}"
TAG="${2:-}"
shift 2 2>/dev/null || true
NO_COLLECT=0
for a in "$@"; do
  [ "$a" = "--no-collect" ] && NO_COLLECT=1
done

usage() {
  echo "usage: bash benchmark/live_capture.sh {start|stop|status} <tag> [--no-collect]"
  echo
  echo "  start   attach a follower writing ${OUTDIR}/<tag>.live.log"
  echo "  stop    kill it, then run collect_run.sh WHILE THE STACK IS UP"
  echo "  status  is a follower attached, and how much has it captured"
  exit 2
}
[ -n "$ACTION" ] && [ -n "$TAG" ] || usage

LOG="${OUTDIR}/${TAG}.live.log"
PIDFILE="${OUTDIR}/${TAG}.pid"

_alive() {  # _alive <pid>
  [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null
}

_pid() {
  [ -f "$PIDFILE" ] && cat "$PIDFILE" 2>/dev/null || true
}

_stack_up() {
  [ -n "$(docker compose ps -q 2>/dev/null)" ]
}

case "$ACTION" in

  start)
    mkdir -p "$OUTDIR"
    pid="$(_pid)"
    if _alive "$pid"; then
      echo "REFUSING: a capture for '${TAG}' is already running (pid ${pid})."
      echo "  stop it first, or choose another tag."
      exit 1
    fi
    [ -f "$PIDFILE" ] && { echo "  (clearing a stale pidfile from pid ${pid:-?})"; rm -f "$PIDFILE"; }

    # Never silently overwrite a captured run. Losing a 45-minute log to a
    # repeated command is the same failure this script exists to prevent.
    if [ -s "$LOG" ]; then
      echo "REFUSING: ${LOG} already exists and is not empty"
      echo "  ($(wc -l < "$LOG") lines). Move it aside or choose another tag."
      exit 1
    fi

    if ! _stack_up; then
      echo "  WARNING: no containers appear to be running."
      echo "  WARNING: the follower will attach anyway and capture nothing"
      echo "  WARNING: until the fleet starts."
    fi

    nohup $CAPTURE_CMD > "$LOG" 2>&1 &
    pid=$!
    disown 2>/dev/null || true
    echo "$pid" > "$PIDFILE"
    sleep 1
    if ! _alive "$pid"; then
      echo "FAILED: the follower exited immediately. First lines of ${LOG}:"
      head -5 "$LOG" 2>/dev/null | sed 's/^/    /'
      rm -f "$PIDFILE"
      exit 1
    fi
    echo "capturing -> ${LOG}  (pid ${pid})"
    echo "stop with:  bash benchmark/live_capture.sh stop ${TAG}"
    ;;

  stop)
    pid="$(_pid)"
    if _alive "$pid"; then
      kill "$pid" 2>/dev/null || true
      # Not a child of THIS shell, so `wait` does not apply — poll instead.
      for _ in 1 2 3 4 5 6 7 8 9 10; do
        _alive "$pid" || break
        sleep 0.3
      done
      _alive "$pid" && kill -9 "$pid" 2>/dev/null || true
      echo "follower stopped (pid ${pid})"
    else
      echo "no live follower for '${TAG}'${pid:+ (pid $pid already gone)}"
    fi
    rm -f "$PIDFILE"

    if [ -s "$LOG" ]; then
      echo "captured $(wc -l < "$LOG") lines -> ${LOG}"
    else
      echo "  !! WARNING: ${LOG} is empty. Was the fleet running?"
    fi

    if [ "$NO_COLLECT" = "1" ]; then
      echo "(--no-collect: skipping collect_run.sh)"
      exit 0
    fi

    # THE POINT OF THIS SCRIPT. collect_run.sh takes the post-run dump, the
    # rendered config, the image ids and the OOM state — all of which need the
    # stack to still EXIST. Running it here, before teardown, is what stops a
    # run arriving as a 0-byte log.
    if ! _stack_up; then
      echo
      echo "  !! WARNING: the stack is already down."
      echo "  !! collect_run.sh cannot recover the post-run dump, the image ids"
      echo "  !! or the OOM state. The follower's copy above is all there is."
    fi
    echo
    echo "running ${COLLECT} ${TAG} ..."
    bash "$COLLECT" "$TAG" || echo "(collect_run.sh reported a problem — see above)"
    echo
    echo "NOW you can tear down:  docker compose down -v --remove-orphans"
    ;;

  status)
    pid="$(_pid)"
    if _alive "$pid"; then
      echo "capturing (pid ${pid}) -> ${LOG}"
    else
      echo "not capturing${pid:+ (stale pidfile, pid $pid gone)}"
    fi
    if [ -f "$LOG" ]; then
      echo "  ${LOG}: $(wc -l < "$LOG") lines, $(du -h "$LOG" | cut -f1)"
    else
      echo "  ${LOG}: does not exist yet"
    fi
    _stack_up && echo "  stack: up" || echo "  stack: down"
    ;;

  *) usage ;;
esac
