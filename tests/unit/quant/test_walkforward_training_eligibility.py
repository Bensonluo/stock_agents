"""Historical context belongs to signals, never to the scored account."""

from dataclasses import dataclass, replace

import pandas as pd
import pytest

from app.quant.backtest.engine import PortfolioBacktestConfig, run_portfolio_backtest
from app.quant.backtest.walkforward import (
    PurgedWalkForwardConfig,
    _fold_matrix_reading,
    _train_candidate,
    run_purged_walk_forward,
)
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.base import StrategySignal, generate_weight_schedule, zero_signal
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.time_series import DualMomentumStrategy
from tests.unit.quant.conftest import synthetic_panel


@dataclass
class HistoryStrategy:
    name: str = "history"
    family: str = "test"
    min_history: int = 100

    def generate_weights(self, panel, *, current_weights=None):
        if panel.n_bars < self.min_history:
            return zero_signal(self.name, panel, reason="insufficient_history")
        target = pd.Series(0.0, index=panel.symbols)
        target.iloc[0] = 0.25
        return StrategySignal(self.name, panel.dates[-1], target)


def test_earlier_bars_warm_indicators_but_are_not_scored():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    cfg = PurgedWalkForwardConfig(train_bars=100, test_bars=40, purge_bars=5,
                                 embargo_bars=5, rebalance_freq="monthly")
    result = run_purged_walk_forward(panel, {"history": HistoryStrategy}, wf_config=cfg)
    assert result.folds[0]["selected_candidate"] is None
    assert result.folds[0]["candidate_eligibility"]["history"]["status"] == "insufficient_history"
    valid = [f for f in result.folds if f["status"] == "ok"]
    assert valid
    first = valid[0]
    assert first["candidate_eligibility"]["history"]["required_history"] == 100
    assert first["selected_candidate"] == "history"
    assert result.oos_equity.index.min() == pd.Timestamp(first["test_start"])
    end = pd.Timestamp(first["train_end"])
    start = pd.Timestamp(first["train_start"])
    causal = panel.slice_until(end)
    schedule = generate_weight_schedule(HistoryStrategy(), causal, rebalance_freq="monthly")
    schedule = schedule.loc[(schedule.index >= start) & (schedule.index <= end)]
    reference = run_portfolio_backtest(
        panel.slice_range(start, end), schedule, config=PortfolioBacktestConfig(), strategy_name="history"
    )
    assert first["train_return"] == reference.metrics["total_return"]


def test_default_dual_momentum_eventually_gets_sufficient_prior_history():
    panel = synthetic_panel(end="2026-01-30", n_bars=504)
    cfg = PurgedWalkForwardConfig(train_bars=160, test_bars=50, purge_bars=5,
                                 embargo_bars=5, rebalance_freq="monthly")
    result = run_purged_walk_forward(panel, {"dual": DualMomentumStrategy}, wf_config=cfg)
    assert result.folds[0]["candidate_eligibility"]["dual"]["required_history"] == 258
    assert result.folds[0]["status"] == "no_eligible_candidate"
    assert any(fold["candidate_eligibility"]["dual"]["status"] == "eligible" for fold in result.folds)


def test_factor_lookback_is_included_even_when_strategy_min_history_is_shorter():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    strategy = CrossSectionalFactorStrategy(
        factor_names=("momentum_12_1",), min_history=90,
    )
    result, detail = _train_candidate(
        panel, 120, 280, lambda: strategy, "monthly", PortfolioBacktestConfig()
    )
    assert result is None
    assert detail["required_history"] == 253
    assert detail["status"] == "insufficient_history"


def test_future_prices_cannot_change_training_decision():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    cfg = PurgedWalkForwardConfig(train_bars=100, test_bars=40, purge_bars=5,
                                 embargo_bars=5, rebalance_freq="monthly")
    result = run_purged_walk_forward(panel, {"history": HistoryStrategy}, wf_config=cfg)
    fold = next(f for f in result.folds if f["status"] == "ok")
    test_start = pd.Timestamp(fold["test_start"])
    changed = panel.close.copy()
    changed.loc[test_start:] *= 3
    result2 = run_purged_walk_forward(replace(panel, close=changed), {"history": HistoryStrategy}, wf_config=cfg)
    f2 = result2.folds[fold["fold"]]
    assert f2["selected_candidate"] == fold["selected_candidate"]
    assert f2["train_sharpe"] == pytest.approx(fold["train_sharpe"])


def test_all_unqualified_does_not_select_a_winner():
    panel = synthetic_panel(end="2026-01-30", n_bars=260)
    cfg = PurgedWalkForwardConfig(train_bars=100, test_bars=40)
    result = run_purged_walk_forward(panel, {"history": lambda: HistoryStrategy(min_history=1000)}, wf_config=cfg)
    assert all(f["selected_candidate"] is None for f in result.folds)
    assert result.oos_equity.empty
    assert result.oos_metrics == {}
    assert result.deflated_sharpe is None


