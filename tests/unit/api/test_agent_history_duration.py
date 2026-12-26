"""The run time an agent run states in the history list.

The agent route wrote every run it saved with a run time of 0, so a completed
run read ``耗时 0 秒`` on the history page. The time is read off the record's
own creation time: the run opened the record, and saves it when it ends.
"""

from datetime import datetime, timedelta

import pytest

import app.api.routes.agent as agent
import app.storage.database as storage


def _database(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    db = storage.get_database()
    monkeypatch.setattr(agent, "get_database", lambda: db)
    return db


def test_a_completed_agent_run_states_the_time_since_its_record_was_opened(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    db.create_record(storage.AnalysisRecord(thread_id="react-slow", symbols='["A"]', query="sample"))
    opened = (datetime.now() - timedelta(seconds=42)).isoformat()
    with db._get_connection() as conn:
        conn.execute("UPDATE analysis_history SET created_at = ? WHERE thread_id = ?", (opened, "react-slow"))

    agent._save_to_db("react-slow", "sample", ["A"], {"answer": "done"}, "completed")

    assert db.get_record("react-slow").execution_time == pytest.approx(42, abs=5)


def test_a_creation_time_that_does_not_read_leaves_the_run_time_at_zero(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    db.create_record(storage.AnalysisRecord(thread_id="react-odd", symbols='["A"]', query="sample"))
    with db._get_connection() as conn:
        conn.execute(
            "UPDATE analysis_history SET created_at = ? WHERE thread_id = ?",
            ("not a time", "react-odd"),
        )

    agent._save_to_db("react-odd", "sample", ["A"], {"answer": "done"}, "failed")

    assert db.get_record("react-odd").execution_time == 0
