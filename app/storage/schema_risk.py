"""Workspace-scoped portfolio risk tags, limits, and episodes."""

RISK_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_risk_tags (
 workspace_id TEXT NOT NULL, thesis_id TEXT NOT NULL, tag TEXT NOT NULL,
 label TEXT NOT NULL, kind TEXT NOT NULL, confirmed INTEGER NOT NULL,
 version INTEGER NOT NULL, updated_at TEXT NOT NULL,
 PRIMARY KEY(workspace_id, thesis_id, tag)
);
CREATE TABLE IF NOT EXISTS research_risk_limits (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, portfolio_id TEXT NOT NULL,
 metric TEXT NOT NULL, scope TEXT, threshold TEXT NOT NULL, version INTEGER NOT NULL,
 created_at TEXT NOT NULL, deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS research_risk_episodes (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, limit_id TEXT NOT NULL,
 opened_at TEXT NOT NULL, recovered_at TEXT, last_value TEXT NOT NULL,
 priced_as_of TEXT, reminder_item_id TEXT NOT NULL, evidence TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS research_risk_episode_lookup
 ON research_risk_episodes(workspace_id, limit_id, opened_at);
"""
