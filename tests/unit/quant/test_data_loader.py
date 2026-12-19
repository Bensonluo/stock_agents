"""Tests for async universe data loader and preset universes.

Three kinds of load are pinned here. A preset lists its symbols. An index
universe has its members read from the provider, together with their
sectors, by an injected resolver. And on the default history path the
completed bars of an A-share are kept in the market data store, so a second
load reads them back instead of asking the source again.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

import app.quant.data.loader as loader_mod
from app.config import get_settings
from app.quant.data import store as store_mod
from app.quant.data.loader import (
    PRESET_UNIVERSES,
    infer_market,
    known_universe_ids,
    load_market_panel,
    universe_benchmark,
    universe_market,
    unknown_universe_message,
)
from app.quant.data.store import MarketDataStore
from app.quant.data.universe import INDEX_UNIVERSES, MEMBERSHIP_CAVEAT, UniverseMembership
from app.tools.data.provider_backoff import note_provider_failure

# A Saturday small hours: Friday's close has settled and Saturday prints no bar.
_FIXED_NOW = datetime(2026, 12, 5, 2, 0, tzinfo=UTC)


async def _async_fake_history(symbol: str, period: str = "2y") -> dict:
    """The fake history behind the loader's usual injection point."""
    return _fake_history(symbol, seed_offset=sum(ord(c) for c in symbol))


def _bars(symbol: str, dates: pd.DatetimeIndex, seed: int, *, with_amount: bool = False) -> dict:
    rng = np.random.default_rng(seed)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=len(dates))))
    history = {
        "symbol": symbol,
        "period": "1y",
        "dates": [d.strftime("%Y-%m-%d") for d in dates],
        "open": (close * 0.999).tolist(),
        "high": (close * 1.01).tolist(),
        "low": (close * 0.99).tolist(),
        "close": close.tolist(),
        "volume": np.full(len(dates), 1_500_000.0).tolist(),
    }
    if with_amount:
        history["amount"] = (close * 1_500_000.0).tolist()
    return history


def _fake_history(symbol: str, n_bars: int = 120, seed_offset: int = 0) -> dict:
    return _bars(symbol, pd.bdate_range("2024-01-02", periods=n_bars), 42 + seed_offset)


def _fresh_history(symbol: str, n_bars: int = 120) -> dict:
    """Bars that end at the latest settled close, so the store finds them fresh."""
    seed = sum(ord(char) for char in symbol)
    return _bars(symbol, pd.bdate_range(end="2026-12-04", periods=n_bars), seed, with_amount=True)


def _membership(
    members: tuple[str, ...] = ("600036", "000001", "600519"),
    sectors: dict[str, str] | None = None,
) -> UniverseMembership:
    return UniverseMembership(
        universe_id="cn_csi300_index",
        index_code="000300",
        members=members,
        sectors=sectors if sectors is not None else {"600036": "Banks", "000001": "Banks"},
        as_of="2026-12-04",
        fetched_at=_FIXED_NOW,
        resolved_at=_FIXED_NOW,
        sector_source="shenwan_level1",
    )


class _Resolver:
    """Stands in for the index membership resolver and records how it was asked."""

    def __init__(self, membership: UniverseMembership | Exception) -> None:
        self.membership = membership
        self.calls: list[dict] = []

    async def __call__(self, universe_id: str, **kwargs) -> UniverseMembership:
        self.calls.append({"universe": universe_id, **kwargs})
        if isinstance(self.membership, Exception):
            raise self.membership
        return self.membership


async def _no_benchmark(ticker: str) -> None:
    return None


