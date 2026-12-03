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

# Set by every save and cleared once a rebalance has applied the stored mandate, so a
# saved mandate is built at the next cycle without waiting for the rebalance schedule.
PENDING_BUILD_COLUMN = "pending_build"

MANDATE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_account_mandates (
    account_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    pending_build INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);
"""


def _encode(mandate: PaperMandate) -> str:
    return json.dumps(mandate.to_dict(), sort_keys=True)


def migrate_mandate_schema(conn: sqlite3.Connection) -> None:
    """Add ``pending_build`` to a mandate table created before build-on-save existed.

    A mandate stored by then is owed one build, which also settles an account that had
    been waiting for its first scheduled rebalance.
    """
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(quant_account_mandates)")}
    if PENDING_BUILD_COLUMN in columns:
        return
    try:
        conn.execute(
            f"ALTER TABLE quant_account_mandates ADD COLUMN {PENDING_BUILD_COLUMN} "
            "INTEGER NOT NULL DEFAULT 1"
        )
    except sqlite3.OperationalError as exc:
        # Another process opening the same file added the column in the meantime.
        if "duplicate column name" not in str(exc):
            raise


class MandateStore:
    """CRUD for ``quant_account_mandates``, one optional mandate per paper account."""

    def _connect(self):  # pragma: no cover - provided by ``QuantLedger``
        raise NotImplementedError

    def set_mandate(self, account_id: str, mandate: PaperMandate) -> PaperMandate:
        """Create or replace the mandate of an existing account.

        Every save, an unchanged one included, marks the account as owed one build.
        """
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute("SELECT 1 FROM quant_accounts WHERE account_id = ?", (account_id,))
            if cur.fetchone() is None:
                raise KeyError(f"Unknown account_id: {account_id!r}")
            conn.execute(
                """
                INSERT INTO quant_account_mandates (
                    account_id, enabled, config_json, created_at, updated_at, pending_build
                )
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(account_id) DO UPDATE SET
                    enabled = excluded.enabled,
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at,
                    pending_build = 1
                """,
                (account_id, 1 if mandate.enabled else 0, _encode(mandate), now, now),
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

    def needs_build(self, account_id: str) -> bool:
        """True while a saved mandate has not been applied by a rebalance yet."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {PENDING_BUILD_COLUMN} FROM quant_account_mandates WHERE account_id = ?",
                (account_id,),
            ).fetchone()
        return row is not None and bool(row[0])

    def clear_pending_build(self, account_id: str, mandate: PaperMandate) -> bool:
        """Record that ``mandate`` is now reflected in the account's book.

        Returns ``True`` only when the account still stores that mandate. One saved
        while an earlier version was being traded does not match, so it stays owed
        its own build. Mandates are compared after decoding, so a row written by an
        older schema is recognised as long as it means the same mandate.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT config_json FROM quant_account_mandates WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            if row is None:
                return False
            stored = str(row["config_json"])
            if PaperMandate.from_dict(json.loads(stored)) != mandate:
                return False
            conn.execute(
                f"UPDATE quant_account_mandates SET {PENDING_BUILD_COLUMN} = 0 "
                "WHERE account_id = ? AND config_json = ?",
                (account_id, stored),
            )
        return True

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
