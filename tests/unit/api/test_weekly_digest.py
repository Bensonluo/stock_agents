"""Calendar and priority checks against a throwaway database."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.digest import router
from app.config import settings
from app.services.research.inbox import sync_inbox
from app.storage import database
from app.storage.research_store import transaction


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "digest.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_summary_is_read_only_excludes_inactive_items_and_separates_missing(client):
    monday = datetime(2024, 1, 7, 16, tzinfo=UTC)  # Monday 00:00 in Shanghai.
    with transaction() as conn:
        for n in range(10):
            state = {6: "archived", 7: "paused"}.get(n, "active")
            conn.execute(
                "INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(n),
                    "local",
                    "US",
                    str(n),
                    state,
                    None,
                    monday.isoformat(),
                    monday.isoformat(),
                ),
            )
            item = dict(
                id=f"c{n}",
                watch_item_id=str(n),
                rule_version_id=f"r{n}",
                target_period="Q1",
                revision="1",
                demo=n == 8,
                outcome={1: "not_met", 5: "insufficient_data"}.get(n, "met"),
            )
            when = monday + timedelta(minutes=n - 1)
            sync_inbox(item, now=when, conn=conn)
            sync_inbox(item, now=when, conn=conn)
            if n == 2:
                sync_inbox(
                    {**item, "id": "changed", "revision": "2", "outcome": "not_met"},
                    now=when,
                    conn=conn,
                )
        conn.execute(
            "INSERT INTO research_review_events VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "a",
                "local",
                "c9",
                "maintain",
                "checked",
                1,
                when.isoformat(),
                when.isoformat(),
                None,
            ),
        )
        conn.execute(
            """INSERT INTO research_check_queue
            (id,workspace_id,watch_item_id,rule_version_id,target_period,state,next_due_at,last_error)
            VALUES ('q','local','5','r5','Q1','awaiting_data',?,'failure')""",
            (when.isoformat(),),
        )
        before = conn.execute("SELECT * FROM research_inbox").fetchall()
    params = dict(as_of=(monday + timedelta(minutes=10)).isoformat())
    result = client.get("/digest", params=params).json()
    assert result == client.get("/digest", params=params).json()
    assert result["start"] == "2024-01-08T00:00:00+08:00"
    assert result["pending"] == 5 and result["updates"] == 5 and result["handled"] == 1
    assert result["problems"] == result["failed"] == 1
    assert [item["symbol"] for item in result["items"]] == ["2", "1", "4"]
    with transaction() as conn:
        assert conn.execute("SELECT * FROM research_inbox").fetchall() == before
        assert conn.execute("SELECT COUNT(*) FROM research_check_queue").fetchone()[0] == 1


def test_public_cannot_read_private_digests(client, monkeypatch):
    assert client.get("/digest", params={"as_of": "2024-01-01T12:00"}).status_code == 422
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert client.get("/digest").status_code == 403
