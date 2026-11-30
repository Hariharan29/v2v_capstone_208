#!/usr/bin/env python3
"""
constrained_sim.py — emulate automotive silicon on a laptop, honestly
======================================================================
We have no access to an S32G, an AURIX or an i.MX. The next best thing is to
run the REAL stack under a CPU budget calibrated so that our crypto
primitives take as long as they would on the target.

WHAT THIS DOES AND DOES NOT REPRODUCE — read before quoting any result.

Reproduced:
  * per-operation CPU TIME. If FALCON-1024 signing takes 73 ms on an S32G3
    and 15.9 ms here, a 4.6x quota makes it take ~73 ms here too. Every
    timing-dependent behaviour downstream — event-loop blocking, queue
    growth, effective BSM rate, IDS latency under load — then follows.
  * core COUNT, via cpuset, so single-thread vs aggregate constraints behave
    like the target's.

NOT reproduced, and these are real limits:
  * THROUGHPUT. This is the big one, and it bit a real run (BUILD_PLAN H.18).
    A CPU quota does two things at once and only one of them is wanted:
    each operation takes proportionally longer (good, that is the point), AND
    the container's aggregate work per second is cut by the same factor (bad).
    A real S32G3 core delivers 1000 ms of slow work per second; a container at
    0.14 CPU delivers 140 ms of fast work per second. Per-operation latency
    matches, total throughput is ~7x too low. With a host core faster than the
    target core you can match latency OR throughput, never both.
      => VALID here: latency questions — does signing block the event loop,
         does a per-message deadline hold, does the cadence fix work. Keep the
         fleet SMALL (<= 4) so throughput is not the binding constraint.
      => INVALID here: capacity questions. A 10-vehicle fleet at 10 Hz will
         collapse into an unbounded queue under this harness and that is
         mostly an artefact. Use target_model.py's analytical budget instead.
  * microarchitecture. CPU quota time-slices a fast out-of-order x86 core; it
    does not turn it into an in-order Cortex-A53. Cache sizes, memory
    latency and branch prediction all differ. Bursty workloads will look
    better here than on real silicon.
  * ISA acceleration. x86 AES-NI vs ARMv8 crypto extensions vs the S32G's
    HSE offload are all different. AES/ECC numbers under this harness are
    the LEAST trustworthy; lattice PQC (FALCON/ML-KEM), which is plain
    integer work with no ISA acceleration on any of these parts, is the MOST
    trustworthy.
  * hardware PQC accelerators. The AURIX TC4Dx's whole value proposition
    cannot be emulated by slowing a CPU down. Do not claim a TC4Dx result
    from this harness.

So: use this to answer "does the SYSTEM still behave correctly when crypto
is N times slower" — which is the question we can actually answer, and the
one the FALCON-1024 blocking issue below turns on. Do not use it to publish
per-operation latency for a chip we have never run on.

Usage:
    python3 benchmark/constrained_sim.py --list
    python3 benchmark/constrained_sim.py --target "NXP S32G3"
    python3 benchmark/constrained_sim.py --target "NXP S32G3" --emit-compose
    python3 benchmark/constrained_sim.py --target "NXP S32G3" --self-test
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Emulation profiles: how much slower than THIS host each target is, and how
# many cores the V2X stack may use. Slowdown is derived from lattice-PQC
# ratios (see target_model.py), because those extrapolate most reliably.
PROFILES = {
    "NXP S32G3": {
        "cores": 8, "desc": "8x Cortex-A53 @1.3 GHz",
        "anchor": "FALCON-1024 sign", "target_ms": 72.98,
    },
    "NXP S32G274A": {
        "cores": 4, "desc": "4x Cortex-A53 @1.0 GHz",
        "anchor": "FALCON-1024 sign", "target_ms": 94.87,   # 72.98 * 1.3/1.0
    },
    "Raspberry Pi 4": {
        "cores": 4, "desc": "4x Cortex-A72 @1.5 GHz",
        "anchor": "FALCON-1024 sign", "target_ms": 29.75,   # published
    },
    "Raspberry Pi 2": {
        "cores": 4, "desc": "4x Cortex-A7 @900 MHz",
        "anchor": "FALCON-1024 sign", "target_ms": 132.82,  # published
    },
}


def host_baseline() -> dict:
    p = ROOT / "benchmark/results/crypto_benchmark.json"
    if not p.exists():
        sys.exit("run: python3 benchmark/benchmark_crypto.py --json "
                 "benchmark/results/crypto_benchmark.json")
    # THE MEAN, DELIBERATELY (H.96) — this is a LOAD/throughput baseline, and
    # total CPU time over N operations is N x the mean. The crypto tables and
    # figures report the MEDIAN, which answers "what does one message cost".
    # Note `measure_anchor_now()` below already uses a median for the opposite
    # reason: it characterises a single operation on this host, not a load.
    return {k: v["mean_ms"] for k, v in json.loads(p.read_text())["timings"].items()}


def measure_anchor_now(n: int = 21) -> float:
    """Measure FALCON-1024 signing on THIS host, right now.

    The stored crypto_benchmark.json was produced on whichever machine ran the
    benchmark — calibrating a CPU quota from another machine's numbers gives a
    quota that emulates the wrong target. Uses a MEDIAN because FALCON signing
    is rejection-sampling based and genuinely varies run to run.
    """
    import os
    import statistics
    # H.97: same environment guard as benchmark_crypto.py. This module also
    # measures FALCON on the HOST, so a host on a different pqcrypto than the
    # images calibrates the quota against a library the containers do not run.
    from benchmark_crypto import _check_crypto_env
    _check_crypto_env()
    from pqcrypto.sign import falcon_1024

    pk, sk = falcon_1024.generate_keypair()
    msg = os.urandom(256)
    for _ in range(3):
        falcon_1024.sign(sk, msg)
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        falcon_1024.sign(sk, msg)
        samples.append((time.perf_counter() - t0) * 1000)
    return statistics.median(samples)


def compute(target: str, base: dict, measured_ms: float | None = None) -> dict:
    prof = PROFILES[target]
    if measured_ms is not None:
        host_ms = measured_ms
    else:
        host_ms = base[prof["anchor"]]
    slowdown = prof["target_ms"] / host_ms
    # A CPU quota of 1/slowdown makes wall-clock per operation match the
    # target. Docker expresses this as fractional CPUs.
    quota = 1.0 / slowdown
    return {
        "target": target, "desc": prof["desc"], "cores": prof["cores"],
        "anchor": prof["anchor"], "host_ms": host_ms,
        "target_ms": prof["target_ms"], "slowdown": slowdown,
        "cpu_quota_per_container": round(quota, 4),
        "total_cpus_for_fleet": round(quota * prof["cores"], 3),
    }


def self_test(c: dict, base: dict):
    """Verify the quota actually produces the intended slowdown, by busy-
    looping a fixed amount of real crypto and timing it. Without this the
    calibration is an untested assumption."""
    print("\n[self-test] running real FALCON-1024 signing to verify calibration")
    from benchmark_crypto import _check_crypto_env   # H.97 — see above
    _check_crypto_env()
    from pqcrypto.sign import falcon_1024
    import os
    pk, sk = falcon_1024.generate_keypair()
    msg = os.urandom(256)
    n = 12
    t0 = time.perf_counter()
    for _ in range(n):
        falcon_1024.sign(sk, msg)
    measured = (time.perf_counter() - t0) / n * 1000
    print(f"  unconstrained here : {measured:8.2f} ms")
    print(f"  target             : {c['target_ms']:8.2f} ms")
    print(f"  required slowdown  : {c['target_ms']/measured:8.2f}x")
    print(f"  => cpu quota       : {1.0/(c['target_ms']/measured):8.4f} CPUs/container")
    print("  NOTE: this measures the HOST. To verify the quota itself, run this")
    print("        same command inside a container started with that --cpus value")
    print("        and confirm the ms figure lands on the target.")


def emit_compose(c: dict, path: Path):
    q = c["cpu_quota_per_container"]
    # MUST use the long `deploy.resources.limits.cpus` form, matching
    # docker-compose.yml. Compose v2 refuses a project that sets both the
    # short `cpus:` and the long form to DIFFERENT values:
    #   "services.vehicle: can't set distinct values on 'cpus' and
    #    'deploy.resources.limits.cpus': invalid compose project"
    # The base file uses the long form, so the override must too.
    body = f"""# Generated by benchmark/constrained_sim.py — DO NOT EDIT BY HAND.
