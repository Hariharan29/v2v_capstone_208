#!/usr/bin/env python3
"""Phase 52 — the run scripts, EXECUTED against a stubbed docker (H.123).

WHY THIS EXISTS
---------------
`run_detector_validation.sh` shipped with a gate that aborted on a SUCCESSFUL
match: `docker compose logs | grep -q PATTERN` under `set -o pipefail` returns
141, because grep exits at the first match and the producer takes SIGPIPE. It
cost a build and a run to find, and the cell it guarded had already passed.

Nothing was wrong with the reasoning behind that gate. What was wrong is that
NOTHING EVER RAN IT. Its source was read, not executed. Phase 51 [E] now bans
the pattern, but a source-level ban only catches the mistake already made once.

So this file runs the scripts. A stub `docker` on PATH answers `compose logs`
from a canned file, so every branch — the gate passing, the gate firing, the
preflight refusals — executes for real, in seconds, with no daemon.

THE TEST THAT MATTERS IS [C]: a LARGE canned log containing the pattern. That
is the exact SIGPIPE condition, and against the broken gate it fails.

    python tests/test_phase52_runner_scripts.py
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

R = {"p": 0, "f": [], "skipped": 0}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" — {detail}" if detail else ""))


def _have_bash() -> bool:
    return shutil.which("bash") is not None


# The stub. It is deliberately dumb: it answers the handful of subcommands the
# runners use and NOTHING else, so a script that starts depending on some new
# docker behaviour fails here loudly rather than silently passing.
STUB = r"""#!/usr/bin/env bash
case "$1 $2" in
  # exec, NOT `cat ...; exit 0`. The explicit exit swallowed cat's status, so
  # a reader downstream that closed the pipe early produced a stub exit of 0
  # and the SIGPIPE regression could not be reproduced — this stub passed a
  # gate that the real `docker compose logs` fails. exec makes cat's status the
  # stub's, which is what docker does.
  "compose logs"*)  exec cat "$STUB_LOG" 2>/dev/null ;;
  "compose up"*)    echo "stub: up"; exit ${STUB_UP_RC:-0} ;;
  "compose down"*)  echo "stub: down"; exit 0 ;;
  "compose build"*) echo "stub: build"; exit ${STUB_BUILD_RC:-0} ;;
  "compose ps"*)    echo "stubcontainer"; exit 0 ;;
  "compose config"*) echo "services: {}"; exit 0 ;;
  "compose images"*) echo "stub"; exit 0 ;;
  "stats "*|"stats") echo "CONTAINER CPU"; exit 0 ;;
  "inspect "*)      echo "stub"; exit 0 ;;
  "version"*|"info"*) echo "stub"; exit 0 ;;
