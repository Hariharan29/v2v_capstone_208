#!/usr/bin/env python3
"""
test_phase34_replay_trace_length.py — BUILD_PLAN H.74
======================================================
`replay_source.load_sender_sequence` filtered senders on the PRE-dedup ROW
count and delivered the POST-dedup trace. The flat table carries one row per
RECEIVING vehicle, so the two are not the same number. Measured on Test:

    scenario     rows        distinct msgs   inflation   senders < a full window
    highway_7    3,011,370      43,391        69.4x       33 (6.6%)
    urban_7      4,653,931      86,813        53.6x       33 (5.5%)
    urban_2        406,801     113,779         3.6x       35 (3.4%)
    highway_2       44,259      18,892         2.3x       69 (14.5%)

A threshold of WINDOW_SIZE against rows therefore meant "at least 6.5 real
messages" on highway_2 and "at least 0.2" on highway_7 — the guard's strictness
varied 30x with the MAP, and on the dense scenarios it excluded nothing. Senders
delivering as few as ONE message passed it. Stage 2 needs 15 buffered messages,
and since H.55 a cursor rewind is a session boundary that RESETS the window
rather than wrapping through it, so such a container reports subtype 'unknown'
forever. That is the 0-1% exact naming for zeroSpeedReport at low penetration
(FINDINGS 18.8), and the draw is deterministic, so it reproduced exactly.

  [1] pass 1 counts DISTINCT messageID, not rows — this is the whole defect
  [2] the delivered trace is always >= WINDOW_SIZE when any sender qualifies
  [3] distinct vehicle ids draw DISTINCT senders (a forward-probe design was
      tried first and FAILED this: attacker_01 and attacker_02 both landed on
      veh_25305, i.e. two identities broadcasting one trajectory)
  [4] the HARD_MIN fallback and its warning fire — they were DEAD CODE before,
      because the row count never left `eligible` empty
  [5] the ValueError still raises when nothing reaches HARD_MIN
  [6] bug injection: the old row-count rule picks a short sender on the fixture
  [7] against the REAL dataset when present: 4 scenarios + 4 attack subsets,
      ids 1-20, every trace >= WINDOW_SIZE and no sender collisions

[1]-[6] run on a synthetic fixture and need no dataset. [7] SKIPS when the
~15 GB replay dataset is not on the machine (see SETUP.md section 2).

Run: python3 tests/test_phase34_replay_trace_length.py
"""
from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from common.constants import WINDOW_SIZE                    # noqa: E402
from common.replay_source import (                          # noqa: E402
    HARD_MIN_MESSAGES, PREFERRED_MIN_MESSAGES, SENDER_COLS, _stable_index,
)

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# ── fixture ──────────────────────────────────────────────────────────────────
def write_fixture(root: Path, spec: dict[str, tuple[int, int]],
                  scenario="fix_1", split="Test", subset=None, label="Benign") -> Path:
    """spec maps sender_id -> (n_messages, n_receivers).

    n_receivers is the duplication factor — the same message repeated once per
    receiving vehicle, which is exactly what the real flat table does and
    exactly what the old row count mistook for message volume.
    """
    subset = subset or scenario
    cols: dict[str, list] = {c: [] for c in
                             ["subset", "label", "sender_id", "messageID"] + SENDER_COLS}
    for sid, (n_msgs, n_rx) in spec.items():
        for m in range(n_msgs):
            for _ in range(n_rx):
                cols["subset"].append(subset)
                cols["label"].append(label)
                cols["sender_id"].append(sid)
                cols["messageID"].append(m)
                for c in SENDER_COLS:
                    if c == "sender_drivers_profile":
                        cols[c].append("normal")
                    elif c == "rcvTime_ns":
                        cols[c].append(float(m) * 1e9)
                    else:
                        cols[c].append(float(m))
    d = root / scenario / split
    d.mkdir(parents=True, exist_ok=True)
    schema = pa.schema(
        [("subset", pa.large_string()), ("label", pa.large_string()),
         ("sender_id", pa.large_string()), ("messageID", pa.int64())]
        + [(c, pa.large_string() if c == "sender_drivers_profile" else pa.float64())
           for c in SENDER_COLS]
    )
    pq.write_table(pa.table(cols, schema=schema), d / "part_00.parquet")
    return root


def load(root: Path, vehicle_id: str, scenario="fix_1", subset=None, label=None):
    """Call the real function against the fixture root."""
    import common.replay_source as rs
    orig = rs.dataset_root
    rs.dataset_root = lambda: root
    try:
        return rs.load_sender_sequence(
            scenario=scenario, split="Test", subset=subset or scenario,
            vehicle_id=vehicle_id, label_equals=label,
        )
    finally:
        rs.dataset_root = orig


