"""
attack_logger.py — Structured Attack Event Logger
==================================================
Writes every IDS detection event to a persistent JSONL log file.
Each line is a self-contained JSON object representing one detection,
making the log easy to parse, stream, or ingest into analytics tools.

Log file: /app/logs/attacks.jsonl (created automatically if missing)
The log directory is created at initialisation if it does not exist.

Log entry schema:
    timestamp       : float  — POSIX timestamp of detection
    vehicle_id      : str    — detecting vehicle's ID
    sender_id       : str    — reported sender of the malicious BSM
    class_idx       : int    — predicted class index (0-19)
    class_name      : str    — human-readable class name
    confidence      : float  — IDS model confidence (0.0 – 1.0)
    action_taken    : str    — "blacklisted_and_alerted" | "blacklisted"
    mode_before     : str    — crypto mode at time of detection
    round_number    : int    — detection count for this vehicle (monotonic)

Owner: Member A (vehicle module)
"""

from __future__ import annotations
import json
import logging
import os
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Default log path inside the container
DEFAULT_LOG_DIR  = "/app/logs"
DEFAULT_LOG_FILE = "attacks.jsonl"


class AttackLogger:
    """
    Writes structured IDS detection events to a JSONL file.

    Parameters
    ----------
    vehicle_id  : str    — this vehicle's ID (included in every log entry)
    log_dir     : str    — directory to write the log file (created if absent)
    log_file    : str    — log filename inside log_dir
    """

    def __init__(
        self,
        vehicle_id: str,
        log_dir:    str = DEFAULT_LOG_DIR,
        log_file:   str = DEFAULT_LOG_FILE,
    ):
        self.vehicle_id   = vehicle_id
        self._log_path    = Path(log_dir) / log_file
        self._round_count = 0

        # Create log directory if it doesn't exist
        try:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            logger.info(
                f"[AttackLogger:{vehicle_id}] Logging to {self._log_path}"
            )
        except Exception as e:
            logger.warning(
                f"[AttackLogger:{vehicle_id}] Could not create log dir {log_dir}: {e}. "
                f"Logging disabled — events will only appear in console."
            )
            self._log_path = None

    # ── Public API ────────────────────────────────────────────────────────────

    def log_detection(
        self,
        sender_id:    str,
        class_idx:    int,
        confidence:   float,
        class_name:   Optional[str] = None,
        action_taken: str        = "blacklisted_and_alerted",
        mode_before:  str        = "normal",
    ) -> None:
        """
        Record one IDS detection event.

        Parameters
        ----------
        sender_id    : str    — senderID from the malicious BSM
        class_idx    : int    — predicted class index from IDS model
        confidence   : float  — IDS model confidence score
        class_name   : str    — human-readable class name AS RETURNED BY THE
                                 IDS ENGINE (ids_inference.py's label encoder).
                                 FIX: this used to be re-derived here via
                                 CLASS_NAMES[class_idx], but CLASS_NAMES
                                 (constants.py) is ordered by attack family
                                 while the trained label encoder orders
                                 classes alphabetically — same class_idx,
                                 two different names. Always pass the name
                                 the engine itself produced (result.class_name)
                                 so logs match what was actually predicted.
        action_taken : str    — what the vehicle did after detection
        mode_before  : str    — crypto mode at time of detection
        """
        self._round_count += 1

        if class_name is None:
            class_name = f"class_{class_idx}"

        entry = {
            "timestamp":    round(time.time(), 3),
            "vehicle_id":   self.vehicle_id,
            "sender_id":    sender_id,
            "class_idx":    class_idx,
            "class_name":   class_name,
            "confidence":   round(float(confidence), 4),
            "action_taken": action_taken,
            "mode_before":  mode_before,
            "round_number": self._round_count,
        }

        # Console log (always)
        logger.warning(
            f"[AttackLogger:{self.vehicle_id}] DETECTION #{self._round_count}: "
            f"sender={sender_id!r} class={class_name!r} "
            f"conf={confidence:.3f} action={action_taken}"
        )

        # File log (best-effort)
        if self._log_path is not None:
            try:
                with open(self._log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
            except Exception as e:
                logger.error(
                    f"[AttackLogger:{self.vehicle_id}] Failed to write log entry: {e}"
                )

    @property
    def detection_count(self) -> int:
        """Total detections logged by this vehicle in this session."""
        return self._round_count
