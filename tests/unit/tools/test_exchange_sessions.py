"""NYSE schedules are bounded and never attest to price quality."""

import json
from datetime import date, datetime

import pytest

from app.services.directional_replay_v2 import evaluate_direction_v2
from app.storage.database import AnalysisRecord
from app.tools.data.exchange_sessions import nyse_sessions


def _closes(start: date, end: date) -> dict[str, str]:
    return {item["date"]: item["close_at"] for item in nyse_sessions(start, end)["sessions"]}


def test_thanksgiving_is_closed_and_friday_closes_at_13_et():
    result = nyse_sessions(date(2026, 11, 26), date(2026, 11, 27))
    assert result["sessions"] == [
        {"date": "2026-11-27", "close_at": "2026-11-27T18:00:00+00:00"}
    ]
    assert result["calendar_start_at"] == "2026-11-26T05:00:00+00:00"
    assert result["calendar_end_date"] == "2026-11-27"
    assert "prices" not in result
    assert "adjustment" not in result


def test_dst_changes_utc_close_without_changing_local_close():
    closes = _closes(date(2026, 3, 6), date(2026, 3, 9))
    assert closes == {
        "2026-03-06": "2026-03-06T21:00:00+00:00",
        "2026-03-09": "2026-03-09T20:00:00+00:00",
    }


def test_all_holiday_range_is_valid_empty_schedule():
    result = nyse_sessions(date(2026, 11, 26), date(2026, 11, 26))
    assert result["calendar_complete"] is True
    assert result["sessions"] == []


@pytest.mark.parametrize(
    ("start", "end", "exchange"),
    [
        (date(2019, 12, 31), date(2020, 1, 1), "XNYS"),
        (date(2026, 12, 31), date(2027, 1, 1), "XNYS"),
        (date(2026, 3, 9), date(2026, 3, 6), "XNYS"),
        (date(2026, 3, 6), date(2026, 3, 9), "XNAS"),
        (datetime(2026, 3, 6), date(2026, 3, 9), "XNYS"),
    ],
)
def test_unsupported_input_is_not_silently_guessed(start, end, exchange):
    with pytest.raises(ValueError):
        nyse_sessions(start, end, exchange=exchange)


def test_supported_endpoints_can_be_requested():
    first = nyse_sessions(date(2020, 1, 1), date(2020, 1, 2))
    last = nyse_sessions(date(2026, 12, 31), date(2026, 12, 31))
    assert first["sessions"][0]["date"] == "2020-01-02"
    assert last["sessions"][-1]["date"] == "2026-12-31"
    assert last["calendar_version"] == "4.13.4"


@pytest.mark.asyncio
async def test_early_close_integrates_with_replay_but_never_assumes_adjustment():
    schedule = nyse_sessions(date(2026, 11, 25), date(2026, 12, 8))
    prices = {session["date"]: 100 + i for i, session in enumerate(schedule["sessions"])}

    async def known(_symbol):
        return {**schedule, "prices": prices, "adjustment": "consistent"}

    def record(observed):
        return AnalysisRecord(result=json.dumps({"decision_snapshot": {
            "source": "react", "observed_at": observed,
            "decisions": {"A": {"action": "buy", "confidence": 0.8}},
        }}))

    records = [
        record("2026-11-27T17:59:00+00:00"),
        record("2026-11-27T18:01:00+00:00"),
    ]
    result = await evaluate_direction_v2(records, known, horizon_bars=3)
    assert [item["entry_date"] for item in result["observations"]] == [
        "2026-11-27", "2026-11-30"
    ]

    async def unknown(_symbol):
        return {**schedule, "prices": prices, "adjustment": "unknown"}

    excluded = await evaluate_direction_v2(records, unknown, horizon_bars=3)
    assert excluded["counts"]["excluded_missing_price_convention"] == 2
    assert excluded["observations"] == []
