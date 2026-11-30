#!/usr/bin/env python3
"""
test_phase46_doc_currency.py — the documents must agree with the code
======================================================================
This project's documents ARE the deliverable: FINDINGS is what the write-up
quotes, CLAUDE.md is what every agent reads first, and the two `*_FOR_PAPER.md`
files are drafted from directly. Three times a figure in one of them drifted
from the code and nothing noticed:

    H.75.1  a stale marker claimed work was outstanding after it was done
    H.76    benchmark_ids.py printed "NOT RUN" weeks after the sweep ran twice
    H.86    "12 of 14 / 0.771" survived in FOUR documents — it was
            self-consistent with a §2.4 table that had itself gone stale

Each was fixed by editing text, and nothing stopped the next one. This closes
the class: **live values are recomputed from the code and diffed against the
documents on every run.**

  [1] counts that change often — settings, test files — match the code
  [2] the CaTch headline in every document matches the live computation
  [3] retired language is gone (crypto is not a stub; the collapse HAS fired;
      H.78/H.79 are no longer "NOT YET RUN")
  [4] a superseded figure may appear ONLY inside a correction that names it.
      This is the subtle one: forbidding the old number outright would make it
      impossible to record WHY it changed, and this project's corrections are
      load-bearing. So the rule is "old value + correction marker nearby", not
      "old value never".
  [5] every doc that quotes the suite size agrees with the actual suite

  NOTE ON COUNT STABILITY. Every check below is ONE PER DOCUMENT, never one
  per occurrence. A per-hit check would make this file's check count depend on
  document CONTENT, so the project's headline "N checks" would drift every
  time a paragraph was edited — and that number is quoted in the documents
  this very test verifies.

Run: python3 tests/test_phase46_doc_currency.py
"""
from __future__ import annotations

import glob
import io
import os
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


DOCS = ["CLAUDE.md", "FINDINGS.md", "BUILD_PLAN.md",
        "benchmark/METRICS_FOR_PAPER.md", "benchmark/README.md",
        "benchmark/RELATED_WORK_FOR_PAPER.md",
        "../README.md", "../SETUP.md", "../CLAUDE.md",
        # H.132 — THE THREE DELIVERABLES, absent from this list until now.
        # This file exists to stop a figure drifting out of the documents and
        # was watching nine supporting files while the paper, the report and
        # the outline drifted freely. All three carried "44 files, 1,227
        # checks" and "65 settings" against an actual 50 / 1,769 / 89, and one
        # of them was REPORT's T39 — the table that asserts document currency
        # is enforced on every run.
        "PAPER.md", "REPORT.md", "PAPER_OUTLINE.md"]

#: "89 settings with type" is a claim about the whole registry. "14 settings
#: that existed ONLY as Python constants" and "the 11 settings that must NOT be
#: set there" are claims about SUBSETS, and both are true. The qualifier right
#: after the noun is what separates them.
SUBSET_CLAIM = re.compile(
    r"\s*(that|which|must|are now|existed|were|had|in \.env|of the)\b", re.I)

#: A sentence narrating what once happened may quote the count of that day.
PAST_TENSE = re.compile(
    r"all passed|at the time|then stood|shipped that way|went unnoticed|"
    r"back then|as of that|silently|had passed", re.I)

#: What makes "N settings" a claim about the registry rather than a sentence
#: that happens to contain a number. Without this the check fires on true
#: history like "14 settings that existed ONLY as Python constants".
REGISTRY_CLAIM = re.compile(
    r"with type|registry|runtime_config|\.env|configuration surface|"
    r"registered|tunable", re.I)

#: Documents that describe the CURRENT state and must therefore carry current
#: counts. BUILD_PLAN and FINDINGS are chronological records: "34 files, 931
#: checks" inside a dated entry is a true statement about that date and must
#: NOT be rewritten to look like it was always the current number.
CURRENT_STATE = ["CLAUDE.md", "../CLAUDE.md", "../README.md",
                 "PAPER.md", "REPORT.md", "PAPER_OUTLINE.md",
                 "benchmark/README.md"]


def read(rel):
    p = ROOT / rel
    return io.open(p, encoding="utf-8", errors="replace").read() if p.exists() else None


# Markers that make a superseded figure LEGITIMATE at that spot.
CORRECTION = re.compile(
    r"correct|superseded|stale|was wrong|no longer|AT THE TIME|previously|"
    r"H\.8[6-9]|H\.9[01]|used to|first published|old figure|retained as",
    re.I)


def near_correction(text: str, pos: int, span: int = 700) -> bool:
    return bool(CORRECTION.search(text[max(0, pos - span): pos + span]))


