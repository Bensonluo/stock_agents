from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import research
from app.config import settings
from app.services.research import providers
from app.storage import database


def test_recheck_reports_missing_provider_and_rejects_paused_item(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(research, "now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(providers, "REGISTRY", {})
    app = FastAPI()
    app.include_router(research.router, prefix="/api/research")
    client = TestClient(app)
    created = client.post("/api/research/watch-items", json={"market": "CN", "symbol": "600000", "statement": "reason", "idempotency_key": "one", "rule": {"kind": "metric", "metric": "unknown", "operator": ">=", "threshold": "0.3"}}).json()
    item = created["watch_item"]["id"]
    response = client.post(f"/api/research/watch-items/{item}/recheck")
    assert response.json()["checks"][0]["reason"] == "provider_not_registered"
    client.post(f"/api/research/watch-items/{item}/status", json={"status": "paused"})
    assert client.post(f"/api/research/watch-items/{item}/recheck").status_code == 409
