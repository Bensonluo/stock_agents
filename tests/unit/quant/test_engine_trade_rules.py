"""The two knobs that put a paper desk's order rules into a backtest.

A paper account trades under rules a backtest request could not ask for: orders
smaller than ``min_trade_notional`` are not sent, and a share of the equity is
held back as cash under ``cash_buffer_pct``. The backtest engine now takes both,
and its lot-fit reading says what the minimum kept out.

The rules themselves are covered in ``test_trade_rules.py``; that the paper
planner and the engine then trade the same orders, in
``test_paper_backtest_parity.py``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance
from app.quant.portfolio.lot_fit import LotFit, lot_fit, lot_fit_summary
from tests.unit.quant.trade_rules_support import (
    HELD_SWEEP,
    SYMBOL,
    blocked,
    cash_account,
    flat_cn_panel,
    held_account,
    orders,
    rule_config,
    run_schedule,
    slate,
)

# The minimum a paper order meets by default.
MINIMUM = 500.0
PRICES = {"A": 1.0, "B": 10.0, "C": 2.0, "D": 5.0, "E": 1500.0}
TARGET = {"A": 0.003, "B": 0.02, "C": 0.005, "D": 0.005, "E": 0.002}
IDLE = LotFit(0, 0.0, 0, 0.0, 0.0, 0.0)


class TestMinimumReading:
    """The lot-fit reading names what the minimum trade amount keeps out."""

    def test_counts_the_names_whose_lots_are_worth_less_than_the_minimum(self):
        # At 100,000. A's target notional is 300: three lots worth 100 each.
        # C's is 500, which buys two lots of 200. D's is 500 and buys one lot
        # worth exactly 500. E's is 200, less than its lot of 150,000.
        fit = lot_fit(TARGET, PRICES, 100_000.0, lot_size=100, min_trade_notional=MINIMUM)

        assert fit.target_names == 5
        assert fit.min_trade_notional == MINIMUM
        assert fit.below_lot_names == 1
        assert fit.below_lot_weight == pytest.approx(0.002)
        assert fit.below_min_names == 2
        assert fit.below_min_weight == pytest.approx(0.008)
        # Every target name is held, below its lot, or below the minimum.
        assert fit.below_lot_names + fit.below_min_names == 3
        assert fit.below_lot_weight + fit.below_min_weight == pytest.approx(0.01)

    def test_no_minimum_leaves_no_name_below_one(self):
        fit = lot_fit(TARGET, PRICES, 100_000.0, lot_size=100)

        assert fit.min_trade_notional == 0.0
        assert (fit.below_min_names, fit.below_min_weight) == (0, 0.0)

    @pytest.mark.parametrize(("target", "equity"), [({}, 100_000.0), (TARGET, 0.0)])
    def test_an_empty_reading_carries_the_minimum_it_was_taken_under(self, target, equity):
        fit = lot_fit(target, PRICES, equity, lot_size=100, min_trade_notional=MINIMUM)

        assert fit == LotFit(0, 0.0, 0, 0.0, 0.0, 0.0, min_trade_notional=MINIMUM)

    @pytest.mark.parametrize("minimum", [-1.0, -0.01])
    def test_refuses_a_negative_minimum(self, minimum):
        with pytest.raises(ValueError, match="min_trade_notional must be non-negative"):
            lot_fit(TARGET, PRICES, 100_000.0, lot_size=100, min_trade_notional=minimum)

    def test_the_summary_averages_over_the_rebalances_that_had_a_target(self):
        # A's target notional is 300 at 100,000 and 30,000 at 1,000,000.
        small = lot_fit(
            {"A": 0.003, "B": 0.02}, PRICES, 100_000.0, lot_size=100, min_trade_notional=MINIMUM
        )
        large = lot_fit(
            {"A": 0.03, "B": 0.2}, PRICES, 1_000_000.0, lot_size=100, min_trade_notional=MINIMUM
        )
        assert (small.below_min_names, large.below_min_names) == (1, 0)

        summary = lot_fit_summary(
            [("2025-01-03", IDLE), ("2025-02-03", small), ("2025-03-03", large)]
        )

        assert summary["rebalances"] == 3
        assert summary["idle_rebalances"] == 1
        assert summary["first_target_date"] == "2025-02-03"
        assert summary["avg_below_min_names"] == 0.5
        assert summary["avg_below_min_weight"] == pytest.approx(0.0015)
        assert summary["last"]["min_trade_notional"] == MINIMUM
        assert summary["last"]["below_min_names"] == 0

    def test_a_summary_without_a_target_reads_zeros(self):
        summary = lot_fit_summary([("2025-01-03", IDLE)])

        assert (summary["avg_below_min_names"], summary["avg_below_min_weight"]) == (0.0, 0.0)
        assert summary["last"] is None

    def test_the_reading_and_the_slate_leave_out_the_same_names(self):
        # 25 books of 40 names at whatever weights, prices and equity the seed
        # draws: a target name is either below its lot, below the minimum, or
        # bought.
        rng = np.random.default_rng(23)
        names = [f"S{index:02d}" for index in range(40)]
        left_out = 0

        for _ in range(25):
            weights = rng.dirichlet(np.ones(40))
            drawn = np.exp(rng.uniform(np.log(2.0), np.log(80.0), 40))
            target = dict(zip(names, (float(w) for w in weights), strict=True))
            prices = dict(zip(names, (float(p) for p in drawn), strict=True))
            plan = plan_rebalance(
                cash_account(float(rng.uniform(50_000.0, 400_000.0))),
                target,
                prices,
                rebalance_id="r",
                config=RebalanceConfig(
                    lot_size=100,
                    min_trade_notional=MINIMUM,
                    turnover_deadband=0.0,
                    cash_buffer_pct=0.0,
                    fit_target_to_capital=False,
                ),
            )

            assert plan.lot_fit is not None
            reading = plan.lot_fit
            assert reading.below_lot_names + reading.below_min_names + len(plan.orders) == (
                reading.target_names
            )
            assert all(order.estimated_notional >= MINIMUM for order in plan.orders)
            left_out += reading.below_min_names

        assert left_out > 0

    def test_the_reading_takes_no_lot_off_a_position_the_deadband_keeps(self):
        # The weight of a kept position, read under a minimum half a lot under
        # what the position is worth: the name reads as below the minimum as
        # soon as the reading rounds a lot off it. 13 of the 60 capital levels
        # of the sweep lost the lot before the reading carried the tolerance.
        prices = {SYMBOL: 50.0}
        misread_at: list[float] = []

        for cash in HELD_SWEEP:
            account = held_account(cash, 50.0, 0.6)
            held = account.positions[SYMBOL].shares
            equity = account.equity_at_prices(prices)
            kept_weight = pd.Series({SYMBOL: (held * 50.0) / equity})

            fit = lot_fit(
                kept_weight,
                prices,
                equity,
                lot_size=100,
                min_trade_notional=(held - 50) * 50.0,
            )
            if fit.below_min_names:
                misread_at.append(cash)

        assert misread_at == []


class TestPlannerReading:
    """The paper planner's reading states the minimum its slate was held to."""

    def test_the_slate_and_its_reading_agree_on_what_the_minimum_left_out(self):
        plan = plan_rebalance(
            cash_account(100_000.0),
            {"A": 0.003, "B": 0.02},
            {"A": 1.0, "B": 10.0},
            rebalance_id="r",
            config=RebalanceConfig(min_trade_notional=MINIMUM, fit_target_to_capital=False),
        )

        assert orders(plan) == [("buy", "B", 200)]
        assert plan.lot_fit is not None
        assert plan.lot_fit.min_trade_notional == MINIMUM
        assert plan.lot_fit.below_min_names == 1
        assert plan.lot_fit.below_min_weight == pytest.approx(0.003)

    def test_the_desk_minimum_is_read_back_by_the_slate_it_held_to(self):
        # 300 of a name at 1.0 is three lots, worth less than the 500 a paper
        # order meets by default. The fit is off on both plans, so the minimum
        # is the only rule that differs between them.
        with_default = plan_rebalance(
            cash_account(100_000.0),
            {"A": 0.003},
            {"A": 1.0},
            rebalance_id="r",
            config=RebalanceConfig(fit_target_to_capital=False),
        )
        without_minimum = plan_rebalance(
            cash_account(100_000.0),
            {"A": 0.003},
            {"A": 1.0},
            rebalance_id="r",
            config=RebalanceConfig(min_trade_notional=0.0, fit_target_to_capital=False),
        )

        assert RebalanceConfig().min_trade_notional == MINIMUM
        assert orders(with_default) == []
        assert with_default.lot_fit is not None
        assert (with_default.lot_fit.min_trade_notional, with_default.lot_fit.below_min_names) == (
            MINIMUM,
            1,
        )
        assert orders(without_minimum) == [("buy", "A", 300)]
        assert without_minimum.lot_fit is not None
        assert without_minimum.lot_fit.below_min_names == 0

    def test_the_reading_is_taken_after_the_cash_buffer(self):
        # Half the equity held back as cash leaves 499.5 for the name: four
        # lots, worth less than the minimum.
        with_buffer = plan_rebalance(
            cash_account(999.0),
            {"A": 1.0},
            {"A": 1.0},
            rebalance_id="r",
            config=RebalanceConfig(cash_buffer_pct=0.5, fit_target_to_capital=False),
        )
        without_buffer = plan_rebalance(
            cash_account(999.0),
            {"A": 1.0},
            {"A": 1.0},
            rebalance_id="r",
            config=RebalanceConfig(cash_buffer_pct=0.0, fit_target_to_capital=False),
        )

        assert orders(with_buffer) == []
        assert with_buffer.lot_fit is not None
        assert with_buffer.lot_fit.below_min_names == 1
        assert orders(without_buffer) == [("buy", "A", 900)]


