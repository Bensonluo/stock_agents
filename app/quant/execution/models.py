"""Immutable domain models for low-frequency quantitative order management."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from app.quant.data.panel import MarketKind

OrderSide = Literal["buy", "sell"]
OrderStatus = Literal["pending", "approved", "rejected", "filled", "cancelled"]


@dataclass(frozen=True)
class Position:
    """Single-symbol position snapshot inside a portfolio account."""

    symbol: str
    shares: int
    avg_cost: float
    bought_today: int = 0
    last_price: float = 0.0

    @property
    def market_value(self) -> float:
        px = self.last_price if self.last_price > 0 else self.avg_cost
        return float(self.shares * px)

    @property
    def unrealized_pnl(self) -> float:
        if self.shares <= 0 or self.last_price <= 0:
            return 0.0
        return float((self.last_price - self.avg_cost) * self.shares)


@dataclass(frozen=True)
class PortfolioAccount:
    """Immutable snapshot of a paper or live trading portfolio account."""

    account_id: str
    name: str
    market: MarketKind
    initial_cash: float
    cash: float
    peak_equity: float
    kill_switch_active: bool = False
    positions: dict[str, Position] = field(default_factory=dict)

    @property
    def market_value(self) -> float:
        return float(sum(pos.market_value for pos in self.positions.values()))

    @property
    def equity(self) -> float:
        return float(self.cash + self.market_value)

    @property
    def drawdown(self) -> float:
        peak = max(self.peak_equity, self.equity)
        if peak <= 0:
            return 0.0
        return float(max(0.0, (peak - self.equity) / peak))

    def equity_at_prices(self, prices: Mapping[str, float]) -> float:
        total = float(self.cash)
        for sym, pos in self.positions.items():
            px = float(prices.get(sym, pos.last_price if pos.last_price > 0 else pos.avg_cost))
            total += pos.shares * max(px, 0.0)
        return total


@dataclass(frozen=True)
class OrderRequest:
    """Deterministic rebalance order carrying an idempotent ``client_order_id``."""

    client_order_id: str
    rebalance_id: str
    account_id: str
    symbol: str
    side: OrderSide
    shares: int
    reference_price: float
    estimated_notional: float
    reason: str = "rebalance"
    created_at: str = ""


@dataclass(frozen=True)
class BlockedOrder:
    """An order the planner drew and laid aside, with the rule that held it.

    The planner writes one for every order worth less than the minimum trade
    amount, so that a rebalance can state what it did not place. A sale that
    closes a position is placed whatever it is worth and is never written here.
    """

    symbol: str
    side: OrderSide
    shares: int
    notional: float
    reason: str = "min_trade_notional"


@dataclass(frozen=True)
class RiskCheckResult:
    """Outcome of evaluating one ``OrderRequest`` through the pre-trade risk gate."""

    approved: bool
    violations: tuple[str, ...]
    order: OrderRequest


@dataclass(frozen=True)
class FillRecord:
    """Executed trade fill with complete cost and realized PnL audit trail."""

    fill_id: str
    client_order_id: str
    rebalance_id: str
    account_id: str
    symbol: str
    side: OrderSide
    shares: int
    fill_price: float
    gross_value: float
    commission_and_tax: float
    slippage_cost: float
    impact_cost: float
    realized_pnl: float
    filled_at: str


@dataclass(frozen=True)
class NavSnapshot:
    """Daily mark-to-market net asset value snapshot."""

    account_id: str
    as_of: str
    equity: float
    cash: float
    market_value: float
    drawdown: float
    daily_return: float | None
    positions_count: int
    turnover: float = 0.0
