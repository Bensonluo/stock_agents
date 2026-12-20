"""Research archive API; personal writes are disabled in shared mode."""

import base64
import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.services.research import checks, records
from app.storage.research_store import (
    all_rows,
    require,
    stamp,
    transaction,
    uid,
    workspace,
    workspace_context,
)

router = APIRouter()


def now():
    return datetime.now(UTC)


class RuleInput(BaseModel):
    kind: Literal["metric", "manual"]
    metric: str | None = None
    operator: Literal[">=", ">", "<=", "<", "=="] | None = None
    threshold: str | None = None
    target_period: str | None = Field(default=None, pattern=r"^\d{4}Q[1-4]$")
    deadline_at: datetime | None = None
    due_at: datetime | None = None
    note: str | None = None

    @field_validator("threshold")
    @classmethod
    def finite_decimal(cls, value):
        if value is not None:
            try:
                if not Decimal(value).is_finite():
                    raise ValueError("Expected finite decimal")
            except InvalidOperation as exc:
                raise ValueError("Expected decimal string") from exc
        return value

    def model_post_init(self, context):
        if self.kind == "metric" and (not self.metric or not self.operator or self.threshold is None):
            raise ValueError("Metric, operator and threshold are required")
        for value in (self.deadline_at, self.due_at):
            if value is not None and value.utcoffset() is None:
                raise ValueError("Timestamp requires a timezone")


class ReviewContextInput(BaseModel):
    direction: Literal["up", "down", "neutral"] | None = None
    horizon_bars: int | None = Field(default=None, ge=1, le=2520)
    benchmark: str | None = Field(default=None, max_length=100)
    plan_id: str | None = Field(default=None, max_length=100)


class WatchInput(ReviewContextInput):
    market: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    source_thread_id: str | None = None
    statement: str | None = None
    counter_evidence: list[str] = []
    rule: RuleInput | None = None
    idempotency_key: str = Field(min_length=1)


class ThesisInput(ReviewContextInput):
    watch_item_id: str
    statement: str
    counter_evidence: list[str] = []
    source_thread_id: str | None = None
    rule: RuleInput | None = None
    idempotency_key: str = Field(min_length=1)


class VersionInput(ReviewContextInput):
    expected_version: int = Field(ge=1)
    statement: str | None = None
    counter_evidence: list[str] | None = None
    rule: RuleInput | None = None


class StatusInput(BaseModel):
    status: Literal["active", "paused", "archived"]


class ExpectedInput(BaseModel):
    expected_version: int = Field(ge=1)


class TrialInput(BaseModel):
    threshold: str | None = None


class PrefillInput(BaseModel):
    thread_id: str
    symbol: str


class ReviewInput(BaseModel):
    item_version: int = Field(ge=1)
    action: Literal["snooze", "note", "maintain", "revise", "end"]
    reason: str | None = None
    snooze_until: datetime | None = None
    new_rule: RuleInput | None = None

    def model_post_init(self, context):
        if self.action in ("maintain", "revise", "end") and not (self.reason or "").strip():
            raise ValueError("Reason is required")
        if self.action == "snooze" and (self.snooze_until is None or self.snooze_until.utcoffset() is None):
            raise ValueError("Timezone-aware snooze_until is required")


@router.post("/prefill")
def report_prefill(body: PrefillInput):
    from app.services.research.prefill import prefill

    return prefill(body.thread_id, body.symbol, now=now())


