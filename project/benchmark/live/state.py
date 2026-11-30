"""
state.py — document assembly and the single-source-of-truth rule (SPEC §6)
==========================================================================
This module owns the rule H.80 exists to protect: **the dashboard must not
become a second source of truth.** `benchmark/dashboard.py` obeys it by taking
every number from `analyse_sweep.analyse()`. A LIVE view is harder, because
`analyse()` costs ~0.08 s/MB and a screen that only moves every couple of
seconds looks broken.

The resolution, stated as code rather than as intent:

  1. Every panel value is a field of the most recent `analyse()` result. This
     module passes `analysis` through VERBATIM — it does not reshape, round,
     rename, or derive.
  2. Between parses only PURE MONOTONIC LINE COUNTS advance. Nothing derived,
     nothing averaged, no rate, no precision. A precision that drifts between
     parses would be a second implementation of precision.
  3. On a completed parse those counters are RESET to the analyser's values,
     never reconciled. Reconciliation is how two sources of truth start
     disagreeing slowly instead of loudly.
  4. Anything advanced under (2) is flagged so the page can render it as
     provisional.

The counters reuse `analyse_sweep`'s OWN compiled patterns. Writing fresh
regexes here — even correct ones — would be exactly the duplication the rule
forbids, and it is verified: on the shipped smoke log the two tiers count
5,250 and 24, identical to `verdict.total` and `blacklist.total`.

A NOTE ON THE SPEC'S PLACEHOLDER KEYS
-------------------------------------
SPEC §6 sketches `interpolated: {verdicts, detections}`. "Detections" is
ambiguous in this project — every `[IDS] sender=` line IS a malicious verdict.
The two things that actually exist are the analyser's own two tiers: tier A
verdicts and tier B blacklists. Those are the keys used here.

Owner: benchmark
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

_BENCH = Path(__file__).resolve().parent.parent
if str(_BENCH) not in sys.path:
    sys.path.insert(0, str(_BENCH))

import analyse_sweep as A          # noqa: E402  — the ONE metric implementation
import dashboard as D              # noqa: E402  — reuse its replay-line patterns

#: SPEC §12. Registered in common/runtime_config.py with compose=False.
#: Read with `or` rather than a default argument — H.75.10: a passthrough with
#: an empty default SETS the variable to an empty string, and that must fall
#: back like an absent one.
DEFAULT_ANALYSE_INTERVAL_S = "2.0"


def analyse_interval_s() -> float:
    return float(os.environ.get("DASH_ANALYSE_INTERVAL_S") or
                 DEFAULT_ANALYSE_INTERVAL_S)


# ─────────────────────────────────────────────────────────────────────────────
# When to parse
# ─────────────────────────────────────────────────────────────────────────────
class AnalysisScheduler:
    """SPEC §4.4 — the interval is a FLOOR, not a period.

    `analyse()` grows linearly with the log, ~0.08 s/MB warm, so on a long
    20-vehicle cell one parse can exceed the interval. Treating the interval as
    a period would then queue parses faster than they complete. Treating it as
    a floor means: wait at least `interval`, and if the last parse took longer,
    start the next as soon as the previous finished.

    Deliberately holds no thread. The caller owns concurrency, which keeps this
    policy testable with a fake clock.
    """

    def __init__(self, interval_s: Optional[float] = None) -> None:
        self.interval_s = (analyse_interval_s() if interval_s is None
                           else interval_s)
        self.last_started: Optional[float] = None
        self.last_finished: Optional[float] = None
        self.last_duration_s: Optional[float] = None
        self.parses = 0

    def should_parse(self, now: float, grew: bool) -> bool:
        if not grew:
            return False
        if self.last_finished is None:
            return True
        return (now - self.last_finished) >= self._effective_gap()

    def _effective_gap(self) -> float:
        # A parse slower than the interval sets the floor to zero: the next one
        # may start immediately after the previous finished.
        if self.last_duration_s is not None and \
                self.last_duration_s >= self.interval_s:
            return 0.0
        return self.interval_s

    def started(self, now: float) -> None:
        self.last_started = now

    def finished(self, now: float) -> None:
        if self.last_started is not None:
            self.last_duration_s = now - self.last_started
        self.last_finished = now
        self.parses += 1


# ─────────────────────────────────────────────────────────────────────────────
# The state
# ─────────────────────────────────────────────────────────────────────────────
class LiveState:
    """Assembles the document served at /api/state and over SSE."""

    def __init__(self, mode: str = "live", clock=time.time) -> None:
        if mode not in ("live", "replay"):
            raise ValueError("mode must be 'live' or 'replay', got %r" % mode)
        self.mode = mode
        self._clock = clock
        self._started = clock()

        self._analysis: Optional[Dict[str, Any]] = None
        self._analysed_at: Optional[float] = None
        self._analysed_chars = 0

        # tier A / tier B, advanced between parses, RESET on every parse
        self._interp_verdicts = 0
        self._interp_blacklists = 0
        self._interp_active = False

        self._run_meta: Dict[str, Any] = {}
        self.notices: List[str] = []

    # ── rule 1: verbatim ─────────────────────────────────────────────────────
    def on_parse(self, analysis: Dict[str, Any], text: str) -> None:
        """Adopt a completed `analyse()` result.

        RULE 3: the interpolated counters are RESET to the analyser's values,
        not reconciled with them. Any drift accumulated since the last parse is
        discarded, which is the point — the analyser is right by definition.
        """
        self._analysis = analysis            # stored as given, never reshaped
        self._analysed_at = self._clock()
        self._analysed_chars = len(text)

        self._interp_verdicts = int(
            (analysis.get("verdict") or {}).get("total") or 0)
        self._interp_blacklists = int(
            (analysis.get("blacklist") or {}).get("total") or 0)
        self._interp_active = False

        self._run_meta = _run_metadata(analysis, text)

    # ── rule 2: only monotonic line counts ───────────────────────────────────
    def note_new_text(self, new_text: str) -> None:
        """Advance the provisional counters over text arrived since the parse.

        Counts ONLY. No rate, no precision, no average — see the module
        docstring. Uses `analyse_sweep`'s own patterns so a count here can never
        mean something different from a count there.
        """
        if not new_text:
            return
        n_v = (len(A.RE_V_NAMED.findall(new_text)) +
               len(A.RE_V_UNKNOWN.findall(new_text)))
        n_b = len(A.RE_BLACKLIST.findall(new_text))
        if n_v or n_b:
            self._interp_verdicts += n_v
            self._interp_blacklists += n_b
            self._interp_active = True

    # ── the document ─────────────────────────────────────────────────────────
    def document(self,
                 positions: Optional[Dict[str, Any]] = None,
                 subscriber: Optional[Dict[str, Any]] = None,
                 log_bytes: int = 0) -> Dict[str, Any]:
        now = self._clock()
        run = dict(self._run_meta)
        run["elapsed_s"] = round(now - self._started, 3)
        run["log_bytes"] = log_bytes

        return {
            "mode": self.mode,
            "run": run,
            "analysis": self._analysis,
            "analysis_age_s": (None if self._analysed_at is None
                               else round(now - self._analysed_at, 3)),
            "analysis_chars": self._analysed_chars,
            # RULE 4 — the page renders these as provisional while `active`
            "interpolated": {
                "active": self._interp_active,
                "verdicts": self._interp_verdicts,
                "blacklists": self._interp_blacklists,
            },
            # H.145 — WHO has been blacklisted, for the map's verdict ring.
            # Taken straight from the analyser; the page never derives it.
            "blacklisted": sorted((self._analysis or {})
                                  .get("blacklisted_senders") or {}),
            "positions": positions or {},
            "subscriber": subscriber or {
                "verified": 0, "failed": 0, "dropped": 0, "lru_evicted": 0},
            "notices": list(self.notices),
        }

    # ── introspection, for tests ─────────────────────────────────────────────
    @property
    def analysis(self) -> Optional[Dict[str, Any]]:
        return self._analysis


# ─────────────────────────────────────────────────────────────────────────────
# Run metadata — only what the log actually states
# ─────────────────────────────────────────────────────────────────────────────
def _run_metadata(analysis: Dict[str, Any], text: str) -> Dict[str, Any]:
    """Everything here is READ, never inferred.

    A field the log does not state stays None. Guessing a scenario, or assuming
    the artifact threshold was in force when the log says otherwise, is how a
    header becomes a confident lie — and the header is what makes every number
    on screen quotable.
    """
    meta: Dict[str, Any] = {
        "segment": None,          # H.125: which run segment this describes
        "segments": 1,
        "scenario": None,
        # H.122: the SET, not the first one seen. `scenario` took whichever
        # replay line the search happened to hit first, which is correct only
        # because H.57 pinned REPLAY_SCENARIO to a single map. `all` is still a
        # legal setting, and under it the old field named one map out of four
        # while the page drew every vehicle on one frame labelled with it —
        # the "plausible but false single frame" the M1/M2 rule exists to
        # forbid. The map now refuses to draw when this holds more than one.
        "scenarios": [],
        "split": None,
        "fleet": analysis.get("receivers"),
        "attackers": analysis.get("n_attackers"),
        "threshold": None,
        "threshold_source": None,
    }

    # H.125. `text` here is already the CURRENT segment, so every field below
    # describes the fleet ON SCREEN. The segment count comes from the analyser,
    # which is the only scope that saw the whole log.
    meta["segments"] = analysis.get("segments") or 1
    meta["segment"] = analysis.get("segment") or 1

    m = A.RE_THRESH_SRC.search(text)
    if m:
        meta["threshold"] = m.group(1)
        meta["threshold_source"] = m.group(2)

    # Reuse the dashboard's replay-line patterns rather than writing new ones.
    seen = []
    for m2 in D.RE_BENIGN_REPLAY.finditer(text):
        if m2.group(2) not in seen:
            seen.append(m2.group(2))
        meta["split"] = meta["split"] or m2.group(3)
    for m2 in D.RE_ATTACK_REPLAY.finditer(text):
        if m2.group(3) not in seen:
            seen.append(m2.group(3))
        meta["split"] = meta["split"] or m2.group(4)

    meta["scenarios"] = sorted(seen)
    # `scenario` stays a single value ONLY when the run really used one. Under
    # a multi-map run it is None rather than an arbitrary pick, because a
    # header that names one of four maps is worse than a header that admits it
    # cannot name one.
    meta["scenario"] = seen[0] if len(seen) == 1 else None

    return meta
