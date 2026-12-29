"""Offline real route / isolated SQLite coverage for the disclosure and review journey."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import report_comparison, research, research_reviews, research_scheduler
from app.config import settings
from app.services.research import providers, scheduler
from app.storage import database
from app.storage.research_store import transaction
from app.tools.data.cn_quarterly import FixedSampleProvider, ProviderResult
from tests.unit.api.report_samples import report_fixture, synthetic_review_history

BASE = "/api/research"
RULE = {
    "kind": "metric",
    "metric": "gross_margin_sq",
    "threshold": "0.30",
    "operator": ">=",
    "target_period": "2026Q3",
}
BODY = {
    "idempotency_key": "w",
    "market": "CN",
    "symbol": "600000",
    "statement": "核对成本",
    "rule": RULE,
    "direction": "up",
    "benchmark": "000300",
    "horizon_bars": 20,
}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "review.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    app = FastAPI()
    clock = [datetime(2026, 9, 30, tzinfo=UTC)]
    for module in (research, research_reviews, research_scheduler):
        app.include_router(module.router, prefix=BASE)
        monkeypatch.setattr(module, "now", lambda: clock[0])
    app.include_router(report_comparison.router, prefix=BASE)
    app.dependency_overrides[research_reviews.get_review_history] = lambda: synthetic_review_history
    source = FixedSampleProvider().fetch("600000", periods=[])
    rows = [replace(row, disclosed_at=f"2026-10-{10 + row.quarter}") for row in source.statements]
    provider = providers.QuarterlyEvidenceProvider(FixedSampleProvider(ProviderResult(rows, "ok")))
    monkeypatch.setitem(providers.REGISTRY, "gross_margin_sq", provider)
    return TestClient(app, base_url="http://testserver" + BASE), clock, rows


def watch(c, body=BODY):
    response = c.post("/watch-items", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def check(c, rule):
    return c.post(
        "/rules/" + rule["id"] + "/check", json={"expected_version": rule["version"]}
    ).json()["check"]


def resolve(c, task, key, action, **extra):
    return c.post(
        "/inbox/" + task["id"] + "/resolve",
        json={
            "action": action,
            "expected_version": task["version"],
            "idempotency_key": key,
            "reason": "核对过成本",
            **extra,
        },
    )


def archive(thread, day, quarter, *, reading=None):
    data = report_fixture(["600000"], "核对成本")
    report = data["report"]
    report["generated_at"] = day + "T10:00:00+00:00"
    report["sections"]["overview"]["market_summary"]["600000"].update(
        market="cn", as_of=report["generated_at"]
    )
    evidence = report["sections"]["evidence_index"]
    evidence["600000"] = [
        {
            **evidence["600000"][quarter],
            "basis": "single-quarter",
            "as_of": day,
            "metric_id": f"600000.fundamental.gross_margin_sq.{day}",
            **(reading or {}),
        }
    ]
    database.get_database().create_record(
        database.AnalysisRecord(
            thread_id=thread,
            symbols='["600000"]',
            query="合成报告",
            status="completed",
            result=json.dumps(data),
            created_at=day,
            updated_at=day,
        )
    )


def test_followup_uses_pre_disclosure_target_for_matching_revision_only(world):
    from app.api.routes import report_questions
    from app.services.research.report_evidence import frozen_report

    c, clock, _ = world
    c.app.include_router(report_questions.router, prefix=BASE)
    one = watch(c)["rule"]
    two = watch(c, {**BODY, "idempotency_key": "other", "rule": {**RULE, "threshold": "0.28"}})[
        "rule"
    ]
    clock[0] = datetime(2026, 10, 20, tzinfo=UTC)
    evidence = check(c, one)["evidence"]
    check(c, two)
    ref = evidence["source_ref"]
    scope = evidence["raw_fields"]["scope"]
    archive("linked", "2026-10-30", 0, reading={"source_ref": ref, "scope": scope})
    archive("unlinked", "2026-10-30", 0, reading={"source_ref": "other", "scope": scope})

    def ask(thread, chosen=None):
        response = c.post(
            f"/reports/{thread}/follow-ups",
            json={
                "symbol": "600000",
                "request_id": "target-" + str(chosen),
                "question": "毛利率和原定目标比呢",
                "target_rule_id": chosen,
                "version": frozen_report(thread)["version"],
            },
        )
        assert response.is_success, response.text
        return response.json()

    choice = ask("linked")
    assert choice["status"] == "target_ambiguous"
    assert {t["rule_id"] for t in choice["targets"]} == {one["id"], two["id"]}
    assert "-1.6 个百分点" in ask("linked", one["id"])["answer"]
    assert "0.4 个百分点" in ask("linked", two["id"])["answer"]
    assert ask("unlinked", one["id"])["status"] == "target_unknown"


def test_from_archive_through_revisions_next_period_and_monthly(world):
    c, clock, rows = world
    archive("first", "2026-09-15", 1)
    item = watch(c, {**BODY, "source_thread_id": "first"})
    clock[0] = datetime(2026, 10, 20, tzinfo=UTC)
    archive("later", "2026-10-19", 0)
    comparison = c.get("/reports/compare", params={"to": "later", "symbol": "600000"}).json()
    assert comparison["rows"][0]["difference"] == "-3.7 个百分点"
    rule = item["rule"]
    trial = c.post("/rules/" + rule["id"] + "/trial", json={"threshold": "0.28"}).json()["trial"]
    assert trial["outcome"] == "met"
    path = "/watch-items/" + item["watch_item"]["id"]
    assert c.get(path).json()["checks"] == []
    first = check(c, rule)
    assert first["outcome"] == "not_met" and first["difference"] == "-0.016"
    task = c.get("/inbox").json()["items"][0]
    assert task["conditions"][0]["check_id"] == first["id"]
    assert resolve(c, task, "review", "maintain").is_success
    rows.append(
        replace(
            rows[2],
            revision="same",
            revision_of="initial",
            operating_cost=Decimal("207.9"),
            disclosed_at="2026-10-21",
        )
    )
    clock[0] = datetime(2026, 10, 22, tzinfo=UTC)
    assert check(c, rule)["outcome"] == "not_met"
    assert len(c.get(path).json()["reviews"]) == 1
    assert c.get("/inbox").json()["counts"]["open"] == 0
    rows.append(
        replace(
            rows[2],
            revision="flip",
            revision_of="same",
            operating_cost=Decimal("205.1"),
            disclosed_at="2026-10-23",
        )
    )
    clock[0] = datetime(2026, 10, 24, tzinfo=UTC)
    changed = check(c, rule)
    assert changed["outcome"] == "met" and check(c, rule)["deduplicated"]
    pending = c.get("/inbox").json()["items"]
    assert len(pending) == 1
    assert resolve(c, task, "old", "maintain").status_code == 409
    assert resolve(c, pending[0], "confirmed", "confirm").is_success
    completed = next(x for x in c.get(path).json()["tasks"] if x["check_id"] == changed["id"])
    response = resolve(c, completed, "next", "next", new_rule={**RULE, "target_period": "2026Q4"})
    assert response.json()["rule"]["version"] == 2
    original = c.get("/reviews/" + first["id"]).json()
    assert original["superseded_by"] == changed["id"]
    assert original["readings"]["visible_then"]["value"] == "0.284"
    assert Decimal(original["readings"]["corrected_original"]["value"]) == Decimal(".31")
    assert original["readings"]["as_corrected"]["retrospective"]
    report = c.get("/reviews/monthly?month=2026-10").json()
    assert (
        report["counts"]["updates"] == report["counts"]["met"] == report["counts"]["handled"] == 1
    )
    assert report["items"][0]["flip"] and not report["counts"]["initial"]


def test_manual_due_twice_exactly_once_and_version_guard(world):
    c, clock, _ = world
    item = watch(
        c,
        {**BODY, "rule": {"kind": "manual", "note": "核对", "due_at": "2026-10-01T07:00:00+08:00"}},
    )
    clock[0] = datetime(2026, 10, 1, tzinfo=UTC)
    scheduler.enqueue_missing(clock[0])
    first = c.get("/inbox").json()["items"][0]
    assert first["kind"] == "manual_due" and not first["check_id"]
    next_rule = {"kind": "manual", "due_at": "2026-10-02T07:00:00+08:00"}
    saved = resolve(c, first, "one", "complete", new_rule=next_rule)
    assert (
        saved.is_success
        and resolve(c, first, "one", "complete", new_rule=next_rule).json() == saved.json()
    )
    assert resolve(c, first, "one", "complete", reason="不同").status_code == 409
    assert resolve(c, first, "stale", "complete").status_code == 409
    assert c.get("/inbox").json()["counts"]["open"] == 0
    clock[0] = datetime(2026, 10, 2, tzinfo=UTC)
    scheduler.enqueue_missing(clock[0])
    scheduler.enqueue_missing(clock[0])
    tasks = c.get("/inbox").json()["items"]
    assert len(tasks) == 1 and tasks[0]["id"] != first["id"]
    assert resolve(c, tasks[0], "two", "complete", reason="第二次结论").is_success
    assert c.get("/reviews/monthly?month=2026-10").json()["counts"]["manual"] == 2
    assert len(c.get("/reviews/timeline?kind=review").json()["items"]) == 2
    assert c.get("/watch-items/" + item["watch_item"]["id"]).json()["checks"] == []
    with transaction() as conn:
        assert conn.execute("SELECT count(*) FROM research_rule_versions").fetchone()[0] == 2


@pytest.mark.parametrize(
    ("timestamp", "outcome"),
    [
        ("2026-10-13", "basis_conflict"),
        ("2026-10-13T18:00:00+08:00", "not_met"),
        ("2026-10-13T19:00:00+08:00", "met"),
        ("2026-10-13T20:00:00+08:00", "met"),
    ],
)
def test_time_precision_decides_prior_rule(world, timestamp, outcome):
    c, clock, rows = world
    item = watch(c)
    rows[2] = replace(rows[2], disclosed_at=timestamp)
    clock[0] = datetime(2026, 10, 13, 11, tzinfo=UTC)
    rule = c.post(
        "/theses/" + item["thesis"]["id"] + "/versions",
        json={"expected_version": 1, "rule": {**RULE, "threshold": "0.28"}},
    ).json()["rule"]
    if len(timestamp) == 10:
        assert check(c, rule)["outcome"] == "waiting_disclosure"
    clock[0] = datetime(2026, 10, 14, tzinfo=UTC)
    result = check(c, rule)
    assert result["outcome"] == outcome
    if outcome == "basis_conflict":
        assert result["reason"] == "ambiguous_disclosure_time"


def test_unordered_rows_and_late_receipt_do_not_mask_original(world):
    c, clock, rows = world
    rule = watch(c)["rule"]
    a, b, d = rows
    revised = replace(
        b,
        revision="updated",
        revision_of="initial",
        disclosed_at="2026-11-01",
        obtained_at="2026-11-05T00:00:00Z",
        operating_cost=Decimal("135.0"),
    )
    rows[:] = [revised, d, b, a, d, revised]
    for now, value in [((10, 20), "0.284"), ((11, 3), "0.284"), ((11, 6), "0.273")]:
        clock[0] = datetime(2026, *now, tzinfo=UTC)
        assert check(c, rule)["evidence"]["value"] == value


def test_api_independent_of_business_and_account(world):
    c, clock, _ = world
    clock[0] = datetime(2026, 10, 1, 9, tzinfo=UTC)
    rule = watch(c)["rule"]
    clock[0] = datetime(2026, 10, 20, tzinfo=UTC)
    result = check(c, rule)
    route = "/reviews/" + result["id"]
    assert c.get(route).json()["dimensions"]["direction"]["reason"] == "pending_maturity"
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    dimensions = c.get(route).json()["dimensions"]
    assert dimensions["direction"]["correct"]
    assert dimensions["execution"]["reason"] == "account_not_linked"
    assert [
        dimensions["relative"][k] for k in ("stock_return", "benchmark_return", "excess_return")
    ] == ["0.08", "0.12", "-0.04"]
    for missing in (False, True):

        async def changed(symbol, missing=missing):
            series = await synthetic_review_history(symbol)
            if symbol == "000300":
                if missing:
                    series["prices"].pop(series["sessions"][8]["date"])
                else:
                    series["currency"] = "USD"
            return series

        c.app.dependency_overrides[research_reviews.get_review_history] = lambda changed=changed: (
            changed
        )
        result = c.get(route).json()
        assert result["dimensions"]["relative"]["status"] == "unavailable"
        assert result["dimensions"]["direction"]["correct"]
        assert result["readings"]["visible_then"]["outcome"] == "not_met"


def test_legacy_inbox_migration_preserves_pending_and_accepts_second_rule():
    import sqlite3

    from app.storage.schema_scheduler import INBOX_SCHEMA_SQL, migrate_inbox_rule_key

    db = sqlite3.connect(":memory:")
    db.executescript(
        INBOX_SCHEMA_SQL.replace(
            "watch_item_id, rule_version_id, target_period", "watch_item_id, target_period"
        )
    )
    row = (
        "i",
        "local",
        "w",
        "r1",
        "2026Q3",
        "v1",
        "review",
        "snoozed",
        "a",
        "b",
        "c",
        "check",
        "prior",
        "{}",
        3,
    )
    insert = "INSERT INTO research_inbox VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    db.execute(insert, row)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(insert, ("other", "local", "w", "r2", *row[4:]))
    migrate_inbox_rule_key(db)
    migrate_inbox_rule_key(db)
    assert db.execute("SELECT * FROM research_inbox").fetchall() == [row]
    db.execute(insert, ("other", "local", "w", "r2", *row[4:]))
    assert db.execute("SELECT count(*) FROM research_inbox").fetchone()[0] == 2
    db.close()


def test_grouped_children_have_disjoint_snooze_and_resolution_targets(world):
    from app.services.research.inbox import sync_inbox

    c, clock, _ = world
    item = watch(c)
    clock[0] = datetime(2026, 10, 30, tzinfo=UTC)
    first = check(c, item["rule"])
    sync_inbox({**first, "id": "second", "rule_version_id": "second_rule"}, now=clock[0])
    group = c.get("/inbox").json()
    assert group["counts"]["open"] == 1
    children = group["items"][0]["conditions"]
    assert {t["check_id"] for t in children} == {first["id"], "second"}
    target = next(t for t in children if t["check_id"] == first["id"])
    assert resolve(c, target, "hold", "snooze", snooze_until="2026-11-01T00:00:00Z").is_success
    assert c.get("/inbox").json()["items"][0]["check_id"] == "second"
    clock[0] = datetime(2026, 11, 2, tzinfo=UTC)
    target = next(
        t for t in c.get("/inbox").json()["items"][0]["conditions"] if t["check_id"] == first["id"]
    )
    assert resolve(c, target, "maintain", "maintain").is_success
    assert c.get("/inbox").json()["items"][0]["check_id"] == "second"
    assert (
        resolve(c, {**target, "version": target["version"] + 1}, "note", "note").status_code == 409
    )


def test_problem_then_recheck_recovers_and_archive_stops_checks(world):
    c, clock, rows = world
    item = watch(c)
    clock[0] = datetime(2026, 10, 30, tzinfo=UTC)
    original = rows[2]
    rows[2] = replace(original, operating_cost=None)
    first = check(c, item["rule"])
    assert first["reason"] == "missing_cost"
    problem = c.get("/inbox").json()["items"][0]
    assert problem["kind"] == "data_problem"
    rows[2] = original
    path = "/watch-items/" + item["watch_item"]["id"]
    assert c.post(path + "/recheck").json()["checks"][0]["outcome"] == "not_met"
    inbox = c.get("/inbox").json()
    assert inbox["counts"] == {"open": 1, "snoozed": 0, "done": 1, "data_problems": 0}
    assert inbox["items"][0]["kind"] == "review"
    assert c.post(path + "/status", json={"status": "paused"}).is_success
    assert c.get("/inbox").json()["counts"]["open"] == 0
    assert c.post(path + "/status", json={"status": "active"}).is_success
    assert c.get("/inbox").json()["items"][0]["id"] == inbox["items"][0]["id"]
    assert c.post(path + "/status", json={"status": "archived"}).is_success
    assert c.get("/inbox").json()["counts"] == {
        "open": 0, "snoozed": 0, "done": 1, "data_problems": 0,
    }
    assert c.get("/workbench").json()["digest"]["pending"] == 0
    assert all(not task["actions"] for task in c.get(path).json()["tasks"])
    assert c.get(path).json()["reviews"] == []
    assert c.post(path + "/recheck").status_code == 409
    assert resolve(c, inbox["items"][0], "late", "maintain").status_code == 409


@pytest.mark.parametrize("handled", [True, False])
def test_restored_same_revision_preserves_decision_and_replaces_transient_gap(world, handled):
    c, clock, rows = world
    item = watch(c)
    rule = item["rule"]
    clock[0] = datetime(2026, 10, 20, tzinfo=UTC)
    first = check(c, rule)
    task = c.get("/inbox").json()["items"][0]
    if handled:
        assert resolve(c, task, "review", "maintain").is_success
    original = rows[2]
    for day in (21, 23):
        rows[2] = replace(original, operating_cost=None)
        clock[0] = datetime(2026, 10, day, tzinfo=UTC)
        assert check(c, rule)["reason"] == "missing_cost"
        assert [r["kind"] for r in c.get("/inbox").json()["items"]] == ["data_problem"]
        rows[2] = original
        clock[0] = datetime(2026, 10, day + 1, tzinfo=UTC)
        recovered = check(c, rule)
        assert recovered["id"] != first["id"] and recovered["superseded_by"] is None
        assert check(c, rule)["id"] == recovered["id"]
        assert c.get("/inbox").json()["counts"]["data_problems"] == 0
        assert c.get("/workbench").json()["digest"]["pending"] == int(not handled)
    assert c.get("/reviews/" + first["id"]).json()["superseded_by"] == recovered["id"]
    if not handled:
        pending = c.get("/inbox").json()["items"][0]
        assert pending["check_id"] == recovered["id"] and pending["id"] == task["id"]
        assert resolve(c, pending, "review", "maintain").is_success
    assert c.get("/inbox").json()["items"] == []
    clock[0] = datetime(2026, 11, 1, tzinfo=UTC)
    report = c.get("/reviews/monthly?month=2026-10").json()
    assert report["counts"]["handled"] == report["counts"]["updates"] == 1
    assert report["counts"]["unresolved"] == 0
    assert report["completion"]["completed"] == 1
    assert report["items"][0]["at"].startswith("2026-10-20")
    with transaction() as conn:
        count = conn.execute("SELECT count(*) FROM research_events WHERE kind='update_visible'")
        assert count.fetchone()[0] == 1


def test_unreceived_quarter_cannot_be_judged(world):
    c, clock, rows = world
    rule = watch(c)["rule"]
    clock[0] = datetime(2026, 10, 20, tzinfo=UTC)
    rows[2] = replace(rows[2], obtained_at="2026-11-01T00:00:00Z")
    waiting = check(c, rule)
    assert waiting["reason"] == "not_obtained" and waiting["evidence"] is None
    clock[0] = datetime(2026, 11, 2, tzinfo=UTC)
    assert check(c, rule)["outcome"] == "not_met"
