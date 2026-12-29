"""Real local HTTP contracts, isolated SQLite, synthetic analysis and references."""

import copy
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import settings
from app.services.research.report_access import ReportAccessMiddleware
from app.services.research.report_evidence import project
from app.storage import database
from tests.unit.api.report_samples import SyntheticAnalysis, report_fixture, scripted


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "reports.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    from app.api.routes import agent, analysis, history, report_questions, research

    monkeypatch.setattr(agent, "ReActAgent", SyntheticAnalysis)
    monkeypatch.setattr(agent, "_results", {})
    monkeypatch.setattr(agent, "_progress_states", {})
    monkeypatch.setattr(report_questions, "choose_refs", scripted)
    app = FastAPI()
    app.add_middleware(ReportAccessMiddleware)
    for router, prefix in [
        (agent.router, ""),
        (history.router, "/history"),
        (research.router, "/research"),
        (report_questions.router, "/research"),
        (analysis.router, "/analysis"),
    ]:
        app.include_router(router, prefix="/api" + prefix)
    return TestClient(app)


def start(client):
    result = client.post(
        "/api/agent/analyze", json={"symbols": ["600519", "600520"], "query": "主要风险是什么"}
    )
    assert result.status_code == 200, result.text
    return result.json()["thread_id"]


def test_analysis_questions_watch_and_reopen(client, monkeypatch):
    from app.api.routes import agent

    calls = []

    async def deny(*args, **kwargs):
        calls.append("market")
        return {"current_price": 1500}

    monkeypatch.setattr(agent, "fetch_stock_data", deny)
    thread = start(client)
    assert client.get(f"/api/agent/progress/{thread}").json()["status"] == "completed"
    result = client.get(f"/api/agent/result/{thread}").json()
    before = database.get_database().get_record(thread).result
    assert result["reading"]["by_symbol"]["600519"]["price"] == 1472.36
    path = f"/api/research/reports/{thread}/follow-ups"
    q = {
        "symbol": "600519",
        "version": result["reading"]["version"],
        "question": "毛利率降了多少",
        "request_id": "first",
    }
    first = client.post(path, json=q).json()
    assert (
        first["status"] == "partial" and "-3.70" in first["answer"] and "999" not in first["answer"]
    )
    assert len(first["refs"]) == 2 and all(x.startswith("600519.") for x in first["refs"])
    assert client.post(path, json=q).json() == first
    again = {
        **q,
        "conversation_id": first["conversation_id"],
        "turn": 1,
        "question": "和我原定目标比呢",
        "request_id": "second",
    }
    assert client.post(path, json={**again, "symbol": "600520"}).status_code == 409
    second = client.post(path, json=again).json()
    assert (
        second["turn"] == 2 and second["status"] == "target_unknown" and second["focus"] == "margin"
    )
    assert client.post(path, json={**q, "version": "stale"}).status_code == 409
    assert client.post(path, json={**q, "question": "a" * 501}).status_code == 422
    assert (
        client.post(path, json={**q, "question": "现在的价格", "request_id": "price"}).json()[
            "status"
        ]
        == "new_research"
    )
    assert len(agent._results) == 1 and not calls
    watch = {
        "market": "CN",
        "symbol": "600519",
        "statement": "检查毛利率",
        "source_thread_id": thread,
        "idempotency_key": "once",
        "rule": {"kind": "manual", "due_at": "2027-01-08T00:00:00+00:00"},
    }
    first_saved = client.post("/api/research/watch-items", json=watch)
    assert first_saved.status_code == 201, first_saved.text
    assert client.post("/api/research/watch-items", json=watch).json() == first_saved.json()
    agent._results.clear()
    agent._progress_states.clear()
    for _ in range(2):
        database.Database._instance = database._db_instance = None
        assert client.get(f"/api/agent/result/{thread}").json()["reading"] == result["reading"]
        assert client.get(f"/api/history/{thread}").json()["reading"] == result["reading"]
        assert database.get_database().get_record(thread).result == before
        with database.get_database()._get_connection() as conn:
            assert conn.execute("SELECT count(*) FROM research_watch_items").fetchone()[0] == 1
    assert not calls
    assert client.delete(f"/api/history/{thread}?mode=report_only").status_code == 200
    assert client.post(path, json=q).status_code == 404