class TestUniverseLoader:
    def test_preset_universes_and_market_inference(self):
        assert {"us_core_leaders", "cn_csi300_leaders", "us_sector_etfs"} <= set(
            PRESET_UNIVERSES.keys()
        )
        assert infer_market(["AAPL", "MSFT"]) == "us"
        assert infer_market(["600519", "600036", "300750"]) == "cn"
        assert infer_market(["0700.HK", "9988.HK"]) == "hk"
        assert infer_market(["AAPL", "600519"]) == "mixed"

    @pytest.mark.asyncio
    async def test_load_market_panel_tolerates_partial_failures_and_aligns_benchmark(self):
        async def _mock_fetch(symbol: str, period: str = "1y") -> dict:
            if symbol == "BROKEN":
                raise RuntimeError("upstream timeout")
            if symbol == "THIN":
                return _fake_history(symbol, n_bars=5, seed_offset=99)
            return _fake_history(symbol, n_bars=120, seed_offset=sum(ord(c) for c in symbol))

        async def _mock_bm(ticker: str) -> dict:
            hist = _fake_history(ticker, n_bars=120, seed_offset=7)
            return {"symbol": ticker, "dates": hist["dates"], "close": hist["close"]}

        panel, meta = await load_market_panel(
            symbols=["AAPL", "MSFT", "BROKEN", "THIN"],
            period="1y",
            sectors={"AAPL": "Tech", "MSFT": "Tech"},
            min_bars=30,
            fetch_history_fn=_mock_fetch,
            fetch_benchmark_fn=_mock_bm,
        )

        assert panel.symbols == ("AAPL", "MSFT")
        assert panel.market == "us"
        assert panel.benchmark_close is not None
        assert panel.n_bars == 120
        assert meta["loaded_symbols"] == ["AAPL", "MSFT"]
        assert set(meta["failed_symbols"]) == {"BROKEN", "THIN"}

    @pytest.mark.asyncio
    async def test_load_preset_universe_resolves_symbols_sectors_and_raises_if_all_fail(self):
        async def _always_empty(symbol: str, period: str = "1y") -> dict:
            return {
                "symbol": symbol,
                "dates": [],
                "open": [],
                "high": [],
                "low": [],
                "close": [],
                "volume": [],
            }

        with pytest.raises(ValueError, match="No symbols loaded"):
            await load_market_panel(
                universe="cn_csi300_leaders",
                fetch_history_fn=_always_empty,
                include_benchmark=False,
            )


@pytest.mark.asyncio
async def test_the_loader_asks_for_the_traded_value_of_each_bar(monkeypatch) -> None:
    """A-share volume arrives in 手 (100-share lots): without the traded value
    the panel's dollar volume is about one hundredth of the truth, and every
    liquidity cap that reads it is a hundred times too small."""
    calls: list[dict] = []

    async def _spy(symbol: str, period: str = "2y", **kwargs) -> dict:
        calls.append({"symbol": symbol, "period": period, **kwargs})
        return _fake_history(symbol)

    async def _no_benchmark(ticker: str) -> None:
        return None

    monkeypatch.setattr(loader_mod, "fetch_historical", _spy)

    panel, _meta = await load_market_panel(
        symbols=["600519", "600036"], fetch_benchmark_fn=_no_benchmark
    )

    assert sorted(panel.symbols) == ["600036", "600519"]
    assert calls == [
        {"symbol": "600519", "period": "2y", "include_amount": True},
        {"symbol": "600036", "period": "2y", "include_amount": True},
    ]


