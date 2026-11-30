"""
aggregation_metrics.py — Per-Round FL Aggregation Metrics Collector
====================================================================
Records Krum selection results for every FL round to a JSONL log.
Each log entry is a self-contained JSON object with all the information
needed to reconstruct what happened in that round.

Log file: /app/logs/fl_metrics.jsonl

Log entry schema:
    timestamp        : float  — POSIX timestamp of round completion
    round            : int    — FL round number (1-indexed)
    n_clients        : int    — number of clients who submitted updates
    client_ids       : list   — Flower client IDs that participated
    krum_scores      : list   — Krum score per client (lower = more trusted)
    selected_idx     : int    — index of Krum-selected client
    selected_id      : str    — Flower CID of selected client
    score_selected   : float  — Krum score of the selected client
    score_mean       : float  — mean Krum score across all clients
    score_std        : float  — std dev of Krum scores (outlier indicator)
    score_max        : float  — max score (likely the attacker's)
    score_min        : float  — min score (the selected client)
    outlier_ids      : list   — clients with score > mean + 2*std

Owner: Member B / FL server module
"""

from __future__ import annotations
import json
import logging
import os
import time
from collections import deque
from pathlib import Path
from typing import Deque, Dict, List, Optional

# H.56 defect 4 — ceiling on retained per-round metrics. This collector lives
# for the whole life of a server designed to run INDEFINITELY (§6.4), and its
# history was appended once per round and never trimmed. See server.py's
# KRUM_HISTORY_MAX for the matching bound on the Krum audit trail.
METRICS_HISTORY_MAX = int(os.environ.get("METRICS_HISTORY_MAX", "5000"))

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_LOG_DIR  = "/app/logs"
DEFAULT_LOG_FILE = "fl_metrics.jsonl"


class AggregationMetricsCollector:
    """
    Records per-round Krum aggregation statistics to a JSONL log file.

    Parameters
    ----------
    log_dir  : str  — directory for the log file (created if absent)
    log_file : str  — filename for the metrics log
    """

    def __init__(
        self,
        log_dir:  str = DEFAULT_LOG_DIR,
        log_file: str = DEFAULT_LOG_FILE,
    ):
        self._log_path = Path(log_dir) / log_file
        # Bounded (H.56 defect 4). Consumers only read it back via list(...) or
        # iterate it for a summary, so a maxlen deque is a drop-in.
        self._history: Deque[Dict] = deque(maxlen=METRICS_HISTORY_MAX)

        try:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            logger.info(f"[AggregationMetrics] Logging to {self._log_path}")
        except Exception as e:
            logger.warning(
                f"[AggregationMetrics] Could not create log dir: {e}. "
                "Metrics will only appear in console."
            )
            self._log_path = None

    # ── Public API ────────────────────────────────────────────────────────────

    def record_round(
        self,
        round_n:      int,
        client_ids:   List[str],
        krum_scores:  List[float],
        selected_idx: int,
    ) -> Dict:
        """
        Record the outcome of one FL aggregation round.

        Parameters
        ----------
        round_n      : int          — FL round number (1-indexed)
        client_ids   : List[str]    — Flower CIDs of participating clients
        krum_scores  : List[float]  — Krum score per client (parallel to client_ids)
        selected_idx : int          — index into client_ids of the Krum winner

        Returns
        -------
        dict  — the recorded entry (also written to the log file)
        """
        scores_arr   = np.array(krum_scores, dtype=np.float64)
        score_mean   = float(np.mean(scores_arr))
        score_std    = float(np.std(scores_arr))
        score_min    = float(np.min(scores_arr))
        score_max    = float(np.max(scores_arr))

        # Outlier detection: flag clients whose score exceeds mean + 2*std
        outlier_threshold = score_mean + 2.0 * score_std
        outlier_ids = [
            cid for cid, score in zip(client_ids, krum_scores)
            if score > outlier_threshold
        ]

        entry = {
            "timestamp":     round(time.time(), 3),
            "round":         round_n,
            "n_clients":     len(client_ids),
            "client_ids":    client_ids,
            "krum_scores":   [round(s, 6) for s in krum_scores],
            "selected_idx":  selected_idx,
            "selected_id":   client_ids[selected_idx] if client_ids else "unknown",
            "score_selected": round(float(krum_scores[selected_idx]), 6) if krum_scores else 0.0,
            "score_mean":    round(score_mean, 6),
            "score_std":     round(score_std, 6),
            "score_min":     round(score_min, 6),
            "score_max":     round(score_max, 6),
            "outlier_ids":   outlier_ids,
        }

        self._history.append(entry)

        logger.info(
            f"[AggregationMetrics] Round {round_n}: "
            f"n={len(client_ids)} selected={entry['selected_id']!r} "
            f"score={entry['score_selected']:.4f} "
            f"mean={score_mean:.4f} std={score_std:.4f} "
            + (f"OUTLIERS={outlier_ids}" if outlier_ids else "no_outliers")
        )

        if self._log_path is not None:
            try:
                with open(self._log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
            except Exception as e:
                logger.error(f"[AggregationMetrics] Failed to write log entry: {e}")

        return entry

    @property
    def history(self) -> List[Dict]:
        return list(self._history)

    def summary(self) -> str:
        """Return a human-readable summary of all rounds."""
        if not self._history:
            return "[AggregationMetrics] No rounds recorded."
        lines = ["=" * 60, "  FL Aggregation Summary", "=" * 60]
        for e in self._history:
            outlier_str = f" ⚠ OUTLIERS={e['outlier_ids']}" if e["outlier_ids"] else ""
            lines.append(
                f"  Round {e['round']:>2}: "
                f"selected={e['selected_id']!r} "
                f"score={e['score_selected']:.4f} | "
                f"mean={e['score_mean']:.4f} std={e['score_std']:.4f}"
                + outlier_str
            )
        lines.append("=" * 60)
        return "\n".join(lines)
