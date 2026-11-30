#!/usr/bin/env bash
# ============================================================================
# run_penetration_sweep.sh — Phase 9, Paper 1 (FL-TP) fleet experiments
# ============================================================================
# Requirements §9 asks for FL-TP-comparable results "under comparable
# attack-penetration sweeps (0.25/0.50/0.75) and comparable vehicle-count
# buckets (4/10/20)".
#
# Those are fleet-level experiments: each data point is a full multi-container
# run at a different attacker ratio and fleet size. They cannot be produced
# from the training artifacts — only by actually running the system.
#
# This script drives them on a machine that has Docker and the replay dataset.
# It does NOT analyse anything; it captures logs. Feed the results to
# benchmark/analyse_sweep.py.
#
# Cost warning: SCENARIOS x PENETRATIONS x FLEETS runs. The default is one
# scenario x 3 x 3 = 9 runs; at DURATION=600 s that is 1.5 h plus build and
# teardown. Sweeping all four scenarios is 36 runs (~6 h). Start with
# DURATION=180 on a single cell to confirm the harness works.
#
# Usage:
#     bash benchmark/run_penetration_sweep.sh            # full sweep, highway_7
#     DURATION=180 FLEETS="4" PENETRATIONS="0.25" bash benchmark/run_penetration_sweep.sh
#     SCENARIOS="highway_7 urban_7" bash benchmark/run_penetration_sweep.sh
#     FLEETS="4 10" PENETRATIONS="0.25 0.5" bash benchmark/run_penetration_sweep.sh
# ============================================================================
set -euo pipefail

cd "$(dirname "$0")/.."

DURATION="${DURATION:-600}"
FLEETS="${FLEETS:-4 10 20}"
PENETRATIONS="${PENETRATIONS:-0.25 0.50 0.75}"
OUT="${OUT:-benchmark/results/sweep}"

# The HOST interpreter. python3 by default: many Linux installs have no bare
# `python`, and under `set -euo pipefail` a failed command substitution aborts
# the run. Defined once and used everywhere below, so the two arithmetic calls
# and the validator cannot drift onto different interpreters.
# Override with PYTHON=/path/to/python if needed.
PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "FATAL: '$PY' not found on PATH. Set PYTHON=<interpreter>." >&2
  exit 1
fi

# H.57: which recorded map(s) to sweep. ONE by default — a sweep is a
# penetration/fleet-size experiment, and adding a third axis multiplies the cost
# without changing the headline result.
#
# highway_7 is the default because it is the only map with BOTH enough
# concurrent traffic to populate a fleet from contemporaneous vehicles AND good
# in-range density. Measured over sampled instants:
#
#     scenario     concurrent senders    pairs within 333 m
#     highway_2            ~3                  56.5%     <- too sparse to fill a fleet
#     highway_7          ~140                  55.4%     <- both
#     urban_2             ~14                  25.4%
#     urban_7            ~285                  19.1%     <- dense traffic, thin connectivity
#
# All 15 attack classes exist on all four maps, so no scenario is blocked for
# any ATTACK_MODE. Connectivity only BINDS when the channel model is enabled
# (V2V_CHANNEL_MODEL=1); with it off, range is never applied and any single
# scenario is equally usable.
SCENARIOS="${SCENARIOS:-highway_7}"

# H.63: which CPU allocation(s) to run each cell under. The 0.50-penetration
# cell discarded 798 messages with `message age 30.3s exceeds +/-30.0s`, and
# whether that is a detector property or a scheduling artefact cannot be
# decided from one allocation. Three answer different questions:
#
#   constrained    docker-compose.yml alone: vehicles capped at cpus 1.0, and
#                  ATTACKERS UNCAPPED (verified in the merged config — the base
#                  file sets no attacker limit). Comparable with every previous
#                  run, so this is the one that speaks to the discards.
#
#   unconstrained  + docker-compose.unconstrained.yml at VEHICLE_CPUS=HOST_CORES.
#                  Detection rates with hardware contention removed. Deliberate
#                  OVERSUBSCRIPTION — every container may ask for the whole
#                  machine, so scheduling is not controlled.
#
#   fairshare      + the same override at HOST_CORES/fleet per container, so
#                  every container has an equal, non-oversubscribed slice. The
#                  honest setting for a penetration sweep: the independent
#                  variable is penetration, not who won the scheduler.
#
# Run all three to compare:  CPU_MODES="constrained unconstrained fairshare"
CPU_MODES="${CPU_MODES:-constrained}"

