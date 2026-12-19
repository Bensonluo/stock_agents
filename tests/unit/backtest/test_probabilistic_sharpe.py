"""The probability that a run's Sharpe ratio reads above zero (QuantStats' PSR)."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from app.backtest.metrics import _probabilistic_sharpe, compute_metrics


def test_under_twenty_returns_states_nothing() -> None:
    assert _probabilistic_sharpe(pd.Series([0.01, -0.02, 0.03])) is None


def test_a_run_whose_returns_never_move_states_nothing() -> None:
    assert _probabilistic_sharpe(pd.Series([0.0] * 60)) is None


def test_it_reads_as_bailey_and_lopez_de_prado_state_it() -> None:
    # The per-bar Sharpe over its standard error, widened by skew and kurtosis,
    # read through the normal distribution: Phi(SR / sigma).
    rng = np.random.default_rng(9)
    returns = pd.Series(rng.normal(0.0007, 0.012, 240))

    sr = float(np.mean(returns) / np.std(returns, ddof=1))
    sigma = np.sqrt(
        (1 - stats.skew(returns) * sr + (stats.kurtosis(returns, fisher=False) - 1) / 4 * sr**2)
        / (len(returns) - 1)
    )
    expected = float(stats.norm.cdf(sr / sigma))

    assert _probabilistic_sharpe(returns) == pytest.approx(expected, abs=1e-4)


def test_a_run_that_loses_reads_below_a_half_and_one_that_gains_above() -> None:
    rng = np.random.default_rng(2)
    # Noise centred on zero, so the drift is the mean of each series exactly.
    noise = pd.Series(rng.normal(0.0, 0.004, 600))
    noise = noise - float(noise.mean())

    losing = _probabilistic_sharpe(-0.0004 + noise)
    gaining = _probabilistic_sharpe(0.0004 + noise)

    assert losing is not None and gaining is not None
    assert losing < 0.05
    assert gaining > 0.95


def test_a_longer_run_is_more_certain_of_the_same_ratio() -> None:
    rng = np.random.default_rng(5)
    base = pd.Series(rng.normal(0.0003, 0.01, 150))
    base = base - float(base.mean()) + 0.0003

    short = _probabilistic_sharpe(base)
    long = _probabilistic_sharpe(pd.concat([base] * 3, ignore_index=True))

    assert short is not None and long is not None
    assert long > short


def test_compute_metrics_states_it() -> None:
    rng = np.random.default_rng(9)
    equity = (1.0 + pd.Series(rng.normal(0.0007, 0.012, 240))).cumprod()

    reading = compute_metrics(equity)["sharpe_above_zero_prob"]
    assert reading is not None
    assert 0 <= reading <= 1
    assert compute_metrics(pd.Series([1.0, 1.1]))["sharpe_above_zero_prob"] is None
