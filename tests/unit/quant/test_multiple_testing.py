"""The factor tearsheets are read together under one multiple-testing account.

A Factor Lab run tests every factor at every horizon, and each NW t-statistic on
its own answers a 5 % question. Harvey, Liu and Zhu (2016) read a new factor
against the trials that were made to find it; the conservative reading is the
Bonferroni bound, which holds the family-wise rate at ``alpha`` by comparing
each p-value with ``alpha / tests``.
"""

from __future__ import annotations

import pytest

from app.quant.factors.multiple_testing import multiple_testing_reading
from app.quant.service import evaluate_factors_on_panel
from tests.unit.quant.rules_api_support import synthetic_cn_panel


def _tearsheet(name: str, by_horizon: dict[str, float | None]) -> dict:
    horizons = {}
    for horizon, t in by_horizon.items():
        horizons[horizon] = {"ic": None if t is None else {"t_stat_nw": t}}
    return {"factor_name": name, "horizons": horizons}


class TestMultipleTestingReading:
    def test_one_family_of_tests_and_the_bonferroni_threshold(self):
        tearsheets = {
            "a": _tearsheet("a", {"5": 4.0, "20": None}),
            "b": _tearsheet("b", {"5": 1.0, "20": -3.5}),
        }

        reading = multiple_testing_reading(tearsheets)

        assert reading["alpha"] == 0.05
        assert reading["tests"] == 3
        assert reading["factors"] == 2
        assert reading["p_threshold"] == pytest.approx(0.05 / 3)
        cleared = {(row["factor"], row["horizon"]) for row in reading["rows"] if row["significant"]}
        assert cleared == {("a", 5), ("b", 20)}
        # A negative t-statistic is an inverse factor, not a failed one.
        row = next(r for r in reading["rows"] if r["factor"] == "b" and r["horizon"] == 20)
        assert row["p_value"] < 0.001
        assert row["p_adjusted"] == pytest.approx(min(1.0, row["p_value"] * 3))
        a5 = next(r for r in reading["rows"] if r["factor"] == "a" and r["horizon"] == 5)
        assert a5["t_stat_nw"] == 4.0
        b5 = next(r for r in reading["rows"] if r["factor"] == "b" and r["horizon"] == 5)
        assert b5["significant"] is False
        assert reading["cleared"] == 2
        # Four factor and horizon pairs were read, one without a t-statistic.
        assert reading["pairs"] == 4
        assert reading["unread"] == 1

    def test_a_t_statistic_that_is_not_a_finite_number_is_not_a_test(self):
        reading = multiple_testing_reading(
            {
                "a": _tearsheet("a", {"5": 4.0}),
                "b": _tearsheet("b", {"5": float("nan"), "20": float("inf")}),
            }
        )

        assert reading["tests"] == 1
        assert reading["pairs"] == 3
        assert reading["unread"] == 2
        assert [(r["factor"], r["horizon"]) for r in reading["rows"]] == [("a", 5)]

    def test_no_estimable_t_statistic_leaves_an_empty_reading(self):
        reading = multiple_testing_reading({"a": _tearsheet("a", {"5": None})})

        assert reading["tests"] == 0
        assert reading["rows"] == []
        assert reading["cleared"] == 0
        assert reading["p_threshold"] is None

    def test_rows_stay_in_factor_order_then_horizon_order(self):
        tearsheets = {
            "b": _tearsheet("b", {"20": 1.0, "5": 1.0}),
            "a": _tearsheet("a", {"5": 1.0}),
        }

        reading = multiple_testing_reading(tearsheets)

        assert [(r["factor"], r["horizon"]) for r in reading["rows"]] == [
            ("b", 5),
            ("b", 20),
            ("a", 5),
        ]


class TestFactorLabResponse:
    def test_the_reading_counts_every_factor_at_every_horizon(self):
        result = evaluate_factors_on_panel(
            synthetic_cn_panel(n_bars=100),
            factor_names=["reversal_5d", "volume_trend_20_60"],
            horizons=(1, 5),
        )

        reading = result["multiple_testing"]

        assert reading["factors"] == 2
        assert reading["tests"] <= 4
        assert {row["factor"] for row in reading["rows"]} <= {"reversal_5d", "volume_trend_20_60"}
        assert {row["horizon"] for row in reading["rows"]} <= {1, 5}
        assert len(reading["rows"]) == reading["tests"]


class TestTheWindowAFactorNeeds:
    def test_each_tearsheet_states_the_bars_its_factor_needs_and_the_window_it_got(self):
        from app.quant.factors.library import DEFAULT_REGISTRY

        result = evaluate_factors_on_panel(
            synthetic_cn_panel(n_bars=100),
            factor_names=["reversal_5d", "momentum_12_1"],
            horizons=(1, 5),
        )

        for name, sheet in result["tearsheets"].items():
            assert sheet["min_bars"] == DEFAULT_REGISTRY.get(name).min_bars
            assert sheet["window_bars"] == 100
        assert result["tearsheets"]["momentum_12_1"]["mean_coverage"] == 0.0
        assert result["tearsheets"]["reversal_5d"]["mean_coverage"] > 0.0
