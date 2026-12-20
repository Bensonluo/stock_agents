"""Offline provider metadata and deliberately conservative replay input."""

from datetime import UTC, datetime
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
    timestamp = datetime(2026, 1, 2, 1, tzinfo=UTC).timestamp()
    data = {
        "chart": {
            "result": [
                {
                    "meta": {"exchangeName": "NMS", "exchangeTimezoneName": "America/New_York"},
                    "timestamp": [timestamp],
                    "indicators": {
                        "quote": [
                            {"open": [1], "high": [2], "low": [1], "close": [2], "volume": [10]}
                        ]
                    },
                }
            ]
        }
    }
    monkeypatch.setattr(
        fetcher.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: data,
        ),
    )
    result = await fetch_historical("AAPL", "3y", include_metadata=True)
    assert result["dates"] == ["2026-01-01"]
    assert result["history_metadata"] == {
        "provider": "yahoo-chart",
        "adjustment_request": "unknown",
        "adjustment": "unknown",
        "exchange": "NMS",
        "exchange_namespace": "yahoo",
        "timezone": "America/New_York",
    }
    legacy = await fetch_historical("AAPL", "3y")
    assert "history_metadata" not in legacy
    assert legacy["dates"] == [datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")]
    fetcher._cache.clear()
    data["chart"]["result"][0]["meta"] = {
        "exchangeName": None,
        "exchangeTimezoneName": "Not/A_Real_Timezone",
    }
    unknown = await fetch_historical("AAPL", "3y", include_metadata=True)
    assert unknown["history_metadata"]["exchange"] == "unknown"
    assert unknown["history_metadata"]["timezone"] == "unknown"
    assert unknown["history_metadata"]["adjustment"] == "unknown"
    fetcher._cache.clear()


WINDOW = {"start": "2026-01-05", "end": "2026-02-10"}


def _confirm_source_use(monkeypatch, confirmed: bool) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "directional_replay_source_use_confirmed", confirmed)


@pytest.mark.asyncio
async def test_unconfirmed_source_is_refused_before_any_request(monkeypatch):
    _confirm_source_use(monkeypatch, False)

    async def forbidden(*args, **kwargs):
        raise AssertionError("no quote request may be made before the source use is confirmed")

    monkeypatch.setattr(directional_history, "fetch_nyse_snapshot", forbidden)
    result = await directional_history.fetch_directional_history("AAPL", **WINDOW)
    assert result == {"status": "source_use_not_confirmed"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason,expected",
    [
        ("unverified_instrument", "instrument_unverified"),
        ("incomplete_or_unexpected_sessions", "calendar_mismatch"),
        ("invalid_values", "invalid_values"),
        ("provider_error", "invalid_snapshot"),
    ],
)
async def test_rejected_snapshot_stays_unavailable_and_never_becomes_a_series(
    monkeypatch, reason, expected
):
    _confirm_source_use(monkeypatch, True)

    async def snapshot(*args, **kwargs):
        return {"status": "failed", "reason": reason}

    monkeypatch.setattr(directional_history, "fetch_nyse_snapshot", snapshot)
    result = await directional_history.fetch_directional_history("TEST", **WINDOW)
    assert result == {"status": "unavailable", "reason": expected}
    assert "prices" not in result and result.get("adjustment") != "consistent"


@pytest.mark.asyncio
async def test_window_outside_the_exchange_calendar_is_refused(monkeypatch):
    _confirm_source_use(monkeypatch, True)

    async def forbidden(*args, **kwargs):
        raise AssertionError("a window outside the calendar must not reach the provider")

    monkeypatch.setattr(directional_history, "fetch_nyse_snapshot", forbidden)
    result = await directional_history.fetch_directional_history(
        "TEST", start="2019-01-02", end="2019-01-10"
    )
    assert result == {"status": "unavailable", "reason": "calendar_mismatch"}
