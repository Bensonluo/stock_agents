"""The order rules the paper planner and the backtest engine share.

``app/quant/portfolio/trade_rules.py`` holds each rule once, so that the two
paths cannot drift apart on it: rounding a share count down to whole lots, the
share count a target weight asks for, the gross cap cash is held back under,
and the minimum trade amount.

The tests also hold the defect the shared rounding closes. A position the
turnover deadband keeps is asked for the weight it already has. Turning that
weight back into shares landed, at some capital levels, a rounding step under
the position, and flooring it to lots sold one lot — the whole position, when
one lot was all it held. Measured before the fix on a sweep of 1,000 capital
levels: 175 to 185 of them traded on a rebalance where nothing had changed.

The engine knobs that put these rules into a backtest are covered in
``test_engine_trade_rules.py``; that both paths then trade the same orders, in
``test_paper_backtest_parity.py``.
"""

from __future__ import annotations

import pandas as pd
import pytest

from app.quant.execution.models import PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance
from app.quant.portfolio.lot_fit import lot_fit
from app.quant.portfolio.trade_rules import (
    cap_gross,
    floor_lots,
    left_out_by_minimum,
    target_lots,
)
from tests.unit.quant.trade_rules_support import (
    HELD_SWEEP,
    SYMBOL,
    flat_cn_panel,
    held_account,
    orders,
    rule_config,
    run_schedule,
)


class TestFloorLots:
    @pytest.mark.parametrize(
        ("shares", "lot_size", "expected"),
        [(250, 100, 200), (300, 100, 300), (99, 100, 0), (7.9, 1, 7), (0, 100, 0), (-5, 100, 0)],
    )
    def test_rounds_down_to_a_whole_number_of_lots(self, shares, lot_size, expected):
        assert floor_lots(shares, lot_size) == expected

    def test_reads_a_count_a_hair_short_of_a_boundary_as_on_it(self):
        # The weight of a position is its shares turned into a weight. Turned
        # back into shares, it lands a rounding step either side of the count
        # it came from; the low side would cost the position a lot.
        assert floor_lots(30_000.0 * (1.0 - 1e-13), 100) == 30_000
        # A real shortfall still rounds down.
        assert floor_lots(29_999.99, 100) == 29_900

    @pytest.mark.parametrize("lot_size", [0, -100])
    def test_refuses_a_lot_size_that_is_not_positive(self, lot_size):
        with pytest.raises(ValueError, match="lot_size must be positive"):
            floor_lots(250.0, lot_size)


class TestTargetLots:
    def test_rounds_the_target_notional_down_to_lots(self):
        # 10 % of 100,000 at a price of 100 is 100 shares: one lot.
        assert target_lots(0.10, 100.0, 100_000.0, lot_size=100) == 100
        # 0.4 % is 400: four shares, which is less than a lot.
        assert target_lots(0.004, 100.0, 100_000.0, lot_size=100) == 0
        # 0.25 % of 100,000 at a price of 1 is 250 shares: two lots.
        assert target_lots(0.0025, 1.0, 100_000.0, lot_size=100) == 200

    def test_holds_nothing_for_a_weight_at_the_floor_or_a_price_that_is_not_positive(self):
        # The floor is inclusive: on an equity of 1e13, 1e-9 would be ten lots.
        for weight in (0.0, 1e-9):
            assert target_lots(weight, 10.0, 1e13, lot_size=100) == 0
        # A weight just above the floor is held: 2e-9 of 1e13 at 10 is twenty lots.
        assert target_lots(2e-9, 10.0, 1e13, lot_size=100) == 2_000
        for price in (0.0, -1.0):
            assert target_lots(0.2, price, 100_000.0, lot_size=100) == 0


class TestCapGross:
    def test_scales_a_target_down_to_the_cap_and_keeps_its_proportions(self):
        target = pd.Series({"A": 0.7, "B": 0.5})

        capped = cap_gross(target, 0.99)

        assert float(capped.sum()) == pytest.approx(0.99)
        assert capped["A"] / capped["B"] == pytest.approx(1.4)

    def test_leaves_a_target_that_fits_as_it_is(self):
        for target in ({"A": 0.99}, {"A": 0.5, "B": 0.2}, {"A": 0.0, "B": 0.0}):
            series = pd.Series(target, dtype=float)

            capped = cap_gross(series, 0.99)

            assert capped.to_dict() == series.to_dict()

    def test_does_not_scale_for_a_sum_left_a_hair_above_the_cap_by_rounding(self):
        series = pd.Series({"A": 1.0 + 5e-13})

        capped = cap_gross(series, 1.0)

        assert capped.to_dict() == series.to_dict()

    def test_an_empty_target_stays_empty_whatever_the_cap(self):
        # There is nothing to scale, so the cap is never divided into the sum.
        for cap in (0.99, -1.0):
            assert cap_gross(pd.Series({"A": 0.0}), cap).to_dict() == {"A": 0.0}


