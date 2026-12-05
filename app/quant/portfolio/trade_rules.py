"""The order rules the paper planner and the backtest engine share.

Both turn a target portfolio into orders: ``plan_rebalance`` for a paper
account, ``run_portfolio_backtest`` for a simulation. A rule written down once
here cannot come to read differently on the two paths.

The module imports nothing from ``execution`` or ``backtest``; the two use it,
never the other way round.
"""

from __future__ import annotations

import pandas as pd

# A weight at or under this is no position to hold.
MIN_TARGET_WEIGHT = 1e-9

# A share count within this fraction of a lot boundary reads as on the boundary.
# The weight of a position is its share count turned into a weight; turned back
# into a share count, it lands a rounding step either side of where it came
# from, and the low side would read as one lot short of the position.
LOT_TOLERANCE = 1e-9


def floor_lots(shares: float, lot_size: int) -> int:
    """Round ``shares`` down to a whole number of lots; at or under zero, to zero.

    A count within ``LOT_TOLERANCE`` of a lot boundary, relative to the count,
    reads as on the boundary. A position asked for the weight it already holds
    keeps its lots, whatever the rounding on the way between the two.
    """
    if lot_size <= 0:
        raise ValueError(f"lot_size must be positive, got {lot_size}")
    if shares <= 0:
        return 0
    return int((shares * (1.0 + LOT_TOLERANCE)) // lot_size) * lot_size


def target_lots(weight: float, price: float, equity: float, *, lot_size: int) -> int:
    """The whole lots of ``weight`` of ``equity`` at ``price``, as a share count."""
    if weight <= MIN_TARGET_WEIGHT or price <= 0.0:
        return 0
    return floor_lots(weight * equity / price, lot_size)


def cap_gross(target: pd.Series, max_gross: float) -> pd.Series:
    """Scale ``target`` down to ``max_gross`` when its sum is above it.

    The proportions between the names are kept. A sum left a hair above the cap
    by rounding is not scaled: the comparison carries a tolerance of ``1e-12``.
    """
    gross = float(target.sum())
    if gross > max_gross + 1e-12 and gross > 1e-12:
        return target * (max_gross / gross)
    return target


def left_out_by_minimum(notional: float, min_trade_notional: float, *, closing: bool) -> bool:
    """Whether an order of ``notional`` is held back by ``min_trade_notional``.

    An order that closes a position is not held back: a lot no target asks for
    is sold whatever it is worth.
    """
    return notional < min_trade_notional and not closing
