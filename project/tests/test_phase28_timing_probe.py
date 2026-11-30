#!/usr/bin/env python3
"""
test_phase28_timing_probe.py — BUILD_PLAN H.50
===============================================
`dt_sender` is computed from a DIFFERENT CLOCK in training and at runtime, and
nothing in the code says so because both call the field `rcvTime_ns`:

    training  ids_gbt_tcn/feature_engineering.py:93
              dt = rcvTime_ns.diff()            <- the dataset's SIMULATED
                                                   receive time
    runtime   vehicle/vehicle.py:451
              bsm.rcvTime_ns = time.time_ns()   <- WALL CLOCK
              common/feature_engineering_online.py:177
              dt_sender = cur_rcv_time_s - prev.prev_rcv_time_s

The three `dt_sender*` features carry **13.08% of Stage 1's total split gain**
(`dt_sender_roll_mean` 6.50% rank 5, `dt_sender` 5.04% rank 6,
`dt_sender_roll_std` 1.54% rank 19). An earlier version of this docstring called
`dt_sender_roll_std` "the 4th most important feature" — that was its SPLIT
COUNT, not its gain, and is corrected here (BUILD_PLAN H.52.2). So features
carrying ~13% of the model's gain may be served values from a different
population than they were trained on, which would explain
what no earlier L10 hypothesis could: the SAME receiver replaying the SAME
recorded sender produced 0 false positives in run2_v9 and 13 in run1_v12.

This file pins the INSTRUMENTATION, not the hypothesis. The probe must record
faithfully and cost almost nothing; whether the skew exists is decided by
comparing its output against benchmark/dt_reference.py on real runs.

  [1] statistics are correct against a known sample
  [2] NaN is skipped — training's .diff() drops the first row per group too,
      so counting it would compare different populations
  [3] summaries are periodic, not per-message (log volume)
  [4] the log line round-trips through analyse_sweep's regex
  [5] the probe is wired into the real ingest path and cannot break it
  [6] runtime and training reference use the SAME buckets

Run: python3 tests/test_phase28_timing_probe.py
"""
from __future__ import annotations

import logging
import sys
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


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def main():
    import timing_probe as tp

    print("=" * 70)
    print("Phase 28 — dt_sender timing probe (H.50)")
    print("=" * 70)

    cap = Capture()
    tp.logger.addHandler(cap)
    tp.logger.setLevel(logging.INFO)

    # ── [1] Statistics ──────────────────────────────────────────────────────
    print("\n[1] Statistics are right against a known sample")
    orig_every = tp.LOG_EVERY_S
    try:
        tp.LOG_EVERY_S = 10_000        # never auto-flush; flush() is explicit
        p = tp.TimingProbe("vehicle_01")
        for v in [1.0] * 90 + [5.0] * 10:      # p50=1.0, p95..p99 in the tail
            p.observe("veh_a", v)
        cap.lines.clear()
        p.flush()
        line = cap.lines[-1]
        check("a summary line is emitted on flush", "TimingProbe" in line, line)
        check("n counts every observation", "n=100" in line, line)
        check("mean is right (90x1.0 + 10x5.0 = 1.4)", "mean=1.4000" in line, line)
        check("p50 is the bulk value", "p50=1.0000" in line, line)
        check("max captures the tail", "max=5.0000" in line, line)
        check("bucket shares are reported, so the SHAPE is visible and not "
              "just the moments", "0.8-1.25=0.900" in line, line)

        # ── [2] NaN ─────────────────────────────────────────────────────────
        print("\n[2] NaN is skipped, matching training's .diff()")
        p2 = tp.TimingProbe("vehicle_02")
        p2.observe("veh_a", float("nan"))      # a sender's FIRST message
        p2.observe("veh_a", None)
        p2.observe("veh_a", 1.0)
        cap.lines.clear()
        p2.flush()
        check("only the real observation is counted — a first message has no "
              "dt, and training drops it too",
              "n=1" in cap.lines[-1], cap.lines[-1])

        # ── [3] Periodic, not per-message ───────────────────────────────────
        print("\n[3] Summaries are periodic — log volume stays bounded")
        p3 = tp.TimingProbe("vehicle_03")
        cap.lines.clear()
        for i in range(5000):
            p3.observe("veh_a", 1.0)
        check("5,000 observations produce ZERO lines before the interval "
              "elapses (a per-message log would be 5,000)",
              len(cap.lines) == 0, f"{len(cap.lines)} lines")
        p3.flush()
        check("...and exactly one line when it does", len(cap.lines) == 1)

        # ── [4] The analyser can read it back ───────────────────────────────
        print("\n[4] The log line round-trips through analyse_sweep")
        from analyse_sweep import RE_TIMING, analyse
        m = RE_TIMING.search(cap.lines[-1])
        check("the timing regex matches the emitted line", m is not None,
              cap.lines[-1])
        if m:
            check("...and recovers the receiver id and count",
                  m.group(1) == "vehicle_03" and int(m.group(2)) == 5000,
                  f"{m.groups()[:2]}")
        r = analyse("\n".join([
            "[vehicle_01] Initialising benign vehicle",
            cap.lines[-1],
        ]))
        check("analyse() surfaces it under 'timing_probe'",
              "vehicle_03" in (r.get("timing_probe") or {}),
              f"{r.get('timing_probe')}")

        # ── [5] Wired into the real ingest path ─────────────────────────────
        print("\n[5] Wired into IDSInferenceEngine.ingest, and cannot break it")
        ids_src = (ROOT / "vehicle" / "ids_inference.py").read_text(encoding="utf-8")
        check("ingest() feeds dt_sender to the probe",
              '_timing_probe' in ids_src and 'features.get("dt_sender")' in ids_src)
        check("the probe is read defensively, so engines built via __new__ "
              "(several tests do) cannot AttributeError",
              'getattr(self, "_timing_probe", None)' in ids_src)
        check("the probe module is COPYed into the vehicle image — a missing "
              "COPY would be an ImportError at startup",
              "COPY vehicle/timing_probe.py" in
              (ROOT / "Dockerfile").read_text(encoding="utf-8"))

        # ── [6] Same buckets on both sides ──────────────────────────────────
        print("\n[6] Runtime and training reference share ONE bucket definition")
        dt_ref = (ROOT / "benchmark" / "dt_reference.py").read_text(encoding="utf-8")
        check("dt_reference IMPORTS the buckets from timing_probe rather than "
              "redefining them — two bucket lists would silently compare "
              "different things",
              "from timing_probe import BUCKET_EDGES" in dt_ref)
        check("the buckets straddle the dataset's ~1 s BSM cadence, so "
              "'distance from the trained cadence' is readable",
              min(tp.BUCKET_EDGES) < 1.0 < max(tp.BUCKET_EDGES),
              f"{tp.BUCKET_EDGES}")

        # ── [7] The disable switch ──────────────────────────────────────────
        print("\n[7] It can be turned off")
        orig_en = tp.ENABLED
        try:
            tp.ENABLED = False
            p4 = tp.TimingProbe("vehicle_04")
            cap.lines.clear()
            for _ in range(100):
                p4.observe("veh_a", 1.0)
            p4.final_report()
            check("IDS_TIMING_PROBE=0 records nothing and logs nothing",
                  len(cap.lines) == 0 and p4._total == 0, f"{len(cap.lines)}")
        finally:
            tp.ENABLED = orig_en
    finally:
        tp.LOG_EVERY_S = orig_every
        tp.logger.removeHandler(cap)

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