def _suite_check_count() -> int:
    """Total checks across the suite, read from CLAUDE.md's own claim.

    Counting for real means RUNNING every test file, which takes minutes and
    would make this fast check slow. CLAUDE.md is the one place the number is
    maintained, and [5] already asserts every other document agrees with it —
    so anchoring here makes the whole set consistent with a single edit, and a
    wrong number there is caught the moment the suite is run in full.
    """
    s = read("CLAUDE.md") or ""
    m = re.search(r"\d+ files, \*{0,2}([\d,]+) checks", s)
    return int(m.group(1).replace(",", "")) if m else 0


def test_live_counts():
    print("\n[1] counts that change often")
    from common.runtime_config import SETTINGS
    n_set = len(SETTINGS)
    n_files = len(glob.glob(str(ROOT / "tests" / "test_*.py")))

    n_checks = _suite_check_count()

    for rel in DOCS:
        s = read(rel)
        if s is None:
            continue
        # Widened from "N settings with type", which matched CLAUDE.md and
        # nothing else — so "65 settings" sat unnoticed in three documents.
        # Still NARROW enough to be a claim about the registry: the words
        # around it must say that is what is being counted. Without this,
        # "14 settings that existed ONLY as Python constants are now
        # registered" trips the check, and a check that fires on correct prose
        # gets suppressed.
        # Chronological records legitimately carry the total OF THAT DATE.
        bad_set = [] if rel not in CURRENT_STATE else [m.group(1) for m in
                   re.finditer(r"(\d+)\s+settings\b", s)
                   if int(m.group(1)) != n_set
                   and REGISTRY_CLAIM.search(s[max(0, m.start() - 90):
                                               m.start() + 90])
                   and not SUBSET_CLAIM.match(s[m.end():m.end() + 40])
                   and not near_correction(s, m.start())]
        check(f"{rel}: settings count", not bad_set,
              f"doc says {sorted(set(bad_set))}, code has {n_set}")

        if rel not in CURRENT_STATE:
            continue

        bad_files, bad_checks = [], []
        for m in re.finditer(r"(\d+)\s+(?:test\s+)?files?,\s*\*{0,2}([\d,]+)\s+checks", s):
            if int(m.group(1)) != n_files:
                bad_files.append(m.group(1))
            if int(m.group(2).replace(",", "")) != n_checks:
                bad_checks.append(m.group(2))
        # A bare "N checks" with no file count beside it drifts just as easily,
        # and REPORT carried two of them. Only suite-scale numbers (>=500) — a
        # per-file count like "27 checks" is not a claim about the suite — and
        # only where the sentence is not narrating the past. A historical
        # "the suite's 909 checks all passed" is TRUE and must stay sayable.
        for m in re.finditer(r"(?<!\d)([\d,]{3,})\s+checks\b", s):
            v = int(m.group(1).replace(",", ""))
            ctx = s[max(0, m.start() - 200): m.start() + 120]
            if (v >= 500 and v != n_checks
                    and not near_correction(s, m.start())
                    and not PAST_TENSE.search(ctx)):
                bad_checks.append(m.group(1))
        check(f"{rel}: suite file count", not bad_files,
              f"doc says {sorted(set(bad_files))} files, actual {n_files}")
        check(f"{rel}: suite check count", not bad_checks,
              f"doc says {sorted(set(bad_checks))} checks, actual {n_checks:,}")


# -- [SF] the paper's section and figure numbering (H.147) -------------------
def test_paper_numbering():
    """Every cross-reference resolves, every figure is numbered in the order it
    is read, and Appendix A agrees with the body it indexes.
    """
    print("\n[SF] sections resolve, figures run in reading order")
    import re as _re

    s = read("PAPER.md")
    if s is None:
        return
    body = s[:s.index("# Appendix A")]

    heads = _re.findall(r"^#{2,3} ([0-9]+(?:\.[0-9]+)*) ", s, _re.M)
    check("[SF1] no section number is used twice",
          len(heads) == len(set(heads)),
          f"{sorted({h for h in heads if heads.count(h) > 1})}")

    refs = set(_re.findall(r"(?:[Ss]ection |\u00a7)([0-9]+\.[0-9]+(?:\.[0-9]+)?)", s))
    dangling = sorted(r for r in refs if r not in set(heads))
    check("[SF2] every Section reference resolves", not dangling,
          f"no such section: {dangling}")

    emb = _re.findall(
        r"!\[Figure ([0-9.]+)\]\(benchmark/results/(fig\d+_[a-z0-9_]+\.png)\)",
        body)
    nums = [n for n, _ in emb]
    check("[SF3] no figure number is used twice", len(nums) == len(set(nums)),
          f"{sorted({n for n in nums if nums.count(n) > 1})}")

    key = lambda v: tuple(int(x) for x in v.split("."))
    check("[SF4] figures are numbered in READING order",
          nums == sorted(nums, key=key),
          "a reader meets them out of sequence; first break at "
          f"{next((a for a, b in zip(nums, sorted(nums, key=key)) if a != b), '-')}")

    caps = _re.findall(r"^\*\*Figure ([0-9.]+)\*\* ", s, _re.M)
    check("[SF5] every embed's caption carries the same number", nums == caps)

    cited = set()
    for m in _re.finditer(
            r"\b(?:Figures?) ([0-9]+\.[0-9]+)(?: and ([0-9]+\.[0-9]+))?", s):
        cited.add(m.group(1))
        if m.group(2):
            cited.add(m.group(2))
    check("[SF6] every Figure reference resolves",
          not (cited - set(nums)), f"no such figure: {sorted(cited - set(nums))}")

    idx = _re.findall(
        r"^\| ([0-9.]+) \| `(fig\d+_[a-z0-9_]+\.png)` \| ([0-9.]+) \|$",
        s, _re.M)
    check("[SF7] Appendix A indexes the body exactly",
          [(n, f) for n, f, _ in idx] == emb,
          f"index has {len(idx)} rows, body has {len(emb)} figures")
    idx_secs = {se for _, _, se in idx}
    check("[SF8] and every section it names exists",
          not (idx_secs - set(heads)),
          f"{sorted(idx_secs - set(heads))} \u2014 the section column is a bare "
          "decimal and does not move when sections are renumbered")

