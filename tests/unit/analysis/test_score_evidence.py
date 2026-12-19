"""The fundamental scores state one evidence record per metric they read.

A component score is thresholds over snapshot metrics; the record names the
metric, its value and the band it earned, so a reader can check the score.
"""

from app.analysis.fundamental.scoring import (
    _PROFITABILITY_SPECS,
    _tier_points,
    analyze_fundamental_scoring,
)
from app.services.report_service import ReportService

METRICS = {"roe": 0.22, "pe_ratio": 12.0, "debt_to_equity": 0.3, "revenue_growth": 0.08}


def _result() -> dict:
    return analyze_fundamental_scoring({"TEST": {"metrics": METRICS}})["TEST"]


def test_one_record_per_metric_read() -> None:
    records = _result()["score_evidence"]

    assert [record["name"] for record in records] == [
        "roe",
        "pe_ratio",
        "debt_to_equity",
        "revenue_growth",
    ]
    assert all(record["value"] == METRICS[record["name"]] for record in records)
    assert all(record["source"] == "financial_metrics" for record in records)


def test_a_record_states_the_band_it_earned() -> None:
    by_name = {record["name"]: record for record in _result()["score_evidence"]}

    roe = by_name["roe"]
    assert roe["params"] == {"component": "profitability", "points": 40, "max_points": 40}
    assert "0.22" in roe["formula"] and "0.2" in roe["formula"]
    growth = by_name["revenue_growth"]
    assert growth["params"] == {"component": "growth", "points": 30, "max_points": 50}


def test_points_match_what_the_score_read() -> None:
    records = _result()["score_evidence"]

    for record in records:
        spec = (
            next(s for s in _PROFITABILITY_SPECS if s[0] == record["name"])
            if (record["params"]["component"] == "profitability")
            else None
        )
        if spec:
            key, max_points, direction, tiers = spec
            assert record["params"]["points"] == _tier_points(METRICS[key], direction, tiers)


def test_a_metric_outside_every_band_is_still_stated() -> None:
    records = analyze_fundamental_scoring({"TEST": {"metrics": {"pe_ratio": -5}}})["TEST"][
        "score_evidence"
    ]

    assert len(records) == 1
    assert records[0]["params"]["points"] == 0
    assert records[0]["quality"] == "verified"
    assert "outside every band" in records[0]["formula"]


def test_no_metrics_state_no_records() -> None:
    assert analyze_fundamental_scoring({"TEST": {"metrics": {}}})["TEST"]["score_evidence"] == []


def test_report_drawer_lists_the_score_records() -> None:
    data = {
        "symbols": ["TEST"],
        "query": "q",
        "fundamental_analysis": {"TEST": _result()},
    }

    names = [r["name"] for r in ReportService.build_sections(data)["evidence_index"]["TEST"]]

    assert names == ["roe", "pe_ratio", "debt_to_equity", "revenue_growth"]
