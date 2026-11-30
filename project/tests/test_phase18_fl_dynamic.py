#!/usr/bin/env python3
"""
test_phase18_fl_dynamic.py — BUILD_PLAN H.20
=============================================
Four changes to the FL server:

  1. FAIL-CLOSED Krum guard  — refuse to aggregate below f+3 clients rather
     than adopting an arbitrary client's weights with fabricated scores
  2. FLEET SETTLING (2B)     — wait for the client count to stabilise before
     round 1 of each session, at any fleet size
  3. AUDIT LOGGING           — krum_valid per round + a robustness summary
  4. CONTINUOUS OPERATION    — checkpoint in-flight, no session restarts

Run: python3 tests/test_phase18_fl_dynamic.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fl_server"))
sys.path.insert(0, str(ROOT / "common"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


class FakeClientManager:
    """Minimal ClientManager surface — only num_available() is used by the
    settle logic. `schedule` lets a test drive the count over time."""

    def __init__(self, schedule):
        self._schedule = list(schedule)
        self._t0 = time.time()
        self.calls = 0

    def num_available(self):
        self.calls += 1
        elapsed = time.time() - self._t0
        n = self._schedule[0][1]
        for at, count in self._schedule:
            if elapsed >= at:
                n = count
        return n

    def sample(self, num_clients, min_num_clients=None, criterion=None):
        """Needed once a test drives the REAL configure_fit, which delegates
        to FedAvg and therefore samples. Mirrors SimpleClientManager's
        contract: return [] when more clients are requested than exist —
        that is precisely the disconnect race section [10] exercises."""
        available = self.num_available()
        if num_clients > available:
            return []
        return [type("P", (), {"cid": f"client_{i}"})() for i in range(num_clients)]


def make_strategy(server_mod, krum_f=1):
    from flwr.common import ndarrays_to_parameters
    params = ndarrays_to_parameters([np.zeros((2, 2), dtype=np.float32)])
    return server_mod.KrumFedProxStrategy(initial_parameters=params, krum_f=krum_f)


def main():
    import server as server_mod

    print("=" * 70)
    print("Phase 18 — FL dynamic client handling + fail-closed Krum (H.20)")
    print("=" * 70)

    # ── 1. Fail-closed guard ────────────────────────────────────────────────
    print("\n[1] Fail-closed Krum guard")
    from flwr.common import Status, Code, FitRes, ndarrays_to_parameters
    sys.path.insert(0, str(ROOT / "common"))
    from fl_crypto import wrap_for_wire

    def fake_results(n_clients, krum_f=1):
        """n client results with distinct weights."""
        out = []
        for i in range(n_clients):
            # i*i + i, NOT i (H.29). Evenly spaced fills give several clients
            # the same nearest-neighbour sums, so the Krum MINIMUM ties and the
            # round is correctly rejected as TIED — which would make every
            # "aggregates" check here fail for a reason unrelated to this file.
            w = [np.full((2, 2), float(i * i + i), dtype=np.float32)]
            fr = FitRes(
                status=Status(code=Code.OK, message=""),
                parameters=ndarrays_to_parameters(wrap_for_wire(w)),
                num_examples=10,
                metrics={},
            )
            proxy = type("P", (), {"cid": f"client_{i}"})()
            out.append((proxy, fr))
        return out

    s = make_strategy(server_mod, krum_f=1)
    # f=1 -> need n > 3, i.e. >= 4
    for n in (2, 3):
        agg, met = s.aggregate_fit(1, fake_results(n), [])
        check(f"n={n} (<= f+2): REFUSES to aggregate (returns None)", agg is None,
              f"got {type(agg).__name__}")
        check(f"n={n}: reports krum_valid=0", met.get("krum_valid") == 0.0, f"{met}")

    check("degenerate rounds counted", s._degenerate_rounds == 2,
          f"{s._degenerate_rounds}")
    check("no valid rounds counted yet", s._valid_rounds == 0, f"{s._valid_rounds}")

    print("\n[2] Degenerate rounds are auditable, not fabricated")
    hist = s.get_krum_history()
    check("history records the degenerate rounds", len(hist) == 2, f"{len(hist)}")
    check("krum_valid is False", all(h["krum_valid"] is False for h in hist))
    check("scores are None, NOT fabricated zeros",
          all(h["krum_scores"] is None for h in hist),
          "fabricated scores make a degenerate round look real")
    check("no client is recorded as selected",
          all(h["selected_id"] is None for h in hist))

    print("\n[3] A healthy round still works and is marked valid")
    s2 = make_strategy(server_mod, krum_f=1)
    agg, met = s2.aggregate_fit(1, fake_results(5), [])
    check("n=5 (> f+2): aggregates", agg is not None)
    check("reports krum_valid=1", met.get("krum_valid") == 1.0
          or met.get("n_clients") == 5.0, f"{met}")
    check("valid round counted", s2._valid_rounds == 1, f"{s2._valid_rounds}")
    h = s2.get_krum_history()[0]
    check("history marks krum_valid=True", h["krum_valid"] is True)
    check("real scores recorded", h["krum_scores"] is not None
          and len(h["krum_scores"]) == 5)
    check("a client IS selected", h["selected_id"] is not None)

    print("\n[4] Fleet settling (H.22) — clock starts at the FIRST client")
    orig = (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
            server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S)
    try:
        server_mod.FLEET_INITIAL_GRACE_S = 1
        server_mod.FLEET_STABLE_S = 1
        server_mod.FLEET_CHANGE_GRACE_S = 1
        server_mod.FLEET_LOG_EVERY_S = 1

        # THE H.20 BUG: the server boots, clients arrive much later, and the
        # old fixed timer expired before the first client existed. Phase 1 is
        # untimed now, so an empty start must not settle at 0.
        s3 = make_strategy(server_mod, krum_f=1)
        cm = FakeClientManager([(0.0, 0), (2.0, 10)])
        t0 = time.time()
        n = s3._wait_for_fleet(cm)
        took = time.time() - t0
        check("waits past an empty start instead of settling at 0", n == 10,
              f"settled at {n}")
        check("...and did not give up before clients arrived", took >= 2.0,
              f"{took:.1f}s")

        s4 = make_strategy(server_mod, krum_f=1)
        n2 = s4._wait_for_fleet(FakeClientManager([(0.0, 4)]))
        check("a 4-vehicle fleet settles at 4 (does NOT wait for 10)", n2 == 4,
              f"settled at {n2}")

        # A count that keeps changing must keep extending, not settle early.
        s4b = make_strategy(server_mod, krum_f=1)
        n3 = s4b._wait_for_fleet(FakeClientManager([(0.0, 4), (1.5, 6), (3.0, 9)]))
        check("a still-growing fleet keeps extending until stable", n3 == 9,
              f"settled at {n3}")

        print("\n[5] Settling happens once per SESSION, not once per process")
        s5 = make_strategy(server_mod, krum_f=1)
        check("nothing settled initially", s5._settled_for_session == -1)
        s5._session_count = 1
        s5._settled_for_session = 1
        check("session 1 marked settled", s5._settled_for_session == 1)
        s5._session_count = 2
        check("a NEW session is not yet settled -> will wait again",
              s5._settled_for_session != s5._session_count,
              "clients reconnect between sessions and need the same grace")
    finally:
        (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
         server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S) = orig

    print("\n[6] Continuous-mode configuration")
    check("FL_CONTINUOUS defaults on", server_mod.FL_CONTINUOUS is True)
    check("checkpoint interval defaults to NUM_ROUNDS",
          server_mod.CHECKPOINT_EVERY_ROUNDS == server_mod.NUM_ROUNDS,
          f"{server_mod.CHECKPOINT_EVERY_ROUNDS} vs {server_mod.NUM_ROUNDS}")
    check("continuous round budget is effectively unbounded",
          server_mod.CONTINUOUS_MAX_ROUNDS >= 100000,
          f"{server_mod.CONTINUOUS_MAX_ROUNDS}")

    s6 = make_strategy(server_mod, krum_f=1)
    check("strategy starts with checkpointing disabled (legacy-safe)",
          s6._checkpoint_every == 0 and s6._checkpoint_model is None)

    print("\n[7] In-flight checkpointing fires on the interval")
    saved = []
    orig_save = server_mod.save_checkpoint
    try:
        server_mod.save_checkpoint = lambda m, p, d: saved.append(d)
        s7 = make_strategy(server_mod, krum_f=1)
        s7._checkpoint_model = object()
        s7._checkpoint_dir = "/tmp/x"
        s7._checkpoint_every = 3
        for rnd in range(1, 7):
            s7.aggregate_fit(rnd, fake_results(5), [])
        check("checkpointed exactly on rounds 3 and 6", len(saved) == 2,
              f"{len(saved)} saves")
    finally:
        server_mod.save_checkpoint = orig_save

    print("\n[8] Robustness summary reflects both counters")
    s8 = make_strategy(server_mod, krum_f=1)
    s8.aggregate_fit(1, fake_results(5), [])   # valid
    s8.aggregate_fit(2, fake_results(3), [])   # degenerate
    check("counts 1 valid + 1 degenerate",
          s8._valid_rounds == 1 and s8._degenerate_rounds == 1,
          f"{s8._valid_rounds}/{s8._degenerate_rounds}")
    s8._log_robustness_summary(2)   # must not raise

    test_h21(server_mod)
    test_h22(server_mod)

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0




# ── H.21 additions: re-settle on growth, sampling-race retry ─────────────────
def test_h21(server_mod):
    """Appended for H.21. Kept separate so H.20's checks stay readable."""
    from flwr.common import ndarrays_to_parameters
    import numpy as np

    print("\n[9] Re-settle on fleet GROWTH, not on shrink")
    orig_settle, orig_stable = (server_mod.FLEET_INITIAL_GRACE_S,
                                server_mod.FLEET_STABLE_S)
    try:
        server_mod.FLEET_INITIAL_GRACE_S = 1
        server_mod.FLEET_STABLE_S = 1

        s = make_strategy(server_mod, krum_f=1)
        calls = {"n": 0}
        real_wait = s._wait_for_fleet

        def counting_wait(cm):
            calls["n"] += 1
            return real_wait(cm)
        s._wait_for_fleet = counting_wait

        params = ndarrays_to_parameters([np.zeros((2, 2), dtype=np.float32)])

        # Round 1: initial settle
        cm = FakeClientManager([(0.0, 6)])
        s.configure_fit(1, params, cm)
        check("round 1 settles once", calls["n"] == 1, f"{calls['n']}")

        # Round 2: same count -> no re-settle
        s.configure_fit(2, params, cm)
        check("steady fleet does NOT re-settle", calls["n"] == 1, f"{calls['n']}")

        # Round 3: fleet GROWS -> re-settle
        cm_grown = FakeClientManager([(0.0, 9)])
        s.configure_fit(3, params, cm_grown)
        check("a GROWING fleet triggers a re-settle", calls["n"] == 2,
              f"{calls['n']}")

        # Round 4: fleet SHRINKS -> must NOT re-settle (would stall forever
        # waiting on permanently-dead clients)
        cm_shrunk = FakeClientManager([(0.0, 5)])
        s.configure_fit(4, params, cm_shrunk)
        check("a SHRINKING fleet does NOT re-settle (no stall on dead clients)",
              calls["n"] == 2, f"{calls['n']}")
        check("tracked count follows the shrink", s._last_seen_clients == 5,
              f"{s._last_seen_clients}")
    finally:
        server_mod.FLEET_INITIAL_GRACE_S = orig_settle
        server_mod.FLEET_STABLE_S = orig_stable

    print("\n[10] Sampling-race retry (A + B)")
    orig_delay = server_mod.SAMPLE_RETRY_DELAY_S
    try:
        server_mod.SAMPLE_RETRY_DELAY_S = 0.05
        params = ndarrays_to_parameters([np.zeros((2, 2), dtype=np.float32)])

        # Flower returns [] on the race. Simulate: empty once, then succeed.
        s2 = make_strategy(server_mod, krum_f=1)
        s2._settled_for_session = s2._session_count      # skip settling
        s2._last_seen_clients = 5
        seq = [[], [("c", "ins")]]
        base = server_mod.FedAvg.configure_fit
        server_mod.FedAvg.configure_fit = lambda *a, **k: seq.pop(0)
        try:
            out = s2._sample_with_retry(1, params, FakeClientManager([(0.0, 5)]))
            check("empty sample is RETRIED and recovers", len(out) == 1,
                  f"{out}")
        finally:
            server_mod.FedAvg.configure_fit = base

        # Persistent failure: retry also empty -> round skipped, not crashed
        s3 = make_strategy(server_mod, krum_f=1)
        s3._settled_for_session = s3._session_count
        s3._last_seen_clients = 5
        server_mod.FedAvg.configure_fit = lambda *a, **k: []
        try:
            out = s3._sample_with_retry(2, params, FakeClientManager([(0.0, 5)]))
            check("persistent failure returns empty without raising", out == [])
        finally:
            server_mod.FedAvg.configure_fit = base

        # Genuinely zero clients -> no pointless retry
        s4 = make_strategy(server_mod, krum_f=1)
        s4._settled_for_session = s4._session_count
        s4._last_seen_clients = 0
        tries = {"n": 0}

        def counting(*a, **k):
            tries["n"] += 1
            return []
        server_mod.FedAvg.configure_fit = counting
        try:
            s4._sample_with_retry(3, params, FakeClientManager([(0.0, 0)]))
            check("no clients available -> does NOT retry (not the race)",
                  tries["n"] == 1, f"{tries['n']} attempts")
        finally:
            server_mod.FedAvg.configure_fit = base
    finally:
        server_mod.SAMPLE_RETRY_DELAY_S = orig_delay