class TestIndexUniverses:
    @pytest.mark.asyncio
    async def test_an_index_universe_loads_its_members_with_their_sectors(self, tmp_path) -> None:
        resolver = _Resolver(_membership())
        store = MarketDataStore(tmp_path / "market.db")

        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol, seed_offset=sum(ord(char) for char in symbol))

        benchmark_asked: list[str] = []

        async def _benchmark(ticker: str) -> None:
            benchmark_asked.append(ticker)
            return None

        panel, meta = await load_market_panel(
            universe="cn_csi300_index",
            fetch_history_fn=_history,
            fetch_benchmark_fn=_benchmark,
            universe_resolver=resolver,
            market_store=store,
            clock=lambda: _FIXED_NOW,
        )

        assert list(panel.symbols) == ["000001", "600036", "600519"]  # the panel sorts them
        assert dict(panel.sectors) == {"600036": "Banks", "000001": "Banks"}
        assert panel.market == "cn"
        assert benchmark_asked == ["000001.SS"]  # the index's own default
        assert meta["universe"] == "cn_csi300_index"
        assert meta["membership"]["universe"] == "cn_csi300_index"
        assert meta["membership"]["members"] == 3
        assert meta["membership"]["point_in_time"] is False
        assert meta["membership"]["caveat"] == MEMBERSHIP_CAVEAT
        # The resolver gets the load's store, to keep the lists in, and its clock.
        assert resolver.calls == [
            {"universe": "cn_csi300_index", "store": store, "now": _FIXED_NOW}
        ]

    @pytest.mark.asyncio
    async def test_the_sectors_of_the_request_override_the_index_map(self) -> None:
        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_index",
            sectors={"600036": "Financials", " 600519": "Food & Beverage"},
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            universe_resolver=_Resolver(_membership()),
            use_market_store=False,
        )

        # A key of the request is used once trimmed and upper-cased.
        assert dict(panel.sectors) == {
            "600036": "Financials",
            "000001": "Banks",
            "600519": "Food & Beverage",
        }

    @pytest.mark.asyncio
    async def test_explicit_symbols_are_loaded_as_given_without_resolving_the_index(self) -> None:
        """As with a preset: symbols narrow the load, and nothing is read from the provider."""
        resolver = _Resolver(_membership())
        asked: list[str] = []

        async def _history(symbol: str, period: str = "2y") -> dict:
            asked.append(symbol)
            return _fake_history(symbol)

        panel, meta = await load_market_panel(
            universe="cn_csi300_index",
            symbols=["600519"],
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            universe_resolver=resolver,
            use_market_store=False,
        )

        assert asked == ["600519"]
        assert list(panel.symbols) == ["600519"]
        assert dict(panel.sectors) == {}
        assert resolver.calls == []
        assert "membership" not in meta

    @pytest.mark.asyncio
    async def test_an_unknown_universe_lists_presets_and_index_universes(self) -> None:
        with pytest.raises(ValueError, match="Unknown universe") as raised:
            await load_market_panel(universe="cn_csi300", use_market_store=False)

        assert "cn_csi300_leaders" in str(raised.value)
        assert "cn_csi1000_index" in str(raised.value)

    @pytest.mark.asyncio
    async def test_without_an_injected_resolver_the_module_one_is_used(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The default resolver is read from the module, so a test can stand in for it."""
        default = _Resolver(_membership())
        monkeypatch.setattr(loader_mod, "resolve_index_membership", default)

        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_index",
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )

        assert [call["universe"] for call in default.calls] == ["cn_csi300_index"]
        assert list(panel.symbols) == ["000001", "600036", "600519"]

    @pytest.mark.asyncio
    async def test_an_index_universe_keeps_its_declared_market_and_benchmark(self) -> None:
        """Members come from the provider; the market rules and the benchmark are the index's."""
        benchmark_asked: list[str] = []

        async def _benchmark(ticker: str) -> None:
            benchmark_asked.append(ticker)
            return None

        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_index",
            fetch_history_fn=_history,
            fetch_benchmark_fn=_benchmark,
            universe_resolver=_Resolver(_membership(members=("AAPL", "600036"))),
            use_market_store=False,
        )

        assert panel.market == "cn"
        assert benchmark_asked == ["000001.SS"]

    @pytest.mark.asyncio
    async def test_an_explicit_market_and_benchmark_win_over_the_list(self) -> None:
        benchmark_asked: list[str] = []

        async def _benchmark(ticker: str) -> None:
            benchmark_asked.append(ticker)
            return None

        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_leaders",
            market="hk",
            benchmark="^HSI",
            fetch_history_fn=_history,
            fetch_benchmark_fn=_benchmark,
            use_market_store=False,
        )

        assert panel.market == "hk"
        assert benchmark_asked == ["^HSI"]

    @pytest.mark.asyncio
    async def test_unresolvable_members_stop_the_load_before_any_history_is_fetched(self) -> None:
        asked: list[str] = []

        async def _history(symbol: str, period: str = "2y") -> dict:
            asked.append(symbol)
            return _fake_history(symbol)

        with pytest.raises(ValueError, match="could not be loaded"):
            await load_market_panel(
                universe="cn_csi300_index",
                fetch_history_fn=_history,
                fetch_benchmark_fn=_no_benchmark,
                universe_resolver=_Resolver(ValueError("the member list could not be loaded")),
                use_market_store=False,
            )

        assert asked == []


