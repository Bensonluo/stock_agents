"""Evaluate and persist point-in-time research checks."""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import HTTPException

from app.services.research import providers, rules
from app.services.research.events import record_event
from app.services.research.inbox import sync_inbox
from app.storage.research_store import (
    all_rows,
    encode,
    one,
    require,
    stamp,
    transaction,
    uid,
    workspace,
)

AFTER_CHECK: list[Callable] = [sync_inbox]
PRICE_PERFORMANCE = {"status": "unavailable", "reason": "quotes_not_connected"}


def _time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def evaluate_rule(rule, item, versions, *, now, registry=None, trial=False):
    registry = providers.REGISTRY if registry is None else registry
    provider = registry.get(rule.get("metric"))
    waiting: list[dict] = []
    if provider is None and rules.provider is not None:
        try:
            evidence = rules.provider.get_evidence(item["market"], item["symbol"], rule)
        except Exception:
            return {"outcome": "insufficient_data", "reason": "provider_error", "difference": None}, None
    elif provider is None:
        return {"outcome": "insufficient_data", "reason": "provider_not_registered", "difference": None}, None
    else:
        try:
            result = provider.latest(item["symbol"], at=now)
        except Exception:
            return {"outcome": "insufficient_data", "reason": "provider_error", "difference": None}, None
        if result.status != "ok":
            return {"outcome": "insufficient_data", "reason": result.reason or "provider_unavailable", "difference": None}, None
        entries = result.evidence
        if isinstance(entries, dict):
            entries = [entries]
        target = rule.get("target_period")
        if target:
            candidates = [e for e in entries if e.get("target_period", e.get("period")) == target]
        else:
            candidates = [e for e in entries if e.get("first_disclosed_at") and _time(e["first_disclosed_at"]) >= _time(rule["effective_from"])]
            if candidates:
                period = min(e.get("target_period", e.get("period")) for e in candidates)
                candidates = [e for e in candidates if e.get("target_period", e.get("period")) == period]
        # A reading the source dates after now is not evidence yet, whichever
        # revision it is: the check waits rather than judge by a value nobody
        # can have seen.
        visible = [e for e in candidates if e.get("disclosed_at") and _time(e["disclosed_at"]) <= now]
        available = [
            e for e in visible if not e.get("obtained_at")
            or _time(e["disclosed_at"]) <= _time(e["obtained_at"]) <= now
        ]
        if not available and (visible or target in getattr(result, "unobtained_periods", ())):
            return {"outcome": "insufficient_data", "reason": "not_obtained", "difference": None}, None
        evidence = max(available, key=lambda e: _time(e["disclosed_at"]), default=None)
        if evidence:
            # At the same instant prefer the final linked revision or conflict.
            evidence = next(e for e in reversed(available) if e["disclosed_at"] == evidence["disclosed_at"])
        waiting = [e for e in candidates if e not in visible]
    lineage = [{**rule, "effective_from": item["created_at"]}] if trial else versions
    result = rules.evaluate(rule, evidence, now=now, lineage_versions=lineage, watch_created_at=item["created_at"])
    if (evidence is None and result["outcome"] == "waiting_disclosure"
            and any(e.get("first_disclosed_at") and _time(e["first_disclosed_at"]) <= now for e in waiting)):
        # The period itself was disclosed; the reading in hand is a later version.
        result["reason"] = "revision_not_yet_visible"
    if evidence and result["outcome"] == "insufficient_data" and evidence.get("quality_status") not in (None, "ok"):
        result["reason"] = evidence["quality_status"]
    return result, evidence


