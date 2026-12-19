import pytest

from app.agents.decision_agent import DecisionMakingAgent
from app.react_agent.react_agent import _build_report_data
from app.services.report_service import ReportService


@pytest.mark.asyncio
async def test_pipeline_missing_analysis_has_no_size_or_targets():
    agent = DecisionMakingAgent("test")
    decision = await agent._make_decision("TEST", {}, {}, {}, {})
    assert decision["decision_status"] == "insufficient_data"
    assert decision["position_size"] is None
    assert decision["price_targets"] == {}
    assert decision["warnings"] == []
    report = ReportService.build_report({"symbols": ["TEST"], "decision": {"decisions": {"TEST": decision}}})
    rec = report["sections"]["recommendations"]["by_symbol"]["TEST"]
    assert rec["decision_status"] == "insufficient_data"
    assert rec["position_size"] is None
    assert "暂无法判断" in report["executive_summary"]


def test_react_missing_price_cannot_expose_independent_sizing():
    result = _build_report_data({"symbols": ["TEST"], "tool_results": {
        "calculate_position_size": {"TEST": {"position_size": 15, "price_targets": {"target": 100}}},
    }})
    decision = result["decision"]["decisions"]["TEST"]
    assert decision["decision_status"] == "insufficient_data"
    assert decision["position_size"] is None
    assert "price_targets" not in decision
    report = ReportService.build_report(result)
    rec = report["sections"]["recommendations"]["by_symbol"]["TEST"]
    assert rec["position_size"] is None
    assert rec["entry"] is None
    assert "暂无法判断" in report["executive_summary"]


def test_portfolio_summary_excludes_missing_and_risk_limited_from_holds():
    summary = DecisionMakingAgent("test")._create_portfolio_summary({
        "A": {"action": "hold", "decision_status": "insufficient_data", "confidence": 0},
        "B": {"action": "hold", "decision_status": "assessed", "confidence": 0.5},
        "C": {"action": "hold", "decision_status": "risk_limited", "confidence": 0.5},
        "D": {"action": "add", "decision_status": "assessed", "confidence": 0.7},
    })
    assert summary["hold_recommendations"] == 1
    assert summary["insufficient_data"] == summary["risk_limited"] == 1
    assert summary["buy_recommendations"] == 1
    assert summary["avg_confidence"] == pytest.approx(0.6)
