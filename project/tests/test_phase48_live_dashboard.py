#!/usr/bin/env python3
"""
test_phase48_live_dashboard.py — the live view (DASHBOARD_SPEC.md)
==================================================================
MILESTONES 1 and 2 cover SPEC §4 (log tail), §6 (state assembly), §7 (the
server) and §10 (replay) — everything verifiable with no Docker, no Redis and
no dataset. Checks 8-14, 16 and 17 arrive with the milestones that introduce
their code.

  [3]  LogTail byte cursor: append, read, append, read — no loss, no duplication
  [4]  LogTail truncation resets the cursor
  [5]  state assembly reproduces analyse() FIELD FOR FIELD — no reshaping
  [6]  interpolated counters are RESET, not reconciled, on a completed parse
  [7]  the counters reuse analyse_sweep's own patterns and agree with its totals
  [A]  the analyse interval is a FLOOR, not a period (SPEC §4.4)
  [B]  run metadata is READ, never inferred
  [C]  DASH_* settings: registry default == call-site default
  [15] replay serves /api/state from a saved log, with no Redis
  [D]  the engine parses off the HTTP path, and SSE COALESCES rather than queues
  [D2] a SLOW client receives the latest state, never a backlog
  [E]  staleness is reported, never hidden
  [F]  replay pacing releases by the log's own clock, and reorders nothing
  [G]  pacing works on a container-BLOCKED capture — the shape H.61 describes

MILESTONE 3 — the tabs (SPEC §9, §11; seven since H.122):
  [8]  no recall gauge exists, because runtime recall is not derivable
  [9]  Krum validity is never rendered without its four-way breakdown
  [10] the Sybil panel is mode-labelled and summed into no aggregate
  [17] status hues appear only in status roles
  [P]  the shipped palette is the validated one, both themes declared
  [S]  assets are served; traversal and source files are refused
  [T]  seven tabs, and no dual-axis plot anywhere
  [H]  a completed replay is FINISHED, never a stale fault
  [I]  --exit-when-done ends the process; the DEFAULT holds the state open
  [J]  a client is never left holding a state that was about to change

MILESTONE 4 — the subscriber and the map (SPEC §5, §8):
  [11] the subscriber cannot publish — no signing identity is ever minted
  [12] the key subset holds the BSM pairs and withholds the federated pair
  [13] a weight update cannot be decrypted in this process
  [K]  real signed BSMs decrypt; tampered and forged are rejected and COUNTED
  [L]  the position table is LRU-bounded and evictions are counted
  [16] the map reports what it cannot draw instead of rendering silently
  [M]  a subscriber that cannot connect says so, and stops
  [N]  a stopped fleet reads ENDED; only a lost feed reads STALE
  [O]  the host declares every dependency the dashboard imports
  [H]  a completed replay is FINISHED, never a stale fault
  [I]  a replay is a bounded job and exits when done

WHY [C] IS HERE AND NOT IN test_phase35. That test scans `common`, `vehicle`,
`attacker` and `fl_server` — it does not look inside `benchmark/`. So the
registry/call-site drift check, which caught 12 recorded instances of "the
wrong copy silently wins", does not reach the dashboard's settings. Asserting
it here keeps the guarantee rather than assuming the existing test provides it.

Runs offline. Needs `smoke_postfix.log.txt`; skips loudly without it.

Run: python3 tests/test_phase48_live_dashboard.py
"""
from __future__ import annotations

import io
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

import analyse_sweep as A                                    # noqa: E402
from benchmark.live.tail import LogTail                      # noqa: E402
from benchmark.live.state import (                           # noqa: E402
    LiveState, AnalysisScheduler, DEFAULT_ANALYSE_INTERVAL_S,
)

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" — {detail}" if detail else ""))


