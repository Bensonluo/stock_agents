"""Completed A-share bars are fetched once per close, not once per load.

A two-year daily history costs one request per symbol, so a thousand-symbol
universe costs a thousand requests every time it is loaded. The bars of a
trading day are final at the close; a payload fetched after one close is the
right data for every load up to the next close. The stored-history fetcher
keeps such payloads in the market data store and reads them back.

The freshness rule has two halves, and the second is what keeps a provider
outage from outliving itself: the payload must have been fetched after the
latest settled close, and it must actually contain that close's bar.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.quant.data.history_cache import (
    CN_SETTLE,
    CN_TZ,
    StoredHistoryFetcher,
    is_cn_history_fresh,
    last_completed_cn_close,
    sanitize_cn_history,
)
from app.quant.data.panel import MarketPanel
from app.quant.data.store import MarketDataStore

# 2026-12-04 was a Friday, 2026-12-07 the following Monday.
FRIDAY = "2026-12-04"
THURSDAY = "2026-12-03"
MONDAY = "2026-12-07"


def _cn(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=CN_TZ)


def _bars(*days: str, symbol: str = "600519") -> dict[str, Any]:
    count = len(days)
    return {
        "symbol": symbol,
        "period": "2y",
        "dates": list(days),
        "open": [10.0] * count,
        "high": [11.0] * count,
        "low": [9.0] * count,
        "close": [10.5] * count,
        "volume": [2_400.0] * count,
        "amount": [2_520_000.0] * count,
    }


class TestLastCompletedClose:
    @pytest.mark.parametrize(
        ("now", "expected"),
        [
            (_cn(4, 16, 0), _cn(4, 15, 0)),
            (_cn(4, 15, 5), _cn(4, 15, 0)),
            (_cn(4, 15, 4, 59), _cn(3, 15, 0)),
            (_cn(4, 10, 0), _cn(3, 15, 0)),
            (_cn(5, 10, 0), _cn(4, 15, 0)),  # Saturday
            (_cn(6, 23, 59), _cn(4, 15, 0)),  # Sunday
            (_cn(7, 10, 0), _cn(4, 15, 0)),  # Monday morning
            (_cn(7, 15, 5), _cn(7, 15, 0)),
        ],
    )
    def test_the_latest_weekday_close_whose_settle_has_ended(self, now, expected) -> None:
        assert last_completed_cn_close(now) == expected

    def test_the_settle_wait_is_five_minutes(self) -> None:
        assert CN_SETTLE == timedelta(minutes=5)

    def test_a_clock_in_another_zone_is_read_in_shanghai_time(self) -> None:
        # 08:00 UTC is 16:00 in Shanghai on the same day.
        assert last_completed_cn_close(datetime(2026, 12, 4, 8, 0, tzinfo=UTC)) == _cn(4, 15, 0)


class TestFreshness:
    @pytest.mark.parametrize(
        ("fetched", "last_bar", "now", "fresh"),
        [
            (_cn(4, 15, 10), FRIDAY, _cn(4, 16, 0), True),
            (_cn(4, 15, 10), FRIDAY, _cn(5, 10, 0), True),  # Saturday
            (_cn(4, 15, 10), FRIDAY, _cn(7, 10, 0), True),  # Monday before the close
            (_cn(4, 15, 10), FRIDAY, _cn(7, 16, 0), False),  # Monday after the close
            (_cn(4, 10, 0), THURSDAY, _cn(4, 14, 0), True),  # intraday Friday
            (_cn(4, 10, 0), THURSDAY, _cn(4, 16, 0), False),
            (_cn(4, 10, 0), THURSDAY, _cn(4, 15, 4, 59), True),
            (_cn(4, 10, 0), THURSDAY, _cn(4, 15, 5), False),
            # The provider had not published the day's bar at fetch time.
            (_cn(4, 15, 30), THURSDAY, _cn(4, 20, 0), False),
            # A bar dated today was not final when it was read before the settle.
            (_cn(4, 15, 2), FRIDAY, _cn(4, 16, 0), False),
        ],
    )
    def test_fresh_means_fetched_after_the_settled_close_and_holding_its_bar(
        self, fetched, last_bar, now, fresh
    ) -> None:
        assert is_cn_history_fresh(fetched, last_bar, now) is fresh

    def test_a_payload_without_dates_is_never_fresh(self) -> None:
        assert is_cn_history_fresh(_cn(4, 15, 10), None, _cn(4, 16, 0)) is False


class TestSanitize:
    def test_a_good_payload_is_returned_as_a_new_equal_dict(self) -> None:
        payload = _bars(THURSDAY, FRIDAY)

        cleaned = sanitize_cn_history(payload, now=_cn(4, 16, 0))

        assert cleaned == payload
        assert cleaned is not payload

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
    def test_a_non_finite_number_becomes_none_without_touching_the_input(self, value) -> None:
        payload = _bars(THURSDAY, FRIDAY)
        payload["close"] = [value, 10.5]  # not the last bar: that one is left out instead

        cleaned = sanitize_cn_history(payload, now=_cn(4, 16, 0))

        assert cleaned is not None
        assert math.isnan(payload["close"][0]) or math.isinf(payload["close"][0])
        assert cleaned["close"] == [None, 10.5]
        assert cleaned["amount"] == payload["amount"]

    @pytest.mark.parametrize(
        "payload",
        [
            {"error": "upstream timeout", "symbol": "600519"},
            {"symbol": "600519", "dates": [], "close": []},
            {"symbol": "600519", "dates": [FRIDAY], "close": []},
            # Series of different lengths cannot be aligned into a panel.
            {"symbol": "600519", "dates": [THURSDAY, FRIDAY], "close": [10.5]},
            {"symbol": "600519"},
            [],
            None,
        ],
    )
    def test_what_is_not_a_bar_series_is_not_stored(self, payload) -> None:
        assert sanitize_cn_history(payload, now=_cn(4, 16, 0)) is None

    def test_the_forming_bar_of_the_session_is_dropped_before_storing(self) -> None:
        """At 10:00 the last bar is today's, still forming: it is not a close."""
        payload = _bars("2026-12-02", THURSDAY, FRIDAY)

        cleaned = sanitize_cn_history(payload, now=_cn(4, 10, 0))

        assert cleaned is not None
        assert cleaned["dates"] == ["2026-12-02", THURSDAY]
        for name in ("open", "high", "low", "close", "volume", "amount"):
            assert len(cleaned[name]) == 2
        # The caller's payload still has it.
        assert payload["dates"][-1] == FRIDAY

    def test_after_the_settle_todays_bar_is_a_close_and_stays(self) -> None:
        payload = _bars(THURSDAY, FRIDAY)

        cleaned = sanitize_cn_history(payload, now=_cn(4, 15, 5))

        assert cleaned is not None
        assert cleaned["dates"] == [THURSDAY, FRIDAY]

    def test_a_bar_dated_before_the_fetch_day_is_never_dropped(self) -> None:
        """Fetched on a Saturday, or on a day when the provider lags."""
        payload = _bars(THURSDAY, FRIDAY)

        assert sanitize_cn_history(payload, now=_cn(5, 10, 0)) is not None
        assert sanitize_cn_history(payload, now=_cn(4, 10, 0)) is not None

    def test_nothing_is_stored_when_the_forming_bar_was_the_only_bar(self) -> None:
        assert sanitize_cn_history(_bars(FRIDAY), now=_cn(4, 10, 0)) is None

    def test_a_none_in_the_middle_of_a_series_still_builds_a_panel(self) -> None:
        days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-01", periods=45)]
        payload = _bars(*days)
        payload["close"] = payload["close"][:20] + [float("nan")] + payload["close"][21:]

        cleaned = sanitize_cn_history(payload, now=_cn(4, 16, 0))

        assert cleaned is not None
        panel = MarketPanel.from_symbol_histories({"600519": cleaned}, market="cn")
        assert panel.close["600519"].isna().sum() == 1
        assert math.isnan(panel.close["600519"].iloc[20])

    @pytest.mark.parametrize("no_price", [None, True, float("nan"), 0.0, -1.0, float("inf")])
    def test_a_trailing_bar_without_a_close_is_not_stored(self, no_price) -> None:
        """A source can carry the settled day with a volume and no price: not a close."""
        payload = _bars("2026-12-02", THURSDAY, FRIDAY)
        payload["close"][-1] = no_price
        payload["volume"][-1] = 2_400.0

        cleaned = sanitize_cn_history(payload, now=_cn(4, 20, 0))

        assert cleaned is not None
        assert cleaned["dates"] == ["2026-12-02", THURSDAY]
        for name in ("open", "high", "low", "close", "volume", "amount"):
            assert len(cleaned[name]) == 2
        # The caller's payload still has it.
        assert payload["dates"][-1] == FRIDAY
        assert payload["volume"][-1] == 2_400.0

    def test_every_trailing_bar_without_a_close_is_left_out_until_one_has_it(self) -> None:
        payload = _bars(THURSDAY, FRIDAY, "2026-12-08")
        payload["close"][2] = None
        payload["close"][1] = float("nan")

        cleaned = sanitize_cn_history(payload, now=_cn(9, 16, 0))

        assert cleaned is not None
        assert cleaned["dates"] == [THURSDAY]

    def test_nothing_is_stored_when_no_bar_has_a_close(self) -> None:
        payload = _bars(THURSDAY, FRIDAY)
        payload["close"] = [None, None]

        assert sanitize_cn_history(payload, now=_cn(4, 20, 0)) is None


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class _Network:
    """A history source that answers a little differently on every call."""

    def __init__(self, payloads: list[dict[str, Any]] | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self._payloads = payloads
        self.answer = 0

    async def __call__(self, symbol: str, period: str) -> dict[str, Any]:
        self.calls.append((symbol, period))
        self.answer += 1
        if self._payloads is not None:
            return self._payloads.pop(0) if len(self._payloads) > 1 else self._payloads[0]
        return _bars(THURSDAY, FRIDAY) | {"close": [10.5, 10.0 + self.answer]}


class TestStoredHistoryFetcher:
    @pytest.mark.asyncio
    async def test_the_first_load_fetches_and_stores_the_next_one_reads_the_store(
        self, tmp_path: Path
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network()
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 16, 0)))

        first = await fetcher("600519", "2y")
        second = await fetcher("600519", "2y")

        assert network.calls == [("600519", "2y")]
        assert second == first
        assert second["amount"] == [2_520_000.0, 2_520_000.0]
        assert fetcher.stats() == {"cached": 1, "fetched": 1, "stored": 1}

    @pytest.mark.asyncio
    async def test_each_symbol_and_period_has_its_own_entry(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network()
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 16, 0)))

        await fetcher("600519", "2y")
        await fetcher("000001", "2y")
        await fetcher("600519", "1y")

        assert network.calls == [("600519", "2y"), ("000001", "2y"), ("600519", "1y")]
        assert sorted(
            await store.get_many(["bars/2y/600519", "bars/2y/000001", "bars/1y/600519"])
        ) == [
            "bars/1y/600519",
            "bars/2y/000001",
            "bars/2y/600519",
        ]

    @pytest.mark.asyncio
    async def test_the_next_close_makes_the_stored_bars_stale(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network()
        clock = _Clock(_cn(4, 15, 10))
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=clock)
        await fetcher("600519", "2y")

        clock.now = _cn(4, 18, 0)
        await fetcher("600519", "2y")
        clock.now = _cn(7, 16, 0)  # Monday after the close: a new bar must be fetched
        await fetcher("600519", "2y")

        assert len(network.calls) == 2
        assert fetcher.stats() == {"cached": 1, "fetched": 2, "stored": 2}

    @pytest.mark.asyncio
    async def test_a_provider_that_lags_is_asked_again(self, tmp_path: Path) -> None:
        """Fetched at 16:00 without the day's bar: the next load must not reuse it."""
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network(payloads=[_bars(THURSDAY), _bars(THURSDAY, FRIDAY)])
        clock = _Clock(_cn(4, 16, 0))
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=clock)

        lagging = await fetcher("600519", "2y")
        clock.now = _cn(4, 20, 0)
        complete = await fetcher("600519", "2y")

        assert lagging["dates"] == [THURSDAY]
        assert complete["dates"] == [THURSDAY, FRIDAY]
        assert len(network.calls) == 2

    @pytest.mark.asyncio
    async def test_a_settled_day_answered_without_its_price_is_asked_for_again(
        self, tmp_path: Path
    ) -> None:
        """Fetched at 16:00 with the day's bar but no price: the close is still missing."""
        unpriced = _bars(THURSDAY, FRIDAY)
        unpriced["close"][-1] = float("nan")
        priced = _bars(THURSDAY, FRIDAY)
        network = _Network(payloads=[unpriced, priced])
        clock = _Clock(_cn(4, 16, 0))
        fetcher = StoredHistoryFetcher(
            store=MarketDataStore(tmp_path / "market.db"), fetch=network, clock=clock
        )

        first = await fetcher("600519", "2y")
        clock.now = _cn(4, 20, 0)
        second = await fetcher("600519", "2y")

        # The caller receives what the source said, each time.
        assert math.isnan(first["close"][-1])
        assert second["close"] == [10.5, 10.5]
        assert len(network.calls) == 2
        assert fetcher.stats() == {"cached": 0, "fetched": 2, "stored": 2}

    @pytest.mark.asyncio
    async def test_a_payload_stored_before_the_rule_is_not_read_as_the_close(
        self, tmp_path: Path
    ) -> None:
        """A row written with a price-less last bar holds no close, however recent."""
        store = MarketDataStore(tmp_path / "market.db")
        stale = _bars(THURSDAY, FRIDAY)
        stale["close"][-1] = None
        await store.put("bars/2y/600519", stale, now=_cn(4, 16, 0))
        network = _Network()
        fetcher = StoredHistoryFetcher(store=store, fetch=network, clock=_Clock(_cn(4, 18, 0)))

        answered = await fetcher("600519", "2y")

        assert answered["close"] == [10.5, 11.0]
        assert network.calls == [("600519", "2y")]
        stored = await store.get("bars/2y/600519")
        assert stored is not None
        assert stored.payload["dates"] == [THURSDAY, FRIDAY]

    @pytest.mark.asyncio
    async def test_a_failure_is_returned_and_never_stored(self, tmp_path: Path) -> None:
        """No negative cache: a symbol that failed is retried on the next load."""
        store = MarketDataStore(tmp_path / "market.db")
        failure = {"error": "upstream timeout", "symbol": "600519"}
        network = _Network(payloads=[failure, _bars(THURSDAY, FRIDAY)])
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 16, 0)))

        first = await fetcher("600519", "2y")
        second = await fetcher("600519", "2y")

        assert "error" in first
        assert second["dates"] == [THURSDAY, FRIDAY]
        assert len(network.calls) == 2
        assert fetcher.stats() == {"cached": 0, "fetched": 2, "stored": 1}

    @pytest.mark.asyncio
    async def test_an_intraday_load_keeps_the_forming_bar_but_does_not_store_it(
        self, tmp_path: Path
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network()
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 10, 0)))

        returned = await fetcher("600519", "2y")

        assert returned["dates"][-1] == FRIDAY
        stored = await store.get("bars/2y/600519")
        assert stored is not None
        assert stored.payload["dates"] == ["2026-12-03"]
        assert stored.payload["close"] == [10.5]

    @pytest.mark.asyncio
    async def test_symbols_outside_the_a_share_market_pass_through(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        network = _Network()
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 16, 0)))

        for symbol in ("AAPL", "0700.HK", "^GSPC"):
            await fetcher(symbol, "2y")
            await fetcher(symbol, "2y")

        assert len(network.calls) == 6
        assert fetcher.stats() == {"cached": 0, "fetched": 0, "stored": 0}
        assert await store.get_many(["bars/2y/AAPL", "bars/2y/0700.HK", "bars/2y/^GSPC"]) == {}

    @pytest.mark.asyncio
    async def test_a_broken_store_costs_speed_only(self) -> None:
        """The store is an optimisation: unusable, the fetcher still answers."""
        blocker = Path(__file__)
        store = MarketDataStore(blocker / "nested" / "market.db")
        network = _Network()
        fetcher = StoredHistoryFetcher(store, fetch=network, clock=_Clock(_cn(4, 16, 0)))

        first = await fetcher("600519", "2y")
        second = await fetcher("600519", "2y")

        assert first["dates"] == [THURSDAY, FRIDAY]
        assert second["dates"] == [THURSDAY, FRIDAY]
        assert len(network.calls) == 2
        assert fetcher.stats() == {"cached": 0, "fetched": 2, "stored": 0}
