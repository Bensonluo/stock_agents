"""The tail ratio of a run's bar returns (QuantStats' `tail_ratio`)."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _tail_ratio, compute_metrics


def test_under_twenty_returns_states_nothing() -> None:
    assert _tail_ratio(pd.Series([0.01, -0.02, 0.03])) is None


def test_the_ninety_fifth_percentile_gain_over_the_fifth_percentile_loss() -> None:
    # Forty evenly spaced returns from -2 % to +6 %: the 95th percentile sits
    # at 5.6 % and the 5th at -1.6 %.
    returns = pd.Series(np.linspace(-0.02, 0.06, 40))

    assert _tail_ratio(returns) == pytest.approx(3.5, abs=1e-6)


def test_symmetric_tails_read_one() -> None:
    assert _tail_ratio(pd.Series(np.linspace(-0.04, 0.04, 40))) == pytest.approx(1.0, abs=1e-6)


def test_a_run_whose_fifth_percentile_loses_nothing_states_nothing() -> None:
    assert _tail_ratio(pd.Series(np.linspace(0.0, 0.06, 40))) is None
    assert _tail_ratio(pd.Series([0.01] * 40)) is None


def test_compute_metrics_states_it() -> None:
    returns = pd.Series(np.linspace(-0.02, 0.06, 40))
    equity = (1.0 + returns).cumprod()

    metrics = compute_metrics(equity)

    assert metrics["tail_ratio"] is not None
    assert compute_metrics(pd.Series([1.0, 1.1]))["tail_ratio"] is None
