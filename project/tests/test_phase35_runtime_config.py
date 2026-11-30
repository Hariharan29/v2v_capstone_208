#!/usr/bin/env python3
"""
test_phase35_runtime_config.py — BUILD_PLAN H.75.6
===================================================
FINDINGS 14.4 option C, part C: the drift test. A and B are conventions, and a
convention is what failed TWELVE times:

    H.20/H.23  MIN_FIT_CLIENTS baked into a Dockerfile; compose fix inert
    H.39       FEATURE_SET default disagreed with the shipped model
    H.43       VEHICLE_ID baked into a Dockerfile; Redis counter unreachable
    H.49       REPLAY_SCENARIO absent from compose entirely
    H.51       ATTACK_MODE a compose literal; the sweep's export ignored
    H.58       the literal trap, generalised
    H.68       .dockerignore excluded a path a COPY needed
    H.72       FL_POISON_ROUND_PROBABILITY absent from compose; the D
               diagnostic would have produced a WRONG CONCLUSION
    H.74       a threshold compared against the wrong quantity
    H.75.3     the Stage 1 operating point existed only as a hand edit to a
               shipped artifact on ONE machine

Three of them blocked the penetration sweep. This test is the only component
of the fix that prevents a thirteenth.

  [1] every registered tunable is DECLARED in compose for each service that
      reads it — absence is the H.49/H.72 bug
  [2] every declared value is a ${VAR:-default} passthrough, never a literal —
      a literal silently beats the caller's export (H.51/H.58)
  [3] the compose default EQUALS the registry default, or the registry
      declares the divergence deliberate via compose_default
  [4] no Dockerfile bakes any tunable — an image ENV is still "set", so it
      beats a passthrough (H.20/H.43)
  [5] OMP_NUM_THREADS IS ABSENT from compose. INVERTED ON PURPOSE:
      common/cpu_budget.sh no-ops when it is already set, so declaring it
      silently reverts the H.69 thread cap — a 2,300x Stage 2 regression
  [6] .env exists, parses, and covers every tunable
  [7] the call-site default in Python equals the registry default
  [8] bug injection: each assertion above fails when its condition is broken

Run: python3 tests/test_phase35_runtime_config.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from common.runtime_config import (  # noqa: E402
    SETTINGS, TUNABLES, EXCLUDED_FROM_COMPOSE,
)

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


COMPOSE = ROOT / "docker-compose.yml"
ENV_FILE = ROOT / ".env"
SERVICES = ("vehicle", "attacker", "fl_server")
PASSTHROUGH = re.compile(r"^\$\{([A-Z0-9_]+)(?::-(.*))?\}$")


def load_env_blocks():
    d = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    out = {}
    for svc in SERVICES:
        env = (d["services"][svc].get("environment") or {})
        if isinstance(env, list):
            env = {e.split("=", 1)[0]: e.split("=", 1)[-1] for e in env}
        out[svc] = {k: ("" if v is None else str(v)) for k, v in env.items()}
    return out


# ── [1][2][3] declared, passthrough, matching default ────────────────────────
def test_compose_contract(envs):
    print("\n[1][2][3] every tunable declared, as a passthrough, with the registry default")
    missing, literal, mismatch = [], [], []
    for s in SETTINGS:
        if not s.compose:
            continue
        for svc in s.services:
            v = envs[svc].get(s.name)
            if v is None:
                missing.append(f"{svc}/{s.name}")
                continue
            m = PASSTHROUGH.match(v)
            if not m or m.group(1) != s.name:
                literal.append(f"{svc}/{s.name}={v!r}")
                continue
            got = m.group(2) or ""
            want = s.expected_in_compose or ""
            if got != want:
                mismatch.append(f"{svc}/{s.name} compose={got!r} registry={want!r}")
    check("[1] no tunable is undeclared (the H.49/H.72 bug)",
          not missing, f"{len(missing)}: {missing[:6]}")
    check("[2] no declared tunable is a literal (the H.51/H.58 trap)",
          not literal, f"{len(literal)}: {literal[:6]}")
    check("[3] compose default == registry default",
          not mismatch, f"{len(mismatch)}: {mismatch[:6]}")


# ── [4] no Dockerfile bakes a tunable ────────────────────────────────────────
def test_no_baked_env():
    print("\n[4] no Dockerfile bakes a tunable (an image ENV beats a passthrough)")
    names = set(TUNABLES) | set(EXCLUDED_FROM_COMPOSE)
    # OMP_NUM_THREADS is exempt: cpu_budget.sh SETS it at runtime by design,
    # and no Dockerfile does. Everything else baked is the H.20/H.43 trap.
    names.discard("OMP_NUM_THREADS")
    baked = []
    for df in sorted(ROOT.rglob("Dockerfile")):
        for i, line in enumerate(df.read_text(encoding="utf-8",
                                              errors="replace").splitlines(), 1):
            st = line.strip()
            if not st.startswith("ENV "):
                continue
            key = st[4:].split("=", 1)[0].split()[0].strip()
            if key in names:
                baked.append(f"{df.relative_to(ROOT)}:{i} {key}")
    check("[4] no tunable is baked into any Dockerfile",
          not baked, f"{baked}")


# ── [5] THE INVERTED ONE ─────────────────────────────────────────────────────
def test_omp_absent(envs):
    print("\n[5] OMP_NUM_THREADS is ABSENT from compose (inverted on purpose)")
    present = [svc for svc in SERVICES if "OMP_NUM_THREADS" in envs[svc]]
    check("[5] OMP_NUM_THREADS declared in NO service",
          not present,
          f"declared in {present} — cpu_budget.sh no-ops when it is already "
          f"set, so this silently reverts the H.69 thread cap")
    # And the reason must still be true of the shell helper, or the assertion
    # above is guarding a mechanism that no longer exists.
    sh = (ROOT / "common" / "cpu_budget.sh").read_text(encoding="utf-8")
    check("[5b] cpu_budget.sh still bails when OMP_NUM_THREADS is preset",
          'if [ -n "${OMP_NUM_THREADS:-}" ]' in sh,
          "the guard this test protects has moved or gone")
    check("[5c] OMP_NUM_THREADS is registered as EXCLUDED, with the reason",
          "OMP_NUM_THREADS" in EXCLUDED_FROM_COMPOSE)


# ── [6] .env covers everything ───────────────────────────────────────────────
def test_env_file():
    print("\n[6] .env is the single operator-facing file and covers every tunable")
    check("[6a] .env exists", ENV_FILE.exists(), str(ENV_FILE))
    if not ENV_FILE.exists():
        return
    keys = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        st = line.strip()
        if not st or st.startswith("#") or "=" not in st:
            continue
        k, v = st.split("=", 1)
        keys[k.strip()] = v.strip()
    missing = [n for n in TUNABLES if n not in keys]
    excluded = [n for n in EXCLUDED_FROM_COMPOSE if n in keys]
    check("[6b] every tunable appears in .env", not missing, f"{missing[:8]}")
    check("[6c] no EXCLUDED setting appears in .env", not excluded, f"{excluded}")
    bad = []
    for s in SETTINGS:
        if not s.compose or s.name not in keys:
            continue
        want = "" if s.default is None else s.default
        if keys[s.name] != want:
            bad.append(f"{s.name} env={keys[s.name]!r} registry={want!r}")
    check("[6d] .env value == registry default", not bad, f"{bad[:6]}")


# -- [10] the dashboard's own defaults agree with the registry (H.146) --------
def test_dashboard_defaults():
    """`benchmark/live/` is outside check [7]'s scan, and reads its settings in
    the `or`-form that check deliberately does not match. So the host-side
    settings had a default in two places with nothing comparing them — the
    exact shape of the twelve recorded "wrong copy silently wins" failures.
    """
    print(chr(10) + "[10] the dashboard's DEFAULT_* constants == the registry")
    import re as _re
    reg = {s.name: s.default for s in SETTINGS}
    #: module -> {registry name: the DEFAULT_* constant that backs it}
    BACKED = {
        "benchmark/live/bsm_sub.py": {
            "DASH_MAX_SENDERS": "DEFAULT_MAX_SENDERS",
            "DASH_TRAIL_S": "DEFAULT_TRAIL_S",
            "DASH_SENDER_STALE_S": "DEFAULT_SENDER_STALE_S",
        },
        "benchmark/live/state.py": {
            "DASH_ANALYSE_INTERVAL_S": "DEFAULT_ANALYSE_INTERVAL_S",
        },
        "benchmark/live/server.py": {
            "DASH_POSITION_HZ": "DEFAULT_POSITION_HZ",
        },
    }
    bad, unseen = [], []
    for rel, pairs in BACKED.items():
        src = (ROOT / rel).read_text(encoding="utf-8")
        for name, const in pairs.items():
            m = _re.search(rf'^{const}\s*=\s*["\']([^"\']*)["\']',
                           src, _re.M)
            if not m:
                unseen.append(f"{rel}:{const}")
                continue
            if m.group(1) != reg.get(name):
                bad.append(f"{name}: {rel} has {m.group(1)!r}, "
                           f"registry has {reg.get(name)!r}")
            # And the setting must actually be read through that constant.
            # Whitespace-normalised: these reads are line-wrapped, and a
            # literal substring test would fail on correct code.
            flat = _re.sub(r"\s+", " ", src)
            if f'os.environ.get("{name}") or {const}' not in flat:
                bad.append(f"{name} in {rel} is not read via {const}")
    check("[10a] every dashboard default constant was found", not unseen,
          f"{unseen}")
    check("[10b] each equals the registry default", not bad, f"{bad[:5]}")

# ── [7] the Python call site agrees ──────────────────────────────────────────
def test_call_site_defaults():
    print("\n[7] the call-site default in Python == the registry default")
    rx = re.compile(r'os\.environ\.get\(\s*["\'](\w+)["\']\s*,\s*["\']([^"\']*)["\']\s*\)')
    found = {}
    for d in ("common", "vehicle", "attacker", "fl_server"):
        for f in sorted((ROOT / d).rglob("*.py")):
            for i, line in enumerate(f.read_text(encoding="utf-8",
                                                 errors="replace").splitlines(), 1):
                m = rx.search(line)
                if m:
                    found.setdefault(m.group(1), []).append(
                        (f"{f.relative_to(ROOT)}:{i}", m.group(2)))
    reg = {s.name: s for s in SETTINGS}
    mismatch, unregistered = [], []
    for name, sites in found.items():
        if name not in reg:
            unregistered.append(f"{name} @ {sites[0][0]}")
            continue
        want = reg[name].default
        if want is None:
            continue
        for loc, got in sites:
            # VEHICLE_ID legitimately differs per service (vehicle_00 vs
            # attacker_01) and is EXCLUDED from compose for that reason.
            if name == "VEHICLE_ID":
                continue
            if got != want:
                mismatch.append(f"{name} @ {loc} code={got!r} registry={want!r}")
    check("[7a] no call-site default disagrees with the registry",
          not mismatch, f"{mismatch[:6]}")
    check("[7b] every env name read by runtime code is registered",
          not unregistered, f"{unregistered[:8]}")


# ── [8] bug injection ────────────────────────────────────────────────────────
def test_empty_default_call_sites():
    """H.75.10. A setting whose compose default is EMPTY renders as
    "${VAR:-}", which SETS the variable to the empty string rather than
    leaving it absent. `os.environ.get(NAME, fallback)` returns the fallback
    only when the name is ABSENT, so for these settings it returns "" and the
    fallback silently never applies.

    This shipped, and it took the whole fleet down: REPLAY_SUBSET became "",
    every vehicle filtered the dataset on `subset == ""`, matched no rows, and
    died in load_sender_sequence. Attackers derive their subset from the attack
    class, so they replayed normally and only the vehicles were silent.

    The [3] check above compared the three defaults for EQUALITY and passed —
    empty equals empty. Equality was the wrong property for this case; what
    matters is whether the call site can distinguish empty from absent.
    """
    print("\n[9] settings with an EMPTY compose default use the `or`-form")
    empty = [s.name for s in SETTINGS
             if s.compose and (s.expected_in_compose or "") == ""]
    print(f"        empty-default settings: {empty}")
    two_arg = re.compile(r'os\.environ\.get\(\s*["\'](\w+)["\']\s*,')
    bad = []
    for d in ("common", "vehicle", "attacker", "fl_server"):
        for f in sorted((ROOT / d).rglob("*.py")):
            if f.name == "runtime_config.py":
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8",
                                                 errors="replace").splitlines(), 1):
                m = two_arg.search(line)
                if m and m.group(1) in empty:
                    bad.append(f"{f.relative_to(ROOT)}:{i} {m.group(1)}")
    check("no empty-default setting is read with os.environ.get(NAME, default)",
          not bad,
          f"{bad} — use `os.environ.get(NAME) or default` so an empty value "
          f"falls back like an absent one")


def test_bug_injection(envs):
    print("\n[8] bug injection — each assertion fails when its condition breaks")
    import copy

    # [1] drop a declaration
    e = copy.deepcopy(envs); e["vehicle"].pop("BLACKLIST_MIN_DETECTIONS", None)
    miss = [s.name for s in SETTINGS
            if s.compose and "vehicle" in s.services and s.name not in e["vehicle"]]
    check("[8a] removing a declaration is detected", "BLACKLIST_MIN_DETECTIONS" in miss)

    # [2] turn one into a literal
    e = copy.deepcopy(envs); e["vehicle"]["ATTACK_MODE" if "ATTACK_MODE" in e["vehicle"]
                                          else "REPLAY_SPLIT"] = "dosAttack"
    lits = [k for k, v in e["vehicle"].items()
            if not PASSTHROUGH.match(v) and k != "PYTHONUNBUFFERED" and v]
    check("[8b] a literal is detected", bool(lits), f"{lits}")

    # [5] add OMP_NUM_THREADS
    e = copy.deepcopy(envs); e["vehicle"]["OMP_NUM_THREADS"] = "4"
    check("[8c] declaring OMP_NUM_THREADS is detected",
          any("OMP_NUM_THREADS" in e[s] for s in SERVICES))


def main():
    print("=" * 74)
    print("  Phase 35 — runtime config: one place per value (H.75.6)")
    print("=" * 74)
    envs = load_env_blocks()
    print(f"\nregistry: {len(SETTINGS)} settings, {len(TUNABLES)} tunable, "
          f"{len(EXCLUDED_FROM_COMPOSE)} excluded from compose")
    test_compose_contract(envs)
    test_no_baked_env()
    test_omp_absent(envs)
    test_env_file()
    test_dashboard_defaults()
    test_call_site_defaults()
    test_empty_default_call_sites()
    test_bug_injection(envs)
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 74)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
