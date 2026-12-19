"""Which strategy sleeves a drawdown came from, read per drawdown episode."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import drawdown_episodes
from app.quant.backtest.attribution import drawdown_sleeve_contributions
from app.quant.backtest.engine import PortfolioBacktestConfig, backtest_multi_strategy
from app.quant.strategies.allocator import MultiStrategyAllocator, run_multi_strategy_schedule
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy
from tests.unit.quant.test_strategy_allocator import _make_panel_with_benchmark


def _run():
    dates = pd.bdate_range("2024-01-02", periods=6)
    # Peaks on bar 1, falls on bars 2 and 3, recovers on bar 4.
    equity = pd.Series([100.0, 101.0, 100.0, 98.0, 101.5, 101.0], index=dates)
    sleeve_returns = pd.DataFrame(
        {
            "alpha": [0.0, 0.0, 0.01, 0.01, 0.0, 0.0],
            "trend": [0.0, 0.0, -0.02, -0.02, 0.01, 0.0],
        },
        index=dates,
    )
    # One rebalance on bar 0; the weights hold from the bar after it.
    weights = pd.DataFrame({"alpha": [0.4], "trend": [0.6]}, index=[dates[0]])
    return dates, equity, sleeve_returns, weights


class TestDrawdownSleeveContributions:
    def test_each_episode_states_what_each_weighted_sleeve_made_from_its_peak_to_its_trough(self):
        dates, equity, sleeve_returns, weights = _run()
        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights
        )
        assert len(episodes) == 2
        # Bars 2 and 3: the fall from the peak on bar 1 to the trough on bar 3.
        assert episodes[0]["peak_date"] == "2024-01-03"
        assert episodes[0]["trough_date"] == "2024-01-05"
        assert episodes[0]["sleeve_contributions"] == {
            "alpha": round(0.4 * 0.02, 6),
            "trend": round(0.6 * -0.04, 6),
        }
        # The depth is kept as the episode stated it.
        assert episodes[0]["depth"] == round(1 - 98.0 / 101.0, 6)

    def test_a_sleeve_without_a_weight_on_a_bar_adds_nothing(self):
        dates, equity, sleeve_returns, weights = _run()
        weights = pd.DataFrame({"alpha": [1.0]}, index=[dates[0]])
        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights
        )
        assert episodes[0]["sleeve_contributions"] == {"alpha": 0.02, "trend": 0.0}

    def test_an_empty_or_absent_sleeve_record_leaves_the_episodes_as_they_were(self):
        dates, equity, sleeve_returns, weights = _run()
        bare = drawdown_episodes(equity)
        assert drawdown_sleeve_contributions(bare, equity, None, weights) == bare
        empty = pd.DataFrame(dtype=float, index=dates)
        assert drawdown_sleeve_contributions(bare, equity, empty, weights) == bare

    def test_the_window_holds_only_the_bars_after_the_peak_through_the_trough(self):
        dates = pd.bdate_range("2024-01-02", periods=5)
        equity = pd.Series([100.0, 100.0, 99.0, 98.0, 97.0], index=dates)
        sleeve_returns = pd.DataFrame({"a": [0.5, 0.0, -0.01, -0.01, -0.01]}, index=dates)
        weights = pd.DataFrame({"a": [1.0]}, index=[dates[0]])
        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights
        )
        # The peak bar reads 100 and the trough is the last bar: bars 2, 3 and 4.
        assert episodes[0]["sleeve_contributions"] == {"a": round(np.float64(-0.03), 6)}

    def test_the_overlay_scale_of_the_rebalance_in_force_scales_the_contributions(self):
        dates, equity, sleeve_returns, weights = _run()
        # The book is scaled to half at the first rebalance and to a quarter at
        # the one on bar 2: a bar reads the scale in force on the bar before,
        # so bar 2 reads a half and bar 3 a quarter.
        scale = pd.Series([0.5, 0.25], index=[dates[0], dates[2]])
        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights, scale
        )
        assert episodes[0]["sleeve_contributions"] == {
            "alpha": round(0.4 * (0.5 + 0.25) * 0.02 / 2, 6),
            "trend": round(0.6 * (0.5 + 0.25) * -0.04 / 2, 6),
        }

    def test_each_episode_states_the_sleeve_book_return_beside_its_contributions(self):
        dates, equity, sleeve_returns, weights = _run()
        episode = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights
        )[0]
        contributions = episode["sleeve_contributions"]

        assert episode["sleeve_blend"] == round(sum(contributions.values()), 6)
        assert episode["depth"] == round(1 - 98.0 / 101.0, 6)

    def test_an_absent_or_empty_scale_history_reads_as_one(self):
        dates, equity, sleeve_returns, weights = _run()
        unscaled = drawdown_sleeve_contributions(
            drawdown_episodes(equity), equity, sleeve_returns, weights
        )
        assert (
            drawdown_sleeve_contributions(
                drawdown_episodes(equity), equity, sleeve_returns, weights, None
            )
            == unscaled
        )
        empty = pd.Series(dtype=float)
        assert (
            drawdown_sleeve_contributions(
                drawdown_episodes(equity), equity, sleeve_returns, weights, empty
            )
            == unscaled
        )

    def test_the_held_book_splits_each_names_pnl_by_the_sleeves_that_asked_for_it(self):
        dates = pd.bdate_range("2024-01-02", periods=6)
        equity = pd.Series([100.0, 101.0, 100.0, 98.0, 101.5, 101.0], index=dates)
        held = pd.DataFrame(
            {"X": [0.0, 0.5, 0.5, 0.5, 0.5, 0.5], "Y": [0.0, 0.25, 0.25, 0.25, 0.25, 0.25]},
            index=dates,
        )
        name_returns = pd.DataFrame(
            {"X": [0.0, 0.0, -0.04, -0.04, 0.0, 0.0], "Y": [0.0, 0.0, 0.04, 0.04, 0.0, 0.0]},
            index=dates,
        )
        # One rebalance on bar 0: alpha asked for 0.3 of X and none of Y, trend
        # 0.1 of X and all of Y.
        asked = pd.concat(
            {dates[0]: pd.DataFrame({"alpha": [0.3, 0.0], "trend": [0.1, 0.2]}, index=["X", "Y"])}
        )
        asked.index = asked.index.droplevel(0)
        asked = {dates[0]: asked}
        weights = pd.DataFrame({"alpha": [0.6], "trend": [0.4]}, index=[dates[0]])
        shadow = pd.DataFrame(0.0, index=dates, columns=["alpha", "trend"])

        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity),
            equity,
            shadow,
            weights,
            book_contrib_history=asked,
            held_weights=held,
            name_returns=name_returns,
        )

        # The book is held from bar 1, so bars 2 and 3 read it: X lost 0.5 * -0.04 a bar, 3/4 of it alpha's; Y gained
        # 0.25 * 0.04 a bar, all trend's.
        per_bar = {"alpha": 0.5 * -0.04 * 0.75, "trend": 0.5 * -0.04 * 0.25 + 0.25 * 0.04}
        assert episodes[0]["sleeve_contributions"] == {
            name: round(2 * value, 6) for name, value in per_bar.items()
        }
        assert episodes[0]["sleeve_blend"] == round(2 * sum(per_bar.values()), 6)

    def test_a_name_no_sleeve_asked_for_is_left_to_no_sleeve(self):
        dates = pd.bdate_range("2024-01-02", periods=4)
        equity = pd.Series([100.0, 101.0, 99.0, 101.5], index=dates)
        held = pd.DataFrame({"X": [0.0, 0.5, 0.5, 0.5]}, index=dates)
        name_returns = pd.DataFrame({"X": [0.0, 0.0, -0.04, 0.02]}, index=dates)
        asked = {dates[0]: pd.DataFrame({"alpha": [0.0]}, index=["X"])}
        weights = pd.DataFrame({"alpha": [1.0]}, index=[dates[0]])

        episodes = drawdown_sleeve_contributions(
            drawdown_episodes(equity),
            equity,
            pd.DataFrame(0.0, index=dates, columns=["alpha"]),
            weights,
            book_contrib_history=asked,
            held_weights=held,
            name_returns=name_returns,
        )

        assert episodes[0]["sleeve_contributions"] == {"alpha": 0.0}


def test_a_runs_episodes_state_a_sleeve_book_that_tracks_the_equity_over_each_fall():
    panel = _make_panel_with_benchmark()
    allocator = MultiStrategyAllocator(
        strategies=[
            CrossSectionalFactorStrategy(
                factor_names=("momentum_6_1", "low_volatility_60d"), top_k=3
            ),
            DualMomentumStrategy(lookbacks=(63, 126), top_k=3, target_vol=0.12),
            MeanReversionStrategy(reversion_window=20, trend_window=120),
        ],
        method="risk_parity",
        regime_tilts=False,
        target_vol=0.12,
    )
    sched = run_multi_strategy_schedule(allocator, panel, rebalance_freq="monthly")
    config = PortfolioBacktestConfig(initial_cash=1_000_000.0)
    res = backtest_multi_strategy(panel, allocator, rebalance_freq="monthly", config=config)
    equity = res.equity_curve
    returns = equity.pct_change().fillna(0.0)

    episodes = drawdown_sleeve_contributions(
        drawdown_episodes(equity),
        equity,
        res.sleeve_returns,
        res.sleeve_weights_history,
        sched.overlay_scale_history,
        res.book_contrib_history,
        res.weights_history,
        panel.returns(),
    )

    assert episodes
    for episode in episodes:
        window = (equity.index > pd.Timestamp(episode["peak_date"])) & (
            equity.index <= pd.Timestamp(episode["trough_date"])
        )
        move = float(returns[window].sum())
        # Costs are the portfolio's; the held book's move sits within a fifth
        # of the depth of the equity's.
        assert episode["sleeve_blend"] == pytest.approx(move, abs=0.2 * episode["depth"])
