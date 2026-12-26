"""API routes for the ReAct agent."""

import ast
import asyncio
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.analysis.ic import displayed_decision_snapshot
from app.api.analysis_capacity import reserve_analysis_slot
from app.api.rate_limit import rate_limit
from app.config import get_settings
from app.react_agent.react_agent import ReActAgent
from app.services.report_service import ReportService
from app.storage.database import AnalysisRecord, get_database
from app.tools.data.fetcher import fetch_stock_data
from app.tools.registry import TOOL_NAMES_ZH
from app.utils.llm_json import extract_json
from app.utils.logging import get_logger
from app.utils.validators import validate_symbol_count

logger = get_logger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])

_results: dict[str, dict[str, Any]] = {}
_progress_states: dict[str, dict[str, Any]] = {}

# Mark stale "running" records as failed on startup
try:
    _db = get_database()
    _stale = _db.list_records(limit=50, status="running")
    for _r in _stale:
        _db.update_status(
            _r.thread_id,
            "failed",
            result=json.dumps({"answer": "服务器重启,这次分析被中断,请重新发起。"}),
            execution_time=0,
        )
        logger.info(f"Marked stale running record as failed: {_r.thread_id}")
except Exception:
    pass


class AnalyzeRequest(BaseModel):
    # min_length parity with the pipeline twin (StockAnalysisRequest in
    # analysis.py): an empty query or symbol list must 422 at the door
    # instead of launching a no-instruction agent run.
    query: str = Field(description="User query", min_length=1)
    symbols: list[str] = Field(description="Stock symbols to analyze", min_length=1)
    max_iterations: int = Field(default=15, ge=1, le=50)

    @field_validator("symbols")
    @classmethod
    def validate_symbol_count_cap(cls, symbols: list[str]) -> list[str]:
        """Cap symbols per request (iteration 174), mirroring the pipeline twin.

        Count-only by design: the per-symbol regex check stays off this path
        (iteration 138 boundary — ReAct handles CN/HK/US, where
        validate_stock_symbol semantics are unverified for this route).
        """
        validate_symbol_count(symbols, get_settings().max_symbols_per_request)
        return symbols


class AnalyzeResponse(BaseModel):
    thread_id: str
    status: str


class ResultResponse(BaseModel):
    answer: str
    report: dict | None
    iterations: int
    tools_used: list[str]
    cost: float
    tool_names_zh: dict[str, str] = Field(default_factory=lambda: dict(TOOL_NAMES_ZH))
    # What was asked; None for a run stored before the result carried it.
    query: str | None = None
    symbols: list[str] | None = None


class ProgressResponse(BaseModel):
    thread_id: str
    status: str
    iteration: int
    max_iterations: int
    tools_used: list[str]
    tool_call_history: list[dict]
    tool_names_zh: dict[str, str] = Field(default_factory=lambda: dict(TOOL_NAMES_ZH))
    current_step: str
    started_at: str | None
    completed_at: str | None
    # What the run was asked for, so a monitor states it before a result exists.
    query: str | None = None
    symbols: list[str] = Field(default_factory=list)


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    dependencies=[Depends(rate_limit("analysis"))],
)
async def analyze(request: AnalyzeRequest, background_tasks: BackgroundTasks):
    """Start an autonomous stock analysis."""
    # Admission control: 503 when the server is at max_concurrent_analyses;
    # the background task returns the slot when the agent run finishes.
    release = reserve_analysis_slot()
    try:
        thread_id = f"react-{uuid.uuid4()}"
        background_tasks.add_task(
            _run_guarded_analysis,
            thread_id=thread_id,
            query=request.query,
            symbols=request.symbols,
            max_iterations=request.max_iterations,
            release=release,
        )
    except Exception:
        release()
        raise
    return AnalyzeResponse(thread_id=thread_id, status="processing")


