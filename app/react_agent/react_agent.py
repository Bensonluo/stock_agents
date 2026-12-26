"""ReAct agent implementation using LangGraph.

Graph: agent_reason -> [tool_execute | END] -> observe -> reflect -> [agent_reason | END]
"""

import ast
import asyncio
import json
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph

from app.analysis.copy_zh import COMMITTEE_VERDICT_ZH, zh
from app.analysis.ic import DECISION_FORMULA_VERSION
from app.analysis.regime import decision_warnings, option_regime_warnings, regime_warnings
from app.config import settings
from app.react_agent.prompts import REASONING_SYSTEM_PROMPT
from app.react_agent.state import ReActState, create_initial_react_state, merge_dicts
from app.research import synthesize
from app.services.report_service import derive_recommendation
from app.tools import get_all_tools, get_tool, register_all_tools
from app.tools.evidence_channel import add_records, take_evidence
from app.utils.llm_json import extract_json
from app.utils.logging import get_logger

logger = get_logger(__name__)

_reasoning_llm: ChatOpenAI | None = None

ZHIPU_API_BASE = "https://open.bigmodel.cn/api/coding/paas/v4/"


def _get_reasoning_llm() -> ChatOpenAI:
    global _reasoning_llm
    if _reasoning_llm is None:
        _reasoning_llm = ChatOpenAI(
            model=settings.agent_reasoning_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
            openai_api_key=settings.zhipuai_api_key,
            openai_api_base=ZHIPU_API_BASE,
        )
    return _reasoning_llm


def build_react_graph():
    register_all_tools()
    graph = StateGraph(ReActState)

    graph.add_node("agent_reason", agent_reason_node)
    graph.add_node("tool_execute", tool_execute_node)
    graph.add_node("observe", observe_node)
    graph.add_node("reflect", reflect_node)

    graph.set_entry_point("agent_reason")
    # Update the graph: agent_reason now always goes to tool_execute or reflect
    graph.add_conditional_edges("agent_reason", _agent_reason_decision)
    graph.add_edge("tool_execute", "observe")
    graph.add_edge("observe", "reflect")
    graph.add_conditional_edges("reflect", _reflect_decision)

    return graph.compile()


def agent_reason_node(state: ReActState) -> dict[str, Any]:
    iteration = state.get("iteration", 0)
    messages = list(state.get("messages", []))

    if iteration == 0:
        query = state.get("query", "")
        symbols = state.get("symbols", [])
        user_msg = HumanMessage(content=f"Query: {query}\nSymbols: {', '.join(symbols)}")
        messages = [SystemMessage(content=REASONING_SYSTEM_PROMPT), user_msg]

    llm = _get_reasoning_llm()
    tools = get_all_tools()
    llm_with_tools = llm.bind_tools(tools)
    compact_messages = _truncate_messages_for_reasoning(messages)
    response = llm_with_tools.invoke(compact_messages)

    return {"messages": [response], "iteration": iteration + 1}


