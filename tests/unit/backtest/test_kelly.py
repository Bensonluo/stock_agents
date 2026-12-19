"""The Kelly fraction of a run, read off its bars' win rate and payoff."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _kelly_fraction, compute_metrics


def test_the_fraction_is_the_win_rate_less_the_loss_rate_over_the_payoff() -> None:
    # Five bars: three gain 2 %, two lose 1 %. W = 0.6, L = 0.4, R = 2.
    returns = pd.Series([0.02, -0.01, 0.02, -0.01, 0.02])

    kelly = _kelly_fraction(returns)

    assert kelly == pytest.approx(0.6 - 0.4 / 2, abs=1e-6)


def test_a_bar_that_broke_even_counts_as_a_bar_that_did_not_win() -> None:
    # Two wins and one flat bar among five: W = 0.4 over the average win and loss.
    kelly = _kelly_fraction(pd.Series([0.02, -0.01, 0.02, -0.01, 0.0]))

    assert kelly == pytest.approx(0.4 - 0.6 / 2, abs=1e-6)


def test_a_run_whose_losses_outweigh_its_wins_reads_below_zero() -> None:
    kelly = _kelly_fraction(pd.Series([0.01, 0.01, -0.03]))

    assert kelly == pytest.approx(-1 / 3, abs=1e-6)
    assert kelly < 0


def test_a_run_with_no_loss_or_no_gain_states_none() -> None:
    assert _kelly_fraction(pd.Series([0.01, 0.02])) is None
    assert _kelly_fraction(pd.Series([-0.01, -0.02])) is None
    assert _kelly_fraction(pd.Series([0.0, 0.0])) is None
    assert _kelly_fraction(pd.Series(dtype=float)) is None


def test_compute_metrics_states_the_fraction_of_the_run() -> None:
    returns = np.array([0.02, -0.01, 0.02, -0.01, 0.02])
    equity = pd.Series(np.r_[1.0, np.cumprod(1 + returns)])

    metrics = compute_metrics(equity)

    assert metrics["kelly_fraction"] == pytest.approx(_kelly_fraction(pd.Series(returns)), abs=1e-6)
    assert metrics["kelly_fraction"] == pytest.approx(0.4, abs=1e-3)
