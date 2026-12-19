"""Factor coverage comes from the same preprocessed signals used in each fold."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.backtest.walkforward import _train_candidate
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from tests.unit.quant.conftest import synthetic_panel


def _panel():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    values = pd.DataFrame(
        np.tile(np.arange(1.0, len(panel.symbols) + 1), (panel.n_bars, 1)),
        index=panel.dates,
        columns=panel.symbols,
    )
    return replace(panel, fundamentals={"roe_ttm": values})


def _strategy():
    return CrossSectionalFactorStrategy(
        name="fundamental",
        factor_names=("quality_roe_ttm",),
        min_history=1,
        neutralize_sector=False,
        require_fundamental_coverage=True,
    )


def _scored_dates(panel):
    dates = panel.rebalance_dates("monthly")
    return dates[(dates >= panel.dates[150]) & (dates < panel.dates[259])]


@pytest.mark.parametrize("composite", [False, True])
def test_partial_factor_coverage_is_observed_on_actual_rebalance_without_exclusion(composite):
    panel = _panel()
    scored = _scored_dates(panel)
    funds = {name: frame.copy() for name, frame in panel.fundamentals.items()}
    funds["roe_ttm"].loc[scored[1], list(panel.symbols[:4])] = np.nan
    panel = replace(panel, fundamentals=funds)
    def factory():
        return MultiStrategyAllocator(strategies=[_strategy()]) if composite else _strategy()
    result, detail = _train_candidate(panel, 150, 260, factory, "monthly", PortfolioBacktestConfig())
    assert result is not None
    assert detail["status"] == "eligible"
    summary = detail["factor_coverage"]
    assert summary["basis"] == "postprocessed_finite_scores_among_tradable_candidates"
    assert summary["factors_total"] == 1
    row = summary["rows"][0]
    assert row["strategy"] == "fundamental"
    assert row["factor"] == "quality_roe_ttm"
    assert row["min_valid"] == 4
    assert row["min_eligible"] == 8
    assert row["min_ratio"] == 0.5
    assert row["min_date"] == scored[1].strftime("%Y-%m-%d")
    assert row["observations"] == len(scored)


def test_nontradable_names_are_not_in_the_factor_denominator():
    panel = _panel()
    close = panel.close.copy()
    close.iloc[-1, :2] = np.nan
    signal = _strategy().generate_weights(replace(panel, close=close))
    counts = signal.metadata["factor_coverage"]["quality_roe_ttm"]
    assert counts == {"eligible": 6, "valid": 6, "ratio": 1.0}


def test_zero_denominator_and_missing_fundamental_keep_coverage_on_early_return():
    panel = _panel()
    close = panel.close.copy()
    close.iloc[-1] = np.nan
    signal = _strategy().generate_weights(replace(panel, close=close))
    assert signal.metadata["factor_coverage"]["quality_roe_ttm"] == {
        "eligible": 0, "valid": 0, "ratio": None,
    }
    assert signal.metadata["reason"] == "missing_fundamentals"


def test_zero_dispersion_does_not_masquerade_as_raw_missing_data():
    panel = _panel()
    funds = {"roe_ttm": pd.DataFrame(1.0, index=panel.dates, columns=panel.symbols)}
    signal = _strategy().generate_weights(replace(panel, fundamentals=funds))
    assert signal.metadata["factor_coverage"]["quality_roe_ttm"] == {
        "eligible": 8, "valid": 0, "ratio": 0.0,
    }
    assert signal.metadata["reason"] == "missing_fundamentals"


def test_future_factor_changes_do_not_change_training_coverage():
    panel = _panel()
    funds = {name: frame.copy() for name, frame in panel.fundamentals.items()}
    funds["roe_ttm"].iloc[260:] = np.nan
    original = _train_candidate(panel, 150, 260, _strategy, "monthly", PortfolioBacktestConfig())
    changed = _train_candidate(
        replace(panel, fundamentals=funds), 150, 260, _strategy, "monthly", PortfolioBacktestConfig()
    )
    assert original[1]["factor_coverage"] == changed[1]["factor_coverage"]


def test_no_valid_scores_early_return_keeps_factor_coverage():
    panel = _panel()
    funds = {"roe_ttm": pd.DataFrame(1.0, index=panel.dates, columns=panel.symbols)}
    strategy = replace(_strategy(), require_fundamental_coverage=False)
    signal = strategy.generate_weights(replace(panel, fundamentals=funds))
    assert signal.metadata["reason"] == "no_valid_scores"
    assert signal.metadata["factor_coverage"]["quality_roe_ttm"]["valid"] == 0
