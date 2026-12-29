"""Transactional inbox projection of research check results."""

import json
from contextlib import nullcontext

from app.storage.research_store import encode, stamp, transaction, uid, workspace

# Completed receipts are history. Inactive or superseded work must not remain
# actionable, but pausing a watch must preserve the original deferral on resume.
VISIBLE_TASK = """(i.status='done' OR (
    NOT EXISTS (SELECT 1 FROM research_watch_items w0 WHERE w0.workspace_id=i.workspace_id
                AND w0.id=i.watch_item_id AND w0.status!='active')
    AND NOT EXISTS (SELECT 1 FROM research_rule_versions r0 WHERE r0.workspace_id=i.workspace_id
                AND r0.id=i.rule_version_id AND r0.paused=1)
    AND NOT EXISTS (SELECT 1 FROM research_check_results c0 WHERE c0.workspace_id=i.workspace_id
                AND c0.id=i.check_id AND c0.superseded_by IS NOT NULL)
))"""


def sync_inbox(check, *, now, conn=None):
    if hasattr(check, 'model_dump'):
        check = check.model_dump()
    if conn is None:
        with transaction() as tx:
            return sync_inbox(check, now=now, conn=tx)
    ws = check.get('workspace_id') or workspace()
    outcome = check.get('outcome')
    if not ws or check.get('superseded_by') or outcome not in ('met', 'not_met', 'insufficient_data', 'basis_conflict'):
        return
    kind = 'data_problem' if outcome in ('insufficient_data', 'basis_conflict') else 'review'
    rule_id, period = check['rule_version_id'], check.get('target_period') or ''
    revision = str(check.get('revision') or check.get('id'))
    if kind == "review":
        conn.execute("""UPDATE research_inbox SET status='done',version=version+1
            WHERE workspace_id=? AND watch_item_id=? AND rule_version_id=?
            AND target_period IN (?, '') AND kind='data_problem' AND status!='done'""",
            (ws, check['watch_item_id'], rule_id, period))
    duplicate = conn.execute("""SELECT id, check_id FROM research_inbox WHERE workspace_id=? AND watch_item_id=?
        AND target_period=? AND revision=? AND kind=? AND rule_version_id=?""", (ws, check['watch_item_id'], period, revision, kind, rule_id)).fetchone()
    if duplicate and duplicate['check_id'] == check['id']:
        return
    previous = conn.execute("""SELECT * FROM research_inbox WHERE workspace_id=? AND watch_item_id=?
        AND target_period=? AND kind=? AND rule_version_id=? ORDER BY occurred_at DESC,rowid DESC LIMIT 1""", (ws, check['watch_item_id'], period, kind, rule_id)).fetchone()
    rule = conn.execute(
        "SELECT metric,operator,threshold,version,unit FROM research_rule_versions WHERE workspace_id=? AND id=?",
        (ws, rule_id)
    ).fetchone()
    payload = encode({**check, "rule": dict(rule) if rule else None})
    if previous and (json.loads(previous['payload']).get('outcome') == outcome or kind == 'data_problem'):
        if kind == 'review' and previous['status'] == 'done':
            # Carry the original receipt, without inserting a duplicate review event.
            receipt = json.loads(previous['payload']).get('review')
            if not receipt:
                old = conn.execute("SELECT * FROM research_review_events WHERE workspace_id=? AND check_id=? AND action IN ('maintain','revise','end') ORDER BY created_at DESC LIMIT 1", (ws, previous['check_id'])).fetchone()
                if old:
                    receipt = {key: old[key] for key in ('id','check_id','created_at','reason','action')}
            if receipt:
                payload = encode({**json.loads(payload), 'review': receipt})
        if kind == 'data_problem' and previous['status'] == 'done':
            conn.execute("UPDATE research_inbox SET status='open',occurred_at=?,visible_at=?,snoozed_until=NULL WHERE id=?", (stamp(now),stamp(now),previous["id"]))
        conn.execute('UPDATE research_inbox SET payload=?,check_id=?,revision=?,version=version+1 WHERE id=?', (payload, check['id'], revision, previous['id']))
        return
    if kind == 'review' and previous:
        conn.execute("UPDATE research_inbox SET status='done',version=version+1 WHERE id=?", (previous['id'],))
    conn.execute("""INSERT OR IGNORE INTO research_inbox
        (id,workspace_id,watch_item_id,rule_version_id,target_period,revision,kind,status,
        occurred_at,visible_at,check_id,previous_id,payload) VALUES (?,?,?,?,?,?,?,'open',?,?,?,?,?)""",
        (uid(), ws, check['watch_item_id'], rule_id, period, revision, kind, stamp(now), stamp(now),
         check['id'], previous['id'] if previous else None, payload))


