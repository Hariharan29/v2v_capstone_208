"""
windowing.py -- Builds per-sender sliding-window sequences for the Stage 2
TCN, from the feature-engineered table.

Grouping key: (subset, sender_id), deduplicated to one row per actually-sent
message (see feature_engineering.py's docstring for why -- sender_id is
reused across the 16 independent subset replays, and the receiver-duplicated
raw table has ~2 rows per real message).

Confirmed by direct inspection of real highway_2 Train data before choosing
WINDOW_SIZE=15: only 25.3% of (subset,sender) groups reach >=15 messages,
but those groups cover 91.6% of total message volume -- most of the data
lives in the small number of long-duration senders; short-lived/transient
senders (median group size is 1 message) are the ones excluded, which is
the right tradeoff for a sequence model.

Window label = the label of the LAST message in the window (the message
being classified); earlier messages in the window are context only, so a
window's earlier rows are free to be Benign-labeled even if the window's
target message is malicious (VeReMi NextGen's conditional labelling means
not every message from an "attacker" vehicle is itself flagged attacker==1).

Known simplification, documented not hidden: a window's receiver-side
features (relative_distance etc.) come from whichever receiver's copy
survived deduplication -- not a single consistent receiver's viewpoint
across the whole window. Sender-history features (the primary signal for
subtype classification) are unaffected, since they're identical across
every receiver-copy of the same message.

SCALE NOTE (2026-08-01): window extraction is fully vectorized. The previous
implementation appended per-window numpy slices in a Python loop and called
`dedup.iloc[e-1]` once per window to fetch the label/meta -- that `.iloc`
is a pandas row construction per window and dominated runtime. On the full
~15GB dataset (~163x highway_2) that path extrapolated to hours. Now the
window END offsets are collected first (cheap integer work), then a single
fancy-index gather materializes every window at once.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from feature_engineering import GROUP_KEYS, NUMERIC_FEATURE_COLS, CATEGORICAL_FEATURE_COLS

WINDOW_SIZE = 15
# STRIDE: tried 5 -> 2 on 2026-08-02 and REVERTED after measurement. The
# 2.3x extra training windows (99,804 -> 226,715) produced NO Stage 2 gain
# (Test macro F1 0.8937 -> 0.8896, i.e. slightly worse) because overlapping
# windows are highly correlated and add little genuinely new information,
# while costing memory and runtime. Window count is limited by
# sender-trajectory length, and stride cannot manufacture new trajectories.
STRIDE = 5
MIN_GROUP_SIZE = WINDOW_SIZE

DRIVERS_PROFILE_CATEGORIES = ["NORMAL", "CAUTIOUS", "AGGRESSIVE"]
DRIVERS_PROFILE_TO_CODE = {c: i for i, c in enumerate(DRIVERS_PROFILE_CATEGORIES)}
UNKNOWN_PROFILE_CODE = len(DRIVERS_PROFILE_CATEGORIES)  # reserved index for unseen/missing


def _encode_categorical(series: pd.Series) -> np.ndarray:
    # int8 (not int64): codes are 0..3, and at full scale the categorical
    # window array is otherwise 8x larger than it needs to be for no reason.
    return (
        series.astype(str).str.upper()
        .map(DRIVERS_PROFILE_TO_CODE)
        .fillna(UNKNOWN_PROFILE_CODE)
        .to_numpy(dtype=np.int8)
    )


def _window_end_offsets(group_ids: np.ndarray) -> np.ndarray:
    """Vectorized collection of every window's END index (exclusive)."""
    boundaries = np.flatnonzero(np.diff(group_ids, prepend=-1))
    boundaries = np.append(boundaries, len(group_ids))

    ends = []
    for start, end in zip(boundaries[:-1], boundaries[1:]):
        n = end - start
        if n < MIN_GROUP_SIZE:
            continue
        first_end = start + WINDOW_SIZE
        last_stride_end = start + WINDOW_SIZE + ((n - WINDOW_SIZE) // STRIDE) * STRIDE
        ends.append(np.arange(first_end, last_stride_end + 1, STRIDE))
        # Always include a final window ending at the group's last message,
        # even if the stride wouldn't have landed exactly there -- the most
        # recent message is the one most likely to matter for evaluation.
        if (n - WINDOW_SIZE) % STRIDE != 0:
            ends.append(np.array([end]))
    if not ends:
        return np.empty(0, dtype=np.int64)
    return np.concatenate(ends).astype(np.int64)


def build_windows(df: pd.DataFrame, max_windows: int | None = None,
                   rng: np.random.Generator | None = None):
    """
    Returns:
      X_numeric: (N, WINDOW_SIZE, N_numeric_features) float32
      X_categorical: (N, WINDOW_SIZE, N_categorical_features) int8
      y: (N,) str array of labels (the window's target message's label)
      meta: DataFrame (N rows) with subset/sender_id/messageID/split

    max_windows: if set and exceeded, a uniform random subsample is taken
    BEFORE materializing the window arrays -- so peak memory is bounded by
    the cap, not by the chunk's full window count. Uniform (not stratified)
    on purpose: it preserves the natural class balance, which the Stage 1
    threshold calibration and the combined-pipeline evaluation both depend
    on being representative.
    """
    dedup = df.drop_duplicates(subset=GROUP_KEYS + ["messageID"])
    dedup = dedup.sort_values(GROUP_KEYS + ["rcvTime_ns"]).reset_index(drop=True)

    empty = (
        np.empty((0, WINDOW_SIZE, len(NUMERIC_FEATURE_COLS)), dtype=np.float32),
        np.empty((0, WINDOW_SIZE, len(CATEGORICAL_FEATURE_COLS)), dtype=np.int8),
        np.array([], dtype=object),
        pd.DataFrame(columns=["subset", "sender_id", "messageID", "split"]),
    )
    if len(dedup) < MIN_GROUP_SIZE:
        return empty

    group_ids = dedup.groupby(GROUP_KEYS, sort=False).ngroup().to_numpy()
    ends = _window_end_offsets(group_ids)
    if ends.size == 0:
        return empty

    if max_windows is not None and ends.size > max_windows:
        rng = rng or np.random.default_rng(42)
        ends = np.sort(rng.choice(ends, size=max_windows, replace=False))

    numeric = dedup[NUMERIC_FEATURE_COLS].to_numpy(dtype=np.float32)
    numeric = np.nan_to_num(numeric, nan=0.0, posinf=0.0, neginf=0.0)
    categorical = np.stack([_encode_categorical(dedup[c]) for c in CATEGORICAL_FEATURE_COLS], axis=1)

    # (N, WINDOW_SIZE) index matrix -> one gather materializes every window.
    idx = (ends - WINDOW_SIZE)[:, None] + np.arange(WINDOW_SIZE)[None, :]
    X_numeric = numeric[idx]
    X_categorical = categorical[idx]

    target = ends - 1  # the message being classified
    y = dedup["label"].to_numpy()[target]
    meta = pd.DataFrame({
        "subset": dedup["subset"].to_numpy()[target],
        "sender_id": dedup["sender_id"].to_numpy()[target],
        "messageID": dedup["messageID"].to_numpy()[target],
        "split": dedup["split"].to_numpy()[target],
    })
    return X_numeric, X_categorical, y, meta
