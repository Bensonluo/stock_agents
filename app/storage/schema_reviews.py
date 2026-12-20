"""Personal research preference storage."""

REVIEWS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_preferences (
 workspace_id TEXT PRIMARY KEY NOT NULL, version INTEGER NOT NULL,
 horizons TEXT NOT NULL, metrics TEXT NOT NULL, topics TEXT NOT NULL,
 deleted INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);
"""


def migrate_review_columns(conn):
    """Add optional review context without rewriting existing thesis versions."""
    conn.execute("SAVEPOINT review_columns")
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(research_thesis_versions)")}
        for name, sql_type in (
            ("direction", "TEXT"),
            ("horizon_bars", "INTEGER"),
            ("benchmark", "TEXT"),
            ("plan_id", "TEXT"),
        ):
            if name not in columns:
                conn.execute(f"ALTER TABLE research_thesis_versions ADD COLUMN {name} {sql_type}")
        conn.execute("RELEASE review_columns")
    except BaseException:
        conn.execute("ROLLBACK TO review_columns")
        conn.execute("RELEASE review_columns")
        raise
