"""The walk-forward page evidence response is a real service result on a synthetic panel."""

import warnings

from scripts.acceptance.build_walkforward_sample import build_response


def test_sample_response_carries_cash_reasons_coverage_and_reproducibility():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        response = build_response()
    folds = response["folds"]
    assert [fold["status"] for fold in folds] == ["ok"] * 3
    assert folds[0]["test_cash"]["blocked_orders"]["first"]["reason"] == "missing_open"
    assert folds[2]["test_cash"]["counts"]["missing_data"] == 2
    assert folds[2]["test_cash"]["first_missing_data"]["reason"] == "missing_fundamentals"
    assert response["oos_benchmark_status"] == "incomplete_prices"
    reasons = {row["reason"] for row in response["oos_benchmark_coverage"]["missing"]}
    assert "missing_previous_close" in reasons and "priced_outside_calendar" in reasons
    assert response["oos_benchmark_calendar"]["basis"] == "exchange_calendar"
    assert response["input_snapshot"]["reproducibility"]["full_reproduction"] is False
    assert response["input_archive"]["status"] == "ready"
    assert response["data_meta"]["loaded_symbols"] == response["input_snapshot"]["symbols"]
