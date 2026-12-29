"""Point-in-time personal review readings, separate from scoring and trading."""

import base64
import binascii
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from app.services.directional_replay_v2 import evaluate_direction_v2
from app.services.research import rules
from app.services.research.events import record_event
from app.services.research.inbox import _sync_status, watch_tasks
from app.storage.database import AnalysisRecord
from app.storage.research_store import all_rows, encode, one, require, stamp, transaction, workspace


def preferences(*, now):
    del now
    ws = workspace()
    if not ws:
        return {"preferences": None, "version": 0}
    with transaction() as conn:
        found = conn.execute("SELECT * FROM research_preferences WHERE workspace_id=?", (ws,)).fetchone()
        return _preference(found)


def _preference(found):
    if not found:
        return {"preferences": None, "version": 0}
    return {"preferences": None if found["deleted"] else {
        key: json.loads(found[key]) for key in ("horizons", "metrics", "topics")
    }, "version": found["version"]}


def save_preferences(data, expected_version, *, now, delete=False):
    ws = workspace(True)
    with transaction() as conn:
        found = conn.execute("SELECT * FROM research_preferences WHERE workspace_id=?", (ws,)).fetchone()
        latest = _preference(found)
        if latest["version"] != expected_version:
            raise HTTPException(409, detail={"code": "stale_version", "latest": latest})
        values = data or {"horizons": [], "metrics": [], "topics": []}
        version = expected_version + 1
        conn.execute(
            "INSERT INTO research_preferences VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(workspace_id) DO UPDATE SET version=excluded.version, "
            "horizons=excluded.horizons,metrics=excluded.metrics,topics=excluded.topics,"
            "deleted=excluded.deleted,updated_at=excluded.updated_at",
            (ws, version, *(encode(values[k]) for k in ("horizons", "metrics", "topics")),
             int(delete), stamp(now)),
        )
        return {"preferences": None if delete else values, "version": version}


def _cursor(value):
    if not value:
        return None
    try:
        decoded = json.loads(base64.urlsafe_b64decode(value.encode()).decode())
        if not isinstance(decoded, list) or len(decoded) != 3 or not all(isinstance(v, str) for v in decoded):
            raise ValueError
        return tuple(decoded)
    except (ValueError, UnicodeError, binascii.Error):
        raise HTTPException(422, detail="Invalid cursor") from None


