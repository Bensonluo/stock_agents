"""Deterministic target-weight to order-slate rebalancer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd

from app.quant.execution.models import OrderRequest, PortfolioAccount
from app.quant.portfolio.lot_fit import LotFit, lot_fit
from app.quant.portfolio.risk_overlay import apply_turnover_deadband
from app.quant.portfolio.trade_rules import (
    cap_gross,
    floor_lots,
    left_out_by_minimum,
    target_lots,
)


@dataclass(frozen=True)
class RebalanceConfig:
    """Operational rules controlling rebalance order generation.

    ``lot_size=None`` (the default) resolves to the account market's board lot — 100
    shares for CN A-shares, 1 elsewhere — so supplying a config for one knob never
    silently drops the lot rule.

    ``turnover_deadband`` keeps a position that is held and stays in the target at
    its current weight when its target moved by less than the band. A name that
    enters or leaves the target is always traded; ``lot_size`` and
    ``min_trade_notional`` then decide which of those trades reach the market.
    """

    lot_size: int | None = None
    min_trade_notional: float = 500.0
    turnover_deadband: float = 0.005
    cash_buffer_pct: float = 0.01

    def __post_init__(self) -> None:
        if self.lot_size is not None and self.lot_size <= 0:
            raise ValueError(f"lot_size must be positive, got {self.lot_size}")
        if self.min_trade_notional < 0:
            raise ValueError("min_trade_notional must be non-negative")
        if not (0.0 <= self.cash_buffer_pct < 1.0):
            raise ValueError("cash_buffer_pct must be in [0, 1)")


@dataclass(frozen=True)
class RebalancePlan:
    """An order slate, with the reading of what whole lots keep out of it.

    ``lot_fit`` measures the target the slate was planned from: after the cash
    buffer and the deadband were applied to it, at ``equity``, under lots of
    ``lot_size`` shares and the minimum trade amount the slate is held to. It is
    ``None`` when nothing was measured — the account has no equity, or the
    target named positions and none of them had a price. A target of cash alone
    is measured, and reads as no target name.
    """

    orders: list[OrderRequest]
    lot_fit: LotFit | None
    lot_size: int
    equity: float


def _planned_target_lot_fit(
    aligned_target: pd.Series,
    prices: Mapping[str, float],
    equity: float,
    *,
    lot_size: int,
    min_trade_notional: float,
) -> LotFit | None:
    """Measure the target the slate is planned from, unless there is nothing to read.

    ``lot_fit`` returns an empty reading both for a target of cash alone and for
    a target none of whose names has a price. The second is not a target of cash
    alone, so it gets no reading rather than one that would say it is.
    """
    fit = lot_fit(
        aligned_target, prices, equity, lot_size=lot_size, min_trade_notional=min_trade_notional
    )
    if fit.target_names == 0 and bool((aligned_target > 0.0).any()):
        return None
    return fit


def plan_rebalance(
    account: PortfolioAccount,
    target_weights: pd.Series | Mapping[str, float],
    prices: Mapping[str, float],
    *,
    rebalance_id: str,
    config: RebalanceConfig | None = None,
    as_of: str | None = None,
) -> RebalancePlan:
    """Convert target portfolio weights into a sells-first order slate and its lot fit.

    The slate is deterministic. It assigns stable idempotency keys
    ``{rebalance_id}:{side}:{symbol}``, so re-running the same rebalance never
    double-submits orders.
    """
    cfg = config or RebalanceConfig()
    lot_size = cfg.lot_size if cfg.lot_size is not None else (100 if account.market == "cn" else 1)
    equity = account.equity_at_prices(prices)
    if equity <= 0.0:
        return RebalancePlan(orders=[], lot_fit=None, lot_size=lot_size, equity=equity)

    target_ser = pd.Series(target_weights, dtype=float).clip(lower=0.0)
    all_syms = sorted(set(target_ser.index.astype(str)) | set(account.positions.keys()))

    cur_weights_dict: dict[str, float] = {}
    for sym in all_syms:
        pos = account.positions.get(sym)
        if pos is None or pos.shares <= 0:
            cur_weights_dict[sym] = 0.0
        else:
            px = float(prices.get(sym, pos.last_price if pos.last_price > 0 else pos.avg_cost))
            cur_weights_dict[sym] = (pos.shares * max(px, 0.0)) / equity
    cur_weights = pd.Series(cur_weights_dict, dtype=float)
    aligned_target = target_ser.reindex(all_syms).fillna(0.0)

    max_invested = 1.0 - cfg.cash_buffer_pct
    aligned_target = cap_gross(aligned_target, max_invested)

    if cfg.turnover_deadband > 0.0:
        aligned_target = apply_turnover_deadband(
            aligned_target,
            cur_weights,
            threshold=cfg.turnover_deadband,
            max_gross=max_invested,
        )

    fit = _planned_target_lot_fit(
        aligned_target, prices, equity, lot_size=lot_size, min_trade_notional=cfg.min_trade_notional
    )
    ts = as_of or datetime.now(UTC).isoformat()
    sells: list[OrderRequest] = []
    buys: list[OrderRequest] = []

    for sym in all_syms:
        px = float(prices.get(sym, 0.0))
        if px <= 0.0:
            continue
        cur_shares = account.positions[sym].shares if sym in account.positions else 0
        tw = float(aligned_target.get(sym, 0.0))
        desired_shares = target_lots(tw, px, equity, lot_size=lot_size)

        delta = desired_shares - cur_shares
        if delta == 0:
            continue

        side = "buy" if delta > 0 else "sell"
        qty = abs(delta)
        if side == "buy" or desired_shares > 0:
            # Partial trims stay lot-aligned; full liquidations may clear odd lots
            qty = floor_lots(qty, lot_size)
        if qty <= 0:
            continue

        notional = qty * px
        if left_out_by_minimum(
            notional, cfg.min_trade_notional, closing=(side == "sell" and desired_shares == 0)
        ):
            continue

        req = OrderRequest(
            client_order_id=f"{rebalance_id}:{side}:{sym}",
            rebalance_id=rebalance_id,
            account_id=account.account_id,
            symbol=sym,
            side=side,
            shares=qty,
            reference_price=px,
            estimated_notional=round(notional, 4),
            reason="rebalance",
            created_at=ts,
        )
        if side == "sell":
            sells.append(req)
        else:
            buys.append(req)

    return RebalancePlan(orders=sells + buys, lot_fit=fit, lot_size=lot_size, equity=equity)


def plan_rebalance_orders(
    account: PortfolioAccount,
    target_weights: pd.Series | Mapping[str, float],
    prices: Mapping[str, float],
    *,
    rebalance_id: str,
    config: RebalanceConfig | None = None,
    as_of: str | None = None,
) -> list[OrderRequest]:
    """The order slate of :func:`plan_rebalance`, on its own."""
    return plan_rebalance(
        account,
        target_weights,
        prices,
        rebalance_id=rebalance_id,
        config=config,
        as_of=as_of,
    ).orders
