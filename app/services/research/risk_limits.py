"""Versioned risk limits and transactional breach episodes."""

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd
from fastapi import HTTPException

from app.services.portfolio import service as portfolio_service
from app.services.portfolio.risk_preview import compare_risk
from app.storage import portfolio_store
from app.storage.research_store import all_rows, encode, require, stamp, transaction, uid, workspace


def threshold_value(value):
    try:
        number = Decimal(value)
        if not number.is_finite() or number < 0 or number > 1:
            raise ValueError
    except (InvalidOperation, ValueError):
        raise HTTPException(422, detail={'code': 'invalid_threshold'}) from None
    return str(number)


def create_limit(data, *, now):
    ws = workspace(True)
    portfolio_store.get(data['portfolio_id'])
    if (data['metric'] == 'sector_weight') != bool(data.get('scope')):
        raise HTTPException(422, detail={'code': 'invalid_scope'})
    item = dict(id=uid(), portfolio_id=data['portfolio_id'], metric=data['metric'], scope=data.get('scope'), threshold=threshold_value(data['threshold']), version=1, created_at=stamp(now))
    with transaction() as conn:
        conn.execute('INSERT INTO research_risk_limits VALUES (?,?,?,?,?,?,?,?,NULL)', (item['id'], ws, item['portfolio_id'], item['metric'], item['scope'], item['threshold'], 1, item['created_at']))
    return item


def list_limits(portfolio_id, *, now):
    ws = workspace()
    if not ws:
        return []
    with transaction() as conn:
        limits = all_rows(conn, 'SELECT id,portfolio_id,metric,scope,threshold,version,created_at FROM research_risk_limits WHERE workspace_id=? AND portfolio_id=? AND deleted_at IS NULL ORDER BY created_at,id', (ws, portfolio_id))
        for item in limits:
            item['episodes'] = all_rows(conn, 'SELECT id,opened_at,recovered_at,last_value,priced_as_of,reminder_item_id,evidence FROM research_risk_episodes WHERE workspace_id=? AND limit_id=? ORDER BY opened_at,id', (ws, item['id']))
            for episode in item['episodes']:
                episode['evidence'] = json.loads(episode['evidence'])
        return limits


def update_limit(limit_id, threshold, expected_version, *, now, delete=False):
    ws = workspace(True)
    value = None if delete else threshold_value(threshold)
    with transaction() as conn:
        item = require(conn, 'research_risk_limits', limit_id, ws)
        if item['deleted_at']:
            raise HTTPException(404, detail='Not found')
        if item['version'] != expected_version:
            raise HTTPException(409, detail={'code': 'stale_version', 'latest': item})
        if delete:
            conn.execute('UPDATE research_risk_limits SET deleted_at=?,version=version+1 WHERE id=? AND workspace_id=?', (stamp(now), limit_id, ws))
        else:
            conn.execute('UPDATE research_risk_limits SET threshold=?,version=version+1 WHERE id=? AND workspace_id=?', (value, limit_id, ws))
        return require(conn, 'research_risk_limits', limit_id, ws)


