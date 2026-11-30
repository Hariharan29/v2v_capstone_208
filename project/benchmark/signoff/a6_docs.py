# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 6 — document structure and internal consistency.

Structural defects a reader hits and an author does not: a duplicated section
number, a link to a file that moved, a "next steps" list where every item is
finished, a register whose entries do not resolve.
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
        if soft:
            warn += 1
        else:
            bad += 1


ALLDOCS = ["CLAUDE.md", "FINDINGS.md", "BUILD_PLAN.md", "PAPER.md", "REPORT.md",
           "PAPER_OUTLINE.md", "RUNNING.md", "DASHBOARD_SPEC.md",
           "benchmark/README.md", "benchmark/METRICS_FOR_PAPER.md",
           "benchmark/RELATED_WORK_FOR_PAPER.md",
           "../README.md", "../SETUP.md"]

print("=" * 78)
print("  PASS 6 — DOCUMENT STRUCTURE AND INTERNAL CONSISTENCY")
print("=" * 78)

txt = {}
for rel in ALLDOCS:
    p = PROJ / rel
    check(f"[6.1] {Path(rel).name} exists", p.exists(), rel)
    if p.exists():
        txt[rel] = io.open(p, encoding="utf-8", errors="replace").read()
print(f"        {len(txt)} documents, "
      f"{sum(len(t.split()) for t in txt.values()):,} words total")

# ── 6.2 no duplicated section number inside a document ─────────────────────
for rel, t in txt.items():
    # Capture the WHOLE identifier. Truncating at the first letter turned
    # "31.11a" into "31.11" and "9b.1" into "9b", inventing five duplicates
    # that were only ever prefixes of longer, distinct ids.
    heads = [h.rstrip(".") for h in
             re.findall(r"^#{2,4} (\d+[a-z]?(?:\.\d+[a-z]?)*\.?)\s", t, re.M)]
    dupes = sorted({h for h in heads if heads.count(h) > 1})
    check(f"[6.2] {Path(rel).name}: no section number used twice", not dupes,
          f"{dupes}")

# ── 6.3 relative links resolve ─────────────────────────────────────────────
LINK = re.compile(r"\[[^\]]+\]\(([^)#][^)]*)\)")
for rel, t in txt.items():
    base = (PROJ / rel).parent
    dead = []
    for m in LINK.finditer(t):
        tgt = m.group(1).split("#")[0].strip()
        if not tgt or tgt.startswith(("http", "mailto:")):
            continue
        if not (base / tgt).exists():
            dead.append(tgt)
    check(f"[6.3] {Path(rel).name}: every relative link resolves", not dead,
          f"{sorted(set(dead))[:4]}")

# ── 6.4 backtick file references resolve ───────────────────────────────────
REF = re.compile(r"`([\w./-]+\.(?:py|sh|md|json|yml|npz|pt|txt))`")
for rel in ("CLAUDE.md", "RUNNING.md", "benchmark/README.md"):
    t = txt.get(rel, "")
    dead = []
    for m in REF.finditer(t):
        f = m.group(1)
        if f.startswith("."):
            continue
        cands = [PROJ / f, PROJ / "benchmark" / f, PROJ / "common" / f,
                 ROOT / "final_anchor_001" / f, ROOT / "dash_v1" / f,
                 PROJ / "vehicle" / f, PROJ / "attacker" / f,
                 PROJ / "fl_server" / f, PROJ / "tests" / f, ROOT / f,
                 PROJ / "benchmark" / "live" / f, PROJ / "model" / f]
        if any(c.exists() for c in cands) or list(PROJ.rglob(f)):
            continue
        # A file may be named legitimately while absent: this project records
        # what it DELETED and what it RENAMED, and names run artefacts that
        # exist only inside an output directory after a run.
        w = t[max(0, m.start() - 260): m.start() + 260]
        import re as _re
        if _re.search(r"delete|renamed|retired|superseded|produced|"
                      r"collect|written by|artefact|no longer", w, _re.I):
            continue
        dead.append(f)
    check(f"[6.4] {Path(rel).name}: every named file exists", not dead,
          f"{sorted(set(dead))[:6]}")

# ── 6.5 the next-steps register is not entirely finished ───────────────────
f = txt["FINDINGS.md"]
if "## 13. Next steps" in f:
    sec = f[f.index("## 13. Next steps"):]
    sec = sec[:sec.index("## 14.")] if "## 14." in sec else sec
    items = re.findall(r"^\d+\. \*\*(.{0,70})", sec, re.M)
    print(f"\n        FINDINGS 13 lists {len(items)} 'next steps'")
    for it in items:
        print(f"          - {it.rstrip('*.').strip()}")
    check("[6.5] the next-steps section is not a list of finished work",
          "REWRITTEN" in sec and "2026-08-14" not in sec.split(chr(10))[2],
          "every item is done or closed-as-open; the header dates it 2026-08-14",
          soft=True)

# ── 6.6 every BUILD_PLAN entry closes with a suite line ────────────────────
b = txt["BUILD_PLAN.md"]
entries = re.findall(r"^## (H\.[\d.]+)", b, re.M)
suites = len(re.findall(r"^Suite: ", b, re.M))
print(f"\n        BUILD_PLAN carries {len(entries)} H-entries and "
      f"{suites} Suite lines")
# Not every entry runs the suite, and it would be waste if it did. What
# matters is that the LAST entry does, because that is the number every
# current-state document is synced to.
last = b[b.rindex("## H."):]
check("[6.6] the most recent entry closes with a measured suite line",
      bool(re.search(r"Suite: \*\*", last)),
      "the newest entry states no suite result")

# ── 6.7 the documents agree on what the project IS ─────────────────────────
for rel in ("CLAUDE.md", "../README.md", "PAPER.md"):
    t = txt.get(rel, "")
    check(f"[6.7] {Path(rel).name} names the two-stage cascade",
          bool(re.search(r"LightGBM.{0,80}TCN|two-stage", t, re.I | re.S)))

# ── 6.8 the dashboard spec and the code agree on the settings ──────────────
sys.path.insert(0, str(PROJ))
from common.runtime_config import SETTINGS

spec = txt["DASHBOARD_SPEC.md"]
dash = [s.name for s in SETTINGS if s.name.startswith("DASH_")]
missing = [d for d in dash if d not in spec]
check("[6.8] every DASH_* setting appears in DASHBOARD_SPEC", not missing,
      f"{missing}")
print(f"        {len(SETTINGS)} settings registered, {len(dash)} of them DASH_*")

# ── 6.9 RUNNING.md documents every script that ships ──────────────────────
run = txt["RUNNING.md"]
scripts = sorted(p.name for p in PROJ.glob("*.sh"))
undoc = [s for s in scripts if s not in run]
check("[6.9] RUNNING.md documents every top-level script", not undoc,
      f"{undoc}")
print(f"        scripts: {', '.join(scripts)}")

print(f"\n  PASS 6: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
