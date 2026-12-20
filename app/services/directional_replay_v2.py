"""Time-aware, per-symbol direction observations kept apart from legacy replay."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo

from app.analysis.forecast_calibration import claim_action_kind, claim_direction
from app.analysis.ic import decision_entries, decision_formula_version
from app.storage.database import AnalysisRecord

NYC = ZoneInfo("America/New_York")


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo is not None and result.utcoffset() is not None else None


def replay_window_start(
    records: list[AnalysisRecord], now: datetime, *, not_before: date | None = None
) -> date | None:
    """Earliest New York observation date that a directional claim can need prices for.

    Only a record with a decision snapshot carries a visible time this replay
    reads; a legacy record without one is counted by the kernel and needs no
    prices. Starting a price request on this date covers the first close that
    is strictly after the observation. A record observed before ``not_before``
    is passed over: it lies outside the calendar this replay can read, and it
    does not hold back the records inside.
    """
    observed_dates = []
    for record in records:
        try:
            payload = json.loads(record.result or "")
        except (ValueError, TypeError):
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("decision_snapshot"), dict):
            continue
        observed = _instant(payload["decision_snapshot"].get("observed_at"))
        if (
            observed is not None
            and observed <= now
            and (not_before is None or observed.astimezone(NYC).date() >= not_before)
            and any(
                claim_direction(entry.get("action")) is not None
                for _, entry in decision_entries(payload)
            )
        ):
            observed_dates.append(observed.astimezone(NYC).date())
    return min(observed_dates) if observed_dates else None


async def evaluate_direction_v2(
    records: list[AnalysisRecord],
    fetch_history,
    *,
    horizon_bars: int = 20,
    as_of: datetime | None = None,
    calendar_window: tuple[date, date] | None = None,
) -> dict[str, Any]:
    """Evaluate snapshots only where dated exchange closes establish availability.

    The provider must supply an ordered, complete `sessions` calendar with
    date and timezone-aware close_at, plus closes keyed by date. Missing
    calendar or adjusted-price convention is an exclusion, never inferred.

    ``calendar_window`` is the range of New York observation dates the exchange
    calendar serves; a record observed outside it is excluded on its own, so an
    old record does not hold back the ones inside.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")
    now = as_of or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    import json

    counts: Counter[str] = Counter()
    seen = set()
    items = []
    cache = {}
    source_rejections: list[dict[str, Any]] = []
    rejected_symbols: set[str] = set()
    rejections_omitted = 0
    # What each symbol's prices were read from: the source and its version, the
    # price basis and its check, the calendar and the snapshot's own reference.
    price_sources: list[dict[str, Any]] = []
    sources_omitted = 0

    def reject_source(symbol: str, reason: str, detail: Any = None) -> None:
        nonlocal rejections_omitted
        if symbol in rejected_symbols:
            return
        rejected_symbols.add(symbol)
        if len(source_rejections) < 20:
            rejection: dict[str, Any] = {"symbol": symbol, "reason": reason}
            if detail is not None:
                rejection["detail"] = detail
            source_rejections.append(rejection)
        else:
            rejections_omitted += 1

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
        raw_source = snapshot.get("source")
        source = raw_source if isinstance(raw_source, str) and raw_source else None
        observed = _instant(snapshot.get("observed_at"))
        if decision_formula_version(result) is None:
            counts["records_unknown_formula_version"] += 1
        entries = decision_entries(result)
        if not entries:
            counts["records_no_unconflicted_decisions"] += 1
            continue
        for symbol, entry in entries:
            action = str(entry.get("action") or "").strip().lower()
            kind = claim_action_kind(entry.get("action"))
            direction = claim_direction(entry.get("action"))
            if direction is None:
                counts[
                    "claims_non_directional" if kind == "neutral" else "claims_unknown_action"
                ] += 1
                continue
            counts["claims_examined"] += 1
            raw_strength = entry.get("confidence")
            if (
                isinstance(raw_strength, int | float)
                and not isinstance(raw_strength, bool)
                and 0 <= raw_strength <= 1
            ):
                strength = float(raw_strength)
            else:
                strength = None
                # This is an overlapping diagnostic, not an exclusion: the
                # direction can still be evaluated without a numeric strength.
                counts["claims_missing_or_invalid_strength"] += 1
            if observed is None:
                counts["excluded_missing_observed_time"] += 1
                continue
            if observed > now:
                counts["excluded_future_observed_time"] += 1
                continue
            if calendar_window is not None and not (
                calendar_window[0] <= observed.astimezone(NYC).date() <= calendar_window[1]
            ):
                counts["records_outside_calendar_window"] += 1
                continue
            if symbol not in cache:
                try:
                    cache[symbol] = await fetch_history(symbol)
                except Exception:
                    cache[symbol] = None
            series = cache[symbol]
            if not isinstance(series, dict):
                reject_source(symbol, "source_unavailable")
                counts["excluded_source_unavailable"] += 1
                continue
            if series.get("status") == "request_budget_exhausted":
                counts["excluded_request_budget"] += 1
                continue
            if series.get("status") == "source_use_not_confirmed":
                reject_source(symbol, "source_use_not_confirmed")
                counts["excluded_source_use_not_confirmed"] += 1
                continue
            if series.get("status") == "unavailable":
                counts["excluded_source_unavailable"] += 1
                reason = series.get("reason")
                reject_source(
                    symbol,
                    reason if isinstance(reason, str) else "source_unavailable",
                    series.get("detail"),
                )
                if reason in {
                    "invalid_snapshot",
                    "provider_version_missing",
                    "instrument_unverified",
                    "calendar_mismatch",
                    "split_inconsistent",
                    "invalid_values",
                    "adjustment_unverified",
                }:
                    counts[f"source_rejection_{reason}"] += 1
                continue
            if series.get("adjustment") != "consistent":
                reject_source(symbol, "price_or_calendar_unverified")
                counts["excluded_missing_price_convention"] += 1
                continue
            sessions = series.get("sessions")
            prices = series.get("prices")
            calendar_start = _instant(series.get("calendar_start_at"))
            if (
                series.get("calendar_complete") is not True
                or calendar_start is None
                or calendar_start > observed
                or not isinstance(sessions, list)
                or not isinstance(prices, dict)
            ):
                reject_source(symbol, "price_or_calendar_unverified")
                counts["excluded_missing_calendar"] += 1
                continue
            pairs = [
                (s.get("date"), _instant(s.get("close_at")))
                if isinstance(s, dict)
                else (None, None)
                for s in sessions
            ]
            if not pairs or any(not isinstance(d, str) or t is None for d, t in pairs):
                reject_source(symbol, "price_or_calendar_unverified")
                counts["excluded_missing_calendar"] += 1
                continue
            try:
                session_dates = [date.fromisoformat(d) for d, _ in pairs]
            except ValueError:
                reject_source(symbol, "calendar_mismatch")
                counts["excluded_invalid_calendar"] += 1
                continue
            if any(pairs[i][1] >= pairs[i + 1][1] for i in range(len(pairs) - 1)):
                reject_source(symbol, "calendar_mismatch")
                counts["excluded_invalid_calendar"] += 1
                continue
            if any(session_dates[i] >= session_dates[i + 1] for i in range(len(pairs) - 1)):
                reject_source(symbol, "calendar_mismatch")
                counts["excluded_invalid_calendar"] += 1
                continue
            if all(item["symbol"] != symbol for item in price_sources):
                if len(price_sources) < 20:
                    price_sources.append(
                        {
                            "symbol": symbol,
                            "source": source,
                            "provider": series.get("provider"),
                            "provider_version": series.get("provider_version"),
                            "price_basis": series.get("close_basis"),
                            "adjustment_method": series.get("adjustment_method"),
                            "adjustment_check": series.get("adjustment_check"),
                            "snapshot_sha256": series.get("snapshot_sha256"),
                            "requested_at": series.get("requested_at"),
                            "calendar_provider": series.get("calendar_provider"),
                            "calendar_version": series.get("calendar_version"),
                            "calendar_start_at": series.get("calendar_start_at"),
                            "split_count": series.get("split_count"),
                            "dividend_count": series.get("dividend_count"),
                        }
                    )
                else:
                    sources_omitted += 1
            # A provider may return the exchange's future schedule. A close
            # which has not happened cannot mature an observation even if an
            # erroneous or synthetic price is already attached to it.
            pairs = [(day, close) for day, close in pairs if close <= now]
            index = next((i for i, (_, close_at) in enumerate(pairs) if close_at > observed), None)
            if index is None:
                counts["pending_entry"] += 1
                continue
            start = pairs[index][0]
            identity = json.dumps(
                (
                    source,
                    decision_formula_version(result),
                    symbol,
                    start,
                    action,
                    strength,
                    entry.get("score", entry.get("composite_score")),
                ),
                sort_keys=True,
                default=str,
            )
            if identity in seen:
                counts["duplicates"] += 1
                continue
            seen.add(identity)
            if index + horizon_bars >= len(pairs):
                counts["pending_maturity"] += 1
                continue
            end = pairs[index + horizon_bars][0]
            # The observation is valid only when every expected session in
            # the interval has a price. Checking endpoints alone conceals
            # missing bars and suspensions inside the evaluation window.
            window_prices = [prices.get(day) for day, _ in pairs[index : index + horizon_bars + 1]]
            if any(
                not isinstance(v, int | float) or isinstance(v, bool) or not isfinite(v) or v <= 0
                for v in window_prices
            ):
                counts["excluded_missing_price"] += 1
                continue
            a, b = window_prices[0], window_prices[-1]
            correct = b > a if direction == "buy" else b < a
            counts["evaluated"] += 1
            items.append(
                {
                    "symbol": symbol,
                    "source": source,
                    "formula_version": decision_formula_version(result),
                    "action": action,
                    "entry_date": start,
                    "exit_date": end,
                    "correct": correct,
                    "strength": strength,
                    # The entry in price_sources this observation's prices came from.
                    "price_source_ref": series.get("snapshot_sha256"),
                }
            )
    cross_sections: dict[str, set[str]] = {}
    for item in items:
        cross_sections.setdefault(item["entry_date"], set()).add(item["symbol"])
    largest_section = max((len(symbols) for symbols in cross_sections.values()), default=0)
    return {
        "method": "direction_close_after_observation_v2",
        "horizon_bars": horizon_bars,
        "counts": dict(counts),
        "observations": items,
        "price_sources": price_sources,
        "price_sources_omitted": sources_omitted,
        "source_rejections": source_rejections,
        "source_rejections_omitted": rejections_omitted,
        "rank_ic": {
            "value": None,
            "reason": (
                "fewer_than_3_symbols"
                if largest_section < 3
                else "not_computed_by_directional_replay"
            ),
        },
    }
