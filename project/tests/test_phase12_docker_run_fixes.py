"""Regression checks for the three bugs the first real Docker run exposed
(docker-logs-2026-08-04). Uses REAL crypto and the REAL modules."""
import asyncio, json, sys, types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
P = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, P); sys.path.insert(0, P+"/vehicle"); sys.path.insert(0, P+"/fl_server")

def _stub(n, **a):
    m = types.ModuleType(n); [setattr(m,k,v) for k,v in a.items()]; sys.modules[n]=m; return m
if "redis" not in sys.modules:
    _stub("redis").asyncio = _stub("redis.asyncio", Redis=object)

R={"p":0,"f":0}
def check(n,c,d=""):
    R["p" if c else "f"]+=1; print(f"  [{'PASS' if c else 'FAIL'}] {n} {d if not c else ''}")

# ══ BUG 1: alerts were never decrypted ══════════════════════════════════════
print("=== BUG 1: peer alert must be verified+decrypted (was: TypeError 'mode') ===")
from common.message_schema import ModeAlertEvent, make_alert_event
from crypto_switch import sign_and_encrypt, verify_and_decrypt

event = make_alert_event(triggered_by="vehicle_99", detected_class=5, confidence=0.98)
wire = json.dumps(sign_and_encrypt({"event_json": event.to_json()}, mode="normal"))

# The OLD code path, reproduced exactly — must still fail (proves the test is real)
try:
    outer = json.loads(wire)
    ModeAlertEvent.from_json(outer.get("event_json", wire))
    check("old un-decrypted path still fails (test is meaningful)", False, "(it silently worked?)")
except TypeError as e:
    check(f"old un-decrypted path reproduces the real bug: {type(e).__name__}", True)

# The NEW path
msg = verify_and_decrypt(json.loads(wire), mode="normal")
check("alert decrypts", msg is not None and "event_json" in msg)
ev = ModeAlertEvent.from_json(msg["event_json"])
check("decoded event carries the real trigger + class",
      ev.triggered_by=="vehicle_99" and ev.detected_class==5)

src = Path(P+"/vehicle/vehicle.py").read_text(encoding="utf-8")
h = src[src.index("async def _handle_alert"):src.index("async def _handle_normal")]
# H.84: the alert path moved onto the IDENTITY-AWARE variant, so the old
# assertion (`"verify_and_decrypt(" in h`) now fails by design. The original
# intent is preserved and strengthened: this guard exists because _handle_alert
# once handed the RAW ENCRYPTED ENVELOPE to ModeAlertEvent and every peer alert
# silently failed, so what matters is that the handler VERIFIES — and now, that
# it verifies in a way that yields the sender's cryptographic identity.
check("_handle_alert verifies (identity-aware since H.84)",
      "verify_and_decrypt_with_identity(" in h)
check("_handle_alert gates on the sig_pub blacklist (H.84)",
      "is_sig_pub_blacklisted(" in h)

# ══ BUG 2: server crashed on all-zero evaluation examples ═══════════════════
print("\n=== BUG 2: aggregate_evaluate must survive all clients reporting 0 examples ===")
ssrc = Path(P+"/fl_server/server.py").read_text(encoding="utf-8")
check("KrumFedProxStrategy overrides aggregate_evaluate", "def aggregate_evaluate" in ssrc)
seg = ssrc[ssrc.index("def aggregate_evaluate"):]
check("it guards on total == 0 before delegating to FedAvg",
      "if total == 0" in seg and "return None, {}" in seg)
# simulate Flower's own maths on the exact failing input
res = [(MagicMock(), types.SimpleNamespace(num_examples=0, loss=0.0)) for _ in range(10)]
total = sum(r.num_examples for _, r in res)
check("the real failing condition is reproduced (total==0 across 10 clients)", total == 0)
try:
    _ = sum(0.0 for _ in res) / total
    check("unguarded division still raises (test is meaningful)", False)
except ZeroDivisionError:
    check("unguarded division reproduces ZeroDivisionError", True)

# ══ BUG 3: sig_pub blacklist starved IDS intake ═════════════════════════════
print("\n=== BUG 3: blacklisted sender must STILL reach IDS intake (Section 6.3) ===")
hb = src[src.index("async def _handle_bsm"):src.index("async def _handle_alert")]
check("no early 'return' on sig_pub blacklist before inference",
      "is_sig_pub_blacklisted(sig_pub):\n            logger.debug" not in hb
      and "Skipping verification — sig_pub blacklisted" not in hb)
check("sig_pub is still extracted (blacklist machinery retained)", "extract_sig_pub(payload)" in hb)
check("ids.ingest is still reached unconditionally after decrypt",
      "self._ids.ingest(bsm)" in hb)
check("network actions still gated by is_blacklisted", "is_blacklisted(sender)" in hb)


# ── H.68: every COPY source must survive .dockerignore ───────────────────────
# `.dockerignore` excluded `benchmark/`, and its own comment asserted "No
# Dockerfile COPYs either — verified against all three". That was true when
# written and stopped being true the moment a COPY was added, so the build died
# with "failed to compute cache key: not found" — a message that names the file
# but not the reason. The context is assembled BEFORE any COPY runs, so an
# excluded path is simply absent no matter how correct the Dockerfile looks.
print("\n[H.68] every Dockerfile COPY source survives .dockerignore")

def _dockerignore_allows(path: str, patterns: list[str]) -> bool:
    """Docker's rule: patterns are evaluated IN ORDER and the LAST match wins;
    a leading '!' re-includes. Directory patterns cover everything beneath."""
    import fnmatch
    allowed = True
    for pat in patterns:
        neg = pat.startswith("!")
        p = pat[1:] if neg else pat
        p = p.rstrip("/")
        if not p:
            continue
        if (path == p or path.startswith(p + "/")
                or fnmatch.fnmatch(path, p)
                or fnmatch.fnmatch(path, p + "/*")):
            allowed = neg
    return allowed

ROOT = Path(P)
di = ROOT / ".dockerignore"
patterns = [l.strip() for l in di.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")] if di.exists() else []

blocked = []
for df_name in ("Dockerfile", "attacker/Dockerfile", "fl_server/Dockerfile"):
    df = ROOT / df_name
    if not df.exists():
        continue
    for i, line in enumerate(df.read_text(encoding="utf-8").splitlines(), 1):
        t = line.strip()
        if not t.upper().startswith("COPY "):
            continue
        parts = t.split()[1:]
        parts = [x for x in parts if not x.startswith("--")]
        if len(parts) < 2:
            continue
        src = parts[0].rstrip("/")
        if src in (".", "./"):
            continue
        if not _dockerignore_allows(src, patterns):
            blocked.append(f"{df_name}:{i}  COPY {src}")
        elif not (ROOT / src).exists():
            blocked.append(f"{df_name}:{i}  COPY {src}  (missing on disk)")

check("no Dockerfile COPYs a path that .dockerignore excludes", not blocked,
      f"{blocked} — the build fails with 'failed to compute cache key: not "
      f"found'. Add a '!' negation AFTER the exclusion.")
check("the diagnostic added in H.65 is specifically re-included",
      _dockerignore_allows("benchmark/diagnose_stage2_threads.py", patterns))
check("...while the rest of benchmark/ stays excluded (image size, deps)",
      not _dockerignore_allows("benchmark/analyse_sweep.py", patterns))

print(f"\n{'='*66}\n{R['p']}/{R['p']+R['f']} checks passed\n{'='*66}")
sys.exit(1 if R["f"] else 0)
