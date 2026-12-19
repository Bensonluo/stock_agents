"""The ReAct progress a client polls lists each tool call once, in order.

``tool_execute_node`` returns only what a turn added (its state channels
accumulate by appending), so the route folds each update into the progress it
keeps instead of taking the update for the whole history. Reading an update as
the whole list showed only the last turn's calls.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import app.api.routes.agent as agent

pytestmark = pytest.mark.asyncio


class _TwoTurnAgent:
    """An agent whose stream reports two tool turns, as the real graph does."""

    async def analyze(self, **kwargs) -> dict:
        callback = kwargs["progress_callback"]
        await callback("agent_reason", {"iteration": 1})
        await callback(
            "tool_execute",
            {
                "tools_used": ["fetch_stock_data_tool"],
                "tool_call_history": [
                    {"tool": "fetch_stock_data_tool", "args": {"symbols": ["TEST"]}}
                ],
                "errors": [],
            },
        )
        await callback(
            "tool_execute",
            {
                "tools_used": ["analyze_technical"],
                "tool_call_history": [{"tool": "analyze_technical", "args": {"symbol": "TEST"}}],
                "errors": [],
            },
        )
        return {
            "answer": "ok",
            "report": None,
            "iterations": 2,
            "tools_used": ["fetch_stock_data_tool", "analyze_technical"],
            "cost": 0.0,
        }


class TestProgressListsEachCallOnce:
    async def test_two_turns_are_shown_in_order_without_repeats(self, monkeypatch):
        monkeypatch.setattr(agent, "ReActAgent", lambda: _TwoTurnAgent())
        monkeypatch.setattr(agent, "_save_to_db", MagicMock())

        await agent._run_analysis(
            thread_id="react-t-history", query="q", symbols=["TEST"], max_iterations=15
        )

        progress = agent._progress_states["react-t-history"]
        assert progress["tools_used"] == ["fetch_stock_data_tool", "analyze_technical"]
        assert [entry["tool"] for entry in progress["tool_call_history"]] == [
            "fetch_stock_data_tool",
            "analyze_technical",
        ]
        assert all(entry["status"] == "completed" for entry in progress["tool_call_history"])
