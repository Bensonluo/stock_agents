import sqlite3
from datetime import UTC, datetime

import pytest

from app.config import settings
from app.services.research import checks, records, rules, stock_review
from app.storage import database
from app.storage.schema_research import RESEARCH_SCHEMA_SQL
from app.storage.schema_reviews import migrate_review_columns


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "review.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")


def test_migration_preserves_old_rows_and_is_idempotent():
    conn = sqlite3.connect(":memory:")
    conn.executescript(RESEARCH_SCHEMA_SQL)
    conn.execute("INSERT INTO research_thesis_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", ("t", "local", "w", 1, "reason", "[]", None, None, None, "2026-01-01", None, "2026-01-01"))
    migrate_review_columns(conn)
    migrate_review_columns(conn)
    assert conn.execute("SELECT id,statement,direction,horizon_bars,benchmark,plan_id FROM research_thesis_versions").fetchone() == ("t", "reason", None, None, None, None)


@pytest.mark.asyncio
async def test_business_direction_and_relative_are_independent(isolated, monkeypatch):
    start = datetime(2026, 1, 1, tzinfo=UTC)
    data = records.create_watch({"market": "US", "symbol": "ABC", "statement": "margin", "counter_evidence": [], "direction": "up", "horizon_bars": 2, "benchmark": "IDX", "idempotency_key": "x", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}, start)
    evidence = {"metric": "margin", "value": "0.284", "revision": "1", "disclosed_at": "2026-01-02T00:00:00+00:00"}
    provider = rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): evidence})
    monkeypatch.setattr(rules, "provider", provider)
    check = checks.run_check(data["rule"]["id"], now=datetime(2026, 1, 7, tzinfo=UTC), registry={})
    sessions = [{"date": f"2026-01-0{i}", "close_at": f"2026-01-0{i}T20:00:00+00:00"} for i in (2, 3, 4)]
    async def fetch(symbol):
        values = [100, 104, 108] if symbol == "ABC" else [100, 106, 112]
        return {"adjustment": "consistent", "calendar_complete": True, "calendar_start_at": "2025-12-01T00:00:00+00:00", "sessions": sessions, "prices": dict(zip((x["date"] for x in sessions), values)), "currency": "USD", "return_basis": "price"}
    result = await stock_review.detail(check["id"], now=datetime(2026, 1, 7, tzinfo=UTC), fetch_history=fetch)
    assert result["readings"]["visible_then"]["outcome"] == "not_met"
    assert result["dimensions"]["direction"]["correct"] is True
    assert result["dimensions"]["relative"]["excess_return"] == "-0.04"
    assert result["dimensions"]["execution"]["reason"] == "account_not_linked"


@pytest.mark.asyncio
async def test_revision_and_restatement_keep_both_values_and_rule_versions(isolated, monkeypatch):
    created = datetime(2026, 1, 1, tzinfo=UTC)
    data = records.create_watch({"market": "US", "symbol": "ABC", "statement": "old", "counter_evidence": ["cost"], "idempotency_key": "revision", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}, created)
    evidence = {"metric": "margin", "value": "0.284", "revision": "1", "disclosed_at": "2026-01-02T00:00:00+00:00"}
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): evidence}))
    first = checks.run_check(data["rule"]["id"], now=datetime(2026, 1, 3, tzinfo=UTC), registry={})
    changed = records.update_thesis(data["thesis"]["id"], {"expected_version": 1, "statement": "new", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.29"}}, datetime(2026, 1, 4, tzinfo=UTC))
    evidence.update(value="0.305", revision="2")
    checks.run_check(changed["rule"]["id"], now=datetime(2026, 1, 5, tzinfo=UTC), registry={})
    result = await stock_review.detail(first["id"], now=datetime(2026, 1, 6, tzinfo=UTC))
    before = result["readings"]["visible_then"]
    after = result["readings"]["as_corrected"]
    assert (before["rule_version"], before["value"], before["outcome"]) == (1, "0.284", "not_met")
    assert (after["rule_version"], after["value"], after["outcome"]) == (2, "0.305", "met")
    assert after["retrospective"] is True


@pytest.mark.asyncio
async def test_neutral_and_unripe_windows_do_not_hide_business(isolated, monkeypatch):
    data = records.create_watch({"market": "US", "symbol": "ABC", "statement": "reason", "counter_evidence": [], "direction": "neutral", "horizon_bars": 2, "idempotency_key": "neutral", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}, datetime(2026, 1, 1, tzinfo=UTC))
    evidence = {"metric": "margin", "value": "0.31", "disclosed_at": "2026-01-02T00:00:00+00:00"}
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): evidence}))
    check = checks.run_check(data["rule"]["id"], now=datetime(2026, 1, 3, tzinfo=UTC), registry={})
    result = await stock_review.detail(check["id"], now=datetime(2026, 1, 3, tzinfo=UTC))
    assert result["readings"]["visible_then"]["outcome"] == "met"
    assert result["dimensions"]["direction"]["reason"] == "claims_non_directional"
    assert result["dimensions"]["relative"]["reason"] == "benchmark_not_connected"


