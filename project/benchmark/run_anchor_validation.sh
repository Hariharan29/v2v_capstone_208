#!/usr/bin/env bash
# run_anchor_validation.sh — the H.117 validating run, start to verdict
# =============================================================================
# ONE command. It preflights, builds, starts the fleet, captures, runs the
# mid-run checks on a schedule, collects WHILE THE STACK IS UP, evaluates the
# pre-registered criterion, and tears down.
#
#     bash benchmark/run_anchor_validation.sh final_anchor_001
#
# Everything lands in benchmark/results/collected/<tag>/, with the periodic
# checks under checks/ as NNN_<name>.txt so they read as a timeline.
#
# WHY A SCRIPT AND NOT A COMMAND LIST
# -----------------------------------
# Four failures in this project's record came from the ORDER of a hand-run
# sequence, not from any single command:
#   * `docker compose down -v` before collecting — the log is discarded, and it
#     is the ONLY metric source (wsl_4v1a_001 came back with a 0-byte log)
#   * a shell-prefix override invisible to the collected config (H.112.5)
#   * a 2-hour run started with a misconfiguration a quick check would have
#     caught (H.112.1 tested the wrong variable for a whole run)
#   * a capture overwritten by re-running the same tag
# Each is prevented below rather than documented.
#
# THE ABORT THAT MATTERS. If no vehicle loads the rehearsal anchor, this stops
# within ANCHOR_DEADLINE_S instead of burning two hours — the most expensive
# failure available here. It POLLS for the anchor rather than sampling once at
# a fixed instant: a single sample is right for exactly one machine and one
# fleet size, and a 20-vehicle fleet does not finish starting in two minutes.
# The same loop also aborts immediately if the containers are gone, so a fleet
# that never started is not reported as an anchor problem.
#
# Owner: benchmark
set -uo pipefail

TAG="${1:-}"
[ -n "$TAG" ] || { echo "usage: bash benchmark/run_anchor_validation.sh <tag>"; exit 2; }

# ── knobs, all overridable from the environment ─────────────────────────────
FLEET="${FLEET:-20}"                 # total FL clients
PENETRATION="${PENETRATION:-0.25}"   # attacker share
DURATION_S="${DURATION_S:-7200}"     # 2 hours
CHECK_EVERY_S="${CHECK_EVERY_S:-600}"
# A 20-vehicle fleet does not finish starting in two minutes: every container
# loads the Stage 1 booster and the Stage 2 TCN, connects to Redis and to the
# FL server, and scans the replay source. The anchor gate below therefore
# POLLS rather than sampling once at a fixed instant — a single sample is only
# ever right for one machine and one fleet size.
FIRST_CHECK_S="${FIRST_CHECK_S:-600}"        # when the first full check file lands
ANCHOR_DEADLINE_S="${ANCHOR_DEADLINE_S:-900}" # give up waiting for the anchor
ANCHOR_POLL_S="${ANCHOR_POLL_S:-30}"
# >= 8 classes or the measurement has no headroom (FINDINGS 31.8). The three
# that collapsed lead the list deliberately: they are what the run is for.
ATTACK_CLASSES="${ATTACK_CLASSES:-accelerationMultiplication,constantPositionOffset,dataReplay,constantSpeedOffset,randomSpeedOffset,randomPositionOffset,feignedBraking,dosAttack,reversedHeading,zeroSpeedReport}"
SKIP_BUILD="${SKIP_BUILD:-0}"
# --no-cache by DEFAULT. A cached layer is exactly how an image ends up without
# the artifact it is supposed to carry: COPY model/ ./model/ reuses its layer
# unless Docker notices the directory changed, and "the build succeeded but the
# image is stale" costs a whole run to discover. Set 0 only to iterate quickly.
BUILD_NO_CACHE="${BUILD_NO_CACHE:-1}"
KEEP_UP="${KEEP_UP:-0}"

OUT="benchmark/results/collected/${TAG}"
CHECKS="${OUT}/checks"
PY="$(command -v python3 || command -v python)"

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { echo; echo "FATAL: $*" >&2; exit 1; }

# ── PREFLIGHT — everything that can be known before spending two hours ──────
say "preflight"
[ -f docker-compose.yml ] || die "run this from project/ (no docker-compose.yml here)"
[ -d "$OUT" ] && die "$OUT already exists. Choose another tag; a captured run is never overwritten."

