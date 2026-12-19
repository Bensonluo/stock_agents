"""The stability of a run's log equity (pyfolio's `stability_of_timeseries`)."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _stability, compute_metrics


def test_under_twenty_returns_states_nothing() -> None:
    assert _stability(pd.Series([0.01, -0.02, 0.03])) is None


def test_a_log_equity_that_is_a_straight_line_reads_one() -> None:
    # 0.1 % a bar, every bar: the log equity is a line with no scatter around it.
    returns = pd.Series([0.001] * 80)

    assert _stability(returns) == pytest.approx(1.0, abs=1e-6)


def test_a_log_equity_scattered_around_its_line_reads_its_squared_correlation() -> None:
    # The log equity climbs one unit a bar and swings one unit off its line.
    path = np.arange(60.0) + np.tile([-1.0, 1.0], 30)
    returns = pd.Series(np.exp(np.diff(path)) - 1.0)

    correlation = np.corrcoef(np.arange(1.0, 60.0), path[1:])[0, 1]
    expected = float(correlation**2)

    assert _stability(returns) == pytest.approx(expected, abs=1e-6)
    assert 0.9 < expected < 1.0


def test_a_wandering_log_equity_reads_lower_than_a_climbing_one() -> None:
    rng = np.random.default_rng(4)
    noise = pd.Series(rng.normal(0.0, 0.01, 200))
    climbing = _stability(0.0005 + noise)
    wandering = _stability(noise)

    assert climbing is not None and wandering is not None
    assert 0 <= wandering < climbing < 1


def test_a_return_that_loses_everything_states_nothing() -> None:
    returns = pd.Series([0.001] * 40)
    returns.iloc[20] = -1.0

    assert _stability(returns) is None


def test_compute_metrics_states_it() -> None:
    equity = (1.0 + pd.Series([0.001] * 80)).cumprod()

    assert compute_metrics(equity)["stability"] == pytest.approx(1.0, abs=1e-6)
    assert compute_metrics(pd.Series([1.0, 1.1]))["stability"] is None