def _code_only(path: Path) -> str:
    """Source with docstrings, comments and string literals blanked.

    Same trap as test_phase47: the first version of the rule-2 guard below
    scanned raw text and failed on `note_new_text`'s OWN docstring, which names
    "rate", "precision" and "average" precisely in order to say they are
    forbidden. A rule about what the code does has to read the code.
    """
    import ast
    tree = ast.parse(io.open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            node.value = ""
    return ast.unparse(tree)


SMOKE = ROOT / "smoke_postfix.log.txt"


def _tmp(name):
    """A scratch path unique to THIS process.

    It used to be a fixed name in the shared temp directory, so a leftover from
    an earlier run — or a second test process — read and wrote the same file.
    That produced an intermittent failure in [H]: `settled` was true from
    `settled()` and false a moment later from `document()`, at roughly one run
    in three, and it was never reproducible in isolation (0 in 30). Stable
    WITHIN a run, so a test that writes then reads still works.
    """
    return os.path.join(tempfile.gettempdir(), f"p48_{os.getpid()}_{name}")


def _logtail_text(path):
    from benchmark.live.tail import LogTail
    t = LogTail(path)
    t.poll()
    return t.text()


# ── [3] byte cursor ──────────────────────────────────────────────────────────
def test_byte_cursor():
    print("\n[3] LogTail byte cursor — append, read, append, read")
    p = _tmp("phase48_cursor.log")
    open(p, "wb").close()
    t = LogTail(p)

    check("empty file reads nothing", t.poll() == 0 and t.text() == "")

    with open(p, "ab") as f:
        f.write(b"alpha\nbeta\n")
    n1 = t.poll()
    check("first read returns the appended bytes", n1 == 11, f"{n1}")
    check("text after first read", t.text() == "alpha\nbeta\n", repr(t.text()))

    with open(p, "ab") as f:
        f.write(b"gamma\n")
    n2 = t.poll()
    check("second read returns ONLY the new bytes", n2 == 6, f"{n2}")
    check("no duplication across reads",
          t.text() == "alpha\nbeta\ngamma\n", repr(t.text()))

    check("a poll with no growth reads zero", t.poll() == 0)
    check("cursor equals file size", t.cursor == os.path.getsize(p))

    # a multi-byte character split across the boundary must survive
    p2 = _tmp("phase48_utf8.log")
    open(p2, "wb").close()
    t2 = LogTail(p2)
    blob = "verdict → named\n".encode("utf-8")
    cut = blob.index(b"\xe2") + 1                 # mid-arrow
    with open(p2, "ab") as f:
        f.write(blob[:cut])
    t2.poll()
    with open(p2, "ab") as f:
        f.write(blob[cut:])
    t2.poll()
    check("a UTF-8 char split across two reads decodes correctly",
          t2.text() == "verdict → named\n", repr(t2.text()))


# ── [4] truncation ───────────────────────────────────────────────────────────
def test_truncation():
    print("\n[4] truncation resets the cursor (a restarted follower recreates)")
    p = _tmp("phase48_trunc.log")
    with open(p, "wb") as f:
        f.write(b"one\ntwo\nthree\n")
    t = LogTail(p)
    t.poll()
    before = t.cursor
    check("read the original file", t.text() == "one\ntwo\nthree\n")

    with open(p, "wb") as f:              # truncate + rewrite, shorter
        f.write(b"fresh\n")
    t.poll()
    check("truncation detected", t.truncations == 1, f"{t.truncations}")
    check("cursor reset, not resumed mid-file",
          t.cursor == 6 and t.cursor < before, f"cursor={t.cursor}")
    check("text is the new file only, no stale prefix",
          t.text() == "fresh\n", repr(t.text()))


# ── [5] verbatim ─────────────────────────────────────────────────────────────
def test_state_is_verbatim():
    print("\n[5] state assembly reproduces analyse() field for field")
    if not SMOKE.exists():
        check("smoke log present", False, f"{SMOKE} missing — cannot verify")
        return
    text = io.open(SMOKE, encoding="utf-8", errors="replace").read()
    ref = A.analyse(text)

    st = LiveState(mode="replay")
    st.on_parse(ref, text)
    doc = st.document(log_bytes=len(text))

    check("analysis is the SAME OBJECT, not a copy or a reshape",
          doc["analysis"] is ref)
    check("every analyse() key survives",
          set(doc["analysis"].keys()) == set(ref.keys()))
    check("no key was added to the analysis block",
          not (set(doc["analysis"]) - set(ref)))
    # spot-check that nothing was rounded on the way through
    check("floats are not rounded",
          doc["analysis"]["krum_valid_fraction"] == ref["krum_valid_fraction"])
    check("nested dicts pass through",
          doc["analysis"]["verdict"] is ref["verdict"])
    check("document carries the required top-level keys",
          {"mode", "run", "analysis", "analysis_age_s", "interpolated",
           "positions", "subscriber", "notices"} <= set(doc))
    check("mode is reported", doc["mode"] == "replay")

    try:
        LiveState(mode="bogus")
        ok = False
    except ValueError:
        ok = True
    check("an unknown mode is refused", ok)


# ── [6] reset, not reconcile ─────────────────────────────────────────────────
def test_interpolation_is_reset():
    print("\n[6] interpolated counters are RESET on a parse, never reconciled")
    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return
    text = io.open(SMOKE, encoding="utf-8", errors="replace").read()
    ref = A.analyse(text)
    st = LiveState(mode="replay")
    st.on_parse(ref, text)

    base_v = st.document()["interpolated"]["verdicts"]
    check("after a parse the counter equals the analyser",
          base_v == ref["verdict"]["total"], f"{base_v}")
    check("after a parse nothing is flagged provisional",
          st.document()["interpolated"]["active"] is False)

    # advance over synthetic new text, then parse again with a DIFFERENT truth
    fake = ("vehicle-9  | 11:20:00 [INFO] ids_inference: [IDS] sender=attacker_01 "
            "class='dosAttack' stage1_prob=0.99 family='DoS_Sybil' family_conf=1.0\n") * 7
    st.note_new_text(fake)
    d = st.document()
    check("counters advance between parses",
          d["interpolated"]["verdicts"] == base_v + 7,
          f"{d['interpolated']['verdicts']}")
    check("advanced values are flagged provisional",
          d["interpolated"]["active"] is True)

    lowered = dict(ref)
    lowered["verdict"] = dict(ref["verdict"])
    lowered["verdict"]["total"] = 11              # deliberately lower
    st.on_parse(lowered, text)
    d = st.document()
    check("a completed parse OVERWRITES, it does not add",
          d["interpolated"]["verdicts"] == 11, f"{d['interpolated']['verdicts']}")
    check("the provisional flag clears on parse",
          d["interpolated"]["active"] is False)

    # rule 2: nothing derived may be advanced. Read the CODE, not the
    # docstring that names the forbidden things in order to forbid them.
    code = _code_only(ROOT / "benchmark" / "live" / "state.py")
    body = code.split("def note_new_text", 1)[1].split("\n    def ", 1)[0]
    banned = [w for w in ("precision", "recall", "mean(", "rate", "/", "*", "sum(")
              if w in body]
    check("note_new_text derives nothing — counts only",
          not banned, f"found {banned} in the counting path")
    check("the counting path only adds",
          body.count("+=") >= 2 and "-=" not in body)


# ── [7] one pattern implementation ───────────────────────────────────────────
def test_counters_reuse_the_analyser():
    print("\n[7] the counters reuse analyse_sweep's own patterns")
    src = (ROOT / "benchmark" / "live" / "state.py").read_text(encoding="utf-8")
    check("state.py compiles no regex of its own",
          "re.compile" not in src, "a second pattern implementation")
    check("it uses the analyser's verdict patterns",
          "A.RE_V_NAMED" in src and "A.RE_V_UNKNOWN" in src)
    check("it uses the analyser's blacklist pattern", "A.RE_BLACKLIST" in src)

    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return
    text = io.open(SMOKE, encoding="utf-8", errors="replace").read()
    ref = A.analyse(text)
    st = LiveState(mode="replay")
    st.note_new_text(text)                       # count from zero over the log
    d = st.document()
    check("counting the whole log reproduces verdict.total",
          d["interpolated"]["verdicts"] == ref["verdict"]["total"],
          f"{d['interpolated']['verdicts']} vs {ref['verdict']['total']}")
    check("counting the whole log reproduces blacklist.total",
          d["interpolated"]["blacklists"] == ref["blacklist"]["total"],
          f"{d['interpolated']['blacklists']} vs {ref['blacklist']['total']}")


# ── [A] floor, not period ────────────────────────────────────────────────────
def test_scheduler_floor():
    print("\n[A] the analyse interval is a FLOOR, not a period (SPEC §4.4)")
    s = AnalysisScheduler(interval_s=2.0)
    check("no parse without growth", not s.should_parse(100.0, grew=False))
    check("the first parse runs as soon as there is growth",
          s.should_parse(100.0, grew=True))

    s.started(100.0); s.finished(100.5)          # fast parse, 0.5 s
    check("a fast parse waits out the floor",
          not s.should_parse(101.0, grew=True))
    check("and runs once the floor has passed",
          s.should_parse(102.5, grew=True))

    s2 = AnalysisScheduler(interval_s=2.0)
    s2.started(0.0); s2.finished(5.0)            # slow parse, 5 s > interval
    check("a parse slower than the interval may restart immediately",
          s2.should_parse(5.0, grew=True), "otherwise parses queue up")
    check("duration is recorded", s2.last_duration_s == 5.0)
    check("parses are counted", s2.parses == 1)


# ── [B] read, never inferred ─────────────────────────────────────────────────
def test_run_metadata_is_read():
    print("\n[B] run metadata is READ from the log, never inferred")
    st = LiveState(mode="live")
    st.on_parse({"receivers": None, "n_attackers": None}, "nothing useful here")
    run = st.document()["run"]
    for k in ("scenario", "split", "threshold", "threshold_source"):
        check(f"{k} stays None when the log does not state it",
              run[k] is None, f"{k}={run[k]!r}")

    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return
    text = io.open(SMOKE, encoding="utf-8", errors="replace").read()
    st2 = LiveState(mode="live")
    st2.on_parse(A.analyse(text), text)
    run = st2.document()["run"]
    check("scenario read from the replay line", run["scenario"] == "highway_7",
          f"{run['scenario']!r}")
    check("split read from the replay line", run["split"] == "Test",
          f"{run['split']!r}")
    check("the OPERATING POINT is read, not assumed",
          run["threshold"] == "0.9950", f"{run['threshold']!r}")
    check("its SOURCE is carried with it (H.75.3)",
          run["threshold_source"] and "IDS_STAGE1_THRESHOLD" in run["threshold_source"],
          f"{run['threshold_source']!r}")
    check("fleet and attackers come from the analyser",
          run["fleet"] == 8 and run["attackers"] == 2,
          f"{run['fleet']}/{run['attackers']}")


# ── [C] registry vs call site ────────────────────────────────────────────────
def test_settings_agree():
    print("\n[C] DASH_* settings: registry default == call-site default")
    from common.runtime_config import SETTINGS, EXCLUDED_FROM_COMPOSE

    dash = [s for s in SETTINGS if s.name.startswith("DASH_")]
    check("at least one DASH_ setting is registered", len(dash) >= 1)
    for s in dash:
        check(f"{s.name} is excluded from compose",
              s.name in EXCLUDED_FROM_COMPOSE and not s.compose)

    reg = {s.name: s.default for s in dash}
    check("DASH_ANALYSE_INTERVAL_S registry default matches the call site",
          reg.get("DASH_ANALYSE_INTERVAL_S") == DEFAULT_ANALYSE_INTERVAL_S,
          f"registry {reg.get('DASH_ANALYSE_INTERVAL_S')!r} vs call site "
          f"{DEFAULT_ANALYSE_INTERVAL_S!r}")

    # H.75.10 — an empty value must fall back like an absent one
    src = (ROOT / "benchmark" / "live" / "state.py").read_text(encoding="utf-8")
    two_arg = re.compile(r'os\.environ\.get\(\s*["\']DASH_\w+["\']\s*,')
    check("no DASH_ setting is read with os.environ.get(NAME, default)",
          not two_arg.search(src),
          "use `os.environ.get(NAME) or default` — H.75.10")
    check("the `or`-form is used", "os.environ.get(\"DASH_ANALYSE_INTERVAL_S\") or" in src)

    # compose must not carry them
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    leaked = [s.name for s in dash if s.name in compose]
    check("no DASH_ setting appears in compose", not leaked, f"{leaked}")



# ── [15] replay serves the API with no Redis ─────────────────────────────────
def test_replay_serves_state():
    print("\n[15] replay serves /api/state from a saved log, no Redis")
    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return
    import json
    import urllib.request
    from benchmark.live.tail import ReplayTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S
    from benchmark.live.serve import REPLAY_NO_POSITIONS

    # No redis module needed at all: prove it by asserting nothing imported one.
    pre_redis = "redis" in sys.modules

    tail = ReplayTail(str(SMOKE), speed=0)
    st = LiveState(mode="replay")
    st.notices.append(REPLAY_NO_POSITIONS)
    eng = S.LiveEngine(tail, st, AnalysisScheduler(interval_s=0.0), poll_s=0.05)
    eng.tick()                                   # release + parse everything

    srv = S.serve(eng, "127.0.0.1", 0)
    prt = srv.server_address[1]
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{prt}/api/state", timeout=10) as r:
            check("/api/state returns 200", r.status == 200, str(r.status))
            doc = json.loads(r.read().decode("utf-8"))

        check("mode is replay", doc["mode"] == "replay", doc["mode"])
        check("the analyser's verdict total is served",
              doc["analysis"]["verdict"]["total"] == 5250,
              str(doc["analysis"]["verdict"]["total"]))
        check("run metadata is present",
              doc["run"]["scenario"] == "highway_7", str(doc["run"]))
        check("positions are EMPTY in a log-only replay",
              doc["positions"] == {}, str(doc["positions"])[:80])
        check("and the document SAYS WHY rather than leaving it blank",
              any("positions were not captured" in n for n in doc["notices"]),
              str(doc["notices"]))
        check("the map is not silently backfilled from the dataset",
              not any("dataset" in str(v).lower() for v in doc["positions"].values()))
        check("no redis import was needed",
              ("redis" in sys.modules) == pre_redis,
              "replay must not require the message bus")

        with urllib.request.urlopen(f"http://127.0.0.1:{prt}/", timeout=10) as r:
            body = r.read().decode("utf-8")
        check("the page is served", "V2V live" in body)
        # The SSE client moved into app.js with the six tabs; the page's job is
        # to load it.
        check("the page loads the app", 'src="/app.js"' in body)
        app_src = (ROOT / "benchmark" / "live" / "app.js").read_text(
            encoding="utf-8")
        check("the app opens the event stream",
              "new EventSource('/events')" in app_src)
    finally:
        srv.shutdown_all()


# ── [D] engine off the HTTP path, SSE coalesces ──────────────────────────────
def test_engine_and_coalescing():
    print("\n[D] the engine parses off the HTTP path; SSE coalesces")
    import json
    import urllib.request
    from benchmark.live.tail import ReplayTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    p = _tmp("phase48_engine.log")
    line = ("vehicle-1  | 10:00:%02d [INFO] ids_inference: [IDS] sender=attacker_01 "
            "class='dosAttack' stage1_prob=0.99 family='DoS_Sybil' family_conf=1.0\n")
    with open(p, "w", encoding="utf-8") as f:
        for i in range(30):
            f.write(line % i)

    calls = {"n": 0}

    def slow_analyse(text):
        calls["n"] += 1
        time.sleep(0.15)                       # stand-in for a real parse
        return {"verdict": {"total": calls["n"], "true_positives": 0,
                            "false_positives": 0, "precision": None},
                "blacklist": {"total": 0}, "receivers": 1, "n_attackers": 1}

    tail = ReplayTail(p, speed=0)
    eng = S.LiveEngine(tail, LiveState(mode="replay"),
                       AnalysisScheduler(interval_s=0.0),
                       analyse_fn=slow_analyse, poll_s=0.02)
    eng.start()
    srv = S.serve(eng, "127.0.0.1", 0)
    prt = srv.server_address[1]
    try:
        t0 = time.time()
        with urllib.request.urlopen(
                f"http://127.0.0.1:{prt}/api/state", timeout=5) as r:
            r.read()
        served_in = time.time() - t0
        check("/api/state answers while a parse is running",
              served_in < 0.15, f"{served_in:.3f}s — it blocked on the parse")

        # read a few SSE frames while parses keep completing
        req = urllib.request.Request(f"http://127.0.0.1:{prt}/events")
        seen, versions = 0, []
        with urllib.request.urlopen(req, timeout=10) as r:
            deadline = time.time() + 2.0
            buf = ""
            while time.time() < deadline and seen < 40:
                chunk = r.read(2048).decode("utf-8", "replace")
                if not chunk:
                    break
                buf += chunk
                while "\n\n" in buf:
                    frame, buf = buf.split("\n\n", 1)
                    if "event: state" in frame:
                        seen += 1
                        data = frame.split("data: ", 1)[1]
                        versions.append(json.loads(data)["engine"]["version"])
        check("state frames are delivered", seen >= 2, f"{seen} frames")
        check("versions never repeat — a frame per CHANGE, not per tick",
              len(versions) == len(set(versions)), f"{versions[:12]}")
        check("versions are strictly increasing — no backlog replayed",
              versions == sorted(versions), f"{versions[:12]}")
        # Every client gets ONE initial frame on connect, then one per change.
        check("no more than one frame per change, plus the initial",
              seen <= calls["n"] + 1, f"{seen} frames vs {calls['n']} parses")
    finally:
        srv.shutdown_all()
        eng.stop()


def test_coalescing_under_a_slow_client():
    print("\n[D2] a SLOW client gets the latest state, not a backlog")
    import json
    import urllib.request
    from benchmark.live.tail import LogTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    # A log that keeps growing, so parses keep completing.
    p = _tmp("phase48_coalesce.log")
    open(p, "w").close()
    parses = {"n": 0}

    def fast_analyse(text):
        parses["n"] += 1
        return {"verdict": {"total": parses["n"]}, "blacklist": {"total": 0}}

    eng = S.LiveEngine(LogTail(p), LiveState(mode="live"),
                       AnalysisScheduler(interval_s=0.0),
                       analyse_fn=fast_analyse, poll_s=0.01)
    srv = S.serve(eng, "127.0.0.1", 0)
    prt = srv.server_address[1]
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"vehicle-1  | 10:00:{i % 60:02d} [INFO] tick {i}\n")
            i += 1
            time.sleep(0.01)

    th = threading.Thread(target=writer, daemon=True)
    th.start()
    eng.start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{prt}/events")
        frames, versions = 0, []
        with urllib.request.urlopen(req, timeout=10) as r:
            deadline = time.time() + 2.0
            buf = ""
            while time.time() < deadline:
                time.sleep(0.4)                 # THE SLOW CLIENT
                chunk = r.read(8192).decode("utf-8", "replace")
                if not chunk:
                    break
                buf += chunk
                while "\n\n" in buf:
                    frame, buf = buf.split("\n\n", 1)
                    if "event: state" in frame:
                        frames += 1
                        versions.append(
                            json.loads(frame.split("data: ", 1)[1])
                            ["engine"]["version"])
        stop.set()
        check("many parses completed while the client dawdled",
              parses["n"] >= 10, f"{parses['n']} parses")
        check("the client received FAR fewer frames than parses",
              frames < parses["n"], f"{frames} frames vs {parses['n']} parses")
        check("no version arrived twice", len(versions) == len(set(versions)),
              f"{versions[:15]}")
        check("versions only move forward — history is never replayed",
              versions == sorted(versions), f"{versions[:15]}")
    finally:
        stop.set()
        srv.shutdown_all()
        eng.stop()


# ── [E] staleness ────────────────────────────────────────────────────────────
def test_staleness_reported():
    print("\n[E] staleness is reported, never hidden")
    from benchmark.live.tail import ReplayTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    p = _tmp("phase48_stale.log")
    with open(p, "w", encoding="utf-8") as f:
        f.write("vehicle-1  | 10:00:01 [INFO] hello\n")
    eng = S.LiveEngine(ReplayTail(p, speed=0), LiveState(mode="replay"),
                       AnalysisScheduler(interval_s=2.0),
                       analyse_fn=lambda t: {"verdict": {"total": 0},
                                             "blacklist": {"total": 0}})
    doc = eng.document()
    # Changed deliberately in H.110: before any data the feed is WAITING, which
    # is a startup condition, not a fault. STALE now means exactly one thing —
    # a feed the dashboard should be receiving and is not.
    check("before any parse the feed is WAITING, not STALE",
          doc["source"]["state"] == "waiting", str(doc["source"]))
    check("and waiting is not a fault", doc["stale"]["state"] is False)
    check("and the age is None, not zero",
          doc["stale"]["state_age_s"] is None, str(doc["stale"]))

    eng.tick()
    doc = eng.document()
    check("after a parse it is fresh", doc["stale"]["state"] is False)
    check("the limit is three intervals",
          doc["stale"]["state_limit_s"] == 6.0, str(doc["stale"]))

    # a degenerate interval must not pin the badge on permanently
    eng2 = S.LiveEngine(ReplayTail(p, speed=0), LiveState(mode="replay"),
                        AnalysisScheduler(interval_s=0.0),
                        analyse_fn=lambda t: {"verdict": {"total": 0},
                                              "blacklist": {"total": 0}})
    eng2.tick()
    d2 = eng2.document()
    check("a zero interval does not make the feed permanently stale",
          d2["stale"]["state"] is False and d2["stale"]["state_limit_s"] >= 5.0,
          str(d2["stale"]))
    check("positions are stale while no subscriber exists",
          d2["stale"]["positions"] is True)
    check("and the subscriber block says why",
          "no BSM subscriber" in str(d2["subscriber"].get("reason", "")),
          str(d2["subscriber"]))


