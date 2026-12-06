"""The ReAct route patches a legacy inline payload, and nothing else.

Older runs answered with the report payload itself (JSON, or a Python dict
literal), and the route filled in the company name, price and sector the model
had left out. A newer run answers in markdown, in which each section is a JSON
block: the first block is one section, not the payload, and rewriting it would
replace the whole answer with that section.
"""

import json
from typing import Any

import pytest

from app.api.routes import agent as route

_MARKDOWN = (
    "# Test Report\n\n"
    "## Executive Summary\n\n"
    "It looks fine.\n\n"
    "## Overview\n\n"
    '```json\n{"market_summary": {"TEST": {}}, "symbols_analyzed": ["TEST"]}\n```\n\n'
    "## Technical Analysis\n\n"
    '```json\n{"by_symbol": {"TEST": {"current_price": 101.25}}}\n```\n'
)


async def _no_data(symbol: str) -> dict[str, Any]:
    return {}


async def _one_stock(symbol: str) -> dict[str, Any]:
    return {"market_data": {"company_name": "Test Corp", "current_price": 101.25}}


@pytest.mark.asyncio
async def test_a_markdown_answer_is_left_as_it_is(monkeypatch) -> None:
    monkeypatch.setattr(route, "fetch_stock_data", _no_data)

    assert await route._enrich_overview(_MARKDOWN, ["TEST"]) == _MARKDOWN


@pytest.mark.asyncio
async def test_a_section_shaped_json_answer_is_left_as_it_is(monkeypatch) -> None:
    monkeypatch.setattr(route, "fetch_stock_data", _no_data)
    section = json.dumps({"market_summary": {"TEST": {}}, "symbols_analyzed": ["TEST"]})

    assert await route._enrich_overview(section, ["TEST"]) == section


@pytest.mark.asyncio
async def test_a_legacy_inline_payload_is_still_patched(monkeypatch) -> None:
    monkeypatch.setattr(route, "fetch_stock_data", _one_stock)
    legacy = json.dumps(
        {
            "title": "Legacy Report",
            "sections": {"overview": {"market_summary": {"TEST": {}}}},
            "metadata": {"symbols": ["TEST"], "query": "Analyze TEST"},
        }
    )

    patched = json.loads(await route._enrich_overview(legacy, ["TEST"]))

    summary = patched["sections"]["overview"]["market_summary"]["TEST"]
    assert summary["company_name"] == "Test Corp"
    assert summary["current_price"] == 101.25
    assert patched["executive_summary"]
