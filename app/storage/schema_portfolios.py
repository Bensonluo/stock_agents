"""Workspace-scoped observation books and ephemeral scenarios."""

PORTFOLIOS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS portfolio_portfolios (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
    market TEXT NOT NULL, currency TEXT NOT NULL, version INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS portfolio_positions (
    workspace_id TEXT NOT NULL, portfolio_id TEXT NOT NULL, symbol TEXT NOT NULL,
    weight TEXT NOT NULL, PRIMARY KEY (workspace_id, portfolio_id, symbol)
);
CREATE TABLE IF NOT EXISTS portfolio_scenarios (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, portfolio_id TEXT NOT NULL,
    expires_at TEXT NOT NULL, response TEXT NOT NULL
);
"""
