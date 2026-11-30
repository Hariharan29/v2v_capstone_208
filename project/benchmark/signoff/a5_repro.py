# -*- coding: utf-8 -*-
"""SIGN-OFF PASS 5 — reproducibility: regenerate and diff.

The strongest reproducibility claim this project makes is that every table and
figure rebuilds from the data modules in about ten seconds, with no Docker and
no dataset. That claim is checked here the only way it can be: by regenerating
into a scratch location and diffing against what ships.

A byte-identical rebuild proves the shipped artefacts are the ones the current
code produces. A difference means either the artefacts are stale or the
generator is not deterministic, and the two are distinguished by running twice.
"""
import filecmp
import hashlib
import io
import os
import subprocess
import sys
import tempfile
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


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


print("=" * 78)
print("  PASS 5 — REPRODUCIBILITY: REGENERATE AND DIFF")
print("=" * 78)

tmp = Path(tempfile.mkdtemp(prefix="signoff_"))

# ── 5.1 TABLES.md rebuilds identically ─────────────────────────────────────
out = tmp / "TABLES.md"
r = subprocess.run([sys.executable, "benchmark/make_tables.py", "-o", str(out)],
                   capture_output=True, text=True)
check("[5.1] make_tables runs clean", r.returncode == 0, r.stderr[-200:])
shipped = PROJ / "benchmark" / "results" / "TABLES.md"
if out.exists():
    check("[5.2] TABLES.md rebuilds byte-identical to the shipped copy",
          sha(out) == sha(shipped),
          "shipped artefact is stale, or the generator is non-deterministic")

# ── 5.3 REPORT.md rebuilds identically ─────────────────────────────────────
out2 = tmp / "REPORT.md"
r = subprocess.run([sys.executable, "benchmark/make_report.py", "-o", str(out2)],
                   capture_output=True, text=True)
check("[5.3] make_report runs clean", r.returncode == 0, r.stderr[-200:])
if out2.exists():
    check("[5.4] REPORT.md rebuilds byte-identical", sha(out2) == sha(PROJ / "REPORT.md"))

# ── 5.5 determinism: a second rebuild equals the first ─────────────────────
out3 = tmp / "TABLES2.md"
subprocess.run([sys.executable, "benchmark/make_tables.py", "-o", str(out3)],
               capture_output=True, text=True)
check("[5.5] make_tables is deterministic across runs",
      out3.exists() and sha(out3) == sha(out))

# ── 5.6 figures rebuild, and are stable ────────────────────────────────────
figdir = tmp / "figs"
r = subprocess.run([sys.executable, "benchmark/make_figures.py",
                    "--outdir", str(figdir), "--theme", "light"],
                   capture_output=True, text=True)
check("[5.6] make_figures runs clean", r.returncode == 0, r.stderr[-300:])
built = sorted(figdir.glob("fig*.png"))
shipped_figs = sorted((PROJ / "benchmark" / "results").glob("fig*.png"))
check("[5.7] the same figure set is produced",
      [p.name for p in built] == [p.name for p in shipped_figs],
      f"{len(built)} built vs {len(shipped_figs)} shipped")
# PNGs embed a timestamp, so identity is not expected; SIZE stability is the
# available signal that the same chart was drawn.
if built:
    drift = [b.name for b in built
             if abs(b.stat().st_size
                    - (PROJ / "benchmark" / "results" / b.name).stat().st_size)
             > max(2048, 0.02 * b.stat().st_size)]
    check("[5.8] every rebuilt figure matches the shipped one in size",
          not drift, f"differs: {drift[:5]}")

# ── 5.9 the benchmark harness runs end to end ──────────────────────────────
r = subprocess.run([sys.executable, "benchmark/benchmark_ids.py"],
                   capture_output=True, text=True)
check("[5.9] benchmark_ids runs clean", r.returncode == 0, r.stderr[-300:])
check("[5.10] and prints no NOT RUN marker",
      "NOT RUN" not in r.stdout, "a comparison is still unwired")

# ── 5.11 the crypto benchmark's shipped record is readable and tagged ──────
import json
cb = PROJ / "benchmark" / "results" / "crypto_benchmark.json"
check("[5.11] the crypto record ships", cb.exists())
if cb.exists():
    d = json.loads(cb.read_text())
    meta = d.get("_meta", {})
    check("[5.12] and it names the host it was measured on",
          bool(meta.get("host")), "the H.98 failure: three records, no host")
    print(f"        host={meta.get('host')}  iterations={meta.get('iterations')}")

# ── 5.13 preflight_reproduce still runs ────────────────────────────────────
r = subprocess.run([sys.executable, "preflight_reproduce.py"],
                   capture_output=True, text=True)
ok = r.returncode in (0, 1)
check("[5.13] preflight_reproduce runs", ok, r.stderr[-200:])
tail = [l for l in (r.stdout or "").splitlines() if "ok" in l and "fail" in l]
if tail:
    print(f"        {tail[-1].strip()}")

print(f"\n  PASS 5: {bad} failure(s), {warn} warning(s)")
sys.exit(1 if bad else 0)
