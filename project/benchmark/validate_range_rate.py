#!/usr/bin/env python3
"""
validate_range_rate.py — does a frame-invariant relative feature actually
separate position falsification from benign traffic?
=============================================================================
THIS IS A GATE, NOT A DELIVERABLE. Run it BEFORE committing to any retrain.
It costs minutes. The retrain it gates costs a Kaggle run plus a full artifact
regeneration plus threshold recalibration.

THE QUESTION
------------
The IDS currently uses `relative_distance = hypot(sender_pos - receiver_pos)`.
At runtime the receiver is never the vehicle a message was recorded against,
and containers replay from FOUR DIFFERENT SUMO maps with independent
coordinate origins, so that subtraction is not merely an unusual value — it is
dimensionally meaningless. In training it is bounded by simulated radio range
(~300 m); at runtime it can be kilometres.

`range_rate_error` is proposed as the replacement. It DEAD-RECKONS both
vehicles one step forward from their previous claimed state and compares the
resulting range to the one actually observed:

    p_s' = p_s(t-1) + v_s(t-1) * dt        v = speed * unit(heading)
    p_r' = p_r(t-1) + v_r(t-1) * dt

    predicted_delta = ||p_s' - p_r'|| - ||p_s(t-1) - p_r(t-1)||
    observed_delta  = range(t) - range(t-1)
    error           = (observed_delta - predicted_delta) / dt     [m/s]

This is EXACT under constant velocity. An earlier version projected the
relative velocity onto the current line of sight and differenced the range —
a first-order approximation that is fine at 10 Hz and wrong at this dataset's
1 Hz cadence, where the bearing rotates substantially between samples.

WHY IT IS FRAME-OFFSET INVARIANT
--------------------------------
Add any constant offset C to one vehicle's coordinates: it appears in both
||p_s' - p_r'|| and ||p_s - p_r|| identically, so it cancels in the
difference. An honest sender stays at ~0 no matter how wrong the pairing is —
which is what makes the feature usable with a harness that pairs vehicles
from four different SUMO maps.

HEADING CONVENTION
------------------
SUMO/VeReMi report heading as degrees CLOCKWISE FROM NORTH, not the maths
convention. Assuming the wrong one puts the prediction error at roughly the
vehicles' own speed. detect_heading_convention() MEASURES it by comparing the
claimed heading against the direction the sender actually moved, and reports
the residual for both — override with --heading if the detection looks wrong.

A sender that falsifies position reports a position that does not evolve
according to its own claimed velocity, so observed and predicted diverge and
the error spikes — regardless of frame offset, map, or city.

That is a DERIVATION. This script is the measurement. If the distributions do
not separate, the derivation is missing something and the retrain should not
proceed on this basis.

WHAT "PASS" LOOKS LIKE
----------------------
  - benign |error| concentrated near 0 (median well under ~1 m/s)
  - positionMirroring / constantPositionOffset / randomPositionOffset shifted
    clearly right of benign
  - AUC per class comfortably above 0.5; >0.8 is a strong result

A class NOT separating is not automatically a failure — a pure speed
falsification with an honest position should look benign to this feature.
Read the per-class table, not just the headline.

USAGE
-----
    python3 benchmark/validate_range_rate.py --scenario highway_2
    python3 benchmark/validate_range_rate.py --scenario all --max-rows 400000
    python3 benchmark/validate_range_rate.py --scenario highway_2 \
        --json benchmark/results/range_rate_validation.json

Requires the flattened dataset at dataset/flat/<scenario>/<split>/*.parquet.
Run it on the machine that HAS the dataset — it is not present on every host.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Position-falsifying classes: these SHOULD separate if the derivation holds.
# Listed explicitly rather than inferred, so a taxonomy change cannot silently
# turn this validation into a tautology.
POSITION_CLASSES = {
    "positionMirroring",
    "constantPositionOffset",
    "randomPositionOffset",
    "dataReplay",          # replayed old positions -> stale geometry
    "timeDelayAttack",     # delayed positions -> stale geometry
}


class DatasetMissing(Exception):
    """Raised when the flattened parquet tree is not on this machine."""


def _find_files(scenario: str, split: str) -> list[Path]:
    base = ROOT / "dataset" / "flat"
    if not base.exists():
        raise DatasetMissing(f"{base} does not exist")
    scenarios = ([d.name for d in sorted(base.iterdir()) if d.is_dir()]
                 if scenario == "all" else [scenario])
    files: list[Path] = []
    for sc in scenarios:
        d = base / sc / split
        if d.exists():
            files.extend(sorted(d.glob("*.parquet")))
    if not files:
        raise DatasetMissing(
            f"no parquet under dataset/flat/{scenario}/{split}/")
    return files


def _vel(spd, hed_deg, convention: str):
    """Claimed heading -> velocity vector, under an explicit convention.

    SUMO/VeReMi report heading as degrees CLOCKWISE FROM NORTH, not the maths
    convention (counter-clockwise from +x). Getting this wrong rotates and
    mirrors every predicted velocity, which puts the prediction error at
    roughly the vehicles' own speed — and the first dataset run showed a benign
    median of 19.9 m/s against typical speeds of 12-20 m/s. Detected from the
    data by detect_heading_convention() rather than assumed.
    """
    h = np.radians(hed_deg)
    if convention == "compass":          # 0 deg = +y (north), increasing clockwise
        return spd * np.sin(h), spd * np.cos(h)
    return spd * np.cos(h), spd * np.sin(h)      # "math": 0 deg = +x, CCW


def detect_heading_convention(df, key, tcol, quiet: bool = False) -> str:
    """Which convention matches the direction the sender ACTUALLY moved?

    A direct measurement, not a fit: take consecutive claimed positions of the
    same sender, compute the bearing of that displacement, and compare it to
    the claimed heading. Benign senders move the way they say they do, so the
    convention with the smaller angular residual is the dataset's.

    Uses ALL rows, not just benign, because the label column may be absent
    here; attacks are a small minority and cannot flip a median.
    """
    import pandas as pd
    d = df.sort_values(key + [tcol])
    dxp = d.groupby(key, sort=False)["sender_pos_x"].diff()
    dyp = d.groupby(key, sort=False)["sender_pos_y"].diff()
    moved = np.hypot(dxp, dyp) > 1.0          # ignore near-stationary samples
    if moved.sum() < 100:
        if not quiet:
            print("  heading convention: too few moving samples — assuming compass")
        return "compass"
    hed = d["sender_hed"][moved]
    math_b = np.degrees(np.arctan2(dyp[moved], dxp[moved]))
    comp_b = np.degrees(np.arctan2(dxp[moved], dyp[moved]))

    def resid(b):
        return float(np.abs((b - hed + 180) % 360 - 180).median())

    rm, rc = resid(math_b), resid(comp_b)
    conv = "compass" if rc <= rm else "math"
    if not quiet:
        print(f"  heading convention: median |claimed - actual| = "
              f"{rm:.1f} deg (math) vs {rc:.1f} deg (compass) -> using {conv}")
    return conv


def compute_range_rate_error(df, max_dt_s: float | None = None,
                             quiet: bool = False,
                             convention: str | None = None,
                             use_accel: bool = True):
    """Per (sender, receiver) track, the observed-minus-predicted range rate.

    Returns a DataFrame with the added columns and the rows that could be
    computed (the first message of each track has no predecessor).
    """
    import pandas as pd

    need = ["sender_pos_x", "sender_pos_y", "receiver_pos_x", "receiver_pos_y",
            "sender_spd", "sender_hed", "receiver_spd", "receiver_hed"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise SystemExit(
            f"FATAL: dataset is missing {missing}. This script reads the RAW "
            f"recorded columns, not the engineered feature set — check the "
            f"flattening step in veremi_nextgen/flatten_and_label.py.")

    # ── Track key ────────────────────────────────────────────────────────────
    # A track is ONE sender as observed by ONE receiver. Differencing across
    # receivers would subtract unrelated geometries and produce garbage.
    #
    # The receiver's identity is `receiver_vehicle_id` (flatten_and_label.py
    # STRING_COLS), not `receiver_id`.
    #
    # scenario/subset are part of the key because common/replay_source.py
    # documents that **sender_id strings are REUSED across subsets** — pooling
    # by sender_id alone "would splice unrelated" tracks. That splice would
    # manufacture huge false range jumps and fake a positive result, so this is
    # a correctness requirement, not tidiness.
    key = [c for c in ("scenario", "subset", "receiver_vehicle_id", "sender_id")
           if c in df.columns]
    if "receiver_vehicle_id" not in key or "sender_id" not in key:
        raise SystemExit(
            f"FATAL: need receiver_vehicle_id and sender_id to form a track; "
            f"found {list(df.columns)[:12]}...  Run with --schema to inspect.")
    if not quiet:
        print(f"  track key: {key}")

    # ── Time column and unit ─────────────────────────────────────────────────
    # rcvTime_ns is the RECEIVER's observation clock, which is what a real IDS
    # actually has. sendTime is the sender's CLAIM and is itself falsified by
    # timeDelayAttack, so it must not define the timeline.
    tcol = next((c for c in ("rcvTime_ns", "sendTime_ns") if c in df.columns),
                None)
    if tcol is None:
        raise SystemExit(
            "FATAL: no time column (rcvTime_ns / sendTime_ns). "
            "Run with --schema to inspect.")

    df = df.sort_values(key + [tcol]).copy()

    # The column is named _ns but VeReMi's rcvTime is seconds in some dumps.
    # Infer from the median inter-message gap rather than trusting the name: a
    # BSM cadence is 0.1-1 s, so a median dt near 1e8 means nanoseconds. Getting
    # this wrong scales every rate by 1e9 and silently destroys the comparison.
    _dt_raw = df.groupby(key, sort=False)[tcol].diff()
    med = float(_dt_raw[_dt_raw > 0].median()) if (_dt_raw > 0).any() else float("nan")
    if med > 1e6:
        scale, unit = 1e9, "nanoseconds"
    elif med > 1e3:
        scale, unit = 1e6, "microseconds"
    elif med > 10:
        scale, unit = 1e3, "milliseconds"
    else:
        scale, unit = 1.0, "seconds"
    if not quiet:
        print(f"  time column: {tcol}  (median raw dt {med:,.4g} -> treating "
              f"as {unit})")

    dx = df["sender_pos_x"] - df["receiver_pos_x"]
    dy = df["sender_pos_y"] - df["receiver_pos_y"]
    rng = np.hypot(dx, dy)

    if convention is None:
        convention = detect_heading_convention(df, key, tcol, quiet=quiet)
    vsx, vsy = _vel(df["sender_spd"], df["sender_hed"], convention)
    vrx, vry = _vel(df["receiver_spd"], df["receiver_hed"], convention)

    # Acceleration along the claimed heading. `acl` is a scalar in this dataset,
    # so the direction has to come from the heading — which is exactly what an
    # attacker also controls, so this adds no detection power of its own. It is
    # here only to shrink the HONEST residual: constant-velocity dead reckoning
    # leaves ~0.5*a*dt, measured at a benign median of 0.953 m/s, and a tighter
    # reference sharpens every AUC computed against it.
    if use_accel and "sender_acl" in df.columns and "receiver_acl" in df.columns:
        asx, asy = _vel(df["sender_acl"], df["sender_hed"], convention)
        arx, ary = _vel(df["receiver_acl"], df["receiver_hed"], convention)
    else:
        asx = asy = arx = ary = pd.Series(0.0, index=df.index)

    for c, v in (("_dx", dx), ("_dy", dy), ("_rng", rng),
                 ("_vsx", vsx), ("_vsy", vsy), ("_vrx", vrx), ("_vry", vry),
                 ("_asx", asx), ("_asy", asy), ("_arx", arx), ("_ary", ary),
                 ("_sx", df["sender_pos_x"]), ("_sy", df["sender_pos_y"]),
                 ("_rx", df["receiver_pos_x"]), ("_ry", df["receiver_pos_y"])):
        df[c] = v

    dt = df.groupby(key, sort=False)[tcol].diff() / scale

    # max_dt defaults to 1.5x the observed cadence rather than a fixed 1.0 s.
    # At a 1.0 s cadence a hard 1.0 s threshold sits exactly on the median and
    # discarded 54% of rows to jitter alone.
    if max_dt_s is None:
        max_dt_s = 1.5 * (med / scale)
        if not quiet:
            print(f"  max dt: {max_dt_s:.2f}s (1.5x the observed "
                  f"{med/scale:.2f}s cadence)")

    # ── DEAD-RECKONING, not a derivative (H.30.2) ────────────────────────────
    # The first version projected the relative velocity onto the CURRENT
    # line-of-sight and compared it to d(range)/dt. That is a first-order
    # approximation, and it collapses at this dataset's cadence: dt is 1 s, over
    # which the LOS bearing rotates substantially, so the average range rate and
    # the instantaneous projection differ by tens of m/s FOR HONEST VEHICLES.
    # Measured benign median was 19.9 m/s — the reference distribution was noise
    # and every AUC computed against it was meaningless.
    #
    # Instead, propagate BOTH vehicles from the PREVIOUS sample using the
    # velocities they claimed there, and compare the resulting range to the one
    # actually observed:
    #
    #     p_s' = p_s(t-1) + v_s(t-1)*dt
    #     p_r' = p_r(t-1) + v_r(t-1)*dt
    #     predicted_delta = ||p_s' - p_r'|| - ||p_s(t-1) - p_r(t-1)||
    #     observed_delta  = range(t) - range(t-1)
    #
    # This is EXACT under constant velocity — no linearisation, no dependence on
    # how far the bearing turns. The residual for an honest vehicle is only the
    # acceleration term, ~0.5*a*dt (about 0.15 m/s at a = 0.3 m/s^2, dt = 1 s).
    #
    # Frame-offset invariance is unchanged: adding a constant to either
    # vehicle's coordinates shifts p_s' - p_r' and p_s - p_r identically.
    prev = df.groupby(key, sort=False)[
        ["_dx", "_dy", "_rng", "_vsx", "_vsy", "_vrx", "_vry",
         "_asx", "_asy", "_arx", "_ary", "_sx", "_sy", "_rx", "_ry"]].shift(1)

    half = 0.5 * dt * dt
    dvx = prev["_vsx"] - prev["_vrx"]
    dvy = prev["_vsy"] - prev["_vry"]
    dax = prev["_asx"] - prev["_arx"]
    day = prev["_asy"] - prev["_ary"]
    pred_rng_next = np.hypot(prev["_dx"] + dvx * dt + dax * half,
                             prev["_dy"] + dvy * dt + day * half)
    predicted_delta = pred_rng_next - prev["_rng"]
    observed_delta = df["_rng"] - prev["_rng"]

    df["range_m"] = rng
    df["range_rate_obs"] = observed_delta / dt
    df["range_rate_pred"] = predicted_delta / dt
    # Kept as a RATE (m/s) so the units are readable and dt-independent.
    df["range_rate_error"] = (observed_delta - predicted_delta) / dt

    # ── BASELINE: the sender-only feature we ALREADY have ────────────────────
    # `pos_consistency_error` is Stage 1's top feature at 22.9% of total gain,
    # and it is the same dead-reckoning idea without the receiver:
    #
    #     expected = p_s(t-1) + v_s(t-1)*dt + 0.5*a_s(t-1)*dt^2
    #     error    = ||p_s(t) - expected||
    #
    # range_rate_error PROJECTS that same inconsistency onto the line of sight,
    # which DISCARDS the perpendicular component — so it may be strictly weaker
    # than a feature already in the model. If so, the whole relative tier of V3
    # buys nothing and V1 (just dropping the broken features) is the answer.
    # Reported side by side so the comparison is made, not assumed.
    #
    # Expressed as m/s (divided by dt) purely so both columns share units; AUC
    # is rank-based and unaffected by the scaling.
    exp_sx = prev["_sx"] + prev["_vsx"] * dt + prev["_asx"] * half
    exp_sy = prev["_sy"] + prev["_vsy"] * dt + prev["_asy"] * half
    df["pos_consistency_error"] = np.hypot(df["_sx"] - exp_sx,
                                           df["_sy"] - exp_sy) / dt

    # ── CONFOUND: the RECEIVER's own self-inconsistency (H.31) ───────────────
    # Same dead-reckoning check applied to the receiver's own reported state.
    # It must be ~0: a vehicle knows where it is. Where it is NOT ~0, the
    # dataset's receiver position is stale relative to its reported velocity —
    # which happens when messages arrive faster than the receiver's position
    # is sampled (flooding, replay), and dividing by a small dt amplifies it.
    #
    # This matters because range_rate_error mixes sender and receiver state, so
    # receiver staleness lands in the SENDER's score. Measured: receiver
    # self-inconsistency is ~1.05 m/s for Benign and most classes but 12-23 m/s
    # for dosAttack / dataReplay / suddenStop — exactly the classes where
    # range_rate_error appeared to beat the sender-only baseline. Reported so
    # the apparent win cannot be read as sender misbehaviour.
    exp_rx = prev["_rx"] + prev["_vrx"] * dt + prev["_arx"] * half
    exp_ry = prev["_ry"] + prev["_vry"] * dt + prev["_ary"] * half
    df["receiver_self_error"] = np.hypot(df["_rx"] - exp_rx,
                                         df["_ry"] - exp_ry) / dt
    df["dt_s"] = dt
    df.drop(columns=["_dx", "_dy", "_rng", "_vsx", "_vsy", "_vrx", "_vry",
                     "_asx", "_asy", "_arx", "_ary", "_sx", "_sy", "_rx", "_ry"],
            inplace=True)

    # Drop track heads, degenerate dt, and LONG GAPS. A dt of 0 divides by
    # zero. A large dt is worse than useless: the finite difference becomes an
    # AVERAGE range rate over the gap while `predicted` stays instantaneous, so
    # an honest sender diverges too and the comparison manufactures a false
    # positive. BSM cadence is 0.1-1 s, so anything past max_dt_s is a hole in
    # the track, not a sample.
    ok = (df["range_rate_error"].notna() & df["dt_s"].gt(0)
          & df["dt_s"].le(max_dt_s) & np.isfinite(df["range_rate_error"])
          # BOTH features must be computable on a row, or the two AUC columns
          # would be measured on different populations and not comparable.
          & df["pos_consistency_error"].notna()
          & np.isfinite(df["pos_consistency_error"]))
    dropped_gap = int((df["dt_s"] > max_dt_s).sum())
    if dropped_gap and not quiet:
        print(f"  dropped {dropped_gap:,} rows with dt > {max_dt_s}s "
              f"(gaps in the track, not samples)")
    return df.loc[ok]


def _auc(pos: np.ndarray, neg: np.ndarray) -> float:
    """AUC via the rank-sum identity. No sklearn dependency."""
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    allv = np.concatenate([pos, neg])
    order = allv.argsort()
    ranks = np.empty(len(allv), dtype=np.float64)
    ranks[order] = np.arange(1, len(allv) + 1)
    # Average ranks over ties, or heavily-tied features score misleadingly.
    _, inv, cnt = np.unique(allv, return_inverse=True, return_counts=True)
    sums = np.zeros(len(cnt)); np.add.at(sums, inv, ranks)
    ranks = (sums / cnt)[inv]
    rp = ranks[:len(pos)].sum()
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def self_test() -> int:
    """Prove the maths on synthetic tracks, with and without a frame offset.

    This runs WITHOUT the dataset, so the script can be validated on any
    machine. It checks the two properties the whole V3 proposal rests on:

      1. an honest sender gives range_rate_error ~ 0
      2. adding a large constant offset to one vehicle's frame does not
         change that, nor the separation from a falsifying sender

    Property 2 is the one that matters for this project: the replay harness
    pairs vehicles from FOUR different SUMO maps, so every relative geometry
    carries an arbitrary constant offset. A feature that survives it is usable
    with the files exactly as they are.
    """
    import pandas as pd

    def track(n, honest, offset=0.0, dt=1.0, crossing=True):
        """One (sender, receiver) track.

        `crossing` sends the two vehicles PERPENDICULAR to each other, so the
        line-of-sight bearing sweeps ~90 degrees during the track. The original
        fixture had both driving east in parallel — the bearing never rotated,
        which is precisely the case where a first-order range-rate projection
        looks perfect. On the real 1 Hz data that blind spot put the benign
        median at 19.9 m/s. A fixture that cannot fail is not a test.
        """
        t = np.arange(n) * dt
        rx, ry = -300 + 15 * t, np.zeros(n)                 # receiver, 15 m/s east
        if crossing:
            sx = 200 * np.ones(n) + offset                  # sender, 20 m/s NORTH
            sy = -400 + 20 * t + offset
            hed = np.full(n, 90.0)
        else:
            sx = 200 + 20 * t + offset                      # sender, 20 m/s east
            sy = 50 * np.ones(n) + offset
            hed = np.zeros(n)
        if not honest:
            sx = np.full(n, sx[0])                          # FROZEN position claim
            sy = np.full(n, sy[0])
        # REAL column names from veremi_nextgen/flatten_and_label.py, so the
        # self-test exercises the same code path the dataset run does.
        return pd.DataFrame({
            "scenario": "synthetic", "subset": "selftest",
            "sender_id": "s", "receiver_vehicle_id": "r",
            "rcvTime_ns": t,
            "sender_pos_x": sx, "sender_pos_y": sy,
            "receiver_pos_x": rx, "receiver_pos_y": ry,
            "sender_spd": 20.0, "sender_hed": hed,
            "receiver_spd": 15.0, "receiver_hed": 0.0})

    print("=" * 78)
    print("SELF-TEST — synthetic tracks, no dataset required")
    print("=" * 78)
    print(f"\n{'condition':<36}{'honest med':>12}{'falsified med':>15}{'AUC':>8}")
    ok = True
    cases = [
        # dt,  crossing, offset,   label
        (0.1,  True,     0.0,      "0.1s, crossing paths"),
        (1.0,  True,     0.0,      "1.0s, crossing paths   <- REAL"),
        (1.0,  True,     50_000.0, "1.0s, crossing, +50km offset"),
        (1.0,  False,    0.0,      "1.0s, parallel paths"),
    ]
    for dt, crossing, off, lbl in cases:
        kw = dict(dt=dt, crossing=crossing)
        h = compute_range_rate_error(track(400, True, off, **kw),
                                     max_dt_s=dt * 1.5, quiet=True
                                     )["range_rate_error"].abs()
        m = compute_range_rate_error(track(400, False, off, **kw),
                                     max_dt_s=dt * 1.5, quiet=True
                                     )["range_rate_error"].abs()
        auc = _auc(m.to_numpy(), h.to_numpy())
        print(f"{lbl:<36}{h.median():>12.4f}{m.median():>15.4f}{auc:>8.3f}")
        # The 1 s CROSSING case is the one that matters: real cadence with a
        # rotating bearing, exactly where the first formulation put honest
        # vehicles at 19.9 m/s.
        if h.median() > 0.05 or auc < 0.95:
            ok = False
    print("\nPASS — honest ~0 at the REAL 1 s cadence with a rotating bearing, "
          "and separation intact under a 50 km frame offset."
          if ok else
          "\nFAIL — honest senders are not near zero. The formulation is still "
          "wrong; fix it before reading anything into the dataset run.")
    return 0 if ok else 1


def noise_audit(df, label_col) -> int:
    """Per-class sensor-noise audit.

    VeReMi NextGen injects sensor noise into recorded fields and carries it in
    parallel `*_noise` columns. If the ATTACK rows were fabricated without that
    noise while benign rows carry it, then "has no sensor noise" becomes a
    perfect label proxy — and any model trained on these features can learn it
    instead of learning the attack.

    Found via suddenStop, whose sender-only consistency error had a median of
    EXACTLY 0.000 against a benign median of 1.080, giving an AUC of 0.040
    (i.e. anti-correlated, and just as usable as 0.960). Real sensors do not
    produce exact zeros.

    This is a DATASET property, not a bug in this script, and it bears on every
    number the project reports — not just this gate.
    """
    ncols = [c for c in df.columns if c.endswith("_noise")
             or "_noise_" in c]
    if not ncols:
        print("no *_noise columns — cannot audit")
        return 0
    print("=" * 78)
    print("SENSOR-NOISE AUDIT — is 'no noise' a label proxy?")
    print("=" * 78)
    print(f"\n{len(ncols)} noise columns: {', '.join(sorted(ncols)[:6])}...")
    print(f"\n{'class':<28}{'n':>9}{'all-zero noise':>16}{'mean |noise|':>15}")
    lab = df[label_col].astype(str)
    rows = []
    for cls in sorted(lab.unique()):
        sub = df.loc[lab == cls, ncols]
        if len(sub) < 50:
            continue
        allzero = float((sub.abs().sum(axis=1) == 0).mean())
        mag = float(sub.abs().mean(axis=1).mean())
        rows.append((cls, len(sub), allzero, mag))
        flag = "  <-- FABRICATED, no noise" if allzero > 0.5 else ""
        print(f"{cls:<28}{len(sub):>9,}{allzero*100:>15.1f}%{mag:>15.4f}{flag}")

    suspect = [c for c, _, z, _ in rows if z > 0.5]
    ben = next((z for c, _, z, _ in rows if c.lower() == "benign"), None)
    print("\n" + "-" * 78)
    if suspect and (ben is not None and ben < 0.1):
        print(f"LEAK: {len(suspect)} class(es) have >50% noise-free rows while "
              f"Benign has {ben*100:.1f}%.")
        print("  'noise == 0' separates those classes from benign PERFECTLY and")
        print("  for a reason that does not exist in a real deployment. Any")
        print("  feature derived from the noisy fields inherits it.")
        print(f"  Affected: {', '.join(suspect)}")
        print("\n  This does NOT invalidate classes where noise is present in")
        print("  both. Check per class before quoting a per-class number.")
    else:
        print("No obvious noise-based label proxy: noise presence looks "
              "comparable across classes.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="highway_2",
                    help="scenario name, or 'all'")
    ap.add_argument("--split", default="Test",
                    help="Test by default — the split the IDS never trained on")
    ap.add_argument("--max-rows", type=int, default=500_000,
                    help="cap for memory; 0 = no cap")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--max-dt", type=float, default=None,
                    help="ignore message gaps longer than this many seconds "
                         "(default: 1.5x the observed cadence)")
    ap.add_argument("--no-accel", action="store_true",
                    help="constant-velocity dead reckoning only, no 0.5*a*dt^2 "
                         "term (use to see what the acceleration term buys)")
    ap.add_argument("--heading", choices=("math", "compass"), default=None,
                    help="heading convention; default = detect from the data")
    ap.add_argument("--noise-audit", action="store_true",
                    help="per-class sensor-noise audit; detects fabricated "
                         "attack rows that carry no noise (see H.31)")
    ap.add_argument("--schema", action="store_true",
                    help="print the parquet columns and exit")
    ap.add_argument("--self-test", action="store_true",
                    help="run the synthetic invariance check and exit "
                         "(no dataset needed)")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    try:
        import pandas as pd
    except ImportError:
        print("FATAL: pandas required.")
        return 2

    print("=" * 78)
    print("range_rate_error — separation gate for the invariant-feature retrain")
    print("=" * 78)

    try:
        files = _find_files(args.scenario, args.split)
    except DatasetMissing as e:
        # Exit 0: on a machine without the ~15GB dataset this is "not
        # applicable", not "broken". Same contract as test_phase10.
        print(f"\nSKIP — {e}")
        print("Run this on the host that has dataset/flat/ populated.")
        return 0

    print(f"\nreading {len(files)} parquet file(s) from "
          f"{args.scenario}/{args.split}")
    frames, rows = [], 0
    for f in files:
        d = pd.read_parquet(f)
        frames.append(d)
        rows += len(d)
        if args.max_rows and rows >= args.max_rows:
            print(f"  stopped at {rows:,} rows (--max-rows)")
            break
    df = pd.concat(frames, ignore_index=True)
    if args.max_rows:
        df = df.head(args.max_rows)
    print(f"  {len(df):,} rows")

    if args.schema:
        print(f"\n{len(df.columns)} columns:")
        for c in sorted(df.columns):
            nn = df[c].notna().sum()
            print(f"  {c:<34} {str(df[c].dtype):<10} non-null {nn:>9,}"
                  f"  e.g. {str(df[c].dropna().iloc[0])[:28] if nn else '-'}")
        return 0

    label_col = next((c for c in ("label", "attack_type", "class")
                      if c in df.columns), None)
    if label_col is None:
        print("FATAL: no label column (label / attack_type / class).")
        return 2

    if args.noise_audit:
        return noise_audit(df, label_col)

    out = compute_range_rate_error(df, max_dt_s=args.max_dt,
                                   convention=args.heading,
                                   use_accel=not args.no_accel)
    print(f"  {len(out):,} rows with a computable range rate "
          f"({len(out)/len(df)*100:.1f}%)")

    benign_mask = out[label_col].astype(str).str.lower().eq("benign")
    FEATS = ["range_rate_error", "pos_consistency_error"]
    benign = {f: out.loc[benign_mask, f].abs().to_numpy() for f in FEATS}
    if len(benign["range_rate_error"]) == 0:
        print("FATAL: no Benign rows — cannot form a reference distribution.")
        return 2

    def pct(a, q):
        return float(np.percentile(a, q)) if len(a) else float("nan")

    # ── Side-by-side, on identical rows ─────────────────────────────────────
    # range_rate_error uses the receiver; pos_consistency_error is sender-only
    # and is ALREADY Stage 1's top feature (22.9% of gain). The question this
    # table answers is not "does range_rate_error work" — it does — but "does
    # it add anything to a feature we already have". Both are computed on the
    # same rows so the AUCs are directly comparable.
    print(f"\n{'':<28}{'':>8}{'range_rate_error':>26}"
          f"{'pos_consistency_error':>26}")
    print(f"{'class':<28}{'n':>8}{'median':>12}{'AUC':>8}"
          f"{'median':>18}{'AUC':>8}   {'recv self-err':>13}  better")
    print(f"{'Benign (reference)':<28}{len(benign[FEATS[0]]):>8,}"
          f"{pct(benign[FEATS[0]],50):>12.3f}{'—':>8}"
          f"{pct(benign[FEATS[1]],50):>18.3f}{'—':>8}")

    report = {"scenario": args.scenario, "split": args.split,
              "rows_total": int(len(df)), "rows_usable": int(len(out)),
              "heading_convention": args.heading or "auto",
              "use_accel": not args.no_accel,
              "benign": {f: {"n": int(len(benign[f])),
                             "median": pct(benign[f], 50),
                             "p90": pct(benign[f], 90),
                             "p99": pct(benign[f], 99)} for f in FEATS},
              "classes": {}}

    wins = {"range_rate_error": 0, "pos_consistency_error": 0, "tie": 0}
    aucs = {f: [] for f in FEATS}
    for cls in sorted(out[label_col].astype(str).unique()):
        if cls.lower() == "benign":
            continue
        sub = out[out[label_col].astype(str) == cls]
        if len(sub) < 50:
            continue
        vals = {f: sub[f].abs().to_numpy() for f in FEATS}
        a = {f: _auc(vals[f], benign[f]) for f in FEATS}
        for f in FEATS:
            aucs[f].append(a[f])
        # 0.02 deadband: below that the difference is noise on these sample
        # sizes and calling a winner would overstate the comparison.
        if a[FEATS[0]] > a[FEATS[1]] + 0.02:
            better, _ = "range_rate", wins.__setitem__("range_rate_error",
                                                       wins["range_rate_error"] + 1)
        elif a[FEATS[1]] > a[FEATS[0]] + 0.02:
            better, _ = "pos_consist", wins.__setitem__(
                "pos_consistency_error", wins["pos_consistency_error"] + 1)
        else:
            better, _ = "~equal", wins.__setitem__("tie", wins["tie"] + 1)
        report["classes"][cls] = {
            "n": int(len(sub)),
            **{f: {"median": pct(vals[f], 50), "p90": pct(vals[f], 90),
                   "p99": pct(vals[f], 99), "auc_vs_benign": a[f]}
               for f in FEATS},
            "better": better}
        rse = float(sub["receiver_self_error"].median())
        report["classes"][cls]["receiver_self_error_median"] = rse
        conf = " CONFOUND" if rse > 3.0 and better == "range_rate" else ""
        if conf:
            better = "range_rate?"
        print(f"{cls:<28}{len(sub):>8,}"
              f"{pct(vals[FEATS[0]],50):>12.3f}{a[FEATS[0]]:>8.3f}"
              f"{pct(vals[FEATS[1]],50):>18.3f}{a[FEATS[1]]:>8.3f}   "
              f"{rse:>13.2f}  {better}{conf}")

    # ── Verdict ─────────────────────────────────────────────────────────────
    print("\n" + "-" * 78)
    if not aucs[FEATS[0]]:
        print("INCONCLUSIVE — no class had enough rows. Try --scenario all.")
        gate = "inconclusive"
    else:
        n_cls = len(aucs[FEATS[0]])
        mean_rr, mean_pc = (float(np.mean(aucs[f])) for f in FEATS)
        # MEDIAN as well as mean. A mean over AUCs is dominated by a single
        # large gap: in the 2026-08-08 run range_rate_error led on the mean
        # (0.775 vs 0.727) purely because of dataReplay (+0.288), while losing
        # 8 classes to 2. Reporting only the mean would have called that a win.
        med_rr, med_pc = (float(np.median(aucs[f])) for f in FEATS)
        report["mean_auc"] = {FEATS[0]: mean_rr, FEATS[1]: mean_pc}
        report["median_auc"] = {FEATS[0]: med_rr, FEATS[1]: med_pc}
        report["wins"] = wins
        print(f"over {n_cls} classes      "
              f"{'range_rate_error':>22}{'pos_consistency_error':>24}")
        print(f"  mean AUC          {mean_rr:>22.3f}{mean_pc:>24.3f}")
        print(f"  median AUC        {med_rr:>22.3f}{med_pc:>24.3f}")
        print(f"  classes won       {wins['range_rate_error']:>22}"
              f"{wins['pos_consistency_error']:>24}   (~equal {wins['tie']})")

        # Where does the receiver actually add something the sender-only
        # feature cannot see? Those classes, not the aggregate, are the case
        # for keeping a relative feature at all.
        # A "unique contribution" only counts if the receiver was SELF-
        # CONSISTENT on those rows. Otherwise range_rate_error is scoring the
        # receiver's staleness and attributing it to the sender.
        uniq = sorted(((c, d[FEATS[0]]["auc_vs_benign"] - d[FEATS[1]]["auc_vs_benign"])
                       for c, d in report["classes"].items()
                       if d[FEATS[0]]["auc_vs_benign"]
                       - d[FEATS[1]]["auc_vs_benign"] > 0.10
                       and d.get("receiver_self_error_median", 0) <= 3.0),
                      key=lambda t: -t[1])
        confounded = sorted(c for c, d in report["classes"].items()
                            if d[FEATS[0]]["auc_vs_benign"]
                            - d[FEATS[1]]["auc_vs_benign"] > 0.10
                            and d.get("receiver_self_error_median", 0) > 3.0)
        report["confounded_by_receiver_staleness"] = confounded
        if confounded:
            print(f"\n  DISCOUNTED — range_rate_error led on "
                  f"{', '.join(confounded)}, but the RECEIVER's own\n"
                  f"  position and velocity disagree there (>3 m/s), so that "
                  f"lead measures\n  receiver staleness, not sender "
                  f"misbehaviour.")
        report["unique_contribution"] = {c: round(g, 3) for c, g in uniq}
        if uniq:
            print("\n  classes where range_rate_error beats the baseline by "
                  ">0.10 AUC:")
            for c, g in uniq:
                print(f"    {c:<28} +{g:.3f}")

        rr_share = wins["range_rate_error"] / n_cls
        if rr_share >= 0.34 and med_rr >= med_pc:
            print("\nGATE: PASS — range_rate_error wins broadly, not on one "
                  "class. The receiver-relative tier of V3 is worth building.")
            gate = "pass"
        elif uniq:
            print(f"\nGATE: NARROW — the baseline wins overall "
                  f"({wins['pos_consistency_error']} classes to "
                  f"{wins['range_rate_error']}), so do NOT build the full "
                  f"relative tier. But range_rate_error sees "
                  f"{', '.join(c for c, _ in uniq)} that the sender-only "
                  f"feature cannot — internally-consistent falsification is "
                  f"invisible to a sender-only check and visible relative to a "
                  f"moving receiver. Consider ONE added feature, not a tier, "
                  f"and only after checking whether the full 33-feature model "
                  f"already detects those classes by other means.")
            gate = "narrow"
        elif med_pc > med_rr:
            print("\nGATE: REDUNDANT — pos_consistency_error, ALREADY Stage 1's "
                  "top feature at 22.9% of gain, dominates and range_rate_error "
                  "adds nothing unique. It projects the same inconsistency onto "
                  "the line of sight and loses the perpendicular component. "
                  "Build V1 (drop relative_distance and receiver_pos_*); do NOT "
                  "spend a retrain on the relative tier.")
            gate = "redundant"
        else:
            print("\nGATE: MARGINAL — the two features are close and neither "
                  "shows a unique contribution. Prefer V1.")
            gate = "marginal"
    report["gate"] = gate

    print("\nREAD THIS BEFORE ACTING ON THE TABLE:")
    print("  * BOTH features measure the same thing: whether a sender's claimed")
    print("    trajectory is consistent with its claimed velocity. They do NOT")
    print("    detect INTERNALLY CONSISTENT falsification — a constant position")
    print("    offset cancels in the difference (by the same algebra that gives")
    print("    frame-offset invariance), and mirroring or time-shifting a real")
    print("    trajectory keeps kinematics and positions in agreement. Expect")
    print("    constantPositionOffset / positionMirroring / timeDelayAttack to")
    print("    sit at ~0.5 AUC. That is a property, not a bug.")
    print("  * pos_consistency_error is ALREADY in the model (Stage 1's top")
    print("    feature, 22.9% of gain). range_rate_error only earns a retrain if")
    print("    it beats that baseline, not if it merely separates from benign.")
    print("  * These are the dataset's REAL sender/receiver pairs, so the")
    print("    geometry is physical. That is the point: it measures whether the")
    print("    feature carries signal, not whether the replay harness is sane.")
    print("  * Frame-offset invariance is proven by --self-test, not here.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