@pytest.mark.asyncio
async def test_falling_price_and_unripe_window_do_not_change_met_business(isolated, monkeypatch):
    data = records.create_watch({"market": "US", "symbol": "ABC", "statement": "reason", "counter_evidence": [], "direction": "up", "horizon_bars": 1, "idempotency_key": "fall", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}, datetime(2026, 1, 1, tzinfo=UTC))
    evidence = {"metric": "margin", "value": "0.31", "disclosed_at": "2026-01-02T00:00:00+00:00"}
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): evidence}))
    check = checks.run_check(data["rule"]["id"], now=datetime(2026, 1, 4, tzinfo=UTC), registry={})
    async def fetch(_symbol):
        return {"adjustment": "consistent", "calendar_complete": True, "calendar_start_at": "2025-12-01T00:00:00+00:00", "sessions": [{"date": "2026-01-02", "close_at": "2026-01-02T20:00:00+00:00"}, {"date": "2026-01-03", "close_at": "2026-01-03T20:00:00+00:00"}], "prices": {"2026-01-02": 100, "2026-01-03": 92}, "currency": "USD"}
    mature = await stock_review.detail(check["id"], now=datetime(2026, 1, 4, tzinfo=UTC), fetch_history=fetch)
    assert mature["readings"]["visible_then"]["outcome"] == "met"
    assert mature["dimensions"]["direction"]["correct"] is False
    pending = await stock_review.detail(check["id"], now=datetime(2026, 1, 3, tzinfo=UTC), fetch_history=fetch)
    assert pending["dimensions"]["direction"]["reason"] == "pending_maturity"
    assert pending["readings"]["visible_then"]["outcome"] == "met"


@pytest.mark.asyncio
async def test_strategy_uses_plan_versions_own_experiment_not_its_source(isolated, monkeypatch):
    import json

    data = records.create_watch({"market": "US", "symbol": "ABC", "statement": "reason", "counter_evidence": [], "plan_id": "p", "idempotency_key": "plan", "rule": {"kind": "metric", "metric": "margin", "operator": ">=", "threshold": "0.30"}}, datetime(2026, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(rules, "provider", rules.InMemoryEvidenceProvider({("US", "ABC", "margin", None): {"metric": "margin", "value": "0.31", "disclosed_at": "2026-01-02T00:00:00+00:00"}}))
    check = checks.run_check(data["rule"]["id"], now=datetime(2026, 1, 4, tzinfo=UTC), registry={})
    with database.get_database()._get_connection() as conn:
        conn.execute("INSERT INTO quant_experiments VALUES (?,?,?,?,?)", ("run", "local", "backtest", json.dumps({"results_summary": {"return": "0.1"}}), "2026-01-02"))
        conn.execute("INSERT INTO quant_plans VALUES (?,?,?,?,?,?)", ("p", "local", "plan", "key", "{}", "2026-01-01"))
        conn.execute("INSERT INTO quant_plan_versions VALUES (?,?,?,?,?,?,?,?)", ("v", "local", "p", 1, "{}", "different", "run", "2026-01-02"))
        conn.commit()
    result = await stock_review.detail(check["id"], now=datetime(2026, 1, 4, tzinfo=UTC))
    assert result["dimensions"]["strategy"]["scope"] == "in_sample"
    assert result["dimensions"]["strategy"]["metrics"] == {"return": "0.1"}
