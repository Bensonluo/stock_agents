import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest
from fastapi import HTTPException

from app.api.routes import research
from app.config import settings
from app.services.research import checks, records
from app.services.research import providers as evidence_providers
from app.services.research.providers import QuarterlyEvidenceProvider
from app.storage import database
from app.tools.data.cn_quarterly import FixedSampleProvider, ProviderResult, statements_from_frame


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    at = datetime(2026, 10, 1, tzinfo=UTC)
    item = records.create_watch({"market": "CN", "symbol": "600000", "statement": "reason", "idempotency_key": "x", "rule": {"kind": "metric", "metric": "gross_margin_sq", "operator": ">=", "threshold": "0.30", "target_period": "2026Q3"}}, at)
    source = FixedSampleProvider().fetch("600000", periods=[])
    rows = [replace(row, disclosed_at=f"2026-10-{10 + row.quarter:02d}T18:00:00+00:00") for row in source.statements]
    return at, item, rows


def registry(rows):
    return {"gross_margin_sq": QuarterlyEvidenceProvider(FixedSampleProvider(ProviderResult(rows, "ok")))}


def test_waiting_trigger_dedup_and_correction(setup):
    at, item, rows = setup
    rule = item["rule"]["id"]
    before = checks.run_check(rule, now=at, registry=registry(rows))
    assert before["outcome"] == "waiting_disclosure"
    after = checks.run_check(rule, now=at + timedelta(days=20), registry=registry(rows))
    assert (after["outcome"], after["evidence"]["value"], after["difference"]) == ("not_met", "0.284", "-0.016")
    assert after["evidence"]["previous_quarter_difference"] == "-0.037"
    assert after["price_performance"]["reason"] == "quotes_not_connected"
    assert checks.run_check(rule, now=at + timedelta(days=21), registry=registry(rows))["id"] == after["id"]
    corrected = replace(rows[-1], operating_cost=Decimal("205.6"), revision="corrected", revision_of="initial", disclosed_at="2026-10-22T00:00:00+00:00")
    result = checks.run_check(rule, now=at + timedelta(days=22), registry=registry(rows + [corrected]))
    assert result["outcome"] == "met"
    history = records.detail(item["watch_item"]["id"])["checks"]
    assert next(c for c in history if c["id"] == after["id"])["superseded_by"] == result["id"]


@pytest.mark.parametrize(("cost", "outcome"), [("206.1", "met"), ("206.1001", "not_met"), (None, "insufficient_data")])
def test_precision_and_missing_cost(setup, cost, outcome):
    at, item, rows = setup
    rows[-1] = replace(rows[-1], operating_cost=Decimal(cost) if cost else None)
    result = checks.run_check(item["rule"]["id"], now=at + timedelta(days=20), registry=registry(rows))
    assert result["outcome"] == outcome
    if cost == "206.1001":
        assert result["difference"] == "-0.000001"
    if cost is None:
        assert result["reason"] == "missing_cost"


def test_late_fetch_uses_rule_at_disclosure_and_trial_does_not_write(setup):
    at, item, rows = setup
    disclosed = datetime(2026, 10, 13, 18, tzinfo=UTC)
    changed = records.update_thesis(item["thesis"]["id"], {
        "expected_version": 1,
        "rule": {"kind": "metric", "metric": "gross_margin_sq", "operator": ">=",
                 "threshold": "0.28", "target_period": "2026Q3"},
    }, disclosed + timedelta(hours=1))
    with database.get_database()._get_connection() as conn:
        count = conn.execute("SELECT count(*) FROM research_check_results").fetchone()[0]
    trial, _ = checks.evaluate_rule(changed["rule"], item["watch_item"], [changed["rule"]],
                                    now=disclosed + timedelta(hours=2), registry=registry(rows),
                                    trial=True)
    assert trial["outcome"] == "met"
    with database.get_database()._get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM research_check_results").fetchone()[0] == count
    result = checks.run_check(changed["rule"]["id"], now=disclosed + timedelta(hours=2),
                              registry=registry(rows))
    assert (result["outcome"], result["rule_version_id"]) == ("not_met", item["rule"]["id"])


