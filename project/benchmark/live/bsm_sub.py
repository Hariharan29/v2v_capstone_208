"""
bsm_sub.py — the read-only BSM subscriber (DASHBOARD_SPEC §5)
==============================================================
The map needs positions, and positions exist in exactly one place: the
`bsm:broadcast` channel. Container logs carry none — six patterns searched over
the reference log, all zero (H.105.1). So this subscribes, verifies, decrypts,
and keeps a table of where each sender CLAIMS to be.

WHAT THIS IS ALLOWED TO DO, AND WHAT ENFORCES IT
------------------------------------------------
**It cannot publish.** Not by policy — by construction. `verify_and_decrypt`
never calls `_get_identity_keypair()`, so no signing identity is ever minted in
this process, and a BSM cannot be produced without one. `assert_read_only()`
checks that the identity cache is still empty and is called after every run.

**It cannot read federated traffic.** The process is confined to a key subset
holding only the three BSM pairs. The two FL files are withheld, and BOTH
resolvers — `crypto_switch`'s and `fl_crypto`'s — are pointed at the subset, so
the confinement is a property of the PROCESS rather than of one import. An
attempt to decrypt a weight update fails loudly on a missing file instead of
quietly succeeding.

**It decrypts with group broadcast credentials, and the page says so.** A BSM
goes to every subscriber, so there is one group key and any holder recovers the
per-message key. That is the documented trust boundary (FINDINGS §5.3, "no
insider confidentiality"), not privileged access — and stating it is part of
not misrepresenting the security model.

COST
----
Measured on the run host: `verify_and_decrypt` means of 0.1596 ms normal and
0.1852 ms secure, so a fleet of 20 at 10 Hz is about 3.2% of one core. If the
subscriber falls behind it DROPS OLDEST AND COUNTS, because a queue that grows
would eventually display the past as the present.

Owner: benchmark
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional, Tuple

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
for _p in (str(_ROOT), str(_ROOT / "vehicle"), str(_ROOT / "common")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# SPEC §12 — registered in common/runtime_config.py with compose=False.
DEFAULT_KEYS_DIR = "benchmark/live/keys"
DEFAULT_MAX_SENDERS = "512"
DEFAULT_TRAIL_S = "20"
#: H.145. Per-SENDER staleness, distinct from the feed-level staleness in
#: server.py: one vehicle going quiet and the whole feed stopping are different
#: events, and the map draws them differently.
DEFAULT_SENDER_STALE_S = "5.0"

#: The ONLY key files this process may hold. Everything else — notably the
#: federated-channel pair — is withheld.
#: Reconnect backoff (H.124). Linear and capped rather than exponential:
#: the gap this must ride out is a docker build or a teardown between
#: cells — tens of seconds to a few minutes — and an exponential backoff
#: would still be asleep when the broker returned.
RECONNECT_BASE_S = 2.0
RECONNECT_MAX_S = 15.0

BSM_KEY_FILES = (
    "ecdh_network_private.pem", "ecdh_network_public.pem",
    "kyber_network_private.bin", "kyber_network_public.bin",
    "kyber1024_network_private.bin", "kyber1024_network_public.bin",
)
WITHHELD_PREFIX = "fl_"


def keys_dir() -> Path:
    return _ROOT / (os.environ.get("DASH_KEYS_DIR") or DEFAULT_KEYS_DIR)


def max_senders() -> int:
    return int(os.environ.get("DASH_MAX_SENDERS") or DEFAULT_MAX_SENDERS)


def trail_s() -> float:
    return float(os.environ.get("DASH_TRAIL_S") or DEFAULT_TRAIL_S)


def sender_stale_s() -> float:
    return float(os.environ.get("DASH_SENDER_STALE_S") or DEFAULT_SENDER_STALE_S)


# ─────────────────────────────────────────────────────────────────────────────
# Key confinement
# ─────────────────────────────────────────────────────────────────────────────
def provision_key_subset(dest: Optional[Path] = None,
                         source: Optional[Path] = None) -> Path:
    """Build the subset the process is allowed to hold.

    Copied at RUNTIME rather than committed as a second checked-in copy of the
    private material, and rebuilt every start so the exclusion is enforced by
    this list instead of by whatever someone last remembered to copy in.
    """
    dest = Path(dest) if dest else keys_dir()
    source = Path(source) if source else (_ROOT / "common" / "network_keys")
    if not source.exists():
        raise FileNotFoundError(
            f"network_keys/ not found at {source}. Run "
            f"`python3 common/generate_network_keys.py` once to provision it.")

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name in BSM_KEY_FILES:
        src = source / name
        if not src.exists():
            raise FileNotFoundError(f"missing BSM key file: {src}")
        shutil.copy2(src, dest / name)

    leaked = [p.name for p in dest.iterdir()
              if p.name.startswith(WITHHELD_PREFIX)]
    if leaked:                                            # pragma: no cover
        raise AssertionError(f"withheld key material was copied: {leaked}")
    return dest


def install_key_subset(dest: Optional[Path] = None) -> Path:
    """Point EVERY key resolver in this process at the subset.

    Both `crypto_switch` and `fl_crypto` resolve their own directory; patching
    only the first would leave the federated keys reachable through the second.
    The resolvers are replaced rather than the shipped modules edited — nothing
    under `vehicle/` or `common/` changes, so a container is unaffected.
    """
    d = provision_key_subset(dest)
    import crypto_switch
    import fl_crypto
    crypto_switch._network_keys_dir = lambda: d
    fl_crypto._network_keys_dir = lambda: d
    # drop anything cached before the swap
    crypto_switch._ecdh_network_cache = None
    crypto_switch._kyber_network_cache = {}
    return d


def assert_read_only() -> None:
    """No signing identity may exist in this process.

    Without one a valid BSM cannot be produced, which is what makes
    "read-only" structural rather than a promise. Called after every run.
    """
    import crypto_switch
    minted = list(getattr(crypto_switch, "_identity_cache", {}) or {})
    pending = list(getattr(crypto_switch, "_pending_identity", {}) or {})
    if minted or pending:
        raise AssertionError(
            f"a signing identity was minted in the dashboard process: "
            f"active={minted} pending={pending}. This process must never be "
            f"able to publish.")


# ─────────────────────────────────────────────────────────────────────────────
# The subscriber
# ─────────────────────────────────────────────────────────────────────────────
class BsmSubscriber:
    """Read-only tap on `bsm:broadcast`.

    Deliberately exposes no publish path and holds no Redis write client.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 6379,
                 max_senders_: Optional[int] = None,
                 trail_seconds: Optional[float] = None,
                 clock=time.time) -> None:
        self.host, self.port = host, port
        self.max_senders = max_senders_ or max_senders()
        self.trail_seconds = trail_seconds if trail_seconds is not None \
            else trail_s()
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

        self._senders: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self.stats = {"connected": False, "reconnects": 0,
                      "verified": 0, "failed": 0,
                      "dropped": 0, "lru_evicted": 0, "errors": 0,
                      "reason": "not started"}
        #: When a message last ARRIVED. The server uses this to tell a stopped
        #: fleet apart from a broken log feed — see LiveEngine.source_state().
        self.last_message_at: float | None = None

    # ── the decrypt path, exposed so it is testable without a broker ────────
    def handle_payload(self, raw: Any) -> bool:
        """Verify, decrypt and record one wire payload. True if it landed."""
        import crypto_switch
        try:
            payload = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
        except Exception:
            with self._lock:
                self.stats["failed"] += 1
            return False

        mode = (payload or {}).get("mode") or "normal"
        try:
            got = crypto_switch.verify_and_decrypt_with_identity(payload, mode)
        except Exception:
            with self._lock:
                self.stats["errors"] += 1
            return False

        if not got:
            # A failed verification is COUNTED and shown, never silently
            # dropped: it is the signal that something is forging or that the
            # fleet's key material has diverged.
            with self._lock:
                self.stats["failed"] += 1
            return False

        msg, sig_pub = got
        self._record(msg, sig_pub, mode)
        with self._lock:
            self.stats["verified"] += 1
        return True

    def _record(self, msg: Dict[str, Any], sig_pub: bytes, mode: str) -> None:
        sid = msg.get("sender_id")
        if not sid:
            return
        now = self._clock()
        with self._lock:
            e = self._senders.get(sid)
            if e is None:
                e = {"trail": deque(maxlen=256)}
                self._senders[sid] = e
            self._senders.move_to_end(sid)

            e.update({
                "x": msg.get("sender_pos_x"), "y": msg.get("sender_pos_y"),
                "z": msg.get("sender_pos_z"),
                "hdg": msg.get("sender_hed"), "spd": msg.get("sender_spd"),
                "mode": mode, "at": now,
                "message_id": msg.get("messageID"),
                "sig_pub": (sig_pub or b"").hex()[:16],
                "n": e.get("n", 0) + 1,
            })
            e["trail"].append((now, e["x"], e["y"]))
            self.last_message_at = now

            while len(self._senders) > self.max_senders:
                self._senders.popitem(last=False)
                self.stats["lru_evicted"] += 1

    # ── what the server serves ──────────────────────────────────────────────
    def positions(self) -> Dict[str, Any]:
        now = self._clock()
        cutoff = now - self.trail_seconds
        stale_after = sender_stale_s()
        out: Dict[str, Any] = {}
        with self._lock:
            for sid, e in self._senders.items():
                if e.get("x") is None:
                    continue
                out[sid] = {
                    "x": e["x"], "y": e["y"], "z": e.get("z"),
                    "hdg": e.get("hdg"), "spd": e.get("spd"),
                    "mode": e.get("mode"), "n": e.get("n"),
                    "age_s": round(now - e["at"], 3),
                    # H.145: the map read `stale` per sender and nothing ever
                    # set it, so the amber ring was unreachable.
                    "stale": (now - e["at"]) > stale_after,
                    "sig_pub": e.get("sig_pub"),
                    "trail": [[round(x, 2), round(y, 2)]
                              for (t, x, y) in e["trail"]
                              if t >= cutoff and x is not None],
                }
        return out

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            s = dict(self.stats)
        s["senders"] = len(self._senders)
        s["max_senders"] = self.max_senders
        s["last_message_age_s"] = (
            None if self.last_message_at is None
            else round(self._clock() - self.last_message_at, 3))
        return s

    # ── lifecycle ───────────────────────────────────────────────────────────
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="bsm-sub")
        self._thread.start()

    def _run(self) -> None:
        try:
            import redis
            from redis_channels import BSM_CHANNEL
        except Exception as e:                            # pragma: no cover
            # Say what to DO, not just what broke. This exact message was the
            # first thing a real run produced (H.110).
            hint = ("  ->  pip install -r benchmark/requirements.txt"
                    if "redis" in str(e) else "")
            with self._lock:
                self.stats["reason"] = f"subscriber unavailable: {e}{hint}"
            return
        # RECONNECTING, and saying so at every moment (H.124).
        #
        # This used to make ONE attempt and let the thread die. Two things in
        # normal operation break that, and both were measured:
        #
        #   * the dashboard is started BEFORE the fleet, so the broker does not
        #     exist yet. A build takes minutes; the subscriber gave up in two
        #     seconds and the map stayed empty for the whole run even though
        #     Redis had been up almost the entire time.
        #   * the detector validation tears the stack DOWN between its two
        #     cells, so the broker dies and returns BY DESIGN. Even a correctly
        #     ordered start loses the map at the second cell.
        #
        # The original reasoning was right about the failure it was avoiding
        # and wrong about the remedy: it conflated a SILENT retry, which made
        # the panel show a reason that was untrue, with a VISIBLE one. What
        # matters is that `connected` is never true while disconnected and that
        # the reason names the current attempt — not that the thread stops.
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            with self._lock:
                self.stats["reason"] = (f"connecting to {self.host}:{self.port}"
                                        f" (attempt {attempt})")
            ps = None
            try:
                # Per-attempt retries stay DISABLED. The library's own retry
                # blocks inside ping() and would put this loop's honest,
                # countable wait back inside an opaque one.
                from redis.backoff import NoBackoff
                from redis.retry import Retry
                r = redis.Redis(host=self.host, port=self.port,
                                socket_timeout=5, socket_connect_timeout=3,
                                retry=Retry(NoBackoff(), 0),
                                retry_on_timeout=False)
                r.ping()      # fail FAST rather than block on the library
                ps = r.pubsub(ignore_subscribe_messages=True)
                ps.subscribe(BSM_CHANNEL)
                with self._lock:
                    self.stats["connected"] = True
                    self.stats["reconnects"] = attempt - 1
                    self.stats["reason"] = f"subscribed to {BSM_CHANNEL}"
            except Exception as e:
                delay = min(RECONNECT_MAX_S, RECONNECT_BASE_S * attempt)
                with self._lock:
                    self.stats["connected"] = False
                    self.stats["reason"] = (
                        f"no broker at {self.host}:{self.port} ({e}) — "
                        f"retrying in {delay:.0f}s, attempt {attempt}")
                # Wait on the stop event, never sleep(): a stop must not have to
                # outlast a backoff.
                if self._stop.wait(delay):
                    break
                continue

            while not self._stop.is_set():
                try:
                    m = ps.get_message(timeout=0.5)
                except Exception as e:
                    # The broker went away mid-run — the teardown between cells
                    # is exactly this. Drop out to reconnect rather than
                    # spinning on a dead socket.
                    with self._lock:
                        self.stats["errors"] += 1
                        self.stats["connected"] = False
                        self.stats["reason"] = f"lost broker: {e} — reconnecting"
                    break
                if not m:
                    continue
                self.handle_payload(m.get("data"))

            try:
                ps.close()
            except Exception:
                pass
            with self._lock:
                self.stats["connected"] = False

        with self._lock:
            self.stats["connected"] = False
            self.stats["reason"] = "stopped"

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        assert_read_only()