# ── [F] replay pacing ────────────────────────────────────────────────────────
def test_replay_pacing():
    print("\n[F] replay pacing releases by the log's own clock")
    from benchmark.live.tail import ReplayTail

    p = _tmp("phase48_pace.log")
    with open(p, "w", encoding="utf-8") as f:
        for sec in (0, 1, 2, 9):
            f.write(f"vehicle-1  | 10:00:{sec:02d} [INFO] line at {sec}\n")

    now = {"t": 0.0}
    t = ReplayTail(p, speed=1.0, clock=lambda: now["t"])
    t.poll()
    check("at t=0 only the first second is released",
          t.text().count("\n") == 1, repr(t.text()))
    now["t"] = 2.0
    t.poll()
    check("at t=2 three lines are released",
          t.text().count("\n") == 3, repr(t.text()))
    check("the 9 s line is still held", "line at 9" not in t.text())
    now["t"] = 9.0
    t.poll()
    check("at t=9 everything is released", t.finished, f"{t.progress}")

    # speed multiplier
    now2 = {"t": 0.0}
    t2 = ReplayTail(p, speed=4.0, clock=lambda: now2["t"])
    t2.poll()
    now2["t"] = 0.5                                    # 0.5 s x4 = 2 s of log
    t2.poll()
    check("--speed multiplies the release rate",
          t2.text().count("\n") == 3, repr(t2.text()))

    check("speed=0 releases everything at once",
          ReplayTail(p, speed=0).__class__ is ReplayTail)
    t3 = ReplayTail(p, speed=0)
    t3.poll()
    check("speed=0 is instant", t3.finished)

    # pacing must not reorder. Compare like for like: the tail reads BYTES and
    # decodes, so a text-mode read (which rewrites line endings on Windows)
    # would differ for a reason that has nothing to do with ordering.
    src = open(p, "rb").read().decode("utf-8", errors="replace")
    t4 = ReplayTail(p, speed=0)
    t4.poll()
    check("replayed text is the source, unreordered", t4.text() == src,
          f"{len(t4.text())} vs {len(src)} chars")
    check("ReplayTail and LogTail decode identically",
          _logtail_text(p) == t4.text())

    # "The tail does not order anything" is a property of its OUTPUT, not of
    # which functions it calls. Pacing legitimately sorts an admission
    # schedule; what must never happen is the emitted text being reordered.
    check("emitted text is always a SUBSEQUENCE of the file, in file order",
          _is_subsequence_in_file_order(p, [0.0, 1.0, 2.0, 9.0]))
    code = _code_only(ROOT / "benchmark" / "live" / "tail.py")
    check("no sort is applied to the LINES themselves",
          "sorted(self._lines" not in code and "self._lines.sort" not in code,
          "that would be a second ordering implementation")


def _is_subsequence_in_file_order(path, times):
    """At each release point, the emitted lines must appear in file order."""
    from benchmark.live.tail import ReplayTail
    src_lines = open(path, "rb").read().decode("utf-8", "replace").splitlines()
    now = {"t": 0.0}
    t = ReplayTail(path, speed=1.0, clock=lambda: now["t"])
    for when in times:
        now["t"] = when
        t.poll()
        got = t.text().splitlines()
        i = 0
        for line in got:                       # walk the file forwards only
            while i < len(src_lines) and src_lines[i] != line:
                i += 1
            if i >= len(src_lines):
                return False
            i += 1
    return True


def test_block_shaped_pacing():
    print("\n[G] pacing works on a container-BLOCKED capture (the H.61 shape)")
    from benchmark.live.tail import ReplayTail

    # Exactly the shape `docker compose logs` produces: each container's whole
    # stream, one block after another, so timestamps RESTART at every block.
    p = _tmp("phase48_blocked.log")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for c in ("attacker-1", "vehicle-1", "vehicle-2"):
            for sec in range(0, 60, 2):
                f.write(f"{c}  | 10:{sec // 60:02d}:{sec % 60:02d} [INFO] {c} at {sec}\n")

    now = {"t": 0.0}
    t = ReplayTail(p, speed=1.0, clock=lambda: now["t"])
    prog = []
    for when in (0, 15, 30, 45, 58):
        now["t"] = float(when)
        t.poll()
        prog.append(round(t.progress, 3))

    check("progress advances across the WHOLE file, not one block",
          prog[1] > 0.15, f"at t=15 progress was {prog[1]:.2f} — the pre-fix "
                          f"defect paced one container and dumped the rest")
    check("progress is monotonic", prog == sorted(prog), f"{prog}")
    check("all three containers appear early, not just the first",
          len({ln.split("|")[0].strip()
               for ln in t.text().splitlines()}) == 3,
          "a blocked capture must interleave by time")
    check("it finishes", t.finished or prog[-1] > 0.95, f"{prog}")

    # the pre-fix signature: a huge jump at the very end
    jumps = [prog[i + 1] - prog[i] for i in range(len(prog) - 1)]
    check("no single step releases most of the file",
          max(jumps) < 0.6, f"steps {[round(j, 2) for j in jumps]}")


# ═════════════════════════ MILESTONE 3 — the six tabs ════════════════════════
LIVE = ROOT / "benchmark" / "live"


def _asset(name):
    return (LIVE / name).read_text(encoding="utf-8")


# ── [8] no recall gauge ──────────────────────────────────────────────────────
def test_no_recall_gauge():
    print("\n[8] runtime recall is not derivable, so it is rendered NOWHERE")
    app, page = _asset("app.js"), _asset("page.html")

    # The rule is about READING the field, not about the word: the page is
    # required to EXPLAIN that recall is not derivable, so banning the word
    # outright would forbid the explanation.
    for token in (".recall", "['recall']", '["recall"]', "recall:"):
        check(f"app.js never reads {token}", token not in app,
              "a recall value must not reach a panel")
    check("no recall tile is built",
          "tile('recall'" not in app and 'tile("recall"' not in app)
    check("the page explains WHY instead",
          "recall is not derivable" in page.lower())

    if SMOKE.exists():
        r = A.analyse(io.open(SMOKE, encoding="utf-8", errors="replace").read())
        check("the analyser itself reports recall as None",
              r["verdict"]["recall"] is None, str(r["verdict"]["recall"]))


# ── [9] Krum validity never alone ────────────────────────────────────────────
def test_krum_validity_never_alone():
    print("\n[9] Krum validity is never rendered without its breakdown")
    app = _asset("app.js")
    fl = app.split("function renderFL", 1)[1].split("\n  // ──", 1)[0]

    for w in ("tied", "degenerate", "vacuous", "valid"):
        check(f"the FL panel names '{w}'", w in fl)
    check("the validity fraction appears only in the FL panel",
          app.count("krum_valid_fraction") == 1, "it must not reach a tile")
    check("and inside the panel it sits in the breakdown table",
          "krum_valid_fraction" in fl.split("table($('fl-table')", 1)[1]
          if "table($('fl-table')" in fl else False)
    check("no tile is built from the validity fraction",
          "tile('valid" not in fl and "krum_valid_fraction)" not in
          fl.split("$('fl-tiles')", 1)[1].split("].join", 1)[0])

    page = _asset("page.html")
    check("the page states the four outcomes are different failures",
          "never rolled into one" in page)
    check("and states Krum's structural limits",
          "f+2" in page or "(n−2)/2" in page)


# ── [10] Sybil is labelled and never aggregated ──────────────────────────────
def test_sybil_labelled_not_aggregated():
    print("\n[10] the Sybil panel is mode-labelled and summed into nothing")
    app, page = _asset("app.js"), _asset("page.html")
    check("a Sybil mode label element exists", 'id="sybil-mode"' in page)
    check("the label is set from the run", "sybil-mode" in app)
    check("both modes are distinguishable",
          "multi-identity" in app and "single-identity" in app)
    check("the panel states it is excluded from aggregates",
          "Excluded from every aggregate" in app)
    check("the page says the two experiments are never combined",
          "never summed" in page.lower() or "never combined" in app.lower())

    # structural: the Sybil class is read out on its own, never added up
    syb = app.split("const syb =", 1)[1].split("table($('co-table')", 1)[0]
    check("the Sybil block performs no addition", "+=" not in syb
          and "reduce(" not in syb, "it must be reported, not accumulated")


# ── [17] status colours only in status roles ─────────────────────────────────
def test_status_colours_reserved():
    print("\n[17] status hues appear only in status roles")
    css_, app = _asset("style.css"), _asset("app.js")

    STATUS = {"#0ca30c": "good", "#fab219": "warning",
              "#ec835a": "serious", "#d03b3b": "critical"}
    SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100",
              "#3987e5", "#d95926", "#199e70", "#c98500"]

    for hexv, role in STATUS.items():
        for line in css_.splitlines():
            if hexv in line.lower():
                check(f"{hexv} ({role}) is bound only to a status token",
                      "--" + role in line, line.strip())
    for hexv in SERIES:
        check(f"series hex {hexv} is not bound to a status token",
              not any(("--" + r) in ln and hexv in ln.lower()
                      for r in STATUS.values() for ln in css_.splitlines()))

    # A series can no longer be painted a status colour even by accident.
    # Assert on the CODE that would expose one — `css('--good')` — not on the
    # word: theme() carries a comment explaining the absence, and a word-match
    # reads that comment as a violation. Third occurrence of this trap in this
    # project (test_phase47, check [6], here); the lesson is the same each time.
    for r in ("good", "warning", "serious", "critical"):
        for form in (f"css('--{r}')", f'css("--{r}")'):
            check(f"the chart theme never reads {form}", form not in app,
                  "status must not be reachable from a series")
    check("no chart reads a status token",
          "t.good" not in app and "t.warning" not in app
          and "t.critical" not in app)

    # status hues live on state pills only
    check("status classes are pill modifiers", ".pill.ok" in css_
          and ".pill.bad" in css_)


# ── [P] the validated palette is the one that shipped ────────────────────────
def test_palette_is_the_validated_one():
    print("\n[P] the shipped palette is the validated one, in fixed order")
    css_ = _asset("style.css")
    light = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
    dark = ["#3987e5", "#d95926", "#199e70", "#c98500"]
    for i, h in enumerate(light, 1):
        check(f"light slot {i} is {h}", f"--s{i}: {h}" in css_)
    for i, h in enumerate(dark, 1):
        check(f"dark slot {i} is {h}", css_.count(f"--s{i}: {h}") >= 2,
              "dark values must be declared under BOTH the media query and "
              "the data-theme scope, or the toggle cannot win both ways")
    check("dark is declared under prefers-color-scheme",
          "prefers-color-scheme: dark" in css_)
    check("and under an explicit data-theme", '[data-theme="dark"]' in css_)
    check("the light stamp can beat OS dark",
          ':not([data-theme="light"])' in css_)
    check("gridlines are solid, never dashed",
          "type: 'solid'" in _asset("app.js") and "dashed" not in _asset("app.js"))


# ── [S] the static surface ───────────────────────────────────────────────────
def test_static_surface():
    print("\n[S] assets are served, and only the right ones")
    import urllib.error
    import urllib.request
    from benchmark.live.tail import ReplayTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    p = _tmp("phase48_static.log")
    with open(p, "w", encoding="utf-8") as f:
        f.write("vehicle-1  | 10:00:01 [INFO] hello\n")
    eng = S.LiveEngine(ReplayTail(p, speed=0), LiveState(mode="replay"),
                       AnalysisScheduler(interval_s=0.0),
                       analyse_fn=lambda t: {"verdict": {"total": 0},
                                             "blacklist": {"total": 0}})
    eng.tick()
    srv = S.serve(eng, "127.0.0.1", 0)
    prt = srv.server_address[1]
    try:
        for path, needle in (("/", "V2V live"), ("/style.css", "--s1"),
                             ("/app.js", "renderOverview"),
                             ("/map.js", "LiveMap"),
                             ("/vendor/echarts.min.js", None)):
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{prt}{path}", timeout=10) as r:
                body = r.read()
            check(f"{path} is served", r.status == 200 and (
                needle is None or needle.encode() in body))

        for bad, why in (("/../../CLAUDE.md", "traversal"),
                         ("/serve.py", "source"),
                         ("/vendor/../serve.py", "traversal via vendor")):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{prt}{bad}", timeout=5)
                check(f"{why} is refused", False, f"{bad} was SERVED")
            except urllib.error.HTTPError as e:
                check(f"{why} is refused ({bad})", e.code in (403, 404),
                      str(e.code))
    finally:
        srv.shutdown_all()

    # the vendored library is committed, not linked
    page = _asset("page.html")
    check("no CDN reference anywhere in the page",
          "http://" not in page and "https://" not in page,
          "the fleet machine may be offline")
    check("echarts is vendored", (LIVE / "vendor" / "echarts.min.js").exists())
    check("its version and licence are recorded",
          (LIVE / "vendor" / "VENDOR.json").exists())


# ── [T] tabs and forms ───────────────────────────────────────────────────────
def test_tabs_and_forms():
    print("\n[T] seven tabs, and no dual-axis anywhere")
    page, app = _asset("page.html"), _asset("app.js")
    tabs = re.findall(r'data-tab="(\w+)"', page)
    # SEVEN since H.122. The count is pinned rather than left open because a
    # tab added without a renderer, or a renderer without a section, renders a
    # blank panel that looks like a fleet with nothing to report.
    check("exactly seven tabs", len(tabs) == 7, str(tabs))
    check("all seven are the specified ones",
          set(tabs) == {"overview", "detection", "fl", "crypto", "fleet",
                        "conseq", "attacker"}, str(tabs))
    for t in set(tabs):
        check(f"tab '{t}' has a section", f'id="tab-{t}"' in page)
        check(f"tab '{t}' has a renderer", f"{t}:" in app.split(
            "const RENDER", 1)[1].split("};", 1)[0])

    # one axis per plot: ECharts takes an ARRAY for a second y-axis
    check("no plot declares two y-axes",
          "yAxis: [" not in app, "a dual-axis chart invents a correlation")
    check("the two-scale case is two panels sharing a category axis",
          "fleet-tp" in app and "fleet-busy" in app)
    check("the run header is always present", 'id="runbar"' in page)

    # H.111 — a real run rendered "18.367702702702704 ms" on a chart label.
    # Chart labels carry a fixed precision; the exact value stays in the
    # tooltip and the table.
    check("no chart label prints a raw float",
          "p.value + ' ms'" not in app and "p.value + 'ms'" not in app,
          "a raw float label is unreadable at chart size")
    check("stage costs are fixed-precision", "toFixed(1) + ' ms'" in app)
    check("a rate helper exists so counts and rates never share a format",
          "const rate =" in app)
    check("the per-class table routes rates through it",
          "rate(pc[n].detection_rate)" in app)
    check("the operating point in force is shown with its source",
          "threshold_source" in app)
    check("the artifact's own threshold is stated too — both points visible",
          "0.9681" in page and "0.9950" in page)

