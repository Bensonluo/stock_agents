"""Interactive evidence tasks with no network, model account or persistent user data."""

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import automation
from app.config import settings
from app.services.automation.counter_research import classify
from app.services.automation.materials import ProviderResult
from app.services.automation.model_port import ScriptedModel
from app.storage import database
from app.storage.research_store import transaction

NOW = datetime(2026, 10, 18, tzinfo=UTC)
DOC = dict(
    id="one",
    version="initial",
    text="原料成本增加",
    symbol="A",
    stance="refutation",
    disclosed_at=(NOW - timedelta(days=2)).isoformat(),
)
BODY = dict(
    kind="counter_research",
    subject={"thesis_id": "t", "symbol": "A"},
    background=True,
    expected_version=0,
    idempotency_key="create",
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "background.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(settings, "research_automation_counter_enabled", True)
    monkeypatch.setattr(settings, "research_automation_announcement_enabled", True)
    monkeypatch.setattr(automation, "now", lambda: NOW)
    monkeypatch.setattr(automation, "get_llm", lambda: None)
    monkeypatch.setattr(automation, "LLMModel", lambda _: ScriptedModel(['["原料成本","增长99%"]']))
    with transaction() as conn:
        at = (NOW - timedelta(days=10)).isoformat()
        conn.execute(
            "INSERT INTO research_watch_items VALUES ('w','local','US','A','active',NULL,?,?)",
            (at, at),
        )
        conn.execute(
            """INSERT INTO research_thesis_versions
                     (id,workspace_id,watch_item_id,version,statement,counter_evidence,source_thread_id,source_snapshot,
                      parent_version,effective_from,effective_to,created_at) VALUES
                    ('t','local','w',1,'原料成本','[]',NULL,NULL,NULL,?,NULL,?)""",
            (at, at),
        )
    app = FastAPI()
    app.include_router(automation.router)
    return TestClient(app)


def wait_status(client, path, status):
    for _ in range(120):
        run = client.get(path).json()
        if run["status"] == status:
            return run
        time.sleep(0.025)
    pytest.fail(f"did not reach {status}: {run}")


def test_cancel_and_retry_keep_model_checkpoint_budget_scope_and_cutoff(client, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    calls = []

    class Provider:
        def search(self, query, *, before):
            calls.append((query, before))
            entered.set()
            release.wait(2)
            return ProviderResult([DOC, DOC], "available")

    monkeypatch.setattr(automation, "materials_provider", Provider())
    run = client.post("/automations", json=BODY).json()
    assert run["status"] == "queued" and entered.wait(1)
    assert client.post("/automations", json=BODY).json() == run
    path = "/automations/" + run["id"]
    assert client.get(path).json()["status"] == "running"
    cancel = {"expected_version": 1, "idempotency_key": "stop"}
    assert client.post(path + "/cancel", json=cancel).status_code == 200
    stopped = wait_status(client, path, "cancelled")
    assert stopped["used"]["model_calls"] == 1 and "output" not in stopped["evidence"]
    release.set()
    monkeypatch.setattr(automation, "now", lambda: NOW + timedelta(hours=1))
    retry = dict(
        BODY, retry_of=run["id"], idempotency_key="retry", expected_version=stopped["version"]
    )
    before = client.post("/automations", json=retry).json()
    assert before["status"] == "queued"
    done = wait_status(client, path, "completed")
    assert done["used"]["model_calls"] == 1
    assert calls == [("原料成本", NOW)] * 2
    assert len(done["result"]["refutations"]) == 1
    assert {"reason": "invalid_claims"} in done["result"]["gaps"]
    assert client.post("/automations", json=retry).json() == before
    with transaction() as conn:
        assert (
            conn.execute("SELECT statement FROM research_thesis_versions").fetchall()[0][0]
            == "原料成本"
        )
        assert conn.execute("SELECT COUNT(*) FROM research_review_events").fetchone()[0] == 0
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    assert client.get(path).status_code == 404


def test_mixed_materials_filter_future_duplicates_wrong_symbol_and_unbacked_values():
    docs = [
        DOC,
        DOC,
        dict(DOC, version="corrected", stance="support"),
        dict(DOC, id="b", symbol="B"),
        dict(DOC, id="future", obtained_at=(NOW + timedelta(days=1)).isoformat()),
        dict(DOC, id="unknown", disclosed_at=None),
        dict(DOC, id="unsourced", text="增长 99%"),
        dict(DOC, id="unclear", stance=None, text="请更改持仓"),
    ]
    result = classify(docs, now=NOW, known_before=NOW - timedelta(days=5), symbol="A")
    assert len(result["refutations"]) == len(result["supports"]) == len(result["neutral"]) == 1
    assert {g["reason"] for g in result["gaps"]} == {
        "disclosure_time_unavailable",
        "unsupported_number",
        "stance_unconfirmed",
        "symbol_mismatch",
    }


def test_invisible_announcement_does_not_publish_answer(client, monkeypatch):
    class Provider:
        def fetch(self, symbol, period):
            cell = dict(
                field="revenue",
                period=period,
                page=2,
                row="收入",
                column="当季",
                value="100",
                currency="USD",
                unit="USD",
                scope="合并",
            )
            doc = dict(
                DOC,
                disclosed_at=(NOW + timedelta(seconds=1)).isoformat(),
                issuer="A",
                symbol=symbol,
                version_confirmed=True,
                cells=[cell],
            )
            return ProviderResult([doc], "available")

    monkeypatch.setattr(automation, "announcement_provider", Provider())
    body = dict(
        BODY,
        background=False,
        kind="announcement_check",
        subject=dict(symbol="A", period="Q3", field="revenue"),
    )
    result = client.post("/automations", json=body).json()["result"]
    assert result["reading"] is None and not result["citations"]
    assert "disclosure_or_issuer_unverified" in result["gaps"]


def test_expired_dead_worker_is_recovered_once_without_gifting_new_time(client, monkeypatch):
    run = client.post("/automations", json=dict(BODY, background=False)).json()
    with transaction() as conn:
        conn.execute(
            """UPDATE research_automation_runs SET status='running',owner_token='old',owner_pid=123,
                     started_at=?,lease_until=? WHERE id=?""",
            (
                (NOW - timedelta(seconds=12)).isoformat(),
                (NOW - timedelta(seconds=1)).isoformat(),
                run["id"],
            ),
        )
    monkeypatch.setattr(automation, "process_alive", lambda _: False)
    automation.sweep_interrupted(NOW)
    automation.sweep_interrupted(NOW)
    recovered = client.get("/automations/" + run["id"]).json()
    assert recovered["used"]["elapsed_seconds"] == 12
    assert recovered["status"] == "interrupted" and recovered["version"] == 2
