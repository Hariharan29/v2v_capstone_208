"""
tail.py — byte-cursor reader over a growing container log (DASHBOARD_SPEC §4)
=============================================================================
The live dashboard reads the same text `analyse_sweep.analyse()` reads, from a
file that is still being written by

    docker compose logs -f -t --no-color > <tag>.live.log

WHAT THIS MODULE DELIBERATELY DOES NOT DO
-----------------------------------------
**It does not order anything.** `analyse()` calls `chronological()` itself, and
that call is load-bearing: H.61 measured per-class detection reading 0.0% on a
run that detected almost everything, because `docker compose logs` emits
per-container BLOCKS and the ordered pass closed every campaign before the
first verdict arrived. A followed stream arrives interleaved, so it is tempting
to skip the re-sort — but a container that RESTARTS re-emits its history, and
then the tail is blocked again. Sorting here, or pre-sorting to "help", would
put a second ordering implementation in the project. There is one, it lives in
`analyse_sweep`, and this module feeds it raw text.

**It does not parse metrics.** Not one regex here produces a number that
reaches a panel.

DECODING
--------
The cursor is over BYTES, because a growing file must be resumed at an exact
offset. UTF-8 characters can straddle a read boundary, so an incremental
decoder carries the partial sequence across reads. `errors="replace"` matches
how every existing consumer of these logs opens them.

Owner: benchmark
"""
from __future__ import annotations

import codecs
import os
import sys
from pathlib import Path
from typing import List

_BENCH = Path(__file__).resolve().parent.parent
if str(_BENCH) not in sys.path:
    sys.path.insert(0, str(_BENCH))

import analyse_sweep as A          # noqa: E402  — the ONE timestamp parser


class LogTail:
    """Incremental reader over a file that is still growing.

    Parameters
    ----------
    path   : str   — the log being followed
    poll_s : float — advisory poll interval for a caller-owned loop. This class
                     never sleeps and never starts a thread; the caller decides
                     when to `poll()`.
    """

    def __init__(self, path: str, poll_s: float = 0.5) -> None:
        self.path = path
        self.poll_s = poll_s
        self._cursor = 0
        self._chunks: List[str] = []
        self._joined: str | None = None          # cache for text()
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._grew = False
        self._taken = 0
        self.truncations = 0
        self.bytes_read = 0

    # ── reading ──────────────────────────────────────────────────────────────
    def poll(self) -> int:
        """Read whatever has been appended. Returns the number of bytes read.

        Detects truncation: a follower that restarts recreates the file, so the
        size drops below our cursor. Resuming at the old offset would then read
        from the middle of a fresh file and produce text that never existed.
        """
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return 0

        if size < self._cursor:
            self._reset()

        if size == self._cursor:
            return 0

        with open(self.path, "rb") as f:
            f.seek(self._cursor)
            raw = f.read(size - self._cursor)

        if not raw:
            return 0

        self._cursor += len(raw)
        self.bytes_read += len(raw)
        chunk = self._decoder.decode(raw)
        if chunk:
            self._chunks.append(chunk)
            self._joined = None
        self._grew = True
        return len(raw)

    def _reset(self) -> None:
        self.truncations += 1
        self._cursor = 0
        self._chunks = []
        self._joined = None
        self._taken = 0
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    # ── the interface the rest of the package uses ───────────────────────────
    def text(self) -> str:
        """Everything read so far, as one string — what `analyse()` is fed."""
        if self._joined is None:
            self._joined = "".join(self._chunks)
            # collapse to a single chunk so repeated joins stay cheap
            self._chunks = [self._joined] if self._joined else []
        return self._joined

    def grew(self) -> bool:
        """True if bytes have arrived since the last `mark_analysed()`."""
        return self._grew

    def mark_analysed(self) -> None:
        """Called by the scheduler once `analyse()` has consumed `text()`."""
        self._grew = False

    def take_new(self) -> str:
        """Text admitted since the previous call.

        A tail must report its own increment rather than let a caller slice
        `text()` by length: that slicing assumes growth is APPEND-ONLY, which is
        true here and NOT true of `ReplayTail`. Keeping the assumption inside
        each tail is what lets the engine treat them identically.
        """
        t = self.text()
        new = t[self._taken:]
        self._taken = len(t)
        return new

    # ── introspection ────────────────────────────────────────────────────────
    @property
    def cursor(self) -> int:
        return self._cursor

    def __len__(self) -> int:
        return len(self.text())


