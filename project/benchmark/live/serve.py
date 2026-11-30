#!/usr/bin/env python3
"""
serve.py — CLI entry for the live view (DASHBOARD_SPEC §10)
============================================================
Two sources, one pipeline:

    python3 benchmark/live/serve.py --log benchmark/results/sweep/<tag>.log
    python3 benchmark/live/serve.py --log <file> --speed 4
    python3 benchmark/live/serve.py --live <tag>.live.log

REPLAY IS NOT A SIMULATION OF THE LIVE PATH — it is the live path with a
different source of text. `ReplayTail` presents the same interface as
`LogTail`, so the engine, the scheduler, the state and every number are
produced by identical code. A replay-only bug would therefore be a bug in
replay's pacing, never in a metric.

Replay needs **no Docker, no Redis and no dataset**. That is what makes this
developable and demonstrable away from the fleet machine.

POSITIONS IN REPLAY. Container logs carry no position data — six patterns
searched over the reference log, all zero (H.105.1). So a replay from a log
alone has no positions, and the document says so in `notices` rather than
leaving the map silently empty. It must NOT fall back to drawing dataset
trajectories: that is the illegible route plot this work replaces, and it would
show a vehicle's intended path as though it were its live position.

Owner: benchmark
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
for p in (str(_ROOT), str(_ROOT / "benchmark")):
    if p not in sys.path:
        sys.path.insert(0, p)

from benchmark.live.tail import LogTail, ReplayTail          # noqa: E402
from benchmark.live.state import LiveState, AnalysisScheduler  # noqa: E402
from benchmark.live import server as S                       # noqa: E402

REPLAY_NO_POSITIONS = ("replay from log only — positions were not captured; "
                       "container logs carry none (H.105.1)")


def build(args):
    if args.live:
        tail = LogTail(args.live)
        state = LiveState(mode="live")
    else:
        tail = ReplayTail(args.log, speed=args.speed)
        state = LiveState(mode="replay")

    # The subscriber follows the SOURCE by default: live traffic belongs with a
    # live log. Forcing it on during a replay is allowed but warned about —
    # recorded metrics beside live positions is a chart of two different runs.
    want = args.subscribe if args.subscribe is not None else bool(args.live)
    sub = None
    if want:
        from benchmark.live.bsm_sub import BsmSubscriber, install_key_subset
        install_key_subset()
        sub = BsmSubscriber(host=args.redis_host, port=args.redis_port)
        sub.start()
        if not args.live:
            state.notices.append(
                "POSITIONS ARE LIVE while the metrics are REPLAYED from a "
                "recorded log — these describe two different runs")
    elif not args.live:
        state.notices.append(REPLAY_NO_POSITIONS)

    sched = AnalysisScheduler(interval_s=args.interval)
    engine = S.LiveEngine(tail, state, sched, poll_s=args.poll, subscriber=sub)
    return engine


def main(argv=None):
    ap = argparse.ArgumentParser(description="live dashboard (DASHBOARD_SPEC)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--log", help="a COMPLETE log, replayed at --speed")
    src.add_argument("--live", help="a growing <tag>.live.log, followed")
    ap.add_argument("--speed", type=float, default=1.0,
                    help="replay rate multiplier; 0 = release everything at "
                         "once (default 1.0)")
    ap.add_argument("--bind", default=None, help="default 127.0.0.1")
    ap.add_argument("--port", type=int, default=None, help="default 8099")
    ap.add_argument("--interval", type=float, default=None,
                    help="floor between analyse() calls, seconds")
    ap.add_argument("--poll", type=float, default=0.25,
                    help="engine poll interval, seconds")
    ap.add_argument("--subscribe", dest="subscribe", action="store_true",
                    default=None,
                    help="tap bsm:broadcast for live positions (default: on "
                         "with --live, off with --log)")
    ap.add_argument("--no-subscribe", dest="subscribe", action="store_false",
                    help="never open the BSM tap")
    ap.add_argument("--redis-host", default="127.0.0.1")
    ap.add_argument("--redis-port", type=int, default=6379)
    ap.add_argument("--exit-when-done", action="store_true",
                    help="exit once a replay is fully parsed, instead of "
                         "holding the final state open for inspection. For "
                         "scripts; a person reading the page wants the "
                         "default.")
    ap.add_argument("--once", action="store_true",
                    help="tick until the source is exhausted, print the state "
                         "as JSON, and exit — no server")
    args = ap.parse_args(argv)

    for f in (args.log, args.live):
        if f and not Path(f).exists():
            ap.error(f"no such file: {f}")

    engine = build(args)

    if args.once:
        import json
        while True:
            engine.tick()
            if getattr(engine.tail, "finished", False):
                break
            if isinstance(engine.tail, LogTail):
                break
        engine.tick()
        print(json.dumps(engine.document(), indent=1, default=str))
        return 0

    addr = args.bind or S.bind_addr()
    prt = args.port if args.port is not None else S.port()

    engine.start()
    srv = S.serve(engine, addr, prt)

    mode = "LIVE" if args.live else f"REPLAY x{args.speed:g}"
    print(f"  live dashboard [{mode}]  http://{addr}:{prt}/")
    print(f"  source        : {args.live or args.log}")
    print(f"  analyse floor : {engine.scheduler.interval_s:g} s")
    if addr not in ("127.0.0.1", "localhost"):
        print("  WARNING: bound off loopback. This process holds the fleet's "
              "BSM decryption keys.")
    print("  Ctrl-C to stop.")
    try:
        while True:
            time.sleep(0.5)
            if engine.settled():
                if not getattr(main, "_said", False):
                    _summary(engine)
                    main._said = True
                    if not args.exit_when_done:
                        print()
                        print("  The final state is being held open — every "
                              "tab is browsable and the page")
                        print("  will survive a reload. The badge reads "
                              "FINISHED, not STALE.")
                        print("  Ctrl-C when you are done.")
                if args.exit_when_done:
                    break
    except KeyboardInterrupt:
        print("\n  stopping...")
    finally:
        srv.shutdown_all()
        engine.stop()
        if engine.subscriber is not None:
            engine.subscriber.stop()      # also asserts nothing was signed
    return 0


def _summary(engine):
    """Print the final state before exiting, so stopping is not lossy."""
    d = engine.document()
    a = d.get("analysis") or {}
    v = a.get("verdict") or {}
    bl = a.get("blacklist") or {}
    print()
    print("  replay complete — the source is exhausted and fully parsed")
    print(f"    parses            : {d['engine']['parses']}")
    print(f"    verdicts          : {v.get('total')}")
    print(f"    true / false pos  : {v.get('true_positives')} / "
          f"{v.get('false_positives')}")
    print(f"    precision         : {v.get('precision')}")
    print(f"    blacklists        : {bl.get('total')}")
    print(f"    krum rounds       : {a.get('krum_rounds_total')}")
    print(f"    replay discards   : {a.get('replay_discards')}")


if __name__ == "__main__":
    sys.exit(main())
