"""Each selected test candidate starts from cash, not pre-selection trades."""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.engine import PortfolioBacktestConfig, run_portfolio_backtest
from app.quant.backtest.walkforward import (
    PurgedWalkForwardConfig,
    _eval_candidate,
    run_purged_walk_forward,
)
from app.quant.strategies.base import StrategySignal
from tests.unit.quant.conftest import synthetic_panel
from tests.unit.quant.rules_api_support import synthetic_cn_panel


@dataclass
class TrackingStrategy:
    name: str = "tracking"
    family: str = "test"
    min_history: int = 1
    calls = None

    def generate_weights(self, panel, *, current_weights=None):
        if self.calls is not None:
            self.calls.append((panel.dates[-1], current_weights is None))
        weights = pd.Series(0.0, index=panel.symbols)
        weights.iloc[0] = 0.5
        return StrategySignal(self.name, panel.dates[-1], weights)


def test_test_window_starts_in_cash_with_causal_signal_and_costs():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    start = 165
    close = panel.close.copy()
    close.iloc[start] = panel.open.iloc[start]
    panel = replace(panel, close=close)
    calls = []
    def factory():
        strategy = TrackingStrategy()
        strategy.calls = calls
        return strategy

    result = _eval_candidate(panel, factory, "monthly", PortfolioBacktestConfig(), test_start=start)
    assert calls[0] == (panel.dates[start - 1], True)
    assert all(date >= panel.dates[start - 1] for date, _ in calls)
    assert result.daily_returns.iloc[:start].eq(0).all()
    assert result.trades[0]["date"] == panel.dates[start].strftime("%Y-%m-%d")
    assert result.daily_returns.iloc[start] < 0  # costs even when open equals close


def test_untradable_first_day_is_not_prefilled_by_earlier_positions():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    start = 165
    open_prices = panel.open.copy()
    open_prices.iloc[start, 0] = float("nan")
    result = _eval_candidate(replace(panel, open=open_prices), TrackingStrategy, "monthly",
                             PortfolioBacktestConfig(), test_start=start)
    assert result.daily_returns.iloc[:start + 1].eq(0).all()
    assert all(trade["date"] > panel.dates[start].strftime("%Y-%m-%d") for trade in result.trades)


def test_first_target_does_not_see_first_test_day():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    start = 165
    seen = []

    class ObservingStrategy(TrackingStrategy):
        def generate_weights(self, panel, *, current_weights=None):
            seen.append((panel.dates[-1], panel.close.iloc[-1, 0]))
            return super().generate_weights(panel, current_weights=current_weights)

    _eval_candidate(panel, ObservingStrategy, "monthly", PortfolioBacktestConfig(), test_start=start)
    baseline = seen[0]
    seen.clear()
    close = panel.close.copy()
    close.iloc[start:] *= 5
    _eval_candidate(replace(panel, close=close), ObservingStrategy, "monthly",
                    PortfolioBacktestConfig(), test_start=start)
    assert baseline == seen[0]
    assert baseline[0] == panel.dates[start - 1]


@pytest.mark.parametrize("field", ["close", "high", "low", "volume"])
def test_open_fills_never_read_later_same_day_data(field):
    panel = synthetic_cn_panel(n_bars=280)
    start = 165
    targets = pd.DataFrame(0.0, index=[panel.dates[start - 1]], columns=panel.symbols)
    targets.iloc[0, 0] = 0.5
    base = run_portfolio_backtest(
        panel, targets, execution_assumptions="causal_open"
    )
    modified = getattr(panel, field).copy()
    modified.iloc[start, :] = 0 if field == "volume" else np.nan
    other = run_portfolio_backtest(
        replace(panel, **{field: modified}), targets, execution_assumptions="causal_open"
    )
    day = panel.dates[start].strftime("%Y-%m-%d")
    assert [t for t in base.trades if t["date"] == day]
    assert [t for t in base.trades if t["date"] == day] == [
        t for t in other.trades if t["date"] == day
    ]
    assert [t for t in base.blocked_orders if t["date"] == day] == [
        t for t in other.blocked_orders if t["date"] == day
    ]