@router.get("/timeline")
def timeline(symbol: str | None = None, watch_item_id: str | None = None, cursor: str | None = None, limit: int = Query(default=20, ge=1, le=50)):
    try:
        boundary = tuple(json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())) if cursor else None
        if boundary is not None and (len(boundary) != 4 or not all(isinstance(x, str) for x in boundary)):
            raise ValueError
    except (ValueError, UnicodeDecodeError, TypeError):
        raise HTTPException(422, detail="Invalid cursor") from None
    ws = workspace()
    if not ws:
        return {"items": [], "next_cursor": None}
    with transaction() as conn:
        if watch_item_id:
            require(conn, "research_watch_items", watch_item_id, ws)
        params = (ws, symbol, symbol, watch_item_id, watch_item_id)
        items = []
        for table, kind, timestamp, summary in (
            ("research_thesis_versions", "thesis", "created_at", "statement"),
            ("research_rule_versions", "rule", "created_at", "kind"),
            ("research_check_results", "check", "checked_at", "outcome"),
        ):
            rows = conn.execute(
                f"SELECT x.id,x.{timestamp} AS at,x.{summary} AS summary,w.symbol "
                f"FROM {table} x JOIN research_watch_items w ON w.id=x.watch_item_id "
                "AND w.workspace_id=x.workspace_id WHERE x.workspace_id=? "
                "AND (? IS NULL OR w.symbol=?) AND (? IS NULL OR w.id=?)", params
            ).fetchall()
            items.extend({"id": r["id"], "kind": kind, "at": r["at"], "symbol": r["symbol"], "summary": r["summary"], "ref_id": r["id"]} for r in rows)
        rows = conn.execute(
            "SELECT r.id,r.created_at AS at,r.action AS summary,w.symbol FROM research_review_events r "
            "JOIN research_check_results c ON c.id=r.check_id AND c.workspace_id=r.workspace_id "
            "JOIN research_watch_items w ON w.id=c.watch_item_id AND w.workspace_id=c.workspace_id "
            "WHERE r.workspace_id=? AND (? IS NULL OR w.symbol=?) AND (? IS NULL OR w.id=?)", params
        ).fetchall()
        items.extend({"id": r["id"], "kind": "review", "at": r["at"], "symbol": r["symbol"], "summary": r["summary"], "ref_id": r["id"]} for r in rows)
        report_rows = conn.execute(
            "SELECT DISTINCT h.thread_id,h.created_at,w.symbol FROM research_watch_items w "
            "LEFT JOIN research_thesis_versions t ON t.watch_item_id=w.id AND t.workspace_id=w.workspace_id "
            "JOIN analysis_history h ON h.thread_id=w.source_thread_id OR h.thread_id=t.source_thread_id "
            "WHERE w.workspace_id=? AND (? IS NULL OR w.symbol=?) AND (? IS NULL OR w.id=?)", params
        ).fetchall()
        items.extend({"id": r["thread_id"], "kind": "report", "at": r["created_at"], "symbol": r["symbol"], "summary": "", "ref_id": r["thread_id"]} for r in report_rows)
        def key(x):
            return (x["at"], x["id"], x["kind"], x["symbol"])
        items.sort(key=key, reverse=True)
        if boundary:
            items = [item for item in items if key(item) < boundary]
        page = items[:limit]
        next_cursor = base64.urlsafe_b64encode(json.dumps(key(page[-1])).encode()).decode() if len(items) > limit else None
        return {"items": page, "next_cursor": next_cursor}


@router.get("/workspace")
def get_workspace():
    return workspace_context()


@router.post("/watch-items", status_code=201)
def create_watch(body: WatchInput):
    return records.create_watch(body.model_dump(mode="json"), now())


@router.get("/watch-items")
def list_watch(symbol: str | None = None, status: str | None = None):
    return {"items": records.list_items(symbol, status, now=now())}


@router.get("/watch-items/{item_id}")
def get_watch(item_id: str):
    return records.detail(item_id)


@router.post("/watch-items/{item_id}/status")
def status_watch(item_id: str, body: StatusInput):
    return records.set_status(item_id, body.status, now())


@router.post("/theses", status_code=201)
def create_thesis(body: ThesisInput):
    return records.create_thesis(body.model_dump(mode="json"), now())


@router.post("/theses/{thesis_id}/versions")
def version_thesis(thesis_id: str, body: VersionInput):
    return records.update_thesis(thesis_id, body.model_dump(mode="json", exclude_unset=True), now())


def _rule_and_item(conn, rule_id, ws):
    rule = require(conn, "research_rule_versions", rule_id, ws)
    item = require(conn, "research_watch_items", rule["watch_item_id"], ws)
    return rule, item


