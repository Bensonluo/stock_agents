import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.walkforward_benchmark import benchmark_test_returns
from app.quant.data.panel import MarketPanel


def test_exchange_session_missing_from_panel_is_used_as_previous_close():
    dates = pd.to_datetime(["2024-01-02", "2024-01-04"])
    frame = pd.DataFrame(
        {key: [100, 100] for key in ("open", "high", "low", "close", "volume")}, index=dates
    )
    benchmark = pd.Series(
        [100.0, 120.0, 132.0], index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    )
    panel = MarketPanel.from_symbol_frames({"A": frame}, benchmark=benchmark, market="us")
    returns, coverage = benchmark_test_returns(
        panel.benchmark_unaligned_close, "us", dates, dates[-1:], []
    )
    assert returns.iloc[0] == pytest.approx(0.1)
    assert coverage["calendar_basis"] == "exchange_calendar"
    assert len(panel.benchmark_close) == 2
    assert panel.slice_until(dates[0]).benchmark_unaligned_close.index.tolist() == [dates[0]]


def test_missing_previous_exchange_close_is_not_replaced_by_older_close():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    prices = pd.Series([100.0, np.nan, 130.0], index=dates)
    returns, coverage = benchmark_test_returns(
        prices,
        "us",
        dates,
        dates[-1:],
        [{"fold": 2, "test_start": "2024-01-04", "test_end": "2024-01-04"}],
    )
    assert np.isnan(returns.iloc[0])
    assert coverage["missing"] == [
        {"date": "2024-01-04", "reason": "missing_previous_close", "previous_session": "2024-01-03"}
    ]
    assert coverage["folds_affected"] == [2]


def test_outside_calendar_close_stops_comparison():
    dates = pd.to_datetime(["2024-01-05", "2024-01-06", "2024-01-08"])
    _, coverage = benchmark_test_returns(
        pd.Series([100.0, 101.0, 102.0], index=dates), "us", dates, dates[1:], []
    )
    assert coverage["missing"][0]["reason"] == "priced_outside_calendar"


def test_observed_calendar_is_unverified_and_missing_rows_are_bounded():
    # A market this adapter serves no exchange calendar for keeps the
    # benchmark's own dates and says the calendar is not verified.
    dates = pd.bdate_range("2024-01-01", periods=90)
    prices = pd.Series(np.nan, index=dates)
    _, coverage = benchmark_test_returns(prices, "hk", dates, dates, [])
    assert coverage["calendar_basis"] == "benchmark_observed_dates"
    assert coverage["calendar_exchange"] is None
    assert not coverage["calendar_complete"]
    assert len(coverage["missing"]) == 40
    assert coverage["missing_omitted"] == 50


def test_shanghai_benchmark_is_read_on_its_own_sessions():
    dates = pd.to_datetime(["2024-09-27", "2024-10-08"])
    frame = pd.DataFrame(
        {key: [100, 100] for key in ("open", "high", "low", "close", "volume")}, index=dates
    )
    # 30 September is a Shanghai session inside the national day break; the
    # index closed at 110 that day and at 121 on the first session after it.
    benchmark = pd.Series(
        [100.0, 110.0, 121.0], index=pd.to_datetime(["2024-09-27", "2024-09-30", "2024-10-08"])
    )
    panel = MarketPanel.from_symbol_frames({"A": frame}, benchmark=benchmark, market="cn")
    returns, coverage = benchmark_test_returns(
        panel.benchmark_unaligned_close, "cn", dates, dates[-1:], []
    )
    assert returns.iloc[0] == pytest.approx(0.1)
    assert coverage["calendar_basis"] == "exchange_calendar"
    assert coverage["calendar_exchange"] == "XSHG"


def test_shanghai_missing_session_close_is_not_replaced_by_an_older_close():
    dates = pd.to_datetime(["2024-09-27", "2024-10-08"])
    frame = pd.DataFrame(
        {key: [100, 100] for key in ("open", "high", "low", "close", "volume")}, index=dates
    )
    # The 30 September close is absent: the holiday break must not fold its
    # rise into the first session after it.
    benchmark = pd.Series(
        [100.0, 121.0], index=pd.to_datetime(["2024-09-27", "2024-10-08"])
    )
    panel = MarketPanel.from_symbol_frames({"A": frame}, benchmark=benchmark, market="cn")
    returns, coverage = benchmark_test_returns(
        panel.benchmark_unaligned_close, "cn", dates, dates[-1:], []
    )
    assert returns.isna().all()
    assert coverage["compared_days"] == 0
    assert coverage["missing"] == [
        {"date": "2024-10-08", "reason": "missing_previous_close", "previous_session": "2024-09-30"}
    ]


def test_gap_days_are_not_compounded_but_first_test_day_is():
    # Five Shanghai sessions of 2024: 1 January is a holiday and no session.
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"])
    prices = pd.Series([100.0, 110.0, 120.0, 120.0, 132.0], index=dates)
    returns, _ = benchmark_test_returns(prices, "cn", dates, dates[[1, 4]], [])
    assert (1 + returns).prod() == pytest.approx(1.21)
