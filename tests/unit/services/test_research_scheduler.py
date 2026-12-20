"""Offline scheduler lease and retry cases."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.config import settings
from app.services.research.scheduler import enqueue_missing, run_round
from app.storage import database
from app.storage.research_store import transaction


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'history.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    database.get_database()
    return datetime(2026, 1, 1, tzinfo=UTC)


def seed(now, count):
    with transaction() as conn:
        for i in range(count):
            wid, rid = f'w{i:03}', f'r{i:03}'
            conn.execute('INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)', (wid, 'local', 'US', wid, 'active', None, now.isoformat(), now.isoformat()))
            conn.execute("""INSERT INTO research_rule_versions
              (id,workspace_id,watch_item_id,thesis_version_id,version,kind,target_period,effective_from,created_at)
              VALUES (?,?,?,?,1,'metric','2026Q1',?,?)""", (rid, 'local', wid, 't', now.isoformat(), now.isoformat()))


@pytest.mark.asyncio
async def test_shared_workspace_rejects_check_round(monkeypatch):
    monkeypatch.setattr(settings, 'research_workspace_mode', 'shared')
    with pytest.raises(HTTPException) as error:
        await run_round(now=datetime(2026, 1, 1, tzinfo=UTC), check_runner=lambda *a, **k: {}, round_id='test')
    assert error.value.detail == {'code': 'personal_writes_disabled'}


@pytest.mark.asyncio
async def test_120_due_checks_get_first_claim_in_three_rounds(store):
    seed(store, 120)
    calls = []
    def runner(rule_id, *, now):
        calls.append(rule_id)
        return {'outcome': 'insufficient_data' if len(calls) <= 5 else 'waiting_disclosure'}
    for i in range(3):
        report = await run_round(now=store, check_runner=runner, round_id=str(i))
        assert report['model_calls'] == 0
    assert len(set(calls)) == 120


@pytest.mark.asyncio
async def test_retry_budget_and_expired_lease(store):
    seed(store, 1)
    enqueue_missing(store)
    with transaction() as conn:
        conn.execute("UPDATE research_check_queue SET lease_owner='old',lease_until=?", ((store - timedelta(seconds=1)).isoformat(),))
    def failed(rule_id, *, now):
        return {'outcome': 'insufficient_data'}
    reports = []
    for minutes in (0, 30, 150):
        reports.append(await run_round(now=store + timedelta(minutes=minutes), check_runner=failed, round_id=str(minutes)))
    assert [r['retried'] for r in reports] == [1, 1, 0]
    assert reports[-1]['exhausted'] == 1


@pytest.mark.asyncio
async def test_concurrent_rounds_do_not_claim_same_rule(store):
    seed(store, 1)
    started, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def runner(rule_id, *, now):
        calls.append(rule_id)
        started.set()
        await release.wait()
        return {'outcome': 'met'}

    first = asyncio.create_task(run_round(now=store, check_runner=runner, round_id='first'))
    await started.wait()
    second = await run_round(now=store, check_runner=runner, round_id='second')
    release.set()
    await first
    assert second['claimed'] == 0
    assert calls == ['r000']


@pytest.mark.asyncio
async def test_pause_during_fetch_skips_queue_write(store):
    seed(store, 1)

    async def runner(rule_id, *, now):
        with transaction() as conn:
            conn.execute("UPDATE research_watch_items SET status='paused' WHERE id='w000'")
        return {'outcome': 'met'}

    report = await run_round(now=store, check_runner=runner, round_id='pause')
    assert report['skipped_paused'] == 1


@pytest.mark.asyncio
async def test_completed_check_stops_correction_checks_after_30_days(store):
    seed(store, 1)
    calls = []

    def runner(rule_id, *, now):
        calls.append(now)
        return {'outcome': 'met'}

    await run_round(now=store, check_runner=runner, round_id='first')
    result = await run_round(now=store + timedelta(days=30), check_runner=runner, round_id='later')
    assert result['claimed'] == 0
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_real_check_records_missing_provider_and_inbox(store):
    from app.api.routes import research_scheduler  # noqa: F401
    from app.services.research.checks import run_check

    seed(store, 1)
    report = await run_round(now=store, check_runner=run_check, round_id='real')
    assert report['retried'] == 1
    with transaction() as conn:
        assert conn.execute('SELECT COUNT(*) FROM research_check_results').fetchone()[0] == 1
        assert conn.execute('SELECT COUNT(*) FROM research_inbox').fetchone()[0] == 1


@pytest.mark.asyncio
async def test_missing_data_can_recover_on_same_day(store):
    seed(store, 1)
    outcomes = iter(['insufficient_data', 'met'])

    def runner(rule_id, *, now):
        return {'outcome': next(outcomes)}

    first = await run_round(now=store, check_runner=runner, round_id='first')
    second = await run_round(now=store + timedelta(minutes=30), check_runner=runner, round_id='second')
    assert first['retried'] == 1
    assert second['succeeded'] == 1
