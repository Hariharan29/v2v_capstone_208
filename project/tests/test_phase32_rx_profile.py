#!/usr/bin/env python3
"""
test_phase32_rx_profile.py — BUILD_PLAN H.62
=============================================
A 0.50-penetration sweep cell discarded 798 messages with

    REPLAY/SKEW REJECTED: message age 30.3s exceeds +/-30.0s window

sustained across the run (ages 30.0-92.7 s, median 30.8). Two synchronous calls
run inline on the event loop per received message, and the reception loop is
strictly serial, so one message completes before the next is read:

    vehicle.py:437   verify_and_decrypt_full()
    vehicle.py:492   ids.ingest()   -> Stage 1 LightGBM, then the Stage 2 TCN

An earlier note attributed the backlog to VERIFICATION. That was never
measured, and Stage 2 — a PyTorch convolution stack that runs only on messages
Stage 1 flags, which is exactly what rises with penetration — is the better
suspect. This instrumentation settles it.

THE POINT IS `busy_total`, NOT the means. It is time-in-stage over elapsed wall
time, so it distinguishes the two remedies:

    BLOCKED   (busy_total well under 1.0)  a single-worker executor fixes it
    SATURATED (busy_total near 1.0)        an executor CANNOT — a worker thread
                                           shares the same core, so the backlog
                                           just moves into the executor queue

  [1] stages accumulate, and busy is a wall-time fraction
  [2] the timer records even when the body raises — failed work still burned CPU
  [3] the saturation warning fires above the threshold and not below
  [4] IDS_RX_PROFILE=0 disables it entirely
  [5] the summary line round-trips through analyse_sweep
  [6] one profile per vehicle, SHARED between vehicle.py and ids_inference.py
  [7] Stage 2 is timed inside the cascade, and the module is COPYed into the
      image (a missing COPY is an ImportError at startup — the H.50 lesson)

Run: python3 tests/test_phase32_rx_profile.py
"""
from __future__ import annotations

import importlib
import io
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "benchmark"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _fresh(**env):
    for k in ("IDS_RX_PROFILE", "IDS_RX_PROFILE_EVERY_S"):
        os.environ.pop(k, None)
    os.environ.update({k: str(v) for k, v in env.items()})
    import rx_profile
    rx_profile = importlib.reload(rx_profile)
    rx_profile.LOG_EVERY_S = 1e9          # never auto-flush; flush() is explicit
    rx_profile._profiles.clear()
    return rx_profile


def _capture(mod):
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    mod.logger.addHandler(h)
    mod.logger.setLevel(logging.INFO)
    return buf, h


def _summary(buf):
    lines = [l for l in buf.getvalue().splitlines() if "window=" in l]
    return lines[-1] if lines else ""


def test_accumulation_and_busy():
    m = _fresh()
    buf, h = _capture(m)
    try:
        p = m.get_profile("vehicle_01")
        for _ in range(20):
            p.message()
            with p.timer("verify"):
                time.sleep(0.001)
            with p.timer("ingest"):
                time.sleep(0.004)
        p.flush()
        line = _summary(buf)
        check("[1] a summary line is emitted", "RxProfile:vehicle_01" in line, line)
        check("[1] every message is counted", "msgs=20" in line, line)
        check("[1] each stage reports its own n", "verify: n=20" in line
              and "ingest: n=20" in line, line)
        check("[1] a stage never exercised reports n=0, not a fabricated 0.0 ms",
              "stage2: n=0" in line, line)

        import re
        bv = float(re.search(r"verify: .*?busy=([\d.]+)", line).group(1))
        bi = float(re.search(r"ingest: .*?busy=([\d.]+)", line).group(1))
        bt = float(re.search(r"busy_total=([\d.]+)", line).group(1))
        check("[1] busy is a wall-time FRACTION, so it stays within [0, 1]",
              0.0 <= bv <= 1.0 and 0.0 <= bi <= 1.0, f"verify={bv} ingest={bi}")
        check("[1] the slower stage has the larger busy share",
              bi > bv, f"ingest={bi} verify={bv}")
        check("[1] busy_total is the sum of the TOP-LEVEL stages",
              abs(bt - (bv + bi)) < 0.02, f"total={bt} parts={bv + bi}")
        # H.64. The first real measurement reported busy_total up to 2.03 on a
        # single core, because stage2 runs INSIDE ingest and was being added a
        # second time. The per-stage bounds check above passed throughout — the
        # TOTAL is what needed bounding, and did not have it.
        check("[1] busy_total itself cannot exceed 1.0 per core",
              bt <= 1.0 + 1e-6,
              f"busy_total={bt} — above 1.0 means either a nested stage is "
              f"counted twice (H.64) or the numerator and denominator use "
              f"DIFFERENT clocks (H.67: perf_counter for durations against "
              f"monotonic for the window drifts under load)")
    finally:
        m.logger.removeHandler(h)


