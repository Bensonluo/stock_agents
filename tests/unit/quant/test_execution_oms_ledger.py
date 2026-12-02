"""Tests for PaperBroker, SQLite QuantLedger persistence, and end-to-end PaperOMS."""

from __future__ import annotations

import pandas as pd
import pytest

from app.backtest.costs import US_STOCK, ZERO
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits


class TestQuantLedgerAndPaperOMS:
    def test_end_to_end_rebalance_persists_across_restarts_and_is_idempotent(self, tmp_path):
        db_path = tmp_path / "quant_oms.db"
        ledger = QuantLedger(db_path=db_path)
        acct = ledger.create_account(
            account_id="live-sim-1",
            name="Multi-Strat Paper",
            initial_cash=100_000.0,
            market="us",
        )
        assert acct.equity == pytest.approx(100_000.0)

        oms = PaperOMS(
            ledger=ledger,
            broker=PaperBroker(cost_model=US_STOCK),
            risk_gate=PreTradeRiskGate(
                PreTradeRiskLimits(max_single_weight=0.50, max_single_order_pct=0.50)
            ),
            rebalance_config=RebalanceConfig(
                lot_size=1, turnover_deadband=0.0, cash_buffer_pct=0.02
            ),
        )

        # Day 1 rebalance: allocate 40% AAPL, 40% MSFT
        prices_d1 = {"AAPL": 100.0, "MSFT": 200.0}
        report1 = oms.rebalance_to_weights(
            "live-sim-1",
            pd.Series({"AAPL": 0.40, "MSFT": 0.40}),
            prices_d1,
            rebalance_id="2026-12-01",
            as_of="2026-12-01",
        )
        assert len(report1.fills) == 2
        assert len(report1.rejected) == 0

        # Re-running the exact same rebalance_id MUST be idempotent (0 duplicate fills!)
        report1_retry = oms.rebalance_to_weights(
            "live-sim-1",
            pd.Series({"AAPL": 0.40, "MSFT": 0.40}),
            prices_d1,
            rebalance_id="2026-12-01",
            as_of="2026-12-01",
        )
        assert len(report1_retry.fills) == 0

        # Simulate full process restart by opening a brand-new QuantLedger instance on the same SQLite file
        restarted_ledger = QuantLedger(db_path=db_path)
        reloaded = restarted_ledger.get_account("live-sim-1")
        assert reloaded is not None
        assert reloaded.positions["AAPL"].shares == 400
        assert reloaded.positions["MSFT"].shares == 200
        assert len(restarted_ledger.list_fills("live-sim-1")) == 2
        assert len(restarted_ledger.list_nav_history("live-sim-1")) == 1

        # Day 2 mark-to-market: AAPL +10% (110), MSFT -5% (190)
        oms_restarted = PaperOMS(ledger=restarted_ledger, broker=PaperBroker(cost_model=ZERO))
        snap2 = oms_restarted.mark_to_market(
            "live-sim-1", {"AAPL": 110.0, "MSFT": 190.0}, as_of="2026-12-02"
        )
        assert snap2.daily_return is not None
        assert snap2.daily_return > 0.0  # +4000 AAPL - 2000 MSFT = +2000 net gain

        # Day 3 rebalance: sell all MSFT, verify realized PnL is recorded cleanly
        report3 = oms_restarted.rebalance_to_weights(
            "live-sim-1",
            pd.Series({"AAPL": 0.40, "MSFT": 0.0}),
            {"AAPL": 110.0, "MSFT": 190.0},
            rebalance_id="2026-12-03",
            as_of="2026-12-03",
        )
        msft_sell = next(f for f in report3.fills if f.symbol == "MSFT" and f.side == "sell")
        assert msft_sell.shares == 200
        assert msft_sell.realized_pnl < 0.0  # bought ~200.1, sold 190
        final_acct = restarted_ledger.get_account("live-sim-1")
        assert final_acct is not None
        assert "MSFT" not in final_acct.positions

    def test_operator_kill_switch_persists_and_blocks_new_buys(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "ks.db")
        ledger.create_account("ks-acct", "Kill Switch Test", initial_cash=50_000.0)
        oms = PaperOMS(
            ledger=ledger,
            broker=PaperBroker(cost_model=ZERO),
            risk_gate=PreTradeRiskGate(
                PreTradeRiskLimits(max_single_weight=0.50, max_single_order_pct=0.50)
            ),
        )

        # Activate operator kill switch
        updated = oms.set_kill_switch("ks-acct", active=True)
        assert updated.kill_switch_active is True

        report = oms.rebalance_to_weights(
            "ks-acct",
            pd.Series({"AAPL": 0.40}),
            {"AAPL": 100.0},
            rebalance_id="ks-reb-1",
            as_of="2026-12-03",
        )
        assert len(report.fills) == 0
        assert len(report.rejected) == 1
        assert any("kill_switch" in v for v in report.rejected[0].violations)

        # Persisted rejected order appears in ledger audit log
        orders = ledger.list_orders("ks-acct")
        assert len(orders) == 1
        assert orders[0]["status"] == "rejected"