# ── [H] a finished replay is DONE, not stale ─────────────────────────────────
def test_finished_is_not_stale():
    print("\n[H] a completed replay is FINISHED, never a fault")
    from benchmark.live.tail import ReplayTail, LogTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    stub = lambda t: {"verdict": {"total": 1}, "blacklist": {"total": 0}}

    p = _tmp("phase48_finish.log")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for i in range(5):
            f.write("vehicle-1  | 10:00:0%d [INFO] line %d\n" % (i, i))

    eng = S.LiveEngine(ReplayTail(p, speed=0), LiveState(mode="replay"),
                       AnalysisScheduler(interval_s=0.0), analyse_fn=stub)
    check("not settled before anything is read", not eng.settled())

    eng.tail.poll()
    check("finished but UNPARSED is not settled", not eng.settled(),
          "the final chunk is still real work")

    eng.tick()
    check("settled once the source is exhausted AND parsed", eng.settled())

    d = eng.document()
    check("the document reports settled", d["stale"]["settled"] is True)
    check("a settled replay is NOT stale", d["stale"]["state"] is False,
          "a fault badge on a successful finish trains the operator to "
          "ignore the badge")
    check("the engine block carries it too", d["engine"]["settled"] is True)

    # completion must not decay back into a fault after a long idle
    real = eng.state._clock
    eng.state._clock = lambda: real() + 3600
    check("still not stale an hour later",
          eng.document()["stale"]["state"] is False)
    eng.state._clock = real

    # a LIVE feed that goes quiet IS still a fault — only FINISHED is exempt
    q = _tmp("phase48_livequiet.log")
    with open(q, "w", encoding="utf-8") as f:
        f.write("vehicle-1  | 10:00:01 [INFO] hi\n")
    eng2 = S.LiveEngine(LogTail(q), LiveState(mode="live"),
                        AnalysisScheduler(interval_s=1.0), analyse_fn=stub)
    eng2.tick()
    real2 = eng2.state._clock
    eng2.state._clock = lambda: real2() + 60
    # SEMANTICS CHANGED IN H.110, deliberately. A live feed gone quiet is the
    # run ENDING, not the dashboard losing a feed — that was the reported
    # defect. STALE is now reserved for data pending against a frozen analysis.
    eng2.last_growth_at = time.time() - 3600
    check("a LIVE feed gone quiet reads ENDED, not stale",
          eng2.source_state()["state"] == "ended", str(eng2.source_state()))
    check("and is not flagged as a fault",
          eng2.document()["stale"]["state"] is False)
    eng2.state._clock = real2

    # The badge must reach FINISHED before any fault branch. Branch ORDERING
    # across all five states is checked exhaustively in [N]; here we only
    # assert the completed-replay case this test is about.
    app = _asset("app.js")
    seg = app.split("const b = $('badge-state');", 1)[1][:900]
    check("the page has a FINISHED state", "FINISHED" in seg)
    check("it is decided before the stale branch",
          seg.index("FINISHED") < seg.index("STALE"),
          "a finished run must not fall through to the fault branch")
    # Assert the CODE LINE. Slicing around the word "FINISHED" hit the COMMENT
    # that explains the rule — fifth occurrence of that trap in this project.
    lines = [ln.strip() for ln in app.splitlines()
             if "'FINISHED'" in ln and "textContent" in ln]
    check("exactly one line sets the FINISHED badge", len(lines) == 1,
          str(lines))
    check("and it is on a neutral pill, never the fault pill",
          "pill neutral" in lines[0] and "pill bad" not in lines[0],
          lines[0] if lines else "")


# ── [I] a replay is a bounded job and ends ───────────────────────────────────
def test_replay_exits_when_done():
    print("\n[I] a replay exits when the work is done")
    import subprocess
    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return
    t0 = time.time()
    r = subprocess.run(
        [sys.executable, str(ROOT / "benchmark" / "live" / "serve.py"),
         "--log", str(SMOKE), "--speed", "0", "--interval", "0",
         "--port", "8123", "--exit-when-done"],
        capture_output=True, text=True, timeout=180, cwd=str(ROOT))
    el = time.time() - t0
    check("it exits on its own", r.returncode == 0, r.stderr[-300:])
    check("without needing an interrupt", el < 120, "%.1fs" % el)
    check("and prints the final summary", "replay complete" in r.stdout,
          "exiting must not lose the result")
    for token in ("verdicts", "precision", "krum rounds"):
        check("the summary reports %s" % token, token in r.stdout)
    check("the summary carries the analyser's own total",
          "5250" in r.stdout, r.stdout[-300:])
    src = _asset("serve.py")
    check("--exit-when-done exists for scripted use", "--exit-when-done" in src)
    check("the DEFAULT holds the final state open",
          "if args.exit_when_done:" in src and "break" in src,
          "a person reading the page must not lose it on completion")
    check("and the default says so on the console",
          "held open" in src or "Ctrl-C when you are done" in src)

# ── [J] the final frame reaches the client ───────────────────────────────────
def test_final_frame_reaches_the_client():
    print("\n[J] a client is never left holding a superseded state")
    import json as _json
    import subprocess
    import threading as _th
    import urllib.request
    if not SMOKE.exists():
        check("smoke log present", False, "missing")
        return

    frames = []
    SEP = "\n\n"

    def reader():
        # RETRY the connect instead of relying on a fixed sleep. The replay runs
        # at speed 2000 and exits when done, so a one-second wait before
        # connecting was a race against the whole run finishing: it lost about
        # one time in eight, and the failure looked like the server had dropped
        # its final frame. Retrying makes the test measure the flush, which is
        # what it is for, rather than the scheduler.
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                urllib.request.urlopen("http://127.0.0.1:8137/api/state",
                                       timeout=2).read(1)
                break
            except Exception:
                time.sleep(0.05)
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:8137/events", timeout=60) as r:
                buf = ""
                while True:
                    c = r.read(4096).decode("utf-8", "replace")
                    if not c:
                        break
                    buf += c
                    while SEP in buf:
                        fr, buf = buf.split(SEP, 1)
                        if "event: state" in fr:
                            frames.append(_json.loads(fr.split("data: ", 1)[1]))
        except Exception:
            pass

    p = subprocess.Popen(
        [sys.executable, str(ROOT / "benchmark" / "live" / "serve.py"),
         # Speed 50, not 2000. This test is about the FINAL FLUSH — that a
         # client is never left holding a state about to change — and at 2000
         # the whole 600 s replay finished in under a second, before any reader
         # could attach. It then failed about one run in eight, looking like a
         # dropped final frame when it was a race the test could not win. 50x
         # is ~12 s of wall clock and cannot outrun the connect.
         "--log", str(SMOKE), "--speed", "50", "--interval", "1",
         "--port", "8137", "--exit-when-done"],
        stdout=subprocess.PIPE, text=True, cwd=str(ROOT))
    # Started IMMEDIATELY; the reader waits for the port itself.
    th = _th.Thread(target=reader, daemon=True)
    th.start()
    p.communicate(timeout=150)
    th.join(timeout=10)

    check("the client received frames", len(frames) >= 1, str(len(frames)))
    if not frames:
        return
    last = frames[-1]
    a = last.get("analysis") or {}
    got = (a.get("verdict") or {}).get("total")
    check("its LAST frame carries the final analysis", got == 5250,
          "%s — without the shutdown flush this was null" % got)
    check("and reports settled", last.get("stale", {}).get("settled") is True)

    src = _asset("server.py")
    check("the SSE loop flushes on shutdown",
          "stopping" in src and "final frame" in src.lower())


# ═══════════════════ MILESTONE 4 — subscriber and map ═══════════════════════
BSM_PAYLOAD = {
    "sendTime_ns": 1.0, "sender_id": "vehicle_07", "sender_alias": 3,
    "messageID": 42, "sender_pos_x": 1234.5, "sender_pos_y": 6789.0,
    "sender_pos_z": 0.5, "sender_pos_noise_x": 0.0, "sender_pos_noise_y": 0.0,
    "sender_pos_noise_z": 0.0, "sender_spd": 22.4, "sender_spd_noise": 0.0,
    "sender_acl": 0.1, "sender_acl_noise": 0.0, "sender_hed": 1.57,
    "sender_hed_noise": 0.0, "sender_drivers_profile": "normal",
    "sender_distance_to_road_edge": 1.2,
}

_SIGNER = '''
import sys, json
sys.path.insert(0, %r); sys.path.insert(0, %r); sys.path.insert(0, %r)
import crypto_switch as C
msg = json.loads(sys.argv[1])
out = {"normal": C.sign_and_encrypt(dict(msg), "normal"),
       "secure": C.sign_and_encrypt(dict(msg), "secure")}
tam = C.sign_and_encrypt(dict(msg), "normal"); tam["payload"] = "00" * 40
out["tampered"] = tam
bad = C.sign_and_encrypt(dict(msg), "normal"); bad["sig"] = "11" * 40
out["forged"] = bad
print(json.dumps(out))
'''


def _sign_elsewhere():
    """Produce real payloads in a SEPARATE process.

    Signing mints an identity, which is precisely what the dashboard process
    must never do — so the sender side cannot share this interpreter or check
    [11] would be testing a process that had already broken the rule.
    """
    import json
    import subprocess
    code = _SIGNER % (str(ROOT), str(ROOT / "vehicle"), str(ROOT / "common"))
    r = subprocess.run([sys.executable, "-c", code, json.dumps(BSM_PAYLOAD)],
                       capture_output=True, text=True, timeout=180,
                       cwd=str(ROOT))
    if r.returncode != 0:
        return None, r.stderr[-300:]
    return json.loads(r.stdout), None


# ── [11] the subscriber cannot publish ───────────────────────────────────────
def test_subscriber_is_read_only():
    print("\n[11] the subscriber cannot publish — structurally, not by policy")
    import ast as _ast
    src = (ROOT / "benchmark" / "live" / "bsm_sub.py").read_text(
        encoding="utf-8")
    tree = _ast.parse(src)

    # AST, not grep: the module docstring explains that it never publishes, and
    # a text search reads that sentence as the violation. Same trap as
    # test_phase47 and checks [6] and [17] here — four occurrences now.
    # Banned verbs must be Redis-SPECIFIC. An earlier version included `set`
    # and caught `threading.Event.set()` — a guard that flags the stdlib is a
    # guard that gets loosened, which is how the real rule gets lost.
    BANNED = ("publish", "lpush", "rpush", "xadd", "hset", "delete", "flushdb",
              "flushall", "spublish")
    calls = [getattr(n.func, "attr", None) for n in _ast.walk(tree)
             if isinstance(n, _ast.Call)
             and getattr(n.func, "attr", None) in BANNED]
    check("no Redis write verb anywhere in the module", not calls,
          f"found {calls}")

    # Stronger and more specific: whatever the redis client is bound to may
    # only ever be asked for a pubsub. Anything else is a write surface.
    client_names = set()
    for n in _ast.walk(tree):
        if isinstance(n, _ast.Assign) and isinstance(n.value, _ast.Call):
            f = n.value.func
            if getattr(f, "attr", None) == "Redis":
                for tgt in n.targets:
                    if isinstance(tgt, _ast.Name):
                        client_names.add(tgt.id)
    used = sorted({getattr(n.func, "attr", None) for n in _ast.walk(tree)
                   if isinstance(n, _ast.Call)
                   and isinstance(getattr(n.func, "value", None), _ast.Name)
                   and n.func.value.id in client_names})
    check("a redis client is created", bool(client_names), str(client_names))
    # An explicit allowlist, not "anything goes": `ping` is a read-only health
    # probe the failure-reporting path needs, `pubsub` is the tap itself.
    # Anything else on this client would be a write surface.
    READ_ONLY = {"pubsub", "ping"}
    check("and is used ONLY for read-only calls",
          set(used) <= READ_ONLY, f"{used} — outside {sorted(READ_ONLY)}")
    check("the tap itself is opened", "pubsub" in used, str(used))

    check("the word appears only in prose", "publish" in src.lower(),
          "the module should SAY it cannot publish")

    # and the runtime guard
    from benchmark.live import bsm_sub as B
    B.install_key_subset()
    B.assert_read_only()
    check("assert_read_only passes on a fresh process", True)

    import crypto_switch
    crypto_switch._identity_cache["ecdsa"] = (b"x", None)
    try:
        B.assert_read_only()
        caught = False
    except AssertionError:
        caught = True
    finally:
        crypto_switch._identity_cache.pop("ecdsa", None)
    check("and FAILS if an identity is ever minted", caught,
          "the guard must be able to fire")


