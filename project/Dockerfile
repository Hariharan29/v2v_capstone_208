# Vehicle Container — Dockerfile
# Single image handles both benign and attacker roles via ROLE env var.
# IDS model artifacts are copied from /model/ at build time. BUILD_PLAN.md
# Part D / Phase 10: replaces the old single Keras model with a two-stage
# GBT (LightGBM, frozen/read-only) + TCN (PyTorch, federated) cascade — see
# vehicle/ids_inference.py.

FROM python:3.11-slim

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    dos2unix \
    redis-tools \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Python dependencies ────────────────────────────────────────────────────
COPY vehicle/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Application code ───────────────────────────────────────────────────────
COPY vehicle/vehicle.py          .
COPY vehicle/generator.py        .
COPY vehicle/ids_inference.py    .
# H.50: dt_sender timing probe. ids_inference imports it at construction, so a
# missing COPY here is an ImportError at vehicle startup, not a silent no-op.
COPY vehicle/timing_probe.py     .
COPY vehicle/rx_profile.py       .
COPY vehicle/network_controller.py    .
COPY vehicle/crypto_switch.py    .
COPY vehicle/client.py           .
COPY vehicle/attack_logger.py         .
COPY vehicle/continual_trainer.py     .
COPY vehicle/replay_buffer.py         .


# ── Shared common package ──────────────────────────────────────────────────
COPY common/ ./common/

# ── IDS model artifacts (BUILD_PLAN.md Part D / Phase 10) ──────────────────
# stage1_gbt_*.txt (frozen, read-only), stage1_feature_cols_*.json,
# stage1_metrics_*.json, stage2_tcn_*.pt, stage2_classes_*.json,
# stage2_scaler_*.npz — see gbt-tcn_v1.ipynb / ids_gbt_tcn/artifacts/README.md
# for where these come from. Populate model/ with a completed Kaggle run's
# artifacts before building — vehicle/ids_inference.py raises
# FileNotFoundError at startup otherwise.
COPY model/ ./model/

# H.65: the in-container diagnostics. `benchmark/` is otherwise NOT in the image
# — the vehicle modules are COPYed FLAT into /app and benchmark/ was never
# included, so `docker compose run vehicle python3 /app/benchmark/...` failed
# with "No such file or directory". Only the diagnostic is copied, not the whole
# directory: the rest of benchmark/ is host-side analysis that would bloat the
# image and pull in pandas/pyarrow.
COPY benchmark/diagnose_stage2_threads.py ./benchmark/diagnose_stage2_threads.py

# ── Entrypoint ─────────────────────────────────────────────────────────────
COPY vehicle/entrypoint.sh .
RUN dos2unix entrypoint.sh && chmod +x entrypoint.sh

# ── Environment defaults (override in docker-compose.yml) ──────────────────
# ── Environment: NO TUNABLE DEFAULTS ARE BAKED HERE (H.75.6) ───────────────
# An ENV set in the IMAGE is still "set", so it beats a docker-compose
# ${VAR:-default} passthrough and silently wins over anything the operator
# exports. That trap has been hit four times: MIN_FIT_CLIENTS (H.20/H.23),
# VEHICLE_ID (H.43), KRUM_F and ATTACK_MODE (H.58).
#
# Every runtime tunable is now declared exactly once as a compose passthrough
# and valued exactly once in .env. The registry is common/runtime_config.py
# and tests/test_phase35_runtime_config.py fails if anything is baked back in.
# ROLE and PYTHONUNBUFFERED stay: ROLE selects the entrypoint's branch and is
# not a tunable; PYTHONUNBUFFERED is a Python runtime flag, not configuration.
ENV ROLE="benign"
# BUILD_PLAN.md Part D / Phase 10 item 6: GENERATION_INTERVAL_S removed —
# vehicle/generator.py's ReplayGenerator replays real recorded messages at
# their own real cadence (REPLAY_SPEED_MULTIPLIER scales it; see
# docker-compose.yml). ATTACKER_INTERVAL_S stays — attacker/generator.py is
# not yet ported to real-data replay.
ENV PYTHONUNBUFFERED="1"

ENTRYPOINT ["./entrypoint.sh"]