def test_open_limit_and_missing_reference_block_without_daily_extremes():
    panel = synthetic_cn_panel(n_bars=280)
    start = 165
    opening = panel.open.copy()
    opening.iloc[start, 0] = panel.close.iloc[start - 1, 0] * 1.1
    targets = pd.DataFrame(0.0, index=[panel.dates[start - 1]], columns=panel.symbols)
    targets.iloc[0, 0] = 0.5
    at_limit = run_portfolio_backtest(replace(panel, open=opening), targets,
                                      execution_assumptions="causal_open")
    day = panel.dates[start].strftime("%Y-%m-%d")
    assert any(x["date"] == day and x["reason"] == "limit_up" for x in at_limit.blocked_orders)
    assert not any(x["date"] == day for x in at_limit.trades)

    close = panel.close.copy()
    close.iloc[start - 1, 0] = np.nan
    unknown = run_portfolio_backtest(replace(panel, close=close), targets,
                                    execution_assumptions="causal_open")
    assert any(x["date"] == day and x["reason"] == "missing_limit_reference"
               for x in unknown.blocked_orders)
    assert not any(x["date"] == day for x in unknown.trades)


@pytest.mark.parametrize("missing_reference", [False, True])
def test_open_sell_blocks_limit_down_or_missing_reference(missing_reference):
    panel = synthetic_cn_panel(n_bars=280)
    start, sell = 165, 167
    opening = panel.open.copy()
    opening.iloc[start, 0] = panel.close.iloc[start - 1, 0]
    opening.iloc[sell, 0] = panel.close.iloc[sell - 1, 0] * 0.9
    close = panel.close.copy()
    if missing_reference:
        close.iloc[sell - 1, 0] = np.nan
    targets = pd.DataFrame(0.0, index=[panel.dates[start - 1], panel.dates[sell - 1]],
                           columns=panel.symbols)
    targets.iloc[0, 0] = 0.5
    result = run_portfolio_backtest(replace(panel, open=opening, close=close), targets,
                                    execution_assumptions="causal_open")
    buy_day = panel.dates[start].strftime("%Y-%m-%d")
    sell_day = panel.dates[sell].strftime("%Y-%m-%d")
    assert any(x["date"] == buy_day and x["action"] == "buy" for x in result.trades)
    reason = "missing_limit_reference" if missing_reference else "limit_down"
    assert any(x["date"] == sell_day and x["reason"] == reason for x in result.blocked_orders)
    assert not any(x["date"] == sell_day and x["action"] == "sell" for x in result.trades)


def test_pbo_candidates_all_start_at_same_test_boundary(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    import app.quant.backtest.walkforward as wf
    original = wf._eval_candidate
    checked = []

    def audited(panel, factory, freq, config, *, test_start, audit=None):
        result = original(panel, factory, freq, config, test_start=test_start, audit=audit)
        assert result.daily_returns.iloc[:test_start].eq(0).all()
        assert all(t["date"] >= panel.dates[test_start].strftime("%Y-%m-%d") for t in result.trades)
        checked.append((test_start, factory().name))
        return result

    monkeypatch.setattr(wf, "_eval_candidate", audited)
    result = run_purged_walk_forward(
        panel, {"a": lambda: TrackingStrategy(name="a"), "b": lambda: TrackingStrategy(name="b")},
        wf_config=PurgedWalkForwardConfig(train_bars=160, test_bars=50), estimate_pbo=True,
    )
    assert result.folds
    assert any(f["status"] == "ok" for f in result.folds)
    assert len(checked) == 2 * sum(f["status"] == "ok" for f in result.folds)
    assert all({name for start, name in checked if start == s} == {"a", "b"}
               for s in {start for start, _ in checked})
