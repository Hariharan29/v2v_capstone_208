# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 7 — operations: scripts, configuration and the run contract.

A project is not finished when the results are right; it is finished when
somebody else can run it. This pass checks the operator surface: that the
scripts exist and refuse cleanly, that `.env` is the single edit point, that
compose is passthrough-only, and that no tunable is baked where an operator
cannot reach it.
"""
import io
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path("c:/Users/Heriharankl/OneDrive/Desktop/sem 6/capstone/project7-270726")
PROJ = ROOT / "project"
os.chdir(PROJ)
sys.path.insert(0, str(PROJ))

bad = warn = 0


def check(name, ok, detail="", soft=False):
    global bad, warn
    tag = "ok  " if ok else ("warn" if soft else "FAIL")
    print(f"  {tag}  {name}" + (f"   {detail}" if not ok else ""))
    if not ok:
        if soft:
            warn += 1
        else:
            bad += 1


def src(p):
    return io.open(p, encoding="utf-8", errors="replace").read()


print("=" * 78)
print("  PASS 7 — OPERATIONS, CONFIGURATION AND THE RUN CONTRACT")
print("=" * 78)

# ── 7.1 the operator surface exists ────────────────────────────────────────
for f in ("run.sh", "stop.sh", "doctor.sh", "requirements.txt", "RUNNING.md",
          ".env", "docker-compose.yml", "preflight.py",
          "preflight_reproduce.py"):
    check(f"[7.1] {f} ships", (PROJ / f).exists())

# ── 7.2 the registry is the single source, and compose is passthrough ──────
from common.runtime_config import SETTINGS

comp = src(PROJ / "docker-compose.yml")
env = src(PROJ / ".env")
tunables = [s for s in SETTINGS if s.compose]
env_keys = {l.split("=", 1)[0].strip()
            for l in env.splitlines()
            if "=" in l and not l.strip().startswith("#")}
missing = [s.name for s in tunables if s.name not in env_keys]
check("[7.2] every compose tunable has a key in .env", not missing, f"{missing[:6]}")
excluded = [s.name for s in SETTINGS if not s.compose and s.name in env_keys]
check("[7.3] no non-compose setting is a real key in .env", not excluded,
      f"{excluded}")
print(f"        {len(SETTINGS)} settings: {len(tunables)} operator tunables, "
      f"{len(SETTINGS) - len(tunables)} not settable in compose")

# every compose reference must be a passthrough of a declared name
refs = set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)(?::-[^}]*)?\}", comp))
known = {s.name for s in SETTINGS}
unknown = sorted(refs - known - {"PWD", "HOME", "USER"})
check("[7.4] every ${VAR} in compose is a registered setting", not unknown,
      f"{unknown}")

# ── 7.5 no tunable is baked into the image ─────────────────────────────────
dockerfile = src(PROJ / "Dockerfile")
baked = [s.name for s in tunables
         if re.search(rf"^ENV\s+{s.name}[= ]", dockerfile, re.M)]
check("[7.5] no operator tunable is baked into the Dockerfile", not baked,
      f"{baked}")

# ── 7.6 the scripts refuse cleanly rather than half-running ────────────────
r = subprocess.run(["bash", "run.sh"], capture_output=True, text=True,
                   timeout=120)
out = r.stdout + r.stderr
check("[7.6] run.sh with no tag refuses", r.returncode != 0, f"rc={r.returncode}")
check("[7.7] and the refusal names what is needed",
      "tag" in out.lower(), out[:120])

r = subprocess.run(["bash", "run.sh", "--help"], capture_output=True,
                   text=True, timeout=120)
h = r.stdout + r.stderr
# The Stage 1 operating point is spelled --stage1-threshold in the help,
# because "threshold" alone is ambiguous in a project with a Stage 1 gate, a
# confidence gate and a consequence gate. --threshold is kept as an alias.
for flag in ("--vehicles", "--attackers", "--duration", "--out",
             "--skip-build", "--stage1-threshold"):
    check(f"[7.8] --help documents {flag}", flag in h)

r = subprocess.run(["bash", "stop.sh", "--status"], capture_output=True,
                   text=True, timeout=120)
check("[7.9] stop.sh --status runs with no live run",
      r.returncode in (0, 1), f"rc={r.returncode}")

# ── 7.10 the teardown contract ─────────────────────────────────────────────
stop = src(PROJ / "stop.sh")
run = src(PROJ / "run.sh")
check("[7.10] stop.sh drops volumes and orphans by default",
      "down -v --remove-orphans" in stop)
# COMMENTS STRIPPED: run.sh explains in prose why it passes -t "so the
# dashboard and analyse_sweep read the same timestamps", and a substring test
# over the raw file counts that explanation as a call.
run_code = chr(10).join(l.split("#", 1)[0] for l in run.splitlines())
check("[7.11] run.sh never captures or analyses on the success path",
      "analyse_sweep" not in run_code and "ANALYSIS.txt" not in run_code,
      "run.sh must hand finalisation to stop.sh")
check("[7.11b] and stop.sh is the one that does analyse",
      "analyse_sweep" in chr(10).join(
          l.split("#", 1)[0] for l in stop.splitlines()))
check("[7.12] every capture site passes -t (nanosecond timestamps)",
      all("logs -t" in src(PROJ / f) or "logs -f -t" in src(PROJ / f)
          for f in ("run.sh", "stop.sh")),
      "Fix D requires -t at the capture, and a widened RE_TS to read it")

# ── 7.13 the analyser can read both timestamp modes ────────────────────────
sys.path.insert(0, str(PROJ / "benchmark"))
import analyse_sweep as A

nano = "v-1  | 2026-08-19T15:28:50.333282900Z 15:28:50 [INFO] x"
plain = "v-1  | 15:28:50 [INFO] x"
check("[7.13] the parser reads an RFC3339 nanosecond line",
      bool(A.line_times(nano)), "Fix D's whole point")
check("[7.14] and still reads a plain HH:MM:SS line",
      bool(A.line_times(plain)), "older captures must keep parsing")

# ── 7.15 the dashboard binds to loopback by default ────────────────────────
bind = next(s for s in SETTINGS if s.name == "DASH_BIND")
check("[7.15] the dashboard binds to loopback by default",
      bind.default == "127.0.0.1",
      "this process holds the fleet's BSM keys")

# ── 7.16 the replay defaults are the safe ones ─────────────────────────────
by = {s.name: s for s in SETTINGS}
check("[7.16] REPLAY_SPLIT defaults to Test, not Train",
      by["REPLAY_SPLIT"].default == "Test",
      "Train would demonstrate detection on memorised data")
check("[7.17] REPLAY_SCENARIO is pinned to one map",
      by["REPLAY_SCENARIO"].default == "highway_7",
      "a fleet spanning four maps is 2-3 km apart (H.57)")
check("[7.18] the range gate is OFF by default",
      by["V2V_RANGE_GATE"].default in ("0", "false", ""),
      "it gates on the CLAIMED position and suppresses position falsification")

print(f"\n  PASS 7: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
