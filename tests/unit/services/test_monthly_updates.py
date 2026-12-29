"""Independent counts for event timing, effective revisions and minimum sample sizes."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import settings
from app.services.research.monthly import completion, monthly, patterns
from app.storage import database
from app.storage.research_store import transaction

MONDAY = datetime(2026, 9, 7, 2, tzinfo=UTC)


def test_first_update_per_person_per_week_requires_elapsed_seven_days_and_reason():
    def event(user, day, delay=None, **extra):
        at = MONDAY + timedelta(days=day)
        return dict(
            workspace_id=user,
            id=user + str(day),
            at=at,
            outcome="met",
            action="confirm",
            reason="checked",
            handled=at + timedelta(days=delay) if delay else None,
            **extra,
        )

    excluded = [event("d", 0, 1, revoked=True), event("e", 0, 1, demo=True), event("f", 6, 1)]
    rows = [event("a", 0, 2), event("a", 2, 1), event("b", 0, 8), event("c", 0)]
    args = dict(start=MONDAY, end=MONDAY + timedelta(days=30), now=MONDAY + timedelta(days=9))
    result = completion(list(reversed(rows + excluded + rows)), **args)
    assert [result["completed"], result["eligible"]] == [1, 3]
    assert completion(excluded, **args)["eligible"] == 0
    assert completion([{**rows[0], "reason": " "}], **args)["completed"] == 0
    assert completion([{**rows[0], "action": "snooze"}], **args)["completed"] == 0


def test_distribution_demands_matching_basis_direction_and_two_periods():
    events = [
        dict(
            metric="gross_margin_sq",
            operator=">=",
            unit="ratio",
            basis="single",
            at=MONDAY,
            outcome="met" if i else "not_met",
            id=str(i),
            target_period="2026Q2",
        )
        for i in range(5)
    ]

    def read(rows):
        return patterns(rows, MONDAY, MONDAY + timedelta(days=1), set())[0]

    assert not read(events[:4]) and not read(events)
    events[-1]["target_period"] = "2026Q3"
    assert read(events) == [
        dict(
            metric="gross_margin_sq",
            operator=">=",
            unit="ratio",
            basis="single",
            total=5,
            not_met=1,
            periods=2,
            href="/reviews/0",
        )
    ]
    for change in (
        dict(operator="<"),
        dict(revoked=True),
        dict(demo=True),
        dict(basis="cumulative"),
    ):
        assert not read(events[:-1] + [{**events[-1], **change}])


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "month.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    from app.services.research.records import create_watch

    t = datetime(2026, 8, 31, 15, 59, tzinfo=UTC)
    rule = dict(
        kind="metric",
        metric="gross_margin_sq",
        operator=">=",
        threshold="0.30",
        target_period="2026Q3",
    )
    return create_watch(
        dict(
            market="CN",
            symbol="600000",
            statement="单季毛利率",
            counter_evidence=["原料涨价"],
            rule=rule,
            idempotency_key="test",
        ),
        t,
    )


def test_cross_month_same_verdict_flip_and_next_month_action(db):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    with transaction() as conn:

        def check(key, at, outcome, next_id):
            conn.execute(
                "INSERT INTO research_check_results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    "local",
                    db["watch_item"]["id"],
                    db["rule"]["id"],
                    "2026Q3",
                    key,
                    outcome,
                    '{"value":"0.284"}',
                    "-0.016",
                    None,
                    at,
                    at,
                    next_id,
                ),
            )

        check("a", "2026-08-31T16:00:00+00:00", "met", "b")
        check("b", "2026-09-10T01:00:00+00:00", "not_met", "c")
        check("c", "2026-10-01T08:00:00+08:00", "not_met", None)
        conn.execute("""INSERT INTO research_review_events VALUES
                     ('r','local','c','maintain','等待成本改善',1,'2026-10-02T01:00:00Z','2026-10-02T01:00:00Z',NULL)""")
    assert monthly("2026-08", now=now)["counts"]["initial"] == 1
    september = monthly("2026-09", now=now)
    assert september["counts"] == dict(
        initial=0,
        revised=0,
        updates=1,
        not_met=1,
        met=0,
        handled=0,
        handled_old=0,
        unresolved=0,
        coverage=1,
        manual=0,
    )
    assert september["items"][0]["flip"] and september["items"][0]["href"] == "/reviews/c"
    assert september["completion"]["completed"] == 0 and september["completion"]["eligible"] == 1
    october = monthly("2026-10", now=now)
    assert october["counts"]["updates"] == 0
    assert october["counts"]["handled"] == october["counts"]["handled_old"] == 1
