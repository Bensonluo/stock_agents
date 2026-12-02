"""Tests for MarketPanel multi-asset data model and microstructure masks."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel, cn_price_limit_pct


def _make_ohlcv(
    dates: pd.DatetimeIndex,
    base: float = 100.0,
    drift: float = 0.002,
    volume: float = 1_000_000.0,
    with_amount: bool = False,
) -> pd.DataFrame:
    n = len(dates)
    closes = base * np.cumprod(np.full(n, 1.0 + drift))
    opens = closes * 0.998
    highs = closes * 1.01
    lows = closes * 0.99
    frame = pd.DataFrame(
        {
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": closes,
            "Volume": np.full(n, volume, dtype=float),
        },
        index=dates,
    )
    if with_amount:
        frame["Amount"] = closes * volume * 100.0
    return frame


class TestMarketPanelConstruction:
    def test_from_symbol_frames_aligns_dates_and_sorts_symbols(self):
        dates_a = pd.bdate_range("2024-01-02", periods=5)
        dates_b = pd.bdate_range("2024-01-03", periods=5)
        panel = MarketPanel.from_symbol_frames(
            {
                "MSFT": _make_ohlcv(dates_b, base=200.0),
                "AAPL": _make_ohlcv(dates_a, base=100.0),
            },
            sectors={"AAPL": "Technology", "MSFT": "Technology"},
            market="us",
        )

        assert panel.symbols == ("AAPL", "MSFT")
        assert panel.n_symbols == 2
        assert panel.n_bars == 6
        assert panel.dates.is_monotonic_increasing
        assert not panel.dates.has_duplicates
        assert pd.isna(panel.close.loc[dates_a[0], "MSFT"])
        assert pd.isna(panel.close.loc[dates_b[-1], "AAPL"])

    def test_from_symbol_histories_adapts_fetcher_dict_shape(self):
        dates = ["2024-01-02", "2024-01-03", "2024-01-04"]
        histories = {
            "600519": {
                "dates": dates,
                "open": [1700.0, 1710.0, 1720.0],
                "high": [1720.0, 1730.0, 1740.0],
                "low": [1690.0, 1700.0, 1710.0],
                "close": [1710.0, 1720.0, 1730.0],
                "volume": [10_000.0, 11_000.0, 12_000.0],
                "amount": [1.71e9, 1.89e9, 2.07e9],
            },
            "000858": {
                "dates": dates,
                "open": [140.0, 141.0, 142.0],
                "high": [142.0, 143.0, 144.0],
                "low": [139.0, 140.0, 141.0],
                "close": [141.0, 142.0, 143.0],
                "volume": [50_000.0, 52_000.0, 54_000.0],
                "amount": [7.05e8, 7.38e8, 7.72e8],
            },
        }
        bench = {"dates": dates, "close": [3000.0, 3015.0, 3030.0]}

        panel = MarketPanel.from_symbol_histories(histories, benchmark_history=bench, market="cn")

        assert panel.symbols == ("000858", "600519")
        assert panel.market == "cn"
        assert panel.amount is not None
        assert panel.amount.loc[pd.Timestamp("2024-01-02"), "600519"] == pytest.approx(1.71e9)
        assert panel.benchmark_close is not None
        assert panel.benchmark_close.iloc[-1] == pytest.approx(3030.0)

    def test_rejects_empty_frames(self):
        with pytest.raises(ValueError, match="at least one symbol"):
            MarketPanel.from_symbol_frames({})

    def test_from_symbol_frames_does_not_mutate_caller_inputs(self):
        dates = pd.bdate_range("2024-01-02", periods=4)[::-1]  # unsorted
        raw = _make_ohlcv(dates, base=50.0)
        original_index = raw.index.copy()

        panel = MarketPanel.from_symbol_frames({"AAPL": raw})

        assert list(raw.index) == list(original_index)
        assert panel.dates.is_monotonic_increasing


class TestReturnsAndForwardReturns:
    def test_next_open_forward_returns_avoid_overnight_lookahead(self):
        dates = pd.bdate_range("2024-01-02", periods=5)
        frame = pd.DataFrame(
            {
                "Open": [10.0, 12.0, 15.0, 18.0, 20.0],
                "High": [11.0, 13.0, 16.0, 19.0, 21.0],
                "Low": [9.5, 11.5, 14.5, 17.5, 19.5],
                "Close": [11.0, 14.0, 16.0, 19.0, 21.0],
                "Volume": [1000.0] * 5,
            },
            index=dates,
        )
        panel = MarketPanel.from_symbol_frames({"AAA": frame})

        # Signal at t=0 close executes at t=1 open (12.0) and exits at t=2 open (15.0).
        fwd_1 = panel.forward_returns(horizon=1, execution="next_open")
        assert fwd_1.loc[dates[0], "AAA"] == pytest.approx(15.0 / 12.0 - 1.0)
        assert fwd_1.loc[dates[1], "AAA"] == pytest.approx(18.0 / 15.0 - 1.0)
        assert fwd_1.loc[dates[2], "AAA"] == pytest.approx(20.0 / 18.0 - 1.0)
        # Last two bars cannot complete a t+1 -> t+2 round-trip.
        assert pd.isna(fwd_1.loc[dates[3], "AAA"])
        assert pd.isna(fwd_1.loc[dates[4], "AAA"])

        # Close-to-close comparison mode
        fwd_close = panel.forward_returns(horizon=1, execution="close")
        assert fwd_close.loc[dates[0], "AAA"] == pytest.approx(14.0 / 11.0 - 1.0)
        assert pd.isna(fwd_close.loc[dates[4], "AAA"])

    def test_forward_returns_rejects_non_positive_horizon(self):
        dates = pd.bdate_range("2024-01-02", periods=5)
        panel = MarketPanel.from_symbol_frames({"AAA": _make_ohlcv(dates)})
        with pytest.raises(ValueError, match="horizon"):
            panel.forward_returns(horizon=0)


class TestMicrostructureMasksAndLiquidity:
    def test_tradable_mask_flags_zero_volume_and_missing_bars(self):
        dates = pd.bdate_range("2024-01-02", periods=4)
        df = _make_ohlcv(dates)
        df.iloc[1, df.columns.get_loc("Volume")] = 0.0  # suspended
        df.iloc[2, df.columns.get_loc("Open")] = np.nan  # missing open
        panel = MarketPanel.from_symbol_frames({"600000": df}, market="cn")

        mask = panel.tradable_mask()
        assert list(mask["600000"]) == [True, False, False, True]

    def test_cn_price_limit_pct_by_board(self):
        assert cn_price_limit_pct("600519") == pytest.approx(0.10)
        assert cn_price_limit_pct("000001") == pytest.approx(0.10)
        assert cn_price_limit_pct("300750") == pytest.approx(0.20)
        assert cn_price_limit_pct("688981") == pytest.approx(0.20)
        assert cn_price_limit_pct("830799") == pytest.approx(0.30)
        assert cn_price_limit_pct("AAPL") is None
        assert cn_price_limit_pct("0700.HK") is None

    def test_limit_up_and_limit_down_masks_detect_locked_cn_bars(self):
        dates = pd.bdate_range("2024-01-02", periods=4)
        df = pd.DataFrame(
            {
                # Bar 1: one-word +10% limit-up (open=high=low=close=11.0 vs prev close 10.0)
                # Bar 2: opens +10% then breaks limit (low=11.5 < open=12.1 -> NOT locked)
                # Bar 3: one-word -10% limit-down (open=high=low=close=10.8 vs prev close 12.0)
                "Open": [10.0, 11.0, 12.1, 10.8],
                "High": [10.2, 11.0, 12.1, 10.8],
                "Low": [9.8, 11.0, 11.5, 10.8],
                "Close": [10.0, 11.0, 12.0, 10.8],
                "Volume": [1000.0, 500.0, 2000.0, 400.0],
            },
            index=dates,
        )
        panel = MarketPanel.from_symbol_frames({"600000": df}, market="cn")

        up = panel.limit_up_mask()
        down = panel.limit_down_mask()
        assert list(up["600000"]) == [False, True, False, False]
        assert list(down["600000"]) == [False, False, False, True]

    def test_us_panel_has_no_price_limits(self):
        dates = pd.bdate_range("2024-01-02", periods=3)
        df = pd.DataFrame(
            {
                "Open": [10.0, 15.0, 8.0],
                "High": [10.0, 15.0, 8.0],
                "Low": [10.0, 15.0, 8.0],
                "Close": [10.0, 15.0, 8.0],
                "Volume": [1000.0, 1000.0, 1000.0],
            },
            index=dates,
        )
        panel = MarketPanel.from_symbol_frames({"AAPL": df}, market="us")
        assert not panel.limit_up_mask().any().any()
        assert not panel.limit_down_mask().any().any()

    def test_dollar_volume_prefers_amount_over_close_times_volume(self):
        dates = pd.bdate_range("2024-01-02", periods=6)
        panel = MarketPanel.from_symbol_frames(
            {
                "600519": _make_ohlcv(
                    dates, base=100.0, drift=0.0, volume=1000.0, with_amount=True
                ),
                "000001": _make_ohlcv(
                    dates, base=10.0, drift=0.0, volume=5000.0, with_amount=False
                ),
            },
            market="cn",
        )
        dv = panel.dollar_volume()
        # 600519 uses exact amount (100 * 1000 * 100 = 1e7), not close*volume (1e5)
        assert dv.iloc[0]["600519"] == pytest.approx(1e7)
        # 000001 falls back to close*volume (10 * 5000 = 5e4)
        assert dv.iloc[0]["000001"] == pytest.approx(5e4)

        adv = panel.adv(window=5, min_periods=5)
        assert pd.isna(adv.iloc[3]["600519"])
        assert adv.iloc[4]["600519"] == pytest.approx(1e7)


class TestRebalanceScheduleAndPointInTimeSlice:
    def test_rebalance_dates_monthly_weekly_biweekly_and_int(self):
        dates = pd.bdate_range("2024-01-02", "2024-03-29")
        panel = MarketPanel.from_symbol_frames({"AAPL": _make_ohlcv(dates)})

        monthly = panel.rebalance_dates("monthly")
        assert list(monthly) == [
            pd.Timestamp("2024-01-31"),
            pd.Timestamp("2024-02-29"),
            pd.Timestamp("2024-03-29"),
        ]

        weekly = panel.rebalance_dates("weekly")
        assert all(d.weekday() == 4 or d == dates[-1] for d in weekly)
        biweekly = panel.rebalance_dates("biweekly")
        assert list(biweekly) == list(weekly[::2])

        every_10 = panel.rebalance_dates(10, start_offset=5)
        assert every_10[0] == dates[5]
        assert every_10[1] == dates[15]

    def test_slice_until_prevents_future_data_access_and_preserves_hash_determinism(self):
        dates = pd.bdate_range("2024-01-02", periods=10)
        bench = pd.Series(np.linspace(100.0, 110.0, 10), index=dates)
        panel = MarketPanel.from_symbol_frames(
            {"AAPL": _make_ohlcv(dates, base=100.0), "MSFT": _make_ohlcv(dates, base=200.0)},
            benchmark=bench,
            sectors={"AAPL": "Tech", "MSFT": "Tech"},
        )

        cutoff = dates[4]
        sliced = panel.slice_until(cutoff)
        assert sliced.n_bars == 5
        assert sliced.dates[-1] == cutoff
        assert sliced.benchmark_close is not None
        assert len(sliced.benchmark_close) == 5
        assert sliced.sectors == {"AAPL": "Tech", "MSFT": "Tech"}

        # Hash is deterministic and changes if future data is included
        assert sliced.content_hash() == panel.slice_until(cutoff).content_hash()
        assert sliced.content_hash() != panel.content_hash()