# Detected, not assumed. A guessed core count in a write-up is worse than none,
# and `nproc` inside this shell is the number the kernel will actually schedule
# across.
HOST_CORES="${HOST_CORES:-$(nproc 2>/dev/null || echo 24)}"

for _m in $CPU_MODES; do
  case "$_m" in
    constrained|unconstrained|fairshare) ;;
    *) echo "FATAL: unknown CPU_MODES entry '$_m'." >&2
       echo "       valid: constrained | unconstrained | fairshare" >&2
       exit 1 ;;
  esac
done
if [ ! -f docker-compose.unconstrained.yml ]; then
  case "$CPU_MODES" in
    *unconstrained*|*fairshare*)
      echo "FATAL: docker-compose.unconstrained.yml is missing, but CPU_MODES" >&2
      echo "       requests a mode that needs it." >&2
      exit 1 ;;
  esac
fi

# ATTACK_MODE is PINNED to a fixed multi-class mix (BUILD_PLAN H.51), not left
# at compose's "random". Two independent reasons, both measured:
#
#   1. FIXED, so cells are comparable. A random draw gives each cell a
#      different class mix, and detection rates vary by class from 0%
#      (timeDelayAttack) to 98% (randomPositionOffset) — a difference between
#      cells would then be measuring the draw, not the penetration.
#
#   2. MULTI-class, so Krum stays meaningful. Pinning ONE class collapses Krum
#      validity to 1-3%: Redis broadcast means every vehicle sees the same
#      attacker messages, so with a narrow mix their replay buffers converge,
#      their updates become near-identical, and Krum ties by construction.
#      Measured: 9 classes -> 49.7% valid, 2 -> 36.3%, 1 -> 1.3-3.1%.
#      The sweep must support an FL claim, so it cannot use a narrow mix.
#
#   3. ONE CLASS PER FAMILY (H.59). Family diversity is what keeps clients'
#      buffers apart, so spending two of four slots on PositionFalsification
#      wastes a slot. This set covers 4 of the 5 families; the fifth is
#      ReplayTiming, whose only member is timeDelayAttack at F1 0.000.
#
# Chosen on measured capability — offline V1 F1 and runtime naming:
#     randomPositionOffset  Position   F1 0.999   runtime 99% exact, 98.3% rate
#     dosAttack             DoS_Sybil  F1 0.999   runtime 98% exact, 88.0% rate
#     reversedHeading       Heading    F1 0.996   (not re-measured since v10)
#     zeroSpeedReport       Speed      F1 0.957   runtime 87% exact
#
# Excludes timeDelayAttack (F1 0.000, 0/119 detected), positionMirroring
# (F1 0.172), suddenConstantSpeed (0% exact naming) and constantPositionOffset
# (F1 0.810 — the previous default's weakest slot, and a second Position class).
ATTACK_MODE="${ATTACK_MODE:-randomPositionOffset,dosAttack,reversedHeading,zeroSpeedReport}"
export ATTACK_MODE

# H.59 — VALIDATE THE CLASS NAMES BEFORE LAUNCHING ANYTHING.
#
# attacker/generator.py's parse_attack_modes() raises ValueError on an unknown
# class, so the attacker container exits at startup — while `docker compose up`
# still prints "Container project-attacker-1  Started". A smoke test was run
# with `reverseHeading` (the real class is `reversedHeading`) and produced a
# clean-looking log containing three benign vehicles, ZERO attack traffic, and
# nothing but false positives.
#
# One typo silently voids a run. On the full sweep that is 1.5 hours. Validate
# here, against the SAME list the attacker validates against, so the two can
# never disagree.
if ! "$PY" -c "
import sys
sys.path.insert(0, '.')
from common.class_taxonomy import CLASS_NAMES, BENIGN_CLASS_NAME
wanted = [m.strip() for m in '''$ATTACK_MODE'''.split(',') if m.strip()]
if wanted == ['random']:
    sys.exit(0)
valid = {c for c in CLASS_NAMES if c != BENIGN_CLASS_NAME}
bad = [m for m in wanted if m not in valid]
if bad:
    print('FATAL: ATTACK_MODE contains unknown class(es): %s' % bad)
    import difflib
    for b in bad:
        near = difflib.get_close_matches(b, valid, n=2, cutoff=0.6)
        if near:
            print('       did you mean: %s ?' % ' or '.join(near))
    print('       valid classes: %s' % ', '.join(sorted(valid)))
    sys.exit(1)
