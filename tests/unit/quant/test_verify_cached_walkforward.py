"""The optional offline verifier must read rather than ignore live WAL data."""

import json
import sqlite3

import pytest

from scripts.verify_cached_walkforward import load_frames


def test_reads_uncheckpointed_wal_without_writing_database(tmp_path):
    path = tmp_path / "cache.db"
    writer = sqlite3.connect(path)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE documents (key TEXT PRIMARY KEY, payload TEXT)")
        payload = json.dumps({
            "dates": [f"2024-01-{1 + i % 28:02d}" for i in range(504)],
            **{name: [1.0] * 504 for name in ("open", "high", "low", "close", "volume")},
        })
        writer.executemany(
            "INSERT INTO documents VALUES (?, ?)",
            [(f"bars/5y/{i:06d}", payload) for i in range(8)],
        )
        writer.commit()
        before = writer.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        assert len(load_frames(path)) == 8
        assert writer.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == before
    finally:
        writer.close()


def test_missing_cache_is_clear(tmp_path):
    with pytest.raises(ValueError, match="Cache database does not exist"):
        load_frames(tmp_path / "missing.db")