def evaluate_limits(portfolio_id, *, now, prices=None):
    ws = workspace(True)
    prices = prices or portfolio_service.provider
    book = portfolio_store.get(portfolio_id)
    positions = book['positions']
    weights = {p['symbol']: Decimal(p['weight']) for p in positions}
    symbols = [s for s, weight in weights.items() if weight > 0]
    snapshot = prices.history(symbols, 120, now=now)
    sectors = {s: (instrument.sector if (instrument := prices.instrument(s, now=now)) else None) for s in symbols}
    view, _, _ = compare_risk(weights, weights, sectors, snapshot.prices, [], 120, snapshot.as_of)
    marks = {}
    for symbol in symbols:
        raw = snapshot.as_of.get(symbol)
        if not raw or symbol not in snapshot.prices or not pd.to_numeric(snapshot.prices[symbol], errors='coerce').gt(0).any():
            continue
        try:
            mark = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if mark.tzinfo and mark <= now:
                marks[symbol] = mark
        except ValueError:
            continue
    latest = max(marks.values(), default=None)
    stale = [s for s in symbols if s not in marks or marks[s] < latest]
    as_of = stamp(latest) if latest else None
    result = []
    with transaction() as conn:
        limits = all_rows(conn, 'SELECT * FROM research_risk_limits WHERE workspace_id=? AND portfolio_id=? AND deleted_at IS NULL ORDER BY created_at,id', (ws, portfolio_id))
        for limit in limits:
            value = view['largest_single_weight'] if limit['metric'] == 'max_single_weight' else view['unclassified_share'] if limit['metric'] == 'unclassified_share' else view['industry_weights'].get(limit['scope'], '0')
            breached = Decimal(value) > Decimal(limit['threshold'])
            episode = conn.execute('SELECT * FROM research_risk_episodes WHERE workspace_id=? AND limit_id=? ORDER BY opened_at DESC,rowid DESC LIMIT 1', (ws, limit['id'])).fetchone()
            action = 'none'
            active = episode is not None and episode['recovered_at'] is None
            stale_for_limit = list(stale)
            if active and episode['priced_as_of']:
                previous = datetime.fromisoformat(episode['priced_as_of'])
                stale_for_limit = [s for s in symbols if s in stale or s not in marks or marks[s] <= previous]
            names = {'max_single_weight': '最大单股权重', 'sector_weight': '行业权重', 'unclassified_share': '未分类占比'}
            evidence = {'limit_id': limit['id'], 'portfolio_id': portfolio_id, 'metric': limit['metric'], 'scope': limit['scope'], 'threshold': limit['threshold'], 'positions': positions, 'value': value, 'priced_as_of': as_of, 'title': '风险上限提醒', 'summary': f"{names[limit['metric']]}：{value}", 'actions': ['snooze']}
            if breached and not active:
                item_id, episode_id = uid(), uid()
                conn.execute('''INSERT INTO research_inbox (id,workspace_id,watch_item_id,rule_version_id,target_period,revision,kind,status,occurred_at,visible_at,payload) VALUES (?,?,NULL,?,?,?,'risk_limit','open',?,?,?)''', (item_id, ws, limit['id'], '', episode_id, stamp(now), stamp(now), encode(evidence)))
                conn.execute('INSERT INTO research_risk_episodes VALUES (?,?,?,?,NULL,?,?,?,?)', (episode_id, ws, limit['id'], stamp(now), value, as_of, item_id, encode(evidence)))
                action = 'opened'
            elif active and breached:
                current_mark = max(filter(None, (as_of, episode['priced_as_of'])), default=None)
                conn.execute('UPDATE research_risk_episodes SET last_value=?,priced_as_of=?,evidence=? WHERE id=?', (value, current_mark, encode(evidence), episode['id']))
                conn.execute('UPDATE research_inbox SET payload=? WHERE id=?', (encode(evidence), episode['reminder_item_id']))
                action = 'updated'
            elif active and not stale_for_limit and as_of:
                conn.execute('UPDATE research_risk_episodes SET recovered_at=?,last_value=?,priced_as_of=? WHERE id=?', (stamp(now), value, as_of, episode['id']))
                conn.execute("UPDATE research_inbox SET status='done' WHERE id=?", (episode['reminder_item_id'],))
                action = 'recovered'
            current = conn.execute('SELECT id,opened_at,recovered_at,last_value,priced_as_of,reminder_item_id,evidence FROM research_risk_episodes WHERE workspace_id=? AND limit_id=? ORDER BY opened_at DESC,rowid DESC LIMIT 1', (ws, limit['id'])).fetchone()
            detail = dict(current) if current else None
            if detail:
                detail['evidence'] = json.loads(detail['evidence'])
            result.append({'limit_id': limit['id'], 'value': value, 'breached': breached, 'priced_as_of': as_of, 'stale_prices': stale_for_limit, 'episode': detail, 'action': action})
    return result
