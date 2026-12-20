"""Observation books and read-only scenario previews."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from app.services.portfolio.prices import PriceSnapshot, UnavailablePriceProvider
from app.services.portfolio.risk_preview import compare_risk
from app.storage import portfolio_store as store
from app.storage.research_store import stamp, uid, workspace

provider = UnavailablePriceProvider()


def refusal(code, field):
    return {"code": code, "field": field, "message": code}


def validate_positions(book, positions, now):
    errors = []
    if len(positions) > 30:
        errors.append(refusal("too_many_names", "positions"))
    seen = set()
    total = Decimal(0)
    normalized = []
    for position in positions:
        symbol = position["symbol"].strip().upper()
        try:
            weight = Decimal(str(position["weight"]))
            if not weight.is_finite():
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errors.append(refusal("invalid_weight", "weight"))
            continue
        if weight < 0:
            errors.append(refusal("weight_negative", "weight"))
        if not symbol or symbol in seen:
            errors.append(refusal("unknown_symbol" if not symbol else "duplicate_symbol", "symbol"))
        seen.add(symbol)
        try:
            instrument = provider.instrument(symbol, now=now)
        except Exception:
            errors.append(refusal("instrument_provider_error", "symbol"))
            continue
        if instrument is None:
            errors.append(refusal("unknown_symbol", "symbol"))
        elif instrument.market != book["market"]:
            errors.append(refusal("cross_market", "symbol"))
        elif instrument.currency != book["currency"]:
            errors.append(refusal("cross_currency", "symbol"))
        total += weight
        normalized.append({"symbol": symbol, "weight": str(weight)})
    if total > 1:
        errors.append(refusal("weight_sum_above_one", "weight"))
    return normalized, errors


def update_positions(item_id, data, now):
    workspace(True)
    book = store.get(item_id)
    normalized, errors = validate_positions(book, data["positions"], now)
    if errors:
        raise HTTPException(422, detail={"refusals": errors})
    return store.put_positions(item_id, {**data, "positions": normalized}, now)


def scenario(item_id, data, now):
    workspace(True)
    cached = store.replay_scenario(item_id, data)
    if cached is not None:
        return cached
    book = store.get(item_id)
    if book["version"] != data["expected_version"]:
        raise HTTPException(409, detail={"code": "stale_version", "latest_version": book["version"]})
    before = {p["symbol"]: Decimal(p["weight"]) for p in book["positions"]}
    after = dict(before)
    errors = []
    addition = data.get("add")
    if addition:
        normalized, errors = validate_positions(book, [{"symbol": addition["symbol"], "weight": addition["weight"]}], now)
        if not errors:
            symbol, weight = normalized[0]["symbol"], Decimal(normalized[0]["weight"])
            invested = sum(before.values(), Decimal(0))
            if addition["funding"] == "cash" and weight > 1 - invested:
                errors.append(refusal("insufficient_cash", "weight"))
            elif addition["funding"] == "proportional" and weight > invested:
                errors.append(refusal("insufficient_holdings", "weight"))
            else:
                if addition["funding"] == "proportional" and invested:
                    after = {s: w * (invested - weight) / invested for s, w in before.items()}
                after[symbol] = after.get(symbol, Decimal(0)) + weight
                if len([w for w in after.values() if w]) > 30:
                    errors.append(refusal("too_many_names", "symbol"))
    if errors:
        return {"scenario_id": None, "expires_at": None, "before": None, "after": None, "changes": [], "coverage": None, "refusals": errors}
    symbols = sorted(set(before) | set(after))
    sectors = {}
    for symbol in symbols:
        try:
            instrument = provider.instrument(symbol, now=now)
        except Exception:
            instrument = None
        sectors[symbol] = instrument.sector if instrument else None
    try:
        snapshot = provider.history(symbols, data["window_days"], now=now)
    except Exception:
        snapshot = PriceSnapshot(reason="price_provider_error")
    old, new, coverage = compare_risk(before, after, sectors, snapshot.prices, data["stress"], data["window_days"], snapshot.as_of)
    coverage["price_reason"] = snapshot.reason
    fields = ["industry_weights", "cash", "concentration", "volatility", "correlation", "stress_impacts"]
    result = {"scenario_id": uid(), "expires_at": stamp(now + timedelta(hours=24)), "before": old, "after": new, "changes": [{"field": field, "before": old[field], "after": new[field]} for field in fields if old[field] != new[field]], "coverage": coverage, "refusals": []}
    return store.save_scenario(item_id, result, data, now)
