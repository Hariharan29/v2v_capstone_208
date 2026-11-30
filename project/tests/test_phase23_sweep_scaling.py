#!/usr/bin/env python3
"""
test_phase23_sweep_scaling.py — BUILD_PLAN H.40
================================================
The penetration sweep (0.25/0.50/0.75 x fleets of 4/10/20) is the Paper 1
comparison, and it could not run. Three blockers, all verified against the real
files before this test existed:

  1. `container_name: v2v_attacker` — Compose refuses --scale above 1
  2. `VEHICLE_ID: attacker_01` pinned — all N replicas announce ONE identity
  3. analyse_sweep attributed campaigns to a single global "campaign in flight"

(3) is the subtle one. With 15 attackers each cycling independent campaigns,
a single `cur` scores every verdict against whichever attacker started most
recently — so at 20v/0.75 roughly 14 of every 15 verdicts would be graded
against the wrong ground truth, and naming accuracy would collapse for reasons
having nothing to do with the IDS. Exactly the H.33 bug, one level up.

This file pins:
  [1] multi-attacker attribution: each verdict scored against ITS OWN sender
  [2] single-attacker logs are unchanged — every captured run must still parse
  [3] the attacker derives its id from Redis, like benign vehicles do
  [4] the sweep sets KRUM_F per cell and records when Krum cannot be robust

Run: python3 tests/test_phase23_sweep_scaling.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _verdict(sender, cls, fam=None, fam_conf=0.9):
    line = (f"[IDS] sender={sender} class='{cls}' stage1_prob=0.9990 "
            f"stage2_conf=0.9000")
    if fam:
        line += f" family='{fam}' family_conf={fam_conf:.4f}"
    return line


def main():
    from analyse_sweep import analyse

    print("=" * 70)
    print("Phase 23 — penetration-sweep scaling (H.40)")
    print("=" * 70)

    # ── [1] Multi-attacker attribution ──────────────────────────────────────
    print("\n[1] Concurrent attackers are attributed independently")
    # Two attackers, OVERLAPPING campaigns, different classes. Under the old
    # single-`cur` logic attacker_01's verdicts would be scored against
    # attacker_02's class, because 02 started last.
    log = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[vehicle_02] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'dosAttack' replay for 10 messages",
        "[attacker_02] [Campaign] Starting REAL 'reversedHeading' replay for 10 messages",
        # interleaved, which is what concurrency actually looks like
        _verdict("attacker_01", "dosAttack"),
        _verdict("attacker_02", "reversedHeading"),
        _verdict("attacker_01", "dosAttack"),
        _verdict("attacker_02", "reversedHeading"),
        _verdict("attacker_02", "constantSpeedOffset"),   # wrong subtype
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
        "[attacker_02] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    r = analyse(log, receivers=2)
    check("both attackers are discovered", r["n_attackers"] == 2,
          f"{r['attackers']}")
    pcd = r["per_class_detection"]
    check("dosAttack scored ONLY against attacker_01's traffic",
          pcd["dosAttack"]["detected"] == 2
          and pcd["dosAttack"]["naming_accuracy"] == 1.0,
          f"{pcd.get('dosAttack')}")
    check("reversedHeading scored ONLY against attacker_02's traffic",
          pcd["reversedHeading"]["detected"] == 3
          and abs(pcd["reversedHeading"]["naming_accuracy"] - 2 / 3) < 1e-9,
          f"{pcd.get('reversedHeading')}")
    check("a mis-named verdict counts against the RIGHT attacker's class "
          "(attacker_02 named one dosAttack-family class wrongly)",
          pcd["reversedHeading"]["named_correct"] == 2)
    pa = r["per_attacker"]
    check("per-attacker breakdown is reported", set(pa) == {"attacker_01",
                                                            "attacker_02"})
    check("attacker_01 credited with its own 2 detections",
          pa["attacker_01"]["detected"] == 2
          and pa["attacker_01"]["classes"] == ["dosAttack"])
    check("attacker_02 credited with its own 3 detections",
          pa["attacker_02"]["detected"] == 3
          and pa["attacker_02"]["classes"] == ["reversedHeading"])

    # The regression this replaces: pooled naming would have been 4/5 = 80%,
    # with dosAttack verdicts graded against reversedHeading.
    print("\n[1b] The specific failure mode that motivated this")
    stale = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'dosAttack' replay for 5 messages",
        "[attacker_02] [Campaign] Starting REAL 'suddenStop' replay for 5 messages",
        _verdict("attacker_01", "dosAttack"),          # correct for 01
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
        "[attacker_02] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    r2 = analyse(stale, receivers=1)
    check("attacker_01's correct verdict is NOT graded against attacker_02's "
          "class (the old single-'cur' bug)",
          r2["per_class_detection"]["dosAttack"]["naming_accuracy"] == 1.0,
          f"{r2['per_class_detection'].get('dosAttack')}")
    check("attacker_02's campaign still recorded, with zero detections",
          r2["per_class_detection"]["suddenStop"]["detected"] == 0)

    # ── [2] Single-attacker logs unchanged ──────────────────────────────────
    print("\n[2] Every historical log still parses identically")
    single = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[vehicle_02] Initialising benign vehicle",
        "[attacker_01] [Campaign] Starting REAL 'feignedBraking' replay for 10 messages",
        _verdict("attacker_01", "feignedBraking", "SpeedFalsification", 0.94),
        _verdict("attacker_01", "constantSpeedOffset", "SpeedFalsification", 0.88),
        "[attacker_01] [Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    r3 = analyse(single, receivers=2)
    e = r3["per_class_detection"]["feignedBraking"]
    check("single attacker: 1 attacker discovered", r3["n_attackers"] == 1)
    check("single attacker: detection and naming as before",
          e["detected"] == 2 and e["naming_accuracy"] == 0.5)
    check("single attacker: family still parsed (H.38 path intact)",
          e["family_accuracy"] == 1.0)
    check("per-attacker view is suppressed for one attacker (nothing to add)",
          len(r3["per_attacker"]) == 1)

    # A log whose campaign lines carry NO attacker id must not silently drop
    # every campaign — it attributes to the sole synthetic attacker instead.
    noid = "\n".join([
        "[vehicle_01] Initialising benign vehicle",
        "[Campaign] Starting REAL 'dosAttack' replay for 4 messages",
        _verdict("attacker_01", "dosAttack"),
        "[Campaign] Campaign 1 ended — idle for 20.0s",
    ])
    r4 = analyse(noid, receivers=1)
    check("id-less campaign lines still produce a campaign, not silence",
          r4["campaigns_total"] == 1
          and r4["per_class_detection"]["dosAttack"]["detected"] == 1,
          f"{r4['campaigns_total']} campaigns")

    # ── [3] The attacker derives its id like a vehicle ──────────────────────
    print("\n[3] Attacker identity is runtime-derived, so --scale works")
    ep = (ROOT / "attacker" / "entrypoint.sh").read_text(encoding="utf-8")
    veh_ep = (ROOT / "vehicle" / "entrypoint.sh").read_text(encoding="utf-8")
    check("attacker/entrypoint.sh INCRs a Redis counter when VEHICLE_ID is unset",
          "INCR attacker_counter" in ep and 'if [ -z "$VEHICLE_ID" ]' in ep)
    # Check the INCR COMMAND, not raw substrings — the entrypoint's comment
    # legitimately names vehicle_counter to explain why it is not used.
    def _incr_key(src):
        m = re.search(r"INCR\s+(\w+)", src)
        return m.group(1) if m else None
    check("...using a SEPARATE key from the vehicles, so the two id spaces "
          "cannot collide",
          _incr_key(ep) == "attacker_counter"
          and _incr_key(veh_ep) == "vehicle_counter",
          f"(attacker INCRs {_incr_key(ep)}, vehicle INCRs {_incr_key(veh_ep)})")
    check("an explicitly-set VEHICLE_ID still wins (single-attacker runs "
          "are unaffected)", 'if [ -z "$VEHICLE_ID" ]' in ep)

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    body = "\n".join(l for l in compose.splitlines()
                     if not l.strip().startswith("#"))
    check("docker-compose.yml: attacker has NO container_name (blocks --scale)",
          "v2v_attacker" not in body, "(container_name still set)")
    check("docker-compose.yml: attacker has NO pinned VEHICLE_ID",
          not re.search(r"^\s+VEHICLE_ID:", body, re.M),
          "(a pinned id makes every replica the same vehicle)")
    # H.43: the IMAGE must not set it either. An env var baked into the image
    # is still SET, so entrypoint.sh's `[ -z "$VEHICLE_ID" ]` is false and the
    # Redis counter never runs — which is exactly what happened in run1_v10
    # ("Requesting attacker ID from Redis" appeared ZERO times) even though
    # compose had been cleaned. Same trap as H.20/H.23's baked MIN_FIT_CLIENTS.
    dockerfile = (ROOT / "attacker" / "Dockerfile").read_text(encoding="utf-8")
    df_body = "\n".join(l for l in dockerfile.splitlines()
                        if not l.strip().startswith("#"))
    check("attacker/Dockerfile does NOT bake ENV VEHICLE_ID — removing it from "
          "compose alone is not enough",
          not re.search(r"^\s*ENV\s+VEHICLE_ID", df_body, re.M),
          "(baked default makes the Redis counter unreachable)")
    check("docker-compose.yml: fl_server KEEPS its container_name (singleton)",
          "v2v_fl_server" in body)

    # H.51: settings the sweep EXPORTS must be passthroughs in compose, or the
    # export is silently ignored. This trap has now been hit three times —
    # baked VEHICLE_ID (H.43), missing REPLAY_SCENARIO (H.49), hardcoded
    # ATTACK_MODE (H.51) — so it gets a test rather than another comment.
    for var in ("ATTACK_MODE", "REPLAY_SCENARIO"):
        m = re.search(rf"^\s+{var}:\s+\"(.*)\"", body, re.M)
        val = m.group(1) if m else None
        check(f"docker-compose.yml: {var} is a ${{...}} passthrough, not a "
              f"hardcoded literal that would override the caller",
              val is not None and val.startswith("${") and var in val,
              f"({var} = {val!r})")

    sweep_src = (ROOT / "benchmark" / "run_penetration_sweep.sh").read_text(
        encoding="utf-8")
    m = re.search(r'^ATTACK_MODE="\$\{ATTACK_MODE:-([^}]+)\}"', sweep_src, re.M)
    modes = m.group(1).split(",") if m else []
    check("run_penetration_sweep.sh pins a MULTI-class ATTACK_MODE — a single "
          "class collapses Krum validity to 1-3% (H.51.3), and the sweep must "
          "support an FL claim",
          len(modes) >= 3, f"({len(modes)} class(es): {modes})")

    # ── [4] The sweep sets KRUM_F per cell ──────────────────────────────────
    print("\n[4] The sweep configures Krum for the cell it is running")
    sweep = (ROOT / "benchmark" / "run_penetration_sweep.sh").read_text(
        encoding="utf-8")
    check("KRUM_F is set from the ACTUAL attacker count, not left at 1",
          'krum_f="$attackers"' in sweep and 'KRUM_F="$krum_f"' in sweep)
    check("MIN_*_CLIENTS counts every client, attackers included",
          'MIN_FIT_CLIENTS="$n_clients"' in sweep)
    check("krum_feasible (n > f+2) is computed and written to the meta file",
          "krum_feasible" in sweep and '"krum_feasible": $krum_feasible' in sweep)

    # The arithmetic itself: 3 of the 9 cells cannot support Krum at the true
    # attacker count. That is a property of Krum, and the sweep must say so
    # rather than emit a row that looks comparable.
    infeasible = []
    for fleet in (4, 10, 20):
        for pen in (0.25, 0.50, 0.75):
            a = max(1, round(fleet * pen))
            if fleet - a < 1:
                continue
            if not fleet > a + 2:
                infeasible.append(f"{fleet}v_{pen}p")
    check("exactly 4v/0.50, 4v/0.75 and 10v/0.75 are Krum-infeasible",
          infeasible == ["4v_0.5p", "4v_0.75p", "10v_0.75p"], f"{infeasible}")

    # ── [5] H.61 — `docker compose logs` groups by CONTAINER, not by time ────
    print("\n[5] The analyser re-orders container-grouped logs by timestamp")
    import analyse_sweep as _A

    # The exact shape measured on a real sweep cell: the attacker's entire
    # stream (campaign start AND end) precedes the first vehicle verdict, so
    # analyse()'s single ordered pass closed every campaign before any verdict
    # arrived. The per-class table then read 0.0% detection on a run whose
    # verdict tier counted 972 true positives.
    grouped = "\n".join([
        "attacker-1  | 10:00:01 [attacker_01] [Campaign] Starting REAL 'dosAttack' replay for 10 messages",
        "attacker-1  | 10:00:20 [attacker_01] [Campaign] Campaign 1 ended",
        "vehicle-1   | 10:00:00 [vehicle_01] Initialising benign vehicle",
        "vehicle-1   | 10:00:05 [IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99 family='DoS_Sybil' family_conf=1.0",
        "vehicle-1   | 10:00:06 [IDS] sender=attacker_01 class='dosAttack' stage1_prob=0.99 family='DoS_Sybil' family_conf=1.0",
    ])
    r = _A.analyse(grouped)
    pc = (r.get("per_class_detection") or {}).get("dosAttack") or {}
    check("verdicts inside a completed campaign are attributed to it",
          pc.get("detected") == 2,
          f"detected={pc.get('detected')} — 0 means the ordered pass ran on "
          f"container-grouped input and closed the campaign first")
    check("the completed campaign is counted",
          r.get("campaigns_complete") == 1, f"{r.get('campaigns_complete')}")

    same_sec = "\n".join([f"c | 10:00:01 line{i}" for i in range(6)])
    check("lines sharing a timestamp keep their original order (stable sort)",
          _A.chronological(same_sec) == same_sec)

    no_ts = "\n".join(["alpha", "beta", "gamma"])
    check("text without timestamps is returned unchanged (no silent reshuffle)",
          _A.chronological(no_ts) == no_ts)

    cont = "\n".join(["c | 10:00:09 second", "    continuation-of-second",
                      "c | 10:00:01 first"])
    out = _A.chronological(cont).splitlines()
    check("untimestamped continuation lines stay with the line above them",
          out[0].endswith("first") and out[1].endswith("second")
          and out[2].strip() == "continuation-of-second", f"{out}")

    # ── [6] H.63 — the three CPU allocation modes ───────────────────────────
    print("\n[6] The sweep can run each cell under three CPU allocations")
    sweep = (ROOT / "benchmark" / "run_penetration_sweep.sh").read_text(encoding="utf-8")

    check("CPU_MODES exists and defaults to the comparable baseline",
          'CPU_MODES="${CPU_MODES:-constrained}"' in sweep,
          "defaulting to anything else would silently break comparability "
          "with every run captured so far")
    check("an unknown CPU mode is rejected before any container starts",
          "unknown CPU_MODES entry" in sweep)
    check("the host core count is DETECTED, not assumed",
          "$(nproc" in sweep)

    # constrained must use the BASE file alone: that file's own baseline is
    # cpus 1.0, and compose cannot unset a key from an override.
    check("constrained uses docker-compose.yml alone",
          'constrained)   COMPOSE_F="-f docker-compose.yml" ;;' in sweep)
    check("the other modes add the unconstrained override",
          "-f docker-compose.unconstrained.yml" in sweep)

    # Every compose invocation must carry the mode's file set, or teardown and
    # log capture would run against a different project definition than `up`.
    check("every docker compose invocation uses the mode's file set",
          sweep.count("docker compose $COMPOSE_F") == 4,
          f"found {sweep.count('docker compose $COMPOSE_F')}, expected 4 "
          f"(down, up, logs, down)")

    check("the CPU mode is part of the output tag, so modes cannot overwrite "
          "each other's results",
          'tag="${scenario}_${fleet}v_${pen}p_${cpu_mode}"' in sweep)
    for k in ("cpu_mode", "vehicle_cpus", "host_cores"):
        check(f"the meta file records {k}", f'"{k}":' in sweep)

    # fairshare depends on FLEET SIZE, so it must be computed per cell.
    check("fairshare is computed per cell, not once at the top",
          "HOST_CORES/$fleet" in sweep,
          "a single top-level value would be wrong for every fleet size but one")

    # And the analyser must surface it — a rate at 1 core and a rate at 24 are
    # not comparable, and nothing else in the report would say so.
    an = (ROOT / "benchmark" / "analyse_sweep.py").read_text(encoding="utf-8")
    check("the analyser reports the CPU mode alongside the numbers",
          'm.get("cpu_mode")' in an)
    check("...and flags that constrained runs leave ATTACKERS UNCAPPED",
          "ATTACKERS UNCAPPED" in an,
          "the base compose sets no attacker cpu limit; a reader comparing "
          "cells needs to know that")
    print("\n" + "=" * 70)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 70)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
