"""Mixin adding persistent paper-trading daily-cycle audit storage to QuantLedger.

Each daily cycle execution (manual or scheduled, success or top-level failure) is
recorded in ``quant_daily_cycle_runs`` with bounded retention so restarts preserve
the last run report, skip redundant restart catch-ups, and expose an audit log.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import uuid4

from app.quant.service import sanitize_json

TRIGGER_SOURCE_MANUAL = "manual"
TRIGGER_SOURCE_SCHEDULED = "scheduled"
VALID_TRIGGER_SOURCES = frozenset({TRIGGER_SOURCE_MANUAL, TRIGGER_SOURCE_SCHEDULED})

DEFAULT_CYCLE_HISTORY_LIMIT = 20
MAX_CYCLE_HISTORY_LIMIT = 100
DEFAULT_CYCLE_RETENTION = 365

CYCLE_RUNS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_daily_cycle_runs (
    run_id TEXT PRIMARY KEY,
    ran_at TEXT NOT NULL,
    as_of TEXT,
    trigger_source TEXT NOT NULL DEFAULT 'manual',
    account_filter TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    total_accounts INTEGER NOT NULL DEFAULT 0,
    marked_count INTEGER NOT NULL DEFAULT 0,
    rebalanced_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    result_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_quant_daily_cycle_runs_ran_at
    ON quant_daily_cycle_runs (ran_at DESC, run_id DESC);
"""


@dataclass(frozen=True)
class CycleRunRecord:
    """Immutable audit record of one paper-trading daily cycle invocation."""

    run_id: str
    ran_at: str
    as_of: str | None
    trigger_source: str
    account_filter: str | None
    duration_ms: int
    summary: dict[str, int]
    error: str | None
    result: dict[str, Any]

    def to_dict(self, *, include_result: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "run_id": self.run_id,
            "ran_at": self.ran_at,
            "as_of": self.as_of,
            "trigger_source": self.trigger_source,
            "account_filter": self.account_filter,
            "duration_ms": self.duration_ms,
            "summary": dict(self.summary),
            "error": self.error,
        }
        if include_result:
            payload["result"] = self.result
        return payload


def _validate_trigger_source(trigger_source: str) -> str:
    if trigger_source not in VALID_TRIGGER_SOURCES:
        raise ValueError(
            f"Unsupported trigger_source {trigger_source!r}; "
            f"expected one of {sorted(VALID_TRIGGER_SOURCES)}"
        )
    return trigger_source


def _row_to_record(row: sqlite3.Row) -> CycleRunRecord:
    raw_result = json.loads(str(row["result_json"]))
    return CycleRunRecord(
        run_id=str(row["run_id"]),
        ran_at=str(row["ran_at"]),
        as_of=str(row["as_of"]) if row["as_of"] is not None else None,
        trigger_source=str(row["trigger_source"]),
        account_filter=str(row["account_filter"]) if row["account_filter"] is not None else None,
        duration_ms=int(row["duration_ms"]),
        summary={
            "total": int(row["total_accounts"]),
            "marked": int(row["marked_count"]),
            "rebalanced": int(row["rebalanced_count"]),
            "skipped": int(row["skipped_count"]),
            "failed": int(row["failed_count"]),
        },
        error=str(row["error"]) if row["error"] is not None else None,
        result=raw_result if isinstance(raw_result, dict) else {},
    )


def _touches_account(record: CycleRunRecord, account_id: str) -> bool:
    if record.account_filter == account_id:
        return True
    accounts = record.result.get("accounts")
    if not isinstance(accounts, list):
        return False
    return any(
        isinstance(entry, dict) and entry.get("account_id") == account_id for entry in accounts
    )


