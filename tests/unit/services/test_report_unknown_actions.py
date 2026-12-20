"""Unrecognized historical actions must never masquerade as directions."""

import app.services.report_service as report_service
from app.services.report_service import ReportService


def test_unknown_actions_are_excluded_from_summary_and_allocation(monkeypatch):
    captured = {}

    def allocate(candidates, **kwargs):
        captured.update(candidates)
        return None

    monkeypatch.setattr(report_service, "suggest_weights", allocate)
    data = {
        "symbols": ["A", "B", "C"], "query": "分析 A B C",
        "market_data": {"A": {"current_price": 100}},
        "decisions": {
            "A": {"action": "do_not_buy", "score": 90, "confidence": 0.9,
                  "position_size": 10, "price_targets": {"stop_loss": 50}},
            "B": {"action": "moderate_buy", "score": 60, "confidence": 0.6},
            "C": {"action": "do_not_sell", "score": 20, "confidence": 0.3},
        },
    }
    report = ReportService.build_report(data)
    recommendations = report["sections"]["recommendations"]
    assert recommendations["by_symbol"]["A"]["action"] == "do_not_buy"
    assert recommendations["by_symbol"]["A"]["position_size"] is None
    assert recommendations["by_symbol"]["A"]["stop_loss"] is None
    assert recommendations["portfolio_actions"] == [{"symbol": "B", "action": "moderate_buy"}]
    assert recommendations["avoid"] == []
    assert recommendations["top_pick"] == "B"
    assert set(captured) == {"B"}
    assert "A: 判断动作无法识别，暂无法判断" in report["executive_summary"]


def test_missing_action_is_unknown_not_default_hold():
    data = {"symbols": ["A"], "query": "分析 A", "decisions": {"A": {"score": 50}}}
    report = ReportService.build_report(data)
    assert report["sections"]["recommendations"]["by_symbol"]["A"]["action"] is None
    assert "判断动作无法识别" in report["executive_summary"]
