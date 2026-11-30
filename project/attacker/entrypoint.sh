#!/bin/bash
# attacker/entrypoint.sh — Attacker container startup script
#
# VEHICLE_ID is derived from a Redis counter when it is not supplied, exactly
# as vehicle/entrypoint.sh does. This is what makes
# `docker compose up --scale attacker=N` work (BUILD_PLAN H.40).
#
# WHY (H.40): the penetration sweep needs up to 15 attackers in one fleet
# (20 vehicles x 0.75). Previously VEHICLE_ID was pinned to "attacker_01" in
# docker-compose.yml, so every replica announced the SAME identity. That is
# not a cosmetic problem:
#   - receivers see one sender, not N, so per-attacker detection is unmeasurable
#   - the FL server gets N clients claiming one ID
#   - blacklisting "attacker_01" blacklists all of them at once
#   - analyse_sweep.py cannot attribute a campaign to the attacker that ran it
# A separate counter key is used (attacker_counter, not vehicle_counter) so the
# two ID spaces never collide and vehicle numbering is unaffected by the
# attacker count.
#
# Setting VEHICLE_ID explicitly still wins — single-attacker runs that pin
# "attacker_01" keep working unchanged, which is every run captured to date.

set -e

REDIS_HOST="${REDIS_HOST:-redis}"

# Wait for Redis to be ready
until redis-cli -h "$REDIS_HOST" ping > /dev/null 2>&1
do
    echo "[attacker-entrypoint] Waiting for Redis at $REDIS_HOST..."
    sleep 1
done

if [ -z "$VEHICLE_ID" ]; then
    echo "[attacker-entrypoint] Requesting attacker ID from Redis..."

    ATTACKER_INDEX=$(redis-cli \
        -h "$REDIS_HOST" \
        INCR attacker_counter)

    VEHICLE_ID=$(printf "attacker_%02d" "$ATTACKER_INDEX")

    export VEHICLE_ID
fi

echo "[attacker-entrypoint] Starting attacker container:"
echo "  VEHICLE_ID        = ${VEHICLE_ID}"
echo "  ATTACK_MODE       = ${ATTACK_MODE:-random}"
echo "  ATTACKER_INTERVAL = ${ATTACKER_INTERVAL_S:-0.1}s"
echo "  FL_POISON_ENABLED = ${FL_POISON_ENABLED:-true}"
echo "  FL_POISON_DELAY   = ${FL_POISON_DELAY_S:-30}s"
echo "  REDIS_HOST        = $REDIS_HOST"
echo "  FL_SERVER         = ${FL_SERVER_HOST:-fl_server}:${FL_SERVER_PORT:-8080}"
echo "  MODEL_DIR         = ${MODEL_DIR:-/app/model}"

# H.66: size the OpenMP/BLAS pools to the cgroup BEFORE python starts.
# OpenMP reads OMP_NUM_THREADS at initialisation (on `import torch`), so
# this cannot be done from Python. Measured: 491x slower and 316.69 s of
# kernel stall at the host-default 24 threads under a 1.0 cpu quota.
if [ -r ./common/cpu_budget.sh ]; then
    . ./common/cpu_budget.sh
    cpu_budget_apply
else
    echo "[cpu_budget] WARNING: common/cpu_budget.sh not found — thread"
    echo "[cpu_budget]          pools will default to the HOST core count."
fi

if [ "$#" -gt 0 ]; then
    exec "$@"
else
    exec python attacker.py
fi
