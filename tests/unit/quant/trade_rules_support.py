"""Books, panels and readers shared by the trade-rule tests.

``test_trade_rules.py`` covers each rule the paper planner and the backtest
engine share, ``test_engine_trade_rules.py`` the two knobs that put those rules
into a backtest and the reading of what the minimum trade amount kept out, and
``test_paper_backtest_parity.py`` hands both paths the same rules. All three
build the same kind of small book and flat panel.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.backtest.costs import ZERO
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    PortfolioBacktestResult,
    run_portfolio_backtest,
)
from app.quant.data.panel import MarketPanel
from app.quant.execution.models import PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalancePlan

# The one name the books hold, and the CN board lot.
SYMBOL = "600000"
LOT = 100

# The sweep of 1,000 capital levels on which a lost lot was first measured, cut
# to its first 60 levels and the one whose arithmetic was read out by hand.
# Whether a lot is lost depends on rounding, so it takes several levels to see.
HELD_SWEEP = [100_001.11, *(100_000.0 + 0.37 * step for step in range(60))]


def cash_account(cash: float) -> PortfolioAccount:
    """A CN account holding ``cash`` and no position."""
    return PortfolioAccount(
        account_id="desk-1",
        name="Desk",
        market="cn",
        initial_cash=cash,
        cash=cash,
        peak_equity=cash,
    )


def held_account(cash: float, price: float, target: float) -> PortfolioAccount:
    """The book one rebalance built to ``target`` at ``price``, the rest in cash."""
    shares = int(((target * cash) / price) // LOT) * LOT
    return PortfolioAccount(
        account_id="desk-1",
        name="Desk",
        market="cn",
        initial_cash=cash,
        cash=cash - shares * price,
        peak_equity=cash,
        positions={SYMBOL: Position(symbol=SYMBOL, shares=shares, avg_cost=price)},
    )


def flat_cn_panel(prices: dict[str, list[float]], *, volume: float = 1_000_000.0) -> MarketPanel:
    """A CN panel; each name runs along its list of bar prices, open equal to close."""
    dates = pd.bdate_range("2025-01-02", periods=len(next(iter(prices.values()))))
    frames = {
        symbol: pd.DataFrame(
            {"open": path, "high": path, "low": path, "close": path, "volume": volume},
            index=dates,
        )
        for symbol, path in prices.items()
    }
    return MarketPanel.from_symbol_frames(frames, market="cn")


def schedule_frame(panel: MarketPanel, schedule: dict[int, dict[str, float]]) -> pd.DataFrame:
    """``schedule`` (signal bar position -> target weights) as the engine takes it."""
    bars = sorted(schedule)
    return pd.DataFrame(
        [[float(schedule[bar].get(symbol, 0.0)) for symbol in panel.symbols] for bar in bars],
        index=[panel.dates[bar] for bar in bars],
        columns=list(panel.symbols),
    )


def rule_config(cash: float = 100_000.0, **knobs: Any) -> PortfolioBacktestConfig:
    """An engine config with costs and market rules off, so only the rules under test decide.

    ``knobs`` are passed on to the config and override what this function sets.
    """
    return PortfolioBacktestConfig(
        **{
            "initial_cash": cash,
            "cost_model": ZERO,
            "impact_coeff": 0.0,
            "lot_size": LOT,
            "enforce_price_limits": False,
            "max_adv_participation": None,
            **knobs,
        }
    )


def run_schedule(
    panel: MarketPanel, schedule: dict[int, dict[str, float]], config: PortfolioBacktestConfig
) -> tuple[PortfolioBacktestResult, dict[int, list[dict[str, Any]]]]:
    """Backtest ``schedule``; its trades are grouped under the signal bar of their rebalance.

    A rebalance signalled on bar ``t`` trades on bar ``t + 1``; its trades are
    listed under ``t``.
    """
    result = run_portfolio_backtest(panel, schedule_frame(panel, schedule), config=config)
    by_signal_bar: dict[int, list[dict[str, Any]]] = {bar: [] for bar in sorted(schedule)}
    for row in result.trades:
        bar = int(panel.dates.get_loc(pd.Timestamp(row["date"]))) - 1
        by_signal_bar[bar].append(row)
    return result, by_signal_bar


def slate(trades: list[dict[str, Any]]) -> list[tuple[str, str, int]]:
    """(symbol, side, shares) of the engine's trade rows, in a stable order."""
    return sorted((row["symbol"], row["action"], int(row["shares"])) for row in trades)


def blocked(result: PortfolioBacktestResult) -> list[tuple[str, str, int, str]]:
    """(symbol, side, shares, reason) of the orders the engine blocked, in a stable order."""
    rows = (
        (row["symbol"], row["side"], int(row["shares"]), row["reason"])
        for row in result.blocked_orders
    )
    return sorted(rows)


def orders(plan: RebalancePlan) -> list[tuple[str, str, int]]:
    """(side, symbol, shares) of a planned slate, in the order the planner wrote it."""
    return [(order.side, order.symbol, order.shares) for order in plan.orders]
