"""The best and the worst calendar day, week, month, quarter and year of a run."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import _period_extremes, compute_metrics

LENGTHS = ["D", "W", "M", "Q", "Y"]


def _run(returns: list[float], start: str = "2024-01-01") -> pd.Series:
    """Equity over business days, starting on a Monday, every period complete."""
    index = pd.bdate_range(start, periods=len(returns) + 1)
    return pd.Series(np.concatenate([[1.0], np.cumprod(1 + np.array(returns))]), index=index)


def test_the_first_complete_day_is_the_one_the_return_fell_on() -> None:
    # 2024-01-02, the second business day of a run that starts on the holiday-free
    # Monday 2024-01-01, is its first bar's return.
    equity = _run([0.01, -0.02, 0.005] + [0.0] * 252)

    day = _period_extremes(equity)["D"]

    assert day["best"] == pytest.approx(0.01, abs=1e-9)
    assert day["best_period"] == str(equity.index[1].date())
    assert day["worst"] == pytest.approx(-0.02, abs=1e-9)
    assert day["worst_period"] == str(equity.index[2].date())
    assert day["benchmark"] is None


def test_a_period_compounds_its_bars_and_is_named_by_its_calendar_slot() -> None:
    # January 2024 and four days of +1 % a bar, then flat through 2025: every
    # length's best is its own compound.
    equity = _run([0.01] * 25 + [0.0] * 500)

    reading = _period_extremes(equity)

    assert reading["M"]["best"] == pytest.approx(1.01**22 - 1, abs=1e-6)
    assert reading["M"]["best_period"] == "2024-01"
    # Three whole weeks hold five gaining bars; the first of them is named.
    assert reading["W"]["best"] == pytest.approx(1.01**5 - 1, abs=1e-6)
    assert reading["W"]["best_period"] == "2024-W02"
    # The quarter holds January's 22 gaining bars and February the 2nd's one.
    assert reading["Q"]["best"] == pytest.approx(1.01**25 - 1, abs=1e-6)
    assert reading["Q"]["best_period"] == "2024Q1"
    assert reading["Y"]["best_period"] == "2024"
    assert reading["D"]["best"] == pytest.approx(0.01, abs=1e-9)


def test_a_flat_tail_makes_the_flat_periods_the_worst_when_the_run_only_rose() -> None:
    equity = _run([0.01] * 21 + [0.0] * 520)

    reading = _period_extremes(equity)

    assert reading["M"]["worst"] == 0.0
    assert reading["M"]["worst_period"] == "2024-02"


def test_an_incomplete_period_at_either_end_is_left_out() -> None:
    # The run opens on 2024-05-30: May holds one return bar of +9 %, and the
    # run ends inside its last year, which has 253 of its 261 bars.
    equity = _run([0.09, -0.01] + [0.0] * 251, start="2024-05-30")

    reading = _period_extremes(equity)

    assert reading["M"]["worst_period"] == "2024-06"
    assert reading["M"]["worst"] == pytest.approx(-0.01, abs=1e-9)
    assert reading["M"]["best_period"] == "2024-07"
    assert reading["Y"] is None


def test_a_length_with_no_complete_period_states_nothing() -> None:
    reading = _period_extremes(_run([0.001] * 30))

    assert reading["W"]["best"] == pytest.approx(1.001**5 - 1, abs=1e-6)
    assert reading["Q"] is None
    assert reading["Y"] is None


def test_the_benchmark_is_read_over_its_own_periods() -> None:
    equity = _run([0.001] * 300)
    benchmark = _run([0.0] * 24 + [-0.05] + [0.0] * 300)

    month = _period_extremes(equity, benchmark)["M"]

    assert month["benchmark"] is not None
    assert month["benchmark"]["worst"] == pytest.approx(-0.05, abs=1e-9)
    assert month["benchmark"]["worst_period"] == "2024-02"


@pytest.mark.parametrize("length", sorted(LENGTHS))
def test_a_length_reads_once_the_run_covers_one_whole_period(length: str) -> None:
    # A run that opens on a period's first business day and closes on the one
    # after its last reads it; closing two bars sooner, the period is
    # incomplete and the length states nothing.
    period = pd.Period("2024-01-01", freq=length)
    days = pd.bdate_range(period.start_time, period.end_time.normalize())
    start = str(days[0].date())

    whole = _period_extremes(_run([0.001] * len(days), start))[length]
    short = _period_extremes(_run([0.001] * (len(days) - 2), start))[length]

    assert whole is not None
    assert short is None


def test_compute_metrics_states_the_table_and_a_run_without_dates_states_none() -> None:
    assert compute_metrics(_run([0.001] * 200))["period_extremes"]["M"] is not None
    assert compute_metrics(pd.Series([1.0, 1.1, 0.9, 1.2]))["period_extremes"] is None