ANCHOR=$(ls model/stage2_anchor_*.npz 2>/dev/null | head -1)
[ -n "$ANCHOR" ] || die "no model/stage2_anchor_*.npz.
       Build it first, on a machine with the dataset:
           python ids_gbt_tcn/export_anchor_set.py --per-class 64
       Without it every vehicle logs a warning and trains on pseudo-labels
       alone — which is the configuration this run exists to replace."
say "  anchor artifact: $ANCHOR ($(du -h "$ANCHOR" | cut -f1))"

n_att=$("$PY" -c "import math;print(max(1,round($FLEET*$PENETRATION)))")
n_ben=$(( FLEET - n_att ))
krum_floor=$(( n_att + 3 ))
[ "$n_ben" -ge 1 ] || die "penetration $PENETRATION leaves no benign vehicles"
[ "$FLEET" -ge "$krum_floor" ] || die "fleet $FLEET is below Krum's floor of $krum_floor at f=$n_att"

n_classes=$(echo "$ATTACK_CLASSES" | tr ',' '\n' | grep -c .)
[ "$n_classes" -ge 8 ] || die "only $n_classes attack classes.
       A run presenting fewer than 8 CANNOT answer the question: a model
       collapsed onto exactly the classes presented and one that discriminates
       all sixteen emit identical output (FINDINGS 31.8)."

cores=$(nproc 2>/dev/null || echo "?")
say "  fleet ${FLEET} = ${n_ben} benign + ${n_att} attackers, KRUM_F=${n_att} (floor ${krum_floor})"
say "  ${n_classes} attack classes, ${DURATION_S}s, host cores: ${cores}"
if [ "$cores" != "?" ] && [ "$FLEET" -gt "$cores" ]; then
  echo "  WARNING: ${FLEET} vehicles on ${cores} cores. Vehicles are capped at"
  echo "           cpus 1.0, so an oversubscribed host measures the MACHINE,"
  echo "           not the detector (FINDINGS 7.2)."
fi

mkdir -p "$CHECKS"
{
  echo "tag            ${TAG}"
  echo "started        $(date -Is 2>/dev/null || date)"
  echo "fleet          ${FLEET} (${n_ben} benign + ${n_att} attackers)"
  echo "krum_f         ${n_att}   floor ${krum_floor}"
  echo "duration_s     ${DURATION_S}"
  echo "attack_classes ${ATTACK_CLASSES}"
  echo "anchor         ${ANCHOR}"
  echo "host_cores     ${cores}"
  echo
  echo "PRE-REGISTERED CRITERION (FINDINGS 31.10, fixed before this run):"
  echo "  effective output labels >= 8   (every trained run to date: 3.9-5.4)"
  echo "  the three collapsed classes recovered above 50% exact"
  echo "  overall exact naming above the collapsed 53.3%"
  echo "  detection precision >= 0.999, zero replay discards"
  echo "  CEILING is the frozen run, 75.4% exact — this restores, never exceeds"
} > "${OUT}/RUN_PLAN.txt"
cat "${OUT}/RUN_PLAN.txt"

# ── BUILD ───────────────────────────────────────────────────────────────────
if [ "$SKIP_BUILD" = "1" ]; then
  say "build SKIPPED (SKIP_BUILD=1) — the image must already carry the anchor"
else
  if [ "$BUILD_NO_CACHE" = "1" ]; then
    BUILD_FLAGS="--no-cache"
    say "building --no-cache (the anchor ships in the image via COPY model/)"
    say "  this rebuilds every layer including torch — expect 10-25 minutes"
  else
    BUILD_FLAGS=""
    say "building WITH CACHE (BUILD_NO_CACHE=0) — verify the image carries the anchor"
  fi
  build_t0=$(date +%s)
  # shellcheck disable=SC2086
  docker compose build $BUILD_FLAGS > "${OUT}/build.log" 2>&1 \
    || die "build failed — see ${OUT}/build.log"
  say "  built in $(( $(date +%s) - build_t0 ))s"
fi

