"""Read-only weekly projection of existing research events, in local calendar time."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

from app.config import settings
from app.services.research.inbox import _shape_rows
from app.storage.database import get_database
from app.storage.research_store import stamp, workspace

router = APIRouter()
LOCAL = ZoneInfo("Asia/Shanghai")


def weekly_digest(conn, ws, at, *, preview=None):
    local = at.astimezone(LOCAL)
    start = (local - timedelta(days=local.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    params = {"ws": ws, "start": stamp(start), "at": stamp(at)}
    rows = conn.execute(
        """
        WITH current_items AS (
            SELECT i.*,w.market,w.symbol,t.statement,
                coalesce(json_extract(i.payload,'$.review.created_at'), (SELECT max(e.created_at) FROM research_review_events e
                 WHERE e.workspace_id=i.workspace_id AND e.check_id=i.check_id
                   AND e.action IN ('maintain','revise','end','confirm')
                   AND julianday(e.created_at)<=julianday(:at))) handled_at
            FROM research_inbox i
            LEFT JOIN research_watch_items w ON w.workspace_id=i.workspace_id AND w.id=i.watch_item_id
            LEFT JOIN research_rule_versions r ON r.workspace_id=i.workspace_id AND r.id=i.rule_version_id
            LEFT JOIN research_thesis_versions t ON t.workspace_id=i.workspace_id AND t.id=r.thesis_version_id
            LEFT JOIN research_check_results c ON c.workspace_id=i.workspace_id AND c.id=i.check_id
            WHERE i.workspace_id=:ws AND julianday(i.visible_at)<=julianday(:at)
              AND ((w.status='active' AND coalesce(r.paused,0)=0)
                   OR (i.watch_item_id IS NULL AND i.kind='risk_limit'))
              AND c.superseded_by IS NULL
              AND NOT EXISTS (SELECT 1 FROM research_events e WHERE e.workspace_id=i.workspace_id
                AND e.object_version IN (t.id,c.id,i.id) AND (e.demo=1 OR e.kind='update_revoked'))
              AND coalesce(json_extract(i.payload,'$.demo'),0)=0
              AND coalesce(json_extract(i.payload,'$.test'),0)=0
              AND NOT EXISTS (SELECT 1 FROM research_inbox newer WHERE newer.workspace_id=i.workspace_id
                  AND newer.previous_id=i.id AND julianday(newer.visible_at)<=julianday(:at))
        )
        SELECT * FROM current_items WHERE status!='done' OR julianday(visible_at)>=julianday(:start)
            OR julianday(handled_at)>=julianday(:start)
        ORDER BY julianday(occurred_at) DESC, id
    """,
        params,
    ).fetchall()
    open_rows, updates, handled = [], set(), set()
    for record in rows:
        row = dict(record)
        key = (
            row["kind"],
            row["watch_item_id"] or row["id"],
            row["target_period"],
            row["revision"],
        )
        if row["kind"] != "data_problem" and datetime.fromisoformat(row["visible_at"]) >= start:
            updates.add(key)
        if row["handled_at"]:
            if datetime.fromisoformat(row["handled_at"]) >= start:
                handled.add(key)
            continue
        if (
            row["status"] == "snoozed"
            and row["snoozed_until"]
            and datetime.fromisoformat(row["snoozed_until"]) <= at
        ):
            row["status"] = "open"
        if row["status"] == "open":
            open_rows.append(row)
    statements = {row["id"]: row["statement"] for row in open_rows}
    items = _shape_rows(open_rows)
    problems = [item for item in items if item["kind"] == "data_problem"]
    changes = [item for item in items if item["kind"] != "data_problem"]
    changes.sort(key=lambda item: (item["rank"], -item["affected_count"]))
    for item in changes[:3]:
        item["reason"] = statements.get(item["id"])
    if preview is not None:
        preview.extend(changes[:5])
    queue = conn.execute(
        """
        SELECT MAX(last_success_at), MIN(CASE WHEN state!='manual' THEN next_due_at END), COUNT(last_error)
        FROM research_check_queue q JOIN research_watch_items w
          ON w.id=q.watch_item_id AND w.workspace_id=q.workspace_id
        LEFT JOIN research_rule_versions r ON r.id=q.rule_version_id AND r.workspace_id=q.workspace_id
        WHERE w.status='active' AND q.workspace_id=? AND coalesce(r.paused,0)=0
    """,
        (ws,),
    ).fetchone()
    return dict(
        start=start.isoformat(),
        as_of=local.isoformat(),
        timezone=LOCAL.key,
        updates=len(updates),
        handled=len(handled),
        items=changes[:3],
        pending=len(changes),
        problems=len(problems),
        earliest=problems[-1] if problems else None,
        last_success=queue[0],
        next_check=queue[1] if settings.research_check_enabled else None,
        failed=queue[2],
        schedule_enabled=settings.research_check_enabled,
    )


@router.get("/digest")
def digest(as_of: datetime | None = None):
    ws = workspace()
    if not ws:
        raise HTTPException(403, detail={"code": "personal_workspace_required"})
    if as_of is not None and as_of.tzinfo is None:
        raise HTTPException(422, detail={"code": "timezone_required"})
    with get_database()._get_connection() as conn:
        return weekly_digest(conn, ws, min(as_of or datetime.now(UTC), datetime.now(UTC)))
