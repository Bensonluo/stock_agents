"""Latest-close marks for symbols that have no bar in a loaded universe panel.

The automated paper-trading cycle values every position an account holds. A
position outside the mandate's universe (a manual trade, or a universe that was
changed) has no close in the panel, so its mark is fetched separately here.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.quant.data.loader import HistoryFetcher
from app.tools.data.fetcher import fetch_historical

DEFAULT_MARKS_PERIOD = "1mo"


@dataclass(frozen=True)
class SymbolMark:
    """Last usable close of one symbol and the trading date it comes from."""

    symbol: str
    date: str
    close: float


def _extract_mark(symbol: str, payload: Any) -> SymbolMark | None:
    """Pick the most recent finite, positive close; skip trailing gaps and bad prints."""
    if not isinstance(payload, dict):
        return None
    dates = list(payload.get("dates") or [])
    closes = list(payload.get("close") or [])
    for date, close in zip(reversed(dates), reversed(closes), strict=False):
        try:
            value = float(close)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0.0:
            return SymbolMark(symbol=symbol, date=str(date)[:10], close=value)
    return None


async def fetch_latest_marks(
    symbols: Sequence[str],
    *,
    period: str = DEFAULT_MARKS_PERIOD,
    max_concurrency: int = 6,
    fetch_history_fn: HistoryFetcher | None = None,
) -> dict[str, SymbolMark | None]:
    """Fetch the latest usable close for every symbol.

    Each requested symbol is a key of the result. A failed, empty, or invalid
    history maps to ``None`` so callers have to handle the miss explicitly.
    """
    fetch = fetch_history_fn or fetch_historical
    unique = list(dict.fromkeys(s.strip().upper() for s in symbols if s and s.strip()))
    if not unique:
        return {}

    sem = asyncio.Semaphore(max(1, int(max_concurrency)))

    async def _one(sym: str) -> SymbolMark | None:
        async with sem:
            try:
                payload = await fetch(sym, period)
            except Exception:  # noqa: BLE001 - a missed mark is reported as None
                return None
        return _extract_mark(sym, payload)

    marks = await asyncio.gather(*(_one(sym) for sym in unique))
    return dict(zip(unique, marks, strict=True))


@dataclass(frozen=True)
class MarkPrices:
    """One dated price table built from fetched marks."""

    as_of: str | None
    prices: dict[str, float]
    stale: list[str]
    missing: list[str]


def resolve_mark_prices(held: Sequence[str], marks: Mapping[str, SymbolMark | None]) -> MarkPrices:
    """Turn fetched marks into a price table dated by the newest mark.

    A mark older than that date is ``stale``: it still carries the valuation so a
    lagging quote does not hide a holding, and it is listed so the caller sees it.
    A held symbol without a usable mark is ``missing`` and gets no price.
    """
    found = {symbol: marks.get(symbol) for symbol in held}
    found = {symbol: mark for symbol, mark in found.items() if mark is not None}
    if not found:
        return MarkPrices(None, {}, [], [str(symbol) for symbol in held])
    as_of = max(mark.date for mark in found.values())
    return MarkPrices(
        as_of=as_of,
        prices={symbol: mark.close for symbol, mark in found.items()},
        stale=[symbol for symbol, mark in found.items() if mark.date < as_of],
        missing=[str(symbol) for symbol in held if symbol not in found],
    )
