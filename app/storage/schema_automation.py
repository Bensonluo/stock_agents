"""Isolated research automation records and evidence."""

AUTOMATION_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_automation_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    subject TEXT NOT NULL,
    budget TEXT NOT NULL,
    used TEXT NOT NULL,
    result TEXT,
    stop_reason TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    version INTEGER NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_body TEXT NOT NULL,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    owner_pid INTEGER,
    owner_token TEXT,
    lease_until TEXT,
    UNIQUE(workspace_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS research_automation_evidence (
    workspace_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    step TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY(workspace_id, run_id, step),
    FOREIGN KEY(run_id) REFERENCES research_automation_runs(id)
);
"""
