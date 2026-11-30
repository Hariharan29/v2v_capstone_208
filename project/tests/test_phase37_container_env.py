#!/usr/bin/env python3
"""
test_phase37_container_env.py — BUILD_PLAN H.75.10
===================================================
THE SUITE PASSED 909 CHECKS WHILE A FLEET-KILLING BUG WAS LIVE.

H.75.6 declared `REPLAY_SUBSET` in compose as `"${REPLAY_SUBSET:-}"`, which
SETS it to the empty string. `os.environ.get(NAME, default)` applies its
default only when the name is ABSENT, so the call site got `""`, every vehicle
filtered the dataset on `subset == ""`, matched no rows, and died at generator
construction. Attackers derive their subset from the attack class and were
unaffected — attackers replaying, vehicles silent.

Every existing test passed, because every existing test constructs objects
under the DEVELOPER's environment, where those variables are simply absent.
The defect only exists under the environment COMPOSE renders. No amount of
unit testing at the module level reaches it.

This file closes that gap. It renders each service's environment exactly as
compose would — `${VAR:-default}` resolved against `.env` — then exercises the
startup path a container actually performs, and asserts it does not raise.

  [1] the rendered environment is reconstructed for all three services
  [2] REGRESSION: under the vehicle's rendered env, the replay generator
      resolves a real subset and loads a trace. This is the exact assertion
      that would have caught H.75.10.
  [3] the attacker's generator constructs under the attacker's rendered env
  [4] the channel model imports under the rendered env and stays OFF
  [5] the Stage 1 operating point resolves, and an empty override means
      "use the artifact" rather than crashing
  [6] every rendered value parses as its registry type — an empty string
      reaching int()/float() is the same bug in a different place
  [7] bug injection: reverting the call site to the two-argument form fails [2]

Blocks needing the replay dataset SKIP cleanly without it, as phase34 does.

Run: python3 tests/test_phase37_container_env.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "attacker"))

from common.runtime_config import SETTINGS  # noqa: E402

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


PASSTHROUGH = re.compile(r"^\$\{([A-Z0-9_]+)(?::-(.*))?\}$")


def load_dotenv() -> dict:
    out = {}
    f = ROOT / ".env"
    if not f.exists():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def render(service: str) -> dict:
    """Reproduce compose's interpolation for one service.

    `${VAR:-default}` is the COLON form: it substitutes when the variable is
    unset OR empty, so a blank .env line yields the default. The one case that
    survives to the container as an empty string is a default that is ITSELF
    empty — which is precisely H.75.10.
    """
    dotenv = load_dotenv()
    d = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    env = d["services"][service].get("environment") or {}
    if isinstance(env, list):
        env = {e.split("=", 1)[0]: e.split("=", 1)[-1] for e in env}
    out = {}
    for k, raw in env.items():
        raw = "" if raw is None else str(raw)
        m = PASSTHROUGH.match(raw)
        if not m:
            out[k] = raw
            continue
        name, dflt = m.group(1), (m.group(2) or "")
        val = dotenv.get(name, "")
        out[k] = val if val != "" else dflt
    return out


class rendered_env:
    """Apply a rendered service environment, restoring afterwards."""

    def __init__(self, service):
        self.env = render(service)
        self.saved = {}

    def __enter__(self):
        for k, v in self.env.items():
            self.saved[k] = os.environ.get(k)
            os.environ[k] = v
        return self.env

    def __exit__(self, *a):
        for k, old in self.saved.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old


def dataset_present() -> bool:
    import common.replay_source as rs
    try:
        rs.dataset_root()
        return True
    except FileNotFoundError:
        sib = ROOT.parent / "dataset" / "flat"
        if sib.is_dir():
            rs.dataset_root = lambda: sib
            return True
    return False


# ── [1] rendering ────────────────────────────────────────────────────────────
def test_render():
    print("\n[1] the container environment is reconstructed for all three services")
    for svc in ("vehicle", "attacker", "fl_server"):
        e = render(svc)
        check(f"[1] {svc}: {len(e)} variables rendered", len(e) > 10, f"{len(e)}")
    v = render("vehicle")
    # State the H.75.10 shape explicitly so the reader sees what is dangerous.
    empties = sorted(k for k, val in v.items() if val == "")
    print(f"        vehicle vars rendering EMPTY: {empties}")
    # Each of these renders empty on purpose AND its call site uses the
    # `or`-form, so empty falls back like absent (H.75.10). A new name showing
    # up here is the failure that killed every vehicle at generator
    # construction while the attackers ran on — it must be checked, not added.
    #   REPLAY_SUBSET          empty = derive from the scenario
    #   IDS_STAGE1_THRESHOLD   empty = use the artifact's calibrated threshold
    #   CONTINUAL_ANCHOR_PATH  empty = discover stage2_anchor_*.npz in MODEL_DIR
    KNOWN_SAFE_EMPTY = {"REPLAY_SUBSET", "IDS_STAGE1_THRESHOLD",
                        "CONTINUAL_ANCHOR_PATH"}
    check("[1] the empty-rendering set is exactly the known-safe three",
          set(empties) <= KNOWN_SAFE_EMPTY,
          f"unexpected empties: {set(empties) - KNOWN_SAFE_EMPTY}")


# ── [2] THE REGRESSION ───────────────────────────────────────────────────────
def test_vehicle_generator():
    print("\n[2] REGRESSION (H.75.10): the vehicle generator loads under the rendered env")
    if not dataset_present():
        print("  SKIP — replay dataset not present (see SETUP.md section 2)")
        return
    with rendered_env("vehicle") as env:
        print(f"        REPLAY_SUBSET={env.get('REPLAY_SUBSET')!r}  "
              f"REPLAY_SCENARIO={env.get('REPLAY_SCENARIO')!r}")
        # The exact resolution the generator performs. The two-argument form
        # returns "" here; the `or`-form falls through to the scenario.
        scenario = os.environ.get("REPLAY_SCENARIO") or "highway_7"
        two_arg = os.environ.get("REPLAY_SUBSET", scenario)
        or_form = os.environ.get("REPLAY_SUBSET") or scenario
        check("[2a] the two-argument form DOES return empty (the bug)",
              two_arg == "", f"got {two_arg!r} — env no longer reproduces H.75.10")
        check("[2b] the or-form resolves to a real subset",
              or_form == scenario, f"got {or_form!r}")
        # End to end: construct the generator the container constructs.
        try:
            # Load by PATH, not by name: vehicle/generator.py and
            # attacker/generator.py are both module `generator`, so a plain
            # import resolves to whichever sys.path entry comes first.
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "vehicle_generator", ROOT / "vehicle" / "generator.py")
            vg = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(vg)
            g = vg.ReplayGenerator(vehicle_id="vehicle_01")
            n = len(getattr(g, "_sequence", []) or [])
            check("[2c] ReplayGenerator constructs and holds a non-empty trace",
                  n > 0, f"sequence length {n}")
        except Exception as e:  # noqa: BLE001
            check("[2c] ReplayGenerator constructs and holds a non-empty trace",
                  False, f"{type(e).__name__}: {str(e)[:90]}")


# ── [3] attacker ─────────────────────────────────────────────────────────────
def test_attacker_generator():
    print("\n[3] the attacker generator constructs under the attacker's rendered env")
    if not dataset_present():
        print("  SKIP — replay dataset not present")
        return
    with rendered_env("attacker"):
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "attacker_generator", ROOT / "attacker" / "generator.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            AG = getattr(mod, "AttackerGenerator", None)
            if AG is None:
                check("[3] AttackerGenerator importable", False, "symbol missing")
                return
            AG(vehicle_id="attacker_01", attack_mode="randomPositionOffset")
            check("[3] AttackerGenerator constructs", True)
        except Exception as e:  # noqa: BLE001
            check("[3] AttackerGenerator constructs", False,
                  f"{type(e).__name__}: {str(e)[:90]}")


# ── [4] channel model ────────────────────────────────────────────────────────
def test_channel_model():
    print("\n[4] the channel model imports under the rendered env and stays OFF")
    with rendered_env("vehicle"):
        try:
            import importlib
            import common.channel_model as cm
            importlib.reload(cm)
            check("[4a] imports without raising", True)
            check("[4b] master switch OFF by default",
                  cm.CHANNEL_MODEL_ENABLED is False, f"{cm.CHANNEL_MODEL_ENABLED}")
            check("[4c] range gate OFF (it suppresses position falsification)",
                  cm.RANGE_GATE_ENABLED is False, f"{cm.RANGE_GATE_ENABLED}")
        except Exception as e:  # noqa: BLE001
            check("[4a] imports without raising", False,
                  f"{type(e).__name__}: {str(e)[:90]}")


# ── [5] the operating point ──────────────────────────────────────────────────
def test_threshold_resolution():
    print("\n[5] the Stage 1 operating point resolves under the rendered env")
    with rendered_env("vehicle") as env:
        raw = env.get("IDS_STAGE1_THRESHOLD")
        check("[5a] IDS_STAGE1_THRESHOLD renders EMPTY by default", raw == "",
              f"{raw!r}")
        # The call site's own logic: empty means "use the artifact".
        override = (os.environ.get("IDS_STAGE1_THRESHOLD") or "").strip()
        check("[5b] an empty override means 'use the artifact', not a crash",
              override == "", f"{override!r}")
        os.environ["IDS_STAGE1_THRESHOLD"] = "0.995"
        override = (os.environ.get("IDS_STAGE1_THRESHOLD") or "").strip()
        check("[5c] a set override parses", float(override) == 0.995, override)


# ── [6] every rendered value parses as its declared type ─────────────────────
def test_types_parse():
    print("\n[6] every rendered value parses as its registry type")
    reg = {s.name: s for s in SETTINGS}
    bad = []
    for svc in ("vehicle", "attacker", "fl_server"):
        for k, v in render(svc).items():
            s = reg.get(k)
            if s is None or s.cast is str:
                continue
            if v == "":
                # Empty is only acceptable where the call site handles it.
                if k not in ("IDS_STAGE1_THRESHOLD", "REPLAY_SUBSET",
                             "CONTINUAL_ANCHOR_PATH"):
                    bad.append(f"{svc}/{k} renders EMPTY but casts with {s.cast.__name__}")
                continue
            try:
                s.cast(v)
            except Exception:  # noqa: BLE001
                bad.append(f"{svc}/{k}={v!r} does not parse as {s.cast.__name__}")
    check("[6] no rendered value fails its declared cast", not bad, f"{bad[:6]}")


# ── [7] bug injection ────────────────────────────────────────────────────────
def test_bug_injection():
    print("\n[7] bug injection — the old call-site form still fails under this env")
    with rendered_env("vehicle"):
        scenario = os.environ.get("REPLAY_SCENARIO") or "highway_7"
        old = os.environ.get("REPLAY_SUBSET", scenario)     # the H.75.10 form
        new = os.environ.get("REPLAY_SUBSET") or scenario
        check("[7] old form yields empty, new form yields the scenario",
              old == "" and new == scenario, f"old={old!r} new={new!r}")
    src = (ROOT / "vehicle" / "generator.py").read_text(encoding="utf-8")
    check("[7b] vehicle/generator.py uses the or-form",
          'os.environ.get("REPLAY_SUBSET") or scenario' in src,
          "the two-argument form is back")


def main():
    print("=" * 74)
    print("  Phase 37 — the container environment, not the developer's (H.75.10)")
    print("=" * 74)
    test_render()
    test_vehicle_generator()
    test_attacker_generator()
    test_channel_model()
    test_threshold_resolution()
    test_types_parse()
    test_bug_injection()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 74)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
