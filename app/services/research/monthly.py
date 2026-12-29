"""Read-only projection of effective checks and user decisions. No price/model calls."""

import json
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.storage.database import get_database
from app.storage.research_store import all_rows, stamp, workspace

LOCAL = ZoneInfo("Asia/Shanghai")
RESOLVED = {"met", "not_met"}
CONFIRMED = {"maintain", "end", "revise", "confirm"}


def instant(value):
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def completion(updates, *, start, end, now):
    """Each first eligible update belongs to its trigger week, even if handled next month."""
    first = {}
    for row in sorted(updates, key=lambda r: (r["at"], r["id"])):
        if row["outcome"] not in RESOLVED or row.get("demo") or row.get("revoked"):
            continue
        local = row["at"].astimezone(LOCAL)
        week = (local - timedelta(days=local.weekday())).date()
        first.setdefault((row.get("workspace_id"), week), row)
    observations = []
    for row in first.values():
        deadline = row["at"] + timedelta(days=7)
        if deadline > now or not start <= row["at"] < end:
            continue
        handled = row.get("handled")
        elapsed = (handled - row["at"]).total_seconds() if handled else None
        timely = bool(
            handled
            and row["at"] <= handled <= deadline
            and row.get("reason", "").strip()
            and row.get("action") in CONFIRMED
        )
        observations.append(
            dict(
                id=row["id"],
                at=stamp(row["at"]),
                completed=timely,
                elapsed_seconds=elapsed,
                href="/reviews/" + row["id"],
            )
        )
    return dict(
        eligible=len(observations),
        completed=sum(o["completed"] for o in observations),
        observations=observations,
    )


def patterns(events, start, end, preferred):
    groups = defaultdict(list)
    excluded = 0
    for row in events:
        if not start <= row["at"] < end:
            continue
        if (
            row["outcome"] not in RESOLVED
            or not row["target_period"]
            or not row["metric"]
            or not row["operator"]
            or row.get("demo")
            or row.get("revoked")
        ):
            excluded += 1
            continue
        groups[(row["metric"], row["operator"], row["unit"], row["basis"])].append(row)
    result = []
    for (metric, operator, unit, basis), group in groups.items():
        periods = {r["target_period"] for r in group}
        if len(group) < 5 or len(periods) < 2:
            excluded += len(group)
            continue
        misses = [r for r in group if r["outcome"] == "not_met"]
        example = max(misses or group, key=lambda r: r["at"])
        result.append(
            dict(
                metric=metric,
                operator=operator,
                unit=unit,
                basis=basis,
                periods=len(periods),
                total=len(group),
                not_met=len(misses),
                href="/reviews/" + example["id"],
            )
        )
    result.sort(key=lambda r: (r["metric"] not in preferred, -r["total"], r["metric"]))
    return result[:3], excluded


def _checks(conn, ws, now):
    rows = all_rows(
        conn,
        """
        SELECT c.*,w.symbol,r.metric,r.operator,r.basis,r.unit,r.threshold,t.statement,t.counter_evidence
        FROM research_check_results c
        JOIN research_watch_items w ON w.id=c.watch_item_id AND w.workspace_id=c.workspace_id
        JOIN research_rule_versions r ON r.id=c.rule_version_id AND r.workspace_id=c.workspace_id
        JOIN research_thesis_versions t ON t.id=r.thesis_version_id AND t.workspace_id=c.workspace_id
        WHERE c.workspace_id=? AND r.kind='metric' AND julianday(c.checked_at)<=julianday(?)
        AND NOT EXISTS (SELECT 1 FROM research_events e WHERE e.workspace_id=c.workspace_id
                          AND e.object_version IN (t.id,c.id) AND (e.demo=1 OR e.kind='update_revoked'))
        ORDER BY julianday(c.checked_at), c.rowid
    """,
        (ws, stamp(now)),
    )
    actions = {}
    for event in all_rows(
        conn,
        """SELECT * FROM research_review_events WHERE workspace_id=?
                            AND julianday(created_at)<=julianday(?) ORDER BY julianday(created_at), rowid""",
        (ws, stamp(now)),
    ):
        if event["action"] in CONFIRMED and (event["reason"] or "").strip():
            actions.setdefault(event["check_id"], event)
        elif event["action"] in ("revoke", "undo"):
            actions.pop(event["check_id"], None)
    # Revisions with the same verdict retain their first trigger time and any earlier decision.
    incoming = {}
    effective = []
    for row in rows:
        earlier = incoming.get(row["id"])
        unchanged = earlier and earlier["outcome"] == row["outcome"]
        row["at"] = earlier["at"] if unchanged else instant(row["checked_at"])
        row["flip"] = bool(
            earlier
            and (
                earlier["flip"]
                if unchanged
                else earlier["outcome"] in RESOLVED and row["outcome"] in RESOLVED
            )
        )
        review = actions.get(row["id"])
        if review:
            row.update(
                handled=instant(review["created_at"]),
                reason=review["reason"],
                action=review["action"],
            )
        elif unchanged and earlier.get("handled"):
            row.update({k: earlier[k] for k in ("handled", "reason", "action")})
        if row["superseded_by"]:
            # A transient missing reading does not cancel a decision about the
            # same filing. Compare the restored value with the last verdict.
            inherited = (
                earlier and earlier["outcome"] in RESOLVED and row["outcome"] not in RESOLVED
                and earlier["rule_version_id"] == row["rule_version_id"]
            )
            incoming[row["superseded_by"]] = earlier if inherited else row
        elif not (row["evidence"] or {}).get("demo"):
            effective.append(row)
    return effective


