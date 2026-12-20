"""Isolated, opt-in NYSE quote snapshot; this module does not enable replay.

An exchange calendar is supplied independently by the caller. Provider flags
and matching dated rows do not certify historical adjustment or total return.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd


async def fetch_nyse_snapshot(
    symbol: str,
    start: date,
    end: date,
    schedule: dict[str, Any],
    *,
    ticker_factory: Callable[[str], Any] | None = None,
    provider_version: str | None = None,
    requested_at: datetime | None = None,
    attempts: int = 2,
) -> dict[str, Any]:
    """Fetch a closed inclusive date interval, without attesting adjustment quality.

    ``schedule`` is an independently produced XNYS calendar. Only explicit
    NYQ, USD, equity and exchange-timezone metadata is accepted. Missing bars,
    actions or timestamps reject the whole snapshot. Nothing is persisted.
    """
    now = requested_at or datetime.now(UTC)
    result: dict[str, Any] = {
        "status": "unavailable", "provider": "yfinance", "provider_version": provider_version,
        "requested_at": now.isoformat() if isinstance(now, datetime) else None,
        "exchange": "unknown", "timezone": "unknown", "adjustment": "unknown",
        "calendar_complete": False, "rows": [], "reason": "invalid_request",
    }
    if (not isinstance(symbol, str) or not symbol or symbol != symbol.strip().upper()
            or type(start) is not date or type(end) is not date or start > end
            or not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None
            or isinstance(attempts, bool) or not isinstance(attempts, int) or not 1 <= attempts <= 2):
        return result
    if (not isinstance(schedule, dict) or schedule.get("exchange") != "XNYS"
            or schedule.get("timezone") != "America/New_York"
            or schedule.get("calendar_provider") != "exchange_calendars"
            or not schedule.get("calendar_version") or schedule.get("calendar_complete") is not True
            or schedule.get("calendar_end_date") != end.isoformat()):
        result["reason"] = "unverified_calendar"
        return result
    try:
        calendar_start = datetime.fromisoformat(schedule["calendar_start_at"])
        expected_start = datetime.combine(start, time.min, ZoneInfo("America/New_York"))
        if calendar_start.tzinfo is None or calendar_start.utcoffset() is None or calendar_start != expected_start:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        result["reason"] = "unverified_calendar"
        return result
    sessions = schedule.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        result["reason"] = "unverified_calendar"
        return result
    expected = []
    for session in sessions:
        try:
            day = date.fromisoformat(session["date"])
            close = datetime.fromisoformat(session["close_at"])
            if (close.tzinfo is None or close.utcoffset() is None or close > now
                    or not start <= day <= end):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            result["reason"] = "unverified_calendar"
            return result
        expected.append(day.isoformat())
    if expected != sorted(set(expected)):
        result["reason"] = "unverified_calendar"
        return result
    if ticker_factory is None:
        import yfinance as yf

        ticker_factory = yf.Ticker
        result["provider_version"] = yf.__version__
    if not isinstance(result["provider_version"], str) or not result["provider_version"]:
        result["reason"] = "missing_provider_version"
        return result

    def obtain():
        ticker = ticker_factory(symbol)
        frame = ticker.history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                               auto_adjust=False, actions=True, keepna=True, raise_errors=True)
        return frame, ticker.history_metadata

    for attempt in range(attempts):
        try:
            frame, metadata = await asyncio.to_thread(obtain)
            break
        except Exception:
            if attempt == attempts - 1:
                result["reason"] = "provider_error"
                return result
    if (not isinstance(metadata, Mapping) or metadata.get("symbol") != symbol
            or metadata.get("exchangeName") != "NYQ" or metadata.get("fullExchangeName") != "NYSE"
            or metadata.get("exchangeTimezoneName") != "America/New_York"
            or metadata.get("currency") != "USD" or metadata.get("instrumentType") != "EQUITY"):
        result["reason"] = "unverified_instrument"
        return result
    required = ("Close", "Adj Close", "Dividends", "Stock Splits")
    if (not isinstance(frame, pd.DataFrame) or not isinstance(frame.index, pd.DatetimeIndex)
            or str(frame.index.tz) != "America/New_York" or any(name not in frame for name in required)):
        result["reason"] = "incomplete_rows"
        return result
    dates = [d.date().isoformat() for d in frame.index]
    if dates != expected:
        result["reason"] = "incomplete_or_unexpected_sessions"
        return result
    rows: list[dict[str, Any]] = []
    for day, (_, row) in zip(dates, frame.iterrows(), strict=True):
        values = []
        for col in required:
            v = row[col]
            if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
                result["reason"] = "incomplete_rows"
                return result
            values.append(float(v))
        if values[0] <= 0 or values[1] <= 0 or values[2] < 0 or values[3] < 0:
            result["reason"] = "invalid_values"
            return result
        rows.append(dict(zip(("date", "close", "adj_close", "dividend", "split"), (day, *values), strict=True)))
    fingerprint = {"symbol": symbol, "start": start.isoformat(), "end": end.isoformat(),
                   "metadata": {key: metadata[key] for key in ("symbol", "exchangeName", "fullExchangeName", "exchangeTimezoneName", "currency", "instrumentType")},
                   "provider_version": result["provider_version"], "rows": rows}
    # auto_adjust=False is what the request asked for, so these closes are the
    # ones traded; the contract holds that statement against the adjusted series.
    result.update(status="observed", reason=None, exchange="XNYS", timezone="America/New_York",
                  close_basis="as_traded",
                  rows=rows, source_metadata=fingerprint["metadata"],
                  snapshot_sha256=hashlib.sha256(json.dumps(fingerprint, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest(),
                  request={"symbol": symbol, "start": start.isoformat(), "end_inclusive": end.isoformat(),
                           "auto_adjust": False, "actions": True, "keepna": True})
    return result
