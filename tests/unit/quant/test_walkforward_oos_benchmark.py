"""The benchmark path of a walk-forward's stitched out-of-sample curve."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import compute_metrics
from app.quant.backtest.walkforward import (
    PurgedWalkForwardConfig,
    PurgedWalkForwardResult,
    generate_purged_splits,
)
from app.quant.data.panel import MarketPanel
from app.quant.service import run_walkforward_on_panel
from app.quant.strategies.base import StrategySignal
from tests.unit.quant.rules_api_support import synthetic_cn_panel


def _with_a_benchmark(panel: MarketPanel, seed: int = 5) -> MarketPanel:
    rng = np.random.default_rng(seed)
    path = pd.Series(
        100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, len(panel.dates)))), index=panel.dates
    )
    return dataclasses.replace(panel, benchmark_close=path)


@pytest.fixture(autouse=True)
def _eligible_candidate(monkeypatch):
    class StableStrategy:
        name = "stable"
        family = "test"
        min_history = 1

        def generate_weights(self, panel, *, current_weights=None):
            return StrategySignal(
                strategy_name=self.name, as_of=panel.dates[-1],
                target_weights=pd.Series(0.5 / len(panel.symbols), index=panel.symbols),
            )

    monkeypatch.setattr("app.quant.service._candidate_factory", lambda _name: StableStrategy)


def test_the_response_states_the_benchmark_path_of_the_out_of_sample_curve():
    bare = run_walkforward_on_panel(synthetic_cn_panel(), candidates=("stable",))

    assert bare["oos_benchmark_equity"] is None
    assert bare["oos_benchmark_status"] == "not_provided"

    response = run_walkforward_on_panel(
        _with_a_benchmark(synthetic_cn_panel()), candidates=("stable",)
    )
    path = response["oos_benchmark_equity"]

    assert isinstance(path, list)
    assert response["oos_benchmark_status"] == "available"
    assert len(path) == len(response["oos_equity"])
    # Both paths cover the same dates; the first point includes that day's return.
    assert [point["date"] for point in path] == [p["date"] for p in response["oos_equity"]]
    panel = _with_a_benchmark(synthetic_cn_panel())
    first_date = pd.Timestamp(path[0]["date"])
    first_index = panel.dates.get_loc(first_date)
    first_return = panel.benchmark_close.iloc[first_index] / panel.benchmark_close.iloc[first_index - 1]
    assert path[0]["equity"] == pytest.approx(1_000_000 * first_return, abs=0.01)
    ratios = [b["equity"] / a["equity"] for a, b in zip(path, path[1:], strict=False)]
    assert any(r != 1.0 for r in ratios)


def test_gap_return_does_not_enter_benchmark_but_first_test_day_does():
    panel = synthetic_cn_panel(n_bars=280)
    config = PurgedWalkForwardConfig(train_bars=160, test_bars=50, purge_bars=5, embargo_bars=5)
    splits = generate_purged_splits(panel.n_bars, config)
    assert len(splits) == 2

    def run_with_jump(index: int | None) -> dict:
        prices = pd.Series(100.0, index=panel.dates)
        if index is not None:
            prices.iloc[index:] = 110.0
        return run_walkforward_on_panel(
            dataclasses.replace(panel, benchmark_close=prices),
            candidates=("stable",), train_bars=160, test_bars=50,
            purge_bars=5, embargo_bars=5,
        )

    flat = run_with_jump(None)
    gap = run_with_jump(splits[0].test_end)
    first_test = run_with_jump(splits[0].test_start)
    assert flat["oos_metrics"]["total_return"] == gap["oos_metrics"]["total_return"]
    assert flat["oos_metrics"]["total_return"] == pytest.approx(
        flat["oos_equity"][-1]["equity"] / 1_000_000 - 1, abs=1e-6
    )
    assert flat["oos_metrics"]["excess_vs_benchmark"] == gap["oos_metrics"]["excess_vs_benchmark"]
    assert first_test["oos_benchmark_equity"][0]["equity"] == pytest.approx(1_100_000)
    assert first_test["oos_metrics"]["excess_vs_benchmark"] == pytest.approx(
        flat["oos_metrics"]["excess_vs_benchmark"] - 0.1, abs=1e-6
    )


def test_missing_previous_close_disables_comparison_without_looking_forward():
    panel = synthetic_cn_panel(n_bars=280)
    prices = pd.Series(100.0, index=panel.dates)
    prices.iloc[164] = np.nan  # the day immediately before the first test day
    response = run_walkforward_on_panel(
        dataclasses.replace(panel, benchmark_close=prices),
        candidates=("stable",), train_bars=160, test_bars=50,
        purge_bars=5, embargo_bars=5,
    )
    assert response["oos_benchmark_equity"] is None
    assert response["oos_benchmark_status"] == "incomplete_prices"
    assert response["oos_metrics"]["excess_vs_benchmark"] is None
    assert response["oos_equity"]


def test_no_eligible_candidate_reports_no_test_periods(monkeypatch):
    from app.quant.strategies.time_series import DualMomentumStrategy

    monkeypatch.setattr("app.quant.service._candidate_factory", lambda _name: DualMomentumStrategy)
    panel = _with_a_benchmark(synthetic_cn_panel(n_bars=280))
    response = run_walkforward_on_panel(
        panel,
        candidates=("dual_momentum",), train_bars=160, test_bars=50,
        purge_bars=5, embargo_bars=5,
    )
    assert response["oos_equity"] == []
    assert response["oos_benchmark_equity"] is None
    assert response["oos_benchmark_status"] == "no_test_periods"


def test_first_test_day_loss_is_in_drawdown_episode_and_chart_anchor(monkeypatch):
    panel = _with_a_benchmark(synthetic_cn_panel(n_bars=280))
    dates = panel.dates[165:167]
    equity = pd.Series([900_000.0, 1_000_000.0], index=dates)
    anchor = pd.Series([1_000_000.0], index=panel.dates[164:165])
    metrics = compute_metrics(pd.concat([anchor, equity]), initial_cash=1_000_000)
    result = PurgedWalkForwardResult(
        folds=[], oos_equity=equity, oos_returns=pd.Series([-0.1, 1 / 9], index=dates),
        oos_metrics=metrics, trial_sharpes=[], configs_tested=1, deflated_sharpe=None,
        is_vs_oos_degradation=None,
    )
    monkeypatch.setattr("app.quant.service.run_purged_walk_forward", lambda *args, **kwargs: result)
    response = run_walkforward_on_panel(panel, candidates=("stable",))
    assert response["oos_initial_equity"] == {
        "date": panel.dates[164].strftime("%Y-%m-%d"), "equity": 1_000_000.0,
    }
    assert response["oos_drawdown_episodes"][0]["depth"] == pytest.approx(0.1)
    assert response["oos_drawdown_episodes"][0]["depth"] == response["oos_metrics"]["max_drawdown"]
    assert [point["date"] for point in response["oos_equity"]] == [
        date.strftime("%Y-%m-%d") for date in dates
    ]