def test_eligible_cash_only_strategy_is_not_given_a_fake_sharpe_or_winner():
    class CashStrategy(HistoryStrategy):
        min_history = 1

        def generate_weights(self, panel, *, current_weights=None):
            return zero_signal(self.name, panel, reason="negative_absolute_momentum")

    panel = synthetic_panel(end="2026-01-30", n_bars=260)
    cfg = PurgedWalkForwardConfig(train_bars=100, test_bars=40)
    result = run_purged_walk_forward(
        panel, {"cash": lambda: CashStrategy(min_history=1)}, wf_config=cfg
    )
    assert all(f["status"] == "no_rankable_candidate" for f in result.folds)
    assert all(f["candidate_eligibility"]["cash"]["status"] == "eligible" for f in result.folds)
    assert all(f["candidate_eligibility"]["cash"]["ranking"] == "undefined_sharpe" for f in result.folds)
    assert result.oos_equity.empty


def test_pretraining_bars_do_not_create_hypothetical_holdings():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    observations = []

    class StatefulStrategy(HistoryStrategy):
        def generate_weights(self, panel, *, current_weights=None):
            observations.append((panel.dates[-1], current_weights is None))
            return super().generate_weights(panel, current_weights=current_weights)

    _train_candidate(panel, 160, 260, StatefulStrategy, "monthly", PortfolioBacktestConfig())
    assert observations
    assert observations[0][0] >= panel.dates[160]
    assert observations[0][1] is True
    assert observations[1][1] is False


def test_pbo_does_not_treat_an_undefined_sharpe_as_zero():
    rows = [
        {"a": 1.0, "b": None},
        {"a": 0.5, "b": None},
        {"a": -1.0, "b": None},
        {"a": 2.0, "b": None},
    ]
    assert _fold_matrix_reading(rows) is None


def test_fold_return_includes_first_test_day():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    cfg = PurgedWalkForwardConfig(train_bars=100, test_bars=40, purge_bars=5, embargo_bars=5)
    result = run_purged_walk_forward(panel, {"history": HistoryStrategy}, wf_config=cfg)
    for fold in result.folds:
        if fold["status"] != "ok":
            continue
        period = result.oos_returns.loc[fold["test_start"]:fold["test_end"]]
        expected = (1 + period).prod() - 1
        assert fold["test_return"] == pytest.approx(expected, abs=1e-6)


def test_later_fundamental_loss_invalidates_single_and_composite_candidates():
    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    start, end = 150, 260
    dates = panel.rebalance_dates("monthly")
    scored = dates[(dates >= panel.dates[start]) & (dates < panel.dates[end - 1])]
    assert len(scored) >= 3
    fundamentals = {
        key: pd.DataFrame(
            [[float(i + offset) for i in range(len(panel.symbols))]] * panel.n_bars,
            index=panel.dates, columns=panel.symbols,
        )
        for key, offset in (("roe_ttm", 1), ("book_equity", 10))
    }
    market_caps = pd.DataFrame(100.0, index=panel.dates, columns=panel.symbols)
    full = replace(panel, fundamentals=fundamentals, market_caps=market_caps)
    broken_funds = {key: value.copy() for key, value in fundamentals.items()}
    broken_funds["roe_ttm"].loc[scored[1]:] = float("nan")
    broken = replace(full, fundamentals=broken_funds)
    future_funds = {key: value.copy() for key, value in fundamentals.items()}
    future_funds["roe_ttm"].iloc[end:] = float("nan")
    future_broken = replace(full, fundamentals=future_funds)

    def strategy():
        return CrossSectionalFactorStrategy(
            name="fundamental",
            factor_names=("quality_roe_ttm", "value_bp"),
            min_history=1,
            neutralize_sector=False,
            require_fundamental_coverage=True,
        )

    for factory in (
        strategy,
        lambda: MultiStrategyAllocator(strategies=[strategy(), HistoryStrategy(min_history=1)]),
    ):
        result, detail = _train_candidate(full, start, end, factory, "monthly", PortfolioBacktestConfig())
        assert result is not None
        assert detail["status"] == "eligible"
        result, detail = _train_candidate(broken, start, end, factory, "monthly", PortfolioBacktestConfig())
        assert result is None
        assert detail["status"] == "missing_factor_data"
        assert detail["first_invalid"]["date"] == scored[1].strftime("%Y-%m-%d")
        assert detail["first_invalid"]["strategy"] == "fundamental"
        assert detail["first_invalid"]["missing_factors"] == ["quality_roe_ttm"]
        assert detail["invalid_count"] == len(scored) - 1
        result, detail = _train_candidate(
            future_broken, start, end, factory, "monthly", PortfolioBacktestConfig()
        )
        assert result is not None
        assert detail["status"] == "eligible"


def test_active_cash_during_training_is_not_data_loss():
    class ChangesToCash(HistoryStrategy):
        def generate_weights(self, panel, *, current_weights=None):
            if panel.dates[-1] >= cutoff:
                return zero_signal(self.name, panel, reason="negative_absolute_momentum")
            return super().generate_weights(panel, current_weights=current_weights)

    panel = synthetic_panel(end="2026-01-30", n_bars=360)
    start, end = 150, 260
    dates = panel.rebalance_dates("monthly")
    scored = dates[(dates >= panel.dates[start]) & (dates < panel.dates[end - 1])]
    cutoff = scored[1]
    result, detail = _train_candidate(
        panel, start, end, lambda: ChangesToCash(min_history=1), "monthly", PortfolioBacktestConfig()
    )
    assert result is not None
    assert detail["status"] == "eligible"
    assert "first_invalid" not in detail
