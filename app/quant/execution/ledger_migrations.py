"""Order and fill table definitions for the SQLite quant ledger, and their migrations.

``QuantLedger`` creates every table it needs on open. This module holds the two
tables whose key has changed since they were first released, because a table being
rebuilt has to be rebuilt into the current definition: keeping the definition next
to the migration is what stops the two from drifting apart.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

ORDERS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_orders (
    client_order_id TEXT NOT NULL,
    rebalance_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    shares INTEGER NOT NULL,
    reference_price REAL NOT NULL,
    status TEXT NOT NULL,
    reject_reasons TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    PRIMARY KEY (account_id, client_order_id),
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);
"""

FILLS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_fills (
    fill_id TEXT PRIMARY KEY,
    client_order_id TEXT NOT NULL,
    rebalance_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    shares INTEGER NOT NULL,
    fill_price REAL NOT NULL,
    gross_value REAL NOT NULL,
    commission_and_tax REAL NOT NULL,
    slippage_cost REAL NOT NULL,
    impact_cost REAL NOT NULL,
    realized_pnl REAL NOT NULL,
    filled_at TEXT NOT NULL,
    UNIQUE (account_id, client_order_id),
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);
"""

# A client order id is built from the rebalance, the side, and the symbol, so it
# repeats across accounts. It is unique within one account only.
ACCOUNT_SCOPED_KEY = ("account_id", "client_order_id")


def migrate_cycle_traces(conn: sqlite3.Connection) -> None:
    """Create the additive paper cycle audit tables."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS paper_cycle_traces (
            account_id TEXT NOT NULL, cycle_date TEXT NOT NULL, kind TEXT NOT NULL,
            payload_json TEXT NOT NULL, rerun_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (account_id, cycle_date, kind)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS paper_order_explanations (
            account_id TEXT NOT NULL, cycle_date TEXT NOT NULL, kind TEXT NOT NULL,
            symbol TEXT NOT NULL, payload_json TEXT NOT NULL,
            PRIMARY KEY (account_id, cycle_date, kind, symbol)
        )
    """)


def migrate_paper_bindings(conn: sqlite3.Connection) -> None:
    """Create the account binding ledger without altering existing accounts."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quant_paper_binding_requests (
            workspace_id TEXT NOT NULL,
            request_key TEXT NOT NULL,
            request_json TEXT NOT NULL,
            response_json TEXT NOT NULL,
            PRIMARY KEY (workspace_id, request_key)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quant_paper_bindings (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            account_id TEXT NOT NULL UNIQUE,
            request_key TEXT NOT NULL,
            request_json TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            UNIQUE(workspace_id, request_key),
            FOREIGN KEY(account_id) REFERENCES quant_accounts(account_id)
        )
        """
    )

_TABLES = (("quant_orders", ORDERS_SCHEMA_SQL), ("quant_fills", FILLS_SCHEMA_SQL))


def migrate_account_scoped_orders(conn: sqlite3.Connection) -> None:
    """Key orders and fills by account as well as by client order id.

    A daily cycle rebalances several accounts, each of which derives the same
    ``<rebalance>:<side>:<symbol>`` id. With the id alone as the key, every account
    after the first failed on a uniqueness error. A table still keyed that way is
    rebuilt with its current definition and every row copied across.

    Both tables move in one transaction, so a failure part way leaves the ledger as
    it was. A ledger that needs nothing moved takes no write lock at all.
    """
    if all(_is_keyed_by_account(conn, table) for table, _ in _TABLES):
        return
    with _one_transaction(conn):
        for table, schema_sql in _TABLES:
            # Re-checked under the write lock: another process may have moved the table
            # between the check above and the lock.
            if not _is_keyed_by_account(conn, table):
                _rebuild(conn, table, schema_sql)


@contextmanager
def _one_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Run the block inside a transaction started and finished here.

    A transaction the caller already holds is left alone: the block joins it, and the
    caller keeps the commit and the rollback. SQLite undoes a transaction cut short by
    a crash or a power loss, so the ledger is never found between two definitions.
    """
    owned = not conn.in_transaction
    if owned:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if owned:
            conn.rollback()
        raise
    if owned:
        conn.commit()


def _is_keyed_by_account(conn: sqlite3.Connection, table: str) -> bool:
    """True when a unique index on exactly the account-scoped pair enforces the key.

    Indexes are inspected rather than the stored ``CREATE TABLE`` text, so the
    answer does not depend on how the constraint was spelled.
    """
    for index in conn.execute(f"PRAGMA index_list({table})"):
        index_name, is_unique = str(index[1]), index[2]
        if not is_unique:
            continue
        quoted = index_name.replace('"', '""')
        columns = tuple(str(row[2]) for row in conn.execute(f'PRAGMA index_info("{quoted}")'))
        if columns == ACCOUNT_SCOPED_KEY:
            return True
    return False


def _rebuild(conn: sqlite3.Connection, table: str, schema_sql: str) -> None:
    """Replace ``table`` with its current definition, copying every row across."""
    legacy = f"_legacy_{table}"
    conn.execute(f"ALTER TABLE {table} RENAME TO {legacy}")
    # Without IF NOT EXISTS: a table that unexpectedly exists already must fail, not be reused.
    conn.execute(schema_sql.replace("CREATE TABLE IF NOT EXISTS", "CREATE TABLE", 1))
    columns = ", ".join(str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})"))
    conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {legacy}")
    conn.execute(f"DROP TABLE {legacy}")
