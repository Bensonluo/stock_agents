"""Lease-based, bounded research check rounds."""

import asyncio
import inspect
from datetime import UTC, datetime, timedelta

from app.config import settings
from app.storage.research_store import encode, stamp, transaction, uid, workspace


def enqueue_missing(now):
    ws = workspace()
    if ws is None:
        return
    with transaction() as conn:
        rows = conn.execute("""SELECT r.* FROM research_rule_versions r
            JOIN research_watch_items w ON w.id=r.watch_item_id AND w.workspace_id=r.workspace_id
            WHERE r.workspace_id=? AND r.effective_to IS NULL AND r.paused=0 AND w.status='active'""", (ws,)).fetchall()
        for r in rows:
            conn.execute("""INSERT INTO research_check_queue
                (id,workspace_id,watch_item_id,rule_version_id,target_period,state,next_due_at)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(workspace_id,watch_item_id,target_period) DO UPDATE SET
                rule_version_id=excluded.rule_version_id, state=excluded.state,
                next_due_at=excluded.next_due_at, attempts=0, lease_owner=NULL, lease_until=NULL, correction_until=NULL, last_error=NULL, last_success_at=NULL
                WHERE research_check_queue.rule_version_id!=excluded.rule_version_id""", (uid(), ws, r['watch_item_id'], r['id'], r['target_period'] or '',
                'manual' if r['kind'] == 'manual' else 'waiting_disclosure', stamp(now)))
            if r['kind'] == 'manual' and r['deadline_at'] and datetime.fromisoformat(r['deadline_at']) <= now:
                if conn.execute("SELECT 1 FROM research_inbox WHERE workspace_id=? AND rule_version_id=? AND kind='manual_due'", (ws, r['id'])).fetchone():
                    continue
                deadline = stamp(datetime.fromisoformat(r['deadline_at']))
                payload = encode({'outcome': 'manual_due', 'reason': r['note']})
                conn.execute("""INSERT OR IGNORE INTO research_inbox
                    (id,workspace_id,watch_item_id,rule_version_id,target_period,revision,kind,
                    status,occurred_at,visible_at,payload)
                    VALUES (?,?,?,?,?,?,'manual_due','open',?,?,?)""",
                    (uid(), ws, r['watch_item_id'], r['id'], r['target_period'] or '',
                     f"manual:{r['id']}:{deadline}", deadline, deadline, payload))


