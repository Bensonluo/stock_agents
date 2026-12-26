"""A ReAct result names what was asked, and says a failure to a reader in Chinese.

The result page showed a thread id under its title: an identifier of the
run, not what the reader asked. The result now carries the query and the
symbols, and a run that timed out or failed states so in Chinese.
"""

from unittest.mock import MagicMock

import pytest

from app.api.routes import agent as routes
from app.config import settings


@pytest.fixture
def clean_store():
    saved = (dict(routes._results), dict(routes._progress_states))
    routes._results.clear()
    routes._progress_states.clear()
    yield
    routes._results.clear()
    routes._results.update(saved[0])
    routes._progress_states.clear()
    routes._progress_states.update(saved[1])


@pytest.mark.asyncio
async def test_result_names_the_query_and_symbols(clean_store) -> None:
    routes._results["react-ctx"] = {
        "answer": "报告",
        "report": None,
        "iterations": 1,
        "tools_used": [],
        "cost": 0.0,
        "query": "当前估值处于什么区间",
        "symbols": ["AAPL", "600519"],
    }

    result = await routes.get_result("react-ctx")

    assert result.query == "当前估值处于什么区间"
    assert result.symbols == ["AAPL", "600519"]


@pytest.mark.asyncio
async def test_result_without_context_still_serves(clean_store) -> None:
    routes._results["react-ctx"] = {
        "answer": "报告",
        "report": None,
        "iterations": 0,
        "tools_used": [],
        "cost": 0.0,
    }

    result = await routes.get_result("react-ctx")

    assert result.query is None
    assert result.symbols is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('["AAPL", "600519"]', ["AAPL", "600519"]),
        ("", None),
        ("not json", None),
    ],
)
def test_stored_symbols_read_the_json_list(raw, expected) -> None:
    assert routes._stored_symbols(raw) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["timeout", "failure"])
async def test_interrupted_run_states_so_in_chinese(clean_store, monkeypatch, stage) -> None:
    class Exploding:
        async def analyze(self, **kwargs):
            if stage == "timeout":
                raise TimeoutError()
            raise RuntimeError("provider down")

    monkeypatch.setattr(routes, "ReActAgent", lambda: Exploding())
    monkeypatch.setattr(routes, "_save_to_db", MagicMock())
    monkeypatch.setattr(settings, "react_run_timeout", 30.0)

    await routes._run_analysis(
        thread_id="react-ctx", query="问一下", symbols=["AAPL"], max_iterations=15
    )

    answer = routes._results["react-ctx"]["answer"]
    assert answer.startswith("分析超时" if stage == "timeout" else "分析失败")
    assert (
        ("30" in answer and "react_run_timeout" in answer)
        if stage == "timeout"
        else "provider down" in answer
    )
    assert answer.endswith("。")
    assert routes._results["react-ctx"]["query"] == "问一下"
    assert routes._results["react-ctx"]["symbols"] == ["AAPL"]


@pytest.mark.asyncio
async def test_progress_names_the_query_and_symbols_of_a_running_analysis(clean_store) -> None:
    routes._progress_states["react-ctx"] = {
        "thread_id": "react-ctx",
        "status": "processing",
        "iteration": 0,
        "max_iterations": 15,
        "tools_used": [],
        "tool_call_history": [],
        "current_step": "starting",
        "started_at": "2026-12-27T00:00:00+00:00",
        "completed_at": None,
        "query": "分析这只股票的投资价值",
        "symbols": ["600519"],
    }

    progress = await routes.get_progress("react-ctx")

    assert progress.query == "分析这只股票的投资价值"
    assert progress.symbols == ["600519"]


@pytest.mark.asyncio
async def test_progress_of_a_stored_run_reads_its_record(monkeypatch) -> None:
    record = MagicMock(
        status="completed",
        result="{}",
        symbols='["600519", "AAPL", 7, null]',
        query="当前估值处于什么区间",
        created_at="2026-12-27T00:00:00+00:00",
        updated_at="2026-12-27T00:00:40+00:00",
    )
    database = MagicMock()
    database.get_record.return_value = record
    monkeypatch.setattr(routes, "get_database", lambda: database)
    monkeypatch.setattr(routes, "_progress_states", {})

    progress = await routes.get_progress("react-stored")

    assert progress.query == "当前估值处于什么区间"
    assert progress.symbols == ["600519", "AAPL"]


def test_record_symbols_without_a_list_reads_empty() -> None:
    assert routes._record_symbols("") == []
    assert routes._record_symbols("not json") == []
    assert routes._record_symbols('{"a": 1}') == []