@router.get("/progress/{thread_id}", response_model=ProgressResponse)
async def get_progress(thread_id: str):
    """Get the progress of a running ReAct analysis."""
    progress = _progress_states.get(thread_id)
    if progress:
        return ProgressResponse(**progress)

    # If not in memory, check DB — if completed/failed, return that status
    try:
        db = get_database()
        record = db.get_record(thread_id)
        if record and record.status in ("completed", "failed"):
            stored = json.loads(record.result) if record.result else {}
            return ProgressResponse(
                thread_id=thread_id,
                status=record.status,
                iteration=stored.get("iterations", 0),
                max_iterations=15,
                tools_used=stored.get("tools_used", []),
                tool_call_history=[],
                current_step="completed" if record.status == "completed" else "failed",
                started_at=record.created_at,
                completed_at=record.updated_at,
                query=record.query or None,
                symbols=_record_symbols(record.symbols),
            )
    except Exception:
        pass

    raise HTTPException(status_code=404, detail="Analysis not found")


async def _enrich_overview(answer: Any, symbols: list[str]) -> Any:
    """Server-side: patch a legacy inline `answer` so overview.market_summary has
    real company_name / current_price / sector. The LLM often left these
    fields as None even though get_stock_overview returned the data, so we
    fetch the data ourselves and overwrite.

    Newer runs carry the structured report separately and the answer is
    markdown; this only fires for answers that still embed the payload —
    JSON via the shared extractor first, then the legacy Python dict literal
    (single-quote, unquoted keys) that older models emitted.
    """
    if not isinstance(answer, str) or not answer.strip():
        return answer
    parsed = extract_json(answer)
    if not isinstance(parsed, dict):
        try:
            parsed = ast.literal_eval(answer)
        except Exception:
            return answer  # not a parseable payload; leave as-is
    if not isinstance(parsed, dict):
        return answer
    # A markdown answer embeds each section as a JSON block. The first block is
    # one section, not the payload, and rewriting it would replace the whole
    # answer with that section: only a payload that carries its sections is patched.
    if not isinstance(parsed.get("sections"), dict):
        return answer

    sections = parsed.setdefault("sections", {}) or {}
    overview = sections.setdefault("overview", {}) or {}
    ms = overview.setdefault("market_summary", {}) or {}

    async def _fill(sym: str) -> None:
        try:
            data = await fetch_stock_data(sym)
        except Exception:
            return
        if not data:
            return
        m = data.get("market_data", {}) or {}
        existing = ms.get(sym, {}) or {}
        if not existing.get("company_name"):
            existing["company_name"] = m.get("company_name")
        if existing.get("current_price") in (None, 0):
            existing["current_price"] = m.get("current_price")
        if not existing.get("sector"):
            existing["sector"] = m.get("sector")
        if existing.get("change") in (None,):
            existing["change"] = m.get("change")
        if existing.get("change_percent") in (None,):
            existing["change_percent"] = m.get("change_percent")
        if not existing.get("market_cap"):
            existing["market_cap"] = m.get("market_cap")
        ms[sym] = existing

    await asyncio.gather(*[_fill(s) for s in symbols if s])

    overview["market_summary"] = ms
    sections["overview"] = overview
    parsed["sections"] = sections

    # Re-build executive_summary from the now-complete market_summary.
    # The LLM's original summary was generated with empty data and shows
    # "current_price: N/A". We have everything we need here, so recompute.
    if isinstance(parsed.get("metadata"), dict):
        query = parsed["metadata"].get("query", "")
    else:
        query = ""
    parsed["executive_summary"] = _build_executive_summary(parsed, query, symbols)

    # Serialise as JSON so the frontend can JSON.parse and render it as a
    # structured report (the LLM emits a Python dict literal; ast.literal_eval
    # accepts both JSON and Python-literal, so this round-trips safely).
    return json.dumps(parsed, ensure_ascii=False, default=str)


def _detect_lang(text: str) -> str:
    return ReportService.detect_lang(text)


def _symbols_from_answer(answer: Any) -> list[str]:
    """Best-effort symbol list from an inline answer payload (legacy path)."""
    if not isinstance(answer, str):
        return []
    parsed = extract_json(answer)
    if not isinstance(parsed, dict):
        try:
            parsed = ast.literal_eval(answer)
        except Exception:
            return []
    if isinstance(parsed, dict):
        meta = parsed.get("metadata")
        if isinstance(meta, dict):
            return [s for s in meta.get("symbols", []) if isinstance(s, str)]
    return []


def _build_executive_summary(parsed: dict, query: str, symbols: list[str]) -> str:
    """Server-side rebuild of executive_summary via the shared ReportService
    (same implementation the pipeline and the report tool use)."""
    return ReportService.executive_summary(
        {"query": query, "symbols": symbols, "market_data": {}},
        parsed.get("sections", {}) or {},
    )


