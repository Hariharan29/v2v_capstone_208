"""
test_phase8_pqc_crypto.py — Validation for BUILD_PLAN.md Phase 8 (real
crypto-agility: ECDSA/ECDH/AES-256-GCM for MODE_NORMAL, FALCON/Kyber/
XChaCha20-Poly1305 for MODE_SECURE).

Maps directly to Requirements §8.3's acceptance criteria:
  - Round-trip: signed+encrypted by one party, verified+decrypted by
    another, in BOTH modes.
  - Tampered ciphertext / invalid signature -> verify_and_decrypt returns
    None, in BOTH modes.
  - Mode-switch propagation: on_malicious_detection publishes a real
    signed+encrypted alert; revert timeout is randomized, not fixed.
  - Benchmark: real per-message overhead of MODE_SECURE vs MODE_NORMAL.

"Another party" is simulated by loading crypto_switch.py TWICE under
independent module names (like generator.py's dual-module pattern in
test_phase3_taxonomy.py) so each has its own per-process identity keypair
cache — exactly like two separate vehicle containers, which independently
generate their own identity keys but load the SAME shared network keypair
files from common/network_keys/.

Run directly: python3 tests/test_phase8_pqc_crypto.py
"""
from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "vehicle"))

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


def _load_crypto_switch(name: str):
    """Load vehicle/crypto_switch.py under an independent module name so it
    gets its own fresh per-process identity-keypair cache — simulates a
    separate vehicle container."""
    spec = importlib.util.spec_from_file_location(name, PROJECT_ROOT / "vehicle" / "crypto_switch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vehicle_a = _load_crypto_switch("crypto_switch_vehicle_a")
vehicle_b = _load_crypto_switch("crypto_switch_vehicle_b")

MODE_NORMAL = "normal"
MODE_SECURE = "secure"

SAMPLE_MSG = {
    "senderID": "vehicle_07", "receiverID": "broadcast", "rcvTime": 12345.678,
    "pos_0": 100.5, "pos_1": -50.25, "spd_0": 12.3, "spd_1": 0.5,
    "label": 0,
}


# ─────────────────────────────────────────────────────────────────────────────
# Section 1 & 2 — round-trip, both modes, across two independent "vehicles"
# ─────────────────────────────────────────────────────────────────────────────
def test_round_trip():
    print("\n[1&2] Round-trip sign+encrypt (vehicle A) -> verify+decrypt (vehicle B)")
    for mode in (MODE_NORMAL, MODE_SECURE):
        payload = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)

        # H.15 added integer `v` (wire version) and `ts` (timestamp), so
        # "every field is a str" no longer holds. Assert the property that
        # actually matters instead: the payload survives a real JSON round
        # trip unchanged, which is what Redis pub/sub requires. That is
        # strictly stronger than a type check — it would also catch bytes or
        # NaN sneaking in, which the old assertion would too but nothing else.
        import json as _json
        check(f"{mode}: payload survives a JSON round-trip unchanged",
              _json.loads(_json.dumps(payload)) == payload)
        check(f"{mode}: binary fields are base64 strings",
              all(isinstance(payload[k], str) for k in
                  ("payload", "nonce", "eph_pub", "kem_ct", "sig", "sig_pub")))
        check(f"{mode}: payload declares its own mode",
              payload.get("mode") == mode)

        recovered = vehicle_b.verify_and_decrypt(payload, mode=mode)
        check(f"{mode}: vehicle B recovers the exact original message",
              recovered == SAMPLE_MSG, f"(got {recovered})")

        # Different vehicles -> different identity keys -> different sig_pub
        payload_b = vehicle_b.sign_and_encrypt(SAMPLE_MSG, mode=mode)
        check(f"{mode}: two independent vehicles have DIFFERENT identity "
              f"signing keys (sig_pub differs between senders)",
              payload["sig_pub"] != payload_b["sig_pub"])

        # And the reverse direction also round-trips
        recovered_a = vehicle_a.verify_and_decrypt(payload_b, mode=mode)
        check(f"{mode}: round-trip works in the reverse direction too (B -> A)",
              recovered_a == SAMPLE_MSG)

        # H.12 REVERSED THIS. Phase 8b cached key-agreement material per epoch
        # (10-15 s); that caching is removed from the message path, so every
        # message again performs its own ECDH + KEM agreement. Forward secrecy
        # is per message rather than per epoch, and the sender now matches the
        # receiver, which never cached. Epoch material survives for the
        # FALCON-512 beacon only.
        payload_a2 = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)
        check(f"{mode}: key-agreement material is FRESH per message (H.12)",
              payload["eph_pub"] != payload_a2["eph_pub"]
              and payload["kem_ct"] != payload_a2["kem_ct"])
        check(f"{mode}: fresh nonce every message", payload["nonce"] != payload_a2["nonce"])
        check(f"{mode}: the second message still round-trips",
              vehicle_b.verify_and_decrypt(payload_a2, mode=mode) == SAMPLE_MSG)

        # Forcing a new epoch must not disturb the message path at all now.
        vehicle_a.force_new_epoch(mode)
        payload_a3 = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)
        check(f"{mode}: material still fresh after an epoch rotation",
              payload["eph_pub"] != payload_a3["eph_pub"] and payload["kem_ct"] != payload_a3["kem_ct"])
        recovered_a3 = vehicle_b.verify_and_decrypt(payload_a3, mode=mode)
        check(f"{mode}: message from a rotated epoch still round-trips",
              recovered_a3 == SAMPLE_MSG)