def test_corrected_review_and_checks_survive_independent_process(setup, monkeypatch):
    at, item, rows = setup
    checked_at = at + timedelta(days=20)
    rule_id = item["rule"]["id"]
    original = checks.run_check(rule_id, now=checked_at, registry=registry(rows))
    monkeypatch.setattr(research, "now", lambda: checked_at)
    review = research.resolve(original["id"], research.ReviewInput(
        item_version=1, action="maintain", reason="reviewed"
    ))["review"]
    corrected = replace(rows[-1], operating_cost=Decimal("205.6"), revision="corrected",
                        revision_of="initial", disclosed_at="2026-10-22T00:00:00+00:00")
    revised = checks.run_check(rule_id, now=checked_at + timedelta(days=2),
                               registry=registry(rows + [corrected]))
    saved = records.detail(item["watch_item"]["id"])
    old = next(check for check in saved["checks"] if check["id"] == original["id"])
    prior_review = next(entry for entry in saved["reviews"] if entry["id"] == review["id"])
    assert (old["outcome"], old["superseded_by"], revised["outcome"]) == (
        "not_met", revised["id"], "met"
    )
    assert prior_review["corrected"] == 1
    script = """import json, sys
from pathlib import Path
from app.config import settings
from app.storage import database
from app.services.research.records import detail
database.DB_PATH = Path(sys.argv[1])
settings.research_workspace_mode = 'single'
print(json.dumps(detail(sys.argv[2]), ensure_ascii=False))
"""
    process = subprocess.run(
        [sys.executable, "-c", script, str(database.DB_PATH), item["watch_item"]["id"]],
        check=True, capture_output=True, text=True,
    )
    reopened = json.loads(process.stdout)
    assert reopened["checks"] == saved["checks"]
    assert reopened["reviews"] == saved["reviews"]


def test_guard_blocks_check_before_storage(setup):
    at, item, rows = setup

    def guard(conn):
        raise RuntimeError("lease lost")

    with pytest.raises(RuntimeError, match="lease lost"):
        checks.run_check(item["rule"]["id"], now=at, registry=registry(rows), guard=guard)
    assert records.detail(item["watch_item"]["id"])["checks"] == []


def test_source_conflict_never_produces_direction(setup):
    at, item, rows = setup
    other = [replace(row, source="second", operating_cost=row.operating_cost -
                     (Decimal("10") if row.quarter == 3 else Decimal("0"))) for row in rows]
    result = checks.run_check(item["rule"]["id"], now=at + timedelta(days=20),
                              registry=registry(rows + other))
    assert result["outcome"] == "basis_conflict"
    assert result["reason"] == "source_conflict"


def test_following_after_disclosure_is_not_forward_hit(setup):
    at, item, rows = setup
    later = records.create_watch({
        "market": "CN", "symbol": "600000", "statement": "late", "idempotency_key": "late",
        "rule": {"kind": "metric", "metric": "gross_margin_sq", "operator": ">=",
                 "threshold": "0.30", "target_period": "2026Q3"},
    }, at + timedelta(days=15))
    result = checks.run_check(later["rule"]["id"], now=at + timedelta(days=20),
                              registry=registry(rows))
    assert result["outcome"] == "watched_after_disclosure"
    assert result["triggered_at"] is None


def test_unavailable_and_paused(setup):
    at, item, rows = setup
    provider = QuarterlyEvidenceProvider(FixedSampleProvider(ProviderResult([], "unavailable", "feed_down")))
    result = checks.run_check(item["rule"]["id"], now=at, registry={"gross_margin_sq": provider})
    assert (result["outcome"], result["reason"]) == ("insufficient_data", "feed_down")
    records.set_status(item["watch_item"]["id"], "paused", at)
    with pytest.raises(HTTPException):
        checks.run_check(item["rule"]["id"], now=at, registry=registry(rows))

class _OneReading:
    """A source that answers with one prepared reading, whatever the time asked."""

    def __init__(self, evidence):
        self.evidence = evidence

    def latest(self, symbol, *, at):
        return evidence_providers.ProviderResult(self.evidence, "ok")

    def availability(self, symbol):
        return "available"


