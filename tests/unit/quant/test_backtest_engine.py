"""Tests for the multi-asset low-frequency portfolio backtest engine and attribution."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.costs import CN_STOCK, US_STOCK, ZERO
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    backtest_multi_strategy,
    run_portfolio_backtest,
)
from app.quant.data.panel import MarketPanel
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy


def _simple_panel(
    prices: dict[str, list[float]],
    *,
    opens: dict[str, list[float]] | None = None,
    volumes: dict[str, list[float]] | None = None,
    market: str = "us",
) -> MarketPanel:
    n = len(next(iter(prices.values())))
    dates = pd.bdate_range("2024-01-02", periods=n)
    frames = {}
    for sym, cls in prices.items():
        c = np.asarray(cls, dtype=float)
        o = np.asarray(opens[sym], dtype=float) if opens and sym in opens else c
        v = (
            np.asarray(volumes[sym], dtype=float)
            if volumes and sym in volumes
            else np.full(n, 1_000_000.0)
        )
        frames[sym] = pd.DataFrame(
            {
                "open": o,
                "high": np.maximum(o, c),
                "low": np.minimum(o, c),
                "close": c,
                "volume": v,
            },
            index=dates,
        )
    return MarketPanel.from_symbol_frames(frames, market=market)  # type: ignore[arg-type]


class TestExecutionTimingAndCosts:
    def test_signal_on_t_executes_at_t_plus_1_open_with_exact_zero_cost_pnl(self):
        # Day 0: close=100 -> signal weight=1.0 on A
        # Day 1: open=110 (overnight jump missed!), close=121 (+10% intraday)
        # Day 2: open=121, close=133.1 (+10%)
        panel = _simple_panel(
            prices={"A": [100.0, 121.0, 133.1]},
            opens={"A": [100.0, 110.0, 121.0]},
        )
        weights = pd.DataFrame({"A": [1.0]}, index=[panel.dates[0]])
        cfg = PortfolioBacktestConfig(
            initial_cash=110_000.0,
            cost_model=ZERO,
            lot_size=1,
            max_adv_participation=None,
        )
        res = run_portfolio_backtest(panel, weights, config=cfg)

        # Day 0 untouched; Day 1 buys exactly 1,000 shares @ 110 -> EOD = 121,000; Day 2 = 133,100
        assert res.equity_curve.iloc[0] == pytest.approx(110_000.0)
        assert res.equity_curve.iloc[1] == pytest.approx(121_000.0)
        assert res.equity_curve.iloc[2] == pytest.approx(133_100.0)
        assert len(res.trades) == 1
        assert res.trades[0]["date"] == panel.dates[1].strftime("%Y-%m-%d")
        assert res.trades[0]["price"] == pytest.approx(110.0)
        assert res.manifest["data_sha256"] == panel.content_hash()

    def test_transaction_costs_and_square_root_market_impact_reduce_terminal_equity(self):
        rng = np.random.default_rng(7)
        n = 60
        dates = pd.bdate_range("2024-01-02", periods=n)
        frames = {}
        for sym in ("A", "B"):
            c = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=n)))
            frames[sym] = pd.DataFrame(
                {
                    "open": c,
                    "high": c * 1.01,
                    "low": c * 0.99,
                    "close": c,
                    "volume": np.full(n, 50_000.0),  # moderate ADV to expose impact
                },
                index=dates,
            )
        panel = MarketPanel.from_symbol_frames(frames, market="us")
        # Alternate full allocation between A and B every 10 bars
        rebal_dates = panel.dates[20::10]
        rows = [
            {"A": 1.0, "B": 0.0} if i % 2 == 0 else {"A": 0.0, "B": 1.0}
            for i in range(len(rebal_dates))
        ]
        weights = pd.DataFrame(rows, index=rebal_dates)

        res_zero = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=500_000.0,
                cost_model=ZERO,
                impact_coeff=0.0,
                max_adv_participation=None,
            ),
        )
        res_cost = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=500_000.0,
                cost_model=US_STOCK,
                impact_coeff=0.0,
                max_adv_participation=None,
            ),
        )
        res_impact = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=500_000.0,
                cost_model=US_STOCK,
                impact_coeff=0.8,
                max_adv_participation=None,
            ),
        )

        assert res_zero.equity_curve.iloc[-1] > res_cost.equity_curve.iloc[-1]
        assert res_cost.equity_curve.iloc[-1] > res_impact.equity_curve.iloc[-1]
        assert res_impact.cost_attribution["total_impact_cost"] > 0.0
        assert res_impact.cost_attribution["total_commission_and_tax"] > 0.0


class TestChinaMicrostructureAndRiskOverlays:
    def test_cn_lot_size_limit_up_limit_down_and_suspension_handling(self):
        # 600000: CN main board (+/-10% limit)
        # Day 0: close=10.0, signal -> buy 100%
        # Day 1: open=11.0, high=11.0, low=11.0, close=11.0 -> locked limit-up! Buy MUST be blocked
        # Day 2: open=10.5, close=10.5 -> normal bar, re-signal buy -> executes in 100-share lots
        # Day 3: volume=0 (suspended!), signal sell -> sell MUST be blocked & NAV preserved
        # Day 4: open=9.45, high=9.45, low=9.45, close=9.45 (-10% locked limit-down!), signal sell -> blocked
        # Day 5: open=9.50, close=9.50 -> normal bar, signal sell -> executes!
        dates = pd.bdate_range("2024-03-01", periods=6)
        df = pd.DataFrame(
            {
                "open": [10.0, 11.0, 10.5, 10.5, 9.45, 9.50],
                "high": [10.0, 11.0, 10.6, 10.5, 9.45, 9.60],
                "low": [10.0, 11.0, 10.4, 10.5, 9.45, 9.40],
                "close": [10.0, 11.0, 10.5, 10.5, 9.45, 9.50],
                "volume": [1e6, 1e6, 1e6, 0.0, 1e6, 1e6],
            },
            index=dates,
        )
        panel = MarketPanel.from_symbol_frames({"600000": df}, market="cn")
        weights = pd.DataFrame(
            {"600000": [1.0, 1.0, 0.0, 0.0, 0.0]},
            index=dates[:5],
        )
        cfg = PortfolioBacktestConfig(
            initial_cash=100_000.0,
            cost_model=CN_STOCK,
            max_adv_participation=None,
        )
        res = run_portfolio_backtest(panel, weights, config=cfg)

        reasons = [b["reason"] for b in res.blocked_orders]
        assert "limit_up" in reasons
        assert "suspended" in reasons
        assert "limit_down" in reasons
        # Executed buy on Day 2 must be an exact multiple of 100 shares
        buys = [t for t in res.trades if t["action"] == "buy"]
        assert len(buys) == 1
        assert buys[0]["shares"] % 100 == 0
        # NAV never collapsed on suspended Day 3
        assert res.equity_curve.iloc[3] > 90_000.0
        # Final sell executed on Day 5
        sells = [t for t in res.trades if t["action"] == "sell"]
        assert len(sells) == 1
        assert sells[0]["date"] == dates[5].strftime("%Y-%m-%d")

    def test_live_drawdown_control_reduces_exposure_after_drawdown(self):
        # Asset rallies to 100, then crashes -20% to 80, then keeps falling to 64
        prices = [100.0, 100.0, 80.0, 80.0, 64.0]
        panel = _simple_panel(prices={"A": prices})
        weights = pd.DataFrame({"A": [1.0, 1.0]}, index=[panel.dates[0], panel.dates[2]])

        res_plain = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=100_000.0,
                cost_model=ZERO,
                lot_size=1,
                max_adv_participation=None,
            ),
        )
        res_dd = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=100_000.0,
                cost_model=ZERO,
                lot_size=1,
                max_adv_participation=None,
                soft_drawdown=0.08,
                hard_drawdown=0.16,
                min_drawdown_exposure=0.20,
            ),
        )
        # After 20% drawdown at day 2, day 3 rebalance de-risks to 20% exposure -> loses much less on day 4
        assert res_dd.weights_history.loc[panel.dates[3], "A"] < 0.30
        assert res_dd.equity_curve.iloc[-1] > res_plain.equity_curve.iloc[-1]

    def test_turnover_deadband_opens_entries_and_closes_exits_on_the_schedule(self):
        # Each name weighs less than the band. The band saves the small resize
        # of a name that is already held; it must not keep an empty book empty,
        # nor keep a name that left the schedule.
        panel = _simple_panel(prices={"A": [100.0] * 4, "B": [100.0] * 4, "C": [100.0] * 4})
        dates = panel.dates
        weights = pd.DataFrame(
            {"A": [0.004, 0.004], "B": [0.004, 0.004], "C": [0.004, 0.0]},
            index=[dates[0], dates[1]],
        )
        res = run_portfolio_backtest(
            panel,
            weights,
            config=PortfolioBacktestConfig(
                initial_cash=1_000_000.0,
                cost_model=ZERO,
                impact_coeff=0.0,
                lot_size=1,
                max_adv_participation=None,
                turnover_deadband=0.01,
            ),
        )

        assert [(t["date"], t["symbol"], t["action"], t["shares"]) for t in res.trades] == [
            (dates[1].strftime("%Y-%m-%d"), "A", "buy", 40),
            (dates[1].strftime("%Y-%m-%d"), "B", "buy", 40),
            (dates[1].strftime("%Y-%m-%d"), "C", "buy", 40),
            (dates[2].strftime("%Y-%m-%d"), "C", "sell", 40),
        ]


class TestMultiStrategyBacktestAndAttribution:
    def test_end_to_end_multi_strategy_backtest_produces_metrics_and_attribution(self):
        rng = np.random.default_rng(123)
        n = 260
        dates = pd.bdate_range("2024-01-02", periods=n)
        symbols = ["S0", "S1", "S2", "S3", "S4", "S5"]
        sectors = {
            "S0": "Tech",
            "S1": "Tech",
            "S2": "Finance",
            "S3": "Health",
            "S4": "Utilities",
            "S5": "Utilities",
        }
        frames = {}
        for i, sym in enumerate(symbols):
            r = rng.normal(0.0005 - 0.0001 * i, 0.011 + 0.002 * i, size=n)
            c = 100.0 * np.exp(np.cumsum(r))
            frames[sym] = pd.DataFrame(
                {
                    "open": c * (1.0 + rng.normal(0.0, 0.001, size=n)),
                    "high": c * 1.01,
                    "low": c * 0.99,
                    "close": c,
                    "volume": np.full(n, 2_000_000.0),
                },
                index=dates,
            )
        bm = pd.Series(4000.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, size=n))), index=dates)
        panel = MarketPanel.from_symbol_frames(frames, market="us", sectors=sectors, benchmark=bm)

        allocator = MultiStrategyAllocator(
            strategies=[
                CrossSectionalFactorStrategy(
                    factor_names=("momentum_6_1", "low_volatility_60d"),
                    top_k=3,
                    weighting="inv_vol",
                    min_history=100,
                ),
                DualMomentumStrategy(lookbacks=(63, 100), top_k=3, target_vol=0.12),
                MeanReversionStrategy(reversion_window=15, trend_window=80),
                DefensiveRiskStrategy(cov_window=80, method="hrp", target_vol=0.10),
            ],
            method="risk_parity",
            regime_tilts=True,
            target_vol=0.12,
            max_single_weight=0.35,
        )

        res = backtest_multi_strategy(
            panel,
            allocator,
            rebalance_freq="monthly",
            config=PortfolioBacktestConfig(initial_cash=1_000_000.0, cost_model=US_STOCK),
        )

        assert len(res.equity_curve) == n
        assert res.metrics["sharpe"] is not None
        assert res.metrics["max_drawdown"] >= 0.0
        assert res.metrics["excess_vs_benchmark"] is not None
        assert res.sleeve_attribution is not None
        assert len(res.sleeve_attribution["sleeves"]) == 4
        assert res.sleeve_attribution["diversification_ratio"] is not None
        assert res.sleeve_attribution["diversification_ratio"] >= 0.95
