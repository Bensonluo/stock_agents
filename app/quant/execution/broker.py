"""Pluggable BrokerAdapter protocol and cost-aware PaperBroker implementation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

import numpy as np

from app.backtest.costs import US_STOCK, CostModel
from app.quant.execution.models import FillRecord, OrderRequest

_MAX_IMPACT_RATE = 0.05


@runtime_checkable
class BrokerAdapter(Protocol):
    """Execution adapter seam separating OMS/risk controls from execution venues."""

    def submit_order(
        self,
        order: OrderRequest,
        *,
        market_price: float,
        avg_cost: float = 0.0,
        adv_notional: float | None = None,
        daily_vol: float | None = None,
        filled_at: str | None = None,
    ) -> FillRecord: ...


class PaperBroker:
    """Deterministic paper-trading execution simulator using canonical ``CostModel``."""

    def __init__(
        self,
        *,
        cost_model: CostModel = US_STOCK,
        impact_coeff: float = 0.0,
    ) -> None:
        if impact_coeff < 0:
            raise ValueError(f"impact_coeff must be non-negative, got {impact_coeff}")
        self.cost_model = cost_model
        self.impact_coeff = impact_coeff

    def submit_order(
        self,
        order: OrderRequest,
        *,
        market_price: float,
        avg_cost: float = 0.0,
        adv_notional: float | None = None,
        daily_vol: float | None = None,
        filled_at: str | None = None,
    ) -> FillRecord:
        if market_price <= 0.0 or order.shares <= 0:
            raise ValueError("market_price and order.shares must be positive")

        raw_gross = order.shares * market_price
        imp_rate = 0.0
        if self.impact_coeff > 0.0 and adv_notional is not None and adv_notional > 0.0:
            sigma = daily_vol if (daily_vol is not None and daily_vol > 0.0) else 0.015
            imp_rate = min(
                self.impact_coeff * sigma * float(np.sqrt(raw_gross / adv_notional)),
                _MAX_IMPACT_RATE,
            )

        if order.side == "buy":
            fill_price = self.cost_model.buy_price(market_price) * (1.0 + imp_rate)
            gross_val = order.shares * fill_price
            comm_tax = self.cost_model.buy_cost(gross_val)
            realized_pnl = 0.0
        else:
            fill_price = self.cost_model.sell_price(market_price) * (1.0 - imp_rate)
            gross_val = order.shares * fill_price
            comm_tax = self.cost_model.sell_cost(gross_val)
            realized_pnl = (fill_price - avg_cost) * order.shares - comm_tax

        slippage_cost = raw_gross * self.cost_model.slippage_rate
        impact_cost = raw_gross * imp_rate
        ts = filled_at or datetime.now(UTC).isoformat()

        return FillRecord(
            fill_id=f"fill-{uuid.uuid4().hex[:12]}",
            client_order_id=order.client_order_id,
            rebalance_id=order.rebalance_id,
            account_id=order.account_id,
            symbol=order.symbol,
            side=order.side,
            shares=order.shares,
            fill_price=round(fill_price, 6),
            gross_value=round(gross_val, 4),
            commission_and_tax=round(comm_tax, 4),
            slippage_cost=round(slippage_cost, 4),
            impact_cost=round(impact_cost, 4),
            realized_pnl=round(realized_pnl, 4),
            filled_at=ts,
        )
