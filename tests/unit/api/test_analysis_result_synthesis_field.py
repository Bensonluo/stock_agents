"""The sync analyze response must carry the research synthesis block.

``AnalysisResultResponse`` enumerates the result keys it ships; a channel
missing from the model is dropped at the API boundary even though the
workflow state holds it. The 多空 debate + committee ride
``research_synthesis`` — the model needs the field and a default so
degraded runs without synthesis stay schema-valid.
"""

from __future__ import annotations

from app.api.routes.analysis import AnalysisResultResponse


def _minimal_payload() -> dict:
    return {
        "thread_id": "t-1",
        "query": "q",
        "symbols": ["AAPL"],
        "technical_analysis": {},
        "fundamental_analysis": {},
        "sentiment_analysis": {},
        "risk_assessment": {},
        "decisions": {},
        "report": {},
        "execution_time": 0.0,
        "timestamp": "2026-11-28T00:00:00",
    }


def test_response_model_declares_synthesis_field() -> None:
    assert "research_synthesis" in AnalysisResultResponse.model_fields


def test_synthesis_defaults_to_empty_for_degraded_runs() -> None:
    response = AnalysisResultResponse(**_minimal_payload())
    assert response.research_synthesis == {}


def test_synthesis_rides_the_response() -> None:
    payload = _minimal_payload()
    payload["research_synthesis"] = {"per_symbol": {"AAPL": {}}}
    response = AnalysisResultResponse(**payload)
    assert response.research_synthesis["per_symbol"]["AAPL"] == {}
