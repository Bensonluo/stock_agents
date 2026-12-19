"""Tests for paper-account mandates and trading-rule fidelity in the SQLite ledger."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace

import pandas as pd
import pytest

from app.backtest.costs import ZERO
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.mandate_store import migrate_mandate_schema
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits


def _cn_oms(ledger: QuantLedger, **rebalance_kwargs) -> PaperOMS:
    """CN paper OMS with zero friction, planning on the target as written.

    The capital fit stays off so that the lot, lock and turnover rules are read
    on the weights the test hands in.
    """
    config = RebalanceConfig(fit_target_to_capital=False, **rebalance_kwargs)
    return PaperOMS(
        ledger=ledger,
        broker=PaperBroker(cost_model=ZERO),
        risk_gate=PreTradeRiskGate(
            PreTradeRiskLimits(max_single_weight=0.50, max_single_order_pct=0.50)
        ),
        rebalance_config=config,
    )


def _cn_account(db_path) -> QuantLedger:
    ledger = QuantLedger(db_path=db_path)
    ledger.create_account("cn-1", "CN Paper", initial_cash=200_000.0, market="cn")
    return ledger


class TestBoardLotFidelity:
    def test_cn_account_rounds_orders_to_board_lots_when_config_is_supplied(self, tmp_path):
        """An explicit ``RebalanceConfig`` must not silently drop the A-share 100-share lot rule."""
        ledger = _cn_account(tmp_path / "lots.db")
        oms = _cn_oms(ledger, turnover_deadband=0.0)

        # 30% of 200k at 400.0 -> 150.0 shares: lot-rounded to 100, not 150.
        report = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.30}),
            {"600519": 400.0},
            rebalance_id="lots-1",
            as_of="2026-12-02",
        )

        assert len(report.fills) == 1
        assert report.fills[0].shares == 100

    def test_us_account_keeps_single_share_rounding_with_config(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "us.db")
        ledger.create_account("us-1", "US Paper", initial_cash=200_000.0, market="us")
        oms = PaperOMS(
            ledger=ledger,
            broker=PaperBroker(cost_model=ZERO),
            risk_gate=PreTradeRiskGate(
                PreTradeRiskLimits(max_single_weight=0.50, max_single_order_pct=0.50)
            ),
            rebalance_config=RebalanceConfig(turnover_deadband=0.0, fit_target_to_capital=False),
        )

        report = oms.rebalance_to_weights(
            "us-1",
            pd.Series({"AAPL": 0.30}),
            {"AAPL": 400.0},
            rebalance_id="us-lots-1",
            as_of="2026-12-02",
        )

        assert len(report.fills) == 1
        assert report.fills[0].shares == 150


class TestTPlusOneDayAwareness:
    def test_same_day_mark_to_market_keeps_cn_t_plus_1_lock(self, tmp_path):
        ledger = _cn_account(tmp_path / "t1.db")
        oms = _cn_oms(ledger)
        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )

        # Later the same trading day: an end-of-day mark must not release same-day buys.
        oms.mark_to_market("cn-1", {"600519": 101.0}, as_of="2026-12-02")
        assert ledger.get_account("cn-1").positions["600519"].bought_today == 800

        blocked = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.0}),
            {"600519": 101.0},
            rebalance_id="sell-same-day",
            as_of="2026-12-02",
        )
        assert blocked.fills == []
        assert any("t_plus_1_lock" in v for v in blocked.rejected[0].violations)

        # The next trading day's mark releases the lock.
        oms.mark_to_market("cn-1", {"600519": 102.0}, as_of="2026-12-03")
        assert ledger.get_account("cn-1").positions["600519"].bought_today == 0
        released = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.0}),
            {"600519": 102.0},
            rebalance_id="sell-next-day",
            as_of="2026-12-03",
        )
        assert len(released.fills) == 1
        assert released.fills[0].side == "sell"

    def test_next_day_rebalance_releases_lock_without_prior_mark(self, tmp_path):
        ledger = _cn_account(tmp_path / "t1b.db")
        oms = _cn_oms(ledger)
        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )

        # First ledger action of the new trading day is the rebalance itself.
        report = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.0}),
            {"600519": 102.0},
            rebalance_id="sell-next-day",
            as_of="2026-12-03",
        )

        assert len(report.fills) == 1
        assert report.rejected == []

    def test_new_day_buys_stay_locked_after_roll(self, tmp_path):
        ledger = _cn_account(tmp_path / "t1c.db")
        oms = _cn_oms(ledger)
        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )

        # Day 2: top up to the gate's single-name cap, then try to liquidate everything.
        # Only the day-2 tranche stays locked; the rolled day-1 tranche is sellable.
        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.50}),
            {"600519": 100.0},
            rebalance_id="buy-2",
            as_of="2026-12-03",
        )
        assert ledger.get_account("cn-1").positions["600519"].bought_today == 200

        blocked = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.0}),
            {"600519": 100.0},
            rebalance_id="sell-2",
            as_of="2026-12-03",
        )
        assert blocked.fills == []
        assert any("t_plus_1_lock" in v for v in blocked.rejected[0].violations)

    def test_reset_flag_off_never_releases_lock(self, tmp_path):
        ledger = _cn_account(tmp_path / "t1d.db")
        oms = _cn_oms(ledger)
        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )

        oms.mark_to_market("cn-1", {"600519": 102.0}, as_of="2026-12-03", reset_t_plus_1=False)

        assert ledger.get_account("cn-1").positions["600519"].bought_today == 800


class TestNavHistoryTurnover:
    def test_same_day_remark_keeps_the_recorded_turnover(self, tmp_path):
        ledger = _cn_account(tmp_path / "turnover.db")
        oms = _cn_oms(ledger)
        report = oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )
        assert report.nav_snapshot.turnover == pytest.approx(0.20)

        # An end-of-day re-mark must not erase how much the day's rebalance traded.
        snap = oms.mark_to_market("cn-1", {"600519": 101.0}, as_of="2026-12-02")

        assert snap.turnover == pytest.approx(0.20)
        assert ledger.get_nav_row("cn-1", "2026-12-02")["turnover"] == pytest.approx(0.20)
        assert oms.mark_to_market("cn-1", {"600519": 101.0}, as_of="2026-12-03").turnover == 0.0


class TestPaperMandatePersistence:
    def test_mandate_round_trip_update_and_delete(self, tmp_path):
        db_path = tmp_path / "mandate.db"
        ledger = QuantLedger(db_path=db_path)
        ledger.create_account("m-1", "Mandated Desk", initial_cash=100_000.0)
        assert ledger.get_mandate("m-1") is None

        mandate = PaperMandate(
            universe="us_core_leaders",
            strategies=("defensive", "dual_momentum"),
            rebalance_freq="weekly",
        )
        assert ledger.set_mandate("m-1", mandate) == mandate

        # Survives a full process restart on the same SQLite file.
        reopened = QuantLedger(db_path=db_path)
        assert reopened.get_mandate("m-1") == mandate

        reopened.set_mandate("m-1", replace(mandate, enabled=False))
        assert reopened.get_mandate("m-1").enabled is False

        assert reopened.delete_mandate("m-1") is True
        assert reopened.get_mandate("m-1") is None
        assert reopened.delete_mandate("m-1") is False

    def test_custom_symbol_mandate_round_trips_through_json(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "symbols.db")
        ledger.create_account("m-2", "Symbols Desk", initial_cash=100_000.0)
        mandate = PaperMandate(symbols=("AAPL", "MSFT"), strategies=("defensive",))

        ledger.set_mandate("m-2", mandate)

        assert ledger.get_mandate("m-2") == mandate

    def test_set_mandate_rejects_unknown_account(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "unknown.db")
        with pytest.raises(KeyError):
            ledger.set_mandate("ghost", PaperMandate(universe="us_core_leaders"))

    def test_pending_build_is_set_by_every_save_and_cleared_for_the_built_mandate(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "pending.db")
        ledger.create_account("m-1", "Mandated Desk", initial_cash=100_000.0)
        mandate = PaperMandate(universe="us_core_leaders", strategies=("defensive",))
        paused = replace(mandate, enabled=False)
        assert ledger.needs_build("m-1") is False  # no mandate, nothing to build

        ledger.set_mandate("m-1", mandate)
        assert ledger.needs_build("m-1") is True

        # Cleared only by naming the mandate that is stored, enabled state included.
        assert ledger.clear_pending_build("m-1", paused) is False
        assert ledger.needs_build("m-1") is True
        assert ledger.clear_pending_build("m-1", replace(mandate, target_vol=0.11)) is False
        assert ledger.needs_build("m-1") is True
        assert ledger.clear_pending_build("m-1", mandate) is True
        assert ledger.needs_build("m-1") is False
        assert ledger.clear_pending_build("m-1", mandate) is True  # repeating is harmless
        assert ledger.needs_build("ghost") is False

        # Saving again, even the same content, asks for one more build...
        ledger.set_mandate("m-1", mandate)
        assert ledger.needs_build("m-1") is True
        ledger.set_mandate("m-1", paused)
        assert ledger.needs_build("m-1") is True
        # ...and removing the mandate leaves nothing to build.
        ledger.delete_mandate("m-1")
        assert ledger.needs_build("m-1") is False

    def test_mandate_table_from_before_build_on_save_is_migrated(self, tmp_path):
        db_path = tmp_path / "legacy.db"
        mandate = PaperMandate(universe="us_core_leaders", strategies=("defensive",))
        raw = sqlite3.connect(db_path)
        raw.executescript("""
            CREATE TABLE quant_accounts (account_id TEXT PRIMARY KEY);
            CREATE TABLE quant_account_mandates (
                account_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                config_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """)
        raw.execute(
            "INSERT INTO quant_account_mandates VALUES ('old-1', 1, ?, 't0', 't0')",
            (json.dumps(mandate.to_dict(), sort_keys=True),),
        )
        raw.commit()
        raw.close()

        ledger = QuantLedger(db_path=db_path)

        # The stored mandate reads back and is owed its one build.
        assert ledger.get_mandate("old-1") == mandate
        assert ledger.needs_build("old-1") is True
        assert ledger.clear_pending_build("old-1", mandate) is True
        # Opening the same file again finds the column in place.
        assert QuantLedger(db_path=db_path).needs_build("old-1") is False

    def test_migration_tolerates_a_column_added_by_a_concurrent_opener(self):
        class _Connection:
            # The column check runs before the other process commits its own migration.
            failure = "duplicate column name: pending_build"

            def execute(self, sql, *args):
                if sql.startswith("PRAGMA"):
                    return []
                raise sqlite3.OperationalError(self.failure)

        migrate_mandate_schema(_Connection())  # does not raise

        class _LockedConnection(_Connection):
            failure = "database is locked"

        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            migrate_mandate_schema(_LockedConnection())

    def test_has_rebalance_and_nav_row_reflect_ledger_history(self, tmp_path):
        ledger = _cn_account(tmp_path / "hist.db")
        oms = _cn_oms(ledger)
        assert ledger.has_rebalance("cn-1", "buy-1") is False

        oms.rebalance_to_weights(
            "cn-1",
            pd.Series({"600519": 0.40}),
            {"600519": 100.0},
            rebalance_id="buy-1",
            as_of="2026-12-02",
        )

        assert ledger.has_rebalance("cn-1", "buy-1") is True
        row = ledger.get_nav_row("cn-1", "2026-12-02")
        assert row is not None
        assert row["turnover"] == pytest.approx(0.20, abs=1e-6)
        assert ledger.get_nav_row("cn-1", "2026-12-03") is None


class TestMandateSelectionBuffer:
    def test_a_mandate_names_no_buffer_unless_asked(self):
        mandate = PaperMandate(symbols=("AAPL",), strategies=("cross_sectional",))

        assert mandate.selection_buffer == 0.0

    def test_a_mandate_keeps_its_buffer_through_storage(self):
        mandate = PaperMandate(symbols=("AAPL",), selection_buffer=0.5)

        assert (
            PaperMandate.from_dict(json.loads(json.dumps(mandate.to_dict()))).selection_buffer
            == 0.5
        )

    def test_a_mandate_stored_before_the_field_existed_reads_as_no_buffer(self):
        row = {"symbols": ["AAPL"], "strategies": ["cross_sectional"], "rebalance_freq": "weekly"}

        assert PaperMandate.from_dict(row).selection_buffer == 0.0

    @pytest.mark.parametrize("buffer", [-0.1, 1.5])
    def test_a_mandate_refuses_a_buffer_outside_0_to_1(self, buffer):
        with pytest.raises(ValueError, match="selection_buffer"):
            PaperMandate(symbols=("AAPL",), selection_buffer=buffer)
