"""A backtest response states the target its run ends on, beside the book it held.

``latest_weights`` is the book as marked at the last close: weights have drifted
since the last rebalance and whole lots kept part of the target out. The target
of the last row of the schedule is another quantity, and it is the one a paper
desk's live signal reads for the same panel, strategies and buffer. A response
that carried only the held book left the two to be told apart by guesswork.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from app.quant.service import compute_live_target_weights, run_backtest_on_panel
from tests.unit.quant.test_strategies import _make_multi_regime_panel

SETTINGS = {"strategy_ids": ["cross_sectional"], "rebalance_freq": "weekly"}


def _run(**overrides):
    return run_backtest_on_panel(
        _make_multi_regime_panel(n_bars=320, seed=13), **{**SETTINGS, **overrides}
    )


class TestLatestTarget:
    @pytest.mark.parametrize("buffer", [0.0, 0.5])
    def test_the_target_is_what_the_live_signal_reads(self, buffer):
        result = _run(selection_buffer=buffer)
        weights, _prices, _adv, _vols, _meta = compute_live_target_weights(
            _make_multi_regime_panel(n_bars=320, seed=13), selection_buffer=buffer, **SETTINGS
        )

        assert result["latest_target"] == weights

    def test_the_target_does_not_depend_on_the_order_rules(self):
        plain = _run()

        # A small account leaves most of the target out in lots; the target itself is unchanged.
        fitted = _run(initial_cash=20_000, turnover_deadband=0.2, fit_target_to_capital=True)

        assert fitted["latest_target"] == plain["latest_target"]
        assert sum(plain["latest_target"].values()) > 0

    def test_the_response_says_whether_the_last_target_was_ever_traded(self):
        """A schedule's last row is the panel's last bar: the run has no bar left to trade it on."""
        result = _run()

        panel = _make_multi_regime_panel(n_bars=320, seed=13)

        # The schedule's last row is on the panel's last bar.
        assert result["latest_target_date"] == panel.dates[-1].strftime("%Y-%m-%d")
        assert result["latest_target_executed"] is False

    def test_a_last_target_with_a_bar_after_it_is_traded(self, monkeypatch):
        real = run_backtest_on_panel.__globals__["backtest_multi_strategy"]

        def _stub(panel, allocator, **kwargs):
            res = real(panel, allocator, **kwargs)
            row = res.latest_target
            return replace(
                res, latest_target=pd.Series(row.to_numpy(), index=row.index, name=panel.dates[-3])
            )

        monkeypatch.setitem(run_backtest_on_panel.__globals__, "backtest_multi_strategy", _stub)

        result = run_backtest_on_panel(_make_multi_regime_panel(n_bars=320, seed=13), **SETTINGS)

        assert result["latest_target_executed"] is True
        assert result["latest_target_date"] == _make_multi_regime_panel(n_bars=320, seed=13).dates[
            -3
        ].strftime("%Y-%m-%d")

    def test_the_held_book_is_stated_apart_from_the_target(self):
        result = _run(initial_cash=20_000)

        # 20,000 in eight names leaves part of the target out of the book.
        assert sum(result["latest_weights"].values()) < sum(result["latest_target"].values())


def test_the_target_states_only_the_names_it_holds(monkeypatch):
    """A schedule row carries every name of the panel, most at zero; tiny values are rounding."""
    real = run_backtest_on_panel.__globals__["backtest_multi_strategy"]

    def _stub(panel, allocator, **kwargs):
        res = real(panel, allocator, **kwargs)
        row = pd.Series(0.0, index=res.latest_target.index)
        row.iloc[0], row.iloc[1] = 0.25, 1e-9
        return replace(res, latest_target=row)

    monkeypatch.setitem(run_backtest_on_panel.__globals__, "backtest_multi_strategy", _stub)

    target = run_backtest_on_panel(_make_multi_regime_panel(n_bars=320, seed=13), **SETTINGS)
    [name] = list(target["latest_target"])

    assert target["latest_target"] == {name: 0.25}
