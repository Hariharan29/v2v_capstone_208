"""
server.py — the engine loop and the HTTP/SSE surface (DASHBOARD_SPEC §7)
========================================================================
Stdlib only. No Flask, no async framework, no new dependency: the spec forbids
one and this needs a socket, a thread and a JSON encoder.

THE ENGINE
----------
One thread owns the pipeline: poll the tail, hand new text to the state's
provisional counters, and — when the scheduler's FLOOR has passed — run
`analyse()` and adopt the result. `analyse()` costs ~0.08 s/MB, so it must
never run on an HTTP thread; a browser connecting mid-parse would otherwise
block for seconds.

COALESCING, NOT QUEUEING
------------------------
Each SSE connection tracks the last state VERSION it sent. When it wakes it
sends the CURRENT document if the version moved, and nothing otherwise. If ten
parses complete while a slow client is being written to, that client receives
one frame carrying the newest state — never ten frames of history. A queue
would let a slow consumer accumulate backlog and then display the past as
though it were the present, which is the failure mode §7.4 exists to prevent.

STALENESS IS REPORTED, NOT HIDDEN
---------------------------------
A dashboard that silently shows old numbers as current is worse than one that
is visibly down. The document carries the age of both feeds and an explicit
`stale` verdict per feed; the page renders a badge from it.

Owner: benchmark
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from .state import LiveState, AnalysisScheduler, analyse_interval_s

_HERE = Path(__file__).resolve().parent

# SPEC §12 — registered in common/runtime_config.py with compose=False.
# Read with `or` so an empty value falls back like an absent one (H.75.10).
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = "8099"
DEFAULT_POSITION_HZ = "4"

#: A positions feed older than this is stale (SPEC §7.4).
POSITION_STALE_S = 5.0

#: A live log quiet for longer than this is treated as a source that has
#: STOPPED rather than a feed that is broken — see LiveEngine.source_state().
ENDED_AFTER_S = 10.0

#: Floor under the state-staleness window. SPEC §7.4 makes the limit three
#: analyse intervals, but a deliberately tiny interval (--interval 0, which
#: tests and a fast replay both use) would make that limit zero and pin the
#: badge to STALE permanently — a warning that is always on is not a warning.
MIN_STATE_STALE_S = 5.0


def bind_addr() -> str:
    return os.environ.get("DASH_BIND") or DEFAULT_BIND


def port() -> int:
    return int(os.environ.get("DASH_PORT") or DEFAULT_PORT)


def position_hz() -> float:
    return float(os.environ.get("DASH_POSITION_HZ") or DEFAULT_POSITION_HZ)


# ─────────────────────────────────────────────────────────────────────────────
# The engine
# ─────────────────────────────────────────────────────────────────────────────
class LiveEngine:
    """Owns the tail, the scheduler and the state. One thread, one lock."""

    def __init__(self, tail, state: LiveState,
                 scheduler: Optional[AnalysisScheduler] = None,
                 analyse_fn=None, poll_s: float = 0.25,
                 subscriber=None) -> None:
        self.tail = tail
        self.state = state
        self.scheduler = scheduler or AnalysisScheduler()
        self.poll_s = poll_s
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

        # Injected so tests can drive the loop without a 1.3 s parse. Defaults
        # to the ONE metric implementation.
        if analyse_fn is None:
            import sys
            _bench = str(_HERE.parent)
            if _bench not in sys.path:
                sys.path.insert(0, _bench)
            import analyse_sweep

            def analyse_fn(text, *a, **k):
                """Analyse the CURRENT run segment, not the whole file.

                H.125. A run script that brings the stack up twice — the
                penetration sweep brings it up once per cell —
                writes both into ONE live log. Analysed whole, every panel
                showed cell A summed with cell B: the header reported 15 benign
                and 5 attackers while 20 benign and none were running, and the
                attacker tab never emptied.

                This SELECTS input; it does not compute. The same
                `analyse_sweep.analyse` runs on the slice, so state.py's rule —
                every panel value is a field of an analyse() result — holds
                exactly as before.
                """
                segs = analyse_sweep.segments(text)
                out = analyse_sweep.analyse(text[segs[-1]:], *a, **k)
                # Recorded HERE because only this scope sees both the whole log
                # and the slice; _run_metadata is handed the slice alone and
                # would always compute 1.
                out["segments"] = len(segs)
                out["segment"] = len(segs)
                return out
        self._analyse = analyse_fn

        self.version = 0                    # bumped on every adopted parse
        self.last_growth_at: Optional[float] = None
        self.parse_errors = 0
        self._positions: Dict[str, Any] = {}
        self._positions_at: Optional[float] = None
        self.subscriber = subscriber
        self._subscriber: Dict[str, Any] = {
            "connected": False, "verified": 0, "failed": 0,
            "dropped": 0, "lru_evicted": 0,
            "reason": "no BSM subscriber attached — positions unavailable",
        }

        # ── the map's road underlay (H.150) ──────────────────────────────────
        # Built ONCE per scenario, on a background thread, and served from its
        # own endpoint rather than from the document. Two reasons, and both are
        # about not paying for it repeatedly: the points are tens of kilobytes
        # and the document goes out on every SSE tick, and the first build
        # reads parquet — which must never happen on a request thread.
        #
        # The document carries only the DESCRIPTOR (is there one, for which
        # scenario, how many points, and if not why not), which is what the
        # caption needs and is a few dozen bytes.
        self._road: Dict[str, Any] = {
            "available": False, "state": "waiting",
            "reason": "waiting for the run to name its scenario",
        }
        self._road_scenario: Optional[str] = None
        self._road_thread: Optional[threading.Thread] = None

    # ── road underlay ────────────────────────────────────────────────────────
    def _road_build(self, scenario: str, split: str) -> None:
        try:
            from . import road as _road
        except Exception:                                     # pragma: no cover
            import road as _road                              # direct execution
        try:
            doc = _road.underlay(scenario, split)
        except Exception as exc:                              # pragma: no cover
            doc = {"available": False,
                   "reason": f"underlay build raised: {exc}"}
        doc["state"] = "ready" if doc.get("available") else "unavailable"
        with self._lock:
            self._road = doc

    def road_descriptor(self) -> Dict[str, Any]:
        """The small half — everything except the points."""
        with self._lock:
            r = dict(self._road)
        r.pop("points", None)
        return r

    def road_points(self) -> Dict[str, Any]:
        """The whole thing, for /api/road."""
        with self._lock:
            return dict(self._road)

    def _road_ensure(self, scenario: Optional[str], split: Optional[str]) -> None:
        """Kick off a build when the run first names a scenario, and again if
        it ever names a different one. Never blocks the caller."""
        if not scenario or scenario == self._road_scenario:
            return
        if self._road_thread is not None and self._road_thread.is_alive():
            return
        self._road_scenario = scenario
        with self._lock:
            self._road = {"available": False, "state": "building",
                          "scenario": scenario,
                          "reason": "reading the dataset"}
        self._road_thread = threading.Thread(
            target=self._road_build, args=(scenario, split or "Test"),
            name="road-underlay", daemon=True)
        self._road_thread.start()

    # ── one iteration, exposed so tests need no threads ──────────────────────
    def tick(self) -> bool:
        """Poll, advance provisional counters, parse if the floor has passed.

        Returns True if a parse was adopted.
        """
        self.tail.poll()
        # Ask the tail for its own increment. Slicing text() by length would
        # assume growth is APPEND-ONLY — true of LogTail, false of ReplayTail,
        # where a line admitted later can belong earlier in the file.
        new = self.tail.take_new()
        if new:
            self.last_growth_at = time.time()
            with self._lock:
                self.state.note_new_text(new)

        now = time.monotonic()
        if not self.scheduler.should_parse(now, self.tail.grew()):
            return False

        text = self.tail.text()
        self.scheduler.started(time.monotonic())
        try:
            result = self._analyse(text)
        except Exception as e:                            # pragma: no cover
            self.parse_errors += 1
            with self._lock:
                self.state.notices.append(f"analyse() failed: {e}")
            self.scheduler.finished(time.monotonic())
            self.tail.mark_analysed()
            return False
        self.scheduler.finished(time.monotonic())

        with self._lock:
            self.state.on_parse(result, text)
            self.version += 1
        self.tail.mark_analysed()
        return True

    # ── threading ────────────────────────────────────────────────────────────
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="live-engine")
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:                        # pragma: no cover
                with self._lock:
                    self.state.notices.append(f"engine: {e}")
            self._stop.wait(self.poll_s)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def settled(self) -> bool:
        """The source is exhausted and everything it produced has been parsed.

        NOT the same as `tail.finished`: a replay can be out of lines while its
        last chunk is still waiting for a parse, and reporting that as complete
        would show a final number that is about to change.
        """
        if not getattr(self.tail, "finished", False):
            return False
        return self.version > 0 and not self.tail.grew()

    def source_state(self, state_age: Optional[float] = None,
                     state_limit: Optional[float] = None) -> Dict[str, Any]:
        """Which of LIVE / FINISHED / ENDED / STALE / WAITING the feed is in.

        The dashboard cannot read intent — it cannot know whether an operator
        stopped the fleet or whether the follower died. But it has TWO
        INDEPENDENT feeds and can use one to interpret the other:

            log growing                     -> live
            quiet, BSMs still arriving      -> stale  (fleet alive, log broke)
            quiet, no BSMs                  -> ended  (the source stopped)

        Reporting a stopped run as STALE, which is what the first live run did,
        blames the dashboard for something the fleet did. Third instance of
        this family after H.108.6 and H.109.4.
        """
        now = time.time()
        quiet = (None if self.last_growth_at is None
                 else now - self.last_growth_at)
        quiet_limit = max(ENDED_AFTER_S, 3 * self.scheduler.interval_s)

        if self.settled():
            return {"state": "finished", "quiet_s": quiet,
                    "reason": "the source is exhausted and fully parsed"}

        if self.version == 0 and quiet is None:
            return {"state": "waiting", "quiet_s": None,
                    "reason": "no data has arrived yet"}

        # THE PARSE LOOP IS STUCK only if data is WAITING to be parsed and the
        # analysis is not advancing. An earlier version used elapsed age alone,
        # and produced a false STALE for the seconds between the age limit and
        # the quiet limit — measured: a stopped fleet flashed
        # "the log is growing but the analysis has not advanced" at +8 s while
        # the log had in fact stopped at +0. Pending data is the honest signal;
        # elapsed time on its own cannot tell "nothing happened" from "we are
        # failing to keep up".
        pending = bool(self.tail.grew())
        if (pending and state_limit is not None
                and (state_age is None or state_age > state_limit)):
            return {"state": "stale",
                    "quiet_s": None if quiet is None else round(quiet, 3),
                    "reason": ("new log data is waiting but the analysis has "
                               "not advanced — the parse loop is stuck")}

        if quiet is not None and quiet <= quiet_limit:
            return {"state": "live", "quiet_s": round(quiet, 3),
                    "reason": "the log is growing"}

        # The log has gone quiet. Ask the OTHER feed whether the fleet is alive.
        bsm_age = (self._subscriber or {}).get("last_message_age_s")
        if bsm_age is not None and bsm_age <= quiet_limit:
            return {
                "state": "stale", "quiet_s": None if quiet is None else round(quiet, 3),
                "reason": ("the log stopped growing but vehicles are still "
                           "broadcasting — the LOG FEED is broken, not the fleet"),
            }

        attached = self.subscriber is not None
        return {
            "state": "ended",
            "quiet_s": None if quiet is None else round(quiet, 3),
            "reason": ("no new log data" +
                       (" and no broadcasts" if attached else "") +
                       f" for {0 if quiet is None else int(quiet)} s — the run "
                       f"has stopped" +
                       ("" if attached else
                        " (no BSM subscriber attached, so a stopped fleet and "
                        "a broken log feed cannot be told apart)")),
        }

    # ── what the HTTP layer reads ────────────────────────────────────────────
    def document(self) -> Dict[str, Any]:
        if self.subscriber is not None:
            # Read from the subscriber rather than copying into local state:
            # one owner of the position table, no chance of two views drifting.
            self._positions = self.subscriber.positions()
            self._subscriber = self.subscriber.snapshot()
            if self._positions:
                self._positions_at = time.time()
        with self._lock:
            doc = self.state.document(positions=self._positions,
                                      subscriber=self._subscriber,
                                      log_bytes=self.tail.cursor)
        now = time.time()
        pos_age = (None if self._positions_at is None
                   else round(now - self._positions_at, 3))
        state_age = doc.get("analysis_age_s")
        state_limit = max(3 * self.scheduler.interval_s, MIN_STATE_STALE_S)
        settled = self.settled()
        src = self.source_state(state_age, state_limit)
        doc["source"] = src
        doc["stale"] = {
            # ONE definition: stale is what source_state calls stale. Every
            # other condition — waiting, live, finished, ended — has its own
            # name and is not a fault. Two formulas disagreeing about this is
            # how the badge and the document came apart in the first place.
            "state": src["state"] == "stale",
            "settled": settled,
            "ended": src["state"] == "ended",
            "state_age_s": state_age,
            "state_limit_s": round(state_limit, 3),
            "positions": (pos_age is None or pos_age > POSITION_STALE_S),
            "positions_age_s": pos_age,
            "positions_limit_s": POSITION_STALE_S,
        }
        doc["engine"] = {
            "version": self.version,
            "parses": self.scheduler.parses,
            "parse_errors": self.parse_errors,
            "last_parse_s": self.scheduler.last_duration_s,
            "analyse_interval_s": self.scheduler.interval_s,
        }
        # H.150. The scenario is only known once the log has been parsed, so
        # the underlay cannot be built at start-up; this is where it first
        # becomes possible. Kicks off a background build the first time, and
        # returns the descriptor either way.
        run = doc.get("run") or {}
        self._road_ensure(run.get("scenario"), run.get("split"))
        doc["road"] = self.road_descriptor()

        prog = getattr(self.tail, "progress", None)
        if prog is not None:
            doc["engine"]["replay_progress"] = round(prog, 4)
            doc["engine"]["replay_finished"] = getattr(self.tail, "finished",
                                                       False)
            doc["engine"]["settled"] = settled
        return doc


# ─────────────────────────────────────────────────────────────────────────────
# HTTP
# ─────────────────────────────────────────────────────────────────────────────
class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # keep the console clean; the engine reports through the document
    def log_message(self, fmt, *args):        # noqa: A003
        pass

    @property
    def engine(self) -> LiveEngine:
        return self.server.engine            # type: ignore[attr-defined]

    def do_GET(self):                        # noqa: N802
        if self.path.startswith("/api/state"):
            return self._json(self.engine.document())
        # H.150. The road underlay's POINTS, on their own route. The map fetches
        # this once per scenario; keeping it out of /api/state stops tens of
        # kilobytes of static geometry riding every SSE tick.
        if self.path.startswith("/api/road"):
            return self._json(self.engine.road_points())
        if self.path.startswith("/events"):
            return self._sse()
        if self.path in ("/", "/index.html"):
            return self._page()
        return self._static()

    # ── responses ────────────────────────────────────────────────────────────
    def _json(self, obj):
        body = json.dumps(obj, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _page(self):
        path = _HERE / "page.html"
        body = (path.read_bytes() if path.exists()
                else b"<h1>live</h1><p>page.html missing</p>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    #: Only these are servable, and only from this directory. The process
    #: holds fleet decryption keys from milestone 4 — an open static handler
    #: on it would be a file-disclosure surface, so the extension allowlist and
    #: the containment check below are both load-bearing.
    STATIC_TYPES = {
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".json": "application/json",
        ".svg": "image/svg+xml",
    }

    def _static(self):
        rel = self.path.split("?", 1)[0].lstrip("/")
        target = (_HERE / rel).resolve()
        try:
            target.relative_to(_HERE)          # no traversal out of live/
        except ValueError:
            return self.send_error(403)
        if target.suffix not in self.STATIC_TYPES or not target.is_file():
            return self.send_error(404)
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", self.STATIC_TYPES[target.suffix])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        last_version = -1
        next_pos = 0.0
        hz = max(position_hz(), 0.1)
        try:
            while True:
                # On shutdown, push ONE final frame before closing. Measured
                # without it: a connected client's last frame carried a null
                # verdict total, and a reload could not recover because the
                # server had gone. A viewer must never be left holding a state
                # that was about to change.
                if getattr(self.server, "stopping", False):
                    try:
                        self._event("state", self.engine.document())
                    except Exception:
                        pass
                    return
                eng = self.engine
                # COALESCE: send the CURRENT document once, however many
                # parses happened since. Never a backlog.
                if eng.version != last_version:
                    doc = eng.document()
                    self._event("state", doc)
                    last_version = eng.version

                now = time.monotonic()
                if now >= next_pos:
                    doc = eng.document()
                    self._event("positions", {
                        "positions": doc["positions"],
                        "subscriber": doc["subscriber"],
                        "stale": doc["stale"],
                    })
                    next_pos = now + 1.0 / hz
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError,
                OSError):
            return

    def _event(self, name: str, payload) -> None:
        data = json.dumps(payload, default=str)
        self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode("utf-8"))
        self.wfile.flush()


class LiveServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, engine: LiveEngine):
        super().__init__(addr, _Handler)
        self.engine = engine
        self.stopping = False

    def shutdown_all(self):
        self.stopping = True
        self.shutdown()
        self.server_close()


def serve(engine: LiveEngine, addr: Optional[str] = None,
          prt: Optional[int] = None) -> LiveServer:
    """Start the HTTP server on a thread and return it."""
    srv = LiveServer((addr or bind_addr(), prt if prt is not None else port()),
                     engine)
    threading.Thread(target=srv.serve_forever, daemon=True,
                     name="live-http").start()
    return srv
