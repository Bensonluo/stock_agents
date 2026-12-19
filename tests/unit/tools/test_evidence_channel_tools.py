"""The ReAct analysis tools state their evidence on the side-channel key."""

from typing import Any

import pandas as pd
import pytest

from app.analysis.technical import analyze_daily
from app.tools.analysis import auto_tools


@pytest.mark.asyncio
async def test_valuation_tool_states_evidence_on_the_side_channel(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {
            "financial_data": {"TEST": {"metrics": {"trailing_eps": 6.0, "ps_ratio": 3.0}}},
            "market_data": {"TEST": {"current_price": 150.0}},
        }

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)

    result = await auto_tools.analyze_valuation.ainvoke({"symbol": "TEST"})

    assert "evidence" not in result
    assert result["_evidence"]
    assert all("name" in record for record in result["_evidence"])


def test_side_channel_keeps_a_result_without_evidence_unchanged() -> None:
    result = {"status": "insufficient_data", "evidence": []}

    assert auto_tools._to_side_channel(result) == {"status": "insufficient_data"}


def _daily(days: int = 300) -> dict[str, Any]:
    closes = [100.0 * (1.002**i) for i in range(days)]
    return {
        "dates": [d.date().isoformat() for d in pd.bdate_range("2023-08-01", periods=days)],
        "open": closes,
        "high": [c * 1.01 for c in closes],
        "low": [c * 0.99 for c in closes],
        "close": closes,
        "volume": [1_000_000.0] * days,
    }


@pytest.mark.asyncio
async def test_technical_tool_states_the_daily_engines_evidence(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {"market_data": {"TEST": {"current_price": 170.0, "historical_data": _daily()}}}

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)

    result = await auto_tools.analyze_technical.ainvoke({"symbol": "TEST"})

    assert "evidence" not in result
    names = {record["name"] for record in result["_evidence"]}
    assert {"sma_daily_20", "sma_daily_50", "sma_daily_200", "rsi_daily_14"} <= names
    assert all(record["source"] == "market_data_history" for record in result["_evidence"])
    # The headline numbers and their evidence agree.
    by_name = {record["name"]: record for record in result["_evidence"]}
    assert by_name["rsi_daily_14"]["value"] == result["indicators"]["rsi"]


@pytest.mark.asyncio
async def test_technical_tool_matches_the_pipeline_engine_number_for_number(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {"market_data": {"TEST": {"current_price": 170.0, "historical_data": _daily()}}}

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)

    react = await auto_tools.analyze_technical.ainvoke({"symbol": "TEST"})
    pipeline = analyze_daily(
        _daily(), symbol="TEST", current_price=170.0, source="market_data_history"
    )

    for key in ("indicators", "signals", "support", "resistance", "sentiment"):
        assert react[key] == pipeline[key]


def test_weekly_sma_evidence_names_its_source() -> None:
    summary = auto_tools._weekly_sma("TEST", _daily(900))

    assert summary["_evidence"]
    assert {record["source"] for record in summary["_evidence"]} == {"market_data_history"}


@pytest.mark.asyncio
async def test_fundamental_tool_states_the_score_evidence(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {
            "financial_data": {"TEST": {"metrics": {"roe": 0.22, "pe_ratio": 12.0}}},
            "market_data": {"TEST": {"current_price": 150.0}},
        }

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)

    result = await auto_tools.analyze_fundamental.ainvoke({"symbol": "TEST"})

    assert "score_evidence" not in result
    assert [record["name"] for record in result["_evidence"]] == ["roe", "pe_ratio"]
