"""Workbench and disabled scheduler API checks with synthetic records."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.research_scheduler import router
from app.config import settings
from app.storage import database
from app.storage.research_store import transaction


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'history.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    monkeypatch.setattr(settings, 'research_check_enabled', False)
    database.get_database()
    app = FastAPI()
    app.include_router(router, prefix='/api/research')
    return TestClient(app)


def test_empty_workbench_and_disabled_manual_round(client):
    response = client.get('/api/research/workbench')
    assert response.status_code == 200
    assert response.json()['empty'] is True
    assert response.json()['first_screen']['data_problems'] == {'count': 0, 'earliest': None}
    assert client.post('/api/research/checks/run', json={}).json()['detail']['code'] == 'feature_disabled'


def test_eight_inbox_items_have_five_on_workbench(client):
    from app.services.research.inbox import sync_inbox

    at = datetime(2026, 1, 1, tzinfo=UTC)
    with transaction() as conn:
        for i in range(8):
            conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)',
                         (str(i), 'local', 'US', str(i), 'active', None, at.isoformat(), at.isoformat()))
    for i in range(8):
        check = dict(id=f'c{i}', watch_item_id=str(i), rule_version_id=f'r{i}',
                     target_period='Q1', revision='1', outcome='not_met')
        sync_inbox(check, now=at)
        sync_inbox(check, now=at)
    workbench = client.get('/api/research/workbench').json()
    inbox = client.get('/api/research/inbox').json()
    assert len(workbench['first_screen']['todos']) == 5
    assert len(inbox['items']) == 8
    assert inbox['counts']['open'] == 8


def test_ten_tracked_with_eight_checked(client):
    from app.services.research.inbox import sync_inbox

    at = datetime(2026, 1, 1, tzinfo=UTC)
    now = at.isoformat()
    with transaction() as conn:
        for i in range(10):
            conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)', (str(i), 'local', 'US', str(i), 'active', None, now, now))
            conn.execute("""INSERT INTO research_check_queue
                (id,workspace_id,watch_item_id,rule_version_id,target_period,state,next_due_at,last_success_at)
                VALUES (?,?,?,?,?,'awaiting_data',?,?)""", (str(i), 'local', str(i), str(i), 'Q1', now, now if i < 8 else None))
    for i in (8, 9):
        sync_inbox(dict(id=f'c{i}', watch_item_id=str(i), rule_version_id=str(i),
                        target_period='Q1', outcome='insufficient_data', reason='missing'), now=at)
    data = client.get('/api/research/workbench').json()
    assert data['tracking']['checked'] == 8
    assert data['tracking']['total'] == 10
    assert data['first_screen']['data_problems']['count'] == 2
    assert data['first_screen']['data_problems']['earliest']['kind'] == 'data_problem'


def test_snooze_returns_item_beyond_first_page(client, monkeypatch):
    from app.services.research.inbox import list_inbox, sync_inbox

    at = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr('app.api.routes.research_scheduler.now', lambda: at)
    with transaction() as conn:
        for i in range(55):
            conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)',
                         (str(i), 'local', 'US', str(i), 'active', None, at.isoformat(), at.isoformat()))
    for i in range(55):
        sync_inbox(dict(id=f'c{i}', watch_item_id=str(i), rule_version_id=f'r{i}',
                        target_period='Q', revision='1', outcome='not_met'),
                   now=at + timedelta(minutes=i))
    item = list_inbox(at, limit=100)['items'][-1]
    response = client.post(f"/api/research/inbox/{item['id']}/snooze",
                           json={'until': (at + timedelta(days=1)).isoformat()})
    assert response.status_code == 200
    assert response.json()['item']['id'] == item['id']
    assert response.json()['item']['status'] == 'snoozed'


def test_snooze_risk_reminder_without_watch_item(client, monkeypatch):
    at = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr('app.api.routes.research_scheduler.now', lambda: at)
    with transaction() as conn:
        conn.execute("""INSERT INTO research_inbox
            (id,workspace_id,watch_item_id,rule_version_id,target_period,revision,kind,status,occurred_at,visible_at,payload)
            VALUES ('risk','local',NULL,'limit','','episode','risk_limit','open',?,?,?)""",
            (at.isoformat(), at.isoformat(), '{"title":"risk","positions":[]}'))
    response = client.post('/api/research/inbox/risk/snooze',
                           json={'until': (at + timedelta(days=1)).isoformat()})
    assert response.status_code == 200
    assert response.json()['item']['id'] == 'risk'
    assert response.json()['item']['status'] == 'snoozed'


def test_a_check_of_an_archived_item_is_not_counted(client):
    at = datetime(2026, 1, 1, tzinfo=UTC)
    now = at.isoformat()
    with transaction() as conn:
        for index, status in enumerate(('active', 'active', 'archived')):
            conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)',
                         (str(index), 'local', 'US', str(index), status, None, now, now))
            conn.execute("""INSERT INTO research_check_queue
                (id,workspace_id,watch_item_id,rule_version_id,target_period,state,next_due_at,last_success_at)
                VALUES (?,?,?,?,?,'awaiting_data',?,?)""",
                (str(index), 'local', str(index), str(index), 'Q1', now, now if status == 'archived' else None))
    data = client.get('/api/research/workbench').json()
    assert data['tracking']['checked'] == 0
    assert data['tracking']['total'] == 2
