import json
from typing import Any

import numpy as np
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.react_agent import react_agent
from app.react_agent.react_agent import ReActAgent, observe_node


def _report() -> dict[str, Any]:
    return {
        "title": "Test report",
        "executive_summary": "Summary",
        "sections": {"overview": {"market_summary": {}}},
    }


def _tool_message(content: str) -> ToolMessage:
    return ToolMessage(content=content, tool_call_id="report-call", name="generate_report")


def test_observe_node_preserves_structured_report() -> None:
    report = _report()
    state = {
        "messages": [_tool_message(json.dumps(report))],
        "tools_used": ["generate_report"],
    }

    result = observe_node(state)

    assert result["report"] == report
    assert "# Test report" in result["final_answer"]


def test_observe_node_keeps_the_report_the_executor_handed_it() -> None:
    """A report that carries a numpy scalar or a bare nan is not a Python literal.

    The executor writes the tool's dict into the message as text; neither
    parser reads that text back, so the report itself travels in the state.
    """
    report = {**_report(), "sections": {"overview": {"current_price": np.float64(101.25)}}}
    state = {
        "messages": [_tool_message(str(report))],
        "tools_used": ["generate_report"],
        "report": report,
    }

    result = observe_node(state)

    assert result["report"] is report
    assert "# Test report" in result["final_answer"]


def test_a_report_left_only_as_text_is_lost_when_a_value_is_not_a_literal() -> None:
    """Why the report travels as a dict: the text handoff alone drops it."""
    report = {**_report(), "sections": {"overview": {"current_price": np.float64(101.25)}}}
    state = {"messages": [_tool_message(str(report))], "tools_used": ["generate_report"]}

    result = observe_node(state)

    assert "report" not in result
    assert result["final_answer"] == str(report)[:2000]


@pytest.mark.asyncio
async def test_tool_execute_node_hands_the_report_to_the_state(monkeypatch) -> None:
    report = {**_report(), "sections": {"overview": {"current_price": np.float64(101.25)}}}

    class FakeReportTool:
        async def ainvoke(self, args: dict[str, Any]) -> dict[str, Any]:
            return report

    monkeypatch.setattr(
        react_agent,
        "get_tool",
        lambda name: FakeReportTool() if name == "generate_report" else None,
    )
    call = AIMessage(
        content="",
        tool_calls=[{"name": "generate_report", "args": {}, "id": "report-call"}],
    )

    update = await react_agent.tool_execute_node(
        {"messages": [call], "symbols": ["TEST"], "tool_results": {}}
    )

    assert update["report"] is report
    # The text form stays in the message, for the model's observation.
    assert str(report) in update["messages"][0].content


@pytest.mark.asyncio
async def test_analyze_passes_requested_iteration_limit() -> None:
    captured_state: dict[str, Any] = {}

    class FakeGraph:
        async def astream(self, state: dict[str, Any]):
            captured_state.update(state)
            yield {"observe": {"final_answer": "done"}}

    agent = ReActAgent.__new__(ReActAgent)
    agent.graph = FakeGraph()

    result = await agent.analyze(
        query="Analyze TEST",
        symbols=["TEST"],
        thread_id="react-test",
        max_iterations=7,
    )

    assert captured_state["max_iterations"] == 7
    assert result["answer"] == "done"
