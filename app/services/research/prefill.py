"""Extract candidate text without inventing a threshold or data source."""

import json

from fastapi import HTTPException

from app.services.research.report_access import require_run
from app.storage.database import get_database


def prefill(thread_id, symbol, *, now):
    require_run(thread_id)
    record = get_database().get_record(thread_id)
    if record is None:
        raise HTTPException(404, detail="Report not found")
    try:
        result = json.loads(record.result or "{}")
    except (TypeError, ValueError):
        result = {}
    snapshot = result.get("decision_snapshot") or {}
    decision = (snapshot.get("decisions") or {}).get(symbol) or {}
    action = decision.get("action")
    sections = (result.get("report") or {}).get("sections") or {}
    report_debate = ((sections.get("research_synthesis") or {}).get("by_symbol") or {}).get(symbol) or {}
    debate = (((result.get("research_synthesis") or {}).get("per_symbol") or {}).get(symbol) or {}).get("debate") or report_debate
    thesis = debate.get("thesis")
    statement = " · ".join(str(x) for x in (action, thesis) if x) if action else None
    counters = []
    for point in debate.get("bear_points") or []:
        claim = point.get("claim") if isinstance(point, dict) else point
        if isinstance(claim, str) and claim not in counters:
            counters.append(claim)
    counter = debate.get("strongest_counter")
    if isinstance(counter, str) and counter not in counters:
        counters.append(counter)
    invalidation = debate.get("invalidation")
    conditions = []
    recommendations = sections.get("recommendations") or {}
    horizons = (recommendations.get("horizons") or {}).get(symbol) or {}
    for period, view in horizons.items():
        for line in view.get("watch") or []:
            if isinstance(line, str) and line and line not in counters:
                conditions.append({"key": f"watch:{period}:{len(conditions)}", "label": line, "kind": "manual", "metric": None, "operator": None, "threshold": None, "target_period": period, "unit": None, "basis": None, "availability": "manual_only"})
                break
        if len(conditions) == 2:
            break
    if not conditions and isinstance(invalidation, str) and invalidation and invalidation not in counters:
        conditions.append({"key": "invalidation", "label": invalidation, "kind": "manual", "metric": None, "operator": None, "threshold": None, "target_period": None, "unit": None, "basis": None, "availability": "unavailable"})
    market = (result.get("market_data") or {}).get(symbol) or {}
    baseline = market.get("current_price")
    direction = { "buy": ">", "strong_buy": ">", "sell": "<", "strong_sell": "<" }.get(str(action).lower())
    if direction and isinstance(baseline, (int, float, str)) and not isinstance(baseline, bool):
        conditions.append({"key": "price_direction", "label": "价格方向", "kind": "metric", "metric": "price", "operator": direction, "threshold": str(baseline), "target_period": next(iter(horizons), None), "unit": market.get("currency"), "basis": "current_price", "availability": "unavailable"})
    conditions = conditions[:3]
    return {"statement": statement, "counter_evidence": counters, "conditions": conditions, "source": {"thread_id": thread_id, "action": action, "observed_at": snapshot.get("observed_at"), "formula_version": snapshot.get("formula_version")}}