# ── [12] the key subset withholds the federated pair ─────────────────────────
def test_key_subset_excludes_fl():
    print("\n[12] the key subset holds the BSM pairs and withholds the FL pair")
    from benchmark.live import bsm_sub as B
    d = B.install_key_subset()
    names = sorted(p.name for p in d.iterdir())

    check("the subset exists", d.is_dir(), str(d))
    check("it holds exactly the six BSM files",
          names == sorted(B.BSM_KEY_FILES), str(names))
    check("no fl_ file is present",
          not [n for n in names if n.startswith("fl_")], str(names))

    source = ROOT / "common" / "network_keys"
    fl = sorted(p.name for p in source.iterdir() if p.name.startswith("fl_"))
    check("the source really does hold FL keys to withhold", len(fl) >= 2,
          str(fl))
    for n in fl:
        check(f"{n} was NOT copied", n not in names)

    check("the allowlist is explicit, not a wildcard",
          len(B.BSM_KEY_FILES) == 6 and all("fl_" not in f
                                            for f in B.BSM_KEY_FILES))


# ── [13] FL decryption fails under the subset ────────────────────────────────
def test_fl_channel_is_unreachable():
    print("\n[13] a weight update cannot be decrypted in this process")
    from benchmark.live import bsm_sub as B
    B.install_key_subset()

    import fl_crypto
    for fn in ("_load_ecdh_network_keys", "_load_kyber_network_keys"):
        try:
            getattr(fl_crypto, fn)()
            ok = False
            detail = "it SUCCEEDED — the FL channel is reachable"
        except FileNotFoundError as e:
            ok = True
            detail = str(e)[:60]
        except Exception as e:
            ok = True
            detail = type(e).__name__
        check(f"fl_crypto.{fn} fails loudly", ok, detail)

    # both resolvers must point at the subset, or the confinement is partial
    import crypto_switch
    check("crypto_switch resolves to the subset",
          crypto_switch._network_keys_dir() == B.keys_dir())
    check("fl_crypto resolves to the SAME subset",
          fl_crypto._network_keys_dir() == B.keys_dir(),
          "patching one resolver leaves the other reachable")


# ── [K] the decrypt path, against real signed traffic ────────────────────────
def test_subscriber_decrypts_real_traffic():
    print("\n[K] real signed BSMs decrypt; tampered and forged are rejected")
    import json
    payloads, err = _sign_elsewhere()
    if payloads is None:
        check("signer subprocess ran", False, err)
        return

    from benchmark.live import bsm_sub as B
    B.install_key_subset()
    sub = B.BsmSubscriber(clock=lambda: 1000.0)

    check("a normal-mode BSM decrypts",
          sub.handle_payload(json.dumps(payloads["normal"])))
    check("a secure-mode BSM decrypts",
          sub.handle_payload(json.dumps(payloads["secure"])))
    check("a TAMPERED payload is rejected",
          not sub.handle_payload(json.dumps(payloads["tampered"])))
    check("a FORGED signature is rejected",
          not sub.handle_payload(json.dumps(payloads["forged"])))
    check("garbage is rejected without raising",
          not sub.handle_payload("not json"))

    s = sub.snapshot()
    check("verified are counted", s["verified"] == 2, str(s))
    check("failures are COUNTED, never silently dropped", s["failed"] == 3,
          str(s) + " — a failed verify is the signal something is forging")

    pos = sub.positions()
    check("the sender appears once", list(pos) == ["vehicle_07"], str(list(pos)))
    p = pos["vehicle_07"]
    check("its CLAIMED position is recorded",
          p["x"] == 1234.5 and p["y"] == 6789.0, str(p)[:90])
    check("heading and speed travel with it",
          p["hdg"] == 1.57 and p["spd"] == 22.4)
    check("the trail is populated", len(p["trail"]) == 2, str(p["trail"]))
    B.assert_read_only()
    check("still no signing identity after decrypting", True)


# ── [L] the LRU bound ────────────────────────────────────────────────────────
def test_subscriber_is_bounded():
    print("\n[L] the position table is bounded and evictions are counted")
    from benchmark.live import bsm_sub as B
    sub = B.BsmSubscriber(max_senders_=3, clock=lambda: 500.0)
    for i in range(6):
        sub._record({"sender_id": f"v{i}", "sender_pos_x": float(i),
                     "sender_pos_y": 0.0, "sender_hed": 0.0,
                     "sender_spd": 1.0, "messageID": i}, b"\x01", "normal")
    check("the table is capped", len(sub.positions()) == 3,
          str(list(sub.positions())))
    check("evictions are counted, not silent",
          sub.snapshot()["lru_evicted"] == 3, str(sub.snapshot()))
    check("the OLDEST were evicted",
          sorted(sub.positions()) == ["v3", "v4", "v5"],
          str(sorted(sub.positions())))


# ── [16] the map states what it cannot draw ──────────────────────────────────
def test_map_states_its_absences():
    print("\n[16] the map reports absences instead of rendering silently")
    m = _asset("map.js")

    check("an empty map gives a REASON", "this is why" in m)
    check("it names the log-carries-no-positions fact", "H.105.1" in m
          or "carry no position data" in m)
    check("the missing road underlay is stated, not silently omitted",
          "No road underlay" in m, "a bare grid must not pass for the map")
    check("positions are labelled CLAIMED", "claimed by the sender" in m)
    check("it refuses the dataset fallback",
          "not fall back" in m and "route" in m)

    # the forbidden feature must stay forbidden
    check("no claimed-versus-actual leash is drawn",
          "leash" in m.lower() and "cannot be drawn" in m,
          "§8 forbids it: the dataset publishes no ground truth")
    check("the M1/M2 one-canvas-per-scenario rule is recorded",
          "scenario" in m and ("M1/M2" in m or "small multiples" in m))

    # status hues appear here, and here they ARE a status role
    check("verdict state uses the status palette",
          "--good" in m and "--critical" in m)
    check("with a labelled legend, never colour alone",
          "clean" in m and "blacklisted" in m)
    check("the jump threshold is justified by a measurement",
          "H.55" in m)


