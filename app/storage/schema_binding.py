"""Durable, workspace-scoped previews of fixed plan bindings."""

BINDING_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_paper_previews (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    request_key TEXT NOT NULL,
    request_json TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, request_key)
);
"""