def paper_changes(ledger, ws, start, end):
    """Use recorded, bound execution differences only. No backtest is rerun."""
    if not ledger:
        return None
    with ledger._connect() as book:
        tables = {r[0] for r in book.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"quant_paper_bindings", "paper_order_explanations"} <= tables:
            return None
        entries = book.execute(
            """
            SELECT e.account_id,e.cycle_date,e.symbol,e.payload_json
            FROM paper_order_explanations e JOIN quant_paper_bindings b ON e.account_id=b.account_id
            WHERE b.workspace_id=? AND e.cycle_date>=? AND e.cycle_date<? ORDER BY e.cycle_date DESC
        """,
            (ws, start.date().isoformat(), end.date().isoformat()),
        )
        total, examples = 0, []
        for account, day, symbol, payload in entries:
            info = json.loads(payload)
            if not info.get("reasons") and info.get("status") != "pending_review":
                continue
            total += 1
            if len(examples) < 3:
                examples.append(dict(symbol=symbol, day=day, href="/paper?account_id=" + account))
    return dict(count=total, examples=examples)


def monthly(month, *, now, ledger_factory=None):
    ws = workspace()
    if not ws:
        return {"month": month, "items": []}
    start = datetime.fromisoformat(month + "-01").replace(tzinfo=LOCAL)
    end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    lookback = end.replace(year=end.year - 1)
    with get_database()._get_connection() as conn:
        events = _checks(conn, ws, now)
        reasons = all_rows(
            conn,
            """
            SELECT t.*,w.symbol FROM research_thesis_versions t JOIN research_watch_items w
            ON w.id=t.watch_item_id AND w.workspace_id=t.workspace_id
            WHERE t.workspace_id=? AND julianday(t.created_at)>=julianday(?) AND julianday(t.created_at)<julianday(?)
            AND julianday(t.created_at)<=julianday(?) AND NOT EXISTS (SELECT 1 FROM research_events e
                WHERE e.workspace_id=t.workspace_id AND e.object_version=t.id AND e.demo=1)
            ORDER BY julianday(t.created_at) DESC""",
            (ws, stamp(start), stamp(end), stamp(now)),
        )
        settings = conn.execute(
            "SELECT metrics FROM research_preferences WHERE workspace_id=? AND deleted=0", (ws,)
        ).fetchone()
        preferred = set(json.loads(settings[0])) if settings else set()
        manual = conn.execute(
            """SELECT count(DISTINCT object_version) FROM research_events WHERE workspace_id=?
                AND kind='manual_completed' AND demo=0 AND julianday(event_at)>=julianday(?)
                AND julianday(event_at)<julianday(?) AND julianday(event_at)<=julianday(?)""",
            (ws, stamp(start), stamp(end), stamp(now)),
        ).fetchone()[0]
        bound = conn.execute(
            "SELECT 1 FROM research_events WHERE workspace_id=? AND kind='paper_bound' AND demo=0 LIMIT 1",
            (ws,),
        ).fetchone()
    period = [r for r in events if start <= r["at"] < end]
    decisions = [r for r in events if r.get("handled") and start <= r["handled"] < end]
    counts = dict(
        initial=sum(t["version"] == 1 for t in reasons),
        revised=sum(t["version"] > 1 for t in reasons),
        updates=sum(r["outcome"] in RESOLVED for r in period),
        met=sum(r["outcome"] == "met" for r in period),
        not_met=sum(r["outcome"] == "not_met" for r in period),
        unresolved=sum(r["outcome"] not in RESOLVED for r in period),
        handled=len(decisions),
        handled_old=sum(r["at"] < start for r in decisions),
        manual=manual,
        coverage=len({r["watch_item_id"] for r in period}),
    )
    highlights = []
    for r in period + [row for row in decisions if row["at"] < start]:
        score = 0 if r["flip"] else 1 if r.get("action") in ("revise", "end") else 2
        highlights.append(
            (
                score,
                r["metric"] not in preferred,
                r.get("handled", r["at"]),
                dict(
                    symbol=r["symbol"],
                    statement=r["statement"],
                    at=stamp(r["at"]),
                    counter_evidence=r["counter_evidence"],
                    sample_scope={"watch_items": 1},
                    href="/reviews/" + r["id"],
                    value=(r["evidence"] or {}).get("value"),
                    difference=r["difference"],
                    unit=r["unit"],
                    threshold=r["threshold"],
                    operator=r["operator"],
                    outcome=r["outcome"],
                    period=r["target_period"],
                    flip=r["flip"],
                    handled_at=stamp(r["handled"]) if r.get("handled") else None,
                    reason=r.get("reason") if r.get("handled") else None,
                ),
            )
        )
    seen = {r["watch_item_id"] for r in period}
    for t in reasons:
        if t["watch_item_id"] in seen:
            continue
        seen.add(t["watch_item_id"])
        highlights.append(
            (
                3,
                True,
                instant(t["created_at"]),
                dict(
                    symbol=t["symbol"],
                    statement=t["statement"],
                    at=t["created_at"],
                    sample_scope={"watch_items": 1},
                    counter_evidence=t["counter_evidence"],
                    href="/watchlist/" + t["watch_item_id"],
                ),
            )
        )
    highlights.sort(key=lambda h: (h[0], h[1], -h[2].timestamp()))
    groups, excluded = patterns(events, lookback, end, preferred)
    paper = None
    if ledger_factory and bound:
        try:
            paper = paper_changes(ledger_factory(), ws, start, end)
        except (sqlite3.Error, OSError, ValueError):
            paper = None
    return dict(
        month=month,
        items=[h[-1] for h in highlights[:3]],
        counts=counts,
        patterns=groups,
        excluded=excluded,
        paper=paper,
        completion=completion(events, start=start, end=end, now=now),
    )
