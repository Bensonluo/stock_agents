"""The trade-distribution readings of a run, read off its round trips."""

import pandas as pd
import pytest

from app.backtest.engine import run_backtest
from app.backtest.metrics import _trade_stats, compute_metrics


def _sell(pnl: float, bars: int | None = None) -> dict:
    trade = {"action": "sell", "pnl": pnl}
    if bars is not None:
        trade["bars_held"] = bars
    return trade


def test_trade_stats_read_the_distribution_of_round_trips() -> None:
    trades = [
        {"action": "buy"},
        _sell(30.0, 4),
        _sell(-10.0, 9),
        _sell(5.0, 2),
        _sell(0.0, 1),
        _sell(-40.0, 6),
    ]
    stats = _trade_stats(trades)

    assert stats["total_trades"] == 5
    assert stats["won_trades"] == 2
    assert stats["lost_trades"] == 3
    assert stats["avg_trade"] == -3.0
    assert stats["avg_win"] == 17.5
    # The trade that only covered its costs counts as a loss.
    assert stats["avg_loss"] == -16.666667
    assert stats["payoff_ratio"] == 1.05
    assert stats["largest_win"] == 30.0
    assert stats["largest_loss"] == -40.0
    assert stats["avg_bars_held"] == 4.4
    assert stats["profit_factor"] == 0.7
    # Square root of the trades times their mean profit over the population
    # standard deviation, as backtrader states it.
    assert stats["sqn"] == pytest.approx(-0.29531, abs=1e-5)
    assert stats["sqn_trades"] == 5
    # 30 then 5 with the losing close between them: no two wins in a row.
    assert stats["max_win_streak"] == 1
    # The close that only covered its costs breaks the run of losses.
    assert stats["max_loss_streak"] == 2


def test_trade_stats_state_nothing_a_run_cannot_show() -> None:
    only_wins = _trade_stats([{"action": "buy"}, _sell(10.0), _sell(2.0)])
    assert only_wins["lost_trades"] == 0
    assert only_wins["avg_loss"] is None
    assert only_wins["largest_loss"] is None
    assert only_wins["payoff_ratio"] is None
    assert only_wins["avg_bars_held"] is None  # no fill states how long it was held

    empty = _trade_stats([{"action": "buy"}])
    for key in ("avg_trade", "avg_win", "avg_loss", "largest_win", "largest_loss", "avg_bars_held"):
        assert empty[key] is None


def test_compute_metrics_carries_the_trade_stats() -> None:
    equity = pd.Series([100.0, 110.0, 105.0, 115.0])
    metrics = compute_metrics(equity, trades=[_sell(5.0, 3), _sell(-1.0, 2)], total_cost=0.5)
    assert metrics["avg_trade"] == 2.0
    assert metrics["avg_bars_held"] == 2.5
    assert metrics["largest_win"] == 5.0


def _frame() -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=8)
    return pd.DataFrame(
        {
            "Open": [100.0, 100.0, 101.0, 103.0, 102.0, 104.0, 106.0, 105.0],
            "High": [101.0, 102.0, 103.0, 104.0, 104.0, 105.0, 107.0, 106.0],
            "Low": [99.0, 100.0, 100.0, 101.0, 101.0, 103.0, 105.0, 104.0],
            "Close": [100.0, 101.0, 102.0, 103.0, 102.0, 104.0, 106.0, 105.0],
            "Volume": [1_000.0] * 8,
        },
        index=idx,
    )


def test_time_in_market_is_the_share_of_bars_held_through() -> None:
    # Three bars held through, then one, out of six bars the equity moved over.
    equity = pd.Series([100.0, 110.0, 105.0, 115.0, 112.0, 118.0, 116.0])
    metrics = compute_metrics(equity, trades=[_sell(5.0, 3), _sell(-1.0, 1)], total_cost=0.5)
    assert metrics["time_in_market"] == pytest.approx(4 / 6)

    # A run with no close was out of the market the whole way.
    assert compute_metrics(equity, trades=[])["time_in_market"] == 0.0

    # A close that does not state how long it was held leaves the share unknown.
    held = compute_metrics(equity, trades=[_sell(5.0, 3), _sell(-1.0)])
    assert held["time_in_market"] is None


def test_a_run_holding_to_the_end_was_in_the_market_every_bar() -> None:
    metrics = run_backtest(_frame(), strategy="buy_and_hold").metrics
    assert metrics["time_in_market"] == 1.0


def test_run_states_buy_and_hold_and_how_far_the_run_sits_from_it() -> None:
    metrics = run_backtest(_frame(), strategy="buy_and_hold").metrics
    assert metrics["buy_hold_return"] == 0.05
    expected = round(metrics["total_return"] - metrics["buy_hold_return"], 6)
    assert metrics["excess_vs_buy_hold"] == expected


def test_sqn_is_none_on_fewer_than_two_closes_or_an_even_spread() -> None:
    # One close alone has no spread to stand against.
    assert _trade_stats([_sell(10.0)])["sqn"] is None
    # Closes that all made the same profit have no spread either.
    even = _trade_stats([_sell(10.0), _sell(10.0)])
    assert even["sqn"] is None
    assert even["sqn_trades"] == 2
    assert _trade_stats([])["sqn"] is None
    assert _trade_stats([])["sqn_trades"] == 0


def test_sqn_counts_a_trade_that_only_covered_its_costs_by_its_profit() -> None:
    stats = _trade_stats([_sell(0.0), _sell(20.0), _sell(-20.0)])
    assert stats["avg_trade"] == 0.0
    assert stats["sqn"] == 0.0


def test_streaks_follow_the_order_the_run_closed_its_trades() -> None:
    trades = [_sell(1.0), _sell(2.0), _sell(3.0), _sell(-1.0), _sell(4.0), _sell(5.0), _sell(-2.0)]
    stats = _trade_stats(trades)
    assert stats["max_win_streak"] == 3
    assert stats["max_loss_streak"] == 1
    # An even close counts as a loss, so it joins a run of losses.
    even = _trade_stats([_sell(-1.0), _sell(0.0), _sell(1.0), _sell(0.0)])
    assert even["max_loss_streak"] == 2
    assert even["max_win_streak"] == 1
    assert _trade_stats([])["max_win_streak"] == 0
    assert _trade_stats([])["max_loss_streak"] == 0
