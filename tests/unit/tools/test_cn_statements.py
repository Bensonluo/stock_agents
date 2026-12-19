"""The three statements of an A-share symbol, from AkShare's Sina report tables.

A six-digit symbol had no statement source on either path, so its statement
quality always read ``insufficient_data``. The Sina tables state each line item
as a column and each report date as a row, newest first, and the income and
cash-flow figures are cumulative within a year; the quality engine reads annual
points, so only the year-end rows are kept.
"""

from typing import Any

import pandas as pd
import pytest

from app.analysis.fundamental.engine import compact_quality_view, financial_quality
from app.config import get_settings
from app.tools.data import cn_statements, statements

LEG = "akshare-cn-statements"


def _sina(dates: list[str], columns: dict[str, list[Any]]) -> pd.DataFrame:
    frame = pd.DataFrame({"报告日": dates})
    for name, values in columns.items():
        frame[name] = values
    return frame


def _frames() -> dict[str, pd.DataFrame]:
    dates = ["20260930", "20251231", "20250930", "20241231", "20231231", "20221231"]
    return {
        "资产负债表": _sina(
            dates,
            {
                "归属于母公司股东权益合计": [1.0, 2000.0, 0.9, 1800.0, 1600.0, 1400.0],
                "货币资金": [1.0] * 6,
            },
        ),
        "利润表": _sina(
            dates,
            {
                "营业总收入": [90.0, 400.0, 95.0, 380.0, 350.0, 300.0],
                "营业成本": [9.0, 40.0, 9.5, 39.0, 36.0, 32.0],
                "净利润": [40.0, 180.0, 42.0, 170.0, 150.0, 120.0],
            },
        ),
        "现金流量表": _sina(
            dates,
            {
                "经营活动产生的现金流量净额": [30.0, 160.0, 31.0, 150.0, 140.0, 130.0],
                "购建固定资产、无形资产和其他长期资产所支付的现金": [
                    3.0,
                    12.0,
                    3.1,
                    11.0,
                    10.0,
                    9.0,
                ],
            },
        ),
    }


