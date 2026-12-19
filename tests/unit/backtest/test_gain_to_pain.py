"""Schwager's Gain-to-Pain ratio read over the months of a run, and the recovery factor."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _gain_to_pain, _recovery_factor, compute_metrics


def _equity(monthly: list[float]) -> tuple[pd.Series, pd.Series]:
    """A run of month-end closes, one close a month, each month returning as named."""
    per_bar = np.array(monthly)
    index = pd.date_range("2024-01-31", periods=len(monthly) + 1, freq="ME")
    equity = pd.Series(np.cumprod(np.concatenate([[1.0], 1 + per_bar])), index=index)
    return equity, equity.pct_change().dropna()


def test_reads_the_net_of_the_months_over_their_losses() -> None:
    equity, _ = _equity([0.06, -0.02, 0.03, -0.01])
    # The months sum to 0.06 - 0.02 + 0.03 - 0.01 = 0.06 and lose 0.03 in all.
    expected = 2.0

    assert _gain_to_pain(equity) == pytest.approx(expected, abs=1e-6)


def test_is_read_per_month_however_its_bars_move() -> None:
    # Three months of daily bars: two that net out near zero, one that loses.
    days = pd.date_range("2024-01-31", periods=63, freq="B")
    bar_returns = np.resize(np.array([0.005, -0.005]), 62)
    bar_returns[41:] = -0.004
    daily = pd.Series(np.concatenate([[1.0], np.cumprod(1 + bar_returns)]), index=days)
    monthly_returns = daily.pct_change().groupby(daily.index.to_period("M")).sum()
    expected = monthly_returns.sum() / abs(monthly_returns[monthly_returns < 0].sum())

    reading = _gain_to_pain(daily)
    assert reading is not None
    # Stated to six decimals.
    assert reading == pytest.approx(expected, abs=1e-6)


def test_states_nothing_when_no_month_lost() -> None:
    equity, _ = _equity([0.04, 0.02, 0.01])

    assert _gain_to_pain(equity) is None


def test_states_nothing_when_the_run_has_no_dates() -> None:
    equity = pd.Series([1.0, 1.1, 0.9, 1.2, 0.8])

    assert _gain_to_pain(equity) is None


def test_compute_metrics_states_both_readings() -> None:
    equity, _ = _equity([0.06, -0.12, 0.03])
    metrics = compute_metrics(equity)

    assert metrics["gain_to_pain_ratio"] == pytest.approx(-0.03 / 0.12, abs=1e-6)
    # 1.06 * 0.88 * 1.03 - 1 = -0.03937...; the deepest fall is 12 % off the peak.
    expected = (1.06 * 0.88 * 1.03 - 1) / 0.12
    assert metrics["recovery_factor"] == pytest.approx(expected, abs=1e-6)


def test_recovery_factor_is_the_return_over_the_deepest_fall() -> None:
    equity, _ = _equity([0.10, -0.05, 0.08])

    assert _recovery_factor(equity) == pytest.approx((1.10 * 0.95 * 1.08 - 1) / 0.05, abs=1e-6)


def test_recovery_factor_states_nothing_when_the_run_never_fell() -> None:
    equity, _ = _equity([0.05, 0.03])

    assert _recovery_factor(equity) is None