@router.get("/result/{thread_id}", response_model=ResultResponse)
async def get_result(thread_id: str):
    """Get the result of an analysis. Falls back to database if not in memory."""
    result = _results.get(thread_id)
    if result:
        answer = result.get("answer", "")
        symbols = (
            (result.get("metadata") or {}).get("symbols")
            if isinstance(result.get("metadata"), dict)
            else None
        )
        if not symbols:
            symbols = _symbols_from_answer(answer)
        if symbols:
            answer = await _enrich_overview(answer, symbols)
            result = {**result, "answer": answer}
        return ResultResponse(**result)

    # Fallback: load from database (survives server restart)
    try:
        db = get_database()
        record = db.get_record(thread_id)
        if record and record.result:
            stored = json.loads(record.result)
            answer = stored.get("answer", "")
            symbols = (
                (stored.get("metadata") or {}).get("symbols", [])
                if isinstance(stored.get("metadata"), dict)
                else []
            )
            if not symbols:
                symbols = _symbols_from_answer(answer)
            if symbols:
                answer = await _enrich_overview(answer, symbols)
            return ResultResponse(
                answer=answer,
                report=stored.get("report"),
                iterations=stored.get("iterations", 0),
                tools_used=stored.get("tools_used", []),
                cost=stored.get("cost", 0),
                query=record.query or None,
                symbols=_stored_symbols(record.symbols),
            )
    except Exception as e:
        logger.warning(f"DB fallback failed for {thread_id}: {e}")

    raise HTTPException(status_code=404, detail="Analysis not found or still processing")


def _stored_symbols(raw: str) -> list[str] | None:
    """The symbols a stored record names; it keeps them as a JSON list."""
    try:
        symbols = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return None
    return [str(symbol) for symbol in symbols] or None


_STEP_MAP = {
    "agent_reason": "reasoning",
    "tool_execute": "executing_tools",
    "observe": "observing",
    "reflect": "reflecting",
}


def _seconds_since(created_at: str | None) -> float:
    """How long a run took, read off the time its record was opened.

    A time that does not parse reads 0, the value a record states before a run
    time was recorded.
    """
    if not created_at:
        return 0.0
    try:
        opened = datetime.fromisoformat(created_at)
        now = datetime.now(opened.tzinfo) if opened.tzinfo else datetime.now()
    except ValueError:
        return 0.0
    return max(0.0, (now - opened).total_seconds())


def _save_to_db(thread_id: str, query: str, symbols: list[str], result: dict, status: str):
    """Persist analysis result to database for history."""
    try:
        db = get_database()
        result_data = {
            "answer": result.get("answer", ""),
            "report": result.get("report"),
            "formula_version": result.get("formula_version"),
            "iterations": result.get("iterations", 0),
            "tools_used": result.get("tools_used", []),
            "cost": result.get("cost", 0),
        }
        if status == "completed":
            snapshot = displayed_decision_snapshot(
                result_data, source="react", observed_at=datetime.now(UTC).isoformat()
            )
            if snapshot is not None:
                result_data["decision_snapshot"] = snapshot

        record = db.get_record(thread_id)
        if record:
            db.update_status(
                thread_id=thread_id,
                status=status,
                result=json.dumps(result_data, default=str),
                execution_time=_seconds_since(record.created_at),
            )
        else:
            db.create_record(
                AnalysisRecord(
                    thread_id=thread_id,
                    symbols=json.dumps(symbols),
                    query=query,
                    status=status,
                    result=json.dumps(result_data, default=str),
                )
            )
    except Exception as e:
        logger.warning(f"Failed to save to DB for {thread_id}: {e}")


def _record_symbols(raw: str) -> list[str]:
    """The symbols a stored record was asked for; empty when it states none."""
    try:
        parsed = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return [s for s in parsed if isinstance(s, str)] if isinstance(parsed, list) else []


async def _run_guarded_analysis(
    thread_id: str,
    query: str,
    symbols: list[str],
    max_iterations: int,
    release: Callable[[], None],
):
    """Background wrapper: return the admission slot whatever the outcome."""
    try:
        await _run_analysis(
            thread_id=thread_id,
            query=query,
            symbols=symbols,
            max_iterations=max_iterations,
        )
    finally:
        release()


