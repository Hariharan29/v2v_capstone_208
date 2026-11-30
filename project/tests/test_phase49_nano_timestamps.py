#!/usr/bin/env python3
"""Phase 49 — nanosecond log timestamps (Fix D, FINDINGS 30.5 / H.114).

The change has two halves and EITHER ALONE IS A NO-OP, which is the whole
reason it was deferred rather than done piecemeal:

    the capture must pass `-t`      ... or there are no nanoseconds to read
    the parser must have a fraction ... or the nanoseconds are discarded

`RE_TS` used to be `\\b(\\d{2}):(\\d{2}):(\\d{2})\\b`. Its `\\b` does not even match
inside an RFC3339 prefix — the `T` before the hour is a word character — so a
`-t` capture parsed EXACTLY as before, silently. These checks pin both halves
together, and pin the thing that must NOT change: an old whole-second capture
still reads as it always did, so every recorded number stands.

    python tests/test_phase49_nano_timestamps.py
"""
from __future__ import annotations

import ast
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

import analyse_sweep as A                     # noqa: E402

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" — {detail}" if detail else ""))


def _nano(sec, frac="000000000", who="vehicle-1", msg="x"):
    return f"{who}  | 2026-08-18T19:07:{sec:02d}.{frac}Z 19:07:{sec:02d} [INFO] {msg}"


def _hhmmss(sec, who="vehicle-1", msg="x"):
    return f"{who}  | 19:07:{sec:02d} [INFO] {msg}"


# ── [A] the pattern ─────────────────────────────────────────────────────────
def test_pattern():
    print("\n[A] RE_TS still matches whole seconds, and now takes a fraction")
    m = A.RE_TS.search("vehicle-1  | 19:07:31 [INFO] hello")
    check("a bare HH:MM:SS still matches", bool(m))
    check("its fractional group is None when absent",
          m and m.group(4) is None)
    m2 = A.RE_TS.search("1:M 18 Aug 2026 19:07:30.054 * saving")
    check("a millisecond stamp is captured, not truncated",
          bool(m2) and m2.group(4) == "054", m2.groups() if m2 else None)
    check("'5' means half a second, not five nanoseconds",
          abs(A._frac("5") - 0.5) < 1e-12, A._frac("5"))
    check("nine digits round-trip", abs(A._frac("123456789") - 0.123456789) < 1e-12)


# ── [B] mode selection ──────────────────────────────────────────────────────
def test_mode_selection():
    print("\n[B] a file is read in ONE mode, chosen by what it mostly carries")
    _, mode, _ = A.line_times([_hhmmss(s) for s in range(10)])
    check("an old capture reads as hh:mm:ss", mode == "hh:mm:ss", mode)
    _, mode, _ = A.line_times([_nano(s) for s in range(10)])
    check("a -t capture reads as rfc3339-nano", mode == "rfc3339-nano", mode)

    # The dangerous case: a handful of RFC3339 lines inside an old capture.
    # Mixing the two would put epoch seconds (1.7e9) beside seconds-in-a-day
    # (69,000) in the same sort key and destroy the ordering.
    mixed = [_hhmmss(s) for s in range(10)] + [_nano(1)]
    times, mode, _ = A.line_times(mixed)
    check("a mostly-old file stays in hh:mm:ss", mode == "hh:mm:ss", mode)
    check("no key is an epoch second in that file",
          all(t is None or t < 200000 for t in times),
          [t for t in times if t and t >= 200000])


# ── [C] the point of the change ─────────────────────────────────────────────
def test_nano_separates_a_shared_second():
    print("\n[C] nanoseconds separate lines that tie on a whole second")
    # FINDINGS 30: 100% of 108,250 timestamped lines shared their second with
    # another container. Under hh:mm:ss these two are indistinguishable and the
    # stable sort keeps file order; under -t the later one really is later.
    lines = [_nano(31, "900000000", who="vehicle-2", msg="second"),
             _nano(31, "100000000", who="vehicle-1", msg="first")]
    out = A.chronological("\n".join(lines)).splitlines()
    check("the earlier nanosecond sorts first", "first" in out[0], out[0][:60])

    same = [_hhmmss(31, who="vehicle-2", msg="second"),
            _hhmmss(31, who="vehicle-1", msg="first")]
    out2 = A.chronological("\n".join(same)).splitlines()
    check("without -t the tie is preserved in file order, not invented",
          "second" in out2[0], out2[0][:60])


# ── [D] the old behaviour is UNCHANGED ──────────────────────────────────────
def _reference_chronological(text: str) -> str:
    """The pre-Fix-D implementation, verbatim, as the regression reference.

    Kept here rather than described in prose: an assertion that the new code
    'behaves the same' is only worth what the comparison is against.
    """
    rx = re.compile(r"\b(\d{2}):(\d{2}):(\d{2})\b")
    lines = text.splitlines()
    if not lines:
        return text
    keys, last, n_ts = [], -1, 0
    prev, day = {}, {}
    for ln in lines:
        m = rx.search(ln)
        if m:
            t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            n_ts += 1
            c = ln.split("|")[0].strip() if "|" in ln else ""
            p = prev.get(c)
            if p is not None and t < p - 43200:
                day[c] = day.get(c, 0) + 1
            prev[c] = t
            t += 86400 * day.get(c, 0)
            last = t
        keys.append(last)
    if n_ts < len(lines) // 2:
        return text
    order = sorted(range(len(lines)), key=lambda i: (keys[i], i))
    return "\n".join(lines[i] for i in order)