# ─────────────────────────────────────────────────────────────────────────────
# Section 3 — tamper detection, both modes
# ─────────────────────────────────────────────────────────────────────────────
def _flip_b64_byte(b64_str: str) -> str:
    import base64
    raw = bytearray(base64.b64decode(b64_str))
    raw[0] ^= 0xFF
    return base64.b64encode(bytes(raw)).decode("ascii")


def test_tamper_detection():
    print("\n[3] Tamper detection — both modes")
    for mode in (MODE_NORMAL, MODE_SECURE):
        good = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)

        tampered_ct = dict(good)
        tampered_ct["payload"] = _flip_b64_byte(tampered_ct["payload"])
        check(f"{mode}: tampered ciphertext -> verify_and_decrypt returns None",
              vehicle_b.verify_and_decrypt(tampered_ct, mode=mode) is None)

        tampered_sig = dict(good)
        tampered_sig["sig"] = _flip_b64_byte(tampered_sig["sig"])
        check(f"{mode}: corrupted signature -> verify_and_decrypt returns None",
              vehicle_b.verify_and_decrypt(tampered_sig, mode=mode) is None)

        # Substitute a DIFFERENT (validly-generated) identity's pubkey —
        # proves you can't just swap in your own key to forge acceptance.
        other = vehicle_b.sign_and_encrypt(SAMPLE_MSG, mode=mode)
        swapped_pubkey = dict(good)
        swapped_pubkey["sig_pub"] = other["sig_pub"]
        check(f"{mode}: substituted signer pubkey -> verify_and_decrypt returns None",
              vehicle_b.verify_and_decrypt(swapped_pubkey, mode=mode) is None)

        tampered_nonce = dict(good)
        tampered_nonce["nonce"] = _flip_b64_byte(tampered_nonce["nonce"])
        check(f"{mode}: tampered nonce -> verify_and_decrypt returns None "
              f"(breaks the signature binding, caught before decrypt)",
              vehicle_b.verify_and_decrypt(tampered_nonce, mode=mode) is None)

        missing_field = dict(good)
        del missing_field["sig"]
        check(f"{mode}: missing required field -> returns None, no exception",
              vehicle_b.verify_and_decrypt(missing_field, mode=mode) is None)

        check(f"{mode}: unknown mode string -> returns None, no exception",
              vehicle_b.verify_and_decrypt({**good, "mode": "quantum"}, mode=mode) is None)

        # The genuine, untampered payload still verifies fine (sanity control)
        check(f"{mode}: untampered payload still verifies correctly (control)",
              vehicle_b.verify_and_decrypt(good, mode=mode) == SAMPLE_MSG)


