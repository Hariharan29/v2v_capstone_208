#!/usr/bin/env python3
"""
preflight_reproduce.py — does THIS checkout still reproduce the recorded results?
=================================================================================
Every number in FINDINGS §20-§23 came from a machine that had accumulated months
of fixes, and from a configuration that was correct at the time. Nothing checked
that a fresh checkout still agrees. Three of this project's recorded failures
were exactly that shape — a setting present in one place, the wrong copy
silently winning (H.20/H.23, H.43, H.49, H.72, H.75.10) — and each was found by
a run rather than by a check.

This is the check. It runs in SECONDS and needs no Docker, because everything it
verifies is static: the shipped configuration, the artifacts, the recorded
results, and the agreement between them.

    python3 preflight_reproduce.py            # fast static checks
    python3 preflight_reproduce.py --strict   # also fail on WARN

WHAT IT IS NOT. It does not run the fleet, so it cannot tell you the numbers
still reproduce — only that nothing which WOULD change them has drifted. A live
confirmation still needs a smoke run; `--print-smoke` emits the exact command.

Distinct from `preflight.py`, which checks a machine can START a run (Docker,
images, dataset mount). This checks that a run WOULD BE COMPARABLE to the
recorded ones.

Owner: benchmark
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

OK, WARN, FAIL = "ok", "warn", "fail"
RESULTS: list[tuple[str, str, str]] = []


def rec(status: str, name: str, detail: str = "") -> None:
    RESULTS.append((status, name, detail))


# ─────────────────────────────────────────────────────────────────────────────
# 1. The configuration the recorded results were measured under
# ─────────────────────────────────────────────────────────────────────────────
#: Settings whose value IS part of every recorded number. A drift here does not
#: break the system — it makes the next run incomparable to §20-§23, which is
#: worse, because nothing announces it.
MEASURED_UNDER = {
    "REPLAY_SCENARIO": "highway_7",   # H.57
    "REPLAY_SPLIT": "Test",           # never Train
    "TORCH_MAX_THREADS": "1",         # H.69 — 2,300x regression if reverted
    "BLACKLIST_MIN_DETECTIONS": "3",  # H.47
    "BLACKLIST_WINDOW_S": "10",       # H.47; see FINDINGS 23.10 before changing
    "KRUM_COLLAPSE_DUPLICATES": "1",  # H.75.5
    "SYBIL_MULTI_IDENTITY": "0",      # H.79 — ON changes what Sybil MEANS
    "FL_POISON_STRENGTH": "1.0",      # H.75.4
    # H.90. Not part of any recorded number — the bound cannot fire at the
    # scales §20-§23 ran at (2-17 senders per receiver, 148 under Sybil).
    # Guarded anyway: lowering it below the fleet size WOULD start evicting
    # live senders and change naming, and that must not happen silently.
    "IDS_MAX_TRACKED_SENDERS": "2048",
}


def check_config_matches_measured() -> None:
    try:
        from common.runtime_config import SETTINGS
    except Exception as e:                                   # pragma: no cover
        rec(FAIL, "runtime_config imports", str(e))
        return
    reg = {s.name: s for s in SETTINGS}
    for name, want in MEASURED_UNDER.items():
        s = reg.get(name)
        if s is None:
            rec(FAIL, f"{name} is registered", "absent from the registry")
            continue
        got = s.expected_in_compose
        rec(OK if got == want else FAIL,
            f"{name} == {want}",
            "" if got == want else
            f"registry says {got!r} — a run now is NOT comparable to §20-§23")

    # The Stage 1 operating point is the subtle one: empty means "use the
    # artifact" (0.9681), but every recorded sweep ran at 0.9950.
    thr = reg.get("IDS_STAGE1_THRESHOLD")
    env = (os.environ.get("IDS_STAGE1_THRESHOLD") or "").strip()
    if env:
        rec(OK if env == "0.995" else WARN,
            f"IDS_STAGE1_THRESHOLD={env}",
            "" if env == "0.995" else "§20-§23 were all measured at 0.9950")
    else:
        rec(WARN, "IDS_STAGE1_THRESHOLD is unset",
            "unset = the artifact's 0.9681, NOT the 0.9950 every sweep used. "
            "Set it in .env before a comparable run.")


def check_env_file_agrees() -> None:
    """`.env` is the file an operator edits; compose is passthrough-only."""
    envf = ROOT / ".env"
    if not envf.exists():
        rec(WARN, ".env exists", "absent — compose will use its own defaults")
        return
    vals = {}
    for line in envf.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip()
    bad = [f"{k}={vals[k]!r} (want {w!r})"
           for k, w in MEASURED_UNDER.items()
           if k in vals and vals[k] != w]
    rec(OK if not bad else FAIL, ".env matches the measured configuration",
        "; ".join(bad))


# ─────────────────────────────────────────────────────────────────────────────
# 2. The artifacts the recorded results were produced by
# ─────────────────────────────────────────────────────────────────────────────
def check_artifacts() -> None:
    model = ROOT / "model"
    wanted = {
        "stage1_gbt_*.txt": "Stage 1 DEPLOYMENT artifact (native LightGBM, "
                            "not the .joblib pickle)",
        "stage1_feature_cols_*.json": "the feature list the runtime cross-checks",
        "stage1_metrics_*.json": "carries the calibrated threshold",
        "stage2_tcn_*.pt": "Stage 2 TCN",
    }
    for pat, why in wanted.items():
        hits = list(model.glob(pat))
        rec(OK if hits else FAIL, f"model/{pat}", "" if hits else why)

    # The feature contract: the shipped column list must equal the constant the
    # runtime uses. ids_inference.py checks this at startup — but only once a
    # container is running, which is too late to be useful here.
    try:
        from common.constants import NUMERIC_FEATURE_COLS
        cols = sorted(model.glob("stage1_feature_cols_*.json"))
        if cols:
            shipped = json.loads(cols[0].read_text())
            shipped = shipped.get("numeric", shipped) if isinstance(shipped, dict) else shipped
            num = [c for c in shipped if c in set(NUMERIC_FEATURE_COLS)]
            rec(OK if len(num) == len(NUMERIC_FEATURE_COLS) else FAIL,
                "shipped feature list == NUMERIC_FEATURE_COLS",
                f"artifact has {len(shipped)}, constants has "
                f"{len(NUMERIC_FEATURE_COLS)} — a V0/V1 image mix would look "
                f"exactly like this")
    except Exception as e:
        rec(WARN, "feature-contract cross-check", str(e))


# ─────────────────────────────────────────────────────────────────────────────
# 3. The recorded results, and their internal consistency
# ─────────────────────────────────────────────────────────────────────────────
def check_recorded_results() -> None:
    try:
        import sweep_results as SW
    except Exception as e:
        rec(FAIL, "sweep_results imports", str(e))
        return

    tot = sum(c["verdicts"] for c in SW.CELLS)
    rec(OK if tot == SW.TOTAL_VERDICTS else FAIL,
        "sweep totals are self-consistent",
        f"{tot} != {SW.TOTAL_VERDICTS}")
    rec(OK if SW.TOTAL_POISONER_SELECTED == 0 else FAIL,
        "0 poisoners selected across the strength curve",
        f"got {SW.TOTAL_POISONER_SELECTED}")

    # The infeasible cell must stay recorded as None, never 0 — reporting it as
    # 0% validity is the specific misreading the module warns about.
    infeasible = [c for c in SW.CELLS if not c["krum_feasible"]]
    rec(OK if all(c["krum_valid"] is None for c in infeasible) else FAIL,
        "below-floor cells record krum_valid=None, not 0",
        "a 0 here would be reported as 0% validity")

    # The config the results were taken under must still match this checkout.
    rec(OK if SW.CONFIG["scenario"] == MEASURED_UNDER["REPLAY_SCENARIO"] else FAIL,
        "sweep_results CONFIG matches the shipped scenario")
    rec(OK if SW.CONFIG["stage1_threshold"] == 0.995 else FAIL,
        "sweep_results CONFIG records the 0.9950 operating point")


def check_paper_values() -> None:
    try:
        from paper_reference import CATCH_TABLE_II, catch_mean_f1
        import our_offline_results as OURS
    except Exception as e:
        rec(FAIL, "reference modules import", str(e))
        return
    rec(OK if len(CATCH_TABLE_II) == 15 else FAIL,
        "CaTch table has all 15 attacks", str(len(CATCH_TABLE_II)))
    shared = [c for c in OURS.COMMON_CLASSES
              if c != "Benign" and c in CATCH_TABLE_II]
    better = sum(1 for c in shared
                 if OURS.V1_PER_CLASS[c][2] > catch_mean_f1(c))
    # 14 of 15, computed live. H.86: the anchor documents said "12 of 14" for
    # some time and no combination of V0/V1 with Sybil in or out reproduces it,
    # so this asserts the COMPUTED value rather than a remembered one — which is
    # how the stale claim was found in the first place.
    # H.86: the FINDINGS 2.4 TABLE must agree with the code it summarises. The
    # long-quoted "12 of 14 / 0.771" was self-consistent with a table that had
    # gone stale against our_offline_results.py, so checking only the headline
    # would have missed it — and patching only the headline made the table
    # internally inconsistent, which was worse. Re-derive, do not re-read.
    fi = (ROOT / "FINDINGS.md").read_text(encoding="utf-8")
    bad_rows = []
    for c in shared:
        f1 = OURS.V1_PER_CLASS[c][2]
        m = re.search(r"\| `" + re.escape(c) + r"` \| [\d.]+ \| ([\d.]+) \|", fi)
        if m and abs(float(m.group(1)) - round(f1, 3)) > 5e-4:
            bad_rows.append(f"{c}: doc {m.group(1)} vs code {f1:.3f}")
    rec(OK if not bad_rows else FAIL,
        "FINDINGS 2.4 per-class table matches our_offline_results.py",
        "; ".join(bad_rows[:4]) + (" ..." if len(bad_rows) > 4 else ""))

    rec(OK if better == 14 and len(shared) == 15 else FAIL,
        f"better than CaTch on {better} of {len(shared)} shared attacks",
        "" if better == 14 else "the headline claim is 14 of 15 — a change here "
                                "moves the paper's lead result")


# ─────────────────────────────────────────────────────────────────────────────
# 4. The traps this project has actually hit
# ─────────────────────────────────────────────────────────────────────────────
def check_known_traps() -> None:
    compose = (ROOT / "docker-compose.yml")
    if not compose.exists():
        rec(FAIL, "docker-compose.yml exists")
        return
    text = compose.read_text(encoding="utf-8")

    # H.69/H.75.6: declaring OMP_NUM_THREADS makes cpu_budget.sh no-op, which
    # reverts the thread cap and costs a 2,300x regression. The one inverted
    # assertion in the suite, repeated here because it is that expensive.
    rec(OK if not re.search(r"^\s*OMP_NUM_THREADS\s*:", text, re.M) else FAIL,
        "OMP_NUM_THREADS is ABSENT from compose",
        "declaring it reverts the H.69 thread cap")

    # H.75.10: a passthrough with an empty default SETS the variable to "", and
    # os.environ.get(NAME, default) then returns "" rather than the default.
    empties = re.findall(r"^\s*([A-Z_0-9]+):\s*\"\$\{[A-Z_0-9]+:-\}\"", text, re.M)
    bad = []
    for name in empties:
        for src in (ROOT / "vehicle", ROOT / "attacker", ROOT / "fl_server",
                    ROOT / "common"):
            for f in src.glob("*.py"):
                s = f.read_text(encoding="utf-8")
                if re.search(r'os\.environ\.get\(\s*["\']' + name + r'["\']\s*,', s):
                    bad.append(f"{name} in {f.name}")
    rec(OK if not bad else FAIL,
        "empty-default settings are read with the `or`-form",
        "; ".join(bad) + "  (H.75.10: killed every vehicle while the whole "
                         "suite passed)" if bad else "")

    # The dataset default must never be Train.
    rec(OK if "REPLAY_SPLIT:-Test" in text else FAIL,
        "REPLAY_SPLIT defaults to Test",
        "Train would demo detection on memorised data")


SMOKE = """\
# A live confirmation, ~10 minutes. Run from project/ on the fleet machine:
bash run.sh smoke --vehicles 8 --attackers 2 --duration 600