class TestLeftOutByMinimum:
    @pytest.mark.parametrize(
        ("notional", "closing", "expected"),
        [(499.99, False, True), (500.0, False, False), (499.99, True, False), (10.0, False, True)],
    )
    def test_holds_back_an_order_below_the_minimum_unless_it_closes_the_position(
        self, notional, closing, expected
    ):
        assert left_out_by_minimum(notional, 500.0, closing=closing) is expected

    def test_no_minimum_holds_nothing_back(self):
        assert left_out_by_minimum(0.01, 0.0, closing=False) is False

    def test_the_planner_trades_a_sale_that_closes_the_position_under_the_minimum(self):
        # One lot at 4.45 is worth 445. The target lets the name go, and the lot
        # goes with it.
        plan = plan_rebalance(
            held_account(100_000.0, 5.0, 0.006),
            {SYMBOL: 0.0},
            {SYMBOL: 4.45},
            rebalance_id="reb-4",
            config=RebalanceConfig(lot_size=100),
        )

        assert orders(plan) == [("sell", SYMBOL, 100)]

    def test_the_planner_holds_a_trim_worth_less_than_the_minimum(self):
        # 300 shares held; the target asks for 200. The 100 shares off are worth
        # 190 at 1.9, and wait for a later rebalance.
        plan = plan_rebalance(
            held_account(100_000.0, 2.0, 0.006),
            {SYMBOL: 0.0044},
            {SYMBOL: 1.9},
            rebalance_id="reb-5",
            config=RebalanceConfig(
                lot_size=100,
                turnover_deadband=0.0,
                cash_buffer_pct=0.0,
                fit_target_to_capital=False,
            ),
        )

        assert orders(plan) == []


class TestPlannerTrimRule:
    """The planner trims a position in whole lots and closes it to the last share."""

    @staticmethod
    def odd_lot_account() -> PortfolioAccount:
        # A corporate action can leave a book holding a lot and a half.
        return PortfolioAccount(
            account_id="desk-1",
            name="Desk",
            market="cn",
            initial_cash=100_000.0,
            cash=99_700.0,
            peak_equity=100_000.0,
            positions={SYMBOL: Position(symbol=SYMBOL, shares=150, avg_cost=2.0)},
        )

    def test_a_sale_that_closes_the_position_clears_the_odd_lot(self):
        plan = plan_rebalance(
            self.odd_lot_account(),
            {SYMBOL: 0.0},
            {SYMBOL: 2.0},
            rebalance_id="reb-6",
            config=RebalanceConfig(lot_size=100, min_trade_notional=0.0),
        )

        assert orders(plan) == [("sell", SYMBOL, 150)]

    def test_a_trim_rounds_down_to_a_whole_lot(self):
        # 150 shares held and 100 asked for. The 50 shares off are not a lot, so
        # nothing trades until the target has moved further.
        plan = plan_rebalance(
            self.odd_lot_account(),
            {SYMBOL: 0.002},
            {SYMBOL: 2.0},
            rebalance_id="reb-7",
            config=RebalanceConfig(lot_size=100, min_trade_notional=0.0, turnover_deadband=0.0),
        )

        assert orders(plan) == []

    """A position the deadband keeps is asked for the weight it already has."""

    def test_engine_trades_nothing_on_a_rebalance_where_nothing_changed(self):
        # 300 lots of a name at 2.0. Measured before the tolerance in
        # ``floor_lots``: 175 of the 1,000 capital levels of the sweep sold
        # 100 shares on the second rebalance.
        panel = flat_cn_panel({SYMBOL: [2.0] * 3})
        schedule = {0: {SYMBOL: 0.6}, 1: {SYMBOL: 0.6}}
        traded_at = []

        for cash in HELD_SWEEP:
            _, by_signal_bar = run_schedule(
                panel, schedule, rule_config(cash, turnover_deadband=0.005)
            )
            if by_signal_bar[1]:
                traded_at.append(cash)

        assert traded_at == []

    def test_planner_writes_no_order_where_nothing_changed(self):
        # One lot of a name at 50.0 is worth 5,000, so the minimum of 500 does
        # not hold a one-lot sale back. Measured before the tolerance: 182 of
        # the 1,000 capital levels of the sweep sold one.
        config = RebalanceConfig(
            lot_size=100,
            min_trade_notional=500.0,
            turnover_deadband=0.005,
            fit_target_to_capital=False,
        )
        ordered_at = []

        for cash in HELD_SWEEP:
            plan = plan_rebalance(
                held_account(cash, 50.0, 0.6),
                {SYMBOL: 0.6},
                {SYMBOL: 50.0},
                rebalance_id="reb-2",
                config=config,
            )
            if plan.orders:
                ordered_at.append(cash)

        assert ordered_at == []

    def test_a_position_of_one_lot_is_not_closed_where_nothing_changed(self):
        # One lot, asked for its weight again. Rounded a step low it is no lot
        # at all, which closed the position. Measured before the tolerance on
        # the 1,000 capital levels of the sweep: 185 levels in the engine, 182
        # on the paper planner with a lot worth 30,000; the reading counted
        # the name as below one lot at 179 levels.
        panel = flat_cn_panel({SYMBOL: [2.0] * 3})
        schedule = {0: {SYMBOL: 0.002}, 1: {SYMBOL: 0.002}}
        config = RebalanceConfig(
            lot_size=100,
            min_trade_notional=500.0,
            turnover_deadband=0.005,
            fit_target_to_capital=False,
        )
        closed_at: list[float] = []
        ordered_at: list[float] = []
        misread_at: list[float] = []
        prices = {SYMBOL: 2.0}

        for cash in HELD_SWEEP:
            _, by_signal_bar = run_schedule(
                panel, schedule, rule_config(cash, turnover_deadband=0.005)
            )
            if by_signal_bar[1]:
                closed_at.append(cash)

            plan = plan_rebalance(
                held_account(cash, 300.0, 0.3),
                {SYMBOL: 0.3},
                {SYMBOL: 300.0},
                rebalance_id="reb-3",
                config=config,
            )
            if plan.orders:
                ordered_at.append(cash)

            account = held_account(cash, 2.0, 0.002)
            equity = account.equity_at_prices(prices)
            held_weight = pd.Series({SYMBOL: (account.positions[SYMBOL].shares * 2.0) / equity})
            fit = lot_fit(held_weight, prices, equity, lot_size=100)
            if fit.below_lot_names:
                misread_at.append(cash)

        assert closed_at == []
        assert ordered_at == []
        assert misread_at == []