def test_nested_stage_not_double_counted():
    """H.64 — stage2 is nested inside ingest. Timing both is correct and useful
    for attribution, but adding both to the total is not."""
    m = _fresh()
    buf, h = _capture(m)
    try:
        p = m.get_profile("vehicle_09")
        for _ in range(10):
            with p.timer("ingest"):          # the OUTER stage
                with p.timer("stage2"):      # nested, as the real code nests it
                    time.sleep(0.002)
        p.flush()
        line = _summary(buf)
        import re
        bt = float(re.search(r"busy_total=([\d.]+)", line).group(1))
        bi = float(re.search(r"ingest: .*?busy=([\d.]+)", line).group(1))
        b2 = float(re.search(r"stage2: .*?busy=([\d.]+)", line).group(1))
        check("[1] a nested stage is reported", b2 > 0, line)
        check("[1] but is NOT added to busy_total", abs(bt - bi) < 1e-6,
              f"total={bt} ingest={bi} stage2={b2} — stage2 was double-counted")
        check("[1] stage2 <= ingest, since it runs inside it", b2 <= bi + 1e-6,
              f"stage2={b2} ingest={bi}")
    finally:
        m.logger.removeHandler(h)


def test_timer_records_on_exception():
    m = _fresh()
    buf, h = _capture(m)
    try:
        p = m.get_profile("vehicle_02")
        try:
            with p.timer("verify"):
                time.sleep(0.002)
                raise ValueError("verification failed")
        except ValueError:
            pass
        p.flush()
        check("[2] a raising body still records its time — failed verification "
              "burned the core too",
              "verify: n=1" in _summary(buf), _summary(buf))
    finally:
        m.logger.removeHandler(h)


def test_saturation_warning():
    m = _fresh()
    buf, h = _capture(m)
    try:
        # Busy is time/elapsed, so a tight loop of real sleeps inside the timer
        # drives it toward 1.0 — the saturated case.
        p = m.get_profile("vehicle_03")
        for _ in range(30):
            with p.timer("ingest"):
                time.sleep(0.003)
        p.flush()
        txt = buf.getvalue()
        check("[3] the SATURATED warning fires when the core is busy",
              "SATURATED" in txt, txt[-200:])
        check("[3] it says an executor cannot help, which is the actionable part",
              "cannot add throughput" in txt)

        buf2, h2 = _capture(m)
        try:
            p2 = m.get_profile("vehicle_04")
            with p2.timer("ingest"):
                time.sleep(0.001)
            time.sleep(0.05)              # mostly idle -> low busy
            p2.flush()
            check("[3] and does NOT fire on an idle receiver",
                  "SATURATED" not in buf2.getvalue(), buf2.getvalue()[-160:])
        finally:
            m.logger.removeHandler(h2)
    finally:
        m.logger.removeHandler(h)


def test_disable_switch():
    m = _fresh(IDS_RX_PROFILE=0)
    buf, h = _capture(m)
    try:
        p = m.get_profile("vehicle_05")
        for _ in range(50):
            p.message()
            with p.timer("ingest"):
                pass
        p.flush()
        check("[4] IDS_RX_PROFILE=0 records nothing and logs nothing",
              buf.getvalue() == "" and p._messages == 0,
              f"{len(buf.getvalue())} chars")
    finally:
        m.logger.removeHandler(h)


