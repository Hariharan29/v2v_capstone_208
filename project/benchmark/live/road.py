"""road.py — the map's road underlay, read from the dataset (DASHBOARD_SPEC §8.8)

WHY THIS EXISTS
---------------
The map panel used to print "No road underlay — the dataset is not loaded
here", and that sentence was false wherever it mattered. The dashboard runs on
the host, out of the same `project/` directory that holds `dataset/flat/`, and
`preflight.py` REFUSES to start a run without it — so on any machine that can
produce a run at all, the dataset is right there. The panel was declining to
draw something it had the data for, and telling the reader the opposite.

WHAT IS DRAWN, AND WHY IT IS HONEST
-----------------------------------
The underlay is the set of BENIGN claimed positions from the baseline capture
for this scenario and split — `subset == <scenario>`, the capture with no
attacks in it. Those positions trace the road because that is where the
simulated vehicles drove.

This is deliberately NOT the thing map.js refuses to draw. That refusal is
about plotting a *sender's trajectory* as if it were that sender's live
position: a route drawn before the vehicle moves, which reads as telemetry and
is not. The underlay makes no claim about any live sender. It is static, it is
drawn beneath everything, it is one recessive colour, and the caption says what
it is. Removing it does not change a marker; adding it does not move one.

Benign rows only, and the reason is not tidiness. An attack subset contains
FALSIFIED positions — that is what the attack is — so including them would draw
a road through wherever the attackers claimed to be. The backdrop would then be
partly fiction, which is the failure this file exists to avoid.

COST, AND WHY IT IS PAID ONCE
-----------------------------
Two columns of one split, sampled to a few thousand points. The row count is
taken from parquet metadata (no data read), which gives a stride, and one
streaming pass takes every stride-th row — so memory is bounded by the batch
size rather than by the split, and the result is a uniform sample of the whole
capture rather than the first N rows of the first file.

The result is cached to JSON beside the live log and keyed on the source
mtimes, so the second run on a machine pays nothing. The first pays it on a
background thread (see server.py) — never on the request path.

NEVER RAISES. Every failure is a returned reason, because a map without a
backdrop is a working map and a dashboard that 500s is not.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Enough to read as a road at panel size, few enough to stay one SVG path and
# a small JSON. Measured on highway_7 Test: the shape is legible from ~1200 and
# stops improving well before this.
DEFAULT_MAX_POINTS = 3000

# Coordinates are metres. One decimal is ~10 cm — far finer than a panel pixel
# at any scale this map uses, and it roughly halves the JSON against repr().
_ROUND = 1


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _cache_path(cache_dir: Path, scenario: str, split: str) -> Path:
    safe = "".join(c if (c.isalnum() or c in "-_") else "_"
                   for c in f"{scenario}_{split}")
    return cache_dir / f"road_{safe}.json"


def _unavailable(reason: str, **extra: Any) -> Dict[str, Any]:
    out = {"available": False, "reason": reason}
    out.update(extra)
    return out


def underlay(scenario: str,
             split: str = "Test",
             *,
             max_points: int = DEFAULT_MAX_POINTS,
             cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Road geometry for one scenario, as a bounded sample of benign claimed
    positions. Always returns a dict; `available` says whether it drew."""
    if not scenario:
        return _unavailable("the run has not said which scenario it is on")

    # The project's own resolver, so the dashboard and the containers disagree
    # about where the dataset is only if the resolver itself is wrong.
    root_dir = _project_root()
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))
    try:
        from common.replay_source import dataset_root
    except Exception as exc:                                  # pragma: no cover
        return _unavailable(f"cannot import the dataset resolver: {exc}")

    try:
        root = Path(dataset_root())
    except FileNotFoundError:
        # The honest case the old caption asserted unconditionally.
        return _unavailable(
            "the replay dataset is not on this machine "
            "(dataset/flat/ — see preflight)")
    except Exception as exc:                                  # pragma: no cover
        return _unavailable(f"cannot locate the dataset: {exc}")

    split_dir = root / scenario / split
    files = sorted(split_dir.glob("*.parquet"))
    if not files:
        return _unavailable(f"no parquet under {split_dir}")

    src_mtime = max(f.stat().st_mtime for f in files)
    cache_dir = Path(cache_dir) if cache_dir is not None else \
        (root_dir / "benchmark" / "results" / "live")
    cp = _cache_path(cache_dir, scenario, split)
    if cp.exists():
        try:
            cached = json.loads(cp.read_text(encoding="utf-8"))
            # Keyed on BOTH, because a bigger max_points is a different answer
            # and a rebuilt dataset is different data.
            if (cached.get("source_mtime") == src_mtime
                    and cached.get("max_points") == max_points):
                cached["cached"] = True
                return cached
        except Exception:
            pass    # a corrupt cache is rebuilt, never fatal

    t0 = time.time()
    try:
        import pyarrow.dataset as pads
    except Exception as exc:
        return _unavailable(f"pyarrow is not available here: {exc}")

    try:
        dset = pads.dataset([str(f) for f in files], format="parquet")
        # The BASELINE capture — the subset with no attacks in it. This is the
        # same filter vehicle/generator.py uses for a benign sender, so the
        # underlay is drawn from exactly the rows the benign fleet replays.
        filt = pads.field("subset") == scenario

        total = dset.count_rows(filter=filt)
        if not total:
            return _unavailable(
                f"the baseline capture subset={scenario!r} has no rows in "
                f"{split}")

        # CEILING, not floor. `total // max_points` gives a stride that
        # overshoots — 5,000 rows at 800 points is stride 6 and yields 834 —
        # and "at most N points" that returns N+34 is a cap that does not cap.
        stride = max(1, -(-total // max(1, max_points)))
        cols = ["sender_pos_x", "sender_pos_y"]
        xs: List[float] = []
        ys: List[float] = []
        seen = 0
        for batch in dset.to_batches(columns=cols, filter=filt):
            n = batch.num_rows
            if n:
                bx = batch.column(0).to_pylist()
                by = batch.column(1).to_pylist()
                # Global index, so the sample is uniform over the whole split
                # rather than front-loaded onto the first file.
                start = (-seen) % stride
                for i in range(start, n, stride):
                    x, y = bx[i], by[i]
                    if x is None or y is None:
                        continue
                    xs.append(round(float(x), _ROUND))
                    ys.append(round(float(y), _ROUND))
                seen += n
            if len(xs) >= max_points:
                break
    except Exception as exc:
        logger.warning("road underlay failed for %s/%s: %s", scenario, split, exc)
        return _unavailable(f"reading the dataset failed: {exc}")

    if not xs:
        return _unavailable("no usable positions in the baseline capture")

    doc = {
        "available": True,
        "scenario": scenario,
        "split": split,
        "points": [[x, y] for x, y in zip(xs, ys)],
        "n_points": len(xs),
        "n_rows": int(total),
        "bbox": [min(xs), min(ys), max(xs), max(ys)],
        "subset": scenario,
        "max_points": max_points,
        "source_mtime": src_mtime,
        "source": str(split_dir),
        "built_s": round(time.time() - t0, 2),
        "cached": False,
    }
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cp.with_suffix(".json.part")
        tmp.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(tmp, cp)
    except Exception:
        pass    # an uncacheable underlay is still a drawn underlay
    return doc


if __name__ == "__main__":                                   # pragma: no cover
    import argparse
    ap = argparse.ArgumentParser(description="build the map's road underlay")
    ap.add_argument("--scenario", default=os.environ.get("REPLAY_SCENARIO")
                    or "highway_7")
    ap.add_argument("--split", default=os.environ.get("REPLAY_SPLIT") or "Test")
    ap.add_argument("--max-points", type=int, default=DEFAULT_MAX_POINTS)
    a = ap.parse_args()
    d = underlay(a.scenario, a.split, max_points=a.max_points)
    if d.get("available"):
        print(f"{d['n_points']:,} points sampled from {d['n_rows']:,} benign rows"
              f"  bbox={d['bbox']}  {d['built_s']}s"
              f"{'  (cached)' if d.get('cached') else ''}")
    else:
        print(f"no underlay: {d['reason']}")
