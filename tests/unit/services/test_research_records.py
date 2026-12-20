import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from fastapi import HTTPException

from app.config import settings
from app.services.research import events, records
from app.storage import database
from app.storage.database import AnalysisRecord


@pytest.fixture
def setup_store(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    db = database.get_database()
    db.create_record(AnalysisRecord(thread_id="react-1", symbols='["600000"]', result=json.dumps({"decision_snapshot": {"decisions": {"600000": {"action": "buy", "confidence": 0.8}}, "observed_at": "2026-01-01T00:00:00+00:00"}})))
    return datetime(2026, 1, 2, tzinfo=UTC)


def test_report_only_retains_snapshot_and_pauses_linked_rule(setup_store):
    item = records.create_watch({"market": "CN", "symbol": "600000", "source_thread_id": "react-1", "statement": "reason", "rule": {"kind": "manual"}, "idempotency_key": "key"}, setup_store)
    assert item["thesis"]["source_snapshot"]["action"] == "buy"
    with pytest.raises(HTTPException) as exc:
        events.delete_report("react-1", None)
    assert exc.value.detail["code"] == "has_dependents"
    assert events.delete_report("react-1", "cancel") == {"deleted": False}
    result = events.delete_report("react-1", "report_only")
    assert result["removed"]["paused_rules"] == [item["rule"]["id"]]
    saved = records.detail(item["watch_item"]["id"])
    assert saved["thesis"]["source_thread_id"] is None
    assert saved["thesis"]["source_snapshot"]["action"] == "buy"
    assert saved["rule"]["paused"] == 1


def test_concurrent_edits_return_latest_to_losing_writer(setup_store):
    item = records.create_watch({"market": "US", "symbol": "ABC", "statement": "initial", "idempotency_key": "race"}, setup_store)
    thesis_id = item["thesis"]["id"]
    barrier = Barrier(2)

    def edit(statement):
        barrier.wait()
        try:
            return records.update_thesis(thesis_id, {"expected_version": 1, "statement": statement}, setup_store)
        except HTTPException as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["first", "second"]))
    successes = [r for r in results if isinstance(r, dict)]
    failures = [r for r in results if isinstance(r, HTTPException)]
    assert len(successes) == len(failures) == 1
    assert failures[0].status_code == 409
    assert failures[0].detail["latest"]["thesis"]["id"] == successes[0]["thesis"]["id"]


def test_cascade_preserves_versions_from_other_report(setup_store):
    database.get_database().create_record(AnalysisRecord(thread_id="workflow-2", symbols='["600000"]', result="{}"))
    item = records.create_watch({"market": "CN", "symbol": "600000", "source_thread_id": "react-1", "statement": "first", "idempotency_key": "mixed"}, setup_store)
    updated = records.update_thesis(item["thesis"]["id"], {"expected_version": 1, "statement": "second", "source_thread_id": "workflow-2"}, setup_store)
    result = events.delete_report("react-1", "cascade")
    assert result["removed"]["theses"] == 1
    assert result["removed"]["watch_items"] == 0
    saved = records.detail(item["watch_item"]["id"])
    assert saved["thesis"]["id"] == updated["thesis"]["id"]
    assert [t["statement"] for t in saved["theses"]] == ["second"]


def test_cascade_removes_report_only_watch(setup_store):
    item = records.create_watch({"market": "CN", "symbol": "600000", "source_thread_id": "react-1", "idempotency_key": "key"}, setup_store)
    result = events.delete_report("react-1", "cascade")
    assert result["removed"]["watch_items"] == 1
    with pytest.raises(HTTPException) as exc:
        records.detail(item["watch_item"]["id"])
    assert exc.value.status_code == 404