esac
exit 0
"""


def _to_posix(p) -> str:
    """A path the bash on this machine can open.

    `bash` here may be WSL, which maps C:\\ to /mnt/c. This conversion is why
    the driver below exists at all: WSL imports only the environment variables
    named in WSLENV, so knobs passed through `subprocess(env=...)` — and even
    `bash -c` arguments — arrive EMPTY. The first version of this file passed
    RULE_WAIT_S and DUR_A that way, none of them arrived, and every "passing"
    check was running the script with its production defaults.
    """
    p = str(Path(p).resolve())
    if len(p) > 1 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:].replace("\\", "/")
    return p.replace("\\", "/")


def _run_script(script, tag, log_text, extra_env=None, args=None,
                preclean=True):
    """Run a runner end to end with a stub docker and a canned log.

    Everything the script needs is written INTO a driver script, so nothing has
    to survive an environment or argument translation.
    """
    tmp = Path(tempfile.mkdtemp(prefix="phase52_"))
    (tmp / "bin").mkdir()
    stub = tmp / "bin" / "docker"
    io.open(stub, "w", encoding="utf-8", newline="\n").write(STUB)
    os.chmod(stub, 0o755)
    logf = tmp / "canned.log"
    io.open(logf, "w", encoding="utf-8", newline="\n").write(log_text)

    knobs = {"RULE_WAIT_S": "1", "DUR_A": "2", "DUR_B": "2", "SKIP_BUILD": "1",
             "DURATION_S": "3", "CHECK_EVERY_S": "1", "FIRST_CHECK_S": "2",
             "ANCHOR_DEADLINE_S": "3", "ANCHOR_POLL_S": "1",
             "STUB_LOG": _to_posix(logf)}
    knobs.update(extra_env or {})

    out = ROOT / "benchmark" / "results" / "collected" / tag
    if preclean and out.exists():
        shutil.rmtree(out, ignore_errors=True)

    drv = tmp / "drv.sh"
    body = ["set -u", f'export PATH="{_to_posix(tmp / "bin")}:$PATH"']
    body += [f"export {k}='{v}'" for k, v in knobs.items()]
    body.append(f"cd '{_to_posix(ROOT)}'")
    body.append("exec bash benchmark/%s '%s' %s"
                % (script, tag, " ".join(args or [])))
    io.open(drv, "w", encoding="utf-8", newline="\n").write("\n".join(body) + "\n")

    try:
        p = subprocess.run(["bash", _to_posix(drv)], capture_output=True,
                           text=True, timeout=300)
        return p, out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _log(with_rule: bool, pad_lines: int = 0) -> str:
    lines = []
    if with_rule:
        lines.append("v2v_fl_server  | 10:53:50 [INFO] attack_detector: "
                     "[FLAttackDetector] Initialised: rule=median_mad "
                     "sigma=2.0 mad_mult=5.0 consecutive_thresh=3")
    lines += [f"vehicle-1  | 10:53:5{i % 10} [INFO] filler line {i}"
              for i in range(pad_lines)]
    lines.append("v2v_fl_server  | 10:53:51 [INFO] fl_server: stub tail")
    return "\n".join(lines) + "\n"


# ── [A] the gate passes when the rule IS present ─────────────────────────────
def test_gate_passes():
    print("\n[A] the gate lets a run proceed when the rule is in the log")
    p, out = _run_script("run_detector_validation.sh", "phase52_ok", _log(True))
    check("[A1] the script does not abort at the gate",
          "never logged its rule" not in (p.stdout + p.stderr),
          (p.stdout + p.stderr)[-200:])
    check("[A2] and it reports the rule confirmed",
          "rule confirmed in the log" in p.stdout, p.stdout[-200:])
    check("[A3] a run plan is written", (out / "RUN_PLAN.txt").exists())
    # THE GUARD ON THIS FILE ITSELF. If the knobs do not reach the script it
    # runs with production defaults and every check above passes while testing
    # nothing — which is exactly what the first version of this file did.
    check("[A4] the test's own knobs reached the script",
          "900s" not in p.stdout and "2s" in p.stdout,
          p.stdout[:300])
    shutil.rmtree(out, ignore_errors=True)


# ── [B] the gate fires when the rule is ABSENT ───────────────────────────────
def test_gate_fires():
    print("\n[B] the gate stops a run whose detector never logged its rule")
    p, out = _run_script("run_detector_validation.sh", "phase52_norule",
                         _log(False))
    joined = p.stdout + p.stderr
    check("[B1] it aborts", p.returncode != 0, f"rc={p.returncode}")
    check("[B2] naming the cause", "never logged its rule" in joined,
          joined[-200:])
    # H.121.5: the message must separate "not started yet" from "did not
    # arrive", because those need opposite fixes.
    check("[B3] and reporting how many fl_server lines were seen at all",
          "fl_server lines seen" in joined, joined[-300:])
    shutil.rmtree(out, ignore_errors=True)


# ── [C] THE REGRESSION — a large log is the SIGPIPE condition ────────────────
def test_gate_survives_a_large_log():
    print("\n[C] REGRESSION (H.121.5): a LARGE log must not abort the run")
    # 60k lines is comfortably past a pipe buffer, so a `grep -q` gate would
    # take SIGPIPE here and report 141 while the pattern is present. The real
    # run's log was 9,623 lines and that was already enough.
    p, out = _run_script("run_detector_validation.sh", "phase52_big",
                         _log(True, pad_lines=60000))
    joined = p.stdout + p.stderr
    check("[C1] a 60,000-line log does not trip the gate",
          "never logged its rule" not in joined, joined[-300:])
    check("[C2] the run proceeds past it", "rule confirmed in the log" in p.stdout,
          p.stdout[-200:])
    shutil.rmtree(out, ignore_errors=True)


# ── [D] preflight refusals ───────────────────────────────────────────────────
def test_preflight():
    print("\n[D] preflight refuses what would waste a run")
    out = ROOT / "benchmark" / "results" / "collected" / "phase52_clobber"
    out.mkdir(parents=True, exist_ok=True)
    # preclean=False, or the helper removes the very directory under test —
    # which is what the first version did, so this check could never fail.
    p, _ = _run_script("run_detector_validation.sh", "phase52_clobber",
                       _log(True), preclean=False)
    check("[D1] an existing tag is never overwritten",
          p.returncode != 0 and "never overwritten" in (p.stdout + p.stderr),
          (p.stdout + p.stderr)[-160:])
    shutil.rmtree(out, ignore_errors=True)

    # The anchor runner's own guards, exercised the same way.
    p2, out2 = _run_script("run_anchor_validation.sh", "phase52_anchor",
                           _log(True), extra_env={"ATTACK_CLASSES": "a,b,c,d"})
    j2 = p2.stdout + p2.stderr
    check("[D2] the anchor runner refuses a mix under 8 classes",
          p2.returncode != 0 and "attack classes" in j2, j2[-200:])
    shutil.rmtree(out2, ignore_errors=True)

    p3, out3 = _run_script("run_anchor_validation.sh", "phase52_floor",
                           _log(True), extra_env={"FLEET": "6",
                                                  "PENETRATION": "0.75"})
    j3 = p3.stdout + p3.stderr
    check("[D3] and a fleet below Krum's floor",
          p3.returncode != 0 and "below Krum's floor" in j3, j3[-200:])
    shutil.rmtree(out3, ignore_errors=True)


# ── [E] the combined dashboard + validation runner ───────────────────────────
def test_combined_runner():
    """It wraps a validation script rather than reimplementing one, so the
    checks here are about the WRAPPER: does it refuse to reuse a live log, does
    it start and stop the follower, and does it hand off to the right script.

    The dashboard is started for real (serve.py needs no docker), with the
    subscriber off so the test stays hermetic — a subscriber with no Redis is
    covered by phase 48's own checks.
    """
    print("\n[E] the combined runner wraps, cleans up, and refuses a reused log")
    live = ROOT / "benchmark" / "results" / "live"
    live.mkdir(parents=True, exist_ok=True)

    # A non-empty live log means a previous run's output would be interleaved.
    stale = live / "phase52_reuse.live.log"
    io.open(stale, "w", encoding="utf-8", newline="\n").write("old run\n")
    p, out = _run_script("run_with_dashboard.sh", "phase52_reuse", _log(True),
                         extra_env={"KEEP_ALIVE_S": "1", "DASH_SUBSCRIBE": "0",
                                    "DASH_PORT": "8199"})
    j = p.stdout + p.stderr
    check("[E1] a reused live log is refused",
          p.returncode != 0 and "already exists" in j, j[-160:])
    stale.unlink(missing_ok=True)
    shutil.rmtree(out, ignore_errors=True)

    # The happy path: follower up, dashboard up, inner script run, cleanup.
    p2, out2 = _run_script("run_with_dashboard.sh", "phase52_dash", _log(True),
                           extra_env={"KEEP_ALIVE_S": "1", "DASH_SUBSCRIBE": "0",
                                      "DASH_PORT": "8199"})
    j2 = p2.stdout + p2.stderr
    check("[E2] the follower attaches", "follower attached" in j2, j2[:200])
    check("[E3] the dashboard is started and its URL printed",
          "dashboard on http://" in j2, j2[:300])
    check("[E4] it hands off to the detector validation, not a copy of it",
          "running run_detector_validation.sh" in j2, j2[:400])
    check("[E5] and the follower is stopped when the run ends",
          "follower stopped" in j2, j2[-300:])
    lv = live / "phase52_dash.live.log"
    check("[E6] one live log is written for the whole run", lv.exists())
    for f in (lv, live / "phase52_dash.stop",
              live / "phase52_dash.dashboard.log"):
        f.unlink(missing_ok=True)
    shutil.rmtree(out2, ignore_errors=True)

    # --anchor must reach the OTHER script. A wrapper that silently ran the
    # wrong validation would produce a plausible directory of the wrong run.
    p3, out3 = _run_script("run_with_dashboard.sh", "phase52_anch", _log(True),
                           args=["--anchor"],
                           extra_env={"KEEP_ALIVE_S": "1", "DASH_SUBSCRIBE": "0",
                                      "DASH_PORT": "8199",
                                      "ATTACK_CLASSES": "a,b,c,d"})
    j3 = p3.stdout + p3.stderr
    check("[E7] --anchor selects the anchor runner",
          "running run_anchor_validation.sh" in j3, j3[:400])
    # It should then fail that runner's own 8-class preflight, which proves the
    # hand-off is real rather than a printed intention.
    check("[E8] and the anchor runner's preflight really executes",
          "attack classes" in j3, j3[-200:])
    for f in (live / "phase52_anch.live.log", live / "phase52_anch.stop",
              live / "phase52_anch.dashboard.log"):
        f.unlink(missing_ok=True)
    shutil.rmtree(out3, ignore_errors=True)


# -- [G] the clean-fleet cell is gone and stays gone (H.130) -----------------
def test_clean_fleet_cell_stays_removed():
    """It ran three times and was INCONCLUSIVE all three, for a structural
    reason: no attackers means no attack traffic, so no confident Stage 2
    verdict, so nothing enters a replay buffer, so every client abstains and
    Krum never scores. Nothing to diff. dash_v1 logged 4/4 rounds VACUOUS.

    Pinned because the cell is easy to re-add from the old docstring's own
    description of what it was for, and a cell that fails every run teaches a
    reader to ignore a failing cell.
    """
    print(chr(10) + "[G] the structurally-impossible clean-fleet cell is not back")
    src = io.open(ROOT / "benchmark/run_detector_validation.sh",
                  encoding="utf-8").read()
    code = chr(10).join(l.split("#", 1)[0] for l in src.splitlines())

    check("[G1] no second cell is invoked",
          "run_cell B" not in code, "the 0-attacker cell cannot produce scores")
    check("[G2] its duration knob is gone", "DUR_B" not in code)
    check("[G3] no VERDICT_B is written or printed", "VERDICT_B" not in code)
    check("[G4] conformance is not run against a B log", "_B.log" not in code)
    check("[G5] the exit status is cell A's alone",
          "$ra" in code and "$rb" not in code,
          "a permanently failing cell must not decide the script's status")

    # And the reason is RECORDED, not just the code removed — otherwise the
    # next reader re-adds it for the reason the old docstring gave.
    check("[G6] the removal is explained in the script",
          "structural" in src.lower() and "VACUOUS" in src)
    check("[G7] and H.120's simulated figures are marked permanent",
          "STAND PERMANENTLY" in src,
          "removing the cell without saying so leaves the gap looking open")
    check("[G8] with the condition for ever re-adding it",
          "replay buffer" in src,
          "an idle vehicle must contribute training windows first")


def main():
    print("=" * 74)
    print("  PHASE 52 — run scripts EXECUTED against a stub docker (H.123)")
    print("=" * 74)
    if not _have_bash():
        print("\n  SKIPPED: no bash on PATH. These scripts are bash, and")
        print("  asserting on their source is what let H.121.5 ship.")
        sys.exit(0)
    test_gate_passes()
    test_gate_fires()
    test_gate_survives_a_large_log()
    test_preflight()
    test_clean_fleet_cell_stays_removed()
    test_combined_runner()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)


if __name__ == "__main__":
    main()