class CycleRunStore:
    """SQLite persistence for ``quant_daily_cycle_runs`` with bounded retention."""

    def _connect(self):  # pragma: no cover - provided by ``QuantLedger``
        raise NotImplementedError

    def record_cycle_run(
        self,
        *,
        result: Mapping[str, Any],
        trigger_source: str = TRIGGER_SOURCE_MANUAL,
        account_filter: str | None = None,
        duration_ms: int = 0,
        run_id: str | None = None,
        retention: int = DEFAULT_CYCLE_RETENTION,
    ) -> CycleRunRecord:
        """Persist one cycle outcome and prune rows beyond ``retention`` newest."""
        _validate_trigger_source(trigger_source)
        if duration_ms < 0:
            raise ValueError(f"duration_ms must be non-negative, got {duration_ms}")
        if retention < 1:
            raise ValueError(f"retention must be >= 1, got {retention}")

        clean_result = sanitize_json(dict(result))
        summary_raw = clean_result.get("summary")
        summary = summary_raw if isinstance(summary_raw, dict) else {}
        counts = {
            "total": int(summary.get("total", 0)),
            "marked": int(summary.get("marked", 0)),
            "rebalanced": int(summary.get("rebalanced", 0)),
            "skipped": int(summary.get("skipped", 0)),
            "failed": int(summary.get("failed", 0)),
        }
        ran_at = str(clean_result.get("ran_at") or datetime.now().isoformat())
        as_of_raw = clean_result.get("as_of")
        as_of = str(as_of_raw) if as_of_raw is not None else None
        error_raw = clean_result.get("error")
        error = str(error_raw) if error_raw is not None else None
        resolved_run_id = run_id or f"cyc-{uuid4().hex[:12]}"
        encoded = json.dumps(clean_result, sort_keys=True, allow_nan=False)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quant_daily_cycle_runs (
                    run_id, ran_at, as_of, trigger_source, account_filter, duration_ms,
                    total_accounts, marked_count, rebalanced_count, skipped_count, failed_count,
                    error, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resolved_run_id,
                    ran_at,
                    as_of,
                    trigger_source,
                    account_filter,
                    int(duration_ms),
                    counts["total"],
                    counts["marked"],
                    counts["rebalanced"],
                    counts["skipped"],
                    counts["failed"],
                    error,
                    encoded,
                ),
            )
            conn.execute(
                """
                DELETE FROM quant_daily_cycle_runs
                WHERE run_id NOT IN (
                    SELECT run_id FROM quant_daily_cycle_runs
                    ORDER BY ran_at DESC, run_id DESC
                    LIMIT ?
                )
                """,
                (int(retention),),
            )

        return CycleRunRecord(
            run_id=resolved_run_id,
            ran_at=ran_at,
            as_of=as_of,
            trigger_source=trigger_source,
            account_filter=account_filter,
            duration_ms=int(duration_ms),
            summary=counts,
            error=error,
            result=clean_result,
        )

    def list_cycle_runs(
        self,
        *,
        limit: int = DEFAULT_CYCLE_HISTORY_LIMIT,
        account_id: str | None = None,
        trigger_source: str | None = None,
        include_result: bool = True,
    ) -> list[dict[str, Any]]:
        """Return newest-first cycle audit runs, bounded by ``MAX_CYCLE_HISTORY_LIMIT``."""
        bounded_limit = max(1, min(int(limit), MAX_CYCLE_HISTORY_LIMIT))
        where_clauses: list[str] = []
        params: list[Any] = []
        if trigger_source is not None:
            _validate_trigger_source(trigger_source)
            where_clauses.append("trigger_source = ?")
            params.append(trigger_source)
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        # When filtering by account_id, scan the bounded retained window so full-fleet
        # runs that touched that account are matched accurately without SQL JSON1 reliance.
        sql_limit = DEFAULT_CYCLE_RETENTION if account_id is not None else bounded_limit
        with self._connect() as conn:
            rows: Sequence[sqlite3.Row] = conn.execute(
                f"""
                SELECT * FROM quant_daily_cycle_runs
                {where_sql}
                ORDER BY ran_at DESC, run_id DESC
                LIMIT ?
                """,
                (*params, sql_limit),
            ).fetchall()

        records: list[dict[str, Any]] = []
        for row in rows:
            rec = _row_to_record(row)
            if account_id is not None and not _touches_account(rec, account_id):
                continue
            records.append(rec.to_dict(include_result=include_result))
            if len(records) >= bounded_limit:
                break
        return records

    def get_latest_cycle_run(
        self,
        *,
        trigger_source: str | None = None,
        full_fleet_only: bool = False,
    ) -> dict[str, Any] | None:
        """Return the most recent persisted cycle run, or ``None`` if none exist."""
        where_clauses: list[str] = []
        params: list[Any] = []
        if trigger_source is not None:
            _validate_trigger_source(trigger_source)
            where_clauses.append("trigger_source = ?")
            params.append(trigger_source)
        if full_fleet_only:
            where_clauses.append("account_filter IS NULL")
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        with self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT * FROM quant_daily_cycle_runs
                {where_sql}
                ORDER BY ran_at DESC, run_id DESC
                LIMIT 1
                """,
                params,
            ).fetchone()
        if row is None:
            return None
        return _row_to_record(row).to_dict(include_result=True)

    def has_cycle_run_since(self, since_iso: str, *, full_fleet_only: bool = True) -> bool:
        """True when a non-errored cycle already ran at or after ``since_iso``."""
        clauses = ["ran_at >= ?", "error IS NULL"]
        params: list[Any] = [since_iso]
        if full_fleet_only:
            clauses.append("account_filter IS NULL")
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT 1 FROM quant_daily_cycle_runs WHERE {' AND '.join(clauses)} LIMIT 1",
                params,
            ).fetchone()
        return row is not None