if len(wanted) == 1:
    print('FATAL: ATTACK_MODE pins a SINGLE class (%s).' % wanted[0])
    print('       Measured: 1 class -> 1.3-3.1% Krum validity (78% of rounds')
    print('       TIED). Broadcast makes every client buffer identical, so Krum')
    print('       ties by construction and the result measures ATTACK_MODE, not')
    print('       Byzantine robustness (H.51). Use 2+ classes, ideally 4.')
    sys.exit(1)
print('ATTACK_MODE ok: %d class(es) - %s' % (len(wanted), ', '.join(wanted)))
" ; then
  echo "Aborting before any container is started." >&2
  exit 1
fi

mkdir -p "$OUT"

if ! docker compose version >/dev/null 2>&1; then
  echo "FATAL: 'docker compose' (v2) not available. See SETUP.md section 3." >&2
  exit 1
fi
if [ ! -d dataset/flat ]; then
  echo "FATAL: dataset/flat missing. See SETUP.md section 2." >&2
  exit 1
fi

# Fail BEFORE burning hours: a scenario that is not on disk would otherwise be
# discovered by the replay source at container start, one cell at a time.
for sc in $SCENARIOS; do
  if [ ! -d "dataset/flat/$sc" ]; then
    echo "FATAL: scenario '$sc' not found under dataset/flat/." >&2
    echo "       available: $(ls dataset/flat 2>/dev/null | tr '\n' ' ')" >&2
    exit 1
  fi
  if [ "$sc" = "highway_2" ]; then
    echo "WARN  highway_2 has only ~3 concurrent senders, so a fleet cannot be"
    echo "      filled with contemporaneous vehicles and trajectories wrap often"
    echo "      (H.55). Its numbers will be noisier than highway_7's — say so in"
    echo "      the write-up rather than discovering it afterwards."
  fi
done

# The channel model is OFF by default and changes every runtime number when on,
# so record what this sweep actually ran with (H.57) instead of leaving it to be
# inferred later.
CH="${V2V_CHANNEL_MODEL:-0}"

# H.75.7: the two settings that most change the numbers were NOT recorded by
# meta.json — the Stage 1 operating point and the poisoning magnitude. Without
# them, sweep_rund/ (poison_prob=1.0, 95.9% Krum validity) is indistinguishable
# from the original 10v 0.25p cell (0.4, 62.7%) by its own provenance record.
# Both now go into meta.json AND onto the banner, so a run states its own
# configuration in the first ten lines of its log.
IMAGE_CREATED="$(docker image inspect -f '{{.Created}}' project-vehicle 2>/dev/null || echo unknown)"

# H.75.11: report what the CONTAINER will see, not what this shell sees.
#
# The smoke run recorded `stage1_threshold=artifact` while the containers ran
# at 0.9950 — because the value lives in `.env`, which COMPOSE reads and this
# script does not. The behaviour was right and the provenance record was wrong,
# on the single setting that most changes the numbers. That is the same class
# of defect H.75.7 existed to remove, reintroduced one layer up.
#
# Resolution order below MATCHES compose: an exported shell variable wins, then
# `.env`, then the documented default. Reporting only — injection is still
# compose's job.
_from_env_file() {
  # $1 = name, $2 = fallback. Empty values in .env are treated as unset, the
  # same way compose's ${VAR:-default} colon form does.
  _v="$(sed -n "s/^[[:space:]]*$1=//p" .env 2>/dev/null | tail -1 | tr -d '
')"
  [ -n "$_v" ] && printf '%s' "$_v" || printf '%s' "$2"
}
RPT_THRESHOLD="${IDS_STAGE1_THRESHOLD:-$(_from_env_file IDS_STAGE1_THRESHOLD artifact)}"
RPT_STRENGTH="${FL_POISON_STRENGTH:-$(_from_env_file FL_POISON_STRENGTH 1.0)}"
RPT_COLLAPSE="${KRUM_COLLAPSE_DUPLICATES:-$(_from_env_file KRUM_COLLAPSE_DUPLICATES 1)}"
RPT_THREADS="${TORCH_MAX_THREADS:-$(_from_env_file TORCH_MAX_THREADS 1)}"
RPT_BLMIN="${BLACKLIST_MIN_DETECTIONS:-$(_from_env_file BLACKLIST_MIN_DETECTIONS 3)}"
RPT_BLWIN="${BLACKLIST_WINDOW_S:-$(_from_env_file BLACKLIST_WINDOW_S 10)}"
RPT_SPLIT="${REPLAY_SPLIT:-$(_from_env_file REPLAY_SPLIT Test)}"
RPT_CLIP="${DT_SENDER_CLIP_MAX:-$(_from_env_file DT_SENDER_CLIP_MAX 30.0)}"