class TestListedUniverseRules:
    """What a universe name contributes when symbols of the request come with it."""

    @pytest.mark.asyncio
    async def test_explicit_symbols_keep_their_own_market_under_a_preset(self) -> None:
        """A preset's market and benchmark belong to its list, not to symbols passed with it."""
        benchmark_asked: list[str] = []

        async def _benchmark(ticker: str) -> None:
            benchmark_asked.append(ticker)
            return None

        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_leaders",
            symbols=["AAPL"],
            fetch_history_fn=_history,
            fetch_benchmark_fn=_benchmark,
            use_market_store=False,
        )

        assert list(panel.symbols) == ["AAPL"]
        assert panel.market == "us"
        assert benchmark_asked == ["^GSPC"]

    @pytest.mark.asyncio
    async def test_a_preset_load_carries_its_sector_map(self) -> None:
        async def _history(symbol: str, period: str = "2y") -> dict:
            return _fake_history(symbol)

        panel, _meta = await load_market_panel(
            universe="cn_csi300_leaders",
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )

        listed = PRESET_UNIVERSES["cn_csi300_leaders"].sectors
        assert dict(panel.sectors) == {symbol: listed[symbol] for symbol in panel.symbols}

        # A load narrowed to a few of its members keeps their labels.
        narrowed, _meta = await load_market_panel(
            universe="cn_csi300_leaders",
            symbols=["600519", "600036"],
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )
        assert dict(narrowed.sectors) == {"600519": "Consumer Staples", "600036": "Financials"}


class TestUniverseNames:
    """The names a request may use, read the same way by every API surface."""

    def test_every_name_is_listed_once(self):
        ids = known_universe_ids()

        assert ids == sorted(set(ids))
        assert set(PRESET_UNIVERSES) | set(INDEX_UNIVERSES) == set(ids)

    @pytest.mark.parametrize(
        "universe_id, expected",
        [
            ("cn_csi300_leaders", "cn"),
            ("us_sector_etfs", "us"),
            ("cn_csi1000_index", "cn"),
            ("cn_csi300", None),
            ("", None),
        ],
    )
    def test_the_market_of_a_named_universe(self, universe_id, expected):
        assert universe_market(universe_id) == expected

    @pytest.mark.parametrize(
        "universe_id, expected",
        [
            ("cn_csi500_leaders", None),
            ("us_core_leaders", "^GSPC"),
            ("cn_csi300_leaders", "000001.SS"),
            # An index universe is measured against the exchange composite, the
            # benchmark every one of them names.
            ("cn_csi500_index", "000001.SS"),
        ],
    )
    def test_the_benchmark_of_a_named_universe(self, universe_id, expected):
        assert universe_benchmark(universe_id) == expected

    def test_the_message_of_an_unknown_name_lists_both_kinds(self):
        message = unknown_universe_message("cn_csi300")

        assert message.startswith("Unknown universe 'cn_csi300'.")
        assert "cn_csi300_leaders" in message
        assert "cn_csi300_index" in message

    def test_the_loader_raises_that_message(self):
        with pytest.raises(ValueError) as raised:
            asyncio.run(load_market_panel(universe="cn_csi300", use_market_store=False))

        assert str(raised.value) == unknown_universe_message("cn_csi300")