# ── START ───────────────────────────────────────────────────────────────────
# Passed inline, not written into .env: .env is the operator's file and this
# script must not edit it. container_env.txt (H.112.5) records what each
# process actually received, which is what a shell prefix would otherwise hide.
say "starting fleet"
ATTACK_MODE="$ATTACK_CLASSES" \
MIN_FIT_CLIENTS="$FLEET" MIN_AVAIL_CLIENTS="$FLEET" KRUM_F="$n_att" \
  docker compose up -d --scale vehicle="$n_ben" --scale attacker="$n_att" \
  > "${OUT}/up.log" 2>&1 || die "compose up failed — see ${OUT}/up.log"

cleanup() {
  if [ "$KEEP_UP" != "1" ]; then
    say "tearing down"
    docker compose down -v --remove-orphans >> "${OUT}/down.log" 2>&1 || true
  else
    say "KEEP_UP=1 — stack left running"
  fi
}

say "attaching capture"
bash benchmark/live_capture.sh start "$TAG" >> "${OUT}/capture.log" 2>&1 \
  || { cleanup; die "live_capture start failed — see ${OUT}/capture.log"; }

# ── MID-RUN CHECKS ──────────────────────────────────────────────────────────
# Each writes its own file so the timeline survives; the first one can ABORT.
check_n=0
run_check() {
  check_n=$(( check_n + 1 ))
  local f
  f="$(printf '%s/%03d_t%05ds.txt' "$CHECKS" "$check_n" "${1:-0}")"
  {
    echo "=== elapsed ${1:-0}s / ${DURATION_S}s  ($(date -Is 2>/dev/null || date))"
    echo
    echo "--- anchor reaching the training batches (THE thing to watch) ---"
    docker compose logs --tail 20000 2>/dev/null \
      | grep -oE "anchor=[0-9]+ classes=[0-9]+" | sort | uniq -c | tail -12
    echo
    echo "--- anchor loaded, per vehicle ---"
    docker compose logs 2>/dev/null | grep -c "Rehearsal anchor loaded" \
      | sed 's/^/  vehicles reporting a loaded anchor: /'
    docker compose logs 2>/dev/null | grep -m1 "Rehearsal anchor loaded" || true
    echo
    echo "--- FL progress ---"
    docker compose logs --tail 40000 2>/dev/null \
      | grep -cE "\[Strategy\] Round [0-9]+:" | sed 's/^/  round events seen: /'
    docker compose logs --tail 40000 2>/dev/null \
      | grep -oE "\[Krum\] Round [0-9]+: SELECTED" | wc -l \
      | sed 's/^/  krum selections:   /'
    echo
    echo "--- verdicts and false positives so far ---"
    docker compose logs --tail 60000 2>/dev/null \
      | grep -cE "\[IDS\] sender=" | sed 's/^/  verdict lines: /'
    echo
    echo "--- resource health (a starved fleet measures the machine) ---"
    docker stats --no-stream 2>/dev/null | head -12
    echo
    echo "--- container state ---"
    for c in $(docker compose ps -aq 2>/dev/null); do
      docker inspect -f '{{.Name}} OOMKilled={{.State.OOMKilled}} Restarts={{.RestartCount}} Status={{.State.Status}}' "$c" 2>/dev/null
    done
  } > "$f" 2>&1
  say "  check ${check_n} -> ${f}"
}

# ── THE GATE ────────────────────────────────────────────────────────────────
# Poll for the anchor rather than sampling once. A fixed instant is right for
# exactly one machine and one fleet size; a deadline is right for all of them,
# and it also reports success as soon as it happens instead of at a wall clock.
say "waiting for vehicles to load the anchor (deadline ${ANCHOR_DEADLINE_S}s)"
elapsed=0
loaded=0
while [ "$elapsed" -lt "$ANCHOR_DEADLINE_S" ]; do
  sleep "$ANCHOR_POLL_S"
  elapsed=$(( elapsed + ANCHOR_POLL_S ))
  loaded=$(docker compose logs 2>/dev/null | grep -c "Rehearsal anchor loaded")
  if [ "${loaded:-0}" -ge 1 ]; then
    say "  anchor loaded by ${loaded} vehicle(s) at t+${elapsed}s"
    break
  fi
  # A container that died is a different problem, and waiting out the deadline
  # would hide it behind the wrong error message.
  if [ -z "$(docker compose ps -q 2>/dev/null)" ]; then
    run_check "$elapsed"
    bash benchmark/live_capture.sh stop "$TAG" >> "${OUT}/capture.log" 2>&1 || true
    cleanup
    die "no containers are running at t+${elapsed}s — the fleet did not start.
       See ${OUT}/up.log and the check file just written."
  fi
  say "  t+${elapsed}s: not yet (${ANCHOR_DEADLINE_S}s deadline)"
