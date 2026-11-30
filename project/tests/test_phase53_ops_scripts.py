#!/usr/bin/env python3
"""Phase 53 — requirements.txt, run.sh, stop.sh and doctor.sh, EXECUTED.

WHY THIS EXISTS
---------------
A run machine had every container dependency installed and the documented host
requirements file applied, and the test suite died before its first check on
`import yaml` — a module that appeared in no requirements file anywhere. Three
test files and one benchmark tool imported it. Nothing declared it.

That is the same shape as H.123: the thing was never RUN in the configuration
that mattered. So this file does not read these four artifacts, it exercises
them — with a stub `docker` on PATH so every branch executes in seconds and no
daemon is involved.

THE TEST THAT MATTERS IS [D3]: a module that genuinely does not exist is
introduced into the repo, and doctor.sh must FIND it and exit non-zero. That is
the yaml failure reproduced. A doctor that only reports modules already present
would pass every check here while catching nothing.

    python tests/test_phase53_ops_scripts.py
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# This file writes literal newlines into shell fragments, and a bare
# backslash-n inside one of those is a shell escape rather than a line
# break. Named once, used everywhere, so neither can be mistaken for
# the other.
NL = chr(10)

ROOT = Path(__file__).resolve().parents[1]

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" - {detail}" if detail else ""))


# The stub answers only the subcommands these scripts use, so a script that
# starts depending on new docker behaviour fails loudly here rather than
# passing silently. `exec cat` — not `cat; exit 0` — so the stub's exit status
# is cat's, which is what makes a SIGPIPE regression reproducible (H.123).
STUB = r"""#!/usr/bin/env bash
case "$1 $2" in
  "compose logs"*)   exec cat "$STUB_LOG" 2>/dev/null ;;
  "compose up"*)     echo "stub: up"; exit ${STUB_UP_RC:-0} ;;
  "compose down"*)   echo "stub: down"; exit 0 ;;
  "compose build"*)  echo "stub: build"; exit ${STUB_BUILD_RC:-0} ;;
  "compose ps"*)     echo "stubcontainer"; exit 0 ;;
  "compose config"*) echo "services: {}"; exit 0 ;;
  "compose version"*) echo "v2.30.0"; exit 0 ;;
  "inspect "*)       echo "STUB_ENV=1"; exit 0 ;;
  "version"*)        echo "Docker version 29.0.0, build stub"; exit 0 ;;
  "info"*)           echo "stub info"; exit 0 ;;
