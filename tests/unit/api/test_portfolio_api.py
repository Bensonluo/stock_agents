from datetime import UTC, datetime

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import portfolio
from app.config import settings
from app.quant.execution.ledger import QuantLedger
from app.services.portfolio import service
from app.services.portfolio.prices import FixedSamplePriceProvider, Instrument, PriceSnapshot
from app.storage import database


def client(tmp_path, monkeypatch, mode="single"):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", mode)
    monkeypatch.setattr(portfolio, "now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    instruments = {s: Instrument("us", "USD", "tech" if s != "C" else "other") for s in "ABCD"}
    instruments["X"] = Instrument("us", "EUR", "other")
    prices = pd.DataFrame({s: range(100, 165) for s in instruments})
    monkeypatch.setattr(service, "provider", FixedSamplePriceProvider(instruments, PriceSnapshot(prices)))
    app = FastAPI()
    app.include_router(portfolio.router, prefix="/api/portfolio")
    return TestClient(app)


def test_preview_cancel_preserves_positions_and_retries(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    ledger = QuantLedger(tmp_path / "paper.db")
    ledger.create_account("paper", "Paper", initial_cash=10000)
    monkeypatch.setattr(portfolio, "get_quant_ledger", lambda: ledger)
    tables = ("quant_accounts", "quant_positions", "quant_orders", "quant_fills", "quant_account_mandates")
    with ledger._connect() as conn:
        original = {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in tables}
    body = {"name": "sample", "market": "us", "currency": "USD", "expected_version": 0, "idempotency_key": "create"}
    book = c.post('/api/portfolio/portfolios', json=body).json()
    assert c.post('/api/portfolio/portfolios', json=body).json() == book
    path = '/api/portfolio/portfolios/' + book['id']
    update = {"positions": [{"symbol": s, "weight": w} for s, w in [("A", "0.2"), ("B", "0.2"), ("C", "0.3")]], "expected_version": 1, "idempotency_key": "update"}
    assert c.put(path + '/positions', json=update).status_code == 200
    assert c.put(path + '/positions', json=update).status_code == 200
    preview = {"add": {"symbol": "D", "weight": "0.1", "funding": "cash"}, "stress": [{"sector": "tech", "shock": "-0.1"}], "expected_version": 2, "idempotency_key": "preview"}
    result = c.post(path + '/scenario', json=preview).json()
    assert result['before']['cash'] == '0.3'
    assert result['after']['industry_weights']['tech'] == '0.5'
    assert result['after']['stress_impacts'][0]['impact'] == '-0.05'
    assert c.post(path + '/scenario', json=preview).json() == result
    assert c.post(path + '/scenario', json={**preview, 'window_days': 80}).status_code == 409
    cancel = '/api/portfolio/scenarios/' + result['scenario_id'] + '?expected_version=1&idempotency_key=cancel'
    assert c.delete(cancel).status_code == 204
    assert c.delete(cancel).status_code == 204
    assert c.get('/api/portfolio/scenarios/' + result['scenario_id']).status_code == 404
    assert c.get(path).json()['positions'] == update['positions']
    assert c.put(path + '/positions', json={**update, 'idempotency_key': 'new'}).status_code == 409
    with ledger._connect() as conn:
        assert {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in tables} == original


def test_refusals_and_shared_mode(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    book = c.post('/api/portfolio/portfolios', json={'name':'x','market':'us','currency':'USD','idempotency_key':'a'}).json()
    path = '/api/portfolio/portfolios/' + book['id']
    update = {'positions':[{'symbol':'A','weight':'0.9'}], 'expected_version':1, 'idempotency_key':'u'}
    assert c.put(path + '/positions', json=update).status_code == 200
    base = {'expected_version':2, 'idempotency_key':'s', 'add':{'symbol':'B','weight':'0.2','funding':'cash'}}
    assert c.post(path + '/scenario', json=base).json()['refusals'][0]['code'] == 'insufficient_cash'
    assert c.post(path + '/scenario', json={**base, 'add':{**base['add'],'symbol':'X'}}).json()['refusals'][0]['code'] == 'cross_currency'
    assert c.put(path + '/positions', json={**update, 'idempotency_key':'v', 'expected_version':2, 'positions':[{'symbol':'A','weight':'1.1'}]}).json()['detail']['refusals'][0]['code'] == 'weight_sum_above_one'
    monkeypatch.setattr(settings, 'research_workspace_mode', 'shared')
    assert c.get('/api/portfolio/portfolios').json() == {'items': []}
    assert c.post('/api/portfolio/portfolios', json={'name':'x','market':'us','currency':'USD','idempotency_key':'b'}).status_code == 403


def test_paper_holdings_are_read_only_and_disclose_missing_marks(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    ledger = QuantLedger(tmp_path / "paper.db")
    ledger.create_account("paper", "Paper", initial_cash=10000)
    with ledger._connect() as conn:
        conn.execute("INSERT INTO quant_positions(account_id,symbol,shares,avg_cost,last_price,updated_at) VALUES (?,?,?,?,?,?)", ("paper", "A", 10, 15, 0, "2026-01-01T00:00:00+00:00"))
    monkeypatch.setattr(portfolio, "get_quant_ledger", lambda: ledger)
    detail = c.get("/api/portfolio/portfolios/paper:paper").json()
    assert detail["cash"] == 10000
    assert detail["currency"] is None
    assert detail["unpriced"] == ["A"]
    assert detail["price_time_reason"] == "position_updated_at_is_not_a_price_timestamp"
    assert c.put("/api/portfolio/portfolios/paper:paper/positions", json={"positions": [], "expected_version": 1, "idempotency_key": "x"}).status_code == 404


def test_scenario_expires_at_boundary_and_bad_shock_is_refused(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    book = c.post('/api/portfolio/portfolios', json={'name':'x','market':'us','currency':'USD','idempotency_key':'a'}).json()
    path = '/api/portfolio/portfolios/' + book['id'] + '/scenario'
    request = {'stress':[{'sector':'tech', 'shock':'-0.1'}], 'expected_version':1, 'idempotency_key':'s'}
    result = c.post(path, json=request).json()
    url = '/api/portfolio/scenarios/' + result['scenario_id']
    assert c.get(url).status_code == 200
    monkeypatch.setattr(portfolio, 'now', lambda: datetime(2026, 1, 2, tzinfo=UTC))
    assert c.get(url).status_code == 404
    assert c.post(path, json={**request, 'idempotency_key':'other', 'stress':[{'sector':'tech', 'shock':'nan'}]}).status_code == 422
