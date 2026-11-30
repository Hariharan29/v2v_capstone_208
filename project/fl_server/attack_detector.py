"""
attack_detector.py — Server-Side FL Poisoning Anomaly Detector
==============================================================
Passive anomaly detection layer that runs AFTER Krum aggregation.
Krum already rejects the attacker's update by selecting the client
with the lowest (most central) score — this module adds OBSERVABILITY:
it flags which clients look like poisoners based on their Krum scores,
and tracks them over multiple rounds.

Design: PASSIVE — does not block clients or alter aggregation.
  The Krum selection already provides the active defence. This module
  provides the forensic trail for post-hoc analysis, slide generation,
  and potential future active filtering.

Outlier Detection Strategy:
  A client is flagged as a suspected poisoner if its Krum score is
  more than OUTLIER_SIGMA standard deviations above the mean score
  of all clients in that round. Default: 2.0 σ (≈ top 2.5% tail).

Multi-Round Tracking:
  If the same client ID is flagged in FLAG_CONSECUTIVE_ROUNDS or more
  consecutive rounds, it is promoted to "persistent poisoner" status
  in the log. This helps distinguish lucky outliers from real attackers.

Owner: Member B / FL server module
"""

from __future__ import annotations
import logging
import os
from collections import defaultdict
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Sigma threshold for single-round outlier flagging
OUTLIER_SIGMA             = float(os.environ.get("FL_ATTACK_OUTLIER_SIGMA", "2.0"))
# Consecutive-round threshold to promote to "persistent" status
FLAG_CONSECUTIVE_ROUNDS   = int(os.environ.get("FL_ATTACK_FLAG_ROUNDS", "3"))
# H.121: which statistic the threshold is built from.
#
#   median_mad  (DEFAULT)  median + FL_ATTACK_MAD_MULT * MAD
#   mean_sigma             mean + FL_ATTACK_OUTLIER_SIGMA * std  — the rule
#                          every run up to and including H.118 used
#
# WHY THE DEFAULT CHANGED. A mean/std threshold cannot flag a group that is
# itself a large share of the population, because that group sets the mean and
# the deviation it is then measured against. The bound is exact: k identical
# outliers among n cannot exceed a z-score of sqrt((n-k)/k), so at
# FL_ATTACK_OUTLIER_SIGMA=2.0 the detector is blind from 20% penetration upward
# (H.119). It flagged NOTHING in 1,283 rounds at 20 clients / 5 attackers.
#
# The median and the MAD each have a 50% breakdown point, so a minority of any
# size cannot move them. Measured over 2,801 archived rounds spanning 20%-90%
# penetration (H.120): median+5*MAD reaches 100% recall at 20% and 25% where
# mean+2*std reaches 49% and 0%, AND makes roughly half the false accusations on
# an honest fleet (357 against 765).
#
# `FL_ATTACK_RULE=mean_sigma` reproduces every recorded run exactly.
ATTACK_RULE               = (os.environ.get("FL_ATTACK_RULE") or "median_mad").strip()
MAD_MULT                  = float(os.environ.get("FL_ATTACK_MAD_MULT", "5.0"))
# Scales the MAD so its value is comparable to a standard deviation on normal
# data, which is what makes the multiplier readable next to a sigma.
_MAD_TO_SIGMA = 1.4826


