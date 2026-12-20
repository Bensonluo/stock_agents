"""The isolated Yahoo NYSE snapshot never proves an adjusted series."""

from datetime import UTC, date, datetime
from types import MappingProxyType

import pandas as pd
import pytest

from app.tools.data.exchange_sessions import exchange_sessions
from app.tools.data.yahoo_us_snapshot import fetch_nyse_snapshot

START, END = date(2026, 11, 25), date(2026, 11, 27)
NOW = datetime(2026, 11, 28, tzinfo=UTC)
METADATA = {"symbol": "IBM", "exchangeName": "NYQ", "fullExchangeName": "NYSE", "exchangeTimezoneName": "America/New_York",
            "currency": "USD", "instrumentType": "EQUITY"}


def frame():
    return pd.DataFrame(
        {"Close": [100.0, 101.0], "Adj Close": [98.0, 99.0],
         "Dividends": [0.0, 0.25], "Stock Splits": [0.0, 0.0]},
        index=pd.DatetimeIndex(["2026-11-25", "2026-11-27"], tz="America/New_York"),
    )


class FakeTicker:
    def __init__(self, rows=None, metadata=None, failures=0):
        self.rows = frame() if rows is None else rows
        self.history_metadata = METADATA if metadata is None else metadata
        self.failures = failures
        self.calls = []

    def history(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise ConnectionError("provider unavailable")
        return self.rows


async def read(ticker, schedule=None, now=NOW):
    return await fetch_nyse_snapshot(
        "IBM", START, END, schedule or exchange_sessions(START, END),
        ticker_factory=lambda symbol: ticker, provider_version="mock-1", requested_at=now,
    )


@pytest.mark.asyncio
async def test_explicit_options_and_early_close_without_assuming_adjustment():
    ticker = FakeTicker(failures=1)
    result = await read(ticker)
    assert result["status"] == "observed" and result["reason"] is None
    assert ticker.calls == [{"start": "2026-11-25", "end": "2026-11-28", "auto_adjust": False,
                             "actions": True, "keepna": True, "raise_errors": True}] * 2
    assert result["rows"][-1] == {"date": "2026-11-27", "close": 101.0,
                                  "adj_close": 99.0, "dividend": 0.25, "split": 0.0}
    assert result["exchange"] == "XNYS" and result["provider_version"] == "mock-1"
    assert result["adjustment"] == "unknown" and result["calendar_complete"] is False
    assert len(result["snapshot_sha256"]) == 64
    # The Friday session closes at 18:00 UTC; a fetch before then is rejected.
    too_early = await read(FakeTicker(), now=datetime(2026, 11, 27, 17, 59, tzinfo=UTC))
    assert too_early["reason"] == "unverified_calendar"


@pytest.mark.asyncio
async def test_changed_adjusted_close_changes_snapshot_fingerprint():
    original = await read(FakeTicker())
    revised = frame()
    revised.iloc[0, revised.columns.get_loc("Adj Close")] = 97.0
    changed = await read(FakeTicker(rows=revised))
    assert original["snapshot_sha256"] != changed["snapshot_sha256"]
    assert original["rows"][0]["adj_close"] == 98.0


@pytest.mark.asyncio
async def test_read_only_mapping_metadata_is_accepted():
    result = await read(FakeTicker(metadata=MappingProxyType(METADATA)))
    assert result["status"] == "observed"


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["missing_row", "missing_price", "missing_actions", "timezone", "exchange", "symbol"])
async def test_incomplete_or_unverified_payloads_are_rejected(problem):
    data, meta = frame(), dict(METADATA)
    if problem == "missing_row":
        data = data.iloc[1:]
    if problem == "missing_price":
        data.loc[data.index[0], "Adj Close"] = float("nan")
    if problem == "missing_actions":
        data = data.drop(columns=["Dividends"])
    if problem == "timezone":
        data.index = data.index.tz_convert("UTC")
    if problem == "exchange":
        meta["exchangeName"] = "NMS"
    if problem == "symbol":
        meta["symbol"] = "OTHER"
    result = await read(FakeTicker(rows=data, metadata=meta))
    assert result["status"] == "unavailable" and result["rows"] == []
    assert result["adjustment"] == "unknown"


@pytest.mark.asyncio
async def test_provider_failure_and_bad_calendar_are_bounded():
    ticker = FakeTicker(failures=2)
    result = await read(ticker)
    assert result["reason"] == "provider_error" and len(ticker.calls) == 2
    schedule = exchange_sessions(START, END)
    schedule["calendar_complete"] = False
    ticker = FakeTicker()
    result = await read(ticker, schedule=schedule)
    assert result["reason"] == "unverified_calendar" and ticker.calls == []
