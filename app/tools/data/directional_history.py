"""Conservative adapter from provider history to the direction replay contract.

The normal provider chain does not prove adjustment basis or a complete exchange
calendar. This adapter preserves those unknowns instead of inventing sessions.
"""

from __future__ import annotations

from datetime import date
from math import isfinite
from typing import Any

from app.tools.data.fetcher import fetch_historical


async def fetch_directional_history(symbol: str, period: str = "5y") -> dict[str, Any]:
    """Expose validated close observations, without claiming they are tradable sessions."""
    raw = await fetch_historical(symbol, period, include_metadata=True)
    metadata = raw.get("history_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    result: dict[str, Any] = {
        "provider": metadata.get("provider", "unknown"),
        "exchange": metadata.get("exchange", "unknown"),
        "exchange_namespace": metadata.get("exchange_namespace", "unknown"),
        "timezone": metadata.get("timezone", "unknown"),
        "adjustment_request": metadata.get("adjustment_request", "unknown"),
        "adjustment": "unknown",
        "calendar_complete": False,
        "calendar_start_at": None,
        "sessions": [],
        "prices": {},
        "status": "unverified",
    }
    dates, closes = raw.get("dates"), raw.get("close")
    if not isinstance(dates, list) or not isinstance(closes, list) or len(dates) != len(closes):
        return result
    prices: dict[str, float] = {}
    for day, price in zip(dates, closes, strict=True):
        if not isinstance(day, str):
            return result
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            return result
        if parsed.isoformat() != day or day in prices:
            return result
        if isinstance(price, int | float) and not isinstance(price, bool) and isfinite(price) and price > 0:
            prices[day] = float(price)
        else:
            return result
    if dates != sorted(dates):
        return result
    result["prices"] = prices
    return result
