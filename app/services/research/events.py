"""History dependencies and research event recording."""

from fastapi import HTTPException

from app.storage.research_store import all_rows, stamp, transaction, uid, workspace


def record_event(conn, ws, kind, object_version, source, now, outcome=None):
    at = stamp(now)
    conn.execute("INSERT INTO research_events VALUES (?,?,?,?,?,?,?,?,?,?)", (uid(), ws, kind, "anonymous", object_version, source, at, at, outcome, 0))


def _dependents(conn, ws, thread_id):
    items = all_rows(conn, "SELECT DISTINCT w.id,w.market,w.symbol,w.status FROM research_watch_items w LEFT JOIN research_thesis_versions t ON t.watch_item_id=w.id AND t.workspace_id=w.workspace_id WHERE w.workspace_id=? AND (w.source_thread_id=? OR t.source_thread_id=?)", (ws, thread_id, thread_id))
    theses = conn.execute("SELECT count(*) FROM research_thesis_versions WHERE workspace_id=? AND source_thread_id=?", (ws, thread_id)).fetchone()[0]
    rules = conn.execute("SELECT count(*) FROM research_rule_versions WHERE workspace_id=? AND thesis_version_id IN (SELECT id FROM research_thesis_versions WHERE workspace_id=? AND source_thread_id=?)", (ws, ws, thread_id)).fetchone()[0]
    checks = conn.execute("SELECT count(*) FROM research_check_results WHERE workspace_id=? AND rule_version_id IN (SELECT id FROM research_rule_versions WHERE workspace_id=? AND thesis_version_id IN (SELECT id FROM research_thesis_versions WHERE workspace_id=? AND source_thread_id=?))", (ws, ws, ws, thread_id)).fetchone()[0]
    return {"watch_items": items, "theses": theses, "rules": rules, "checks": checks}


def dependents(thread_id):
    ws = workspace()
    if not ws:
        return {"watch_items": [], "theses": 0, "rules": 0, "checks": 0}
    with transaction() as conn:
        return _dependents(conn, ws, thread_id)


def delete_report(thread_id, mode):
    ws = workspace()
    with transaction() as conn:
        if not conn.execute("SELECT 1 FROM analysis_history WHERE thread_id=?", (thread_id,)).fetchone():
            raise HTTPException(404, detail="记录不存在")
        if not ws and conn.execute("SELECT 1 FROM research_watch_items WHERE source_thread_id=? UNION SELECT 1 FROM research_thesis_versions WHERE source_thread_id=? LIMIT 1", (thread_id, thread_id)).fetchone():
            raise HTTPException(403, detail={"code": "personal_writes_disabled"})
        deps = _dependents(conn, ws, thread_id) if ws else {"watch_items": [], "theses": 0, "rules": 0, "checks": 0}
        if mode is None and any(deps.values()):
            raise HTTPException(409, detail={"code": "has_dependents", **deps})
        if mode == "cancel":
            return {"deleted": False}
        removed = {"reports": 1, "watch_items": 0, "theses": 0, "rules": 0, "checks": 0, "paused_rules": []}
        if mode == "report_only":
            paused = all_rows(conn, "SELECT r.id FROM research_rule_versions r JOIN research_thesis_versions t ON t.id=r.thesis_version_id AND t.workspace_id=r.workspace_id WHERE r.workspace_id=? AND t.source_thread_id=? AND r.effective_to IS NULL", (ws, thread_id))
            removed["paused_rules"] = [r["id"] for r in paused]
            conn.execute("UPDATE research_rule_versions SET paused=1 WHERE workspace_id=? AND thesis_version_id IN (SELECT id FROM research_thesis_versions WHERE workspace_id=? AND source_thread_id=?)", (ws, ws, thread_id))
            conn.execute("UPDATE research_watch_items SET source_thread_id=NULL WHERE workspace_id=? AND source_thread_id=?", (ws, thread_id))
            conn.execute("UPDATE research_thesis_versions SET source_thread_id=NULL WHERE workspace_id=? AND source_thread_id=?", (ws, thread_id))
        elif mode == "cascade":
            for item in deps["watch_items"]:
                item_id = item["id"]
                related = all_rows(conn, "SELECT id FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? AND source_thread_id=?", (ws, item_id, thread_id))
                for thesis in related:
                    rule_ids = all_rows(conn, "SELECT id FROM research_rule_versions WHERE workspace_id=? AND thesis_version_id=?", (ws, thesis["id"]))
                    for rule in rule_ids:
                        checks = all_rows(conn, "SELECT id FROM research_check_results WHERE workspace_id=? AND rule_version_id=?", (ws, rule["id"]))
                        for check in checks:
                            conn.execute("DELETE FROM research_evidence_snapshots WHERE workspace_id=? AND check_id=?", (ws, check["id"]))
                            conn.execute("DELETE FROM research_review_events WHERE workspace_id=? AND check_id=?", (ws, check["id"]))
                            conn.execute("DELETE FROM research_events WHERE workspace_id=? AND object_version=?", (ws, check["id"]))
                        removed["checks"] += conn.execute("DELETE FROM research_check_results WHERE workspace_id=? AND rule_version_id=?", (ws, rule["id"])).rowcount
                    removed["rules"] += conn.execute("DELETE FROM research_rule_versions WHERE workspace_id=? AND thesis_version_id=?", (ws, thesis["id"])).rowcount
                    conn.execute("DELETE FROM research_events WHERE workspace_id=? AND object_version=?", (ws, thesis["id"]))
                    conn.execute("DELETE FROM research_idempotency WHERE workspace_id=? AND instr(response, ?) > 0", (ws, thesis["id"]))
                removed["theses"] += conn.execute("DELETE FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? AND source_thread_id=?", (ws, item_id, thread_id)).rowcount
                item_row = conn.execute("SELECT source_thread_id FROM research_watch_items WHERE workspace_id=? AND id=?", (ws, item_id)).fetchone()
                remaining = conn.execute("SELECT 1 FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? LIMIT 1", (ws, item_id)).fetchone()
                if item_row["source_thread_id"] == thread_id and not remaining:
                    conn.execute("DELETE FROM research_idempotency WHERE workspace_id=? AND instr(response, ?) > 0", (ws, item_id))
                    removed["watch_items"] += conn.execute("DELETE FROM research_watch_items WHERE workspace_id=? AND id=?", (ws, item_id)).rowcount
                else:
                    conn.execute("UPDATE research_watch_items SET source_thread_id=NULL WHERE workspace_id=? AND id=? AND source_thread_id=?", (ws, item_id, thread_id))
        conn.execute("DELETE FROM analysis_history WHERE thread_id=?", (thread_id,))
        return {"deleted": True, "mode": mode or "report_only", "removed": removed}
