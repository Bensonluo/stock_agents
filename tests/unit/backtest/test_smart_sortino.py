import numpy as np
import pandas as pd

from app.backtest.metrics import _smart_sharpe, _smart_sortino, _sortino, compute_metrics


def _trending_returns() -> pd.Series:
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 0.01, 400)
    # a small positive drift, so the Sortino ratio reads above zero
    return pd.Series(0.003 + noise + 0.4 * np.concatenate([[0.0], noise[:-1]]))


def test_smart_sortino_is_the_sortino_over_the_autocorrelation_penalty() -> None:
    returns = _trending_returns()
    reading = _smart_sortino(returns)
    assert reading["autocorr_penalty"] == _smart_sharpe(returns)["autocorr_penalty"]
    assert abs(reading["smart_sortino"] - _sortino(returns) / reading["autocorr_penalty"]) < 1e-6


def test_a_penalty_that_widens_the_sharpe_widens_the_sortino_too() -> None:
    returns = _trending_returns()
    reading = _smart_sortino(returns)
    assert _sortino(returns) > 0
    assert reading["autocorr_penalty"] > 1.0
    assert reading["smart_sortino"] < _sortino(returns)


def test_returns_without_a_downside_state_no_smart_sortino() -> None:
    reading = _smart_sortino(pd.Series([0.01] * 30))
    assert reading["smart_sortino"] is None
    assert reading["autocorr_penalty"] > 1.0


def test_a_run_too_short_to_read_keeps_a_penalty_of_one() -> None:
    assert _smart_sortino(pd.Series([0.01])) == {
        "autocorr_penalty": 1.0,
        "smart_sortino": None,
    }


def test_compute_metrics_states_the_smart_sortino() -> None:
    dates = pd.bdate_range("2024-01-02", periods=400)
    equity = pd.Series((1 + _trending_returns()).cumprod().to_numpy(), index=dates)
    metrics = compute_metrics(equity)
    assert metrics["smart_sortino"] is not None
    assert metrics["sortino"] > 0
    assert metrics["smart_sortino"] < metrics["sortino"]
