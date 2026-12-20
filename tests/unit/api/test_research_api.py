from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import research
from app.api.routes.research import router
from app.config import settings
from app.services.research import rules
from app.storage import database


def client(tmp_path, monkeypatch, mode="single"):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", mode)
    app = FastAPI()
    app.include_router(router, prefix="/api/research")
    return TestClient(app)


def test_create_retry_version_conflict_and_provider_unavailable(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    body = {"market": "CN", "symbol": "600000", "statement": "reason", "idempotency_key": "x", "rule": {"kind": "metric", "metric": "gross_margin", "operator": ">=", "threshold": "0.30"}}
    first = c.post("/api/research/watch-items", json=body)
    assert first.status_code == 201
    assert c.post("/api/research/watch-items", json=body).json() == first.json()
    assert c.post("/api/research/watch-items", json={**body, "symbol": "600001"}).status_code == 409
    data = first.json()
    rule = data["rule"]
    check = c.post(f"/api/research/rules/{rule['id']}/check", json={"expected_version": 1})
    assert check.json()["check"]["reason"] == "provider_not_registered"
    thesis = data["thesis"]
    updated = c.post(f"/api/research/theses/{thesis['id']}/versions", json={"expected_version": 1, "statement": "new"})
    assert updated.status_code == 200
    stale = c.post(f"/api/research/theses/{thesis['id']}/versions", json={"expected_version": 1})
    assert stale.status_code == 409
    assert stale.json()["detail"]["latest"]["thesis"]["version"] == 2


def test_shared_mode_refuses_personal_writes_and_hides_lists(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, "shared")
    result = c.post("/api/research/watch-items", json={"market": "CN", "symbol": "600000", "idempotency_key": "x"})
    assert result.status_code == 403
    assert result.json()["detail"]["code"] == "personal_writes_disabled"
    assert c.get("/api/research/watch-items").json() == {"items": []}


def test_revision_preserves_closed_review_until_outcome_changes(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    monkeypatch.setattr(research, "now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    body = {"market": "CN", "symbol": "600000", "statement": "reason", "idempotency_key": "x", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30", "target_period": "2026Q3"}}
    data = c.post("/api/research/watch-items", json=body).json()
    rule_id = data["rule"]["id"]
    evidence = {"metric": "margin", "value": "0.28", "revision": "1", "target_period": "2026Q3", "disclosed_at": "2026-10-01T00:00:00+00:00"}
    provider = rules.InMemoryEvidenceProvider({("CN", "600000", "margin", "2026Q3"): evidence})
    monkeypatch.setattr(rules, "provider", provider)
    monkeypatch.setattr(research, "now", lambda: datetime(2026, 11, 1, tzinfo=UTC))
    url = f"/api/research/rules/{rule_id}/check"
    first = c.post(url, json={"expected_version": 1}).json()["check"]
    assert first["outcome"] == "not_met"
    assert c.post(url, json={"expected_version": 1}).json()["check"]["id"] == first["id"]
    response = c.post(f"/api/research/reviews/{first['id']}/resolve", json={"item_version": 1, "action": "maintain", "reason": "checked"})
    assert response.status_code == 200
    evidence.update(revision="2", value="0.27")
    second = c.post(url, json={"expected_version": 1}).json()["check"]
    assert second["id"] != first["id"]
    assert c.get("/api/research/watch-items").json()["items"][0]["open_reviews"] == 0
    evidence.update(revision="3", value="0.31")
    assert c.post(url, json={"expected_version": 1}).json()["check"]["outcome"] == "met"
    evidence.update(revision="4", value="0.29")
    assert c.post(url, json={"expected_version": 1}).json()["check"]["outcome"] == "not_met"
    assert c.get("/api/research/watch-items").json()["items"][0]["open_reviews"] == 1


def test_review_note_snooze_and_completion_actions(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    clock = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(research, "now", lambda: clock[0])
    evidence = {"metric": "margin", "value": "0.28", "revision": "1", "target_period": "2026Q3", "disclosed_at": "2026-10-01T00:00:00+00:00"}
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("CN", "600000", "margin", "2026Q3"): evidence}))

    def new_check(key):
        data = c.post("/api/research/watch-items", json={"market": "CN", "symbol": "600000", "statement": "reason", "idempotency_key": key, "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30", "target_period": "2026Q3"}}).json()
        clock[0] = datetime(2026, 11, 1, tzinfo=UTC)
        check = c.post(f"/api/research/rules/{data['rule']['id']}/check", json={"expected_version": 1}).json()["check"]
        return data, check

    data, check = new_check("one")
    review_url = f"/api/research/reviews/{check['id']}/resolve"
    assert c.post(review_url, json={"item_version": 1, "action": "note", "reason": "more work"}).status_code == 200
    assert c.get("/api/research/watch-items").json()["items"][0]["open_reviews"] == 1
    snooze = c.post(review_url, json={"item_version": 1, "action": "snooze", "snooze_until": "2026-11-03T00:00:00Z"}).json()["review"]
    assert snooze["effective_at"].startswith("2026-11-03")
    assert c.get("/api/research/watch-items").json()["items"][0]["open_reviews"] == 0
    clock[0] = datetime(2026, 11, 4, tzinfo=UTC)
    assert c.get("/api/research/watch-items").json()["items"][0]["open_reviews"] == 1
    assert c.post(review_url, json={"item_version": 1, "action": "maintain"}).status_code == 422
    assert c.post(review_url, json={"item_version": 1, "action": "maintain", "reason": "checked"}).status_code == 200
    for action in ("revise", "end"):
        clock[0] = datetime(2026, 1, 1, tzinfo=UTC)
        data, check = new_check(action)
        payload = {"item_version": 1, "action": action, "reason": "reviewed"}
        if action == "revise":
            payload["new_rule"] = {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.28"}
        response = c.post(f"/api/research/reviews/{check['id']}/resolve", json=payload)
        assert response.status_code == 200
        if action == "revise":
            assert response.json()["rule"]["version"] == 2
        else:
            item = c.get(f"/api/research/watch-items/{data['watch_item']['id']}").json()
            assert item["watch_item"]["status"] == "archived"


def test_archive_requires_new_confirmation_and_timeline_is_paginated(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    body = {"market": "US", "symbol": "ABC", "statement": "reason", "idempotency_key": "one"}
    data = c.post("/api/research/watch-items", json=body).json()
    item = data["watch_item"]["id"]
    thesis = data["thesis"]
    for version in range(1, 4):
        response = c.post(f"/api/research/theses/{thesis['id']}/versions", json={"expected_version": version, "statement": f"version {version + 1}"})
        thesis = response.json()["thesis"]
    page = c.get("/api/research/timeline", params={"watch_item_id": item, "limit": 2}).json()
    assert len(page["items"]) == 2
    inserted = c.post(f"/api/research/theses/{thesis['id']}/versions", json={"expected_version": 4, "statement": "newest"}).json()
    assert inserted["thesis"]["version"] == 5
    next_page = c.get("/api/research/timeline", params={"watch_item_id": item, "limit": 2, "cursor": page["next_cursor"]}).json()
    assert len(next_page["items"]) == 2
    assert not {x["id"] for x in page["items"]} & {x["id"] for x in next_page["items"]}
    assert c.post(f"/api/research/watch-items/{item}/status", json={"status": "archived"}).status_code == 200
    assert c.post(f"/api/research/watch-items/{item}/status", json={"status": "active"}).json()["detail"]["code"] == "archived_requires_new_confirmation"
    another = c.post("/api/research/watch-items", json={**body, "idempotency_key": "two"}).json()
    assert another["watch_item"]["id"] != item
