"""The skewness and the excess kurtosis of a run's bar returns, as QuantStats states them."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import MIN_TRACK_RECORD_BARS, compute_metrics


def _equity(returns) -> pd.Series:
    values = 100_000.0 * np.cumprod(np.concatenate([[1.0], 1 + returns]))
    return pd.Series(values, index=pd.bdate_range("2024-01-02", periods=len(values)))


def test_the_shape_is_read_as_quantstats_reads_it() -> None:
    # One large loss among steady gains: a longer left tail and heavier tails than a normal's.
    returns = np.concatenate([np.full(59, 0.004), [-0.2]])
    equity = _equity(returns)

    metrics = compute_metrics(equity)

    returns = equity.pct_change().dropna()
    assert metrics["skew"] == pytest.approx(float(returns.skew()), abs=1e-6)
    assert metrics["kurtosis"] == pytest.approx(float(returns.kurt()), abs=1e-6)
    assert metrics["skew"] < 0
    assert metrics["kurtosis"] > 0


def test_a_short_or_flat_run_states_no_shape() -> None:
    short = compute_metrics(_equity(np.full(MIN_TRACK_RECORD_BARS - 1, 0.01)))
    assert short["skew"] is None
    assert short["kurtosis"] is None

    flat = compute_metrics(_equity(np.full(40, 0.0)))
    assert flat["skew"] is None
    assert flat["kurtosis"] is None