# ── [1] the count is on distinct messageID ───────────────────────────────────
def test_counts_distinct_not_rows(tmp: Path):
    print("\n[1] pass 1 counts DISTINCT messageID, not rows")
    root = tmp / "t1"
    # 'short' has 10 messages x 20 receivers = 200 ROWS. Under the old rule 200
    # >= 15 and it was eligible; it delivers 10, below a full window.
    # 'good' has 40 messages x 1 receiver = 40 rows.
    write_fixture(root, {"short": (10, 20), "good": (40, 1)})
    picked = {}
    for i in range(6):
        seq, sid = load(root, f"vehicle_{i:02d}")
        picked[sid] = len(seq)
    check("the 200-row / 10-message sender is never selected",
          "short" not in picked, f"picked={picked}")
    check("every selection delivers the 40-message sender",
          set(picked) == {"good"}, f"picked={picked}")
    check("delivered length is the DEDUPLICATED count, not the row count",
          picked.get("good") == 40, f"got {picked.get('good')}")


# ── [2] the delivered trace always fills a window ────────────────────────────
def test_trace_always_fills_window(tmp: Path):
    print("\n[2] delivered trace >= WINDOW_SIZE whenever a sender qualifies")
    root = tmp / "t2"
    spec = {f"s{i:02d}": ((3 if i % 3 == 0 else 20 + i), 40) for i in range(30)}
    write_fixture(root, spec)
    n_short = sum(1 for n, _ in spec.values() if n < WINDOW_SIZE)
    bad = []
    for i in range(1, 41):
        seq, sid = load(root, f"vehicle_{i:02d}")
        if len(seq) < WINDOW_SIZE:
            bad.append((i, sid, len(seq)))
    check(f"fixture really does contain {n_short} sub-window senders",
          n_short > 0, f"n_short={n_short}")
    check("no id draws a sub-window trace (40 ids)", not bad, f"bad={bad[:5]}")


# ── [3] distinct ids draw distinct senders ───────────────────────────────────
def test_ids_draw_distinct_senders(tmp: Path):
    print("\n[3] distinct ids draw DISTINCT senders")
    root = tmp / "t3"
    # Slots 1 and 2 of the sorted list are BOTH short. A forward probe sends
    # both ids onto slot 3 — the exact collision measured on the real dataset.
    spec = {"a00": (60, 5), "a01": (4, 50), "a02": (4, 50),
            "a03": (60, 5), "a04": (60, 5), "a05": (60, 5)}
    write_fixture(root, spec)
    seen: dict[str, list[str]] = {}
    for i in range(1, 5):
        _, sid = load(root, f"vehicle_{i:02d}")
        seen.setdefault(sid, []).append(f"vehicle_{i:02d}")
    dupes = {k: v for k, v in seen.items() if len(v) > 1}
    check("two ids whose slots are both short do not collide",
          not dupes, f"collisions={dupes}")
    check("all four ids resolved to a full-window sender",
          len(seen) == 4, f"seen={seen}")


# ── [4] the HARD_MIN fallback fires, and warns ───────────────────────────────
def test_hard_min_fallback(tmp: Path, caplog: list):
    print("\n[4] HARD_MIN fallback + warning (dead code before H.74)")
    root = tmp / "t4"
    # Every sender is short, but all clear HARD_MIN. Under the old row count
    # these were 'eligible' and this branch was unreachable.
    write_fixture(root, {"a": (5, 30), "b": (6, 30), "c": (7, 30)})
    caplog.clear()
    seq, sid = load(root, "vehicle_01")
    warned = any("Falling back to a shorter trace" in m for m in caplog)
    check("a trace is still returned rather than crashing", len(seq) > 0)
    check("the returned trace is the short one", len(seq) < WINDOW_SIZE, f"len={len(seq)}")
    check("the fallback WARNING is emitted", warned, f"log={caplog[-3:]}")


# ── [5] the hard failure still raises ────────────────────────────────────────
def test_raises_when_nothing_usable(tmp: Path):
    print("\n[5] ValueError when no sender reaches HARD_MIN")
    root = tmp / "t5"
    write_fixture(root, {f"p{i}": (1, 40) for i in range(20)})   # Sybil-shaped
    try:
        load(root, "vehicle_01")
        check("raises for one-shot phantoms", False, "no exception")
    except ValueError as e:
        check("raises for one-shot phantoms", True)
        check("the message names HARD_MIN_MESSAGES",
              str(HARD_MIN_MESSAGES) in str(e), str(e)[:80])


# ── [6] bug injection ────────────────────────────────────────────────────────
def test_old_rule_would_fail(tmp: Path):
    print("\n[6] bug injection — the old ROW-count rule on the same fixture")
    root = tmp / "t6"
    spec = {"short": (10, 20), "good": (40, 1)}
    write_fixture(root, spec)
    rows = {sid: n * rx for sid, (n, rx) in spec.items()}
    msgs = {sid: n for sid, (n, _) in spec.items()}
    old_eligible = sorted(s for s, n in rows.items() if n >= PREFERRED_MIN_MESSAGES)
    new_eligible = sorted(s for s, n in msgs.items() if n >= PREFERRED_MIN_MESSAGES)
    old_pick = old_eligible[_stable_index("vehicle_01", len(old_eligible))]
    check("the OLD rule admits the sub-window sender",
          "short" in old_eligible, f"old_eligible={old_eligible}")
    check("the OLD rule actually picks it for vehicle_01",
          old_pick == "short", f"old_pick={old_pick}")
    check("the NEW rule excludes it",
          "short" not in new_eligible, f"new_eligible={new_eligible}")