class TestUnpricedTailBars:
    """A trailing bar that carries no price is not a bar of the panel."""

    @pytest.mark.parametrize("no_price", [None, float("nan"), 0.0])
    @pytest.mark.asyncio
    async def test_the_loader_leaves_out_trailing_bars_without_a_close_and_states_it(
        self, no_price
    ) -> None:
        async def _history(symbol: str, period: str = "2y") -> dict:
            history = _fake_history(symbol)
            for name in ("dates", "open", "high", "low", "close", "volume"):
                history[name] = history[name] + [history[name][-1]]
            history["dates"][-1] = "2024-06-18"
            history["close"][-1] = no_price
            history["open"][-1] = None
            return history

        panel, meta = await load_market_panel(
            symbols=["600519"],
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )

        assert panel.n_bars == 120
        # 120 business days from 2024-01-02 end on the 17th of June.
        assert panel.dates[-1].strftime("%Y-%m-%d") == "2024-06-17"
        assert meta["end"] == "2024-06-17"
        assert meta["unpriced_tail_bars"] == {"names": 1, "bars": 1, "last": "2024-06-18"}
        assert panel.tradable_mask().iloc[-1].all()

    @pytest.mark.asyncio
    async def test_the_names_and_the_bars_left_out_are_counted_apart(self) -> None:
        async def _history(symbol: str, period: str = "2y") -> dict:
            history = _fake_history(symbol)
            if symbol == "000001":
                for name in ("dates", "open", "high", "low", "close", "volume"):
                    history[name] = history[name] + [history[name][-1]] * 2
                history["dates"][-2:] = ["2024-06-18", "2024-06-19"]
                history["close"][-2:] = [None, float("nan")]
            return history

        panel, meta = await load_market_panel(
            symbols=["600519", "000001"],
            fetch_history_fn=_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )

        assert meta["unpriced_tail_bars"] == {"names": 1, "bars": 2, "last": "2024-06-19"}
        assert panel.n_bars == 120

    @pytest.mark.asyncio
    async def test_a_history_whose_last_bar_has_a_close_states_nothing(self) -> None:
        panel, meta = await load_market_panel(
            symbols=["600519"],
            fetch_history_fn=_async_fake_history,
            fetch_benchmark_fn=_no_benchmark,
            use_market_store=False,
        )

        assert panel.n_bars == 120
        assert "unpriced_tail_bars" not in meta


