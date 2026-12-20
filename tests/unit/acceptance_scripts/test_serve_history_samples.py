"""The history sample server seeds every stored decision shape through the real storage path."""

import json

import pytest

import app.storage.database as storage
from app.analysis.ic import decision_entries
from scripts.acceptance import serve_history_samples as samples


def test_rows_are_stored_and_read_once_per_symbol_after_reopen(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    db = storage.get_database()
    manifest = samples.seed(db, "decision-v-test")
    storage.Database._instance = None
    storage._db_instance = None
    reopened = storage.get_database()
    rows = {
        row.thread_id: json.loads(row.result)
        for row in reopened.list_records(status="completed", limit=50)
    }
    assert set(rows) == {entry["thread_id"] for entry in manifest}
    assert [symbol for symbol, _ in decision_entries(rows["legacy-decisions"])] == ["E"]
    assert [symbol for symbol, _ in decision_entries(rows["legacy-decision"])] == ["G"]
    assert [symbol for symbol, _ in decision_entries(rows["legacy-by-symbol"])] == ["H"]
    assert [symbol for symbol, _ in decision_entries(rows["react-one"])] == ["A"]
    for thread_id in ("legacy-full-decision", "legacy-full-top-decisions", "legacy-full-by-symbol"):
        entries = decision_entries(rows[thread_id])
        assert [symbol for symbol, _ in entries] == ["TEST"]
        assert entries[0][1]["action"] == "hold" and entries[0][1]["decision_status"] == "assessed"
    assert "decision" not in rows["legacy-full-by-symbol"]
    # A retry carries the same decisions under a new thread id; nothing merges the two rows.
    assert rows["react-one"] == rows["react-retry"]


@pytest.mark.asyncio
async def test_strict_series_satisfies_the_contract_for_any_symbol():
    series = await samples.strict_series("A")
    assert series["adjustment"] == "consistent" and series["calendar_complete"] is True
    assert series["instrument"] == "A" and series["contract_version"]
