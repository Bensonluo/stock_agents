"""Convert cumulative statement amounts to auditable discrete-quarter evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.tools.data.cn_quarterly import CumulativeStatement, ProviderResult
from app.utils.serialization import to_serializable

BASIS = "单季 (营业收入 − 营业成本) / 单季营业收入"
METRIC_DICTIONARY = {"gross_margin_sq": {"label": "单季毛利率", "basis": BASIS,
                     "note": "还需核对单位售价、单位成本和产品结构"}}


@dataclass(frozen=True)
class QuarterReading:
    period: str
    value: Decimal | None
    revenue: Decimal | None
    cost: Decimal | None
    reason: str | None
    field: str | None
    inputs: tuple[str, ...]
    revision: str | None


def single_quarter(current: CumulativeStatement, previous: CumulativeStatement | None = None) -> QuarterReading:
    inputs = (current.period,) if previous is None else (previous.period, current.period)
    def failed(reason: str, field: str) -> QuarterReading:
        return QuarterReading(current.period, None, None, None, reason, field, inputs, current.revision)

    expected_month_day = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
    if (current.period_end.year != current.fiscal_year or
        (current.period_end.month, current.period_end.day) != expected_month_day.get(current.quarter)):
        return failed("misaligned_period", "period")
    if current.quarter > 1:
        if previous is None:
            return failed("missing_cumulative", "previous_period")
        if (previous.symbol != current.symbol or previous.fiscal_year != current.fiscal_year or
            previous.period_end.year != previous.fiscal_year or previous.quarter != current.quarter - 1 or
            (previous.period_end.month, previous.period_end.day) != expected_month_day.get(previous.quarter)):
            return failed("misaligned_period", "period")
    elif previous is not None:
        return failed("misaligned_period", "period")
    if not current.unit or not current.currency or (previous and
        (previous.unit != current.unit or previous.currency != current.currency)):
        return failed("unit_mismatch", "unit_or_currency")
    if not current.scope or (previous and previous.scope != current.scope):
        return failed("scope_mismatch", "scope")
    if current.revenue is None or (previous and previous.revenue is None):
        return failed("missing_cumulative", "revenue")
    if current.operating_cost is None or (previous and previous.operating_cost is None):
        return failed("missing_cost", "operating_cost")
    revenue = current.revenue - previous.revenue if previous else current.revenue
    cost = current.operating_cost - previous.operating_cost if previous else current.operating_cost
    if revenue <= 0:
        return QuarterReading(current.period, None, revenue, cost, "non_positive_revenue", "revenue", inputs, current.revision)
    return QuarterReading(current.period, (revenue - cost) / revenue, revenue, cost, None, None, inputs, current.revision)


def _ref(s: CumulativeStatement) -> str:
    return f"{s.source}:{s.symbol}:{s.period}:{s.revision or 'unknown'}"


def _text(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _raw_fields(raw: dict) -> dict:
    clean = to_serializable(raw)
    return {key: value.isoformat() if isinstance(value, date | datetime)
            else str(value) if isinstance(value, Decimal) else value
            for key, value in clean.items()}


def item_key_conflict(key: tuple[str, str, str], prior_key: tuple[str, str, str],
                      conflicting: set[tuple[str, str, str]], quarter: int) -> bool:
    return key in conflicting or (quarter > 1 and prior_key in conflicting)


SHANGHAI = ZoneInfo("Asia/Shanghai")


def disclosure_moment(value: str | None) -> tuple[str | None, str | None]:
    """The instant a disclosure time states, and the precision it was stated at.

    An announcement date alone does not say when in its day the statement became
    public, so it reads as visible only from the start of the following day in
    the source's own zone (an A-share announcement: Asia/Shanghai); a time
    without a zone is read as UTC as before.
    """
    if not value:
        return None, None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if "T" not in value:
        following = datetime.combine(parsed.date() + timedelta(days=1), time.min, tzinfo=SHANGHAI)
        return following.astimezone(UTC).isoformat(), "date"
    aware = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
    return aware.astimezone(UTC).isoformat(), "instant"


def _visible_order(statements, now):
    # Effective publication order precedes both revision application and the
    # period cutoff. Undated archives keep their event sequence for display.
    events = []
    for index, row in enumerate(statements):
        disclosed, _ = disclosure_moment(row.disclosed_at)
        obtained = row.obtained_at or row.raw_fields.get("obtained_at")
        if obtained:
            observed = datetime.fromisoformat(str(obtained).replace("Z", "+00:00"))
            observed = observed if observed.tzinfo else observed.replace(tzinfo=UTC)
            if observed > now:
                continue
        if disclosed:
            published = datetime.fromisoformat(disclosed)
            if published > now or (obtained and observed < published):
                continue
            order = (published, row.period, row.source, bool(row.revision_of), row.revision or "", 0)
        else:
            order = (datetime.min.replace(tzinfo=UTC), "", "", False, "", index)
        events.append((order, row))
    return [row for _, row in sorted(events, key=lambda pair: pair[0])]


def build_evidence_records(result: ProviderResult, *, now: datetime, latest_n: int = 4) -> list[dict]:
    """Build append-only records in provider event order, including linked corrections.

    A same-period correction must identify its predecessor by revision identifier;
    unlinked duplicates are conflicts, never silently chosen as the latest value.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if latest_n <= 0 or result.status != "ok" or not result.statements:
        return []
    statements = _visible_order(result.statements, now)
    periods = sorted({s.period for s in statements})[-latest_n:]
    current: dict[tuple[str, str, str], CumulativeStatement] = {}
    conflicting: set[tuple[str, str, str]] = set()
    previous_reading: dict[tuple[str, str, str], tuple[str, Decimal | None]] = {}
    records: list[dict] = []
    obtained = now.astimezone(UTC).isoformat()
    for s in statements:
        key = (s.source, s.symbol, s.period)
        old = current.get(key)
        if old == s:
            continue
        conflict = old is not None and (not s.revision or not old.revision or
                                        s.revision == old.revision or s.revision_of != old.revision)
        if conflict:
            conflicting.add(key)
        else:
            current[key] = s
            conflicting.discard(key)
        affected = [s]
        if s.quarter < 4 and (old is not None or s.disclosed_at):
            next_period = f"{s.fiscal_year}Q{s.quarter + 1}"
            dependent = current.get((s.source, s.symbol, next_period))
            if dependent:
                affected.append(dependent)
        for item in affected:
            if item.period not in periods:
                continue
            previous = current.get((item.source, item.symbol, f"{item.fiscal_year}Q{item.quarter - 1}")) if item.quarter > 1 else None
            reading = single_quarter(item, previous)
            item_key = (item.source, item.symbol, item.period)
            prior_key = (item.source, item.symbol, f"{item.fiscal_year}Q{item.quarter - 1}")
            revision_conflict = conflict or item_key_conflict(item_key, prior_key, conflicting, item.quarter)
            reason = "revision_conflict" if revision_conflict else reading.reason
            field = "revision" if revision_conflict else reading.field
            # Compare independent sources only after both have comparable quarter readings.
            if reason is None:
                for (source, symbol, period), other in current.items():
                    if source == item.source or symbol != item.symbol or period != item.period:
                        continue
                    other_previous = current.get((source, symbol, f"{item.fiscal_year}Q{item.quarter - 1}")) if item.quarter > 1 else None
                    comparison = single_quarter(other, other_previous)
                    if comparison.reason is None:
                        if (item.unit, item.currency) != (other.unit, other.currency):
                            reason, field = "unit_mismatch", "unit_or_currency"
                            break
                        if item.scope != other.scope:
                            reason, field = "scope_mismatch", "scope"
                            break
                        amount_conflict = any(abs(a - b) > max(abs(a), abs(b)) * Decimal("0.01") for a, b in ((reading.revenue, comparison.revenue), (reading.cost, comparison.cost)))
                        if abs(reading.value - comparison.value) > Decimal("0.005") or amount_conflict:
                            reason, field = "source_conflict", "source"
                            break
            earlier = previous_reading.get(item_key)
            ref = _ref(item) + (f"|{_ref(previous)}" if previous else "")
            revision_of = earlier[0] if earlier and not conflict else None
            value = reading.value if reason is None else None
            change = (value - earlier[1]) * 100 if revision_of and value is not None and earlier[1] is not None else None
            disclosed_at = item.disclosed_at
            if previous:
                disclosed_at = max(disclosed_at, previous.disclosed_at, key=lambda d: disclosure_moment(d)[0]) if disclosed_at and previous.disclosed_at else None
            records.append({"metric": "gross_margin_sq", "period": item.period, "value": _text(value),
                "unit": "ratio", "basis": BASIS, "disclosed_at": disclosed_at,
                "obtained_at": obtained, "revision_of": revision_of,
                "quality_status": reason or "ok", "reason_field": field,
                "change_percentage_points": _text(change),
                "raw_fields": {"revenue_sq": _text(reading.revenue), "cost_sq": _text(reading.cost),
                    "currency": item.currency, "unit": item.unit, "scope": item.scope,
                    "source": item.source, "cumulative_periods": list(reading.inputs),
                    "obtained_at": item.obtained_at, "previous_obtained_at": previous.obtained_at if previous else None,
                    "revision": item.revision, "previous_revision": previous.revision if previous else None,
                    "cumulative_raw_fields": _raw_fields(item.raw_fields),
                    "previous_raw_fields": _raw_fields(previous.raw_fields) if previous else None},
                "source_ref": ref})
            if not revision_conflict:
                previous_reading[item_key] = (ref, value)
    return records
