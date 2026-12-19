"""The ReAct agent's tools are named in Chinese on the wire, one name per registered tool."""

import pytest

from app.api.routes.agent import ProgressResponse, ResultResponse
from app.tools import register_all_tools
from app.tools.registry import TOOL_NAMES_ZH, clear_registry


@pytest.fixture(autouse=True)
def _registered_tools():
    clear_registry()
    register_all_tools()
    yield
    clear_registry()


def test_every_registered_tool_has_one_chinese_name():
    from app.tools.registry import get_all_tools

    names = {tool.name for tool in get_all_tools()}
    assert names, "the registry holds no tools"
    assert set(TOOL_NAMES_ZH) == names


def test_each_name_reads_in_chinese():
    for name, label in TOOL_NAMES_ZH.items():
        assert any("\u4e00" <= ch <= "\u9fff" for ch in label), (name, label)
        assert label == label.strip()


def test_result_and_progress_responses_state_the_names():
    names = ResultResponse(
        answer="", report=None, iterations=0, tools_used=["generate_report"], cost=0
    ).tool_names_zh
    assert names["generate_report"] == TOOL_NAMES_ZH["generate_report"]
    progress = ProgressResponse(
        thread_id="react-1",
        status="processing",
        iteration=0,
        max_iterations=15,
        tools_used=[],
        tool_call_history=[],
        current_step="starting",
        started_at=None,
        completed_at=None,
    )
    assert progress.tool_names_zh == names