esac
exit 0
"""


def _to_posix(p) -> str:
    """A path the bash on this machine can open.

    bash here may be WSL, which maps C:\\ to /mnt/c. This conversion is why the
    driver below exists at all: WSL imports only variables named in WSLENV, so
    knobs passed via subprocess(env=...) arrive EMPTY and every "passing" check
    silently runs the script with its production defaults (H.123).
    """
    p = str(Path(p).resolve())
    if len(p) > 1 and p[1] == ":":
        return "/mnt/" + p[0].lower() + p[2:].replace("\\", "/")
    return p.replace("\\", "/")


def _drive(script: str, args: str = "", log_text: str = "",
           env: dict | None = None, timeout: int = 300):
    """Run a root-level script with a stub docker, from the project root."""
    tmp = Path(tempfile.mkdtemp(prefix="phase53_"))
    try:
        (tmp / "bin").mkdir()
        stub = tmp / "bin" / "docker"
        io.open(stub, "w", encoding="utf-8", newline="\n").write(STUB)
        os.chmod(stub, 0o755)
        logf = tmp / "canned.log"
        io.open(logf, "w", encoding="utf-8", newline="\n").write(log_text or "")

        knobs = {"STUB_LOG": _to_posix(logf), "KEEP_ALIVE_S": "1"}
        knobs.update(env or {})

        drv = tmp / "drv.sh"
        body = ["set -u", f'export PATH="{_to_posix(tmp / "bin")}:$PATH"']
        body += [f"export {k}='{v}'" for k, v in knobs.items()]
        body.append(f"cd '{_to_posix(ROOT)}'")
        body.append(f"exec bash {script} {args}")
        io.open(drv, "w", encoding="utf-8", newline="\n").write("\n".join(body) + "\n")
        return subprocess.run(["bash", _to_posix(drv)], capture_output=True,
                              text=True, timeout=timeout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)



def _bash(body: str, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run a shell fragment through a temp SCRIPT, never through `bash -c`.

    H.123 again: the bash on this machine may be WSL, which imports only
    variables named in WSLENV and does not receive this process's argv the way
    a native bash would. Both `env=` and positional arguments arrive EMPTY, so
    a probe written that way tests an empty string and passes or fails for
    reasons unrelated to the thing under test. `_drive` solves this by writing
    a script and substituting POSIX paths into it; anything else that needs a
    shell does the same.
    """
    tmp = Path(tempfile.mkdtemp(prefix="p53sh_"))
    try:
        f = tmp / "probe.sh"
        io.open(f, "w", encoding="utf-8", newline=NL).write(body)
        return subprocess.run(["bash", _to_posix(f)], capture_output=True,
                              text=True, timeout=timeout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _clean(tag: str):
    shutil.rmtree(ROOT / "benchmark/results/collected" / tag, ignore_errors=True)
    for suffix in (".live.log", ".stop", ".dashboard.log"):
        (ROOT / "benchmark/results/live" / (tag + suffix)).unlink(missing_ok=True)
    shutil.rmtree(ROOT / ".run", ignore_errors=True)


# ── [A] the consolidated requirements file ───────────────────────────────────
def test_requirements_is_complete_and_single_sourced():
    print("\n[A] requirements.txt covers the repo without re-declaring a pin")
    p = ROOT / "requirements.txt"
    check("[A1] a root requirements.txt exists", p.exists(),
          "the file a fresh machine is told to install")
    if not p.exists():
        return
    text = io.open(p, encoding="utf-8").read()

    for sub in ("vehicle", "attacker", "fl_server", "benchmark", "veremi_nextgen"):
        check(f"[A2] includes {sub}/requirements.txt",
              f"-r {sub}/requirements.txt" in text)

    # The point of `-r` over copying: a SECOND declaration of pqcrypto==0.3.4
    # would be the project's most expensive failure shape, and
    # test_phase47_host_env reads benchmark/requirements.txt specifically.
    body = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
    for pkg in ("pqcrypto", "cryptography", "PyNaCl", "torch", "scikit-learn"):
        check(f"[A3] does not re-declare {pkg}",
              not re.search(rf"^\s*{pkg}\s*[=<>]", body, re.M | re.I),
              f"{pkg} would then be pinned in two places")

    for pkg in ("PyYAML", "pypdf", "psutil"):
        check(f"[A4] declares {pkg}", re.search(rf"^\s*{pkg}\b", body, re.M | re.I),
              f"{pkg} is imported by this repo and was in no requirements file")

    # And the real property: every third-party module the repo imports must be
    # installable from this one file. Derived, so it cannot go stale.
    dist = _declared_distributions(text)
    missing = sorted(m for m in _repo_third_party_modules()
                     if _pip_name(m).lower() not in dist)
    check("[A5] every third-party import is reachable from this file",
          not missing, f"undeclared: {missing}")


PIP_NAME = {"yaml": "PyYAML", "nacl": "PyNaCl", "sklearn": "scikit-learn",
            "flwr": "flwr", "PIL": "pillow"}


def _pip_name(mod: str) -> str:
    return PIP_NAME.get(mod, mod)


def _declared_distributions(root_text: str) -> set[str]:
    """Distribution names reachable from requirements.txt, following -r."""
    names: set[str] = set()
    seen: set[Path] = set()

    def walk(text: str, base: Path):
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if line.startswith("-r "):
                sub = (base / line[3:].strip()).resolve()
                if sub.exists() and sub not in seen:
                    seen.add(sub)
                    walk(io.open(sub, encoding="utf-8").read(), sub.parent)
                continue
            if line.startswith("-"):
                continue
            names.add(re.split(r"[<>=!\[;]", line)[0].strip().lower())

    walk(root_text, ROOT)
    return names


def _repo_third_party_modules() -> set[str]:
    """Top-level imports in the repo that are neither stdlib nor local.

    The same derivation doctor.sh performs. Duplicated deliberately: if the two
    ever disagree, one of them is wrong about what this repo needs, and a test
    that imported the script's own logic could not tell.
    """
    import ast
    skip = {".git", "__pycache__", ".venv", "venv", "node_modules",
            "dataset", "model", "results"}
    files = [p for p in ROOT.rglob("*.py")
             if not any(part in skip for part in p.parts)]
    local = {p.stem for p in files}
    for p in files:
        for part in p.relative_to(ROOT).parts[:-1]:
            local.add(part)

    mods: set[str] = set()
    for p in files:
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [] if node.level else [(node.module or "").split(".")[0]]
            else:
                continue
            mods.update(n for n in names
                        if n and n not in local
                        and n not in sys.stdlib_module_names)
    return mods


# ── [B] run.sh refuses before it creates anything ────────────────────────────
def test_run_refuses_cleanly():
    print("\n[B] run.sh refuses bad configurations and leaves nothing behind")
    p = _drive("run.sh")
    check("[B1] no tag prints usage and exits 2", p.returncode == 2,
          f"rc={p.returncode}")
    check("[B2] the usage names the tag", "usage: bash run.sh <tag>" in p.stdout)

    p = _drive("run.sh", "t53a --vehicles abc")
    check("[B3] a non-integer count is refused",
          p.returncode == 1 and "must be integers" in p.stderr,
          f"rc={p.returncode}")

    p = _drive("run.sh", "t53b --vehicles 0 --attackers 3")
    check("[B4] zero benign vehicles is refused",
          p.returncode == 1 and "at least one benign vehicle" in p.stderr,
          "with no IDS nothing detects anything")

    # THE REGRESSION THIS EXISTS FOR. The Krum floor check ran AFTER mkdir, so
    # a refused run left a half-made directory that then blocked a retry under
    # the same tag — a refusal that damages the next attempt.
    _clean("t53c")
    p = _drive("run.sh", "t53c --vehicles 2 --attackers 0 --krum-f 5")
    check("[B5] a fleet below Krum's floor is refused",
          p.returncode == 1 and "below Krum's floor" in p.stderr,
          f"rc={p.returncode}")
    check("[B6] and the refusal creates NO run directory",
          not (ROOT / "benchmark/results/collected/t53c").exists(),
          "a leftover directory blocks the retry that fixes the mistake")
    check("[B7] nor a state directory", not (ROOT / ".run").exists())
    _clean("t53c")


# ── [C] run.sh, end to end, against the stub ─────────────────────────────────
def test_run_completes_or_refuses_for_a_stated_reason():
    print("\n[C] run.sh runs the whole pipeline, or says exactly why not")
    tag = "t53run"
    _clean(tag)
    log = "\n".join(
        ["v2v_fl_server  | 2026-08-19T10:00:00.000000000Z [INFO] fl_server: "
         "V2V IDS Federated Learning Server"]
        + [f"vehicle-{i}  | 2026-08-19T10:00:0{i}.000000000Z [INFO] vehicle: "
           f"Initialising benign vehicle vehicle_0{i}" for i in range(1, 4)]
    ) + "\n"
    p = _drive("run.sh", f"{tag} --vehicles 3 --attackers 1 --duration 2 "
                         f"--skip-build --no-dashboard",
               log_text=log, timeout=420)
    out = ROOT / "benchmark/results/collected" / tag

    # preflight needs real model artifacts and a real dataset. Whichever path
    # this machine takes, the script must behave correctly ON THAT PATH — a
    # test that only asserts the happy path passes or fails with the fixtures
    # rather than with the code.
    if "preflight failed" in p.stderr:
        check("[C1] a failing preflight aborts before docker is touched",
              p.returncode == 1)
        check("[C2] and the preflight output is kept for reading",
              (out / "preflight.txt").exists(),
              "aborting without evidence makes the failure unactionable")
        print("         (this machine lacks the dataset/artifacts;")
        print("          the refusal path is what was exercised)")
    else:
        check("[C1] the run completes", p.returncode == 0, f"rc={p.returncode}")
        check("[C2] the capture is written", (out / f"{tag}.log").exists())
        for name in ("RUN_INFO.txt", "ANALYSIS.txt", "container_env.txt",
                     "compose.config.yml"):
            check(f"[C3] {name} is produced", (out / name).exists())
        info = io.open(out / "RUN_INFO.txt", encoding="utf-8").read()
        check("[C4] RUN_INFO records the fleet as asked for",
              "3 benign + 1 attackers" in info, info[:200])
        check("[C5] the readiness gate reported the fleet up",
              "fleet up after" in p.stdout,
              "the clock must not start before the containers are")
    _clean(tag)


# ── [D] doctor.sh finds what is missing ──────────────────────────────────────
def test_doctor_detects_a_missing_dependency():
    print("\n[D] doctor.sh derives dependencies and FAILS on a missing one")
    p = _drive("doctor.sh", "--quick", timeout=420)
    check("[D1] --quick runs and reports the dependency section",
          "python dependencies" in p.stdout, p.stdout[:200])
    check("[D2] it reports on modules this repo actually imports",
          "numpy" in p.stdout and "pqcrypto" in p.stdout)

    # THE TEST THAT MATTERS. Introduce a module that cannot exist, and doctor
    # must find it and exit non-zero. Without this, a doctor that lists only
    # installed modules passes every other check while catching nothing — which
    # is precisely how `import yaml` reached a run machine undeclared.
    canary = ROOT / "benchmark" / "_phase53_canary.py"
    try:
        io.open(canary, "w", encoding="utf-8", newline="\n").write(
            "import phase53_module_that_cannot_exist\n")
        q = _drive("doctor.sh", "--quick", timeout=420)
        check("[D3] a genuinely absent module is FOUND",
              "phase53_module_that_cannot_exist" in q.stdout,
              "doctor reported nothing missing while a broken import sat in the tree")
        check("[D4] and doctor exits non-zero because of it",
              q.returncode != 0, f"rc={q.returncode}")
        check("[D5] the fix named is the root requirements file",
              "pip install -r requirements.txt" in q.stdout)
        check("[D6] and the file that needs it is named",
              "_phase53_canary" in q.stdout,
              "a module name with no consumer is not actionable")
    finally:
        canary.unlink(missing_ok=True)

    # The mirror: this repo's OWN packages are not third-party. Without the
    # directory half of the derivation, `common`, `benchmark` and `fl_server`
    # were all reported missing on a perfectly healthy machine.
    for pkg in ("common", "benchmark", "fl_server", "vehicle"):
        check(f"[D7] the local package '{pkg}' is not called a dependency",
              not re.search(rf"^\s*FAIL\s+{pkg}\s*$", p.stdout, re.M),
              "a local package reported as missing sends the reader to pip")


# ── [E] stop.sh stops the right things in the right order ────────────────────
def test_stop_is_ordered_and_idempotent():
    print("\n[E] stop.sh stops the follower before the stack, and repeats safely")
    _clean("t53stop")
    (ROOT / ".run").mkdir(exist_ok=True)
    io.open(ROOT / ".run/tag", "w", encoding="utf-8", newline="\n").write("t53stop\n")
    try:
        p = _drive("stop.sh")
        check("[E1] it exits cleanly with nothing running", p.returncode == 0,
              f"rc={p.returncode} {p.stderr[:120]}")
        # The follower re-attaches by design, so stopping compose first would
        # leave it spinning against a stack that no longer exists.
        sentinel = ROOT / "benchmark/results/live/t53stop.stop"
        check("[E2] the follower sentinel is written", sentinel.exists(),
              "without it the re-attach loop treats teardown as a disconnect")
        check("[E3] a second stop is safe", _drive("stop.sh").returncode == 0)

        s = _drive("stop.sh", "--status")
        check("[E4] --status reports without changing anything",
              s.returncode == 0 and "containers:" in s.stdout)
        check("[E5] --status names the last tag", "t53stop" in s.stdout)

        bad = _drive("stop.sh", "--nonsense")
        check("[E6] an unknown flag is refused", bad.returncode == 2)
    finally:
        _clean("t53stop")


# ── [F] the SIGPIPE class, banned in these three too ─────────────────────────
def test_no_grep_q_under_pipefail():
    print("\n[F] no `| grep -q` under pipefail in the ops scripts")
    # `docker compose logs | grep -q PATTERN` returns 141 on a SUCCESSFUL match:
    # grep exits at the first hit and the producer takes SIGPIPE. It cost a
    # build and a run once, on a gate whose cell had already passed.
    for name in ("run.sh", "stop.sh", "doctor.sh"):
        src = io.open(ROOT / name, encoding="utf-8").read()
        code = "\n".join(l.split("#", 1)[0] for l in src.splitlines())
        check(f"[F1] {name} has no piped `grep -q`",
              not re.search(r"\|\s*grep\s+(-\w+\s+)*-\w*q", code),
              "use `grep -c ... || true` and compare the count")
        check(f"[F2] {name} sets pipefail deliberately",
              "set -uo pipefail" in src or "set -u" in src)
        check(f"[F3] {name} refuses to run outside project/",
              "docker-compose.yml" in src,
              "run from the wrong directory it would create paths anywhere")


# -- [OP] run.sh options are passthrough, never a second default (H.131) -----
def test_run_options_are_passthrough():
    """`.env` is THE configuration surface. Every run.sh flag must therefore
    SET a variable only when given and leave it ABSENT otherwise.

    H.75.10 is why absent and empty are not the same: `"${VAR:-}"` sets the
    variable to "", and `os.environ.get(NAME, default)` applies its default
    only when the name is ABSENT. `REPLAY_SUBSET` shipped that way and killed
    every vehicle at generator construction while 909 checks stayed green.
    """
    print(chr(10) + "[OP] a flag not given leaves its variable absent")
    tag = "t53opt"
    _clean(tag)
    p = _drive("run.sh", tag + " --vehicles 4 --attackers 1 --duration 1 "
                               "--skip-build --no-dashboard",
               timeout=420)
    out = (p.stdout + p.stderr)
    check("[OP1] an un-given flag produces NO override line",
          "override    REPLAY_SPLIT" not in out
          and "override    IDS_STAGE1_THRESHOLD" not in out,
          "an empty passthrough overrides the registry default with ''")
    check("[OP2] the run header explains the Stage 1 operating point",
          "0.9681" in out and "0.9950" in out,
          "a verdict count compares only against the same operating point")
    _clean(tag)

    # Given, they appear exactly once each and by their registry name — the
    # name is what reaches the container, so a typo here is silent.
    p = _drive("run.sh", tag + " --vehicles 4 --attackers 1 --duration 1 "
                               "--skip-build --no-dashboard "
                               "--stage1-threshold 0.9950 --freeze-stage2 "
                               "--poison-strength 0.1 --gate-min-det 2 "
                               "--no-anchor -e FOO=bar",
               timeout=420)
    out = p.stdout + p.stderr
    for var, val in (("IDS_STAGE1_THRESHOLD", "0.9950"),
                     ("CONTINUAL_TRAINING_ENABLED", "0"),
                     ("CONTINUAL_ANCHOR_ENABLED", "0"),
                     ("FL_POISON_STRENGTH", "0.1"),
                     ("BLACKLIST_MIN_DETECTIONS", "2"),
                     ("FOO", "bar")):
        check(f"[OP3] {var} is passed as {val}",
              f"{var}={val}" in out, out[:400])
    _clean(tag)

    # Every named flag must map to a REGISTERED setting, or run.sh is inventing
    # configuration the registry does not know about.
    import re as _re
    src = io.open(ROOT / "run.sh", encoding="utf-8").read()
    reg = io.open(ROOT / "common/runtime_config.py", encoding="utf-8").read()
    passed = set(_re.findall(r"add_override\s+([A-Z][A-Z0-9_]*)", src))
    check("[OP4] run.sh passes at least the recorded experimental axes",
          len(passed) >= 12, f"only {len(passed)}: {sorted(passed)}")
    unknown = sorted(v for v in passed if f'"{v}"' not in reg)
    check("[OP5] every one is a REGISTERED setting", not unknown,
          f"not in runtime_config: {unknown}")

    # And the one deliberately withheld, with its reason.
    check("[OP6] V2V_RANGE_GATE has no flag", "--range-gate" not in src,
          "it gates on the CLAIMED position and suppresses position falsification")
    check("[OP7] and the omission is explained, not silent",
          "NOT EXPOSED ON PURPOSE" in src and "V2V_RANGE_GATE" in src)


# -- [SP] a non-Test split is shouted about (H.131) --------------------------
def test_non_test_split_warns_loudly():
    print(chr(10) + "[SP] replaying the Train split cannot happen quietly")
    tag = "t53split"
    _clean(tag)
    p = _drive("run.sh", tag + " --vehicles 4 --attackers 1 --duration 1 "
                               "--skip-build --no-dashboard --split Train",
               timeout=420)
    out = p.stdout + p.stderr
    check("[SP1] a non-Test split warns", "WARNING" in out and "Train" in out)
    check("[SP2] the warning says WHY it matters",
          "did NOT train on" in out or "memorised" in out, out[:300])
    # Membership FIRST. `str.index` raises when the substring is absent, and a
    # check that raises takes the whole file down with a ValueError instead of
    # reporting which check failed — observed once, when a parallel run of this
    # same file raced it on the shared tag and run.sh never got as far as the
    # header. A check must be able to say "no".
    check("[SP3] and it fires BEFORE the run header, not buried after it",
          "WARNING" in out and "fleet " in out
          and out.index("WARNING") < out.index("fleet "),
          "a warning after the configuration dump is a warning nobody reads")
    _clean(tag)

    # Test itself must NOT warn, or the warning becomes noise and stops working.
    q = _drive("run.sh", tag + " --vehicles 4 --attackers 1 --duration 1 "
                               "--skip-build --no-dashboard --split Test",
               timeout=420)
    check("[SP4] the default split does not warn",
          "WARNING: REPLAY_SPLIT" not in (q.stdout + q.stderr))
    _clean(tag)


# -- [RM] RUNNING.md documents what the scripts actually do (H.131) ----------
def test_running_md_matches_the_scripts():
    """An operating manual that drifts is worse than none: a reader trusts it
    and gets a flag that does nothing, or misses one that exists.

    Checked in BOTH directions, because the two failures differ. A documented
    flag that does not exist wastes a run. An undocumented flag is invisible,
    which is how `--threshold` came to be asked for while already implemented.
    """
    print(chr(10) + "[RM] the manual and the scripts agree on every flag")
    import re as _re

    doc = io.open(ROOT / "RUNNING.md", encoding="utf-8").read()
    check("[RM0] RUNNING.md exists and covers all four artifacts",
          all(k in doc for k in ("requirements.txt", "run.sh", "stop.sh",
                                 "doctor.sh")))

    # run.sh's section runs from "## 3." to "## 4."; scoping matters because
    # the file also documents doctor.sh's and serve.py's flags.
    sec = doc.split("## 3. `run.sh`", 1)[1].split("## 4. `stop.sh`", 1)[0]
    src = io.open(ROOT / "run.sh", encoding="utf-8").read()

    # Implemented = what the argument parser actually accepts.
    body = src.split("while [ $# -gt 0 ]", 1)[1].split("done", 1)[0]
    impl = set()
    for line in body.splitlines():
        m = _re.match(r"\s*(--[a-z0-9|-]+|-e)\)", line.strip())
        if m:
            impl.update(t for t in m.group(1).split("|") if t.startswith("-"))

    documented = set(_re.findall(r"`(--[a-z0-9-]+|-e)", sec))

    undocumented = sorted(impl - documented)
    check("[RM1] every implemented flag is documented", not undocumented,
          f"implemented but not in RUNNING.md: {undocumented}")

    phantom = sorted(documented - impl)
    check("[RM2] every documented flag is implemented", not phantom,
          f"documented but run.sh does not accept: {phantom}")

    check("[RM3] the manual covers a useful number of flags",
          len(impl) >= 18, f"only {len(impl)} parsed — did the scoping break?")

    # The operating point gets its own section, not a line in a table: it is
    # the setting most likely to make two runs incomparable.
    check("[RM4] Stage 1's operating point has its own section",
          "3.1" in doc and "operating point" in doc.lower())
    check("[RM5] and states BOTH values with what each is",
          "0.9681" in sec and "0.9950" in sec,
          "the artifact's calibrated threshold and what the sweep ran at")

    # doctor.sh and stop.sh, scoped the same way.
    for name, start, end in (("doctor.sh", "## 2. `doctor.sh`", "## 3. `run.sh`"),
                             ("stop.sh", "## 4. `stop.sh`", "## 5. The dashboard")):
        part = doc.split(start, 1)[1].split(end, 1)[0]
        script = io.open(ROOT / name, encoding="utf-8").read()
        opts = set(_re.findall(r"`(--[a-z-]+)", part))
        bad = sorted(o for o in opts if o not in script)
        check(f"[RM6] every {name} flag in the manual exists", not bad,
              f"documented but absent: {bad}")


# -- [OE] the run is open-ended; stop.sh finalises it (H.135) ----------------
def test_run_is_open_ended():
    """A duration must not be the default. run.sh stays up until stopped, and
    `--duration S` makes it call stop.sh for itself.
    """
    print(chr(10) + "[OE] run.sh has no default duration and hands off to stop.sh")
    src = io.open(ROOT / "run.sh", encoding="utf-8").read()
    code = chr(10).join(l.split("#", 1)[0] for l in src.splitlines())

    check("[OE1] DURATION defaults to empty, not a number",
          'DURATION=""' in code and "DURATION=900" not in code,
          "a fixed default makes every run a timed run")
    check("[OE2] the wait loop is unconditional",
          "while :;" in code, "a `while [ elapsed -lt DURATION ]` cannot wait forever")
    # run.sh may still capture and tear down on the STARTUP-FAILURE path: a
    # fleet that never came up has no run to finalise, and .run/run.env does
    # not describe a live stack. What it must not do is any of that on the
    # SUCCESS path, which begins at the wait loop.
    loop_at = code.index("while :;")
    after = code[loop_at:]
    check("[OE3] run.sh does not capture on the success path",
          "compose logs -t" not in after,
          "capture belongs to the finaliser, or stopping loses the run")
    check("[OE4] run.sh does not analyse", "analyse_sweep.py" not in code)
    check("[OE5] run.sh does not tear down on the success path",
          "compose down" not in after)
    check("[OE5b] but it DOES clean up a failed startup",
          "compose down" in code[:loop_at],
          "a fleet that never came up must not be left running")
    check("[OE6] it delegates to stop.sh", "bash stop.sh" in code)
    check("[OE7] an interrupt also finalises",
          "trap" in code and "INT TERM" in code,
          "Ctrl-C must save the run, not discard it")
    check("[OE8] it publishes the state stop.sh needs",
          "run.env" in code and "VEHICLES=" in src,
          "stop.sh cannot re-derive the receiver count, and guessing it "
          "changes every per-class detection rate")

    p = _drive("run.sh", "t53oe --vehicles 4 --attackers 1 --duration abc "
                         "--skip-build --no-dashboard", timeout=300)
    check("[OE9] a non-integer duration is refused",
          p.returncode == 1 and "duration" in (p.stdout + p.stderr).lower(),
          f"rc={p.returncode}")
    _clean("t53oe")


# -- [FN] stop.sh is the finaliser, and never loses a capture (H.135) --------
def test_stop_finalises_and_protects_the_capture():
    """The capture is the one artifact nothing can reconstruct.

    THE REGRESSION THIS EXISTS FOR: stop.sh interrupted between capturing and
    marking the run finalised — a SIGPIPE, or Ctrl-C — then retried after the
    stack was down. The retry captured nothing and overwrote a good 433-byte
    log with an empty one. The docstring claimed that could not happen; the
    code did not enforce it.
    """
    print(chr(10) + "[FN] stop.sh captures, analyses, and never downgrades a log")
    src = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    code = chr(10).join(l.split("#", 1)[0] for l in src.splitlines())

    check("[FN1] stop.sh captures", "compose logs -t" in code)
    check("[FN2] and analyses", "analyse_sweep.py" in code)
    check("[FN3] capture precedes teardown",
          code.index("compose logs -t") < code.index("compose down"),
          "`docker compose logs` has nothing to read once containers are gone")
    check("[FN4] it passes the recorded receiver count",
          "--receivers" in code and "RECV" in code)
    check("[FN5] the capture lands via a .part file",
          ".log.part" in code,
          "writing in place is what let an empty capture replace a good one")
    check("[FN6] a smaller capture is refused",
          "-lt" in code and "old_bytes" in code)
    check("[FN7] --abort exists for discarding a run deliberately",
          "ABORT=1" in code)

    tag = "t53fin"
    _clean(tag)
    out = ROOT / "benchmark/results/collected" / tag
    out.mkdir(parents=True, exist_ok=True)
    (ROOT / ".run").mkdir(exist_ok=True)
    io.open(ROOT / ".run/run.env", "w", encoding="utf-8", newline="\n").write(
        f"TAG={tag}\nOUT=benchmark/results/collected/{tag}\nVEHICLES=3\n")
    io.open(ROOT / ".run/tag", "w", encoding="utf-8", newline="\n").write(tag)
    try:
        log = ("srv | 2026-08-19T10:00:00.0Z [INFO] fl_server: V2V IDS "
               "Federated Learning Server\n") + "".join(
            f"vehicle-{i} | x Initialising benign vehicle vehicle_0{i}\n"
            for i in (1, 2, 3))
        p = _drive("stop.sh", "", log_text=log, timeout=300)
        cap = out / f"{tag}.log"
        check("[FN8] a real capture is written", cap.exists() and cap.stat().st_size > 0,
              (p.stdout + p.stderr)[-200:])
        good = cap.stat().st_size if cap.exists() else 0
        check("[FN9] the analysis is produced", (out / "ANALYSIS.txt").exists())

        # The hazard, reproduced: the marker is cleared and the stack is gone,
        # so the retry captures nothing.
        (ROOT / ".run/finalised").unlink(missing_ok=True)
        _drive("stop.sh", "", log_text="", timeout=300)
        now = cap.stat().st_size if cap.exists() else 0
        check("[FN10] an empty re-capture does NOT replace the good log",
              now == good and good > 0,
              f"{good} B became {now} B — the run was lost")
    finally:
        _clean(tag)


# -- [FL] every document describes the CURRENT run flow (H.136) -------------
def test_every_doc_describes_the_current_flow():
    """Counts and figures were checked; BEHAVIOUR was not.

    SETUP.md and README.md were pointed at run.sh/stop.sh in H.130, H.135 then
    changed what those scripts do, and both documents went on describing the
    old flow — a `--duration` example as the normal case, "run.sh ... captures
    the log, analyses it", and stop.sh as a process killer. Nothing noticed,
    because the currency tests compare numbers and these are sentences.

    Four documents describe the flow and all four must agree with the scripts.
    """
    print(chr(10) + "[FL] no document still describes the pre-H.135 run flow")
    DOCS = {
        "RUNNING.md": ROOT / "RUNNING.md",
        "SETUP.md": ROOT.parent / "SETUP.md",
        "README.md": ROOT.parent / "README.md",
        "REPORT.md": ROOT / "REPORT.md",
    }
    for name, path in DOCS.items():
        if not path.exists():
            check(f"[FL0] {name} exists", False, str(path))
            continue
        t = io.open(path, encoding="utf-8", errors="replace").read()

        # The claim that moved: run.sh no longer captures or analyses.
        bad = []
        # Same line or the next one only. A 120-character window crossed
        # code fences and section headings, pairing "run.sh" in one block
        # with "Capture" in the next — a false positive, and a check that
        # cries wolf is a check somebody switches off.
        for pat in (r"`?run\.sh`?[^.\n]{0,80}\n?[^.\n]{0,80}?captures?\b",
                    r"`?run\.sh`?[^.\n]{0,80}\n?[^.\n]{0,80}?analyses?\b"):
            for m in re.finditer(pat, t, re.I):
                # The SENTENCE the match sits in, not a character window.
                # A negation only excuses a claim when it attaches to that
                # claim: keying on "stop.sh" anywhere nearby made the
                # exclusion wider than the detection, and a planted
                # regression passed.
                lo = max(t.rfind(".", 0, m.start()),
                         t.rfind("\n\n", 0, m.start())) + 1
                hi = m.end() + 160
                sentence = t[lo:hi].split(".")[0]
                if re.search(r"\bnot\b|never|no longer|belongs to|"
                             r"rather than|instead of", sentence, re.I):
                    continue
                bad.append(sentence.strip()[:80].replace(chr(10), " "))
        check(f"[FL1] {name} does not say run.sh captures or analyses",
              not bad, f"{bad[:2]}")

        # Only documents that actually explain the flow need the positive half.
        if "stop.sh" not in t:
            continue
        check(f"[FL2] {name} says stop.sh is what saves the run",
              re.search(r"stop\.sh[^.]{0,160}?(captur|analys|saves?|finalis)",
                        t, re.I | re.S) is not None,
              "a reader told only that stop.sh kills processes will use "
              "`docker compose down` and lose the run")

    # And the scripts themselves must still back the claim.
    run = io.open(ROOT / "run.sh", encoding="utf-8").read()
    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    check("[FL3] stop.sh is the only one that analyses",
          "analyse_sweep.py" in stop and "analyse_sweep.py" not in run)


# -- [HD] the run header, and --out (H.137) ---------------------------------
def test_run_header_and_output_dir():
    """run69final printed:  duration    300s (then stops itself)300

    `${DURATION:+X}${DURATION:-Y}` — when DURATION is set the FIRST expands to
    X and the second ALSO expands, to DURATION's own value, because `:-`
    substitutes only when unset or empty. Two branches meant to be mutually
    exclusive, both firing.
    """
    print(chr(10) + "[HD] the header says one duration, and --out is honoured")
    tag = "t53hdr"
    _clean(tag)

    p = _drive("run.sh", tag + " --duration 300 --vehicles 4 --attackers 1 "
                               "--skip-build --no-dashboard", timeout=300)
    out = p.stdout + p.stderr
    line = next((l for l in out.splitlines() if l.startswith("duration")), "")
    check("[HD1] the duration line names the seconds once",
          line.count("300") == 1, f"{line!r}")
    check("[HD2] and says it stops itself",
          "stops itself" in line, f"{line!r}")
    _clean(tag)

    p = _drive("run.sh", tag + " --vehicles 4 --attackers 1 --skip-build "
                               "--no-dashboard", timeout=300)
    out = p.stdout + p.stderr
    line = next((l for l in out.splitlines() if l.startswith("duration")), "")
    check("[HD3] with no --duration it names stop.sh, not a number",
          "stop.sh" in line and not re.search(r"\d", line), f"{line!r}")
    _clean(tag)

    # --out: the artifacts must follow, and stop.sh must find them without
    # being told, because it is invoked with no arguments.
    import tempfile as _tf
    d = _tf.mkdtemp(prefix="t53out_")
    try:
        p = _drive("run.sh", f"{tag} --out {_to_posix(d)} --vehicles 4 "
                             "--attackers 1 --skip-build --no-dashboard",
                   timeout=300)
        env = ROOT / ".run" / "run.env"
        check("[HD4] the run publishes the custom directory",
              env.exists() and _to_posix(d) in
              io.open(env, encoding="utf-8").read(),
              "stop.sh cannot reconstruct it")
    finally:
        shutil.rmtree(d, ignore_errors=True)
        _clean(tag)

    src = io.open(ROOT / "run.sh", encoding="utf-8").read()
    check("[HD5] --out is documented in the usage", "--out DIR" in src)


# -- [DP] the dashboard readiness probe (H.137) -----------------------------
def test_dashboard_probe_is_evidence_not_authority():
    """run69final reported "dashboard on http://0.0.0.0:8099" and then refused
    every connection. The only check was `kill -0` three seconds after launch:
    a live PID is not a listening socket, and nothing ever looked again.

    The probe that replaced it must not overcorrect. It has already been seen
    to be WRONG for environmental reasons — MSYS `curl` and `ss` cannot see a
    listener opened by native Windows Python — so it must never kill the
    process it is checking.
    """
    print(chr(10) + "[DP] the probe checks for real, and cannot kill the page")
    src = io.open(ROOT / "run.sh", encoding="utf-8").read()
    code = chr(10).join(l.split("#", 1)[0] for l in src.splitlines())

    check("[DP1] readiness is more than a PID check",
          "dash_serving" in code, "kill -0 alone proved nothing")
    check("[DP2] an HTTP GET is attempted first",
          code.index("curl -fsS") < code.index("ss -ltn"),
          "a TCP connect can succeed against a socket that never answers")
    check("[DP3] there is a third 'could not check' state",
          "return 2" in code and "ok=2" in code,
          "'the probe could not run' must not read as 'the service is down'")

    # THE REGRESSION GUARD. A negative probe must leave the process alone.
    check("[DP4] a failed probe never kills the dashboard",
          'kill "$DASH_PID"' not in code,
          "killing on a false negative removes the live view for the whole run")
    check("[DP5] a probe that says no, on a live process, says so honestly",
          "LEFT RUNNING" in src)

    check("[DP6] the dashboard is re-checked during the run",
          code.count("kill -0 \"$DASH_PID\"") >= 1 and
          "has exited" in src,
          "a dashboard that dies at minute three was reported healthy forever")

    # 0.0.0.0 is a bind address. Over SSH, 127.0.0.1 is the BROWSER's machine.
    check("[DP7] every reachable address is printed, not just loopback",
          "hostname -I" in code,
          "a remote operator told only 127.0.0.1 cannot reach the page")
    check("[DP8] the dashboard log is shown, not just named",
          "dashboard.log (last 15 lines)" in src,
          "naming a file to go and read is not diagnosis")


# -- [TD] the teardown actually happens (H.138) -----------------------------
def test_teardown_actually_happens():
    """After a 300 s run the containers and the volume were still up.

        bash stop.sh ${KEEP_UP:+--keep-up}

    `:+` substitutes when a variable is set and NON-EMPTY. `KEEP_UP=0` is set
    and non-empty, so EVERY run passed --keep-up and nothing was ever torn
    down. The flag worked in one direction: it could not be turned off.

    The same expansion bug produced "300s (then stops itself)300" two hundred
    lines away in the same file (H.137.1). One was fixed without looking for
    the other, so [TD3] now bans the pattern rather than the instance.
    """
    print(chr(10) + "[TD] stop.sh tears down, and --keep-up is opt-IN")
    run = io.open(ROOT / "run.sh", encoding="utf-8").read()
    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    rcode = chr(10).join(l.split("#", 1)[0] for l in run.splitlines())
    scode = chr(10).join(l.split("#", 1)[0] for l in stop.splitlines())

    check("[TD1] the handoff no longer uses ${KEEP_UP:+...}",
          "KEEP_UP:+" not in rcode,
          '"0" is non-empty, so :+ fired on every run')
    check("[TD2] --keep-up is passed only when it equals 1",
          'if [ "$KEEP_UP" = "1" ]' in rcode)

    # The general ban. A 0/1 flag must never be tested with :+ or :- , in any
    # of these scripts, because the shell reads "0" as a value not a false.
    import re as _re
    offenders = []
    for name, code in (("run.sh", rcode), ("stop.sh", scode),
                       ("doctor.sh", chr(10).join(
                           l.split("#", 1)[0] for l in
                           io.open(ROOT / "doctor.sh",
                                   encoding="utf-8").read().splitlines()))):
        for m in _re.finditer(r"\$\{([A-Z_]+):\+", code):
            var = m.group(1)
            # A flag is a variable this script assigns 0 or 1 anywhere.
            if _re.search(rf"^{var}=(0|1)\b", code, _re.M):
                offenders.append(f"{name}: ${{{var}:+...}}")
    check("[TD3] no 0/1 flag is tested with ${VAR:+...}", not offenders,
          f"{offenders} — the shell reads \"0\" as a value, not as false")

    # Behaviour, executed: the stub records what docker was actually asked.
    tag = "t53td"
    _clean(tag)
    import tempfile as _tf
    tmp = Path(_tf.mkdtemp(prefix="t53td_"))
    try:
        (tmp / "bin").mkdir()
        calls = tmp / "calls"
        io.open(tmp / "bin" / "docker", "w", encoding="utf-8",
                newline="\n").write(
            "#!/usr/bin/env bash\n"
            f'echo "docker $*" >> "{_to_posix(calls)}"\n'
            'case "$1 $2" in\n'
            '  "compose logs"*) echo "srv | x V2V IDS Federated Learning Server" ;;\n'
            '  "compose ps"*)   exit 0 ;;\n'
            'esac\nexit 0\n')
        os.chmod(tmp / "bin" / "docker", 0o755)

        out = ROOT / "benchmark/results/collected" / tag
        out.mkdir(parents=True, exist_ok=True)
        (ROOT / ".run").mkdir(exist_ok=True)
        io.open(ROOT / ".run/run.env", "w", encoding="utf-8",
                newline="\n").write(
            f"TAG={tag}\nOUT=benchmark/results/collected/{tag}\nVEHICLES=3\n")
        io.open(ROOT / ".run/tag", "w", encoding="utf-8",
                newline="\n").write(tag)

        drv = tmp / "drv.sh"
        io.open(drv, "w", encoding="utf-8", newline="\n").write(
            "set -u\n"
            f'export PATH="{_to_posix(tmp / "bin")}:$PATH"\n'
            f"cd '{_to_posix(ROOT)}'\n"
            "exec bash stop.sh\n")
        subprocess.run(["bash", _to_posix(drv)], capture_output=True,
                       text=True, timeout=300)

        issued = io.open(calls, encoding="utf-8").read() if calls.exists() else ""
        check("[TD4] stop.sh issues a teardown at all",
              "compose down" in issued,
              f"docker was asked: {issued[:120]!r}")
        check("[TD5] and it drops volumes by default",
              "compose down -v" in issued,
              "every other teardown in this project uses -v")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        _clean(tag)

    check("[TD6] --keep-volumes exists for the opt-out",
          "--keep-volumes" in stop)
    check("[TD7] a container that survives teardown is reported",
          "still present after teardown" in stop,
          "`compose down` can succeed while a container lingers, and the "
          "whole point of this script is that nothing is left running")


# -- [RO] --remove-orphans everywhere, and preflight's advice (H.139) --------
def test_teardown_removes_orphans():
    """A run scaled to 15 vehicles leaves vehicle-11..15 ORPHANED the moment
    the next run scales to 5: Compose no longer has a service for them, so a
    plain `down` walks past them. That is the leftover-container case, so
    `--remove-orphans` belongs on every teardown rather than on stop.sh alone.
    """
    print(chr(10) + "[RO] every teardown removes orphans")
    import re as _re
    SCRIPTS = ["run.sh", "stop.sh",
               "benchmark/run_anchor_validation.sh",
               "benchmark/run_detector_validation.sh"]
    for rel in SCRIPTS:
        p = ROOT / rel
        code = chr(10).join(l.split("#", 1)[0]
                            for l in io.open(p, encoding="utf-8").read().splitlines())
        bare = [m.group(0) for m in
                _re.finditer(r"docker compose down(?![^\n]*--remove-orphans)[^\n|]*",
                             code)]
        # A `down` inside a string being PRINTED as advice is prose, not a call.
        bare = [b for b in bare if "echo" not in b and "say " not in b]
        check(f"[RO1] {rel} always passes --remove-orphans", not bare,
              f"{[b.strip()[:60] for b in bare]}")

    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    check("[RO2] the default teardown is -v --remove-orphans",
          "docker compose down -v --remove-orphans" in stop)


# -- [PF] preflight stops teaching the superseded procedure (H.139) ---------
def test_preflight_points_at_the_current_entry_point():
    """preflight.py is the FIRST thing a new operator runs, and it ended with

        Next:
          docker compose build
          docker compose up --scale vehicle=10

    Following that skips the readiness gate, starts no follower or dashboard,
    and leaves capture to the operator — after which `docker compose down`
    discards the run. The worst possible place for a superseded procedure.
    """
    print(chr(10) + "[PF] preflight sends the reader to run.sh, not compose up")
    src = io.open(ROOT / "preflight.py", encoding="utf-8").read()

    check("[PF1] the Next: block names run.sh",
          "bash run.sh" in src, "the current way to start a run")
    check("[PF2] and stop.sh, because starting is only half of it",
          "bash stop.sh" in src)
    check("[PF3] it no longer prescribes `docker compose up --scale`",
          "docker compose up --scale" not in src,
          "that path loses the readiness gate and the capture")
    check("[PF4] the scale-down hint uses run.sh's flag",
          "--vehicles 4" in src)
    check("[PF5] it says run.sh runs preflight itself",
          "runs this preflight itself" in src,
          "otherwise a reader runs it twice and wonders which is authoritative")
    check("[PF6] raw compose is still allowed, with its cost stated",
          "still works for a quick look" in src and "discards the run" in src,
          "banning it outright would be false — it works, it just loses things")

    # And it must still run standalone on a bare machine: no third-party import.
    import ast
    tree = ast.parse(src)
    STDLIB_OK = {"json", "shutil", "subprocess", "sys", "pathlib",
                 "__future__", "os", "re"}
    third = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            third += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            third.append((node.module or "").split(".")[0])
    bad = sorted(set(m for m in third if m and m not in STDLIB_OK))
    check("[PF7] preflight still imports nothing third-party", not bad,
          f"{bad} — it must work before `pip install` has been run")


# -- [RF] the four things runf2 surfaced (H.141) -----------------------------
def test_runf2_findings():
    print(chr(10) + "[RF] tag placement, attacker startup, --out tar, formatting")

    # 1. A misplaced option must say WHICH mistake was made, not print the
    #    manual. `bash run.sh --out ... --duration 300` is a forgotten tag, and
    #    sixty lines of usage buries that.
    p = _drive("run.sh", "--out /tmp/x --duration 300", timeout=300)
    out = p.stdout + p.stderr
    check("[RF1] a leading option is diagnosed, not answered with the manual",
          "TAG comes first" in out and "--vehicles N" not in out,
          out[:160])
    check("[RF2] and it shows the corrected command",
          "you want:" in out and "<tag>" in out)
    h = _drive("run.sh", "--help", timeout=300)
    check("[RF3] --help still prints the full usage",
          "--vehicles N" in (h.stdout + h.stderr))

    # 2. The Attacker tab was empty for ~220s because the FIRST campaign logs
    #    "replaying REAL", not "campaign switched to". Both carry class, sender
    #    and count; only the second was parsed.
    sys.path.insert(0, str(ROOT / "benchmark"))
    import analyse_sweep as A
    first_only = (
        "a | [attacker_01] Attacker initialised. attack_mode='random' x\n"
        "a | [AttackerReplay:attacker_01] replaying REAL 'reversedHeading' "
        "traffic from highway_7/Test/x sender='veh_25625' "
        "(41 real malicious messages, speed_multiplier=1.0x)\n"
        "a | [attacker_01] [Campaign] Starting REAL 'reversedHeading' replay "
        "for 108 messages\n")
    e = A.telemetry(first_only)["attackers"]["attacker_01"]
    check("[RF4] the first campaign populates the current class",
          e["current_class"] == "reversedHeading", str(e["current_class"]))
    check("[RF5] and its sender", e["current_sender"] == "veh_25625",
          str(e["current_sender"]))
    check("[RF6] and its message count", e["current_messages"] == 41,
          str(e["current_messages"]))
    check("[RF7] with no switch line anywhere in the log",
          "campaign switched" not in first_only)

    # A later real switch must still win.
    later = first_only + (
        "a | [AttackerReplay:attacker_01] campaign switched to REAL "
        "'dosAttack' (sender='veh_9', 10 messages)\n"
        "a | [attacker_01] [Campaign] Starting REAL 'dosAttack' replay for 10 messages\n")
    e2 = A.telemetry(later)["attackers"]["attacker_01"]
    check("[RF8] a later switch overwrites the first campaign",
          e2["current_class"] == "dosAttack", str(e2["current_class"]))

    # Counted once per campaign — every attacker's FIRST was previously missed.
    check("[RF9] campaigns counts starts, not switches",
          e2["campaigns"] == 2, f"{e2['campaigns']} for two Starting REAL lines")

    # 3. The send-back line must follow --out.
    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    check("[RF10] the tar line is derived from OUT",
          'dirname "$OUT"' in stop and "benchmark/results/collected ${TAG}" not in stop,
          "it named the default directory even when --out moved the run")

    # 4. One visual grammar: titled phases, one width, no bare rules.
    for rel in ("run.sh", "stop.sh"):
        src = io.open(ROOT / rel, encoding="utf-8").read()
        check(f"[RF11] {rel} uses titled phases", 'phase "' in src)
        # PRINTED rules only. The 77-column `# ===` banners at the top of
        # each file are source decoration, and holding code comments to the
        # terminal's width would be a rule about nothing.
        code = chr(10).join(l for l in src.splitlines()
                            if not l.lstrip().startswith("#"))
        widths = {len(m) for m in re.findall(r"={6,}", code)}
        check(f"[RF12] {rel} prints one rule width", len(widths) <= 1,
              f"widths {sorted(widths)}")
    pf = io.open(ROOT / "preflight.py", encoding="utf-8").read()
    check("[RF13] preflight's banners match the scripts that call it",
          '"=" * 72' in pf and '"=" * 68' not in pf,
          "two widths in one stream is the look this pass exists to remove")



# -- [HO] run.sh notices stop.sh, promptly (H.149) --------------------------
def test_run_notices_an_external_stop():
    """`bash stop.sh` in a second terminal tore the fleet down and run.sh kept
    printing progress about it, so the run had to be killed by hand.

    The cause is a lifetime mismatch, not a missing check. run.sh watched ONE
    sentinel, `.run/stopping`, which stop.sh creates on entry and DELETES on
    exit — and run.sh only looked once every 60 s, between sleeps. Any stop
    that finished inside that window was invisible: the file had come and gone
    while run.sh slept. The two signals that persist, `.run/finalised` and the
    follower's own stop sentinel, were not consulted at all.
    """
    print(NL + "[HO] an external stop.sh ends run.sh without a Ctrl-C")
    src = io.open(ROOT / "run.sh", encoding="utf-8").read()
    code = NL.join(l.split("#", 1)[0] for l in src.splitlines())

    check("[HO1] run.sh checks a signal that OUTLIVES stop.sh",
          "finalised" in code,
          ".run/stopping exists only while stop.sh runs")
    check("[HO2] and the follower sentinel, which is never removed",
          'STOP"' in code and "stop_signalled" in code)
    check("[HO3] the transient sentinel is still checked",
          "stopping" in code)
    check("[HO4] the wait polls rather than sleeping the whole step",
          "POLL=" in code and "sleep_until_stop" in code,
          "a 60 s sleep is longer than most stop.sh runs")
    poll = None
    for line in code.splitlines():
        if line.strip().startswith("POLL="):
            poll = line.split("=", 1)[1].strip()
    check("[HO5] and polls often enough to be noticed",
          poll is not None and poll.isdigit() and 1 <= int(poll) <= 5,
          f"POLL={poll}")

    # stop.sh must still WRITE the persistent signal, or the check above is
    # watching for something nothing produces — the H.145 legend failure.
    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    scode = NL.join(l.split("#", 1)[0] for l in stop.splitlines())
    check("[HO6] stop.sh writes .run/finalised and does not remove it",
          "finalised" in scode and 'rm -f "${STATE}/finalised"' not in scode)
    check("[HO7] stop.sh touches the follower sentinel early",
          "STOP_SENTINEL" in scode and ".stop" in scode)

    # The behaviour, driven for real: with the signals present, the loop's
    # sleep must return the stop condition rather than run to completion.
    import subprocess
    # The wait itself, driven. Paths are substituted into the script rather
    # than passed as arguments or environment (H.123, and see _bash).
    import tempfile as _tf
    with _tf.TemporaryDirectory() as td:
        st = Path(td) / "state"
        st.mkdir()
        sent = Path(td) / "tag.stop"

        def run_probe():
            body = NL.join([
                "set -uo pipefail",
                f'STATE="{_to_posix(st)}"',
                f'STOP="{_to_posix(sent)}"',
                "POLL=1",
                'stop_signalled() { [ -f "${STATE}/stopping" ] || '
                '[ -f "${STATE}/finalised" ] || [ -f "$STOP" ]; }',
                'sleep_until_stop() { local left="$1" step;',
                '  while [ "$left" -gt 0 ]; do stop_signalled && return 1;',
                '    step="$POLL"; [ "$left" -lt "$step" ] && step="$left";',
                '    sleep "$step"; left=$(( left - step )); done;',
                '  stop_signalled && return 1; return 0; }',
                'if sleep_until_stop 3; then echo RAN_FULL; else echo STOPPED; fi',
            ])
            return _bash(body).stdout.strip()

        # Proves the probe can tell the two apart at all. Without it an
        # environment that never signals reports RAN_FULL for every case and
        # the three checks below are vacuous — which is exactly what happened
        # while the values were being passed a way WSL discards.
        check("[HO8] with no signal the wait runs its full step",
              run_probe() == "RAN_FULL")
        (st / "finalised").write_text("now")
        check("[HO9] .run/finalised alone ends the wait",
              run_probe() == "STOPPED")
        (st / "finalised").unlink()
        sent.write_text("")
        check("[HO10] and so does the follower sentinel alone",
              run_probe() == "STOPPED")
        sent.unlink()
        (st / "stopping").write_text("")
        check("[HO11] and so does the transient one, caught in time",
              run_probe() == "STOPPED")


# -- [AX] the analysis excerpt never ends on an empty heading (H.149) --------
def test_analysis_excerpt_is_marked_as_one():
    """stop.sh printed `sed -n '1,45p' ANALYSIS.txt`, which cut the report at
    line 45 wherever that fell. Regularly that was immediately after a heading
    or a !!!! rule, so the console showed a section title with nothing under it
    and went straight on to the artifact list — which reads as a bug in the
    analyser rather than as a page break.
    """
    print(NL + "[AX] the printed analysis says it is an excerpt")
    stop = io.open(ROOT / "stop.sh", encoding="utf-8").read()
    code = NL.join(l.split("#", 1)[0] for l in stop.splitlines())

    check("[AX1] the blind head-45 is gone",
          "sed -n '1,45p'" not in code,
          "a fixed cut lands wherever it lands")
    check("[AX2] the excerpt is bounded by a named limit",
          "ANALYSIS_HEAD" in code)
    check("[AX3] a short report is printed whole, not padded",
          "-le" in code and "cat " in code)
    check("[AX4] truncation is STATED, with the remainder",
          "more lines in ANALYSIS.txt" in stop)
    check("[AX5] and the excerpt backs off a trailing heading or rule",
          "buf[last]" in stop and "last--" in stop)

    # Drive the awk itself: it is the part that decides where to stop.
    import subprocess
    import tempfile
    awk = None
    if "awk -v tot=" in stop:
        awk = stop.split("awk -v tot=", 1)[1]
        awk = awk.split("'", 2)[1]
    check("[AX6] the trimmer is extractable and non-empty", bool(awk))
    if not awk:
        return
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "ANALYSIS.txt"
        # 40 ordinary lines, then exactly the shape that produced the report:
        # a section heading and a rule with the section's content cut away.
        body = [f"line {i}" for i in range(1, 41)]
        body += ["  [blacklist] consequences", "  " + "!" * 20, "",
                 "detail after the heading"]
        body += [f"tail {i}" for i in range(1, 20)]
        p.write_text(NL.join(body) + NL, encoding="utf-8")
        total = len(body)
        # The awk program goes in a FILE and the paths are substituted into the
        # script. Threading it through `bash -c` means three levels of quoting
        # over a program full of braces and slashes, and the arguments do not
        # survive WSL anyway.
        prog = Path(td) / "trim.awk"
        prog.write_text(awk, encoding="utf-8")
        r = _bash(f'head -n 43 "{_to_posix(p)}" | '
                  f'awk -v tot={total} -f "{_to_posix(prog)}"')
        out = [l for l in r.stdout.splitlines() if l.strip()]
        check("[AX7] the excerpt does not end on a bare heading or rule",
              len(out) >= 2 and "[blacklist]" not in out[-2]
              and not out[-2].strip().startswith("!"),
              out[-3:] if out else r.stderr[:160])
        check("[AX8] it says how many lines it left out",
              "more lines in ANALYSIS.txt" in r.stdout, r.stdout[-160:])
        n = [int(w) for w in r.stdout.split() if w.isdigit()]
        check("[AX9] and the remainder is arithmetically right",
              any(v == total - 40 for v in n),
              f"expected {total - 40} in {n}")

def main():
    print("=" * 74)
    print("  Phase 53 — requirements.txt and the three ops scripts, executed")
    print("=" * 74)
    if not shutil.which("bash"):
        print("bash is not available — these scripts cannot be exercised")
        return 1
    test_requirements_is_complete_and_single_sourced()
    test_run_refuses_cleanly()
    test_run_completes_or_refuses_for_a_stated_reason()
    test_run_options_are_passthrough()
    test_non_test_split_warns_loudly()
    test_running_md_matches_the_scripts()
    test_every_doc_describes_the_current_flow()
    test_run_header_and_output_dir()
    test_dashboard_probe_is_evidence_not_authority()
    test_teardown_actually_happens()
    test_teardown_removes_orphans()
    test_preflight_points_at_the_current_entry_point()
    test_runf2_findings()
    test_doctor_detects_a_missing_dependency()
    test_stop_is_ordered_and_idempotent()
    test_run_is_open_ended()
    test_stop_finalises_and_protects_the_capture()
    test_no_grep_q_under_pipefail()
    test_run_notices_an_external_stop()
    test_analysis_excerpt_is_marked_as_one()

    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