ANNUAL = ["2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]


def test_annual_rows_only_oldest_first_under_the_names_the_engine_reads() -> None:
    block = cn_statements.cn_statements_to_block(_frames())

    assert block is not None
    assert block["income_statement"]["dates"] == ANNUAL
    assert block["income_statement"]["data"]["Operating Revenue"] == [300.0, 350.0, 380.0, 400.0]
    assert block["income_statement"]["data"]["Net Income"] == [120.0, 150.0, 170.0, 180.0]
    # Gross profit is the top line less the cost of that line, stated by the table apart.
    assert block["income_statement"]["data"]["Gross Profit"] == [268.0, 314.0, 341.0, 360.0]
    # Capex leaves the company: it is stated as a negative outflow, the way yfinance states it.
    assert block["cash_flow"]["data"]["Capital Expenditure"] == [-9.0, -10.0, -11.0, -12.0]
    assert block["cash_flow"]["data"]["Operating Cash Flow"] == [130.0, 140.0, 150.0, 160.0]
    assert block["balance_sheet"]["data"]["Stockholders Equity"] == [1400.0, 1600.0, 1800.0, 2000.0]
    # A line the engine does not read stays out of the block.
    assert "货币资金" not in block["balance_sheet"]["data"]
    # An A-share annual report is due within four months of the year end
    # (by April 30), later than the 60-day lag yfinance's frames take.
    assert block["income_statement"]["visible_from"] == [
        "2023-04-30",
        "2024-04-29",
        "2025-04-30",
        "2026-04-30",
    ]
    assert block["cash_flow"]["visible_from"] == block["income_statement"]["visible_from"]


def test_the_latest_five_year_ends_are_kept() -> None:
    frames = _frames()
    for name, column, value in (
        ("利润表", "营业总收入", 500.0),
        ("资产负债表", "归属于母公司股东权益合计", 2200.0),
        ("现金流量表", "经营活动产生的现金流量净额", 170.0),
    ):
        frame = frames[name]
        head = frame.iloc[[0]].copy()
        head["报告日"] = "20261231"
        head[column] = value
        frames[name] = pd.concat([head, frame], ignore_index=True)

    block = cn_statements.cn_statements_to_block(frames)

    assert block is not None
    for statement in ("income_statement", "balance_sheet", "cash_flow"):
        assert block[statement]["dates"] == [*ANNUAL, "2026-12-31"]


def test_a_row_without_a_number_in_every_year_kept_is_left_out() -> None:
    frames = _frames()
    frames["利润表"]["营业成本"] = [None] * 6

    block = cn_statements.cn_statements_to_block(frames)

    assert block is not None
    assert "Gross Profit" not in block["income_statement"]["data"]
    assert "Operating Revenue" in block["income_statement"]["data"]


def test_no_annual_row_states_none() -> None:
    frames = _frames()
    for frame in frames.values():
        frame.drop(frame.index, inplace=True)

    assert cn_statements.cn_statements_to_block(frames) is None


def test_the_quality_engine_reads_the_block() -> None:
    block = cn_statements.cn_statements_to_block(_frames())

    result = financial_quality(block, symbol="TEST")

    view = compact_quality_view(result)
    assert view["status"] == "available"
    assert view["cfo_to_net_income"] == pytest.approx(160.0 / 180.0, abs=1e-4)
    assert view["revenue_cagr"] == pytest.approx((400.0 / 300.0) ** (1 / 3) - 1, abs=1e-4)


def _sina_tables(stock: str, symbol: str) -> pd.DataFrame:
    return _frames()[symbol]


def test_an_a_share_symbol_reads_its_statements_through_the_seam(monkeypatch) -> None:
    calls: list[tuple[str, str]] = []

    def fake(stock: str, symbol: str) -> pd.DataFrame:
        calls.append((stock, symbol))
        return _sina_tables(stock, symbol)

    monkeypatch.setattr(cn_statements.ak, "stock_financial_report_sina", fake)

    block = statements.fetch_statements("600519")

    assert block is not None
    assert calls == [
        ("sh600519", "资产负债表"),
        ("sh600519", "利润表"),
        ("sh600519", "现金流量表"),
    ]
    assert block["income_statement"]["dates"] == ANNUAL


def test_a_shenzhen_symbol_is_asked_by_its_own_prefix(monkeypatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        cn_statements.ak,
        "stock_financial_report_sina",
        lambda stock, symbol: seen.append(stock) or _frames()[symbol],
    )

    assert statements.fetch_statements("000001") is not None
    assert set(seen) == {"sz000001"}


def test_the_akshare_gate_leaves_the_statements_unfetched(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "akshare_enabled", False)

    def refuse(stock: str, symbol: str) -> pd.DataFrame:
        raise AssertionError("akshare must not be reached")

    monkeypatch.setattr(cn_statements.ak, "stock_financial_report_sina", refuse)

    assert statements.fetch_statements("600519") is None


def test_a_paused_leg_is_not_attempted(monkeypatch) -> None:
    from app.tools.data.provider_backoff import PROVIDER_FAILURE, note_provider_failure

    def refuse(stock: str, symbol: str) -> pd.DataFrame:
        raise AssertionError("a paused leg must not be asked")

    monkeypatch.setattr(cn_statements.ak, "stock_financial_report_sina", refuse)
    for _ in range(3):
        note_provider_failure(LEG, PROVIDER_FAILURE)

    assert statements.fetch_statements("600519") is None


def test_a_raising_download_states_none_and_counts_on_the_leg(monkeypatch) -> None:
    from app.tools.data.provider_backoff import provider_backoff_snapshot

    def refuse(stock: str, symbol: str) -> pd.DataFrame:
        raise ConnectionError("down")

    monkeypatch.setattr(cn_statements.ak, "stock_financial_report_sina", refuse)

    assert statements.fetch_statements("600519") is None
    assert statements.fetch_statements("600519") is None
    assert statements.fetch_statements("600519") is None

    # Three provider-level failures pause the leg, and a row is disclosed from then on.
    assert provider_backoff_snapshot()[LEG]["consecutive_failures"] == 3
