# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 1 — archives and logs.

Every run this project cites must still exist, and every log a tool names must
still be readable. A register that points at a deleted capture is worse than no
register: it looks like evidence.
"""
import io
import os
import re
import sys
from pathlib import Path

ROOT = Path("c:/Users/Heriharankl/OneDrive/Desktop/sem 6/capstone/project7-270726")
PROJ = ROOT / "project"
os.chdir(PROJ)
sys.path.insert(0, str(PROJ))
sys.path.insert(0, str(PROJ / "benchmark"))
sys.path.insert(0, str(PROJ / "common"))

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


print("=" * 78)
print("  PASS 1 — ARCHIVES, LOGS AND THE RUNS THE PROJECT CITES")
print("=" * 78)

# ── 1.1 every run directory named in the experiment register exists ─────────
import project_record as PR

DIRS = {p.name for p in ROOT.iterdir() if p.is_dir()}
NAMED = {
    "Penetration x fleet sweep": "fullsweep",
    "Byzantine detection-margin curve": "fullsweep",
    "Majority Byzantine": "majorityByzantine",
    "Coordinated FL poisoning": "coordi_sybil",
    "Multi-identity Sybil": "coordi_sybil",
    "Continual-training baseline (WSL)": "livedashboard",
    "Frozen control": "livedashboard",
    "Anchor validation (final_anchor_001)": "final_anchor_001",
    "Anchor reproduction (dash_v1)": "dash_v1",
    "Detector-rule validation (det_v1 / det_v2)": "det_v2",
}
missing = [f"{k} -> {v}" for k, v in NAMED.items() if v not in DIRS]
check("[1.1] every registered experiment has its archive directory",
      not missing, f"{missing}")
print(f"        {len(PR.EXPERIMENTS)} experiments registered, "
      f"{len(NAMED)} with an on-disk archive")

# ── 1.2 every log a tool hardcodes is present ───────────────────────────────
import detector_rule_compare as DRC

gone = [(lbl, p) for lbl, p, _, _ in DRC.LADDER if not (ROOT / p).exists()]
check("[1.2] detector_rule_compare's ladder resolves",
      not gone, f"{[g[1] for g in gone]}")
print(f"        {len(DRC.LADDER)} archived runs in the ladder, "
      f"{DRC.__dict__.get('LADDER') and len(DRC.LADDER) - len(gone)} readable")

# ── 1.3 the sweep logs the results were computed from ───────────────────────
sweep = ROOT / "fullsweep" / "sweep_h75_baseline"
cells = sorted(sweep.glob("*.log")) if sweep.exists() else []
check("[1.3] the six sweep cells are on disk", len(cells) >= 6,
      f"{len(cells)} found in {sweep}")

# ── 1.4 the collapse module's regeneration inputs ───────────────────────────
NEEDED = [
    ("the 1,114-round degraded session",
     "livedashboard/wsl_4v1a_001/run1.live.log"),
    ("the frozen control", "livedashboard/wsl_4v1a_frozen"),
    ("the anchor validation", "final_anchor_001/final_anchor_001.log"),
    ("the 15-minute reproduction", "dash_v1/dash_v1_A.log"),
    ("the ordering-bound log", "project/smoke_postfix.log.txt"),
]
for what, rel in NEEDED:
    check(f"[1.4] {what} is present", (ROOT / rel).exists(), rel)

# ── 1.5 shipped model artifacts ─────────────────────────────────────────────
model = PROJ / "model"
arts = {
    "Stage 1 GBT (native)": list(model.glob("stage1_gbt_*.txt")),
    "Stage 1 feature columns": list(model.glob("stage1_feature_cols_*.json")),
    "Stage 1 metrics/threshold": list(model.glob("stage1_metrics_*.json")),
    "Stage 2 TCN weights": list(model.glob("stage2_tcn_*.pt")),
    # .npz, not .joblib - a pickle is brittle across library versions and
    # this project ships the native format for the same reason it ships
    # stage1 as .txt rather than .joblib.
    "Stage 2 scaler": list(model.glob("stage2_scaler_*.npz")),
    "Stage 2 class list": list(model.glob("stage2_classes_*.json")),
    "combined pipeline metrics": list(model.glob("combined_pipeline_metrics_*.json")),
    "rehearsal anchor": list(model.glob("stage2_anchor_*.npz")),
}
for what, found in arts.items():
    check(f"[1.5] {what} ships", bool(found), "not found in model/")

# ── 1.6 the snapshot archive H.143 recorded ────────────────────────────────
snaps = sorted(ROOT.glob("project_*.rar"))
check("[1.6] the snapshot archive exists and is plural", len(snaps) >= 20,
      f"{len(snaps)} snapshots")
if snaps:
    import datetime
    newest = max(snaps, key=lambda p: p.stat().st_mtime)
    ts = datetime.datetime.fromtimestamp(newest.stat().st_mtime)
    print(f"        {len(snaps)} snapshots, newest {newest.name} "
          f"({ts:%Y-%m-%d %H:%M})")

# ── 1.7 generated artefacts are present and current ────────────────────────
res = PROJ / "benchmark" / "results"
light = sorted(res.glob("fig*.png"))
dark = sorted((res / "dark").glob("fig*.png"))
check("[1.7] light and dark figure sets are the same size",
      len(light) == len(dark) and len(light) == 29,
      f"light {len(light)}, dark {len(dark)}")
check("[1.8] TABLES.md exists", (res / "TABLES.md").exists())

# figures must not be older than the module that generates them
gen = (PROJ / "benchmark" / "make_figures.py").stat().st_mtime
data = (PROJ / "benchmark" / "collapse_results.py").stat().st_mtime
stale = [p.name for p in light if p.stat().st_mtime < max(gen, data) - 5]
check("[1.9] no figure predates its generator or its data module",
      not stale, f"stale: {stale[:6]}")

tab = (res / "TABLES.md").stat().st_mtime
check("[1.10] TABLES.md is not older than its generator",
      tab >= (PROJ / "benchmark" / "make_tables.py").stat().st_mtime - 5)
rep = (PROJ / "REPORT.md").stat().st_mtime
check("[1.11] REPORT.md is not older than its generator",
      rep >= (PROJ / "benchmark" / "make_report.py").stat().st_mtime - 5)

print(f"\n  PASS 1: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
