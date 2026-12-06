"""Tests for PaperBroker, SQLite QuantLedger persistence, and end-to-end PaperOMS."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from app.backtest.costs import US_STOCK, ZERO
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.ledger_migrations import migrate_account_scoped_orders
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits

# A client order id is built from the rebalance, the side, and the symbol, so it repeats
# across accounts. The tables below are the ledger as every release before order keys
# were scoped to the account created it: the id alone was the key, which let only the
# first of two accounts trading the same stock on the same day through.
_LEGACY_ACCOUNTS_DDL = """
    CREATE TABLE quant_accounts (
        account_id TEXT PRIMARY KEY, name TEXT NOT NULL, market TEXT NOT NULL,
        initial_cash REAL NOT NULL, cash REAL NOT NULL, peak_equity REAL NOT NULL,
        kill_switch_active INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    INSERT INTO quant_accounts VALUES
        ('a1', 'Acct 1', 'cn', 1000000, 900000, 1000000, 0, '2025-01-01', '2025-01-01'),
        ('a2', 'Acct 2', 'cn', 1000000, 1000000, 1000000, 0, '2025-01-01', '2025-01-01');
"""
_LEGACY_ORDERS_DDL = """
    CREATE TABLE quant_orders (
        client_order_id TEXT PRIMARY KEY, rebalance_id TEXT NOT NULL,
        account_id TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
        shares INTEGER NOT NULL, reference_price REAL NOT NULL,
        status TEXT NOT NULL, reject_reasons TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL
    );
    INSERT INTO quant_orders VALUES
        ('auto-2025-04-25:buy:600519', 'auto-2025-04-25', 'a1', '600519', 'buy', 100, 1500.0,
         'filled', '[]', '2025-04-25');
"""
_LEGACY_FILLS_DDL = """
    CREATE TABLE quant_fills (
        fill_id TEXT PRIMARY KEY, client_order_id TEXT UNIQUE NOT NULL,
        rebalance_id TEXT NOT NULL, account_id TEXT NOT NULL, symbol TEXT NOT NULL,
        side TEXT NOT NULL, shares INTEGER NOT NULL, fill_price REAL NOT NULL,
        gross_value REAL NOT NULL, commission_and_tax REAL NOT NULL,
        slippage_cost REAL NOT NULL, impact_cost REAL NOT NULL, realized_pnl REAL NOT NULL,
        filled_at TEXT NOT NULL
    );
    INSERT INTO quant_fills VALUES
        ('fill-legacy-1', 'auto-2025-04-25:buy:600519', 'auto-2025-04-25', 'a1', '600519',
         'buy', 100, 1500.0, 150000.0, 45.0, 30.0, 0.0, 0.0, '2025-04-25');
"""
# The one shape a rebuild cannot carry across: a column the current table expects is
# missing, so copying the rows fails after the table has already been renamed.
_ORDERS_WITHOUT_REJECT_REASONS_DDL = """
    CREATE TABLE quant_orders (
        client_order_id TEXT PRIMARY KEY, rebalance_id TEXT NOT NULL,
        account_id TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
        shares INTEGER NOT NULL, reference_price REAL NOT NULL, status TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    INSERT INTO quant_orders VALUES
        ('auto-2025-04-25:buy:600519', 'auto-2025-04-25', 'a1', '600519', 'buy', 100, 1500.0,
         'filled', '2025-04-25');
"""


def _legacy_ledger_file(db_path: Path, orders_ddl: str = _LEGACY_ORDERS_DDL) -> None:
    """Write a ledger file as a release before account-scoped order keys left it."""
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(_LEGACY_ACCOUNTS_DDL + orders_ddl + _LEGACY_FILLS_DDL)
    finally:
        conn.close()


def _table_names(db_path: Path) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    finally:
        conn.close()
    return {str(row[0]) for row in rows}


def _primary_key(db_path: Path, table: str) -> tuple[str, ...]:
    """The columns of ``table``'s primary key, in key order."""
    conn = sqlite3.connect(db_path)
    try:
        keyed = [
            (int(row[5]), str(row[1]))
            for row in conn.execute(f"PRAGMA table_info({table})")
            if row[5]
        ]
    finally:
        conn.close()
    return tuple(name for _, name in sorted(keyed))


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
                lot_size=1,
                turnover_deadband=0.0,
                cash_buffer_pct=0.02,
                fit_target_to_capital=False,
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


class TestAccountScopedOrderKeys:
    """``client_order_id`` is unique within an account, not across the whole ledger."""

    def test_globally_keyed_tables_are_rebuilt_losslessly_on_open(self, tmp_path):
        db_path = tmp_path / "legacy.db"
        _legacy_ledger_file(db_path)

        # What the old key did to the second account, on the untouched file.
        raw = sqlite3.connect(db_path)
        with pytest.raises(sqlite3.IntegrityError, match="client_order_id"):
            raw.execute(
                "INSERT INTO quant_orders VALUES (?, 'auto-2025-04-25', 'a2', '600519', 'buy',"
                " 100, 1500.0, 'filled', '[]', '2025-04-25')",
                ("auto-2025-04-25:buy:600519",),
            )
        raw.close()

        # Opening the ledger moves both tables: every row is still there...
        ledger = QuantLedger(db_path=db_path)
        [legacy_fill] = ledger.list_fills("a1")
        assert legacy_fill["client_order_id"] == "auto-2025-04-25:buy:600519"
        assert legacy_fill["gross_value"] == pytest.approx(150_000.0)
        [legacy_order] = ledger.list_orders("a1")
        assert legacy_order["status"] == "filled"

        # ...and the order that reuses the first account's id is accepted.
        report = PaperOMS(ledger=ledger).rebalance_to_weights(
            "a2",
            {"600519": 0.15},
            {"600519": 1500.0},
            rebalance_id="auto-2025-04-25",
            as_of="2025-04-25",
        )
        assert [fill.client_order_id for fill in report.fills] == ["auto-2025-04-25:buy:600519"]

        # The rebuilt tables are recognised the next time the ledger is opened.
        reopened = QuantLedger(db_path=db_path)
        assert len(reopened.list_fills("a1")) == 1
        assert len(reopened.list_fills("a2")) == 1
        assert not [name for name in _table_names(db_path) if "legacy" in name]

    def test_tables_already_scoped_to_the_account_are_left_alone(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "current.db")
        ledger.create_account("a1", "Acct 1", initial_cash=200_000.0)
        PaperOMS(ledger=ledger).rebalance_to_weights(
            "a1", {"AAPL": 0.20}, {"AAPL": 100.0}, rebalance_id="2026-01-05", as_of="2026-01-05"
        )
        fills_before = len(ledger.list_fills("a1"))
        assert fills_before == 1

        statements: list[str] = []
        conn = sqlite3.connect(ledger.db_path)
        try:
            conn.set_trace_callback(statements.append)
            migrate_account_scoped_orders(conn)
        finally:
            conn.set_trace_callback(None)
            conn.close()

        # The schema was inspected, and nothing was renamed, created, or rewritten.
        assert any("index_list" in statement for statement in statements)
        assert [
            s
            for s in statements
            if s.lstrip().upper().startswith(("ALTER", "CREATE", "DROP", "INSERT"))
        ] == []
        assert len(ledger.list_fills("a1")) == fills_before

    def test_a_plain_index_on_the_pair_is_not_mistaken_for_the_key(self, tmp_path):
        db_path = tmp_path / "indexed.db"
        _legacy_ledger_file(db_path)
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE INDEX orders_by_account ON quant_orders(account_id, client_order_id)")
        conn.commit()
        conn.close()

        # Only a unique index makes the id unique per account, so the table is rebuilt.
        QuantLedger(db_path=db_path)

        assert _primary_key(db_path, "quant_orders") == ("account_id", "client_order_id")

    def test_a_rebuild_that_fails_part_way_leaves_the_ledger_as_it_was(self, tmp_path):
        db_path = tmp_path / "uncopyable.db"
        _legacy_ledger_file(db_path, orders_ddl=_ORDERS_WITHOUT_REJECT_REASONS_DDL)
        names_before = _table_names(db_path)

        # The ledger refuses to open rather than hand out a half-moved file...
        with pytest.raises(sqlite3.OperationalError, match="reject_reasons"):
            QuantLedger(db_path=db_path)

        # ...so both orders and fills keep their rows under their original names.
        names_after = _table_names(db_path)
        assert names_before <= names_after
        assert not [name for name in names_after if "legacy" in name]
        conn = sqlite3.connect(db_path)
        try:
            assert conn.execute("SELECT COUNT(*) FROM quant_orders").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM quant_fills").fetchone()[0] == 1
        finally:
            conn.close()

    def test_inside_a_transaction_the_caller_opened_the_caller_decides(self, tmp_path):
        rolled_back, committed = tmp_path / "rolled_back.db", tmp_path / "committed.db"
        for db_path in (rolled_back, committed):
            _legacy_ledger_file(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute("BEGIN")
            migrate_account_scoped_orders(conn)
            # Still open: keeping the move, or undoing it, is the caller's to decide.
            assert conn.in_transaction
            if db_path == rolled_back:
                conn.rollback()
            else:
                conn.commit()
            conn.close()

        assert _primary_key(rolled_back, "quant_orders") == ("client_order_id",)
        assert _primary_key(committed, "quant_orders") == ("account_id", "client_order_id")
