"""The paper account's performance states the drawdown readings of its own curve."""

from __future__ import annotations

import pytest
from test_paper_monte_carlo import _history, _performance

READING_KEYS = (
    "longest_underwater_bars",
    "ending_underwater_bars",
    "ulcer_index",
    "martin_ratio",
    "recovery_factor",
    "gain_to_pain_ratio",
)


def test_the_stretches_under_water_are_counted_off_the_curve() -> None:
    rows = _history(120, seed=11)[0]
    equities = [row["equity"] for row in rows]
    longest = ending = run = 0
    for offset, equity in enumerate(equities):
        run = run + 1 if equity < max(equities[: offset + 1]) else 0
        longest = max(longest, run)
    ending = run

    metrics = _performance(rows)["portfolio_metrics"]

    assert set(READING_KEYS) <= set(metrics)
    assert metrics["longest_underwater_bars"] == longest
    assert metrics["ending_underwater_bars"] == ending
    assert metrics["ulcer_index"] > 0
    if metrics["martin_ratio"] is not None:
        assert metrics["martin_ratio"] == pytest.approx(
            metrics["cagr"] / metrics["ulcer_index"], abs=1e-6
        )
    if metrics["recovery_factor"] is not None:
        assert metrics["recovery_factor"] == pytest.approx(
            metrics["period_return"] / metrics["max_drawdown"], abs=1e-5
        )


def test_a_curve_that_fell_states_how_long_how_deep_and_what_it_earned() -> None:
    rows = _history(120, seed=11)[0]
    # Halved from its 60th mark on, so the curve stays under its peak to the end.
    for row in rows[60:]:
        row["equity"] *= 0.5

    metrics = _performance(rows)["portfolio_metrics"]

    # The stretch reaches back to wherever the curve last stood at its peak, and
    # the halving keeps it open to the end.
    assert metrics["longest_underwater_bars"] >= 60
    assert metrics["ending_underwater_bars"] == metrics["longest_underwater_bars"]
    assert metrics["ulcer_index"] > 0
    if metrics["martin_ratio"] is not None:
        assert metrics["martin_ratio"] == pytest.approx(
            metrics["cagr"] / metrics["ulcer_index"], abs=1e-6
        )
    if metrics["recovery_factor"] is not None:
        expected = metrics["period_return"] / metrics["max_drawdown"]
        assert metrics["recovery_factor"] == pytest.approx(expected, abs=1e-5)


def test_a_short_curve_states_no_reading_it_cannot_read() -> None:
    metrics = _performance(_history(2, seed=11)[0])["portfolio_metrics"]

    assert set(READING_KEYS) <= set(metrics)
    assert metrics["longest_underwater_bars"] == 0
    assert metrics["ulcer_index"] == 0
    assert metrics["martin_ratio"] is None
    assert metrics["recovery_factor"] is None
    assert metrics["gain_to_pain_ratio"] is None