def _sync_status(conn, ws, now):
    conn.execute("UPDATE research_inbox SET status='open',snoozed_until=NULL WHERE workspace_id=? AND status='snoozed' AND snoozed_until<=?", (ws, stamp(now)))
    # Review page events and inbox deferrals share the same status.
    conn.execute("""UPDATE research_inbox SET status='snoozed', snoozed_until=(SELECT e.snooze_until FROM research_review_events e
        WHERE e.workspace_id=research_inbox.workspace_id AND e.check_id=research_inbox.check_id
        ORDER BY e.created_at DESC,e.rowid DESC LIMIT 1)
        WHERE workspace_id=? AND kind='review' AND status!='done' AND EXISTS (SELECT 1 FROM research_review_events e
        WHERE e.workspace_id=research_inbox.workspace_id AND e.check_id=research_inbox.check_id AND e.action='snooze'
        AND e.snooze_until>? AND NOT EXISTS (SELECT 1 FROM research_review_events later
        WHERE later.workspace_id=e.workspace_id AND later.check_id=e.check_id
        AND (later.created_at>e.created_at OR (later.created_at=e.created_at AND later.rowid>e.rowid))))""",
        (ws, stamp(now)))
    conn.execute("""UPDATE research_inbox SET status='done' WHERE workspace_id=? AND kind='review'
        AND status!='done' AND EXISTS (SELECT 1 FROM research_review_events e
        WHERE e.workspace_id=research_inbox.workspace_id AND e.check_id=research_inbox.check_id
        AND e.action IN ('maintain','revise','end'))""", (ws,))


def allowed_actions(row, outcome):
    if row['status'] == 'done':
        return []
    if row['kind'] == 'data_problem':
        return ['snooze', 'recheck']
    if row['kind'] == 'manual_due':
        return ['snooze', 'complete']
    if outcome == 'met':
        return ['snooze', 'confirm']
    return ['snooze', 'note', 'maintain', 'revise', 'end']


def watch_tasks(conn, ws, watch_id):
    rows = conn.execute(f"""SELECT i.*,w.symbol,w.market FROM research_inbox i
        JOIN research_watch_items w ON w.id=i.watch_item_id AND w.workspace_id=i.workspace_id
        WHERE i.workspace_id=? AND i.watch_item_id=? AND i.kind IN ('review','manual_due','data_problem') AND {VISIBLE_TASK}
        ORDER BY i.status='open' DESC, i.occurred_at DESC, i.rowid DESC LIMIT 100""", (ws, watch_id))
    return [c for item in _shape_rows(rows) for c in item["conditions"]]


def _shape_rows(rows):
    grouped = {}
    for row in rows:
        data = json.loads(row['payload'])
        if row['kind'] not in ('review', 'data_problem', 'manual_due'):
            grouped[(row['id'],)] = dict(
                id=row['id'], kind=row['kind'], status=row['status'], rank=2,
                group_key=row['id'], watch_item_id=row['watch_item_id'], market=row['market'],
                symbol=row['symbol'], title=data.get('title', ''), summary=data.get('summary', ''),
                occurred_at=row['occurred_at'], visible_at=row['visible_at'],
                snoozed_until=row['snoozed_until'], affected_count=len(data.get('positions', [])),
                check_id=row['check_id'], review_id=None, conditions=[], data_problem=None,
                actions=data.get('actions', []), version=row['version'], evidence=data,
            )
            continue
        outcome = data.get('outcome')
        rank = 1 if row['previous_id'] and row['kind'] == 'review' else 2 if outcome == 'not_met' else 3 if row['kind'] == 'manual_due' else 4
        group_key = f"{row['watch_item_id']}:{row['target_period']}:{row['revision']}"
        condition = dict(id=row['id'], version=row['version'], check_id=row['check_id'],
                         revision=row['revision'], kind=row['kind'], status=row['status'],
                         actions=allowed_actions(row, outcome), rule_id=row['rule_version_id'], target_period=row['target_period'], outcome=outcome,
                         rule=data.get('rule'), review=data.get('review'), reason=data.get('reason'), value=(data.get('evidence') or {}).get('value'), difference=data.get('difference'))
        key = (group_key, row['kind'], row['status'])
        if key in grouped:
            item = grouped[key]
            item['conditions'].append(condition)
            item['affected_count'] += 1
            item['rank'] = min(item['rank'], rank)
            continue
        grouped[key] = dict(id=row['id'], kind=row['kind'], status=row['status'], rank=rank,
            group_key=group_key, watch_item_id=row['watch_item_id'], market=row['market'], symbol=row['symbol'],
            title='数据待补查' if row['kind'] == 'data_problem' else '需要复查', summary=data.get('reason') or '',
            occurred_at=row['occurred_at'], visible_at=row['visible_at'], snoozed_until=row['snoozed_until'],
            affected_count=1, check_id=row['check_id'], review_id=None, conditions=[condition],
            data_problem=dict(code=data.get('reason') or outcome, since=row['occurred_at'], detail=data.get('reason')) if row['kind'] == 'data_problem' else None,
            actions=allowed_actions(row, outcome), version=row['version'])
    return list(grouped.values())


# The kinds whose rows of one watch item, period and revision under one status
# are read as a single item; a row of any other kind is an item on its own.
_GROUPED_KINDS = ('review', 'data_problem', 'manual_due')


