from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.quant import get_quant_ledger
from app.api.routes.quant_trace import router
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.trace import save_trace


def test_trace_date_filter_deviations_and_unknown_account(tmp_path):
    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account")
    save_trace(ledger, {"account_id": "a", "cycle_date": "2026-12-01", "kind": "automatic",
                        "status": "completed", "explanations": [{"symbol": "A",
                        "status": "pending_review"}]})
    app = FastAPI()
    app.include_router(router, prefix="/api/quant")
    app.dependency_overrides[get_quant_ledger] = lambda: ledger
    client = TestClient(app)
    root = "/api/quant/oms/accounts/a"
    assert len(client.get(f"{root}/trace?date=2026-12-01").json()["traces"]) == 1
    assert client.get(f"{root}/trace?date=2026-12-02").json()["traces"] == []
    assert client.get(f"{root}/deviations?date=2026-12-01").json()["deviations"][0]["status"] == "pending_review"
    assert client.get("/api/quant/oms/accounts/missing/trace").status_code == 404


def test_incomplete_execution_is_flagged_for_review(tmp_path):
    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account")
    save_trace(ledger, {"account_id": "a", "cycle_date": "2026-12-01", "kind": "automatic",
                        "status": "incomplete", "explanations": []})
    app = FastAPI()
    app.include_router(router, prefix="/api/quant")
    app.dependency_overrides[get_quant_ledger] = lambda: ledger
    data = TestClient(app).get("/api/quant/oms/accounts/a/deviations").json()
    assert data["pending_review"] is True
    assert data["review_reason"] == "trace_incomplete"
