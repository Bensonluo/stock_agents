"""Plan APIs with an isolated database and synthetic engine responses."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import quant, quant_plans
from app.config import settings
from app.storage import database


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(quant, "panel_fingerprint", lambda panel: "synthetic-fingerprint")
    monkeypatch.setattr(quant, "run_backtest_on_panel", lambda *args, **kwargs: {
        "metrics": {"total_return": 0.1}, "manifest": {"config": {"rebalance_freq": kwargs["rebalance_freq"]}},
    })
    async def loader(**kwargs):
        return SimpleNamespace(market="us", symbols=["AAA"]), {"membership": {"as_of": "2026-01-01"}}
    app = FastAPI()
    app.include_router(quant.router, prefix="/api/quant")
    app.include_router(quant_plans.router, prefix="/api/quant")
    app.dependency_overrides[quant.get_panel_loader] = lambda: loader
    return TestClient(app)


def test_version_run_attaches_only_matching_draft_and_retries_idempotently(client):
    result = client.post('/api/quant/backtest', json={"symbols": ["AAA"], "strategies": ["defensive"]})
    assert result.status_code == 200
    experiment = result.json()["experiment_id"]
    created = client.post('/api/quant/plans', json={"name": "甲", "source_experiment_id": experiment, "idempotency_key": "create"})
    assert created.status_code == 201
    plan = created.json()
    params = {**plan["versions"][0]["params"], "rebalance_freq": "weekly"}
    draft = client.post(f'/api/quant/plans/{plan["id"]}/versions', json={"expected_version": 1, "params": params, "idempotency_key": "version"}).json()
    version = draft["versions"][1]
    assert version["performance"] is None
    request = {**params, "plan_version_id": version["id"], "expected_plan_version": 2, "idempotency_key": "run"}
    invalid = client.post('/api/quant/backtest', json={**request, "rebalance_freq": "daily"})
    assert invalid.status_code == 409
    run = client.post('/api/quant/backtest', json=request)
    assert run.status_code == 200, run.text
    assert client.post('/api/quant/backtest', json=request).json() == run.json()
    latest = client.get(f'/api/quant/plans/{plan["id"]}').json()
    assert latest["versions"][0]["performance"] == {"total_return": "0.1"}
    assert latest["versions"][1]["experiment_id"] == run.json()["experiment_id"]
    assert client.get(f'/api/quant/plans/{plan["id"]}/compare?versions=1,2').json()["differences"]["rebalance_freq"]["after"] == "weekly"
    assert client.post(f'/api/quant/plans/{plan["id"]}/versions', json={"expected_version": 1, "params": params, "idempotency_key": "stale"}).status_code == 409
    replay = client.post('/api/quant/plans', json={"name": "甲", "source_experiment_id": experiment, "idempotency_key": "create"})
    assert replay.json() == plan
    copied = client.post(f'/api/quant/plans/{plan["id"]}/copy', json={"name": "副本", "expected_version": 2, "idempotency_key": "copy"})
    assert copied.status_code == 201
    assert copied.json()["versions"][0]["params"]["rebalance_freq"] == "weekly"
    assert client.post(f'/api/quant/plans/{plan["id"]}/copy', json={"name": "不同", "expected_version": 2, "idempotency_key": "copy"}).status_code == 409


def test_factor_and_walkforward_runs_are_saved_and_candidates_are_drafts(client, monkeypatch):
    monkeypatch.setattr(quant, "evaluate_factors_on_panel", lambda *args, **kwargs: {
        "tearsheets": {"value": {"mean_coverage": 0.9}},
    })
    monkeypatch.setattr(quant, "run_walkforward_on_panel", lambda *args, **kwargs: {
        "oos_metrics": {"total_return": 0.5}, "folds": [{"selected_candidate": "defensive"}],
    })
    factor = client.post("/api/quant/factors/evaluate", json={"symbols": ["AAA"], "factors": ["value"]})
    walk = client.post("/api/quant/walkforward", json={"symbols": ["AAA"], "candidates": ["defensive"]})
    assert factor.status_code == walk.status_code == 200
    for response, kind in [(factor, "factor"), (walk, "walk_forward")]:
        experiment = client.get(f'/api/quant/experiments/{response.json()["experiment_id"]}').json()
        assert experiment["kind"] == kind
        assert experiment["inputs"]["panel_fingerprint"] == "synthetic-fingerprint"
        assert experiment["view_only"] is True
    missing = client.post("/api/quant/plans", json={"name": "候选", "source_experiment_id": walk.json()["experiment_id"], "idempotency_key": "missing"})
    assert missing.status_code == 422
    created = client.post("/api/quant/plans", json={"name": "候选", "source_experiment_id": walk.json()["experiment_id"], "candidate": "defensive", "idempotency_key": "candidate"})
    assert created.status_code == 201
    assert created.json()["versions"][0]["performance"] is None
    assert "results_summary" not in created.json()["versions"][0]["source"]
    factor_plan = client.post("/api/quant/plans", json={"name": "因子", "source_experiment_id": factor.json()["experiment_id"], "candidate": "value", "idempotency_key": "factor"})
    assert factor_plan.status_code == 201
    assert factor_plan.json()["versions"][0]["params"]["factor_rule"] == "value"
    assert factor_plan.json()["versions"][0]["performance"] is None


def test_synthetic_engine_result_is_stored_with_its_actual_constituents(client, monkeypatch):
    from app.quant.backtest.walkforward_snapshot import panel_fingerprint
    from app.quant.service import run_backtest_on_panel
    from tests.unit.quant.conftest import synthetic_panel

    panel = synthetic_panel(end="2026-01-30", n_bars=80)
    async def loader(**kwargs):
        return panel, {"market": panel.market, "loaded_symbols": list(panel.symbols)}
    client.app.dependency_overrides[quant.get_panel_loader] = lambda: loader
    monkeypatch.setattr(quant, "run_backtest_on_panel", run_backtest_on_panel)
    monkeypatch.setattr(quant, "panel_fingerprint", panel_fingerprint)
    response = client.post("/api/quant/backtest", json={"symbols": list(panel.symbols), "strategies": ["defensive"]})
    assert response.status_code == 200, response.text
    experiment = client.get(f'/api/quant/experiments/{response.json()["experiment_id"]}').json()
    assert experiment["constituents"] == list(panel.symbols)
    assert experiment["inputs"]["panel_fingerprint"] == panel_fingerprint(panel)
    assert experiment["results_summary"]["total_return"] == str(response.json()["metrics"]["total_return"])


def test_shared_workspace_disables_plan_writes_and_hides_records(client, monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert client.get('/api/quant/plans').json() == {"items": []}
    response = client.post('/api/quant/plans', json={"name": "甲", "source_experiment_id": "x", "idempotency_key": "x"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "personal_writes_disabled"
