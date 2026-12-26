"""The single-symbol walk-forward reads its indicators on the bars before a test window."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.backtest.engine import run_backtest
from app.backtest.walkforward import walk_forward


def _waves(bars: int = 400) -> pd.DataFrame:
    """A price that swings every 60 bars, so a slow average crosses a fast one now and then."""
    x = np.arange(bars)
    close = 100.0 + 8.0 * np.sin(2 * np.pi * x / 60.0) + 0.02 * x
    return pd.DataFrame(
        {"Open": close * 1.0005, "High": close * 1.01, "Low": close * 0.99, "Close": close, "Volume": 1e6},
        index=pd.bdate_range("2022-01-03", periods=bars),
    )


def test_a_test_window_shorter_than_the_slow_average_still_trades() -> None:
    result = walk_forward(
        _waves(),
        strategy="sma_crossover",
        param_grid={"sma_short": [5], "sma_long": [40]},
        train_bars=60,
        test_bars=20,
    )

    # Read on the 20 test bars alone a 40-bar average never exists; every window would sit in cash.
    assert result["windows"]
    assert any((w["test_return"] or 0.0) != 0.0 for w in result["windows"])


def test_a_window_reads_no_bar_after_it() -> None:
    data = _waves()
    short = data.iloc[:260]

    whole = walk_forward(
        data, strategy="sma_crossover", param_grid={"sma_short": [5], "sma_long": [40]}, train_bars=60, test_bars=20
    )
    cut = walk_forward(
        short, strategy="sma_crossover", param_grid={"sma_short": [5], "sma_long": [40]}, train_bars=60, test_bars=20
    )

    # The windows the shorter frame holds are the same read, to the bar.
    assert len(cut["windows"]) < len(whole["windows"])
    for w_cut, w_whole in zip(cut["windows"], whole["windows"][: len(cut["windows"])], strict=True):
        assert w_cut["test_return"] == w_whole["test_return"]
        assert w_cut["chosen_params"] == w_whole["chosen_params"]


def test_history_only_warms_the_indicators_and_is_not_traded() -> None:
    data = _waves(200)
    # The slow average crosses under the fast one around bar 119; a window around it holds it from 120.
    window = data.iloc[110:130]

    cold = run_backtest(window, strategy="sma_crossover", sma_short=5, sma_long=40)
    warm = run_backtest(
        window, strategy="sma_crossover", sma_short=5, sma_long=40, history=data.iloc[:110]
    )

    assert cold.bars == warm.bars == 20
    assert len(cold.trades) == 0
    assert warm.metrics["total_return"] != cold.metrics["total_return"]
    assert warm.trades and all(t["date"] >= str(window.index[0]) for t in warm.trades)
