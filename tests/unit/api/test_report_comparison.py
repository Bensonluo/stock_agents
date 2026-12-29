"""Reopen two historical reports without any provider."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.report_comparison import router
from app.config import settings
from app.services.research.report_access import ReportAccessMiddleware
from app.storage import database
from tests.unit.api.report_samples import report_fixture


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "comparison.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    app = FastAPI()
    app.add_middleware(ReportAccessMiddleware)
    app.include_router(router)
    return TestClient(app)


def put(thread, date, *, quarter=False, basis="single-quarter", market="cn", public=True):
    data = report_fixture(["600519"], "对比")
    report = data["report"]
    report["generated_at"] = date + "T10:00:00+00:00"
    quote = report["sections"]["overview"]["market_summary"]["600519"]
    quote.update(market=market, as_of=report["generated_at"])
    rows = report["sections"]["evidence_index"]["600519"]
    row = rows[1 if quarter else 0]
    row["basis"] = basis
    report["sections"]["evidence_index"]["600519"] = [row]
    if public:
        data["visibility"] = "public"
    database.get_database().create_record(
        database.AnalysisRecord(
            thread_id=thread,
            symbols='["600519"]',
            query="对比",
            status="completed",
            result=json.dumps(data),
            created_at=date,
            updated_at=date,
        )
    )


def test_nearest_older_same_market_and_manual_scope(client, monkeypatch):
    put("current", "2026-11-01")
    query = {"to": "current", "symbol": "600519"}
    assert client.get("/reports/compare", params=query).json()["before"] is None
    put("previous", "2026-09-01", quarter=True)
    put("wrong", "2026-10-29", market="hk")
    put("newer", "2026-11-02")
    put("other", "2026-08-31", quarter=True, basis="cumulative")
    result = client.get("/reports/compare", params=query).json()
    assert result["before"]["thread_id"] == "previous"
    assert result["rows"][0]["difference"] == "-3.7 个百分点"
    assert result["rows"][0]["before"]["value"] == 0.321
    assert result["rows"][0]["after"]["value"] == 0.284
    row = client.get("/reports/compare", params={**query, "from": "other"}).json()["rows"][0]
    assert row["difference"] is None and row["change"] == "计算口径不同"
    for thread in ("wrong", "newer", "current"):
        assert client.get("/reports/compare", params={**query, "from": thread}).status_code == 404
    put("same", "2026-10-30")
    assert (
        client.get("/reports/compare", params=query).json()["rows"][0]["change"]
        == "重复引用同一期数据"
    )
    put("private", "2026-10-31", public=False)
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    result = client.get("/reports/compare", params=query).json()
    assert result["before"]["thread_id"] == "same"
    assert "private" not in str(result)
    assert client.get("/reports/compare", params={**query, "from": "private"}).status_code == 404


def test_hidden_reports_do_not_displace_visible_candidates(client, monkeypatch):
    put("current", "2026-11-01")
    put("older", "2026-09-01", quarter=True)
    put("personal", "2026-10-01", public=False)
    db = database.get_database()
    with db._get_connection() as conn, conn:
        conn.executemany(
            """INSERT INTO analysis_history (thread_id, symbols, status, result, created_at, updated_at)
               SELECT ?, symbols, status, result, created_at, updated_at FROM analysis_history
               WHERE thread_id='personal'""",
            [(f"local-{i}",) for i in range(200)],
        )
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    result = client.get("/reports/compare?to=current&symbol=600519").json()
    assert result["before"]["thread_id"] == "older"
    assert result["truncated"] is False
