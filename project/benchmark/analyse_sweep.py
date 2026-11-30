#!/usr/bin/env python3
"""
analyse_sweep.py — Phase 9, turns fleet-run logs into Paper-1-comparable rows
=============================================================================
Consumes the logs written by run_penetration_sweep.sh (or a single
docker-compose log / exported CSV) and reports runtime detection behaviour per
attack-penetration and fleet-size bucket.

Regexes below were derived from the REAL run log
`docker-logs-2026-08-04T17-16-06.579Z.csv`, not from the source that emits
them — if a log format changes, this reports zero rather than silently
mismatching, and --show-unmatched will say so.

WHAT IS AND IS NOT DERIVABLE FROM LOGS
--------------------------------------
Derivable, because ground truth is in the sender id (attacker_* vs vehicle_*):
  - true positives, false positives, runtime precision
  - subtype-naming correctness against the attacker's configured attack
  - crypto escalation/revert symmetry
  - FL round progress and Krum selections

NOT derivable: runtime RECALL. Vehicles log verdicts, not a denominator of
attacker messages received-but-not-flagged. Any recall number from these logs
would be invented. Stage 1's offline Test recall (0.7252) is the real one and
is reported by benchmark_ids.py.

Usage:
    python3 benchmark/analyse_sweep.py --dir benchmark/results/sweep
    python3 benchmark/analyse_sweep.py --log docker-logs-....csv
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.class_taxonomy import (  # noqa: E402
    ATTACK_FAMILY, is_stage1_only, STAGE1_ONLY_CLASSES)

# Two DIFFERENT tiers, and conflating them produces wrong numbers — this cost
# a debugging round when the analyser first reported 88 verdicts against a
# known-good 2,601.
#
#   tier A "verdict"   — every per-message IDS decision. Two shapes: one where
#                        Stage 2 named a subtype, one where the window was too
#                        short so the subtype is 'unknown'.
#   tier B "blacklist" — the much rarer escalation that also flips crypto mode.
#                        A strict subset of tier A.
RE_V_NAMED = re.compile(r"\[IDS\] sender=(\S+) class='([^']*)' stage1_prob=([\d.]+)")
# H.38: the vehicle now APPENDS family + family_conf to the same line. Matched
# with a SEPARATE optional-tail regex rather than by extending RE_V_NAMED, so
# logs from before H.38 keep parsing byte-for-byte identically — the analysers
# must read every run ever captured, not just the newest format.
RE_V_FAMILY = re.compile(r"family='([^']*)' family_conf=([\d.]+)")
RE_V_UNKNOWN = re.compile(r"\[IDS\] sender=(\S+) malicious \(stage1_prob=([\d.]+)\) but window")
# H.75.11: the vehicle logs the operating point AND where it came from.
RE_THRESH_SRC = re.compile(
    r"Stage 1 calibrated threshold: ([\d.]+) \[source: ([^\]]+)\]")
RE_BLACKLIST = re.compile(
    r"CONFIRMED MALICIOUS \((\w+)\): sender='([^']+)' class='([^']*)'(?: conf=([\d.]+))?")
RE_KRUM_SEL = re.compile(r"\[Krum\] Round (\d+): SELECTED (\S+) \(id=(\w+)")
# H.20/H.24: a round can fail to support a robustness claim in THREE different
# ways, and lumping them together (or worse, counting them as selections)
# overstates the claim. They are counted separately and reported separately.
#
#   DEGENERATE  n <= f+2, so k = n-f-2 <= 0 and Krum sums zero distances
#   TIED        enough clients, but every score is identical -> arbitrary pick
#   VACUOUS     every client reported an empty buffer -> identical updates
#
# Only SELECTED lines are Byzantine-robust selections. Before H.24 the server
# emitted SELECTED for tied and vacuous rounds too: three real runs logged
# "156/156 valid (100.0%)" while 153 of those selections came from clients with
# no data at all. A log from that build will show 0 tied/vacuous here — that is
# the old server not reporting them, NOT a clean run.
RE_KRUM_DEGEN = re.compile(r"\[Krum\] Round (\d+): DEGENERATE")
RE_KRUM_TIED  = re.compile(r"\[Krum\] Round (\d+): TIED")
RE_KRUM_VAC   = re.compile(r"\[Krum\] Round (\d+): VACUOUS")
# Emitted when SOME clients had data and some did not. Not a round outcome —
# the round can still be valid — but a high count means the fleet is mostly
# idle and the valid rounds rest on a small pool.
RE_KRUM_FILTER = re.compile(r"\[Krum\] Round (\d+): excluding (\d+)/(\d+) client")
RE_ROBUSTNESS = re.compile(
    r"\[Robustness\] Through round (-?\d+): (\d+)/(\d+) rounds VALID")
RE_MODE = re.compile(r"Crypto mode: (\w+) → (\w+)")
RE_ROUND = re.compile(r"\[Strategy\] Round (\d+):")
RE_ATK_REPLAY = re.compile(r"\[AttackerReplay:(\S+?)\] replaying REAL '([^']+)'")
# H.33 — campaign boundaries. `[Campaign] Starting ... for N messages` gives
# both the class AND the denominator for a detection rate; the `ended` line
# closes the window. The attacker cycles campaigns since H.26, so a run has
# many of these and each verdict must be attributed to the one that was live.
#
# H.40 — the ID is now CAPTURED, not skipped. The penetration sweep runs up to
# 15 attackers concurrently (20 vehicles x 0.75), each cycling its own
# campaigns, so "the campaign in flight" stopped being a single thing. Keying
# by attacker means a verdict about attacker_07 is scored against the class
# attacker_07 was replaying, not whichever attacker happened to start last.
#
# Every run captured to date already logs the id (`[attacker_01] [Campaign]
# Starting REAL ...`), so this parses historical logs unchanged. The ID-less
# fallback below exists only so a hand-trimmed log cannot silently drop every
# campaign; it attributes to a single synthetic attacker.
RE_CAMPAIGN_START = re.compile(
    r"\[(\S+?)\] \[Campaign\] Starting REAL '([^']+)' replay for (\d+) messages")
RE_CAMPAIGN_END = re.compile(r"\[(\S+?)\] \[Campaign\] Campaign (?:\d+ )?ended")
RE_CAMPAIGN_START_NOID = re.compile(
    r"\[Campaign\] Starting REAL '([^']+)' replay for (\d+) messages")
RE_CAMPAIGN_END_NOID = re.compile(r"\[Campaign\] Campaign (?:\d+ )?ended")
SOLE_ATTACKER = "attacker_?"          # key used when a line carries no id
# Used to count receivers for the detection-rate denominator. Every benign
# vehicle logs this once at startup.
RE_VEHICLE_INIT = re.compile(r"\[(vehicle_\d+)\] Initialising benign vehicle")
# A discarded message never reaches the IDS, so it must not sit in the
# detection denominator. Counted so the per-class table can say when its own
# rates are unsafe rather than quietly reporting them (H.27.4).
RE_DISCARD = re.compile(r"REPLAY/SKEW REJECTED")
# H.50: the dt_sender timing probe. dt_sender is computed from the DATASET's
# simulated receive time in training but from WALL CLOCK at runtime, and
# dt_sender_roll_std is the 4th most important feature in the deployed booster.
# These summaries are what makes the gap measurable instead of inferred.
RE_TIMING = re.compile(
    r"\[TimingProbe:(\S+?)\] dt_sender n=(\d+) senders=(\d+) "
    r"mean=([\d.]+) std=([\d.]+) p50=([\d.]+) p95=([\d.]+) p99=([\d.]+) "
    r"min=([\d.]+) max=([\d.]+)")


# H.62: the receive-path profiler. `busy_total` is the decisive figure — the
# fraction of wall time the event loop's single core spent inside the two
# synchronous per-message calls. Near 1.0 means SATURATED, and moving that work
# to an executor cannot add throughput on a 1-core container.
RE_RXPROF = re.compile(
    r"\[RxProfile:(\S+?)\] window=([\d.]+)s msgs=(\d+) discards=(\d+) "
    r"throughput=([\d.]+)/s busy_total=([\d.]+)")
RE_RXPROF_STAGE = re.compile(
    r"(verify|ingest|stage2): n=(\d+) mean=([\d.]+)ms p50=([\d.]+)ms "
    r"p95=([\d.]+)ms p99=([\d.]+)ms max=([\d.]+)ms busy=([\d.]+)")


# ── H.122: per-service telemetry ────────────────────────────────────────────
# Thirty-odd message shapes were being printed and consumed by nothing. These
# are the ones that carry state a reader needs: what each attacker is doing
# right now, how hard it is poisoning, what each vehicle's local training is
# converging to, and what the server decided.
#
# ATTACKER. Not one attacker metric was surfaced anywhere before this, which is
# why the dashboard had no attacker tab to put them in.
RE_ATK_INIT = re.compile(
    r"\[(attacker_\d+)\] Attacker initialised\. attack_mode='([^']*)'")
RE_ATK_CAMPAIGN_SWITCH = re.compile(
    r"\[AttackerReplay:(attacker_\d+)\] campaign switched to REAL '([^']+)' "
    r"\(sender='([^']+)', (\d+) messages\)")
# H.141: the FIRST campaign never logs a "switched to" line — it is not a
# switch, it is the start. Until the SECOND campaign began, the Attacker tab
# therefore had no current class, sender or message count to show: measured at
# 165 s in dash_v1 and ~220 s in runf2, which reads as a broken panel rather
# than as a panel waiting. This line carries the same three facts and is
# printed as the attacker comes up.
RE_ATK_FIRST_CAMPAIGN = re.compile(
    r"\[AttackerReplay:(attacker_\d+)\] replaying REAL '([^']+)' traffic "
    r"from \S+ sender='([^']+)' \((\d+) real malicious messages")
RE_ATK_IDLE = re.compile(
    r"\[(attacker_\d+)\] \[Campaign\] Campaign (\d+) ended \S+ idle for "
    r"([\d.]+)s")
RE_ATK_LAP = re.compile(
    r"\[AttackerReplay:(attacker_\d+)\] replay looped \(lap (\d+)\)")
# The poisoning magnitudes. FL_POISON_STRENGTH scales the attack (H.75.4) and
# these two L2s are what it scales; without them the stealth axis is invisible.
RE_POISON_READY = re.compile(
    r"\[FLPoison:(\d+)\] Round (\d+) \S+ poisoned update ready\. "
    r"strength=([\d.]+) noise L2=([\d.]+) sent delta L2=([\d.]+)")
RE_POISON_GEN = re.compile(
    r"\[FLPoison:(\d+)\] Round (\d+) \S+ POISONING: generating (\d+) "
    r"label-flipped")

# VEHICLE — local training, which is the input to every FL round.
RE_CLIENT_FIT = re.compile(
    r"\[Client:(\d+)\] fit\(\) done: loss=([\d.]+) acc=([\d.]+)")
RE_CLIENT_EVAL = re.compile(
    r"\[Client:(\d+)\] evaluate\(\) round=(\d+): loss=([\d.]+) acc=([\d.]+) "
    r"\(val_windows=(\d+)\)")
# H.117 added `anchor=` and `classes=`; a log without them predates the anchor.
RE_TRAINER = re.compile(
    r"\[ContinualTrainer\] Stage 2 dataset: total_windows=(\d+) train=(\d+) "
    r"val=(\d+)(?: anchor=(\d+) classes=(\d+))?")
# The H.47 gate's PRE-blacklist state — a detection that did not yet act.
RE_SUSPECTED = re.compile(
    r"\[(vehicle_\d+)\] \S+ ATTACK SUSPECTED: sender='([^']+)' class='([^']*)' "
    r"conf=([\d.]+) \S+ (\d+)/(\d+) detections")
RE_PEER_ALERT = re.compile(r"\[Controller:(vehicle_\d+)\] Received peer alert")
RE_SESSION_BOUNDARY = re.compile(
    r"\[IDS\] (\S+): trajectory session boundary")
RE_KEY_ACTIVATED = re.compile(r"Activated identity keys: (\S+), (\S+)")
# H.125: which mode each vehicle is in NOW. The transitions were logged from the
# start and never surfaced, so the crypto tab could say how many escalations had
# happened but not whether anyone was still escalated.
RE_MODE_CHANGE = re.compile(
    r"\[Controller:(vehicle_\d+)\] Crypto mode: (\w+) . (\w+)")

# FL SERVER.
RE_FEDPROX = re.compile(
    r"\[FedProx\] fit_config round=(\d+): epochs=(\d+) batch=(\d+) "
    r"mu=([\d.]+) lr=([\d.]+)")
RE_AGG_METRICS = re.compile(
    r"\[AggregationMetrics\] Round (\d+): n=(\d+) selected='([^']*)' "
    r"score=([\d.]+) mean=([\d.]+) std=([\d.]+) (\S+)")
RE_DETECTOR = re.compile(
    r"\[FLAttackDetector\] Round (\d+): (?:No anomalies detected|FLAGGED (\d+) "
    r"suspected poisoners: \[([^\]]*)\]) \((?:rule=(\w+) )?threshold=([\d.]+)")
RE_DETECTOR_PERSIST = re.compile(
    r"PERSISTENT POISONER identified: client='([^']+)'")
RE_ROBUST_RUNNING = re.compile(
    r"\[Robustness\] Through round (\d+): (\d+)/(\d+) rounds VALID \(([\d.]+)%\)")
RE_CHECKPOINT = re.compile(r"\[Server\] Checkpoint saved")


#: A fresh `docker compose up` starts a new fl_server, which banners itself.
#: That banner is the only reliable mark of "a different fleet starts here":
#: container names repeat, and round numbers restart on a checkpoint reload too
#: (H.112.4), so neither can be used.
RE_SESSION_START = re.compile(
    r"V2V IDS Federated Learning Server")


def segments(text: str):
    """Character offsets at which each run segment begins.

    A run script that brings the stack up twice — the penetration sweep does
    it once per cell — writes BOTH into one live log. Every number computed
    over the whole file is then a sum across two different fleets, which is how
    the dashboard header kept reporting 15 benign and 5 attackers while a
    second, 20-benign cell was running (H.125).

    The detector validation was the run that exposed this; it is one cell since
    H.130, so it is no longer the example, but the hazard is unchanged for any
    script that brings the stack up more than once.

    Returns [0] for a single-segment log, so a caller can always use the last.
    """
    starts = [m.start() for m in RE_SESSION_START.finditer(text)]
    if not starts:
        return [0]
    # Everything before the first banner is the fleet coming up; it belongs to
    # the first segment rather than to a segment of its own.
    starts[0] = 0
    return starts


def _last(rx, text, cast=None):
    """The LAST match's groups, or None. Live panels want current state, not a
    history, and a history would grow without bound on a long run."""
    m = None
    for m in rx.finditer(text):
        pass
    if m is None:
        return None
    g = m.groups()
    return [cast(x) if (cast and x is not None) else x for x in g]


def telemetry(text: str) -> dict:
    """Per-service state the metric tiers do not carry.

    Deliberately SEPARATE from the verdict/blacklist tiers: nothing here feeds
    a precision, a detection rate or a robustness figure, and mixing it in
    would let a display field drift into a metric. Everything is either a COUNT
    of a logged event or the LAST value the log printed.
    """
    atk: dict = {}

    def _a(who):
        return atk.setdefault(who, {
            "attack_mode": None, "current_class": None, "current_sender": None,
            "current_messages": None, "campaigns": 0, "laps": 0,
            # H.149. The campaign fields below are STICKY — they describe the
            # last campaign this attacker STARTED, and they stay put through
            # the 15-45s idle gap that follows it. Nothing said which of the
            # two states the attacker was in, so a finished campaign's class,
            # sender and message count were displayed as though still in
            # flight for the whole gap. This is that missing bit: True when
            # the most recent campaign event was an END.
            "idle": False,
            "idle_s_last": None, "poison_rounds": 0, "poison_windows_last": None,
            "poison_strength": None, "poison_noise_l2": None,
            "poison_delta_l2": None, "poison_last_round": None,
            # H.127. Which Sybil experiment this is, read from the log rather
            # than assumed. The multi-identity path (H.79) names its sender
            # "<N phantom identities>"; the single-identity replay names one
            # real recorded vehicle. They are DIFFERENT EXPERIMENTS and are
            # never combined, so a display that cannot tell them apart will
            # eventually label one as the other.
            "sybil_multi": False,
            # H.129. `attack_mode` is the CONFIGURED string, and
            # ATTACK_MODE=random is one string however many classes it picks.
            # A tile counting it read "1 attack class" for a run that replayed
            # twelve. This is what was actually sent.
            "classes_seen": []})

    for m in RE_ATK_INIT.finditer(text):
        _a(m.group(1))["attack_mode"] = m.group(2).split(",")
    # First, so a later real switch overwrites it rather than the reverse.
    for m in RE_ATK_FIRST_CAMPAIGN.finditer(text):
        e = _a(m.group(1))
        e["current_class"] = m.group(2)
        e["current_sender"] = m.group(3)
        e["current_messages"] = int(m.group(4))
        if m.group(2) not in e["classes_seen"]:
            e["classes_seen"].append(m.group(2))
        # Not counted here: the `Starting REAL` scan below owns the count,
        # and this line and that one describe the same campaign.

    for m in RE_ATK_CAMPAIGN_SWITCH.finditer(text):
        e = _a(m.group(1))
        e["current_class"] = m.group(2)
        e["current_sender"] = m.group(3)
        e["current_messages"] = int(m.group(4))
        # Sticky: the campaign that used phantoms may already have ended, and
        # the run is still a multi-identity run.
        if "phantom identit" in m.group(3):
            e["sybil_multi"] = True
        if m.group(2) not in e["classes_seen"]:
            e["classes_seen"].append(m.group(2))
    # An attacker's FIRST campaign starts without a "switched to" line, so a
    # switch-only scan misses it: dash_v1 replayed 12 classes and this counted
    # 11, with `suddenStop` invisible because it happened to be a first
    # campaign. The start line carries the same class name.
    for m in RE_CAMPAIGN_START.finditer(text):
        who = m.group(1)
        if who.startswith("attacker") and ":" not in who:
            e = _a(who)
            # Counted HERE, not on the switch line. `Starting REAL` is emitted
            # for the first campaign AND for every switch, so it is one line
            # per campaign with no special case; counting switches missed each
            # attacker's first (18 of 25 on dash_v1).
            e["campaigns"] += 1
            if m.group(2) not in e["classes_seen"]:
                e["classes_seen"].append(m.group(2))

    for m in RE_ATK_IDLE.finditer(text):
        _a(m.group(1))["idle_s_last"] = float(m.group(3))
    for m in RE_ATK_LAP.finditer(text):
        e = _a(m.group(1))
        e["laps"] = max(e["laps"], int(m.group(2)))

    # H.149 — running, or between campaigns?
    #
    # Every other field here is built by a separate pass over the whole text,
    # which is what loses the ordering: a campaign start and the campaign end
    # that follows it are found by different scans and neither knows which came
    # last. So the two are compared by POSITION, which is the only ordering
    # information a whole-text scan still has. Positions are byte offsets into
    # one string, so this needs no timestamp and is unaffected by the
    # whole-second log resolution of FINDINGS §30.
    #
    # An attacker with no campaign lines at all (one known only from its
    # FLPoison lines) has neither offset and is reported running=not-idle,
    # which is the same thing its empty campaign fields already say.
    last_start: dict = {}
    last_end: dict = {}
    for m in RE_CAMPAIGN_START.finditer(text):
        who = m.group(1)
        if who.startswith("attacker") and ":" not in who:
            last_start[who] = m.start()
    for m in RE_CAMPAIGN_END.finditer(text):
        who = m.group(1)
        if who.startswith("attacker") and ":" not in who:
            last_end[who] = m.start()
    for who, e in atk.items():
        e["idle"] = last_end.get(who, -1) > last_start.get(who, -1)

    # FLPoison logs a NUMERIC id (FLPoison:5), the campaign lines log
    # attacker_05. Zero-padding is what joins them; a log whose two halves
    # disagree simply leaves the poison fields on their own key rather than
    # silently attaching them to the wrong attacker.
    for m in RE_POISON_READY.finditer(text):
        e = _a(f"attacker_{int(m.group(1)):02d}")
        e["poison_rounds"] += 1
        e["poison_last_round"] = int(m.group(2))
        e["poison_strength"] = float(m.group(3))
        e["poison_noise_l2"] = float(m.group(4))
        e["poison_delta_l2"] = float(m.group(5))
    for m in RE_POISON_GEN.finditer(text):
        _a(f"attacker_{int(m.group(1)):02d}")["poison_windows_last"] = int(m.group(3))

    fit = _last(RE_CLIENT_FIT, text)
    ev = _last(RE_CLIENT_EVAL, text)
    tr = _last(RE_TRAINER, text)
    veh = {
        "fit_loss": float(fit[1]) if fit else None,
        "fit_acc": float(fit[2]) if fit else None,
        "eval_round": int(ev[1]) if ev else None,
        "eval_loss": float(ev[2]) if ev else None,
        "eval_acc": float(ev[3]) if ev else None,
        "eval_val_windows": int(ev[4]) if ev else None,
        "trainer_total_windows": int(tr[0]) if tr else None,
        "trainer_train": int(tr[1]) if tr else None,
        "trainer_val": int(tr[2]) if tr else None,
        # None on a pre-H.117 log, which is the honest answer for a run that
        # had no anchor rather than a zero that reads like one that did.
        "trainer_anchor": int(tr[3]) if tr and tr[3] is not None else None,
        "trainer_classes": int(tr[4]) if tr and tr[4] is not None else None,
        "suspected_gated": sum(1 for _ in RE_SUSPECTED.finditer(text)),
        "peer_alerts": sum(1 for _ in RE_PEER_ALERT.finditer(text)),
        "session_boundaries": sum(1 for _ in RE_SESSION_BOUNDARY.finditer(text)),
        "key_activations": sum(1 for _ in RE_KEY_ACTIVATED.finditer(text)),
    }

    # Per-vehicle crypto mode: the LAST transition each one logged. A vehicle
    # that never changed mode is absent rather than assumed normal — it may
    # simply not have started yet, and "normal" would be a claim.
    modes: dict = {}
    for m in RE_MODE_CHANGE.finditer(text):
        modes[m.group(1)] = m.group(3)
    veh["crypto_modes"] = dict(sorted(modes.items()))
    veh["crypto_secure_now"] = sum(1 for v in modes.values() if v == "secure")

    fp = _last(RE_FEDPROX, text)
    ag = _last(RE_AGG_METRICS, text)
    de = _last(RE_DETECTOR, text)
    rb = _last(RE_ROBUST_RUNNING, text)
    srv = {
        "fedprox_round": int(fp[0]) if fp else None,
        "fedprox_epochs": int(fp[1]) if fp else None,
        "fedprox_batch": int(fp[2]) if fp else None,
        "fedprox_mu": float(fp[3]) if fp else None,
        "fedprox_lr": float(fp[4]) if fp else None,
        "agg_round": int(ag[0]) if ag else None,
        "agg_n": int(ag[1]) if ag else None,
        "agg_score": float(ag[3]) if ag else None,
        "agg_mean": float(ag[4]) if ag else None,
        "agg_std": float(ag[5]) if ag else None,
        "agg_note": ag[6] if ag else None,
        "detector_round": int(de[0]) if de else None,
        "detector_flagged": int(de[1]) if de and de[1] else 0,
        # None, not "mean_sigma": a log from before H.121 does not say, and
        # guessing which rule produced a threshold is how a reader concludes
        # the wrong thing about why nothing was flagged.
        "detector_rule": de[3] if de else None,
        "detector_threshold": float(de[4]) if de else None,
        "detector_persistent": sorted({m.group(1) for m in
                                       RE_DETECTOR_PERSIST.finditer(text)}),
        "robust_round": int(rb[0]) if rb else None,
        "robust_valid": int(rb[1]) if rb else None,
        "robust_total": int(rb[2]) if rb else None,
        "robust_pct": float(rb[3]) if rb else None,
        "checkpoints": sum(1 for _ in RE_CHECKPOINT.finditer(text)),
    }
    return {"attackers": atk, "vehicle": veh, "server": srv}


def _is_attacker(sender: str) -> bool:
    """Ground truth: the container role is encoded in the sender id."""
    return sender.startswith("attacker")


# H.61: `docker compose logs` does NOT interleave containers chronologically.
# It emits them in BLOCKS. Measured on a real sweep cell:
#
#     attacker-1     lines      0 ..  3,022
#     vehicle-3      lines  3,023 .. 17,102
#     vehicle-1      lines  4,813 .. 22,714
#
# Every campaign start AND end line therefore precedes the first verdict line.
# analyse() attributes verdicts to the campaign that was live, in a single
# ordered pass, so with the file in this order every completed campaign closes
# before any verdict arrives and scores tp=0 — while the verdict tier still
# counts 972 true positives. The per-class detection table read 0.0% for every
# class on a run that detected almost everything.
#
# The timestamps are correct; only the line ORDER is not. Sorting by timestamp
# restores the assumption the ordered pass is built on.
# H.105 / FINDINGS 30.5 — TWO timestamp formats, and a file carries one of them.
#
#   HH:MM:SS      the application logger's own stamp. WHOLE SECONDS. Every run
#                 up to and including the sweep was captured this way, and
#                 100% of 108,250 timestamped lines shared their second with
#                 another container.
#   RFC3339 nano  what `docker compose logs -t` prepends. Verified on the fleet
#                 host to carry 9 fractional digits (H.112.6).
#
# BOTH halves of the fix were needed, which is why "-t alone fixes nothing":
# the \b below does not match inside an RFC3339 prefix (the `T` before the hour
# is a word character, so there is no boundary), and the pattern had no
# fractional group to put the digits in. Widened here; the capture scripts now
# pass `-t`.
RE_TS_NANO = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?Z")
RE_TS = re.compile(r"\b(\d{2}):(\d{2}):(\d{2})(?:[.,](\d{1,9}))?\b")


def _frac(digits) -> float:
    """Fractional seconds from a 1-to-9 digit string. '5' is 0.5, not 5e-9."""
    return int(digits.ljust(9, "0")) / 1e9 if digits else 0.0


def line_times(lines):
    """One time per line, in seconds. THE timestamp parser for this project.

    Returns `(times, mode, n_stamped)`. A line carrying no stamp of its own — a
    wrapped traceback, a banner — inherits the previous line's time, so it
    travels with the line it belongs to. Lines BEFORE the first stamp get
    `None`: there is nothing to inherit, and each caller decides where they go.

    **The file picks ONE mode and every line is read in it.** Mixing would
    produce incomparable keys — nanosecond mode returns seconds since the
    epoch, second mode seconds within a day — and sorting a list holding both
    would interleave 1.7e9 with 69,000 and destroy the order it was called to
    establish. A file is read in nanosecond mode when at least half its lines
    carry an RFC3339 stamp.

    Nanosecond mode needs no midnight handling: the date is on the line. Second
    mode keeps it, per container — a large BACKWARDS jump within one
    container's own stream is a new day, not a reordering.
    """
    n_nano = sum(1 for ln in lines if RE_TS_NANO.search(ln))
    nano = n_nano >= max(1, len(lines) // 2)

    times, day, prev_per_container = [], {}, {}
    last, n_stamped = None, 0
    for ln in lines:
        t = None
        if nano:
            m = RE_TS_NANO.search(ln)
            if m:
                t = (datetime(int(m.group(1)), int(m.group(2)),
                              int(m.group(3)), int(m.group(4)),
                              int(m.group(5)), int(m.group(6)),
                              tzinfo=timezone.utc).timestamp()
                     + _frac(m.group(7)))
        else:
            m = RE_TS.search(ln)
            if m:
                t = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                     + int(m.group(3)) + _frac(m.group(4)))
                c = ln.split("|")[0].strip() if "|" in ln else ""
                p = prev_per_container.get(c)
                if p is not None and t < p - 43200:
                    day[c] = day.get(c, 0) + 1
                prev_per_container[c] = t
                t += 86400 * day.get(c, 0)
        if t is None:
            t = last
        else:
            last = t
            n_stamped += 1
        times.append(t)
    return times, ("rfc3339-nano" if nano else "hh:mm:ss"), n_stamped


def chronological(text: str) -> str:
    """Re-order log lines by their embedded timestamp.

    Stable, so lines the timestamp cannot separate keep their original relative
    order — which within one container is the true order. On an HH:MM:SS
    capture that stability does real work: FINDINGS 30 measured 100% of
    timestamped lines sharing their second with another container, so the sort
    orders by second and preserves arrival order inside it, and per-class
    detection rates carry ~0.7 pp of ordering ambiguity as a result. On a `-t`
    capture the nanosecond field separates them and the ambiguity is gone.

    Returns the text unchanged when fewer than half the lines carry a
    timestamp: an unparseable format must not be silently reshuffled.
    """
    lines = text.splitlines()
    if not lines:
        return text

    times, _mode, n_ts = line_times(lines)
    if n_ts < len(lines) // 2:
        return text
    # A leading line with nothing to inherit sorts to the top, as it did when
    # the sentinel was -1: it is a banner, and it belongs before the run.
    first = min((t for t in times if t is not None), default=0.0)
    keys = [first - 1.0 if t is None else t for t in times]
    order = sorted(range(len(lines)), key=lambda i: (keys[i], i))
    return "\n".join(lines[i] for i in order)


def _fold_campaigns(campaigns: list, n_receivers, *, only_complete: bool):
    """Aggregate campaigns into per-class detection and naming.

    ONE definition, used twice (H.144). `only_complete=True` is the metric:
    the final campaign of a run is cut short whenever the operator stops the
    containers, and including it understates that class badly (H.28 — a
    `suddenConstantSpeed` campaign got 20 s of a 195-message run and scored
    0.0%). `only_complete=False` is the live view, which needs to show a class
    the moment it starts rather than when it ends.

    Denominator is `messages_sent x receivers`: Redis broadcast delivers every
    BSM to every vehicle and each classifies independently. That is only valid
    at ZERO replay discards — a discarded message never reaches the IDS and
    would inflate the denominator (H.27.4).

    The completed/in-flight split is present ONLY in the live variant: in the
    metric it would be a constant (in-flight 0, complete == campaigns), and the
    metric's payload must keep exactly the keys it has always had.
    """
    per_class: dict[str, dict] = {}
    for c in campaigns:
        if only_complete and not c["complete"]:
            continue
        e = per_class.setdefault(c["class"], {"campaigns": 0, "messages_sent": 0,
                                              "detected": 0, "named_correct": 0,
                                              "family_correct": 0,
                                              "family_logged": 0,
                                              "family_conf_sum": 0.0,
                                              "campaigns_complete": 0,
                                              "campaigns_in_flight": 0})
        e["campaigns"] += 1
        e["campaigns_complete" if c["complete"] else "campaigns_in_flight"] += 1
        e["messages_sent"] += c["messages_sent"]
        e["detected"] += c["tp"]
        e["stage1_only"] = is_stage1_only(c["class"])
        true_fam = ATTACK_FAMILY.get(c["class"])
        e["true_family"] = true_fam
        # H.46 — CORRECTED. H.42 scored a stage1-only class as naming=n/a and
        # credited EVERY detection as family-correct, on the reasoning that
        # Stage 2 can never name it so measuring naming is measuring the
        # taxonomy. run1_v12 showed that reasoning is wrong at runtime:
        #
        #   during trafficCongestionSybil campaigns, 97.5% of verdicts WERE
        #   named by Stage 2 — 1,173 as suddenConstantSpeed, 302 as dosAttack —
        #   and the logged families were 79.4% SpeedFalsification against only
        #   20.1% DoS_Sybil.
        #
        # So H.42 reported 100% family accuracy where the measured value is
        # 20.1%. It manufactured a result.
        #
        # WHY THE PREMISE FAILED. "Many phantom identities each sending ~1
        # message" is true of the DATASET. It is NOT true of our runtime: the
        # attacker replays every Sybil row under its OWN single identity, so
        # the per-sender window fills normally and Stage 2 names it — wrongly,
        # since trafficCongestionSybil is not in its 14-class output space.
        #
        # Every class is now scored the same way, from what was actually
        # logged. `stage1_only` stays as METADATA so the reporter can explain
        # WHY a structurally-unnameable class scores 0% naming — but the 0% is
        # shown, not suppressed.
        e["named_correct"] += c["named"].get(c["class"], 0)
        # Family accuracy from the LOGGED family, not re-derived here — one
        # definition, emitted at source (common/class_taxonomy.py).
        e["family_correct"] += c["fam"].get(true_fam, 0) if true_fam else 0
        e["family_logged"] += sum(c["fam"].values())
        e["family_conf_sum"] += sum(c["fam_conf"])
    for cls, e in per_class.items():
        e["possible"] = e["messages_sent"] * n_receivers if n_receivers else None
        e["detection_rate"] = (e["detected"] / e["possible"]
                               if e["possible"] else None)
        e["naming_accuracy"] = (e["named_correct"] / e["detected"]
                                if e["detected"] else None)
        # None, not 0.0, when the run predates H.38 — "no family was logged" and
        # "the family was always wrong" must not look the same.
        e["family_accuracy"] = (e["family_correct"] / e["family_logged"]
                                if e["family_logged"] else None)
        e["mean_family_confidence"] = (e["family_conf_sum"] / e["family_logged"]
                                       if e["family_logged"] else None)
        if only_complete:
            # The metric's entries keep EXACTLY the keys they have always had.
            # `campaigns_in_flight` is 0 and `campaigns_complete` duplicates
            # `campaigns` here, so carrying them would add two fields to a
            # payload that a table, a test or a transcription may compare
            # wholesale — for no information.
            del e["campaigns_complete"], e["campaigns_in_flight"]
    return per_class


def analyse(text: str, receivers: int | None = None) -> dict:
    # H.61: restore chronological order BEFORE the ordered pass below, which
    # assumes it. `docker compose logs` groups by container, not by time.
    # Applied here rather than in main() so every caller — including the
    # dashboard — gets it, and so the two can never disagree.
    text = chronological(text)
    # ── H.33: attribute verdicts to the campaign that was RUNNING ────────────
    # This used to be `attacker_truth[attacker_id] = class`, a dict keyed by
    # attacker id and overwritten on every campaign. Correct when a run had
    # exactly one campaign — which was every run until H.26 fixed the attacker
    # to cycle. After that fix a 9-campaign run reported only the LAST class,
    # and `subtype_naming_accuracy` (computed as "is the named class in the
    # truth set") counted every verdict from the other eight campaigns as
    # WRONG. The metric collapsed toward zero for reasons unrelated to the IDS.
    #
    # Fixed by a single ORDERED pass: track which campaign is active and
    # attribute each attacker verdict to it. Uses line order rather than
    # timestamps so it works on both `docker compose logs` (no timestamps) and
    # the CSV export — both are chronological.
    campaigns: list[dict] = []
    # H.40: one live campaign PER ATTACKER, not one globally. With N attackers
    # running independent campaigns, a single `cur` attributed every verdict to
    # whichever attacker started most recently — so at 15 attackers roughly
    # 14/15 of the naming and detection numbers would have been scored against
    # the wrong ground truth.
    active: dict[str, dict] = {}
    n_discards = 0
    n_receivers = receivers
    seen_vehicles: set[str] = set()

    tiers = {
        "verdict":   {"tp": 0, "fp": 0, "by_class": {}, "fp_senders": {}},
        "blacklist": {"tp": 0, "fp": 0, "by_class": {}, "fp_senders": {}},
    }
    # H.145: WHICH senders were blacklisted, not just how many times. The live
    # map needs the identities to colour a marker; the tiers above are counts
    # and are left exactly as they were.
    blacklisted_senders: dict[str, int] = {}

    def _campaign_for(sender: str):
        """The campaign THIS sender was running, or None between campaigns.

        Falls back to the sole synthetic attacker for logs whose campaign lines
        carry no id, so single-attacker logs behave exactly as before.
        """
        if sender in active:
            return active[sender]
        if len(active) == 1 and SOLE_ATTACKER in active:
            return active[SOLE_ATTACKER]
        return None

    def record(tier: str, sender: str, cls: str):
        t = tiers[tier]
        if tier == "blacklist":
            blacklisted_senders[sender] = blacklisted_senders.get(sender, 0) + 1
        if _is_attacker(sender):
            t["tp"] += 1
            t["by_class"][cls] = t["by_class"].get(cls, 0) + 1
            cur = _campaign_for(sender)
            if tier == "verdict" and cur is not None:
                cur["tp"] += 1
                cur["named"][cls] = cur["named"].get(cls, 0) + 1
        else:
            t["fp"] += 1
            t["fp_senders"][sender] = t["fp_senders"].get(sender, 0) + 1

    for line in text.splitlines():
        if RE_DISCARD.search(line):
            n_discards += 1
            continue

        m = RE_VEHICLE_INIT.search(line)
        if m:
            seen_vehicles.add(m.group(1))
            continue

        m = RE_CAMPAIGN_START.search(line)
        if m:
            who, cls, n_msg = m.group(1), m.group(2), int(m.group(3))
        else:
            m = RE_CAMPAIGN_START_NOID.search(line)
            who, cls, n_msg = ((SOLE_ATTACKER, m.group(1), int(m.group(2)))
                               if m else (None, None, None))
        if who is not None:
            cur = {"attacker": who, "class": cls, "messages_sent": n_msg,
                   "tp": 0, "named": {}, "fam": {}, "fam_conf": [],
                   "complete": False}
            active[who] = cur
            campaigns.append(cur)
            continue

        m = RE_CAMPAIGN_END.search(line) or RE_CAMPAIGN_END_NOID.search(line)
        if m:
            # An idle gap for THIS attacker. Verdicts that arrive here are
            # trailing WINDOW_SIZE windows still resolving, plus L10 false
            # positives; they belong to no campaign, which is why the entry is
            # removed rather than left live. Other attackers keep running.
            who = m.group(1) if m.re is RE_CAMPAIGN_END else SOLE_ATTACKER
            ended = active.pop(who, None)
            if ended is None and len(active) == 1:
                # id present on the end line but not the start line (or vice
                # versa) — close the only thing that is open rather than leak it
                ended = active.pop(next(iter(active)))
            if ended is not None:
                ended["complete"] = True
            continue

        m = RE_V_NAMED.search(line)
        if m:
            record("verdict", m.group(1), m.group(2))
            fm = RE_V_FAMILY.search(line)
            cur = _campaign_for(m.group(1))
            if fm and _is_attacker(m.group(1)) and cur is not None:
                cur["fam"][fm.group(1)] = cur["fam"].get(fm.group(1), 0) + 1
                cur["fam_conf"].append(float(fm.group(2)))
            continue
        m = RE_V_UNKNOWN.search(line)
        if m:
            record("verdict", m.group(1), "unknown")
            continue
        m = RE_BLACKLIST.search(line)
        if m:
            record("blacklist", m.group(2), m.group(3))

    if n_receivers is None and seen_vehicles:
        n_receivers = len(seen_vehicles)

    # H.122. Separate from the tiers above on purpose — nothing in here feeds a
    # precision, a detection rate or a robustness figure.
    tele = telemetry(text)

    # ── H.50: dt_sender timing summaries ────────────────────────────────────
    timing: dict[str, list] = {}
    for m in RE_TIMING.finditer(text):
        who = m.group(1)
        timing.setdefault(who, []).append({
            "n": int(m.group(2)), "senders": int(m.group(3)),
            "mean": float(m.group(4)), "std": float(m.group(5)),
            "p50": float(m.group(6)), "p95": float(m.group(7)),
            "p99": float(m.group(8)), "min": float(m.group(9)),
            "max": float(m.group(10)),
        })

    # ── H.62: receive-path cost profile ─────────────────────────────────────
    # Pooled per receiver across every summary window. `busy_total` decides the
    # remedy for the replay/skew discards: BLOCKED (an executor helps) versus
    # SATURATED (it cannot, on a 1-core container).
    rx: dict[str, dict] = {}
    for line in text.splitlines():
        h = RE_RXPROF.search(line)
        if not h:
            continue
        who = h.group(1)
        e = rx.setdefault(who, {"windows": 0, "msgs": 0, "discards": 0,
                                "busy_total": [], "throughput": [],
                                "stages": {}})
        e["windows"] += 1
        e["msgs"] += int(h.group(3))
        e["discards"] += int(h.group(4))
        e["throughput"].append(float(h.group(5)))
        e["busy_total"].append(float(h.group(6)))
        for g in RE_RXPROF_STAGE.findall(line):
            st = e["stages"].setdefault(g[0], {"n": 0, "mean": [], "p99": [],
                                               "max": 0.0, "busy": []})
            st["n"] += int(g[1])
            st["mean"].append(float(g[2]))
            st["p99"].append(float(g[5]))
            st["max"] = max(st["max"], float(g[6]))
            st["busy"].append(float(g[7]))
    out_rx = {}
    for who, e in rx.items():
        n_w = max(e["windows"], 1)
        out_rx[who] = {
            "windows": e["windows"], "messages": e["msgs"],
            "discards": e["discards"],
            "mean_throughput_per_s": sum(e["throughput"]) / n_w,
            "mean_busy_total": sum(e["busy_total"]) / n_w,
            "peak_busy_total": max(e["busy_total"]) if e["busy_total"] else None,
            "stages": {
                k: {"n": v["n"],
                    "mean_ms": sum(v["mean"]) / max(len(v["mean"]), 1),
                    "p99_ms": max(v["p99"]) if v["p99"] else None,
                    "max_ms": v["max"],
                    "mean_busy": sum(v["busy"]) / max(len(v["busy"]), 1)}
                for k, v in e["stages"].items()},
        }

    escalations = reverts = 0
    for m in RE_MODE.finditer(text):
        if m.group(2) == "secure":
            escalations += 1
        elif m.group(2) == "normal":
            reverts += 1

    # H.112 — a SET here silently deduplicated across FL session restarts.
    # With FL_CONTINUOUS=0 the server runs session-per-checkpoint and the round
    # counter RESTARTS at 1 each time, so a run with 494 real rounds across 49
    # sessions reported "10 rounds (max 10), 457 Krum selections" — internally
    # contradictory, and understating the round count by 50x. Keep the sequence
    # and count occurrences; the marker is emitted exactly once per round
    # (verified: 590 occurrences / 590 distinct / 0 resets on a single-session
    # log, so no recorded figure moves).
    round_seq = [int(m.group(1)) for m in RE_ROUND.finditer(text)]
    rounds = set(round_seq)
    session_restarts = sum(1 for i in range(1, len(round_seq))
                           if round_seq[i] < round_seq[i - 1])
    krum_sel = [(int(m.group(1)), m.group(2)) for m in RE_KRUM_SEL.finditer(text)]
    krum_degen = [int(m.group(1)) for m in RE_KRUM_DEGEN.finditer(text)]
    krum_tied = [int(m.group(1)) for m in RE_KRUM_TIED.finditer(text)]
    krum_vac = [int(m.group(1)) for m in RE_KRUM_VAC.finditer(text)]
    filtered = [(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                for m in RE_KRUM_FILTER.finditer(text)]

    krum_total = len(krum_sel) + len(krum_degen) + len(krum_tied) + len(krum_vac)

    out: dict = {
        "attacker_ground_truth": sorted({c["class"] for c in campaigns}),
        "crypto_escalations": escalations,
        "crypto_reverts": reverts,
        "crypto_symmetric": escalations == reverts,
        # Total round EVENTS, not distinct numbers — see the note above.
        "fl_rounds_seen": len(round_seq),
        # The highest number reached in ANY session. With restarts this is the
        # length of the longest session, NOT the run's round count.
        "fl_max_round": max(rounds) if rounds else 0,
        "fl_session_restarts": session_restarts,
        "krum_selections": len(krum_sel),
        "krum_degenerate_rounds": len(krum_degen),
        "krum_tied_rounds": len(krum_tied),
        "krum_vacuous_rounds": len(krum_vac),
        "krum_rounds_total": krum_total,
        # Denominator is ALL four outcomes. Dividing selections by
        # selections+degenerate (the pre-H.24 formula) reported 100% on runs
        # where most rounds were tied or vacuous.
        "krum_valid_fraction": (
            len(krum_sel) / krum_total if krum_total else None),
        "rounds_with_empty_buffer_clients": len(filtered),
        "clients_excluded_empty_buffer": sum(f[1] for f in filtered),
        "receivers": n_receivers,
        "replay_discards": n_discards,
        "rx_profile": out_rx,
        "timing_probe": timing,
        "campaigns": campaigns,
        # H.40: the penetration sweep's independent variable. Derived from the
        # campaign lines rather than from the compose scale, so it reflects
        # attackers that actually RAN, not ones that were merely requested.
        "attackers": sorted({c["attacker"] for c in campaigns}),
        "n_attackers": len({c["attacker"] for c in campaigns}),
    }
    # Per-attacker view. At penetration 0.75 a single misbehaving replica would
    # otherwise be invisible inside a pooled aggregate.
    by_attacker: dict[str, dict] = {}
    for c in campaigns:
        a = by_attacker.setdefault(c["attacker"],
                                   {"campaigns": 0, "complete": 0,
                                    "classes": set(), "detected": 0,
                                    "named_correct": 0})
        a["campaigns"] += 1
        a["complete"] += 1 if c["complete"] else 0
        a["classes"].add(c["class"])
        a["detected"] += c["tp"]
        a["named_correct"] += c["named"].get(c["class"], 0)
    for a in by_attacker.values():
        a["classes"] = sorted(a["classes"])
        a["naming_accuracy"] = (a["named_correct"] / a["detected"]
                                if a["detected"] else None)
    out["per_attacker"] = by_attacker

    # ── Per-class detection, COMPLETED campaigns only ────────────────────────
    # The final campaign of a run is cut short whenever the operator stops the
    # containers, and including it understates that class badly (H.28: a
    # suddenConstantSpeed campaign got 20 s of a 195-message run and scored
    # 0.0%). A campaign counts only if it logged its `ended` line.
    #
    # Denominator is messages_sent x receivers: Redis broadcast delivers every
    # BSM to every vehicle and each classifies independently. This is only
    # valid when replay discards are ZERO — a discarded message never reaches
    # the IDS and would inflate the denominator (H.27.4).
    per_class = _fold_campaigns(campaigns, n_receivers, only_complete=True)
    out["per_class_detection"] = per_class
    # H.144 — the SAME fold, in-flight campaigns included. This is NOT a second
    # definition of the metric: `per_class_detection` above is the only key any
    # table, paper figure or sweep number reads, and it is unchanged. This one
    # exists because the live dashboard read the metric key and therefore showed
    # an empty Detection tab for the first two minutes of every run, while
    # verdicts were already arriving. Entries carry the completed/in-flight
    # split so the page can mark a class PROVISIONAL instead of reporting a rate
    # that is still accumulating.
    out["per_class_progress"] = _fold_campaigns(campaigns, n_receivers,
                                                only_complete=False)
    out["telemetry"] = tele
    out["campaigns_total"] = len(campaigns)
    out["campaigns_complete"] = sum(1 for c in campaigns if c["complete"])
    out["attack_classes_replayed"] = sorted({c["class"] for c in campaigns})
    # H.145 — sender -> times blacklisted, highest first. Both attackers and
    # (rarely) benign senders appear: a false positive that clears the H.47 gate
    # is blacklisted like any other, and the map must show that rather than
    # imply the set is the attacker roster.
    out["blacklisted_senders"] = dict(sorted(blacklisted_senders.items(),
                                             key=lambda kv: -kv[1]))
    if krum_total and not (krum_tied or krum_vac):
        out["krum_note"] = (
            "0 tied and 0 vacuous rounds. Confirm the server build is H.24 or "
            "later — earlier builds logged tied/vacuous rounds as SELECTED and "
            "cannot be distinguished from a genuinely clean run.")

    # Per-tier subtype accuracy against ALL classes replayed in the run. This
    # is a weaker statement than the per-campaign attribution above (a verdict
    # naming class A during a class-B campaign counts as "a real class"), and
    # it is kept only for continuity with earlier reports. Read
    # `per_class_detection` instead.
    truths = {c["class"] for c in campaigns}
    for name, t in tiers.items():
        total = t["tp"] + t["fp"]
        d = {
            "total": total,
            "true_positives": t["tp"],
            "false_positives": t["fp"],
            "precision": t["tp"] / total if total else None,
            "recall": None,  # see module docstring — not derivable from logs
            "named_subtypes_on_attackers": dict(sorted(
                t["by_class"].items(), key=lambda kv: -kv[1])),
            "false_positive_senders": dict(sorted(
                t["fp_senders"].items(), key=lambda kv: -kv[1])),
        }
        if truths and t["tp"]:
            d["subtype_naming_accuracy"] = sum(
                v for k, v in t["by_class"].items() if k in truths) / t["tp"]
            d["subtype_unknown_rate"] = t["by_class"].get("unknown", 0) / t["tp"]
        out[name] = d

    if out["verdict"]["total"] == 0:
        out["WARNING"] = ("no verdict lines matched — log format may have "
                          "changed, or the log is truncated. Do not read the "
                          "zeros below as a clean run.")

    # ── H.59: DID THE ATTACKER ACTUALLY RUN? ────────────────────────────────
    # A smoke test was launched with ATTACK_MODE="...,reverseHeading,..." — the
    # real class is `reversedHeading`. parse_attack_modes() raises ValueError on
    # an unknown name, so the attacker container died at startup while Docker
    # still reported "Started". The run produced three benign vehicles, zero
    # attack traffic, and every verdict in it was a false positive.
    #
    # Nothing in the report said so: campaigns printed "0/0 complete across 0
    # class(es)" and the reader had to notice. A run with no attacker is not a
    # low-detection run, it is a VOID run, and it must be impossible to mistake
    # one for the other.
    if out["campaigns_total"] == 0:
        out["FATAL"] = (
            "NO ATTACK CAMPAIGNS in this log — the attacker never replayed "
            "anything. Every 'detection' here is a FALSE POSITIVE and no "
            "detection metric is meaningful. Usual cause: an invalid class in "
            "ATTACK_MODE (parse_attack_modes raises and the container exits — "
            "e.g. 'reverseHeading' for 'reversedHeading'). Check the attacker "
            "container's log for a ValueError, fix ATTACK_MODE, and re-run.")
    elif out["verdict"]["true_positives"] == 0:
        out["FATAL"] = (
            "campaigns ran but produced ZERO true positives — the attacker "
            "replayed and nothing detected it. Check that attacker containers "
            "stayed up for the whole run.")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, help="directory of *.log from the sweep")
    ap.add_argument("--log", type=Path, help="a single log/CSV file")
    ap.add_argument("--receivers", type=int, default=None,
                    help="number of receiving vehicles, for the per-class "
                         "detection denominator (default: count "
                         "'Initialising benign vehicle' lines)")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    targets = []
    if args.log:
        targets.append(args.log)
    if args.dir:
        targets.extend(sorted(args.dir.glob("*.log")))
    if not targets:
        ap.error("pass --dir or --log")

    report = {}
    for t in targets:
        # encoding is NOT optional: the logs contain '→' and '⚠', and on
        # Windows the default cp1252 decode mangles them, silently zeroing the
        # crypto-mode counts.
        text = t.read_text(encoding="utf-8", errors="replace")
        r = analyse(text, receivers=args.receivers)
        meta_p = t.with_suffix(".meta.json")
        if meta_p.exists():
            r["meta"] = json.loads(meta_p.read_text())
        report[t.name] = r

        print("=" * 74)
        print(t.name)
        print("=" * 74)
        if "meta" in r:
            m = r["meta"]
            # .get() throughout: this must read meta files written by ANY
            # version of the sweep script. Direct indexing on 'krum_valid' —
            # a key that never existed, the field is 'krum_feasible' — crashed
            # the whole report on the first real sweep output.
            print(f"  fleet={m.get('fleet_size','?')} "
                  f"penetration={m.get('penetration_actual','?')} "
                  f"({m.get('attackers','?')} attacker / {m.get('benign','?')} benign) "
                  f"krum_f={m.get('krum_f','?')} "
                  f"krum_feasible={m.get('krum_feasible','?')}")
            if m.get("krum_feasible") is False:
                print(f"      !! n={m.get('n_clients','?')} is not > KRUM_F+2 — "
                      f"Krum CANNOT be robust at this penetration.")
                print(f"         This row measures DETECTION only. Expected at "
                      f"4v/0.50, 4v/0.75 and 10v/0.75.")
            # H.57/H.58: the configuration a result was produced under is part
            # of the result. A run under a different scenario or channel is a
            # different experiment, not a comparable row.
            if m.get("scenario"):
                print(f"  scenario={m['scenario']}  attack_mode={m.get('attack_mode','?')}")
            # H.63: the CPU allocation is part of the result. A detection rate
            # measured at cpus=1.0 against one measured at 24 is a comparison of
            # schedulers, not of detectors.
            if m.get("cpu_mode"):
                note = {"constrained": "vehicles capped at 1 core, ATTACKERS UNCAPPED",
                        "unconstrained": "oversubscribed — scheduling not controlled",
                        "fairshare": "equal non-oversubscribed slice per container"}
                print(f"  cpu_mode={m['cpu_mode']} "
                      f"veh_cpus={m.get('vehicle_cpus','?')} "
                      f"host_cores={m.get('host_cores','?')}"
                      f"   ({note.get(m['cpu_mode'],'')})")
            # H.75.7: the operating point and the attack magnitude. These
            # were absent from meta.json until sweep_schema 2, and their
            # absence is why sweep_rund/ cannot be told from the original
            # 10v 0.25p cell by its own metadata — same nine fields, 62.7% vs
            # 95.9% Krum validity. An older meta is REPORTED as older rather
            # than silently defaulted.
            schema = int(m.get("sweep_schema", 1))
            if schema < 2:
                print(f"  !! sweep_schema={schema} (pre-H.75.7). This run does NOT "
                      f"record its Stage 1 threshold or poisoning magnitude;")
                print(f"     both must be recovered from the log banner or the run "
                      f"is not fully attributable.")
            else:
                thr = m.get("stage1_threshold", "artifact")
                print(f"  stage1_threshold={thr}  "
                      f"fl_poison_strength={m.get('fl_poison_strength','?')}  "
                      f"krum_collapse_dup={m.get('krum_collapse_duplicates','?')}")
                print(f"  blacklist={m.get('blacklist_min_detections','?')} in "
                      f"{m.get('blacklist_window_s','?')}s  "
                      f"torch_threads={m.get('torch_max_threads','?')}  "
                      f"split={m.get('replay_split','?')}")
                if str(m.get("fl_poison_strength", "1.0")) not in ("1.0", "1"):
                    print(f"     !! poisoning is SCALED DOWN — Krum separation is "
                          f"expected to shrink roughly linearly with strength; "
                          f"parity with the benign cluster is predicted near 0.037")
                if str(m.get("krum_collapse_duplicates", "1")) in ("0", "false", "False"):
                    print(f"     !! duplicate-update collapse is OFF — identical "
                          f"updates can win Krum by construction (H.75.5)")
                # H.75.11: the LOG is ground truth for the operating point; the
                # meta is a claim about it. The smoke run recorded
                # `stage1_threshold=artifact` while the containers ran at
                # 0.9950, because the value lived in .env and the sweep script
                # read only its own shell. Behaviour right, provenance wrong —
                # so cross-check them rather than trusting either alone.
                logged = sorted(set(RE_THRESH_SRC.findall(text)))
                if logged:
                    vals = sorted({v for v, _ in logged})
                    if len(vals) > 1:
                        print(f"     !! containers disagree on the Stage 1 threshold: "
                              f"{vals} — this run is not one experiment")
                    claimed = str(thr)
                    actual, src = logged[0]
                    if claimed not in ("artifact", actual) or                        (claimed == "artifact" and "IDS_STAGE1_THRESHOLD" in src):
                        print(f"     !! META SAYS stage1_threshold={claimed!r} but the "
                              f"containers LOGGED {actual} [{src}]. Trust the log.")
                    else:
                        print(f"     stage1 threshold confirmed from the log: "
                              f"{actual} [{src}]")

            if str(m.get("channel_model", "0")) not in ("0", "false", "False"):
                print(f"  channel      ON (range_gate={m.get('range_gate','?')}, "
                      f"packet_loss={m.get('packet_loss','?')}, "
                      f"range={m.get('comm_range_m','?')}m) — NOT comparable "
                      f"with channel-off runs")
        if "FATAL" in r:
            print()
            print("  " + "!" * 70)
            for ln in r["FATAL"].split(". "):
                if ln.strip():
                    print(f"  !! {ln.strip().rstrip('.')}.")
            print("  " + "!" * 70)
            print()
        if "WARNING" in r:
            print(f"  !! {r['WARNING']}")
        for tier, blurb in (("verdict", "every per-message IDS decision"),
                            ("blacklist", "escalations that also flip crypto mode")):
            d = r[tier]
            print(f"  [{tier}] {blurb}")
            print(f"      count      {d['total']:,}  "
                  f"(TP {d['true_positives']:,} / FP {d['false_positives']:,})")
            if d["precision"] is not None:
                print(f"      precision  {d['precision']:.4f}    recall: "
                      f"not derivable from logs (use Stage 1 Test recall)")
            if "subtype_naming_accuracy" in d:
                print(f"      subtype    {d['subtype_naming_accuracy']:.4f} correct / "
                      f"{d['subtype_unknown_rate']:.4f} 'unknown'")
            if d["false_positive_senders"]:
                print(f"      top FP     {list(d['false_positive_senders'].items())[:5]}")
        print(f"  campaigns      {r['campaigns_complete']}/{r['campaigns_total']} "
              f"complete across {len(r['attack_classes_replayed'])} class(es): "
              f"{', '.join(r['attack_classes_replayed'])}")
        # H.40: only worth printing when the sweep actually scaled the
        # attacker. A single-attacker run says nothing new here.
        pa = r.get("per_attacker") or {}
        if len(pa) > 1:
            print(f"  attackers      {len(pa)} replaying concurrently "
                  f"(campaign attribution is PER attacker)")
            for who, a in sorted(pa.items()):
                acc = ("  -" if a["naming_accuracy"] is None
                       else f"{a['naming_accuracy']:5.0%}")
                print(f"      {who:14s} {a['complete']:2d}/{a['campaigns']:2d} campaigns "
                      f"det={a['detected']:6,d} exact={acc}  "
                      f"{', '.join(a['classes'])[:52]}")
        pcd = r.get("per_class_detection") or {}
        if pcd:
            rec = r.get("receivers")
            print(f"  per-class (COMPLETED campaigns only, "
                  f"{rec if rec else '?'} receivers)")
            if r.get("replay_discards"):
                print(f"      !! {r['replay_discards']:,} replay discards — a "
                      f"discarded message never reaches the IDS, so these")
                print(f"         detection rates are UNDERSTATED. Only trust "
                      f"them at 0 discards (H.27.4).")
            print(f"      {'class':<26}{'sent':>7}{'det':>8}{'rate':>8}"
                  f"{'exact':>8}{'family':>8}{'fam conf':>10}")
            for cls, e in sorted(pcd.items(),
                                 key=lambda kv: -(kv[1]['detection_rate'] or 0)):
                rate = f"{e['detection_rate']*100:.1f}%" if e['detection_rate'] is not None else "n/a"
                # H.46: the REAL number is shown for a stage1-only class too.
                # It will be ~0% because Stage 2 cannot emit the class, and the
                # note below explains that — but suppressing it as 'n/a' hid a
                # 79% MISNAMING in run1_v12.
                name = (f"{e['naming_accuracy']*100:.0f}%"
                        if e['naming_accuracy'] is not None else "-")
                fam = f"{e['family_accuracy']*100:.0f}%" if e.get('family_accuracy') is not None else "-"
                fc = f"{e['mean_family_confidence']:.3f}" if e.get('mean_family_confidence') is not None else "-"
                tag = "  [stage1-only]" if e.get("stage1_only") else ""
                print(f"      {cls:<26}{e['messages_sent']:>7,}{e['detected']:>8,}"
                      f"{rate:>8}{name:>8}{fam:>8}{fc:>10}{tag}")
            s1_only = [c for c, e in pcd.items() if e.get("stage1_only")]
            if s1_only:
                for c in s1_only:
                    print(f"      [stage1-only] {c}: NOT in Stage 2's output space, so")
                    print(f"                    exact naming is structurally ~0% — the "
                          f"cascade cannot emit this class.")
                    print(f"                    Its true family is {ATTACK_FAMILY.get(c)}. "
                          f"The exact/family numbers above are")
                    print(f"                    MEASURED, not assumed: in the dataset this "
                          f"attack is many phantom")
                    print(f"                    identities sending ~1 message each, but the "
                          f"attacker replays them")
                    print(f"                    under ONE identity, so windows DO fill and "
                          f"Stage 2 names it wrongly.")
                    print(f"                    Runtime Sybil numbers therefore measure a "
                          f"single-identity replay,")
                    print(f"                    NOT a true multi-identity Sybil attack "
                          f"(BUILD_PLAN H.46).")
            if all(e.get("family_accuracy") is None for e in pcd.values()):
                print("      (family columns '-' = log predates H.38; the "
                      "vehicle did not emit family yet)")
        tp_ = r.get("timing_probe") or {}
        if tp_:
            # H.50. Pooled across every summary window, per receiver. The
            # comparison target is benchmark/dt_reference.py, which computes
            # the SAME statistics from the dataset's simulated rcvTime — the
            # clock the model was actually trained on.
            print(f"  dt_sender      timing probe, {len(tp_)} receiver(s) "
                  f"(compare with: python3 benchmark/dt_reference.py)")
            print(f"      {'receiver':14s}{'obs':>9}{'mean':>9}{'std':>9}"
                  f"{'p50':>9}{'p95':>9}{'p99':>9}{'max':>9}")
            for who, rows in sorted(tp_.items()):
                n = sum(x["n"] for x in rows)
                if not n:
                    continue
                wm = sum(x["mean"] * x["n"] for x in rows) / n
                # Pooled std across windows: mean of variances plus variance of
                # means. Averaging the per-window stds would understate it,
                # because most of the spread is BETWEEN windows — which is
                # exactly the load-dependence being measured.
                ev = sum(x["std"] ** 2 * x["n"] for x in rows) / n
                ve = sum((x["mean"] - wm) ** 2 * x["n"] for x in rows) / n
                print(f"      {who:14s}{n:>9,}{wm:>9.4f}{(ev + ve) ** 0.5:>9.4f}"
                      f"{max(x['p50'] for x in rows):>9.4f}"
                      f"{max(x['p95'] for x in rows):>9.4f}"
                      f"{max(x['p99'] for x in rows):>9.4f}"
                      f"{max(x['max'] for x in rows):>9.4f}")
            print(f"      (p50/p95/p99/max are the WORST window, not an average "
                  f"— a load spike is the signal, not noise)")
        rxp = r.get("rx_profile") or {}
        if rxp:
            # H.62. The question this answers: are the replay/skew discards
            # caused by a BLOCKED event loop (an executor would fix it) or by a
            # SATURATED core (it would not)?
            print(f"  rx cost        receive-path profile, {len(rxp)} receiver(s)")
            print(f"      {'receiver':14s}{'msgs':>8}{'disc':>7}{'msg/s':>8}"
                  f"{'busy':>7}{'peak':>7}   per-stage mean ms (busy)")
            for who, e in sorted(rxp.items()):
                stages = " ".join(
                    f"{k}={e['stages'][k]['mean_ms']:.1f}"
                    f"({e['stages'][k]['mean_busy']:.2f})"
                    for k in ("verify", "ingest", "stage2") if k in e["stages"])
                print(f"      {who:14s}{e['messages']:>8,}{e['discards']:>7,}"
                      f"{e['mean_throughput_per_s']:>8.1f}"
                      f"{e['mean_busy_total']:>7.2f}"
                      f"{(e['peak_busy_total'] or 0):>7.2f}   {stages}")
            worst = max((e["peak_busy_total"] or 0) for e in rxp.values())
            if worst >= 0.85:
                print(f"      !! peak busy_total {worst:.2f} — the event loop's "
                      f"core is SATURATED on at least one receiver.")
                print(f"         Moving this work to an executor CANNOT add "
                      f"throughput on a 1-core container; it would only move")
                print(f"         the backlog into the executor queue. Reduce "
                      f"per-message cost or shed load explicitly (H.62).")
            elif worst > 0:
                print(f"      -> peak busy_total {worst:.2f}: the loop is "
                      f"BLOCKED, not saturated. Moving the two synchronous")
                print(f"         calls to a SINGLE-worker executor should stop "
                      f"messages aging out (option D).")
            dom = {}
            for e in rxp.values():
                for k, v in e["stages"].items():
                    dom[k] = dom.get(k, 0.0) + v["mean_busy"]
            if dom:
                top = max(dom, key=dom.get)
                print(f"      -> dominant stage: {top} "
                      f"({', '.join(f'{k} {v:.3f}' for k, v in sorted(dom.items(), key=lambda kv: -kv[1]))})")

        print(f"  crypto         {r['crypto_escalations']} escalations / "
              f"{r['crypto_reverts']} reverts  "
              f"{'symmetric' if r['crypto_symmetric'] else 'ASYMMETRIC — investigate'}")
        tot_k = r["krum_rounds_total"]
        _restarts = r.get("fl_session_restarts", 0)
        if _restarts:
            print(f"  FL             {r['fl_rounds_seen']} rounds across "
                  f"{_restarts + 1} SESSIONS, {r['krum_selections']} Krum "
                  f"selections")
            print(f"                 the server restarted {_restarts} times, so "
                  f"the round counter reset; highest number in any one session "
                  f"was {r['fl_max_round']}. FL_CONTINUOUS=0 does this.")
        else:
            print(f"  FL             {r['fl_rounds_seen']} rounds "
                  f"(max {r['fl_max_round']}), {r['krum_selections']} Krum "
                  f"selections")
        if tot_k:
            frac = r["krum_valid_fraction"]
            bad = tot_k - r["krum_selections"]
            flag = "" if bad == 0 else \
                   "  <-- robustness claims apply ONLY to the valid rounds"
            print(f"  Krum validity  {r['krum_selections']}/{tot_k} VALID "
                  f"({frac*100:.1f}%){flag}")
            print(f"      rejected   {r['krum_degenerate_rounds']} degenerate / "
                  f"{r['krum_tied_rounds']} tied / "
                  f"{r['krum_vacuous_rounds']} vacuous")
            # H.51: a TIED-dominated run with few attack classes is an
            # experimental-design artefact, not a robustness failure. Redis
            # BROADCAST means every vehicle sees the same attacker messages, so
            # with one attack class their replay buffers converge, their
            # FedProx updates become near-identical, and Krum's pairwise
            # distances tie. Measured, monotonic:
            #     9 classes -> 41% tied, 49.7% valid
            #     2 classes -> 30% tied, 36.3% valid
            #     1 class   -> 78% tied,  1.3-3.1% valid
            # Without this note someone quotes "Krum validity 1.3%" as a
            # Byzantine-robustness result. It is a statement about ATTACK_MODE.
            n_cls = len(r.get("attack_classes_replayed") or ())
            tied_frac = (r["krum_tied_rounds"] / tot_k) if tot_k else 0.0
            if tied_frac >= 0.5 and 0 < n_cls <= 2:
                print(f"      !! {tied_frac*100:.0f}% of rounds TIED with only "
                      f"{n_cls} attack class(es) replayed. Broadcast + a narrow")
                print(f"         attack mix makes every client's buffer nearly "
                      f"identical, so Krum ties by construction. This Krum")
                print(f"         validity figure measures ATTACK_MODE, NOT "
                      f"Byzantine robustness — do not quote it as one.")
                print(f"         Use a multi-class ATTACK_MODE for any run that "
                      f"must support an FL claim (H.51).")
            if r["rounds_with_empty_buffer_clients"]:
                print(f"      empty bufs {r['rounds_with_empty_buffer_clients']} "
                      f"round(s) excluded "
                      f"{r['clients_excluded_empty_buffer']} no-data client(s) "
                      f"from the Krum pool")
        if "krum_note" in r:
            print(f"  !! {r['krum_note']}")
        print()

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        print(f"wrote {args.json}")


if __name__ == "__main__":
    main()
