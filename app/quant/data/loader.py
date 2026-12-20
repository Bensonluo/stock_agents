"""Async universe data loader and curated low-frequency preset universes.

Reuses the repository's multi-source market data fetcher
(``app.tools.data.fetcher.fetch_historical``) and benchmark history chain
(``app.tools.data.fetcher_benchmarks.fetch_benchmark_history``) to assemble
an aligned, point-in-time ``MarketPanel`` with bounded concurrency and
graceful partial-failure tolerance.

A load names a preset universe (a listed set of symbols), an index universe
(whose members are read from the provider, see ``app.quant.data.universe``)
or its own symbols. On the default history path the completed bars of an
A-share are kept in the market data store, so a later load reads them instead
of asking the source again.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.quant.data.bar_audit import audit_histories
from app.quant.data.fundamentals import (
    DEFAULT_PIT_LAG_DAYS,
    FundamentalBundle,
    align_fundamentals_to_panel,
    align_market_caps_to_panel,
)
from app.quant.data.fundamentals_fetcher import fetch_cn_fundamentals_and_valuations
from app.quant.data.history_cache import StoredHistoryFetcher, without_unpriced_tail
from app.quant.data.panel import MarketKind, MarketPanel
from app.quant.data.store import MarketDataStore, get_market_store
from app.quant.data.universe import (
    INDEX_UNIVERSES,
    UniverseMembership,
    resolve_index_membership,
)
from app.tools.data.fetcher import (
    _is_chinese_symbol,
    _is_hk_symbol,
    benchmark_ticker_for,
    fetch_benchmark_history,
    fetch_historical,
)
from app.tools.data.provider_backoff import provider_backoff_snapshot

HistoryFetcher = Callable[[str, str], Awaitable[dict[str, Any]]]
BenchmarkFetcher = Callable[[str], Awaitable[dict[str, Any] | None]]
FundamentalsFetcher = Callable[..., Awaitable[FundamentalBundle]]
UniverseResolver = Callable[..., Awaitable[UniverseMembership]]
Clock = Callable[[], datetime]


@dataclass(frozen=True)
class UniverseSpec:
    """Metadata and sector map for a curated multi-asset universe."""

    id: str
    name: str
    market: MarketKind
    description: str
    benchmark: str
    symbols: tuple[str, ...]
    sectors: dict[str, str]


PRESET_UNIVERSES: dict[str, UniverseSpec] = {
    "us_core_leaders": UniverseSpec(
        id="us_core_leaders",
        name="US Large-Cap Cross-Sector Leaders",
        market="us",
        description="12 liquid US equities balanced across technology, financials, healthcare, energy, industrials, and defensive staples/utilities.",
        benchmark="^GSPC",
        symbols=(
            "AAPL",
            "MSFT",
            "NVDA",
            "GOOGL",
            "JPM",
            "BAC",
            "UNH",
            "JNJ",
            "XOM",
            "CAT",
            "PG",
            "NEE",
        ),
        sectors={
            "AAPL": "Technology",
            "MSFT": "Technology",
            "NVDA": "Technology",
            "GOOGL": "Communication",
            "JPM": "Financials",
            "BAC": "Financials",
            "UNH": "Healthcare",
            "JNJ": "Healthcare",
            "XOM": "Energy",
            "CAT": "Industrials",
            "PG": "Consumer Staples",
            "NEE": "Utilities",
        },
    ),
    "cn_csi300_leaders": UniverseSpec(
        id="cn_csi300_leaders",
        name="China A-Share CSI 300 Sector Leaders",
        market="cn",
        description="10 liquid Mainland A-share leaders spanning consumer staples, banking, healthcare, new energy, semiconductors, and telecoms.",
        benchmark="000001.SS",
        symbols=(
            "600519",
            "000858",
            "600036",
            "601318",
            "300750",
            "002594",
            "600276",
            "600900",
            "601899",
            "600941",
        ),
        sectors={
            "600519": "Consumer Staples",
            "000858": "Consumer Staples",
            "600036": "Financials",
            "601318": "Financials",
            "300750": "Industrials",
            "002594": "Consumer Discretionary",
            "600276": "Healthcare",
            "600900": "Utilities",
            "601899": "Materials",
            "600941": "Telecom",
        },
    ),
    "us_sector_etfs": UniverseSpec(
        id="us_sector_etfs",
        name="US Sector & Defensive Asset-Class ETFs",
        market="us",
        description="10 institutional US sector and macro-hedge ETFs suited to low-frequency sector rotation, dual momentum, and risk parity.",
        benchmark="^GSPC",
        symbols=("XLK", "XLF", "XLV", "XLE", "XLI", "XLP", "XLU", "XLY", "TLT", "GLD"),
        sectors={
            "XLK": "Technology",
            "XLF": "Financials",
            "XLV": "Healthcare",
            "XLE": "Energy",
            "XLI": "Industrials",
            "XLP": "Consumer Staples",
            "XLU": "Utilities",
            "XLY": "Consumer Discretionary",
            "TLT": "Fixed Income",
            "GLD": "Commodities",
        },
    ),
}


def known_universe_ids() -> list[str]:
    """Every name a request may give as a universe, sorted: the presets and the index universes."""
    return sorted(PRESET_UNIVERSES.keys() | INDEX_UNIVERSES.keys())


def universe_market(universe_id: str) -> MarketKind | None:
    """The market a named universe trades, or ``None`` for a name that is no universe."""
    listed = PRESET_UNIVERSES.get(universe_id) or INDEX_UNIVERSES.get(universe_id)
    return listed.market if listed is not None else None


def universe_benchmark(universe_id: str) -> str | None:
    """The benchmark of a named universe, or ``None`` for a name that is no universe."""
    listed = PRESET_UNIVERSES.get(universe_id) or INDEX_UNIVERSES.get(universe_id)
    return listed.benchmark if listed is not None else None


def unknown_universe_message(universe: object) -> str:
    """The error for a name that is no universe, naming every name that is one."""
    return (
        f"Unknown universe {universe!r}. Presets: {sorted(PRESET_UNIVERSES)}. "
        f"Index universes: {sorted(INDEX_UNIVERSES)}"
    )


def infer_market(symbols: Sequence[str]) -> MarketKind:
    """Infer market microstructure rules from a collection of ticker symbols."""
    if not symbols:
        return "us"
    kinds: set[str] = set()
    for sym in symbols:
        if _is_chinese_symbol(sym):
            kinds.add("cn")
        elif _is_hk_symbol(sym):
            kinds.add("hk")
        else:
            kinds.add("us")
    if len(kinds) == 1:
        only = next(iter(kinds))
        if only in ("cn", "hk", "us"):
            return only  # type: ignore[return-value]
    return "mixed"


async def _fetch_history_with_amount(symbol: str, period: str) -> dict[str, Any]:
    """The default history fetch: with each bar's traded value.

    A-share volume arrives in 手 (100-share lots). Without the traded value
    the panel's dollar volume, and every liquidity cap that reads it, is
    about one hundredth of the truth.
    """
    return await fetch_historical(symbol, period, include_amount=True)


@dataclass(frozen=True)
class _UniverseSelection:
    """What a load was asked for, once its universe name is resolved."""

    symbols: list[str]
    market: MarketKind
    benchmark: str | None
    sectors: dict[str, str]
    membership: UniverseMembership | None


async def _select_universe(
    *,
    universe: str | None,
    symbols: Sequence[str] | None,
    sectors: Mapping[str, str] | None,
    market: MarketKind | None,
    benchmark: str | None,
    include_benchmark: bool,
    store: MarketDataStore | None,
    resolver: UniverseResolver,
    now: datetime,
) -> _UniverseSelection:
    """The symbols of a load and the market, benchmark and sectors that go with them.

    A preset lists its symbols; an index universe reads them from the provider
    (and their sectors with them). Explicit ``symbols`` are loaded as given in
    both cases, and the universe's own market and benchmark apply only when
    there are none.
    """
    name = universe or ""
    preset = PRESET_UNIVERSES.get(name)
    index_spec = INDEX_UNIVERSES.get(name)
    if universe is not None and preset is None and index_spec is None:
        raise ValueError(unknown_universe_message(universe))

    raw_symbols = list(symbols) if symbols else []
    membership: UniverseMembership | None = None
    if not raw_symbols and index_spec is not None:
        membership = await resolver(name, store=store, now=now)
        raw_symbols = list(membership.members)
    elif not raw_symbols and preset is not None:
        raw_symbols = list(preset.symbols)
    deduped = list(dict.fromkeys(s.strip().upper() for s in raw_symbols if s.strip()))
    if not deduped:
        raise ValueError("Specify either a preset 'universe' or non-empty 'symbols'")

    listed = preset if preset is not None else index_spec
    from_list = listed is not None and not symbols
    resolved_market = market
    if resolved_market is None:
        resolved_market = listed.market if from_list else infer_market(deduped)  # type: ignore[union-attr]
    resolved_benchmark = benchmark
    if resolved_benchmark is None and include_benchmark:
        resolved_benchmark = (  # type: ignore[union-attr]
            listed.benchmark if from_list else benchmark_ticker_for(deduped[0])
        )

    resolved_sectors: dict[str, str] = {}
    if preset is not None:
        resolved_sectors.update(preset.sectors)
    if membership is not None:
        resolved_sectors.update(membership.sectors)
    if sectors:
        resolved_sectors.update({k.strip().upper(): str(v) for k, v in sectors.items()})
    return _UniverseSelection(
        symbols=deduped,
        market=resolved_market,
        benchmark=resolved_benchmark,
        sectors=resolved_sectors,
        membership=membership,
    )


def _store_for(
    market_store: MarketDataStore | None, use_market_store: bool
) -> MarketDataStore | None:
    """The store a load keeps things in: the one given, else the shared one, else none."""
    if not use_market_store:
        return None
    return market_store if market_store is not None else get_market_store()


async def load_market_panel(
    *,
    universe: str | None = None,
    symbols: Sequence[str] | None = None,
    period: str = "2y",
    sectors: Mapping[str, str] | None = None,
    market: MarketKind | None = None,
    benchmark: str | None = None,
    include_benchmark: bool = True,
    include_fundamentals: bool = False,
    pit_lag_days: int = DEFAULT_PIT_LAG_DAYS,
    min_bars: int = 30,
    max_concurrency: int = 6,
    fetch_history_fn: HistoryFetcher | None = None,
    fetch_benchmark_fn: BenchmarkFetcher | None = None,
    fetch_fundamentals_fn: FundamentalsFetcher | None = None,
    market_store: MarketDataStore | None = None,
    use_market_store: bool = True,
    universe_resolver: UniverseResolver | None = None,
    clock: Clock | None = None,
) -> tuple[MarketPanel, dict[str, Any]]:
    """Concurrently fetch OHLCV histories and assemble an aligned ``MarketPanel``.

    Returns ``(panel, metadata)`` where ``metadata`` records loaded/failed symbols,
    inferred market, bar count, and benchmark ticker; for an index universe it
    also carries ``membership`` (how the members were read, and that the list is
    not point-in-time). Raises ``ValueError`` if no symbols satisfy ``min_bars``.

    ``market_store`` keeps index membership and completed A-share bars between
    loads; ``None`` means the shared store, and ``use_market_store=False`` means
    none. Only the default history fetch is cached: an injected
    ``fetch_history_fn`` is called as given on every load. ``universe_resolver``
    and ``clock`` are injection points for tests.

    ``provider_backoff`` appears in the metadata when the provider back-off
    kept this load from asking a history leg, or holds one when the load
    ends; see ``_backoff_meta``.
    """
    now_fn = clock or (lambda: datetime.now(UTC))
    store = _store_for(market_store, use_market_store)
    selection = await _select_universe(
        universe=universe,
        symbols=symbols,
        sectors=sectors,
        market=market,
        benchmark=benchmark,
        include_benchmark=include_benchmark,
        store=store,
        resolver=universe_resolver or resolve_index_membership,
        now=now_fn(),
    )

    hist_fn: HistoryFetcher = fetch_history_fn or _fetch_history_with_amount
    stored_history: StoredHistoryFetcher | None = None
    if fetch_history_fn is None and store is not None:
        stored_history = StoredHistoryFetcher(store, fetch=hist_fn, clock=now_fn)
        hist_fn = stored_history
    bm_fn = fetch_benchmark_fn or fetch_benchmark_history
    sem = asyncio.Semaphore(max(1, int(max_concurrency)))
    deduped_symbols = selection.symbols
    resolved_sectors = selection.sectors
    resolved_market = selection.market
    resolved_bm_ticker = selection.benchmark

    async def _fetch_one(sym: str) -> tuple[str, dict[str, Any] | None, str | None]:
        async with sem:
            try:
                payload = await hist_fn(sym, period)
            except Exception as exc:  # noqa: BLE001
                return sym, None, str(exc)
        if not isinstance(payload, dict):
            return sym, None, "invalid payload"
        dates = payload.get("dates") or []
        closes = payload.get("close") or []
        if len(dates) < min_bars or len(closes) < min_bars:
            # The chain states it when no source answered. That is why the
            # name is missing; a bar count of zero would read as a thin name.
            stated = payload.get("error")
            if isinstance(stated, str) and stated.strip():
                return sym, None, stated
            return sym, None, f"insufficient bars ({len(dates)} < {min_bars})"
        # A trailing bar with no close is not a bar the panel can price: it is left
        # out here, the way the store leaves it out, and the meta states it.
        history, left_out = without_unpriced_tail(payload)
        if left_out:
            unpriced_tail.append((sym, str(dates[-1]), left_out))
        if len(history["dates"]) < min_bars:
            return sym, None, f"insufficient bars ({len(history['dates'])} < {min_bars})"
        return sym, history, None

    # The histories are what the back-off gates; the benchmark and the
    # fundamentals follow their own chains.
    backoff_before = provider_backoff_snapshot()
    unpriced_tail: list[tuple[str, str, int]] = []
    results = await asyncio.gather(*(_fetch_one(sym) for sym in deduped_symbols))
    backoff_meta = _backoff_meta(backoff_before, provider_backoff_snapshot())

    histories: dict[str, dict[str, Any]] = {}
    failed: dict[str, str] = {}
    for sym, payload, err in results:
        if payload is not None:
            histories[sym] = payload
        else:
            failed[sym] = err or "unavailable"

    if not histories:
        raise ValueError(
            f"No symbols loaded with >= {min_bars} bars (failed: {sorted(failed.keys())})"
        )

    bm_history: dict[str, Any] | None = None
    if include_benchmark and resolved_bm_ticker:
        try:
            bm_history = await bm_fn(resolved_bm_ticker)
        except Exception:  # noqa: BLE001
            bm_history = None

    panel = MarketPanel.from_symbol_histories(
        histories,
        benchmark_history=bm_history,
        sectors={s: resolved_sectors[s] for s in histories if s in resolved_sectors},
        market=resolved_market,
    )

    fundamentals_meta: dict[str, Any] | None = None
    if include_fundamentals:
        panel, fundamentals_meta = await _attach_fundamentals(
            panel, pit_lag_days=pit_lag_days, fetch_fundamentals_fn=fetch_fundamentals_fn
        )

    meta: dict[str, Any] = {
        "universe": universe,
        "market": panel.market,
        "period": period,
        "bars": panel.n_bars,
        "start": panel.dates[0].strftime("%Y-%m-%d"),
        "end": panel.dates[-1].strftime("%Y-%m-%d"),
        "loaded_symbols": list(panel.symbols),
        "failed_symbols": sorted(failed.keys()),
        "failed_reasons": failed,
        "benchmark": resolved_bm_ticker if panel.benchmark_close is not None else None,
        "data_sha256": panel.content_hash(),
    }
    if fundamentals_meta is not None:
        meta["fundamentals"] = fundamentals_meta
    if selection.membership is not None:
        meta["membership"] = selection.membership.as_meta()
    if stored_history is not None:
        meta["history_store"] = stored_history.stats()
    if backoff_meta:
        meta["provider_backoff"] = backoff_meta
    if unpriced_tail:
        meta["unpriced_tail_bars"] = {
            "names": len({sym for sym, _, _ in unpriced_tail}),
            "bars": sum(left_out for _, _, left_out in unpriced_tail),
            "last": max(date for _, date, _ in unpriced_tail),
        }
    # A bar outside its board's daily limit is stated, never repaired or dropped.
    bar_audit = audit_histories(histories)
    if bar_audit is not None:
        meta["bar_audit"] = bar_audit
    return panel, meta


def _backoff_meta(
    before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """What the provider back-off did while a load fetched its histories.

    The registry counts skipped attempts per process, so a load's own share
    is the difference of two readings. A leg is reported when the load
    skipped attempts of it, or when it is still held when the load ends; its
    row is the registry's with ``skipped`` narrowed to this load. The
    registry is process-wide: two loads running at once cannot tell their
    skips apart.
    """
    rows: dict[str, dict[str, Any]] = {}
    for provider, row in after.items():
        skipped = row["skipped"] - before.get(provider, {}).get("skipped", 0)
        if skipped > 0 or row["state"] != "closed":
            rows[provider] = {**row, "skipped": skipped}
    return rows


async def _attach_fundamentals(
    panel: MarketPanel, *, pit_lag_days: int, fetch_fundamentals_fn: FundamentalsFetcher | None
) -> tuple[MarketPanel, dict[str, Any]]:
    """Align point-in-time fundamentals and market caps onto ``panel``.

    A failed fetch leaves the price panel as it is and says so in the metadata.
    """
    fund_fn = fetch_fundamentals_fn or fetch_cn_fundamentals_and_valuations
    try:
        bundle = await fund_fn(list(panel.symbols))
    except Exception:  # noqa: BLE001 - preserve price panel when fundamentals fail
        bundle = FundamentalBundle(
            records_by_symbol={},
            valuations_by_symbol={},
            failed_symbols=list(panel.symbols),
        )
    aligned_mcaps = align_market_caps_to_panel(
        panel.dates, panel.symbols, bundle.valuations_by_symbol
    )
    aligned_funds = (
        align_fundamentals_to_panel(
            panel.dates,
            panel.symbols,
            bundle.records_by_symbol,
            lag_days=pit_lag_days,
        )
        if bundle.records_by_symbol
        else {}
    )
    if aligned_mcaps is not None or aligned_funds:
        panel = MarketPanel(
            open=panel.open,
            high=panel.high,
            low=panel.low,
            close=panel.close,
            volume=panel.volume,
            amount=panel.amount,
            market_caps=aligned_mcaps,
            fundamentals=aligned_funds,
            benchmark_close=panel.benchmark_close,
            # The benchmark's own trading days survive the rebuild: the walk-forward
            # reads its out-of-sample return on them, a day the stock panel lacks
            # included.
            benchmark_unaligned_close=panel.benchmark_unaligned_close,
            sectors=panel.sectors,
            market=panel.market,
        )
    return panel, {
        "enabled": True,
        "pit_lag_days": pit_lag_days,
        "loaded_symbols": sorted(bundle.records_by_symbol.keys()),
        "failed_symbols": sorted(bundle.failed_symbols),
        "market_caps_symbols": sorted(bundle.valuations_by_symbol.keys()),
        "fields": sorted(panel.fundamentals.keys()),
        "restated_records_count": bundle.restated_records_count,
        "restatement_caveat": bundle.restatement_caveat,
    }
