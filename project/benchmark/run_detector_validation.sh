#!/usr/bin/env bash
# run_detector_validation.sh — validate the H.121 FL outlier rule, one 15-min cell
# =============================================================================
#     bash benchmark/run_detector_validation.sh det_v1
#
# ~15 minutes of runtime plus one build. Deliberately much shorter than the
# anchor run, because it is a DIFFERENT KIND of check: the rule was chosen on
# 2,801 archived rounds (H.120), so the false-accusation RATE is already
# measured. What is unproven is that the shipped implementation does what the
# rule says.
#
# ONE CELL: 15 min, 20 clients / 5 attackers — conformance + recall at 25%.
#
# The detector needs no attack classes, no campaign cycling and no naming: it
# reads Krum scores, which every round produces. That is why 15 minutes is
# enough where the anchor run needed two hours.
#
# THE CLEAN-FLEET CELL IS GONE, AND IT IS NOT COMING BACK (H.130).
# A second cell ran 20 benign / 0 attackers to remove H.120's approximation:
# its honest-fleet figures were SIMULATED by deleting poisoner scores from each
# round, and real Krum scores come from ALL pairwise distances, so an honest
# fleet is not the same scores minus five.
#
# It was INCONCLUSIVE all three times it ran (det_v1, det_v2, dash_v1), and the
# reason is structural, not flaky. With no attackers there is no attack
# traffic, so no vehicle's IDS reaches a confident Stage 2 verdict, so nothing
# enters a replay buffer, so EVERY client abstains and Krum never scores. No
# scores means no detector lines and nothing to diff. dash_v1: 4/4 rounds
# VACUOUS.
#
# So H.120's simulated honest-fleet figures STAND PERMANENTLY, and this harness
# cannot improve on them. What partially replaces the cell is cell A's own
# benign population — in dash_v1, 2,460 benign client-rounds with ZERO false
# flags. Those are real Krum scores from a real fleet; what they are not is a
# fleet with no poisoners in the score vector.
#
# Removed rather than left failing: a cell that fails every time teaches a
# reader to ignore a failing cell. Do not re-add it without first making an
# idle vehicle contribute training windows, which is a change to the replay
# buffer, not to this script.
#
# Owner: benchmark
set -uo pipefail

TAG="${1:-}"
[ -n "$TAG" ] || { echo "usage: bash benchmark/run_detector_validation.sh <tag>"; exit 2; }

FLEET="${FLEET:-20}"
ATTACKERS_A="${ATTACKERS_A:-5}"
DUR_A="${DUR_A:-900}"     # 15 min
SKIP_BUILD="${SKIP_BUILD:-0}"
# How long to wait before checking that the detector logged its rule. A knob
# rather than a literal so the test suite can exercise this gate for real
# instead of asserting on its source (H.121.5 — the gate shipped broken because
# nothing ever ran it).
RULE_WAIT_S="${RULE_WAIT_S:-60}"
RULE="${FL_ATTACK_RULE:-median_mad}"
MAD="${FL_ATTACK_MAD_MULT:-5.0}"
PY="$(command -v python3 || command -v python)"

OUT="benchmark/results/collected/${TAG}"
say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { echo; echo "FATAL: $*" >&2; exit 1; }

[ -f docker-compose.yml ] || die "run this from project/"
[ -d "$OUT" ] && die "$OUT exists — a captured run is never overwritten."
mkdir -p "$OUT"

{
  echo "tag        ${TAG}"
  echo "started    $(date -Is 2>/dev/null || date)"
  echo "rule       ${RULE}   mad_mult=${MAD}"
  echo "cell A     ${FLEET} clients / ${ATTACKERS_A} attackers, ${DUR_A}s"
  echo "           (single cell — the clean-fleet cell is structurally"
  echo "            unobtainable from this harness, H.130)"
  echo
  echo "PRE-REGISTERED (H.121, fixed before the run):"
  echo "  threshold recomputes from the logged scores: 0 mismatches"
  echo "  flag COUNT matches the recomputed rule:      0 mismatches"
  echo "  every poisoner flagged, first flag within 10 rounds"
  echo "  single-round false-flag rate within 2x the offline 0.54%,"
  echo "    measured on cell A's OWN benign population"
  echo
  echo "The RATE itself is sourced from H.120's 2,801 archived rounds. These"
  echo "cells establish conformance, not a new rate estimate."
} > "${OUT}/RUN_PLAN.txt"
cat "${OUT}/RUN_PLAN.txt"

