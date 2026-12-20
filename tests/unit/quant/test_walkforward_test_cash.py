from dataclasses import dataclass, replace

import pandas as pd
import pytest

from app.quant.backtest.walkforward import PurgedWalkForwardConfig, run_purged_walk_forward
from app.quant.strategies.base import StrategySignal, cash_reason_kind, zero_signal
from tests.unit.quant.conftest import synthetic_panel


@dataclass
class ConditionalStrategy:
    name: str = "conditional"
    family: str = "test"
    min_history: int = 1
    switch: int = 105
    reason: str = "missing_fundamentals"

    def generate_weights(self, panel, *, current_weights=None):
        if panel.n_bars >= self.switch:
            return zero_signal(self.name, panel, reason=self.reason)
        target = pd.Series(0.0, index=panel.symbols)
        target.iloc[0] = 0.25
        return StrategySignal(self.name, panel.dates[-1], target)


def run(panel, factory):
    return run_purged_walk_forward(
        panel,
        {"candidate": factory},
        wf_config=PurgedWalkForwardConfig(
            train_bars=100, test_bars=40, purge_bars=5, embargo_bars=5, rebalance_freq="monthly"
        ),
    )


@pytest.mark.parametrize(
    "reason,kind",
    [
        ("missing_fundamentals", "missing_data"),
        ("negative_absolute_momentum", "active_cash"),
        ("no_tradable_assets", "untradable"),
        ("not_known", "unknown"),
    ],
)
def test_cash_reason_is_recorded_on_first_test_signal(reason, kind):
    panel = synthetic_panel(end="2026-01-30", n_bars=150)
    fold = run(panel, lambda: ConditionalStrategy(reason=reason)).folds[0]
    cash = fold["test_cash"]
    assert fold["status"] == "ok"
    assert cash["counts"][kind] >= 1
    assert cash["rows"][0]["date"] == panel.dates[104].strftime("%Y-%m-%d")
    assert cash["rows"][0]["reason"] == reason
    assert cash_reason_kind(reason) == kind
    if kind == "missing_data":
        assert cash["first_active_cash"] is None
    if kind == "active_cash":
        assert cash["first_missing_data"] is None


def test_allocator_counts_cash_sleeves_even_when_another_sleeve_invests():
    from app.quant.strategies.allocator import MultiStrategyAllocator

    panel = synthetic_panel(end="2026-01-30", n_bars=150)

    def factory():
        return MultiStrategyAllocator(
            strategies=[
                ConditionalStrategy(name="cash"),
                ConditionalStrategy(name="invested", switch=1000),
            ]
        )

    cash = run(panel, factory).folds[0]["test_cash"]
    assert cash["counts"]["missing_data"] == cash["rebalances"]
    assert cash["book_cash_rebalances"] == 0
    assert cash["first_missing_data"]["sleeve"] == "cash"
    assert any(
        row["sleeve"] == "cash" and row["reason"] == "missing_fundamentals" for row in cash["rows"]
    )
    assert any(row["sleeve"] == "invested" and row["target_gross"] > 0 for row in cash["rows"])


def test_missing_test_open_is_disclosed_separately_from_cash_signals():
    panel = synthetic_panel(end="2026-01-30", n_bars=150)
    opens = panel.open.copy()
    opens.iloc[105, 0] = float("nan")
    fold = run(replace(panel, open=opens), lambda: ConditionalStrategy(switch=1000)).folds[0]
    blocked = fold["test_cash"]["blocked_orders"]
    assert blocked["by_reason"].get("missing_open", 0) >= 1, blocked
    assert blocked["first"] == {
        "date": panel.dates[105].strftime("%Y-%m-%d"),
        "symbol": panel.symbols[0],
        "reason": "missing_open",
    }
    assert fold["test_cash"]["counts"]["missing_data"] == 0


def test_route_carries_cash_reading_through_service(walkforward_rules_client):
    response = walkforward_rules_client.post(
        "/api/quant/walkforward",
        json={"universe": "cn_bluechip", "candidates": ["mean_reversion"]},
    )
    assert response.status_code == 200, response.text
    folds = response.json()["folds"]
    assert folds
    assert all("test_cash" in fold for fold in folds)
    assert any(fold["test_cash"] is not None for fold in folds)


def test_no_eligible_candidate_has_no_test_cash():
    panel = synthetic_panel(end="2026-01-30", n_bars=150)
    fold = run(panel, lambda: ConditionalStrategy(min_history=1000)).folds[0]
    assert fold["status"] == "no_eligible_candidate"
    assert fold["test_cash"] is None


def test_future_prices_do_not_change_training_or_cash_classification():
    panel = synthetic_panel(end="2026-01-30", n_bars=150)
    original = run(panel, ConditionalStrategy).folds[0]
    close = panel.close.copy()
    close.iloc[105:] *= 2
    changed = run(replace(panel, close=close), ConditionalStrategy).folds[0]
    assert changed["candidate_train_sharpes"] == original["candidate_train_sharpes"]
    assert changed["selected_candidate"] == original["selected_candidate"]
    assert changed["test_cash"]["counts"] == original["test_cash"]["counts"]


def test_dual_momentum_chooses_cash_when_absolute_momentum_turns_negative():
    from app.quant.strategies.time_series import DualMomentumStrategy

    panel = synthetic_panel(end="2026-01-30", n_bars=200)
    close = panel.close.copy()
    close.iloc[149:] *= 0.2
    panel = replace(panel, close=close)
    fold = run(
        panel,
        lambda: DualMomentumStrategy(
            lookbacks=(10,),
            skip_bars=0,
            vol_window=20,
        ),
    ).folds[1]
    assert fold["status"] == "ok"
    assert fold["test_cash"]["first_active_cash"]["reason"] == "negative_absolute_momentum"
    assert fold["test_cash"]["first_missing_data"] is None


def test_real_fundamental_strategy_reports_test_period_missing_data():
    from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy

    panel = synthetic_panel(end="2026-01-30", n_bars=150)
    fundamentals = {
        key: pd.DataFrame(
            [[float(i + offset) for i in range(len(panel.symbols))]] * panel.n_bars,
            index=panel.dates,
            columns=panel.symbols,
        )
        for key, offset in (("roe_ttm", 1), ("book_equity", 10))
    }
    for values in fundamentals.values():
        values.iloc[104:] = float("nan")
    caps = pd.DataFrame(100.0, index=panel.dates, columns=panel.symbols)
    caps.iloc[104:] = float("nan")
    panel = replace(panel, fundamentals=fundamentals, market_caps=caps)

    def factory():
        return CrossSectionalFactorStrategy(
            name="fundamental",
            factor_names=("quality_roe_ttm", "value_bp"),
            min_history=1,
            neutralize_sector=False,
            require_fundamental_coverage=True,
        )

    fold = run(panel, factory).folds[0]
    assert fold["status"] == "ok"
    cash = fold["test_cash"]
    assert cash["first_missing_data"]["date"] == panel.dates[104].strftime("%Y-%m-%d")
    assert cash["first_missing_data"]["reason"] == "missing_fundamentals"
    assert cash["first_active_cash"] is None
