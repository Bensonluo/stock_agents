"""CN snapshot volume must be share-denominated, not 手 (lots).

The orchestrator merges the AkShare CN snapshot into the yfinance snapshot
PER KEY (``_merge_symbol_maps``): yfinance's ``avg_volume`` (shares) and
52-week fields survive while AkShare's spot ``volume`` overrides — so the
shipped overview carried ``volume: 39808`` (手) beside ``avg_volume:
3639033`` (shares) for live 600519, a 100× unit incoherence in the same
block. Any reader (human, frontend, LLM narrative) dividing one by the
other concludes the stock traded at ~1% of its normal volume.

The report-level ``volume`` key's unit contract is SHARES — the unit the
yfinance path (``info["volume"]``) and ``avg_volume`` already speak. Both
CN seams that can populate that key must convert 手→股 at the seam:

- ``_sync_fetch_akshare_stock_info`` — the spot-table slice the pipeline
  agent merges beside yfinance keys.
- ``_akshare_cn`` — the ReAct provider-chain fallback that serves the
  whole snapshot when Yahoo is dark (deploy host); its last-bar volume
  must not flip the report field's unit by environment.

Historical bars stay 手 deliberately: their consumers (technical weekly
aggregation, cross volume confirmation) are unit-invariant, and the risk
layer's dollar-volume prefers 成交额. This file pins the SNAPSHOT unit.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from app.agents.data_agent import _sync_fetch_akshare_stock_info
from app.orchestration.orchestrator import _merge_symbol_maps
from app.tools.data.fetcher import _akshare_cn

# Live 600519 shape (2026-11-27): EM spot 成交量 is in 手.
_SPOT_COLUMNS = (
    "代码",
    "名称",
    "最新价",
    "涨跌额",
    "涨跌幅",
    "成交量",
    "成交额",
    "振幅",
    "最高",
    "最低",
    "今开",
    "昨收",
)
_SPOT_ROW = (
    "600519",
    "贵州茅台",
    1472.36,
    3.36,
    0.23,
    39_808,  # 手
    5.86e9,
    1.2,
    1475.0,
    1466.0,
    1469.0,
    1469.0,
)


def _spot_df() -> pd.DataFrame:
    return pd.DataFrame([dict(zip(_SPOT_COLUMNS, _SPOT_ROW))])


def test_spot_slice_converts_lots_to_shares() -> None:
    """The slice seam emits shares: 成交量 39,808 手 -> 3,980,800 股."""
    info = _sync_fetch_akshare_stock_info("600519", _spot_df())

    assert info is not None
    assert info["volume"] == 3_980_800
    # The rest of the row passes through untouched.
    assert info["current_price"] == 1472.36
    assert info["amount"] == pytest.approx(5.86e9)


def test_merged_snapshot_volume_speaks_avg_volume_units() -> None:
    """The defect itself: after the per-key merge, volume and avg_volume
    must share a unit — shares — so their ratio is a real volume ratio."""
    yfinance_snapshot = {
        "symbol": "600519",
        "company_name": "Kweichow Moutai Co., Ltd.",
        "current_price": 1470.0,
        "volume": 3_900_000,  # yfinance info volume — shares
        "avg_volume": 3_639_033,  # yfinance averageVolume — shares
        "52_week_high": 1568.0,
    }
    akshare_snapshot = {
        "symbol": "600519",
        "current_price": 1472.36,
        "volume": 3_980_800,  # post-fix: 39,808 手 × 100
        "change": 3.36,
        "change_percent": 0.23,
    }

    merged = _merge_symbol_maps({"600519": yfinance_snapshot}, {"600519": akshare_snapshot})[
        "600519"
    ]

    # AkShare still wins the fresh fields per key…
    assert merged["current_price"] == 1472.36
    assert merged["change_percent"] == 0.23
    # …yfinance-only keys survive…
    assert merged["avg_volume"] == 3_639_033
    assert merged["company_name"] == "Kweichow Moutai Co., Ltd."
    # …and the volume pair is one unit: today's volume vs average volume.
    assert merged["volume"] == 3_980_800
    assert merged["volume"] / merged["avg_volume"] == pytest.approx(1.094, abs=0.01)


class _BarsAk:
    """EM hist bars with 成交量 in 手; financials dead (degrades alone)."""

    def stock_zh_a_hist(self, symbol: str, **kwargs: Any) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "日期": "2026-11-26",
                    "开盘": 1469.0,
                    "收盘": 1469.0,
                    "最高": 1472.0,
                    "最低": 1466.0,
                    "成交量": 36_000,
                    "成交额": 5.3e9,
                },
                {
                    "日期": "2026-11-27",
                    "开盘": 1469.0,
                    "收盘": 1472.36,
                    "最高": 1475.0,
                    "最低": 1466.0,
                    "成交量": 39_808,
                    "成交额": 5.86e9,
                },
            ]
        )

    def stock_financial_analysis_indicator(self, symbol: str) -> pd.DataFrame:
        raise RuntimeError("sina down")


@pytest.mark.asyncio
async def test_react_chain_cn_snapshot_volume_in_shares() -> None:
    """When the provider chain serves the whole CN snapshot (Yahoo dark),
    the snapshot volume key still speaks shares — same report field, same
    unit regardless of which path populated it."""
    result = await _akshare_cn("600519", _BarsAk())

    market = result["market_data"]
    assert market["current_price"] == 1472.36
    assert market["volume"] == 3_980_800  # 39,808 手 × 100
    # History bars keep the EM 手 contract — unit-invariant consumers.
    assert market["historical_data"]["volume"] == [36_000, 39_808]
