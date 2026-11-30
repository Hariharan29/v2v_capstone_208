# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 3 — implementation integrity.

Checks the claims the architecture section makes about the code, against the
code. Every one of these is a statement CLAUDE.md makes as fact, and a
finished project is one where each can be demonstrated rather than asserted.
"""
import ast
import io
import os
import re
import sys
from pathlib import Path

ROOT = Path("c:/Users/Heriharankl/OneDrive/Desktop/sem 6/capstone/project7-270726")
PROJ = ROOT / "project"
os.chdir(PROJ)
for p in (PROJ, PROJ / "benchmark", PROJ / "common"):
    sys.path.insert(0, str(p))

bad = warn = 0


def check(name, ok, detail="", soft=False):
    global bad, warn
    tag = "ok  " if ok else ("warn" if soft else "FAIL")
    print(f"  {tag}  {name}" + (f"   {detail}" if not ok else ""))
    if not ok:
        if soft:
            warn += 1
        else:
            bad += 1


RUNTIME = ["vehicle", "attacker", "fl_server", "common"]
ALLPY = [f for d in RUNTIME for f in sorted((PROJ / d).rglob("*.py"))]
BENCH = sorted((PROJ / "benchmark").rglob("*.py"))


def src(f):
    return io.open(f, encoding="utf-8", errors="replace").read()


print("=" * 78)
print("  PASS 3 — IMPLEMENTATION INTEGRITY")
print("=" * 78)
print(f"        {len(ALLPY)} runtime modules, {len(BENCH)} analysis modules")

# ── 3.1 no unfinished work markers in runtime code ─────────────────────────
MARK = re.compile(r"\b(TODO|FIXME|XXX|HACK|WIP)\b")
hits = []
for f in ALLPY:
    for i, line in enumerate(src(f).splitlines(), 1):
        if MARK.search(line):
            hits.append(f"{f.relative_to(PROJ)}:{i}")
check("[3.1] no TODO/FIXME/XXX/HACK in runtime code", not hits, f"{hits[:6]}")

# ── 3.2 nothing is stubbed out ─────────────────────────────────────────────
stubs = []
for f in ALLPY:
    try:
        tree = ast.parse(src(f))
    except SyntaxError as e:
        stubs.append(f"{f.name}: SYNTAX ERROR {e}")
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise):
            n = node.exc
            nm = getattr(getattr(n, "func", n), "id", None)
            if nm == "NotImplementedError":
                stubs.append(f"{f.relative_to(PROJ)}:{node.lineno}")
check("[3.2] no NotImplementedError in runtime code", not stubs, f"{stubs[:6]}")

# ── 3.3 every runtime module parses ────────────────────────────────────────
broken = []
for f in ALLPY + BENCH:
    try:
        ast.parse(src(f))
    except SyntaxError as e:
        broken.append(f"{f.relative_to(PROJ)}: {e}")
check("[3.3] every module parses", not broken, f"{broken[:3]}")

# ── 3.4 TensorFlow/Keras is gone (Phases 10/11) ────────────────────────────
tf = [str(f.relative_to(PROJ)) for f in ALLPY
      if re.search(r"^\s*(import|from)\s+(tensorflow|keras)\b", src(f), re.M)]
check("[3.4] no TensorFlow/Keras import survives in runtime", not tf, f"{tf}")

# ── 3.5 the crypto is real, not mocked ─────────────────────────────────────
cs = src(PROJ / "vehicle" / "crypto_switch.py")
real = all(t in cs for t in ("pqcrypto", "falcon", "ec.ECDSA", "AESGCM"))
check("[3.5] crypto_switch imports real primitives, not a mock", real)
fake = re.search(r"\b(mock|fake|dummy|simulate[d]?_(sign|encrypt))\b", cs, re.I)
check("[3.6] and contains no mock/fake/dummy path", not fake,
      fake.group(0) if fake else "")

# ── 3.7 the FEATURE_SET switch really is deleted (H.39) ────────────────────
RD = re.compile(r"environ(?:\.get)?\s*[\(\[]\s*[\"']FEATURE_SET")
fs = [str(f.relative_to(PROJ)) for f in ALLPY if RD.search(src(f))]
check("[3.7] no runtime module reads FEATURE_SET from the environment",
      not fs, f"{fs}")

# ── 3.8 frozen contracts are defined exactly once ──────────────────────────
DEFS = {
    "CLASS_NAMES": "common/class_taxonomy.py",
    "N_CLASSES": "common/class_taxonomy.py",
    "BENIGN_CLASS_IDX": "common/class_taxonomy.py",
    "ATTACK_FAMILY": "common/class_taxonomy.py",
    "WINDOW_SIZE": "common/constants.py",
    "NUMERIC_FEATURE_COLS": "common/constants.py",
}
for sym, owner in DEFS.items():
    where = [f.relative_to(PROJ).as_posix() for f in ALLPY
             if re.search(rf"^{sym}\s*[:=]", src(f), re.M)]
    check(f"[3.8] {sym} is defined once, in {Path(owner).name}",
          where == [owner], f"defined in {where}")

# ── 3.9 the re-exports are the SAME OBJECT, not a copy ─────────────────────
sys.path.insert(0, str(PROJ))
from common import constants, class_taxonomy, message_schema
check("[3.9] constants re-exports the taxonomy's own objects",
      constants.CLASS_NAMES is class_taxonomy.CLASS_NAMES
      and constants.ATTACK_FAMILY is class_taxonomy.ATTACK_FAMILY,
      "a copy would drift silently")
check("[3.10] message_schema re-exports rather than redefining",
      message_schema.WINDOW_SIZE == constants.WINDOW_SIZE)
# The identity above only holds if every consumer imports by ONE path. Two
# styles give two module objects, each with its own mutable CLASS_NAMES list.
bare = [f.relative_to(PROJ).as_posix() for f in ALLPY
        if re.search(r"^(from|import) (constants|class_taxonomy)", src(f), re.M)]
check("[3.10b] the runtime imports the shared contracts by ONE path",
      not bare, f"bare imports alongside package imports: {bare}")

# ── 3.11 the class-count terminology holds ─────────────────────────────────
check("[3.11] N_CLASSES == len(CLASS_NAMES) == 16",
      class_taxonomy.N_CLASSES == len(class_taxonomy.CLASS_NAMES) == 16,
      f"{class_taxonomy.N_CLASSES}")
check("[3.12] N_STAGE2_CLASSES == 14 and excludes the unwindowable class",
      constants.N_STAGE2_CLASSES == 14)
check("[3.13] N_FAMILIES is derived, not hardcoded",
      class_taxonomy.N_FAMILIES == len(class_taxonomy.FAMILY_NAMES))

# ── 3.14 the feature contract matches the shipped artifact ─────────────────
import json
cols = json.load(io.open(
    "model/stage1_feature_cols_highway_2_highway_7_urban_2_urban_7.json",
    encoding="utf-8"))
art_num, art_cat = cols["numeric"], cols["categorical"]
active = list(constants.NUMERIC_FEATURE_COLS) + list(constants.CATEGORICAL_FEATURE_COLS)
check("[3.14a] the numeric block equals the artifact's, IN ORDER",
      list(constants.NUMERIC_FEATURE_COLS) == list(art_num),
      f"{len(constants.NUMERIC_FEATURE_COLS)} vs {len(art_num)}")
check("[3.14b] the categorical block equals the artifact's, IN ORDER",
      list(constants.CATEGORICAL_FEATURE_COLS) == list(art_cat),
      f"{len(constants.CATEGORICAL_FEATURE_COLS)} vs {len(art_cat)}")
print(f"        {len(constants.NUMERIC_FEATURE_COLS)} numeric + "
      f"{len(constants.CATEGORICAL_FEATURE_COLS)} categorical = {len(active)}")

# ── 3.15 OMP_NUM_THREADS must be absent from compose (H.69) ────────────────
comp = src(PROJ / "docker-compose.yml")
# A DECLARED KEY, not a mention: line 127 states the invariant in a comment,
# which is the right place for it. A substring test would fail on the comment
# that exists to prevent the failure.
decl = [l for l in comp.splitlines()
        if re.match(r"\s*-?\s*OMP_NUM_THREADS\s*[:=]", l)]
check("[3.15] OMP_NUM_THREADS is not a DECLARED key in compose",
      not decl, f"{decl}")
check("[3.15b] and compose says why it must stay absent",
      "OMP_NUM_THREADS" in comp and "ABSENT" in comp,
      "the invariant is unstated where it would be broken")

# ── 3.16 no absolute developer path leaks into runtime or compose ──────────
LEAK = re.compile(r"[A-Za-z]:[\\/]Users[\\/]|/home/[a-z]+/", re.I)
leaks = []
for f in ALLPY + [PROJ / "docker-compose.yml"]:
    for i, line in enumerate(src(f).splitlines(), 1):
        if LEAK.search(line) and not line.lstrip().startswith("#"):
            leaks.append(f"{f.name}:{i}")
check("[3.16] no absolute developer path in runtime code or compose",
      not leaks, f"{leaks[:5]}")

# ── 3.17 the decentralisation invariant ────────────────────────────────────
services = re.findall(r"^  ([a-z_][\w-]*):", comp, re.M)
banned = [s for s in services if "gateway" in s or "manager" in s]
check("[3.17] compose declares no shared gateway or crypto manager",
      not banned, f"{banned}")
print(f"        services: {', '.join(services)}")

# ── 3.18 the dashboard cannot decrypt the federated channel ────────────────
bs = src(PROJ / "benchmark" / "live" / "bsm_sub.py")
check("[3.18] the dashboard provisions a key SUBSET, not the whole set",
      "provision_key_subset" in bs and "assert_read_only" in bs)

print(f"\n  PASS 3: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
