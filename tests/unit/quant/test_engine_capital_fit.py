"""The knob that fits a backtest's target to its equity before any order is drawn.

A book built from cash holds a name only in whole lots, so a target of many
small weights keeps, name by name, the few whose lots are cheap enough and
leaves the rest of its weight in cash. ``capital_fit.py`` chooses the names so
that each one kept is affordable once they are scaled up; the engine takes the
rule as ``fit_target_to_capital``, off by default, and reads what it did into
``capital_fit``.

The rule on its own is covered in ``test_capital_fit.py``; that the paper
planner and the engine then trade the same orders, in
``test_paper_backtest_parity.py``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.engine import backtest_multi_strategy
from app.quant.data.panel import MarketPanel
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.base import StrategySignal
from tests.unit.quant.trade_rules_support import (
    blocked,
    flat_cn_panel,
    rule_config,
    run_schedule,
    slate,
)

CASH = 100_000.0
NAMES = [f"N{index:02d}" for index in range(10)]
BARS = 6
# Ten names of 0.01 each at 20.00: a lot is worth 2,000, twice a name's ask.
TEN = dict.fromkeys(NAMES, 0.01)
# The same ten names asking for the whole book.
WHOLE = dict.fromkeys(NAMES, 0.10)
AT_TWENTY = dict.fromkeys(NAMES, 20.0)
# The same ten names at 2.00, where a lot is worth 200, under a minimum of 500.
HALF_TEN = dict.fromkeys(NAMES, 0.005)
AT_TWO = dict.fromkeys(NAMES, 2.0)
MINIMUM = 500.0


def _flat(prices: dict[str, float], bars: int = BARS):
    """A flat CN panel of ``bars`` bars, each name at its price throughout."""
    return flat_cn_panel({name: [price] * bars for name, price in prices.items()})


def _fitted(prices: dict[str, float], schedule: dict[int, dict[str, float]], **knobs: Any):
    """``schedule`` run with the fit on and the rest of the rules off, as ``knobs`` name them."""
    return run_schedule(
        _flat(prices), schedule, rule_config(CASH, fit_target_to_capital=True, **knobs)
    )


def _assert_block(block: dict[str, Any], expected: dict[str, Any]) -> None:
    """``block`` against ``expected``, field for field, floats to rounding."""
    assert set(block) == set(expected)
    for key, value in expected.items():
        if isinstance(value, dict):
            _assert_block(block[key], value)
        elif isinstance(value, float):
            assert block[key] == pytest.approx(value), key
        else:
            assert block[key] == value, key


class TestTheFittedBook:
    """What the engine buys once the target is fitted to the equity first."""

    def test_without_the_rule_no_name_of_a_book_of_small_weights_is_bought(self):
        # Each of the ten names asks for 1,000 of a 100,000 book and its lot
        # costs 2,000: name by name none is held, and the book stays in cash.
        panel = _flat(AT_TWENTY)

        result, trades = run_schedule(panel, {0: TEN}, rule_config(CASH))

        assert trades[0] == []
        assert result.cash_series.iloc[-1] == pytest.approx(CASH)
        assert result.capital_fit == {"applied": False}
        assert result.manifest["config"]["fit_target_to_capital"] is False

    def test_with_the_rule_half_the_names_carry_the_tenth_of_the_book(self):
        # Fitted first, the names are taken in the order of weight per lot. They
        # tie, so they go by name: five names scaled to 0.02 each, one lot apiece.
        result, trades = _fitted(AT_TWENTY, {0: TEN})

        assert slate(trades[0]) == [(name, "buy", 100) for name in NAMES[:5]]
        assert result.cash_series.iloc[-1] == pytest.approx(CASH - 5 * 2_000.0)
        assert result.manifest["config"]["fit_target_to_capital"] is True
        assert result.manifest["config"]["fit_max_weight"] == 0.25

    def test_the_reading_states_what_the_fit_kept(self):
        result, _ = _fitted(AT_TWENTY, {0: TEN})

        _assert_block(
            result.capital_fit,
            {
                "applied": True,
                "rebalances": 1,
                "idle_rebalances": 0,
                "max_weight": 0.25,
                "first_target_date": "2025-01-03",
                "avg_target_names": 10.0,
                "avg_kept_names": 5.0,
                "avg_kept_share": 0.5,
                "avg_scale": 2.0,
                "avg_gross": 0.1,
                "capped_names_total": 0,
                "last": {
                    "date": "2025-01-03",
                    "target_names": 10,
                    "kept_names": 5,
                    "target_gross": 0.1,
                    "kept_weight": 0.05,
                    "gross": 0.1,
                    "scale": 2.0,
                    "capped_names": 0,
                    "max_weight": 0.25,
                },
            },
        )

    def test_the_lot_fit_reading_is_taken_on_the_fitted_book(self):
        # Unfitted, all ten names read as below one lot. Fitted, the reading is
        # taken on the book the rebalance goes on to execute: nothing is left out.
        panel = _flat(AT_TWENTY)

        unfitted, _ = run_schedule(panel, {0: TEN}, rule_config(CASH))
        fitted, _ = run_schedule(panel, {0: TEN}, rule_config(CASH, fit_target_to_capital=True))

        assert unfitted.lot_fit["last"]["below_lot_names"] == 10
        assert fitted.lot_fit["last"]["target_names"] == 5
        assert fitted.lot_fit["last"]["below_lot_names"] == 0
        assert fitted.lot_fit["avg_below_lot_weight"] == 0.0

    def test_the_fit_reads_the_target_the_cash_buffer_cut_down(self):
        # The ten names ask for the whole book, 0.10 each. Half the equity is
        # held back, so the buffer cuts them to 0.05 each first, and the fit
        # reads that book: its gross is 0.5, and each name opens with two lots.
        result, trades = _fitted(AT_TWENTY, {0: WHOLE}, cash_buffer_pct=0.5)

        assert slate(trades[0]) == [(name, "buy", 200) for name in NAMES]
        assert result.capital_fit["last"]["target_gross"] == pytest.approx(0.5)
        assert result.capital_fit["last"]["kept_names"] == 10
        assert result.capital_fit["last"]["gross"] == pytest.approx(0.5)
        assert result.cash_series.iloc[-1] >= 0.5 * CASH

    def test_the_fit_comes_before_the_deadband(self):
        # One name takes 0.0001 from the others at the second rebalance. Fitted
        # first, N01 to N03 are kept and read as moved by 0.005, inside the
        # band, so they are not traded; N04 drops out of the fitted book and is
        # sold. Read before the fit, the target of 0.01 against a held 0.02
        # would be a move of 0.01, outside the band.
        _, trades = _fitted(AT_TWENTY, {0: TEN, 2: {**TEN, "N00": 0.0101}}, turnover_deadband=0.01)

        assert len(trades[0]) == 5
        assert slate(trades[2]) == [("N04", "sell", 100)]

    def test_under_a_minimum_the_fit_asks_for_the_lots_the_minimum_needs(self):
        # A lot of a 2.00 name is worth 200, under the minimum of 500, so a name
        # is opened with three lots. Each of the ten names asks for 500, which
        # rounds to two lots and is held back. Fitted, eight names ask for 625
        # each and open with three lots.
        held_back, none = run_schedule(
            _flat(AT_TWO), {0: HALF_TEN}, rule_config(CASH, min_trade_notional=MINIMUM)
        )
        result, trades = _fitted(AT_TWO, {0: HALF_TEN}, min_trade_notional=MINIMUM)

        assert (none[0], len(held_back.blocked_orders)) == ([], 10)
        assert slate(trades[0]) == [(name, "buy", 300) for name in NAMES[:8]]
        assert blocked(result) == []
        assert result.capital_fit["last"]["kept_names"] == 8

    def test_the_equity_the_fit_reads_is_the_one_at_the_open_it_trades_at(self):
        # The first rebalance puts half the book into A at 10.00, under a cap
        # wide enough to let it. By the open of the second A trades at 20.00, so
        # the book is worth 150,000 there and a lot of a 20.00 name is worth
        # 0.0133 of it: seven of the ten names fit. At the 100,000 the run
        # began with five would.
        prices = {"A": [10.0, 10.0, 10.0, 20.0, 20.0], **{name: [20.0] * 5 for name in NAMES}}

        result, trades = run_schedule(
            flat_cn_panel(prices),
            {0: {"A": 0.5}, 2: TEN},
            rule_config(CASH, fit_target_to_capital=True, fit_max_weight=1.0),
        )

        assert slate(trades[0]) == [("A", "buy", 5_000)]
        assert result.capital_fit["last"]["kept_names"] == 7
        assert len(trades[2]) == 8

    def test_the_fit_keeps_to_the_cap_the_config_names(self):
        # A carries 0.10 for a lot worth 0.01. Under a cap of 0.03 it is kept
        # and cut to the cap. B's lot is worth 0.05, over the cap before any
        # scaling, so B is not kept.
        result, trades = _fitted(
            {"A": 10.0, "B": 50.0}, {0: {"A": 0.10, "B": 0.02}}, fit_max_weight=0.03
        )

        assert slate(trades[0]) == [("A", "buy", 300)]
        assert result.capital_fit["max_weight"] == 0.03
        assert result.capital_fit["last"]["kept_names"] == 1
        assert result.capital_fit["last"]["capped_names"] == 1
        assert result.capital_fit["last"]["gross"] == pytest.approx(0.03)
        assert result.manifest["config"]["fit_max_weight"] == 0.03

    @pytest.mark.parametrize("cap", [0.0, -0.1, 1.01])
    def test_refuses_a_cap_that_is_no_share_of_a_book(self, cap):
        with pytest.raises(ValueError, match="fit_max_weight must be in"):
            rule_config(CASH, fit_max_weight=cap)

    @pytest.mark.parametrize("seed", range(8))
    def test_a_book_built_from_cash_holds_the_names_the_fit_kept_and_no_other(self, seed):
        # Five books of 40 names at whatever weights, prices, equity and minimum
        # the seed draws. Prices are flat and costs are off, so after one
        # rebalance the names held are the ones the fit kept, and the lot-fit
        # reading names nothing the lots or the minimum left out.
        rng = np.random.default_rng(100 + seed)
        names = [f"S{index:02d}" for index in range(40)]
        kept_total = 0

        for _ in range(5):
            weights = rng.dirichlet(np.ones(40))
            drawn = np.exp(rng.uniform(np.log(2.0), np.log(80.0), 40))
            book = dict(zip(names, (float(w) for w in weights), strict=True))
            prices = dict(zip(names, (float(p) for p in drawn), strict=True))
            equity = float(rng.uniform(50_000.0, 400_000.0))
            minimum = float(rng.choice([0.0, MINIMUM]))

            result, trades = run_schedule(
                _flat(prices),
                {0: book},
                rule_config(equity, fit_target_to_capital=True, min_trade_notional=minimum),
            )

            reading = result.capital_fit["last"]
            assert len(trades[0]) == reading["kept_names"]
            assert result.lot_fit["last"]["target_names"] == reading["kept_names"]
            assert result.lot_fit["last"]["below_lot_names"] == 0
            assert result.lot_fit["last"]["below_min_names"] == 0
            assert blocked(result) == []
            kept_total += reading["kept_names"]

        assert kept_total > 0


class TestTheMultiStrategyResult:
    def test_the_result_carries_the_reading_of_the_run_underneath(self):
        class _TenNames:
            name = "ten_names"
            family = "defensive"
            min_history = 1

            def generate_weights(
                self, panel: MarketPanel, *, current_weights: pd.Series | None = None
            ) -> StrategySignal:
                weights = pd.Series(0.0, index=panel.symbols)
                weights[NAMES] = 0.01
                return StrategySignal(
                    strategy_name=self.name,
                    as_of=panel.dates[-1],
                    target_weights=weights,
                    scores=None,
                    metadata={},
                )

        allocator = MultiStrategyAllocator(
            strategies=[_TenNames()],
            method="static",
            static_weights={"ten_names": 1.0},
            regime_tilts=False,
            target_vol=None,
            max_single_weight=0.50,
            max_sector_weight=None,
        )

        result = backtest_multi_strategy(
            _flat(AT_TWENTY, bars=80),
            allocator,
            rebalance_freq="monthly",
            config=rule_config(CASH, fit_target_to_capital=True),
        )

        assert result.capital_fit["applied"] is True
        assert result.capital_fit["rebalances"] == result.lot_fit["rebalances"] >= 1
        assert result.capital_fit["avg_kept_names"] == 5.0
        assert result.capital_fit["last"]["kept_names"] == 5
