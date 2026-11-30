#!/usr/bin/env bash
# doctor.sh — can this machine run the project, and does it still pass?
# =============================================================================
#     bash doctor.sh            environment, then the whole test suite
#     bash doctor.sh --quick    environment only (seconds)
#     bash doctor.sh --tests    the suite only
#     bash doctor.sh --debug    diagnose a stack that is up or has just failed
#
# WHY IT EXISTS. preflight.py checks docker, model artifacts, keys, dataset and
# headroom, and it deliberately uses ONLY the standard library so it works on a
# bare machine. That design has one hole: it cannot check whether the project's
# Python dependencies are installed, because checking would require them.
#
# The hole was not theoretical. A run machine had every container dependency
# and the documented host file installed, and the suite died before its first
# check on `import yaml` — a module no requirements file mentioned. The
# environment section below closes that by DERIVING what is needed from the
# imports actually present in the repo, so it cannot drift out of date the way
# a hand-maintained list does.
#
# Exit 0 = everything checked passed. Non-zero = something must be fixed.
#
# Owner: project root
set -uo pipefail

MODE="all"
for a in "$@"; do
  case "$a" in
    --quick) MODE="quick" ;;
    --tests) MODE="tests" ;;
    --debug) MODE="debug" ;;
    *) echo "usage: bash doctor.sh [--quick|--tests|--debug]" >&2; exit 2 ;;
  esac
done

PY="$(command -v python3 || command -v python)"
FAILED=0
say()  { echo "[$(date +%H:%M:%S)] $*"; }
head_() { echo; echo "== $* =="; }
bad()  { echo "  FAIL  $*"; FAILED=1; }
good() { echo "  ok    $*"; }
note() { echo "  note  $*"; }

[ -f docker-compose.yml ] || { echo "run this from project/" >&2; exit 1; }
[ -n "$PY" ] || { echo "no python3 on PATH" >&2; exit 1; }

