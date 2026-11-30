"""
krum.py — Single-Krum Byzantine-Robust Aggregation
====================================================
Implements Single-Krum as described in:
  Blanchard et al., "Machine Learning with Adversaries: Byzantine Tolerant
  Gradient Descent", NeurIPS 2017.

IMPORTANT — This is SINGLE-KRUM, not multi-Krum or FedAvg-with-extra-steps:
  - Single-Krum selects exactly ONE client update per round.
  - The selected update is applied directly as the new global model.
  - No averaging is performed across clients.
  - This is by design: averaging would dilute Byzantine-resistance.

Why Single-Krum for this project:
  - With 10 vehicles and f=1 assumed Byzantine client, n-f-2 = 7 nearest
    neighbours are used to score each client.
  - The client whose update is most consistent with the majority of other
    clients (smallest sum of distances to its 7 nearest neighbours) wins.
  - The attacker vehicle's poisoned update will be far from the 9 benign
    clients' updates, so it reliably loses the selection.

Algorithm:
  Given n client weight vectors w_1, ..., w_n:
  1. For each client i, compute pairwise L2 distance to all other clients.
  2. Sort distances for client i; take the sum of the n-f-2 smallest.
     (n-f-2 = 10 - 1 - 2 = 7 for this phase)
  3. The client i* with the smallest such sum is selected.
  4. Return w_i* as the new global weights.

Owner: Member B
"""

from __future__ import annotations
import logging
from typing import List, Tuple

import numpy as np

logger = logging.getLogger(__name__)


def flatten_weights(weights: List[np.ndarray]) -> np.ndarray:
    """
    Flatten a list of weight arrays into a single 1-D vector.
    Used to compute L2 distances between full model parameter sets.

    Parameters
    ----------
    weights : List[np.ndarray]  — model weight arrays (one per layer)

    Returns
    -------
    np.ndarray  — 1-D float64 vector of all parameters concatenated
    """
    return np.concatenate([w.flatten().astype(np.float64) for w in weights])


def _pairwise_and_scores(
    client_weights: List[List[np.ndarray]],
    f: int,
) -> Tuple[np.ndarray, int]:
    """THE one place the O(n^2) distance matrix is built. Returns (scores, k).

    H.89. `krum_select` and `krum_scores` each built this matrix from scratch,
    and `server.py` called BOTH back to back every round — so the whole
    computation ran twice on identical inputs. Measured WARM (median of 5,
    after a discarded warm-up call) on realistic shapes, 291,614 params in 38
    arrays:

        fleet 10   180.1 ms -> 98.0 ms    saved  82 ms/round (46%)
        fleet 20   750.4 ms -> 324.0 ms   saved 426 ms/round (57%)

    H.91.1 CORRECTION: the first published figures (1485/4265 ms) were COLD
    first calls including numpy/BLAS warm-up, not steady state — inflated ~8x.
    The live run confirms the warm numbers: 590 rounds in 600 s against 566
    recorded, +4%, which is what saving ~82 ms on a ~1 s round looks like.
    Saving a real 1.4 s would have produced far more rounds than that.

    Verified bit-identical before the change: across 12 randomised trials
    (fleets 5/10/20, mixed benign and poisoner-scale updates) the single-pass
    scores matched `krum_scores` to 0.0 absolute error and `argmin` never
    disagreed with `krum_select`'s index. **No recorded result moves.** Rounds
    do complete faster, so a fixed-duration cell now fits MORE rounds than
    FINDINGS 20-23 recorded — round COUNTS are not comparable across this
    change, validity RATES are.
    """
    n = len(client_weights)
    flat = [flatten_weights(w) for w in client_weights]

    distances = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        for j in range(i + 1, n):
            dist = float(np.linalg.norm(flat[i] - flat[j]))
            distances[i][j] = dist
            distances[j][i] = dist

    logger.debug(f"[Krum] Distance matrix (n={n}):\n{np.round(distances, 4)}")

    k = n - f - 2   # nearest neighbours used to score (= 7 for n=10, f=1)
    scores = np.zeros(n, dtype=np.float64)
    for i in range(n):
        dists_from_i = sorted([distances[i][j] for j in range(n) if j != i])
        scores[i] = sum(dists_from_i[:k])
    return scores, k


def krum_select_with_scores(
    client_weights: List[List[np.ndarray]],
    f: int = 1,
) -> Tuple[int, List[np.ndarray], List[float]]:
    """Select AND score in one pass — what a caller needing both should use.

    Exists instead of changing `krum_select`'s return type: that signature is
    depended on by callers and tests, and widening it would be a contract
    change for a performance fix. Both original functions are retained and
    still correct; they simply delegate.
    """
    n = len(client_weights)
    if n <= f + 2:
        raise ValueError(
            f"Krum requires n > f+2 clients. Got n={n}, f={f}. "
            f"Need at least {f+3} clients."
        )
    scores, k = _pairwise_and_scores(client_weights, f)

    logger.info(
        f"[Krum] Scores (n={n}, f={f}, k={k}): "
        + " | ".join(f"client_{i}={scores[i]:.4f}" for i in range(n))
    )
    selected_idx = int(np.argmin(scores))
    logger.info(
        f"[Krum] Selected client_{selected_idx} "
        f"(score={scores[selected_idx]:.4f}, "
        f"runner-up={sorted(scores)[1]:.4f})"
    )
    return selected_idx, client_weights[selected_idx], [float(x) for x in scores]


def krum_select(
    client_weights: List[List[np.ndarray]],
    f: int = 1,
) -> Tuple[int, List[np.ndarray]]:
    """
    Single-Krum selection: choose the client update closest to the majority.

    Parameters
    ----------
    client_weights : List[List[np.ndarray]]
        Weight updates from each client. Each entry is a list of numpy arrays
        (one per model layer), matching the Flower get_parameters() format.
    f : int
        Number of assumed Byzantine (malicious) clients. Default 1.
        The Krum score uses the n-f-2 smallest pairwise distances.

    Returns
    -------
    (selected_idx, selected_weights) : Tuple[int, List[np.ndarray]]
        Index of the selected client and their weight arrays.

    Raises
    ------
    ValueError  — if n <= f+2 (not enough clients for Krum to be meaningful)
    """
    idx, weights, _ = krum_select_with_scores(client_weights, f=f)
    return idx, weights


def krum_scores(
    client_weights: List[List[np.ndarray]],
    f: int = 1,
) -> List[float]:
    """
    Return Krum scores for all clients without selecting one.
    Useful for logging, monitoring, or multi-Krum extension.

    Parameters
    ----------
    client_weights : List[List[np.ndarray]]  — weight updates per client
    f              : int                      — assumed Byzantine clients

    Returns
    -------
    List[float]  — Krum score per client (lower = more trusted)
    """
    n = len(client_weights)
    if n <= f + 2:
        return [float("inf")] * n
    scores, _ = _pairwise_and_scores(client_weights, f)
    return [float(x) for x in scores]
