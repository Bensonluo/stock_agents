"""Versioned risk limits and transactional breach episodes."""

import json
import math
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

import pandas as pd
from fastapi import HTTPException

from app.research.auditor import STALE_AFTER_DAYS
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
            # A deleted limit is no longer actionable. Never invent a recovery
            # observation for its episode, which remains in the audit trail.
            conn.execute("""UPDATE research_inbox SET status='done', snoozed_until=NULL,
                         payload=json_set(payload,'$.summary','对应风险上限已删除，未确认恢复')
                         WHERE workspace_id=? AND kind='risk_limit' AND rule_version_id=?
                         AND status != 'done'""", (ws,limit_id))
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
        if not isinstance(raw, str) or symbol not in snapshot.prices or snapshot.prices.empty:
            continue
        try:
            last = float(snapshot.prices[symbol].iloc[-1])
            mark = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if not math.isfinite(last) or last <= 0 or not mark.tzinfo or mark > now:
                continue
            if isinstance(snapshot.prices.index, pd.DatetimeIndex):
                day = snapshot.prices.index[-1]
                if day.date() != mark.date():
                    continue
            marks[symbol] = mark
        except (TypeError, ValueError):
            continue
    latest = max(marks.values(), default=None)
    # A uniformly old snapshot is still stale, even if all holdings share the same mark.
    stale = [s for s in symbols if s not in marks or marks[s] < latest
             or now - marks[s] > timedelta(days=STALE_AFTER_DAYS)]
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
            if active:
                previous = datetime.fromisoformat(episode['priced_as_of'] or episode['opened_at'])
                stale_for_limit = [s for s in symbols if s in stale or s not in marks or marks[s] <= previous]
            names = {'max_single_weight': '最大单股权重', 'sector_weight': '行业权重', 'unclassified_share': '未分类占比'}
            def affected(position):
                symbol = position['symbol']
                if weights[symbol] <= 0:
                    return False
                if limit['metric'] == 'max_single_weight':
                    return weights[symbol] == Decimal(value)
                if limit['metric'] == 'unclassified_share':
                    return not sectors.get(symbol)
                return sectors.get(symbol) == limit['scope']

            excess = max(Decimal(0), (Decimal(value) - Decimal(limit['threshold'])) * 100)
            points = format(excess.normalize(), 'f')
            evidence = {
                'limit_id': limit['id'], 'portfolio_id': portfolio_id, 'metric': limit['metric'],
                'scope': limit['scope'], 'threshold': limit['threshold'], 'limit_version':limit['version'],
                'positions': [position for position in positions if affected(position)],
                'value': value, 'priced_as_of': as_of, 'stale_prices': stale_for_limit,
                'excess_pp': points, 'title': '风险上限提醒', 'actions': ['snooze'],
                'summary': f"{names[limit['metric']]} {Decimal(value):.2%}，超出 {points} 个百分点",
            }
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
            elif active and not stale_for_limit and as_of and not snapshot.reason and (
                limit['metric'] != 'sector_weight' or all(sectors.values())
            ):
                conn.execute('UPDATE research_risk_episodes SET recovered_at=?,last_value=?,priced_as_of=? WHERE id=?', (stamp(now), value, as_of, episode['id']))
                conn.execute("UPDATE research_inbox SET status='done' WHERE id=?", (episode['reminder_item_id'],))
                action = 'recovered'
            current = conn.execute('SELECT id,opened_at,recovered_at,last_value,priced_as_of,reminder_item_id,evidence FROM research_risk_episodes WHERE workspace_id=? AND limit_id=? ORDER BY opened_at DESC,rowid DESC LIMIT 1', (ws, limit['id'])).fetchone()
            detail = dict(current) if current else None
            if detail:
                detail['evidence'] = json.loads(detail['evidence'])
            result.append({'limit_id': limit['id'], 'value': value, 'breached': breached, 'priced_as_of': as_of, 'stale_prices': stale_for_limit, 'episode': detail, 'action': action})
    return result
