"""Tests for Paper OMS corporate-action accounting (splits, bonus shares, cash dividends)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.quant.execution.corporate_actions import (
    CorporateActionEvent,
)
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.models import FillRecord, OrderRequest
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits


def _seed_fill(
    ledger: QuantLedger,
    account_id: str,
    *,
    symbol: str,
    side: str = "buy",
    shares: int,
    price: float,
    filled_at: str,
    rebalance_id: str = "reb-seed",
    order_seq: int = 1,
) -> None:
    order = OrderRequest(
        client_order_id=f"{account_id}:{rebalance_id}:{symbol}:{side}:{order_seq}",
        rebalance_id=rebalance_id,
        account_id=account_id,
        symbol=symbol,
        side=side,
        shares=shares,
        reference_price=price,
        estimated_notional=shares * price,
        created_at=filled_at,
    )
    fill = FillRecord(
        fill_id=f"fill-{account_id}-{rebalance_id}-{symbol}-{order_seq}",
        client_order_id=order.client_order_id,
        rebalance_id=rebalance_id,
        account_id=account_id,
        symbol=symbol,
        side=side,
        shares=shares,
        fill_price=price,
        gross_value=shares * price,
        commission_and_tax=0.0,
        slippage_cost=0.0,
        impact_cost=0.0,
        realized_pnl=0.0,
        filled_at=filled_at,
    )
    ledger.apply_fill(order, fill)


class TestCorporateActionValidation:
    def test_rejects_invalid_event_fields(self) -> None:
        with pytest.raises(ValueError, match="symbol"):
            CorporateActionEvent(symbol=" ", ex_date="2026-06-10", action_type="split", value=2.0)
        with pytest.raises(ValueError, match="ex_date"):
            CorporateActionEvent(
                symbol="NVDA", ex_date="2026/06/10", action_type="split", value=2.0
            )
        with pytest.raises(ValueError, match="action_type"):
            CorporateActionEvent(
                symbol="NVDA",
                ex_date="2026-06-10",
                action_type="merger",  # type: ignore[arg-type]
                value=2.0,
            )
        with pytest.raises(ValueError, match="positive"):
            CorporateActionEvent(
                symbol="NVDA", ex_date="2026-06-10", action_type="dividend", value=0.0
            )
        with pytest.raises(ValueError, match="1.0"):
            CorporateActionEvent(
                symbol="NVDA", ex_date="2026-06-10", action_type="split", value=1.0
            )


class TestSplitAccounting:
    def test_ten_for_one_split_scales_shares_cost_and_avoids_false_drawdown_or_collar(
        self, tmp_path: Path
    ) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-1", "US Desk", initial_cash=20_000.0, market="us")
        _seed_fill(ledger, "us-1", symbol="NVDA", shares=10, price=1200.0, filled_at="2024-06-07")
        ledger.record_nav("us-1", {"NVDA": 1200.0}, as_of="2024-06-07")

        applied = ledger.apply_corporate_actions(
            "us-1",
            [
                CorporateActionEvent(
                    symbol="NVDA",
                    ex_date="2024-06-10",
                    action_type="split",
                    value=10.0,
                    source="yfinance",
                    description="10-for-1 split",
                )
            ],
            as_of="2024-06-10",
            reference_prices={"NVDA": 121.0},
        )
        assert len(applied) == 1
        rec = applied[0]
        assert rec.entitled_shares == 10
        assert rec.shares_before == 10
        assert rec.shares_after == 100
        assert rec.share_delta == 90
        assert rec.cash_delta == pytest.approx(0.0)
        assert rec.avg_cost_before == pytest.approx(1200.0)
        assert rec.avg_cost_after == pytest.approx(120.0)

        acct = ledger.get_account("us-1")
        assert acct is not None
        assert acct.cash == pytest.approx(8_000.0)
        pos = acct.positions["NVDA"]
        assert pos.shares == 100
        assert pos.avg_cost == pytest.approx(120.0)
        assert pos.last_price == pytest.approx(120.0)

        # Marking at post-split close $121 has zero false drawdown, and trading passes the 12% collar.
        snap = ledger.record_nav("us-1", {"NVDA": 121.0}, as_of="2024-06-10")
        assert snap.equity == pytest.approx(20_100.0)
        assert snap.drawdown == pytest.approx(0.0)

        oms = PaperOMS(
            ledger=ledger,
            risk_gate=PreTradeRiskGate(
                PreTradeRiskLimits(price_collar_pct=0.12, max_single_weight=0.8)
            ),
        )
        report = oms.rebalance_to_weights(
            "us-1",
            {"NVDA": 0.70},
            {"NVDA": 121.0},
            rebalance_id="reb-post-split",
            as_of="2024-06-10",
        )
        assert report.rejected == []
        assert len(report.fills) == 1

    def test_fractional_split_pays_cash_in_lieu_and_preserves_unit_cost(
        self, tmp_path: Path
    ) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-frac", "Frac Desk", initial_cash=10_000.0, market="us")
        _seed_fill(ledger, "us-frac", symbol="ABC", shares=15, price=150.0, filled_at="2026-05-01")

        # 3-for-2 split on 15 shares -> 22.5 -> 22 whole shares + 0.5 share cash-in-lieu at $102.
        applied = ledger.apply_corporate_actions(
            "us-frac",
            [
                CorporateActionEvent(
                    symbol="ABC", ex_date="2026-05-05", action_type="split", value=1.5
                )
            ],
            as_of="2026-05-05",
            reference_prices={"ABC": 102.0},
        )
        assert len(applied) == 1
        rec = applied[0]
        assert rec.shares_after == 22
        assert rec.share_delta == 7
        assert rec.cash_delta == pytest.approx(51.0)
        assert rec.avg_cost_after == pytest.approx(100.0)

        acct = ledger.get_account("us-frac")
        assert acct is not None
        assert acct.positions["ABC"].shares == 22
        assert acct.positions["ABC"].avg_cost == pytest.approx(100.0)
        assert acct.cash == pytest.approx(10_000.0 - 15 * 150.0 + 51.0)

    def test_exact_integer_entitlement_never_drops_a_share_from_float_rounding(
        self, tmp_path: Path
    ) -> None:
        """Guards against IEEE-754 floor truncation (e.g. 30 * (10 / 3) == 99.99999999999999)."""
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-ieee", "IEEE Desk", initial_cash=10_000.0, market="us")
        _seed_fill(ledger, "us-ieee", symbol="XYZ", shares=30, price=100.0, filled_at="2026-05-01")

        applied = ledger.apply_corporate_actions(
            "us-ieee",
            [
                CorporateActionEvent(
                    symbol="XYZ", ex_date="2026-05-05", action_type="split", value=10.0 / 3.0
                )
            ],
            as_of="2026-05-05",
            reference_prices={"XYZ": 30.0},
        )
        assert len(applied) == 1
        assert applied[0].shares_after == 100
        assert applied[0].cash_delta == pytest.approx(0.0)

    def test_reverse_split_reduces_shares_and_can_liquidate_tiny_position_to_cash(
        self, tmp_path: Path
    ) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-rev", "Rev Desk", initial_cash=10_000.0, market="us")
        _seed_fill(
            ledger,
            "us-rev",
            symbol="BIG",
            shares=12,
            price=10.0,
            filled_at="2026-05-01",
            order_seq=1,
        )
        _seed_fill(
            ledger,
            "us-rev",
            symbol="TINY",
            shares=3,
            price=10.0,
            filled_at="2026-05-01",
            order_seq=2,
        )

        applied = ledger.apply_corporate_actions(
            "us-rev",
            [
                CorporateActionEvent(
                    symbol="BIG", ex_date="2026-05-05", action_type="split", value=0.2
                ),
                CorporateActionEvent(
                    symbol="TINY", ex_date="2026-05-05", action_type="split", value=0.2
                ),
            ],
            as_of="2026-05-05",
            reference_prices={"BIG": 50.0, "TINY": 50.0},
        )
        assert len(applied) == 2
        acct = ledger.get_account("us-rev")
        assert acct is not None
        # BIG: 12 * 0.2 = 2.4 -> 2 shares @ avg_cost 50, cash-in-lieu 0.4 * 50 = 20
        assert acct.positions["BIG"].shares == 2
        assert acct.positions["BIG"].avg_cost == pytest.approx(50.0)
        # TINY: 3 * 0.2 = 0.6 -> position closed, cash-in-lieu 0.6 * 50 = 30
        assert "TINY" not in acct.positions
        assert acct.cash == pytest.approx(10_000.0 - 150.0 + 20.0 + 30.0)


class TestDividendAndCombinedAccounting:
    def test_cash_dividend_credits_cash_keeps_avg_cost_and_conserves_total_return(
        self, tmp_path: Path
    ) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("cn-1", "CN Desk", initial_cash=200_000.0, market="cn")
        _seed_fill(
            ledger, "cn-1", symbol="600519", shares=100, price=1196.65, filled_at="2026-06-25"
        )
        ledger.record_nav("cn-1", {"600519": 1196.65}, as_of="2026-06-25")

        applied = ledger.apply_corporate_actions(
            "cn-1",
            [
                CorporateActionEvent(
                    symbol="600519",
                    ex_date="2026-06-26",
                    action_type="dividend",
                    value=28.02423,
                    source="cninfo",
                )
            ],
            as_of="2026-06-26",
        )
        assert len(applied) == 1
        assert applied[0].cash_delta == pytest.approx(2802.423, abs=1e-3)

        acct = ledger.get_account("cn-1")
        assert acct is not None
        # Cost basis is unchanged by a cash dividend; last_price adjusts for the pre-ex collar reference.
        assert acct.positions["600519"].avg_cost == pytest.approx(1196.65)
        assert acct.positions["600519"].last_price == pytest.approx(1196.65 - 28.02423, abs=1e-3)

        snap = ledger.record_nav("cn-1", {"600519": 1168.63}, as_of="2026-06-26")
        assert snap.equity == pytest.approx(200_000.0, abs=1.0)
        assert snap.drawdown == pytest.approx(0.0, abs=1e-4)

    def test_same_day_split_and_dividend_applies_split_first_regardless_of_input_order(
        self, tmp_path: Path
    ) -> None:
        """BYD 2025-07-29: 10送8转12派39.74 -> 3x split + 1.3246667 post-split dividend."""
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("cn-byd", "BYD Desk", initial_cash=100_000.0, market="cn")
        _seed_fill(
            ledger, "cn-byd", symbol="002594", shares=100, price=334.26, filled_at="2025-07-28"
        )
        ledger.record_nav("cn-byd", {"002594": 334.26}, as_of="2025-07-28")

        # Pass dividend BEFORE split on purpose to prove chronological/type ordering.
        applied = ledger.apply_corporate_actions(
            "cn-byd",
            [
                CorporateActionEvent(
                    symbol="002594",
                    ex_date="2025-07-29",
                    action_type="dividend",
                    value=3.974 / 3.0,
                    source="cninfo",
                ),
                CorporateActionEvent(
                    symbol="002594",
                    ex_date="2025-07-29",
                    action_type="split",
                    value=3.0,
                    source="cninfo",
                ),
            ],
            as_of="2025-07-29",
            reference_prices={"002594": 111.42},
        )
        assert [a.action_type for a in applied] == ["split", "dividend"]
        assert applied[0].shares_after == 300
        assert applied[1].entitled_shares == 300
        assert applied[1].cash_delta == pytest.approx(397.40, abs=1e-2)

        acct = ledger.get_account("cn-byd")
        assert acct is not None
        assert acct.positions["002594"].shares == 300
        assert acct.positions["002594"].avg_cost == pytest.approx(111.42)
        assert acct.cash == pytest.approx(100_000.0 - 33_426.0 + 397.40, abs=1e-2)

    def test_multiple_dividends_on_same_ex_date_coalesce(self, tmp_path: Path) -> None:
        """CATL 2026-04-22 regular + special dividend on the same ex-date."""
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("cn-catl", "CATL Desk", initial_cash=100_000.0, market="cn")
        _seed_fill(
            ledger, "cn-catl", symbol="300750", shares=100, price=440.0, filled_at="2026-04-21"
        )

        applied = ledger.apply_corporate_actions(
            "cn-catl",
            [
                CorporateActionEvent(
                    symbol="300750", ex_date="2026-04-22", action_type="dividend", value=2.178
                ),
                CorporateActionEvent(
                    symbol="300750", ex_date="2026-04-22", action_type="dividend", value=4.779
                ),
            ],
            as_of="2026-04-22",
        )
        assert len(applied) == 1
        assert applied[0].value == pytest.approx(6.957)
        assert applied[0].cash_delta == pytest.approx(695.70)

    def test_dividend_tax_rate_dial_reduces_credited_cash(self, tmp_path: Path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-tax", "Tax Desk", initial_cash=10_000.0, market="us")
        _seed_fill(ledger, "us-tax", symbol="AAPL", shares=100, price=200.0, filled_at="2026-11-10")

        applied = ledger.apply_corporate_actions(
            "us-tax",
            [
                CorporateActionEvent(
                    symbol="AAPL", ex_date="2026-11-12", action_type="dividend", value=1.0
                )
            ],
            as_of="2026-11-12",
            dividend_tax_rate=0.10,
        )
        assert applied[0].cash_delta == pytest.approx(90.0)


class TestEntitlementIdempotencyAndMigration:
    def test_bought_on_ex_date_or_sold_before_ex_date_or_future_ex_date_receives_nothing(
        self, tmp_path: Path
    ) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-ent", "Entitlement Desk", initial_cash=50_000.0, market="us")
        # AAPL bought ON ex-date (not entitled)
        _seed_fill(
            ledger,
            "us-ent",
            symbol="AAPL",
            shares=10,
            price=200.0,
            filled_at="2026-11-12",
            order_seq=1,
        )
        # MSFT bought and sold BEFORE ex-date (not entitled)
        _seed_fill(
            ledger,
            "us-ent",
            symbol="MSFT",
            shares=10,
            price=400.0,
            filled_at="2026-11-01",
            order_seq=2,
        )
        _seed_fill(
            ledger,
            "us-ent",
            symbol="MSFT",
            side="sell",
            shares=10,
            price=410.0,
            filled_at="2026-11-10",
            order_seq=3,
        )
        # NVDA held before ex-date, but event is in the future (ex_date > as_of)
        _seed_fill(
            ledger,
            "us-ent",
            symbol="NVDA",
            shares=10,
            price=150.0,
            filled_at="2026-11-01",
            order_seq=4,
        )

        applied = ledger.apply_corporate_actions(
            "us-ent",
            [
                CorporateActionEvent(
                    symbol="AAPL", ex_date="2026-11-12", action_type="dividend", value=1.0
                ),
                CorporateActionEvent(
                    symbol="MSFT", ex_date="2026-11-12", action_type="dividend", value=2.0
                ),
                CorporateActionEvent(
                    symbol="NVDA", ex_date="2026-11-20", action_type="dividend", value=0.25
                ),
            ],
            as_of="2026-11-12",
        )
        assert applied == []
        assert ledger.list_corporate_actions("us-ent") == []

    def test_catch_up_after_ex_date_buy_only_splits_pre_ex_shares(self, tmp_path: Path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-catch", "Catch-up Desk", initial_cash=200_000.0, market="us")
        # 100 pre-split shares at $1000
        _seed_fill(
            ledger,
            "us-catch",
            symbol="NVDA",
            shares=100,
            price=1000.0,
            filled_at="2024-06-07",
            order_seq=1,
        )
        # 50 post-split shares bought ON ex-date at $100 before corporate-action catch-up
        _seed_fill(
            ledger,
            "us-catch",
            symbol="NVDA",
            shares=50,
            price=100.0,
            filled_at="2024-06-10",
            order_seq=2,
        )

        applied = ledger.apply_corporate_actions(
            "us-catch",
            [
                CorporateActionEvent(
                    symbol="NVDA", ex_date="2024-06-10", action_type="split", value=10.0
                )
            ],
            as_of="2024-06-11",
            reference_prices={"NVDA": 100.0},
        )
        assert len(applied) == 1
        assert applied[0].entitled_shares == 100
        assert applied[0].share_delta == 900
        assert applied[0].shares_after == 1050
        acct = ledger.get_account("us-catch")
        assert acct is not None
        assert acct.positions["NVDA"].shares == 1050
        # Total cost basis = 100*1000 + 50*100 = 105,000 -> 105,000 / 1050 = $100.00
        assert acct.positions["NVDA"].avg_cost == pytest.approx(100.0)

    def test_idempotent_reapplication_and_audit_listing(self, tmp_path: Path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("us-idem", "Idem Desk", initial_cash=10_000.0, market="us")
        _seed_fill(ledger, "us-idem", symbol="AAPL", shares=10, price=200.0, filled_at="2026-11-10")
        event = CorporateActionEvent(
            symbol="AAPL", ex_date="2026-11-12", action_type="dividend", value=0.5
        )

        first = ledger.apply_corporate_actions("us-idem", [event], as_of="2026-11-12")
        second = ledger.apply_corporate_actions("us-idem", [event], as_of="2026-11-13")
        assert len(first) == 1
        assert second == []
        history = ledger.list_corporate_actions("us-idem")
        assert len(history) == 1
        assert history[0]["symbol"] == "AAPL"
        assert history[0]["cash_delta"] == pytest.approx(5.0)

    def test_existing_database_without_corporate_actions_table_upgrades_cleanly(
        self, tmp_path: Path
    ) -> None:
        db = tmp_path / "legacy.db"
        with sqlite3.connect(db) as conn:
            conn.execute("""
                CREATE TABLE quant_accounts (
                    account_id TEXT PRIMARY KEY, name TEXT NOT NULL, market TEXT NOT NULL,
                    initial_cash REAL NOT NULL, cash REAL NOT NULL, peak_equity REAL NOT NULL,
                    kill_switch_active INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """)
            conn.execute(
                "INSERT INTO quant_accounts VALUES ('old', 'Legacy', 'us', 1000, 1000, 1000, 0, '2026-01-01', '2026-01-01')"
            )
        ledger = QuantLedger(db_path=db)
        assert ledger.get_account("old") is not None
        assert ledger.list_corporate_actions("old") == []
