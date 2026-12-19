"""One reading that states a curve's calendar periods for every surface."""

import pandas as pd

from app.backtest.metrics import _period_extremes, _win_periods, period_readings


def _equity() -> pd.Series:
    values = [100.0, 101.0, 100.5, 100.5, 101.0, 100.0]
    dates = list(pd.bdate_range("2024-01-02", "2024-01-09"))
    tail = pd.bdate_range("2024-01-10", "2024-04-01")
    return pd.Series(values + [100.0] * len(tail), index=pd.DatetimeIndex(dates + list(tail)))


def test_the_reading_holds_the_extremes_and_the_winning_periods() -> None:
    equity = _equity()
    benchmark = pd.Series(100.0, index=equity.index)

    reading = period_readings(equity, benchmark)

    assert reading["period_extremes"] == _period_extremes(equity, benchmark)
    assert reading["win_periods"] == _win_periods(equity, benchmark)


def test_a_curve_without_a_benchmark_states_the_run_alone() -> None:
    reading = period_readings(_equity())

    assert reading["win_periods"]["D"]["benchmark"] is None


def test_a_curve_without_dates_states_none_for_both() -> None:
    assert period_readings(pd.Series([1.0, 1.1])) == {"period_extremes": None, "win_periods": None}
