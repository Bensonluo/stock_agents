"""Confirmed thesis tags and their exposure across observation positions."""

from decimal import Decimal

from fastapi import HTTPException

from app.storage import portfolio_store
from app.storage.research_store import all_rows, require, stamp, transaction, workspace


def list_tags(thesis_id, *, now):
    ws = workspace()
    if not ws:
        return []
    with transaction() as conn:
        require(conn, 'research_thesis_versions', thesis_id, ws)
        return all_rows(conn, 'SELECT thesis_id,tag,label,kind,confirmed,version FROM research_risk_tags WHERE workspace_id=? AND thesis_id=? ORDER BY tag', (ws, thesis_id))


def put_tag(thesis_id, data, *, now):
    ws = workspace(True)
    with transaction() as conn:
        thesis = require(conn, 'research_thesis_versions', thesis_id, ws)
        if thesis['effective_to'] is not None:
            raise HTTPException(409, detail={'code': 'thesis_not_current'})
        existing = conn.execute('SELECT version FROM research_risk_tags WHERE workspace_id=? AND thesis_id=? AND tag=?', (ws, thesis_id, data['tag'])).fetchone()
        expected = data.get('expected_version', 0)
        version = existing['version'] if existing else 0
        if expected != version:
            raise HTTPException(409, detail={'code': 'stale_version', 'latest_version': version})
        conn.execute('''INSERT INTO research_risk_tags VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(workspace_id,thesis_id,tag) DO UPDATE SET label=excluded.label,
            kind=excluded.kind,confirmed=excluded.confirmed,version=excluded.version,updated_at=excluded.updated_at''',
            (ws, thesis_id, data['tag'], data['label'], data.get('kind', 'confirmed_assumption'), int(data['confirmed']), version + 1, stamp(now)))
    return {**data, 'thesis_id': thesis_id, 'version': version + 1}


def delete_tag(thesis_id, tag, expected_version, *, now):
    ws = workspace(True)
    with transaction() as conn:
        found = conn.execute('SELECT version FROM research_risk_tags WHERE workspace_id=? AND thesis_id=? AND tag=?', (ws, thesis_id, tag)).fetchone()
        if not found:
            raise HTTPException(404, detail='Not found')
        if found['version'] != expected_version:
            raise HTTPException(409, detail={'code': 'stale_version', 'latest_version': found['version']})
        conn.execute('DELETE FROM research_risk_tags WHERE workspace_id=? AND thesis_id=? AND tag=?', (ws, thesis_id, tag))


def shared_risks(portfolio_id, *, now):
    ws = workspace()
    if not ws:
        return []
    book = portfolio_store.get(portfolio_id)
    weights = {p['symbol']: p['weight'] for p in book['positions']}
    with transaction() as conn:
        rows = all_rows(conn, '''SELECT t.tag,t.label,t.kind,w.symbol,v.id AS thesis_id,v.statement,w.id AS watch_item_id
            FROM research_risk_tags t JOIN research_thesis_versions v ON v.id=t.thesis_id AND v.workspace_id=t.workspace_id
            JOIN research_watch_items w ON w.id=v.watch_item_id AND w.workspace_id=v.workspace_id
            WHERE t.workspace_id=? AND t.confirmed=1 AND v.effective_to IS NULL AND w.status='active'
            ORDER BY t.tag,w.symbol,v.id''', (ws,))
    groups = {}
    for row in rows:
        symbol = row['symbol']
        if symbol not in weights:
            continue
        key = (row['tag'], row['kind'])
        group = groups.setdefault(key, {'tag': row['tag'], 'label': row['label'], 'kind': row['kind'], 'positions': {}})
        position = group['positions'].setdefault(symbol, {'symbol': symbol, 'weight': weights[symbol], 'theses': []})
        position['theses'].append({'id': row['thesis_id'], 'statement': row['statement'], 'watch_item_id': row['watch_item_id']})
    result = []
    for group in groups.values():
        group['positions'] = list(group['positions'].values())
        group['total_weight'] = str(sum((Decimal(p['weight']) for p in group['positions']), Decimal(0)))
        result.append(group)
    return result