def test_shared_visitors_do_not_share_history(client, monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    old = report_fixture(["600519"], "private")
    database.get_database().create_record(
        database.AnalysisRecord(
            thread_id="old", symbols='["600519"]', status="completed", result=json.dumps(old)
        )
    )
    thread = start(client)
    me = client.get("/api/history").json()
    assert me["total"] == 1 and me["items"][0]["can_delete"] is False
    assert client.get(f"/api/agent/result/{thread}").status_code == 200
    assert client.delete(f"/api/history/{thread}").status_code == 403
    guest = TestClient(client.app)
    for path in [
        f"/history/{thread}",
        "/history/old",
        f"/agent/result/{thread}",
        f"/agent/progress/{thread}",
    ]:
        assert guest.get("/api" + path).status_code == 404
    assert guest.get("/api/history").json()["total"] == 0
    assert guest.get("/api/history/stats").json()["total_analyses"] == 0
    assert guest.get("/api/history/search?keyword=600519").json()["items"] == []


def test_aggregates_use_same_public_sample_and_visit_as_history(client, monkeypatch):
    from app.services import ic_service

    async def no_quotes(symbol):
        return None

    monkeypatch.setattr(ic_service, "_cached_default_fetch", no_quotes)
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    monkeypatch.setattr(settings, "directional_replay_v2_enabled", True)
    monkeypatch.setattr(settings, "directional_replay_source_use_confirmed", False)
    db = database.get_database()
    for mode in ("public", "test", "unknown", "personal"):
        db.create_record(
            database.AnalysisRecord(
                thread_id=mode,
                symbols='["600519"]',
                status="completed",
                result=json.dumps({"visibility": mode}),
            )
        )
    own = start(client)
    guest = TestClient(client.app)
    for viewer, ids in [(client, {"public", own}), (guest, {"public"})]:
        items = viewer.get("/api/history").json()["items"]
        assert {item["thread_id"] for item in items} == ids
        for path in ("ic", "ic/calibration", "direction-v2"):
            assert viewer.get(f"/api/history/{path}").json()["records_examined"] == len(ids)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    assert guest.get("/api/history").json()["total"] == 5


@pytest.mark.parametrize("verdict", [None, "blocked", "unknown", "warnings", "pass"])
def test_scope_quality_and_audit(verdict):
    data = report_fixture(["600519", "600520"], "风险")
    sections = data["report"]["sections"]
    audit = sections["research_synthesis"]
    audit["audit_verdict"] = verdict
    if verdict == "blocked":
        audit["audit_stale"] = [{"symbol": "600520", "detail": "stale"}]
    rows = sections["evidence_index"]["600519"]
    rows.extend(
        [
            {"source": "section", "value": 50},
            sections["evidence_index"]["600520"][0],
            {
                **rows[0],
                "metric_id": "600519.fundamental.gross_margin_sq.2027-01-02",
                "as_of": "2027-01-02",
            },
        ]
    )
    before = copy.deepcopy(data)
    items = project("sample", data, status="completed")["by_symbol"]
    assert data == before and items["600519"]["currency"] == "CNY"
    assert len(items["600519"]["evidence"]) == 4 and items["600519"]["condition"] is None
    assert items["600519"]["audit"] in ("unknown", "warnings")
    assert items["600520"]["audit"] == (verdict or "unknown")
    data["market_data"] = {"600519": {"currency": "USD", "current_price": 1500}}
    conflict = project("sample", data, status="completed")["by_symbol"]["600519"]
    assert (
        conflict["price"] is None
        and conflict["currency"] is None
        and conflict["audit"] == "blocked"
    )


@pytest.mark.parametrize("mode", ["model_unavailable", "timeout", "invalid_reference"])
def test_unavailable_or_untrusted_model_returns_only_frozen_evidence(client, monkeypatch, mode):
    from app.api.routes import report_questions

    thread = start(client)

    async def model(*args):
        if mode == "timeout":
            raise TimeoutError
        if mode == "model_unavailable":
            return None
        return {"refs": ["600520.fundamental.debt_ratio.2026-10-28"], "answer": "50000%"}

    monkeypatch.setattr(report_questions, "choose_refs", model)
    version = client.get(f"/api/history/{thread}").json()["reading"]["version"]
    response = client.post(
        f"/api/research/reports/{thread}/follow-ups",
        json={"symbol": "600519", "version": version, "question": "风险", "request_id": "risk"},
    ).json()
    assert response["status"] == mode and "50000" not in response["answer"]
    assert response["refs"] == ["600519.fundamental.debt_ratio.2026-10-28"]


def test_archive_missing_price_and_interrupted_run(client):
    for status in ("running", "failed", "partial", "timeout", "unknown"):
        result = report_fixture(["00700"], "中断")
        result["report"]["sections"]["overview"]["market_summary"]["00700"] = {}
        result["answer"] = "运行中断"
        thread = "react-" + status
        database.get_database().create_record(
            database.AnalysisRecord(
                thread_id=thread, symbols='["00700"]', status=status, result=json.dumps(result)
            )
        )
        view = client.get(f"/api/agent/result/{thread}").json()
        assert view["status"] == status
        item = view["reading"]["by_symbol"]["00700"]
        assert item["price"] is None and item["currency"] == "HKD"


@pytest.mark.parametrize(
    "metadata",
    [
        {"disclosed_at": "2026-11-01T10:20:00+08:00"},
        {"params": {"obtained_at": "2026-10-30T16:00:01+08:00"}},
        {"first_disclosed_at": "2026-10-30"},
        {"raw_fields": {"previous_obtained_at": "2026-10-31"}},
        {"disclosed_at": "unknown"},
    ],
)
def test_frozen_report_excludes_late_or_invalid_evidence(metadata):
    data = report_fixture(["600519"], "growth")
    sections = data["report"]["sections"]
    sections["evidence_index"]["600519"][0].update(metadata)
    before = copy.deepcopy(data)
    item = project("archive", data, status="completed")["by_symbol"]["600519"]
    assert len(item["evidence"]) == 3
    assert not any(row["value"] == 0.284 for row in item["evidence"])
    assert item["audit"] != "pass" and "untraceable" in item["gaps"]
    assert before == data


def test_frozen_report_filters_quotes_independently_and_preserves_legacy_unknowns():
    data = report_fixture(["600519"], "growth")
    sections = data["report"]["sections"]
    quote = sections["overview"]["market_summary"]["600519"]
    quote["as_of"] = "2026-11-10"
    sections["evidence_index"]["600519"][0].update(
        disclosed_at="2026-10-29", obtained_at="2026-10-30T16:00:00+08:00"
    )

    def read():
        return project("archive", data, status="completed")["by_symbol"]["600519"]

    item = read()
    assert item["price"] is None and item["as_of"] is None
    assert item["evidence"][0]["value"] == 0.284 and "missing_quote" in item["gaps"]
    data["market_data"] = {"600519": {"current_price": 0, "as_of": "2026-10-29"}}
    assert read()["price"] == 0 and read()["as_of"] == "2026-10-29"
    quote["as_of"] = "2026-10-29"
    quote.pop("current_price")
    data["market_data"]["600519"] = {"current_price": 123}
    item = read()
    assert item["price"] == 123 and item["as_of"] is None and "missing_quote" in item["gaps"]
    data["report"].pop("generated_at")
    item = read()
    assert item["price"] == 123 and not item["evidence"] and item["audit"] != "pass"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"currency": "USD"},
        {"formula_version": "incompatible"},
        {"quality": "estimated"},
        {"period_type": "cumulative"},
        {"scope": "parent"},
    ],
)
async def test_unsupported_margin_deltas_and_blocked_questions(monkeypatch, change):
    from app.api.routes import report_questions

    view = project("frozen", report_fixture(["600519"], "margin"), status="completed")
    body = report_questions.Question(
        symbol="600519",
        question="毛利率变化",
        request_id="ask",
        version=view["version"],
    )
    item = view["by_symbol"]["600519"]
    item["evidence"][1].update(change)
    calls = []

    async def select(*args):
        calls.append(1)
        return {"refs": [row["ref"] for row in item["evidence"][:2]]}

    monkeypatch.setattr(report_questions, "choose_refs", select)
    reply = await report_questions._reply(body, view, [])
    assert "无法比较" in reply["answer"] and "百分点" not in reply["answer"]
    item["audit"] = "blocked"
    reply = await report_questions._reply(body, view, [])
    assert reply["status"] == "blocked" and not reply["refs"]
    assert "28.4" not in reply["answer"] and calls == [1]
