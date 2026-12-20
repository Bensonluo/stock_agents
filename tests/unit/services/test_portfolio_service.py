from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd

from app.services.portfolio import service
from app.services.portfolio.prices import FixedSamplePriceProvider, Instrument, PriceSnapshot


def test_validates_market_currency_and_weight_limits(monkeypatch):
    instruments = {"A": Instrument("us", "USD"), "B": Instrument("us", "EUR"), "C": Instrument("cn", "CNY")}
    monkeypatch.setattr(service, "provider", FixedSamplePriceProvider(instruments, PriceSnapshot(pd.DataFrame())))
    book = {"market": "us", "currency": "USD"}
    at = datetime(2026, 1, 1, tzinfo=UTC)
    for positions, expected in [([{"symbol":"A", "weight":"1.1"}], "weight_sum_above_one"), ([{"symbol":"A", "weight":"-0.1"}], "weight_negative"), ([{"symbol":"B", "weight":"0.1"}], "cross_currency"), ([{"symbol":"C", "weight":"0.1"}], "cross_market"), ([{"symbol":"Z", "weight":"0.1"}], "unknown_symbol")]:
        _, errors = service.validate_positions(book, positions, at)
        assert expected in [e['code'] for e in errors]


def test_instrument_provider_failure_returns_editable_reason(monkeypatch):
    class Broken:
        def instrument(self, symbol, *, now):
            raise RuntimeError("unavailable")

    monkeypatch.setattr(service, "provider", Broken())
    _, errors = service.validate_positions({"market": "us", "currency": "USD"}, [{"symbol": "A", "weight": "0.1"}], datetime(2026, 1, 1, tzinfo=UTC))
    assert errors[0]["code"] == "instrument_provider_error"


def test_proportional_funding_keeps_cash_and_scales_old_positions(monkeypatch):
    book = {"id":"p", "market":"us", "currency":"USD", "version":1, "positions":[{"symbol":"A", "weight":"0.4"}, {"symbol":"B", "weight":"0.3"}]}
    monkeypatch.setattr(service, "workspace", lambda write: "local")
    monkeypatch.setattr(service.store, "get", lambda _: book)
    monkeypatch.setattr(service.store, "replay_scenario", lambda item_id, request: None)
    monkeypatch.setattr(service.store, "save_scenario", lambda _, result, request, now: result)
    instruments = {s: Instrument("us", "USD", "sector") for s in "ABC"}
    monkeypatch.setattr(service, "provider", FixedSamplePriceProvider(instruments, PriceSnapshot(pd.DataFrame())))
    data = {"expected_version":1, "idempotency_key":"x", "window_days":120, "stress":[], "add":{"symbol":"C", "weight":"0.1", "funding":"proportional"}}
    result = service.scenario('p', data, datetime(2026, 1, 1, tzinfo=UTC))
    after = result['after']
    assert abs(Decimal(after['cash']) - Decimal('0.3')) < Decimal('1e-25')
    assert abs(sum(Decimal(p['weight']) for p in after['top_five_holdings']) - Decimal('0.7')) < Decimal('1e-25')
