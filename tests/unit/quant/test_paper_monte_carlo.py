"""The paper account's performance states the shuffled-return reading of its curve."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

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
    assert metrics["skew"] is not None
    assert metrics["kurtosis"] is not None
    assert 0 <= metrics["sharpe_above_zero_prob"] <= 1
    assert metrics["tail_ratio"] is None or metrics["tail_ratio"] > 0


def test_a_short_curve_states_none_for_each_of_them() -> None:
    rows, _ = _history(12, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    assert metrics["sharpe_band"] is None
    assert metrics["stability"] is None
    assert metrics["sharpe_above_zero_prob"] is None
    assert metrics["skew"] is None
    assert metrics["kurtosis"] is None
    assert metrics["tail_ratio"] is None


def test_the_account_curve_states_its_risk_adjusted_readings() -> None:
    rows, _ = _history(120, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    reading = metrics["risk_adjusted"]
    assert set(reading) == {
        "autocorr_penalty",
        "smart_sharpe",
        "smart_sortino",
        "omega_ratio",
        "kelly_fraction",
        "common_sense_ratio",
    }
    assert reading["autocorr_penalty"] >= 1
    assert reading["smart_sharpe"] == pytest.approx(
        metrics["sharpe"] / reading["autocorr_penalty"], abs=1e-5
    )
    assert reading["kelly_fraction"] is not None


def test_a_short_curve_states_no_risk_adjusted_reading_but_keeps_the_penalty() -> None:
    rows, _ = _history(12, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]
    reading = metrics["risk_adjusted"]

    # the Sharpe ratio reads over two bars; only the readings that need a longer record wait
    assert reading["smart_sharpe"] == pytest.approx(
        metrics["sharpe"] / reading["autocorr_penalty"], abs=1e-5
    )
    assert reading["kelly_fraction"] is not None
    assert reading["autocorr_penalty"] >= 1


def test_the_account_curve_states_its_omega_curve() -> None:
    rows, _ = _history(120, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    curve = metrics["omega_curve"]
    assert curve["run"][0][0] == 0
    assert curve["benchmark"] is None


def test_a_short_account_curve_states_no_omega_curve() -> None:
    metrics = _performance(_history(12, seed=11)[0])["portfolio_metrics"]

    assert metrics["omega_curve"]["benchmark"] is None


def test_the_account_curve_states_its_rolling_windows() -> None:
    rows, _ = _history(120, seed=11)

    reading = _performance(rows)["portfolio_metrics"]["rolling_windows"]

    assert reading["rolling_windows_63"] == 120 - 63
    assert 0 <= reading["rolling_positive_share_63"] <= 1
    # A year of windows needs more bars than the account has.
    assert reading["rolling_windows_252"] is None
    assert reading["rolling_extremes"]["252"] is None


def test_a_curve_without_a_loss_states_no_omega_ratio() -> None:
    equities = 100_000.0 * np.cumprod(np.concatenate([[1.0], np.full(11, 1.001)]))
    rows = [
        {
            "as_of": (date(2026, 1, 5) + timedelta(days=offset)).isoformat(),
            "equity": round(float(equity), 4),
            "cash": round(float(equity), 4),
            "market_value": 0.0,
            "drawdown": 0.0,
            "daily_return": None if offset == 0 else 0.001,
            "positions_count": 0,
            "turnover": 0.0,
        }
        for offset, equity in enumerate(equities)
    ]

    reading = _performance(rows)["portfolio_metrics"]["risk_adjusted"]

    assert reading["omega_ratio"] is None
    assert reading["kelly_fraction"] is None


def test_the_account_curve_states_its_calendar_periods() -> None:
    rows, _ = _history(120, seed=11)

    metrics = _performance(rows)["portfolio_metrics"]

    extremes = metrics["period_extremes"]
    assert extremes["D"]["best"] >= extremes["D"]["worst"]
    wins = metrics["win_periods"]
    assert wins["D"]["periods"] >= 100
    assert 0 <= wins["D"]["wins"] <= wins["D"]["periods"]


def test_a_two_mark_curve_reads_its_one_day_and_no_longer_period() -> None:
    metrics = _performance(_history(2, seed=11)[0])["portfolio_metrics"]

    assert metrics["period_extremes"]["D"] is not None
    assert metrics["period_extremes"]["W"] is None
    assert metrics["win_periods"]["D"] == {"wins": 1, "periods": 1, "benchmark": None}
    assert metrics["win_periods"]["W"] is None


def test_the_benchmark_states_its_rolling_windows_on_the_account_dates() -> None:
    rows, _ = _history(120, seed=11)
    benchmark = {
        "dates": [row["as_of"] for row in rows],
        "close": [4000.0 * (1.0 + 0.001 * (i % 3)) for i in range(len(rows))],
    }

    performance = compute_paper_performance(
        account=_account(rows[-1]["equity"]),
        nav_history=rows,
        fills=[],
        orders=[],
        corporate_actions=[],
        benchmark_history=benchmark,
    )

    read = performance["benchmark_comparison"]["benchmark_rolling_windows"]
    assert read["rolling_windows_63"] == 120 - 63
    # The account's own reading is stated beside it, unchanged in shape.
    assert performance["portfolio_metrics"]["rolling_windows"]["rolling_windows_63"] == 57
    assert read["rolling_windows_252"] is None


def test_no_benchmark_states_no_benchmark_rolling_windows() -> None:
    rows, _ = _history(120, seed=11)

    comparison = _performance(rows)["benchmark_comparison"]

    assert comparison["benchmark_rolling_windows"] is None