class TestEngineMinimumTradeAmount:
    FLAT = {"600000": [2.0, 2.0], "600036": [10.0, 10.0], "000858": [50.0, 50.0]}
    TARGET = {0: {"600000": 0.004, "600036": 0.02, "000858": 0.004}}

    def test_holds_back_an_order_worth_less_than_the_minimum_and_says_so(self):
        # 400 asked of each of three names at 100,000. The name at 2.0 is 200
        # shares, which the minimum holds back. The name at 50.0 is 8 shares,
        # which is no lot at all. The name at 10.0 is 200 shares and is bought.
        result, by_signal_bar = run_schedule(
            flat_cn_panel(self.FLAT), self.TARGET, rule_config(min_trade_notional=MINIMUM)
        )

        assert slate(by_signal_bar[0]) == [("600036", "buy", 200)]
        assert blocked(result) == [("600000", "buy", 200, "min_trade_notional")]
        assert result.metrics["blocked_order_count"] == 1
        reading = result.lot_fit["last"]
        assert reading["min_trade_notional"] == MINIMUM
        assert (reading["below_lot_names"], reading["below_min_names"]) == (1, 1)
        assert result.lot_fit["avg_below_min_names"] == pytest.approx(1.0)

    def test_no_minimum_trades_every_lot(self):
        result, by_signal_bar = run_schedule(flat_cn_panel(self.FLAT), self.TARGET, rule_config())

        assert slate(by_signal_bar[0]) == [("600000", "buy", 200), ("600036", "buy", 200)]
        assert blocked(result) == []
        reading = result.lot_fit["last"]
        assert (reading["min_trade_notional"], reading["below_min_names"]) == (0.0, 0)

    def test_a_sale_that_closes_the_position_trades_under_the_minimum(self):
        # One lot bought at 5.0 and then left by the target at 4.45: 445, which
        # is under the minimum, but a lot no target asks for is not kept back.
        panel = flat_cn_panel({"600276": [5.0, 5.0, 4.45]})
        schedule = {0: {"600276": 0.006}, 1: {"600276": 0.0}}

        result, by_signal_bar = run_schedule(
            panel, schedule, rule_config(min_trade_notional=MINIMUM)
        )

        assert slate(by_signal_bar[0]) == [("600276", "buy", 100)]
        assert slate(by_signal_bar[1]) == [("600276", "sell", 100)]
        assert blocked(result) == []

    def test_a_trim_worth_less_than_the_minimum_is_held_and_said(self):
        # 300 shares bought at 2.0; the target then asks for 200. The 100 shares
        # off are worth 190 at 1.9, so the trim waits for a later rebalance.
        panel = flat_cn_panel({"600900": [2.0, 2.0, 1.9]})
        schedule = {0: {"600900": 0.006}, 1: {"600900": 0.0044}}

        result, by_signal_bar = run_schedule(
            panel, schedule, rule_config(min_trade_notional=MINIMUM)
        )

        assert slate(by_signal_bar[0]) == [("600900", "buy", 300)]
        assert slate(by_signal_bar[1]) == []
        assert blocked(result) == [("600900", "sell", 100, "min_trade_notional")]

    def test_the_liquidity_cap_is_applied_before_the_minimum(self):
        # 1,000 of a name traded a day allows 200 at the 10 % cap: one lot of
        # 100 shares. The cap blocks the other 400 shares, the minimum the lot.
        panel = flat_cn_panel({"600000": [2.0] * 8}, volume=1_000.0)
        schedule = {6: {"600000": 0.01}}

        result, by_signal_bar = run_schedule(
            panel, schedule, rule_config(min_trade_notional=MINIMUM, max_adv_participation=0.10)
        )

        assert slate(by_signal_bar[6]) == []
        assert blocked(result) == [
            ("600000", "buy", 100, "min_trade_notional"),
            ("600000", "buy", 400, "adv_cap"),
        ]

    def test_the_lot_the_liquidity_cap_leaves_trades_without_a_minimum(self):
        panel = flat_cn_panel({"600000": [2.0] * 8}, volume=1_000.0)
        schedule = {6: {"600000": 0.01}}

        result, by_signal_bar = run_schedule(
            panel, schedule, rule_config(max_adv_participation=0.10)
        )

        assert slate(by_signal_bar[6]) == [("600000", "buy", 100)]
        assert blocked(result) == [("600000", "buy", 400, "adv_cap")]


