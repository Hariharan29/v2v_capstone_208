#!/usr/bin/env python3
"""
target_model.py — per-mode cost model on real automotive silicon
=================================================================
Answers three things Paper 3 alone cannot:

  1. What do MODE_NORMAL and MODE_SECURE actually cost, given that the paper
     publishes NO figures for ECDSA, ECDH, AES-GCM or XChaCha20-Poly1305?
  2. Does an NXP S32G3 have enough headroom, compared with a Raspberry Pi 4?
  3. Is the design viable in steady state, not just during an incident?

--------------------------------------------------------------------------
THE ACTUAL PER-MODE STACK  (read from vehicle/crypto_switch.py, not assumed)
--------------------------------------------------------------------------
This is the correction that matters. An earlier pass in this project
evaluated "FALCON-1024 per message" as if it were the system's steady state
and recommended dropping to FALCON-512. That was wrong on both counts:
FALCON-512 is not a per-message signer anywhere in this design, and
FALCON-1024 is not the steady state.

  MODE_NORMAL   (steady state, ~99% of runtime)
      sign/msg    ECDSA P-256
      cipher      AES-256-GCM
      per epoch   ECDH P-256 + ML-KEM-768
  MODE_SECURE   (transient: entered on detection, reverts after 20-40 s)
      sign/msg    FALCON-1024          <- NIST L5 non-repudiation, by design
      cipher      XChaCha20-Poly1305
      per epoch   ECDH P-256 + ML-KEM-1024
  EPOCH BEACON  (continuous in BOTH modes, once per 10-15 s)
      sign        FALCON-512           <- bounds an ECDSA break to one epoch

Receive path in both modes has NO epoch cache: every inbound message costs a
signature verify + ECDH exchange + KEM decapsulate.

--------------------------------------------------------------------------
HOW NON-PAPER PRIMITIVES ARE ESTIMATED, AND WHY THE ERROR BARS ARE HONEST
--------------------------------------------------------------------------
For Kyber and FALCON we hold BOTH our x86_64 measurement and the paper's
per-target measurement. Their ratio gives an empirical per-target slowdown
factor. We apply that factor to the primitives the paper omits.

That is a real extrapolation, and it is only as good as the assumption that
different workload classes scale alike. They do not:

  * lattice (Kyber/FALCON) - integer + memory bound; the factor is derived
    from these, so it fits them by construction.
  * ECC (ECDSA/ECDH) - big-integer modular arithmetic. Scales broadly like
    lattice on cores without ECC acceleration. Reasonable, not exact.
  * AES-GCM - RPi4 (ARMv8-A) has AES instructions; RPi2 (ARMv7-A Cortex-A7)
    has NONE; x86_64 has AES-NI. So the lattice-derived factor UNDERSTATES
    RPi2 AES cost badly. Flagged in output, never silently applied.
  * XChaCha20-Poly1305 - pure ARX, no hardware acceleration on any target,
    so it tracks plain integer IPC. The most trustworthy extrapolation here.

Every estimated number is labelled EST. Measured and published numbers are
never mixed with estimates in the same cell without a marker.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from benchmark.paper3_reference import KEM_MS, SIG_MS  # noqa: E402

# ── Targets ─────────────────────────────────────────────────────────────────
# S32G3 is ESTIMATED, not published. An S32G399A is 8x Cortex-A53 @1.3 GHz
# (plus 4x lockstep Cortex-M7 @400 MHz for safety, which do not run the V2X
# stack). Estimated from the A53/A72/A7 integer-IPC relationship and clock:
#   rel. per-core integer throughput ~ IPC_index * GHz
#     Cortex-A7  @0.9 GHz  ~ 1.9 * 0.9 = 1.71
#     Cortex-A53 @1.3 GHz  ~ 2.3 * 1.3 = 2.99
#     Cortex-A72 @1.5 GHz  ~ 4.7 * 1.5 = 7.05
# so one S32G3 A53 core is ~1.75x FASTER than an RPi2 A7 core and ~2.36x
# SLOWER than an RPi4 A72 core. We bracket rather than pick a point estimate.
S32G3 = "NXP S32G3 (est.)"
S32G3_CORES = 8            # A53 application cores available to the V2X stack
S32G3_FROM_RPI4 = 2.36     # multiply RPi4 times by this
S32G3_FROM_RPI2 = 0.57     # multiply RPi2 times by this

# S32G3 carries an HSE (Hardware Security Engine) that accelerates AES, ECC
# (ECDSA/ECDH), SHA and TRNG — but NOT lattice PQC. So MODE_NORMAL can be
# largely offloaded while MODE_SECURE's FALCON/ML-KEM cannot. Modelled
# explicitly rather than assumed either way.
HSE_ACCELERATES = ("ECDSA", "ECDH", "AES")


def estimate_s32g3(rpi2_ms: float | None, rpi4_ms: float | None) -> tuple:
    """Return (low, high) ms for one S32G3 A53 core. Bracketed from both
    anchors; a wide bracket is information, not a defect."""
    cands = []
    if rpi4_ms is not None:
        cands.append(rpi4_ms * S32G3_FROM_RPI4)
    if rpi2_ms is not None:
        cands.append(rpi2_ms * S32G3_FROM_RPI2)
    if not cands:
        return (None, None)
    return (min(cands), max(cands))


def derive_scale_factors(ours: dict) -> dict:
    """Empirical per-target slowdown vs our x86_64, from the 12 primitives
    where we hold both our measurement and the paper's. Returns per-target
    {median, min, max, n}."""
    pairs = {
        "ML-KEM-768":  ("Kyber768", KEM_MS, {"keygen": "keygen", "encapsulate": "encap", "decapsulate": "decap"}),
        "ML-KEM-1024": ("Kyber1024", KEM_MS, {"keygen": "keygen", "encapsulate": "encap", "decapsulate": "decap"}),
        "FALCON-512":  ("FALCON-512", SIG_MS, {"keygen": "keygen", "sign": "sign", "verify": "verify"}),
        "FALCON-1024": ("FALCON-1024", SIG_MS, {"keygen": "keygen", "sign": "sign", "verify": "verify"}),
    }
    targets = ["Renesas R7F7015032", "Aurix TC375 LK", "Raspberry Pi 2", "Raspberry Pi 4"]
    out = {}
    for t in targets:
        ratios = []
        for our_alg, (paper_alg, table, ops) in pairs.items():
            for our_op, paper_op in ops.items():
                k = f"{our_alg} {our_op}"
                if k in ours and ours[k] > 0:
                    ratios.append(table[paper_alg][t][paper_op] / ours[k])
        ratios.sort()
        n = len(ratios)
        out[t] = {
            "median": ratios[n // 2] if n else None,
            "min": ratios[0] if n else None,
            "max": ratios[-1] if n else None,
            "n": n,
        }
    return out


def main():
    jpath = ROOT / "benchmark/results/crypto_benchmark.json"
    if not jpath.exists():
        print("run benchmark_crypto.py --json first")
        return 1
    data = json.loads(jpath.read_text())
    # THE MEAN, DELIBERATELY (H.96). This module computes sustained CPU LOAD =
    # per-message cost x message rate, and total CPU time over N messages is
    # N x the MEAN by definition. The crypto TABLES and FIGURES report the
    # MEDIAN instead, because "a message costs x" is a different claim from
    # "sustained load is y" and the median is the robust statistic for the
    # first. Switching this to a median would silently UNDERSTATE load, and
    # the load model is what the hardware-feasibility projection rests on.
    # Do not "make it consistent" with make_tables.py — the difference is the
    # point. See make_tables._stat.
    ours = {k: v["mean_ms"] for k, v in data["timings"].items()}

    print("=" * 78)
    print("Per-mode cost model on automotive silicon")
    print("=" * 78)

    # ── 1. scale factors ────────────────────────────────────────────────────
    sf = derive_scale_factors(ours)
    print("\n[1] Empirical slowdown vs. this x86_64 host")
    print("    Derived from the 12 Kyber/FALCON ops where we hold both sides.")
    print(f"    {'target':<22}{'median':>9}{'min':>9}{'max':>9}   spread")
    for t, s in sf.items():
        spread = s["max"] / s["min"] if s["min"] else 0
        print(f"    {t:<22}{s['median']:9.1f}{s['min']:9.1f}{s['max']:9.1f}   {spread:5.1f}x")
    print("    A wide spread means the factor is workload-dependent — treat")
    print("    every derived estimate below as an order-of-magnitude guide.")

    # ── 2. non-paper primitives ─────────────────────────────────────────────
    print("\n[2] Primitives Paper 3 does NOT publish, estimated (ms)")
    print("    ECDSA/ECDH = MODE_NORMAL signing + both modes' receive path.")
    print("    AES-GCM = MODE_NORMAL cipher. XChaCha20 = MODE_SECURE cipher.")
    non_paper = [
        ("ECDSA P-256 sign", "ECC"), ("ECDSA P-256 verify", "ECC"),
        ("ECDH P-256 exchange", "ECC"),
        ("AES-256-GCM encrypt", "AES"), ("AES-256-GCM decrypt", "AES"),
        ("XChaCha20-Poly1305 encrypt", "ARX"), ("XChaCha20-Poly1305 decrypt", "ARX"),
    ]
    hdr = f"    {'primitive':<28}{'ours':>9}" + "".join(
        f"{t.split()[0][:8]:>10}" for t in sf) + f"{'S32G3 est':>18}"
    print(hdr)
    est_table = {}
    for prim, cls in non_paper:
        if prim not in ours:
            continue
        row = f"    {prim:<28}{ours[prim]:9.4f}"
        per_t = {}
        for t, s in sf.items():
            v = ours[prim] * s["median"]
            per_t[t] = v
            row += f"{v:10.2f}"
        lo, hi = estimate_s32g3(per_t.get("Raspberry Pi 2"), per_t.get("Raspberry Pi 4"))
        row += f"{lo:8.2f}-{hi:<9.2f}"
        est_table[prim] = {"ours": ours[prim], "targets": per_t, "s32g3": (lo, hi), "class": cls}
        print(row)
    print("\n    CAVEAT — AES on Raspberry Pi 2: the Cortex-A7 has NO ARMv8")
    print("    crypto extensions, so its real AES cost is far above the")
    print("    lattice-derived estimate. The A53 in an S32G3 DOES have them,")
    print("    as does the HSE. Treat the RPi2 AES cells as unusable.")

    # ── 3. S32G3 for the published primitives ───────────────────────────────
    print("\n[3] S32G3 estimates for the published primitives (ms, one A53 core)")
    print(f"    {'primitive':<26}{'RPi2':>9}{'RPi4':>9}{'S32G3 low':>12}{'S32G3 high':>12}")
    s32 = {}
    for alg, table, ops in (("Kyber768", KEM_MS, ("keygen", "encap", "decap")),
                            ("Kyber1024", KEM_MS, ("keygen", "encap", "decap")),
                            ("FALCON-512", SIG_MS, ("keygen", "sign", "verify")),
                            ("FALCON-1024", SIG_MS, ("keygen", "sign", "verify"))):
        for op in ops:
            r2 = table[alg]["Raspberry Pi 2"][op]
            r4 = table[alg]["Raspberry Pi 4"][op]
            lo, hi = estimate_s32g3(r2, r4)
            s32[f"{alg} {op}"] = (lo, hi)
            print(f"    {alg + ' ' + op:<26}{r2:9.2f}{r4:9.2f}{lo:12.2f}{hi:12.2f}")

    def s32_mid(k):
        lo, hi = s32[k]
        return (lo + hi) / 2

    def est_mid(k):
        lo, hi = est_table[k]["s32g3"]
        return (lo + hi) / 2

    # ── 4. per-mode budget on S32G3 ─────────────────────────────────────────
    # H.25: each mode is costed AT ITS OWN CADENCE. This block previously ran
    # both modes at 10 Hz, but MODE_SECURE throttles to 2 Hz by design
    # (common/constants.py SECURE_MODE_MIN_INTERVAL_S = 0.5) — the throttle
    # exists precisely so the escalated tier costs less per second. Charging it
    # at the MODE_NORMAL rate overstated its load 5x and produced a
    # "73% of one thread, 27% margin" verdict that the design never incurs.
    print("\n[4] PER-MODE BUDGET on S32G3 (8x A53 @1.3 GHz)")
    print("    Each mode at ITS OWN cadence: MODE_NORMAL 10 Hz, MODE_SECURE")
    print("    2 Hz (throttled by design). Using S32G3 bracket midpoints.")
    print("    Software only — HSE offload considered separately in [5].")

    n_neigh = 10
    NORMAL_HZ, SECURE_HZ = 10.0, 2.0

    normal_tx = est_mid("ECDSA P-256 sign") + est_mid("AES-256-GCM encrypt")
    normal_rx = (est_mid("ECDSA P-256 verify") + est_mid("ECDH P-256 exchange")
                 + s32_mid("Kyber768 decap") + est_mid("AES-256-GCM decrypt"))
    secure_tx = s32_mid("FALCON-1024 sign") + est_mid("XChaCha20-Poly1305 encrypt")
    secure_rx = (s32_mid("FALCON-1024 verify") + est_mid("ECDH P-256 exchange")
                 + s32_mid("Kyber1024 decap") + est_mid("XChaCha20-Poly1305 decrypt"))
    beacon = s32_mid("FALCON-512 sign") / 12.5          # once per 10-15 s
    beacon_rx = s32_mid("FALCON-512 verify") * n_neigh / 12.5

    rows = [
        ("MODE_NORMAL  (steady state)", normal_tx, normal_rx, NORMAL_HZ),
        ("MODE_SECURE  (incident)", secure_tx, secure_rx, SECURE_HZ),
    ]
    print(f"\n    {'mode':<30}{'Hz':>5}{'tx/msg':>9}{'rx/msg':>9}{'tx load':>9}"
          f"{'rx load':>9}{'total':>9}{'cores':>8}")
    budget = {}
    for name, tx, rx, hz in rows:
        txl = tx * hz / 1000.0
        rxl = rx * hz * n_neigh / 1000.0
        tot = txl + rxl + (beacon + beacon_rx) / 1000.0
        budget[name] = {"tx_ms": tx, "rx_ms": rx, "total_load": tot,
                        "cores_of_8": tot, "hz": hz}
        print(f"    {name:<30}{hz:5.0f}{tx:9.2f}{rx:9.2f}{txl*100:8.0f}%"
              f"{rxl*100:8.0f}%{tot*100:8.0f}%{tot:8.2f}")
    print(f"\n    epoch beacon adds {(beacon + beacon_rx):.2f} ms/s "
          f"({(beacon+beacon_rx)/10:.2f}% of a core) in BOTH modes.")

    # Two DIFFERENT constraints, and reporting only the chip-wide one is
    # misleading. Receive work fans out across cores; per-message SIGNING
    # cannot — a single BSM is signed by one thread, so the tx path must fit
    # inside the inter-message interval on ONE core.
    print(f"\n    S32G3 has {S32G3_CORES} A53 cores. TWO separate constraints:")
    for name, b in budget.items():
        # Per-mode budget: the inter-message interval AT THAT MODE'S cadence.
        # MODE_SECURE's 2 Hz gives a 500 ms window, not 100 ms.
        budget_ms = 1000.0 / b["hz"]
        chip = b["cores_of_8"] / S32G3_CORES
        tx_margin = b["tx_ms"] / budget_ms
        max_hz = 1000.0 / b["tx_ms"] if b["tx_ms"] else float("inf")
        b["chip_fraction"] = chip
        b["tx_single_thread_fraction"] = tx_margin
        b["max_tx_hz"] = max_hz
        print(f"\n      {name}")
        print(f"        chip-wide      {b['cores_of_8']:.2f} of {S32G3_CORES} cores "
              f"= {chip*100:.0f}% of the SoC  -> "
              f"{'fine' if chip < 0.5 else 'tight'}")
        # b["hz"], not the loop variable `hz` — that leaked the LAST row's
        # cadence into every row's label, so MODE_NORMAL read "100 ms budget
        # at 2 Hz" and both rows claimed "OK at 10 Hz".
        print(f"        single-thread  tx {b['tx_ms']:.2f} ms vs {budget_ms:.0f} ms "
              f"budget at {b['hz']:.0f} Hz = {tx_margin*100:.0f}% used, "
              f"{(1-tx_margin)*100:.0f}% margin")
        print(f"        max tx rate    {max_hz:.1f} Hz "
              f"({'OK' if max_hz >= b['hz'] else 'CANNOT sustain'} "
              f"at {b['hz']:.0f} Hz)")
        print(f"        BINDING CONSTRAINT: "
              f"{'single-threaded signing' if tx_margin > chip else 'aggregate throughput'}")

    # ── 5. vs RPi4, and the HSE question ────────────────────────────────────
    print("\n[5] S32G3 vs Raspberry Pi 4")
    print(f"    Per core, an S32G3 A53 @1.3 GHz is ~{S32G3_FROM_RPI4:.1f}x SLOWER")
    print(f"    than an RPi4 A72 @1.5 GHz (in-order 2-wide vs out-of-order 3-wide).")
    print(f"    But S32G3 has {S32G3_CORES} of them vs RPi4's 4, so aggregate")
    print(f"    throughput is ~{S32G3_CORES / 4 / S32G3_FROM_RPI4:.2f}x RPi4 —")
    print("    comparable overall, worse on any SINGLE-THREADED critical path.")
    print("    Per-message signing IS such a path: one BSM cannot be signed by")
    print("    eight cores. So the tx/msg column is the binding constraint,")
    print("    and there the S32G3 is strictly worse than an RPi4.")
    print("\n    HSE (Hardware Security Engine) changes MODE_NORMAL only:")
    print(f"      accelerated: {', '.join(HSE_ACCELERATES)}  -> MODE_NORMAL")
    print("      NOT accelerated: FALCON, ML-KEM (no lattice PQC in HSE)")
    print("      => MODE_NORMAL has substantial headroom beyond the software")
    print("         numbers above; MODE_SECURE gets no help at all.")

    # ── 6. Effective BSM rate — the unintended throttle ─────────────────────
    print("\n[6] EFFECTIVE BSM RATE in secure mode (the unintended throttle)")
    print("    vehicle.py's generation loop is:")
    print("        msg = generate(); payload = sign_and_encrypt(...)   # BLOCKING")
    print("        await publish(...); await asyncio.sleep(interval_s)")
    print("    interval_s comes from the REPLAY data's recorded cadence and is")
    print("    NOT mode-aware. The sleep does not subtract signing time, so the")
    print("    period is (sign + interval), not (interval). Nothing throttles")
    print("    deliberately — the rate sags as a side effect.")

    nominal_hz = 10.0
    interval_ms = 1000.0 / nominal_hz
    print(f"\n    {'platform':<24}{'mode':<10}{'sign ms':>9}{'period ms':>11}"
          f"{'eff Hz':>9}{'drop':>8}{'loop blocked':>14}")
    rate_report = {}
    plats = [
        ("this laptop (measured)", ours.get("ECDSA P-256 sign", 0)
         + ours.get("AES-256-GCM encrypt", 0),
         data["end_to_end"]["secure"]["sign_and_encrypt"]["mean_ms"]),
        ("NXP S32G3 (est)", normal_tx, secure_tx),
        ("NXP S32G274A (est)", normal_tx * 1.3, secure_tx * 1.3),
        ("Raspberry Pi 4 (pub)", None, SIG_MS["FALCON-1024"]["Raspberry Pi 4"]["sign"]),
        ("Raspberry Pi 2 (pub)", None, SIG_MS["FALCON-1024"]["Raspberry Pi 2"]["sign"]),
    ]
    for name, n_ms, s_ms in plats:
        for mode, t in (("normal", n_ms), ("secure", s_ms)):
            if t is None:
                continue
            period = t + interval_ms
            eff = 1000.0 / period
            drop = (nominal_hz - eff) / nominal_hz
            blocked = t / period
            print(f"    {name:<24}{mode:<10}{t:9.2f}{period:11.2f}{eff:9.2f}"
                  f"{drop*100:7.1f}%{blocked*100:13.1f}%")
            rate_report[f"{name}|{mode}"] = {
                "sign_ms": t, "period_ms": period, "effective_hz": eff,
                "rate_drop": drop, "event_loop_blocked": blocked}

    print("\n    TWO consequences, both real:")
    print("      1. RATE SAG. On an S32G3 the secure-mode BSM rate falls from")
    print("         10 Hz to ~5.8 Hz — a 42% drop — with no code intending it.")
    print("         Safety messages silently halve in frequency exactly when")
    print("         an attack is in progress.")
    print("      2. EVENT-LOOP BLOCKING. sign_and_encrypt() is a synchronous")
    print("         call inside an asyncio loop, so it blocks RECEPTION and IDS")
    print("         inference too — ~42% of wall-clock on an S32G3. Inbound")
    print("         BSMs queue behind our own signing.")
    print("    Neither is visible on this laptop (15% sag) which is why the")
    print("    Docker runs did not surface it. Emulate with constrained_sim.py.")

    # Wire-size fragmentation check — flagged by the TM4C1294 precedent.
    normal_wire = data["sizes"].get("E2E normal wire payload")
    secure_wire = data["sizes"].get("E2E secure wire payload")
    if normal_wire and secure_wire:
        print(f"\n    MTU: MODE_SECURE wire payload is {secure_wire:,} B vs "
              f"{normal_wire:,} B ({secure_wire/normal_wire:.1f}x).")
        print(f"    A 1500 B Ethernet MTU fragments this into "
              f"{-(-secure_wire // 1500)} datagrams. The TI TM4C1294 hybrid")
        print("    IKEv2 result kept +42% traffic UNDER the MTU specifically to")
        print("    avoid fragmentation; we are far past that. On CAN-XL "
              "(2048 B)")
        print("    it still fragments. Worth stating as a known cost.")

    outp = ROOT / "benchmark/results/target_model.json"
    outp.write_text(json.dumps({
        "scale_factors": sf, "estimated_primitives": {
            k: {"ours": v["ours"], "targets": v["targets"],
                "s32g3_low": v["s32g3"][0], "s32g3_high": v["s32g3"][1],
                "class": v["class"]} for k, v in est_table.items()},
        "s32g3_published_primitives": {k: {"low": v[0], "high": v[1]}
                                       for k, v in s32.items()},
        "per_mode_budget": budget,
        "effective_bsm_rate": rate_report,
    }, indent=2))
    print(f"\nwrote {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
