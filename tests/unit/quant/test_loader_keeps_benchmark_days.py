"""A fundamentals load keeps the benchmark's own sessions for the walk-forward."""

from __future__ import annotations

from datetime import date

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.walkforward_benchmark import benchmark_test_returns
from app.quant.data.fundamentals import (
    FundamentalBundle,
    FundamentalRecord,
    SymbolValuationHistory,
)
from app.quant.data.loader import load_market_panel
from app.quant.service import run_walkforward_on_panel
from app.quant.strategies.base import StrategySignal

SYMBOLS = ("600000", "600001")


def _cn_sessions() -> list[pd.Timestamp]:
    calendar = xcals.get_calendar("XSHG", start="2024-01-01", end="2024-12-31")
    days = [d.date() for d in calendar.schedule.loc["2024-07-01":"2024-12-31"].index]
    return [pd.Timestamp(day) for day in days]


def _bars(dates: list[pd.Timestamp], closes: list[float]) -> dict:
    values = np.asarray(closes, dtype=float)
    return {
        "symbol": "x",
        "dates": [day.strftime("%Y-%m-%d") for day in dates],
        "open": values.tolist(),
        "high": (values * 1.01).tolist(),
        "low": (values * 0.99).tolist(),
        "close": values.tolist(),
        "volume": [1e6] * len(dates),
    }


def _benchmark_closes(dates: list[pd.Timestamp]) -> list[float]:
    closes = []
    for day in dates:
        if day.date() >= date(2024, 10, 8):
            closes.append(121.0)
        elif day.date() >= date(2024, 9, 30):
            closes.append(110.0)
        else:
            closes.append(100.0)
    return closes


@pytest.fixture
def loaded_panel():
    """A CN panel loaded with fundamentals, one stock absent on 30 September."""
    sessions = _cn_sessions()
    stock_dates = [day for day in sessions if day.date() != date(2024, 9, 30)]
    path = np.linspace(10.0, 12.0, len(stock_dates))

    async def _history(symbol: str, period: str = "1y") -> dict:
        return {**_bars(stock_dates, path.tolist()), "symbol": symbol}

    async def _benchmark(ticker: str) -> dict:
        return {**_bars(sessions, _benchmark_closes(sessions)), "symbol": ticker}

    async def _fundamentals(symbols, **_kwargs) -> FundamentalBundle:
        index = pd.DatetimeIndex(stock_dates)
        records = {
            symbol: [
                FundamentalRecord(
                    symbol=symbol,
                    period_end=pd.Timestamp("2024-06-30"),
                    notice_date=pd.Timestamp("2024-08-30"),
                    report_quarter=2,
                    revenue=50.0e9,
                    net_profit=12.0e9,
                    operating_cash_flow=14.0e9,
                    book_equity=80.0e9,
                    gross_margin=0.45,
                    debt_to_asset=0.35,
                    revenue_yoy=0.12,
                    net_profit_yoy=0.15,
                )
            ]
            for symbol in symbols
        }
        valuations = {
            symbol: SymbolValuationHistory(
                symbol=symbol,
                market_cap=pd.Series(np.full(len(index), 200.0e9), index=index),
                total_shares=pd.Series(np.full(len(index), 2.0e9), index=index),
                source="synthetic",
            )
            for symbol in symbols
        }
        return FundamentalBundle(
            records_by_symbol=records,
            valuations_by_symbol=valuations,
            failed_symbols=[],
            restated_records_count=0,
        )

    async def _load():
        return await load_market_panel(
            symbols=list(SYMBOLS),
            market="cn",
            benchmark="000001.SS",
            include_fundamentals=True,
            pit_lag_days=1,
            fetch_history_fn=_history,
            fetch_benchmark_fn=_benchmark,
            fetch_fundamentals_fn=_fundamentals,
            use_market_store=False,
        )

    return _load()


@pytest.mark.asyncio
async def test_the_benchmark_keeps_the_session_the_stock_panel_lacks(loaded_panel):
    panel, meta = await loaded_panel
    # The rebuild that attaches fundamentals ran, and would drop the benchmark's
    # own sessions before the fix.
    assert meta["fundamentals"]["loaded_symbols"] == list(SYMBOLS)
    assert panel.market_caps is not None
    assert pd.Timestamp("2024-09-30") not in panel.dates
    assert panel.benchmark_unaligned_close is not None
    assert pd.Timestamp("2024-09-30") in panel.benchmark_unaligned_close.index
    # The aligned copy is what the stock panel holds: 27 September then 8 October.
    assert pd.Timestamp("2024-09-30") not in panel.benchmark_close.index


@pytest.mark.asyncio
async def test_the_first_session_after_the_break_is_read_against_its_own_previous_close(loaded_panel):
    panel, _meta = await loaded_panel
    returns, coverage = benchmark_test_returns(
        panel.benchmark_unaligned_close,
        "cn",
        panel.dates,
        pd.to_datetime(["2024-10-08"]),
        [],
        unaligned=panel.benchmark_unaligned_close is not None,
    )
    # 110 on 30 September to 121 on 8 October: ten percent, not the twenty-one
    # percent a panel without 30 September would read.
    assert returns.iloc[0] == pytest.approx(0.10)
    assert coverage["calendar_basis"] == "exchange_calendar"
    assert coverage["calendar_exchange"] == "XSHG"
    assert coverage["missing"] == []


@pytest.mark.asyncio
async def test_a_walk_forward_on_the_loaded_panel_reads_the_exchange_calendar(loaded_panel, monkeypatch):
    class StableStrategy:
        name = "stable"
        family = "test"
        min_history = 1

        def generate_weights(self, panel, *, current_weights=None):
            return StrategySignal(
                strategy_name=self.name,
                as_of=panel.dates[-1],
                target_weights=pd.Series(0.4, index=panel.symbols),
            )

    monkeypatch.setattr("app.quant.service._candidate_factory", lambda _name: StableStrategy)
    panel, _meta = await loaded_panel
    response = run_walkforward_on_panel(
        panel, candidates=("stable",), train_bars=60, test_bars=30, purge_bars=5
    )
    assert response["oos_benchmark_status"] == "available"
    coverage = response["oos_benchmark_coverage"]
    # With the benchmark's sessions lost, the reading falls back to the panel's
    # own dates and states an unverified calendar.
    assert coverage["calendar_basis"] == "exchange_calendar"
    assert coverage["calendar_exchange"] == "XSHG"
    assert coverage["calendar_complete"] is True
    assert coverage["missing"] == []
