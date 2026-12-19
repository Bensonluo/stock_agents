import numpy as np
import pandas as pd

from app.backtest.metrics import _common_sense_ratio, _tail_ratio, compute_metrics


def _returns(seed: int = 3) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(0.0004 + rng.normal(0, 0.01, 240))


def test_the_ratio_is_the_bar_profit_factor_over_the_tail_ratio() -> None:
    returns = _returns()
    gains = float(returns[returns > 0].sum())
    losses = float(-returns[returns < 0].sum())
    reading = _common_sense_ratio(returns)
    assert abs(reading - gains / losses * _tail_ratio(returns)) < 1e-6


def test_a_run_too_short_for_a_tail_ratio_states_none() -> None:
    assert _common_sense_ratio(pd.Series([0.01, -0.02] * 5)) is None


def test_a_run_without_a_loss_states_none() -> None:
    assert _common_sense_ratio(pd.Series([0.01] * 30)) is None


def test_compute_metrics_states_the_ratio() -> None:
    dates = pd.bdate_range("2024-01-02", periods=240)
    equity = pd.Series((1 + _returns()).cumprod().to_numpy(), index=dates)
    metrics = compute_metrics(equity)
    assert metrics["common_sense_ratio"] is not None
    assert metrics["common_sense_ratio"] > 0
