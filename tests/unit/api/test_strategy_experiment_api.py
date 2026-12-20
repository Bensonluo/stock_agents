import sqlite3
import threading
from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import automation
from app.api.routes.automation import router
from app.config import settings
from app.quant.backtest.walkforward_archive import export_panel_archive
from app.quant.plans.experiments import store_experiment
from app.services.automation import strategy_experiment
from app.storage.schema_automation import AUTOMATION_SCHEMA_SQL
from app.storage.schema_plans import PLANS_SCHEMA_SQL
from tests.unit.quant.conftest import synthetic_panel


def client():
    app = FastAPI()
    app.include_router(router, prefix="/api/research")
    return TestClient(app)


def test_shared_workspace_refuses_experiment(monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    monkeypatch.setattr(settings, "research_automation_experiment_enabled", True)
    response = client().post("/api/research/automations/strategy-experiment/plan", json={"idea": "idea", "experiment_id": "x", "structured": {}})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "personal_writes_disabled"


def test_disabled_experiment_refuses_plan(monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(settings, "research_automation_experiment_enabled", False)
    response = client().post("/api/research/automations/strategy-experiment/plan", json={"idea": "idea", "experiment_id": "x", "structured": {}})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "feature_disabled"


def test_archived_panel_plan_confirmation_and_run(tmp_path, monkeypatch):
    path = tmp_path / "research.db"
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    with sqlite3.connect(path) as conn:
        conn.executescript(AUTOMATION_SCHEMA_SQL + PLANS_SCHEMA_SQL)
        source = store_experiment(conn, "local", "fixed_combination", {}, {
            "input_archive": export_panel_archive(panel, {}),
            "input_snapshot": {"symbols": list(panel.symbols)},
        }, datetime(2026, 1, 1, tzinfo=UTC))

    @contextmanager
    def transaction():
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            yield conn

    monkeypatch.setattr(automation, "transaction", transaction)
    monkeypatch.setattr(strategy_experiment, "transaction", transaction)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(settings, "research_automation_experiment_enabled", True)
    finished = threading.Event()
    save = automation.Store.save

    def notify(self, run):
        save(self, run)
        if run["status"] in ("completed", "failed", "cancelled", "timed_out"):
            finished.set()

    monkeypatch.setattr(automation.Store, "save", notify)
    api = client()
    response = api.post("/api/research/automations/strategy-experiment/plan", json={
        "idea": "momentum and governance", "experiment_id": source["id"],
        "structured": {"strategy": "mean_reversion", "param_sets": [{}], "held_out_bars": 56},
    })
    assert response.status_code == 200
    plan = response.json()
    body = {"kind": "strategy_experiment", "subject": {"experiment_id": source["id"], "plan": plan},
            "expected_version": 0, "idempotency_key": "synthetic"}
    assert api.post("/api/research/automations", json=body).status_code == 422
    body["subject"].update({"confirmed": True, "qualitative_confirmed": True})
    response = api.post("/api/research/automations", json=body)
    assert response.status_code == 200
    assert finished.wait(20)
    final = api.get("/api/research/automations/" + response.json()["id"]).json()
    assert final["status"] == "completed"
    assert final["result"]["isolated"] is True
    assert final["result"]["candidates"][0]["status"] == "ok"
    assert final["result"]["held_out"]["status"] == "ok"