class ReplayTail:
    """A tail over a COMPLETE log, released at the rate the run produced it.

    DASHBOARD_SPEC §10. Presents exactly `LogTail`'s interface — `poll()`,
    `text()`, `grew()`, `mark_analysed()`, `cursor` — so everything downstream
    is identical in live and replay. That is the point: replay must exercise
    the real pipeline, not a parallel one.

    PACING IS NOT ORDERING. This class decides WHEN a line becomes visible; it
    never reorders anything, and `analyse()` still applies `chronological()` to
    whatever prefix it is handed. The offsets below are monotonically clamped,
    so a line whose clock appears to move backwards is released with its
    predecessor rather than being sorted anywhere.

    Pacing inherits the log's own resolution, which is WHOLE SECONDS
    (FINDINGS §30). Replay is therefore second-granular. That is a property of
    the capture, not of this class, and it does not affect any number — only
    the smoothness of the playback.

    `speed=0` releases everything immediately, which is what tests want.
    """

    def __init__(self, path: str, speed: float = 1.0, clock=None) -> None:
        import time as _time
        self.path = path
        self.speed = float(speed)
        self._clock = clock or _time.monotonic
        self._started: float | None = None

        raw = open(path, "rb").read()
        self._full = raw.decode("utf-8", errors="replace")
        self._lines = self._full.splitlines(keepends=True)
        self._offsets = _line_offsets(self._lines)

        # Admission order is BY TIME; emission order stays FILE order.
        self._by_time = sorted(range(len(self._lines)),
                               key=lambda i: (self._offsets[i], i))
        self._admitted = [False] * len(self._lines)
        self._pending: set = set()
        self._next = 0                     # pointer into _by_time
        self._n_released = 0
        self._joined: str | None = ""
        self._taken = 0
        self._grew = False
        self.truncations = 0
        self.total_lines = len(self._lines)
        self.span_s = max(self._offsets) if self._offsets else 0.0

    def poll(self) -> int:
        """Admit every line whose own timestamp has arrived.

        Not a prefix of the file: a capture is container-BLOCKED, so the line
        that happened next is usually far away in the file. Admission is by
        time; `text()` still emits in file order.
        """
        if self._started is None:
            self._started = self._clock()
        if self._next >= len(self._by_time):
            return 0

        if self.speed <= 0:
            limit = None                   # admit everything
        else:
            limit = (self._clock() - self._started) * self.speed

        n_bytes = 0
        while self._next < len(self._by_time):
            i = self._by_time[self._next]
            if limit is not None and self._offsets[i] > limit:
                break
            self._admitted[i] = True
            self._pending.add(i)
            n_bytes += len(self._lines[i].encode("utf-8"))
            self._n_released += 1
            self._next += 1

        if not n_bytes:
            return 0
        self._joined = None
        self._grew = True
        return n_bytes

    def text(self) -> str:
        """The admitted lines, in FILE order — what a truncated capture holds."""
        if self._joined is None:
            self._joined = "".join(
                ln for ln, ok in zip(self._lines, self._admitted) if ok)
        return self._joined

    def take_new(self) -> str:
        """Lines admitted since the previous call, in file order.

        `text()` is NOT append-only here — a later admission can land earlier in
        the file — so the increment cannot be recovered by slicing.
        """
        if not self._pending:
            return ""
        out = "".join(self._lines[i] for i in sorted(self._pending))
        self._pending = set()
        return out

    def grew(self) -> bool:
        return self._grew

    def mark_analysed(self) -> None:
        self._grew = False

    @property
    def cursor(self) -> int:
        return len(self.text().encode("utf-8"))

    @property
    def finished(self) -> bool:
        return self._next >= len(self._by_time)

    @property
    def progress(self) -> float:
        return (self._n_released / len(self._lines)) if self._lines else 1.0

    def __len__(self) -> int:
        return len(self.text())


def _line_offsets(lines) -> list:
    r"""Seconds from the EARLIEST timestamp in the file, one per line.

    Parsing is `analyse_sweep.line_times()` and nothing else. This module used
    to carry its own `\b(\d{2}):(\d{2}):(\d{2})\b`, which meant the project had
    two timestamp patterns — and when Fix D widened one of them for `-t`
    captures, a private copy would have left the replay pacing on whole seconds
    while the analysis ran on nanoseconds. Two copies of one setting, wrong
    copy silently wins, is the failure this project has recorded twelve times.
    Importing the parser is not importing the ORDERING: admission is by time,
    emission is in file order, and `chronological()` remains the only ordering
    implementation.

    Deliberately NOT clamped non-decreasing. An earlier version was, to make
    admission a simple forward walk — and on a container-BLOCKED capture, which
    is the shape `docker compose logs` produces, that paced the first
    container's entire block across the whole run and then released everything
    else at once. Measured: a 60x replay jumped from 10% to 100% in one step.

    Untimestamped lines inherit the previous line's offset, so a wrapped
    traceback is admitted with the line it belongs to; leading lines with
    nothing to inherit start at zero.
    """
    times, _mode, _n = A.line_times(lines)
    known = [v for v in times if v is not None]
    base = min(known) if known else 0.0
    # a leading untimestamped banner belongs at the start
    return [(base if v is None else v) - base for v in times]
