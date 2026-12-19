"""The ReAct state's list channels carry each entry once.

``tools_used``, ``tool_call_history`` and ``errors`` accumulate through a
reducer that appends what a node returns. ``tool_execute_node`` returned the
whole list it had read plus the turn's new entries, so every turn appended
the earlier turns' entries a second time: a real run of eight tool calls
reported eighteen in its progress and fifteen in ``tools_used``, and a run
that had failed a tool repeated that failure once per turn. The node now
returns only what the turn added, and the agent's own merge of the stream
appends the same way the graph does.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage

import app.react_agent.react_agent as react_agent
from app.react_agent.react_agent import ReActAgent, tool_execute_node

pytestmark = pytest.mark.asyncio


class _EchoTool:
    async def ainvoke(self, args: dict) -> dict:
        return {"symbol": args["symbol"], "price": 1.0}


def _turn(*calls: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=list(calls))


def _analysis(call_id: str, symbol: str = "TEST") -> dict:
    return {"name": "analyze_technical", "args": {"symbol": symbol}, "id": call_id}


class TestTheNodeReturnsWhatTheTurnAdded:
    async def test_a_turn_that_follows_an_earlier_one_adds_its_own_entries_only(self, monkeypatch):
        monkeypatch.setattr(react_agent, "get_tool", lambda name: _EchoTool())
        earlier = {"tool": "analyze_technical", "args": {"symbol": "OLD"}}
        state = {
            "messages": [_turn(_analysis("c1", "OLD")), _turn(_analysis("c2"))],
            "tools_used": ["analyze_technical"],
            "tool_call_history": [earlier],
            "errors": [{"message": "an earlier failure"}],
            "tool_results": {"analyze_technical": {"OLD": {"symbol": "OLD"}}},
        }

        update = await tool_execute_node(state)

        assert update["tools_used"] == ["analyze_technical"]
        assert update["tool_call_history"] == [
            {"tool": "analyze_technical", "args": {"symbol": "TEST"}}
        ]
        assert update["errors"] == []
        # The results of the whole run still read as one dict.
        assert set(update["tool_results"]["analyze_technical"]) == {"OLD", "TEST"}

    async def test_a_turn_with_no_failure_adds_no_errors(self, monkeypatch):
        monkeypatch.setattr(react_agent, "get_tool", lambda name: _EchoTool())

        update = await tool_execute_node(
            {
                "messages": [_turn(_analysis("c1"))],
                "tool_results": {},
                "errors": [{"message": "old"}],
            }
        )

        assert update["errors"] == []


class TestTheAgentMergesTheStreamAsTheGraphDoes:
    async def test_two_tool_turns_are_listed_once_each_in_order(self):
        events = [
            {"agent_reason": {"iteration": 1}},
            {
                "tool_execute": {
                    "tools_used": ["fetch_stock_data_tool"],
                    "tool_call_history": [{"tool": "fetch_stock_data_tool", "args": {}}],
                    "errors": [],
                    "tool_results": {"fetch_stock_data_tool": {"TEST": {"symbol": "TEST"}}},
                }
            },
            {"agent_reason": {"iteration": 2}},
            {
                "tool_execute": {
                    "tools_used": ["analyze_technical"],
                    "tool_call_history": [
                        {"tool": "analyze_technical", "args": {"symbol": "TEST"}}
                    ],
                    "errors": [{"agent": "react_agent", "error_type": "ToolExecutionError"}],
                    "tool_results": {"analyze_technical": {"TEST": {"symbol": "TEST"}}},
                }
            },
            {"observe": {"final_answer": "done"}},
        ]

        class FakeGraph:
            async def astream(self, state: dict[str, Any]):
                for event in events:
                    yield event

        agent = ReActAgent.__new__(ReActAgent)
        agent.graph = FakeGraph()
        agent_result = await agent.analyze(
            query="Analyze TEST",
            symbols=["TEST"],
            thread_id="react-test",
        )

        assert agent_result["tools_used"] == ["fetch_stock_data_tool", "analyze_technical"]
        assert agent_result["iterations"] == 2
