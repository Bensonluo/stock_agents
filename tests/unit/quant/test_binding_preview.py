import json

from app.quant.execution.daily_cycle import _build_oms
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance


def test_legacy_mandate_preserves_old_paper_rules_and_orders(tmp_path):
    ledger = QuantLedger(tmp_path / "book.db")
    account = ledger.create_account("legacy", "Legacy", initial_cash=10000, market="us")
    with ledger._connect() as conn:
        conn.execute(
            "INSERT INTO quant_account_mandates (account_id, enabled, config_json, created_at, updated_at, pending_build) VALUES (?, 1, ?, ?, ?, 1)",
            ("legacy", json.dumps({"symbols": ["AAPL"], "strategies": ["defensive"]}),
             "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
    mandate = ledger.get_mandate("legacy")
    assert mandate is not None
    assert (mandate.impact_coeff, mandate.min_trade_notional, mandate.cash_buffer_pct,
            mandate.turnover_deadband) == (0.0, 500.0, 0.01, 0.005)
    oms = _build_oms(ledger, mandate, "us")
    old = plan_rebalance(account, {"AAPL": 0.2}, {"AAPL": 100}, rebalance_id="r", config=RebalanceConfig(), as_of="2026-01-02")
    current = plan_rebalance(account, {"AAPL": 0.2}, {"AAPL": 100}, rebalance_id="r", config=oms.rebalance_config, as_of="2026-01-02")
    assert old.orders == current.orders
    assert oms.broker.impact_coeff == 0
