"""Resolve one inbox row in the transaction that saves its next rule."""

import json

from fastapi import HTTPException

from app.services.research import records
from app.services.research.events import record_event
from app.services.research.inbox import _sync_status, allowed_actions
from app.storage.research_store import (
    encode,
    one,
    replay,
    require,
    save_replay,
    stamp,
    transaction,
    uid,
    workspace,
)


def _conflict(code):
    raise HTTPException(409, detail={"code": code})


def _next_rule(conn, ws, item, task, thesis, rule, body, now, *, legacy):
    data = body.new_rule
    if not data:
        if body.action in ("next", "revise"):
            raise HTTPException(422, detail="请填写新条件")
        return rule
    if body.action not in ("confirm", "complete", "maintain", "revise", "next"):
        raise HTTPException(422, detail="当前操作不支持下一期")
    if not rule or rule["id"] != task["rule_version_id"] or rule["paused"]:
        _conflict("stale_version")
    if data.kind == "manual":
        due = data.deadline_at or data.due_at
        if not due or due <= now:
            raise HTTPException(422, detail="请设置未来的人工复查时间")
    elif not legacy and (not data.target_period or data.target_period <= task["target_period"]):
        raise HTTPException(422, detail="请设置晚于本期的目标报告期")
    return records._rule(conn, ws, item["id"], thesis["id"], data.model_dump(mode="json"), stamp(now))


def _write(conn, ws, task, body, now, *, legacy=False):
    item = require(conn, "research_watch_items", task["watch_item_id"], ws)
    thesis, rule = records._current(conn, item["id"], ws)
    if not thesis or item["status"] != "active":
        _conflict("rule_paused")
    if legacy and body.item_version != thesis["version"]:
        _conflict("stale_version")
    if not legacy and task["version"] != body.expected_version:
        _conflict("stale_version")
    payload = json.loads(task["payload"])
    manual = task["kind"] == "manual_due"
    if not manual:
        if task["kind"] != "review" or not task["check_id"]:
            _conflict("review_not_open")
        result = require(conn, "research_check_results", task["check_id"], ws)
        if result["superseded_by"] or result["rule_version_id"] != task["rule_version_id"]:
            _conflict("review_replaced")
        if result["outcome"] != payload["outcome"] or result["outcome"] not in ("met", "not_met"):
            _conflict("review_not_open")

    action = body.action
    if action == "next":
        if task["status"] != "done" or (manual and not payload.get("review")):
            _conflict("review_not_completed")
    elif action not in allowed_actions(task, payload.get("outcome")):
        _conflict("review_not_open")
    if action != "next" and action != "snooze" and not (body.reason or "").strip():
        raise HTTPException(422, detail="请填写复查理由")
    rule = _next_rule(conn, ws, item, task, thesis, rule, body, now, legacy=legacy)
    at = stamp(now)
    status, until, review = "done", None, None
    if action == "snooze":
        if not body.snooze_until or not body.snooze_until.tzinfo or body.snooze_until <= now:
            raise HTTPException(422, detail="请设置未来的暂缓时间")
        status, until = "snoozed", stamp(body.snooze_until)
    elif action == "note":
        status = "open"
    if action != "next":
        if manual and action == "complete":
            review = {"id": task["id"], "action": "complete", "actor": "user",
                      "reason": body.reason, "created_at": at}
            payload["review"] = review
            record_event(conn, ws, "manual_completed", task["id"], "user", now, "complete")
        elif not manual:
            review_id = uid()
            persisted = "maintain" if action == "confirm" else action
            conn.execute("INSERT INTO research_review_events VALUES (?,?,?,?,?,?,?,?,?)",
                         (review_id, ws, task["check_id"], persisted, body.reason,
                          thesis["version"], until or at, at, until))
            if status == "done":
                record_event(conn, ws, "review_completed", review_id, "user", now, action)
            review = require(conn, "research_review_events", review_id, ws)
        if action == "end":
            conn.execute("UPDATE research_watch_items SET status='archived',updated_at=? WHERE id=? AND workspace_id=?", (at, item["id"], ws))
    conn.execute("""UPDATE research_inbox SET status=?,snoozed_until=?,version=version+1,payload=?
                    WHERE id=? AND workspace_id=?""", (status, until, encode(payload), task["id"], ws))
    return {"review": review, "thesis": thesis, "rule": rule, "status": status, "version": task["version"] + 1}


def resolve_task(item_id, body, now):
    ws = workspace(True)
    data = {"inbox_id": item_id, **body.model_dump(mode="json")}
    with transaction() as conn:
        saved = replay(conn, ws, body.idempotency_key, data)
        if saved:
            return saved
        _sync_status(conn, ws, now)
        task = require(conn, "research_inbox", item_id, ws)
        result = _write(conn, ws, task, body, now)
        save_replay(conn, ws, body.idempotency_key, data, result)
        return result


def resolve_check(check_id, body, now):
    ws = workspace(True)
    with transaction() as conn:
        require(conn, "research_check_results", check_id, ws)
        _sync_status(conn, ws, now)
        task = one(conn, "SELECT * FROM research_inbox WHERE workspace_id=? AND check_id=? AND kind='review'", (ws, check_id))
        if not task:
            _conflict("review_not_open")
        return _write(conn, ws, task, body, now, legacy=True)
