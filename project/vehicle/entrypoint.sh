#!/bin/bash
# entrypoint.sh — Container startup script
# Derives VEHICLE_ID from hostname if not set via env var.
# This makes `docker compose up --scale vehicle=10` work without
# hardcoding 10 separate service blocks.

set -e

REDIS_HOST="${REDIS_HOST:-redis}"

# Assign vehicle ID only if not already provided
# (attacker_01 from compose will be preserved)
if [ -z "$VEHICLE_ID" ]; then

    until redis-cli -h "$REDIS_HOST" ping >/dev/null 2>&1
    do
        echo "Waiting for Redis..."
        sleep 1
    done

    echo "[entrypoint] Requesting vehicle ID from Redis..."

    VEHICLE_INDEX=$(redis-cli \
        -h "$REDIS_HOST" \
        INCR vehicle_counter)

    VEHICLE_ID=$(printf "vehicle_%02d" "$VEHICLE_INDEX")

    export VEHICLE_ID
fi

echo "[entrypoint] Starting container:"
echo "  VEHICLE_ID = $VEHICLE_ID"
echo "  ROLE       = ${ROLE:-benign}"
echo "  REDIS_HOST = ${REDIS_HOST:-redis}"
echo "  FL_SERVER  = ${FL_SERVER_HOST:-fl_server}:${FL_SERVER_PORT:-8080}"
echo "  MODEL_DIR  = ${MODEL_DIR:-/app/model}"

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
    exec python vehicle.py
fi
