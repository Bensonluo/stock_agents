"""Mixin adding paper-account mandate persistence to the SQLite quant ledger.

Split from ``ledger.py`` so the accounting module stays focused on cash, positions,
fills, and NAV; the host class only has to provide the transactional ``_connect()``
context manager.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from app.quant.execution.mandate import PaperMandate

MANDATE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_account_mandates (
    account_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);
"""


class MandateStore:
    """CRUD for ``quant_account_mandates``, one optional mandate per paper account."""

    def _connect(self):  # pragma: no cover - provided by ``QuantLedger``
        raise NotImplementedError

    def set_mandate(self, account_id: str, mandate: PaperMandate) -> PaperMandate:
        """Create or replace the mandate of an existing account."""
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute("SELECT 1 FROM quant_accounts WHERE account_id = ?", (account_id,))
            if cur.fetchone() is None:
                raise KeyError(f"Unknown account_id: {account_id!r}")
            conn.execute(
                """
                INSERT INTO quant_account_mandates (account_id, enabled, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    enabled = excluded.enabled,
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (
                    account_id,
                    1 if mandate.enabled else 0,
                    json.dumps(mandate.to_dict(), sort_keys=True),
                    now,
                    now,
                ),
            )
        return mandate

    def get_mandate(self, account_id: str) -> PaperMandate | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT config_json FROM quant_account_mandates WHERE account_id = ?",
                (account_id,),
            ).fetchone()
        if row is None:
            return None
        return PaperMandate.from_dict(json.loads(str(row["config_json"])))

    def delete_mandate(self, account_id: str) -> bool:
        """Remove the mandate; returns ``True`` when a row was actually deleted."""
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM quant_account_mandates WHERE account_id = ?", (account_id,)
            )
        return cur.rowcount > 0

    def list_mandated_account_ids(self, *, enabled_only: bool = True) -> list[str]:
        """Account ids carrying a mandate, oldest account first (then by id for a stable order)."""
        clause = "WHERE m.enabled = 1" if enabled_only else ""
        with self._connect() as conn:
            rows: Sequence[sqlite3.Row] = conn.execute(f"""
                SELECT m.account_id FROM quant_account_mandates m
                JOIN quant_accounts a ON a.account_id = m.account_id
                {clause}
                ORDER BY a.created_at ASC, m.account_id ASC
                """).fetchall()
        return [str(r["account_id"]) for r in rows]
