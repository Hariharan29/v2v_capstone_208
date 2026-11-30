"""
test_phase1_fixes.py — Validation for BUILD_PLAN.md Phase 1
=============================================================
Covers:
  1. network_controller.py — blacklist is now TTL-bounded (not permanent) and
     refreshing it does not re-trigger alerts/mode-switches.
  2. vehicle.py — _handle_bsm keeps running IDS inference and buffering attack
     samples from a sender that is ALREADY blacklisted (Section 6.3 fix). Prior
     behaviour returned before IDS ever ran for such senders, permanently
     starving the attack replay buffer once the first alert fired.
  3. client.py — per-batch debug logging removed from IDSFlowerClient.fit()
     (checked via source inspection, since it's an absence-of-a-log-call test).

No pytest dependency — run directly:
    python3 tests/test_phase1_fixes.py

Heavy runtime deps (flwr, redis, pandas, joblib) are stubbed so
this runs in a plain dev environment without the full Docker image installed.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "vehicle"))


def _stub_module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


def _install_stubs():
    """Fake out heavy/optional deps not actually needed by this test's logic."""
    if "flwr" not in sys.modules:
        fl = _stub_module("flwr")
        fl.client = _stub_module("flwr.client", NumPyClient=type("NumPyClient", (), {}))
        fl.common = _stub_module("flwr.common", NDArrays=object, Scalar=object)
    if "redis" not in sys.modules:
        redis_mod = _stub_module("redis")
        redis_mod.asyncio = _stub_module("redis.asyncio", Redis=object)
    if "joblib" not in sys.modules:
        _stub_module("joblib")
    if "pandas" not in sys.modules:
        _stub_module("pandas", DataFrame=object)


_install_stubs()

import vehicle as vehicle_module                                   # noqa: E402
# H.47 added an accumulation gate: a sender must be confidently flagged
# BLACKLIST_MIN_DETECTIONS times within BLACKLIST_WINDOW_S before it is
# blacklisted and the crypto mode escalates. These tests exercise what happens
# WHEN an escalation occurs (the controller path), not the policy deciding when
# one should — so the gate is set to 1 here, its documented pre-H.47 value.
# tests/test_phase27_blacklist_accumulation.py owns the policy itself.
vehicle_module.BLACKLIST_MIN_DETECTIONS = 1
from network_controller import LocalNetworkController               # noqa: E402
from ids_inference import InferenceResult                            # noqa: E402
from common.message_schema import BSMMessage                         # noqa: E402

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


# ─────────────────────────────────────────────────────────────────────────────
# 1. network_controller.py — TTL blacklist behaviour
# ─────────────────────────────────────────────────────────────────────────────
async def test_blacklist_ttl_and_refresh():
    print("\n[1] network_controller.py — TTL-bounded blacklist")
    redis_stub = MagicMock()
    redis_stub.publish = AsyncMock()

    controller = LocalNetworkController(
        vehicle_id="vehicle_00",
        redis_conn=redis_stub,
        timeout_min_s=30.0,
        timeout_max_s=30.0,   # pinned (not a range) so this test stays deterministic
        # Phase 8b: MODE_SECURE now escalates to FALCON-1024, whose one-time
        # per-process keypair generation costs ~50-60ms (vs FALCON-512's
        # ~20ms) and runs synchronously inside on_malicious_detection's first
        # secure-mode sign_and_encrypt() call. TTL must clear that cold-start
        # cost with headroom, or the entry looks already-expired the instant
        # the await returns. Still "tiny" — test completes in well under 1s.
        blacklist_ttl_s=0.35,
    )

    check("not blacklisted before any detection",
          controller.is_blacklisted("attacker_01") is False)

    await controller.on_malicious_detection("attacker_01", detected_class=5, confidence=0.9)
    check("blacklisted immediately after first detection",
          controller.is_blacklisted("attacker_01") is True)
    check("alert published exactly once on first detection",
          redis_stub.publish.await_count == 1)

    controller.refresh_blacklist("attacker_01")
    check("still blacklisted after refresh",
          controller.is_blacklisted("attacker_01") is True)
    check("refresh does NOT publish a duplicate alert",
          redis_stub.publish.await_count == 1)

    await asyncio.sleep(0.4)   # let TTL lapse
    check("blacklist entry expires after TTL elapses",
          controller.is_blacklisted("attacker_01") is False)

    if controller._revert_task:
        controller._revert_task.cancel()
        await asyncio.sleep(0)


