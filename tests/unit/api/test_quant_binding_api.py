import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import quant, quant_binding, quant_plans
from app.config import settings
from app.quant.execution.ledger import QuantLedger
from app.storage import database
from tests.unit.quant.test_paper_backtest_parity import PANEL


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    ledger = QuantLedger(tmp_path / "ledger.db")
    async def loader(**kwargs):
        return PANEL, {"market": "cn", "loaded_symbols": list(PANEL.symbols)}
    app = FastAPI()
    for router in (quant.router, quant_plans.router, quant_binding.router):
        app.include_router(router, prefix="/api/quant")
    app.dependency_overrides[quant.get_quant_ledger] = lambda: ledger
    app.dependency_overrides[quant.get_panel_loader] = lambda: loader
    return TestClient(app)


def test_archived_fixed_run_previews_and_view_only_run_explains_limit(client):
    body = {"symbols": list(PANEL.symbols), "strategies": ["defensive"]}
    for archived in (False, True):
        run = client.post("/api/quant/backtest", json={**body, "export_inputs": archived})
        assert run.status_code == 200, run.text
        experiment = client.get(f'/api/quant/experiments/{run.json()["experiment_id"]}').json()
        assert experiment["view_only"] is not archived
        plan = client.post("/api/quant/plans", json={"name": "test", "source_experiment_id": experiment["id"], "idempotency_key": f"plan-{archived}"}).json()
        response = client.post("/api/quant/paper-previews", json={"plan_id": plan["id"], "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": f"preview-{archived}"})
        assert response.status_code == 200, response.text
        preview = response.json()
        if archived:
            assert preview["recompute"]["same_input"]["status"] == "completed"
        else:
            assert preview["recompute"]["blocking"][0]["detail"] == "仅能查看结果；勾选“保存本次输入”重跑后再用于模拟跟踪"


def test_archive_failure_preserves_reason_and_stays_view_only(client, monkeypatch):
    from app.quant.backtest import walkforward_archive

    monkeypatch.setattr(walkforward_archive, "MAX_RAW_BYTES", 1)
    run = client.post("/api/quant/backtest", json={"symbols": list(PANEL.symbols), "strategies": ["defensive"], "export_inputs": True})
    assert run.status_code == 200
    experiment = client.get(f'/api/quant/experiments/{run.json()["experiment_id"]}').json()
    assert experiment["view_only"]
    assert experiment["inputs"]["archive"] == "not_archived"
    assert experiment["inputs"]["archive_status"] == {"status": "too_large", "reason": "raw_size_limit"}


def test_confirm_retry_persists_one_account_and_reconciles_event(client):
    run = client.post("/api/quant/backtest", json={"symbols": list(PANEL.symbols), "strategies": ["defensive"], "export_inputs": True}).json()
    plan = client.post("/api/quant/plans", json={"name": "test", "source_experiment_id": run["experiment_id"], "idempotency_key": "plan"}).json()
    preview = client.post("/api/quant/paper-previews", json={"plan_id": plan["id"], "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": "preview"}).json()
    body = {"preview_id": preview["preview_id"], "idempotency_key": "confirm", "confirmed": {"plan_version": 1, "recompute_experiment_id": preview["recompute"]["account_conditions"]["experiment_id"], "first_effective_day_unknown": "由下一次例行调仓决定"}}
    first = client.post("/api/quant/paper-bindings", json=body)
    assert first.status_code == 200, first.text
    assert client.post("/api/quant/paper-bindings", json=body).json() == first.json()
    binding = first.json()["binding"]
    assert client.get(f'/api/quant/paper-bindings/{binding["id"]}').json() == first.json()
    assert len(client.get("/api/quant/paper-bindings").json()["items"]) == 1
    with database.get_database()._get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM research_events WHERE kind='paper_bound' AND source='confirm'").fetchone()[0] == 1


def test_shared_workspace_denies_personal_writes(client, monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    result = client.post("/api/quant/paper-previews", json={"plan_id": "x", "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": "x"})
    assert result.status_code == 403
    assert result.json()["detail"]["code"] == "personal_writes_disabled"
    assert client.get("/api/quant/paper-bindings").json() == {"items": []}
