"""Versioned research records backed by the history database."""

import json
from datetime import datetime

from fastapi import HTTPException

from app.storage.research_store import (
    all_rows,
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


def _snapshot(conn, thread_id, symbol):
    if not thread_id:
        return None
    found = conn.execute("SELECT result FROM analysis_history WHERE thread_id=?", (thread_id,)).fetchone()
    if not found:
        raise HTTPException(404, detail="Report not found")
    try:
        result = json.loads(found[0] or "{}")
    except (TypeError, ValueError):
        return None
    snap = result.get("decision_snapshot") or {}
    decision = snap.get("decisions", {}).get(symbol) or {}
    if not decision:
        return None
    return {"action": decision.get("action"), "confidence": decision.get("confidence"), "observed_at": snap.get("observed_at"), "formula_version": snap.get("formula_version")}


def _current(conn, item_id, ws):
    thesis = one(conn, "SELECT * FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? AND effective_to IS NULL ORDER BY version DESC LIMIT 1", (ws, item_id))
    rule = one(conn, "SELECT * FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? AND effective_to IS NULL ORDER BY version DESC LIMIT 1", (ws, item_id))
    return thesis, rule


def _rule(conn, ws, item_id, thesis_id, data, now):
    previous = one(conn, "SELECT * FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version DESC LIMIT 1", (ws, item_id))
    version = previous["version"] + 1 if previous else 1
    conn.execute("UPDATE research_rule_versions SET effective_to=? WHERE workspace_id=? AND watch_item_id=? AND effective_to IS NULL", (now, ws, item_id))
    rule_id = uid()
    kind = data["kind"]
    conn.execute("INSERT INTO research_rule_versions (id,workspace_id,watch_item_id,thesis_version_id,version,kind,metric,operator,threshold,unit,basis,target_period,deadline_at,note,parent_version,effective_from,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rule_id, ws, item_id, thesis_id, version, kind, data.get("metric"), data.get("operator"), data.get("threshold"), data.get("unit"), data.get("basis"), data.get("target_period"), data.get("deadline_at") or data.get("due_at"), data.get("note"), version - 1 if previous else None, now, now))
    return require(conn, "research_rule_versions", rule_id, ws)


def _thesis(conn, ws, item, data, now):
    previous, old_rule = _current(conn, item["id"], ws)
    version = previous["version"] + 1 if previous else 1
    conn.execute("UPDATE research_thesis_versions SET effective_to=? WHERE workspace_id=? AND watch_item_id=? AND effective_to IS NULL", (now, ws, item["id"]))
    thesis_id = uid()
    source = data.get("source_thread_id", previous.get("source_thread_id") if previous else item.get("source_thread_id"))
    snapshot = _snapshot(conn, source, item["symbol"]) if source else (previous.get("source_snapshot") if previous else None)
    statement = data.get("statement", previous["statement"] if previous else "") or ""
    counters = data.get("counter_evidence", previous["counter_evidence"] if previous else [])
    direction = data.get("direction", previous.get("direction") if previous else None)
    horizon = data.get("horizon_bars", previous.get("horizon_bars") if previous else None)
    if direction and horizon is None:
        horizon = 20
    context = (
        direction, horizon,
        data.get("benchmark", previous.get("benchmark") if previous else None),
        data.get("plan_id", previous.get("plan_id") if previous else None),
    )
    conn.execute(
        "INSERT INTO research_thesis_versions "
        "(id,workspace_id,watch_item_id,version,statement,counter_evidence,source_thread_id,"
        "source_snapshot,parent_version,effective_from,effective_to,created_at,"
        "direction,horizon_bars,benchmark,plan_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (thesis_id, ws, item["id"], version, statement, encode(counters), source,
         encode(snapshot) if snapshot else None, version - 1 if previous else None, now, None, now,
         *context),
    )
    rule = _rule(conn, ws, item["id"], thesis_id, data["rule"], now) if data.get("rule") else old_rule
    from app.services.research.events import record_event

    record_event(conn, ws, "thesis_saved", thesis_id, "user", datetime.fromisoformat(now))
    return require(conn, "research_thesis_versions", thesis_id, ws), rule


def create_watch(data, now):
    ws = workspace(True)
    with transaction() as conn:
        saved = replay(conn, ws, data["idempotency_key"], data)
        if saved is not None:
            return saved
        item_id = uid()
        at = stamp(now)
        if data.get("source_thread_id"):
            _snapshot(conn, data["source_thread_id"], data["symbol"])
        conn.execute("INSERT INTO research_watch_items VALUES (?,?,?,?,?,?,?,?)", (item_id, ws, data["market"], data["symbol"], "active", data.get("source_thread_id"), at, at))
        item = require(conn, "research_watch_items", item_id, ws)
        thesis, rule = _thesis(conn, ws, item, data, at) if data.get("statement") is not None or data.get("rule") or data.get("direction") else (None, None)
        result = {"watch_item": item, "thesis": thesis, "rule": rule}
        save_replay(conn, ws, data["idempotency_key"], data, result)
        return result


def create_thesis(data, now):
    ws = workspace(True)
    with transaction() as conn:
        saved = replay(conn, ws, data["idempotency_key"], data)
        if saved is not None:
            return saved
        item = require(conn, "research_watch_items", data["watch_item_id"], ws)
        if _current(conn, item["id"], ws)[0]:
            raise HTTPException(409, detail={"code": "thesis_exists"})
        thesis, rule = _thesis(conn, ws, item, data, stamp(now))
        result = {"thesis": thesis, "rule": rule}
        save_replay(conn, ws, data["idempotency_key"], data, result)
        return result


def update_thesis(thesis_id, data, now):
    ws = workspace(True)
    with transaction() as conn:
        existing = require(conn, "research_thesis_versions", thesis_id, ws)
        item = require(conn, "research_watch_items", existing["watch_item_id"], ws)
        current, rule = _current(conn, item["id"], ws)
        if data["expected_version"] != current["version"] or thesis_id != current["id"]:
            raise HTTPException(409, detail={"code": "stale_version", "latest": {"thesis": current, "rule": rule}})
        thesis, rule = _thesis(conn, ws, item, data, stamp(now))
        return {"thesis": thesis, "rule": rule}


def list_items(symbol=None, status=None, *, now):
    ws = workspace()
    if not ws:
        return []
    with transaction() as conn:
        items = all_rows(conn, "SELECT * FROM research_watch_items WHERE workspace_id=? AND (? IS NULL OR symbol=?) AND (? IS NULL OR status=?) ORDER BY created_at DESC,id DESC", (ws, symbol, symbol, status, status))
        for item in items:
            item["latest_thesis"], item["latest_rule"] = _current(conn, item["id"], ws)
            item["last_check"] = one(conn, "SELECT * FROM research_check_results WHERE workspace_id=? AND watch_item_id=? ORDER BY checked_at DESC,id DESC LIMIT 1", (ws, item["id"]))
            item["open_reviews"] = conn.execute("SELECT count(*) FROM research_check_results c WHERE c.workspace_id=? AND c.watch_item_id=? AND c.outcome='not_met' AND c.superseded_by IS NULL AND NOT EXISTS (SELECT 1 FROM research_review_events r WHERE r.workspace_id=c.workspace_id AND r.check_id=c.id AND r.action IN ('maintain','revise','end')) AND NOT EXISTS (SELECT 1 FROM research_review_events r WHERE r.workspace_id=c.workspace_id AND r.check_id=c.id AND r.action='snooze' AND r.snooze_until>? AND r.id=(SELECT id FROM research_review_events WHERE workspace_id=c.workspace_id AND check_id=c.id ORDER BY created_at DESC,rowid DESC LIMIT 1))", (ws, item["id"], stamp(now))).fetchone()[0]
        return items


def detail(item_id):
    ws = workspace()
    with transaction() as conn:
        item = require(conn, "research_watch_items", item_id, ws)
        thesis, rule = _current(conn, item_id, ws)
        theses = all_rows(conn, "SELECT * FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version", (ws, item_id))
        checks = all_rows(conn, "SELECT * FROM research_check_results WHERE workspace_id=? AND watch_item_id=? ORDER BY checked_at", (ws, item_id))
        reviews = all_rows(conn, "SELECT r.*, EXISTS(SELECT 1 FROM research_check_results n WHERE n.id=c.superseded_by AND n.workspace_id=c.workspace_id AND n.outcome<>c.outcome) AS corrected FROM research_review_events r JOIN research_check_results c ON c.id=r.check_id AND c.workspace_id=r.workspace_id WHERE r.workspace_id=? AND c.watch_item_id=? ORDER BY r.created_at", (ws, item_id))
        thread_ids = {t["source_thread_id"] for t in theses if t.get("source_thread_id")}
        if item.get("source_thread_id"):
            thread_ids.add(item["source_thread_id"])
        reports = []
        for thread_id in sorted(thread_ids):
            report = conn.execute("SELECT created_at FROM analysis_history WHERE thread_id=?", (thread_id,)).fetchone()
            if report:
                source_thesis = next((t for t in reversed(theses) if t["source_thread_id"] == thread_id), None)
                snapshot = source_thesis.get("source_snapshot") if source_thesis else None
                reports.append({"thread_id": thread_id, "created_at": report["created_at"], "action": snapshot.get("action") if snapshot else None, "source": "react" if thread_id.startswith("react-") else "pipeline"})
        return {"watch_item": item, "thesis": thesis, "rule": rule, "theses": theses, "checks": checks, "reviews": reviews, "reports": reports}


def set_status(item_id, status, now):
    ws = workspace(True)
    with transaction() as conn:
        item = require(conn, "research_watch_items", item_id, ws)
        if item["status"] == "archived":
            raise HTTPException(409, detail={"code": "archived_requires_new_confirmation"})
        conn.execute("UPDATE research_watch_items SET status=?,updated_at=? WHERE workspace_id=? AND id=?", (status, stamp(now), ws, item_id))
        return {"watch_item": require(conn, "research_watch_items", item_id, ws)}
