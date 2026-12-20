"""Missing risk evidence must never become a medium-risk verdict."""

import pytest

from app.services.report_service import ReportService


@pytest.mark.parametrize("risk", [None, {}, {"risk_by_symbol": {}}, {"TEST": {}}])
def test_missing_risk_is_unavailable_in_section_and_summary(risk):
    data = {"symbols": ["TEST"], "query": "分析 TEST", "risk_assessment": risk}
    report = ReportService.build_report(data)
    assert report["sections"]["risk_analysis"]["overall_risk"] == "insufficient_data"
    assert "整体风险水平: 暂无" in report["executive_summary"]
    assert "整体风险水平: 中" not in report["executive_summary"]
    entry = report["sections"]["risk_analysis"]["by_symbol"].get("TEST")
    if entry is not None:
        assert entry["risk_score"] is None and entry["risk_level"] is None


def test_explicit_medium_and_real_zero_remain_evidence():
    data = {"symbols": ["TEST"], "query": "分析 TEST", "risk_assessment": {
        "overall_risk_level": "medium", "risk_by_symbol": {
            "TEST": {"risk_level": "low", "risk_score": 0},
        },
    }}
    report = ReportService.build_report(data)
    risk = report["sections"]["risk_analysis"]
    assert risk["overall_risk"] == "medium"
    assert risk["by_symbol"]["TEST"]["risk_score"] == 0
    assert "整体风险水平: 中" in report["executive_summary"]


def test_explicit_insufficient_data_is_not_overridden_by_placeholder_score():
    data = {"symbols": ["TEST"], "query": "分析 TEST", "risk_assessment": {
        "overall_risk_level": "insufficient_data", "risk_by_symbol": {
            "TEST": {"risk_level": "insufficient_data", "risk_score": 50},
        },
    }}
    report = ReportService.build_report(data)
    risk = report["sections"]["risk_analysis"]
    assert risk["overall_risk"] == "insufficient_data"
    assert risk["by_symbol"]["TEST"]["risk_score"] is None
    assert "整体风险水平: 暂无" in report["executive_summary"]


@pytest.mark.parametrize("overall", [None, "medium"])
def test_insufficient_score_status_overrides_placeholder_level(overall):
    data = {"symbols": ["TEST"], "query": "分析 TEST", "risk_assessment": {
        "overall_risk_level": overall, "risk_by_symbol": {
            "TEST": {"risk_level": "medium", "risk_score": 50,
                     "risk_score_status": "insufficient_data"},
        },
    }}
    report = ReportService.build_report(data)
    risk = report["sections"]["risk_analysis"]
    assert risk["overall_risk"] == "insufficient_data"
    assert risk["by_symbol"]["TEST"]["risk_level"] == "insufficient_data"
    assert risk["by_symbol"]["TEST"]["risk_score"] is None
    assert "整体风险水平: 暂无" in report["executive_summary"]


def test_flat_react_risk_only_uses_actual_score():
    report = ReportService.build_report({"symbols": ["TEST"], "query": "分析 TEST",
        "risk_assessment": {"TEST": {"risk_score": 0, "risk_level": "low"}}})
    assert report["sections"]["risk_analysis"]["overall_risk"] == "low"


def test_partial_symbol_coverage_does_not_claim_overall_risk():
    report = ReportService.build_report({"symbols": ["A", "B"], "query": "分析 A B",
        "risk_assessment": {"A": {"risk_score": 0, "risk_level": "low"}, "B": {}}})
    assert report["sections"]["risk_analysis"]["overall_risk"] == "insufficient_data"


@pytest.mark.parametrize("risk_by_symbol", [
    {"A": {"risk_score": 10, "risk_level": "low"}},
    {"A": {"risk_score": 10, "risk_level": "low"}, "B": {}},
    {"A": {"risk_score": 10, "risk_level": "low"},
     "B": {"risk_score": float("nan"), "risk_level": "low"}},
    {"A": {"risk_score": 10, "risk_level": "low"},
     "B": {"risk_score": 1e308, "risk_level": "low"}},
])
def test_explicit_summary_cannot_hide_missing_symbol_or_invalid_score(risk_by_symbol):
    portfolio = {"portfolio_risk_level": "low"}
    report = ReportService.build_report({"symbols": ["A", "B"], "query": "分析 A B",
        "risk_assessment": {"overall_risk_level": "low", "risk_by_symbol": risk_by_symbol,
                            "portfolio_risk": portfolio}})
    risk = report["sections"]["risk_analysis"]
    assert risk["overall_risk"] == "insufficient_data"
    assert risk["portfolio_risk"] == portfolio
    assert "整体风险水平: 暂无" in report["executive_summary"]


def test_complete_explicit_portfolio_risk_is_preserved():
    data = {"symbols": ["A", "B"], "query": "分析 A B", "risk_assessment": {
        "overall_risk_level": "medium", "risk_by_symbol": {
            "A": {"risk_score": 0, "risk_level": "low"},
            "B": {"risk_score": 50, "risk_level": "medium"},
        }, "portfolio_risk": {"portfolio_risk_level": "medium"},
    }}
    risk = ReportService.build_report(data)["sections"]["risk_analysis"]
    assert risk["overall_risk"] == "medium"
    assert risk["portfolio_risk"]["portfolio_risk_level"] == "medium"


def test_existing_explicit_medium_in_historical_sections_is_preserved():
    summary = ReportService.executive_summary(
        {"symbols": ["TEST"], "query": "分析 TEST"},
        {"risk_analysis": {"overall_risk": "medium"}},
    )
    assert "整体风险水平: 中" in summary
