"""Reports must distinguish absent evidence from a neutral score."""

from app.services.report_service import ReportService


def test_empty_analysis_does_not_invent_a_neutral_score_or_strength():
    report = ReportService.build_report({"symbols": ["AAPL"], "query": "研究 AAPL"})
    rec = report["sections"]["recommendations"]["by_symbol"]["AAPL"]
    assert rec["decision_status"] == "insufficient_data"
    assert rec["confidence"] is None
    assert rec["composite_score"] is None
    assert not any("置信度较低" in warning for warning in rec.get("warnings", []))


def test_price_alone_does_not_turn_missing_analysis_into_a_hold():
    report = ReportService.build_report({
        "symbols": ["AAPL"], "query": "研究 AAPL",
        "market_data": {"AAPL": {"current_price": 10}},
    })
    assert "暂无法判断" in report["executive_summary"]
    assert "建议: 持有" not in report["executive_summary"]


def test_summary_names_unavailable_technical_data_even_when_block_is_present():
    for technical in ({}, {"status": "insufficient_data"}, {"status": "unavailable"}):
        report = ReportService.build_report({
            "symbols": ["AAPL"], "query": "研究 AAPL",
            "technical_analysis": {"AAPL": technical},
            "fundamental_analysis": {"AAPL": {"overall_score": 50}},
        })
        assert "行情数据不可用，分析数据不足，暂无法判断" in report["executive_summary"]


def test_summary_reports_risk_limited_decision():
    data = {"symbols": ["AAPL"], "query": "研究 AAPL"}
    sections = {"recommendations": {"by_symbol": {"AAPL": {
        "action": "hold", "confidence": 0.5, "decision_status": "risk_limited"
    }}}}
    assert "风险限制，暂不增加暴露" in ReportService.executive_summary(data, sections)


def test_summary_labels_assessed_hold_as_neutral():
    data = {"symbols": ["AAPL"], "query": "研究 AAPL", "market_data": {"AAPL": {"current_price": 10}}}
    sections = {"recommendations": {"by_symbol": {"AAPL": {
        "action": "hold", "confidence": 0.5, "decision_status": "assessed"
    }}}}
    assert "当前信号中性" in ReportService.executive_summary(data, sections)


def test_risk_limit_status_reaches_report():
    data = {"symbols": ["AAPL"], "query": "研究 AAPL", "decision": {"decisions": {
        "AAPL": {"action": "hold", "confidence": 0.5, "decision_status": "risk_limited"}
    }}}
    report = ReportService.build_report(data)
    assert report["sections"]["recommendations"]["by_symbol"]["AAPL"]["decision_status"] == "risk_limited"
    assert "风险限制，暂不增加暴露" in report["executive_summary"]


def test_fundamentals_without_usable_technical_data_are_not_a_neutral_hold():
    report = ReportService.build_report({
        "symbols": ["AAPL"], "query": "研究 AAPL",
        "fundamental_analysis": {"AAPL": {"overall_score": {"score": 80}}},
    })
    rec = report["sections"]["recommendations"]["by_symbol"]["AAPL"]
    assert rec["decision_status"] == "insufficient_data"
    assert rec["composite_score"] is None


def test_summary_handles_missing_strength_and_preserves_real_zero():
    data = {"symbols": ["AAPL"], "query": "研究 AAPL", "market_data": {"AAPL": {"current_price": 10}}}
    sections = {"recommendations": {"by_symbol": {"AAPL": {"action": "hold", "confidence": None}}}}
    assert "规则信号强度暂无" in ReportService.executive_summary(data, sections)
    sections["recommendations"]["by_symbol"]["AAPL"]["confidence"] = 0.0
    assert "规则信号强度 0%" in ReportService.executive_summary(data, sections)
