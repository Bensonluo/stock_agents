"""Time-aware, per-symbol direction observations kept apart from legacy replay."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from math import isfinite
from typing import Any

from app.analysis.forecast_calibration import claim_direction
from app.analysis.ic import decision_entries, decision_formula_version
from app.storage.database import AnalysisRecord


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo is not None and result.utcoffset() is not None else None


async def evaluate_direction_v2(
    records: list[AnalysisRecord], fetch_history, *, horizon_bars: int = 20
) -> dict[str, Any]:
    """Evaluate snapshots only where dated exchange closes establish availability.

    The provider must supply an ordered, complete `sessions` calendar with
    date and timezone-aware close_at, plus closes keyed by date. Missing
    calendar or adjusted-price convention is an exclusion, never inferred.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")
    import json

    counts: Counter[str] = Counter()
    seen = set()
    items = []
    cache = {}
    for record in records:
        try:
            result = json.loads(record.result or "")
        except (ValueError, TypeError):
            counts["records_malformed"] += 1
            continue
        if not isinstance(result, dict):
            counts["records_malformed"] += 1
            continue
        snapshot = result.get("decision_snapshot")
        if not isinstance(snapshot, dict):
            counts["records_legacy_without_timestamp"] += 1
            continue
        observed = _instant(snapshot.get("observed_at"))
        if decision_formula_version(result) is None:
            counts["records_unknown_formula_version"] += 1
        entries = decision_entries(result)
        if not entries:
            counts["records_no_unconflicted_decisions"] += 1
            continue
        for symbol, entry in entries:
            action = str(entry.get("action") or "").lower()
            direction = claim_direction(action)
            if direction is None:
                counts["claims_non_directional"] += 1
                continue
            counts["claims_examined"] += 1
            if observed is None:
                counts["excluded_missing_observed_time"] += 1
                continue
            if symbol not in cache:
                try:
                    cache[symbol] = await fetch_history(symbol)
                except Exception:
                    cache[symbol] = None
            series = cache[symbol]
            if not isinstance(series, dict):
                counts["excluded_source_unavailable"] += 1
                continue
            if series.get("status") == "request_budget_exhausted":
                counts["excluded_request_budget"] += 1
                continue
            if series.get("adjustment") != "consistent":
                counts["excluded_missing_price_convention"] += 1
                continue
            sessions = series.get("sessions")
            prices = series.get("prices")
            calendar_start = _instant(series.get("calendar_start_at"))
            if (series.get("calendar_complete") is not True or calendar_start is None
                    or calendar_start > observed or not isinstance(sessions, list)
                    or not isinstance(prices, dict)):
                counts["excluded_missing_calendar"] += 1
                continue
            pairs = [
                (s.get("date"), _instant(s.get("close_at"))) if isinstance(s, dict) else (None, None)
                for s in sessions
            ]
            if not pairs or any(not isinstance(d, str) or t is None for d, t in pairs):
                counts["excluded_missing_calendar"] += 1
                continue
            try:
                session_dates = [date.fromisoformat(d) for d, _ in pairs]
            except ValueError:
                counts["excluded_invalid_calendar"] += 1
                continue
            if any(pairs[i][1] >= pairs[i + 1][1] for i in range(len(pairs) - 1)):
                counts["excluded_invalid_calendar"] += 1
                continue
            if any(session_dates[i] >= session_dates[i + 1] for i in range(len(pairs) - 1)):
                counts["excluded_invalid_calendar"] += 1
                continue
            index = next((i for i, (_, close_at) in enumerate(pairs) if close_at > observed), None)
            if index is None:
                counts["pending_entry"] += 1
                continue
            start = pairs[index][0]
            identity = json.dumps((
                snapshot.get("source"), decision_formula_version(result), symbol, start,
                action, entry.get("confidence"), entry.get("score", entry.get("composite_score")),
            ), sort_keys=True, default=str)
            if identity in seen:
                counts["duplicates"] += 1
                continue
            seen.add(identity)
            if index + horizon_bars >= len(pairs):
                counts["pending_maturity"] += 1
                continue
            end = pairs[index + horizon_bars][0]
            a, b = prices.get(start), prices.get(end)
            if any(not isinstance(v, int | float) or isinstance(v, bool)
                   or not isfinite(v) or v <= 0 for v in (a, b)):
                counts["excluded_missing_price"] += 1
                continue
            correct = b > a if direction == "buy" else b < a
            counts["evaluated"] += 1
            items.append({
                "symbol": symbol, "source": snapshot.get("source"),
                "formula_version": decision_formula_version(result), "action": action,
                "entry_date": start, "exit_date": end, "correct": correct,
                "strength": entry.get("confidence"),
            })
    return {
        "method": "direction_close_after_observation_v2",
        "horizon_bars": horizon_bars,
        "counts": dict(counts),
        "observations": items,
    }
