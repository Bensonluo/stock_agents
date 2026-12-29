"""Workbench, inbox and bounded check-round endpoints."""

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.api.routes.digest import weekly_digest
from app.config import settings
from app.services.research.inbox import VISIBLE_TASK, get_inbox_item, list_inbox, sync_inbox
from app.services.research.scheduler import run_round
from app.storage.database import get_database
from app.storage.research_store import (
    replay,
    save_replay,
    stamp,
    transaction,
    uid,
    workspace,
    workspace_context,
)

router = APIRouter()

try:
    from app.services.research import checks
except ImportError:
    checks = None
if checks is not None and sync_inbox not in checks.AFTER_CHECK:
    checks.AFTER_CHECK.append(sync_inbox)


def now():
    return datetime.now(UTC)


class SnoozeInput(BaseModel):
    until: datetime
    expected_version: int | None = None
    idempotency_key: str | None = None


@router.get('/inbox')
def inbox(status: Literal['open', 'snoozed', 'done', 'all'] = 'open',
          kind: Literal['review', 'data_problem', 'manual_due'] | None = None,
          cursor: str | None = None, limit: int = Query(default=20, ge=1, le=50)):
    return list_inbox(now(), status, kind, cursor, limit)


@router.get('/workbench')
def workbench():
    ws = workspace()
    context = workspace_context()
    preview, digest = [], None
    tracked, checked, last, recent, reports = 0, 0, None, [], []
    if ws:
        with get_database()._get_connection() as conn:
            digest = weekly_digest(conn, ws, now(), preview=preview)
            recent = [dict(row) for row in conn.execute("SELECT id,market,symbol FROM research_watch_items WHERE workspace_id=? AND status='active' ORDER BY updated_at DESC LIMIT 3", (ws,))]
            tracked = conn.execute("SELECT COUNT(*) FROM research_watch_items WHERE workspace_id=? AND status='active'", (ws,)).fetchone()[0]
            # Only the items still followed are counted, so a check that ran for an
            # item the reader has since archived cannot read as more than are tracked.
            checked, last = conn.execute("SELECT COUNT(DISTINCT q.watch_item_id),MAX(q.last_success_at) FROM research_check_queue q JOIN research_watch_items w ON w.id=q.watch_item_id AND w.workspace_id=q.workspace_id AND w.status='active' WHERE q.workspace_id=? AND q.last_success_at IS NOT NULL", (ws,)).fetchone()
            from app.analysis.ic import decision_entries

            history = conn.execute("""SELECT DISTINCT h.thread_id,h.created_at,h.symbols,h.result
                FROM analysis_history h JOIN research_watch_items w
                ON w.source_thread_id=h.thread_id AND w.workspace_id=?
                WHERE h.status='completed' ORDER BY h.created_at DESC LIMIT 3""", (ws,)).fetchall()
            for record in history:
                try:
                    symbols = json.loads(record['symbols'])
                    result = json.loads(record['result'] or '{}')
                    decisions = decision_entries(result)
                    symbol, action = (decisions[0][0], decisions[0][1].get('action')) if decisions else (symbols[0] if symbols else None, None)
                    reports.append(dict(thread_id=record['thread_id'], created_at=record['created_at'], symbol=symbol, action=action))
                except (TypeError, ValueError, KeyError):
                    continue
    problems = dict(count=digest['problems'], earliest=digest['earliest']) if digest else dict(count=0, earliest=None)
    return dict(workspace={'mode': context['mode'], 'writable': context['writable']}, empty=tracked == 0 and not preview and not problems['count'], digest=digest,
        tracking=dict(count=tracked, last_successful_check_at=last, checked=checked, total=tracked),
        first_screen=dict(todos=preview, data_problems=problems),
        recent=dict(reports=reports, watch_items=recent), examples=dict(questions=['这家公司的主要风险是什么？', '收入增长来自哪里？', '哪些条件值得复查？'], fictional_example=dict(symbol='示例', title='虚构研究示例', note='仅供说明，不是真实数据')))


@router.post('/inbox/{item_id}/snooze')
def snooze(item_id: str, body: SnoozeInput):
    ws = workspace(True)
    if body.until.tzinfo is None:
        raise HTTPException(422, detail='Timezone required')
    request = {'item_id': item_id, **body.model_dump(mode='json')}
    with transaction() as conn:
        if body.idempotency_key:
            saved = replay(conn, ws, body.idempotency_key, request)
            if saved is not None:
                return saved
        current = conn.execute(f"SELECT version,watch_item_id,target_period,revision,kind,status FROM research_inbox i WHERE id=? AND workspace_id=? AND {VISIBLE_TASK}", (item_id, ws)).fetchone()
        if current is None:
            raise HTTPException(404, detail='Not found')
        if body.expected_version is not None and current['version'] != body.expected_version:
            raise HTTPException(409, detail={'code': 'stale_version', 'latest_version': current['version']})
        if current["status"] == "done":
            raise HTTPException(409, detail={"code": "review_not_open"})
        conn.execute("""UPDATE research_inbox SET status='snoozed',snoozed_until=?,version=version+1
            WHERE workspace_id=? AND id=?""",
            (stamp(body.until), ws, item_id))
        item = get_inbox_item(item_id, now=now(), conn=conn)
        response = {'item': item}
        if body.idempotency_key:
            save_replay(conn, ws, body.idempotency_key, request, response)
        return response


@router.post('/checks/run')
async def trigger_checks():
    workspace(True)
    if not settings.research_check_enabled:
        raise HTTPException(403, detail={'code': 'feature_disabled'})
    if checks is None:
        raise HTTPException(503, detail={'code': 'checks_unavailable'})
    return await run_round(now=now(), check_runner=checks.run_check, round_id=uid())
