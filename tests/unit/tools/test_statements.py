"""The three statements on the ReAct seam.

The pipeline's data agent downloads the statements the statement-quality
engine reads (revenue trend, cash quality, red flags); the ReAct seam used to
carry metrics alone, so that engine always answered ``insufficient_data``.
"""

from typing import Any

import pandas as pd
import pytest

from app.config import get_settings
from app.tools.analysis import auto_tools
from app.tools.data import statements

DATES = ["2025-09-30", "2024-09-30"]


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {"Total Revenue": [400.0, 390.0], "Gross Profit": [180.0, 170.0]},
        index=pd.to_datetime(DATES),
    ).T


class _Ticker:
    income_stmt = _frame()
    balance_sheet = None
    cashflow = pd.DataFrame(
        {"Operating Cash Flow": [120.0, 110.0], "Capital Expenditure": [-10.0, -9.0]},
        index=pd.to_datetime(DATES),
    ).T


def test_fetch_statements_converts_the_three_frames(monkeypatch) -> None:
    monkeypatch.setattr(statements, "yf", type("YF", (), {"Ticker": lambda s: _Ticker()}))

    block = statements.fetch_statements("AAPL")

    assert block["income_statement"]["dates"] == DATES
    assert block["income_statement"]["data"]["Total Revenue"] == [400.0, 390.0]
    assert block["cash_flow"]["data"]["Operating Cash Flow"] == [120.0, 110.0]
    assert block["balance_sheet"] == {}


def test_fetch_statements_is_off_with_the_yfinance_gate(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "yfinance_enabled", False)

    def refuse(self, s):
        raise AssertionError("yfinance must not be reached")

    monkeypatch.setattr(statements.yf, "Ticker", refuse)

    assert statements.fetch_statements("AAPL") is None


def test_fetch_statements_hands_an_a_share_symbol_to_the_akshare_tables(monkeypatch) -> None:
    # The A-share download has its own module and its own tests; the seam only routes to it.
    block = {"income_statement": {"dates": ["2025-12-31"], "data": {}}}
    monkeypatch.setattr(statements, "fetch_cn_statements", lambda symbol: block)

    def refuse(self, s):
        raise AssertionError("yfinance must not be asked for an A-share symbol")

    monkeypatch.setattr(statements.yf, "Ticker", refuse)

    assert statements.fetch_statements("600000") is block


def test_a_raising_download_states_none(monkeypatch) -> None:
    def refuse(self, s):
        raise ConnectionError("down")

    monkeypatch.setattr(statements.yf, "Ticker", refuse)

    assert statements.fetch_statements("AAPL") is None


@pytest.mark.asyncio
async def test_quality_view_reads_the_attached_statements(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {
            "financial_data": {"TEST": {"metrics": {"roe": 0.22}}},
            "market_data": {"TEST": {"current_price": 150.0}},
        }

    async def attached(symbol: str, financial: dict[str, Any]) -> dict[str, Any]:
        return {
            "income_statement": {"dates": DATES, "data": {"Total Revenue": [400.0, 390.0]}},
            "cash_flow": {
                "dates": DATES,
                "data": {
                    "Operating Cash Flow": [120.0, 110.0],
                    "Capital Expenditure": [-10.0, -9.0],
                },
            },
        }

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)
    monkeypatch.setattr(auto_tools, "attach_statements", attached)

    result = await auto_tools.analyze_fundamental.ainvoke({"symbol": "TEST"})

    assert result["quality"]["status"] == "available"
    assert result["quality"]["revenue_trend"]["cagr"] is not None
    assert "revenue_cagr" in {record["name"] for record in result["_evidence"]}


@pytest.mark.asyncio
async def test_tool_states_each_record_once(monkeypatch) -> None:
    async def fetched(symbol: str) -> dict[str, Any]:
        return {
            "financial_data": {"TEST": {"metrics": {"roe": 0.22}}},
            "market_data": {"TEST": {"current_price": 150.0}},
        }

    def quality(financial: dict[str, Any], *, symbol: str, source: str) -> dict[str, Any]:
        return {
            "status": "available",
            "revenue_trend": {"cagr": 0.03},
            "cash_quality": {"cfo_latest": 120.0},
            "red_flags": [],
            "evidence": [{"name": "cfo_latest", "value": 120.0}],
        }

    monkeypatch.setattr(auto_tools, "_fetch_and_split", fetched)
    monkeypatch.setattr(auto_tools, "financial_quality", quality)

    result = await auto_tools.analyze_fundamental.ainvoke({"symbol": "TEST"})

    names = [record["name"] for record in result["_evidence"]]
    assert names.count("cfo_latest") == 1
    assert "_evidence" not in result["quality"]
