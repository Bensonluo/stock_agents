"""Tests for latest-price mark fetching used by automated paper-account valuation."""

from __future__ import annotations

import asyncio

import pytest

from app.quant.data import marks
from app.quant.data.marks import MarkPrices, SymbolMark, fetch_latest_marks, resolve_mark_prices


def _history(symbol: str, closes: list[float], dates: list[str] | None = None) -> dict:
    n = len(closes)
    if dates is None:
        dates = [f"2026-11-{day:02d}" for day in range(1, n + 1)]
    return {
        "symbol": symbol,
        "period": "1mo",
        "dates": dates,
        "open": closes,
        "high": closes,
        "low": closes,
        "close": closes,
        "volume": [1.0] * n,
    }


class TestFetchLatestMarks:
    @pytest.mark.asyncio
    async def test_returns_last_finite_positive_close_and_its_date(self):
        async def _fetch(symbol: str, period: str) -> dict:
            assert period == "1mo"
            # Trailing gaps and a zero print must be skipped when picking the mark.
            return _history(symbol, [10.0, 11.0, 0.0, float("nan")])

        result = await fetch_latest_marks(["AAPL"], fetch_history_fn=_fetch)

        assert result == {"AAPL": SymbolMark(symbol="AAPL", date="2026-11-02", close=11.0)}

    @pytest.mark.asyncio
    async def test_missing_failed_and_empty_symbols_map_to_none(self):
        async def _fetch(symbol: str, period: str) -> dict:
            if symbol == "DEAD":
                raise RuntimeError("upstream timeout")
            if symbol == "EMPTY":
                return _history(symbol, [])
            return _history(symbol, [5.0])

        result = await fetch_latest_marks(["DEAD", "EMPTY", "OK"], fetch_history_fn=_fetch)

        assert result == {"DEAD": None, "EMPTY": None, "OK": SymbolMark("OK", "2026-11-01", 5.0)}

    @pytest.mark.asyncio
    async def test_dedupes_symbols_and_bounds_concurrency(self):
        in_flight = 0
        peak = 0

        async def _fetch(symbol: str, period: str) -> dict:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            for _ in range(3):
                await asyncio.sleep(0)
            in_flight -= 1
            return _history(symbol, [5.0])

        result = await fetch_latest_marks(
            ["A", "B", "A", "C", "D", "E", "F", "G"],
            max_concurrency=3,
            fetch_history_fn=_fetch,
        )

        assert list(result.keys()) == ["A", "B", "C", "D", "E", "F", "G"]
        assert peak <= 3

    @pytest.mark.asyncio
    async def test_default_fetcher_is_the_repository_history_fetcher(self, monkeypatch):
        calls: list[tuple[str, str]] = []

        async def _fake_history(symbol: str, period: str) -> dict:
            calls.append((symbol, period))
            return _history(symbol, [7.0, 8.0])

        monkeypatch.setattr(marks, "fetch_historical", _fake_history)

        result = await fetch_latest_marks(["MSFT"])

        assert result["MSFT"] == SymbolMark("MSFT", "2026-11-02", 8.0)
        assert calls == [("MSFT", "1mo")]


class TestResolveMarkPrices:
    def test_dates_the_table_by_the_newest_mark_and_classifies_the_rest(self):
        marks = {
            "AAPL": SymbolMark("AAPL", "2026-12-02", 110.0),
            # One session behind: still priced, and reported so nothing is hidden.
            "MSFT": SymbolMark("MSFT", "2026-12-01", 95.0),
            "NVDA": None,
        }

        resolved = resolve_mark_prices(["AAPL", "MSFT", "NVDA", "TSLA"], marks)

        assert resolved.as_of == "2026-12-02"
        assert resolved.prices == {"AAPL": 110.0, "MSFT": 95.0}
        assert resolved.stale == ["MSFT"]
        assert resolved.missing == ["NVDA", "TSLA"]

    def test_no_usable_mark_leaves_the_table_undated(self):
        assert resolve_mark_prices(["AAPL"], {"AAPL": None}) == MarkPrices(None, {}, [], ["AAPL"])
