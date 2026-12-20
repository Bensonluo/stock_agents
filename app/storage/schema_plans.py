"""Persistent experiment and immutable plan-version records."""

PLANS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_experiments (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, kind TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quant_plans (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
    idempotency_key TEXT NOT NULL, request_body TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE(workspace_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS quant_plan_requests (
    workspace_id TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL, response TEXT NOT NULL,
    PRIMARY KEY(workspace_id, key)
);
CREATE TABLE IF NOT EXISTS quant_plan_versions (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, plan_id TEXT NOT NULL,
    version INTEGER NOT NULL, params TEXT NOT NULL, source_experiment_id TEXT NOT NULL,
    experiment_id TEXT, created_at TEXT NOT NULL,
    UNIQUE(workspace_id, plan_id, version),
    FOREIGN KEY(plan_id) REFERENCES quant_plans(id)
);
"""
