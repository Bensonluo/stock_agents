"""Synthetic snapshots exercise the price-return convention without providers."""

import hashlib
import json
from datetime import date

import pytest

from app.tools.data.exchange_sessions import exchange_sessions
from app.tools.data.replay_contract import build_replay_series


def frozen_snapshot(start=date(2026, 11, 25), end=date(2026, 12, 31)):
    schedule = exchange_sessions(start, end)
    rows = [
        {"date": session["date"], "close": 100.0, "adj_close": 99.0, "dividend": 0.0, "split": 0.0}
        for session in schedule["sessions"]
    ]
    metadata = {
        "symbol": "TEST",
        "exchangeName": "NYQ",
        "fullExchangeName": "NYSE",
        "exchangeTimezoneName": "America/New_York",
        "currency": "USD",
        "instrumentType": "EQUITY",
    }
    snapshot = {
        "status": "observed",
        "provider": "synthetic",
        "provider_version": "1",
        "requested_at": "2027-01-01T00:00:00+00:00",
        "exchange": "XNYS",
        "timezone": "America/New_York",
        "close_basis": "as_traded",
        "source_metadata": metadata,
        "rows": rows,
        "request": {
            "symbol": "TEST",
            "start": start.isoformat(),
            "end_inclusive": end.isoformat(),
            "auto_adjust": False,
            "actions": True,
            "keepna": True,
        },
    }
    sign(snapshot)
    return snapshot, schedule


