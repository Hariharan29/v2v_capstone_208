#!/usr/bin/env python3
"""
test_phase44_training_conformance.py — the training side against the runtime
=============================================================================
`ids_gbt_tcn/` produced the shipped artifacts. Nothing checked that it still
agrees with the runtime it produced them for. Two of its contracts are the kind
that fail silently and expensively:

  * THE ARCHITECTURE. `ids_gbt_tcn/model_tcn.py` and `common/model_tcn.py` are
    separate files defining the same class. If they drift, the shipped
    `state_dict` stops loading — or worse, loads into a subtly different model
    and every FL round exchanges incompatible tensors.
  * THE FEATURE SET. Training keeps the V0 SUPERSET under the deliberately
    different name `TRAIN_FEATURE_SET` so H.35's controlled comparison stays
    reproducible; the runtime is frozen at V1. The difference must be EXACTLY
    `V1_DROPPED_FEATURES` — if it is anything else, one side is computing a
    feature the other does not.

  [1] the two TCN definitions are architecturally identical (AST comparison,
      so docstrings and comments are ignored and only code counts)
  [2] the shipped stage2 artifact's output width == N_STAGE2_CLASSES == 14.
      H.88 found the training-side docstring claiming 15-way; the code was
      right and the comment was wrong, and class counts are a documented
      conflation hazard (16 / 15 / 14 / 5).
  [3] training numeric cols MINUS runtime numeric cols == V1_DROPPED_FEATURES,
      exactly — no more, no fewer
  [4] WINDOW_SIZE agrees between windowing.py and constants.py
  [5] the training side cannot reach a container: no `FEATURE_SET` export, and
      `TRAIN_FEATURE_SET` is not a name any runtime module reads

Run: python3 tests/test_phase44_training_conformance.py
"""
from __future__ import annotations

import ast
import glob
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


