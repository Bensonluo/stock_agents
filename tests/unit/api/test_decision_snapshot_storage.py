"""ReAct persistence preserves the displayed decision for later replay."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

import app.api.routes.agent as agent
import app.api.routes.history as history
import app.orchestration.orchestrator as orchestration
import app.services.ic_service as ic_service
import app.storage.database as storage
from app.analysis.forecast_calibration import directional_claims
from app.analysis.ic import DECISION_FORMULA_VERSION, decision_scores
from app.react_agent import react_agent
from app.tools.report.generate import generate_report


@pytest.mark.asyncio
async def test_pipeline_persists_displayed_snapshot_and_reopens_history(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(orchestration, "get_database", lambda: db)
    monkeypatch.setattr(history, "get_database", lambda: db)
    monkeypatch.setattr(orchestration, "get_monitor", lambda: SimpleNamespace())
    monkeypatch.setattr(orchestration, "init_workflow", lambda *args: None)
    monkeypatch.setattr(orchestration, "add_log", lambda *args: None)

    class Broadcast:
        async def broadcast_workflow_complete(self, **kwargs):
            pass

    class Graph:
        async def ainvoke(self, state, config):
            return {
                **state,
                "agent_status": {"decision": "completed"},
                "decision": {"formula_version": "v1", "decisions": {
                    "A": {"action": "buy", "confidence": 0.8, "score": 80}
                }},
                "report": {"sections": {"recommendations": {"by_symbol": {
                    "A": {"action": "buy", "confidence": 0.8}
                }}}},
            }

    monkeypatch.setattr(orchestration, "get_connection_manager", lambda: Broadcast())
    runner = orchestration.MultiAgentOrchestrator.__new__(orchestration.MultiAgentOrchestrator)
    runner.graph = Graph()
    await runner.execute_workflow("question", ["A"], thread_id="pipeline-integration")
    db._local.conn.close()
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    with TestClient(app) as client:
        response = client.get("/api/history/pipeline-integration")
    assert response.status_code == 200
    result = response.json()["result"]
    snapshot = result["decision_snapshot"]
    assert snapshot["source"] == "pipeline"
    assert snapshot["formula_version"] == "v1"
    assert snapshot["observed_at"].endswith("+00:00")
    assert directional_claims(result) == {"A": ("buy", 0.8)}
    assert "score" not in snapshot["decisions"]["A"]
    assert decision_scores(result) == {"A": 80}


def test_react_report_survives_database_reopen_and_can_be_replayed(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    report = {
        "sections": {
            "recommendations": {
                "by_symbol": {"A": {"action": "buy", "confidence": 0.8}}
            }
        }
    }
    agent._save_to_db("react-test", "question", ["A"], {}, "running")
    agent._save_to_db("react-test", "question", ["A"], {"report": report}, "completed")
    db._local.conn.close()
    db._local.conn = None
    stored = json.loads(db.get_record("react-test").result)
    assert stored["decision_snapshot"]["source"] == "react"
    assert stored["decision_snapshot"]["observed_at"].endswith("+00:00")
    assert directional_claims(stored) == {"A": ("buy", 0.8)}
    assert decision_scores(stored) == {}


@pytest.mark.asyncio
async def test_same_direction_survives_both_real_save_paths_and_history_api(tmp_path, monkeypatch):
    """The displayed claim remains identical across both persistence entry points."""
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(orchestration, "get_database", lambda: db)
    monkeypatch.setattr(agent, "get_database", lambda: db)
    monkeypatch.setattr(history, "get_database", lambda: db)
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
                **state, "agent_status": {"decision": "completed"},
                "decision": {"formula_version": "v1", "decisions": {
                    "A": {"action": "buy", "confidence": 0.8, "score": 80}
                }},
                "report": report,
            }

    monkeypatch.setattr(orchestration, "get_connection_manager", lambda: Broadcast())
    runner = orchestration.MultiAgentOrchestrator.__new__(orchestration.MultiAgentOrchestrator)
    runner.graph = Graph()
    await runner.execute_workflow("same sample", ["A"], thread_id="pipeline-same")
    agent._save_to_db("react-same", "same sample", ["A"], {"report": report}, "completed")

    originals = {
        key: json.loads(db.get_record(key).result)["decision_snapshot"]
        for key in ("pipeline-same", "react-same")
    }
    db._local.conn.close()
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    with TestClient(app) as client:
        for key, source in (("pipeline-same", "pipeline"), ("react-same", "react")):
            response = client.get(f"/api/history/{key}")
            assert response.status_code == 200
            result = response.json()["result"]
            snapshot = result["decision_snapshot"]
            assert snapshot == originals[key]
            assert snapshot["source"] == source
            assert snapshot["decisions"]["A"] == shown
            assert directional_claims(result) == {"A": ("buy", 0.8)}
            assert snapshot["observed_at"].endswith("+00:00")
        react = client.get("/api/history/react-same").json()["result"]
        assert decision_scores(react) == {}


@pytest.mark.asyncio
async def test_formula_version_follows_actual_react_report_into_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    monkeypatch.setattr(react_agent, "get_tool", lambda name: generate_report)

    class ReportGraph:
        async def astream(self, state):
            call = AIMessage(content="", tool_calls=[{
                "name": "generate_report", "args": {}, "id": "report-call"
            }])
            yield {"tool_execute": await react_agent.tool_execute_node({
                **state, "messages": [call], "tool_results": {
                    "analyze_technical": {"A": {"current_price": 100, "signals": {"trend": "bullish"}}}
                }
            })}

    runner = react_agent.ReActAgent.__new__(react_agent.ReActAgent)
    runner.graph = ReportGraph()
    result = await runner.analyze(query="Analyze A", symbols=["A"], thread_id="version-test")
    assert result["formula_version"] == DECISION_FORMULA_VERSION
    agent._save_to_db("version-test", "Analyze A", ["A"], result, "completed")
    db._local.conn.close()
    db._local.conn = None
    stored = json.loads(db.get_record("version-test").result)
    assert stored["decision_snapshot"]["formula_version"] == DECISION_FORMULA_VERSION
    assert stored["decision_snapshot"]["decisions"] == result["report"]["sections"]["recommendations"]["by_symbol"]


@pytest.mark.asyncio
async def test_inline_report_does_not_claim_formula_version(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    report = {"sections": {"recommendations": {"by_symbol": {
        "A": {"action": "buy", "confidence": 0.8}
    }}}, "formula_version": DECISION_FORMULA_VERSION}

    class InlineGraph:
        async def astream(self, state):
            yield {"observe": {"final_answer": json.dumps(report)}}

    runner = react_agent.ReActAgent.__new__(react_agent.ReActAgent)
    runner.graph = InlineGraph()
    result = await runner.analyze(query="Analyze A", symbols=["A"], thread_id="inline-test")
    assert result["report"] == report
    assert result["formula_version"] is None
    agent._save_to_db("inline-test", "Analyze A", ["A"], result, "completed")
    stored = json.loads(db.get_record("inline-test").result)
    assert stored["decision_snapshot"]["formula_version"] is None


def test_react_save_reopen_history_and_real_group_api_contract(tmp_path, monkeypatch):
    """Exercise actual storage, history route and grouped replay without network."""
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    monkeypatch.setattr(history, "get_database", lambda: db)
    monkeypatch.setattr(ic_service, "get_database", lambda: db)

    report = {"sections": {"recommendations": {
        "by_symbol": {"A": {"action": "buy", "confidence": 0.8}}
    }}}
    agent._save_to_db("react-integration", "question", ["A"], {}, "running")
    agent._save_to_db("react-integration", "question", ["A"], {"report": report}, "completed")
    first = db.get_record("react-integration")
    first_snapshot = json.loads(first.result)["decision_snapshot"]

    # Reinitialize the database manager against the same SQLite file, as a
    # fresh service process would, before servicing HTTP requests.
    db._local.conn.close()
    monkeypatch.setattr(storage.Database, "_instance", None)
    db = storage.Database()
    start = date.fromisoformat(first.created_at[:10])
    dates = [(start + timedelta(days=i)).isoformat() for i in range(25)]
    calls = []

    async def local_history(symbol):
        calls.append(symbol)
        return {"dates": dates, "close": [100.0 + i for i in range(len(dates))]}

    monkeypatch.setattr(ic_service, "_cached_default_fetch", local_history)
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    with TestClient(app) as client:
        detail = client.get("/api/history/react-integration")
        assert detail.status_code == 200
        result = detail.json()["result"]
        assert result["report"] == report
        assert result["decision_snapshot"] == first_snapshot
        assert result["decision_snapshot"]["decisions"]["A"] == {
            "action": "buy", "confidence": 0.8
        }
        assert decision_scores(result) == {}

        response = client.get("/api/history/ic/calibration/groups?horizon_bars=20")
        assert response.status_code == 200
        payload = response.json()
        assert payload["method"] == "legacy_calibration_by_source_and_formula"
        assert payload["horizon_bars"] == 20
        assert payload["records_examined"] == 1
        group, = payload["groups"]
        assert (group["source"], group["formula_version"], group["formula_version_known"]) == (
            "react", None, False
        )
        assert group["records_examined"] == group["runs_evaluated"] == group["predictions"] == 1
        assert group["runs_pending_maturity"] == group["runs_skipped"] == group["runs_duplicate"] == 0
        assert group["runs_skipped_reasons"]["missing_or_invalid_strength"] == 0
        assert group["status"] == "ok"
        assert group["brier_score"] == 0.04
        assert "task creation date" in payload["caveat"]
    assert calls == ["A"]
