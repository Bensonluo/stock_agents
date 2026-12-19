"""The run read again from the bar its sleeves first named a target."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from app.backtest.metrics import compute_metrics

# The returns a reading needs before its risk figures say anything.
MIN_READING_RETURNS = 20


def since_first_target(
    equity: pd.Series,
    lot_fit: Mapping[str, Any] | None,
    *,
    benchmark_equity: pd.Series | None = None,
) -> dict[str, Any] | None:
    """The equity curve read again from the bar the run first named a target.

    A run opens with every sleeve warming up, and those bars sit in cash. This
    reads the run as it went from the first target on: the curve from the close
    before its first target bar to the end, so the move of the bar the book was
    first held on counts, the benchmark over the bars the two share, and how many bars
    came before. It states the run as it happened from there and rescales
    nothing, so the book on that bar is the one the run had built. ``None``
    when no first target is stated, the equity does not carry its date, or
    fewer than ``MIN_READING_RETURNS`` returns follow it.
    """
    if not lot_fit:
        return None
    first = lot_fit.get("first_target_date")
    if first is None:
        return None
    try:
        date = pd.Timestamp(first)
    except (ValueError, TypeError):
        return None
    positions = equity.index.get_indexer([date])
    if len(positions) == 0 or positions[0] < 0:
        return None
    # The first target bar is the first one the book was held on, opened from
    # cash: the reading opens on the close before it, so that bar's move counts.
    start = int(positions[0])
    if start < 1:
        return None
    curve = equity.iloc[start - 1 :].dropna()
    if len(curve) < MIN_READING_RETURNS + 1 or float(curve.iloc[0]) <= 0:
        return None
    metrics = compute_metrics(curve)
    reading: dict[str, Any] = {
        "date": equity.index[start].strftime("%Y-%m-%d"),
        "bars_before": start,
        "bars": len(curve) - 1,
        "total_return": metrics["total_return"],
        "sharpe": metrics["sharpe"],
        "max_drawdown": metrics["max_drawdown"],
        "benchmark_total_return": None,
        "benchmark_bars": None,
        "excess_vs_benchmark": None,
    }
    if benchmark_equity is not None:
        shared = benchmark_equity.reindex(curve.index).dropna()
        if len(shared) >= 2 and float(shared.iloc[0]) > 0:
            benchmark_return = float(shared.iloc[-1] / shared.iloc[0] - 1)
            reading["benchmark_total_return"] = round(benchmark_return, 6)
            reading["benchmark_bars"] = len(shared) - 1
            reading["excess_vs_benchmark"] = round(
                float(metrics["total_return"]) - benchmark_return, 6
            )
    return reading
