"""History compatibility across a real SQLite reopen in another interpreter."""

import json
import subprocess
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.agent as agent
import app.api.routes.history as history
import app.orchestration.orchestrator as orchestration
import app.services.ic_service as ic_service
import app.storage.database as storage
from app.analysis.forecast_calibration import directional_claims
from app.analysis.ic import decision_entries, decision_scores
from app.services.ic_service import _decisions_fingerprint


def _read_api(ids):
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    with TestClient(app) as client:
        details = {key: client.get(f"/api/history/{key}").json() for key in ids}
        groups = client.get("/api/history/ic/calibration/groups?horizon_bars=20").json()
    return {"details": details, "groups": groups}


def _prices():
    start = date.today()
    return {
        "dates": [(start + timedelta(days=i)).isoformat() for i in range(25)],
        "close": [100.0 + i for i in range(25)],
    }


@pytest.mark.asyncio
async def test_formats_and_dedup_survive_independent_process_reopen(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    db = storage.get_database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    monkeypatch.setattr(orchestration, "get_database", lambda: db)
    monkeypatch.setattr(orchestration, "get_monitor", lambda: SimpleNamespace())
    monkeypatch.setattr(orchestration, "init_workflow", lambda *args: None)
    monkeypatch.setattr(orchestration, "add_log", lambda *args: None)

    class Broadcast:
        async def broadcast_workflow_complete(self, **kwargs):
            pass

    shown = {"action": "buy", "confidence": 0.8}
    report = {"sections": {"recommendations": {"by_symbol": {"A": shown}}}}

    class Graph:
        async def ainvoke(self, state, config):
            return {
                **state,
                "agent_status": {"decision": "completed"},
                "decision": {"formula_version": "v1", "decisions": {"A": shown}},
                "report": report,
            }

    monkeypatch.setattr(orchestration, "get_connection_manager", lambda: Broadcast())
    runner = orchestration.MultiAgentOrchestrator.__new__(orchestration.MultiAgentOrchestrator)
    runner.graph = Graph()
    await runner.execute_workflow("sample", ["A"], thread_id="pipeline-new")
    agent._save_to_db("react-new", "sample", ["A"], {"report": report}, "completed")

    def old(key, result):
        db.create_record(storage.AnalysisRecord(thread_id=key, symbols='["A"]', query="sample"))
        db.update_status(key, "completed", json.dumps(result))

    by_symbol = {"A": shown}
    old("legacy-nested", {"decision": {"decisions": by_symbol}})
    old("legacy-top", {"decisions": by_symbol})
    old("legacy-report", {"report": report})
    old(
        "legacy-multi",
        {"decision": {"decisions": by_symbol}, "decisions": by_symbol, "report": report},
    )
    old(
        "legacy-conflict",
        {
            "decisions": by_symbol,
            "report": {
                "sections": {
                    "recommendations": {"by_symbol": {"A": {"action": "sell", "confidence": 0.8}}}
                }
            },
        },
    )
    old("dedup-b", {"decisions": {"B": shown}})
    old("dedup-retry", {"decisions": by_symbol})
    old("dedup-new", {"decisions": {"A": {"action": "buy", "confidence": 0.6}}})
    old("empty-one", {})
    old("empty-two", {})
    ids = [
        "pipeline-new",
        "react-new",
        "legacy-nested",
        "legacy-top",
        "legacy-report",
        "legacy-multi",
        "legacy-conflict",
        "dedup-b",
        "dedup-retry",
        "dedup-new",
        "empty-one",
        "empty-two",
    ]

    async def fetch(_symbol):
        return _prices()

    monkeypatch.setattr(ic_service, "_cached_default_fetch", fetch)
    before = _read_api(ids)
    script = """
import json, sys
from datetime import date, timedelta
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
import app.storage.database as storage
import app.services.ic_service as service
from app.api.routes.history import router
storage.DB_PATH = Path(sys.argv[1])
storage.get_database()
async def fetch(symbol):
    start = date.fromisoformat(sys.argv[3])
    return {"dates": [(start + timedelta(days=i)).isoformat() for i in range(25)],
            "close": [100.0 + i for i in range(25)]}
service._cached_default_fetch = fetch
app = FastAPI()
app.include_router(router, prefix="/api/history")
with TestClient(app) as client:
    details = {key: client.get("/api/history/" + key).json() for key in json.loads(sys.argv[2])}
    groups = client.get("/api/history/ic/calibration/groups?horizon_bars=20").json()
print(json.dumps({"details": details, "groups": groups}))
"""
    db._local.conn.close()
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(storage.DB_PATH),
            json.dumps(ids),
            date.today().isoformat(),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    reopened = json.loads(completed.stdout.splitlines()[-1])
    assert reopened == before
    for key in ids[:6]:
        detail = reopened["details"][key]
        assert detail["created_at"]
        assert directional_claims(detail["result"]) == {"A": ("buy", 0.8)}
        assert decision_scores(detail["result"]) == {}
    assert len(decision_entries(reopened["details"]["legacy-multi"]["result"])) == 1
    assert not decision_entries(reopened["details"]["legacy-conflict"]["result"])
    for key in ("pipeline-new", "react-new"):
        assert reopened["details"][key]["result"]["decision_snapshot"]["observed_at"]
    assert _decisions_fingerprint({}, date.today().isoformat()) is None
    group = next(g for g in reopened["groups"]["groups"] if g["source"] == "unknown")
    assert group["predictions"] == 3
    assert group["runs_duplicate"] == 4
    assert group["runs_skipped_reasons"]["missing_or_conflicting_decisions"] == 3
    assert group["claim_counts"]["conflicting_decision"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["nested", "top", "report", "snapshot"])
@pytest.mark.parametrize("score", [-1, 101, True, float("inf")])
@pytest.mark.parametrize("field", ["score", "composite_score"])
async def test_invalid_composite_is_excluded_from_rankings_and_calibration(shape, score, field):
    entries = {
        "A": {"action": "buy", "confidence": 0.8, field: score},
        "ZERO": {"action": "buy", "confidence": 0.8, "composite_score": 0},
        "HUNDRED": {"action": "buy", "confidence": 0.8, "composite_score": 100},
    }
    result = {
        "nested": {"decision": {"decisions": entries}},
        "top": {"decisions": entries},
        "report": {"report": {"sections": {"recommendations": {"by_symbol": entries}}}},
        "snapshot": {"decision_snapshot": {"decisions": entries}},
    }[shape]
    assert decision_scores(result) == {"ZERO": 0.0, "HUNDRED": 100.0}

    async def fetch(_symbol):
        return _prices()

    record = storage.AnalysisRecord(result=json.dumps(result), created_at=date.today().isoformat())
    calibration = await ic_service.evaluate_confidence_calibration(
        records=[record], fetch_history=fetch
    )
    assert calibration["predictions"] == 2
    assert calibration["claim_counts"]["invalid_composite_score"] == 1

    entries.pop("ZERO")
    entries.pop("HUNDRED")
    record.result = json.dumps(result)
    calibration = await ic_service.evaluate_confidence_calibration(
        records=[record], fetch_history=fetch
    )
    assert calibration["predictions"] == 0
    assert calibration["runs_skipped_reasons"]["invalid_composite_score"] == 1
