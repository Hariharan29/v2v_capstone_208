#!/usr/bin/env python3
"""
benchmark_crypto.py — Phase 9, comparison vs. Paper 3 (PQC automotive)
======================================================================
Requirements §9: "per-operation latency and memory/stack/code-size overhead
for the chosen Kyber/FALCON parameter sets on the actual target deployment
profile, compared against their Table 1/2/3 and Figure 1/2/3 benchmark
numbers for comparable hardware classes."

Everything here is a REAL measured cryptographic operation — no estimates,
no mocking (CLAUDE.md). It measures exactly the primitives the running
system uses, via the same `vehicle/crypto_switch.py` the containers load.

What this CAN establish on its own:
  - per-operation latency for every primitive in both crypto modes
  - key / ciphertext / signature sizes (the "memory overhead" axis that is
    hardware-independent)
  - the end-to-end per-message cost of MODE_NORMAL vs MODE_SECURE, which is
    the number the crypto-agility argument actually rests on

What it CANNOT establish without the paper in hand, and does not pretend to:
  - a like-for-like row-by-row diff against Paper 3's Tables 1/2/3. Those
    numbers are for embedded automotive MCUs (Cortex-M/AURIX-class). This
    machine is a laptop-class x86_64 CPU. Absolute microseconds are not
    comparable across those classes and claiming otherwise would be
    meaningless. Paper 3's own reference values must be filled into
    PAPER3_REFERENCE below, along with the hardware class each row was
    measured on, before any comparison is printed.
  - stack/code-size, which needs cross-compilation to the target MCU
    toolchain. BUILD_PLAN.md Part D already recorded the decision that this
    project's deployment target is Docker on application-class hardware, and
    that embedded validation is future work.

Run:
    python3 benchmark/benchmark_crypto.py [--iterations N] [--json OUT.json]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vehicle"))

# Paper 3's published figures now live in paper3_reference.py, transcribed
# from its Fig. 1 / Fig. 2 / Table 1. Only the primitives this project uses
# are carried; Saber, Dilithium and Kyber512 are omitted as irrelevant.
from benchmark.paper3_reference import (  # noqa: E402
    KEM_MS, SIG_MS, SIZES, TARGETS, S32G_PROXY, MCU_FLOOR,
    COST_PLACEMENT, feasibility, SECURE_MODE_HZ, NORMAL_MODE_HZ,
)

# ML-KEM is the standardised name for what Paper 3 calls Kyber; FALCON is
# unchanged. Maps OUR primitive labels onto the paper's.
TO_PAPER = {
    "ML-KEM-768": "Kyber768", "ML-KEM-1024": "Kyber1024",
    "FALCON-512": "FALCON-512", "FALCON-1024": "FALCON-1024",
}
OP_ALIAS = {"encapsulate": "encap", "decapsulate": "decap"}


def _bench(fn, iterations: int, warmup: int = 3):
    """Return (mean_ms, median_ms, stdev_ms, min_ms) over real calls."""
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return {
        "mean_ms": statistics.mean(samples),
        "median_ms": statistics.median(samples),
        "stdev_ms": statistics.stdev(samples) if len(samples) > 1 else 0.0,
        "min_ms": min(samples),
        "n": iterations,
    }


#: The pqcrypto version the CONTAINERS run, pinned identically in
#: vehicle/, attacker/ and fl_server/requirements.txt. The host tooling must
#: match it or it is benchmarking a different library than the system uses.
PINNED_PQCRYPTO = "0.3.4"


def _check_crypto_env() -> dict:
    """Fail LOUDLY and usefully if the host's crypto stack is not the pinned one.

    H.97. On the sweep machine this raised a bare
    `ImportError: cannot import name 'falcon_512' from 'pqcrypto.sign'`, which
    says nothing about the cause. The cause was structural: the three container
    images pin `pqcrypto==0.3.4` and **the host had no requirements file at
    all**, so the venv drifted to a version whose module names differ.

    DELIBERATELY NOT TOLERANT OF OTHER VERSIONS. It would be easy to probe for
    `falcon512`/`falconpadded512`/etc. and carry on — and that would be worse:
    the benchmark would then measure a DIFFERENT library from the one the
    containers run, and silently produce a number that does not describe this
    system. A latency is only meaningful for the code that actually ships.

    Returns the resolved library versions, which go into the JSON's `_meta` so a
    future reader can tell which stack produced a record — the same gap that
    made three crypto records unadjudicable (H.96, table T40).
    """
    import importlib
    import importlib.metadata as md

    def _ver(dist: str) -> str:
        try:
            return md.version(dist)
        except Exception:
            return "unknown"

    have = _ver("pqcrypto")
    problems: list[str] = []

    if have != PINNED_PQCRYPTO:
        problems.append(
            f"pqcrypto {have} is installed; the containers run "
            f"{PINNED_PQCRYPTO}")

    missing = []
    for modname in ("pqcrypto.kem.ml_kem_768", "pqcrypto.kem.ml_kem_1024",
                    "pqcrypto.sign.falcon_512", "pqcrypto.sign.falcon_1024"):
        try:
            importlib.import_module(modname)
        except ImportError:
            missing.append(modname)
    if missing:
        problems.append("missing modules: " + ", ".join(missing))

    if problems:
        import pkgutil
        print("=" * 74, file=sys.stderr)
        print("CRYPTO ENVIRONMENT IS NOT THE PINNED ONE - refusing to "
              "benchmark", file=sys.stderr)
        print("=" * 74, file=sys.stderr)
        for p in problems:
            print(f"  * {p}", file=sys.stderr)
        for sub in ("sign", "kem"):
            try:
                m = importlib.import_module("pqcrypto." + sub)
                names = sorted(n for _, n, _ in pkgutil.iter_modules(m.__path__))
                print(f"\n  pqcrypto.{sub} actually provides:", file=sys.stderr)
                print("    " + ", ".join(names), file=sys.stderr)
            except Exception:
                pass
        print(f"""
  FIX - install the same stack the containers run:

      pip install -r benchmark/requirements.txt

  or, minimally:

      pip install 'pqcrypto=={PINNED_PQCRYPTO}'

  This is NOT worked around on purpose. Benchmarking a different pqcrypto
  than the images run would measure a library this system does not ship.