echo "sweep: cpu_modes=[$CPU_MODES] host_cores=$HOST_CORES"
echo "       scenarios=[$SCENARIOS] fleets=[$FLEETS] penetrations=[$PENETRATIONS]"
echo "       duration=${DURATION}s  attack_mode=$ATTACK_MODE"
echo "       channel_model=$CH (range_gate=${V2V_RANGE_GATE:-0}, packet_loss=${V2V_PACKET_LOSS:-1})"
echo "       stage1_threshold=$RPT_THRESHOLD  fl_poison_strength=$RPT_STRENGTH"
echo "       krum_collapse_duplicates=$RPT_COLLAPSE  torch_max_threads=$RPT_THREADS"
echo "       blacklist=$RPT_BLMIN in ${RPT_BLWIN}s  image=$IMAGE_CREATED"
if [ -n "${FL_POISON_ROUND_PROBABILITY:-}" ] &&    [ "${FL_POISON_ROUND_PROBABILITY}" != "1.0" ] && [ "${FL_POISON_ROUND_PROBABILITY}" != "1" ]; then
  echo "FATAL FL_POISON_ROUND_PROBABILITY=${FL_POISON_ROUND_PROBABILITY} is RETIRED (H.75.4)."
  echo "      The Bernoulli skip returned the global model unchanged, which made every"
  echo "      abstaining attacker byte-identical and tied the Krum round. Use"
  echo "      FL_POISON_STRENGTH=${FL_POISON_ROUND_PROBABILITY} for a weaker attack instead."
  exit 1
fi
if [ "$CH" != "0" ] && [ "${V2V_RANGE_GATE:-0}" != "0" ]; then
  echo "WARN  V2V_RANGE_GATE is ON. It gates on the CLAIMED position, so it"
  echo "      SUPPRESSES position falsification — our largest attack family and"
  echo "      3 of the 4 pinned classes. Detection rates from this sweep will be"
  echo "      understated. See common/channel_model.py."
fi
n_runs=$(( $(echo $CPU_MODES | wc -w) * $(echo $SCENARIOS | wc -w) * $(echo $FLEETS | wc -w) * $(echo $PENETRATIONS | wc -w) ))
echo "       $n_runs runs x ${DURATION}s = ~$(( n_runs * DURATION / 60 )) min plus teardown"
echo "each run writes <scenario>_<fleet>v_<pen>p_<cpumode>.{log,meta.json} under $OUT/"
echo