if [ "$SKIP_BUILD" = "1" ]; then
  say "build skipped"
else
  say "building --no-cache"
  docker compose build --no-cache > "${OUT}/build.log" 2>&1 \
    || die "build failed — see ${OUT}/build.log"
fi

run_cell() {   # run_cell <name> <benign> <attackers> <krum_f> <duration>
  local name="$1" benign="$2" att="$3" kf="$4" dur="$5"
  local clients=$(( benign + att ))
  say "cell ${name}: ${benign} benign + ${att} attacker(s), KRUM_F=${kf}, ${dur}s"
  FL_ATTACK_RULE="$RULE" FL_ATTACK_MAD_MULT="$MAD" \
  MIN_FIT_CLIENTS="$clients" MIN_AVAIL_CLIENTS="$clients" KRUM_F="$kf" \
    docker compose up -d --scale vehicle="$benign" --scale attacker="$att" \
    > "${OUT}/up_${name}.log" 2>&1 || { docker compose down -v --remove-orphans >/dev/null 2>&1; \
      die "compose up failed for cell ${name} — see ${OUT}/up_${name}.log"; }

  # The rule must be visible in the log or nothing downstream can be trusted.
  #
  # COUNTED, never `grep -q`. Under `set -o pipefail` a `grep -q` exits the
  # moment it matches, the producer takes SIGPIPE, and the PIPELINE reports 141
  # — so `if ! ...` fires on a SUCCESSFUL match. That aborted the first det_v1
  # run 8 seconds after the server had logged exactly the line being looked
  # for. `grep -c` reads its input to the end and exits 0.
  sleep "$RULE_WAIT_S"
  local seen
  seen=$(docker compose logs 2>/dev/null | grep -c "FLAttackDetector] Initialised: rule=" || true)
  if [ "${seen:-0}" -eq 0 ]; then
    docker compose logs > "${OUT}/${TAG}_${name}.log" 2>&1 || true
    docker compose down -v --remove-orphans >/dev/null 2>&1
    local n_srv
    n_srv=$(docker compose logs 2>/dev/null | grep -c "v2v_fl_server" || true)
    die "cell ${name}: the detector never logged its rule (fl_server lines seen:
       ${n_srv}). If that count is 0 the server has not started yet — raise the
       wait. If it is non-zero the image is stale (rebuild) or FL_ATTACK_RULE
       did not reach the fl_server; check container_env.txt, not compose
       config, which renders at collect time (H.112.5)."
  fi
  say "  rule confirmed in the log; running"
  sleep $(( dur - RULE_WAIT_S ))

  docker compose logs -t --no-color > "${OUT}/${TAG}_${name}.log" 2>&1 || true
  say "  captured $(wc -l < "${OUT}/${TAG}_${name}.log") lines"
  docker compose down -v --remove-orphans >> "${OUT}/down.log" 2>&1 || true
}

run_cell A "$(( FLEET - ATTACKERS_A ))" "$ATTACKERS_A" "$ATTACKERS_A" "$DUR_A"

say "evaluating"
"$PY" benchmark/detector_conformance.py --log "${OUT}/${TAG}_A.log" --attackers "$ATTACKERS_A" \
  > "${OUT}/VERDICT_A.txt" 2>&1; ra=$?
"$PY" benchmark/detector_rule_compare.py --log "${OUT}/${TAG}_A.log" \
  --clients "$FLEET" --attackers "$ATTACKERS_A" > "${OUT}/rule_compare_A.txt" 2>&1 || true

echo; cat "${OUT}/VERDICT_A.txt"
echo
say "artifacts in ${OUT}"
echo "send back:  tar czf ${TAG}.tar.gz -C benchmark/results/collected ${TAG}"
say "done (exit ${ra})"
exit "$ra"