done

if [ "${loaded:-0}" -lt 1 ]; then
  echo
  echo "  !! No vehicle logged 'Rehearsal anchor loaded' within ${ANCHOR_DEADLINE_S}s."
  docker compose logs 2>/dev/null | grep -m3 "no anchor artifact found" || true
  run_check "$elapsed"
  bash benchmark/live_capture.sh stop "$TAG" >> "${OUT}/capture.log" 2>&1 || true
  cleanup
  die "aborting at t+${elapsed}s rather than burning ${DURATION_S}s.
       Check CONTINUAL_ANCHOR_ENABLED, and that the image was rebuilt AFTER
       model/stage2_anchor_*.npz was created (a cached COPY layer is the usual
       cause — this script builds --no-cache by default for that reason).
       Raise ANCHOR_DEADLINE_S if this fleet simply starts slowly."
fi

# The first full check file. If polling already ran past it, write it now
# rather than sleeping toward a moment that has passed.
if [ "$elapsed" -lt "$FIRST_CHECK_S" ]; then
  sleep $(( FIRST_CHECK_S - elapsed ))
  elapsed=$FIRST_CHECK_S
fi
run_check "$elapsed"
while [ "$elapsed" -lt "$DURATION_S" ]; do
  step=$(( DURATION_S - elapsed )); [ "$step" -gt "$CHECK_EVERY_S" ] && step=$CHECK_EVERY_S
  sleep "$step"
  elapsed=$(( elapsed + step ))
  run_check "$elapsed"
done

# ── COLLECT, WHILE THE STACK IS STILL UP ────────────────────────────────────
say "stopping capture and collecting (stack still UP — this is the point)"
bash benchmark/live_capture.sh stop "$TAG" >> "${OUT}/capture.log" 2>&1 \
  || say "  WARNING: live_capture stop reported a problem; continuing to collect"

# live_capture invokes collect_run.sh itself; if that did not land, do it here.
if [ ! -s "${OUT}/${TAG}.log" ]; then
  say "  collect_run.sh did not produce the log; running it directly"
  bash benchmark/collect_run.sh "$TAG" >> "${OUT}/collect.log" 2>&1 || true
fi

LOG="${OUT}/${TAG}.log"
if [ ! -s "$LOG" ]; then
  for cand in "${OUT}/${TAG}.live.log" "benchmark/results/live/${TAG}.live.log"; do
    [ -s "$cand" ] && { LOG="$cand"; break; }
  done
fi
[ -s "$LOG" ] || { cleanup; die "no usable log was captured — nothing to analyse"; }
say "  log: ${LOG} ($(wc -l < "$LOG") lines)"

# ── ANALYSE, then the VERDICT ───────────────────────────────────────────────
say "analysing"
"$PY" benchmark/analyse_sweep.py  --log "$LOG" > "${OUT}/analysis.txt"      2>&1 || true
"$PY" benchmark/naming_drift.py   --log "$LOG" --buckets 8 > "${OUT}/naming_drift.txt" 2>&1 || true
"$PY" benchmark/anchor_criterion.py --log "$LOG" > "${OUT}/VERDICT.txt"     2>&1
rc=$?

echo
cat "${OUT}/VERDICT.txt"
echo
say "artifacts in ${OUT}"
echo "    VERDICT.txt        the pre-registered pass/fail"
echo "    analysis.txt       the standard per-class table"
echo "    naming_drift.txt   output-space collapse + the round axis"
echo "    checks/            the mid-run timeline"
echo
echo "send back:  tar czf ${TAG}.tar.gz -C benchmark/results/collected ${TAG}"

cleanup
say "done (criterion exit ${rc}: 0 PASS / 1 FAIL / 2 INCONCLUSIVE)"
exit "$rc"