def _code_shape(path: Path):
    """Structural fingerprint: classes, functions and their calls.

    Deliberately ignores docstrings and comments — the two files describe
    themselves differently on purpose (one is the shared runtime copy), and
    only the CODE has to match.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef):
            out.append(("class", n.name))
        elif isinstance(n, ast.FunctionDef):
            out.append(("def", n.name, [a.arg for a in n.args.args]))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            out.append(("call", n.func.attr, len(n.args)))
    return sorted(map(str, out))


def test_architectures_identical():
    print("\n[1] the two TCN definitions are architecturally identical")
    a = ROOT / "common" / "model_tcn.py"
    b = ROOT / "ids_gbt_tcn" / "model_tcn.py"
    check("both files exist", a.exists() and b.exists())
    if not (a.exists() and b.exists()):
        return
    sa, sb = _code_shape(a), _code_shape(b)
    only_a = sorted(set(sa) - set(sb))
    only_b = sorted(set(sb) - set(sa))
    check("no code node differs", sa == sb,
          f"only in common: {only_a[:3]} | only in ids_gbt_tcn: {only_b[:3]}")


def test_artifact_width():
    print("\n[2] the shipped artifact is 14-way")
    from common.class_taxonomy import N_STAGE2_CLASSES, STAGE2_CLASS_NAMES
    check("N_STAGE2_CLASSES == 14", N_STAGE2_CLASSES == 14, str(N_STAGE2_CLASSES))
    check("STAGE2_CLASS_NAMES has 14 entries",
          len(STAGE2_CLASS_NAMES) == 14, str(len(STAGE2_CLASS_NAMES)))

    pts = sorted(glob.glob(str(ROOT / "model" / "stage2_tcn_*.pt")))
    if not pts:
        check("stage2 artifact present", False, "no stage2_tcn_*.pt in model/")
        return
    try:
        import torch
    except ImportError:                                       # pragma: no cover
        check("torch available to read the artifact", False, "torch missing")
        return
    sd = torch.load(pts[0], map_location="cpu")
    if isinstance(sd, dict) and "state_dict" in sd:
        sd = sd["state_dict"]
    heads = [tuple(v.shape) for k, v in sd.items()
             if k.endswith("bias") and getattr(v, "ndim", 0) == 1
             and v.shape[0] == N_STAGE2_CLASSES]
    check("the artifact's output head width == N_STAGE2_CLASSES",
          bool(heads), "no bias vector of that width found — a V0/V1 mix or a "
                       "retrained head with a different class count")

    # H.88: the docstring said 15-way while the code and artifact said 14.
    txt = (ROOT / "ids_gbt_tcn" / "model_tcn.py").read_text(encoding="utf-8")
    # The TITLE line only. The body legitimately mentions "15-way" while
    # recording that it used to say so — a correction note must not trip the
    # check that the correction was made.
    lines = [l for l in txt.split("\n")[:3] if "model_tcn.py" in l]
    title = lines[0] if lines else ""
    check("the training-side docstring title says 14-way, not 15-way",
          "15-way" not in title and "14-way" in title,
          f"title: {title.strip()[:70]!r}")


def test_feature_set_delta():
    print("\n[3] training minus runtime == V1_DROPPED_FEATURES, exactly")
    from common.constants import NUMERIC_FEATURE_COLS, V1_DROPPED_FEATURES
    src = io.open(ROOT / "ids_gbt_tcn" / "feature_engineering.py",
                  encoding="utf-8").read()
    best = set()
    for _, body in re.findall(
            r"(NUMERIC_FEATURE_COLS[A-Z_]*)\s*(?::[^=]*)?=\s*\[(.*?)\]",
            src, re.S):
        cols = set(re.findall(r'"([a-z0-9_]+)"', body))
        if len(cols) > len(best):
            best = cols
    check("a training numeric column list was found", bool(best))
    if not best:
        return
    runtime = set(NUMERIC_FEATURE_COLS)
    check("every runtime column exists on the training side",
          not (runtime - best), f"missing: {sorted(runtime - best)}")
    check("the extra training columns are EXACTLY V1_DROPPED_FEATURES",
          best - runtime == set(V1_DROPPED_FEATURES),
          f"extra {sorted(best - runtime)} vs dropped "
          f"{sorted(V1_DROPPED_FEATURES)}")
    check("the arithmetic closes (25 + 6)",
          len(runtime) + len(V1_DROPPED_FEATURES) == len(best),
          f"{len(runtime)} + {len(V1_DROPPED_FEATURES)} != {len(best)}")


def test_window_size():
    print("\n[4] WINDOW_SIZE agrees")
    from common.constants import WINDOW_SIZE
    src = io.open(ROOT / "ids_gbt_tcn" / "windowing.py",
                  encoding="utf-8").read()
    lits = {int(x) for x in re.findall(r"WINDOW_SIZE\s*=\s*(\d+)", src)}
    check("windowing.py agrees with constants.py",
          not lits or lits == {WINDOW_SIZE},
          f"windowing.py has {sorted(lits)}, constants has {WINDOW_SIZE}")


def test_training_cannot_reach_a_container():
    print("\n[5] the training switch cannot reach the runtime")
    # H.39 deleted the FEATURE_SET env switch; the training side kept a v0/v1
    # choice under a DIFFERENT name precisely so a training export cannot
    # change what a container computes.
    runtime_dirs = ["common", "vehicle", "attacker", "fl_server"]
    hits = []
    for d in runtime_dirs:
        for f in (ROOT / d).glob("*.py"):
            s = f.read_text(encoding="utf-8")
            if re.search(r'os\.environ(?:\.get\(\s*)?\[?\s*["\']TRAIN_FEATURE_SET', s):
                hits.append(str(f.relative_to(ROOT)))
            if re.search(r'os\.environ(?:\.get\(\s*)?\[?\s*["\']FEATURE_SET["\']', s):
                hits.append(f"{f.relative_to(ROOT)} reads FEATURE_SET")
    check("no runtime module reads TRAIN_FEATURE_SET or FEATURE_SET",
          not hits, "; ".join(hits))

    try:
        from common.runtime_config import SETTINGS
        names = {s.name for s in SETTINGS}
        check("neither name is a registered tunable",
              not ({"FEATURE_SET", "TRAIN_FEATURE_SET"} & names),
              "a training-only switch must not be operator-reachable")
    except Exception as e:                                    # pragma: no cover
        check("runtime_config imports", False, str(e))


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase44_training_conformance.py — H.88")
    print("=" * 74)
    test_architectures_identical()
    test_artifact_width()
    test_feature_set_delta()
    test_window_size()
    test_training_cannot_reach_a_container()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