async def run_round(*, now, check_runner, round_id, budget=None):
    ws = workspace(True)
    budget = budget or {}
    cap = max(1, int(budget.get('max_items', settings.research_check_batch_size)))
    concurrency = max(1, int(budget.get('provider_concurrency', settings.research_check_provider_concurrency)))
    retries = max(0, int(budget.get('extra_retries', settings.research_check_extra_retries)))
    report = dict(started_at=stamp(now), finished_at=stamp(now), claimed=0, succeeded=0,
                  retried=0, exhausted=0, deduplicated=0, skipped_paused=0, model_calls=0,
                  failures=[], budget=dict(max_items=cap, provider_concurrency=concurrency, extra_retries=retries))
    enqueue_missing(now)
    with transaction() as conn:
        conn.execute("""UPDATE research_check_queue SET state='manual' WHERE workspace_id=?
            AND state='watching_corrections' AND correction_until<=?""", (ws, stamp(now)))
        rows = conn.execute("""SELECT q.* FROM research_check_queue q JOIN research_watch_items w
            ON w.id=q.watch_item_id AND w.workspace_id=q.workspace_id JOIN research_rule_versions r
            ON r.id=q.rule_version_id AND r.workspace_id=q.workspace_id
            WHERE q.workspace_id=? AND q.state!='manual' AND q.next_due_at<=?
            AND (q.lease_until IS NULL OR q.lease_until<=?) AND w.status='active'
            AND r.paused=0 AND r.effective_to IS NULL ORDER BY q.next_due_at,q.id LIMIT ?""",
            (ws, stamp(now), stamp(now), cap)).fetchall()
        for row in rows:
            conn.execute('UPDATE research_check_queue SET lease_owner=?,lease_until=? WHERE id=?',
                         (round_id, stamp(now + timedelta(minutes=settings.research_check_lease_minutes)), row['id']))
    report['claimed'] = len(rows)
    semaphore = asyncio.Semaphore(concurrency)

    async def process(row):
        async with semaphore:
            error = None
            try:
                def guard(conn):
                    lease = conn.execute("SELECT lease_owner FROM research_check_queue WHERE id=?", (row['id'],)).fetchone()
                    if lease is None or lease['lease_owner'] != round_id:
                        raise RuntimeError('lease_lost')

                kwargs = {'now': now}
                if 'guard' in inspect.signature(check_runner).parameters:
                    kwargs['guard'] = guard
                if inspect.iscoroutinefunction(check_runner):
                    result = await check_runner(row['rule_version_id'], **kwargs)
                else:
                    result = await asyncio.to_thread(check_runner, row['rule_version_id'], **kwargs)
                    if inspect.isawaitable(result):
                        result = await result
                if hasattr(result, 'model_dump'):
                    result = result.model_dump()
                outcome = result.get('outcome')
                if result.get('deduplicated'):
                    report['deduplicated'] += 1
            except Exception as exc:
                error = type(exc).__name__
                outcome = 'insufficient_data'
            with transaction() as conn:
                current = conn.execute("""SELECT q.*,w.status,r.paused,r.effective_to FROM research_check_queue q
                    LEFT JOIN research_watch_items w ON w.id=q.watch_item_id AND w.workspace_id=q.workspace_id
                    LEFT JOIN research_rule_versions r ON r.id=q.rule_version_id AND r.workspace_id=q.workspace_id
                    WHERE q.id=? AND q.lease_owner=?""", (row['id'], round_id)).fetchone()
                if current is None:
                    return
                if current['status'] != 'active' or current['paused'] or current['effective_to']:
                    conn.execute('UPDATE research_check_queue SET lease_owner=NULL,lease_until=NULL WHERE id=?', (row['id'],))
                    report['skipped_paused'] += 1
                    return
                attempts = current['attempts'] + 1
                correction_until = current['correction_until']
                if outcome in ('insufficient_data', 'basis_conflict') or error:
                    if error:
                        from app.services.research.inbox import sync_inbox

                        sync_inbox(dict(id=None, workspace_id=ws, watch_item_id=row['watch_item_id'],
                                        rule_version_id=row['rule_version_id'], target_period=row['target_period'],
                                        outcome='insufficient_data', reason=error), now=now, conn=conn)
                    report['failures'].append(dict(watch_item_id=row['watch_item_id'], code=error or outcome))
                    if attempts <= retries:
                        state, delay = 'awaiting_data', (30 if attempts == 1 else 120)
                        report['retried'] += 1
                    else:
                        state, delay = 'manual', 0
                        report['exhausted'] += 1
                elif outcome == 'waiting_disclosure':
                    state, delay, attempts = 'waiting_disclosure', 1440, 0
                    report['succeeded'] += 1
                else:
                    correction_until = correction_until or stamp(now + timedelta(days=settings.research_correction_watch_days))
                    state = 'manual' if stamp(now) >= correction_until else 'watching_corrections'
                    delay, attempts = 1440, 0
                    report['succeeded'] += 1
                failure = error or (outcome if outcome in ('insufficient_data', 'basis_conflict') else None)
                conn.execute("""UPDATE research_check_queue SET state=?,next_due_at=?,lease_owner=NULL,
                    lease_until=NULL,attempts=?,last_attempt_at=?,last_success_at=CASE WHEN ? IS NULL
                    THEN ? ELSE last_success_at END,last_error=?,correction_until=? WHERE id=?""",
                    (state, stamp(now + timedelta(minutes=delay)), attempts, stamp(now), failure,
                     stamp(now), failure, correction_until, row['id']))
    await asyncio.gather(*(process(row) for row in rows))
    return report


async def scheduler_loop(*, stop_event, clock=lambda: datetime.now(UTC)):
    from app.services.research.checks import run_check

    while not stop_event.is_set():
        now = clock()
        if workspace() is not None:
            report = await run_round(now=now, check_runner=run_check, round_id=uid())
            if report['claimed'] >= settings.research_check_batch_size:
                continue
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(1, settings.research_check_interval_minutes * 60))
        except TimeoutError:
            pass
