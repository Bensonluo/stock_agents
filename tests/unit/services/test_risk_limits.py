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
