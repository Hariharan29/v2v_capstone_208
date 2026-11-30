#!/usr/bin/env python3
"""
test_phase47_host_env.py — the host tooling must match what the images run
==========================================================================
H.97. The sweep machine could not run `benchmark_crypto.py` at all:

    ImportError: cannot import name 'falcon_512' from 'pqcrypto.sign'

The cause was not the code. The three container images pin their dependencies
and **the host had no requirements file whatsoever**, so its venv drifted to a
pqcrypto whose module names differ. Three declarations, zero for the host — the
same "wrong copy silently wins" shape this project has recorded twelve times,
with a new variant: the copy that was missing entirely.

WHY EQUALITY MATTERS, not merely "it imports". The host tooling MEASURES the
primitives the containers RUN. A host on a different pqcrypto produces a
latency for a library this system does not ship — a number that looks valid,
carries an [M] tag, and describes something else. That is worse than a crash,
and a crash is what `benchmark_crypto._check_crypto_env()` now produces instead.

  [1] a host-side requirements file EXISTS at all
  [2] every crypto pin in it equals the pin in all three image requirements
  [3] benchmark_crypto.py's PINNED_PQCRYPTO agrees with those files
  [4] the guard refuses rather than falling back to another version
  [5] if the crypto stack IS installed here, it is the pinned one

Run: python3 tests/test_phase47_host_env.py
"""
from __future__ import annotations

import io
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


IMAGE_REQS = ["vehicle/requirements.txt", "attacker/requirements.txt",
              "fl_server/requirements.txt"]
HOST_REQ = "benchmark/requirements.txt"
CRYPTO_PKGS = ("pqcrypto", "cryptography", "PyNaCl")


def _pins(path: Path) -> dict[str, str]:
    """package -> full version specifier, for the crypto packages only."""
    out = {}
    if not path.exists():
        return out
    for line in io.open(path, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if not line:
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*([<>=!~].*)?$", line)
        if not m:
            continue
        name, spec = m.group(1), (m.group(2) or "").replace(" ", "")
        for pkg in CRYPTO_PKGS:
            if name.lower() == pkg.lower():
                out[pkg] = spec
    return out


def test_host_requirements_exists():
    print("\n[1] a host-side requirements file exists")
    p = ROOT / HOST_REQ
    check(f"{HOST_REQ} exists", p.exists(),
          "the host venv is undeclared — this is what broke the sweep machine")


def test_crypto_pins_match_the_images():
    print("\n[2] host crypto pins equal the image pins")
    host = _pins(ROOT / HOST_REQ)
    check("host declares all three crypto packages",
          set(host) == set(CRYPTO_PKGS),
          f"declared: {sorted(host)}")
    for req in IMAGE_REQS:
        img = _pins(ROOT / req)
        if not img:
            continue
        for pkg, spec in img.items():
            check(f"{pkg}: {HOST_REQ} == {req}",
                  host.get(pkg) == spec,
                  f"host {host.get(pkg)!r} vs image {spec!r}")


def test_code_agrees_with_the_files():
    print("\n[3] benchmark_crypto.PINNED_PQCRYPTO agrees with the files")
    import benchmark_crypto as BC
    host = _pins(ROOT / HOST_REQ)
    check("the constant is set", bool(getattr(BC, "PINNED_PQCRYPTO", None)))
    check("constant matches benchmark/requirements.txt",
          host.get("pqcrypto") == f"=={BC.PINNED_PQCRYPTO}",
          f"{host.get('pqcrypto')!r} vs =={BC.PINNED_PQCRYPTO}")
    for req in IMAGE_REQS:
        img = _pins(ROOT / req)
        if "pqcrypto" in img:
            check(f"constant matches {req}",
                  img["pqcrypto"] == f"=={BC.PINNED_PQCRYPTO}",
                  f"{img['pqcrypto']!r} vs =={BC.PINNED_PQCRYPTO}")


def _code_only(path: Path) -> str:
    """Source with docstrings, string literals and comments removed.

    The first version of the check below scanned raw text and failed on the
    guard's own docstring, which NAMES the alternative spellings in order to say
    they are deliberately not supported. A rule about what the CODE does has to
    read the code.
    """
    import ast
    src = io.open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            node.value = ""
    return ast.unparse(tree)


def test_the_guard_refuses_rather_than_adapting():
    print("\n[4] the guard REFUSES a wrong version, never adapts to it")
    path = ROOT / "benchmark/benchmark_crypto.py"
    src = io.open(path, encoding="utf-8").read()
    code = _code_only(path)
    check("a version check exists", "PINNED_PQCRYPTO" in code)
    check("it exits rather than continuing",
          re.search(r"sys\.exit\(2\)", code) is not None,
          "a wrong-version host must not be able to emit a number")
    # The anti-requirement, checked against CODE only. Probing alternative
    # module names would let the host benchmark a library the containers do not
    # run — and would look like a helpful fix while doing it.
    check("no alternative module spellings are imported",
          not re.search(r"falcon512|falconpadded|kyber\d", code),
          "tolerating another naming scheme would measure the wrong library")
    check("no ImportError is swallowed around a pqcrypto import",
          not re.search(r"except\s+ImportError[^\n]*:\s*\n(?:[^\n]*\n){0,3}?"
                        r"[^\n]*(?:import\s+pqcrypto|from\s+pqcrypto)", code),
          "a fallback import would defeat the guard")
    check("the failure names the fix",
          "pip install -r benchmark/requirements.txt" in src)


def test_installed_stack_if_present():
    print("\n[5] the installed stack here, if any, is the pinned one")
    try:
        import importlib.metadata as md
        have = md.version("pqcrypto")
    except Exception:
        print("  SKIP  pqcrypto not installed on this host — nothing to check")
        R["p"] += 1
        return
    import benchmark_crypto as BC
    check(f"installed pqcrypto {have} == pinned {BC.PINNED_PQCRYPTO}",
          have == BC.PINNED_PQCRYPTO,
          "this host cannot produce a comparable crypto measurement")
    import importlib
    for modname in ("pqcrypto.kem.ml_kem_768", "pqcrypto.kem.ml_kem_1024",
                    "pqcrypto.sign.falcon_512", "pqcrypto.sign.falcon_1024"):
        try:
            importlib.import_module(modname)
            ok, why = True, ""
        except ImportError as e:
            ok, why = False, str(e)
        check(f"{modname} imports", ok, why)


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase47_host_env.py")
    print("=" * 74)
    test_host_requirements_exists()
    test_crypto_pins_match_the_images()
    test_code_agrees_with_the_files()
    test_the_guard_refuses_rather_than_adapting()
    test_installed_stack_if_present()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
