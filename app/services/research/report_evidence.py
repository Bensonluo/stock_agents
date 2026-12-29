"""Read-only projections of the stored run. Never calls a quote service or clock."""

import hashlib
import json
import math
import re
from datetime import UTC, datetime

from fastapi import HTTPException

from app.analysis.fundamental.single_quarter import disclosure_moment
from app.analysis.ic import decision_entries, decision_formula_version
from app.domain.schemas.metric_evidence import parse_metric_id
from app.services.research.report_access import can_read as can_read
from app.storage.database import get_database


def _map(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    return x if isinstance(x, list) else []


def _text(x):
    return x.strip() if isinstance(x, str) and x.strip() else None


def _number(x):
    return x if type(x) in (float, int) and math.isfinite(x) else None


def _decode(raw, default):
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return default


def _market(symbol, *sources):
    explicit = {str(row.get("market")).lower() for row in sources if row.get("market")}
    inferred = (
        "cn"
        if re.fullmatch(r"\d{6}(?:\.(?:SH|SZ|SS|BJ))?", symbol)
        else "hk"
        if re.fullmatch(r"\d{5}|\d{1,5}\.HK", symbol)
        else "us"
        if re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", symbol)
        else None
    )
    market = next(iter(explicit)) if len(explicit) == 1 else None if explicit else inferred
    currency = {"cn": "CNY", "hk": "HKD", "us": "USD"}.get(market)
    given = {str(row["currency"]).upper() for row in sources if row.get("currency")}
    conflict = (
        len(given) > 1 or len(explicit) > 1 or bool(currency and given and currency not in given)
    )
    return market, None if conflict else next(iter(given), currency), conflict


def _metric(row, symbol, formula_version):
    """Reject cross-symbol IDs, section names and evidence without provenance."""
    metric_id = _text(row.get("metric_id"))
    name = _text(row.get("metric")) or _text(row.get("name"))
    if row.get("symbol", symbol) != symbol:
        return None
    as_of = _text(row.get("as_of"))
    try:
        when = datetime.fromisoformat(as_of)
        if metric_id:
            owner, _, metric, date = parse_metric_id(metric_id)
            if owner != symbol or (name and name != metric) or when.date() != date:
                return None
            name = metric
    except (ValueError, TypeError):
        return None
    source = _text(row.get("source"))
    ref = _text(row.get("source_ref"))
    unit, value = _text(row.get("unit")), _number(row.get("value"))
    if (
        not source
        or source.lower() in ("unknown", "data_availability", "section", "未知")
        or not name
        or not unit
        or value is None
        or row.get("quality") not in ("verified", "estimated")
        or (not metric_id and not ref)
        or (ref and ref.startswith("#"))
    ):
        return None
    params = {**_map(row.get("params")), **row}
    period = _text(params.get("period")) or _text(params.get("report_period"))
    ref_id = metric_id or f"{symbol}.report.{name}.{when.date()}"
    return dict(
        ref=ref_id,
        metric=name,
        value=value,
        unit=unit,
        currency=_text(params.get("currency")),
        period=period,
        as_of=as_of,
        source=source,
        source_ref=ref or f"evidence_index/{symbol}/{ref_id}",
        quality=row["quality"],
        formula_version=_text(params.get("formula_version")) or formula_version,
        first_disclosed_at=_text(params.get("first_disclosed_at")),
        first_disclosed_at_precision=_text(params.get("first_disclosed_at_precision")),
        disclosed_at=_text(params.get("disclosed_at")),
        disclosed_at_precision=_text(params.get("disclosed_at_precision")),
        revision_of=_text(params.get("revision_of")),
        period_type=_text(params.get("period_type")),
        scope=_text(params.get("scope")),
        basis=_text(params.get("basis")) or _text(params.get("formula")),
    )


def _utc(raw):
    d = datetime.fromisoformat(raw)
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _visible_at(row, observed):
    """The period being measured can predate its release or a later revision."""
    try:
        at = _utc(observed)
        for source in (row, _map(row.get("params"))):
            for field in ("first_disclosed_at", "disclosed_at"):
                raw = source.get(field)
                if raw is not None:
                    # Provider-normalized timestamps already include the one-day
                    # delay for date-only A-share disclosures.
                    moment = (
                        disclosure_moment(raw)[0]
                        if isinstance(raw, str) and len(raw) == 10
                        else raw
                    )
                    if _utc(moment) > at:
                        return False
            detail = _map(source.get("raw_fields"))
            for value in (
                source.get("as_of"),
                source.get("obtained_at"),
                detail.get("obtained_at"),
                detail.get("previous_obtained_at"),
            ):
                if value is not None and _utc(value) > at:
                    return False
        return True
    except (ValueError, TypeError, OverflowError):
        return False


def _collect(rows, symbol, formula, observed):
    valid, gaps, conflicts = {}, [], set()
    for raw in rows[:256]:
        row = _map(raw)
        item = _metric(row, symbol, formula)
        if not item or not _visible_at(row, observed):
            gaps.append(_text(row.get("note")) or "untraceable")
            continue
        key = item["ref"]
        if key in valid and valid[key] != item:
            conflicts.add(key)
        valid[key] = item
    if conflicts:
        gaps.append("conflict")
    return [v for k, v in valid.items() if k not in conflicts], gaps


def _audit(synthesis, symbol, gaps):
    verdict = synthesis.get("audit_verdict")
    if verdict not in ("pass", "warnings", "blocked"):
        verdict = "unknown"
    findings = [
        (field, _map(raw))
        for field in ("audit_stale", "audit_conflicts", "audit_insufficient")
        for raw in _list(synthesis.get(field))[:256]
    ]
    blocking = [
        (f, r)
        for f, r in findings
        if f == "audit_stale" or (f == "audit_conflicts" and r.get("severity") != "warning")
    ]
    if (
        verdict == "blocked"
        and blocking
        and all(r.get("symbol") and r["symbol"] != symbol for _, r in blocking)
    ):
        verdict = "warnings"
    for field, row in findings:
        if row.get("symbol") in (None, symbol):
            gaps.append(_text(row.get("detail")) or field)
            if field == "audit_stale" or row.get("severity") == "critical":
                verdict = "blocked"
    if "conflict" in gaps:
        verdict = "blocked"
    return "warnings" if verdict == "pass" and gaps else verdict


def project(thread_id, result, *, status, query=None, symbols=None):
    result = _map(result)
    report = _map(result.get("report"))
    meta = _map(report.get("metadata"))
    sections = _map(report.get("sections"))
    overview = _map(_map(sections.get("overview")).get("market_summary"))
    index = _map(sections.get("evidence_index"))
    snapshot = _map(result.get("decision_snapshot"))
    synthesis = _map(sections.get("research_synthesis"))
    decisions = dict(decision_entries(result))
    requested = _list(symbols) or _list(result.get("symbols")) or _list(meta.get("symbols"))
    requested = list(dict.fromkeys(s for s in requested if _text(s))) or list(
        dict.fromkeys([*overview, *index, *decisions])
    )
    query = query or result.get("query") or meta.get("query") or ""
    formula = decision_formula_version(result)
    observed = _text(snapshot.get("observed_at")) or _text(report.get("generated_at"))
    by_symbol = {}
    for sym in requested[:100]:
        quote = _map(overview.get(sym))
        raw = _map(_map(result.get("market_data")).get(sym))
        decision = _map(decisions.get(sym))
        evidence, gaps = _collect(_list(index.get(sym)), sym, formula, observed)
        if not evidence:
            gaps.append("missing_evidence")
        quotes = [row for row in (quote, raw) if not observed or _visible_at(row, observed)]
        if len(quotes) < 2:
            gaps.append("untraceable")
        market, currency, currency_conflict = _market(sym, *quotes)
        priced = [row for row in quotes if _number(row.get("current_price")) is not None]
        prices = {row["current_price"] for row in priced}
        price = next(iter(prices)) if len(prices) == 1 else None
        # Never borrow the timestamp of a different observation for a legacy price.
        cutoff = next((_text(r["as_of"]) for r in priced if _text(r.get("as_of"))), None)
        if not observed or not cutoff or price is None:
            gaps.append("missing_quote")
        if len(prices) > 1 or currency_conflict:
            gaps.append("conflict")
        if not currency:
            gaps.append("unknown_currency")
        if sym in _map(snapshot.get("decisions")) and not decision:
            gaps.append("conflict")
        audit = _audit(synthesis, sym, gaps)
        debate = _map(_map(synthesis.get("by_symbol")).get(sym))
        counter = _text(debate.get("strongest_counter"))
        condition = _text(debate.get("invalidation"))
        if condition == counter or condition in [
            _map(item).get("claim") for item in _list(debate.get("bear_points"))
        ]:
            condition = None
        strength = (
            _number(decision.get("confidence"))
            if snapshot or formula or decision.get("decision_status") == "assessed"
            else None
        )
        available = bool(
            evidence
            or price is not None
            or decision
            and decision.get("decision_status") != "insufficient_data"
        )
        by_symbol[sym] = dict(
            market=market,
            currency=currency,
            price=price,
            as_of=cutoff,
            audit=audit,
            available=available,
            action=decision.get("action"),
            strength=strength,
            decision_status=decision.get("decision_status"),
            counter=counter,
            condition=condition,
            evidence=evidence,
            gaps=list(dict.fromkeys(gaps))[:12],
        )
    view = dict(
        thread_id=thread_id,
        source=snapshot.get("source"),
        status=status,
        query=query,
        symbols=list(by_symbol),
        observed_at=observed,
        formula_version=formula,
        by_symbol=by_symbol,
    )
    stable = json.dumps(view, sort_keys=True, default=str).encode()
    return {**view, "version": hashlib.sha256(stable).hexdigest()[:24]}


def frozen_report(thread_id: str, *, record=None) -> dict:
    record = record or get_database().get_record(thread_id)
    if not record or record.thread_id != thread_id or not can_read(thread_id, record=record):
        raise HTTPException(404, "记录不存在")
    return project(
        thread_id,
        _decode(record.result, {}),
        status=record.status,
        query=record.query,
        symbols=_decode(record.symbols, []),
    )
