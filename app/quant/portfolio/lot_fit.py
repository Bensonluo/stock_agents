"""What whole lots do to a target portfolio at one equity level.

A target weight is held through a whole number of lots. When a name's target
notional, ``weight * equity``, is smaller than the price of one lot, the name
cannot be held and its weight stays in cash. Under a minimum trade amount the
same goes for a name whose lots are together worth less than the minimum. On a
book of many small names that leaves a large part of the target unheld, without
any order being rejected. This module measures that gap for one target
portfolio, and over the rebalances of a simulation, so that it can be stated
next to the result.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from app.quant.portfolio.trade_rules import LOT_TOLERANCE

# Share of the target weight that ``LotFit.capital_fit_share`` makes affordable.
FIT_SHARE = 0.95

_EMPTY = (0, 0.0, 0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class LotFit:
    """One target portfolio measured against one equity level.

    The last three fields read the target under a minimum trade amount: the
    minimum the reading was taken under, and the target names whose whole lots
    it keeps out of a book built from cash.
    """

    target_names: int
    target_gross: float
    below_lot_names: int
    below_lot_weight: float
    capital_full_fit: float
    capital_fit_share: float
    min_trade_notional: float = 0.0
    below_min_names: int = 0
    below_min_weight: float = 0.0

    def as_dict(self) -> dict[str, float | int]:
        return dict(asdict(self))


def capital_for_share(weights: np.ndarray, capital_needed: np.ndarray, share: float) -> float:
    """Smallest equity at which names holding ``share`` of ``weights`` are affordable.

    ``capital_needed[i]`` is the equity at which name ``i`` buys its first lot.
    Names are taken in the order in which they become affordable, until their
    weight reaches ``share`` of the total. The share is compared with a tolerance
    of ``1e-12``, so that a sum left a hair short by rounding still counts as reached.
    """
    total = float(weights.sum())
    if total <= 0.0:
        return 0.0
    order = np.argsort(capital_needed, kind="stable")
    held = np.cumsum(weights[order])
    index = int(np.searchsorted(held, share * total - 1e-12, side="left"))
    return float(capital_needed[order[min(index, order.size - 1)]])


def lot_fit(
    target_weights: pd.Series | Mapping[str, float],
    prices: pd.Series | Mapping[str, float],
    equity: float,
    *,
    lot_size: int,
    min_trade_notional: float = 0.0,
) -> LotFit:
    """Measure ``target_weights`` at ``equity`` under lots of ``lot_size`` shares.

    A name is a target name when it carries a positive weight and a positive
    price. It is below one lot when its target notional buys no lot, read with
    the rounding tolerance of ``floor_lots``, which is how a slate is rounded:
    the weight of a position the turnover deadband keeps is its share count
    turned into a weight and back, and reads as that count, not as a lot under
    it. Under a ``min_trade_notional`` a name is below the minimum when the
    whole lots its target notional buys are together worth less than the
    minimum: a book built from cash cannot open it. The reading measures the
    target, not the orders, so a trim or a top-up of a held position that comes
    to less than the minimum is not in it. ``capital_full_fit`` is the equity at
    which every target name buys at least one lot; ``capital_fit_share`` the
    equity at which names holding ``FIT_SHARE`` of the target weight do.
    """
    if lot_size <= 0:
        raise ValueError(f"lot_size must be positive, got {lot_size}")
    if min_trade_notional < 0:
        raise ValueError("min_trade_notional must be non-negative")

    target = pd.Series(target_weights, dtype=float)
    price = pd.Series(prices, dtype=float).reindex(target.index)
    # A missing price reads as NaN, which is not above zero.
    valid = target[(target > 0.0) & (price > 0.0)]
    if valid.empty or equity <= 0.0:
        return LotFit(*_EMPTY, min_trade_notional=float(min_trade_notional))

    weights = valid.to_numpy(dtype=float)
    prices = price.loc[valid.index].to_numpy(dtype=float)
    needed = prices * lot_size / weights
    # Read with the tolerance of ``floor_lots``, which is how a slate is rounded:
    # a target notional a rounding step under its lot is held.
    lots = np.floor_divide((weights * equity) / prices * (1.0 + LOT_TOLERANCE), lot_size)
    below = lots == 0
    # What the lots are worth at the price the slate would trade at, multiplied
    # in the order the planner multiplies an order's notional.
    below_min = ~below & ((lots * lot_size) * prices < min_trade_notional)
    return LotFit(
        target_names=int(valid.size),
        target_gross=float(weights.sum()),
        below_lot_names=int(below.sum()),
        below_lot_weight=float(weights[below].sum()),
        capital_full_fit=float(needed.max()),
        capital_fit_share=capital_for_share(weights, needed, FIT_SHARE),
        min_trade_notional=float(min_trade_notional),
        below_min_names=int(below_min.sum()),
        below_min_weight=float(weights[below_min].sum()),
    )


def lot_fit_block(fit: LotFit, *, equity: float, lot_size: int) -> dict[str, float | int]:
    """``fit`` as one JSON block, with the equity and lot size it was measured at.

    The two are stated beside the measurement because the same target reads
    differently at another equity level or under another board lot, and a reading
    taken at one rebalance is read later, when both may have changed.
    """
    return {"fit_share": FIT_SHARE, "lot_size": lot_size, "equity": equity, **fit.as_dict()}


def lot_fit_summary(rows: Sequence[tuple[str, LotFit]]) -> dict[str, Any]:
    """Summarise the lot fit over the rebalances a simulation executed.

    Each row is the execution date of one rebalance and the fit of the target
    it executed. Averages are taken over the rebalances that had a target; a
    rebalance whose target was all cash is counted in ``idle_rebalances`` only.
    ``capital_fit_share_max`` is the equity at which ``FIT_SHARE`` of the
    target weight was affordable at every rebalance that had a target. The
    ``avg_below_min_*`` averages count the names the minimum trade amount kept
    out, over the rebalances that had a target; a run without a minimum reads
    zeros.
    """
    summary: dict[str, Any] = {
        "rebalances": len(rows),
        "idle_rebalances": sum(1 for _, fit in rows if fit.target_names == 0),
        "fit_share": FIT_SHARE,
    }
    with_target = [(date, fit) for date, fit in rows if fit.target_names > 0]
    if not with_target:
        return {
            **summary,
            "first_target_date": None,
            "avg_target_names": 0.0,
            "avg_below_lot_names": 0.0,
            "avg_below_lot_weight": 0.0,
            "avg_below_min_names": 0.0,
            "avg_below_min_weight": 0.0,
            "capital_fit_share_max": 0.0,
            "last": None,
        }

    fits = [fit for _, fit in with_target]
    last_date, last = with_target[-1]
    return {
        **summary,
        "first_target_date": with_target[0][0],
        "avg_target_names": round(float(np.mean([fit.target_names for fit in fits])), 4),
        "avg_below_lot_names": round(float(np.mean([fit.below_lot_names for fit in fits])), 4),
        "avg_below_lot_weight": round(float(np.mean([fit.below_lot_weight for fit in fits])), 6),
        "avg_below_min_names": round(float(np.mean([fit.below_min_names for fit in fits])), 4),
        "avg_below_min_weight": round(float(np.mean([fit.below_min_weight for fit in fits])), 6),
        "capital_fit_share_max": round(max(fit.capital_fit_share for fit in fits), 2),
        "last": {"date": last_date, **last.as_dict()},
    }


# The reason a sleeve gives while the history it was handed is shorter than
# its strategy needs before it names a target.
WARMUP_REASON = "insufficient_history"


def count_warmup_rebalances(inactive: Sequence[Mapping[str, str]], sleeves: Sequence[str]) -> int:
    """Count the rebalances at which every sleeve was short of history.

    Each item is one rebalance: the sleeves that named no target and the reason
    each gave. A rebalance counts when every name in ``sleeves`` is in the row
    with the warm-up reason: the book was then all cash because of it. A
    rebalance at which a shorter history kept out some sleeves while others
    named a target does not count.
    """
    wanted = set(sleeves)
    return sum(
        1
        for row in inactive
        if wanted and set(row) == wanted and all(reason == WARMUP_REASON for reason in row.values())
    )
