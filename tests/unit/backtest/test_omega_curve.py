"""The Omega ratio of a run read across the thresholds it is asked to clear."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import TRADING_DAYS_PER_YEAR, _omega_at, _omega_curve, compute_metrics

STEP = 0.025


def _per_bar(annual: float) -> float:
    return (1 + annual) ** (1 / TRADING_DAYS_PER_YEAR) - 1


def test_a_threshold_is_turned_into_its_bar_return_before_the_bars_are_split() -> None:
    returns = pd.Series([0.03, -0.01, 0.01, -0.02, 0.0])

    omega = _omega_at(returns, 0.10)

    threshold = _per_bar(0.10)
    gains = (0.03 - threshold) + (0.01 - threshold)
    losses = (threshold + 0.01) + (threshold + 0.02) + threshold
    assert omega == pytest.approx(gains / losses, abs=1e-6)


def test_the_zero_threshold_is_the_omega_ratio_of_the_run() -> None:
    returns = pd.Series([0.03, -0.01, 0.01, -0.02])

    curve = _omega_curve(returns)

    assert curve[0] == (0.0, pytest.approx(0.04 / 0.03, abs=1e-6))


def test_the_curve_falls_as_the_threshold_rises_and_ends_where_no_bar_clears_it() -> None:
    # 0.1 % a bar is about 28.5 % a year: every threshold up to 20 % clears bars.
    returns = pd.Series([0.001] * 300 + [-0.02] * 3)

    curve = _omega_curve(returns)

    thresholds = [point[0] for point in curve]
    assert thresholds == [round(STEP * i, 4) for i in range(9)]
    values = [point[1] for point in curve]
    assert values == sorted(values, reverse=True)
    assert values[-1] < values[0]

    # A run that gains nothing over 2.5 % a year ends its curve there.
    small = _omega_curve(pd.Series([_per_bar(0.025)] * 300 + [-0.01] * 3))
    assert [point[0] for point in small] == [0.0]


def test_a_run_that_cannot_be_read_states_no_curve() -> None:
    assert _omega_curve(pd.Series([0.01], dtype=float)) == []
    assert _omega_curve(pd.Series([0.01, 0.02])) == []


def test_compute_metrics_states_the_curve_of_the_run_and_of_the_benchmark() -> None:
    equity = pd.Series(
        np.r_[1.0, np.cumprod(1 + np.tile([0.001] * 19 + [-0.004], 15))],
        index=pd.bdate_range("2024-01-01", periods=301),
    )
    benchmark = pd.Series(np.r_[1.0, np.cumprod(1 + np.full(300, -0.0005))], index=equity.index)

    metrics = compute_metrics(equity, benchmark_equity=benchmark)

    assert metrics["omega_curve"]["run"][0][1] == pytest.approx(metrics["omega_ratio"], abs=1e-9)
    assert metrics["omega_curve"]["benchmark"] is None
    scaled = compute_metrics(equity, benchmark_equity=equity * 0.9)["omega_curve"]
    assert scaled["benchmark"] == scaled["run"]
    bare = compute_metrics(equity)
    assert bare["omega_curve"]["benchmark"] is None
    assert bare["omega_curve"]["run"][0][1] == pytest.approx(bare["omega_ratio"], abs=1e-9)