# ── --debug: diagnose what is running or what just died ──────────────────────
if [ "$MODE" = "debug" ]; then
  head_ "containers"
  docker compose ps 2>&1 | sed 's/^/  /'

  head_ "containers that exited non-zero"
  docker compose ps -a --format '{{.Name}}\t{{.State}}\t{{.ExitCode}}' 2>/dev/null \
    | awk -F'\t' '$3 != 0 && $3 != "" {print "  " $0}' || echo "  (none, or format unsupported)"

  head_ "tracebacks in the current logs"
  n=$(docker compose logs 2>/dev/null | grep -c "Traceback (most recent call last)" || true)
  echo "  ${n:-0} traceback(s)"
  if [ "${n:-0}" -gt 0 ]; then
    docker compose logs 2>/dev/null | grep -A12 "Traceback (most recent call last)" \
      | tail -60 | sed 's/^/  /'
  fi

  head_ "errors and warnings, last 30"
  docker compose logs 2>/dev/null | grep -E "ERROR|CRITICAL|refus|Failed|FATAL" \
    | tail -30 | sed 's/^/  /' || echo "  (none)"

  head_ "signs of life"
  for pat in "V2V IDS Federated Learning Server" "Initialising benign vehicle" \
             "Attacker initialised" "AggregationMetrics" "ATTACK DETECTED" \
             "FLAttackDetector] Initialised: rule="; do
    c=$(docker compose logs 2>/dev/null | grep -c "$pat" || true)
    printf "  %-42s %s\n" "$pat" "${c:-0}"
  done

  head_ "host processes"
  bash stop.sh --status 2>/dev/null | sed 's/^/  /'

  head_ "dashboard log, last 20"
  d=$(ls -t benchmark/results/live/*.dashboard.log 2>/dev/null | head -1)
  if [ -n "$d" ]; then echo "  ${d}"; tail -20 "$d" | sed 's/^/  /';
  else echo "  (no dashboard log)"; fi
  echo
  say "debug dump complete"
  exit 0
fi

# ── environment ──────────────────────────────────────────────────────────────
if [ "$MODE" != "tests" ]; then
  head_ "python"
  v=$("$PY" -c 'import sys;print("%d.%d.%d"%sys.version_info[:3])')
  ok=$("$PY" -c 'import sys;print(1 if sys.version_info[:2]>=(3,10) else 0)')
  if [ "$ok" = "1" ]; then good "python ${v} at ${PY}"; else
    bad "python ${v} — 3.10+ is required (sys.stdlib_module_names, match, X|Y types)"; fi
  if "$PY" -c 'import sys;sys.exit(0 if sys.prefix!=sys.base_prefix else 1)' 2>/dev/null; then
    good "running in a virtual environment"
  else
    note "not in a virtualenv — fine, but pip installs go system-wide"
  fi

  head_ "python dependencies"
  # DERIVED, not listed. Every top-level import in the repo, minus the standard
  # library and minus this repo's own modules, is a third-party requirement.
  # A hand-maintained list is what let yaml go undeclared through 48 test files.
  "$PY" - <<'PYCHECK'
import ast, importlib.util, os, sys
from pathlib import Path

ROOT = Path(".").resolve()
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules",
             "dataset", "model", "results"}

# Package name to install when the MODULE name differs. Only these four do.
PIP_NAME = {"yaml": "PyYAML", "nacl": "PyNaCl", "sklearn": "scikit-learn",
            "cv2": "opencv-python"}

local, mods = set(), {}
for p in ROOT.rglob("*.py"):
    if any(part in SKIP_DIRS for part in p.parts):
        continue
    local.add(p.stem)
    # And the DIRECTORY a module lives in: `import common.constants` and
    # `from benchmark.live import tail` name a package, not a distribution.
    # Without this, every one of this repo's own packages is reported missing.
    for part in p.relative_to(ROOT).parts[:-1]:
        local.add(part)

for p in ROOT.rglob("*.py"):
    if any(part in SKIP_DIRS for part in p.parts):
        continue
    try:
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            # level>0 is a relative import: always local.
            names = [] if node.level else [(node.module or "").split(".")[0]]
        else:
            continue
        for n in names:
            if n and n not in local and n not in sys.stdlib_module_names:
                mods.setdefault(n, set()).add(str(p.relative_to(ROOT)))

missing = []
for m in sorted(mods):
    if importlib.util.find_spec(m) is None:
        missing.append(m)

for m in sorted(mods):
    mark = "FAIL " if m in missing else "ok   "
    print(f"  {mark} {m}")

if missing:
    print()
    print("  MISSING, and each one stops a real command:")
    for m in missing:
        users = sorted(mods[m])
        shown = ", ".join(users[:3]) + (f" (+{len(users)-3} more)" if len(users) > 3 else "")
        print(f"    {m:<14} imported by {shown}")
    print()
    print("  fix:  pip install -r requirements.txt")
    print("        (the root file; benchmark/requirements.txt is host TOOLING")
    print("         only and deliberately omits torch, lightgbm and flwr,")
    print("         which the test suite imports)")
    sys.exit(1)
PYCHECK
  [ $? -eq 0 ] || FAILED=1

  head_ "crypto pins"
  # The host MEASURES what the containers RUN. A different version measures a
  # library this system does not ship, which is how a benchmark once died on
  # `cannot import name 'falcon_512'`.
  "$PY" - <<'PYPIN'
import re, sys
from pathlib import Path
try:
    import importlib.metadata as md
except ImportError:
    sys.exit(0)
want = None
for line in Path("benchmark/requirements.txt").read_text(encoding="utf-8").splitlines():
    m = re.match(r"\s*pqcrypto\s*==\s*([0-9.]+)", line)
    if m:
        want = m.group(1)
try:
    have = md.version("pqcrypto")
except Exception:
    print("  FAIL  pqcrypto is not installed"); sys.exit(1)
if want and have != want:
    print(f"  FAIL  pqcrypto {have} installed, {want} pinned")
    print("        fix: pip install -r requirements.txt")
    sys.exit(1)
print(f"  ok    pqcrypto {have} matches the pin")
PYPIN
  [ $? -eq 0 ] || FAILED=1

  head_ "docker"
  if command -v docker >/dev/null 2>&1; then
    good "docker $(docker --version 2>/dev/null | sed 's/Docker version //')"
    if docker info >/dev/null 2>&1; then good "the daemon is reachable"
    else bad "the daemon is not reachable — start Docker Desktop, or: sudo systemctl start docker"; fi
    if docker compose version >/dev/null 2>&1; then
      good "compose $(docker compose version --short 2>/dev/null)"
    else
      bad "docker compose v2 is missing — 'docker-compose' v1 is not supported"
    fi
  else
    bad "docker is not on PATH"
  fi

  head_ "configuration"
  if [ -f .env ]; then
    good ".env present ($(grep -cE '^[A-Z_][A-Z0-9_]*=' .env) of 89 registered settings; 11 must NOT be set there)"
    t=$(grep -E '^IDS_STAGE1_THRESHOLD=' .env | cut -d= -f2)
    if [ -z "$t" ]; then
      note "IDS_STAGE1_THRESHOLD is empty -> the artifact's 0.9681 is used."
      note "     Every sweep in FINDINGS 20 ran at 0.9950; results are NOT"
      note "     comparable across the two. Set it if you need comparability."
    else
      good "IDS_STAGE1_THRESHOLD=${t}"
    fi
  else
    bad ".env is missing — it is generated from common/runtime_config.py"
  fi

  head_ "ports"
  for p in 8099 6379 8080; do
    # NOT `| grep -q`. grep exits at the first match, ss takes SIGPIPE, and
    # pipefail makes the pipeline 141 on a SUCCESSFUL match — so a port that IS
    # in use would be reported free. Same defect as H.123, found by phase 53.
    inuse=0
    if command -v ss >/dev/null 2>&1; then
      inuse=$(ss -ltn 2>/dev/null | grep -c ":${p} " || true)
    fi
    if [ "${inuse:-0}" -gt 0 ]; then
      note "port ${p} is in use — 8099 dashboard, 6379 redis, 8080 fl_server"
      note "     if that is a leftover from an earlier run:  bash stop.sh"
    else
      good "port ${p} free"
    fi
  done

  head_ "preflight (docker, artifacts, keys, dataset, headroom)"
  if "$PY" preflight.py > /tmp/doctor_preflight.$$ 2>&1; then
    grep -E "^\s*\[ OK \]|READY" /tmp/doctor_preflight.$$ | tail -12 | sed 's/^/  /'
    good "preflight passed"
  else
    sed 's/^/  /' /tmp/doctor_preflight.$$ | tail -25
    bad "preflight failed — the lines above say what and how to fix it"
  fi
  rm -f /tmp/doctor_preflight.$$
fi

# ── the suite ────────────────────────────────────────────────────────────────
if [ "$MODE" = "all" ] || [ "$MODE" = "tests" ]; then
  head_ "test suite"
  say "49 files. test_phase10_feature_parity replays 77,906 messages; allow a few minutes."
  total=0; failed_files=""
  for f in tests/test_phase*.py; do
    out="$("$PY" "$f" 2>&1)"
    rc=$?
    n=$(echo "$out"  | grep -oE "[0-9]+ (passed|checks passed)" | grep -oE "^[0-9]+" | tail -1)
    nf=$(echo "$out" | grep -oE "[0-9]+ failed" | grep -oE "^[0-9]+" | tail -1)
    n=${n:-0}; nf=${nf:-0}
    total=$(( total + n ))
    if [ "$nf" != "0" ] || [ $rc -ne 0 ]; then
      printf "  FAIL  %-46s %s checks, %s failed\n" "$(basename "$f")" "$n" "$nf"
      echo "$out" | grep -E "^\s*(FAIL|Traceback|ModuleNotFoundError|[A-Za-z]*Error)" \
        | head -4 | sed 's/^/          /'
      failed_files="${failed_files} $(basename "$f")"
      FAILED=1
    else
      printf "  ok    %-46s %s checks\n" "$(basename "$f")" "$n"
    fi
  done
  echo
  say "${total} checks across 49 files"
  [ -n "$failed_files" ] && say "failing:${failed_files}"
fi

echo
echo "==================================================================="
if [ "$FAILED" -eq 0 ]; then
  echo "  HEALTHY — this machine can build and run the project"
  echo "  next:  bash run.sh <tag>"
else
  echo "  PROBLEMS FOUND — see the FAIL lines above"
fi
echo "==================================================================="
exit "$FAILED"
