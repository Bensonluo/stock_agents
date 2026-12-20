from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import research_risk
from app.config import settings
from app.storage import database, portfolio_store


def test_versions_and_shared_workspace_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'risk.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    now = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(research_risk, 'now', lambda: now)
    book = portfolio_store.create({'name': 'x', 'market': 'us', 'currency': 'USD', 'idempotency_key': 'p'}, now)
    app = FastAPI()
    app.include_router(research_risk.router, prefix='/api/research')
    c = TestClient(app)
    body = {'portfolio_id': book['id'], 'metric': 'max_single_weight', 'scope': None, 'threshold': '0.2'}
    item = c.post('/api/research/risk-limits', json=body).json()
    path = '/api/research/risk-limits/' + item['id']
    assert c.put(path, json={'threshold': '0.3', 'expected_version': 1}).status_code == 200
    assert c.put(path, json={'threshold': '0.4', 'expected_version': 1}).json()['detail']['latest']['version'] == 2
    monkeypatch.setattr(settings, 'research_workspace_mode', 'shared')
    assert c.get('/api/research/risk-limits', params={'portfolio_id': book['id']}).json() == {'items': []}
    assert c.post('/api/research/risk-limits', json=body).json()['detail']['code'] == 'personal_writes_disabled'
