"""Tests for the lot-fit readout: what whole lots do to a target portfolio, as the
backtest engine and the research response report it."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.costs import ZERO
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    backtest_multi_strategy,
    run_portfolio_backtest,
)
from app.quant.data.panel import MarketPanel
from app.quant.portfolio.lot_fit import FIT_SHARE, capital_for_share, lot_fit, lot_fit_summary
from app.quant.service import run_backtest_on_panel
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.base import StrategySignal

SUMMARY_KEYS = {
    "rebalances",
    "idle_rebalances",
    "first_target_date",
    "avg_target_names",
    "avg_below_lot_names",
    "avg_below_lot_weight",
    "avg_below_min_names",
    "avg_below_min_weight",
    "capital_fit_share_max",
    "fit_share",
    "last",
}
LAST_KEYS = {
    "date",
    "target_names",
    "target_gross",
    "below_lot_names",
    "below_lot_weight",
    "capital_full_fit",
    "capital_fit_share",
    "min_trade_notional",
    "below_min_names",
    "below_min_weight",
}


class TestLotFit:
    def test_counts_target_names_whose_notional_cannot_buy_one_lot(self):
        # Equity 100,000 with lots of 100 shares. A weighs 10 %: its 10,000 buys
        # exactly one lot of a 100 stock. B weighs 0.2 %: its 200 cannot buy a
        # lot of a 1,500 stock, which costs 150,000. C carries no weight and D
        # has no price, so neither is a target name.
        target = pd.Series({"A": 0.10, "B": 0.002, "C": 0.0, "D": 0.05})
        prices = pd.Series({"A": 100.0, "B": 1500.0, "C": 100.0})

        fit = lot_fit(target, prices, 100_000.0, lot_size=100)

        assert fit.target_names == 2
        assert fit.target_gross == pytest.approx(0.102)
        assert fit.below_lot_names == 1
        assert fit.below_lot_weight == pytest.approx(0.002)
        # A is held from an equity of 10,000 / 0.10; B from 150,000 / 0.002
        assert fit.capital_full_fit == pytest.approx(75_000_000.0)
        # A alone carries 98 % of the target weight, so A sets this figure too
        assert fit.capital_fit_share == pytest.approx(100_000.0)

    def test_an_affordable_target_reports_nothing_below_one_lot(self):
        target = pd.Series({"A": 0.50, "B": 0.25})

        fit = lot_fit(target, {"A": 10.0, "B": 20.0}, 1_000_000.0, lot_size=100)

        assert fit.target_names == 2
        assert fit.below_lot_names == 0
        assert fit.below_lot_weight == pytest.approx(0.0)
        assert fit.capital_full_fit == pytest.approx(8_000.0)
        assert fit.capital_fit_share == pytest.approx(8_000.0)

    def test_an_empty_target_or_no_equity_reads_as_zero(self):
        prices = {"A": 10.0}

        for target, equity in ((pd.Series(dtype=float), 100_000.0), (pd.Series({"A": 0.1}), 0.0)):
            fit = lot_fit(target, prices, equity, lot_size=100)

            assert fit == lot_fit(pd.Series(dtype=float), prices, 1.0, lot_size=100)
            assert fit.target_names == 0
            assert fit.below_lot_weight == pytest.approx(0.0)
            assert fit.capital_full_fit == pytest.approx(0.0)

    def test_a_negative_weight_is_not_a_target_name(self):
        fit = lot_fit(pd.Series({"A": -0.2, "B": 0.3}), {"A": 10.0, "B": 10.0}, 1e6, lot_size=100)

        assert fit.target_names == 1
        assert fit.target_gross == pytest.approx(0.3)

    def test_a_lot_size_that_is_not_positive_is_refused(self):
        with pytest.raises(ValueError, match="lot_size must be positive"):
            lot_fit(pd.Series({"A": 0.5}), {"A": 10.0}, 1e6, lot_size=0)

    def test_a_name_without_a_price_is_not_a_target_name_whatever_the_engine_passes(self):
        # The engine passes a missing price as zero; the research panel leaves it out.
        target = pd.Series({"A": 0.10, "B": 0.10, "C": 0.10})
        prices = pd.Series({"A": 100.0, "B": 0.0})

        fit = lot_fit(target, prices, 1_000_000.0, lot_size=100)

        assert fit.target_names == 1
        assert fit.target_gross == pytest.approx(0.10)

    def test_the_equity_named_makes_95_percent_of_the_weight_affordable(self):
        # A carries 92 % of the weight and is affordable here. The figure the readout
        # names is the one that makes B, the last 8 %, affordable too.
        target = pd.Series({"A": 0.92, "B": 0.08})
        prices = {"A": 100.0, "B": 10_000.0}

        fit = lot_fit(target, prices, 1_000_000.0, lot_size=100)

        assert fit.below_lot_names == 1
        assert fit.capital_fit_share == pytest.approx(12_500_000.0)


class TestCapitalForShare:
    def test_names_the_equity_at_which_the_share_of_weight_becomes_affordable(self):
        # Three names of a third each are first affordable at 100k, 300k, 900k.
        weights = np.full(3, 1.0 / 3.0)
        needed = np.array([300_000.0, 100_000.0, 900_000.0])

        assert capital_for_share(weights, needed, 0.5) == pytest.approx(300_000.0)
        assert capital_for_share(weights, needed, FIT_SHARE) == pytest.approx(900_000.0)
        assert capital_for_share(weights, needed, 1.0) == pytest.approx(900_000.0)
        assert capital_for_share(weights, needed, 0.3) == pytest.approx(100_000.0)

    def test_no_weight_needs_no_equity(self):
        assert capital_for_share(np.zeros(3), np.ones(3), FIT_SHARE) == pytest.approx(0.0)
        assert capital_for_share(np.zeros(0), np.zeros(0), FIT_SHARE) == pytest.approx(0.0)

    def test_a_share_that_rounding_leaves_a_hair_short_is_reached(self):
        # In binary floating point 0.7 + 0.1 lands a hair under 0.8: two names do
        # hold 80 % of the weight, and the third is not made affordable for it.
        weights = np.array([0.7, 0.1, 0.2])
        needed = np.array([100.0, 200.0, 300.0])

        assert capital_for_share(weights, needed, 0.8) == pytest.approx(200.0)

    def test_a_weight_a_hair_short_of_the_share_still_reaches_it(self):
        # The first name holds 49.9999999999 % of the weight, a hair short of half.
        # Within the tolerance that is half, so it reaches the share on its own.
        weights = np.array([0.499999999999, 0.500000000001])
        needed = np.array([100.0, 200.0])

        assert capital_for_share(weights, needed, 0.5) == pytest.approx(100.0)


class TestLotFitSummary:
    def test_averages_the_rebalances_with_a_target_and_counts_the_all_cash_rows(self):
        idle = lot_fit(pd.Series(dtype=float), {}, 100_000.0, lot_size=100)
        wide = lot_fit(
            pd.Series({"A": 0.20, "B": 0.05}), {"A": 100.0, "B": 100.0}, 1e5, lot_size=100
        )
        narrow = lot_fit(
            pd.Series({"A": 0.50, "B": 0.50}), {"A": 100.0, "B": 100.0}, 1e5, lot_size=100
        )

        summary = lot_fit_summary(
            [("2025-01-02", idle), ("2025-02-03", wide), ("2025-03-03", narrow)]
        )

        assert set(summary) == SUMMARY_KEYS
        assert summary["rebalances"] == 3
        assert summary["idle_rebalances"] == 1
        assert summary["first_target_date"] == "2025-02-03"
        assert summary["avg_target_names"] == pytest.approx(2.0)
        assert summary["avg_below_lot_names"] == pytest.approx(0.5)
        # B's 5 % was below one lot in one of the two rebalances with a target
        assert summary["avg_below_lot_weight"] == pytest.approx(0.025)
        assert summary["capital_fit_share_max"] == pytest.approx(200_000.0)
        # Stated on the wire as the share the capital figure makes affordable
        assert summary["fit_share"] == pytest.approx(0.95)
        assert set(summary["last"]) == LAST_KEYS
        assert summary["last"]["date"] == "2025-03-03"
        assert summary["last"]["below_lot_names"] == 0

    def test_a_run_without_any_target_reads_as_zero(self):
        idle = lot_fit(pd.Series(dtype=float), {}, 100_000.0, lot_size=100)

        summary = lot_fit_summary([("2025-01-02", idle)])

        assert summary["rebalances"] == 1
        assert summary["idle_rebalances"] == 1
        assert summary["first_target_date"] is None
        assert summary["avg_target_names"] == pytest.approx(0.0)
        assert summary["capital_fit_share_max"] == pytest.approx(0.0)
        assert summary["last"] is None


def _flat_panel(bars: int, *, price: float = 100.0) -> MarketPanel:
    dates = pd.bdate_range("2025-01-02", periods=bars)
    frames = {
        sym: pd.DataFrame(
            {
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 1_000_000.0,
            },
            index=dates,
        )
        for sym in ("A", "B", "C")
    }
    return MarketPanel.from_symbol_frames(frames, market="us")


class TestEngineLotFit:
    def test_result_reports_what_lots_kept_out_and_which_rows_targeted_cash(self):
        # Equity 100,000, lots of 100 shares at a price of 100: one lot is 10 %.
        # The first row targets cash only. The second wants B at 5 %, which is
        # below one lot. The third can hold both names.
        panel = _flat_panel(6)
        dates = panel.dates
        schedule = pd.DataFrame(
            {"A": [0.0, 0.20, 0.50], "B": [0.0, 0.05, 0.50], "C": [0.0, 0.0, 0.0]},
            index=[dates[0], dates[1], dates[2]],
        )
        config = PortfolioBacktestConfig(
            initial_cash=100_000.0,
            cost_model=ZERO,
            impact_coeff=0.0,
            lot_size=100,
            max_adv_participation=None,
        )

        result = run_portfolio_backtest(panel, schedule, config)

        summary = result.lot_fit
        assert set(summary) == SUMMARY_KEYS
        assert summary["rebalances"] == 3
        assert summary["idle_rebalances"] == 1
        # A row signalled on bar t is executed on bar t + 1, and dated there
        assert summary["first_target_date"] == dates[2].strftime("%Y-%m-%d")
        assert summary["avg_target_names"] == pytest.approx(2.0)
        assert summary["avg_below_lot_names"] == pytest.approx(0.5)
        assert summary["avg_below_lot_weight"] == pytest.approx(0.025)
        assert summary["capital_fit_share_max"] == pytest.approx(200_000.0)
        assert summary["last"]["date"] == dates[3].strftime("%Y-%m-%d")
        assert summary["last"]["below_lot_names"] == 0

    def test_readout_measures_the_target_a_rebalance_executes_after_the_deadband(self):
        # One lot of A costs 30 % of the equity. The second row lowers A to 29.9 %,
        # below one lot; the deadband keeps the position at its held 30 %, so the
        # target executed still affords the lot, and the readout names none as below.
        panel = _flat_panel(6, price=300.0)
        dates = panel.dates
        schedule = pd.DataFrame(
            {"A": [0.30, 0.299], "B": [0.0, 0.0], "C": [0.0, 0.0]},
            index=[dates[0], dates[1]],
        )
        config = PortfolioBacktestConfig(
            initial_cash=100_000.0,
            cost_model=ZERO,
            impact_coeff=0.0,
            lot_size=100,
            max_adv_participation=None,
            turnover_deadband=0.01,
        )

        result = run_portfolio_backtest(panel, schedule, config)

        summary = result.lot_fit
        assert summary["rebalances"] == 2
        assert summary["last"]["date"] == dates[2].strftime("%Y-%m-%d")
        assert summary["last"]["below_lot_names"] == 0
        assert summary["avg_below_lot_weight"] == pytest.approx(0.0)

    def test_multi_strategy_result_carries_the_readout(self):
        class _TwoNames:
            name = "two_names"
            family = "defensive"
            min_history = 1

            def generate_weights(
                self, panel: MarketPanel, *, current_weights: pd.Series | None = None
            ) -> StrategySignal:
                weights = pd.Series(0.0, index=panel.symbols)
                weights[["A", "B"]] = 0.5
                return StrategySignal(
                    strategy_name=self.name,
                    as_of=panel.dates[-1],
                    target_weights=weights,
                    scores=None,
                    metadata={},
                )

        panel = _flat_panel(80)
        allocator = MultiStrategyAllocator(
            strategies=[_TwoNames()],
            method="static",
            static_weights={"two_names": 1.0},
            regime_tilts=False,
            target_vol=None,
            max_single_weight=0.50,
            max_sector_weight=None,
        )
        config = PortfolioBacktestConfig(
            initial_cash=1_000_000.0,
            cost_model=ZERO,
            impact_coeff=0.0,
            lot_size=100,
            max_adv_participation=None,
        )

        result = backtest_multi_strategy(panel, allocator, rebalance_freq="monthly", config=config)

        assert set(result.lot_fit) == SUMMARY_KEYS
        assert result.lot_fit["rebalances"] >= 1
        assert result.lot_fit["idle_rebalances"] == 0
        assert result.lot_fit["avg_below_lot_names"] == pytest.approx(0.0)
        assert result.lot_fit["last"]["target_names"] == 2


class TestResearchResponseLotFit:
    def test_backtest_response_carries_the_readout(self):
        rng = np.random.default_rng(11)
        n = 280
        dates = pd.bdate_range("2024-01-02", periods=n)
        frames = {}
        for idx, sym in enumerate(["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]):
            close = 100.0 * np.exp(np.cumsum(rng.normal(0.0004, 0.012 + 0.002 * idx, size=n)))
            frames[sym] = pd.DataFrame(
                {
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": np.full(n, 2_000_000.0),
                },
                index=dates,
            )
        benchmark = pd.Series(np.linspace(3000.0, 4200.0, n), index=dates, name="benchmark")
        panel = MarketPanel.from_symbol_frames(frames, market="us", benchmark=benchmark)

        response = run_backtest_on_panel(
            panel,
            strategy_ids=["dual_momentum", "mean_reversion", "defensive"],
            initial_cash=200_000.0,
        )

        # The strategies name no target while their history is short: the count
        # of those all-cash rebalances is stated beside the readout
        assert set(response["lot_fit"]) == SUMMARY_KEYS | {"warmup_rebalances"}
        assert response["lot_fit"]["rebalances"] >= 1
        # Counted on signal dates; the idle count on executed rebalances, so the
        # warm-up count may run one ahead when the last rebalance has no next bar
        assert response["lot_fit"]["idle_rebalances"] <= response["lot_fit"]["warmup_rebalances"]
        assert (
            response["lot_fit"]["warmup_rebalances"] <= response["lot_fit"]["idle_rebalances"] + 1
        )
        assert response["lot_fit"]["avg_below_lot_names"] >= 0.0
        assert response["lot_fit"]["last"] is not None
        assert set(response["lot_fit"]["last"]) == LAST_KEYS
        assert isinstance(response["lot_fit"]["first_target_date"], (str, type(None)))
