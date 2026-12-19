"""The three financial statements of an A-share symbol, from AkShare's Sina tables.

A six-digit symbol had no statement source on either path, so its statement
quality always read ``insufficient_data``. ``stock_financial_report_sina`` states
each line item as a column and each report date as a row, newest first. The
income and cash-flow figures accumulate within a year (a half-year report states
six months), while the quality engine reads one point per year, so only the
year-end rows are kept and they are stated under the names that engine reads.
"""

from typing import Any

import akshare as ak
import pandas as pd

from app.backtest.point_in_time import visible_from
from app.config import get_settings
from app.tools.data.provider_backoff import (
    note_provider_failure,
    note_provider_result,
    provider_leg_open,
)
from app.tools.data.provider_health import record_provider_outcome
from app.utils.logging import get_logger

logger = get_logger(__name__)

LEG = "akshare-cn-statements"

# How many year ends a statement carries: the annual frame yfinance states is four to five.
ANNUAL_ROWS = 5

# An A-share annual report is due within four months of the year end (by
# April 30), later than the 60 days ``statement_to_dict`` stamps by default.
CN_ANNUAL_REPORT_LAG_DAYS = 120

_BALANCE_SHEET = "资产负债表"
_INCOME = "利润表"
_CASH_FLOW = "现金流量表"

_EQUITY = "归属于母公司股东权益合计"
_TOP_LINE = "营业总收入"
_COST_OF_SALES = "营业成本"
_NET_INCOME = "净利润"
_OPERATING_CASH = "经营活动产生的现金流量净额"
_CAPEX_PAID = "购建固定资产、无形资产和其他长期资产所支付的现金"


def _number(value: Any) -> float | None:
    if isinstance(value, int | float) and pd.notna(value) and value == value:
        return float(value)
    return None


def _annual_frames(frames: dict[str, pd.DataFrame | None]) -> dict[str, pd.DataFrame] | None:
    """Each table cut to its latest ``ANNUAL_ROWS`` year ends, oldest first.

    Each statement keeps the year ends its own table states; the quality
    engine reads every statement by the dates that statement carries.
    """
    cut: dict[str, pd.DataFrame] = {}
    for name, frame in frames.items():
        if frame is None or frame.empty or "报告日" not in frame.columns:
            return None
        annual = frame[frame["报告日"].astype(str).str.endswith("1231")]
        if annual.empty:
            return None
        cut[name] = annual.sort_values("报告日").tail(ANNUAL_ROWS)
    return cut


def _row(frame: pd.DataFrame, column: str) -> list[float | None] | None:
    if column not in frame.columns:
        return None
    return [_number(value) for value in frame[column].tolist()]


def _kept(values: list[float | None] | None) -> list[float] | None:
    """A row is stated only when every period kept carries a number."""
    if values is None or any(value is None for value in values):
        return None
    return [value for value in values if value is not None]


def cn_statements_to_block(frames: dict[str, pd.DataFrame | None]) -> dict[str, Any] | None:
    """The three Sina tables as the statement block the pipeline's data agent builds.

    ``None`` when a table states no year end.
    """
    from app.tools.data.statements import statement_to_dict

    annual = _annual_frames(frames)
    if annual is None:
        return None

    def block(name: str, rows: dict[str, list[float]]) -> dict[str, Any]:
        dates = annual[name]["报告日"].astype(str).tolist()
        stated = statement_to_dict(pd.DataFrame(rows, index=pd.to_datetime(dates)).T)
        if not stated:
            return stated
        return {
            **stated,
            "visible_from": [
                visible_from(period, CN_ANNUAL_REPORT_LAG_DAYS).isoformat()
                for period in stated["dates"]
            ],
        }

    income: dict[str, list[float]] = {}
    top_line, cost = _kept(_row(annual[_INCOME], _TOP_LINE)), _kept(
        _row(annual[_INCOME], _COST_OF_SALES)
    )
    if top_line:
        income["Operating Revenue"] = top_line
        if cost:
            income["Gross Profit"] = [a - b for a, b in zip(top_line, cost, strict=True)]
    net_income = _kept(_row(annual[_INCOME], _NET_INCOME))
    if net_income:
        income["Net Income"] = net_income
    cash: dict[str, list[float]] = {}
    operating = _kept(_row(annual[_CASH_FLOW], _OPERATING_CASH))
    if operating:
        cash["Operating Cash Flow"] = operating
    capex = _kept(_row(annual[_CASH_FLOW], _CAPEX_PAID))
    if capex:
        # The table states what was paid as a positive amount; an outflow leaves as a negative one.
        cash["Capital Expenditure"] = [-value for value in capex]
    equity = _kept(_row(annual[_BALANCE_SHEET], _EQUITY))
    balance = {"Stockholders Equity": equity} if equity else {}

    return {
        "income_statement": block(_INCOME, income),
        "balance_sheet": block(_BALANCE_SHEET, balance),
        "cash_flow": block(_CASH_FLOW, cash),
    }


def _sina_symbol(symbol: str) -> str:
    """A six-digit A-share code with the market prefix Sina states it by."""
    if symbol.startswith("0") or symbol.startswith("3"):
        return f"sz{symbol}"
    if symbol.startswith(("4", "8")):
        return f"bj{symbol}"
    return f"sh{symbol}"


def fetch_cn_statements(symbol: str) -> dict[str, Any] | None:
    """The three statements of an A-share symbol; ``None`` when not fetched.

    Behind ``AKSHARE_ENABLED`` and the provider back-off. Runs on the calling
    thread; an event loop should hand it to ``asyncio.to_thread``.
    """
    if not get_settings().akshare_enabled:
        return None
    if not provider_leg_open(LEG):
        return None
    stock = _sina_symbol(symbol)
    try:
        frames = {
            name: ak.stock_financial_report_sina(stock=stock, symbol=name)
            for name in (_BALANCE_SHEET, _INCOME, _CASH_FLOW)
        }
    except Exception as e:
        note_provider_failure(LEG, e)
        record_provider_outcome(LEG, "fail", f"{type(e).__name__}: {e}")
        logger.warning(f"[statements] A-share download failed for {symbol}: {e}")
        return None
    note_provider_result(LEG, "ok")
    record_provider_outcome(LEG, "ok")
    return cn_statements_to_block(frames)
