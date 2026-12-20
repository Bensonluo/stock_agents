"""Offline checks for the one-off index verification tool."""
import pandas as pd
import pytest

from scripts import verify_yahoo_index_walkforward as verifier


def test_fetch_index_preserves_observed_shanghai_dates(monkeypatch):
    dates = pd.to_datetime(["2026-06-25", "2026-06-26"])
    timestamps = [int(pd.Timestamp(day, tz="Asia/Shanghai").timestamp()) for day in dates]

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"chart": {"result": [{"timestamp": timestamps,
                    "indicators": {"quote": [{"close": [100.0, 102.0]}]}}]}}

    monkeypatch.setattr(verifier.requests, "get", lambda *args, **kwargs: Response())
    assert verifier.fetch_index(dates).tolist() == [100.0, 102.0]
    observed = verifier.fetch_index(dates.append(pd.DatetimeIndex(["2026-06-29"])))
    assert observed.index.equals(dates)


def test_coverage_table_reports_index_and_panel_date_differences():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    result = verifier.coverage_table(
        dates[[0, 2]], pd.Series([100., 110.], index=dates[:2]), dates[2:],
        {"compared_days": 0, "missing_omitted": 0,
         "missing": [{"date": "2024-01-04", "reason": "missing_previous_close"}]},
    )
    assert result["index_dates_absent_from_panel"] == ["2024-01-03"]
    assert result["panel_dates_absent_from_index"] == ["2024-01-04"]
    assert result["missing_previous_close_dates"] == ["2024-01-04"]


def test_daily_comparison_uses_previous_trading_day_across_oos_gaps():
    dates = pd.date_range("2026-01-01", periods=5)
    benchmark = pd.Series([100.0, 110.0, 220.0, 198.0, 217.8], index=dates)
    # Only days 1 and 4 are OOS. Day 4 uses day 3, not day 1.
    equity = pd.Series([1100.0, 1210.0], index=dates[[1, 4]])
    final, error = verifier.compare_daily(dates, benchmark, equity, 1000.0)
    assert final == pytest.approx(1210.0)
    assert error < 1e-6
    equity.iloc[1] = 1200.0
    with pytest.raises(ValueError, match="Benchmark mismatch"):
        verifier.compare_daily(dates, benchmark, equity, 1000.0)
