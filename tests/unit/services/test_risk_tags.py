from datetime import UTC, datetime

from app.config import settings
from app.services.research import records, risk_tags
from app.storage import database, portfolio_store


def test_confirmed_theses_count_each_holding_once(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'risk.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    now = datetime(2026, 1, 1, tzinfo=UTC)
    book = portfolio_store.create({'name': 'x', 'market': 'us', 'currency': 'USD', 'idempotency_key': 'p'}, now)
    portfolio_store.put_positions(book['id'], {'positions': [{'symbol': 'A', 'weight': '0.4'}], 'expected_version': 1, 'idempotency_key': 'positions'}, now)
    theses = []
    for i in range(2):
        item = records.create_watch({'market': 'us', 'symbol': 'A', 'statement': f'reason {i}', 'idempotency_key': str(i)}, now)
        theses.append(item['thesis']['id'])
        risk_tags.put_tag(theses[-1], {'tag': 'demand', 'label': 'Demand', 'confirmed': i == 0}, now=now)
    assert len(risk_tags.shared_risks(book['id'], now=now)[0]['positions'][0]['theses']) == 1
    risk_tags.put_tag(theses[1], {'tag': 'demand', 'label': 'Demand', 'confirmed': True, 'expected_version': 1}, now=now)
    group = risk_tags.shared_risks(book['id'], now=now)[0]
    assert group['total_weight'] == '0.4'
    assert len(group['positions'][0]['theses']) == 2
    monkeypatch.setattr(settings, 'research_workspace_mode', 'shared')
    assert risk_tags.shared_risks(book['id'], now=now) == []