def run_check(rule_version_id, *, now, registry=None, guard=None):
    ws = workspace(True)
    with transaction() as conn:
        rule = require(conn, "research_rule_versions", rule_version_id, ws)
        item = require(conn, "research_watch_items", rule["watch_item_id"], ws)
        if item["status"] != "active" or rule["paused"]:
            raise HTTPException(409, detail={"code": "rule_paused"})
        versions = all_rows(conn, "SELECT * FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version", (ws, item["id"]))
        prior_checks = all_rows(conn, "SELECT * FROM research_check_results WHERE workspace_id=? AND watch_item_id=? AND superseded_by IS NULL", (ws, item["id"]))
    result, evidence = evaluate_rule(rule, item, versions, now=now, registry=registry)
    # Revisit an already observed period when its source publishes a correction.
    for prior in prior_checks:
        old_rule = next((v for v in versions if v["id"] == prior["rule_version_id"]), None)
        if not old_rule or old_rule["id"] == rule["id"] or not prior.get("revision"):
            continue
        old_result, old_evidence = evaluate_rule(old_rule, item, versions, now=now, registry=registry)
        if (old_evidence and old_evidence.get("revision") != prior["revision"]
                and old_evidence.get("target_period") == prior["target_period"]
                and old_result["outcome"] not in ("waiting_disclosure", "expired_unverifiable")):
            result, evidence = old_result, old_evidence
            break
    with transaction() as conn:
        current_rule = require(conn, "research_rule_versions", rule_version_id, ws)
        current_item = require(conn, "research_watch_items", item["id"], ws)
        if current_item["status"] != "active" or current_rule["paused"]:
            raise HTTPException(409, detail={"code": "rule_paused"})
        if current_rule["effective_to"] is not None:
            raise HTTPException(409, detail={"code": "stale_version"})
        if guard is not None:
            guard(conn)
        period = (evidence or {}).get("target_period") or rule.get("target_period")
        revision = (evidence or {}).get("revision")
        applied = rule
        if evidence and evidence.get("first_disclosed_at"):
            disclosed = _time(evidence["first_disclosed_at"])
            eligible = [v for v in versions if _time(v["effective_from"]) <= disclosed]
            if eligible:
                applied = max(eligible, key=lambda v: (v["effective_from"], v["version"]))
        existing = one(conn, "SELECT * FROM research_check_results WHERE workspace_id=? AND watch_item_id=? AND rule_version_id=? AND target_period IS ? AND revision IS ? AND outcome=? AND reason IS ? AND superseded_by IS NULL ORDER BY checked_at DESC LIMIT 1", (ws, item["id"], applied["id"], period, revision, result["outcome"], result["reason"]))
        if existing:
            check = existing
        else:
            check_id = uid()
            timestamp = stamp(now)
            conn.execute("INSERT INTO research_check_results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (check_id, ws, item["id"], applied["id"], period, revision, result["outcome"], encode(evidence) if evidence else None, result["difference"], result["reason"], timestamp, timestamp if result["outcome"] == "not_met" else None, None))
            if evidence:
                conn.execute("INSERT INTO research_evidence_snapshots VALUES (?,?,?,?,?)", (uid(), ws, check_id, encode(evidence), timestamp))
            previous = one(conn, "SELECT * FROM research_check_results WHERE workspace_id=? AND watch_item_id=? AND target_period IS ? AND id<>? AND superseded_by IS NULL ORDER BY checked_at DESC,rowid DESC LIMIT 1", (ws, item["id"], period, check_id))
            if previous:
                conn.execute("UPDATE research_check_results SET superseded_by=? WHERE id=? AND workspace_id=?", (check_id, previous["id"], ws))
            record_event(conn, ws, "check_completed", check_id, "provider", now, result["outcome"])
            if evidence and result["outcome"] in ("met", "not_met"):
                # Restoring a previously visible verdict after a provider gap
                # must not trigger a second notification or restart its timer.
                prior = conn.execute(
                    """SELECT outcome FROM research_check_results
                       WHERE workspace_id=? AND watch_item_id=? AND rule_version_id=?
                         AND target_period IS ? AND id<>? AND outcome IN ('met','not_met')
                       ORDER BY checked_at DESC,rowid DESC LIMIT 1""",
                    (ws, item["id"], applied["id"], period, check_id),
                ).fetchone()
                if not prior or prior["outcome"] != result["outcome"]:
                    record_event(conn, ws, "update_visible", check_id, "provider", now, result["outcome"])
            check = require(conn, "research_check_results", check_id, ws)
        check["price_performance"] = dict(PRICE_PERFORMANCE)
        check["deduplicated"] = existing is not None
        for listener in AFTER_CHECK:
            listener(check, conn=conn, now=now)
        return check