def _evaluate(conn, rule, item, at, *, trial=False):
    versions = all_rows(conn, "SELECT * FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version", (workspace(), item["id"]))
    return checks.evaluate_rule(rule, item, versions, now=at, trial=trial)


@router.post("/rules/{rule_id}/trial")
def trial(rule_id: str, body: TrialInput):
    ws = workspace()
    with transaction() as conn:
        rule, item = _rule_and_item(conn, rule_id, ws)
        if body.threshold is not None:
            try:
                if not Decimal(body.threshold).is_finite():
                    raise ValueError
            except (InvalidOperation, ValueError):
                raise HTTPException(422, detail="Invalid threshold") from None
            rule["threshold"] = body.threshold
        result, evidence = _evaluate(conn, rule, item, now(), trial=True)
        return {"trial": {"outcome": result["outcome"], "value": evidence.get("value") if evidence else None, "difference": result["difference"], "applies_to_period": evidence.get("target_period") if evidence else rule.get("target_period")}}


@router.post("/rules/{rule_id}/check")
def check(rule_id: str, body: ExpectedInput):
    ws = workspace(True)
    with transaction() as conn:
        rule, item = _rule_and_item(conn, rule_id, ws)
        thesis, current_rule = records._current(conn, item["id"], ws)
        if current_rule is None or body.expected_version != current_rule["version"] or rule_id != current_rule["id"]:
            raise HTTPException(409, detail={"code": "stale_version", "latest": {"thesis": thesis, "rule": current_rule}})
    return {"check": checks.run_check(rule_id, now=now())}


@router.post("/watch-items/{item_id}/recheck")
def recheck_watch(item_id: str):
    ws = workspace(True)
    with transaction() as conn:
        item = require(conn, "research_watch_items", item_id, ws)
        if item["status"] != "active":
            raise HTTPException(409, detail={"code": "rule_paused"})
        rules_to_check = all_rows(conn, "SELECT id FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? AND effective_to IS NULL AND paused=0 AND kind='metric'", (ws, item_id))
    at = now()
    return {"checks": [checks.run_check(rule["id"], now=at) for rule in rules_to_check]}


@router.post("/reviews/{check_id}/resolve")
def resolve(check_id: str, body: ReviewInput):
    ws = workspace(True)
    at = stamp(now())
    with transaction() as conn:
        check_result = require(conn, "research_check_results", check_id, ws)
        item = require(conn, "research_watch_items", check_result["watch_item_id"], ws)
        if check_result["outcome"] != "not_met" or check_result["superseded_by"] is not None:
            raise HTTPException(409, detail={"code": "review_not_open"})
        if conn.execute("SELECT 1 FROM research_review_events WHERE workspace_id=? AND check_id=? AND action IN ('maintain','revise','end')", (ws, check_id)).fetchone():
            raise HTTPException(409, detail={"code": "review_not_open"})
        thesis, rule = records._current(conn, item["id"], ws)
        if thesis is None or body.item_version != thesis["version"]:
            raise HTTPException(409, detail={"code": "stale_version", "latest": {"thesis": thesis, "rule": rule}})
        review_id = uid()
        conn.execute("INSERT INTO research_review_events VALUES (?,?,?,?,?,?,?,?,?)", (review_id, ws, check_id, body.action, body.reason, body.item_version, stamp(body.snooze_until) if body.snooze_until else at, at, stamp(body.snooze_until) if body.snooze_until else None))
        if body.action == "revise" and body.new_rule:
            rule = records._rule(conn, ws, item["id"], thesis["id"], body.new_rule.model_dump(mode="json"), at)
        if body.action == "end":
            conn.execute("UPDATE research_watch_items SET status='archived',updated_at=? WHERE id=? AND workspace_id=?", (at, item["id"], ws))
        if body.action in ("maintain", "revise", "end"):
            from app.services.research.events import record_event

            record_event(conn, ws, "review_completed", review_id, "user", datetime.fromisoformat(at), body.action)
        return {"review": require(conn, "research_review_events", review_id, ws), "thesis": thesis, "rule": rule}
