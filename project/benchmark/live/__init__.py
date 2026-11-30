"""benchmark.live — the live dashboard (DASHBOARD_SPEC.md).

Milestone 1 ships the two modules that can be verified without Docker, Redis
or the dataset:

    tail.py   §4  byte-cursor reader over a growing container log
    state.py  §6  document assembly, and the single-source-of-truth rule

Nothing here parses a log line into a metric. Every number comes from
`analyse_sweep.analyse()`; this package only decides WHEN to call it and HOW to
present what it returns.

Owner: benchmark
"""
