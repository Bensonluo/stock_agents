from copy import deepcopy

import pytest

from app.quant.plans.comparison import compare_versions


def _version():
    return {
        "version": 1, "params": {"rebalance_freq": "monthly", "impact_coeff": "0.0000"},
        "experiment": {
            "id": "left", "kind": "fixed_combination",
            "comparison_basis": {
                "panel": "same", "panel_version": "v2", "market": "cn", "symbols": ["600000"],
                "start": "2026-03-05", "end": "2026-07-02", "bars": 80, "benchmark": "SYNTH",
                "formula": {"schema": "fixed"}, "execution": {"lot_size": 100},
                "cost_model": {"fixed": "0"},
            },
            "results_summary": {"total_return": "0.124321", "max_drawdown": "-0.031234"},
            "cost_attribution": {"total_friction": "0"},
        },
    }


@pytest.mark.parametrize(("field", "updated"), [
    ("market", "us"), ("panel_version", "v3"), ("panel", "new-price"),
    ("benchmark", None), ("formula", {"schema": "new"}), ("execution", {"lot_size": 1}),
    ("symbols", ["600519"]), ("cost_model", {"fixed": "2"}),
])
def test_incompatible_inputs_never_produce_attribution(field, updated):
    left, right = _version(), deepcopy(_version())
    right["version"] = 2
    right["experiment"]["comparison_basis"][field] = updated
    right["params"]["rebalance_freq"] = "weekly"
    comparison = compare_versions(left, right)
    assert not comparison["comparable"] and comparison["reasons"]
    assert comparison["single_variable"] is None
    assert all(row["delta"] is None for row in comparison["metrics"].values())


def test_amount_and_ratio_differences_preserve_precision_and_missing_values():
    left, right = _version(), _version()
    right["version"] = 2
    right["params"].update(impact_coeff=0, rebalance_freq="weekly")
    right["experiment"]["results_summary"].update(max_drawdown="0.024134", annualized_turnover="0")
    right["experiment"]["cost_attribution"]["total_friction"] = "12.0345"
    result = compare_versions(left, right)
    assert result["single_variable"] == "rebalance_freq"
    assert result["metrics"]["max_drawdown"]["delta"] == "-0.007100"
    assert result["metrics"]["total_friction"]["delta"] == "12.0345"
    assert result["metrics"]["annualized_turnover"] == {"left": None, "right": "0", "delta": None}
    right["params"]["impact_coeff"] = "0.5"
    multi = compare_versions(left, right)
    assert multi["single_variable"] is None
    assert multi["variables"] == ["impact_coeff", "rebalance_freq"]
