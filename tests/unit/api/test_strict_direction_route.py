"""Strict replay is opt-in and never treats unknown provider data as verified."""

import json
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
        directional_replay_v2_enabled=True
    ))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: [_record()]
    ))
    calls = []

    async def unverified(symbol):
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

    async def unavailable(_symbol):
        raise OSError("offline")

    monkeypatch.setattr(history, "fetch_directional_history", unavailable)
    body = client.get("/api/history/direction-v2").json()
    assert body["status"] == "unavailable"
    assert body["reason"] == "source_unavailable"
    assert body["counts"]["excluded_source_unavailable"] == 1
    assert body["observations"] == []


def test_enabled_empty_history_is_reported_separately(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True
    ))
    monkeypatch.setattr(history, "get_database", lambda: SimpleNamespace(
        list_records=lambda **_: []
    ))
    body = _client().get("/api/history/direction-v2").json()
    assert body["reason"] == "no_eligible_claims"
    assert body["symbols_attempted"] == 0


def test_symbol_budget_is_enforced_and_reported(monkeypatch):
    monkeypatch.setattr(history, "get_settings", lambda: SimpleNamespace(
        directional_replay_v2_enabled=True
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

    async def unverified(symbol):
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
        directional_replay_v2_enabled=True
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