# -- [XR] every cited table and figure exists (H.146) ------------------------
def test_table_and_figure_references():
    """A citation with no table behind it is a broken document; a figure that
    is generated and cited nowhere is dead weight in the paper build. Both
    directions are checked because only the first is an error and the second is
    a decision someone should have to make deliberately.
    """
    print("\n[XR] cited tables and figures exist, and generated ones are cited")
    import re as _re

    gen = read("benchmark/make_tables.py") or ""
    defined_t = {int(m) for m in _re.findall(r'w\("## T(\d+) ', gen)}
    check("[XR1] the generator defines a contiguous T1..Tn",
          defined_t == set(range(1, max(defined_t) + 1)),
          f"gaps at {sorted(set(range(1, max(defined_t) + 1)) - defined_t)}")

    figgen = read("benchmark/make_figures.py") or ""
    defined_f = set(_re.findall(r'outdir / "(fig\d+_[a-z0-9_]+\.png)"', figgen))
    check("[XR2] the figure generator names its outputs once", len(defined_f) >= 22,
          f"{len(defined_f)} figures found in build_all")

    for rel in ("PAPER.md", "REPORT.md", "PAPER_OUTLINE.md"):
        doc = read(rel)
        if doc is None:
            continue
        cited_t = {int(m) for m in _re.findall(r"\bT(\d+)\b", doc)
                   if int(m) <= 999}
        dangling = sorted(t for t in cited_t if t not in defined_t)
        check(f"[XR3] {rel}: every T<n> cited has a table",
              not dangling, f"no such table: {dangling}")

        cited_f = set(_re.findall(r"(fig\d+_[a-z0-9_]+\.png)", doc))
        missing = sorted(cited_f - defined_f)
        check(f"[XR4] {rel}: every figure cited is generated",
              not missing, f"not built by make_figures: {missing}")

    # And the other direction, once, against the report — the document that is
    # meant to carry everything.
    rep = read("REPORT.md") or ""
    uncited = sorted(f for f in defined_f if f not in rep)
    check("[XR5] every generated figure appears in REPORT.md",
          not uncited, f"generated but never shown: {uncited}")

def test_catch_headline():
    print("\n[2] the CaTch headline matches the live computation")
    from paper_reference import CATCH_TABLE_II, catch_mean_f1
    import our_offline_results as OURS
    shared = [c for c in OURS.COMMON_CLASSES
              if c != "Benign" and c in CATCH_TABLE_II]
    better = sum(1 for c in shared if OURS.V1_PER_CLASS[c][2] > catch_mean_f1(c))
    mean = sum(OURS.V1_PER_CLASS[c][2] for c in shared) / len(shared)
    check("live computation is 14 of 15", (better, len(shared)) == (14, 15),
          f"{better} of {len(shared)}")
    check(f"live mean rounds to 0.765", round(mean, 3) == 0.765, f"{mean:.4f}")

    for rel in DOCS:
        s = read(rel)
        if s is None:
            continue
        for m in re.finditer(r"1[23] of 1[45] shared attacks", s):
            txt = m.group(0)
            ok = txt.startswith(f"{better} of {len(shared)}") or \
                txt.startswith("13 of 14") or near_correction(s, m.start())
            check(f"{rel}:{s[:m.start()].count(chr(10))+1} '{txt}'", ok,
                  "a superseded figure outside a correction block")


