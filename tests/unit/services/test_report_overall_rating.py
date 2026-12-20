"""One rule for a fundamental score's recommendation, on a symbol and on the section.

A reader sees a symbol's own recommendation right under the section's overall
rating. With two sets of bands the same score read two ways there (61 was
buy on the symbol and hold on the section), so the section reads the average
of its symbols' scores through the engine's own rule.
"""

from __future__ import annotations

from app.analysis.fundamental.scoring import recommendation_for_score
from app.services.report_service import ReportService


def _data(scores: dict[str, float]) -> dict:
    return {
        "symbols": list(scores),
        "query": "基本面",
        "financial_data": {},
        "fundamental_analysis": {
            symbol: {
                "overall_score": {"score": score, "rating": "fair"},
                "recommendation": recommendation_for_score(score),
            }
            for symbol, score in scores.items()
        },
    }


def test_a_single_symbol_reads_the_same_recommendation_twice() -> None:
    section = ReportService.build_sections(_data({"AAPL": 61}))["fundamental_analysis"]

    assert section["by_symbol"]["AAPL"]["recommendation"] == "buy"
    assert section["overall_rating"] == "buy"


def test_several_symbols_read_the_average_score_through_the_same_rule() -> None:
    section = ReportService.build_sections(_data({"AAPL": 90, "MSFT": 40}))["fundamental_analysis"]

    assert section["overall_rating"] == recommendation_for_score(65.0) == "buy"
    low = ReportService.build_sections(_data({"AAPL": 90, "MSFT": 20}))["fundamental_analysis"]
    assert low["overall_rating"] == recommendation_for_score(55.0) == "hold"


def test_empty_fundamentals_do_not_create_hold_recommendations() -> None:
    section = ReportService.build_sections({
        "symbols": ["A"], "fundamental_analysis": {"A": {}},
    })["fundamental_analysis"]
    assert section["by_symbol"]["A"]["recommendation"] is None
    assert section["overall_rating"] == "insufficient_data"
    legacy = ReportService.build_sections({
        "symbols": ["A"], "fundamental_analysis": {"A": {"overall_score": 50}},
    })["fundamental_analysis"]
    assert legacy["by_symbol"]["A"]["recommendation"] == "hold"


def test_the_engine_rule_states_its_bands() -> None:
    assert [
        recommendation_for_score(score) for score in (80, 65, 50, 35, 10, None)
    ] == ["strong_buy", "buy", "hold", "sell", "strong_sell", "insufficient_data"]
