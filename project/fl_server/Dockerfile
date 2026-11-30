# FL Server Dockerfile
# Separate from the vehicle image — lighter, no Redis or generator deps.
# Loads Phase 1 model at startup as the initial global weights.

FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Python dependencies ────────────────────────────────────────────────────
COPY fl_server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Server code ────────────────────────────────────────────────────────────
COPY fl_server/server.py              .
COPY fl_server/krum.py                .
COPY fl_server/fedprox.py             .
COPY fl_server/aggregation_metrics.py .
COPY fl_server/attack_detector.py     .

# ── Shared common package (Phase 8b: fl_crypto.py for FL-channel encryption) ─
COPY common/ ./common/

# ── Phase 1 model artifacts (initial global weights) ──────────────────────
COPY model/ ./model/

# ── Environment defaults (override in docker-compose.yml) ─────────────────
# H.23: MIN_FIT_CLIENTS / MIN_AVAIL_CLIENTS / MIN_EVAL_CLIENTS are deliberately
# NOT set here. They used to be baked to 10/10/5, which silently overrode
# server.py's KRUM_F+3 default — an env var set in the image is still "set",
# so os.environ.get()'s fallback never fired. Removing the pins from
# docker-compose.yml in H.22 therefore changed nothing, and a 4-vehicle run
# still enforced a floor of 10 and blocked forever in client_manager.sample().
# The run log showed both numbers side by side: "Min clients: 10" against
# "Krum floor 4". Leave them unset; set them in compose ONLY to raise the
# floor above KRUM_F+3, never to lower it.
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
# KRUM_F is NOT baked here (H.58). docker-compose.yml passes it through as
# ${KRUM_F:-1} and run_penetration_sweep.sh sets it per cell; a value in the
# image is still "set", so it would beat the passthrough and every sweep cell
# would run with the wrong Byzantine assumption. Same trap as the baked
# MIN_FIT_CLIENTS (H.20/H.23) and VEHICLE_ID (H.43).
ENV PYTHONUNBUFFERED="1"

EXPOSE 8080

CMD ["python", "server.py"]