# ─────────────────────────────────────────────────────────────────────────────
# Section 4 — network_controller.py: real crypto on alerts, randomized revert
# ─────────────────────────────────────────────────────────────────────────────
def test_network_controller_integration():
    print("\n[4] network_controller.py — real crypto on alerts + randomized revert")
    import asyncio
    import importlib.util as ilu
    from unittest.mock import AsyncMock, MagicMock

    spec = ilu.spec_from_file_location("network_controller_under_test",
                                        PROJECT_ROOT / "vehicle" / "network_controller.py")
    nc_mod = ilu.module_from_spec(spec)
    sys.modules["network_controller_under_test"] = nc_mod
    spec.loader.exec_module(nc_mod)

    async def _run():
        published = []
        redis_stub = MagicMock()

        async def _capture_publish(channel, data):
            published.append((channel, data))
        redis_stub.publish = AsyncMock(side_effect=_capture_publish)

        controller = nc_mod.LocalNetworkController(
            vehicle_id="vehicle_00", redis_conn=redis_stub,
            timeout_min_s=1000.0, timeout_max_s=1000.0,   # long enough it won't fire mid-test
        )
        await controller.on_malicious_detection("attacker_01", detected_class=5, confidence=0.9)

        check("on_malicious_detection published exactly one alert",
              len(published) == 1)
        import json
        channel, raw = published[0]
        payload = json.loads(raw)
        check("published alert is real signed+encrypted crypto_switch output "
              "(has payload/nonce/sig/sig_pub fields, not a bare dict)",
              {"payload", "nonce", "sig", "sig_pub", "mode"} <= payload.keys())

        # A receiver can genuinely verify+decrypt it
        recovered = vehicle_a.verify_and_decrypt(payload, mode=payload["mode"])
        check("a receiver can verify+decrypt the real published alert",
              recovered is not None and "event_json" in recovered)

        if controller._revert_task:
            controller._revert_task.cancel()
            await asyncio.sleep(0)

        # ── Randomized revert timeout ────────────────────────────────────────
        sampled_delays = []
        orig_sleep = asyncio.sleep

        async def _fake_sleep(delay):
            sampled_delays.append(delay)
            # don't actually wait — this test only cares what was sampled

        asyncio.sleep = _fake_sleep
        try:
            controller2 = nc_mod.LocalNetworkController(
                vehicle_id="vehicle_01", redis_conn=redis_stub,
                timeout_min_s=20.0, timeout_max_s=40.0,
            )
            for _ in range(10):
                await controller2._revert_after_timeout()
        finally:
            asyncio.sleep = orig_sleep

        check("revert timeout is randomized (not the same value every time)",
              len(set(sampled_delays)) > 1, f"(sampled={sampled_delays})")
        check("every sampled revert timeout falls within [20, 40]s",
              all(20.0 <= d <= 40.0 for d in sampled_delays),
              f"(sampled={sampled_delays})")

    asyncio.run(_run())


# ─────────────────────────────────────────────────────────────────────────────
# Section 5 — overhead benchmark: MODE_SECURE vs MODE_NORMAL (informational)
# ─────────────────────────────────────────────────────────────────────────────
def test_overhead_benchmark():
    print("\n[5] Overhead benchmark — MODE_SECURE vs MODE_NORMAL "
          "(Requirements §8.3's benchmarking criterion)")
    import statistics
    N = 50
    results = {}
    for mode in (MODE_NORMAL, MODE_SECURE):
        # Time each message INDIVIDUALLY so the budget gate below can use a
        # median. A mean over the whole batch is dominated by outliers, and
        # FALCON signing is rejection-sampling based — measured 15.9 / 16.3 /
        # 20.8 / 25.4 ms for the identical operation on this host (BUILD_PLAN
        # H.12). A mean-based gate turns ordinary machine noise into a test
        # failure that looks like a crypto regression.
        sign_times, payloads = [], []
        for _ in range(N):
            t = time.perf_counter()
            p = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)
            sign_times.append((time.perf_counter() - t) * 1000)
            payloads.append(p)

        verify_times = []
        for p in payloads:
            t = time.perf_counter()
            vehicle_b.verify_and_decrypt(p, mode=mode)
            verify_times.append((time.perf_counter() - t) * 1000)

        sign_encrypt_ms = statistics.mean(sign_times)
        verify_decrypt_ms = statistics.mean(verify_times)
        typical_ms = statistics.median(sign_times) + statistics.median(verify_times)
        payload_bytes = len(str(payloads[0]))
        results[mode] = (sign_encrypt_ms, verify_decrypt_ms, payload_bytes, typical_ms)
        print(f"    {mode:8s}: sign_and_encrypt={sign_encrypt_ms:.3f}ms/msg  "
              f"verify_and_decrypt={verify_decrypt_ms:.3f}ms/msg  "
              f"typical(median)={typical_ms:.3f}ms  "
              f"payload_size~{payload_bytes}B  (n={N})")

    check("benchmark completed for both modes without exception",
          MODE_NORMAL in results and MODE_SECURE in results)
    check("MODE_SECURE payload is measurably larger than MODE_NORMAL "
          "(PQC key material overhead — matches the base paper's known "
          "size/latency tradeoff, this is expected, not a bug)",
          results[MODE_SECURE][2] > results[MODE_NORMAL][2],
          f"(normal={results[MODE_NORMAL][2]}B secure={results[MODE_SECURE][2]}B)")
    # Gate on the MEDIAN round-trip, not the mean — see the timing comment
    # above. This asserts the crypto can meet a real-time budget, not that this
    # particular laptop was quiet during the run.
    check("both modes complete well within a real-time V2V budget "
          "(<50ms/msg typical — sanity bound, not a strict benchmark gate)",
          all(v[3] < 50.0 for v in results.values()),
          f"(typical: " + ", ".join(f"{m}={v[3]:.1f}ms" for m, v in results.items()) + ")")


def main():
    test_round_trip()
    test_tamper_detection()
    test_network_controller_integration()
    test_overhead_benchmark()

    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\n{'='*70}\n{RESULTS['pass']}/{total} checks passed\n{'='*70}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    main()
