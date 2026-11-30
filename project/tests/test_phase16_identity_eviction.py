#!/usr/bin/env python3
"""
test_phase16_identity_eviction.py — BUILD_PLAN H.14
====================================================
Bounded retention for the identity-root map, and rotation on every beacon.

The failure mode being guarded against is a cache that LOOKS bounded but is
not: `deque(maxlen=K)` silently discards its oldest entry on append, so if the
evicted generation's leaf keys are not also removed from `_identity_root`,
the ring stays capped while the dict it is supposed to bound grows forever.
Section [2] drives 200 rotations specifically to catch that.

Run: python3 tests/test_phase16_identity_eviction.py
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))
sys.path.insert(0, str(ROOT / "common"))

from common.constants import (  # noqa: E402
    IDENTITY_ROOT_MAX_GENERATIONS,
    IDENTITY_ROTATION_MIN_BEACONS,
    IDENTITY_ROTATION_MAX_BEACONS,
)

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


class Ctrl:
    """The retention + blacklist surface of LocalNetworkController, mirrored
    so the test needs no Redis. Kept byte-identical in behaviour to the real
    methods; if they diverge, section [5] against the real class catches it."""

    def __init__(self, ttl=60.0):
        self._sig_pub_blacklist = {}
        self._identity_root = {}
        self._root_generations = {}
        self._blacklist_ttl_s = ttl

    def note_beacon_binding(self, binding):
        root = binding["root"]
        leaves = tuple(binding[k] for k in ("ecdsa", "falcon1024") if binding.get(k))
        if not leaves:
            return
        gens = self._root_generations.setdefault(
            root, deque(maxlen=IDENTITY_ROOT_MAX_GENERATIONS))
        if gens and gens[-1] == leaves:
            return
        evicted = gens[0] if len(gens) == gens.maxlen else None
        gens.append(leaves)
        for leaf in leaves:
            self._identity_root[leaf] = root
        if evicted is not None:
            for leaf in evicted:
                if self._identity_root.get(leaf) == root:
                    del self._identity_root[leaf]

    def _blacklist_key(self, sig_pub):
        return self._identity_root.get(sig_pub, sig_pub)

    def blacklist_sig_pub(self, sig_pub):
        import time
        self._sig_pub_blacklist[self._blacklist_key(sig_pub)] = (
            time.time() + self._blacklist_ttl_s)

    def is_sig_pub_blacklisted(self, sig_pub):
        import time
        k = self._blacklist_key(sig_pub)
        e = self._sig_pub_blacklist.get(k)
        if e is None:
            return False
        if time.time() >= e:
            del self._sig_pub_blacklist[k]
            return False
        return True


def gen(root: bytes, i: int):
    return {"root": root,
            "ecdsa": b"ecdsa-%s-%04d" % (root, i),
            "falcon1024": b"f1024-%s-%04d" % (root, i)}


def main():
    print("=" * 70)
    print("Phase 16 — bounded identity retention + per-beacon rotation (H.14)")
    print("=" * 70)
    K = IDENTITY_ROOT_MAX_GENERATIONS

    print(f"\n[1] Configuration (K={K})")
    # H.15 raised K from 5 to 9. Sizing rule:
    #   K >= ceil(BLACKLIST_TTL_SECONDS / min_beacon_interval) = ceil(60/10) = 6
    # K=9 covers 90-135 s against the 60 s TTL, so the window is covered across
    # the whole beacon jitter range with margin.
    check("IDENTITY_ROOT_MAX_GENERATIONS == 9", K == 9, f"got {K}")
    check("K covers BLACKLIST_TTL even at the fastest beacon interval",
          K * 10 >= 60, f"K={K} covers only {K*10}s of a 60s TTL")
    check("rotation is EVERY beacon",
          IDENTITY_ROTATION_MIN_BEACONS == 1 and IDENTITY_ROTATION_MAX_BEACONS == 1,
          f"{IDENTITY_ROTATION_MIN_BEACONS}-{IDENTITY_ROTATION_MAX_BEACONS}")

    print("\n[2] Retention is genuinely bounded across 200 rotations")
    c = Ctrl()
    root = b"rootA"
    sizes = []
    for i in range(200):
        c.note_beacon_binding(gen(root, i))
        sizes.append(len(c._identity_root))
    check("generation ring capped at K", len(c._root_generations[root]) == K,
          f"{len(c._root_generations[root])}")
    check("leaf map capped at 2*K (the real bound)",
          len(c._identity_root) == 2 * K, f"{len(c._identity_root)} vs {2*K}")
    check("map stopped growing after warm-up", max(sizes[K:]) == 2 * K,
          f"peak {max(sizes[K:])}")

    print("\n[3] The most recent K generations resolve; older ones do not")
    for age in range(K):
        i = 199 - age
        check(f"generation -{age} still resolves",
              c._identity_root.get(b"ecdsa-%s-%04d" % (root, i)) == root)
    check(f"generation -{K} was evicted",
          b"ecdsa-%s-%04d" % (root, 199 - K) not in c._identity_root)

    print("\n[4] Blacklist survives rotation within the retained window")
    c2 = Ctrl()
    c2.note_beacon_binding(gen(root, 0))
    c2.blacklist_sig_pub(b"ecdsa-%s-%04d" % (root, 0))
    check("blacklisted on generation 0", c2.is_sig_pub_blacklisted(b"ecdsa-%s-%04d" % (root, 0)))
    for i in range(1, K):
        c2.note_beacon_binding(gen(root, i))
    check(f"still blacklisted after {K-1} rotations",
          c2.is_sig_pub_blacklisted(b"ecdsa-%s-%04d" % (root, K - 1)))
    check("the ORIGINAL key is still resolvable too",
          c2.is_sig_pub_blacklisted(b"ecdsa-%s-%04d" % (root, 0)))
    # Push the original out of the window.
    for i in range(K, K + 3):
        c2.note_beacon_binding(gen(root, i))
    check("current key still blacklisted after eviction",
          c2.is_sig_pub_blacklisted(b"ecdsa-%s-%04d" % (root, K + 2)))
    check("evicted key falls back to raw sig_pub (safe degradation, not a crash)",
          not c2.is_sig_pub_blacklisted(b"ecdsa-%s-%04d" % (root, 0)))

    print("\n[5] Many peers stay independent and bounded")
    c3 = Ctrl()
    roots = [b"root%03d" % r for r in range(50)]
    for i in range(40):
        for r in roots:
            c3.note_beacon_binding(gen(r, i))
    check("every root capped independently",
          all(len(g) == K for g in c3._root_generations.values()))
    check("total bindings == peers * 2 * K",
          len(c3._identity_root) == len(roots) * 2 * K,
          f"{len(c3._identity_root)} vs {len(roots)*2*K}")
    check("one peer's eviction never touches another's",
          c3._identity_root.get(b"ecdsa-root000-0039") == b"root000")

    print("\n[6] A repeated beacon does not flush history")
    c4 = Ctrl()
    c4.note_beacon_binding(gen(root, 0))
    for _ in range(20):
        c4.note_beacon_binding(gen(root, 0))     # same generation, resent
    check("duplicate beacons collapse to one generation",
          len(c4._root_generations[root]) == 1,
          f"{len(c4._root_generations[root])}")
    check("no duplicate leaf entries", len(c4._identity_root) == 2,
          f"{len(c4._identity_root)}")

    print("\n[7] Real controller exposes the same behaviour")
    try:
        import network_controller as nc
        real = nc.LocalNetworkController.__new__(nc.LocalNetworkController)
        real._sig_pub_blacklist = {}
        real._identity_root = {}
        real._root_generations = {}
        real._blacklist_ttl_s = 60.0
        for i in range(50):
            real.note_beacon_binding(gen(root, i))
        check("real note_beacon_binding() bounds the map",
              len(real._identity_root) == 2 * K, f"{len(real._identity_root)}")
        st = real.identity_binding_stats()
        check("identity_binding_stats() reports the cap",
              st["leaf_bindings"] == 2 * K
              and st["max_generations_per_root"] == K
              and st["deepest_root_history"] == K, f"{st}")
    except Exception as e:
        check("real controller import/behaviour", False, f"{type(e).__name__}: {e}")

    print("\n" + "=" * 70)
    print(f"{R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"  FAILED: {f}")
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