# ─────────────────────────────────────────────────────────────────────────────
# 2. vehicle.py — _handle_bsm keeps buffering from blacklisted senders
# ─────────────────────────────────────────────────────────────────────────────
def _make_fake_vehicle(is_blacklisted_return: bool):
    v = vehicle_module.Vehicle.__new__(vehicle_module.Vehicle)
    v.vehicle_id = "vehicle_00"
    v._new_samples_since_train = 0

    fake_controller = MagicMock()
    fake_controller.current_mode = "normal"
    fake_controller.is_blacklisted.return_value = is_blacklisted_return
    # Phase 8b: _handle_bsm now does a cheap sig_pub-blacklist pre-check
    # before verification. Real messages here always come from a fresh
    # identity (see _bsm_payload), so this must be False, not the MagicMock
    # default (which is truthy and would make _handle_bsm skip everything).
    fake_controller.is_sig_pub_blacklisted = MagicMock(return_value=False)
    fake_controller.on_malicious_detection = AsyncMock()
    fake_controller.refresh_blacklist = MagicMock()
    v._controller = fake_controller

    v._ids = MagicMock()
    # Phase 11: _handle_bsm buffers the exact window Stage 2 classified.
    import numpy as _np
    from common.constants import N_FEATURES as _NF, WINDOW_SIZE as _WS
    v._ids.get_window_array.return_value = _np.zeros((_WS, _NF), dtype=_np.float32)
    v._attack_buffer = MagicMock()
    v._attack_logger = MagicMock()
    # Phase 10 item 5: _handle_bsm fills receiver_* from this vehicle's own
    # generator before running inference. Phase 11: the benign buffer is gone.
    fake_gen = MagicMock()
    fake_gen.current_state = {
        "receiver_vehicle_id": "vehicle_00",
        "receiver_pos_x": 0.0, "receiver_pos_y": 0.0, "receiver_pos_z": 0.0,
        "receiver_pos_noise_x": 0.0, "receiver_pos_noise_y": 0.0, "receiver_pos_noise_z": 0.0,
        "receiver_spd": 0.0, "receiver_spd_noise": 0.0,
        "receiver_acl": 0.0, "receiver_acl_noise": 0.0,
        "receiver_hed": 0.0, "receiver_hed_noise": 0.0,
        "receiver_drivers_profile": "NORMAL",
    }
    v._generator = fake_gen
    return v


def _bsm_payload(sender="attacker_01"):
    # BUILD_PLAN.md Phase 8: crypto_switch is no longer a pass-through stub —
    # build a REAL signed+encrypted payload via sign_and_encrypt() so
    # vehicle.py's verify_and_decrypt() call in _handle_bsm succeeds, instead
    # of a fake payload the old stub would have passed through unchanged.
    from crypto_switch import sign_and_encrypt
    msg = BSMMessage(
        sendTime_ns=1.0, sender_id=sender, sender_alias=1, messageID=1,
        sender_pos_x=0.0, sender_pos_y=0.0, sender_pos_z=0.0,
        sender_pos_noise_x=0.0, sender_pos_noise_y=0.0, sender_pos_noise_z=0.0,
        sender_spd=0.0, sender_spd_noise=0.0,
        sender_acl=0.0, sender_acl_noise=0.0,
        sender_hed=0.0, sender_hed_noise=0.0,
        sender_drivers_profile="NORMAL", sender_distance_to_road_edge=0.0,
    )
    payload = sign_and_encrypt(msg.__dict__, mode="normal")
    return json.dumps(payload)


