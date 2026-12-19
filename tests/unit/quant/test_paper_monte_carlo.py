"""The paper account's performance states the shuffled-return reading of its curve."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from app.quant.execution.models import PortfolioAccount
from app.quant.execution.performance import compute_paper_performance


def _history(count: int, seed: int) -> tuple[list[dict], float]:
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0004, 0.01, count - 1)
    equities = 100_000.0 * np.concatenate([[1.0], np.cumprod(1.0 + returns)])
    start = date(2026, 1, 5)
    rows: list[dict] = []
    for offset, equity in enumerate(equities):
        rows.append(
            {
                "as_of": (start + timedelta(days=offset)).isoformat(),
                "equity": round(float(equity), 4),
                "cash": round(float(equity), 4),
                "market_value": 0.0,
                "drawdown": 0.0,
                "daily_return": None if offset == 0 else float(returns[offset - 1]),
                "positions_count": 0,
                "turnover": 0.0,
            }
        )
    return rows, float(equities[-1])


def _account(equity: float) -> PortfolioAccount:
    return PortfolioAccount(
        account_id="desk-mc",
        name="Monte Carlo Desk",
        market="us",
        initial_cash=100_000.0,
        cash=equity,
        peak_equity=equity,
        kill_switch_active=False,
        positions={},
    )


def _performance(rows: list[dict]) -> dict:
    return compute_paper_performance(
        account=_account(rows[-1]["equity"]),
        nav_history=rows,
        fills=[],
        orders=[],
        corporate_actions=[],
    )


def test_a_long_curve_states_the_reading_and_it_reads_the_same_twice() -> None:
    rows, _ = _history(120, seed=11)

    first = _performance(rows)["portfolio_metrics"]["monte_carlo"]
    second = _performance(rows)["portfolio_metrics"]["monte_carlo"]

    assert first == second
    assert first is not None
    assert first["sims"] == 1000
    assert 0 <= first["max_drawdown_median"] <= first["max_drawdown_p95"]
    assert 1 / 1000 <= first["run_max_drawdown_share"] <= 1.0


def test_a_short_curve_states_none_rather_than_a_reading() -> None:
    rows, _ = _history(12, seed=11)

    assert _performance(rows)["portfolio_metrics"]["monte_carlo"] is None


def test_a_long_curve_states_how_firmly_its_sharpe_is_read() -> None:
    rows, _ = _history(120, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    band = metrics["sharpe_band"]
    assert band is not None and band["samples"] == 1000
    assert band["p5"] <= band["median"] <= band["p95"]
    assert metrics["stability"] is not None and 0 <= metrics["stability"] <= 1
    assert metrics["sharpe_above_zero_prob"] is not None
    assert 0 <= metrics["sharpe_above_zero_prob"] <= 1
    assert metrics["tail_ratio"] is None or metrics["tail_ratio"] > 0


def test_a_short_curve_states_none_for_each_of_them() -> None:
    rows, _ = _history(12, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    assert metrics["sharpe_band"] is None
    assert metrics["stability"] is None
    assert metrics["sharpe_above_zero_prob"] is None
    assert metrics["tail_ratio"] is None
