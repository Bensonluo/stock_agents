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


async def test_rank_ic_requires_three_symbols_in_one_entry_cross_section():
    async def fetch(_):
        return _series(30)

    same_day = _record("2026-01-01T20:00:00+00:00", {"A": "buy", "B": "buy", "C": "buy"})
    together = await evaluate_direction_v2([same_day], fetch, horizon_bars=1)
    assert together["rank_ic"]["reason"] == "not_computed_by_directional_replay"
    separate = [
        _record(f"2026-01-0{day}T20:00:00+00:00", {symbol: "buy"})
        for day, symbol in enumerate(("A", "B", "C"), 1)
    ]
    apart = await evaluate_direction_v2(separate, fetch, horizon_bars=1)
    assert len(apart["observations"]) == 3
    assert apart["rank_ic"]["reason"] == "fewer_than_3_symbols"


async def test_source_rejections_are_per_symbol_ordered_and_bounded():
    async def fetch(symbol):
        return {"status": "unavailable", "reason": "instrument_unverified" if symbol == "S0"
                else "split_inconsistent"}

    record = _record("2026-01-01T20:00:00+00:00", {f"S{i}": "buy" for i in range(22)})
    result = await evaluate_direction_v2([record, record], fetch)
    assert result["source_rejections"][0] == {"symbol": "S0", "reason": "instrument_unverified"}
    assert len(result["source_rejections"]) == 20
    assert result["source_rejections_omitted"] == 2
    assert result["counts"]["excluded_source_unavailable"] == 44


async def test_contract_series_holiday_maturity_dedup_and_rank_ic():
    from datetime import date

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    snapshot, schedule = frozen_snapshot(date(2026, 11, 25), date(2026, 12, 31))
    rows = snapshot["rows"]
    for row in rows[5:]:
        row["close"] = 26.0
        row["adj_close"] = 25.74
    for row in rows[:5]:
        row["close"] = 100.0
        row["adj_close"] = 24.75
    rows[5]["split"] = 4.0
    sign(snapshot)
    series = build_replay_series(snapshot, schedule, permitted_use=True).series
    assert series is not None

    async def fetch(_):
        return series

    record = _record("2026-11-25T22:00:00+00:00", {"TEST": "buy"})
    entry = schedule["sessions"][1]
    assert entry["date"] == "2026-11-27"
    pending = await evaluate_direction_v2([record], fetch, as_of=datetime.fromisoformat(
        schedule["sessions"][20]["close_at"]))
    assert pending["counts"]["pending_maturity"] == 1
    assert not pending["observations"]
    evaluated = await evaluate_direction_v2([record, record], fetch, as_of=datetime.fromisoformat(
        schedule["sessions"][21]["close_at"]))
    assert evaluated["counts"]["evaluated"] == 1
    assert evaluated["counts"]["duplicates"] == 1
    assert evaluated["observations"][0]["entry_date"] == "2026-11-27"
    assert evaluated["observations"][0]["correct"] is True
    assert evaluated["rank_ic"] == {"value": None, "reason": "fewer_than_3_symbols"}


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


async def test_unrecognized_or_negated_actions_are_excluded_not_scored_as_opposites():
    async def fetch(_):
        return _series()

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {
            "A": "do_not_buy", "B": "not_sell", "C": "avoid_buying",
            "D": "hold", "E": " BUY ", "F": "moderate_sell",
        }),
    ], fetch)
    assert result["counts"]["claims_unknown_action"] == 3
    assert result["counts"]["claims_non_directional"] == 1
    assert result["counts"]["claims_examined"] == 2
    assert {item["symbol"]: item["action"] for item in result["observations"]} == {"E": "buy", "F": "moderate_sell"}


@pytest.mark.parametrize("invalid", [None, float("nan"), float("inf"), -0.1, 1.1, True, "0.8"])
async def test_invalid_strength_is_null_and_direction_remains_evaluable(invalid):
    async def fetch(_):
        return _series()

    record = _record("2026-01-01T20:00:00+00:00", {"A": "buy"})
    data = json.loads(record.result)
    data["decision_snapshot"]["decisions"]["A"]["confidence"] = invalid
    record.result = json.dumps(data)
    result = await evaluate_direction_v2([record], fetch)
    assert result["counts"]["evaluated"] == 1
    assert result["counts"]["claims_missing_or_invalid_strength"] == 1
    assert result["observations"][0]["strength"] is None
    json.dumps(result, allow_nan=False)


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


async def test_missing_intermediate_session_is_excluded_even_when_endpoints_exist():
    async def fetch(_):
        series = _series()
        del series["prices"]["2026-01-10"]
        return series

    result = await evaluate_direction_v2([
        _record("2026-01-01T20:00:00+00:00", {"A": "buy"}),
    ], fetch)
    assert result["counts"]["excluded_missing_price"] == 1
    assert not result["observations"]


async def test_future_schedule_and_prices_cannot_mature_a_claim():
    async def fetch(_):
        return _series()

    result = await evaluate_direction_v2(
        [_record("2026-01-01T20:00:00+00:00", {"A": "buy"})], fetch,
        as_of=datetime(2026, 1, 20, 22, tzinfo=UTC),
    )
    assert result["counts"]["pending_maturity"] == 1
    assert not result["observations"]


async def test_future_decision_does_not_fetch_prices():
    async def fetch(_):
        pytest.fail("future decisions must not trigger a fetch")

    result = await evaluate_direction_v2(
        [_record("2026-01-02T20:00:00+00:00", {"A": "buy"})], fetch,
        as_of=datetime(2026, 1, 1, 22, tzinfo=UTC),
    )
    assert result["counts"]["excluded_future_observed_time"] == 1
    assert not result["observations"]
