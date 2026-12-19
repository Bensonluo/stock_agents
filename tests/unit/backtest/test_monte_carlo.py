"""The shuffled-return reading of a run's bar returns (QuantStats' Monte Carlo)."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import MONTE_CARLO_SIMS, _monte_carlo


def series_of(returns: list[float]) -> pd.Series:
    return pd.Series(returns, dtype=float)


def test_a_run_shorter_than_twenty_bars_states_nothing() -> None:
    assert _monte_carlo(series_of([0.01, -0.02, 0.03, -0.01, 0.02])) is None


def test_a_run_whose_returns_never_move_states_nothing() -> None:
    assert _monte_carlo(series_of([0.0] * 40)) is None


def test_one_loss_that_is_never_recovered_reads_the_same_on_every_path() -> None:
    # One -50 % bar and nineteen flat bars: whatever the order, the path ends
    # half its peak and never climbs back.
    reading = _monte_carlo(series_of([0.0] * 19 + [-0.5]))

    assert reading is not None
    assert reading["sims"] == MONTE_CARLO_SIMS
    assert reading["max_drawdown_median"] == pytest.approx(0.5, abs=1e-6)
    assert reading["max_drawdown_p95"] == pytest.approx(0.5, abs=1e-6)
    assert reading["max_drawdown_worst"] == pytest.approx(0.5, abs=1e-6)
    assert reading["terminal_return_p5"] == pytest.approx(-0.5, abs=1e-6)
    assert reading["terminal_return_p95"] == pytest.approx(-0.5, abs=1e-6)
    assert reading["run_max_drawdown_share"] == pytest.approx(1.0, abs=1e-6)


def test_a_single_loss_reads_as_deep_on_every_path() -> None:
    # One -50 % bar among nineteen +10 % bars: every path ends at the same
    # place, and a loss taken alone draws down by exactly its own size.
    reading = _monte_carlo(series_of([0.1] * 18 + [-0.5, 0.1]))

    assert reading is not None
    terminal = 1.1**19 * 0.5 - 1
    assert reading["terminal_return_p5"] == pytest.approx(terminal, abs=1e-6)
    assert reading["terminal_return_p95"] == pytest.approx(terminal, abs=1e-6)
    assert reading["max_drawdown_median"] == pytest.approx(0.5, abs=1e-6)
    assert reading["max_drawdown_p95"] == pytest.approx(0.5, abs=1e-6)
    assert reading["max_drawdown_worst"] == pytest.approx(0.5, abs=1e-6)
    assert reading["run_max_drawdown_share"] == pytest.approx(1.0, abs=1e-6)


def test_two_losses_draw_deeper_when_they_land_together() -> None:
    # -30 % and -20 % with eighteen +10 % bars between them in the run. The
    # run took them apart, so its drawdown is the shallower loss, 30 %. A path
    # that shuffles them next to each other draws 1 - 0.7 * 0.8, and one that
    # leaves fewer than six gaining bars between them draws more than 30 %.
    reading = _monte_carlo(series_of([-0.3] + [0.1] * 18 + [-0.2]))

    assert reading is not None
    terminal = 0.7 * 0.8 * 1.1**18 - 1
    assert reading["terminal_return_p5"] == pytest.approx(terminal, abs=1e-6)
    assert reading["max_drawdown_worst"] == pytest.approx(1 - 0.7 * 0.8, abs=1e-6)
    assert 0.3 <= reading["max_drawdown_median"] <= 0.44
    assert reading["max_drawdown_p95"] >= reading["max_drawdown_median"]
    assert reading["run_max_drawdown_share"] == pytest.approx(1.0, abs=1e-6)


def test_losses_the_run_took_together_are_often_parted_by_a_shuffle() -> None:
    # The same two losses taken together in the run: its 44 % is the deepest
    # the paths read, so fewer than all of them reach it.
    reading = _monte_carlo(series_of([-0.3, -0.2] + [0.1] * 18))

    assert reading is not None
    assert reading["max_drawdown_worst"] == pytest.approx(1 - 0.7 * 0.8, abs=1e-6)
    assert 1 / MONTE_CARLO_SIMS <= reading["run_max_drawdown_share"] < 1.0
    assert reading["max_drawdown_median"] < 0.44


def test_the_reading_is_the_same_on_every_call() -> None:
    rng = np.random.default_rng(7)
    returns = pd.Series(rng.normal(0.0005, 0.01, 300))

    equity = (1.0 + returns).cumprod()
    first = _monte_carlo(equity.pct_change().dropna())
    second = _monte_carlo(equity.pct_change().dropna())

    assert first == second
    assert first is not None
    assert 0 <= first["max_drawdown_median"] <= first["max_drawdown_p95"]
    assert first["max_drawdown_p95"] <= first["max_drawdown_worst"] <= 1
    assert first["terminal_return_p5"] <= first["terminal_return_p95"]


def test_a_path_is_never_deeper_than_a_total_loss() -> None:
    rng = np.random.default_rng(3)
    returns = pd.Series(rng.normal(-0.02, 0.08, 252))

    equity = (1.0 + returns).cumprod()
    reading = _monte_carlo(equity.pct_change().dropna())

    assert reading is not None
    assert reading["max_drawdown_worst"] <= 1.0
    # The run itself is one of the paths, so the share never reads zero.
    assert 1 / MONTE_CARLO_SIMS <= reading["run_max_drawdown_share"] <= 1.0


def test_compute_metrics_states_it_under_monte_carlo() -> None:
    from app.backtest.metrics import compute_metrics

    equity = pd.Series(np.linspace(1.0, 1.2, 60) ** 1.0)
    reading = compute_metrics(equity)["monte_carlo"]
    assert reading is not None
    assert reading["sims"] == MONTE_CARLO_SIMS

    assert compute_metrics(pd.Series([1.0, 1.1]))["monte_carlo"] is None