# ── [M] a failed subscriber says so ──────────────────────────────────────────
def test_subscriber_reports_failure_honestly():
    print("\n[M] a subscriber that cannot connect says so, and KEEPS TRYING")
    from benchmark.live import bsm_sub as B
    B.install_key_subset()

    sub = B.BsmSubscriber(host="127.0.0.1", port=6399)   # nothing listening
    check("before start the reason is 'not started'",
          sub.snapshot()["reason"] == "not started")

    sub.start()
    time.sleep(6)
    s = sub.snapshot()

    # H.124 CHANGED THIS CONTRACT. It used to require the thread to EXIT after
    # one failed attempt, on the reasoning that a silent retry made the panel
    # show a reason that was untrue. The reasoning was right about the failure
    # and wrong about the remedy — what matters is that `connected` is never
    # true while disconnected, not that the thread dies. Measured cost of the
    # old behaviour: the dashboard is started BEFORE the fleet, so a build-long
    # gap killed the subscriber and the map stayed empty for an entire run
    # while Redis was up for almost all of it. The detector validation also
    # tears the stack down BETWEEN CELLS, so the broker dies and returns by
    # design.
    check("the thread keeps trying rather than dying on the first failure",
          sub._thread.is_alive(), "it gave up — the map cannot recover")
    check("connected stays false while it cannot reach the broker",
          s["connected"] is False)
    check("and the reason names the attempt, so a retry is never silent",
          "attempt" in s["reason"], s["reason"])
    # Either wording is honest — "connecting to X (attempt n)" while an attempt
    # is in flight, "no broker at X ... retrying in Ns" between them. What must
    # never be absent is the endpoint it is failing to reach.
    check("the reason names the broker it could not reach",
          "6399" in s["reason"], s["reason"])
    check("and it is no longer the misleading 'not started'",
          s["reason"] != "not started",
          "an unreachable subscriber must not look like an unstarted one")

    sub.stop()
    sub._thread.join(timeout=20)
    # A stop must not have to outlast a backoff, so the wait is on the stop
    # event and never a sleep().
    check("stop() ends it promptly even mid-backoff",
          not sub._thread.is_alive(), "stop had to wait out the backoff")

    # And it RECOVERS. This is the property the whole change exists for, so it
    # is exercised rather than assumed: the client fails twice, then works.
    class _PS:
        def subscribe(self, *_a): pass
        def get_message(self, timeout=0): time.sleep(0.05); return None
        def close(self): pass

    class _OK:
        def ping(self): pass
        def pubsub(self, **_k): return _PS()

    calls = {"n": 0}

    def _flaky(*_a, **_k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("refused")
        return _OK()

    # bsm_sub imports redis INSIDE _run() (it degrades with an actionable
    # message when the package is absent — H.110), so the patch goes on the
    # module in sys.modules, which is what that import will resolve to.
    import redis as _redis_mod
    real = _redis_mod.Redis
    _redis_mod.Redis = _flaky
    try:
        s2 = B.BsmSubscriber(host="127.0.0.1", port=6399)
        s2.start()
        deadline = time.time() + 25
        while time.time() < deadline and not s2.snapshot()["connected"]:
            time.sleep(0.25)
        snap = s2.snapshot()
        check("it reconnects once the broker appears", snap["connected"] is True,
              snap["reason"])
        check("and counts how many attempts that took",
              snap.get("reconnects", 0) >= 2, str(snap.get("reconnects")))
        s2.stop(); s2._thread.join(timeout=20)
    finally:
        _redis_mod.Redis = real

    # the fix that made this possible
    src = _asset("bsm_sub.py")
    check("retries are disabled on purpose", "NoBackoff" in src
          and "Retry(" in src)
    # The REASON must stay in the code, not just the flag. H.124 rewrote this
    # block, and the phrase moved with it: per-attempt retries stay off because
    # the library's own retry blocks inside ping(), which would hide this
    # loop's countable wait inside an opaque one.
    check("with the reason recorded in the code",
          "blocks inside ping()" in src)
    check("and the reconnect loop's own reason is recorded too",
          "tears the stack" in src or "does not exist yet" in src)

    sub.stop()
    B.assert_read_only()
    check("a failed subscriber still minted no identity", True)


# ── [N] LIVE / ENDED / STALE are told apart ──────────────────────────────────
def test_source_state_machine():
    print("\n[N] a stopped fleet reads ENDED, not STALE")
    from benchmark.live.tail import LogTail
    from benchmark.live.state import LiveState, AnalysisScheduler
    from benchmark.live import server as S

    stub = lambda t: {"verdict": {"total": 1}, "blacklist": {"total": 0}}
    p = _tmp("phase48_srcstate.log")
    with open(p, "w", encoding="utf-8") as f:
        f.write("vehicle-1  | 10:00:01 [INFO] hello\n")

    eng = S.LiveEngine(LogTail(p), LiveState(mode="live"),
                       AnalysisScheduler(interval_s=1.0), analyse_fn=stub)

    check("before any data the feed is WAITING",
          eng.source_state()["state"] == "waiting",
          str(eng.source_state()))
    check("and waiting is not reported as stale",
          eng.document()["stale"]["state"] is False)

    eng.tick()
    check("a growing log is LIVE", eng.source_state()["state"] == "live",
          str(eng.source_state()))
    check("live is not stale", eng.document()["stale"]["state"] is False)

    # THE REPORTED CASE: containers stopped, so the log stops growing.
    eng.last_growth_at = time.time() - 3600
    src = eng.source_state()
    check("a log quiet for an hour reads ENDED", src["state"] == "ended",
          str(src))
    check("ENDED is NOT reported as stale",
          eng.document()["stale"]["state"] is False,
          "this is the defect from the first live run")
    check("the document exposes ended", eng.document()["stale"]["ended"] is True)
    check("and the reason says the run stopped",
          "stopped" in src["reason"], src["reason"])
    check("with no subscriber it admits it cannot tell the cases apart",
          "cannot be told apart" in src["reason"], src["reason"])

    # With a subscriber still hearing broadcasts, a quiet log IS a fault.
    class FakeSub:
        def __init__(self, age):
            self.age = age
        def positions(self):
            return {}
        def snapshot(self):
            return {"connected": True, "verified": 9, "failed": 0,
                    "dropped": 0, "lru_evicted": 0,
                    "last_message_age_s": self.age, "reason": "subscribed"}

    eng2 = S.LiveEngine(LogTail(p), LiveState(mode="live"),
                        AnalysisScheduler(interval_s=1.0), analyse_fn=stub,
                        subscriber=FakeSub(0.2))
    eng2.tick()
    eng2.last_growth_at = time.time() - 3600
    eng2.document()                      # refreshes the subscriber snapshot
    src2 = eng2.source_state()
    check("quiet log + LIVE broadcasts is STALE, not ended",
          src2["state"] == "stale", str(src2))
    check("and it blames the LOG FEED, not the fleet",
          "LOG FEED is broken" in src2["reason"], src2["reason"])
    check("stale is reported as stale", eng2.document()["stale"]["state"] is True)

    # Both feeds quiet -> the fleet really is gone.
    eng3 = S.LiveEngine(LogTail(p), LiveState(mode="live"),
                        AnalysisScheduler(interval_s=1.0), analyse_fn=stub,
                        subscriber=FakeSub(9999.0))
    eng3.tick()
    eng3.last_growth_at = time.time() - 3600
    eng3.document()
    src3 = eng3.source_state()
    check("quiet log + no broadcasts is ENDED", src3["state"] == "ended",
          str(src3))
    check("and it does not claim it cannot tell, because it could",
          "cannot be told apart" not in src3["reason"], src3["reason"])

    # NO FALSE STALE in the tolerance window. Measured before the fix: a
    # stopped fleet flashed "the log is growing but the analysis has not
    # advanced" at +8 s, because the analysis-age limit (5 s) and the quiet
    # limit (10 s) disagreed. Elapsed age alone cannot tell "nothing happened"
    # from "we are failing to keep up"; PENDING DATA can.
    eng4 = S.LiveEngine(LogTail(p), LiveState(mode="live"),
                        AnalysisScheduler(interval_s=1.0), analyse_fn=stub)
    eng4.tick()
    seen = []
    for age in (1, 4, 6, 8, 9.5):
        eng4.last_growth_at = time.time() - age
        eng4.tail.mark_analysed()               # nothing pending
        seen.append((age, eng4.source_state()["state"]))
    bad = [(a, st) for a, st in seen if st == "stale"]
    check("no false STALE between the age limit and the quiet limit",
          not bad, f"{bad} — this was the transient at +8 s")
    check("the whole tolerance window reads LIVE",
          all(st == "live" for _, st in seen), str(seen))

    # but genuinely pending-and-unparsed data IS a fault
    with open(p, "a", encoding="utf-8") as f:
        f.write("vehicle-1  | 10:00:02 [INFO] more\n")
    eng4.tail.poll()                            # data now pending, unparsed
    eng4.last_growth_at = time.time()
    eng4.state._clock = lambda: time.time() + 600
    check("pending data with a frozen analysis IS stale",
          eng4.source_state(600.0, 5.0)["state"] == "stale",
          str(eng4.source_state(600.0, 5.0)))
    check("and it names the parse loop",
          "parse loop is stuck" in eng4.source_state(600.0, 5.0)["reason"])

    # the badge must render outcomes neutrally
    app = _asset("app.js")
    seg = app.split("const b = $('badge-state');", 1)[1][:900]
    for outcome in ("finished", "ended"):
        blk = seg.split("'" + outcome + "'", 1)[1].split("}", 1)[0]
        check(f"{outcome.upper()} uses the neutral pill", "pill neutral" in blk,
              blk.strip()[:80])
        check(f"{outcome.upper()} never uses the fault pill",
              "pill bad" not in blk)
    check("the feed reason is surfaced, not hidden on hover only",
          "'<div><b>feed</b>" in app)


# ── [O] the host declares what the host needs ────────────────────────────────
def test_host_requirements_cover_the_dashboard():
    print("\n[O] the host requirements cover what the dashboard imports")
    req = (ROOT / "benchmark" / "requirements.txt").read_text(encoding="utf-8")
    check("redis is declared for the host", "redis>=" in req,
          "the first live run failed with No module named 'redis'")
    check("the stale 'redis is a container concern' note is gone",
          "flwr, redis" not in req)
    check("and the reason it moved is recorded", "H.110" in req)

    veh = (ROOT / "vehicle" / "requirements.txt").read_text(encoding="utf-8")
    import re as _re

    def floor(text):
        m = _re.search(r"^redis>=([\d.]+)", text, _re.M)
        return m.group(1) if m else None
    check("the host floor matches the container floor",
          floor(req) == floor(veh), f"{floor(req)} vs {floor(veh)}")

    src = _asset("bsm_sub.py")
    check("a missing import tells the operator what to run",
          "pip install -r benchmark/requirements.txt" in src,
          "an error that does not say what to do costs a round trip")


# ── [U] attacker telemetry (H.122) ───────────────────────────────────────────
def test_attacker_telemetry():
    print("\n[U] attacker telemetry comes from the ONE parser, not the page")
    import analyse_sweep as A
    log = "\n".join([
        "attacker-1 | [attacker_01] Attacker initialised. attack_mode='dosAttack,reversedHeading' x",
        "attacker-1 | [AttackerReplay:attacker_01] campaign switched to REAL 'dosAttack' (sender='veh_9', 42 messages)",
        "attacker-1 | [attacker_01] [Campaign] Campaign 1 ended - idle for 19.4s, then the next",
        "attacker-1 | [AttackerReplay:attacker_01] replay looped (lap 3) - trajectory restart, messageID reset to 0",
        "attacker-1 | [FLPoison:1] Round 7 - POISONING: generating 300 label-flipped synthetic windows",
        "attacker-1 | [FLPoison:1] Round 7 - poisoned update ready. strength=0.3000 noise L2=104.6675 sent delta L2=31.4000 | x",
    ])
    t = A.telemetry(log)
    a = (t["attackers"] or {}).get("attacker_01") or {}
    check("[U1] the current class is read", a.get("current_class") == "dosAttack",
          str(a.get("current_class")))
    check("[U2] and its message count", a.get("current_messages") == 42)
    check("[U3] and the REAL sender being replayed", a.get("current_sender") == "veh_9")
    check("[U4] laps are tracked", a.get("laps") == 3)
    check("[U5] idle between campaigns", a.get("idle_s_last") == 19.4)
    # The poisoning magnitudes. FL_POISON_STRENGTH scales the attack (H.75.4);
    # without these two the stealth axis is invisible on the page.
    check("[U6] poison strength", a.get("poison_strength") == 0.3)
    check("[U7] noise L2 and SENT delta L2 are distinct fields",
          a.get("poison_noise_l2") == 104.6675 and a.get("poison_delta_l2") == 31.4,
          str(a.get("poison_noise_l2")) + " / " + str(a.get("poison_delta_l2")))
    check("[U8] FLPoison:N joins to attacker_0N", a.get("poison_rounds") == 1)

    # A pre-H.117 log has no anchor= field. None is the honest answer for a run
    # that had no anchor; 0 would read like one that did and injected nothing.
    old = "vehicle-1 | [ContinualTrainer] Stage 2 dataset: total_windows=10 train=8 val=2"
    check("[U9] a pre-anchor log reports anchor=None, not 0",
          A.telemetry(old)["vehicle"]["trainer_anchor"] is None)

    # The rule state.py exists to protect: the page must not parse.
    app = _asset("app.js")
    body = app.split("function renderAttacker", 1)[1].split("const RENDER", 1)[0]
    check("[U10] the attacker renderer compiles no regex of its own",
          "RegExp" not in body and ".match(" not in body)
    check("[U11] and reads telemetry from the analysis object", "telemetry" in body)


# ── [V] the map refuses what it cannot honestly draw (H.122) ─────────────────
def test_map_refuses_multi_scenario():
    print("\n[V] a run spanning maps is REFUSED, not drawn on one frame")
    mp = _asset("map.js")
    # Asserted on the CODE path, not the prose: this module's header explains
    # the rule at length, and a grep would read the explanation as the
    # implementation — the self-match trap, five recorded instances.
    body = mp.split("function render(", 1)[1]
    check("[V1] render() branches on the scenario SET",
          "run.scenarios" in body and "scens.length > 1" in body)
    check("[V2] and empties the canvas rather than drawing",
          "rootEl.innerHTML = ''" in body.split("scens.length > 1", 1)[1][:400])
    check("[V3] the refusal names the scenarios it saw", "scens.join" in body)

    # state.py must supply the SET. The old single value took whichever replay
    # line matched first, which is correct only because H.57 pinned the map;
    # under REPLAY_SCENARIO=all it named one of four and drew every vehicle on
    # it — the plausible-but-false frame the M1/M2 rule forbids.
    st = io.open(LIVE / "state.py", encoding="utf-8").read()
    check("[V4] state.py collects every scenario, not the first",
          '"scenarios"' in st and "finditer" in st)
    check("[V5] and refuses to name one when the run spanned several",
          "len(seen) == 1" in st)


# ── [W] a multi-cell run is not one run (H.125) ──────────────────────────────
def test_segments_and_modes():
    print("\n[W] the current SEGMENT is what the panels describe")
    import analyse_sweep as A

    one = "vehicle-1 | [IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99"
    check("[W1] a single-segment log starts at 0", A.segments(one) == [0])

    banner = "v2v_fl_server | [INFO] fl_server: V2V IDS Federated Learning Server"
    two = "\n".join([
        banner,
        "attacker-1 | [AttackerReplay:attacker_01] campaign switched to REAL "
        "'dosAttack' (sender='veh_1', 10 messages)",
        banner,                       # a second `docker compose up`
        "vehicle-1 | [Controller:vehicle_01] Crypto mode: normal - secure",
    ])
    segs = A.segments(two)
    check("[W2] two server banners are two segments", len(segs) == 2, str(segs))
    check("[W3] the first segment starts at 0, not at its banner",
          segs[0] == 0, str(segs))

    # The defect this exists for: analysed WHOLE, the attacker from cell A is
    # still on screen while cell B runs none.
    whole = A.telemetry(two)["attackers"]
    last = A.telemetry(two[segs[-1]:])["attackers"]
    check("[W4] the whole log still shows the earlier cell's attacker",
          "attacker_01" in whole)
    check("[W5] the CURRENT segment does not", "attacker_01" not in last,
          str(list(last)))

    # And the live engine must be the thing that slices, so every panel agrees.
    srv = io.open(LIVE / "server.py", encoding="utf-8").read()
    check("[W6] the live engine analyses the current segment",
          "segments(text)" in srv and "text[segs[-1]:]" in srv)
    check("[W7] and records the count, which only it can see",
          '"segments"' in srv and '"segment"' in srv)


# ── [X] crypto mode per vehicle (H.125) ──────────────────────────────────────
def test_crypto_modes():
    print("\n[X] the crypto tab says who is escalated NOW, not just how often")
    import analyse_sweep as A
    log = "\n".join([
        "vehicle-1 | [Controller:vehicle_01] Crypto mode: normal - secure",
        "vehicle-2 | [Controller:vehicle_02] Crypto mode: normal - secure",
        "vehicle-1 | [Controller:vehicle_01] Crypto mode: secure - normal",
    ])
    v = A.telemetry(log)["vehicle"]
    check("[X1] the LAST transition per vehicle is what is reported",
          v["crypto_modes"] == {"vehicle_01": "normal",
                                "vehicle_02": "secure"},
          str(v["crypto_modes"]))
    check("[X2] and the escalated count follows from it",
          v["crypto_secure_now"] == 1, str(v["crypto_secure_now"]))
    # A vehicle that never changed mode must be ABSENT, not assumed normal:
    # it may not have started yet, and normal would be a claim.
    check("[X3] a vehicle with no transition is absent, not assumed normal",
          "vehicle_09" not in v["crypto_modes"])

    app = _asset("app.js")
    check("[X4] the tab renders the table", "cr-modes" in app)
    check("[X5] and explains an empty one rather than showing a blank",
          "no vehicle has logged a mode transition" in app)


# ── [Y] a static default must not be a claim (H.125) ─────────────────────────
def test_static_defaults_are_not_claims():
    print("\n[Y] the Sybil pill's shipped default states no result")
    page = _asset("page.html")
    # It shipped reading "mode unknown", which is a claim about the run — and
    # it is what a reader saw before the first frame arrived, on a run where
    # Sybil was simply never replayed.
    check("[Y1] the pill does not ship claiming an unknown mode",
          "mode unknown" not in page)
    check("[Y2] it ships awaiting data instead", "awaiting data" in page)
    app = _asset("app.js")
    check("[Y3] and the renderer distinguishes absent from unknown",
          "not present in this run" in app)


# ── [Z] every parsed telemetry field reaches a panel (H.126) ─────────────────
def test_telemetry_is_all_rendered():
    """H.122 added the parser and one tab. Thirty of fifty-one fields were then
    parsed on every cycle and displayed NOWHERE — the vehicle section rendered
    2 of 17, the FL-server section 1 of 21. That is invisible work: the cost is
    paid every parse and no reader ever sees it.

    Checked against app.js with COMMENTS STRIPPED. This module's comments name
    fields while explaining them, and a substring test over the raw file would
    count an explanation as a use — the self-match trap, six recorded times.
    """
    print("\n[Z] no telemetry field is parsed and then shown nowhere")
    import re as _re
    import analyse_sweep as A

    # A log exercising every branch of the parser, so no field is absent merely
    # because this fixture did not reach it.
    log = "\n".join([
        "attacker-1 | [attacker_01] Attacker initialised. attack_mode='dosAttack' x",
        "attacker-1 | [AttackerReplay:attacker_01] campaign switched to REAL "
        "'dosAttack' (sender='veh_9', 42 messages)",
        "attacker-1 | [attacker_01] [Campaign] Campaign 1 ended - idle for 19.4s, then",
        "attacker-1 | [AttackerReplay:attacker_01] replay looped (lap 3) - restart",
        "attacker-1 | [FLPoison:1] Round 7 - POISONING: generating 300 label-flipped",
        "attacker-1 | [FLPoison:1] Round 7 - poisoned update ready. strength=1.0000 "
        "noise L2=104.0 sent delta L2=104.1 | x",
        "vehicle-1 | [Client:1] fit() done: loss=0.0151 acc=1.0000 vehicle_id=1",
        "vehicle-1 | [Client:1] evaluate() round=9: loss=0.0 acc=1.0 (val_windows=2)",
        "vehicle-1 | [ContinualTrainer] Stage 2 dataset: total_windows=10 train=22 "
        "val=2 anchor=14 classes=14 | class_dist: [class0=9]",
        "vehicle-1 | [vehicle_01] o ATTACK SUSPECTED: sender='attacker_01' "
        "class='x' conf=0.9 - 1/3 detections within 10s",
        "vehicle-1 | [Controller:vehicle_01] Received peer alert from 'x'",
        "vehicle-1 | [IDS] vehicle_01: trajectory session boundary (messageID 5 -> 0)",
        "vehicle-1 | [crypto_switch] Activated identity keys: ecdsa, falcon1024",
        "vehicle-1 | [Controller:vehicle_01] Crypto mode: normal - secure",
        "srv | [FedProx] fit_config round=3: epochs=3 batch=256 mu=0.0100 lr=0.001",
        "srv | [AggregationMetrics] Round 3: n=20 selected='abc' score=9.2 "
        "mean=95.4 std=148.0 no_outliers",
        "srv | [FLAttackDetector] Round 3: No anomalies detected "
        "(rule=median_mad threshold=391.5)",
        "srv | PERSISTENT POISONER identified: client='abc'",
        "srv | [Robustness] Through round 10: 10/10 rounds VALID (100.0%) - 0",
        "srv | [Server] Checkpoint saved to /app/model/fl_checkpoint.pt",
    ])
    tel = A.telemetry(log)

    app = _asset("app.js")
    code = _re.sub(r"/\*.*?\*/", " ", app, flags=_re.S)
    code = "\n".join(l.split("//", 1)[0] for l in code.splitlines())

    missing = []
    for section, d in (("attackers", next(iter(tel["attackers"].values()), {})),
                       ("vehicle", tel["vehicle"]),
                       ("server", tel["server"])):
        for k in sorted(d):
            if k not in code:
                missing.append(f"{section}.{k}")
    check("[Z1] every parsed field is referenced by a renderer",
          not missing, f"{len(missing)} unrendered: {missing[:8]}")

    # And the fixture must actually be exercising the parser, or [Z1] passes by
    # finding nothing to check.
    n = (len(next(iter(tel["attackers"].values()), {}))
         + len(tel["vehicle"]) + len(tel["server"]))
    check("[Z2] the fixture reaches a realistic number of fields", n >= 45,
          f"only {n} fields parsed — the fixture stopped exercising branches")


# -- [PG] the Detection tab is not blank while the first campaign runs (H.144) -
def test_live_per_class_fold():
    """`per_class_detection` counts COMPLETED campaigns, which is right for the
    metric and wrong for a live view: measured on dash_v1_A.log the log opens at
    15:28:38, the first verdict lands at 15:28:55 and the first campaign does not
    END until 15:30:39 — two minutes of an empty tab while verdicts arrive.

    `per_class_progress` is the same fold with in-flight campaigns included. The
    metric must not move, so that is checked rather than asserted.
    """
    print("\n[PG] per_class_progress, and the metric it must not disturb")
    import analyse_sweep as A

    started = ("attacker-1 | [attacker_01] [Campaign] Starting REAL 'dosAttack' "
               "replay for 40 messages\n")
    verdicts = "".join(
        "vehicle-1 | [IDS] sender=attacker_01 class='dosAttack' "
        "stage1_prob=0.99\n" for _ in range(6))
    ended = ("attacker-1 | [attacker_01] [Campaign] Campaign 1 ended - idle for "
             "9.0s, then the next campaign starts\n")
    init = "vehicle-1 | [vehicle_01] Initialising benign vehicle\n"

    mid = A.analyse(init + started + verdicts)
    check("[PG1] the metric is EMPTY while the campaign runs",
          mid["per_class_detection"] == {},
          "an in-flight campaign must never enter the reported metric (H.28)")
    check("[PG2] the live fold already has the class",
          list(mid["per_class_progress"]) == ["dosAttack"],
          str(list(mid["per_class_progress"])))
    e = mid["per_class_progress"]["dosAttack"]
    check("[PG3] and marks it in flight",
          e["campaigns_in_flight"] == 1 and e["campaigns_complete"] == 0,
          f"{e['campaigns_in_flight']} in flight / {e['campaigns_complete']} done")
    check("[PG4] with its detections already counted", e["detected"] == 6,
          str(e["detected"]))

    done = A.analyse(init + started + verdicts + ended)
    check("[PG5] once ended, the metric has it too",
          list(done["per_class_detection"]) == ["dosAttack"])
    check("[PG6] and the live fold agrees on every shared field",
          all(done["per_class_detection"]["dosAttack"][k] ==
              done["per_class_progress"]["dosAttack"][k]
              for k in done["per_class_detection"]["dosAttack"]),
          "the two folds disagreed - they are supposed to be one function")
    check("[PG7] the metric payload gains NO new keys",
          "campaigns_in_flight" not in done["per_class_detection"]["dosAttack"],
          "the reported metric must keep exactly the fields it always had")
    check("[PG8] the live fold shows nothing in flight once ended",
          done["per_class_progress"]["dosAttack"]["campaigns_in_flight"] == 0)

    # The rate of an in-flight class can only RISE: detections accumulate
    # against a denominator fixed when the campaign started.
    check("[PG9] an in-flight rate is a lower bound, not a result",
          e["possible"] == done["per_class_progress"]["dosAttack"]["possible"]
          and e["detection_rate"] <=
          done["per_class_progress"]["dosAttack"]["detection_rate"])

    app = _asset("app.js")
    check("[PG10] the tab reads the live fold", "per_class_progress" in app)
    check("[PG11] and keeps the metric as the fallback for older captures",
          "per_class_progress || a.per_class_detection" in app)
    check("[PG12] an in-flight rate is rendered as a bound",
          "u2265" in app,
          "no >= marker - a provisional rate would read as a settled one")
    check("[PG13] and the marking is explained, not left as a symbol",
          "LOWER BOUND" in app)


# -- [MP] the map: projection, orientation, three REACHABLE states (H.145) ----
def test_map_is_a_map():
    """Four defects, all present in every run ever watched. Each is checked
    against the thing that made it wrong, not against the fix.
    """
    print("\n[MP] equal scale, real bearings, reachable states, sticky frame")
    mp = _asset("map.js")

    # 1. equal scale. The old code built two independent scales: sx over the
    #    full panel width, sy over a fixed 340 px height.
    check("[MP1] there is ONE scale factor, used on both axes",
          "Math.min(boxW / spanU, boxH / spanV)" in mp,
          "two independent axis scales is not a map (11x anisotropy measured)")
    check("[MP2] no fixed canvas height survives", "H = 340" not in mp)

    # 2. bearings. sender_hed is DEGREES, compass, from +y clockwise.
    check("[MP3] heading is converted from degrees", "Math.PI / 180" in mp,
          "read as radians the arrows point nowhere in particular")
    check("[MP4] and uses the compass convention the feature engine uses",
          "Math.sin(rad), Math.cos(rad)" in mp,
          "dx = sin(h), dy = cos(h) - measured 7.70 deg mean error against "
          "107.12 for the mathematical convention")

    # 3. the two states nothing could ever produce.
    import analyse_sweep as A
    log = ("vehicle-1 | [vehicle_01] Initialising benign vehicle\n"
           "vehicle-1 | [vehicle_01] CONFIRMED MALICIOUS (blacklist): "
           "sender='attacker_01' class='dosAttack' conf=0.99\n")
    r = A.analyse(log)
    check("[MP5] the analyser now names WHO was blacklisted",
          r["blacklisted_senders"] == {"attacker_01": 1},
          str(r.get("blacklisted_senders")))

    st = _asset("state.py")
    check("[MP6] and the document carries it under the key the map reads",
          '"blacklisted"' in st and "blacklisted_senders" in st)

    bs = _asset("bsm_sub.py")
    check("[MP7] a position carries its own staleness", '"stale":' in bs,
          "the map tested p.stale while positions() emitted only age_s, so the "
          "amber ring was unreachable")
    check("[MP8] and the threshold is a registered setting, not a literal",
          "DASH_SENDER_STALE_S" in bs)
    import runtime_config as RC
    check("[MP9] registered in the one registry",
          any(x.name == "DASH_SENDER_STALE_S" for x in RC.SETTINGS))

    # 4. the frame.
    check("[MP10] the frame is sticky, not recomputed per render",
          "let FRAME = null" in mp and "frameFor" in mp)
    check("[MP11] and expands rather than contracting", "EXPAND-ONLY" in mp)

    # orientation, scale bar, north arrow - the H.145 layout decision
    check("[MP12] the long world axis is mapped to the horizontal",
          "ROTATE_MIN_RATIO" in mp)
    check("[MP13] and a near-square world is NOT rotated on noise",
          "ROTATE_MIN_RATIO = 1.25" in mp,
          "urban_2 and urban_7 are 1.01:1; rotating on 1% turns the compass "
          "sideways for nothing")
    check("[MP14] a scale bar is drawn, because there is no road underlay",
          "function scaleBar" in mp)
    check("[MP15] and a north arrow, so the rotation is on the drawing",
          "function northArrow" in mp)
    check("[MP16] the caption states the orientation",
          "north points right" in mp and "north up" in mp)
    check("[MP17] and that the traces are not time-aligned",
          "not simultaneous in the" in mp,
          "each container replays a different sender from ITS OWN row 0")

    page = _asset("page.html")
    fleet = page[page.index('id="tab-fleet"'):]
    fleet = fleet[:fleet.index("</section>")]
    check("[MP18] the map card spans the full grid width",
          'class="card span12"' in fleet[:fleet.index('id="map-root"')],
          "under equal scale a tall world is limited by HEIGHT; a half-width "
          "card wastes the fill the projection earns")
    check("[MP19] the render path is exercisable outside Python",
          (ROOT / "benchmark" / "live" / "map_probe.js").exists(),
          "map_probe.js drives render() against a stubbed DOM and reports what "
          "the SVG actually contains - the half these source checks cannot "
          "reach. It is NOT in this suite: the fleet machine has no Node, and "
          "a check that skips would break the 'nothing skipped' property.")
    check("[MP20] and the map is the FIRST card on the tab",
          fleet.index('id="map-root"') < fleet.index('id="fl-health"'),
          "the panels are read by scrolling past the map, not beside it")

# -- [ID] an element id names exactly one node (H.127) -----------------------
def test_element_ids_are_unique():
    """A duplicate id is silent: getElementById returns the first match, so the
    second consumer writes into the first consumer's node. Shipped once —
    `co-gate` named both a chart div and a table, and rendering the table wiped
    the chart on every frame.
    """
    print("\n[ID] every element id is unique and every rendered id exists")
    page, app = _asset("page.html"), _asset("app.js")

    ids = re.findall(r'id="([\w-]+)"', page)
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    check("[ID1] no id is declared twice", not dupes,
          f"duplicated: {dupes} — the second consumer overwrites the first")

    # And the mirror: a renderer targeting an id the page does not declare
    # fails silently, because chart() returns null and table() returns early.
    want = set(re.findall(r"\$\('([\w-]+)'\)", app))
    want |= set(re.findall(r"chart\('([\w-]+)'\)", app))
    missing = sorted(w for w in want if w not in set(ids))
    check("[ID2] every id a renderer targets exists in the page", not missing,
          f"targeted but absent: {missing}")


# -- [SY] the Sybil mode label is read, not assumed (H.127) ------------------
def test_sybil_mode_is_read_from_the_log():
    """The pill read `d.notices`, which state.py only appends ERRORS to, so
    "multi-identity" was unreachable: a H.79 run would have been labelled a
    single-identity replay. CLAUDE.md's rule is that the two are different
    experiments and are never combined — a label that cannot distinguish them
    is worse than no label.
    """
    print("\n[SY] single-identity and multi-identity Sybil are told apart")
    import analyse_sweep as A

    def sender(s):
        return ("a | [AttackerReplay:attacker_01] campaign switched to REAL "
                f"'trafficCongestionSybil' (sender='{s}', 42 messages)")

    one = A.telemetry(sender("veh_9"))["attackers"]["attacker_01"]
    check("[SY1] a real recorded sender is not multi-identity",
          one["sybil_multi"] is False)

    many = A.telemetry(sender("<148 phantom identities>"))["attackers"]
    check("[SY2] a phantom pool is multi-identity",
          many["attacker_01"]["sybil_multi"] is True)

    # Sticky: the Sybil campaign ends and another class starts, and the RUN is
    # still a multi-identity run. A non-sticky flag would relabel the whole
    # page the moment the campaign rotated.
    later = A.telemetry(sender("<148 phantom identities>") + "\n" +
                        "a | [AttackerReplay:attacker_01] campaign switched to "
                        "REAL 'dosAttack' (sender='veh_3', 10 messages)")
    check("[SY3] the flag survives the campaign rotating away",
          later["attackers"]["attacker_01"]["sybil_multi"] is True)

    app = _asset("app.js")
    check("[SY4] the renderer reads the parsed flag, not notices",
          "sybil_multi" in app)
    check("[SY5] and no longer sniffs notices for the mode",
          "/multi-identity/i.test" not in app)


# -- [CF] configured is not measured (H.129) ---------------------------------
def test_counts_what_happened_not_what_was_configured():
    """The attacker tile counted `attack_mode`, which is the CONFIGURED string.
    ATTACK_MODE=random is ONE string however many classes it draws, so a run
    that replayed twelve classes displayed "1 attack class". Count campaigns.
    """
    print("\n[CF] the attacker tab counts classes REPLAYED, not the mode set")
    import analyse_sweep as A

    log = "\n".join([
        "a1 | [attacker_01] Attacker initialised. attack_mode='random' x",
        # A FIRST campaign has no "switched to" line. A switch-only scan missed
        # it, and dash_v1 counted 11 of its 12 classes for exactly that reason.
        "a1 | [attacker_01] [Campaign] Starting REAL 'suddenStop' replay for 10 messages",
        "a1 | [AttackerReplay:attacker_01] campaign switched to REAL 'dosAttack' "
        "(sender='veh_1', 10 messages)",
        "a1 | [AttackerReplay:attacker_01] campaign switched to REAL 'dataReplay' "
        "(sender='veh_2', 10 messages)",
        "a1 | [AttackerReplay:attacker_01] campaign switched to REAL 'dosAttack' "
        "(sender='veh_3', 10 messages)",
    ])
    e = A.telemetry(log)["attackers"]["attacker_01"]
    check("[CF1] the configured mode is still reported as itself",
          e["attack_mode"] == ["random"], str(e["attack_mode"]))
    check("[CF2] the classes REPLAYED are counted separately",
          sorted(e["classes_seen"]) == ["dataReplay", "dosAttack", "suddenStop"],
          str(e["classes_seen"]))
    check("[CF3] a first campaign, which logs no switch, is included",
          "suddenStop" in e["classes_seen"],
          "a switch-only scan undercounts by one class per attacker")
    check("[CF4] a repeated class is counted once",
          e["classes_seen"].count("dosAttack") == 1)

    app = _asset("app.js")
    check("[CF5] the tile reads classes_seen", "classes_seen" in app)
    check("[CF6] and still names the configured mode, which is not the count",
          "'mode: '" in app)


# -- [DN] a rate is shown with its denominator (H.129) -----------------------
def test_detection_rate_shows_its_denominator():
    """The row read "192 sent, 240 detected, rate 0.0833" — three numbers a
    reader cannot reconcile, because the rate divides by sent x RECEIVERS.
    Every vehicle classifies every broadcast, so one sent message is as many
    chances to detect as there are receivers, and detected CAN exceed sent.
    """
    print("\n[DN] the per-class denominator is visible, not implied")
    app, page = _asset("app.js"), _asset("page.html")
    check("[DN1] the table carries the multiplied denominator",
          "'x receivers'" in app and "pc[n].possible" in app,
          "without it, detected > sent looks like a defect")
    check("[DN2] the caption states the formula",
          "detected / (sent x receivers)" in page)
    check("[DN3] and says why detected can exceed sent",
          "detected can exceed" in page)
    check("[DN4] the Sybil card carries it too",
          "syb.possible" in app,
          "the card and the table must not imply different denominators")

    # stage1-only was in the payload from the start and shown nowhere, so a
    # structurally impossible 0% sat unmarked beside eleven ordinary classes.
    check("[DN5] a stage1-only class is MARKED in the table",
          "stage1_only" in app and "[stage1-only]" in app)
    check("[DN6] and the marker is explained rather than left as a tag",
          "cascade cannot emit" in app)
    check("[DN7] the explanation keeps H.46's caveat",
          "SINGLE-identity" in app,
          "a runtime Sybil number is not a multi-identity result")


# -- [PS] a measured value is formatted as one (H.129) -----------------------
def test_poison_strength_is_formatted_as_a_measurement():
    print("\n[PS] poison strength prints its precision even at exactly 1")
    app = _asset("app.js")
    # JS Number.isInteger(1.0) is TRUE, so num() rendered the measured 1.0000
    # as a bare "1" and it read as a placeholder rather than a value.
    check("[PS1] strength routes through the fixed-precision helper",
          "rate(strengths[0])" in app,
          "a bare 1 beside 's in (0,1]' reads as a stub, not a measurement")
    check("[PS2] the differing-attackers case is formatted the same way",
          "strengths.map(rate)" in app,
          "one formatted and one raw would be two conventions in one tile")



# ── [RD] the road underlay (H.150) ───────────────────────────────────────────
def test_road_underlay():
    """The panel used to assert, unconditionally, that the dataset "is not
    loaded here". On the run host that is false and preflight guarantees it is
    false, so the map was declining to draw something it had the data for and
    telling the reader the opposite.

    The read path is exercised against a SYNTHETIC dataset with the real
    schema, because the real one is 15 GB and is not on every machine that runs
    this suite. What it proves is the part that would otherwise ship untested:
    the filter, the sampling, the bound and the cache.
    """
    print("\n[RD] the road underlay is built from the dataset, or says why not")
    import math
    import shutil
    import tempfile
    sys.path.insert(0, str(LIVE))
    import road as RD

    src = _asset("map.js")
    # The false sentence, and the caption that replaced it.
    check("[RD1] the map no longer asserts the dataset is absent",
          "the dataset is not " not in src)
    check("[RD2] the caption is a report of the published state",
          "function roadNote" in src and "meta.reason" in src)
    check("[RD3] the underlay is fetched from its own route, not /api/state",
          "/api/road" in src and "fetch(" in src)
    check("[RD4] and only once per scenario",
          "ROAD.scenario === scen" in src or "ROAD.scenario !== scen" in src)
    check("[RD5] it is drawn BEFORE the markers, so it stays a backdrop",
          src.index("roadPath(svg") < src.index("const bl = new Set"))

    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except Exception as exc:                                  # pragma: no cover
        check("[RD6] pyarrow is available to build the underlay", False, str(exc))
        return

    tmp = Path(tempfile.mkdtemp(prefix="road_t48_"))
    try:
        scen, split = "highway_7", "Test"
        d = tmp / "flat" / scen / split
        d.mkdir(parents=True)
        n = 3000
        tbl = pa.table({
            "subset": [scen] * n + [f"{scen}_suddenStop"] * 400,
            "label": ["Benign"] * n + ["suddenStop"] * 400,
            "sender_id": [f"veh_{i % 20}" for i in range(n + 400)],
            "messageID": list(range(n + 400)),
            # a curve for the benign road, and the attack rows parked far away
            "sender_pos_x": [216200.0 + 90.0 * math.sin(i / 200.0)
                             for i in range(n)] + [9e5] * 400,
            "sender_pos_y": [449900.0 + i * 0.5 for i in range(n)] + [9e5] * 400,
        })
        pq.write_table(tbl.slice(0, 1700), d / "a.parquet")
        pq.write_table(tbl.slice(1700), d / "b.parquet")
        os.environ["REPLAY_DATASET_ROOT"] = str(tmp / "flat")

        u = RD.underlay(scen, split, max_points=500, cache_dir=tmp / "c")
        check("[RD6] the underlay builds from a real parquet tree",
              u.get("available"), u.get("reason"))
        check("[RD7] it is bounded by max_points",
              u.get("n_points", 10 ** 9) <= 500, u.get("n_points"))
        check("[RD8] it counts the BASELINE subset only",
              u.get("n_rows") == n, f"{u.get('n_rows')} vs {n}")
        # The decisive one: an attack subset carries FALSIFIED positions, so a
        # backdrop drawn from it would be partly fiction.
        far = [p for p in u["points"] if p[0] > 5e5 or p[1] > 5e5]
        check("[RD9] falsified attack positions are excluded", not far, far[:2])
        check("[RD10] the sample spans every file, not just the first",
              max(p[1] for p in u["points"]) > 450500.0,
              max(p[1] for p in u["points"]))

        u2 = RD.underlay(scen, split, max_points=500, cache_dir=tmp / "c")
        check("[RD11] the second build is served from cache",
              u2.get("cached") is True and u2["points"] == u["points"])
        u3 = RD.underlay(scen, split, max_points=120, cache_dir=tmp / "c")
        check("[RD12] a different max_points is a different answer",
              u3.get("cached") is False and u3["n_points"] <= 120,
              f"{u3.get('cached')}/{u3.get('n_points')}")

        bad = RD.underlay("no_such_map", split, cache_dir=tmp / "c")
        check("[RD13] a missing scenario is a reason, never an exception",
              bad.get("available") is False and bad.get("reason"))
        none = RD.underlay("", split, cache_dir=tmp / "c")
        check("[RD14] and so is a run that has not named its scenario",
              none.get("available") is False)

        # An absent dataset. REPLAY_DATASET_ROOT is an OVERRIDE and
        # replay_source returns it without testing that it exists — which is
        # right, since a typo in an explicit override should surface as a
        # missing path and not be silently swapped for a default. So the honest
        # reason here names the path it looked in rather than the dataset; both
        # are reasons, and the requirement is that one of them is reported
        # instead of an exception or a drawn map.
        os.environ["REPLAY_DATASET_ROOT"] = str(tmp / "gone")
        miss = RD.underlay(scen, split, cache_dir=tmp / "c2")
        check("[RD15] a genuinely absent dataset is a reason, not a crash",
              miss.get("available") is False
              and ("dataset" in miss["reason"] or "parquet" in miss["reason"]),
              miss.get("reason"))
    finally:
        os.environ.pop("REPLAY_DATASET_ROOT", None)
        shutil.rmtree(tmp, ignore_errors=True)

    srv = (LIVE / "server.py").read_text(encoding="utf-8")
    check("[RD16] the server serves the points on their own route",
          '"/api/road"' in srv or "'/api/road'" in srv)
    check("[RD17] the document carries the DESCRIPTOR, never the points",
          "road_descriptor" in srv and 'r.pop("points", None)' in srv)
    check("[RD18] the build runs on a thread, never on the request path",
          "road-underlay" in srv and "daemon=True" in srv)


# ── [ID] an idle attacker is not a running one (H.149) ───────────────────────
def test_attacker_idle_is_not_running():
    """The campaign fields are STICKY — they describe the last campaign
    STARTED — and nothing said whether that campaign was still in flight. So
    for the whole 15-45 s gap the Attacker tab showed a finished campaign's
    class, sender and message count exactly as it showed a live one, beside an
    IDLE S column that was already reporting the gap.
    """
    print("\n[ID] an attacker between campaigns reads idle, not mid-campaign")
    import analyse_sweep as A

    running = "\n".join([
        "a | [attacker_01] Attacker initialised. attack_mode='random' x",
        "a | [AttackerReplay:attacker_01] campaign switched to REAL "
        "'suddenStop' (sender='veh_24144', 110 messages)",
        "a | [attacker_01] [Campaign] Starting REAL 'suddenStop' replay for "
        "110 messages",
    ])
    idle = running + ("\n a | [attacker_01] [Campaign] Campaign 2 ended - "
                      "idle for 27.9s, then the next campaign starts")
    again = idle + ("\n a | [attacker_01] [Campaign] Starting REAL "
                    "'dosAttack' replay for 90 messages")

    e0 = A.telemetry(running)["attackers"]["attacker_01"]
    e1 = A.telemetry(idle)["attackers"]["attacker_01"]
    e2 = A.telemetry(again)["attackers"]["attacker_01"]

    check("[ID1] mid-campaign is not idle", e0["idle"] is False, str(e0["idle"]))
    check("[ID2] after the campaign ends it IS idle", e1["idle"] is True)
    check("[ID3] and a new campaign clears it again", e2["idle"] is False)
    check("[ID4] the idle gap is still reported", e1["idle_s_last"] == 27.9)
    # The class is KEPT — it is true history, and the page shows it as context
    # rather than dropping the only clue to what just ran.
    check("[ID5] the finished class is retained as history",
          e1["current_class"] == "suddenStop")
    check("[ID6] an attacker with no campaign lines is not reported idle",
          A.telemetry("a | [FLPoison:3] Round 1 - POISONING: generating 10 "
                      "label-flipped synthetic windows")["attackers"]
          .get("attacker_03", {}).get("idle") is False)

    app = _asset("app.js")
    check("[ID7] the page renders the state, not just the class",
          "a.idle" in app and "'idle'" in app)
    check("[ID8] and blanks the two fields that would read as live",
          "a.idle ? '—' : a.current_messages" in app
          and "a.idle ? '—' : (a.current_sender" in app)
    check("[ID9] the column is headed 'state', not 'current class'",
          "'state', 'messages'" in app)

def main():
    print("=" * 74)
    print("  test_phase48_live_dashboard.py")
    print("=" * 74)
    test_byte_cursor()
    test_truncation()
    test_state_is_verbatim()
    test_interpolation_is_reset()
    test_counters_reuse_the_analyser()
    test_scheduler_floor()
    test_run_metadata_is_read()
    test_settings_agree()
    test_replay_serves_state()
    test_engine_and_coalescing()
    test_coalescing_under_a_slow_client()
    test_staleness_reported()
    test_replay_pacing()
    test_block_shaped_pacing()
    test_no_recall_gauge()
    test_krum_validity_never_alone()
    test_sybil_labelled_not_aggregated()
    test_status_colours_reserved()
    test_palette_is_the_validated_one()
    test_static_surface()
    test_tabs_and_forms()
    test_finished_is_not_stale()
    test_replay_exits_when_done()
    test_final_frame_reaches_the_client()
    test_subscriber_is_read_only()
    test_key_subset_excludes_fl()
    test_fl_channel_is_unreachable()
    test_subscriber_decrypts_real_traffic()
    test_subscriber_is_bounded()
    test_map_states_its_absences()
    test_subscriber_reports_failure_honestly()
    test_source_state_machine()
    test_host_requirements_cover_the_dashboard()
    test_attacker_telemetry()
    test_map_refuses_multi_scenario()
    test_segments_and_modes()
    test_crypto_modes()
    test_static_defaults_are_not_claims()
    test_telemetry_is_all_rendered()
    test_element_ids_are_unique()
    test_sybil_mode_is_read_from_the_log()
    test_counts_what_happened_not_what_was_configured()
    test_detection_rate_shows_its_denominator()
    test_poison_strength_is_formatted_as_a_measurement()
    test_live_per_class_fold()
    test_map_is_a_map()
    test_road_underlay()
    test_attacker_idle_is_not_running()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)


if __name__ == "__main__":
    main()
