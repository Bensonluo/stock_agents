"""The acceptance seed uses a fresh offline database and real storage paths."""

from app.api.routes import automation, quant
from app.config import settings
from app.quant.binding.binding import list_bindings
from app.quant.execution.trace import list_traces
from app.quant.plans.service import get_plan
from app.services.research import inbox, records
from app.storage import database, portfolio_store
from scripts.acceptance.serve_research_samples import NOW, seed


def test_seed_persists_research_and_portfolio(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(quant, "_LEDGER_SINGLETON", None)
    from app.services.portfolio import service as portfolio
    from app.services.research import providers

    monkeypatch.setattr(portfolio, "provider", portfolio.provider)
    monkeypatch.setitem(providers.REGISTRY, "gross_margin_sq", providers.REGISTRY["gross_margin_sq"])
    manifest = seed()
    items = records.list_items(now=NOW)
    assert len(items) == 4
    detail = records.detail(manifest["watch_item_id"])
    assert detail["thesis"]["direction"] == "up"
    assert detail["checks"][-1]["outcome"] == "not_met"
    assert detail["checks"][-1]["evidence"]["value"] == "0.284"
    items = inbox.list_inbox(NOW, status="all")
    assert items["counts"]["data_problems"] >= 1
    assert any(item["check_id"] == manifest["check_id"] for item in items["items"])
    assert portfolio_store.get(manifest["portfolio_id"])["positions"]
    with database.get_database()._get_connection() as conn:
        assert get_plan(conn, "local", manifest["plan_id"])
    bindings = list_bindings(quant.get_quant_ledger(), "local")
    assert bindings[0]["account"]["account_id"] == manifest["account_id"]
    assert automation.Store("local").get(manifest["announcement_run_id"])["status"] == "completed"
    assert automation.Store("local").get(manifest["counter_run_id"])["status"] == "completed"
    assert manifest["cycle"]["accounts"][0]["status"] == "rebalanced"
    ledger = quant.get_quant_ledger()
    assert ledger.list_orders(manifest["account_id"])
    assert ledger.list_fills(manifest["account_id"])
    assert list_traces(ledger, manifest["account_id"])
    reviews = [
        review
        for item in records.list_items(now=NOW)
        for review in records.detail(item["id"])["reviews"]
    ]
    assert {review["action"] for review in reviews} >= {"snooze", "maintain"}
