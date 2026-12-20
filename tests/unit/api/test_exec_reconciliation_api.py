from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import research_reviews
from app.config import settings
from app.quant.execution.ledger import QuantLedger


def test_missing_account_and_shared_mode_hide_reconciliation(tmp_path, monkeypatch):
    ledger = QuantLedger(db_path=tmp_path / "ledger.db")
    app = FastAPI()
    app.include_router(research_reviews.router, prefix="/api/research")
    app.dependency_overrides[research_reviews.get_quant_ledger] = lambda: ledger
    monkeypatch.setattr(research_reviews, "now", lambda: datetime(2026, 1, 5, tzinfo=UTC))
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    client = TestClient(app)
    url = "/api/research/reviews/accounts/missing/reconciliation"
    assert client.get(url).status_code == 404
    assert client.get(url, params={"from": "2026-01-05", "to": "2026-01-01"}).status_code == 422
    with ledger._connect() as conn:
        conn.execute(
            "INSERT INTO quant_accounts VALUES (?,?,?,?,?,?,?,?,?)",
            ("a", "sample", "us", 1000, 1000, 1000, 0,
             "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
    account_url = "/api/research/reviews/accounts/a/reconciliation"
    response = client.get(account_url)
    assert response.status_code == 200
    assert response.json()["reference"]["reason"] == "binding_not_found"
    assert response.json()["totals"]["total"] is None
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert client.get(account_url).status_code == 404


def test_linked_review_resolves_its_plan_account(tmp_path, monkeypatch):
    from app.api.routes import quant, research
    from app.quant.binding import binding
    from app.services.research import exec_reconciliation, rules
    from app.storage import database

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "research.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    ledger = QuantLedger(db_path=tmp_path / "ledger.db")
    with ledger._connect() as conn:
        conn.execute("INSERT INTO quant_accounts VALUES (?,?,?,?,?,?,?,?,?)",
                     ("a", "sample", "us", 1000, 1000, 1000, 0,
                      "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"))
    linked = {"binding": {"id": "b", "account_id": "a", "plan_id": "p", "plan_version": 1,
                          "status": "active", "preview_id": "missing"}}
    monkeypatch.setattr(quant, "get_quant_ledger", lambda: ledger)
    monkeypatch.setattr(binding, "list_bindings", lambda *a, **k: [linked])
    monkeypatch.setattr(exec_reconciliation, "list_bindings", lambda *a, **k: [linked])
    clock = datetime(2026, 1, 4, tzinfo=UTC)
    monkeypatch.setattr(research, "now", lambda: clock)
    monkeypatch.setattr(research_reviews, "now", lambda: clock)
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({
        ("US", "ABC", "margin", None): {"metric": "margin", "value": "0.31",
                                        "disclosed_at": "2026-01-02T00:00:00+00:00"}
    }))
    app = FastAPI()
    app.include_router(research.router, prefix="/api/research")
    app.include_router(research_reviews.router, prefix="/api/research")
    client = TestClient(app)
    created = client.post("/api/research/watch-items", json={
        "market": "US", "symbol": "ABC", "statement": "reason", "plan_id": "p",
        "idempotency_key": "linked", "rule": {"kind": "metric", "metric": "margin",
                                                "operator": ">=", "threshold": "0.30"},
    }).json()
    check = client.post(f"/api/research/rules/{created['rule']['id']}/check",
                        json={"expected_version": 1}).json()["check"]
    execution = client.get(f"/api/research/reviews/{check['id']}").json()["dimensions"]["execution"]
    assert execution["account_id"] == "a"
    assert execution["reason"] == "preview_not_found"
