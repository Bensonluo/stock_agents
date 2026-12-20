"""Strict replay is opt-in and never treats unknown provider data as verified."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.history as history
from app.storage.database import AnalysisRecord


def _client():
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    return TestClient(app)


def _record():
    return AnalysisRecord(
        result=json.dumps({"decision_snapshot": {
            "source": "react", "observed_at": "2026-01-05T15:00:00+00:00",
            "decisions": {"A": {"action": "buy", "confidence": 0.8}},
        }})
    )


def test_confirmed_frozen_snapshot_evaluates_with_provenance(monkeypatch):
    from datetime import date

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True))
    record = _record()
    payload = json.loads(record.result)
    payload["decision_snapshot"]["formula_version"] = "v1"
    record.result = json.dumps(payload)
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [record]))
    snapshot, schedule = frozen_snapshot(date(2026, 1, 5), date(2026, 2, 10))
    for i, row in enumerate(snapshot["rows"]):
        row["close"] += i
        row["adj_close"] = row["close"] * 0.99
    sign(snapshot)
    async def fetch(_, **_window):
        return build_replay_series(snapshot, schedule, permitted_use=True).series
    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    assert body["status"] == "ok"
    assert body["observations"][0]["source"] == "react"
    assert body["observations"][0]["formula_version"] == "v1"
    assert body["observations"][0]["strength"] == 0.8
    assert body["rank_ic"]["reason"] == "fewer_than_3_symbols"


def test_fetch_window_starts_at_earliest_eligible_local_observation(monkeypatch):
    from zoneinfo import ZoneInfo

    from app.tools.data.exchange_sessions import SUPPORTED_WINDOWS, exchange_sessions

    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True))
    first = _record()
    payload = json.loads(first.result)
    payload["decision_snapshot"]["observed_at"] = "2026-01-06T02:00:00+00:00"
    first.result = json.dumps(payload)
    neutral = _record()
    payload = json.loads(neutral.result)
    payload["decision_snapshot"]["observed_at"] = "2025-01-01T15:00:00+00:00"
    payload["decision_snapshot"]["decisions"]["A"]["action"] = "hold"
    neutral.result = json.dumps(payload)
    later = _record()
    payload = json.loads(later.result)
    payload["decision_snapshot"]["observed_at"] = "2026-01-08T15:00:00+00:00"
    payload["decision_snapshot"]["decisions"] = {"B": {"action": "buy"}}
    later.result = json.dumps(payload)
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [neutral, later, first]))
    calls = []

    async def fetch(symbol, *, start, end):
        calls.append((symbol, start, end))
        return {"status": "unavailable", "reason": "instrument_unverified"}

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    now = datetime.now(UTC)
    end = min(now.astimezone(ZoneInfo("America/New_York")).date(), SUPPORTED_WINDOWS["XNYS"][1])
    schedule = exchange_sessions(end, end)
    if schedule["sessions"] and datetime.fromisoformat(schedule["sessions"][-1]["close_at"]) > now:
        end -= timedelta(days=1)
    assert calls == [("B", "2026-01-05", end.isoformat()), ("A", "2026-01-05", end.isoformat())]
    assert body["source_rejections"] == [
        {"symbol": "B", "reason": "instrument_unverified"},
        {"symbol": "A", "reason": "instrument_unverified"},
    ]


def test_window_drops_unclosed_early_session(monkeypatch):
    from app.tools.data import directional_history

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 27, 17, 0, tzinfo=UTC).astimezone(tz)

    # 12:00 in New York on an early-close day: the 13:00 session has not closed yet.
    monkeypatch.setattr(history, "datetime", FrozenDatetime)
    monkeypatch.setattr(directional_history, "exchange_sessions", lambda *_: {
        "sessions": [{"date": "2026-11-27", "close_at": "2026-11-27T18:00:00+00:00"}]})
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [_record()]))
    calls = []

    async def fetch(symbol, *, start, end):
        calls.append((symbol, start, end))
        return {"status": "unavailable", "reason": "invalid_snapshot"}

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    _client().get("/api/history/direction-v2")
    assert calls == [("A", "2026-01-05", "2026-11-26")]


def test_unconfirmed_source_does_not_fetch(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=False))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [_record()]))
    async def forbidden(_, **_window):
        raise AssertionError("unconfirmed source must not be fetched")
    monkeypatch.setattr(history, "fetch_directional_history", forbidden)
    body = _client().get("/api/history/direction-v2").json()
    assert body["reason"] == "source_use_not_confirmed"
    assert body["counts"]["excluded_source_use_not_confirmed"] == 1
    assert body["symbols_attempted"] == 0


def test_disabled_never_reads_database_or_prices(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=False
    ))
    monkeypatch.setattr(history, "get_database", lambda: (_ for _ in ()).throw(
        AssertionError("disabled endpoint must not read history")
    ))
    client = _client()
    response = client.get("/api/history/direction-v2")
    assert response.status_code == 200
    assert response.json()["status"] == "disabled"
    assert response.json()["reason"] == "feature_disabled"
    assert response.json()["observations"] == []
    assert client.get("/api/history/direction-v2?horizon_bars=0").status_code == 422
    assert client.get("/api/history/direction-v2?limit=51").status_code == 422


def test_enabled_unverified_and_unavailable_data_are_not_evaluated(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True
    ))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [_record()]
    ))
    calls = []

    async def unverified(symbol, **_window):
        calls.append(symbol)
        return {"adjustment": "unknown", "calendar_complete": False,
                "prices": {"2026-01-05": 100}}

    monkeypatch.setattr(history, "fetch_directional_history", unverified)
    client = _client()
    response = client.get("/api/history/direction-v2?horizon_bars=20&limit=1")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["reason"] == "price_or_calendar_unverified"
    assert body["counts"]["excluded_missing_price_convention"] == 1
    assert body["observations"] == []
    assert calls == ["A"]

    async def unavailable(_symbol, **_window):
        raise OSError("offline")

    monkeypatch.setattr(history, "fetch_directional_history", unavailable)
    body = client.get("/api/history/direction-v2").json()
    assert body["status"] == "unavailable"
    assert body["reason"] == "source_unavailable"
    assert body["counts"]["excluded_source_unavailable"] == 1
    assert body["observations"] == []


def test_nonfinite_strength_does_not_break_api_json_serialization(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True))
    record = _record()
    raw = json.loads(record.result)
    raw["decision_snapshot"]["decisions"]["A"]["confidence"] = float("nan")
    record.result = json.dumps(raw)
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(list_records=lambda **_: [record]))
    start = datetime(2026, 1, 5, 21, tzinfo=UTC)
    sessions = [{"date": (start + timedelta(days=i)).date().isoformat(),
                 "close_at": (start + timedelta(days=i)).isoformat()} for i in range(22)]
    async def fetch(_, **_window):
        return {"adjustment": "consistent", "calendar_complete": True,
                "calendar_start_at": "2026-01-05T00:00:00Z", "sessions": sessions,
                "prices": {session["date"]: 100 + i for i, session in enumerate(sessions)}}
    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    response = _client().get("/api/history/direction-v2")
    assert response.status_code == 200
    assert response.json()["observations"][0]["strength"] is None
    assert response.json()["counts"]["claims_missing_or_invalid_strength"] == 1


def test_enabled_empty_history_is_reported_separately(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True
    ))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: []
    ))
    body = _client().get("/api/history/direction-v2").json()
    assert body["reason"] == "no_eligible_claims"
    assert body["symbols_attempted"] == 0


def test_symbol_budget_is_enforced_and_reported(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True
    ))
    record = _record()
    result = json.loads(record.result)
    result["decision_snapshot"]["decisions"] = {
        f"S{i}": {"action": "buy", "confidence": 0.8} for i in range(11)
    }
    record.result = json.dumps(result)
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [record]
    ))
    calls = []

    async def unverified(symbol, **_window):
        calls.append(symbol)
        return {"adjustment": "unknown"}

    monkeypatch.setattr(history, "fetch_directional_history", unverified)
    body = _client().get("/api/history/direction-v2").json()
    assert len(calls) == body["symbols_attempted"] == 10
    assert body["symbols_omitted_by_limit"] == 1
    assert body["counts"]["excluded_missing_price_convention"] == 10
    assert body["counts"]["excluded_request_budget"] == 1
    assert body["observations"] == []


def test_timeout_never_returns_partial_evaluation(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True
    ))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [_record()]
    ))

    class Expired:
        async def __aenter__(self):
            raise TimeoutError()

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(history.asyncio, "timeout", lambda _seconds: Expired())
    body = _client().get("/api/history/direction-v2").json()
    assert body["status"] == "unavailable"
    assert body["reason"] == "request_timed_out"
    assert body["counts"] == {}
    assert body["observations"] == []


def _enabled(monkeypatch, records):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: records))


def test_a_series_already_adjusted_for_a_split_is_not_counted_as_a_hit(monkeypatch):
    from datetime import date

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    _enabled(monkeypatch, [_record()])
    snapshot, schedule = frozen_snapshot(date(2026, 1, 5), date(2026, 2, 10))
    snapshot["rows"][3]["split"] = 1.25
    sign(snapshot)

    async def fetch(_, **_window):
        result = build_replay_series(snapshot, schedule, permitted_use=True)
        return result.series if result.series is not None else {
            "status": "unavailable", "reason": result.rejection, "detail": result.detail}

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    # Before the check the flat closes read as a 25 % rise and a correct call.
    assert body["status"] == "unavailable"
    assert body["reason"] == "split_inconsistent"
    assert body["observations"] == [] and body["price_sources"] == []
    assert body["source_rejections"][0]["detail"]["date"] == snapshot["rows"][3]["date"]


def test_the_result_states_where_each_price_series_was_read_from(monkeypatch):
    from datetime import date

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    _enabled(monkeypatch, [_record()])
    snapshot, schedule = frozen_snapshot(date(2026, 1, 5), date(2026, 2, 10))
    for i, row in enumerate(snapshot["rows"]):
        row["close"] += i
        row["adj_close"] = row["close"] * 0.99
    sign(snapshot)
    series = build_replay_series(snapshot, schedule, permitted_use=True).series

    async def fetch(_, **_window):
        return series

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    assert body["status"] == "ok"
    source = body["price_sources"][0]
    assert source["symbol"] == "A" and source["source"] == "react"
    assert source["snapshot_sha256"] == snapshot["snapshot_sha256"]
    assert (source["price_basis"], source["adjustment_method"], source["adjustment_check"]) == (
        "as_traded", "close_split_adjusted_price_return_v2", "adj_close_split_relation_v1"
    )
    assert source["calendar_version"] == schedule["calendar_version"]
    assert body["observations"][0]["price_source_ref"] == snapshot["snapshot_sha256"]
    assert body["price_sources_omitted"] == 0


def test_an_old_record_is_left_out_on_its_own_and_the_new_one_is_read(monkeypatch):
    from datetime import date

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    old = _record()
    payload = json.loads(old.result)
    payload["decision_snapshot"]["observed_at"] = "2019-06-03T15:00:00+00:00"
    payload["decision_snapshot"]["decisions"] = {"OLD": {"action": "buy", "confidence": 0.8}}
    old.result = json.dumps(payload)
    _enabled(monkeypatch, [old, _record()])
    snapshot, schedule = frozen_snapshot(date(2026, 1, 5), date(2026, 2, 10))
    for i, row in enumerate(snapshot["rows"]):
        row["close"] += i
        row["adj_close"] = row["close"] * 0.99
    sign(snapshot)
    series = build_replay_series(snapshot, schedule, permitted_use=True).series
    asked = []

    async def fetch(symbol, *, start, end):
        asked.append((symbol, start, end))
        return series

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    # One record before the calendar's range used to refuse both.
    assert body["status"] == "ok"
    assert body["counts"]["records_outside_calendar_window"] == 1
    assert [observation["symbol"] for observation in body["observations"]] == ["A"]
    assert [symbol for symbol, _, _ in asked] == ["A"]
    assert asked[0][1] == "2026-01-05"


def test_records_all_before_the_calendar_range_are_said_so(monkeypatch):
    old = _record()
    payload = json.loads(old.result)
    payload["decision_snapshot"]["observed_at"] = "2019-06-03T15:00:00+00:00"
    old.result = json.dumps(payload)
    _enabled(monkeypatch, [old])
    asked = []

    async def fetch(symbol, **_window):
        asked.append(symbol)
        return {"status": "unavailable", "reason": "calendar_mismatch"}

    monkeypatch.setattr(history, "fetch_directional_history", fetch)
    body = _client().get("/api/history/direction-v2").json()
    assert (body["status"], body["reason"]) == ("unavailable", "outside_calendar_window")
    assert body["counts"]["records_outside_calendar_window"] == 1
    assert asked == []
