"""Time-aware replay uses a complete exchange schedule and per-claim counts."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.services.directional_replay_v2 import evaluate_direction_v2
from app.storage.database import AnalysisRecord

pytestmark = pytest.mark.asyncio


def _record(observed, actions, source="react"):
    return AnalysisRecord(result=json.dumps({
        "decision_snapshot": {
            "schema_version": 1, "source": source, "observed_at": observed,
            "formula_version": None, "decisions": {
                s: {"action": a, "confidence": 0.8} for s, a in actions.items()
            },
        }
    }))


def _series(days=22):
    begin = datetime(2026, 1, 1, 21, tzinfo=UTC)
    sessions = [
        {"date": (begin + timedelta(days=i)).date().isoformat(),
         "close_at": (begin + timedelta(days=i)).isoformat()}
        for i in range(days)
    ]
    return {
        "adjustment": "consistent", "calendar_complete": True,
        "calendar_start_at": "2026-01-01T00:00:00+00:00", "sessions": sessions,
        "prices": {s["date"]: 100 + i for i, s in enumerate(sessions)},
    }


async def test_before_and_after_close_first_full_close_and_twenty_session_maturity():
    async def fetch(_):
        return _series()

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {"A": "buy"}),
        _record("2026-01-01T22:00:00+00:00", {"A": "buy"}),
    ], fetch)
    assert result["counts"]["evaluated"] == 2
    assert [x["entry_date"] for x in result["observations"]] == ["2026-01-01", "2026-01-02"]
    assert [x["exit_date"] for x in result["observations"]] == ["2026-01-21", "2026-01-22"]

    async def shorter(_):
        return _series(days=20)

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {"A": "buy"}),
    ], shorter)
    assert result["counts"]["pending_maturity"] == 1
    assert not result["observations"]


async def test_per_symbol_dedup_in_overlapping_records_and_unknown_timestamps():
    async def fetch(_):
        return _series()

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {"A": "buy", "B": "sell"}),
        _record("2026-01-01T20:30:00+00:00", {"A": "buy"}),
        _record("2026-01-01T20:45:00+00:00", {"A": "sell"}),
        _record("2026-01-01T20:45:00", {"C": "buy"}),
        AnalysisRecord(result=json.dumps({"decisions": {"D": {"action": "buy"}}})),
    ], fetch)
    assert result["counts"]["evaluated"] == 3
    assert result["counts"]["duplicates"] == 1
    assert result["counts"]["excluded_missing_observed_time"] == 1
    assert result["counts"]["records_legacy_without_timestamp"] == 1


async def test_unknown_calendar_or_adjustment_are_never_inferred():
    async def fetch(_):
        return {"dates": ["2026-01-01"], "close": [100]}

    result = await evaluate_direction_v2([_record("2026-01-01T20:00:00+00:00", {"A": "buy"})], fetch)
    assert result["counts"]["excluded_missing_price_convention"] == 1
    assert not result["observations"]


async def test_direction_vocabulary_matches_legacy_replay():
    async def fetch(_):
        return _series()

    actions = {"A": "strong_buy", "B": "strong_sell", "C": "moderate_buy",
               "D": "add", "E": "reduce", "F": "hold"}
    result = await evaluate_direction_v2([_record("2026-01-01T20:00:00+00:00", actions)], fetch)
    outcomes = {row["symbol"]: row["correct"] for row in result["observations"]}
    assert outcomes == {"A": True, "B": False, "C": True, "D": True, "E": False}
    assert result["counts"]["claims_non_directional"] == 1


async def test_early_close_uses_actual_calendar_instead_of_regular_market_hours():
    async def fetch(_):
        series = _series()
        # The first session closes at 13:00 local (18:00 UTC), not 16:00.
        series["sessions"][0]["close_at"] = "2026-01-01T18:00:00+00:00"
        return series

    result = await evaluate_direction_v2([
        _record("2026-01-01T17:59:00+00:00", {"A": "buy"}),
        _record("2026-01-01T18:01:00+00:00", {"B": "buy"}),
    ], fetch)
    assert [row["entry_date"] for row in result["observations"]] == ["2026-01-01", "2026-01-02"]


async def test_suspension_or_missing_price_is_not_forward_filled():
    async def fetch(_):
        series = _series()
        del series["prices"]["2026-01-01"]
        return series

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {"A": "buy"}),
    ], fetch)
    assert result["counts"]["excluded_missing_price"] == 1
    assert not result["observations"]
