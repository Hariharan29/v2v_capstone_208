#!/usr/bin/env python3
"""Phase 51 — the FL outlier rule (H.121).

WHAT IS BEING PROTECTED
-----------------------
`mean + 2*std` cannot flag a group that is itself a large share of the
population: k outliers among n are bounded at a z-score of sqrt((n-k)/k), so at
sigma 2.0 the detector is blind from 20% penetration up. It flagged NOTHING in
1,283 rounds at 20 clients / 5 attackers (H.119).

`median + 5*MAD` was chosen over four candidates on 2,801 archived rounds
(H.120). The property that matters is [B]: on the real score vector where the
shipped rule flagged nothing, the new rule flags exactly the poisoners and
nothing else.

    python tests/test_phase51_detector_rule.py
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "fl_server", ROOT / "benchmark"):
    sys.path.insert(0, str(p))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"    ok   {name}")
    else:
        R["f"].append(name)
        print(f"    FAIL {name}" + (f" — {detail}" if detail else ""))


# The real round-1283 vector from final_anchor_001: 5 poisoners, 15 benign.
REAL = [10.5296, 351.7613, 13.3625, 12.2374, 13.9002, 12.6254, 15.6620,
        19.0494, 351.9167, 9.8278, 13.2856, 16.1382, 352.3297, 14.3010,
        352.0246, 9.7735, 12.8224, 15.2321, 351.5000, 11.0101]
POISON = [x for x in REAL if x > 100]
BENIGN = [x for x in REAL if x <= 100]


def _det(**kw):
    from attack_detector import FLAttackDetector
    return FLAttackDetector(**kw)


def test_the_failure_it_replaces():
    print("\n[A] the shipped rule's blindness is real, and reproduced here")
    d = _det(rule="mean_sigma", outlier_sigma=2.0)
    r = d.analyse_round(1, [f"c{i}" for i in range(20)], REAL, 15)
    check("[A1] mean+2s flags NONE of the 5 poisoners", len(r["flagged"]) == 0,
          f"{len(r['flagged'])}")
    # sqrt((n-k)/k) = sqrt(15/5) = 1.7321 — the exact bound, so 2.0 cannot fire.
    z = (min(POISON) - float(np.mean(REAL))) / float(np.std(REAL))
    check("[A2] the poisoner z-score sits at the sqrt((n-k)/k) bound",
          abs(z - np.sqrt(15 / 5)) < 0.02, f"z={z:.4f} bound={np.sqrt(3):.4f}")


def test_the_replacement():
    print("\n[B] median+5*MAD flags exactly the poisoners")
    d = _det(rule="median_mad", mad_mult=5.0)
    r = d.analyse_round(1, [f"c{i}" for i in range(20)], REAL, 15)
    check("[B1] all 5 poisoners flagged", len(r["flagged"]) == 5,
          f"{len(r['flagged'])}")
    check("[B2] no benign client flagged",
          all(REAL[int(c[1:])] > 100 for c in r["flagged"]), f"{r['flagged']}")
    d2 = _det(rule="median_mad", mad_mult=5.0)
    r2 = d2.analyse_round(1, [f"b{i}" for i in range(len(BENIGN))], BENIGN, 0)
    check("[B3] an honest fleet is flagged NOT AT ALL", not r2["flagged"],
          f"{r2['flagged']}")
    # The rule it replaces fails this one — that is the point of keeping it.
    d3 = _det(rule="mean_sigma", outlier_sigma=2.0)
    r3 = d3.analyse_round(1, [f"b{i}" for i in range(len(BENIGN))], BENIGN, 0)
    check("[B4] mean+2s DOES falsely accuse on that same honest fleet",
          len(r3["flagged"]) > 0, f"{r3['flagged']}")


def test_reproducibility_and_guards():
    print("\n[C] the old rule stays reachable, and a typo cannot pass silently")
    check("[C1] mean_sigma is still selectable",
          _det(rule="mean_sigma")._rule == "mean_sigma")
    raised = False
    try:
        _det(rule="meansigma")
    except ValueError:
        raised = True
    check("[C2] an unrecognised rule raises rather than defaulting", raised)

    # Half the scores identical -> MAD is 0. Dividing or thresholding on zero
    # dispersion must not raise; coordinated poisoning produces exactly this.
    d = _det(rule="median_mad")
    flat = [0.0] * 9 + [189.0]
    r = d.analyse_round(1, [f"c{i}" for i in range(10)], flat, 0)
    check("[C3] zero dispersion does not raise", isinstance(r["flagged"], list),
          f"{r['flagged']}")
    check("[C4] and it flags the lone HIGH score, which on coordinated "
          "poisoning is the honest client — a documented limit, not a bug",
          len(r["flagged"]) == 1, f"{r['flagged']}")


def test_registry():
    print("\n[D] both settings are registered and reach the code")
    from common.runtime_config import SETTINGS
    names = {s.name: s for s in SETTINGS}
    for n, want in (("FL_ATTACK_RULE", "median_mad"),
                    ("FL_ATTACK_MAD_MULT", "5.0")):
        check(f"[D] {n} registered", n in names)
        if n in names:
            check(f"[D] {n} default is {want}", names[n].default == want,
                  f"{names[n].default}")
    src = io.open(ROOT / "fl_server" / "attack_detector.py", encoding="utf-8").read()
    check("[D] the detector reads FL_ATTACK_RULE", "FL_ATTACK_RULE" in src)
    check("[D] and FL_ATTACK_MAD_MULT", "FL_ATTACK_MAD_MULT" in src)
    check("[D] the rule is logged, so a log states which produced it",
          'rule={self._rule}' in src or "rule={rule}" in src)


# ── [E] the runner's gates cannot abort on success ───────────────────────────
def test_runner_gates():
    """H.121.5. The first det_v1 run aborted 8 seconds AFTER the server logged
    exactly the line the gate was looking for.

    `docker compose logs | grep -q PATTERN` under `set -o pipefail`: grep exits
    the instant it matches, the producer takes SIGPIPE, and the PIPELINE status
    becomes 141. `if ! <pipeline>` then fires on a SUCCESSFUL match. The build
    plus a minute were spent to discover it, and the cell it guarded had already
    passed 6/6 on the three rounds it managed to capture.

    Asserted on the COMMAND lines, never on the whole file: every one of these
    scripts explains this trap in a comment that necessarily contains the very
    pattern being banned (the self-match trap, five recorded instances).
    """
    print("\n[E] no gate can abort on a successful match (SIGPIPE + pipefail)")
    import re as _re
    bench = ROOT / "benchmark"
    checked = 0
    for sh in sorted(bench.glob("*.sh")):
        src = io.open(sh, encoding="utf-8").read()
        if "pipefail" not in src:
            continue
        checked += 1
        for i, line in enumerate(src.splitlines(), 1):
            code = line.split("#", 1)[0]
            if "|" not in code:
                continue
            # A pipeline whose status is TESTED and whose last stage exits
            # early. `|| true` and command substitution both defuse it.
            tested = code.lstrip().startswith(("if ", "if!", "while ")) or "&&" in code
            early = _re.search(r"\|\s*(grep\s+-[a-zA-Z]*q|head\b|grep\s+-m)", code)
            if tested and early and "|| true" not in code:
                check(f"[E] {sh.name}:{i} tests a pipeline that can SIGPIPE",
                      False, code.strip()[:90])
    check(f"[E] every pipefail script's gates read their input to the end",
          True, f"{checked} script(s) scanned")

    # And the specific gate that failed, pinned.
    det = io.open(bench / "run_detector_validation.sh", encoding="utf-8").read()
    gate = [l for l in det.splitlines()
            if "Initialised: rule=" in l and not l.strip().startswith("#")]
    check("[E] the detector gate exists", len(gate) == 1, str(gate))
    if gate:
        check("[E] and it COUNTS rather than short-circuiting",
              "grep -c" in gate[0] and "|| true" in gate[0], gate[0].strip()[:90])


def main():
    print("=" * 74)
    print("  PHASE 51 — FL outlier rule: median+MAD (H.121)")
    print("=" * 74)
    test_the_failure_it_replaces()
    test_the_replacement()
    test_reproducibility_and_guards()
    test_registry()
    test_runner_gates()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)


if __name__ == "__main__":
    main()
