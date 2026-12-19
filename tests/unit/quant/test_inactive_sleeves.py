"""Tests for what a multi-strategy result states about sleeves that gave no target.

A sleeve names no target while the history it is given is shorter than its
strategy needs. The result counts those rebalances per sleeve and says how
many of the all-cash rebalances were every sleeve still warming up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.backtest.costs import ZERO
from app.quant.backtest.attribution import compute_sleeve_attribution
from app.quant.backtest.engine import PortfolioBacktestConfig, backtest_multi_strategy
from app.quant.portfolio.lot_fit import count_warmup_rebalances
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.base import StrategySignal

INACTIVE_KEYS = {"rebalances_without_signal", "first_signal_date", "inactive_reasons"}


class _Sleeve:
    """Names a target once it has seen ``ready_at`` bars; inactive before with ``reason``.

    With ``other_reason_until`` set, the sleeve reads as inactive with that other
    reason while the history is shorter than it, whatever ``ready_at`` says.
    """

    family = "test"

    def __init__(
        self,
        name: str,
        *,
        ready_at: int,
        reason: str = "insufficient_history",
        other_reason_until: int = 0,
    ) -> None:
        self.name = name
        self.ready_at = ready_at
        self.reason = reason
        self.other_reason_until = other_reason_until

    def generate_weights(self, panel, *, current_weights=None):
        symbols = list(panel.symbols)
        if panel.n_bars < self.other_reason_until:
            return self._cash(panel, "no_tradable_assets")
        if panel.n_bars < self.ready_at:
            return self._cash(panel, self.reason)
        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=pd.Series(1.0, index=symbols),
            metadata={"status": "ok"},
        )

    def _cash(self, panel, reason):
        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=pd.Series(0.0, index=list(panel.symbols)),
            metadata={"status": "cash", "reason": reason},
        )


def _panel(bars: int):
    dates = pd.bdate_range("2025-01-02", periods=bars)
    frames = {
        sym: pd.DataFrame(
            {"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1e6},
            index=dates,
        )
        for sym in ("A", "B", "C")
    }
    from app.quant.data.panel import MarketPanel

    return MarketPanel.from_symbol_frames(frames, market="us")


def _run(strategies, bars: int = 80):
    allocator = MultiStrategyAllocator(
        strategies=strategies,
        method="static",
        static_weights={s.name: 1.0 / len(strategies) for s in strategies},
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
    return backtest_multi_strategy(_panel(bars), allocator, rebalance_freq="monthly", config=config)


class TestCountWarmupRebalances:
    def test_counts_the_rebalances_at_which_every_sleeve_was_short_of_history(self):
        # Two of the three all-cash rebalances were every sleeve short of history;
        # the second row had a sleeve with a target, so the book was not all cash.
        rows = [
            {"a": "insufficient_history", "b": "insufficient_history"},
            {"a": "insufficient_history"},
            {"a": "no_tradable_assets", "b": "insufficient_history"},
            {},
        ]
        assert count_warmup_rebalances(rows, ["a", "b"]) == 1

    def test_an_empty_list_or_no_sleeves_reads_as_zero(self):
        assert count_warmup_rebalances([], ["a"]) == 0
        assert count_warmup_rebalances([{"a": "insufficient_history"}], []) == 0
        # No sleeves and a rebalance at which none sat out is not a warm-up rebalance
        assert count_warmup_rebalances([{}], []) == 0

    def test_the_comment_above_holds_once_the_short_row_is_whole(self):
        rows = [
            {"a": "insufficient_history", "b": "insufficient_history"},
            {"a": "insufficient_history", "b": "no_tradable_assets"},
        ]
        assert count_warmup_rebalances(rows, ["a", "b"]) == 1


class TestSleevesWithoutSignal:
    def test_each_sleeve_states_how_often_and_why_it_named_no_target(self):
        # The panel's monthly rebalances fall on bars 21, 42, 63 and 79.
        result = _run([_Sleeve("late", ready_at=40), _Sleeve("late_too", ready_at=45)])

        sleeves = result.sleeve_attribution["sleeves"]
        assert set(sleeves["late"]) >= INACTIVE_KEYS
        assert sleeves["late"]["rebalances_without_signal"] == 1
        assert sleeves["late"]["inactive_reasons"] == {"insufficient_history": 1}
        assert sleeves["late_too"]["rebalances_without_signal"] == 2
        # The first date at which the sleeve named a target, as the schedule dates it
        dates = [d.strftime("%Y-%m-%d") for d in result.sleeve_weights_history.index]
        assert sleeves["late"]["first_signal_date"] == dates[1]
        assert sleeves["late_too"]["first_signal_date"] == dates[2]

    def test_another_reason_is_kept_apart_from_a_short_history(self):
        result = _run(
            [
                _Sleeve("late", ready_at=50),
                _Sleeve("picky", ready_at=60, other_reason_until=30),
                _Sleeve("slower", ready_at=65),
            ]
        )

        sleeves = result.sleeve_attribution["sleeves"]
        # Another reason at the first rebalance, short of history at the second
        assert sleeves["picky"]["inactive_reasons"] == {
            "no_tradable_assets": 1,
            "insufficient_history": 1,
        }
        lot_fit = result.lot_fit
        assert lot_fit["idle_rebalances"] == 2
        assert lot_fit["warmup_rebalances"] == 1

    def test_the_all_cash_rebalances_read_as_warmup_when_every_sleeve_was_short_of_history(self):
        result = _run([_Sleeve("late", ready_at=40), _Sleeve("late_too", ready_at=50)])

        lot_fit = result.lot_fit
        assert lot_fit["idle_rebalances"] == 1
        assert lot_fit["warmup_rebalances"] == 1

    def test_a_run_whose_sleeves_always_named_a_target_states_nothing_about_it(self):
        result = _run([_Sleeve("early", ready_at=1), _Sleeve("early_too", ready_at=1)])

        assert result.lot_fit["idle_rebalances"] == 0

        assert "warmup_rebalances" not in result.lot_fit
        for sleeve in result.sleeve_attribution["sleeves"].values():
            assert not INACTIVE_KEYS & set(sleeve)


class TestAttributionWithoutTheHistory:
    def test_a_history_of_another_length_than_the_schedule_is_not_read(self):
        index = pd.bdate_range("2025-01-02", periods=3)
        returns = pd.DataFrame({"a": 0.001}, index=index)
        weights = pd.DataFrame({"a": 0.5}, index=index)
        portfolio = pd.Series(0.0005, index=index)

        result = compute_sleeve_attribution(
            returns, weights, portfolio, inactive_history=[{"a": "insufficient_history"}]
        )

        assert not INACTIVE_KEYS & set(result["sleeves"]["a"])

    def test_a_call_that_passes_no_history_writes_the_fields_it_wrote_before(self):
        index = pd.bdate_range("2025-01-02", periods=10)
        returns = pd.DataFrame({"a": 0.001, "b": 0.002}, index=index)
        weights = pd.DataFrame({"a": 0.5, "b": 0.5}, index=index)
        portfolio = pd.Series(0.0015, index=index)

        result = compute_sleeve_attribution(returns, weights, portfolio)

        assert set(result["sleeves"]["a"]) == {
            "avg_weight",
            "annualized_return",
            "annualized_volatility",
            "sharpe",
            "cumulative_return_contribution",
        }

    def test_the_history_is_read_per_rebalance_date(self):
        index = pd.bdate_range("2025-01-02", periods=3)
        moves = np.arange(3, dtype=float) * 1e-4 + 1e-3
        returns = pd.DataFrame({"a": moves}, index=index)
        weights = pd.DataFrame({"a": 0.5}, index=index)
        portfolio = pd.Series(moves * 0.5, index=index)

        result = compute_sleeve_attribution(
            returns, weights, portfolio, inactive_history=[{"a": "insufficient_history"}, {}, {}]
        )

        sleeve = result["sleeves"]["a"]
        assert sleeve["rebalances_without_signal"] == 1
        assert sleeve["first_signal_date"] == index[1].strftime("%Y-%m-%d")
        assert sleeve["sharpe"] is not None
