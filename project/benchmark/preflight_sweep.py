#!/usr/bin/env python3
"""
preflight_sweep.py — verify everything the penetration sweep depends on
=======================================================================
`preflight.py` checks that the system can BUILD. This checks that the sweep will
produce VALID NUMBERS, which is a different question and a much easier one to
get wrong silently.

Every check here exists because something broke before. Three of the six
recorded "setting present in one place only" failures blocked this sweep
specifically:

    H.20/H.23  MIN_FIT_CLIENTS baked into fl_server/Dockerfile
    H.43       VEHICLE_ID baked into attacker/Dockerfile
    H.49       REPLAY_SCENARIO absent from compose entirely
    H.51       ATTACK_MODE a hardcoded literal, so the sweep's export was ignored
    H.57.1     REPLAY_SCENARIO pinned for vehicles but not attackers

and three recent fixes must be IN THE IMAGE, not just in the working tree —
`model/` and the source are COPYed, not mounted, which is exactly how H.20 and
H.40 came to be inert:

    H.55  trajectory session boundaries (the replay wrap teleport)
    H.56  the scaler fix and the shared-model isolation
    H.57  scenario pin, channel model, memo, learning rate

Run on the machine that will execute the sweep:

    python3 benchmark/preflight_sweep.py
    python3 benchmark/preflight_sweep.py --scenarios "highway_7 urban_7"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
# Needed to import common/ for the ATTACK_MODE class-name check. chdir alone is
# not enough — the script's own directory (benchmark/) is what lands on
# sys.path, so `import common` fails and the check degrades to a warning.
sys.path.insert(0, str(ROOT))

OK, FAIL, WARN = "  [ok]  ", "  [FAIL]", "  [warn]"
problems: list[str] = []
warnings: list[str] = []


def ok(m):
    print(f"{OK} {m}")


def fail(m, fix):
    print(f"{FAIL} {m}")
    print(f"         fix: {fix}")
    problems.append(m)


def warn(m, note=""):
    print(f"{WARN} {m}")
    if note:
        print(f"         {note}")
    warnings.append(m)


ap = argparse.ArgumentParser()
ap.add_argument("--scenarios", default=os.environ.get("SCENARIOS", "highway_7"))
args = ap.parse_args()
SCENARIOS = args.scenarios.split()

print("=" * 68)
print("  PRE-SWEEP CHECK — will this sweep produce valid numbers?")
print("=" * 68)

# ── [1] the fixes must be in the SOURCE that gets COPYed into the image ──────
print("\n[1] Recent fixes present in source")
checks = [
    ("H.55 trajectory session boundary (sender)", "vehicle/generator.py",
     "self._message_counter = 0"),
    ("H.55 trajectory session boundary (receiver)", "vehicle/ids_inference.py",
     "trajectory session boundary"),
    ("H.56 shared Stage 2 preprocessing helper", "vehicle/ids_inference.py",
     "def _stage2_numeric_block"),
    ("H.56 buffered window uses the helper", "vehicle/ids_inference.py",
     "numeric = self._numeric_block(sender_id, window)"),
    ("H.56 FL trains a detached copy", "vehicle/client.py",
     "copy.deepcopy(self.model)"),
    ("H.56 shared-model lock", "vehicle/ids_inference.py", "def stage2_lock"),
    ("H.56 replay buffer lock", "vehicle/replay_buffer.py", "self._lock = threading.RLock()"),
    ("H.56 bounded Krum history", "fl_server/server.py", "deque(maxlen=KRUM_HISTORY_MAX)"),
    ("H.57 channel model", "common/channel_model.py", "def should_receive"),
    ("H.57 channel wired into the receive path", "vehicle/vehicle.py",
     "channel_model.should_receive"),
    ("H.57 numeric-block memo", "vehicle/ids_inference.py", "def _numeric_block"),
    ("H.57 server-supplied learning rate", "vehicle/client.py",
     'config.get("learning_rate"'),
    ("H.60 window retained at a session boundary", "vehicle/ids_inference.py",
     "def begin_trajectory_session"),
    ("H.61 chronological log re-ordering", "benchmark/analyse_sweep.py",
     "def chronological"),
    ("H.62 receive-path profiler", "vehicle/rx_profile.py", "def get_profile"),
    ("H.62 profiler COPYed into the image", "Dockerfile",
     "COPY vehicle/rx_profile.py"),
    ("H.62 profiler read tolerantly", "vehicle/vehicle.py",
     'getattr(self, "_rx_profile", None)'),
    ("H.66 cpu budget shell helper", "common/cpu_budget.sh", "cpu_budget_apply"),
    ("H.66 vehicle entrypoint sizes the pool", "vehicle/entrypoint.sh",
     "cpu_budget_apply"),
    ("H.66 attacker entrypoint sizes the pool", "attacker/entrypoint.sh",
     "cpu_budget_apply"),
    ("H.66 python-side torch pinning", "common/cpu_budget.py", "def configure"),
    ("H.66 fl_server pins its pool (it has no entrypoint)", "fl_server/server.py",
     "_configure_cpu_budget()"),
]
for label, rel, needle in checks:
    p = ROOT / rel
    if not p.exists():
        fail(f"{label}: {rel} missing", "ship the whole tree, not a subset")
    elif needle in p.read_text(encoding="utf-8", errors="replace"):
        ok(label)
    else:
        fail(f"{label}: not found in {rel}",
             "this machine has an OLD copy of the source — re-copy the tree")

# ── [2] no tunable may be shadowed by a Dockerfile ENV ──────────────────────
print("\n[2] Dockerfiles must not shadow sweep-controlled settings")
TUNABLES = ("MIN_FIT_CLIENTS", "MIN_AVAIL_CLIENTS", "KRUM_F", "ATTACK_MODE",
            "REPLAY_SCENARIO", "VEHICLE_ID", "V2V_CHANNEL_MODEL")
# A Dockerfile ENV only BINDS when compose does not also declare the variable
# for that service — compose's `environment:` overrides the image. So resolve
# what compose actually sets before calling anything a failure, or this check
# cries wolf on harmless fallbacks and gets ignored.
compose_sets: set[str] = set()
try:
    import yaml as _y
    _d = _y.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for _svc in (_d.get("services") or {}).values():
        compose_sets |= set((_svc.get("environment") or {}).keys())
except Exception:                                              # noqa: BLE001
    pass

for df in sorted(ROOT.rglob("Dockerfile*")):
    if ".git" in df.parts:
        continue
    for i, line in enumerate(df.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        s = line.strip()
        if not s.upper().startswith("ENV "):
            continue
        for t in TUNABLES:
            if not re.search(rf"\b{t}\b\s*[= ]", s):
                continue
            where = f"{df.relative_to(ROOT)}:{i}  {s}"
            if t in compose_sets:
                warn(f"{t} is baked in {where}",
                     "compose declares it too, so compose wins today — but this "
                     "is the H.20/H.43 trap waiting to fire. Prefer deleting it.")
            elif s.endswith('=""') or s.endswith("=''"):
                ok(f"{t} baked EMPTY in {df.relative_to(ROOT)} (treated as unset)")
            else:
                fail(f"{t} is baked in {where} and compose does NOT override it",
                     "delete the ENV; a baked value silently beats the export")

# THE BINDING CASE, and the one that actually bit: a LITERAL in compose. A
# Dockerfile ENV is overridden by compose, but a compose literal overrides the
# caller's export, so the sweep sets a value and it is silently discarded.
print("\n[2b] compose must not hardcode sweep-controlled settings")
SWEEP_CRITICAL = ("KRUM_F", "ATTACK_MODE", "REPLAY_SCENARIO",
                  "MIN_FIT_CLIENTS", "MIN_AVAIL_CLIENTS")
raw = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
for t in SWEEP_CRITICAL:
    for m in re.finditer(rf"^\s*{t}:\s*(.+?)\s*$", raw, re.M):
        val = m.group(1).split("#")[0].strip()
        line_no = raw[:m.start()].count("\n") + 1
        if "${" in val:
            ok(f"{t} is a passthrough ({val})")
        else:
            fail(f"{t} is a LITERAL in docker-compose.yml:{line_no} -> {val}",
                 f"use {t}: \"${{{t}:-<default>}}\"; a literal silently discards "
                 f"the value run_penetration_sweep.sh exports per cell")

# ── [3] compose must PASS THROUGH, not hardcode ─────────────────────────────
print("\n[3] compose passes settings through")
compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
for var in ("ATTACK_MODE", "REPLAY_SCENARIO"):
    if f"${{{var}:-" in compose:
        ok(f"{var} is a ${{{var}:-default}} passthrough")
    else:
        fail(f"{var} is not a passthrough in docker-compose.yml",
             f"use {var}: \"${{{var}:-<default>}}\" so an export wins")

# The attacker service does not inherit the shared env anchor (H.57.1).
try:
    import yaml
    d = yaml.safe_load(compose)
    att = (d["services"]["attacker"].get("environment") or {})
    if "REPLAY_SCENARIO" in att:
        ok("the ATTACKER service pins REPLAY_SCENARIO too (H.57.1)")
    else:
        fail("attacker service has no REPLAY_SCENARIO",
             "attack traffic would replay from a different map than the fleet")
except ImportError:
    warn("PyYAML not installed — skipped the per-service compose check")

# ── [4] scenarios present, with the attack classes the sweep pins ───────────
print("\n[4] dataset")
root = ROOT / "dataset" / "flat"
if not root.exists():
    fail("dataset/flat missing", "run veremi_nextgen/run_pipeline.py --out dataset/flat")
else:
    for sc in SCENARIOS:
        d = root / sc
        if not d.exists():
            fail(f"scenario '{sc}' not on disk",
                 f"available: {', '.join(sorted(p.name for p in root.iterdir() if p.is_dir()))}")
            continue
        test = d / "Test"
        n = len(list(test.glob("*.parquet"))) if test.exists() else 0
        if n == 0:
            fail(f"{sc}: no parquet files in Test/", "re-run the flattening pipeline")
        else:
            ok(f"{sc}: {n} Test parquet file(s)")
    if (root / "highway_2") in [root / s for s in SCENARIOS]:
        warn("highway_2 is in the sweep",
             "~3 concurrent senders — trajectories wrap often (H.55) and the "
             "numbers will be noisier than highway_7's. Report it.")

# ── [4b] ATTACK_MODE class names must be real ──────────────────────────────
print("\n[4b] ATTACK_MODE")
# Read the default OUT of the sweep script rather than restating it. A second
# copy here is exactly the drift this whole file exists to catch — and it drifted
# immediately: the script's default changed and this still checked the old one,
# reporting "3 families" for a 4-family set.
_sweep = (ROOT / "benchmark" / "run_penetration_sweep.sh").read_text(encoding="utf-8")
_m = re.search(r'ATTACK_MODE="\$\{ATTACK_MODE:-([^}"]+)\}"', _sweep)
if not _m:
    warn("could not read the ATTACK_MODE default out of run_penetration_sweep.sh",
         "checking the environment value only")
am = os.environ.get("ATTACK_MODE", _m.group(1) if _m else "")
try:
    from common.class_taxonomy import CLASS_NAMES, BENIGN_CLASS_NAME
    wanted = [x.strip() for x in am.split(",") if x.strip()]
    valid = {c for c in CLASS_NAMES if c != BENIGN_CLASS_NAME}
    if wanted == ["random"]:
        warn("ATTACK_MODE=random — cells will not be comparable",
             "each cell draws a different mix; pin a fixed multi-class set")
    else:
        bad = [w for w in wanted if w not in valid]
        if bad:
            import difflib
            hint = ""
            for b in bad:
                near = difflib.get_close_matches(b, valid, n=1, cutoff=0.6)
                if near:
                    hint += f" '{b}' -> did you mean '{near[0]}'?"
            # parse_attack_modes() RAISES on these, so the attacker container
            # exits at startup while docker still prints "Started" — the run
            # looks fine and contains no attack traffic at all (H.59).
            fail(f"ATTACK_MODE contains unknown class(es): {bad}",
                 f"the attacker container will exit at startup.{hint}")
        elif len(wanted) == 1:
            fail(f"ATTACK_MODE pins a single class ({wanted[0]})",
                 "1 class -> 1.3-3.1% Krum validity; the result measures "
                 "ATTACK_MODE, not Byzantine robustness (H.51). Use 2+.")
        else:
            fams = {c: None for c in wanted}
            try:
                from common.class_taxonomy import family_of
                fams = {c: family_of(c) for c in wanted}
                nf = len(set(fams.values()))
            except Exception:                                  # noqa: BLE001
                nf = 0
            ok(f"{len(wanted)} valid class(es)"
               + (f" spanning {nf} famil{'y' if nf == 1 else 'ies'}" if nf else ""))
            if nf and nf < len(wanted):
                warn(f"{len(wanted)} classes but only {nf} families",
                     "family diversity is what keeps Krum's distances apart; "
                     "one class per family discriminates best")
except Exception as e:                                          # noqa: BLE001
    warn(f"could not validate ATTACK_MODE: {e}")

# ── [4c] RESOLVE the real compose merge for every CPU mode ─────────────────
# Every previous miss (H.20/H.23, H.39, H.43, H.49, H.51, H.57.1, H.58) was a
# setting that LOOKED right in a file and did not survive to the container.
# Reading the files cannot catch that. This runs `docker compose config` — the
# same merge Docker performs — for each mode the sweep will actually use, with
# sentinel values exported, and checks what comes out the other end.
print("\n[4c] compose MERGE resolves correctly for every CPU mode")
_MODES = {
    "constrained":   (["-f", "docker-compose.yml"], None, "1"),
    "unconstrained": (["-f", "docker-compose.yml",
                       "-f", "docker-compose.unconstrained.yml"], "24", "24"),
    "fairshare":     (["-f", "docker-compose.yml",
                       "-f", "docker-compose.unconstrained.yml"], "6", "6"),
}
_SENTINEL = {"KRUM_F": "7", "REPLAY_SCENARIO": "urban_2",
             "ATTACK_MODE": "dosAttack,reversedHeading"}
try:
    import yaml as _yy
    for mode, (files, veh_cpus, expect_cpus) in _MODES.items():
        env = dict(os.environ)
        env.update(_SENTINEL)
        if veh_cpus:
            env["VEHICLE_CPUS"] = veh_cpus
        r = subprocess.run(["docker", "compose"] + files + ["config"],
                           capture_output=True, text=True, env=env, timeout=120)
        if r.returncode != 0:
            fail(f"{mode}: `docker compose config` failed",
                 (r.stderr or "").strip()[-200:] or "see the command output")
            continue
        d = _yy.safe_load(r.stdout)
        v = d["services"]["vehicle"]
        a = d["services"]["attacker"]
        f_ = d["services"]["fl_server"]
        got = str(((v.get("deploy") or {}).get("resources") or {})
                  .get("limits", {}).get("cpus", "unset"))
        ve, ae, fe = (v.get("environment") or {}, a.get("environment") or {},
                      f_.get("environment") or {})

        if got == expect_cpus:
            ok(f"{mode}: vehicle cpus resolves to {got}")
        else:
            fail(f"{mode}: vehicle cpus resolved to {got}, expected {expect_cpus}",
                 "the override did not merge as intended")

        # The exports the sweep sets PER CELL must survive the override. An
        # override file that reintroduced a literal would silently discard them.
        for k, want in _SENTINEL.items():
            src = fe if k == "KRUM_F" else (ve if k == "REPLAY_SCENARIO" else ae)
            gotv = str(src.get(k, "<absent>"))
            if gotv == want:
                ok(f"{mode}: {k} passes through as {want!r}")
            else:
                fail(f"{mode}: {k} resolved to {gotv!r}, expected {want!r}",
                     "the sweep exports this per cell; it is being discarded")
        # REPLAY_SCENARIO must reach the ATTACKER too (H.57.1).
        if str(ae.get("REPLAY_SCENARIO", "")) == _SENTINEL["REPLAY_SCENARIO"]:
            ok(f"{mode}: REPLAY_SCENARIO reaches the ATTACKER service")
        else:
            fail(f"{mode}: attacker REPLAY_SCENARIO = "
                 f"{ae.get('REPLAY_SCENARIO', '<absent>')!r}",
                 "attack traffic would replay from a different map than the fleet")
except FileNotFoundError:
    warn("docker not on PATH — skipped the compose merge check",
         "run this on the sweep machine; reading the files cannot replace it")
except ImportError:
    warn("PyYAML not installed — skipped the compose merge check")
except Exception as e:                                          # noqa: BLE001
    warn(f"compose merge check could not run: {e}")

# ── [5] channel model: record it, and warn on the unsafe combination ────────
print("\n[5] channel model (H.57)")
ch = os.environ.get("V2V_CHANNEL_MODEL", "0")
rg = os.environ.get("V2V_RANGE_GATE", "0")
if ch in ("0", "", "false"):
    ok("channel model OFF — the sweep measures the detector, not the channel")
else:
    warn(f"channel model ON (range_gate={rg})",
         "every runtime number shifts; do not compare against channel-off runs")
    if rg not in ("0", "", "false"):
        fail("V2V_RANGE_GATE is ON for a detection sweep",
             "it gates on the CLAIMED position, so it suppresses position "
             "falsification — 3 of the 4 pinned attack classes. Unset it.")

# ── [6] the image must be newer than the source ────────────────────────────
print("\n[6] image freshness (model/ and source are COPYed, NOT mounted)")
try:
    r = subprocess.run(["docker", "images", "-q", "--format",
                        "{{.CreatedAt}}", "project-vehicle"],
                       capture_output=True, text=True, timeout=30)
    img = (r.stdout or "").strip().splitlines()
    if not img:
        warn("no 'project-vehicle' image found",
             "run: docker compose build   (H.55/H.56/H.57 are not in any image yet)")
    else:
        ok(f"image exists (built {img[0][:19]})")
        warn("VERIFY it postdates the H.55/H.56/H.57 edits",
             "if unsure: docker compose build --no-cache. An inert fix is how "
             "H.20 and H.40 were lost.")
except Exception:
    warn("could not query docker images", "run `docker compose build` regardless")

# ── [7] the tests that pin all of the above ────────────────────────────────
print("\n[7] the tests covering these fixes")
for t in ("test_phase29_trajectory_session.py",
          "test_phase30_fl_inference_isolation.py",
          "test_phase31_channel_and_perf.py"):
    p = ROOT / "tests" / t
    ok(f"{t} present") if p.exists() else fail(f"{t} missing", "ship tests/ too")

print("\n" + "=" * 68)
if problems:
    print(f"NOT READY — {len(problems)} blocking problem(s):")
    for p in problems:
        print(f"  - {p}")
    print("=" * 68)
    sys.exit(1)
print("READY TO SWEEP" + (f"  ({len(warnings)} warning(s), none blocking)" if warnings else ""))
print("\nNext:")
print("  docker compose build")
print("  DURATION=180 FLEETS=\"4\" PENETRATIONS=\"0.25\" \\")
print("      bash benchmark/run_penetration_sweep.sh      # smoke test first")
print("  bash benchmark/run_penetration_sweep.sh          # full sweep")
print("=" * 68)
sys.exit(0)
