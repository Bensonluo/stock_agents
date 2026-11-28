"""Node-contract pin for the research-synthesis agent's return shape.

``_run_agent_node(mode="process", state_key="research_synthesis")`` assigns
the agent's ENTIRE ``process()`` return to that one state key. Every
consumer — report_agent, report_service's 多空 section, react_agent, the
eval rubric — reads ``per_symbol``/``audit`` at the TOP of
``state["research_synthesis"]``. A ``process()`` that wraps its payload in
``{"research_synthesis": ...}`` double-nests it under the assignment: the
report reads ``.get("per_symbol")`` on the wrapper, gets None, and the
bull/bear debate + risk committee silently vanish from every shipped report.
"""

from __future__ import annotations

import pytest

from app.agents.synthesis_agent import ResearchSynthesisAgent

pytestmark = pytest.mark.asyncio


def _state() -> dict:
    return {
        "query": "test",
        "symbols": ["AAPL"],
        "market_data": {},
        "technical_analysis": {},
        "fundamental_analysis": {},
        "sentiment_analysis": {},
        "risk_assessment": {},
    }


async def test_process_returns_payload_directly() -> None:
    """The return IS the synthesis payload — per_symbol/audit at top level,
    no self-nesting under "research_synthesis", no wrapper keys."""
    agent = ResearchSynthesisAgent("test-synthesis", llm=None)

    result = await agent.process(_state())

    assert "per_symbol" in result, "payload must land flat for the state-key assignment"
    assert "audit" in result
    assert "research_synthesis" not in result, "self-nesting double-wraps under the state key"
    assert "timestamp" not in result, "as_of rides inside the synthesis payload"


async def test_payload_lands_flat_under_state_key() -> None:
    """The node assignment ``update["research_synthesis"] = result`` must
    yield a state channel whose per_symbol is readable one level down —
    exactly what report_service's 多空 section does."""
    agent = ResearchSynthesisAgent("test-synthesis", llm=None)

    result = await agent.process(_state())
    state_channel = {"research_synthesis": result}  # what _run_agent_node emits

    entry = state_channel["research_synthesis"].get("per_symbol", {}).get("AAPL")
    assert entry is not None, "report seam reads per_symbol one level under the channel"
    assert "debate" in entry and "committee" in entry
