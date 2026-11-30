# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 4 — claims, provenance and retired figures.

The failure this pass exists to catch is a RETIRED number still being stated as
live. This project has retired eight of them, each for a recorded reason, and
each is a plausible sentence that a reader would believe. A chronological record
is ALLOWED to contain them — that is what a record is for — so every hit is
judged by whether a correction marker stands near it.
"""
import io
import os
import re
import sys
from pathlib import Path

ROOT = Path("c:/Users/Heriharankl/OneDrive/Desktop/sem 6/capstone/project7-270726")
PROJ = ROOT / "project"
os.chdir(PROJ)

bad = warn = 0


def check(name, ok, detail="", soft=False):
    global bad, warn
    tag = "ok  " if ok else ("warn" if soft else "FAIL")
    print(f"  {tag}  {name}" + (f"   {detail}" if not ok else ""))
    if not ok:
        (globals().__setitem__("warn", warn + 1) if soft
         else globals().__setitem__("bad", bad + 1))


#: Documents that describe the CURRENT state. A retired figure appearing here
#: without a correction marker is a live wrong claim.
CURRENT = ["CLAUDE.md", "PAPER.md", "REPORT.md", "PAPER_OUTLINE.md",
           "benchmark/README.md", "benchmark/METRICS_FOR_PAPER.md",
           "benchmark/RELATED_WORK_FOR_PAPER.md", "../README.md", "../SETUP.md",
           "RUNNING.md"]
#: Chronological records. A retired figure here is HISTORY and is expected.
RECORDS = ["BUILD_PLAN.md", "FINDINGS.md"]

CORRECTION = re.compile(
    r"correct|supersed|retire|stale|was wrong|no longer|never|"
    r"do not quote|previously|used to|earlier|refut|invalid|NOT comparable|"
    r"before H\.|H\.\d+ CORRECTED|is WRONG|reverted|"
    # the two phrasings this project's own correction tables use
    r"was published as|actually is|published as|long-quoted",
    re.I)


def near_marker(text, pos, span=420):
    return bool(CORRECTION.search(text[max(0, pos - span): pos + span]))


print("=" * 78)
print("  PASS 4 — CLAIMS, PROVENANCE AND RETIRED FIGURES")
print("=" * 78)

# ── 4.1 retired figures must not stand unmarked in a current-state doc ─────
RETIRED = [
    ("12 of 14", "the CaTch headline before H.86; it is 14 of 15"),
    ("0.771", "the CaTch mean F1 before H.86; it is 0.765"),
    ("17.8", "the Roy recall regression under V0; V1 is 18.6 pp"),
    ("0.9566", "the five-family accuracy before H.94; it is 0.9573"),
    ("0.8485", "the five-family macro F1 before H.94; it is 0.8491"),
    ("62.7%", "Krum validity dominated by the H.71 tie artefact"),
    ("s = 0.037", "the parity prediction refuted in FINDINGS 20.3"),
    ("1485 ms", "the cold-call Krum speed-up corrected in H.91.1"),
    ("75.4%", "mix-dependent; quote the like-for-like 90.5% instead"),
]
for tok, why in RETIRED:
    unmarked = []
    for rel in CURRENT:
        p = PROJ / rel
        if not p.exists():
            continue
        t = io.open(p, encoding="utf-8", errors="replace").read()
        for m in re.finditer(re.escape(tok), t):
            if not near_marker(t, m.start()):
                unmarked.append(f"{Path(rel).name}:{t[:m.start()].count(chr(10)) + 1}")
    check(f"[4.1] retired '{tok}' never stands unmarked ({why})",
          not unmarked, f"{unmarked[:4]}")

# ── 4.2 no hardware claim is tagged [M] ────────────────────────────────────
HW = ("S32G", "TC4Dx", "TC375", "AURIX", "RPi4", "RPi2", "Raspberry")
offenders = []
for rel in CURRENT:
    p = PROJ / rel
    if not p.exists():
        continue
    for i, line in enumerate(io.open(p, encoding="utf-8",
                                     errors="replace").read().splitlines(), 1):
        # PER CELL. A table row legitimately holds "ours, MEDIAN [M]" beside
        # "RPi4 [P]"; the question is whether a hardware name and [M] share a
        # cell, not a line.
        cells = line.split("|") if "|" in line else [line]
        for c in cells:
            if any(h in c for h in HW) and "[M]" in c and "on x86" not in c \
                    and "never" not in c.lower() and "NOT" not in c:
                offenders.append(f"{Path(rel).name}:{i}  {c.strip()[:50]}")
check("[4.2] no automotive-hardware CELL is tagged [M]", not offenders,
      f"{offenders[:4]}")

# ── 4.3 the never-ran-on-silicon statement is present where it matters ─────
for rel in ("CLAUDE.md", "PAPER.md", "REPORT.md",
            "benchmark/METRICS_FOR_PAPER.md"):
    t = io.open(PROJ / rel, encoding="utf-8", errors="replace").read()
    said = re.search(r"never (?:run|executed|been run|ran) on (?:automotive "
                     r"silicon|their hardware)|"
                     r"no automotive (?:hardware|silicon) was ever available|"
                     r"NOT\s*\n?\s*on automotive silicon|"
                     r"No hardware measurements", t, re.I)
    check(f"[4.3] {Path(rel).name} states that no automotive silicon was used",
          bool(said))

# ── 4.4 closed items are not proposed as next steps ───────────────────────
CLOSED = ["L10", "zeroSpeedReport naming outlier", "bisection",
          "CONTINUAL_ANCHOR_RATIO"]
t = io.open(PROJ / "PAPER_OUTLINE.md", encoding="utf-8",
            errors="replace").read()
sec = t[t.index("# PART D"):] if "# PART D" in t else ""
proposed = [c for c in CLOSED if c in sec]
check("[4.4] no closed item appears in the pre-submission gap list",
      not proposed, f"{proposed}")

# ── 4.5 every registered limitation reaches the paper ─────────────────────
sys.path.insert(0, str(PROJ / "benchmark"))
sys.path.insert(0, str(PROJ))
import project_record as PR

paper = io.open(PROJ / "PAPER.md", encoding="utf-8", errors="replace").read()
report = io.open(PROJ / "REPORT.md", encoding="utf-8", errors="replace").read()
miss_p = [l["id"] for l in PR.LIMITATIONS if l["id"] not in report]
check("[4.5] every registered limitation appears in REPORT.md", not miss_p,
      f"{miss_p}")
print(f"        {len(PR.LIMITATIONS)} limitations, "
      f"{len(PR.DEFECTS)} defects, {len(PR.CORRECTIONS)} corrections, "
      f"{len(PR.REFUTED)} refuted hypotheses, "
      f"{len(PR.EXPERIMENTS)} experiments")

# ── 4.6 the paper states the two claims that bound everything else ────────
BOUNDS = [
    ("runtime recall is not derivable",
     r"recall .{0,40}not derivable|no aggregate runtime recall"),
    ("the sweep's naming has no headroom",
     r"does not by itself demonstrate a healthy classifier|"
     r"consistent with either"),
]
for what, pat in BOUNDS:
    check(f"[4.6] the paper states: {what}",
          bool(re.search(pat, paper, re.I)))

# ── 4.7 the accuracy gain is never quoted without the recall regression ───
# Anchored on the FIGURE, not on the author's name: "Roy" appears in reference
# lists that quote nothing at all. 0.887 / 88.7% is the binary accuracy this
# rule is about, and 18.6 pp is the regression that must accompany it.
# The rule governs OUR COMPARISON, not a restatement of their own figure with
# its own methodology caveat. A passage that says "Roy's 0.887 is on a
# downsampled set" is doing the opposite of over-claiming. So the trigger is
# BOTH figures in view - theirs and our 0.9437 - which is the like-for-like
# claim itself.
THEIRS = re.compile(r"88\.7|0\.887")
OURS_ACC = re.compile(r"94\.37|0\.9437|94\.4")
for rel in CURRENT:
    p = PROJ / rel
    if not p.exists():
        continue
    t = io.open(p, encoding="utf-8", errors="replace").read()
    naked, compared = [], 0
    for m in THEIRS.finditer(t):
        w = t[max(0, m.start() - 900): m.start() + 1100]
        if not OURS_ACC.search(w):
            continue            # their figure alone: not our comparison
        compared += 1
        if not re.search(r"recall|18\.6", w, re.I):
            naked.append(t[:m.start()].count(chr(10)) + 1)
    if compared:
        check(f"[4.7] {Path(rel).name}: the like-for-like accuracy claim "
              f"carries the recall regression ({compared} site(s))",
              not naked, f"lines {naked[:4]}")

# ── 4.8 provenance tags are defined wherever they are used ────────────────
for rel in ("benchmark/METRICS_FOR_PAPER.md", "REPORT.md", "PAPER.md"):
    t = io.open(PROJ / rel, encoding="utf-8", errors="replace").read()
    used = set(re.findall(r"\[([MPRE X]{1,3})\]", t)) & {"M", "P", "R", "E", "X"}
    defined = all(re.search(rf"\*\*\[{tag}\]\*\*|\| \*\*\[{tag}\]\*\*|`\[{tag}\]`",
                            t) for tag in used)
    check(f"[4.8] {Path(rel).name} defines the provenance tags it uses",
          defined or not used, f"uses {sorted(used)}", soft=True)

print(f"\n  PASS 4: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
