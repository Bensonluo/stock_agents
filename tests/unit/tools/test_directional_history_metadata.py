"""Offline provider metadata and deliberately conservative replay input."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.tools.data import directional_history, fetcher
from app.tools.data.fetcher import fetch_historical


@pytest.mark.asyncio
async def test_yahoo_chart_metadata_uses_reported_exchange_timezone(monkeypatch):
    fetcher._cache.clear()
    settings = get_settings()
    monkeypatch.setattr(settings, "yfinance_enabled", False)
    monkeypatch.setattr(settings, "finnhub_enabled", False)
    monkeypatch.setattr(settings, "alpha_vantage_key", None)

    async def no_sina(*args, **kwargs):
        return None

    monkeypatch.setattr(fetcher, "_sina_us_hist", no_sina)
    timestamp = datetime(2026, 1, 2, 1, tzinfo=timezone.utc).timestamp()
    data = {"chart": {"result": [{
        "meta": {"exchangeName": "NMS", "exchangeTimezoneName": "America/New_York"},
        "timestamp": [timestamp],
        "indicators": {"quote": [{"open": [1], "high": [2], "low": [1], "close": [2], "volume": [10]}]},
    }]}}
    monkeypatch.setattr(fetcher.requests, "get", lambda *args, **kwargs: SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: data,
    ))
    result = await fetch_historical("AAPL", "3y", include_metadata=True)
    assert result["dates"] == ["2026-01-01"]
    assert result["history_metadata"] == {
        "provider": "yahoo-chart", "adjustment_request": "unknown", "adjustment": "unknown",
        "exchange": "NMS", "exchange_namespace": "yahoo", "timezone": "America/New_York",
    }
    legacy = await fetch_historical("AAPL", "3y")
    assert "history_metadata" not in legacy
    assert legacy["dates"] == [datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")]
    fetcher._cache.clear()
    data["chart"]["result"][0]["meta"] = {
        "exchangeName": None, "exchangeTimezoneName": "Not/A_Real_Timezone",
    }
    unknown = await fetch_historical("AAPL", "3y", include_metadata=True)
    assert unknown["history_metadata"]["exchange"] == "unknown"
    assert unknown["history_metadata"]["timezone"] == "unknown"
    assert unknown["history_metadata"]["adjustment"] == "unknown"
    fetcher._cache.clear()


@pytest.mark.asyncio
async def test_replay_adapter_preserves_unknowns_and_never_invents_sessions(monkeypatch):
    async def fetch(symbol, period, *, include_metadata):
        assert include_metadata and symbol == "AAPL" and period == "5y"
        return {"dates": ["2026-01-01", "2026-01-02"], "close": [10, 11],
                "history_metadata": {"provider": "yahoo-chart", "exchange": "NMS",
                                     "exchange_namespace": "yahoo", "timezone": "America/New_York"}}

    monkeypatch.setattr(directional_history, "fetch_historical", fetch)
    result = await directional_history.fetch_directional_history("AAPL")
    assert result["prices"] == {"2026-01-01": 10.0, "2026-01-02": 11.0}
    assert result["provider"] == "yahoo-chart" and result["exchange"] == "NMS"
    assert result["timezone"] == "America/New_York"
    assert result["adjustment"] == "unknown" and not result["calendar_complete"]
    assert result["sessions"] == [] and result["calendar_start_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("dates,closes", [
    (["2026-01-01", "2026-01-01"], [10, 11]),
    (["2026-01-02", "2026-01-01"], [10, 11]),
    (["2026-01-01"], [None]),
    (["2026-01-01", "2026-01-02"], [10]),
])
async def test_malformed_price_series_remains_unverified(monkeypatch, dates, closes):
    async def fetch(*args, **kwargs):
        return {"dates": dates, "close": closes}
    monkeypatch.setattr(directional_history, "fetch_historical", fetch)
    result = await directional_history.fetch_directional_history("TEST")
    assert result["prices"] == {} and result["status"] == "unverified"
    assert result["adjustment"] == "unknown" and result["calendar_complete"] is False