def test_a_revision_dated_after_now_is_not_judged_before_its_disclosure(setup):
    at, item, rows = setup
    rule_id = item["rule"]["id"]
    asked = datetime(2026, 10, 15, tzinfo=UTC)
    reading = registry(rows)["gross_margin_sq"].latest("600000", at=asked).evidence[-1]
    # The period was first disclosed on 13 October; the reading in hand is a
    # revision dated 22 October that claims to have been obtained on 15 October.
    later = {**reading, "disclosed_at": "2026-10-22T00:00:00+00:00"}
    source = {"gross_margin_sq": _OneReading([later])}
    before = checks.run_check(rule_id, now=asked, registry=source)
    assert (before["outcome"], before["reason"], before["evidence"]) == (
        "waiting_disclosure", "revision_not_yet_visible", None
    )
    # Once the revision is public, a reading obtained before it was disclosed
    # still cannot attest to it.
    stale = checks.run_check(rule_id, now=datetime(2026, 10, 23, tzinfo=UTC), registry=source)
    assert (stale["outcome"], stale["reason"]) == ("insufficient_data", "not_obtained")
    # Obtained after its disclosure, the revision's own value is judged.
    in_hand = {"gross_margin_sq": _OneReading([{**later, "obtained_at": "2026-10-23T00:00:00+00:00"}])}
    judged = checks.run_check(rule_id, now=datetime(2026, 10, 24, tzinfo=UTC), registry=in_hand)
    assert (judged["outcome"], judged["evidence"]["value"], judged["evidence"]["revision"]) == (
        "not_met", "0.284", reading["revision"]
    )


def test_the_visible_version_is_judged_while_a_later_revision_is_not_yet_public(setup):
    at, item, rows = setup
    corrected = replace(rows[-1], operating_cost=Decimal("205.6"), revision="corrected",
                        revision_of="initial", disclosed_at="2026-10-22T00:00:00+00:00")
    before = checks.run_check(item["rule"]["id"], now=at + timedelta(days=14),
                              registry=registry(rows + [corrected]))
    assert (before["outcome"], before["evidence"]["value"]) == ("not_met", "0.284")
    assert before["evidence"]["revision"].endswith(":initial")
    after = checks.run_check(item["rule"]["id"], now=at + timedelta(days=22),
                             registry=registry(rows + [corrected]))
    assert (after["outcome"], after["evidence"]["revision"].split("|")[0][-10:]) == (
        "met", ":corrected"
    )


def test_an_announcement_date_alone_is_visible_only_from_the_next_local_day(setup):
    at, item, _rows = setup
    frame = pd.DataFrame({"报告日": ["20260331", "20260630", "20260930"],
                          "营业总收入": [100, 200, 300], "营业成本": [68.2, 136.1, 207.7],
                          "单位": ["元"] * 3, "币种": ["CNY"] * 3, "报表类型": ["合并"] * 3,
                          "公告日期": ["20260425", "20260825", "20261013"]})
    statements = statements_from_frame("600000", frame)
    source = {"gross_margin_sq": QuarterlyEvidenceProvider(FixedSampleProvider(ProviderResult(statements, "ok")))}
    # 13 October 2026 at 08:01 in Shanghai: the announcement's day has begun, not ended.
    morning = datetime(2026, 10, 13, 0, 1, tzinfo=UTC)
    waiting = checks.run_check(item["rule"]["id"], now=morning, registry=source)
    assert (waiting["outcome"], waiting["reason"]) == ("waiting_disclosure", "not_disclosed")
    # Midnight at the start of 14 October in Shanghai: the date is visible.
    judged = checks.run_check(item["rule"]["id"], now=datetime(2026, 10, 13, 16, tzinfo=UTC), registry=source)
    assert (judged["outcome"], judged["evidence"]["value"]) == ("not_met", "0.284")
    assert judged["evidence"]["disclosed_at"] == "2026-10-13T16:00:00+00:00"
    assert judged["evidence"]["disclosed_at_precision"] == "date"
    assert judged["evidence"]["previous_quarter_difference"] == "-0.037"
