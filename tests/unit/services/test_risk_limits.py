from datetime import UTC, datetime, timedelta

import pandas as pd

from app.config import settings
from app.services.portfolio.prices import FixedSamplePriceProvider, Instrument, PriceSnapshot
from app.services.research import inbox, risk_limits
from app.storage import database, portfolio_store


def test_breaches_share_reminder_recovery_reopens_and_missing_price_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'risk.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    now = datetime(2026, 1, 1, tzinfo=UTC)
    book = portfolio_store.create({'name': 'x', 'market': 'us', 'currency': 'USD', 'idempotency_key': 'p'}, now)
    def weights(a, version):
        portfolio_store.put_positions(book['id'], {'positions': [{'symbol': 'A', 'weight': a}, {'symbol': 'B', 'weight': '0.1'}], 'expected_version': version, 'idempotency_key': str(version)}, now)
    def provider(day, missing=False):
        date = now + timedelta(days=day)
        return FixedSamplePriceProvider({s: Instrument('us', 'USD', 'tech') for s in 'AB'}, PriceSnapshot(pd.DataFrame({'A': [10], 'B': [11]}), {'A': date.isoformat(), 'B': (now if missing else date).isoformat()}))
    weights('0.4', 1)
    limit = risk_limits.create_limit({'portfolio_id': book['id'], 'metric': 'max_single_weight', 'scope': None, 'threshold': '0.2'}, now=now)
    seen = []
    for day in range(3):
        if day:
            weights(f'0.{4 + day}', day + 1)
        result = risk_limits.evaluate_limits(book['id'], now=now + timedelta(days=day), prices=provider(day))[0]
        seen.append(result['action'])
    assert seen == ['opened', 'updated', 'updated']
    items = inbox.list_inbox(now, status='all')['items']
    assert len(items) == 1 and items[0]['evidence']['limit_id'] == limit['id']
    assert items[0]['evidence']['value'] == '0.6'
    weights('0.1', 4)
    missing = risk_limits.evaluate_limits(book['id'], now=now + timedelta(days=3), prices=provider(3, True))[0]
    assert missing['action'] == 'none' and missing['stale_prices'] == ['B']
    recovered = risk_limits.evaluate_limits(book['id'], now=now + timedelta(days=4), prices=provider(4))[0]
    assert recovered['action'] == 'recovered'
    weights('0.4', 5)
    reopened = risk_limits.evaluate_limits(book['id'], now=now + timedelta(days=5), prices=provider(5))[0]
    assert reopened['action'] == 'opened'
    items = inbox.list_inbox(now, status='all')['items']
    assert len(items) == 2 and all(i['evidence']['positions'] for i in items)


def test_two_books_scoped_excess_and_uniformly_expired_prices(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DB_PATH', tmp_path / 'multi.db')
    monkeypatch.setattr(database.Database, '_instance', None)
    monkeypatch.setattr(database, '_db_instance', None)
    monkeypatch.setattr(settings, 'research_workspace_mode', 'single')
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def provider(day):
        date = start + timedelta(days=day)
        return FixedSamplePriceProvider({s: Instrument('us', 'USD', 'tech') for s in 'AB'},
            PriceSnapshot(pd.DataFrame({'A': [10], 'B': [11]}), {s: date.isoformat() for s in 'AB'}))

    books = []
    for key in ('book-1','book-2'):
        book = portfolio_store.create({'name': key, 'market': 'us', 'currency': 'USD', 'idempotency_key':key}, start)
        portfolio_store.put_positions(book['id'], {'positions': [{'symbol':'A','weight':'0.25'},{'symbol':'B','weight':'0.1'}],
                                                'expected_version':1,'idempotency_key':key+'-weights'}, start)
        for metric, scope in [('max_single_weight',None),('sector_weight','tech')]:
            risk_limits.create_limit({'portfolio_id':book['id'],'metric':metric,'scope':scope,'threshold':'0.2'}, now=start)
        for day in (0,1):
            risk_limits.evaluate_limits(book['id'], now=start+timedelta(days=day),prices=provider(day))
        books.append(book['id'])
    reminders = inbox.list_inbox(start,status='all')['items']
    assert len(reminders)==4
    item = next(r['evidence'] for r in reminders if r['evidence']['portfolio_id']==books[1]
                and r['evidence']['metric']=='max_single_weight')
    assert item['excess_pp']=='5' and [r['symbol'] for r in item['positions']]==['A']
    target=item['limit_id']
    risk_limits.update_limit(target,'0.3',1,now=start+timedelta(days=2))
    assert all(r['threshold']=='0.2' for r in risk_limits.list_limits(books[0],now=start))
    later=start+timedelta(days=20)
    old = risk_limits.evaluate_limits(books[1], now=later,prices=provider(3))
    assert next(r for r in old if r['limit_id']==target)['stale_prices']==['A','B']
    assert len(inbox.list_inbox(later,status='open')['items'])==4
    fresh=risk_limits.evaluate_limits(books[1],now=later,prices=provider(20))
    assert next(r for r in fresh if r['limit_id']==target)['action']=='recovered'
    assert len(inbox.list_inbox(later,status='open')['items'])==3
    deleted=next(r for r in risk_limits.list_limits(books[1],now=later) if r['id']!=target)
    risk_limits.update_limit(deleted['id'],None,1,now=later,delete=True)
    assert len(inbox.list_inbox(later,status='open')['items'])==2
    with database.get_database()._get_connection() as conn:
        assert conn.execute('SELECT recovered_at FROM research_risk_episodes WHERE limit_id=?',(deleted['id'],)).fetchone()[0] is None