for cpu_mode in $CPU_MODES; do
 # Which compose files this mode needs. `constrained` is the BASE file alone —
 # that file's own baseline is cpus 1.0, so adding no override IS the
 # constrained case (docker-compose.unconstrained.yml's header explains why it
 # cannot simply unset the key: compose merges mappings, it never deletes).
 case "$cpu_mode" in
   constrained)   COMPOSE_F="-f docker-compose.yml" ;;
   *)             COMPOSE_F="-f docker-compose.yml -f docker-compose.unconstrained.yml" ;;
 esac
 for scenario in $SCENARIOS; do
 # Exported so it beats compose's default. A literal in compose would silently
 # win over this — the H.51 trap. Both the vehicle AND attacker services read
 # it (the attacker does not inherit the shared env anchor; H.57.1).
 export REPLAY_SCENARIO="$scenario"
 for fleet in $FLEETS; do
  for pen in $PENETRATIONS; do
    # Attackers are a fraction of the fleet, at least 1. Benign vehicles make
    # up the remainder, so total container count stays at $fleet and the
    # vehicle-count bucket means what FL-TP means by it.
    attackers=$("$PY" -c "import math;print(max(1,round($fleet*$pen)))")
    benign=$(( fleet - attackers ))

    # H.63: the per-container quota for THIS cell. fairshare depends on fleet
    # size, so it must be computed here rather than once at the top.
    case "$cpu_mode" in
      constrained)   veh_cpus="1.0" ;;                    # the base file's own value
      unconstrained) veh_cpus="$HOST_CORES" ;;
      fairshare)     veh_cpus=$("$PY" -c "print(max(1.0, round($HOST_CORES/$fleet, 2)))") ;;
    esac
    export VEHICLE_CPUS="$veh_cpus"

    # The CPU mode is part of the tag. Without it a three-mode sweep would
    # overwrite its own results and the comparison this exists for would be
    # impossible.
    tag="${scenario}_${fleet}v_${pen}p_${cpu_mode}"

    if [ "$benign" -lt 1 ]; then
      echo "SKIP $tag — penetration $pen leaves no benign vehicles"
      continue
    fi

    # KRUM_F must be the ACTUAL number of Byzantine clients in this cell
    # (BUILD_PLAN H.40). Leaving it at the compose default of 1 would tell Krum
    # to assume a single attacker while, at 20v/0.75, 15 of 20 clients are
    # poisoning. Krum selects the client CLOSEST to its neighbours, so a large,
    # mutually-similar attacker cluster is exactly what it would choose. The
    # run would look successful and mean nothing.
    krum_f="$attackers"

    # Krum's floor: n > f + 2, where n counts EVERY connected client. Attackers
    # connect to the FL server too, so n is the whole fleet, not just benign.
    # Below the floor there is no Byzantine-robust selection to be had at this
    # penetration — a property of Krum, not a bug. Record it rather than emit a
    # row that looks comparable and is not.
    n_clients="$fleet"
    if [ "$n_clients" -gt $(( krum_f + 2 )) ]; then
      krum_feasible=true
    else
      krum_feasible=false
      echo "WARN  $tag — n=$n_clients is not > KRUM_F+2 ($(( krum_f + 2 )))."
      echo "      Krum CANNOT be robust at penetration $pen on a fleet of $fleet;"
      echo "      this row measures DETECTION only. Expected for 4v/0.50,"
      echo "      4v/0.75 and 10v/0.75 — report it, do not hide it."
    fi

    echo "=== $tag : $benign benign + $attackers attacker(s), KRUM_F=$krum_f, cpu_mode=$cpu_mode veh_cpus=$veh_cpus ==="
    docker compose $COMPOSE_F down --remove-orphans >/dev/null 2>&1 || true

    # MIN_*_CLIENTS counts EVERY FL client, attackers included — setting it to
    # $benign alone would let a round start before the attackers connect, and
    # they are precisely the population under test.
    MIN_FIT_CLIENTS="$n_clients" MIN_AVAIL_CLIENTS="$n_clients" KRUM_F="$krum_f" \
      docker compose $COMPOSE_F up -d --scale vehicle="$benign" --scale attacker="$attackers"

    sleep "$DURATION"

    # `-t` since Fix D — RFC3339 nanosecond stamps, so lines that share a
    # whole second can be ordered rather than tied (FINDINGS 30). A cell
    # captured before this reads as HH:MM:SS; the parser picks per file.
    docker compose $COMPOSE_F logs -t --no-color > "$OUT/${tag}.log" 2>&1 || true
    cat > "$OUT/${tag}.meta.json" <<EOF
{
  "tag": "$tag",
  "scenario": "$scenario",
  "fleet_size": $fleet,
  "penetration_requested": $pen,
  "attackers": $attackers,
  "benign": $benign,
  "penetration_actual": $("$PY" -c "print(round($attackers/$fleet,4))"),
  "duration_s": $DURATION,
  "krum_f": $krum_f,
  "n_clients": $n_clients,
  "krum_feasible": $krum_feasible,
  "attack_mode": "$ATTACK_MODE",
  "channel_model": "${V2V_CHANNEL_MODEL:-0}",
  "range_gate": "${V2V_RANGE_GATE:-0}",
  "packet_loss": "${V2V_PACKET_LOSS:-1}",
  "comm_range_m": "${V2V_COMM_RANGE_M:-333.0}",
  "cpu_mode": "$cpu_mode",
  "vehicle_cpus": "$veh_cpus",
  "host_cores": $HOST_CORES,
  "sweep_schema": 2,
  "stage1_threshold": "$RPT_THRESHOLD",
  "fl_poison_strength": "$RPT_STRENGTH",
  "fl_poison_round_probability": "${FL_POISON_ROUND_PROBABILITY:-1.0}",
  "krum_collapse_duplicates": "$RPT_COLLAPSE",
  "replay_split": "$RPT_SPLIT",
  "torch_max_threads": "$RPT_THREADS",
  "blacklist_min_detections": "$RPT_BLMIN",
  "blacklist_window_s": "$RPT_BLWIN",
  "dt_sender_clip_max": "$RPT_CLIP",
  "image_created": "$IMAGE_CREATED"
}
EOF
    docker compose $COMPOSE_F down --remove-orphans >/dev/null 2>&1 || true
    echo "    -> $OUT/${tag}.log"
  done
 done
 done
done

echo
echo "sweep complete. Analyse with:"
echo "    $PY benchmark/analyse_sweep.py --dir $OUT"