def sign(snapshot):
    request = snapshot["request"]
    fingerprint = {
        "symbol": request["symbol"],
        "start": request["start"],
        "end": request["end_inclusive"],
        "metadata": snapshot["source_metadata"],
        "provider_version": snapshot["provider_version"],
        "rows": snapshot["rows"],
    }
    snapshot["snapshot_sha256"] = hashlib.sha256(
        json.dumps(fingerprint, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def test_split_is_adjusted_and_dividends_not_reinvested():
    snapshot, schedule = frozen_snapshot()
    rows = snapshot["rows"]
    for row in rows[3:]:
        row["close"] = 25.0
    rows[3]["split"] = 4.0
    rows[4]["dividend"] = 1.0
    sign(snapshot)
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection is None
    assert (
        result.series["prices"][rows[2]["date"]] == result.series["prices"][rows[4]["date"]] == 25
    )
    assert result.series["split_count"] == result.series["dividend_count"] == 1
    assert rows[4]["adj_close"] != result.series["prices"][rows[4]["date"]]


def test_ex_dividend_raw_price_drop_remains_a_price_return():
    """A raw close lower by the dividend is a loss, not a reinvested return."""
    snapshot, schedule = frozen_snapshot()
    snapshot["rows"][1]["dividend"] = 1.0
    for row in snapshot["rows"][1:]:
        row["close"] = 99.0
    sign(snapshot)
    series = build_replay_series(snapshot, schedule, permitted_use=True).series
    assert series["prices"][snapshot["rows"][1]["date"]] == 99


def test_a_series_already_adjusted_for_a_reported_split_is_refused():
    # Closes flat at 100 across a reported 1.25 split: the adjusted-to-raw ratio
    # does not move, so the closes were adjusted already and dividing them again
    # would count a 25 % rise nobody traded.
    snapshot, schedule = frozen_snapshot()
    snapshot["rows"][3]["split"] = 1.25
    sign(snapshot)
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection == "split_inconsistent"
    assert result.detail == {
        "date": snapshot["rows"][3]["date"], "expected_from": 0.8, "expected_to": 0.8,
        "observed": pytest.approx(1.0),
    }


def test_a_small_split_on_as_traded_closes_is_read_as_no_move():
    snapshot, schedule = frozen_snapshot()
    for row in snapshot["rows"][3:]:
        row["close"] = 80.0
    snapshot["rows"][3]["split"] = 1.25
    sign(snapshot)
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection is None
    prices = result.series["prices"]
    assert prices[snapshot["rows"][2]["date"]] == prices[snapshot["rows"][3]["date"]] == 80


def test_a_split_the_snapshot_does_not_report_is_refused():
    # The same 20 % drop with no split reported sits inside the 35 % band, but
    # the adjusted series does not drop with it: an event the snapshot lacks.
    snapshot, schedule = frozen_snapshot()
    for row in snapshot["rows"][3:]:
        row["close"] = 80.0
    sign(snapshot)
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection == "split_inconsistent"
    assert result.detail["date"] == snapshot["rows"][3]["date"]


def test_a_close_basis_nobody_stated_is_refused_as_unverified():
    snapshot, schedule = frozen_snapshot()
    del snapshot["close_basis"]
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection == "adjustment_unverified"
    assert result.detail == {"close_basis": None}


def test_thanksgiving_is_closed_and_friday_closes_early():
    snapshot, schedule = frozen_snapshot()
    assert [s["date"] for s in schedule["sessions"][:2]] == ["2026-11-25", "2026-11-27"]
    assert schedule["sessions"][1]["close_at"] == "2026-11-27T18:00:00+00:00"
    assert build_replay_series(snapshot, schedule, permitted_use=True).series is not None


def test_missing_row_and_invalid_close_are_rejected():
    snapshot, schedule = frozen_snapshot()
    snapshot["rows"].pop(1)
    assert (
        build_replay_series(snapshot, schedule, permitted_use=True).rejection == "calendar_mismatch"
    )
    snapshot, schedule = frozen_snapshot()
    snapshot["rows"][0]["close"] = float("nan")
    assert build_replay_series(snapshot, schedule, permitted_use=True).rejection == "invalid_values"


def test_permission_and_snapshot_integrity_are_required():
    snapshot, schedule = frozen_snapshot()
    assert (
        build_replay_series(snapshot, schedule, permitted_use=False).rejection
        == "source_use_not_confirmed"
    )
    before = snapshot["snapshot_sha256"]
    snapshot["rows"][0]["close"] = 101
    assert (
        build_replay_series(snapshot, schedule, permitted_use=True).rejection == "invalid_snapshot"
    )
    sign(snapshot)
    assert snapshot["snapshot_sha256"] != before


@pytest.mark.asyncio
async def test_snapshot_producer_fingerprint_matches_replay_contract():
    from app.tools.data.yahoo_us_snapshot import fetch_nyse_snapshot
    from tests.unit.tools.test_yahoo_us_snapshot import END, NOW, START, FakeTicker

    schedule = exchange_sessions(START, END)
    snapshot = await fetch_nyse_snapshot(
        "IBM",
        START,
        END,
        schedule,
        ticker_factory=lambda _: FakeTicker(),
        provider_version="mock-1",
        requested_at=NOW,
    )
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    assert result.rejection is None
    assert result.series["snapshot_sha256"] == snapshot["snapshot_sha256"]


@pytest.mark.asyncio
async def test_confirmed_adapter_fetches_snapshot_and_checks_contract(monkeypatch):
    from types import SimpleNamespace

    from app.tools.data import directional_history

    snapshot, schedule = frozen_snapshot()
    monkeypatch.setattr(
        directional_history,
        "get_settings",
        lambda: SimpleNamespace(directional_replay_source_use_confirmed=True),
    )
    monkeypatch.setattr(directional_history, "exchange_sessions", lambda *_: schedule)
    calls = []

    async def fetch(symbol, start, end, supplied_schedule, **_):
        calls.append((symbol, start, end, supplied_schedule))
        return snapshot

    monkeypatch.setattr(directional_history, "fetch_nyse_snapshot", fetch)
    result = await directional_history.fetch_directional_history(
        "TEST", start="2026-11-25", end="2026-12-31"
    )
    assert calls == [("TEST", date(2026, 11, 25), date(2026, 12, 31), schedule)]
    assert result["adjustment"] == "consistent"
    assert result["contract_version"] == "close_split_adjusted_price_return_v2"
    assert result["close_basis"] == "as_traded"
    assert result["adjustment_check"] == "adj_close_split_relation_v1"


@pytest.mark.parametrize("split", [0.0, 4.0])
def test_unexplained_discontinuity_is_rejected(split):
    snapshot, schedule = frozen_snapshot()
    snapshot["rows"][1]["split"] = split
    snapshot["rows"][1]["close"] = 50.0
    sign(snapshot)
    assert (
        build_replay_series(snapshot, schedule, permitted_use=True).rejection
        == "split_inconsistent"
    )
