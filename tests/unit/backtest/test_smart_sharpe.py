"""The Sharpe ratio of a run with its returns' autocorrelation penalized."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _smart_sharpe, compute_metrics


def _returns(count: int, seed: int = 7) -> pd.Series:
    """Returns that are hard to predict from their own last value, close to uncorrelated."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 0.01, count)
    return pd.Series(0.0004 + noise, index=pd.bdate_range("2024-01-01", periods=count))


def test_a_run_whose_returns_follow_each_other_is_penalized() -> None:
    # A 100-bar run that rises for 20 bars and falls for 20, each move 1 %.
    returns = pd.Series(np.where((np.arange(100) // 20) % 2 == 0, 0.01, -0.01))
    reading = _smart_sharpe(returns)

    # Four turns among the 99 pairs of bars leave the lag-1 correlation near one.
    coef = abs(np.corrcoef(returns.to_numpy()[:-1], returns.to_numpy()[1:])[0, 1])
    assert coef > 0.9
    weights = (100 - np.arange(1, 100)) / 100
    penalty = np.sqrt(1 + 2 * float((weights * coef ** np.arange(1, 100)).sum()))
    assert reading["autocorr_penalty"] == pytest.approx(penalty, abs=1e-6)
    sharpe = float(returns.mean() / returns.std(ddof=1) * np.sqrt(252))
    assert reading["smart_sharpe"] == pytest.approx(sharpe / penalty, abs=1e-5)


def test_a_run_whose_returns_do_not_follow_each_other_keeps_its_sharpe() -> None:
    returns = _returns(600)

    reading = _smart_sharpe(returns)

    assert reading["autocorr_penalty"] == pytest.approx(1.0, abs=0.08)
    assert reading["smart_sharpe"] == pytest.approx(reading["sharpe"], rel=0.04)


def test_a_run_without_a_sharpe_reading_states_none() -> None:
    assert _smart_sharpe(pd.Series(dtype=float)) == {
        "sharpe": None,
        "autocorr_penalty": 1.0,
        "smart_sharpe": None,
    }
    assert _smart_sharpe(pd.Series([0.01, -0.01, 0.01]))["smart_sharpe"] is not None
    flat = _smart_sharpe(pd.Series([0.0, 0.0, 0.0]))
    assert flat["autocorr_penalty"] == 1.0
    assert flat["smart_sharpe"] is None


def test_compute_metrics_states_the_penalty_of_the_run() -> None:
    equity = pd.Series(np.r_[1.0, np.cumprod(1 + _returns(400).to_numpy())])

    metrics = compute_metrics(equity)

    assert metrics["smart_sharpe"] == pytest.approx(
        metrics["sharpe"] / metrics["autocorr_penalty"], rel=1e-5
    )
    assert metrics["autocorr_penalty"] >= 1.0


def test_a_run_whose_returns_do_not_move_states_the_neutral_penalty_and_no_sharpe() -> None:
    metrics = compute_metrics(pd.Series(np.ones(50)))

    assert metrics["sharpe"] is None
    assert metrics["autocorr_penalty"] == 1.0
    assert metrics["smart_sharpe"] is None