class TestStoredHistory:
    """The default history path keeps completed A-share bars in the market data store."""

    @pytest.fixture
    def spy(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """Replaces the repository history fetch and records every symbol asked of it."""
        asked: list[str] = []

        async def _fetch(symbol: str, period: str = "2y", **kwargs) -> dict:
            asked.append(symbol)
            return _fresh_history(symbol)

        monkeypatch.setattr(loader_mod, "fetch_historical", _fetch)
        return asked

    async def _load(self, **kwargs) -> tuple:
        return await load_market_panel(
            symbols=["600777", "600888"],
            fetch_benchmark_fn=_no_benchmark,
            clock=lambda: _FIXED_NOW,
            **kwargs,
        )

    @pytest.mark.asyncio
    async def test_a_second_load_reads_completed_bars_from_the_store(
        self, tmp_path, spy: list[str]
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")

        first, first_meta = await self._load(market_store=store)
        second, second_meta = await self._load(market_store=store)

        assert spy == ["600777", "600888"]  # asked once, then served
        assert first_meta["history_store"] == {"cached": 0, "fetched": 2, "stored": 2}
        assert second_meta["history_store"] == {"cached": 2, "fetched": 0, "stored": 0}
        assert second_meta["data_sha256"] == first_meta["data_sha256"]
        assert list(second.symbols) == list(first.symbols)
        # The load's clock, not the wall clock, stamps what is kept.
        stored = await store.get("bars/2y/600777")
        assert stored is not None and stored.fetched_at == _FIXED_NOW

    @pytest.mark.asyncio
    async def test_the_store_can_be_switched_off(self, tmp_path, spy: list[str]) -> None:
        store = MarketDataStore(tmp_path / "market.db")

        _, first_meta = await self._load(market_store=store, use_market_store=False)
        await self._load(market_store=store, use_market_store=False)

        assert spy == ["600777", "600888", "600777", "600888"]
        assert "history_store" not in first_meta

    @pytest.mark.asyncio
    async def test_an_injected_history_fetch_is_passed_through_untouched(self, tmp_path) -> None:
        """An injected fetch is the caller's: the loader neither caches nor rewrites it."""
        store = MarketDataStore(tmp_path / "market.db")
        asked: list[str] = []

        async def _history(symbol: str, period: str = "2y") -> dict:
            asked.append(symbol)
            return _fresh_history(symbol)

        kwargs = {
            "symbols": ["600777"],
            "market_store": store,
            "fetch_history_fn": _history,
            "fetch_benchmark_fn": _no_benchmark,
        }
        _, meta = await load_market_panel(**kwargs)
        await load_market_panel(**kwargs)

        assert asked == ["600777", "600777"]
        assert "history_store" not in meta

    @pytest.mark.asyncio
    async def test_without_a_store_argument_the_shared_store_is_used(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, spy: list[str]
    ) -> None:
        monkeypatch.setattr(store_mod, "_market_store", MarketDataStore(tmp_path / "shared.db"))

        _, meta = await self._load()

        assert meta["history_store"]["stored"] == 2
        assert (tmp_path / "shared.db").exists()

    @pytest.mark.asyncio
    async def test_with_the_store_setting_off_nothing_is_stored(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, spy: list[str]
    ) -> None:
        monkeypatch.setattr(store_mod, "_market_store", MarketDataStore(tmp_path / "shared.db"))
        monkeypatch.setattr(get_settings(), "quant_market_store_enabled", False)

        _, meta = await self._load()
        await self._load()

        assert spy == ["600777", "600888", "600777", "600888"]
        assert "history_store" not in meta
        assert not (tmp_path / "shared.db").exists()


def _held(state: str, skipped: int = 0) -> dict:
    """A snapshot row of a history leg, in the shape the back-off serves it."""
    return {
        "state": state,
        "paused_until": "2026-12-05T08:30:00+08:00" if state == "paused" else None,
        "cooldown_seconds": 300.0 if state != "closed" else 0.0,
        "consecutive_failures": 3,
        "escalations": 0,
        "skipped": skipped,
    }


class TestBackoffDisclosure:
    """A load says when the provider back-off kept it from asking a leg."""

    async def _load(self, history) -> dict:
        _, meta = await load_market_panel(
            symbols=["600777", "600888", "600999"],
            fetch_history_fn=history,
            fetch_benchmark_fn=_no_benchmark,
        )
        return meta

    def test_the_loads_own_skips_are_the_difference_of_two_readings(self) -> None:
        before = {"yfinance-hist": _held("closed", skipped=40)}
        after = {
            "yfinance-hist": _held("paused", skipped=94),
            "akshare-cn-hist": _held("closed", skipped=7),
        }

        rows = loader_mod._backoff_meta(before, after)

        assert rows == {
            "yfinance-hist": _held("paused", skipped=54),
            "akshare-cn-hist": _held("closed", skipped=7),  # reopened, with skips to name
        }

    def test_skips_of_an_earlier_load_are_not_this_loads(self) -> None:
        earlier = {"yfinance-hist": _held("closed", skipped=12)}

        assert loader_mod._backoff_meta(earlier, earlier) == {}

    def test_a_leg_still_held_is_reported_even_without_skips(self) -> None:
        after = {"yfinance-hist": _held("probing")}

        assert loader_mod._backoff_meta({}, after) == after

    def test_nothing_paused_and_nothing_skipped_is_an_empty_block(self) -> None:
        assert loader_mod._backoff_meta({}, {}) == {}

    @pytest.mark.asyncio
    async def test_a_load_that_never_met_the_back_off_carries_no_block(self) -> None:
        meta = await self._load(_async_fake_history)

        assert "provider_backoff" not in meta

    @pytest.mark.asyncio
    async def test_the_meta_names_the_legs_skipped_during_the_fetch(self, monkeypatch) -> None:
        """Two readings of the registry bracket the history fetches."""
        readings = iter(
            [
                {"yfinance-hist": _held("paused", skipped=10)},
                {
                    "yfinance-hist": _held("paused", skipped=13),
                    "akshare-cn-hist": _held("paused", skipped=300),
                },
            ]
        )
        monkeypatch.setattr(loader_mod, "provider_backoff_snapshot", lambda: next(readings))

        meta = await self._load(_async_fake_history)

        assert meta["provider_backoff"] == {
            "yfinance-hist": _held("paused", skipped=3),
            "akshare-cn-hist": _held("paused", skipped=300),
        }

    @pytest.mark.asyncio
    async def test_a_leg_paused_by_the_fetches_is_named_as_paused(self) -> None:
        """The fetcher reports its failures to the back-off itself; the load
        finds the leg held when it ends."""

        async def _history(symbol: str, period: str = "2y") -> dict:
            note_provider_failure("yfinance-hist", ConnectionError("dropped"))
            return _fake_history(symbol, seed_offset=sum(ord(c) for c in symbol))

        meta = await self._load(_history)

        row = meta["provider_backoff"]["yfinance-hist"]
        assert (row["state"], row["skipped"]) == ("paused", 0)
        assert datetime.fromisoformat(row["paused_until"]).utcoffset() is not None
