#!/usr/bin/env bash
# run_with_dashboard.sh — a validation run with the LIVE dashboard beside it
# =============================================================================
#     bash benchmark/run_with_dashboard.sh det_v2
#     bash benchmark/run_with_dashboard.sh anchor_v2 --anchor
#
# Runs one of the validation scripts UNCHANGED and wraps it in the observability
# layer: a follower that keeps appending container logs to one file, and the
# dashboard tailing that file with the BSM subscriber attached so the map has
# positions. The dashboard is left running afterwards so the finished run can be
# browsed tab by tab.
#
# WHY IT WRAPS RATHER THAN REIMPLEMENTS. `run_detector_validation.sh` carries
# the pre-registered criterion and the gates; a second copy of that logic here
# would be a second thing to keep correct, and the last two defects in this
# project were both a second copy disagreeing with the first.
#
# THE ONE THING THAT NEEDED SOLVING. A multi-cell run tears the stack down
# between cells, so `docker compose logs -f` exits there. A single
# follower would stop at the first teardown and the dashboard would go STALE
# for the rest of the run. The follower below therefore RE-ATTACHES in a loop,
# appending to the same file, so the dashboard sees one continuously growing
# log across both cells.
#
# The map needs Redis, which compose publishes on 6379, and the BSM keys, which
# are already in the repo. Positions are claimed by senders and are NOT ground
# truth — the map says so itself.
#
# Owner: benchmark
set -uo pipefail

TAG="${1:-}"
[ -n "$TAG" ] || { echo "usage: bash benchmark/run_with_dashboard.sh <tag> [--anchor]"; exit 2; }
shift
MODE="detector"
for a in "$@"; do [ "$a" = "--anchor" ] && MODE="anchor"; done

PORT="${DASH_PORT:-8099}"
BIND="${DASH_BIND:-127.0.0.1}"
SUBSCRIBE="${DASH_SUBSCRIBE:-1}"
KEEP_ALIVE_S="${KEEP_ALIVE_S:-1800}"
PY="$(command -v python3 || command -v python)"

OUT="benchmark/results/collected/${TAG}"
LIVEDIR="benchmark/results/live"
LIVE_LOG="${LIVEDIR}/${TAG}.live.log"
STOP="${LIVEDIR}/${TAG}.stop"

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { echo; echo "FATAL: $*" >&2; exit 1; }

[ -f docker-compose.yml ] || die "run this from project/"
# The validation script owns the no-clobber rule for its own directory; this
# one only has to avoid reusing a live log, which would interleave two runs.
[ -s "$LIVE_LOG" ] && die "${LIVE_LOG} already exists and is not empty.
       Move it aside or choose another tag."
mkdir -p "$LIVEDIR"
rm -f "$STOP"
: > "$LIVE_LOG"

# ── the follower ────────────────────────────────────────────────────────────
# Re-attaches across teardowns. `-t` since Fix D, so the dashboard's replay
# pacing and analyse_sweep read the same nanosecond timestamps (FINDINGS 30).
follow() {
  while [ ! -f "$STOP" ]; do
    docker compose logs -f -t --no-color >> "$LIVE_LOG" 2>/dev/null || true
    [ -f "$STOP" ] && break
    sleep 2
  done
}
follow &
FOLLOW_PID=$!
say "follower attached -> ${LIVE_LOG}"

# ── the dashboard ───────────────────────────────────────────────────────────
SUB_FLAG="--no-subscribe"
[ "$SUBSCRIBE" = "1" ] && SUB_FLAG="--subscribe"
"$PY" benchmark/live/serve.py --live "$LIVE_LOG" --bind "$BIND" --port "$PORT" \
  $SUB_FLAG --redis-host 127.0.0.1 > "${LIVEDIR}/${TAG}.dashboard.log" 2>&1 &
DASH_PID=$!
sleep 3
if ! kill -0 "$DASH_PID" 2>/dev/null; then
  touch "$STOP"; wait "$FOLLOW_PID" 2>/dev/null
  die "the dashboard exited immediately — see ${LIVEDIR}/${TAG}.dashboard.log"
fi
say "dashboard on http://${BIND}:${PORT}  (pid ${DASH_PID})"
[ "$BIND" = "127.0.0.1" ] && say "  (local only; DASH_BIND=0.0.0.0 to reach it from another machine)"

cleanup() {
  touch "$STOP"
  kill "$FOLLOW_PID" 2>/dev/null
  say "follower stopped"
}

# ── the run itself, unchanged ───────────────────────────────────────────────
if [ "$MODE" = "anchor" ]; then
  say "running run_anchor_validation.sh"
  bash benchmark/run_anchor_validation.sh "$TAG"
else
  say "running run_detector_validation.sh"
  bash benchmark/run_detector_validation.sh "$TAG"
fi
rc=$?
cleanup

# The follower is gone, so the dashboard's source stops growing and the page
# settles into FINISHED rather than STALE — the H.106 distinction.
echo
say "validation exited ${rc}"
[ -d "$OUT" ] && say "artifacts in ${OUT}"
say "dashboard still serving http://${BIND}:${PORT} for ${KEEP_ALIVE_S}s"
say "  browse the tabs, then Ctrl-C — or: kill ${DASH_PID}"
echo
echo "send back:  tar czf ${TAG}.tar.gz -C benchmark/results/collected ${TAG}"
echo "            (and ${LIVE_LOG} if the dashboard itself misbehaved)"

trap 'kill "$DASH_PID" 2>/dev/null; exit '"$rc" INT TERM
sleep "$KEEP_ALIVE_S" &
wait $! 2>/dev/null
kill "$DASH_PID" 2>/dev/null
exit "$rc"
