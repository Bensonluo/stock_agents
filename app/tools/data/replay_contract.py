"""Offline contract for XNYS split-adjusted price-return replay.

Closes are divided by subsequent split factors; dividends are recorded, not
reinvested. The snapshot states that its closes are as traded, and the
provider's own adjusted series is held to that statement: across a reported
split the ratio of adjusted to raw close moves by the split factor whatever the
market did that day, so a series already adjusted for a split the snapshot
reports again does not move, and a move without a reported split is one the
snapshot lacks. Either is a price basis this replay cannot read, and both are
refused rather than judged by a size-of-move threshold. A 35 % move between
adjacent split-adjusted closes is still refused on its own. Permission and
these checks are both required for consistency. Permission is not verification:
the checks establish internal consistency only, not corporate-action
completeness, provider independence or source accuracy.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict
from zoneinfo import ZoneInfo

REPLAY_CONTRACT_VERSION = "close_split_adjusted_price_return_v2"
ADJUSTMENT_CHECK = "adj_close_split_relation_v1"
DISCONTINUITY_TOLERANCE = 0.35
# How far the adjusted-to-raw ratio may sit from the split factor a snapshot
# reports: adjusted closes are rounded, so a little slack is theirs; a wrong
# price basis sits a whole split ratio away.
RELATION_TOLERANCE = 0.002
Rejection = Literal["source_use_not_confirmed", "invalid_snapshot", "provider_version_missing",
                    "instrument_unverified", "calendar_mismatch", "split_inconsistent", "invalid_values",
                    "adjustment_unverified"]


class VerifiedReplaySeries(TypedDict):
    """Verified series: source/version, instrument, market, currency, actions and calendar.

    snapshot_sha256 and requested_at identify the audit snapshot; permitted_use
    records the owner's authorization. Prices use adjustment_method, not adj_close.
    """

    provider: str
    provider_version: str
    instrument: str
    exchange: str
    timezone: str
    currency: str
    contract_version: str
    adjustment_method: str
    adjustment: str
    adjustment_check: str
    close_basis: str
    corporate_actions: list[dict[str, Any]]
    calendar_provider: str
    calendar_version: str
    calendar_complete: bool
    calendar_start_at: str
    sessions: list[dict[str, str]]
    prices: dict[str, float]
    audit_adj_closes: dict[str, float]
    snapshot_sha256: str
    requested_at: str
    permitted_use: bool
    split_count: int
    dividend_count: int


@dataclass(frozen=True)
class ReplaySeriesResult:
    series: VerifiedReplaySeries | None = None
    rejection: Rejection | None = None
    # The day a refusal of the price basis was read on, and the two readings
    # that disagreed, so a later check can return to the same rows.
    detail: dict[str, Any] | None = None


def build_replay_series(snapshot: dict, schedule: dict, *, permitted_use: bool) -> ReplaySeriesResult:
    """Validate one frozen snapshot against its independently supplied schedule."""
    def reject(reason: Rejection, **readings: Any) -> ReplaySeriesResult:
        return ReplaySeriesResult(rejection=reason, detail=readings or None)

    if permitted_use is not True:
        return reject("source_use_not_confirmed")
    if not isinstance(snapshot, dict):
        return reject("invalid_snapshot")
    if snapshot.get("status") != "observed":
        reason = snapshot.get("reason")
        if reason == "missing_provider_version":
            return reject("provider_version_missing")
        if reason == "unverified_instrument":
            return reject("instrument_unverified")
        if reason in {"unverified_calendar", "incomplete_or_unexpected_sessions"}:
            return reject("calendar_mismatch")
        if reason == "invalid_values":
            return reject("invalid_values")
        return reject("invalid_snapshot")
    if not isinstance(snapshot.get("provider_version"), str) or not snapshot["provider_version"]:
        return reject("provider_version_missing")
    meta, request = snapshot.get("source_metadata"), snapshot.get("request")
    if not isinstance(meta, dict) or not isinstance(request, dict):
        return reject("instrument_unverified")
    symbol = request.get("symbol")
    if (not symbol or meta.get("symbol") != symbol or meta.get("exchangeName") != "NYQ"
            or meta.get("fullExchangeName") != "NYSE" or meta.get("currency") != "USD"
            or meta.get("instrumentType") != "EQUITY"
            or meta.get("exchangeTimezoneName") != "America/New_York"
            or snapshot.get("exchange") != "XNYS" or snapshot.get("timezone") != "America/New_York"):
        return reject("instrument_unverified")
    if (not isinstance(schedule, dict) or schedule.get("exchange") != "XNYS"
            or schedule.get("timezone") != "America/New_York"
            or schedule.get("calendar_complete") is not True
            or not schedule.get("calendar_provider") or not schedule.get("calendar_version")
            or schedule.get("calendar_end_date") != request.get("end_inclusive")):
        return reject("calendar_mismatch")
    try:
        start = datetime.fromisoformat(schedule["calendar_start_at"])
        requested = datetime.fromisoformat(snapshot["requested_at"])
        sessions, rows = schedule["sessions"], snapshot["rows"]
        if (start.utcoffset() is None or requested.utcoffset() is None
                or start.astimezone(ZoneInfo("America/New_York")).date().isoformat() != request["start"]
                or not isinstance(sessions, list) or not sessions or not isinstance(rows, list)):
            raise ValueError
        dates = [s["date"] for s in sessions]
        closes = [datetime.fromisoformat(s["close_at"]) for s in sessions]
        if (dates != sorted(set(dates)) or any(c.utcoffset() is None for c in closes)
                or any(a >= b for a, b in zip(closes, closes[1:]))
                or any(not request["start"] <= d <= request["end_inclusive"] for d in dates)
                or [r["date"] for r in rows] != dates):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return reject("calendar_mismatch")
    for row in rows:
        for key in ("close", "adj_close", "dividend", "split"):
            value = row.get(key)
            if (isinstance(value, bool) or not isinstance(value, int | float)
                    or not math.isfinite(value) or value < 0
                    or (key in ("close", "adj_close") and value == 0)):
                return reject("invalid_values")
    fingerprint = {"symbol": symbol, "start": request["start"], "end": request["end_inclusive"],
                   "metadata": meta, "provider_version": snapshot["provider_version"], "rows": rows}
    digest = hashlib.sha256(json.dumps(fingerprint, sort_keys=True, separators=(",", ":"),
                                       allow_nan=False).encode()).hexdigest()
    if (snapshot.get("snapshot_sha256") != digest or not snapshot.get("provider")
            or request.get("auto_adjust") is not False or request.get("actions") is not True
            or request.get("keepna") is not True):
        return reject("invalid_snapshot")
    # The snapshot says what its closes are; one that does not say they were
    # traded is a basis nobody has stated, and is refused as unverified.
    if snapshot.get("close_basis") != "as_traded":
        return reject("adjustment_unverified", close_basis=snapshot.get("close_basis"))
    for previous, current in zip(rows, rows[1:]):
        # Across a session, adjusted-over-raw moves by the split reported on it
        # (the raw close drops, the adjusted one does not). A dividend reported
        # on the session may lower it further by the dividend's factor; that
        # factor is allowed for rather than required, since this replay
        # reinvests nothing and a source need not adjust for dividends.
        upper = 1.0 / current["split"] if current["split"] else 1.0
        lower = upper * (1 - current["dividend"] / previous["close"])
        observed = (previous["adj_close"] / previous["close"]) / (current["adj_close"] / current["close"])
        if not lower * (1 - RELATION_TOLERANCE) <= observed <= upper * (1 + RELATION_TOLERANCE):
            return reject(
                "split_inconsistent", date=current["date"], expected_from=lower,
                expected_to=upper, observed=observed,
            )
    prices = {}
    actions = []
    factor = 1.0
    for row in reversed(rows):
        prices[row["date"]] = row["close"] / factor
        if row["split"]:
            factor *= row["split"]
            actions.append({"ex_date": row["date"], "type": "split", "value": row["split"], "source": snapshot["provider"]})
        if row["dividend"]:
            actions.append({"ex_date": row["date"], "type": "dividend", "value": row["dividend"], "source": snapshot["provider"]})
    for previous, current in zip(rows, rows[1:]):
        ratio = prices[current["date"]] / prices[previous["date"]]
        if not 1 - DISCONTINUITY_TOLERANCE <= ratio <= 1 + DISCONTINUITY_TOLERANCE:
            return reject("split_inconsistent")
    series: VerifiedReplaySeries = {
        "provider": snapshot["provider"], "provider_version": snapshot["provider_version"],
        "instrument": symbol, "exchange": "XNYS", "timezone": "America/New_York", "currency": "USD",
        "contract_version": REPLAY_CONTRACT_VERSION, "adjustment_method": REPLAY_CONTRACT_VERSION,
        "adjustment_check": ADJUSTMENT_CHECK, "close_basis": "as_traded",
        "adjustment": "consistent", "corporate_actions": list(reversed(actions)),
        "calendar_provider": schedule["calendar_provider"], "calendar_version": schedule["calendar_version"],
        "calendar_complete": True, "calendar_start_at": schedule["calendar_start_at"],
        "sessions": sessions, "prices": prices,
        "audit_adj_closes": {row["date"]: row["adj_close"] for row in rows},
        "snapshot_sha256": digest,
        "requested_at": snapshot["requested_at"], "permitted_use": True,
        "split_count": sum(bool(r["split"]) for r in rows),
        "dividend_count": sum(bool(r["dividend"]) for r in rows),
    }
    return ReplaySeriesResult(series=series)
