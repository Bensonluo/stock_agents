"""The best and the worst of a run's rolling windows, and when each ended."""

from __future__ import annotations

import pandas as pd
import pytest

from app.backtest.metrics import _rolling_windows, compute_metrics


def _dated_equity(values: list[float]) -> pd.Series:
    index = pd.bdate_range("2024-01-02", periods=len(values))
    return pd.Series(values, index=index)


def test_a_monotonic_run_has_its_worst_window_first_and_its_best_last() -> None:
    equity = _dated_equity([100 + i for i in range(67)])
    # Every window gains 63 points, so the one that starts lowest gains most.
    reading = _rolling_windows(equity)["rolling_extremes"]["63"]

    assert reading["best"] == pytest.approx(1.63 - 1, abs=1e-6)
    assert reading["best_end"] == str(equity.index[63].date())
    assert reading["worst"] == pytest.approx(166 / 103 - 1, abs=1e-6)
    assert reading["worst_end"] == str(equity.index[66].date())


def test_a_tie_reads_the_window_that_ended_first() -> None:
    # 100 x 64, then 110, 110, 110: the window ending on the last 100 reads flat, as
    # does the one that starts and ends on a 110; the first is stated.
    equity = _dated_equity([100] * 64 + [110] * 3)

    reading = _rolling_windows(equity)["rolling_extremes"]["63"]

    assert reading["worst"] == 0.0
    assert reading["worst_end"] == str(equity.index[63].date())


def test_a_run_without_dates_states_the_returns_and_no_dates() -> None:
    reading = _rolling_windows(pd.Series([100.0] * 64 + [90.0] * 3))["rolling_extremes"]["63"]

    assert reading["worst"] == pytest.approx(-0.1, abs=1e-6)
    assert reading["best"] == 0.0
    assert reading["worst_end"] is None
    assert reading["best_end"] is None


def test_a_window_length_a_run_cannot_hold_states_nothing() -> None:
    reading = compute_metrics(_dated_equity([100 + i for i in range(70)]))["rolling_extremes"]

    assert reading["252"] is None
    assert reading["63"] is not None