def timeline(*, now, symbol=None, thesis_id=None, plan_id=None, kind=None,
             start=None, end=None, cursor=None, limit=20):
    boundary = _cursor(cursor)
    ws = workspace()
    if not ws:
        return {"items": [], "next_cursor": None}
    start = start or (now - timedelta(days=90)).date()
    end = end or now.astimezone(UTC).date()
    if start > end:
        raise HTTPException(422, detail="Invalid date range")
    with transaction() as conn:
        rows = all_rows(conn, "SELECT t.*,w.symbol FROM research_thesis_versions t "
                        "JOIN research_watch_items w ON w.id=t.watch_item_id AND w.workspace_id=t.workspace_id "
                        "WHERE t.workspace_id=?", (ws,))
        reviews = all_rows(conn, """
            SELECT e.id,e.created_at,e.reason,w.symbol,t.id thesis_id,t.plan_id,w.id watch_id,e.check_id
            FROM research_review_events e JOIN research_check_results c
            ON c.id=e.check_id AND c.workspace_id=e.workspace_id JOIN research_rule_versions r
            ON r.id=c.rule_version_id AND r.workspace_id=e.workspace_id JOIN research_thesis_versions t
            ON t.id=r.thesis_version_id AND t.workspace_id=e.workspace_id JOIN research_watch_items w
            ON w.id=t.watch_item_id AND w.workspace_id=e.workspace_id WHERE e.workspace_id=?
            UNION ALL
            SELECT i.id,json_extract(i.payload,'$.review.created_at'),json_extract(i.payload,'$.review.reason'),
                   w.symbol,t.id,t.plan_id,w.id,NULL
            FROM research_inbox i JOIN research_rule_versions r ON r.id=i.rule_version_id AND r.workspace_id=i.workspace_id
            JOIN research_thesis_versions t ON t.id=r.thesis_version_id AND t.workspace_id=i.workspace_id
            JOIN research_watch_items w ON w.id=t.watch_item_id AND w.workspace_id=i.workspace_id
            WHERE i.workspace_id=? AND i.kind='manual_due' AND i.status='done'""", (ws, ws))
        checks = all_rows(conn, "SELECT c.*,w.symbol,r.thesis_version_id,t.plan_id FROM research_check_results c "
                          "JOIN research_watch_items w ON w.id=c.watch_item_id AND w.workspace_id=c.workspace_id "
                          "JOIN research_rule_versions r ON r.id=c.rule_version_id AND r.workspace_id=c.workspace_id "
                          "JOIN research_thesis_versions t ON t.id=r.thesis_version_id AND t.workspace_id=r.workspace_id "
                          "WHERE c.workspace_id=?", (ws,))
    items = []
    for r in rows:
        if symbol and r["symbol"] != symbol:
            continue
        if thesis_id and r["id"] != thesis_id:
            continue
        if plan_id and r.get("plan_id") != plan_id:
            continue
        link = f"/watchlist/{r['watch_item_id']}"
        snapshot = r.get("source_snapshot") or {}
        if r["version"] == 1 and snapshot.get("action"):
            items.append({"id": r["id"], "kind": "system_judgment", "at": snapshot.get("observed_at") or r["created_at"], "symbol": r["symbol"], "summary": snapshot["action"], "href": link})
        items.append({"id": r["id"], "kind": "adopted" if r["version"] == 1 else "revision", "at": r["created_at"], "symbol": r["symbol"], "summary": r["statement"], "href": link})
        for index, counter in enumerate(r["counter_evidence"]):
            items.append({"id": f"{r['id']}:{index}", "kind": "counter_evidence", "at": r["created_at"], "symbol": r["symbol"], "summary": counter, "href": link})
    for r in reviews:
        if (not r["created_at"] or (symbol and r["symbol"] != symbol) or (thesis_id and r["thesis_id"] != thesis_id)
                or (plan_id and r.get("plan_id") != plan_id)):
            continue
        href = f"/reviews/{r['check_id']}" if r["check_id"] else f"/watchlist/{r['watch_id']}"
        items.append({"id": r["id"], "kind": "review", "at": r["created_at"], "symbol": r["symbol"], "summary": r["reason"] or "暂缓", "href": href})
    for r in checks:
        if ((symbol and r["symbol"] != symbol) or (thesis_id and r["thesis_version_id"] != thesis_id)
                or (plan_id and r.get("plan_id") != plan_id)):
            continue
        items.append({"id": r["id"], "kind": "check", "at": r["checked_at"], "symbol": r["symbol"], "summary": r["outcome"], "href": f"/reviews/{r['id']}"})
    def key(item):
        return item["at"], item["id"], item["kind"]
    items = [x for x in items if start.isoformat() <= x["at"][:10] <= end.isoformat()
             and (not kind or x["kind"] == kind) and (not boundary or key(x) < boundary)]
    items.sort(key=key, reverse=True)
    page = items[:limit]
    next_cursor = base64.urlsafe_b64encode(json.dumps(key(page[-1])).encode()).decode() if len(items) > limit else None
    return {"items": page, "next_cursor": next_cursor}


def monthly(month, *, now, ledger_factory=None):
    from app.services.research.monthly import monthly as summarize
    return summarize(month, now=now, ledger_factory=ledger_factory)


def _dimension(status, reason, **fields):
    return {"status": status, "reason": reason, "benchmark": None, "window": None,
            "data_quality": "unavailable", "sample_count": 0, **fields}


def _price_window(series, observed_at, horizon, now):
    """Read an interval only from a complete, consistent dated price contract."""
    try:
        def parse(text):
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        observed = parse(observed_at)
        start = parse(series["calendar_start_at"])
        if (observed.utcoffset() is None or start.utcoffset() is None or start > observed
                or series.get("calendar_complete") is not True
                or series.get("adjustment") != "consistent" or not series.get("currency")):
            return None
        sessions = [(s["date"], parse(s["close_at"])) for s in series["sessions"]]
        dates = [date.fromisoformat(day) for day, _ in sessions]
        if (any(close.utcoffset() is None for _, close in sessions)
                or any(dates[i] >= dates[i + 1] or sessions[i][1] >= sessions[i + 1][1]
                       for i in range(len(sessions) - 1))):
            return None
        sessions = [(day, close) for day, close in sessions if close <= now]
        index = next(i for i, (_, close) in enumerate(sessions) if close > observed)
        window = sessions[index:index + horizon + 1]
        if len(window) != horizon + 1:
            return None
        prices = [Decimal(str(series["prices"][day])) for day, _ in window]
        if any(not p.is_finite() or p <= 0 for p in prices):
            return None
        return window, prices[-1] / prices[0] - 1
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation, StopIteration):
        return None


