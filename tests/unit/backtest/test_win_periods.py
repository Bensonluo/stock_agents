import pandas as pd

from app.backtest.metrics import _win_periods, compute_metrics


def _equity() -> pd.Series:
    # six moving days in January, then flat through the first bar of April
    values = [100.0, 101.0, 100.5, 100.5, 101.0, 100.0]
    dates = list(pd.bdate_range("2024-01-02", "2024-01-09"))
    tail = pd.bdate_range("2024-01-10", "2024-04-01")
    return pd.Series(values + [100.0] * len(tail), index=pd.DatetimeIndex(dates + list(tail)))


def test_the_share_of_complete_calendar_periods_that_made_money() -> None:
    reading = _win_periods(_equity())
    # 64 dated returns: +1 %, -0.5 %, 0 %, +0.5 %, -1 %, then the flat tail, which does not win
    assert reading["D"] == {"wins": 2, "periods": 64, "benchmark": None}
    # the first week opens before the run does, so the weeks count from the second
    assert reading["W"] == {"wins": 0, "periods": 12, "benchmark": None}
    # January and the first quarter open before the first bar, so they are left out too
    assert reading["M"] == {"wins": 0, "periods": 2, "benchmark": None}
    assert reading["Q"] is None
    assert reading["Y"] is None


def test_the_benchmarks_own_periods_are_stated_beside_the_runs() -> None:
    equity = _equity()
    benchmark = pd.Series(100.0, index=equity.index)
    reading = _win_periods(equity, benchmark)
    assert reading["D"]["wins"] == 2
    assert reading["D"]["benchmark"] == {"wins": 0, "periods": 64}
    assert reading["Y"] is None


def test_a_run_without_dates_states_nothing() -> None:
    assert _win_periods(pd.Series([1.0, 1.1, 0.9])) is None


def test_compute_metrics_states_the_winning_periods() -> None:
    metrics = compute_metrics(_equity())
    assert metrics["win_periods"]["M"] == {"wins": 0, "periods": 2, "benchmark": None}