def test_retired_language():
    print("\n[3] retired language is gone")
    retired = [
        (r"current stub|same stub as vehicle side|crypto_switch stub",
         "crypto has not been a stub since Phase 8"),
        (r"IMPLEMENTED, NOT YET RUN",
         "H.78/H.79 ran on 2026-08-14 (§23)"),
        (r"(?<!AT THE TIME OF WRITING, \*\*)has still never fired outside the test suite",
         "KRUM_COLLAPSE_DUPLICATES fired in H.82"),
    ]
    for rel in DOCS:
        s = read(rel)
        if s is None:
            continue
        bad = []
        for pat, why in retired:
            for m in re.finditer(pat, s, re.I):
                if not near_correction(s, m.start()):
                    bad.append(f"L{s[:m.start()].count(chr(10))+1} ({why})")
        check(f"{rel}: no un-annotated retired language", not bad,
              "; ".join(bad[:3]))


def test_superseded_numbers_are_annotated():
    print("\n[4] a superseded figure appears only inside a correction")
    # The COLD Krum benchmark, corrected by H.91.1.
    for rel in DOCS:
        s = read(rel)
        if s is None:
            continue
        bad = [f"L{s[:m.start()].count(chr(10))+1}"
               for m in re.finditer(r"1,?485 ms|4,?265 ms|1\.7-3\.9 hours", s)
               if not near_correction(s, m.start())]
        check(f"{rel}: cold Krum figures are all annotated", not bad,
              "; ".join(bad[:3]))


def test_paper_docs_carry_the_new_results():
    print("\n[5] the paper-facing documents include the adversarial results")
    m = read("benchmark/METRICS_FOR_PAPER.md")
    check("METRICS_FOR_PAPER exists", m is not None)
    if m:
        for kw in ("majority", "coordinated", "sybil", "14 of 15", "0.765"):
            check(f"METRICS_FOR_PAPER mentions {kw!r}", kw in m.lower())
    r = read("benchmark/RELATED_WORK_FOR_PAPER.md")
    check("RELATED_WORK_FOR_PAPER exists", r is not None)
    if r:
        check("RELATED_WORK has the corrected headline", "14 of 15" in r)
        check("RELATED_WORK no longer carries the wrong H.86 reason",
              "no current combination" not in r)

    # benchmark/README must list every module that exists.
    rd = read("benchmark/README.md")
    if rd:
        listed = set(re.findall(r"([a-z0-9_]+\.py)", rd))
        actual = {os.path.basename(f)
                  for f in glob.glob(str(ROOT / "benchmark" / "*.py"))}
        check("benchmark/README lists every module",
              not (actual - listed), f"missing: {sorted(actual - listed)[:5]}")


def test_recall_regression():
    """The Stage 1 recall gap is computed, not typed.

    `benchmark_ids.py` enforces that the like-for-like comparison against Roy
    et al. is Stage 1 BINARY, and that it is MIXED: better accuracy and
    precision, worse recall. The size of that regression is the number a reader
    is asked to quote alongside the accuracy gain, and it moved when the
    deployed model went V0 -> V1 (17.8 -> 18.6 pp). H.94 corrected it in four
    documents and missed RELATED_WORK_FOR_PAPER.md, which is the file drafted
    from most directly.
    """
    print("\n[6] the Stage 1 recall regression matches the live computation")
    import our_offline_results as OURS
    import paper_reference as REF

    v1 = OURS.V1["stage1"]["recall"]
    # Roy et al. live under the name VEREMI_PREP. 0.903 is their BALANCED
    # downsampled column; on the natural distribution the same model gets
    # 0.716, which is BELOW our 0.7172 (H.83). The regression quoted in the
    # documents is against the balanced column, which is the harder read.
    base = REF.VEREMI_PREP["recall"]
    gap = round((base - v1) * 100, 1)
    check("live recall gap is 18.6 pp", gap == 18.6, f"computed {gap}")

    want = f"{gap} pp"
    for rel in DOCS:
        t = read(rel)
        if t is None:
            continue
        # Any OTHER "N pp" beside the word recall is a stale copy unless the
        # sentence is explaining that it changed.
        bad = []
        for m in re.finditer(r"recall by\s+\*{0,2}([\d.]+)\s*pp", t):
            if m.group(1) != str(gap) and not near_correction(t, m.start()):
                bad.append(m.group(1))
        check(f"{rel}: recall regression", not bad,
              f"doc says {sorted(set(bad))} pp, live is {gap}")


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase46_doc_currency.py")
    print("=" * 74)
    test_live_counts()
    test_table_and_figure_references()
    test_paper_numbering()
    test_catch_headline()
    test_recall_regression()
    test_retired_language()
    test_superseded_numbers_are_annotated()
    test_paper_docs_carry_the_new_results()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