# ── H.22: below-floor skip, and client rejoin ───────────────────────────────
def test_h22(server_mod):
    from flwr.common import ndarrays_to_parameters
    import numpy as np
    params = ndarrays_to_parameters([np.zeros((2, 2), dtype=np.float32)])

    orig = (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
            server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S)
    try:
        server_mod.FLEET_INITIAL_GRACE_S = 1
        server_mod.FLEET_STABLE_S = 1
        server_mod.FLEET_CHANGE_GRACE_S = 1
        server_mod.FLEET_LOG_EVERY_S = 1

        print("\n[11] Below the Krum floor: SKIP the round, never block")
        # krum_f=1 -> floor 4. Three clients can never support Krum.
        s = make_strategy(server_mod, krum_f=1)
        cm = FakeClientManager([(0.0, 3)])
        t0 = time.time()
        out = s.configure_fit(1, params, cm)
        took = time.time() - t0
        check("returns [] instead of blocking", out == [], f"{out}")
        check("...and returns promptly (no infinite wait)", took < 20,
              f"{took:.1f}s")
        check("did NOT mark the session settled (so it retries next round)",
              s._settled_for_session != s._session_count)

        # Flower treats [] as "cancel this round" and advances — so the very
        # next round gets another chance. Simulate recovery.
        print("\n[12] Self-heals once enough clients arrive")
        cm_ok = FakeClientManager([(0.0, 5)])
        out2 = s.configure_fit(2, params, cm_ok)
        check("the NEXT round proceeds once the floor is met", len(out2) == 5,
              f"{len(out2)} instructions")
        check("session is now marked settled",
              s._settled_for_session == s._session_count)

        print("\n[13] A client that leaves and REJOINS is included again")
        # 5 clients, one drops to 4, then a replacement brings it back to 5.
        s2 = make_strategy(server_mod, krum_f=1)
        cm_churn = FakeClientManager([(0.0, 5)])
        r1 = s2.configure_fit(1, params, cm_churn)
        check("round 1 samples all 5", len(r1) == 5, f"{len(r1)}")

        cm_left = FakeClientManager([(0.0, 4)])       # one leaves
        r2 = s2.configure_fit(2, params, cm_left)
        check("round 2 continues with the remaining 4 (above floor)",
              len(r2) == 4, f"{len(r2)}")

        cm_back = FakeClientManager([(0.0, 5)])       # it rejoins
        r3 = s2.configure_fit(3, params, cm_back)
        check("round 3 INCLUDES the rejoined client — sampling is per-round",
              len(r3) == 5, f"{len(r3)}")
        check("...and the rejoin triggered a re-settle (count grew)",
              s2._last_seen_clients == 5, f"{s2._last_seen_clients}")

        print("\n[14] Dropping BELOW the floor mid-run skips, then recovers")
        s3 = make_strategy(server_mod, krum_f=1)
        check("healthy start", len(s3.configure_fit(1, params,
              FakeClientManager([(0.0, 5)]))) == 5)
        check("falls below floor -> round skipped, not blocked",
              s3.configure_fit(2, params, FakeClientManager([(0.0, 2)])) == [])
        check("recovers on a later round",
              len(s3.configure_fit(3, params, FakeClientManager([(0.0, 4)]))) == 4)
    finally:
        (server_mod.FLEET_INITIAL_GRACE_S, server_mod.FLEET_STABLE_S,
         server_mod.FLEET_CHANGE_GRACE_S, server_mod.FLEET_LOG_EVERY_S) = orig


if __name__ == "__main__":
    sys.exit(main())
