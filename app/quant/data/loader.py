"""Async universe data loader and curated low-frequency preset universes.

Reuses the repository's multi-source market data fetcher
(``app.tools.data.fetcher.fetch_historical``) and benchmark history chain
(``app.tools.data.fetcher_benchmarks.fetch_benchmark_history``) to assemble
an aligned, point-in-time ``MarketPanel`` with bounded concurrency and
graceful partial-failure tolerance.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.quant.data.fundamentals import (
    DEFAULT_PIT_LAG_DAYS,
    FundamentalBundle,
    align_fundamentals_to_panel,
    align_market_caps_to_panel,
)
from app.quant.data.fundamentals_fetcher import fetch_cn_fundamentals_and_valuations
from app.quant.data.panel import MarketKind, MarketPanel
from app.tools.data.fetcher import (
    _is_chinese_symbol,
    _is_hk_symbol,
    benchmark_ticker_for,
    fetch_benchmark_history,
    fetch_historical,
)

HistoryFetcher = Callable[[str, str], Awaitable[dict[str, Any]]]
BenchmarkFetcher = Callable[[str], Awaitable[dict[str, Any] | None]]
FundamentalsFetcher = Callable[..., Awaitable[FundamentalBundle]]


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
) -> tuple[MarketPanel, dict[str, Any]]:
    """Concurrently fetch OHLCV histories and assemble an aligned ``MarketPanel``.

    Returns ``(panel, metadata)`` where ``metadata`` records loaded/failed symbols,
    inferred market, bar count, and benchmark ticker. Raises ``ValueError`` if
    no symbols satisfy ``min_bars``.
    """
    spec: UniverseSpec | None = None
    if universe is not None:
        if universe not in PRESET_UNIVERSES:
            raise ValueError(
                f"Unknown preset universe {universe!r}. Available: {sorted(PRESET_UNIVERSES)}"
            )
        spec = PRESET_UNIVERSES[universe]

    raw_symbols = list(symbols) if symbols else (list(spec.symbols) if spec else [])
    deduped_symbols = list(dict.fromkeys(s.strip().upper() for s in raw_symbols if s.strip()))
    if not deduped_symbols:
        raise ValueError("Specify either a preset 'universe' or non-empty 'symbols'")

    resolved_sectors: dict[str, str] = {}
    if spec is not None:
        resolved_sectors.update(spec.sectors)
    if sectors:
        resolved_sectors.update({k.strip().upper(): str(v) for k, v in sectors.items()})

    resolved_market: MarketKind = (
        market
        if market is not None
        else (spec.market if (spec is not None and not symbols) else infer_market(deduped_symbols))
    )

    resolved_bm_ticker = benchmark
    if resolved_bm_ticker is None and include_benchmark:
        resolved_bm_ticker = (
            spec.benchmark
            if (spec is not None and not symbols)
            else benchmark_ticker_for(deduped_symbols[0])
        )

    hist_fn = fetch_history_fn or _fetch_history_with_amount
    bm_fn = fetch_benchmark_fn or fetch_benchmark_history
    sem = asyncio.Semaphore(max(1, int(max_concurrency)))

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
            return sym, None, f"insufficient bars ({len(dates)} < {min_bars})"
        return sym, payload, None

    results = await asyncio.gather(*(_fetch_one(sym) for sym in deduped_symbols))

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
                sectors=panel.sectors,
                market=panel.market,
            )
        fundamentals_meta = {
            "enabled": True,
            "pit_lag_days": pit_lag_days,
            "loaded_symbols": sorted(bundle.records_by_symbol.keys()),
            "failed_symbols": sorted(bundle.failed_symbols),
            "market_caps_symbols": sorted(bundle.valuations_by_symbol.keys()),
            "fields": sorted(panel.fundamentals.keys()),
            "restated_records_count": bundle.restated_records_count,
            "restatement_caveat": bundle.restatement_caveat,
        }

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
    return panel, meta
