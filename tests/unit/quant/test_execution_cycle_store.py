"""Tests for persistent paper-trading daily cycle audit storage (CycleRunStore)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from app.quant.execution.cycle_store import (
    MAX_CYCLE_HISTORY_LIMIT,
    TRIGGER_SOURCE_MANUAL,
    TRIGGER_SOURCE_SCHEDULED,
)
from app.quant.execution.daily_cycle import PaperCycleState, run_paper_daily_cycle
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.mandate import PaperMandate


def _sample_result(
    ran_at: str,
    *,
    as_of: str | None = "2026-12-03",
    accounts: list[dict] | None = None,
    error: str | None = None,
) -> dict:
    rows = accounts if accounts is not None else [{"account_id": "desk-1", "status": "marked"}]
    summary = {"total": len(rows), "marked": 0, "rebalanced": 0, "skipped": 0, "failed": 0}
    for row in rows:
        summary[row["status"]] += 1
    payload: dict = {
        "ran_at": ran_at,
        "as_of": as_of,
        "accounts": rows,
        "summary": summary,
    }
    if error is not None:
        payload["error"] = error
    return payload


class TestCycleRunStore:
    def test_record_and_list_cycle_runs_newest_first_with_metadata(self, tmp_path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "cycle_store.db")

        first = ledger.record_cycle_run(
            result=_sample_result(
                "2026-12-02T16:00:00",
                as_of="2026-12-02",
                accounts=[{"account_id": "desk-1", "status": "marked"}],
            ),
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
            duration_ms=420,
        )
        second = ledger.record_cycle_run(
            result=_sample_result(
                "2026-12-03T16:05:00",
                as_of="2026-12-03",
                accounts=[
                    {"account_id": "desk-1", "status": "rebalanced"},
                    {"account_id": "desk-2", "status": "skipped"},
                ],
            ),
            trigger_source=TRIGGER_SOURCE_MANUAL,
            account_filter="desk-1",
            duration_ms=915,
        )

        runs = ledger.list_cycle_runs(limit=10)
        assert [r["run_id"] for r in runs] == [second.run_id, first.run_id]
        assert runs[0]["trigger_source"] == TRIGGER_SOURCE_MANUAL
        assert runs[0]["account_filter"] == "desk-1"
        assert runs[0]["duration_ms"] == 915
        assert runs[0]["summary"] == {
            "total": 2,
            "marked": 0,
            "rebalanced": 1,
            "skipped": 1,
            "failed": 0,
        }
        assert runs[0]["result"]["ran_at"] == "2026-12-03T16:05:00"
        assert runs[1]["trigger_source"] == TRIGGER_SOURCE_SCHEDULED
        assert runs[1]["account_filter"] is None

        compact = ledger.list_cycle_runs(limit=10, include_result=False)
        assert "result" not in compact[0]
        assert compact[0]["run_id"] == second.run_id

        latest = ledger.get_latest_cycle_run()
        assert latest is not None
        assert latest["run_id"] == second.run_id

        latest_fleet = ledger.get_latest_cycle_run(full_fleet_only=True)
        assert latest_fleet is not None
        assert latest_fleet["run_id"] == first.run_id

    def test_list_cycle_runs_filters_by_account_and_trigger_source(self, tmp_path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "filter.db")

        r_fleet = ledger.record_cycle_run(
            result=_sample_result(
                "2026-12-01T16:00:00",
                accounts=[
                    {"account_id": "desk-a", "status": "marked"},
                    {"account_id": "desk-b", "status": "rebalanced"},
                ],
            ),
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
        )
        r_only_a = ledger.record_cycle_run(
            result=_sample_result(
                "2026-12-02T10:00:00",
                accounts=[{"account_id": "desk-a", "status": "marked"}],
            ),
            trigger_source=TRIGGER_SOURCE_MANUAL,
            account_filter="desk-a",
        )
        r_only_b = ledger.record_cycle_run(
            result=_sample_result(
                "2026-12-03T10:00:00",
                accounts=[{"account_id": "desk-b", "status": "failed"}],
            ),
            trigger_source=TRIGGER_SOURCE_MANUAL,
            account_filter="desk-b",
        )

        # Filtering by desk-a returns targeted desk-a runs plus full-fleet runs touching desk-a.
        for_a = ledger.list_cycle_runs(account_id="desk-a")
        assert [r["run_id"] for r in for_a] == [r_only_a.run_id, r_fleet.run_id]

        for_b_manual = ledger.list_cycle_runs(
            account_id="desk-b", trigger_source=TRIGGER_SOURCE_MANUAL
        )
        assert [r["run_id"] for r in for_b_manual] == [r_only_b.run_id]

        scheduled_only = ledger.list_cycle_runs(trigger_source=TRIGGER_SOURCE_SCHEDULED)
        assert [r["run_id"] for r in scheduled_only] == [r_fleet.run_id]

    def test_record_enforces_retention_and_limit_bounds(self, tmp_path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "retention.db")

        recorded_ids = []
        for day in range(1, 6):
            rec = ledger.record_cycle_run(
                result=_sample_result(f"2026-12-0{day}T16:00:00", as_of=f"2026-12-0{day}"),
                retention=3,
            )
            recorded_ids.append(rec.run_id)

        runs = ledger.list_cycle_runs(limit=MAX_CYCLE_HISTORY_LIMIT + 50)
        assert [r["run_id"] for r in runs] == list(reversed(recorded_ids[-3:]))
        assert len(ledger.list_cycle_runs(limit=0)) == 1

    def test_validation_rejects_bad_trigger_source_and_negative_duration(self, tmp_path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "validate.db")
        sample = _sample_result("2026-12-03T16:00:00")

        with pytest.raises(ValueError, match="trigger_source"):
            ledger.record_cycle_run(result=sample, trigger_source="cron_magic")
        with pytest.raises(ValueError, match="duration_ms"):
            ledger.record_cycle_run(result=sample, duration_ms=-1)
        with pytest.raises(ValueError, match="retention"):
            ledger.record_cycle_run(result=sample, retention=0)
        with pytest.raises(ValueError, match="trigger_source"):
            ledger.list_cycle_runs(trigger_source="invalid")

    def test_has_cycle_run_since_respects_cutoff_errors_and_fleet_scope(self, tmp_path) -> None:
        ledger = QuantLedger(db_path=tmp_path / "since.db")
        cutoff = "2026-12-03T16:00:00"

        assert ledger.has_cycle_run_since(cutoff) is False

        # Run before cutoff does not satisfy today's trigger.
        ledger.record_cycle_run(result=_sample_result("2026-12-03T15:59:59"))
        assert ledger.has_cycle_run_since(cutoff) is False

        # Single-account manual run after cutoff does not satisfy full-fleet catch-up.
        ledger.record_cycle_run(
            result=_sample_result("2026-12-03T16:01:00"),
            account_filter="desk-1",
        )
        assert ledger.has_cycle_run_since(cutoff, full_fleet_only=True) is False
        assert ledger.has_cycle_run_since(cutoff, full_fleet_only=False) is True

        # Top-level errored fleet run after cutoff must still allow retry on restart.
        ledger.record_cycle_run(
            result=_sample_result("2026-12-03T16:02:00", accounts=[], error="db locked"),
        )
        assert ledger.has_cycle_run_since(cutoff, full_fleet_only=True) is False

        # Successful full-fleet run after cutoff satisfies today's trigger.
        ledger.record_cycle_run(
            result=_sample_result("2026-12-03T16:05:00"),
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
        )
        assert ledger.has_cycle_run_since(cutoff, full_fleet_only=True) is True

    def test_cycle_runs_survive_reopen_and_upgrade_older_ledger_db(self, tmp_path) -> None:
        db_path = tmp_path / "legacy.db"
        # Simulate a database created before quant_daily_cycle_runs existed.
        conn = sqlite3.connect(str(db_path))
        conn.execute("""
            CREATE TABLE quant_accounts (
                account_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                market TEXT NOT NULL DEFAULT 'us',
                initial_cash REAL NOT NULL,
                cash REAL NOT NULL,
                peak_equity REAL NOT NULL,
                kill_switch_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """)
        conn.commit()
        conn.close()

        ledger = QuantLedger(db_path=db_path)
        saved = ledger.record_cycle_run(
            result=_sample_result("2026-12-03T16:00:00"),
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
            duration_ms=250,
        )

        reopened = QuantLedger(db_path=db_path)
        latest = reopened.get_latest_cycle_run()
        assert latest is not None
        assert latest["run_id"] == saved.run_id
        assert latest["duration_ms"] == 250

    @pytest.mark.asyncio
    async def test_run_paper_daily_cycle_persists_success_and_top_level_failure(
        self, tmp_path, make_panel
    ) -> None:
        panel = make_panel(end="2026-12-02")
        ledger = QuantLedger(db_path=tmp_path / "persist_cycle.db")
        ledger.create_account("a-1", "Desk 1", initial_cash=100_000.0, market="us")
        ledger.set_mandate(
            "a-1",
            PaperMandate(
                universe="us_core_leaders",
                strategies=("cross_sectional", "defensive"),
                rebalance_freq="monthly",
            ),
        )

        async def _loader(**kwargs):
            return panel, {}

        async def _no_actions(symbols, **kwargs):
            return {sym: [] for sym in symbols}

        state = PaperCycleState()
        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader,
            marks_fetcher=None,
            actions_fetcher=_no_actions,
            state=state,
            now=datetime(2026, 12, 2, 16, 0, 0),
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
        )

        runs = ledger.list_cycle_runs(limit=5)
        assert len(runs) == 1
        assert runs[0]["trigger_source"] == TRIGGER_SOURCE_SCHEDULED
        assert runs[0]["account_filter"] is None
        assert runs[0]["duration_ms"] >= 0
        assert runs[0]["as_of"] == "2026-12-02"
        assert runs[0]["result"] == result

        # Top-level cycle error is also persisted so restarts see the failure.
        class _BrokenLedger(QuantLedger):
            def list_mandated_account_ids(self, *, enabled_only: bool = True) -> list[str]:
                raise RuntimeError("catalog offline")

        broken = _BrokenLedger(db_path=tmp_path / "persist_cycle.db")
        with pytest.raises(RuntimeError, match="catalog offline"):
            await run_paper_daily_cycle(
                ledger=broken,
                loader=_loader,
                marks_fetcher=None,
                actions_fetcher=_no_actions,
                state=state,
                now=datetime(2026, 12, 3, 16, 0, 0),
                trigger_source=TRIGGER_SOURCE_MANUAL,
            )

        runs_after = ledger.list_cycle_runs(limit=5)
        assert len(runs_after) == 2
        assert runs_after[0]["error"] == "catalog offline"
        assert runs_after[0]["trigger_source"] == TRIGGER_SOURCE_MANUAL