class TestEngineCashBuffer:
    def test_holds_back_a_share_of_the_equity_as_cash(self):
        panel = flat_cn_panel({"600519": [10.0, 10.0]})
        schedule = {0: {"600519": 1.0}}

        result, by_signal_bar = run_schedule(panel, schedule, rule_config(cash_buffer_pct=0.01))

        assert slate(by_signal_bar[0]) == [("600519", "buy", 9_900)]
        assert float(result.cash_series.iloc[-1]) == pytest.approx(1_000.0)
        assert result.lot_fit["last"]["target_gross"] == pytest.approx(0.99)
        assert result.manifest["config"]["cash_buffer_pct"] == 0.01

    def test_no_buffer_invests_every_last_yuan(self):
        panel = flat_cn_panel({"600519": [10.0, 10.0]})
        schedule = {0: {"600519": 1.0}}

        result, by_signal_bar = run_schedule(panel, schedule, rule_config())

        assert slate(by_signal_bar[0]) == [("600519", "buy", 10_000)]
        assert float(result.cash_series.iloc[-1]) == pytest.approx(0.0)
        assert result.lot_fit["last"]["target_gross"] == pytest.approx(1.0)
        assert result.manifest["config"]["cash_buffer_pct"] == 0.0

    def test_the_cap_binds_a_book_the_deadband_keeps(self):
        # Two names bought to 99 % of the equity. One has gained, so the book is
        # worth 99.1 % of the equity, and the new targets lie within the
        # deadband of what is held. Held where they are, both names are scaled
        # back to 99 % and sell.
        panel = flat_cn_panel({"600000": [10.0, 10.0, 12.0], "600036": [10.0, 10.0, 10.0]})
        schedule = {0: {"600000": 0.594, "600036": 0.396}, 1: {"600000": 0.639, "600036": 0.354}}

        result, by_signal_bar = run_schedule(
            panel,
            schedule,
            rule_config(10_000_000.0, turnover_deadband=0.005, cash_buffer_pct=0.01),
        )

        assert slate(by_signal_bar[0]) == [("600000", "buy", 594_000), ("600036", "buy", 396_000)]
        assert slate(by_signal_bar[1]) == [("600000", "sell", 700), ("600036", "sell", 500)]
        assert result.lot_fit["last"]["target_gross"] == pytest.approx(0.99)

    def test_without_a_cap_the_deadband_keeps_the_book_where_it_is(self):
        panel = flat_cn_panel({"600000": [10.0, 10.0, 12.0], "600036": [10.0, 10.0, 10.0]})
        schedule = {0: {"600000": 0.594, "600036": 0.396}, 1: {"600000": 0.639, "600036": 0.354}}

        result, by_signal_bar = run_schedule(
            panel, schedule, rule_config(10_000_000.0, turnover_deadband=0.005)
        )

        assert slate(by_signal_bar[1]) == []
        assert len(result.trades) == 2
        assert result.lot_fit["last"]["target_gross"] == pytest.approx(11_088_000.0 / 11_188_000.0)