# ── [7] the real dataset, when it is here ────────────────────────────────────
def test_real_dataset():
    print("\n[7] real replay dataset — every id 1-20, all scenarios and subsets")
    import common.replay_source as rs
    # Resolve exactly as the runtime does, so this exercises the real lookup.
    # The extra sibling candidate is TEST-ONLY: this checkout keeps the ~15 GB
    # dataset BESIDE project/ rather than inside it, which dataset_root() does
    # not know about and should not — a container never sees that layout.
    base = None
    try:
        base = rs.dataset_root()
    except FileNotFoundError:
        sibling = ROOT.parent / "dataset" / "flat"
        if sibling.is_dir():
            base = sibling
            rs.dataset_root = lambda: sibling
    if base is None or not base.is_dir():
        print("  SKIP — replay dataset not present (see SETUP.md section 2); "
              "set REPLAY_DATASET_ROOT to run this block")
        return
    targets = []
    for scen in ["highway_7", "highway_2", "urban_2", "urban_7"]:
        if (base / scen / "Test").is_dir():
            targets.append((scen, scen, None, "vehicle"))
    for cls in ["zeroSpeedReport", "randomPositionOffset", "dosAttack", "reversedHeading"]:
        if (base / "highway_7" / "Test").is_dir():
            targets.append(("highway_7", f"highway_7_{cls}", cls, "attacker"))
    if not targets:
        print("  SKIP — no scenario directories under dataset/flat")
        return
    import pyarrow.dataset as pads

    for scen, subset, label, prefix in targets:
        # Pass 1 ONCE per subset, then evaluate the selection rule for 20 ids
        # against it. Calling load_sender_sequence 20 times per subset would
        # repeat this scan 20 times and pushed the suite past ten minutes.
        files = sorted((base / scen / "Test").glob("*.parquet"))
        dset = pads.dataset([str(f) for f in files], format="parquet")
        filt = pads.field("subset") == subset
        if label is not None:
            filt = filt & (pads.field("label") == label)
        tb = dset.to_table(columns=["sender_id", "messageID"], filter=filt)
        g = tb.group_by("sender_id").aggregate([("messageID", "count_distinct")])
        counts = dict(zip(g.column("sender_id").to_pylist(),
                          g.column("messageID_count_distinct").to_pylist()))
        del tb, g
        eligible = sorted(s for s, n in counts.items() if n >= PREFERRED_MIN_MESSAGES)
        seen: dict[str, list[str]] = {}
        for i in range(1, 21):
            vid = f"{prefix}_{i:02d}"
            seen.setdefault(eligible[_stable_index(vid, len(eligible))], []).append(vid)
        shortest = min(counts[s] for s in seen)
        dupes = {k: v for k, v in seen.items() if len(v) > 1}
        check(f"{subset}: shortest of 20 draws >= WINDOW_SIZE",
              shortest >= WINDOW_SIZE, f"shortest={shortest}")
        check(f"{subset}: 20 ids -> 20 distinct senders",
              not dupes, f"collisions={dupes}")

        # One real end-to-end load per subset, to confirm the rule above is the
        # rule the function actually applies and that pass 2 agrees with pass 1.
        seq, sid = rs.load_sender_sequence(
            scenario=scen, split="Test", subset=subset,
            vehicle_id=f"{prefix}_01", label_equals=label)
        check(f"{subset}: end-to-end load matches the pass-1 count",
              len(seq) == counts[sid] and len(seq) >= WINDOW_SIZE,
              f"delivered={len(seq)} pass1={counts.get(sid)} sid={sid}")


def main():
    print("=" * 74)
    print("  Phase 34 — replay trace length: count messages, not rows (H.74)")
    print("=" * 74)

    caplog: list[str] = []

    class Cap(logging.Handler):
        def emit(self, rec):
            caplog.append(rec.getMessage())

    lg = logging.getLogger("common.replay_source")
    lg.addHandler(Cap())
    lg.setLevel(logging.WARNING)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        test_counts_distinct_not_rows(tmp)
        test_trace_always_fills_window(tmp)
        test_ids_draw_distinct_senders(tmp)
        test_hard_min_fallback(tmp, caplog)
        test_raises_when_nothing_usable(tmp)
        test_old_rule_would_fail(tmp)
    test_real_dataset()

    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for f in R["f"]:
        print(f"    FAILED: {f}")
    print("=" * 74)
    return 1 if R["f"] else 0


if __name__ == "__main__":
    sys.exit(main())
