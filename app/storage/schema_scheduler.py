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
"""
INBOX_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_inbox (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, watch_item_id TEXT,
 rule_version_id TEXT NOT NULL, target_period TEXT NOT NULL, revision TEXT NOT NULL,
 kind TEXT NOT NULL, status TEXT NOT NULL, occurred_at TEXT NOT NULL, visible_at TEXT NOT NULL,
 snoozed_until TEXT, check_id TEXT, previous_id TEXT, payload TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(workspace_id, watch_item_id, rule_version_id, target_period, revision, kind)
);
"""
SCHEDULER_SCHEMA_SQL += INBOX_SCHEMA_SQL


def migrate_inbox_rule_key(conn):
    """Allow a disclosure to trigger separate conditions without dropping old reminders."""
    conn.execute("SAVEPOINT inbox_rule_key")
    try:
        legacy = conn.execute("""
            SELECT 1 FROM pragma_index_list('research_inbox') AS i
            WHERE i.origin='u' AND NOT EXISTS (
                SELECT 1 FROM pragma_index_info(i.name) WHERE name='rule_version_id'
            )""").fetchone()
        if legacy:
            conn.execute("ALTER TABLE research_inbox RENAME TO research_inbox_before_rule_key")
            conn.execute(INBOX_SCHEMA_SQL)
            # The schema change only extends the unique key; preserve row ordering
            # (including rowid tie-breaks), IDs, status, pending dates and payloads.
            conn.execute("""INSERT INTO research_inbox(rowid,id,workspace_id,watch_item_id,rule_version_id,
                target_period,revision,kind,status,occurred_at,visible_at,snoozed_until,check_id,previous_id,
                payload,version) SELECT rowid,id,workspace_id,watch_item_id,rule_version_id,target_period,
                revision,kind,status,occurred_at,visible_at,snoozed_until,check_id,previous_id,payload,version
                FROM research_inbox_before_rule_key""")
            conn.execute("DROP TABLE research_inbox_before_rule_key")
        conn.execute("RELEASE inbox_rule_key")
    except BaseException:
        conn.execute("ROLLBACK TO inbox_rule_key")
        conn.execute("RELEASE inbox_rule_key")
        raise
