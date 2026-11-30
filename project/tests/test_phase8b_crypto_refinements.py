"""
test_phase8b_crypto_refinements.py — Validation for BUILD_PLAN.md Phase 8b
============================================================================
Covers the crypto-agility refinements layered on top of Phase 8
(tests/test_phase8_pqc_crypto.py, which stays green — see that file for its
own per-epoch-caching update made alongside this one):

  1. crypto_switch.py — hybrid ECDH+Kyber key derivation is bound into every
     message (tamper-evident), per-epoch caching + rotation, MODE_SECURE
     escalated to FALCON-1024, identity-aware verify, epoch beacon
     sign/verify + tamper detection.
  2. network_controller.py — sig_pub-keyed blacklist (TTL-bounded, separate
     from the senderID blacklist), on_malicious_detection populates it,
     run_epoch_beacon_loop() publishes real independently-verifiable beacons.
  3. vehicle.py — _handle_bsm threads the real sig_pub through to
     on_malicious_detection. NOTE: the original Phase 8b behaviour (skip
     verification entirely for a blacklisted identity) was REVERTED after
     the first real Docker run showed it starved the Stage 2 replay buffer
     to permanently empty — see tests/test_phase12_docker_run_fixes.py and
     BUILD_PLAN.md Part G.
  4. common/fl_crypto.py — FL-channel encrypt/decrypt round-trip, tamper
     detection, fresh-key-per-call, and the Flower NDArrays wire adapter
     (wrap_for_wire/unwrap_from_wire).
  5. client.py / server.py — the actual FL-channel wiring: get_parameters()/
     set_parameters() encrypt/decrypt for real; configure_fit/
     configure_evaluate encrypt the outgoing global parameters once per
     round; aggregate_fit decrypts incoming client updates and excludes any
     that fail verification instead of crashing Krum.

No pytest dependency — run directly:
    python3 tests/test_phase8b_crypto_refinements.py

Heavy runtime deps (flwr, redis) are stubbed for sections 3 and
5 exactly like tests/test_phase1_fixes.py — everything else (crypto_switch,
network_controller, fl_crypto) runs with REAL cryptographic operations, no
mocking, per CLAUDE.md.
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import numpy as np

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "vehicle"))
sys.path.insert(0, str(PROJECT_ROOT / "fl_server"))

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


def _load(name: str, relpath: str):
    spec = importlib.util.spec_from_file_location(name, PROJECT_ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ─────────────────────────────────────────────────────────────────────────────
# Section 1 — crypto_switch.py
# ─────────────────────────────────────────────────────────────────────────────
def test_crypto_switch():
    print("\n[1] crypto_switch.py — hybrid key agreement, epochs, 1024-tier, beacon")
    vehicle_a = _load("cs8b_a", "vehicle/crypto_switch.py")
    vehicle_b = _load("cs8b_b", "vehicle/crypto_switch.py")
    MODE_NORMAL, MODE_SECURE = "normal", "secure"
    SAMPLE_MSG = {"senderID": "vehicle_A", "receiverID": "broadcast", "rcvTime": 1.0, "pos_0": 1.0}

    for mode in (MODE_NORMAL, MODE_SECURE):
        payload = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=mode)
        check(f"{mode}: payload has BOTH eph_pub and kem_ct (always hybrid)",
              "eph_pub" in payload and "kem_ct" in payload)
        recovered = vehicle_b.verify_and_decrypt(payload, mode=mode)
        check(f"{mode}: round-trip recovers exact original message", recovered == SAMPLE_MSG)

        tampered_kem = {**payload, "kem_ct": payload["kem_ct"][:-4] + "AAAA"}
        check(f"{mode}: tampered kem_ct -> None (bound into signed blob)",
              vehicle_b.verify_and_decrypt(tampered_kem, mode=mode) is None)

    # Per-MESSAGE key agreement (H.12 removed the per-epoch caching this block
    # originally asserted — the message path no longer consults epoch material
    # at all, so each message carries its own ephemeral ECDH pubkey and KEM
    # ciphertext. Epoch material now serves the FALCON-512 beacon only.)
    vehicle_a.force_new_epoch(MODE_NORMAL)
    p1 = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_NORMAL)
    p2 = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_NORMAL)
    check("consecutive messages get FRESH key material (H.12)",
          p1["eph_pub"] != p2["eph_pub"] and p1["kem_ct"] != p2["kem_ct"])
    vehicle_a.force_new_epoch(MODE_NORMAL)
    p3 = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_NORMAL)
    check("material stays fresh across an epoch rotation", p1["eph_pub"] != p3["eph_pub"])
    check("every one of the three messages round-trips",
          all(vehicle_b.verify_and_decrypt(p, mode=MODE_NORMAL) == SAMPLE_MSG
              for p in (p1, p2, p3)))

    # MODE_SECURE escalated to FALCON-1024 (897B=FALCON-512, 1793B=FALCON-1024 pubkeys)
    import base64
    sec_payload = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_SECURE)
    sig_pub_bytes = base64.b64decode(sec_payload["sig_pub"])
    check(f"MODE_SECURE signs with FALCON-1024 (pubkey {len(sig_pub_bytes)}B, expected 1793B)",
          len(sig_pub_bytes) == 1793)

    # Identity-aware verify + cheap sig_pub extraction
    norm_payload = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_NORMAL)
    result = vehicle_b.verify_and_decrypt_with_identity(norm_payload, mode=MODE_NORMAL)
    check("verify_and_decrypt_with_identity returns (msg, sig_pub)", result is not None and len(result) == 2)
    if result:
        msg, sig_pub = result
        check("returned msg matches", msg == SAMPLE_MSG)
        check("returned sig_pub matches payload's own sig_pub field",
              base64.b64encode(sig_pub).decode() == norm_payload["sig_pub"])
    extracted = vehicle_b.extract_sig_pub(norm_payload)
    check("extract_sig_pub matches (no verification performed)", extracted == sig_pub)
    check("extract_sig_pub on malformed payload -> None", vehicle_b.extract_sig_pub({}) is None)
    bad_sig = {**norm_payload, "sig": norm_payload["sig"][:-4] + "AAAA"}
    check("verify_and_decrypt_with_identity on tamper -> None", vehicle_b.verify_and_decrypt_with_identity(bad_sig, mode=MODE_NORMAL) is None)

    # Epoch beacon
    vehicle_a.force_new_epoch(MODE_NORMAL)
    beacon = vehicle_a.make_epoch_beacon("vehicle_A")
    check("epoch beacon verifies", vehicle_b.verify_epoch_beacon(beacon))
    tampered_beacon = {**beacon, "ecdsa_pub": beacon["kem_ct"]}
    check("tampered beacon (swapped field) fails verify", not vehicle_b.verify_epoch_beacon(tampered_beacon))
    current_payload = vehicle_a.sign_and_encrypt(SAMPLE_MSG, mode=MODE_NORMAL)
    check("beacon endorses the SAME ecdsa_pub used for normal-mode signing",
          beacon["ecdsa_pub"] == current_payload["sig_pub"])


# ─────────────────────────────────────────────────────────────────────────────
# Section 2 — network_controller.py
# ─────────────────────────────────────────────────────────────────────────────
async def test_network_controller():
    print("\n[2] network_controller.py — sig_pub blacklist + epoch beacon loop")
    nc_mod = _load("nc8b_under_test", "vehicle/network_controller.py")
    cs_verifier = _load("cs8b_verifier", "vehicle/crypto_switch.py")

    redis_stub = MagicMock()
    redis_stub.publish = AsyncMock()
    controller = nc_mod.LocalNetworkController(
        vehicle_id="vehicle_00", redis_conn=redis_stub,
        timeout_min_s=1000.0, timeout_max_s=1000.0, blacklist_ttl_s=0.05,
    )
    fake_sig_pub = b"\x01" * 32
    check("sig_pub not blacklisted before any detection", not controller.is_sig_pub_blacklisted(fake_sig_pub))
    controller.blacklist_sig_pub(fake_sig_pub)
    check("sig_pub blacklisted immediately after blacklist_sig_pub", controller.is_sig_pub_blacklisted(fake_sig_pub))
    await asyncio.sleep(0.08)
    check("sig_pub blacklist entry expires after TTL", not controller.is_sig_pub_blacklisted(fake_sig_pub))

    controller2 = nc_mod.LocalNetworkController(
        vehicle_id="vehicle_01", redis_conn=redis_stub,
        timeout_min_s=1000.0, timeout_max_s=1000.0, blacklist_ttl_s=60.0,
    )
    sig_pub2 = b"\x02" * 32
    await controller2.on_malicious_detection("attacker_01", detected_class=5, confidence=0.9, sig_pub=sig_pub2)
    check("on_malicious_detection blacklists senderID", controller2.is_blacklisted("attacker_01"))
    check("on_malicious_detection ALSO blacklists sig_pub when provided", controller2.is_sig_pub_blacklisted(sig_pub2))
    if controller2._revert_task:
        controller2._revert_task.cancel()
        await asyncio.sleep(0)

    published = []
    redis_stub2 = MagicMock()
    async def _capture(channel, data):
        published.append((channel, data))
    redis_stub2.publish = AsyncMock(side_effect=_capture)
    controller3 = nc_mod.LocalNetworkController(
        vehicle_id="vehicle_beacon", redis_conn=redis_stub2,
        timeout_min_s=1000.0, timeout_max_s=1000.0,
    )
    await controller3._publish_epoch_beacon()
    check("exactly one beacon published", len(published) == 1)
    channel, raw = published[0] if published else (None, "{}")
    check("published to epoch:beacon channel", channel == "epoch:beacon")
    beacon = json.loads(raw)
    check("a different identity can independently verify the real published beacon",
          cs_verifier.verify_epoch_beacon(beacon))


# ─────────────────────────────────────────────────────────────────────────────
# Section 3 — vehicle.py sig_pub wiring
# ─────────────────────────────────────────────────────────────────────────────
def _stub_vehicle_deps():
    def _stub(name, **attrs):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules[name] = mod
        return mod

    if "flwr" not in sys.modules:
        fl = _stub("flwr")
        fl.client = _stub("flwr.client", NumPyClient=type("NumPyClient", (), {}))
        fl.common = _stub("flwr.common", NDArrays=object, Scalar=object)
    if "redis" not in sys.modules:
        redis_mod = _stub("redis")
        redis_mod.asyncio = _stub("redis.asyncio", Redis=object)
    if "joblib" not in sys.modules:
        _stub("joblib")
    if "pandas" not in sys.modules:
        _stub("pandas", DataFrame=object)


async def test_vehicle_sig_pub_wiring():
    print("\n[3] vehicle.py — _handle_bsm sig_pub-blacklist skip + identity threading")
    _stub_vehicle_deps()
    import vehicle as vehicle_module
    # H.47 added an accumulation gate: a sender must be confidently flagged
    # BLACKLIST_MIN_DETECTIONS times within BLACKLIST_WINDOW_S before it is
    # blacklisted and the crypto mode escalates. These tests exercise what happens
    # WHEN an escalation occurs (the controller path), not the policy deciding when
    # one should — so the gate is set to 1 here, its documented pre-H.47 value.
    # tests/test_phase27_blacklist_accumulation.py owns the policy itself.
    vehicle_module.BLACKLIST_MIN_DETECTIONS = 1
    from ids_inference import InferenceResult
    from common.message_schema import BSMMessage
    from crypto_switch import sign_and_encrypt, extract_sig_pub

    def _make_fake_vehicle(is_sig_pub_blacklisted_return: bool):
        v = vehicle_module.Vehicle.__new__(vehicle_module.Vehicle)
        v.vehicle_id = "vehicle_00"
        fake_controller = MagicMock()
        fake_controller.current_mode = "normal"
        fake_controller.is_blacklisted.return_value = False
        fake_controller.is_sig_pub_blacklisted = MagicMock(return_value=is_sig_pub_blacklisted_return)
        fake_controller.on_malicious_detection = AsyncMock()
        fake_controller.refresh_blacklist = MagicMock()
        v._controller = fake_controller
        v._ids = MagicMock()
        v._attack_buffer = MagicMock()
        v._attack_logger = MagicMock()
        # Phase 10 item 5: _handle_bsm fills the receiver_* fields from this
        # vehicle's own generator before running inference.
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
        # BUILD_PLAN.md Part D / Phase 10 item 2: BSMMessage is the NextGen
        # wire schema now (sender-only 3D fields; receiver_* are filled in
        # locally by the receiving vehicle, never transmitted).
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
        return payload, json.dumps(payload)

    payload, raw = _bsm_payload()
    real_sig_pub = extract_sig_pub(payload)

    # BEHAVIOUR CHANGED after the first real Docker run (see
    # tests/test_phase12_docker_run_fixes.py). Phase 8b originally skipped
    # verification+ingest entirely for a sig_pub-blacklisted identity. That
    # re-broke BUILD_PLAN.md Section 6.3 and starved the Stage 2 replay
    # buffer to permanently empty, so FL never trained. Intake is no longer
    # gated; the assertion below now encodes the CORRECTED contract.
    v = _make_fake_vehicle(is_sig_pub_blacklisted_return=True)
    v._ids.ingest.return_value = InferenceResult(
        is_attack_class=True, is_confident=True, class_idx=5, class_name="dosAttack",
        confidence=0.95, stage="stage1_only")
    await vehicle_module.Vehicle._handle_bsm(v, raw)
    check("sig_pub-blacklisted identity: IDS ingest STILL runs "
          "(Section 6.3 — blacklisting gates network actions, not intake)",
          v._ids.ingest.called)

    v2 = _make_fake_vehicle(is_sig_pub_blacklisted_return=False)
    v2._ids.ingest.return_value = InferenceResult(
        is_attack_class=True, is_confident=True, class_idx=5, class_name="dosAttack",
        confidence=0.95, stage="stage1_only")
    await vehicle_module.Vehicle._handle_bsm(v2, raw)
    check("non-blacklisted identity: IDS ingest called", v2._ids.ingest.called)
    check("non-blacklisted identity: on_malicious_detection called once",
          v2._controller.on_malicious_detection.await_count == 1)
    kwargs = v2._controller.on_malicious_detection.call_args.kwargs
    check("on_malicious_detection received the REAL sig_pub bytes",
          kwargs.get("sig_pub") == real_sig_pub)


# ─────────────────────────────────────────────────────────────────────────────
# Section 4 — common/fl_crypto.py
# ─────────────────────────────────────────────────────────────────────────────
def test_fl_crypto():
    print("\n[4] common/fl_crypto.py — FL-channel encrypt/decrypt")
    from common import fl_crypto as flc

    weights = [np.random.randn(4, 6).astype(np.float32), np.random.randn(6).astype(np.float32)]

    payload = flc.encrypt_weights(weights)
    check("payload is JSON-safe (all fields str/base64)", all(isinstance(v, str) for v in payload.values()))
    recovered = flc.decrypt_weights(payload)
    check("decrypt_weights recovers the exact original arrays",
          recovered is not None and all(np.array_equal(a, b) for a, b in zip(weights, recovered)))

    tampered_ct = {**payload, "payload": payload["payload"][:-4] + "AAAA"}
    check("tampered ciphertext -> None", flc.decrypt_weights(tampered_ct) is None)
    tampered_sig = {**payload, "sig": payload["sig"][:-4] + "AAAA"}
    check("tampered signature -> None", flc.decrypt_weights(tampered_sig) is None)

    payload2 = flc.encrypt_weights(weights)
    check("fresh key agreement every call (different eph_pub)", payload["eph_pub"] != payload2["eph_pub"])
    check("fresh key agreement every call (different kem_ct)", payload["kem_ct"] != payload2["kem_ct"])

    wire = flc.wrap_for_wire(weights)
    check("wrap_for_wire produces a single-element NDArrays list",
          isinstance(wire, list) and len(wire) == 1 and wire[0].dtype == np.uint8)
    recovered2 = flc.unwrap_from_wire(wire)
    check("unwrap_from_wire recovers the exact original weights",
          recovered2 is not None and all(np.array_equal(a, b) for a, b in zip(weights, recovered2)))
    check("unwrap_from_wire on wrong-length list -> None", flc.unwrap_from_wire([wire[0], wire[0]]) is None)
    garbage = [np.frombuffer(b"not json!!", dtype=np.uint8).copy()]
    check("unwrap_from_wire on garbage bytes -> None (no exception)", flc.unwrap_from_wire(garbage) is None)


# ─────────────────────────────────────────────────────────────────────────────
# Section 5 — client.py / server.py FL-channel wiring
# ─────────────────────────────────────────────────────────────────────────────
class _FakeParameters:
    def __init__(self, tensors, tensor_type="numpy.ndarray"):
        self.tensors = tensors
        self.tensor_type = tensor_type


def _ndarray_to_bytes(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, arr, allow_pickle=False)
    return buf.getvalue()


def _bytes_to_ndarray(b: bytes) -> np.ndarray:
    return np.load(io.BytesIO(b), allow_pickle=False)


def _ndarrays_to_parameters(ndarrays):
    return _FakeParameters([_ndarray_to_bytes(a) for a in ndarrays])


def _parameters_to_ndarrays(parameters):
    return [_bytes_to_ndarray(b) for b in parameters.tensors]


class _FakeClientProxy:
    def __init__(self, cid):
        self.cid = cid


class _FakeFedAvg:
    def __init__(self, min_fit_clients=0, min_available_clients=0, min_evaluate_clients=0,
                 initial_parameters=None, fit_metrics_aggregation_fn=None,
                 evaluate_metrics_aggregation_fn=None):
        self.initial_parameters = initial_parameters

    def configure_fit(self, server_round, parameters, client_manager):
        return [(c, types.SimpleNamespace(parameters=parameters, config={})) for c in client_manager]

    def configure_evaluate(self, server_round, parameters, client_manager):
        return [(c, types.SimpleNamespace(parameters=parameters, config={})) for c in client_manager]


class _FakeFitIns:
    def __init__(self, parameters, config):
        self.parameters = parameters
        self.config = config


class _FakeEvaluateIns:
    def __init__(self, parameters, config):
        self.parameters = parameters
        self.config = config


def _stub_flwr_and_tf():
    def _stub(name, **attrs):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules[name] = mod
        return mod

    # Always (re)install the full-featured stub here, even if an earlier
    # section already stubbed a minimal `flwr` (section 3's vehicle.py stub
    # only needs NDArrays/Scalar) — this section needs the fuller surface
    # (FitRes/Parameters/(de)serializers/strategy base), so it must win.
    flc = _stub("flwr")
    flc.client = _stub("flwr.client", NumPyClient=type("NumPyClient", (), {}))
    flc.common = _stub(
        "flwr.common",
        NDArrays=object, Scalar=object, Parameters=_FakeParameters, FitRes=object,
        FitIns=_FakeFitIns, EvaluateIns=_FakeEvaluateIns,
        ndarrays_to_parameters=_ndarrays_to_parameters,
        parameters_to_ndarrays=_parameters_to_ndarrays,
    )
    flc.server = _stub("flwr.server")
    flc.server.client_proxy = _stub("flwr.server.client_proxy", ClientProxy=_FakeClientProxy)
    flc.server.strategy = _stub("flwr.server.strategy", FedAvg=_FakeFedAvg)


def test_fl_channel_wiring():
    print("\n[5] client.py / server.py — FL-channel wiring (real crypto, stubbed flwr/tf)")
    _stub_flwr_and_tf()
    import client as client_mod
    import server as server_mod
    from common.fl_crypto import wrap_for_wire, unwrap_from_wire

    # BUILD_PLAN.md Part D / Phase 11: client.py is PyTorch now — the federated
    # model is a real TCNClassifier exchanged via state_dict, not a Keras model
    # exchanged via get_weights()/set_weights(). Use a real (small) TCN so this
    # exercises the actual serialization path rather than a mock's API surface.
    import torch
    from common.model_tcn import TCNClassifier
    from common.constants import (NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS,
                                   DRIVERS_PROFILE_TO_CODE)
    from common.class_taxonomy import STAGE2_CLASS_NAMES

    def _tcn(seed):
        torch.manual_seed(seed)
        return TCNClassifier(
            n_numeric_features=len(NUMERIC_FEATURE_COLS), n_classes=len(STAGE2_CLASS_NAMES),
            cat_cardinalities=[len(DRIVERS_PROFILE_TO_CODE)] * len(CATEGORICAL_FEATURE_COLS),
            channels=8, n_blocks=1, dropout=0.0, head_hidden=8)

    model_a, model_b = _tcn(1), _tcn(2)
    _keys = list(model_a.state_dict().keys())
    weights_a = [model_a.state_dict()[k].detach().cpu().numpy() for k in _keys]
    weights_b = [model_b.state_dict()[k].detach().cpu().numpy() for k in _keys]

    # ── client.py ───────────────────────────────────────────────────────────
    fl_client = client_mod.IDSFlowerClient(model=model_a, data_provider=lambda: (None, None, None, None), vehicle_id=1)

    wire = fl_client.get_parameters({})
    recovered = unwrap_from_wire(wire)
    check("client get_parameters() output decrypts to the real weights",
          recovered is not None and all(np.array_equal(a, b) for a, b in zip(weights_a, recovered)))

    server_wire = wrap_for_wire(weights_b)
    fl_client.set_parameters(server_wire)
    loaded = [model_a.state_dict()[k].detach().cpu().numpy() for k in _keys]
    check("client set_parameters() decrypts real incoming global weights into the model",
          all(np.allclose(a, b, atol=1e-6) for a, b in zip(weights_b, loaded)))

    before_tamper = [model_a.state_dict()[k].detach().cpu().numpy().copy() for k in _keys]
    tampered_wire = [wire[0].copy()]
    tampered_wire[0][10] ^= 0xFF
    fl_client.set_parameters(tampered_wire)
    after_tamper = [model_a.state_dict()[k].detach().cpu().numpy() for k in _keys]
    check("client set_parameters() on tampered wire payload -> model UNCHANGED (fail-closed)",
          all(np.array_equal(a, b) for a, b in zip(before_tamper, after_tamper)))

    # ── server.py ───────────────────────────────────────────────────────────
    strategy = server_mod.KrumFedProxStrategy.__new__(server_mod.KrumFedProxStrategy)
    strategy.krum_f = 1
    strategy.proximal_mu = 0.01
    strategy.local_epochs = 3
    strategy.batch_size = 256
    strategy.num_rounds = 10
    strategy._session_count = 1
    strategy._krum_history = []
    strategy._metrics_collector = MagicMock()
    strategy._attack_detector = MagicMock()

    plaintext_global = _ndarrays_to_parameters(weights_a)
    clients = [_FakeClientProxy(f"client_{i}") for i in range(3)]
    fit_instructions = strategy.configure_fit(1, plaintext_global, clients)
    _, first_fit_ins = fit_instructions[0]
    recovered_global = unwrap_from_wire(_parameters_to_ndarrays(first_fit_ins.parameters))
    check("server configure_fit() encrypts outgoing global parameters (decryptable, matches real weights)",
          recovered_global is not None and all(np.array_equal(a, b) for a, b in zip(weights_a, recovered_global)))
    check("configure_fit encrypts once per round (same blob for every client)",
          all(first_fit_ins.parameters.tensors == fit_ins.parameters.tensors for _, fit_ins in fit_instructions))

    good_wire_a = _ndarrays_to_parameters(wrap_for_wire(weights_a))
    good_wire_b = _ndarrays_to_parameters(wrap_for_wire(weights_b))
    good_opaque = _parameters_to_ndarrays(good_wire_a)[0]
    corrupted = bytearray(good_opaque.tobytes())
    corrupted[5] ^= 0xFF
    bad_wire = _ndarrays_to_parameters([np.frombuffer(bytes(corrupted), dtype=np.uint8).copy()])

    # H.20: this used to send 3 clients with 1 tampered. Dropping the tampered
    # one left 2, which is BELOW Krum's floor (krum_f+3 = 4) — and the old code
    # "succeeded" only because it fell back to an arbitrary client's weights.
    # That fallback is gone (it could adopt the attacker's update), so the test
    # now supplies enough good clients for Krum to actually run. The
    # too-few-survivors case is asserted separately below.
    # H.24: the four good clients must send FOUR DISTINCT updates, unevenly
    # spaced. The previous fixture sent a,b,a,b — two identical pairs, each at
    # mutual distance 0 — which makes every Krum score tie at 0.0, and the
    # H.24 tie gate rejects the round. It was a genuine tie, not a regression:
    # Krum cannot discriminate between two duplicated updates, and this test is
    # about FL-channel crypto, not about score separation.
    # H.29: FIVE good clients, not four. Dropping the tampered one used to
    # leave n = 4 = krum_f+3, where the Krum neighbour count k = n-f-2 = 1 and
    # the two mutually-closest clients ALWAYS share the minimum score — so the
    # round is rejected as TIED for reasons that have nothing to do with
    # crypto. Unambiguous selection needs n >= krum_f+4.
    good_wires = [
        _ndarrays_to_parameters(wrap_for_wire([w * scale for w in weights_a]))
        for scale in (1.0, 1.7, 4.3, 11.0, 30.0)
    ]
    results = [
        (_FakeClientProxy("client_0"), types.SimpleNamespace(parameters=good_wires[0], num_examples=100)),
        (_FakeClientProxy("client_1"), types.SimpleNamespace(parameters=good_wires[1], num_examples=150)),
        (_FakeClientProxy("client_2"), types.SimpleNamespace(parameters=good_wires[2], num_examples=120)),
        (_FakeClientProxy("client_3"), types.SimpleNamespace(parameters=good_wires[3], num_examples=130)),
        (_FakeClientProxy("client_4"), types.SimpleNamespace(parameters=good_wires[4], num_examples=140)),
        (_FakeClientProxy("client_5"), types.SimpleNamespace(parameters=bad_wire,    num_examples=50)),
    ]
    aggregated_params, _metrics = strategy.aggregate_fit(2, results, [])
    check("server aggregate_fit() succeeds despite one tampered client update",
          aggregated_params is not None)
    check("aggregate_fit excludes the tampered client from Krum's pool",
          strategy._krum_history[-1]["n_clients"] == 5
          and "client_5" not in strategy._krum_history[-1]["client_ids"])
    check("the surviving round is marked krum_valid",
          strategy._krum_history[-1].get("krum_valid") is True)

    # H.20 fail-closed: if tampering leaves too few survivors for Krum, the
    # server must REFUSE rather than adopt an arbitrary client's weights.
    # 3 clients - 1 tampered = 2 survivors, below the krum_f+3 = 4 floor.
    too_few = [
        (_FakeClientProxy("client_0"), types.SimpleNamespace(parameters=good_wire_a, num_examples=100)),
        (_FakeClientProxy("client_1"), types.SimpleNamespace(parameters=good_wire_b, num_examples=150)),
        (_FakeClientProxy("client_2"), types.SimpleNamespace(parameters=bad_wire,    num_examples=50)),
    ]
    agg_few, met_few = strategy.aggregate_fit(3, too_few, [])
    check("too few survivors -> REFUSES to aggregate (no arbitrary fallback)",
          agg_few is None)
    check("...and records the round as krum_valid=False, scores not fabricated",
          strategy._krum_history[-1].get("krum_valid") is False
          and strategy._krum_history[-1].get("krum_scores") is None)

    all_bad = [(_FakeClientProxy("client_x"), types.SimpleNamespace(parameters=bad_wire, num_examples=1))]
    result2, metrics2 = strategy.aggregate_fit(3, all_bad, [])
    check("aggregate_fit with ALL clients failing decrypt -> (None, {}), no crash",
          result2 is None and metrics2 == {})


# ─────────────────────────────────────────────────────────────────────────────
async def main():
    test_crypto_switch()
    await test_network_controller()
    await test_vehicle_sig_pub_wiring()
    test_fl_crypto()
    test_fl_channel_wiring()

    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\n{'='*70}\n{RESULTS['pass']}/{total} checks passed\n{'='*70}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    asyncio.run(main())