class TestEngineManifest:
    """The manifest states the order rules the run was held to."""

    RULES = ("turnover_deadband", "min_trade_notional", "cash_buffer_pct")
    FLAT = {"600519": [10.0, 10.0]}
    SCHEDULE = {0: {"600519": 1.0}}

    def test_states_the_rules_a_run_was_held_to(self):
        result, _ = run_schedule(
            flat_cn_panel(self.FLAT),
            self.SCHEDULE,
            rule_config(turnover_deadband=0.005, min_trade_notional=MINIMUM, cash_buffer_pct=0.01),
        )

        assert self.stated(result) == (0.005, MINIMUM, 0.01)

    def test_states_a_rule_the_request_left_out_as_off(self):
        result, _ = run_schedule(flat_cn_panel(self.FLAT), self.SCHEDULE, rule_config())

        assert self.stated(result) == (0.0, 0.0, 0.0)

    def stated(self, result) -> tuple:
        return tuple(result.manifest["config"][key] for key in self.RULES)


class TestEngineConfigValidation:
    def test_refuses_a_negative_minimum_trade_amount(self):
        with pytest.raises(ValueError, match="min_trade_notional must be non-negative"):
            PortfolioBacktestConfig(min_trade_notional=-1.0)

    @pytest.mark.parametrize("cash_buffer_pct", [-0.01, 1.0, 1.5])
    def test_refuses_a_cash_buffer_outside_the_half_open_unit_interval(self, cash_buffer_pct):
        with pytest.raises(ValueError, match=r"cash_buffer_pct must be in \[0, 1\)"):
            PortfolioBacktestConfig(cash_buffer_pct=cash_buffer_pct)
