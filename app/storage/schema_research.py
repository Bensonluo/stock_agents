"""SQLite tables for personal research records."""

RESEARCH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_watch_items (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
 status TEXT NOT NULL, source_thread_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS research_watch_lookup ON research_watch_items(workspace_id, symbol, status);
CREATE TABLE IF NOT EXISTS research_thesis_versions (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT NOT NULL,
 version INTEGER NOT NULL, statement TEXT NOT NULL, counter_evidence TEXT NOT NULL,
 source_thread_id TEXT, source_snapshot TEXT, parent_version INTEGER,
 effective_from TEXT NOT NULL, effective_to TEXT, created_at TEXT NOT NULL,
 UNIQUE(workspace_id, watch_item_id, version)
);
CREATE TABLE IF NOT EXISTS research_rule_versions (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT NOT NULL,
 thesis_version_id TEXT NOT NULL, version INTEGER NOT NULL, kind TEXT NOT NULL,
 metric TEXT, operator TEXT, threshold TEXT, unit TEXT, basis TEXT, target_period TEXT,
 deadline_at TEXT, note TEXT, parent_version INTEGER, effective_from TEXT NOT NULL,
 effective_to TEXT, created_at TEXT NOT NULL, paused INTEGER NOT NULL DEFAULT 0,
 UNIQUE(workspace_id, watch_item_id, version)
);
CREATE TABLE IF NOT EXISTS research_evidence_snapshots (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, check_id TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_check_results (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT NOT NULL,
 rule_version_id TEXT NOT NULL, target_period TEXT, revision TEXT, outcome TEXT NOT NULL,
 evidence TEXT, difference TEXT, reason TEXT, checked_at TEXT NOT NULL, triggered_at TEXT,
 superseded_by TEXT
);
CREATE INDEX IF NOT EXISTS research_checks_item ON research_check_results(workspace_id, watch_item_id);
CREATE TABLE IF NOT EXISTS research_review_events (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, check_id TEXT NOT NULL, action TEXT NOT NULL,
 reason TEXT, item_version INTEGER NOT NULL, effective_at TEXT NOT NULL, created_at TEXT NOT NULL,
 snooze_until TEXT
);
CREATE TABLE IF NOT EXISTS research_events (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL,
 object_version TEXT, source TEXT, visible_at TEXT NOT NULL, event_at TEXT NOT NULL,
 outcome TEXT, demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS research_idempotency (
 workspace_id TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL, response TEXT NOT NULL,
 PRIMARY KEY(workspace_id, key)
);
"""