class FLAttackDetector:
    """
    Analyses Krum scores after each FL round to flag suspected poisoners.

    Parameters
    ----------
    outlier_sigma          : float  — z-score threshold (default 2.0)
    consecutive_threshold  : int    — rounds to flag before marking persistent
    """

    def __init__(
        self,
        outlier_sigma:         float = OUTLIER_SIGMA,
        consecutive_threshold: int   = FLAG_CONSECUTIVE_ROUNDS,
        rule:                  str   = ATTACK_RULE,
        mad_mult:              float = MAD_MULT,
    ):
        self._sigma                = outlier_sigma
        self._consecutive_thresh   = consecutive_threshold
        self._mad_mult             = mad_mult
        if rule not in ("median_mad", "mean_sigma"):
            raise ValueError(
                f"FL_ATTACK_RULE={rule!r} is not recognised; expected "
                f"'median_mad' (default) or 'mean_sigma' (pre-H.121).")
        self._rule                 = rule

        # Per-client tracking across rounds
        # consecutive_flags[cid] = number of consecutive rounds flagged
        self._consecutive_flags: Dict[str, int] = defaultdict(int)

        # persistent_suspects: clients flagged in ≥ FLAG_CONSECUTIVE_ROUNDS rounds
        self._persistent_suspects: set = set()

        # Full detection history
        self._detection_history: List[Dict] = []

        logger.info(
            f"[FLAttackDetector] Initialised: rule={rule} "
            f"sigma={outlier_sigma} mad_mult={mad_mult} "
            f"consecutive_thresh={consecutive_threshold}"
        )

    def _threshold(self, scores_arr):
        """(threshold, centre, dispersion) for one round's scores.

        ONE definition. `benchmark/detector_conformance.py` recomputes the same
        thing from the logged scores and diffs it against what was logged, so a
        second copy here would be a second thing to keep in step.
        """
        if self._rule == "mean_sigma":
            centre = float(np.mean(scores_arr))
            disp   = float(np.std(scores_arr))
            return centre + self._sigma * disp, centre, disp
        centre = float(np.median(scores_arr))
        disp   = float(np.median(np.abs(scores_arr - centre))) * _MAD_TO_SIGMA
        if disp == 0.0:
            # Half or more of the scores are identical, so there is no spread to
            # measure against. Flagging anything above the centre is the only
            # meaningful reading, and it is what the offline evaluation scored.
            return centre, centre, 0.0
        return centre + self._mad_mult * disp, centre, disp

    # ── Public API ────────────────────────────────────────────────────────────

    def analyse_round(
        self,
        round_n:      int,
        client_ids:   List[str],
        krum_scores:  List[float],
        selected_idx: int,
    ) -> Dict:
        """
        Analyse one round's Krum scores for anomalies.

        Parameters
        ----------
        round_n      : int
        client_ids   : List[str]    — client Flower CIDs (parallel to krum_scores)
        krum_scores  : List[float]  — Krum score per client
        selected_idx : int          — index of selected (winning) client

        Returns
        -------
        dict — analysis result including flagged clients
        """
        if not krum_scores or len(krum_scores) < 2:
            return {"round": round_n, "flagged": [], "persistent": [], "note": "insufficient_clients"}

        scores_arr = np.array(krum_scores, dtype=np.float64)
        mean_score = float(np.mean(scores_arr))
        std_score  = float(np.std(scores_arr))
        threshold, centre, dispersion = self._threshold(scores_arr)

        # ── Flag outliers this round ───────────────────────────────────────────
        flagged_this_round = []
        for cid, score in zip(client_ids, krum_scores):
            if score > threshold:
                flagged_this_round.append(cid)
                self._consecutive_flags[cid] += 1

                # Check for persistent poisoner promotion
                if self._consecutive_flags[cid] >= self._consecutive_thresh:
                    if cid not in self._persistent_suspects:
                        self._persistent_suspects.add(cid)
                        logger.error(
                            f"[FLAttackDetector] ⚠⚠ PERSISTENT POISONER identified: "
                            f"client={cid!r} flagged for {self._consecutive_flags[cid]} "
                            f"consecutive rounds"
                        )
            else:
                # Reset consecutive count for non-outliers
                self._consecutive_flags[cid] = 0

        result = {
            "round":            round_n,
            "n_clients":        len(client_ids),
            "rule":             self._rule,
            "centre":           round(centre, 4),
            "dispersion":       round(dispersion, 4),
            # Kept whatever the rule is, so nothing downstream that reads them
            # starts returning None on a config change.
            "mean_score":       round(mean_score, 4),
            "std_score":        round(std_score, 4),
            "threshold":        round(threshold, 4),
            "flagged":          flagged_this_round,
            "persistent":       list(self._persistent_suspects),
            "selected_id":      client_ids[selected_idx] if client_ids else "unknown",
            "selected_is_safe": client_ids[selected_idx] not in flagged_this_round if client_ids else True,
        }

        self._detection_history.append(result)

        if flagged_this_round:
            logger.warning(
                f"[FLAttackDetector] Round {round_n}: "
                f"FLAGGED {len(flagged_this_round)} suspected poisoners: "
                f"{flagged_this_round} "
                f"(rule={self._rule} threshold={threshold:.4f}, "
                f"selected_is_safe={result['selected_is_safe']})"
            )
        else:
            logger.info(
                f"[FLAttackDetector] Round {round_n}: "
                f"No anomalies detected (rule={self._rule} "
                f"threshold={threshold:.4f})"
            )

        return result

    @property
    def persistent_suspects(self) -> frozenset:
        return frozenset(self._persistent_suspects)

    @property
    def detection_history(self) -> List[Dict]:
        return list(self._detection_history)
