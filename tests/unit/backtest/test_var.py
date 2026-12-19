"""The daily Value-at-Risk of a run's bar returns, read the historical way."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import compute_metrics


def _equity(returns) -> pd.Series:
    values = 100_000.0 * np.cumprod(np.concatenate([[1.0], 1 + returns]))
    return pd.Series(values, index=pd.bdate_range("2024-01-02", periods=len(values)))


def test_var_is_the_bar_lost_on_a_day_in_the_worst_twentieth_of_days() -> None:
    returns = np.concatenate([np.full(79, 0.004), np.linspace(-0.01, -0.06, 21)])
    metrics = compute_metrics(_equity(returns))

    # the same cut-off the expected shortfall averages its tail from
    assert metrics["var_95_daily"] == pytest.approx(float(np.percentile(returns, 5)), abs=1e-6)
    assert metrics["var_95_daily"] < 0
    # the mean of the tail lies at or beyond the cut-off
    assert metrics["cvar_95_daily"] <= metrics["var_95_daily"] + 1e-9


def test_a_flat_run_reads_no_loss_and_a_short_one_states_none() -> None:
    assert compute_metrics(_equity(np.full(40, 0.0)))["var_95_daily"] == 0.0
    assert compute_metrics(_equity(np.full(19, 0.01)))["var_95_daily"] is None
