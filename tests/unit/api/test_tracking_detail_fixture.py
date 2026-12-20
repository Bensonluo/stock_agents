import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import quant, research
from app.config import settings
from app.services.portfolio import service as portfolio
from app.services.research import providers
from app.storage import database
from scripts.acceptance.serve_research_samples import seed


def test_tracking_detail_fixture_matches_seeded_api(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(providers, "REGISTRY", providers.REGISTRY.copy())
    monkeypatch.setattr(portfolio, "provider", portfolio.provider)
    monkeypatch.setattr(quant, "_LEDGER_SINGLETON", quant._LEDGER_SINGLETON)
    manifest = seed()
    app = FastAPI()
    app.include_router(research.router, prefix="/api/research")
    response = TestClient(app).get(f"/api/research/watch-items/{manifest['watch_item_id']}")
    assert response.status_code == 200
    live = response.json()
    fixture_path = Path(__file__).resolve().parents[3] / "frontend/src/components/tracking/fixtures/tracking-detail-q3.json"
    fixture = json.loads(fixture_path.read_text())
    assert set(live) == set(fixture)
    live_check = next(c for c in live["checks"] if c["target_period"] == "2026Q3")
    fixture_check = next(c for c in fixture["checks"] if c["target_period"] == "2026Q3")
    keys = ("value", "previous_quarter_difference", "previous_quarter", "previous_quarter_unavailable", "period", "disclosed_at")
    # IDs and other timestamps vary between seeded workspaces.
    assert {key: live_check["evidence"][key] for key in keys} == {
        key: fixture_check["evidence"][key] for key in keys
    }
