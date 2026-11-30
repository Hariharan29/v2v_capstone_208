#!/usr/bin/env python3
"""
preflight.py — Check this machine can actually run the stack, BEFORE
starting a run.

Run it first:

    python3 preflight.py

`doctor.sh` runs this AND checks the Python dependencies, which this file
deliberately cannot: it uses only the standard library so it works on a bare
machine, and that is precisely why it cannot import anything to test it.

Every check prints exactly what is wrong and how to fix it. Nothing here
needs the project's Python dependencies installed — it deliberately uses
only the standard library, so it works on a bare machine.

Exit code 0 = ready to build. 1 = something must be fixed first.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OK, WARN, FAIL = "  [ OK ]", "  [WARN]", "  [FAIL]"
problems: list[str] = []
warnings: list[str] = []


def fail(msg: str, fix: str):
    print(f"{FAIL} {msg}")
    print(f"         fix: {fix}")
    problems.append(msg)


def warn(msg: str, note: str):
    print(f"{WARN} {msg}")
    print(f"         {note}")
    warnings.append(msg)


def ok(msg: str):
    print(f"{OK} {msg}")


# ── 1. Docker ────────────────────────────────────────────────────────────────
print("\n[1] Docker")
if shutil.which("docker") is None:
    fail("docker not found on PATH",
         "install Docker Desktop (Windows/macOS) or docker engine + compose plugin (Linux)")
else:
    try:
        v = subprocess.run(["docker", "--version"], capture_output=True, text=True, timeout=30)
        ok(v.stdout.strip())
        d = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=60)
        if d.returncode != 0:
            fail("docker is installed but the daemon is not responding",
                 "start Docker Desktop / `sudo systemctl start docker`, then re-run")
        else:
            ok("docker daemon is running")
        c = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True, timeout=30)
        if c.returncode == 0:
            ok(c.stdout.strip())
        else:
            fail("`docker compose` (v2) not available",
                 "install the compose plugin; `docker-compose` v1 is not supported")
    except Exception as e:
        fail(f"could not query docker: {e}", "check your Docker installation")

# ── 2. Model artifacts ───────────────────────────────────────────────────────
print("\n[2] IDS model artifacts (model/)")
REQUIRED = {
    "stage1_gbt_*.txt":          "Stage 1 LightGBM booster (NATIVE .txt, not .joblib)",
    "stage1_feature_cols_*.json": "Stage 1 feature order",
    "stage1_metrics_*.json":      "Stage 1 calibrated threshold",
    "stage2_tcn_*.pt":            "Stage 2 TCN weights",
    "stage2_classes_*.json":      "Stage 2 class order",
    "stage2_scaler_*.npz":        "Stage 2 numeric scaler",
}
model_dir = ROOT / "model"
for pattern, what in REQUIRED.items():
    matches = sorted(model_dir.glob(pattern))
    if not matches:
        fail(f"missing {pattern}  ({what})",
             "copy it from your Kaggle run's artifacts/ — see model/README.md")
    elif len(matches) > 1:
        fail(f"{len(matches)} files match {pattern}: {[m.name for m in matches]}",
             "the loaders refuse to guess between runs — keep exactly one set")
    else:
        ok(f"{matches[0].name}  ({matches[0].stat().st_size/1e6:.1f} MB)")

# Cross-check the two artifacts that must agree with the code's own taxonomy.
cls = sorted(model_dir.glob("stage2_classes_*.json"))
if cls:
    try:
        shipped = json.loads(cls[0].read_text())
        expected = [
            "accelerationMultiplication", "constantPositionOffset", "constantSpeedOffset",
            "dataReplay", "dosAttack", "feignedBraking", "positionMirroring",
            "randomPositionOffset", "randomSpeedOffset", "reversedHeading",
            "suddenConstantSpeed", "suddenStop", "timeDelayAttack", "zeroSpeedReport",
        ]
        if shipped == expected:
            ok(f"stage2 class order matches the code's taxonomy ({len(shipped)} classes)")
        else:
            fail("stage2_classes_*.json does not match common/class_taxonomy.py",
                 "these artifacts came from a different taxonomy — retrain or use matching artifacts")
    except Exception as e:
        fail(f"could not read stage2_classes_*.json: {e}", "re-copy the artifact")

met = sorted(model_dir.glob("stage1_metrics_*.json"))
if met:
    try:
        thr = json.loads(met[0].read_text()).get("calibrated_threshold")
        ok(f"stage 1 calibrated threshold present: {thr:.4f}") if thr is not None else \
            fail("stage1_metrics_*.json has no 'calibrated_threshold'", "re-export from the notebook")
    except Exception as e:
        fail(f"could not read stage1_metrics_*.json: {e}", "re-copy the artifact")

# ── 3. Crypto network keys ───────────────────────────────────────────────────
print("\n[3] Crypto network keys (common/network_keys/)")
KEYS = [
    "ecdh_network_private.pem", "ecdh_network_public.pem",
    "kyber_network_private.bin", "kyber_network_public.bin",
    "kyber1024_network_private.bin", "kyber1024_network_public.bin",
    "fl_ecdh_network_private.pem", "fl_ecdh_network_public.pem",
    "fl_kyber_network_private.bin", "fl_kyber_network_public.bin",
]
kd = ROOT / "common" / "network_keys"
missing_keys = [k for k in KEYS if not (kd / k).exists()]
if missing_keys:
    fail(f"{len(missing_keys)} of {len(KEYS)} network keys missing: {missing_keys[:3]}...",
         "run:  python3 common/generate_network_keys.py   (idempotent; keeps existing keys)")
else:
    ok(f"all {len(KEYS)} network keypairs present")

# ── 4. Replay dataset ────────────────────────────────────────────────────────
print("\n[4] Replay dataset (dataset/flat/)")
flat = ROOT / "dataset" / "flat"
if not flat.exists():
    fail("dataset/flat/ does not exist — every vehicle and the attacker will "
         "fail at startup with FileNotFoundError",
         "see SETUP.md section 2 — run veremi_nextgen/run_pipeline.py to download it")
else:
    scenarios = [d for d in sorted(flat.iterdir())
                 if d.is_dir() and (d / "Test").is_dir() and any((d / "Test").glob("*.parquet"))]
    if not scenarios:
        fail("dataset/flat/ exists but no scenario has a Test/ split with parquet",
             "the pipeline must complete; see SETUP.md section 2")
    else:
        ok(f"{len(scenarios)} scenario(s) with a Test split: {[s.name for s in scenarios]}")
        if len(scenarios) < 4:
            warn(f"only {len(scenarios)} of 4 scenarios present",
                 "this works — containers spread across whatever is on disk — but the "
                 "fleet exercises less of the dataset. Not a blocker.")

# ── 5. Disk + memory headroom ────────────────────────────────────────────────
print("\n[5] Host resources")
try:
    total, used, free = shutil.disk_usage(ROOT)
    (ok if free / 1e9 >= 20 else warn)(f"free disk: {free/1e9:.1f} GB") if free / 1e9 >= 20 else \
        warn(f"free disk: {free/1e9:.1f} GB",
             "images total roughly 6-8 GB (torch is large); 20 GB free is comfortable")
except Exception:
    pass
print("         note: docker-compose.yml requests 2G per vehicle.")
print("         With <16GB RAM, scale down:  bash run.sh <tag> --vehicles 4")

# ── verdict ──────────────────────────────────────────────────────────────────
print("\n" + "=" * 72)
if problems:
    print(f"NOT READY — {len(problems)} blocking problem(s):")
    for p in problems:
        print(f"  - {p}")
    print("\nFix the above, then re-run:  python3 preflight.py")
    print("=" * 72)
    sys.exit(1)
print("READY TO BUILD" + (f"  ({len(warnings)} warning(s), none blocking)" if warnings else ""))
print("\nNext:")
print("  bash run.sh <tag>        build, start the fleet, keep it running")
print("  bash stop.sh             capture, analyse, save the artifacts, tear down")
print()
print("  run.sh runs this preflight itself, so it is safe to go straight there.")
print("  Raw `docker compose up` still works for a quick look, but it skips the")
print("  readiness gate and the log capture — and `docker compose down`")
print("  afterwards discards the run. See RUNNING.md.")
print("=" * 72)
sys.exit(0)
