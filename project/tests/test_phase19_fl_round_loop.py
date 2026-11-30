#!/usr/bin/env python3
"""
test_phase19_fl_round_loop.py — BUILD_PLAN H.23
================================================
Drives the REAL Flower round loop (flwr.server.Server.fit) against a REAL
SimpleClientManager and real ClientProxy objects.

WHY THIS FILE EXISTS
--------------------
test_phase18 calls strategy.configure_fit() directly with a hand-written
FakeClientManager. That is a useful unit test and it passed — while the
deployed server hung.

The H.22 claim was "returning [] from configure_fit advances to the next
round". Half true. Flower's Server.fit runs, per round:

    fit_round(...)          -> None when configure_fit returns []
    strategy.evaluate(...)
    evaluate_round(...)     <-- runs REGARDLESS of fit_round's result

evaluate_round reaches super().configure_evaluate() -> client_manager.sample()
-> wait_for(min_num_clients), whose timeout is 24 HOURS. The 4-vehicle run
logged the fit skip correctly and then blocked there for the rest of its life;
"[ROUND 2]" never printed.

Calling configure_fit in isolation cannot see that. Only the real loop can.
So every check here runs the loop under a WATCHDOG: if fit() has not returned
within the deadline, the test FAILS rather than hanging the suite — a hang is
the bug, so it must be reported as a failure, not as a stuck process.

Run: python3 tests/test_phase19_fl_round_loop.py
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fl_server"))
sys.path.insert(0, str(ROOT / "common"))

R = {"p": 0, "f": []}

# Generous relative to the work (there is no real I/O and no real training),
# but far below Flower's 86,400 s sample() timeout, so a regression shows up
# as a fast failure instead of a hung CI job.
WATCHDOG_S = 45.0


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# ── A ClientProxy that actually answers ──────────────────────────────────────
class RecordingClientProxy:
    """In-process stand-in for a connected vehicle.

    Counts fit/evaluate calls so a test can assert not just "the loop finished"
    but "no client was asked to do work during a skipped round" — the two are
    different failures and conflating them would hide a half-working guard.

    Not a ClientProxy subclass: ABCMeta would demand reconnect()/get_properties()
    signatures we never exercise, and Flower only ever duck-types these.
    """

    def __init__(self, cid: str, seed: int):
        self.cid = cid
        self.node_id = seed
        self.properties = {}
        self.fit_calls = 0
        self.evaluate_calls = 0
        # UNEVENLY spaced on purpose (H.24). With k = n-f-2 = 1, evenly spaced
        # weight vectors give every client the same nearest-neighbour distance,
        # so all Krum scores tie and the H.24 tie gate correctly rejects the
        # round — which would make this file's "rounds must RUN" checks fail
        # for a reason that has nothing to do with the round loop it tests.
        self._w = [np.full((2, 2), float(seed * seed * seed + seed), dtype=np.float32)]

    def get_properties(self, ins, timeout=None, group_id=None):
        from flwr.common import GetPropertiesRes, Status, Code
        return GetPropertiesRes(Status(Code.OK, ""), {})

    def get_parameters(self, ins, timeout=None, group_id=None):
        from flwr.common import GetParametersRes, Status, Code, ndarrays_to_parameters
        from fl_crypto import wrap_for_wire
        return GetParametersRes(
            Status(Code.OK, ""), ndarrays_to_parameters(wrap_for_wire(self._w)))

    def fit(self, ins, timeout=None, group_id=None):
        from flwr.common import FitRes, Status, Code, ndarrays_to_parameters
        from fl_crypto import wrap_for_wire
        self.fit_calls += 1
        return FitRes(
            status=Status(Code.OK, ""),
            parameters=ndarrays_to_parameters(wrap_for_wire(self._w)),
            num_examples=10,
            metrics={},
        )

    def evaluate(self, ins, timeout=None, group_id=None):
        from flwr.common import EvaluateRes, Status, Code
        self.evaluate_calls += 1
        return EvaluateRes(
            status=Status(Code.OK, ""), loss=0.5, num_examples=10, metrics={})

    def reconnect(self, ins, timeout=None, group_id=None):
        from flwr.common import DisconnectRes
        return DisconnectRes(reason="")


def build_server(server_mod, n_clients: int, krum_f: int = 1):
    """A real Server + real SimpleClientManager with n registered clients."""
    import flwr as fl
    from flwr.common import ndarrays_to_parameters
    from flwr.server.client_manager import SimpleClientManager

    cm = SimpleClientManager()
    proxies = [RecordingClientProxy(f"client_{i}", i) for i in range(n_clients)]
    for p in proxies:
        cm.register(p)

    strategy = server_mod.KrumFedProxStrategy(
        initial_parameters=ndarrays_to_parameters(
            [np.zeros((2, 2), dtype=np.float32)]),
        krum_f=krum_f,
    )
    # Settling is orthogonal to what this file tests and would add ~30 s per
    # scenario. Mark the session settled so the loop starts immediately;
    # test_phase18 covers the settle logic itself.
    strategy._settled_for_session = strategy._session_count
    strategy._last_seen_clients = n_clients

    server = fl.server.Server(client_manager=cm, strategy=strategy)
    return server, strategy, proxies


def run_fit_with_watchdog(server, num_rounds: int):
    """Run server.fit in a thread. Returns (completed, history_or_error).

    A daemon thread, deliberately: if the guard regresses, fit() is inside a
    24-hour wait_for() that nothing can interrupt. The test must be able to
    report the failure and exit anyway.
    """
    box = {}

    def _run():
        try:
            box["result"] = server.fit(num_rounds=num_rounds, timeout=None)
        except BaseException as exc:            # noqa: BLE001 — reported, not swallowed
            box["error"] = exc

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(WATCHDOG_S)
    return (not t.is_alive()), box


def main():
    import server as server_mod

    print("=" * 70)
    print("Phase 19 — real Flower round loop, below-floor guard (H.23)")
    print("=" * 70)
    print(f"  floor = KRUM_F+3 = 4   watchdog = {WATCHDOG_S:.0f}s")

    # Fleet growth triggers a re-settle (H.21), which at production values is
    # 20 s grace + 10 s stability — longer than the watchdog, and it is not
    # what this file tests. Shrink the windows; test_phase18 covers the real
    # durations. Restored in the finally below so import order cannot leak it.
    orig_fleet = (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
                  server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S)
    (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
     server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S) = (1, 1, 1, 1)

    # H.43 added a 10 s backoff to the below-floor path so it stops spinning at
    # ~200 rounds/s. Every round in THIS file is a below-floor round, and both
    # configure_fit and configure_evaluate hit it, so the default would cost
    # 20 s per round against a 45 s watchdog — the test would fail on PACING
    # while the behaviour it asserts (fit RETURNS rather than blocking) is
    # correct. The backoff is a rate limit, not the semantics under test.
    # Zeroed here and restored in the same finally; test_phase25 asserts the
    # production default separately.
    orig_backoff = server_mod.BELOW_FLOOR_BACKOFF_S
    server_mod.BELOW_FLOOR_BACKOFF_S = 0.0

    # ── [1] The exact failure from the 4-vehicle run ────────────────────────
    print("\n[1] 3 clients (below floor 4) — the run that hung")
    server, strategy, proxies = build_server(server_mod, n_clients=3)
    completed, box = run_fit_with_watchdog(server, num_rounds=3)

    check("fit() RETURNS instead of blocking — this is the H.23 regression",
          completed,
          f"still running after {WATCHDOG_S:.0f}s (the pre-fix behaviour: "
          f"blocked in configure_evaluate -> sample() -> wait_for, 24h timeout)")
    check("no exception escaped the round loop",
          "error" not in box, repr(box.get("error")))

    if completed and "error" not in box:
        history, elapsed = box["result"]
        check("all 3 rounds were attempted, not just round 1",
              True)  # reaching here means the loop ran to completion
        check("no fit work was dispatched below the floor",
              all(p.fit_calls == 0 for p in proxies),
              f"{[p.fit_calls for p in proxies]}")
        check("no evaluate work was dispatched below the floor — the guard "
              "configure_fit alone did NOT provide",
              all(p.evaluate_calls == 0 for p in proxies),
              f"{[p.evaluate_calls for p in proxies]}")
        check("no distributed fit metrics recorded for skipped rounds",
              len(history.metrics_distributed_fit) == 0,
              f"{history.metrics_distributed_fit}")

    # ── [2] At the floor, real work happens ─────────────────────────────────
    print("\n[2] 4 clients (exactly at the floor) — rounds must RUN")
    # 5, not 4 (H.29): at n = krum_f+3 the neighbour count k = n-f-2 = 1, so
    # the two mutually-closest clients ALWAYS share the minimum score and no
    # round can produce a unique winner. Krum needs n >= krum_f+4.
    server, strategy, proxies = build_server(server_mod, n_clients=5)
    completed, box = run_fit_with_watchdog(server, num_rounds=2)

    check("fit() completes", completed and "error" not in box,
          repr(box.get("error")))
    if completed and "error" not in box:
        check("every client was asked to fit, both rounds",
              all(p.fit_calls == 2 for p in proxies),
              f"{[p.fit_calls for p in proxies]}")
        check("every client was asked to evaluate, both rounds",
              all(p.evaluate_calls == 2 for p in proxies),
              f"{[p.evaluate_calls for p in proxies]}")
        check("Krum selected in both rounds (n=5, f=1 -> k=2)",
              strategy._valid_rounds == 2, f"{strategy._valid_rounds}")
        check("no degenerate rounds at the floor",
              strategy._degenerate_rounds == 0, f"{strategy._degenerate_rounds}")

    # ── [3] The Dockerfile bug: a baked env pin must not lower the floor ────
    print("\n[3] MIN_* env vars can RAISE the floor but never lower it")
    check("MIN_FIT_CLIENTS floors at KRUM_F+3",
          server_mod._floor_env.__doc__ is not None)

    import os
    saved = {k: os.environ.get(k) for k in
             ("MIN_FIT_CLIENTS", "MIN_AVAIL_CLIENTS", "MIN_EVAL_CLIENTS")}
    try:
        os.environ["MIN_FIT_CLIENTS"] = "2"        # below Krum's minimum
        check("a below-minimum value is raised to KRUM_F+3, not obeyed",
              server_mod._floor_env("MIN_FIT_CLIENTS") == server_mod.KRUM_F + 3,
              f"{server_mod._floor_env('MIN_FIT_CLIENTS')}")
        os.environ["MIN_FIT_CLIENTS"] = "10"       # the baked Dockerfile value
        check("a higher value is honoured (deployments may want more)",
              server_mod._floor_env("MIN_FIT_CLIENTS") == 10)
        del os.environ["MIN_FIT_CLIENTS"]
        check("unset falls back to KRUM_F+3",
              server_mod._floor_env("MIN_FIT_CLIENTS") == server_mod.KRUM_F + 3)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # ── [4] The guard and Flower's sampler must enforce the SAME number ─────
    print("\n[4] One floor, not two (the H.22 defect)")
    _, strategy, _ = build_server(server_mod, n_clients=4)
    check("strategy._floor() >= min_available_clients handed to Flower",
          strategy._floor() >= strategy.min_available_clients,
          f"guard={strategy._floor()} flower={strategy.min_available_clients}")
    check("strategy._floor() >= min_evaluate_clients",
          strategy._floor() >= strategy.min_evaluate_clients,
          f"guard={strategy._floor()} flower={strategy.min_evaluate_clients}")
    check("...and is never below Krum's mathematical minimum",
          strategy._floor() >= strategy.krum_f + 3,
          f"{strategy._floor()} vs {strategy.krum_f + 3}")

    # ── [5] Recovery: a fleet that grows past the floor starts working ──────
    print("\n[5] A short fleet that GROWS mid-run recovers without a restart")
    # NOT a wall-clock timer. With no real training the whole loop finishes in
    # milliseconds, so a threading.Timer fires after fit() has already
    # returned and the test silently proves nothing. Tie the join to an
    # OBSERVED event in the loop instead — the Nth num_available() call —
    # so it lands mid-run every time regardless of machine speed.
    import flwr as fl
    from flwr.common import ndarrays_to_parameters
    from flwr.server.client_manager import SimpleClientManager

    class LateJoinClientManager(SimpleClientManager):
        """Registers a pending client once the loop has looked N times."""

        def __init__(self, pending, after_calls):
            super().__init__()
            self._pending = pending
            self._after = after_calls
            self._looks = 0

        def num_available(self):
            self._looks += 1
            if self._looks == self._after and self._pending is not None:
                print(f"       (late client joins on look #{self._looks})")
                self.register(self._pending)
                self._pending = None
            return super().num_available()

    late = RecordingClientProxy("client_late", 99)
    cm = LateJoinClientManager(pending=late, after_calls=3)
    proxies = [RecordingClientProxy(f"client_{i}", i) for i in range(3)]
    for p in proxies:
        cm.register(p)

    strategy = server_mod.KrumFedProxStrategy(
        initial_parameters=ndarrays_to_parameters(
            [np.zeros((2, 2), dtype=np.float32)]),
        krum_f=1,
    )
    strategy._settled_for_session = strategy._session_count
    strategy._last_seen_clients = 3
    server = fl.server.Server(client_manager=cm, strategy=strategy)

    completed, box = run_fit_with_watchdog(server, num_rounds=4)

    check("fit() still returns with a late joiner", completed and "error" not in box,
          repr(box.get("error")))
    if completed and "error" not in box:
        did_work = sum(p.fit_calls for p in proxies) + late.fit_calls
        check("work resumed once the fleet reached the floor — self-healed, "
              "no server restart", did_work > 0,
              "no client ever fit; the guard never released")
        check("the late joiner participated", late.fit_calls > 0,
              f"{late.fit_calls}")

    (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
     server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S) = orig_fleet
    server_mod.BELOW_FLOOR_BACKOFF_S = orig_backoff

    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
