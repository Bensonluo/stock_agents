"""Offline inbox projection and shared-workspace isolation."""
from datetime import UTC, datetime, timedelta

import pytest

from app.api.routes.research_scheduler import SnoozeInput, snooze
from app.config import settings
from app.services.research.inbox import data_problem_summary, get_inbox_item, list_inbox, sync_inbox
from app.storage import database
from app.storage.research_store import transaction


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'history.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    database.get_database()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with transaction() as conn:
        conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)', ('w', 'local', 'US', 'ABC', 'active', None, now.isoformat(), now.isoformat()))
    return now


def test_problem_summary_and_status_sync(store):
    assert data_problem_summary(store) == {'count': 0, 'earliest': None}
    for i in range(3):
        sync_inbox(dict(id=f'c{i}', watch_item_id='w', rule_version_id=f'r{i}',
                        target_period=f'Q{i}', revision='1', outcome='insufficient_data'),
                   now=store + timedelta(days=i))
    listing = list_inbox(store + timedelta(days=3), kind='data_problem', limit=100)
    summary = data_problem_summary(store + timedelta(days=3))
    assert summary['count'] == listing['counts']['data_problems'] == 3
    assert summary['earliest'] == min(listing['items'], key=lambda item: item['occurred_at'])
    item = summary['earliest']
    with transaction() as conn:
        conn.execute("UPDATE research_inbox SET status='snoozed',snoozed_until=? WHERE id=?",
                     ((store + timedelta(days=4)).isoformat(), item['id']))
    assert data_problem_summary(store + timedelta(days=3))['count'] == 2
    assert get_inbox_item(item['id'], now=store + timedelta(days=4))['status'] == 'open'
    assert data_problem_summary(store + timedelta(days=4))['count'] == 3


def test_shared_workspace_inbox_is_empty(monkeypatch):
    monkeypatch.setattr(settings, 'research_workspace_mode', 'shared')
    result = list_inbox(datetime(2026, 1, 1, tzinfo=UTC))
    assert result['items'] == []
    assert result['counts'] == {'open': 0, 'snoozed': 0, 'done': 0, 'data_problems': 0}


def test_duplicate_and_correction_preserve_original(store):
    first = dict(id='c1', watch_item_id='w', rule_version_id='r', target_period='2025Q4', revision='1', outcome='not_met')
    sync_inbox(first, now=store)
    sync_inbox(first, now=store)
    corrected = {**first, 'id': 'c2', 'revision': '2', 'outcome': 'met'}
    sync_inbox(corrected, now=store + timedelta(days=7))
    sync_inbox(corrected, now=store + timedelta(days=7))
    sync_inbox(first, now=store + timedelta(days=7))
    listing = list_inbox(store + timedelta(days=7), 'all')
    assert len(listing['items']) == 2
    assert listing['counts']['open'] == 1
    assert listing['counts']['done'] == 1


def test_correction_without_outcome_change_updates_existing_item(store):
    first = dict(id='c1', watch_item_id='w', rule_version_id='r', target_period='Q', revision='1',
                 outcome='met', evidence={'value': '0.30'}, difference='0.00')
    sync_inbox(first, now=store)
    corrected = {**first, 'id': 'c2', 'revision': '2', 'evidence': {'value': '0.31'}, 'difference': '0.01'}
    sync_inbox(corrected, now=store + timedelta(days=7))
    result = list_inbox(store + timedelta(days=7), 'all')
    assert len(result['items']) == 1
    assert result['items'][0]['conditions'][0]['value'] == '0.31'
    assert result['items'][0]['conditions'][0]['difference'] == '0.01'


def test_snooze_hides_until_due_and_replays(store, monkeypatch):
    monkeypatch.setattr('app.api.routes.research_scheduler.now', lambda: store)
    check = dict(id='c1', watch_item_id='w', rule_version_id='r', target_period='2025Q4', revision='1', outcome='not_met')
    sync_inbox(check, now=store)
    item = list_inbox(store)['items'][0]
    body = SnoozeInput(until=store + timedelta(days=1), expected_version=1, idempotency_key='s1')
    response = snooze(item['id'], body)
    assert snooze(item['id'], body) == response
    assert not list_inbox(store)['items']
    assert list_inbox(store + timedelta(days=1))['items'][0]['id'] == item['id']


def test_review_deferred_from_its_page_reads_snoozed_in_the_inbox(store):
    check = dict(id='c1', watch_item_id='w', rule_version_id='r', target_period='2025Q4', revision='1', outcome='not_met')
    sync_inbox(check, now=store)
    until = store + timedelta(days=3)
    # What the review page's resolve route writes: a note first, then the deferral.
    with transaction() as conn:
        conn.execute('INSERT INTO research_review_events VALUES (?,?,?,?,?,?,?,?,?)',
                     ('rv0', 'local', 'c1', 'note', 'reading the filings', 1,
                      store.isoformat(), store.isoformat(), None))
        conn.execute('INSERT INTO research_review_events VALUES (?,?,?,?,?,?,?,?,?)',
                     ('rv1', 'local', 'c1', 'snooze', 'wait for the annual report', 1,
                      (store + timedelta(hours=1)).isoformat(), (store + timedelta(hours=1)).isoformat(),
                      until.isoformat()))
    assert list_inbox(store + timedelta(days=1))['items'] == []
    deferred = list_inbox(store + timedelta(days=1), 'all')
    assert deferred['counts'] == {'open': 0, 'snoozed': 1, 'done': 0, 'data_problems': 0}
    assert deferred['items'][0]['snoozed_until'] == until.isoformat()
    # The deferral over, the review waits again.
    assert [item['id'] for item in list_inbox(until)['items']] == [deferred['items'][0]['id']]

def test_snooze_rejects_stale_version_and_changed_replay(store, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr('app.api.routes.research_scheduler.now', lambda: store)
    check = dict(id='c1', watch_item_id='w', rule_version_id='r', target_period='Q', revision='1', outcome='not_met')
    sync_inbox(check, now=store)
    item = list_inbox(store)['items'][0]
    body = SnoozeInput(until=store + timedelta(days=1), expected_version=1, idempotency_key='key')
    snooze(item['id'], body)
    with pytest.raises(HTTPException) as conflict:
        snooze(item['id'], SnoozeInput(until=store + timedelta(days=2), expected_version=1, idempotency_key='key'))
    assert conflict.value.status_code == 409
    with pytest.raises(HTTPException) as stale:
        snooze(item['id'], SnoozeInput(until=store + timedelta(days=2), expected_version=1, idempotency_key='other'))
    assert stale.value.detail['latest_version'] == 2