def _agent_reason_decision(state: ReActState) -> Literal["tool_execute", "reflect"]:
    messages = state.get("messages", [])
    if not messages:
        return "reflect"
    last_message = messages[-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tool_execute"
    # No tool calls → go to reflect instead of END,
    # so reflect can decide whether to continue or finish.
    return "reflect"


async def tool_execute_node(state: ReActState) -> dict[str, Any]:
    messages = state.get("messages", [])
    last_message = messages[-1]

    if not hasattr(last_message, "tool_calls") or not last_message.tool_calls:
        return {}

    tool_result_messages: list[ToolMessage] = []
    tool_calls = last_message.tool_calls
    # Only what this turn adds. `tools_used`, `tool_call_history` and `errors`
    # accumulate through a reducer that appends what the node returns, so a node
    # that returned the list it had read would list the earlier turns twice.
    tools_used: list[str] = []
    tool_call_history: list[dict] = []
    errors: list[dict] = []

    # Read-modify-write tool_results so we return the FULL dict and the
    # `merge_dicts` reducer doesn't lose prior tool results (and so the
    # manual-merge in `ReActAgent.analyze()` doesn't drop them either).
    accumulated_tool_results: dict[str, Any] = dict(state.get("tool_results") or {})
    report: dict[str, Any] | None = None
    report_formula_version: str | None = None

    for tool_call in tool_calls:
        tool_name = tool_call.get("name", "")
        tool_args = tool_call.get("args", {})
        tool_id = tool_call.get("id", "")

        tools_used.append(tool_name)
        tool_call_history.append({"tool": tool_name, "args": tool_args})

        # Special handling: generate_report requires state-aware data assembly.
        # The LLM has no way to know what's in state, so build args from state.
        if tool_name == "generate_report":
            tool_args = {"data": _build_report_data(state)}

        tool = get_tool(tool_name)
        if not tool:
            error_msg = f"Tool '{tool_name}' not found."
            tool_result_messages.append(
                ToolMessage(content=error_msg, tool_call_id=tool_id, name=tool_name)
            )
            errors.append(
                {
                    "agent": "react_agent",
                    "error_type": "ToolNotFound",
                    "message": error_msg,
                }
            )
            continue

        # A hung tool call (an upstream request without its own timeout)
        # never raises — the loop stalls forever and holds an
        # analysis-capacity slot (iteration 170). Bound every invocation
        # (iteration 175); 0 disables the guard.
        timeout = settings.react_tool_timeout
        try:
            if timeout > 0:
                result = await asyncio.wait_for(tool.ainvoke(tool_args), timeout=timeout)
            else:
                result = await tool.ainvoke(tool_args)
        except TimeoutError:
            error_msg = f"Error executing {tool_name}: exceeded react_tool_timeout={timeout}s"
            tool_result_messages.append(
                ToolMessage(content=error_msg, tool_call_id=tool_id, name=tool_name)
            )
            errors.append(
                {
                    "agent": "react_agent",
                    "error_type": "ToolTimeout",
                    "message": error_msg,
                }
            )
            continue
        except Exception as e:
            error_msg = f"Error executing {tool_name}: {str(e)}"
            tool_result_messages.append(
                ToolMessage(content=error_msg, tool_call_id=tool_id, name=tool_name)
            )
            errors.append(
                {
                    "agent": "react_agent",
                    "error_type": "ToolExecutionError",
                    "message": error_msg,
                }
            )
            continue

        kept: list = []
        if isinstance(result, dict) and tool_name != "generate_report":
            # The evidence a tool computed stays server-side: the model reads
            # the result without it, the report's drawer lists it.
            result, kept = take_evidence(result)
            symbol = result.get("symbol")
            if kept and isinstance(symbol, str):
                add_records(
                    accumulated_tool_results.setdefault("evidence_records", {}), symbol, kept
                )

        tool_result_messages.append(
            ToolMessage(content=str(result), tool_call_id=tool_id, name=tool_name)
        )

        if tool_name == "generate_report" and isinstance(result, dict):
            # The report travels as the dict it is. Its text form in the message
            # above is not always a Python literal (the repr of a numpy scalar is
            # not), and observe_node would then have no report to read.
            report = result
            # Only a report built from the decisions assembled in this call
            # can carry their formula version. Inline model output has no such
            # trusted provenance and must remain unknown.
            report_formula_version = (tool_args["data"].get("decision") or {}).get("formula_version")

        # Index result by symbol. Two shapes are possible:
        #   (a) `{"symbol": "AAPL", "indicators": ...}` — single-symbol tools
        #       (analyze_technical, analyze_fundamental, analyze_sentiment,
        #        assess_risk) — wrap as bucket["AAPL"] = result.
        #   (b) `{"AAPL": {...}, "MSFT": {...}}` — multi-symbol tools
        #       (fetch_stock_data_tool, calculate_position_size) — merge into
        #       bucket directly so each symbol is addressable.
        #   Error responses like {"error": "..."} are stored under "_error"
        #   to avoid polluting symbol-keyed lookups downstream.
        if isinstance(result, dict):
            bucket = accumulated_tool_results.setdefault(tool_name, {})
            if result.get("error") and not result.get("symbol"):
                bucket["_error"] = result
            else:
                sym = result.get("symbol") if isinstance(result.get("symbol"), str) else None
                if sym:
                    bucket[sym] = result
                else:
                    # Only merge entries whose values are dicts (actual data),
                    # skip top-level keys like "error", "symbols", etc.
                    for k, v in result.items():
                        if isinstance(v, dict):
                            bucket[k] = v

    update: dict[str, Any] = {
        "messages": tool_result_messages,
        "tools_used": tools_used,
        "tool_call_history": tool_call_history,
        "errors": errors,
        "tool_results": accumulated_tool_results,
    }
    if report is not None:
        update["report"] = report
        update["report_formula_version"] = report_formula_version
    return update


def _build_report_data(state: dict[str, Any]) -> dict[str, Any]:
    """Assemble the `data` argument for `generate_report` from accumulated state.

    The LLM cannot know the report's expected schema (and its `data: dict` arg
    has no internal structure description), so the orchestrator injects the
    state-derived values here. Handles structural mismatches between tool
    outputs and the report's expected shape.
    """
    symbols = list(state.get("symbols") or [])
    tr = state.get("tool_results") or {}

    data: dict[str, Any] = {
        "query": state.get("query", ""),
        "symbols": symbols,
    }

    # D3: fetch_stock_data_tool returns nested {symbol: {market_data, financial_data, news_data}}
    # Report expects flat data["market_data"][symbol] = {company_name, ...}, etc.
    # Key must be the registry tool name — the executor indexes tool_results
    # by the name the LLM actually called.
    fetch = tr.get("fetch_stock_data_tool", {})
    if isinstance(fetch, dict) and fetch:
        market_data = {
            sym: (r.get("market_data") or {}) for sym, r in fetch.items() if isinstance(r, dict)
        }
        financial_data = {
            sym: (r.get("financial_data") or {}) for sym, r in fetch.items() if isinstance(r, dict)
        }
        if market_data:
            data["market_data"] = market_data
        if financial_data:
            data["financial_data"] = financial_data
        all_news: list[dict] = []
        for r in fetch.values():
            if isinstance(r, dict):
                all_news.extend(r.get("news_data") or [])
        if all_news:
            data["news_data"] = all_news

    # Evidence the executor lifted out of the tool outputs (server-side).
    kept_evidence = {
        sym: list(rows) for sym, rows in (tr.get("evidence_records") or {}).items() if rows
    }
    if kept_evidence:
        data["evidence_records"] = kept_evidence

    # analyze_technical / fundamental / valuation / assess_risk: result has
    # "symbol" key, already indexed
    for tool_name, key in (
        ("analyze_technical", "technical_analysis"),
        ("analyze_fundamental", "fundamental_analysis"),
        ("analyze_valuation", "valuation_analysis"),
        ("assess_risk", "risk_assessment"),
    ):
        bucket = tr.get(tool_name, {})
        if isinstance(bucket, dict) and bucket:
            data[key] = dict(bucket)

    # The raw fetch tool may have failed while the analysis tools succeeded
    # via their historical fallback. Reconstruct a minimal market block only
    # after technical results have been copied into the report data.
    if not data.get("market_data"):
        reconstructed = {}
        for sym, tech in (data.get("technical_analysis") or {}).items():
            if isinstance(tech, dict) and tech.get("current_price") is not None:
                reconstructed[sym] = {
                    "symbol": sym,
                    "current_price": tech.get("current_price"),
                    "as_of": ((tech.get("weekly_sma") or {}).get("as_of")),
                }
        if reconstructed:
            data["market_data"] = reconstructed

    # D2: analyze_sentiment returns flat {symbol: {sentiment, overall_sentiment, ...}}
    # Report expects {"sentiment_by_symbol": {symbol}, "overall_sentiment": ...}
    sent_bucket = tr.get("analyze_sentiment", {})
    if isinstance(sent_bucket, dict) and sent_bucket:
        data["sentiment_analysis"] = {
            "sentiment_by_symbol": {
                sym: r.get("sentiment", {}) for sym, r in sent_bucket.items() if isinstance(r, dict)
            },
            "overall_sentiment": next(
                (
                    r.get("overall_sentiment", {})
                    for r in sent_bucket.values()
                    if isinstance(r, dict)
                ),
                {},
            ),
        }

    # Research synthesis (Bull/Bear debate + evidence audit + risk committee)
    # over whatever analysis accumulated; the report renders its gate verdict.
    if isinstance(data.get("risk_assessment"), dict) and data["risk_assessment"]:
        try:
            data["research_synthesis"] = synthesize(data)
        except Exception as e:
            logger.warning(f"Research synthesis failed, report continues without it: {e}")

    pos_bucket = tr.get("calculate_position_size", {})
    risk_bucket = data.get("risk_assessment") or {}
    technical_bucket = data.get("technical_analysis") or {}
    fundamental_bucket = data.get("fundamental_analysis") or {}
    sentiment_bucket = (data.get("sentiment_analysis") or {}).get("sentiment_by_symbol", {})
    synthesis_by_symbol = (data.get("research_synthesis") or {}).get("per_symbol", {})
    # Namespaced regime block the risk tool attaches beside the per-symbol
    # entries (iteration 115) — one regime per run, read once here.
    market_regime = risk_bucket.get("market_regime") if isinstance(risk_bucket, dict) else None
    option_implied = risk_bucket.get("option_implied") if isinstance(risk_bucket, dict) else None
    decisions: dict[str, dict] = {}

    for sym in symbols:
        risk = risk_bucket.get(sym) if isinstance(risk_bucket, dict) else {}
        technical = technical_bucket.get(sym) if isinstance(technical_bucket, dict) else {}
        fundamental = fundamental_bucket.get(sym) if isinstance(fundamental_bucket, dict) else {}
        sentiment = sentiment_bucket.get(sym) if isinstance(sentiment_bucket, dict) else {}
        risk = risk if isinstance(risk, dict) else {}
        recommendation = derive_recommendation(
            sym,
            fundamental if isinstance(fundamental, dict) else {},
            technical if isinstance(technical, dict) else {},
            sentiment if isinstance(sentiment, dict) else {},
            risk,
        )

        sizing = pos_bucket.get(sym, {}) if isinstance(pos_bucket, dict) else {}
        # A size the tool did not state for this symbol is unknown, not zero: zero
        # reads as a decision to hold none, beside an action that says to add.
        stated_size = sizing.get("position_size") if isinstance(sizing, dict) else None
        position_size = float(stated_size) if isinstance(stated_size, int | float) else None

        committee = synthesis_by_symbol.get(sym, {}).get("committee", {})
        verdict = committee.get("verdict", "watch")
        position_cap = committee.get("position_cap_pct")
        action = recommendation["action"]
        confidence = recommendation["confidence"]
        decision_status = "insufficient_data" if recommendation["composite_score"] is None else "assessed"

        if verdict in {"veto", "watch"}:
            if action in {"buy", "add"}:
                decision_status = "risk_limited"
                action = "hold"
            position_size = 0.0
            confidence = min(confidence, 0.5)
        elif verdict == "limit" and isinstance(position_cap, int | float):
            position_size = min(position_size, float(position_cap)) if position_size is not None else None

        if decision_status == "insufficient_data":
            # The sizing tool may have run independently of the missing quote
            # gate; its price levels and sizing are not a valid recommendation.
            sizing = {}
            position_size = None

        decisions[sym] = {
            **(sizing if isinstance(sizing, dict) else {}),
            "symbol": sym,
            "action": action,
            "decision_status": decision_status,
            "confidence": confidence,
            "score": recommendation["composite_score"],
            "position_size": position_size,
            "risk_level": risk.get("risk_level", "insufficient_data"),
            "risk_score": risk.get("risk_score"),
            "committee_verdict": verdict,
            "rationale": f"{recommendation['reasoning']};风险委员会={zh(COMMITTEE_VERDICT_ZH, verdict)}",
        }
        # Post-gate warnings — the same shared generators the pipeline
        # decision agent emits (app/analysis/regime.py), computed on the
        # gated action/confidence: a vetoed buy no longer exists, so its
        # counter-trend risk is not narrated. Warning-free recs omit the key.
        warnings = (
            (decision_warnings(action, risk, confidence) if decision_status != "insufficient_data" else [])
            + regime_warnings(action, market_regime)
            + option_regime_warnings(action, option_implied)
        )
        if warnings:
            decisions[sym]["warnings"] = warnings

    if decisions:
        data["decision"] = {
            "decisions": decisions,
            "formula_version": DECISION_FORMULA_VERSION,
        }

    return data


def _finish_report(report: dict[str, Any]) -> dict[str, Any]:
    """The final answer and the report itself, from a report the tool produced."""
    try:
        return {"final_answer": _report_to_markdown(report), "report": report}
    except Exception:
        return {"final_answer": str(report)[:2000], "report": report}


def observe_node(state: ReActState) -> dict[str, Any]:
    messages = state.get("messages", [])
    tools_used = list(state.get("tools_used", []))

    # If generate_report was just called, extract the final answer from the report
    if "generate_report" not in tools_used:
        return {}

    # The executor hands the report over as a dict; see tool_execute_node.
    carried = state.get("report")
    if isinstance(carried, dict):
        return _finish_report(carried)

    for msg in reversed(messages):
        if not (isinstance(msg, ToolMessage) and msg.name == "generate_report"):
            continue
        report = msg.content
        if isinstance(report, str):
            # A report that reached the message as text only: the shared scanner
            # (tolerant of markdown fences / surrounding chatter) reads JSON, and
            # the legacy Python-literal shape is read after it.
            report = extract_json(report)
            if not isinstance(report, dict):
                try:
                    report = ast.literal_eval(msg.content)
                except (ValueError, SyntaxError):
                    report = None
        if not isinstance(report, dict):
            return {"final_answer": str(msg.content)[:2000]}
        return _finish_report(report)
    return {}


def _report_to_markdown(report: dict[str, Any]) -> str:
    """Render a structured report payload as the markdown final answer."""
    summary = report.get("executive_summary", "")
    title = report.get("title", "Analysis Report")
    sections = report.get("sections", {})

    parts = [f"# {title}\n"]
    if summary:
        parts.append(f"## Executive Summary\n\n{summary}\n")
    for section_name, section_data in sections.items():
        label = section_name.replace("_", " ").title()
        parts.append(f"## {label}\n")
        parts.append(
            f"```json\n{json.dumps(section_data, indent=2, ensure_ascii=False, default=str)}\n```\n"
        )
    return "\n".join(parts)


def _salvage_inline_report(answer: str) -> dict[str, Any] | None:
    """Recover a report payload the model emitted inline instead of via generate_report.

    The contract says "call generate_report", but when the model skips it and
    writes the report JSON (or a Python dict literal) directly as its final
    message, promote that to a structured report here rather than leaving a
    bare string for the API layer to patch up.
    """
    if not isinstance(answer, str) or ("{" not in answer and "[" not in answer):
        return None
    salvaged = extract_json(answer)
    if not isinstance(salvaged, dict):
        try:
            salvaged = ast.literal_eval(answer)  # legacy Python-literal shape
        except (ValueError, SyntaxError):
            return None
    if not isinstance(salvaged, dict) or not isinstance(salvaged.get("sections"), dict):
        return None
    return salvaged


def reflect_node(state: ReActState) -> dict[str, Any]:
    iteration = state.get("iteration", 0)
    max_iterations = state.get("max_iterations", 15)
    tools_used = list(state.get("tools_used", []))
    messages = list(state.get("messages", []))

    # Hard limit
    if iteration >= max_iterations:
        logger.info(f"Max iterations ({max_iterations}) reached, finishing")
        return {
            "messages": [
                HumanMessage(
                    content="You have reached the maximum number of iterations. Based on all data collected so far, "
                    "write a comprehensive analysis report in markdown format. Do NOT call any more tools. "
                    "Provide your best analysis with the information you have."
                )
            ]
        }

    # Repetition detection — catches BOTH exact back-to-back repeats AND
    # rotation loops (A→B→C→A→B→C…): any identical (tool, args) pair firing 3+
    # times, or one tool dominating the recent window, forces a graceful finish.
    tool_calls = []
    for msg in messages:
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls.append((tc.get("name"), json.dumps(tc.get("args", {}), sort_keys=True)))

    force_finish_reason = None
    if len(tool_calls) >= 2 and tool_calls[-1] == tool_calls[-2]:
        force_finish_reason = "the same tool call repeated back-to-back"
    else:
        from collections import Counter

        counts = Counter(tool_calls)
        top, top_n = counts.most_common(1)[0] if counts else (None, 0)
        if top_n >= 3:
            force_finish_reason = f"{top[0]} called with identical arguments {top_n} times"

    if force_finish_reason:
        logger.info(f"Loop detected ({force_finish_reason}), forcing finish")
        return {
            "messages": [
                HumanMessage(
                    content=f"STOP calling tools — {force_finish_reason}. Data fetching has clearly failed for "
                    "this symbol and retrying will not help. Immediately call generate_report with the "
                    "data already collected. If a symbol has no data, state plainly that its data "
                    "source is unavailable; do NOT invent numbers and do NOT retry any fetch tool."
                )
            ]
        }

    # Cost check
    cost = state.get("accumulated_cost", 0)
    if cost >= settings.agent_cost_limit:
        logger.info(f"Cost limit (${cost}) reached, finishing")
        return {
            "final_answer": f"Analysis stopped due to cost limit (${cost}). Partial results available."
        }

    # State-aware progression: drive the LLM through analysis → report → finish.
    # We never need to re-run the same tool. The previous "iteration < 3" and
    # "unique_tools_used < 3" heuristics caused each tool to be called multiple
    # times — see commit 1850c81.
    analysis_tools = {
        "analyze_technical",
        "analyze_fundamental",
        "analyze_sentiment",
        "assess_risk",
        "calculate_position_size",
    }
    tools_set = set(tools_used)
    report_called = "generate_report" in tools_set
    all_analysis_done = analysis_tools.issubset(tools_set)

    if report_called:
        # observe_node has already extracted final_answer from the report. Reflect
        # should not inject further messages; the next decision will END.
        return {}

    if not all_analysis_done:
        missing = sorted(analysis_tools - tools_set)
        logger.info(f"Reflect: {len(missing)} analysis tools still needed: {missing}")
        return {
            "messages": [
                HumanMessage(
                    content=(
                        f"You still need to call: {', '.join(missing)}. "
                        "Call them now (one tool call per message is fine), "
                        "then call generate_report to compile the final report."
                    )
                )
            ]
        }

    logger.info("Reflect: all analysis tools done, prompting for generate_report")
    return {
        "messages": [
            HumanMessage(
                content=(
                    "All analysis tools have been called. Now call generate_report "
                    "to compile the structured final report. Do NOT write a free-form "
                    "markdown summary — the report tool will produce the final output."
                )
            )
        ]
    }


def _reflect_decision(state: ReActState) -> Literal["agent_reason", "__end__"]:
    """Decide whether to continue the loop or END.

    END conditions:
    - `final_answer` was set (by `observe_node` after `generate_report` ran)
    - max iterations reached (safety net)

    The previous `len(msg.content) > 200` heuristic was removed: LLM thinking
    text easily exceeds 200 chars, causing premature END that bypassed the
    analysis-tools progression in `reflect_node`.
    """
    if state.get("final_answer") is not None:
        return END
    if state.get("iteration", 0) >= state.get("max_iterations", 15):
        return END
    return "agent_reason"


def _truncate_messages_for_reasoning(messages: list, max_chars: int = 20000) -> list:
    """Truncate oldest tool results to prevent unbounded context growth.

    Keeps the most recent tool results in full (the LLM needs them),
    only truncates older ones starting from the beginning.
    """
    result = list(messages)
    total = sum(
        len(m.content) if hasattr(m, "content") and isinstance(m.content, str) else 0
        for m in result
    )
    if total <= max_chars:
        return result
    # Truncate oldest tool results first, keep the latest ones intact
    for i in range(len(result)):
        if total <= max_chars:
            break
        m = result[i]
        if isinstance(m, ToolMessage) and len(m.content) > 500:
            old_len = len(m.content)
            result[i] = ToolMessage(
                content=m.content[:500] + "...[truncated]", tool_call_id=m.tool_call_id, name=m.name
            )
            total -= old_len - 500
    return result


def _extract_findings(messages: list) -> str:
    findings = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            findings.append(f"{msg.name}: {msg.content[:200]}")
    return "; ".join(findings[:3]) if findings else "No findings available."


# Keys the graph's state accumulates by appending or merging what a node returns.
# The agent's own copy of the state is kept apart from the graph's, so it folds
# each node's update the same way; any other key is replaced.
_MERGED_KEYS = frozenset(
    {"messages", "agent_outputs", "errors", "tools_used", "tool_call_history", "tool_results"}
)
_UNSET = object()


def _merged_value(state: dict[str, Any], key: str, value: Any) -> Any:
    """Fold one key of a node's update into the agent's state, as the graph would."""
    if key not in _MERGED_KEYS:
        return value
    if key == "tool_results":
        return merge_dicts(state.get("tool_results"), value)
    if isinstance(value, list):
        return list(state.get(key) or []) + value
    return value


class ReActAgent:
    """ReAct autonomous agent for stock analysis."""

    def __init__(self):
        self.graph = build_react_graph()

    async def analyze(
        self,
        query: str,
        symbols: list[str],
        thread_id: str,
        max_iterations: int | None = None,
        progress_callback: Any | None = None,
    ) -> dict[str, Any]:
        initial_state = create_initial_react_state(
            query=query,
            symbols=symbols,
            thread_id=thread_id,
            max_iterations=max_iterations,
        )

        final_state: dict[str, Any] = dict(initial_state)
        async for event in self.graph.astream(initial_state):
            for node_name, node_state in event.items():
                if node_state is not None:
                    for key, value in node_state.items():
                        merged = _merged_value(final_state, key, value)
                        if merged is not _UNSET:
                            final_state[key] = merged
                if progress_callback:
                    await progress_callback(node_name, node_state or {})

        # Extract answer from final_answer or last AI message
        answer = final_state.get("final_answer")
        if not answer:
            messages = final_state.get("messages", [])
            for msg in reversed(messages):
                if isinstance(msg, AIMessage) and msg.content:
                    answer = msg.content
                    break
        if not answer:
            answer = "Analysis completed but no conclusion was generated."

        # Salvage path: the model skipped generate_report and emitted the report
        # payload inline. Promote it to a structured report so both the answer
        # (markdown) and the report dict match the generate_report path's shape.
        report = final_state.get("report")
        report_formula_version = final_state.get("report_formula_version") if report is not None else None
        if report is None and isinstance(answer, str):
            salvaged = _salvage_inline_report(answer)
            if salvaged is not None:
                try:
                    answer = _report_to_markdown(salvaged)
                    report = salvaged
                except Exception:  # noqa: BLE001 - keep the raw answer on render failure
                    report = None

        return {
            "answer": answer,
            "report": report,
            "formula_version": report_formula_version,
            "iterations": final_state.get("iteration", 0),
            "tools_used": final_state.get("tools_used", []),
            "cost": final_state.get("accumulated_cost", 0),
        }
