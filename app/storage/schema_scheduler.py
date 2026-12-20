"""Persistent scheduling and inbox records for research checks."""

SCHEDULER_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_check_queue (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT NOT NULL,
 rule_version_id TEXT NOT NULL, target_period TEXT NOT NULL, state TEXT NOT NULL,
 next_due_at TEXT NOT NULL, lease_owner TEXT, lease_until TEXT, attempts INTEGER NOT NULL DEFAULT 0,
 last_attempt_at TEXT, last_success_at TEXT, last_error TEXT, correction_until TEXT,
 UNIQUE(workspace_id, watch_item_id, target_period)
);
CREATE INDEX IF NOT EXISTS research_queue_due ON research_check_queue(workspace_id, next_due_at);
CREATE TABLE IF NOT EXISTS research_inbox (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT,
 rule_version_id TEXT NOT NULL, target_period TEXT NOT NULL, revision TEXT NOT NULL,
 kind TEXT NOT NULL, status TEXT NOT NULL, occurred_at TEXT NOT NULL, visible_at TEXT NOT NULL,
 snoozed_until TEXT, check_id TEXT, previous_id TEXT, payload TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(workspace_id, watch_item_id, target_period, revision, kind)
);
"""