async def detail(check_id, *, now, fetch_history=None, action=None, observed_at=None,
                 horizon_bars=20, benchmark_symbol=None):
    ws = workspace()
    if not ws:
        raise HTTPException(404, detail="Not found")
    with transaction() as conn:
        check = require(conn, "research_check_results", check_id, ws)
        item = require(conn, "research_watch_items", check["watch_item_id"], ws)
        old_rule = require(conn, "research_rule_versions", check["rule_version_id"], ws)
        old_thesis = require(conn, "research_thesis_versions", old_rule["thesis_version_id"], ws)
        latest_rule = one(conn, "SELECT * FROM research_rule_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version DESC LIMIT 1", (ws, item["id"]))
        latest_thesis = one(conn, "SELECT * FROM research_thesis_versions WHERE workspace_id=? AND watch_item_id=? ORDER BY version DESC LIMIT 1", (ws, item["id"]))
        corrected = check
        seen = {check["id"]}
        while corrected.get("superseded_by") and corrected["superseded_by"] not in seen:
            seen.add(corrected["superseded_by"])
            corrected = require(conn, "research_check_results", corrected["superseded_by"], ws)
        _sync_status(conn, ws, now)
        task = next((x for x in watch_tasks(conn, ws, item["id"]) if x["check_id"] == check_id), None)
        actions = all_rows(conn, "SELECT action,reason,created_at FROM research_review_events WHERE workspace_id=? AND check_id=? ORDER BY created_at DESC LIMIT 20", (ws, check_id))
        if not actions and task and task.get("review"):
            actions.append(task["review"])
        plan = None
        if old_thesis.get("plan_id"):
            plan = one(conn, "SELECT v.version,v.experiment_id,e.kind,e.payload FROM quant_plan_versions v "
                       "LEFT JOIN quant_experiments e ON e.id=v.experiment_id AND e.workspace_id=v.workspace_id "
                       "WHERE v.workspace_id=? AND v.plan_id=? AND v.created_at<=? "
                       "ORDER BY v.version DESC LIMIT 1", (ws, old_thesis["plan_id"], check["checked_at"]))
        record_event(conn, ws, "report_viewed", check_id, "review", now)
    def business(current, rule, thesis):
        evidence = current.get("evidence") or {}
        return _dimension("available" if current["outcome"] in ("met", "not_met") else "unavailable", current.get("reason"),
                          benchmark={"operator": rule["operator"], "threshold": rule["threshold"], "unit": rule["unit"]},
                          window=current["target_period"], data_quality=evidence.get("quality_status", "ok") if evidence else "unavailable",
                          sample_count=1 if evidence else 0, outcome=current["outcome"],
                          value=evidence.get("value"), difference=current.get("difference"),
                          evidence=evidence or None, rule_version=rule["version"], thesis_version=thesis["version"],
                          statement=thesis["statement"], counter_evidence=thesis["counter_evidence"])
    async def unavailable(_symbol):
        return {"status": "unavailable", "reason": "quotes_not_connected"}
    fetch_history = fetch_history or unavailable
    cache = {}
    async def cached_fetch(symbol):
        if symbol not in cache:
            try:
                cache[symbol] = await fetch_history(symbol)
            except Exception:
                cache[symbol] = None
        return cache[symbol]

    async def market_readings(thesis):
        direction = _dimension("unavailable", "direction_not_confirmed")
        relative = _dimension("unavailable", "benchmark_not_connected")
        confirmed = thesis.get("direction")
        selected_action = action or {"up": "buy", "down": "sell", "neutral": "hold"}.get(confirmed)
        observed = observed_at or thesis["effective_from"]
        horizon = thesis.get("horizon_bars") or horizon_bars
        benchmark_name = benchmark_symbol or thesis.get("benchmark")
        if selected_action:
            payload = {"decision_snapshot": {"source": "user_confirmed", "observed_at": observed,
                       "formula_version": "user_confirmed", "decisions": {item["symbol"]: {"action": selected_action}}}}
            replay = await evaluate_direction_v2([AnalysisRecord(result=json.dumps(payload))],
                                                 cached_fetch, horizon_bars=horizon, as_of=now)
            if replay["observations"]:
                obs = replay["observations"][0]
                direction = _dimension("available", None, benchmark="zero", window={"start": obs["entry_date"], "end": obs["exit_date"]}, data_quality="verified_contract", sample_count=1, correct=obs["correct"])
            else:
                reason = next((key for key, value in replay["counts"].items() if value and (key.startswith("pending_") or key.startswith("excluded_") or key == "claims_non_directional")), "direction_unavailable")
                direction = _dimension("unavailable", reason, window={"horizon_bars": horizon})
        if confirmed and benchmark_name:
            stock = await cached_fetch(item["symbol"])
            benchmark = await cached_fetch(benchmark_name)
            stock_window = _price_window(stock, observed, horizon, now)
            benchmark_window = _price_window(benchmark, observed, horizon, now)
            if (stock_window and benchmark_window and stock.get("currency") == benchmark.get("currency")
                    and stock.get("return_basis") and stock["return_basis"] == benchmark.get("return_basis")
                    and stock_window[0] == benchmark_window[0]):
                window = {"start": stock_window[0][0][0], "end": stock_window[0][-1][0]}
                relative = _dimension("available", None, benchmark=benchmark_name, window=window,
                                      data_quality="matched_currency_and_dates", sample_count=1,
                                      stock_return=str(stock_window[1]),
                                      benchmark_return=str(benchmark_window[1]),
                                      excess_return=str(stock_window[1] - benchmark_window[1]),
                                      currency=stock["currency"], return_basis=stock["return_basis"])
            elif isinstance(benchmark, dict) and benchmark.get("status") != "unavailable":
                relative = _dimension("unavailable", "benchmark_incomparable", benchmark=benchmark_name)
        return {"direction": direction, "relative": relative}

    visible_market = await market_readings(old_thesis)
    corrected_market = visible_market if latest_thesis["id"] == old_thesis["id"] else await market_readings(latest_thesis)
    corrected_business = business(corrected, latest_rule, latest_thesis)
    if latest_rule["id"] != old_rule["id"]:
        hypothetical = {**latest_rule, "effective_from": item["created_at"]}
        evaluation = rules.evaluate(hypothetical, corrected.get("evidence"), now=now,
                                    lineage_versions=[hypothetical], watch_created_at=item["created_at"])
        corrected_business.update(evaluation, retrospective=True,
                                  status="available" if evaluation["outcome"] in ("met", "not_met") else "unavailable")
    strategy = _dimension("not_applicable", "plan_not_linked")
    if old_thesis.get("plan_id"):
        strategy = _dimension("unavailable", "plan_experiment_not_available", benchmark=old_thesis["plan_id"])
        if plan and plan.get("payload"):
            experiment = json.loads(plan["payload"])
            scope = {"backtest": "in_sample", "fixed_combination": "in_sample",
                     "walkforward": "out_of_sample", "forward": "forward"}.get(plan["kind"], "unknown")
            strategy = _dimension("available", None, benchmark=old_thesis["plan_id"],
                                  window=experiment.get("request"), data_quality="experiment_record",
                                  sample_count=1, scope=scope, plan_version=plan["version"],
                                  metrics=experiment.get("results_summary"))
    execution = _dimension("not_applicable", "account_not_linked")
    if old_thesis.get("plan_id"):
        from app.api.routes.quant import get_quant_ledger
        from app.quant.binding.binding import list_bindings
        from app.services.research.exec_reconciliation import reconcile

        ledger = get_quant_ledger()
        matches = [entry["binding"] for entry in list_bindings(ledger, ws)
                   if entry["binding"]["plan_id"] == old_thesis["plan_id"]
                   and entry["binding"]["status"] == "active"]
        if len(matches) == 1:
            account_id = matches[0]["account_id"]
            comparison = reconcile(account_id, ledger=ledger, now=now)
            execution = _dimension(
                "available" if comparison["reference"]["status"] == "available" else "unavailable",
                comparison["reference"]["reason"], account_id=account_id,
                window=comparison["window"], sample_count=comparison["alignment_days"],
                reconciliation=comparison,
            )
        elif len(matches) > 1:
            execution = _dimension("unavailable", "multiple_active_bindings")
    readings = {"visible_then": business(check, old_rule, old_thesis),
                "corrected_original": business(corrected, old_rule, old_thesis),
                "as_corrected": corrected_business}
    return {"check_id": check_id, "symbol": item["symbol"], "readings": readings,
            "task": task if item["status"] == "active" else None,
            "can_continue": latest_rule["id"] == old_rule["id"] and not latest_rule["paused"],
            "thesis_id": old_thesis["id"], "actions": actions,
            "superseded_by": corrected["id"] if corrected["id"] != check_id else None,
            "version_dimensions": {"visible_then": visible_market, "corrected_original": visible_market, "as_corrected": corrected_market},
            "dimensions": {**visible_market, "strategy": strategy,
                           "execution": execution}}