async def test_handle_bsm_decoupling():
    print("\n[2] vehicle.py — _handle_bsm blacklist/IDS-intake decoupling")

    # Case A: sender NOT yet blacklisted, confident attack -> full network action
    v = _make_fake_vehicle(is_blacklisted_return=False)
    v._ids.ingest.return_value = InferenceResult(
        is_attack_class=True, is_confident=True,
        class_idx=5, class_name="dosAttack", confidence=0.95, stage="stage1_stage2",
    )

    await vehicle_module.Vehicle._handle_bsm(v, _bsm_payload())

    check("Case A (first detection): attack sample buffered",
          v._attack_buffer.add.called)
    check("Case A (first detection): on_malicious_detection called",
          v._controller.on_malicious_detection.await_count == 1)
    check("Case A (first detection): refresh_blacklist NOT called",
          v._controller.refresh_blacklist.call_count == 0)

    # Case B: sender ALREADY blacklisted, confident attack -> buffer, no re-alert
    v2 = _make_fake_vehicle(is_blacklisted_return=True)
    v2._ids.ingest.return_value = InferenceResult(
        is_attack_class=True, is_confident=True,
        class_idx=5, class_name="dosAttack", confidence=0.95, stage="stage1_stage2",
    )

    await vehicle_module.Vehicle._handle_bsm(v2, _bsm_payload())

    check("Case B (already blacklisted): attack window STILL buffered "
          "[this is the Section 6.3 fix — old code returned before IDS ran]",
          v2._attack_buffer.add.called)
    check("Case B (already blacklisted): on_malicious_detection NOT called again",
          v2._controller.on_malicious_detection.await_count == 0)
    check("Case B (already blacklisted): refresh_blacklist called instead",
          v2._controller.refresh_blacklist.call_count == 1)

    # Case C: benign message from an already-blacklisted sender is still buffered too
    v3 = _make_fake_vehicle(is_blacklisted_return=True)
    v3._ids.ingest.return_value = InferenceResult(
        is_attack_class=False, is_confident=True,
        class_idx=0, class_name="Benign", confidence=0.99, stage="stage1_only",
    )

    await vehicle_module.Vehicle._handle_bsm(v3, _bsm_payload())

    # BUILD_PLAN.md Part D / Decision D1 item 5 (Phase 11): the benign buffer
    # was DROPPED (Stage 2's label space has no Benign class to train
    # against), so the original "benign sample still buffered" assertion no
    # longer describes intended behaviour. What must still hold is the
    # Section 6.3 property this test exists for: a blacklisted sender's
    # traffic still reaches IDS intake rather than being dropped early.
    check("Case C: benign message from a blacklisted sender still reached IDS intake "
          "(Section 6.3 decoupling; benign buffering itself removed in Phase 11)",
          v3._ids.ingest.called)


# ─────────────────────────────────────────────────────────────────────────────
# 3. client.py — debug logging spam removed (source-level check)
# ─────────────────────────────────────────────────────────────────────────────
def test_client_debug_logging_removed():
    print("\n[3] client.py — debug logging spam removed from fit()")
    source = (PROJECT_ROOT / "vehicle" / "client.py").read_text(encoding="utf-8")

    check("'temporary logging of losses' comment removed",
          "temporary logging of losses" not in source)
    check("'another log line remove later' comment removed",
          "another log line remove later" not in source)
    check("per-batch 'CE=' debug log line removed",
          "CE={ce_loss.numpy()" not in source)
    check("'Raw Norm=' debug log line removed",
          "Raw Norm=" not in source)
    # BUILD_PLAN.md Part D / Decision D1 (Phase 11): client.py is PyTorch now,
    # so the Keras-specific `tf.add_n(prox_parts)` form no longer exists. The
    # property this check exists for — that the FedProx proximal term was not
    # accidentally deleted along with the debug logging — still holds and is
    # asserted against the PyTorch implementation.
    check("proximal term computation still present (fix didn't remove real logic)",
          "prox_term = (proximal_mu / 2.0) * prox_term" in source
          and "torch.sum((p - ref) ** 2)" in source)


async def main():
    await test_blacklist_ttl_and_refresh()
    await test_handle_bsm_decoupling()
    test_client_debug_logging_removed()

    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\n{'='*60}\n{RESULTS['pass']}/{total} checks passed\n{'='*60}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    asyncio.run(main())