async def _run_analysis(thread_id: str, query: str, symbols: list[str], max_iterations: int):
    """Run the analysis in the background."""
    _progress_states[thread_id] = {
        "thread_id": thread_id,
        "status": "processing",
        "iteration": 0,
        "max_iterations": max_iterations,
        "tools_used": [],
        "tool_call_history": [],
        "current_step": "starting",
        "started_at": datetime.now(UTC).isoformat(),
        "completed_at": None,
    }

    # Stated from the first poll: the run has not produced a result to read them from.
    _progress_states[thread_id]["query"] = query
    _progress_states[thread_id]["symbols"] = list(symbols)

    # Create DB record immediately
    _save_to_db(thread_id, query, symbols, {}, "running")

    async def on_node_complete(node_name: str, node_state: dict):
        progress = _progress_states.get(thread_id, {})
        progress["current_step"] = _STEP_MAP.get(node_name, node_name)
        progress["iteration"] = node_state.get("iteration", progress.get("iteration", 0))
        # A node returns only what its turn added to these two; the progress keeps
        # the run's whole list, as the graph's state does.
        added = node_state.get("tools_used")
        if added:
            progress["tools_used"] = [*progress.get("tools_used", []), *added]

        added = node_state.get("tool_call_history")
        if added:
            progress["tool_call_history"] = [
                *progress.get("tool_call_history", []),
                *(
                    {"tool": h.get("tool", ""), "args": h.get("args", {}), "status": "completed"}
                    for h in added
                ),
            ]

        _progress_states[thread_id] = progress

    try:
        agent = ReActAgent()
        # Overall wall-clock bound (iteration 177): iterations are capped and
        # every tool call bounded (iteration 175), but the worst-case bounded
        # run still holds an analysis-capacity slot for tens of minutes.
        # 0 disables the bound.
        run_timeout = get_settings().react_run_timeout
        if run_timeout > 0:
            result = await asyncio.wait_for(
                agent.analyze(
                    query=query,
                    symbols=symbols,
                    thread_id=thread_id,
                    max_iterations=max_iterations,
                    progress_callback=on_node_complete,
                ),
                timeout=run_timeout,
            )
        else:
            result = await agent.analyze(
                query=query,
                symbols=symbols,
                thread_id=thread_id,
                max_iterations=max_iterations,
                progress_callback=on_node_complete,
            )
        result = {**result, "query": query, "symbols": symbols}
        _results[thread_id] = result
        _progress_states[thread_id]["status"] = "completed"
        _progress_states[thread_id]["current_step"] = "completed"
        _progress_states[thread_id]["completed_at"] = datetime.now(UTC).isoformat()
        _save_to_db(thread_id, query, symbols, result, "completed")
        logger.info(f"ReAct analysis complete for {thread_id}: {result['iterations']} iterations")
    except TimeoutError:
        # Same degradation shape as the generic failure below: the guarded
        # wrapper's finally still releases the capacity slot.
        logger.error(f"ReAct analysis timed out for {thread_id} after {run_timeout}s")
        result = {
            "answer": f"分析超时:超过 {run_timeout} 秒仍未完成(react_run_timeout)。",
            "report": None,
            "iterations": 0,
            "tools_used": [],
            "cost": 0,
            "query": query,
            "symbols": symbols,
        }
        _results[thread_id] = result
        _progress_states[thread_id]["status"] = "failed"
        _progress_states[thread_id]["current_step"] = "failed"
        _progress_states[thread_id]["completed_at"] = datetime.now(UTC).isoformat()
        _save_to_db(thread_id, query, symbols, result, "failed")
    except Exception as e:
        logger.error(f"ReAct analysis failed for {thread_id}: {e}")
        result = {
            "answer": f"分析失败:{type(e).__name__}: {e}。",
            "report": None,
            "iterations": 0,
            "tools_used": [],
            "cost": 0,
            "query": query,
            "symbols": symbols,
        }
        _results[thread_id] = result
        _progress_states[thread_id]["status"] = "failed"
        _progress_states[thread_id]["current_step"] = "failed"
        _progress_states[thread_id]["completed_at"] = datetime.now(UTC).isoformat()
        _save_to_db(thread_id, query, symbols, result, "failed")
