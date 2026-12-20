"""Pure portfolio comparisons using a common set of observed return dates."""

from decimal import Decimal

import numpy as np
import pandas as pd


def _string(value: Decimal) -> str:
    return str(value.normalize()) if value else "0"


def _view(weights, sectors, returns, stress, reason):
    industries = {}
    for symbol, weight in weights.items():
        sector = sectors.get(symbol)
        if sector:
            industries[sector] = industries.get(sector, Decimal(0)) + weight
    unknown = sum((weight for symbol, weight in weights.items() if not sectors.get(symbol)), Decimal(0))
    ordered = sorted(weights.items(), key=lambda item: (-item[1], item[0]))
    sector_order = sorted(industries.items(), key=lambda item: (-item[1], item[0]))
    volatility = correlation = None
    if reason is None:
        active = [symbol for symbol, weight in weights.items() if weight]
        if active:
            series = returns[active].to_numpy() @ np.array([float(weights[s]) for s in active])
            volatility = float(np.std(series, ddof=1) * np.sqrt(252))
            if len(active) >= 2:
                matrix = returns[active].corr().to_numpy()
                values = matrix[np.triu_indices(len(active), 1)]
                if np.isfinite(values).all():
                    correlation = float(values.mean())
    return {
        "top_five_holdings": [{"symbol": symbol, "weight": _string(weight)} for symbol, weight in ordered[:5]],
        "top_three_industries": [{"sector": sector, "weight": _string(weight)} for sector, weight in sector_order[:3]],
        "industry_weights": {sector: _string(weight) for sector, weight in sector_order},
        "largest_single_weight": _string(ordered[0][1]) if ordered else "0",
        "unclassified_share": _string(unknown),
        "cash": _string(Decimal(1) - sum(weights.values(), Decimal(0))),
        "concentration": _string(sum((weight * weight for weight in weights.values()), Decimal(0))),
        "volatility": volatility,
        "correlation": correlation,
        "risk_unavailable_reason": reason,
        "stress_impacts": [{"sector": item["sector"], "shock": str(item["shock"]), "impact": _string(industries.get(item["sector"], Decimal(0)) * Decimal(str(item["shock"])))} for item in stress],
    }


def compare_risk(before, after, sectors, prices, stress, window_days, as_of=None):
    """Return both risk views and coverage; absent instruments never become zero returns."""
    symbols = sorted({s for weights in (before, after) for s, w in weights.items() if w})
    as_of = as_of or {}
    available = [s for s in symbols if s in prices and prices[s].notna().any()]
    missing = [s for s in symbols if s not in available]
    clean = prices[available].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    clean = clean.where(clean > 0)
    returns = clean.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).dropna().tail(window_days)
    if not available:
        returns = pd.DataFrame(index=[])
    count = len(returns)
    reason = "fewer_than_60_common_days" if count < 60 else "missing_prices" if missing else None
    coverage = {
        "window_days": window_days,
        "common_valid_days": count,
        "missing_prices": [{"symbol": s, "as_of": as_of.get(s), "weight": _string(max(before.get(s, Decimal(0)), after.get(s, Decimal(0))))} for s in missing],
        "unclassified": [{"symbol": s, "weight": _string(max(before.get(s, Decimal(0)), after.get(s, Decimal(0))))} for s in symbols if not sectors.get(s)],
    }
    return _view(before, sectors, returns, stress, reason), _view(after, sectors, returns, stress, reason), coverage
