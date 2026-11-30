# Attacker Container — Dockerfile
# Separate image for the adversarial vehicle.
# Runs TWO attack loops:
#   (A) BSM network attacks  — malicious BSM floods into bsm:broadcast
#   (B) FL poisoning attack  — label-flipped + noisy model updates to FL server
#
# Model artifacts are included so the attacker can load the IDS model
# and produce plausible-looking (but poisoned) weight updates.

FROM python:3.11-slim

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    dos2unix \
    redis-tools \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Python dependencies ────────────────────────────────────────────────────
COPY attacker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Attacker application code ──────────────────────────────────────────────
COPY attacker/attacker.py      .
COPY attacker/generator.py     .
COPY attacker/fl_poisoning.py  .

# ── Shared common package (message schema, constants, channels) ────────────
COPY common/ ./common/

# ── IDS model artifacts (for FL poisoning — the attacker loads Stage 2) ────
# Phase 11: the poisoned model is the Stage 2 TCN (stage2_tcn_*.pt), not the
# retired Keras model.
COPY model/ ./model/

# ── Crypto switch stub (same as vehicle — Stage 3 will fill this in) ───────
COPY vehicle/crypto_switch.py  .

# ── Entrypoint ─────────────────────────────────────────────────────────────
COPY attacker/entrypoint.sh .
RUN dos2unix entrypoint.sh && chmod +x entrypoint.sh

# ── Environment defaults (override in docker-compose.yml) ──────────────────
# VEHICLE_ID is deliberately NOT set here (BUILD_PLAN H.43).
#
# It used to be `ENV VEHICLE_ID="attacker_01"`, and H.40 removed the same
# setting from docker-compose.yml believing that made the id runtime-derived.
# It did not: an env var baked into the IMAGE is still SET, so
# entrypoint.sh's `[ -z "$VEHICLE_ID" ]` was false and the Redis counter never
# ran. Confirmed in run1_v10 — "Requesting attacker ID from Redis" appears
# ZERO times. Every `--scale attacker=N` replica would still have announced
# itself as attacker_01, which is exactly the blocker H.40 set out to remove.
#
# This is the SECOND time this exact trap has been hit: H.20/H.23 was
# MIN_FIT_CLIENTS baked into fl_server/Dockerfile making the compose fix inert.
# Removing a default from compose is not enough when the image also sets it.
#
# To pin a single attacker for a demo, set VEHICLE_ID in compose (an explicit
# value still wins over the counter) — do not restore it here.
# One real NextGen attack class name (see generator.ATTACK_CLASS_NAMES) or "random"
# ATTACK_MODE is NOT baked here (H.58). docker-compose.yml passes it through
# as ${ATTACK_MODE:-random} and run_penetration_sweep.sh pins a 4-class mix.
# Compose currently overrides an image ENV, so this was harmless today — but a
# baked value is one compose edit away from silently winning, which is exactly
# how H.20 (MIN_FIT_CLIENTS) and H.43 (VEHICLE_ID) were lost. One source only.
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
# FL_POISON_* are NOT baked here (H.72). docker-compose.yml passes all four
# through as ${VAR:-default}, and a value in the image is still "set", so a
# baked ENV would beat the passthrough. Same trap as the baked MIN_FIT_CLIENTS
# (H.20/H.23), VEHICLE_ID (H.43), KRUM_F and ATTACK_MODE (H.58). One source only.
ENV PYTHONUNBUFFERED="1"

ENTRYPOINT ["./entrypoint.sh"]
