"""Exchange schedules are bounded and never attest to price quality."""

import json
from datetime import date, datetime

import pytest

from app.services.directional_replay_v2 import evaluate_direction_v2
from app.storage.database import AnalysisRecord
from app.tools.data.exchange_sessions import exchange_sessions


def _closes(start: date, end: date) -> dict[str, str]:
    return {item["date"]: item["close_at"] for item in exchange_sessions(start, end)["sessions"]}


def test_thanksgiving_is_closed_and_friday_closes_at_13_et():
    result = exchange_sessions(date(2026, 11, 26), date(2026, 11, 27))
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
    result = exchange_sessions(date(2026, 11, 26), date(2026, 11, 26))
    assert result["calendar_complete"] is True
    assert result["sessions"] == []


@pytest.mark.parametrize(
    ("start", "end", "exchange"),
    [
        (date(2019, 12, 31), date(2020, 1, 1), "XNYS"),
        (date(2027, 12, 31), date(2028, 1, 1), "XNYS"),
        (date(2026, 3, 9), date(2026, 3, 6), "XNYS"),
        (date(2026, 3, 6), date(2026, 3, 9), "XNAS"),
        (datetime(2026, 3, 6), date(2026, 3, 9), "XNYS"),
        (date(1999, 12, 31), date(2000, 1, 4), "XSHG"),
        (date(2026, 12, 31), date(2027, 1, 4), "XSHG"),
    ],
)
def test_unsupported_input_is_not_silently_guessed(start, end, exchange):
    with pytest.raises(ValueError):
        exchange_sessions(start, end, exchange=exchange)


def test_supported_endpoints_can_be_requested():
    first = exchange_sessions(date(2020, 1, 1), date(2020, 1, 2))
    last = exchange_sessions(date(2027, 12, 31), date(2027, 12, 31))
    assert first["sessions"][0]["date"] == "2020-01-02"
    assert last["sessions"][-1]["date"] == "2027-12-31"
    assert last["calendar_version"] == "4.13.4"


def test_2027_published_nyse_holidays_and_early_close():
    # NYSE publishes these holiday dates and the Thanksgiving early close:
    # https://www.nyse.com/trade/hours-calendars
    expected_closed = {
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26",
        "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
        "2027-11-25", "2027-12-24",
    }
    closes = _closes(date(2027, 1, 1), date(2027, 12, 31))
    assert not (expected_closed & closes.keys())
    assert closes["2027-11-26"] == "2027-11-26T18:00:00+00:00"
    assert closes["2027-12-31"] == "2027-12-31T21:00:00+00:00"


def _shanghai_closes(start: date, end: date) -> dict[str, str]:
    schedule = exchange_sessions(start, end, exchange="XSHG")
    return {item["date"]: item["close_at"] for item in schedule["sessions"]}


def test_shanghai_closes_at_15_local_and_states_its_exchange():
    result = exchange_sessions(date(2026, 2, 13), date(2026, 2, 24), exchange="XSHG")
    assert result["exchange"] == "XSHG"
    assert result["timezone"] == "Asia/Shanghai"
    assert result["calendar_start_at"] == "2026-02-12T16:00:00+00:00"
    # The 2026 spring festival closed the exchange from 16 to 23 February.
    assert [(item["date"], item["close_at"]) for item in result["sessions"]] == [
        ("2026-02-13", "2026-02-13T07:00:00+00:00"),
        ("2026-02-24", "2026-02-24T07:00:00+00:00"),
    ]


def test_shanghai_published_holidays_of_2024_and_2025_are_not_sessions():
    # The exchange's published closures for the spring festivals of 2024 and
    # 2025 and the national days of 2024 and 2025.
    closed_2024 = (
        {f"2024-02-{day:02d}" for day in range(9, 19)}
        | {f"2024-10-{day:02d}" for day in range(1, 8)}
    )
    closed_2025 = (
        {"2025-01-28", "2025-01-29", "2025-01-30", "2025-01-31"}
        | {f"2025-02-{day:02d}" for day in range(1, 5)}
        | {f"2025-10-{day:02d}" for day in range(1, 9)}
    )
    sessions_2024 = _shanghai_closes(date(2024, 1, 1), date(2024, 12, 31))
    sessions_2025 = _shanghai_closes(date(2025, 1, 1), date(2025, 12, 31))
    assert not closed_2024 & sessions_2024.keys()
    assert not closed_2025 & sessions_2025.keys()
    assert {"2024-02-19", "2024-10-08"} <= sessions_2024.keys()
    assert {"2025-02-05", "2025-10-09"} <= sessions_2025.keys()
    assert sessions_2024["2024-10-08"] == "2024-10-08T07:00:00+00:00"


def test_shanghai_holidays_are_recorded_through_2026_only():
    last = exchange_sessions(date(2026, 12, 31), date(2026, 12, 31), exchange="XSHG")
    assert last["sessions"][0]["date"] == "2026-12-31"
    assert last["calendar_version"] == "4.13.4"


@pytest.mark.asyncio
async def test_early_close_integrates_with_replay_but_never_assumes_adjustment():
    schedule = exchange_sessions(date(2026, 11, 25), date(2026, 12, 8))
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
