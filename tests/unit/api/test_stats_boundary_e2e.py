"""Legacy calibration boundaries through the history API and isolated storage."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.history as history
import app.services.ic_service as service
import app.storage.database as storage
from app.services.ic_service import DECISION_FORMULA_VERSION


def test_mixed_sources_reconcile_without_rewriting_or_strict_replay_leak(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "boundary.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    db = storage.get_database()
    monkeypatch.setattr(history, "get_database", lambda: db)
    action = {"action": "buy", "confidence": 0.8}

    def snapshot(source, version, symbol):
        return {
            "decision_snapshot": {
                "source": source,
                "formula_version": version,
                "observed_at": "2026-01-05T15:00:00+00:00",
                "decisions": {symbol: action},
            }
        }

    react = snapshot("react", DECISION_FORMULA_VERSION, "A")
    conflict = {
        "decisions": {"D": action},
        "report": {
            "sections": {
                "recommendations": {"by_symbol": {"D": {"action": "sell", "confidence": 0.8}}}
            }
        },
    }
    rows = [
        ("react-one", react),
        ("react-retry", react),
        ("pipeline-one", snapshot("pipeline", DECISION_FORMULA_VERSION, "B")),
        ("daily-20260105", snapshot("pipeline", DECISION_FORMULA_VERSION, "C")),
        ("old-one", {"decisions": {"E": action}}),
        ("conflict", conflict),
        ("old-version", snapshot("react", "decision-v0-test", "F")),
    ]
    for thread, payload in rows:
        db.create_record(storage.AnalysisRecord(thread_id=thread, symbols='["A"]', query="sample"))
        db.update_status(thread, "completed", json.dumps(payload))

    async def fetch(_symbol):
        start = date.today()
        return {
            "dates": [(start + timedelta(days=i)).isoformat() for i in range(25)],
            "close": [100 + i for i in range(25)],
        }

    from app.tools.data.replay_contract import build_replay_series
    from tests.unit.tools.test_replay_contract import frozen_snapshot, sign

    frozen, schedule = frozen_snapshot(date(2026, 1, 5), date(2026, 2, 10))
    for i, row in enumerate(frozen["rows"]):
        row["close"] += i
        row["adj_close"] = row["close"] * 0.99
    sign(frozen)

    async def strict_fetch(_symbol, **_kwargs):
        return build_replay_series(frozen, schedule, permitted_use=True).series

    monkeypatch.setattr(service, "_cached_default_fetch", fetch)
    monkeypatch.setattr(history, "fetch_directional_history", strict_fetch)
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    before = [
        (r.thread_id, r.result, r.created_at, r.updated_at)
        for r in db.list_records(status="completed", limit=100)
    ]
    with TestClient(app) as client:
        monkeypatch.setattr(
            history,
            "get_settings",
            lambda: SimpleNamespace(
                directional_replay_v2_enabled=False, directional_replay_source_use_confirmed=True
            ),
        )
        groups = client.get("/api/history/ic/calibration/groups").json()
        ic = client.get("/api/history/ic").json()
        overall = client.get("/api/history/ic/calibration").json()
        monkeypatch.setattr(
            history,
            "get_settings",
            lambda: SimpleNamespace(
                directional_replay_v2_enabled=True, directional_replay_source_use_confirmed=True
            ),
        )
        strict = client.get("/api/history/direction-v2").json()
        assert client.get("/api/history/ic/calibration/groups").json() == groups
        ic_after = client.get("/api/history/ic").json()
    ic.pop("execution_time")
    ic_after.pop("execution_time")
    assert ic_after == ic
    assert "observations" not in groups and "counts" not in groups
    assert strict["status"] == "ok"
    assert strict["counts"]
    assert strict["observations"]
    by_key = {(g["source"], g["formula_version"]): g for g in groups["groups"]}
    assert set(by_key) == {
        ("react", DECISION_FORMULA_VERSION),
        ("pipeline", DECISION_FORMULA_VERSION),
        ("daily", DECISION_FORMULA_VERSION),
        ("unknown", None),
        ("react", "decision-v0-test"),
    }
    assert not by_key[("unknown", None)]["formula_version_known"]
    assert by_key[("unknown", None)]["claim_counts"]["conflicting_decision"] == 1
    assert by_key[("react", DECISION_FORMULA_VERSION)]["claim_counts"]["duplicate_record"] == 1
    assert by_key[("react", DECISION_FORMULA_VERSION)]["predictions"] == 1
    assert all(
        g["reconciliation"]["balanced"] and g["runs_reconciliation"]["balanced"]
        for g in groups["groups"]
    )
    assert overall["reconciliation"]["balanced"] and overall["runs_reconciliation"]["balanced"]
    assert before == [
        (r.thread_id, r.result, r.created_at, r.updated_at)
        for r in db.list_records(status="completed", limit=100)
    ]


def test_reconciliation_exposes_unbalanced_counters():
    counts = {
        "examined": 2,
        "evaluated": 0,
        "pending_maturity": 0,
        "duplicate_record": 0,
        "duplicate_claim": 0,
    }
    claims, runs = service._calibration_reconciliation(counts, 2, 0, 0, 0, 0)
    assert claims["balanced"] is False
    assert runs["balanced"] is False