def test_old_captures_are_untouched():
    print("\n[D] an hh:mm:ss capture orders exactly as it did before Fix D")
    # Block-shaped, which is the shape `docker compose logs` produces (H.61),
    # plus a banner with no timestamp and a midnight rollover.
    lines = ["Attaching to vehicle-1, vehicle-2"]
    lines += [f"vehicle-1  | 23:59:{s:02d} [INFO] a{s}" for s in (57, 58, 59)]
    lines += [f"vehicle-1  | 00:00:{s:02d} [INFO] a{s}" for s in (0, 1)]
    lines += [f"vehicle-2  | 23:59:{s:02d} [INFO] b{s}" for s in (57, 58, 59)]
    lines += [f"vehicle-2  | 00:00:{s:02d} [INFO] b{s}" for s in (0, 1)]
    text = "\n".join(lines)
    check("byte-identical to the reference implementation",
          A.chronological(text) == _reference_chronological(text))

    banner_first = A.chronological(text).splitlines()[0]
    check("an untimestamped banner still sorts to the top",
          banner_first.startswith("Attaching"), banner_first)

    check("a file with too few timestamps is returned untouched",
          A.chronological("no stamps here\nnor here\nnor here") ==
          "no stamps here\nnor here\nnor here")


# ── [E] ONE parser, not two ─────────────────────────────────────────────────
def test_one_timestamp_parser():
    print("\n[E] the replay tail parses nothing of its own")
    src = io.open(ROOT / "benchmark" / "live" / "tail.py", encoding="utf-8").read()
    tree = ast.parse(src)
    # Asserted on the CODE, never on the text: this module's docstring quotes
    # the old pattern in order to say it is gone, and a grep would read its own
    # explanation as the violation (the self-match trap, 5 recorded instances).
    compiles = [n for n in ast.walk(tree)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "compile"]
    check("no re.compile survives in tail.py", not compiles,
          [ast.dump(c)[:80] for c in compiles])
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "line_times"]
    check("_line_offsets delegates to analyse_sweep.line_times", bool(calls))

    sys.path.insert(0, str(ROOT / "benchmark" / "live"))
    from tail import _line_offsets                    # noqa: E402
    off = _line_offsets([_nano(31, "500000000"), _nano(33, "000000000")])
    check("the tail reads nanoseconds too", abs(off[1] - 1.5) < 1e-9, off)
    off2 = _line_offsets(["banner", _hhmmss(31), _hhmmss(33)])
    check("and an old capture still paces in whole seconds",
          off2 == [0.0, 0.0, 2.0], off2)


# ── [F] the capture side ────────────────────────────────────────────────────
def _command_lines(path: Path, needle: str):
    """Non-comment lines invoking something. Comments are prose, not behaviour."""
    out = []
    for ln in io.open(path, encoding="utf-8").read().splitlines():
        s = ln.strip()
        if s.startswith("#") or needle not in s:
            continue
        out.append(s)
    return out


def test_captures_pass_dash_t():
    print("\n[F] every capture site actually passes -t")
    for rel, needle in (("benchmark/live_capture.sh", "CAPTURE_CMD="),
                        ("benchmark/collect_run.sh", "docker compose logs")):
        got = _command_lines(ROOT / rel, needle)
        check(f"{rel}: the capture command carries -t",
              got and all(" -t" in g for g in got), got)
    got = _command_lines(ROOT / "benchmark" / "run_penetration_sweep.sh",
                         "docker compose")
    logs = [g for g in got if " logs " in g]
    check("run_penetration_sweep.sh: the per-cell capture carries -t",
          logs and all(" -t " in g for g in logs), logs)
    # preflight_reproduce.py no longer captures directly: since H.140.2 its
    # smoke recipe is `bash run.sh ... --duration`, which hands off to stop.sh.
    # Fix D's guarantee is that every path PRODUCING a capture keeps nanosecond
    # timestamps, so a file that delegates must point at something that does —
    # and that target must itself carry -t. Accepting "mentions run.sh" would
    # let a future edit route this through a capture without -t.
    pr = io.open(ROOT / "preflight_reproduce.py", encoding="utf-8",
                 errors="replace").read()
    direct = _command_lines(ROOT / "preflight_reproduce.py", "docker compose logs")
    if direct:
        check("preflight_reproduce.py: the smoke capture carries -t",
              all(" -t" in g for g in direct), direct)
    else:
        delegates = "run.sh" in pr and "stop.sh" in pr
        stop_caps = _command_lines(ROOT / "stop.sh", "docker compose logs")
        check("preflight_reproduce.py: delegates its capture to stop.sh",
              delegates, "it neither captures nor names what does")
        check("preflight_reproduce.py: and stop.sh's capture carries -t",
              stop_caps and all(" -t" in g for g in stop_caps), stop_caps)


def main():
    print("=" * 74)
    print("  PHASE 49 — nanosecond log timestamps (Fix D)")
    print("=" * 74)
    test_pattern()
    test_mode_selection()
    test_nano_separates_a_shared_second()
    test_old_captures_are_untouched()
    test_one_timestamp_parser()
    test_captures_pass_dash_t()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)


if __name__ == "__main__":
    main()
