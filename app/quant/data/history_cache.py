"""Completed A-share bars, kept in the market data store between loads.

A two-year daily history costs one request per symbol, so a thousand-symbol
universe costs a thousand requests every time it is loaded. The bars of a
trading day are final at the close: a payload fetched after one close is the
right data for every load up to the next close. ``StoredHistoryFetcher`` wraps
the history fetch, keeps such payloads in the market data store and reads them
back in place of the network.

A stored payload is fresh when both hold:

- it was fetched after the latest settled close (15:00 in Shanghai on the
  latest weekday, plus a five-minute wait for the source to publish it), and
- its last bar is that close's date. A source that had not published the
  day's bar when the load ran would otherwise be reused until the next close.

A bar dated the day of an intraday fetch is still forming, so it is dropped
before the payload is stored and stays in what the caller receives. So is a
trailing bar that carries no close: a source can answer after the close with
the day's volume and no price, and a bar without a price is not the close.
Such a payload does not hold the settled bar, so the next load asks again.
Failures
are returned and never stored, so a symbol that failed is retried on the next
load. Only A-share symbols are stored: the close of the other markets depends
on the exchange's calendar and on daylight-saving time, which this module does
not model. Exchange holidays are not modelled either. On a holiday evening the
latest weekday close printed no bar, nothing is fresh, and loads fetch again.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

from app.quant.data.store import MarketDataStore
from app.tools.data.fetcher_common import _is_chinese_symbol

CN_TZ = timezone(timedelta(hours=8))
CN_CLOSE = time(15, 0)
CN_SETTLE = timedelta(minutes=5)

HistoryFetch = Callable[[str, str], Awaitable[dict[str, Any]]]


def last_completed_cn_close(now: datetime) -> datetime:
    """The latest weekday 15:00 in Shanghai whose settle wait has ended."""
    local = now.astimezone(CN_TZ)
    latest = _latest_weekday(local.date())
    close = datetime.combine(latest, CN_CLOSE, tzinfo=CN_TZ)
    if local >= close + CN_SETTLE:
        return close
    previous = _latest_weekday(latest - timedelta(days=1))
    return datetime.combine(previous, CN_CLOSE, tzinfo=CN_TZ)


def _latest_weekday(day: date) -> date:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def is_cn_history_fresh(fetched_at: datetime, last_bar_date: str | None, now: datetime) -> bool:
    """Whether a payload fetched at ``fetched_at`` still holds every completed bar.

    ``fetched_at`` is aware, as every ``StoredDocument`` is.
    """
    close = last_completed_cn_close(now)
    if fetched_at < close + CN_SETTLE or not isinstance(last_bar_date, str):
        return False
    return last_bar_date[:10] >= close.date().isoformat()


def sanitize_cn_history(payload: Any, *, now: datetime) -> dict[str, Any] | None:
    """A storable copy of ``payload``, or ``None`` when it holds no complete bar.

    A payload holds bars when ``dates`` and ``close`` are non-empty lists of
    one length; a failed fetch carries neither. The copy carries plain JSON: a
    non-finite number becomes ``None``, the bar of a session still running is
    left out, and so are trailing bars that carry no close. The caller's
    payload is not touched.
    """
    if not isinstance(payload, dict):
        return None
    dates = payload.get("dates")
    closes = payload.get("close")
    if not _is_series(dates) or not _is_series(closes) or len(dates) != len(closes):
        return None
    cleaned = {name: _finite(value) for name, value in payload.items()}
    if _is_forming(dates[-1], now):
        cleaned = {name: _without_last(value, len(dates)) for name, value in cleaned.items()}
    cleaned, _ = without_unpriced_tail(cleaned)
    return cleaned if cleaned["dates"] else None


def without_unpriced_tail(payload: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
    """``payload`` without its trailing bars that carry no close, and how many were left out.

    Only the tail is read: a close missing in the middle of a history stays, as
    a suspended name's missing bar does. What is not a bar series comes back as
    it is, with nothing left out. The given mapping is not touched.
    """
    dates = payload.get("dates")
    closes = payload.get("close")
    if not _is_series(dates) or not _is_series(closes) or len(dates) != len(closes):
        return dict(payload), 0
    kept = len(dates)
    while kept > 0 and not _has_price(closes[kept - 1]):
        kept -= 1
    if kept == len(dates):
        return dict(payload), 0
    trimmed = {
        name: value[:kept] if isinstance(value, list) and len(value) == len(dates) else value
        for name, value in payload.items()
    }
    return trimmed, len(dates) - kept


def _has_price(value: Any) -> bool:
    """Whether ``value`` is a close: a finite number above zero."""
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _is_series(value: Any) -> bool:
    return isinstance(value, list) and len(value) > 0


def _finite(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    return [None if isinstance(item, float) and not math.isfinite(item) else item for item in value]


def _without_last(value: Any, length: int) -> Any:
    if isinstance(value, list) and len(value) == length:
        return value[:-1]
    return value


def _is_forming(last_date: Any, now: datetime) -> bool:
    """Whether ``last_date`` is today's bar in Shanghai and the close is not settled."""
    if not isinstance(last_date, str):
        return False
    local = now.astimezone(CN_TZ)
    settled = datetime.combine(local.date(), CN_CLOSE, tzinfo=CN_TZ) + CN_SETTLE
    return local < settled and last_date[:10] == local.date().isoformat()


class StoredHistoryFetcher:
    """The history fetch, with completed A-share bars read from the store first.

    Symbols outside the A-share market, and anything the caller injected, pass
    through unchanged. The counts in ``stats()`` cover A-share symbols only.
    """

    def __init__(
        self,
        store: MarketDataStore,
        *,
        fetch: HistoryFetch,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._fetch = fetch
        self._clock = clock or (lambda: datetime.now(UTC))
        self._counts = {"cached": 0, "fetched": 0, "stored": 0}

    def stats(self) -> dict[str, int]:
        """A-share loads served from the store, asked of the source, and stored."""
        return dict(self._counts)

    async def __call__(self, symbol: str, period: str) -> dict[str, Any]:
        if not _is_chinese_symbol(symbol):
            return await self._fetch(symbol, period)
        key = f"bars/{period}/{symbol}"
        fresh = await self._fresh(key, self._clock())
        if fresh is not None:
            self._counts["cached"] += 1
            return fresh

        self._counts["fetched"] += 1
        payload = await self._fetch(symbol, period)
        fetched_at = self._clock()
        cleaned = sanitize_cn_history(payload, now=fetched_at)
        if cleaned is not None and await self._store.put(key, cleaned, now=fetched_at):
            self._counts["stored"] += 1
        return payload

    async def _fresh(self, key: str, now: datetime) -> dict[str, Any] | None:
        document = await self._store.get(key)
        if document is None or not isinstance(document.payload, dict):
            return None
        dates = document.payload.get("dates")
        last_bar = dates[-1] if isinstance(dates, list) and dates else None
        if not is_cn_history_fresh(document.fetched_at, last_bar, now):
            return None
        # A row stored before a price-less bar was left out holds no close for that day.
        closes = document.payload.get("close")
        if not isinstance(closes, list) or not closes or not _has_price(closes[-1]):
            return None
        return document.payload
