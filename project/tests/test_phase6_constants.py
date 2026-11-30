"""
test_phase6_constants.py — Validation for BUILD_PLAN.md Phase 6 (constants
consolidation).

Before this phase: FEATURE_COLS/N_FEATURES/WINDOW_SIZE/N_CLASSES/CLASS_NAMES/
BENIGN_CLASS_IDX were independently defined in BOTH common/constants.py and
common/message_schema.py — two "frozen contract" files with no single source
of truth, a real drift risk CLAUDE.md itself flagged. attack_types.py also
independently rebuilt CLASS_NAMES's reverse lookup from a copy imported from
constants.py.

After this phase:
  - CLASS_NAMES / N_CLASSES / BENIGN_CLASS_IDX are defined ONCE, in
    common/class_taxonomy.py (renamed from attack_types.py).
  - FEATURE_COLS / N_FEATURES / WINDOW_SIZE are defined ONCE, in
    common/constants.py.
  - common/constants.py and common/message_schema.py RE-EXPORT (import,
    never redefine) whichever of these they don't own, so every existing
    consumer's import statement keeps working unchanged.

Section 1: static AST scan — fails if any of the watched names is ever
           ASSIGNED (not imported) in more than one file under common/,
           vehicle/, attacker/, fl_server/. This is the actual drift-prevention
           check the requirements doc asks for.
Section 2: runtime identity check — every re-export is the SAME object as
           the canonical definition (proves it's an import, not a copy).
Section 3 (BUILD_PLAN.md Part D / Phase 10): NUMERIC_FEATURE_COLS /
           CATEGORICAL_FEATURE_COLS in common/constants.py (the runtime's
           copy) match BOTH training-side copies — ids_gbt_tcn/
           feature_engineering.py AND gbt-tcn_v1.ipynb's own embedded cell 6
           — byte-for-byte. These two have drifted from each other before.
Section 4: attack_types.py → class_taxonomy.py rename fully propagated
           (BUILD_PLAN.md Phase 6).

Run directly: python3 tests/test_phase6_constants.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["pass"] += 1
        print(f"  [PASS] {name}")
    else:
        RESULTS["fail"] += 1
        print(f"  [FAIL] {name} {detail}")


WATCHED_NAMES = {
    "FEATURE_COLS", "NUMERIC_FEATURE_COLS", "CATEGORICAL_FEATURE_COLS",
    "N_FEATURES", "WINDOW_SIZE", "STRIDE", "ROLLING_WINDOW",
    "N_CLASSES", "CLASS_NAMES", "BENIGN_CLASS_IDX",
    "STAGE2_CLASS_NAMES", "N_STAGE2_CLASSES", "SYBIL_CLASS_NAME", "N_ATTACK_CLASSES",
    # H.38 — the family map is a frozen contract now that the vehicle logs it.
    "ATTACK_FAMILY", "FAMILY_NAMES", "N_FAMILIES", "UNKNOWN_FAMILY",
}
SCAN_DIRS = ["common", "vehicle", "attacker", "fl_server"]


def _find_module_level_assignments(py_file: Path) -> set:
    """Return the set of WATCHED_NAMES this file ASSIGNS at module level
    (i.e. defines) — imports don't count, only `NAME = ...` / `NAME: T = ...`."""
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    found = set()
    for node in tree.body:   # module level only — not nested in functions/classes
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in WATCHED_NAMES:
                    found.add(target.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in WATCHED_NAMES:
                found.add(node.target.id)
    return found


def test_no_drift_static_scan():
    print("\n[1] Static AST scan — each watched constant assigned in exactly one file")
    definitions: dict[str, list[str]] = {name: [] for name in WATCHED_NAMES}

    for d in SCAN_DIRS:
        dir_path = PROJECT_ROOT / d
        if not dir_path.exists():
            continue
        for py_file in dir_path.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(PROJECT_ROOT)
            for name in _find_module_level_assignments(py_file):
                definitions[name].append(str(rel))

    for name, files in sorted(definitions.items()):
        check(f"'{name}' assigned in exactly one file",
              len(files) == 1,
              f"(assigned in {len(files)} files: {files})")
        if files:
            print(f"         -> defined in: {files[0]}")


def test_reexports_are_same_object():
    print("\n[2] Runtime identity — re-exports are imports, not copies")
    import common.class_taxonomy as ct
    import common.constants as const
    import common.message_schema as schema

    check("constants.CLASS_NAMES is class_taxonomy.CLASS_NAMES (same object)",
          const.CLASS_NAMES is ct.CLASS_NAMES)
    check("constants.N_CLASSES is class_taxonomy.N_CLASSES",
          const.N_CLASSES is ct.N_CLASSES)
    check("constants.BENIGN_CLASS_IDX is class_taxonomy.BENIGN_CLASS_IDX",
          const.BENIGN_CLASS_IDX is ct.BENIGN_CLASS_IDX)

    check("message_schema.CLASS_NAMES is constants.CLASS_NAMES (same object)",
          schema.CLASS_NAMES is const.CLASS_NAMES)
    check("message_schema.FEATURE_COLS is constants.FEATURE_COLS",
          schema.FEATURE_COLS is const.FEATURE_COLS)
    check("message_schema.N_FEATURES is constants.N_FEATURES",
          schema.N_FEATURES is const.N_FEATURES)
    check("message_schema.WINDOW_SIZE is constants.WINDOW_SIZE",
          schema.WINDOW_SIZE is const.WINDOW_SIZE)
    check("message_schema.N_CLASSES is constants.N_CLASSES",
          schema.N_CLASSES is const.N_CLASSES)
    check("message_schema.BENIGN_CLASS_IDX is constants.BENIGN_CLASS_IDX",
          schema.BENIGN_CLASS_IDX is const.BENIGN_CLASS_IDX)

    check("N_CLASSES derived correctly (== len(CLASS_NAMES) == 16)",
          const.N_CLASSES == len(const.CLASS_NAMES) == 16)
    # H.39: ONE feature set. The env switch is gone from the runtime, so this
    # is a flat 27 again — but N_FEATURES must still be DERIVED, never
    # hardcoded, which is what the len() comparison pins.
    check("N_FEATURES derived correctly (== len(FEATURE_COLS) == 27)",
          const.N_FEATURES == len(const.FEATURE_COLS) == 27,
          f"(got {const.N_FEATURES})")
    check("the runtime feature set is FROZEN — FEATURE_SET in the environment "
          "must NOT change it (H.39)",
          _feature_set_env_is_inert(), "(constants.py still reads the env)")
    check("N_STAGE2_CLASSES derived correctly (== len(STAGE2_CLASS_NAMES) == 14)",
          const.N_STAGE2_CLASSES == len(const.STAGE2_CLASS_NAMES) == 14)
    check("STAGE2_CLASS_NAMES excludes Benign and SYBIL_CLASS_NAME",
          const.CLASS_NAMES[const.BENIGN_CLASS_IDX] not in const.STAGE2_CLASS_NAMES
          and const.SYBIL_CLASS_NAME not in const.STAGE2_CLASS_NAMES)


def _feature_set_env_is_inert():
    """H.39: constants.py must not consult FEATURE_SET at all.

    Checked by RE-IMPORTING under the retired setting rather than by reading
    the source: a comment mentioning FEATURE_SET is fine, a read is not.
    """
    import os as _os, importlib, subprocess, sys as _sys
    code = ("import sys; sys.path.insert(0, %r); "
            "import common.constants as c; print(c.N_FEATURES)" % str(PROJECT_ROOT))
    env = dict(_os.environ, FEATURE_SET="v0")
    out = subprocess.run([_sys.executable, "-c", code], capture_output=True,
                         text=True, env=env)
    return out.stdout.strip().endswith("27")


def test_training_side_feature_parity():
    """BUILD_PLAN.md Part D / Phase 10: NUMERIC_FEATURE_COLS/CATEGORICAL_FEATURE_COLS
    are copied (not imported — the runtime and the Kaggle training environment
    are separate deployments with no shared import path) into common/constants.py
    from the TRAINING side. There are actually two training-side copies today
    (ids_gbt_tcn/feature_engineering.py, the standalone module, and
    gbt-tcn_v1.ipynb's own embedded cell 6) which have drifted from each other
    before (the notebook's relational-feature columns were added to the .py
    file without the notebook being updated to match, mid-Phase-8b) — so this
    checks the runtime copy against BOTH, not just one.
    """
    print("\n[3] Runtime feature-column lists match BOTH training-side copies")
    import ast
    import common.constants as const

    # H.39: NUMERIC_FEATURE_COLS is a plain 25-column LITERAL again (25
    # numeric + 2 categorical = 27 features total) — the env
    # switch is gone. So the three copies no longer share a selection rule to
    # compare; what must hold now is:
    #
    #   (a) the training side's v1 SELECTION reproduces the runtime literal
    #       exactly. This is the drift check that matters: training and runtime
    #       disagreeing is what silently produces garbage probabilities.
    #   (b) the training side can still build v0 — H.35's controlled comparison
    #       is only checkable if the old model is reproducible.
    #   (c) the runtime literal matches the SHIPPED ARTIFACTS. Previously this
    #       was enforced only inside a running container (ids_inference.py), so
    #       a mismatch was a Docker-run failure, not a test failure.
    #
    # The EXECUTED notebooks (gbt-tcn_v0/v1.ipynb) are deliberately NOT
    # rewritten to the new variable name: they are the record of what was
    # actually run on Kaggle, outputs and all. They are still checked, by
    # effective column list rather than by variable name.
    def _literals(tree_body, names):
        out = {}
        for node in tree_body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1                     and isinstance(node.targets[0], ast.Name)                     and node.targets[0].id in names:
                try:
                    out[node.targets[0].id] = ast.literal_eval(node.value)
                except ValueError:
                    pass          # computed, not a literal
        return out

    RUNTIME_NUMERIC = list(const.NUMERIC_FEATURE_COLS)
    RUNTIME_CAT = list(const.CATEGORICAL_FEATURE_COLS)

    # ── (a)+(b) the training module ─────────────────────────────────────────
    fe_path = PROJECT_ROOT / "ids_gbt_tcn" / "feature_engineering.py"
    if fe_path.exists():
        lit = _literals(ast.parse(fe_path.read_text(encoding="utf-8")).body,
                        ("_V0_NUMERIC_FEATURE_COLS", "V1_DROPPED_FEATURES",
                         "CATEGORICAL_FEATURE_COLS"))
        v0 = list(lit.get("_V0_NUMERIC_FEATURE_COLS", []))
        dropped = list(lit.get("V1_DROPPED_FEATURES", []))
        v1 = [c for c in v0 if c not in dropped]
        check("feature_engineering.py: its v1 selection reproduces the runtime "
              "list exactly", v1 == RUNTIME_NUMERIC,
              f"(training v1={len(v1)} cols, runtime={len(RUNTIME_NUMERIC)})")
        check("feature_engineering.py: CATEGORICAL_FEATURE_COLS matches",
              list(lit.get("CATEGORICAL_FEATURE_COLS", [])) == RUNTIME_CAT)
        check("feature_engineering.py: v0 is still reproducible (H.35's "
              "controlled comparison depends on it)",
              len(v0) == 31 and all(c in v0 for c in dropped), f"(v0={len(v0)})")
        check("feature_engineering.py: the knob is TRAIN_FEATURE_SET, NOT "
              "FEATURE_SET — a training export must not reach a container",
              "TRAIN_FEATURE_SET" in fe_path.read_text(encoding="utf-8")
              and 'environ.get("FEATURE_SET"' not in fe_path.read_text(encoding="utf-8"))
        check("constants.py no longer defines a v0 list at all (H.39)",
              "_V0_NUMERIC_FEATURE_COLS" not in
              (PROJECT_ROOT / "common" / "constants.py").read_text(encoding="utf-8"))
    else:
        check("ids_gbt_tcn/feature_engineering.py exists", False, "(not found)")

    # ── executed notebooks: effective list, not variable name ───────────────
    import json as _json
    for nb_name in ("gbt-tcn_v1.ipynb",):
        nb_path = PROJECT_ROOT / nb_name
        if not nb_path.exists():
            check(f"{nb_name} exists", False, "(not found)")
            continue
        nb = _json.loads(nb_path.read_text(encoding="utf-8"))
        src = None
        for cell in nb["cells"]:
            if cell["cell_type"] == "code" and                     "_V0_NUMERIC_FEATURE_COLS = [" in "".join(cell["source"]):
                src = "".join(cell["source"])
                break
        if src is None:
            check(f"{nb_name}: feature-set cell found", False)
            continue
        lit = _literals(ast.parse(src).body,
                        ("_V0_NUMERIC_FEATURE_COLS", "V1_DROPPED_FEATURES",
                         "CATEGORICAL_FEATURE_COLS"))
        nb_v1 = [c for c in lit.get("_V0_NUMERIC_FEATURE_COLS", [])
                 if c not in lit.get("V1_DROPPED_FEATURES", [])]
        check(f"{nb_name}: the v1 columns it TRAINED ON are the runtime list "
              f"(checked by effective list — the executed notebook keeps the "
              f"old variable name on purpose, it is a record)",
              nb_v1 == RUNTIME_NUMERIC,
              f"(notebook v1={len(nb_v1)} cols)")

    # ── (c) the shipped artifacts ───────────────────────────────────────────
    import glob as _glob
    shipped = sorted(_glob.glob(str(PROJECT_ROOT / "model" /
                                    "stage1_feature_cols_*.json")))
    if shipped:
        s = _json.loads(Path(shipped[0]).read_text(encoding="utf-8"))
        check("SHIPPED model artifacts match the runtime feature contract — "
              "previously only enforced inside a running container",
              s.get("numeric") == RUNTIME_NUMERIC
              and s.get("categorical") == RUNTIME_CAT,
              f"(shipped {len(s.get('numeric', []))}+{len(s.get('categorical', []))}, "
              f"runtime {len(RUNTIME_NUMERIC)}+{len(RUNTIME_CAT)})")
    else:
        check("model/stage1_feature_cols_*.json present", False, "(none found)")

    check("V1 keeps the receiver's OWN state (receiver_spd/acl/hed) — "
          "removing it would make every FL client's update identical (H.29)",
          all(c in RUNTIME_NUMERIC
              for c in ("receiver_spd", "receiver_acl", "receiver_hed")))
    check("V1 drops every sender-x-receiver and receiver-absolute column",
          not any(c in RUNTIME_NUMERIC for c in const.V1_DROPPED_FEATURES))


def test_attack_family_single_definition():
    """H.38: ATTACK_FAMILY is a FROZEN CONTRACT in class_taxonomy.py.

    The vehicle logs the family at source, so a second copy anywhere would let
    runtime and analysis disagree about what family a class belongs to — the
    exact drift this file exists to prevent for CLASS_NAMES and FEATURE_COLS.
    """
    print("\n[6] ATTACK_FAMILY is defined exactly once and fully covers the taxonomy")
    import ast
    from common.class_taxonomy import (ATTACK_FAMILY, FAMILY_NAMES, N_FAMILIES,
                                       CLASS_NAMES, family_of, UNKNOWN_FAMILY)

    check("every CLASS_NAMES entry has a family",
          all(c in ATTACK_FAMILY for c in CLASS_NAMES),
          f"unmapped: {[c for c in CLASS_NAMES if c not in ATTACK_FAMILY]}")
    check("no family is declared for a class that does not exist",
          all(c in CLASS_NAMES for c in ATTACK_FAMILY),
          f"extra: {[c for c in ATTACK_FAMILY if c not in CLASS_NAMES]}")
    check(f"N_FAMILIES derived, not hardcoded (== {N_FAMILIES} attack families)",
          N_FAMILIES == len(FAMILY_NAMES) == len(
              {f for c, f in ATTACK_FAMILY.items() if c != "Benign"}))
    check("Benign is its own family, never grouped with an attack",
          ATTACK_FAMILY["Benign"] == "Benign" and "Benign" not in FAMILY_NAMES)
    check("family_of() falls back rather than raising on an unknown subtype "
          "(a short window yields 'unknown' and must not lose the verdict)",
          family_of("unknown") == UNKNOWN_FAMILY
          and family_of("no_such_class") == UNKNOWN_FAMILY)

    # No second definition anywhere. benchmark_ids.py must IMPORT it.
    for rel in ("benchmark/benchmark_ids.py",):
        path = PROJECT_ROOT / rel
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        literal = [n for n in tree.body
                   if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id in ("FLTP_FAMILY", "ATTACK_FAMILY")
                   and isinstance(n.value, ast.Dict)]
        check(f"{rel}: no second literal family map (must import it)",
              not literal,
              "(found a dict literal — this is the drift the contract forbids)")
    import benchmark.benchmark_ids as bi
    check("benchmark_ids.FLTP_FAMILY IS the taxonomy object, not a copy",
          bi.FLTP_FAMILY is ATTACK_FAMILY)


def test_old_file_removed_and_consumers_updated():
    print("\n[4] attack_types.py rename fully propagated")
    check("common/attack_types.py no longer exists",
          not (PROJECT_ROOT / "common" / "attack_types.py").exists())
    check("common/class_taxonomy.py exists",
          (PROJECT_ROOT / "common" / "class_taxonomy.py").exists())

    # The rename check that still matters everywhere: nothing may import the
    # old module name.
    for consumer in ["attacker/generator.py", "attacker/attacker.py"]:
        src = (PROJECT_ROOT / consumer).read_text(encoding="utf-8")
        check(f"{consumer}: no leftover 'common.attack_types' import",
              "common.attack_types" not in src)

    # BUILD_PLAN.md Part D / Phase 10 item 6: attacker/generator.py still
    # imports the taxonomy directly (it derives ATTACK_CLASS_NAMES from
    # CLASS_NAMES). attacker/attacker.py no longer does — the retired
    # NETWORK_ATTACK_MODES/ATTACK_MODE_INTERVALS imports were deleted with the
    # synthetic generator, and it now takes ATTACK_CLASS_NAMES from
    # generator.py instead. So assert the taxonomy is reachable, not that
    # every file imports it directly.
    gen_src = (PROJECT_ROOT / "attacker" / "generator.py").read_text(encoding="utf-8")
    check("attacker/generator.py: imports from common.class_taxonomy",
          "common.class_taxonomy" in gen_src)
    atk_src = (PROJECT_ROOT / "attacker" / "attacker.py").read_text(encoding="utf-8")
    check("attacker/attacker.py: sources attack class names from generator.py "
          "(which sources them from common.class_taxonomy)",
          "ATTACK_CLASS_NAMES" in atk_src)
    check("attacker/attacker.py: retired ATTACK_MODE_* taxonomy imports are gone",
          "NETWORK_ATTACK_MODES" not in atk_src.split("# BUILD_PLAN")[0]
          and "from common.class_taxonomy   import" not in atk_src)


def main():
    test_no_drift_static_scan()
    test_reexports_are_same_object()
    test_training_side_feature_parity()
    test_attack_family_single_definition()
    test_old_file_removed_and_consumers_updated()

    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\n{'='*60}\n{RESULTS['pass']}/{total} checks passed\n{'='*60}")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    main()