# Emulates: {c['target']} ({c['desc']})
# Calibrated so {c['anchor']} takes ~{c['target_ms']:.1f} ms
# (host: {c['host_ms']:.2f} ms, slowdown {c['slowdown']:.2f}x).
#
# Reproduces CPU TIME only — not microarchitecture, cache, or ISA crypto
# acceleration. See the module docstring in constrained_sim.py before
# quoting anything produced under this override.
#
# CALIBRATION IS HOST-SPECIFIC. host_ms above was measured on the machine that
# generated this file. Regenerate it on the machine that will RUN it:
#     python3 benchmark/constrained_sim.py --target "{c['target']}" --measure --emit-compose
#
# Run with:
#   docker compose -f docker-compose.yml -f {path.name} up --scale vehicle=10
#
# Uses the long deploy.resources.limits form to match docker-compose.yml —
# mixing it with the short `cpus:` form is rejected by compose v2.

services:
  vehicle:
    deploy:
      resources:
        limits:
          cpus: "{q}"
  attacker:
    deploy:
      resources:
        limits:
          cpus: "{q}"
"""
    path.write_text(body)
    print(f"wrote {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=list(PROFILES))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--emit-compose", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--measure", action="store_true",
                    help="calibrate from a live measurement on THIS host "
                         "instead of the stored crypto_benchmark.json "
                         "(required when generating the override on a "
                         "different machine than the benchmark ran on)")
    args = ap.parse_args()

    if args.list or not args.target:
        print("Emulation profiles:")
        for k, v in PROFILES.items():
            print(f"  {k:<18} {v['desc']:<28} {v['cores']} cores")
        print("\nPick one with --target. Note the AURIX TC4Dx is deliberately")
        print("absent: its PQC hardware accelerator cannot be emulated by")
        print("slowing a CPU down, so any 'TC4Dx result' from this harness")
        print("would be fiction.")
        return 0

    measured = None
    if args.measure:
        print("measuring FALCON-1024 signing on this host ...")
        measured = measure_anchor_now()
        print(f"  median {measured:.2f} ms")
    base = {} if args.measure else host_baseline()
    c = compute(args.target, base, measured)

    print("=" * 70)
    print(f"Emulating {c['target']} — {c['desc']}")
    print("=" * 70)
    print(f"  anchor primitive     {c['anchor']}")
    print(f"  on this host         {c['host_ms']:.2f} ms")
    print(f"  on the target        {c['target_ms']:.2f} ms")
    print(f"  required slowdown    {c['slowdown']:.2f}x")
    print(f"  cpu quota/container  {c['cpu_quota_per_container']} CPUs")
    print(f"  cores on target      {c['cores']}")
    # Throughput warning (H.18.5): the quota also divides aggregate work per
    # second, so a large fleet hits an artificial capacity wall.
    sustainable = max(1, int(c["cpu_quota_per_container"] * 1000 / (0.33 * c["slowdown"] * 10)) + 1)
    print("")
    print("  THROUGHPUT CAVEAT: this quota also cuts aggregate work/sec by")
    print(f"  {c['slowdown']:.1f}x, which real hardware does NOT. At 10 Hz this container")
    print(f"  can only verify traffic from roughly {sustainable} peers before its queue")
    print(f"  grows without bound. Use a SMALL fleet (<= 4) for latency tests;")
    print(f"  use target_model.py for capacity. See BUILD_PLAN H.18.5.")

    if c["slowdown"] < 1.0:
        print("\n  WARNING: target is FASTER than this host. A CPU quota cannot")
        print("  speed anything up; this profile is not emulable here.")

    if args.self_test:
        self_test(c, base)

    if args.emit_compose:
        emit_compose(c, ROOT / f"docker-compose.{args.target.replace(' ', '_').lower()}.yml")

    outp = ROOT / "benchmark/results/constrained_sim.json"
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(c, indent=2))
    print(f"\nwrote {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