# run.sh builds, waits for the fleet to be genuinely up before starting the
# clock, and calls stop.sh at 600s to capture, analyse and tear down. The old
# hand-rolled form counted 41-80s of container boot as run time and left the
# capture to the operator.
#
# Read the result:
cat benchmark/results/collected/smoke/ANALYSIS.txt

# Expect, from FINDINGS 20.1 (10v 0.25p): ~7,500 verdicts, 0-few false
# positives, precision >= 0.999, ZERO replay discards, Krum validity ~94%.
# Any of those far off means this checkout does not reproduce §20."""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="treat WARN as failure")
    ap.add_argument("--print-smoke", action="store_true",
                    help="print the live confirmation commands and exit")
    a = ap.parse_args()

    if a.print_smoke:
        print(SMOKE)
        return 0

    print("=" * 78)
    print("preflight_reproduce.py — is this checkout comparable to the record?")
    print("=" * 78)

    for fn in (check_config_matches_measured, check_env_file_agrees,
               check_artifacts, check_recorded_results, check_paper_values,
               check_known_traps):
        print(f"\n-- {fn.__name__.replace('check_', '').replace('_', ' ')}")
        fn()
        while _PRINTED[0] < len(RESULTS):
            st, name, detail = RESULTS[_PRINTED[0]]
            tag = {OK: "  ok  ", WARN: " WARN ", FAIL: " FAIL "}[st]
            print(f"[{tag}] {name}" + (f"\n           {detail}" if detail else ""))
            _PRINTED[0] += 1

    n_fail = sum(1 for s, _, _ in RESULTS if s == FAIL)
    n_warn = sum(1 for s, _, _ in RESULTS if s == WARN)
    print("\n" + "=" * 78)
    print(f"  {len(RESULTS) - n_fail - n_warn} ok, {n_warn} warn, {n_fail} fail")
    if n_fail or (a.strict and n_warn):
        print("  THIS CHECKOUT MAY NOT REPRODUCE THE RECORDED RESULTS.")
        print("  Fix the above before quoting any number from FINDINGS 20-23.")
    else:
        print("  Static configuration agrees with the recorded results.")
        print("  This does NOT prove the numbers reproduce — for that, run:")
        print("    python3 preflight_reproduce.py --print-smoke")
    print("=" * 78)
    return 1 if (n_fail or (a.strict and n_warn)) else 0


_PRINTED = [0]

if __name__ == "__main__":
    sys.exit(main())