def _counts(conn, ws):
    """Open, snoozed and done items and the open data problems, counted in SQL.

    An item is what ``_shape_rows`` groups, so a count here is the number of
    items and not of rows, and it is read without loading them.
    """
    placeholders = ','.join('?' * len(_GROUPED_KINDS))
    rows = conn.execute(f"""
        SELECT status, kind, COUNT(*) AS items FROM (
            SELECT watch_item_id, target_period, revision, kind, status
            FROM research_inbox i WHERE workspace_id=? AND kind IN ({placeholders}) AND {VISIBLE_TASK}
            GROUP BY watch_item_id, target_period, revision, kind, status
            UNION ALL
            SELECT id, NULL, NULL, kind, status FROM research_inbox i
            WHERE workspace_id=? AND kind NOT IN ({placeholders}) AND {VISIBLE_TASK}
        ) GROUP BY status, kind""", (ws, *_GROUPED_KINDS, ws, *_GROUPED_KINDS)).fetchall()
    counts = dict(open=0, snoozed=0, done=0, data_problems=0)
    for row in rows:
        if row['status'] in counts:
            counts[row['status']] += row['items']
        if row['kind'] == 'data_problem' and row['status'] == 'open':
            counts['data_problems'] += row['items']
    return counts


def list_inbox(now, status='open', kind=None, cursor=None, limit=20, *, conn=None):
    ws = workspace()
    if ws is None:
        return {'items': [], 'counts': dict(open=0, snoozed=0, done=0, data_problems=0), 'next_cursor': None}
    with transaction() if conn is None else nullcontext(conn) as conn:
        _sync_status(conn, ws, now)
        counts = _counts(conn, ws)
        # A tab asks for one status, or one kind: only its rows are read and
        # ranked; the whole inbox is read for the "all" tab alone.
        query = f"""SELECT i.*,w.market,w.symbol FROM research_inbox i LEFT JOIN research_watch_items w
            ON w.id=i.watch_item_id AND w.workspace_id=i.workspace_id WHERE i.workspace_id=? AND {VISIBLE_TASK}"""
        params = [ws]
        if status != 'all':
            query += ' AND i.status=?'
            params.append(status)
        if kind is not None:
            query += ' AND i.kind=?'
            params.append(kind)
        rows = conn.execute(query, params).fetchall()
    items = _shape_rows(rows)
    items = [i for i in items if (status == 'all' or i['status'] == status) and (kind is None or i['kind'] == kind)]
    items.sort(key=lambda i: i['occurred_at'], reverse=True)
    items.sort(key=lambda i: (i['rank'], -i['affected_count']))
    offset = int(cursor or 0)
    page = items[offset:offset + limit]
    return dict(items=page, counts=counts, next_cursor=str(offset + limit) if offset + limit < len(items) else None)


def get_inbox_item(item_id, *, now, conn=None):
    ws = workspace()
    if ws is None:
        return None
    with transaction() if conn is None else nullcontext(conn) as conn:
        _sync_status(conn, ws, now)
        rows = conn.execute(f"""SELECT i.*,w.market,w.symbol FROM research_inbox i
            LEFT JOIN research_watch_items w ON w.id=i.watch_item_id AND w.workspace_id=i.workspace_id
            WHERE i.workspace_id=? AND {VISIBLE_TASK} AND (i.id=? OR (
                i.kind IN ('review','data_problem','manual_due') AND EXISTS (
                    SELECT 1 FROM research_inbox target WHERE target.id=? AND target.workspace_id=i.workspace_id
                    AND target.watch_item_id=i.watch_item_id AND target.target_period=i.target_period
                    AND target.revision=i.revision AND target.kind=i.kind AND target.status=i.status)))
            ORDER BY i.id=? DESC, i.rowid""", (ws, item_id, item_id, item_id)).fetchall()
    items = _shape_rows(rows)
    return items[0] if items else None


def data_problem_summary(now, *, conn=None):
    ws = workspace()
    if ws is None:
        return {'count': 0, 'earliest': None}
    with transaction() if conn is None else nullcontext(conn) as conn:
        _sync_status(conn, ws, now)
        rows = conn.execute(f"""WITH problems AS (
                SELECT i.*,i.rowid AS seq FROM research_inbox i WHERE i.workspace_id=?
                    AND kind='data_problem' AND status='open' AND {VISIBLE_TASK}
            ), earliest AS (
                SELECT * FROM problems ORDER BY occurred_at,seq LIMIT 1
            )
            SELECT i.*,w.market,w.symbol,
                (SELECT COUNT(*) FROM (SELECT 1 FROM problems p
                    GROUP BY p.watch_item_id, p.target_period, p.revision)) AS problem_count
            FROM earliest e JOIN problems i ON i.workspace_id=e.workspace_id
                AND i.watch_item_id=e.watch_item_id AND i.target_period=e.target_period
                AND i.revision=e.revision AND i.kind=e.kind AND i.status=e.status
            LEFT JOIN research_watch_items w ON w.id=i.watch_item_id AND w.workspace_id=i.workspace_id
            ORDER BY i.seq""", (ws,)).fetchall()
    return {'count': rows[0]['problem_count'], 'earliest': _shape_rows(rows)[0]} if rows else {'count': 0, 'earliest': None}
