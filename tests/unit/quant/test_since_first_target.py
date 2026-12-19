"""The run read again from the bar its sleeves first named a target."""

from __future__ import annotations

import pandas as pd

from app.quant.backtest.warmup import since_first_target


def _run():
    dates = pd.bdate_range("2024-01-02", periods=27)
    # All cash for three bars, then a book that loses and comes back.
    path = [90.0, 95.0] + [100.0] * 21 + [110.0]
    bench = [95.0, 97.0] + [99.0] * 21 + [104.5]
    equity = pd.Series([100.0] * 3 + path, index=dates)
    benchmark = pd.Series([100.0] * 3 + bench, index=dates)
    return dates, equity, benchmark


class TestSinceFirstTarget:
    def test_the_run_is_read_again_from_the_close_before_the_first_target_bar(self):
        dates, equity, benchmark = _run()
        reading = since_first_target(
            equity,
            {"first_target_date": dates[2].strftime("%Y-%m-%d")},
            benchmark_equity=benchmark,
        )

        assert reading is not None
        assert reading["date"] == "2024-01-04"
        assert reading["bars_before"] == 2
        # The close before the first target bar opens the reading, so the
        # bar the book was first held on counts among its returns.
        assert reading["bars"] == 25
        assert reading["total_return"] == round(110.0 / 100.0 - 1, 6)
        assert reading["benchmark_total_return"] == round(104.5 / 100.0 - 1, 6)
        assert reading["excess_vs_benchmark"] == round((110.0 / 100.0 - 1) - (104.5 / 100.0 - 1), 6)
        assert reading["max_drawdown"] == 0.10
        assert reading["sharpe"] is not None

    def test_no_reading_without_a_first_target_or_with_fewer_than_21_bars_from_it(self):
        dates, equity, _ = _run()

        assert since_first_target(equity, {}) is None
        assert since_first_target(equity, None) is None
        assert (
            since_first_target(equity, {"first_target_date": dates[12].strftime("%Y-%m-%d")})
            is None
        )

    def test_a_date_the_equity_does_not_carry_states_nothing(self):
        _, equity, _ = _run()

        assert since_first_target(equity, {"first_target_date": "2023-01-03"}) is None

    def test_a_benchmark_that_starts_later_is_read_over_the_shared_bars(self):
        dates, equity, benchmark = _run()
        late = benchmark.copy()
        late.iloc[:25] = float("nan")

        reading = since_first_target(
            equity,
            {"first_target_date": dates[2].strftime("%Y-%m-%d")},
            benchmark_equity=late,
        )

        assert reading is not None
        assert reading["benchmark_total_return"] == round(104.5 / 99.0 - 1, 6)
        assert reading["benchmark_bars"] == 1
        assert reading["excess_vs_benchmark"] == round((110.0 / 100.0 - 1) - (104.5 / 99.0 - 1), 6)

    def test_the_first_target_bar_is_counted_from_the_cash_it_opened_on(self):
        dates = pd.bdate_range("2024-01-02", periods=27)
        # Cash through bar 2, and the book gains a point on the bar it is first held.
        equity = pd.Series([100.0] * 3 + [101.0] + [101.0] * 22 + [111.1], index=dates)

        reading = since_first_target(equity, {"first_target_date": dates[3].strftime("%Y-%m-%d")})

        assert reading is not None
        assert reading["date"] == "2024-01-05"
        assert reading["bars_before"] == 3
        assert reading["total_return"] == round(111.1 / 100.0 - 1, 6)
