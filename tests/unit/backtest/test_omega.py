"""The Omega ratio of a run: the gains above zero over the losses below it."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _omega_ratio, compute_metrics


def test_the_gains_above_zero_are_read_over_the_losses_below_it() -> None:
    returns = pd.Series([0.03, -0.01, 0.01, -0.02, 0.0])

    omega = _omega_ratio(returns)

    # 0.03 + 0.01 over 0.01 + 0.02; a bar that broke even belongs to neither side.
    assert omega == pytest.approx(0.04 / 0.03, abs=1e-6)


def test_a_run_that_never_lost_states_none_rather_than_an_unbounded_ratio() -> None:
    assert _omega_ratio(pd.Series([0.01, 0.02, 0.0])) is None
    assert _omega_ratio(pd.Series([0.0, 0.0, 0.0])) is None


def test_a_run_that_never_gained_reads_zero() -> None:
    assert _omega_ratio(pd.Series([-0.01, -0.02, 0.0])) == 0.0


def test_a_run_under_two_bars_states_none() -> None:
    assert _omega_ratio(pd.Series([0.01], dtype=float)) is None
    assert _omega_ratio(pd.Series(dtype=float)) is None


def test_a_rising_run_reads_above_one_and_a_falling_one_below() -> None:
    rising = pd.Series(np.r_[1.0, np.cumprod(1 + np.linspace(0.02, -0.01, 120))])
    falling = pd.Series(np.r_[1.0, np.cumprod(1 + np.linspace(-0.02, 0.01, 120))])

    assert compute_metrics(rising)["omega_ratio"] > 1.0
    assert compute_metrics(falling)["omega_ratio"] < 1.0


def test_omega_counts_each_bar_by_how_far_it_stood_from_zero() -> None:
    # Nine bars of +1 % and one of -4 %: the mean is positive, the gains
    # outweigh the losses 9 to 4.
    assert _omega_ratio(pd.Series([0.01] * 9 + [-0.04])) == pytest.approx(0.09 / 0.04, abs=1e-6)
    assert _omega_ratio(pd.Series([0.01] * 9 + [-0.12])) == pytest.approx(0.75, abs=1e-6)