def test_roundtrip_through_analyser():
    m = _fresh()
    buf, h = _capture(m)
    try:
        p = m.get_profile("vehicle_06")
        for _ in range(12):
            p.message()
            with p.timer("verify"):
                time.sleep(0.0005)
            with p.timer("ingest"):
                time.sleep(0.003)
            with p.timer("stage2"):
                time.sleep(0.002)
        p.discard()
        p.flush()
        line = _summary(buf)
    finally:
        m.logger.removeHandler(h)

    import analyse_sweep as A
    check("[5] the analyser's header regex matches the emitted line",
          A.RE_RXPROF.search(line) is not None, line)
    stages = [g[0] for g in A.RE_RXPROF_STAGE.findall(line)]
    check("[5] all three stages are recovered", stages == ["verify", "ingest", "stage2"],
          f"{stages}")
    r = A.analyse("[vehicle_06] Initialising benign vehicle\n" + line)
    e = (r.get("rx_profile") or {}).get("vehicle_06") or {}
    check("[5] analyse() surfaces it under 'rx_profile'", bool(e), f"{r.get('rx_profile')}")
    check("[5] the discard count survives the round trip", e.get("discards") == 1,
          f"{e.get('discards')}")
    check("[5] the dominant stage is identifiable from the parsed output",
          e.get("stages", {}).get("ingest", {}).get("mean_busy", 0)
          > e.get("stages", {}).get("verify", {}).get("mean_busy", 1),
          f"{e.get('stages')}")


def test_shared_and_wired():
    m = _fresh()
    a = m.get_profile("vehicle_07")
    b = m.get_profile("vehicle_07")
    check("[6] one profile per vehicle, shared across callers", a is b,
          "vehicle.py and ids_inference.py must record into the SAME object, "
          "or the summary reports two unrelated halves of one message's cost")
    check("[6] different vehicles get different profiles",
          m.get_profile("vehicle_08") is not a)

    ids_src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
    check("[7] Stage 2 is timed inside the cascade",
          '_rxp.observe("stage2"' in ids_src)
    check("[7] the profile is read defensively, so engines built via __new__ "
          "cannot AttributeError",
          'getattr(self, "_rx_profile", None)' in ids_src)

    veh_src = (ROOT / "vehicle" / "vehicle.py").read_text(encoding="utf-8")
    for stage in ("verify", "ingest"):
        check(f"[7] vehicle.py times the {stage!r} stage",
              f'timer("{stage}")' in veh_src)
    check("[7] replay/skew discards are counted where they are detected",
          ".discard()" in veh_src)
    # The accessor exists BECAUSE tests build Vehicle via __new__, which never
    # runs __init__. Referring to self._rx_profile directly broke phase1 and
    # phase8b instantly — the H.38/H.47 trap. Pin the tolerant read so it
    # cannot be quietly replaced by a direct attribute access again.
    check("[7] the profiler is reached through a lazily-resolving accessor",
          'getattr(self, "_rx_profile", None)' in veh_src,
          "a direct self._rx_profile breaks every __new__-built Vehicle")

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    check("[7] rx_profile.py is COPYed into the image — a missing COPY is an "
          "ImportError at container startup (the H.50 lesson)",
          "COPY vehicle/rx_profile.py" in dockerfile)
    # H.65: benchmark/ is NOT in the image (vehicle modules are COPYed flat into
    # /app), so `docker compose run vehicle python3 /app/benchmark/...` failed
    # with "No such file or directory". The diagnostic has to be copied
    # explicitly, and only it — the rest of benchmark/ is host-side analysis
    # that would pull pandas/pyarrow into the runtime image.
    check("[7] the in-container Stage 2 diagnostic is COPYed into the image",
          "COPY benchmark/diagnose_stage2_threads.py" in dockerfile,
          "without it the diagnostic can only run via a bind mount")
    check("[7] the rest of benchmark/ is NOT copied (image size, deps)",
          "COPY benchmark/ " not in dockerfile)


def main():
    print("=" * 70)
    print("  Phase 32 — receive-path cost profile (H.62)")
    print("=" * 70)
    try:
        test_accumulation_and_busy()
        test_nested_stage_not_double_counted()
        test_timer_records_on_exception()
        test_saturation_warning()
        test_disable_switch()
        test_roundtrip_through_analyser()
        test_shared_and_wired()
    finally:
        _fresh()
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
