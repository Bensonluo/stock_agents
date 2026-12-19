"""Evidence stays server-side on the ReAct path.

An analysis tool puts the evidence records it computed under ``_evidence``.
``tool_execute_node`` lifts them out of the result before the model sees it
and keeps them per symbol; the report data carries them, and the evidence
drawer lists them instead of saying none were left.
"""

from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.react_agent import react_agent
from app.react_agent.react_agent import _build_report_data
from app.services.report_service import ReportService

RECORDS = [{"name": "weekly_sma_10", "source": "market_data_history", "value": 12.5}]


def _call(name: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": f"{name}-1"}])


@pytest.mark.asyncio
async def test_node_keeps_evidence_out_of_the_observation(monkeypatch) -> None:
    result = {
        "symbol": "TEST",
        "weekly_sma": {"status": "ok", "_evidence": RECORDS},
    }

    class FakeTool:
        async def ainvoke(self, args: dict[str, Any]) -> dict[str, Any]:
            return result

    monkeypatch.setattr(react_agent, "get_tool", lambda name: FakeTool())

    update = await react_agent.tool_execute_node(
        {"messages": [_call("analyze_technical")], "symbols": ["TEST"], "tool_results": {}}
    )

    assert "_evidence" not in update["messages"][0].content
    assert update["tool_results"]["evidence_records"] == {"TEST": RECORDS}
    # The tool's own output is stored without the evidence.
    assert "_evidence" not in update["tool_results"]["analyze_technical"]["TEST"]["weekly_sma"]
    # The tool's dict is not rewritten in place.
    assert result["weekly_sma"]["_evidence"] == RECORDS


@pytest.mark.asyncio
async def test_evidence_of_two_calls_on_one_symbol_is_kept_in_order(monkeypatch) -> None:
    calls = iter(
        [
            {"symbol": "TEST", "_evidence": [{"name": "a"}]},
            {"symbol": "TEST", "_evidence": [{"name": "b"}]},
            {"symbol": "OTHER", "_evidence": [{"name": "c"}]},
        ]
    )

    class FakeTool:
        async def ainvoke(self, args: dict[str, Any]) -> dict[str, Any]:
            return next(calls)

    monkeypatch.setattr(react_agent, "get_tool", lambda name: FakeTool())
    message = AIMessage(
        content="",
        tool_calls=[{"name": "t", "args": {}, "id": str(i)} for i in range(3)],
    )

    update = await react_agent.tool_execute_node(
        {"messages": [message], "symbols": ["TEST", "OTHER"], "tool_results": {}}
    )

    kept = update["tool_results"]["evidence_records"]
    assert [record["name"] for record in kept["TEST"]] == ["a", "b"]
    assert [record["name"] for record in kept["OTHER"]] == ["c"]


def test_report_data_carries_the_records_into_the_drawer() -> None:
    tool_results = {
        "analyze_technical": {"TEST": {"symbol": "TEST", "indicators": {"rsi": 40}}},
        "evidence_records": {"TEST": RECORDS},
    }

    data = _build_report_data({"query": "q", "symbols": ["TEST"], "tool_results": tool_results})

    assert data["evidence_records"] == {"TEST": RECORDS}
    assert ReportService.build_sections(data)["evidence_index"]["TEST"] == RECORDS


def test_report_data_states_no_records_key_when_none_were_kept() -> None:
    data = _build_report_data({"query": "q", "symbols": ["TEST"], "tool_results": {}})

    assert "evidence_records" not in data
