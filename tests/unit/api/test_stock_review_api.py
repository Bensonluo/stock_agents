from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import research, research_reviews
from app.config import settings
from app.services.research import rules
from app.storage import database


def make_client(tmp_path, monkeypatch, mode="single"):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "reviews.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", mode)
    app = FastAPI()
    app.include_router(research_reviews.router, prefix="/api/research")
    app.include_router(research.router, prefix="/api/research")
    return TestClient(app)


def test_preferences_are_versioned_deleted_and_private(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    url = "/api/research/preferences"
    body = {"horizons": ["20 days"], "metrics": ["margin"], "topics": [], "expected_version": 0}
    assert c.put(url, json=body).json()["version"] == 1
    assert c.put(url, json=body).json()["detail"]["latest"]["version"] == 1
    assert c.delete(url, params={"expected_version": 1}).json()["preferences"] is None
    assert c.get(url).json() == {"preferences": None, "version": 2}
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert c.get(url).json() == {"preferences": None, "version": 0}
    assert c.put(url, json=body).status_code == 403


def test_review_actions_emit_only_one_completion(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    clock = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(research, "now", lambda: clock[0])
    monkeypatch.setattr(research_reviews, "now", lambda: clock[0])
    evidence = {"metric": "margin", "value": "0.284", "revision": "1", "disclosed_at": "2026-01-02T00:00:00+00:00"}
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): evidence}))
    data = c.post("/api/research/watch-items", json={"market": "US", "symbol": "ABC", "statement": "reason", "direction": "neutral", "idempotency_key": "x", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}).json()
    clock[0] = datetime(2026, 1, 7, tzinfo=UTC)
    check = c.post(f"/api/research/rules/{data['rule']['id']}/check", json={"expected_version": 1}).json()["check"]
    detail = c.get(f"/api/research/reviews/{check['id']}").json()
    assert detail["dimensions"]["direction"]["reason"] == "claims_non_directional"
    url = f"/api/research/reviews/{check['id']}/resolve"
    assert c.post(url, json={"item_version": 1, "action": "snooze", "snooze_until": "2026-01-08T00:00:00Z"}).status_code == 200
    assert c.post(url, json={"item_version": 1, "action": "maintain", "reason": "reviewed"}).status_code == 200
    with database.get_database()._get_connection() as conn:
        counts = dict(conn.execute("SELECT kind,count(*) FROM research_events GROUP BY kind").fetchall())
    assert counts["check_completed"] == counts["report_viewed"] == counts["review_completed"] == 1


def test_timeline_filters_dates_and_pages_without_repeating_items(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    clock = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(research, "now", lambda: clock[0])
    monkeypatch.setattr(research_reviews, "now", lambda: datetime(2026, 6, 1, tzinfo=UTC))
    for index in range(3):
        clock[0] = datetime(2026, 5, index + 1, tzinfo=UTC)
        c.post("/api/research/watch-items", json={"market": "US", "symbol": "ABC", "statement": f"reason {index}", "counter_evidence": ["risk"], "idempotency_key": str(index)})
    clock[0] = datetime(2026, 1, 1, tzinfo=UTC)
    c.post("/api/research/watch-items", json={"market": "US", "symbol": "ABC", "statement": "old", "idempotency_key": "old"})
    url = "/api/research/reviews/timeline"
    first = c.get(url, params={"symbol": "ABC", "kind": "adopted", "limit": 2}).json()
    second = c.get(url, params={"symbol": "ABC", "kind": "adopted", "limit": 2, "cursor": first["next_cursor"]}).json()
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in second["items"]})
    assert len(c.get(url, params={"from": "2026-01-01", "to": "2026-01-31"}).json()["items"]) == 1
    assert c.get(url, params={"cursor": "invalid"}).status_code == 422
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert c.get(url).json()["items"] == []


def test_monthly_summary_lists_latest_three_revisions_with_counter_evidence(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    clock = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(research, "now", lambda: clock[0])
    for index in range(4):
        data = c.post("/api/research/watch-items", json={"market": "US", "symbol": f"S{index}", "statement": "old", "counter_evidence": ["risk"], "idempotency_key": str(index)}).json()
        clock[0] = datetime(2026, 2, index + 1, tzinfo=UTC)
        assert c.post(f"/api/research/theses/{data['thesis']['id']}/versions", json={"expected_version": 1, "statement": "revised"}).status_code == 200
        clock[0] = datetime(2026, 1, 1, tzinfo=UTC)
    items = c.get("/api/research/reviews/monthly", params={"month": "2026-02"}).json()["items"]
    assert [item["symbol"] for item in items] == ["S3", "S2", "S1"]
    assert all(item["counter_evidence"] == ["risk"] and item["sample_scope"]["watch_items"] == 1 for item in items)