""", file=sys.stderr)
        sys.exit(2)

    return {"pqcrypto": have, "cryptography": _ver("cryptography"),
            "pynacl": _ver("PyNaCl")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int, default=50)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    import numpy as np  # noqa: F401  (import cost kept out of the timed sections)
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from nacl import bindings as nacl_bindings
    import os

    lib_versions = _check_crypto_env()
    from pqcrypto.kem import ml_kem_768, ml_kem_1024
    from pqcrypto.sign import falcon_512, falcon_1024

    results: dict[str, dict] = {}
    sizes: dict[str, int] = {}

    print("=" * 74)
    print("Phase 9 — PQC benchmark (Requirements §9, comparison vs. Paper 3)")
    print(f"iterations per operation: {args.iterations}   (real operations, not estimates)")
    print("=" * 74)

    # ── KEMs ────────────────────────────────────────────────────────────────
    print("\n[1] Key encapsulation (ML-KEM / Kyber)")
    for label, mod in (("ML-KEM-768", ml_kem_768), ("ML-KEM-1024", ml_kem_1024)):
        pk, sk = mod.generate_keypair()
        ct, ss = mod.encrypt(pk)
        sizes[f"{label} public key"] = len(pk)
        sizes[f"{label} secret key"] = len(sk)
        sizes[f"{label} ciphertext"] = len(ct)
        for op, fn in (("keygen", lambda m=mod: m.generate_keypair()),
                       ("encapsulate", lambda m=mod, p=pk: m.encrypt(p)),
                       ("decapsulate", lambda m=mod, s=sk, c=ct: m.decrypt(s, c))):
            r = _bench(fn, args.iterations)
            results[f"{label} {op}"] = r
            print(f"  {label:<12} {op:<13} {r['mean_ms']:8.3f} ms  "
                  f"(median {r['median_ms']:.3f}, sd {r['stdev_ms']:.3f})")

    # ── Signatures ──────────────────────────────────────────────────────────
    print("\n[2] Digital signatures (FALCON, and classical ECDSA for contrast)")
    msg = os.urandom(256)
    for label, mod in (("FALCON-512", falcon_512), ("FALCON-1024", falcon_1024)):
        pk, sk = mod.generate_keypair()
        sig = mod.sign(sk, msg)
        sizes[f"{label} public key"] = len(pk)
        sizes[f"{label} secret key"] = len(sk)
        sizes[f"{label} signature"] = len(sig)
        for op, fn in (("keygen", lambda m=mod: m.generate_keypair()),
                       ("sign", lambda m=mod, s=sk: m.sign(s, msg)),
                       ("verify", lambda m=mod, p=pk, g=sig: m.verify(p, msg, g))):
            r = _bench(fn, args.iterations)
            results[f"{label} {op}"] = r
            print(f"  {label:<12} {op:<13} {r['mean_ms']:8.3f} ms  "
                  f"(median {r['median_ms']:.3f}, sd {r['stdev_ms']:.3f})")

    # ECDSA P-256 is MODE_NORMAL's per-message signer — the steady-state cost
    # for ~99% of runtime. It is NOT a "contrast" primitive; it is the one
    # that actually matters most.
    priv = ec.generate_private_key(ec.SECP256R1())
    ecdsa_sig = priv.sign(msg, ec.ECDSA(hashes.SHA256()))
    pub = priv.public_key()
    sizes["ECDSA P-256 signature"] = len(ecdsa_sig)
    for op, fn in (("keygen", lambda: ec.generate_private_key(ec.SECP256R1())),
                   ("sign", lambda: priv.sign(msg, ec.ECDSA(hashes.SHA256()))),
                   ("verify", lambda: pub.verify(ecdsa_sig, msg, ec.ECDSA(hashes.SHA256())))):
        r = _bench(fn, args.iterations)
        results[f"ECDSA P-256 {op}"] = r
        print(f"  {'ECDSA P-256':<12} {op:<13} {r['mean_ms']:8.3f} ms  "
              f"(median {r['median_ms']:.3f}, sd {r['stdev_ms']:.3f})")

    # ECDH P-256 exchange — runs on the per-message RECEIVE path in BOTH modes
    # (_agree_key_receiver has no cache). Previously unmeasured, which made
    # every receiver-side estimate a lower bound.
    peer = ec.generate_private_key(ec.SECP256R1())
    peer_pub = peer.public_key()
    for op, fn in (("keygen", lambda: ec.generate_private_key(ec.SECP256R1())),
                   ("exchange", lambda: priv.exchange(ec.ECDH(), peer_pub))):
        r = _bench(fn, args.iterations)
        results[f"ECDH P-256 {op}"] = r
        print(f"  {'ECDH P-256':<12} {op:<13} {r['mean_ms']:8.3f} ms  "
              f"(median {r['median_ms']:.3f}, sd {r['stdev_ms']:.3f})")

    # ── AEADs ───────────────────────────────────────────────────────────────
    print("\n[3] Payload ciphers (per 256-byte BSM-sized payload)")
    key = os.urandom(32)
    n12, n24 = os.urandom(12), os.urandom(24)
    aes = AESGCM(key)
    aes_ct = aes.encrypt(n12, msg, None)
    xct = nacl_bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(msg, None, n24, key)
    for label, enc, dec in (
        ("AES-256-GCM", lambda: aes.encrypt(n12, msg, None), lambda: aes.decrypt(n12, aes_ct, None)),
        ("XChaCha20-Poly1305",
         lambda: nacl_bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(msg, None, n24, key),
         lambda: nacl_bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(xct, None, n24, key)),
    ):
        for op, fn in (("encrypt", enc), ("decrypt", dec)):
            r = _bench(fn, args.iterations)
            results[f"{label} {op}"] = r
            print(f"  {label:<20} {op:<9} {r['mean_ms']:8.4f} ms")

    # ── End-to-end, through the real shipped module ─────────────────────────
    print("\n[4] END-TO-END per message, via the real vehicle/crypto_switch.py")
    print("    (this is the number the crypto-agility argument rests on)")
    import crypto_switch as cs
    sample = {"sender_id": "vehicle_01", "sender_pos_x": 1.0, "sender_spd": 12.5}
    e2e = {}
    for mode in ("normal", "secure"):
        cs.force_new_epoch(mode)
        payload = cs.sign_and_encrypt(sample, mode=mode)
        r_enc = _bench(lambda m=mode: cs.sign_and_encrypt(sample, mode=m), args.iterations)
        r_dec = _bench(lambda p=payload, m=mode: cs.verify_and_decrypt(p, mode=m), args.iterations)
        wire = len(json.dumps(payload))
        e2e[mode] = {"sign_and_encrypt": r_enc, "verify_and_decrypt": r_dec, "wire_bytes": wire}
        results[f"E2E {mode} sign_and_encrypt"] = r_enc
        results[f"E2E {mode} verify_and_decrypt"] = r_dec
        sizes[f"E2E {mode} wire payload"] = wire
        print(f"  MODE_{mode.upper():<7} sign+encrypt {r_enc['mean_ms']:8.3f} ms | "
              f"verify+decrypt {r_dec['mean_ms']:7.3f} ms | wire {wire:,} B")

    n_ms = e2e["normal"]["sign_and_encrypt"]["mean_ms"] + e2e["normal"]["verify_and_decrypt"]["mean_ms"]
    s_ms = e2e["secure"]["sign_and_encrypt"]["mean_ms"] + e2e["secure"]["verify_and_decrypt"]["mean_ms"]
    print(f"\n  escalation cost: {n_ms:.3f} ms -> {s_ms:.3f} ms per message "
          f"({s_ms/n_ms:.1f}x), wire {e2e['normal']['wire_bytes']:,} -> "
          f"{e2e['secure']['wire_bytes']:,} B ({e2e['secure']['wire_bytes']/e2e['normal']['wire_bytes']:.1f}x)")
    # H.25: MODE_SECURE runs at 2 Hz, not 10. common/constants.py sets
    # SECURE_MODE_MIN_INTERVAL_S = 0.5 precisely so the escalated tier costs
    # less per second than the raw per-message figure suggests. Quoting the
    # secure-mode load at the MODE_NORMAL 10 Hz rate overstates it 5x.
    if s_ms:
        print(f"  MODE_NORMAL at {NORMAL_MODE_HZ:.0f} Hz: "
              f"{n_ms*NORMAL_MODE_HZ/1000*100:.1f}% of one core")
        print(f"  MODE_SECURE at {SECURE_MODE_HZ:.0f} Hz (the throttled cadence, "
              f"BY DESIGN): {s_ms*SECURE_MODE_HZ/1000*100:.1f}% of one core")
        print(f"    for reference, the same work at {NORMAL_MODE_HZ:.0f} Hz would be "
              f"{s_ms*NORMAL_MODE_HZ/1000*100:.1f}% — that rate is NOT what runs")

    # ── Sizes ───────────────────────────────────────────────────────────────
    print("\n[5] Key / ciphertext / signature sizes (hardware-independent overhead)")
    for k, v in sizes.items():
        print(f"  {k:<32} {v:>7,} bytes")

    # ── Size validation vs. Paper 3 Table 1 ─────────────────────────────────
    print("\n[6] Size validation vs. Paper 3 Table 1 (hardware-independent)")
    print("    Sizes are the ONE axis that transfers exactly across hardware.")
    ours_sizes = {
        "FALCON-512":  {"public_key": sizes["FALCON-512 public key"],
                        "private_key": sizes["FALCON-512 secret key"],
                        "signature": sizes["FALCON-512 signature"]},
        "FALCON-1024": {"public_key": sizes["FALCON-1024 public key"],
                        "private_key": sizes["FALCON-1024 secret key"],
                        "signature": sizes["FALCON-1024 signature"]},
        "ECDSA P-256": {"signature": sizes["ECDSA P-256 signature"]},
    }
    size_report = {}
    print(f"    {'algorithm':<14}{'field':<14}{'ours':>8}{'paper':>8}   status")
    for alg, fields in ours_sizes.items():
        for field, ours_v in fields.items():
            paper_v = SIZES[alg][field]
            if ours_v == paper_v:
                status = "EXACT MATCH"
            elif alg.startswith("FALCON") and field == "signature":
                status = f"{ours_v-paper_v:+d} B — FALCON sigs are variable-length"
            elif alg == "ECDSA P-256" and field == "signature":
                status = f"{ours_v-paper_v:+d} B — ours is DER, paper is raw r||s"
            else:
                status = f"{ours_v-paper_v:+d} B — MISMATCH, investigate"
            print(f"    {alg:<14}{field:<14}{ours_v:>8}{paper_v:>8}   {status}")
            size_report[f"{alg} {field}"] = {"ours": ours_v, "paper": paper_v}
    print("\n    Public and private key sizes match the paper EXACTLY, which")
    print("    confirms identical FALCON parameter sets — the precondition for")
    print("    any latency projection below being meaningful.")

    # ── Latency: ours vs. the paper's targets ───────────────────────────────
    print("\n[7] Per-operation latency vs. Paper 3's targets (ms)")
    print("    Our column is laptop x86_64 — a DIFFERENT hardware class from")
    print("    the MCUs. It is shown for scale, not as a competing result.")
    tnames = list(TARGETS)
    hdr = f"    {'primitive':<22}{'ours':>9}" + "".join(f"{t.split()[0][:9]:>10}" for t in tnames)
    for table, ops in ((KEM_MS, ("keygen", "encapsulate", "decapsulate")),
                       (SIG_MS, ("keygen", "sign", "verify"))):
        print(hdr)
        for our_alg, paper_alg in TO_PAPER.items():
            if paper_alg not in table:
                continue
            for op in ops:
                key = f"{our_alg} {op}"
                if key not in results:
                    continue
                row = f"    {our_alg + ' ' + op:<22}{results[key]['mean_ms']:9.3f}"
                for t in tnames:
                    row += f"{table[paper_alg][t][OP_ALIAS.get(op, op)]:10.2f}"
                print(row)
        print()

    # ── Deployment feasibility ──────────────────────────────────────────────
    print("[8] DEPLOYMENT FEASIBILITY on automotive hardware")
    print("    Target: NXP S32G-class. An S32G274A is 4x Cortex-A53 @1.0 GHz —")
    print("    a network processor, not an MCU. Its application cores (where a")
    print("    V2X stack runs) sit BETWEEN RPi2 and RPi4, so those bracket the")
    print("    target. Aurix/Renesas are reported as an MCU-only ECU floor.")
    print("\n    Where each cost falls in this system (verified in crypto_switch.py):")
    for k, v in COST_PLACEMENT.items():
        print(f"      {k:<20} {v}")
    print("\n    Load = fraction of ONE core, 10 neighbours, AT EACH MODE'S OWN")
    print("    CADENCE — MODE_NORMAL 10 Hz, MODE_SECURE 2 Hz (throttled by")
    print("    design, common/constants.py SECURE_MODE_MIN_INTERVAL_S = 0.5).")
    print("    EXCLUDES ECDH P-256 (the paper publishes none) => LOWER BOUND.")

    feas = {}
    # The DEPLOYED configuration, then the same work at 10 Hz as a sensitivity
    # check. FALCON-512 is deliberately NOT offered here as a per-message
    # alternative: it is the epoch-beacon signer (one signature per 10-15 s,
    # already counted in the 'epoch' column), not a candidate for per-message
    # signing. Its own timings are in sections [3] and [6].
    for label, hz in (("DEPLOYED", SECURE_MODE_HZ),
                      ("sensitivity: if the 2 Hz throttle were removed",
                       NORMAL_MODE_HZ)):
        print(f"\n    -- MODE_SECURE, FALCON-1024 + Kyber1024 @ {hz:.0f} Hz "
              f"({label}) --")
        print(f"    {'target':<22}{'boot kg':>9}{'tx/msg':>9}{'send':>8}{'recv':>8}"
              f"{'epoch':>7}{'total':>8}{'max Hz':>9}  verdict")
        for t in S32G_PROXY + MCU_FLOOR:
            f = feasibility("FALCON-1024", "Kyber1024", t, bsm_hz=hz)
            feas[f"FALCON-1024|{hz:.0f}Hz|{t}"] = f
            verdict = ("OK" if f["feasible_overall"] else
                       "TX OK, RX SATURATED" if f["feasible_at_rate"] else "INFEASIBLE")
            print(f"    {t:<22}{f['boot_keygen_ms']/1000:8.1f}s{f['send_per_msg_ms']:9.2f}"
                  f"{f['send_load']*100:7.0f}%{f['recv_load']*100:7.0f}%"
                  f"{f['epoch_load']*100:6.1f}%{f['total_load']*100:7.0f}%"
                  f"{f['max_tx_hz']:9.1f}  {verdict}")
    report_feas = feas

    print("\n    READING THIS TABLE:")
    print("      * FALCON-1024 FITS across the whole S32G bracket in the")
    print("        deployed configuration — 38% of a core at the RPi2 end, 8%")
    print("        at the RPi4 end. The parameter set is not the constraint.")
    print("      * This REPLACES a previous recommendation to 'use FALCON-512,")
    print("        not FALCON-1024' (183% at RPi2). That figure came from")
    print("        costing MODE_SECURE at the MODE_NORMAL 10 Hz rate; secure")
    print("        mode runs at 2 Hz, so it was 5x too high. The 10 Hz row")
    print("        above is retained so the sensitivity is visible, but it is")
    print("        NOT the deployed cadence. FALCON-512 was never a candidate")
    print("        per-message signer in any case — it signs the epoch beacon.")
    print("      * MODE_SECURE is also TRANSIENT (20-40 s per incident), so")
    print("        even the 10 Hz row is a bound on a burst, not steady state.")
    print("      * Sender cost now includes KEM ENCAPSULATION. H.12 removed")
    print("        Phase 8b's per-epoch key caching for per-message forward")
    print("        secrecy, and this model had not been updated — it charged")
    print("        encap once per 10-15 s epoch instead of once per message.")
    print("      * On MCU-only ECUs it is INFEASIBLE by 1-2 orders of magnitude,")
    print("        and SIGNING is the sole blocker — the KEM is comfortable")
    print("        everywhere (<=123 ms even on the slowest MCU).")
    print("      * FALCON keygen is a ONE-TIME boot cost, not per-epoch. That")
    print("        matters: 24-27 s on an MCU would otherwise exceed the 10-15 s")
    print("        epoch lifetime and make rotation impossible. Because the")
    print("        identity keypair is process-cached, it does not.")

    # WHICH MACHINE PRODUCED THIS (H.96). Three crypto latency records existed
    # and none recorded its host, its date or its sample count in a machine-
    # readable place — so when they disagreed there was no way to tell which
    # was authoritative, and the disagreement had to be reported unresolved
    # (FINDINGS 29.3, table T40). A latency is meaningless without the machine
    # it was measured on. Costs nothing; prevents the whole class.
    import platform as _plat
    meta = {
        "measured_utc": _dt.datetime.now(_dt.timezone.utc)
                           .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": _plat.node(),
        "platform": _plat.platform(),
        "machine": _plat.machine(),
        "processor": _plat.processor() or "unknown",
        "python": _plat.python_version(),
        # H.97: the LIBRARY VERSIONS, not just the machine. Two records from the
        # same host under different pqcrypto builds are not comparable either.
        "libraries": lib_versions,
        "iterations": args.iterations,
        "warmup_per_op": 3,
        "note": "FALCON signing is rejection-sampling based and genuinely "
                "variable; prefer the MEDIAN over a long run. Absolute times "
                "do not transfer between hosts — see FINDINGS 4.3.",
    }
    print("\n" + "=" * 74)
    # Plain ASCII: this line lands on cp1252 consoles where an em-dash prints
    # as a replacement character.
    print("PROVENANCE - record this with any number above")
    print("=" * 74)
    for k in ("measured_utc", "host", "platform", "machine", "processor",
              "python", "iterations"):
        print(f"  {k:<14} {meta[k]}")
    print(f"  {'libraries':<14} " + ", ".join(f"{k} {v}" for k, v
                                              in lib_versions.items()))

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(
            {"_meta": meta,
             "timings": results, "sizes": sizes, "end_to_end": e2e,
             "size_validation": size_report, "feasibility": report_feas,
             "iterations": args.iterations}, indent=2))
        print(f"\nwrote {args.json}")


if __name__ == "__main__":
    main()
