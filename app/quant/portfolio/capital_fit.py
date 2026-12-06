"""Fit a target book to the equity that has to hold it in whole lots.

A name is held through a whole number of lots, so a book built from cash holds
a name only when its weight covers the value of one lot as a share of the
equity, or of the lots the minimum trade amount asks for when that is more.
Rounded name by name, a book of many small weights keeps the few names whose
lots are cheap enough and leaves the rest of its weight in cash: on a 300-name
target at 1,000,000 that was 100 names and 37 % of the equity.

This module is the other way round. Before any order is drawn the target is
fitted to the equity. The names are taken in the order of the weight each one
carries per lot it needs. A name is kept when the names kept so far, itself
included, would each be affordable once they are scaled up to the gross the
whole target asked for; a name that does not fit is passed over and the names
after it are still looked at. The kept names keep their proportions between
them, and none goes over ``max_weight``.

The pass is a heuristic: which names to keep so that the most target weight is
affordable is a knapsack-type problem, and the pass does not always find the
set that keeps the most. It does hold to two things. Every name it keeps is
affordable under the cap. And a name rounding alone would have held is kept
too, unless the cap bars it.

Like ``lot_fit``, the module is read by the paper planner and by the backtest
engine, and imports from neither.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from app.quant.portfolio.trade_rules import LOT_TOLERANCE

# The single-name limit a fitted book keeps to unless the caller names one: the
# limit the paper risk gate holds a book to by default.
DEFAULT_MAX_WEIGHT = 0.25


@dataclass(frozen=True)
class CapitalFit:
    """One target book fitted to one equity level.

    ``target_names`` are the names of the book that carry a weight and have a
    price, and ``target_gross`` what they weigh together. ``kept_names`` and
    ``kept_weight`` read the names the fitted book carries, and their weight in
    the book it was given, before they were scaled. ``gross`` is what the
    fitted book weighs, after the scaling and the single-name cap; ``scale``
    is what the kept names were multiplied by; ``capped_names`` counts the
    ones the cap then cut.
    """

    target_names: int
    kept_names: int
    target_gross: float
    kept_weight: float
    gross: float
    scale: float
    capped_names: int
    max_weight: float

    def as_dict(self) -> dict[str, float | int]:
        return dict(asdict(self))


def _lots_needed(prices: np.ndarray, lot_size: int, min_trade_notional: float) -> np.ndarray:
    """The least lots a book built from cash opens each name with, as a share count.

    One lot, or under a minimum the whole lots whose order is worth it. The
    worth is read as the order is read, shares times price.
    """
    shares = np.full(prices.shape, float(lot_size))
    if min_trade_notional <= 0.0:
        return shares
    # One past the quotient, which is the lot the minimum needs or one over it.
    lots = np.floor(min_trade_notional / (lot_size * prices)).astype(np.int64) + 1
    shares = np.maximum(lots, 1) * lot_size
    # The quotient is rounded, so that count can be one lot over or one lot under
    # what an order is worth as it is read: each step corrects it against that product.
    short = (shares * prices) < min_trade_notional
    shares = np.where(short, shares + lot_size, shares)
    spare = ~short & (shares > lot_size) & ((shares - lot_size) * prices >= min_trade_notional)
    return np.where(spare, shares - lot_size, shares)


def smallest_holding_weight(
    price: float, lot_size: int, min_trade_notional: float, equity: float
) -> float:
    """The least weight at which a book built from cash can hold a name.

    One lot, or under a ``min_trade_notional`` the whole lots whose orders are
    together worth the minimum: a book built from cash opens a name with one
    order, which the minimum would hold back.
    """
    if price <= 0.0:
        raise ValueError(f"price must be positive, got {price}")
    if lot_size <= 0:
        raise ValueError(f"lot_size must be positive, got {lot_size}")
    if min_trade_notional < 0:
        raise ValueError("min_trade_notional must be non-negative")
    if equity <= 0.0:
        raise ValueError(f"equity must be positive, got {equity}")
    shares = _lots_needed(np.array([float(price)]), lot_size, min_trade_notional)
    return float((shares * float(price))[0] / equity)


def _check_rule(lot_size: int, min_trade_notional: float, max_gross: float, max_weight: float):
    if lot_size <= 0:
        raise ValueError(f"lot_size must be positive, got {lot_size}")
    if min_trade_notional < 0:
        raise ValueError("min_trade_notional must be non-negative")
    if max_gross <= 0.0:
        raise ValueError(f"max_gross must be positive, got {max_gross}")
    if not (0.0 < max_weight <= 1.0):
        raise ValueError(f"max_weight must be in (0, 1], got {max_weight}")


def _keep_names(
    weights: np.ndarray, needed: np.ndarray, gross: float, max_weight: float
) -> tuple[np.ndarray, float]:
    """The names the equity can hold, and what they weigh in the book it was given.

    ``needed`` is the least weight at which a name can be held. A name is kept
    when the kept names, itself included, stay within the gross each of them
    allows at its own weight per lot, read with the tolerance of ``floor_lots``
    so that a name a rounding step under its lot is kept.
    """
    within_cap = needed <= max_weight * (1.0 + LOT_TOLERANCE)
    # Names that tie are taken in the order of their names, which is the order they came in.
    order = np.lexsort((np.arange(weights.size), -(weights / needed)))
    kept = np.zeros(weights.size, dtype=bool)
    kept_weight = 0.0
    for index in order:
        if not within_cap[index]:
            continue
        if kept_weight + weights[index] > gross * (weights[index] / needed[index]) * (
            1.0 + LOT_TOLERANCE
        ):
            continue
        kept[index] = True
        kept_weight += float(weights[index])
    return kept, kept_weight


def fit_target_to_capital(
    target_weights: pd.Series | Mapping[str, float],
    prices: pd.Series | Mapping[str, float],
    equity: float,
    *,
    lot_size: int,
    min_trade_notional: float = 0.0,
    max_gross: float = 1.0,
    max_weight: float = DEFAULT_MAX_WEIGHT,
) -> tuple[pd.Series, CapitalFit]:
    """Keep the names ``equity`` can hold in lots of ``lot_size`` and scale them up.

    A target name is one that carries a positive weight and has a positive
    price; the others are left as they came. The kept names are scaled, in
    their own proportions, to the gross of the whole target, cut to
    ``max_gross`` where that is less, and then held to ``max_weight``: a name
    scaled over the cap is cut to it, and a name one lot of which is worth
    more than the cap is not kept. The gross is never raised over what the
    target asked for. The book and the prices given are not changed.
    """
    _check_rule(lot_size, min_trade_notional, max_gross, max_weight)

    target = pd.Series(target_weights, dtype=float)
    fitted = target.clip(lower=0.0)
    price = pd.Series(prices, dtype=float).reindex(target.index)
    # A missing price reads as NaN, which is not above zero.
    live = (target > 0.0) & (price > 0.0)
    if equity <= 0.0:
        return fitted.where(~live, 0.0), CapitalFit(0, 0, 0.0, 0.0, 0.0, 0.0, 0, max_weight)
    if not bool(live.any()):
        return fitted, CapitalFit(0, 0, 0.0, 0.0, 0.0, 0.0, 0, max_weight)

    # Read in the order of the names, so that the pass does not depend on the
    # order the book was written in.
    weight = target[live].sort_index()
    weights = weight.to_numpy(dtype=float)
    prices_held = price.loc[weight.index].to_numpy(dtype=float)
    needed = (_lots_needed(prices_held, lot_size, min_trade_notional) * prices_held) / equity
    target_gross = float(weights.sum())
    kept, kept_weight = _keep_names(weights, needed, min(target_gross, max_gross), max_weight)

    scale = min(target_gross, max_gross) / kept_weight if kept_weight > 0.0 else 0.0
    scaled = np.where(kept, np.minimum(weights * scale, max_weight), 0.0)
    fitted.loc[weight.index] = scaled
    return fitted, CapitalFit(
        target_names=int(weights.size),
        kept_names=int(kept.sum()),
        target_gross=target_gross,
        kept_weight=kept_weight,
        gross=float(scaled.sum()),
        scale=scale,
        capped_names=int((kept & (weights * scale > max_weight)).sum()),
        max_weight=float(max_weight),
    )


def capital_fit_block(fit: CapitalFit, *, equity: float, lot_size: int) -> dict[str, float | int]:
    """``fit`` as one JSON block, with the equity and lot size it was taken at.

    The two are stated beside the reading because the same target is fitted
    differently at another equity level or under another board lot, and a
    reading taken at one rebalance is read later, when both may have changed.
    """
    return {"equity": equity, "lot_size": lot_size, **fit.as_dict()}


def capital_fit_summary(
    rows: Sequence[tuple[str, CapitalFit]],
    *,
    applied: bool,
    max_weight: float = DEFAULT_MAX_WEIGHT,
) -> dict[str, Any]:
    """Summarise the capital fit over the rebalances a simulation executed.

    ``applied`` says whether the rule ran in the simulation at all; when it did
    not, the block says so and nothing else. Each row is the execution date of
    one rebalance and the fit of the target it was given. Averages are taken
    over the rebalances that had a target; one whose target was all cash is
    counted in ``idle_rebalances`` only. ``avg_kept_share`` is the share of the
    target's weight the kept names carried, rebalance by rebalance, before they
    were scaled.
    """
    if not applied:
        return {"applied": False}

    summary: dict[str, Any] = {
        "applied": True,
        "rebalances": len(rows),
        "idle_rebalances": sum(1 for _, fit in rows if fit.target_names == 0),
        "max_weight": max_weight,
    }
    with_target = [(date, fit) for date, fit in rows if fit.target_names > 0]
    if not with_target:
        return {
            **summary,
            "first_target_date": None,
            "avg_target_names": 0.0,
            "avg_kept_names": 0.0,
            "avg_kept_share": 0.0,
            "avg_scale": 0.0,
            "avg_gross": 0.0,
            "capped_names_total": 0,
            "last": None,
        }

    fits = [fit for _, fit in with_target]
    return {
        **summary,
        "first_target_date": with_target[0][0],
        "avg_target_names": round(float(np.mean([fit.target_names for fit in fits])), 4),
        "avg_kept_names": round(float(np.mean([fit.kept_names for fit in fits])), 4),
        "avg_kept_share": round(
            float(np.mean([fit.kept_weight / fit.target_gross for fit in fits])), 6
        ),
        "avg_scale": round(float(np.mean([fit.scale for fit in fits])), 6),
        "avg_gross": round(float(np.mean([fit.gross for fit in fits])), 6),
        "capped_names_total": sum(fit.capped_names for fit in fits),
        "last": {"date": with_target[-1][0], **fits[-1].as_dict()},
    }
