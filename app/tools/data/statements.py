"""The three financial statements, shared by the pipeline and the ReAct seam.

The statement-quality engine (revenue trend, cash quality, red flags) reads
``income_statement`` / ``balance_sheet`` / ``cash_flow`` in the block shape the
pipeline's data agent builds. This module is that download for callers which
have no data agent: yfinance behind its toggle, six-digit A-share symbols left
to the AkShare legs, and any failure stated as ``None``.
"""

from typing import Any

import pandas as pd
import yfinance as yf

from app.config import get_settings
from app.tools.data.cn_statements import fetch_cn_statements
from app.tools.data.fetcher_common import _convert_to_yahoo_symbol
from app.utils.logging import get_logger

logger = get_logger(__name__)

STATEMENT_KEYS = ("income_statement", "balance_sheet", "cash_flow")


def statement_to_dict(df: pd.DataFrame | None) -> dict[str, Any]:
    """One statement frame as ``{"dates": [...], "data": {row: [...]}}``.

    Each period is stamped with the date it became visible (period end plus
    the reporting lag), so a backtest cannot read a statement before it was
    filed. An empty frame reads ``{}``.
    """
    if df is None or df.empty:
        return {}

    from app.backtest import stamp_visibility

    return stamp_visibility(
        {
            "dates": [d.strftime("%Y-%m-%d") for d in df.columns],
            "data": {row: df.loc[row].tolist() for row in df.index},
        }
    )


def _sync_fetch_statements(yahoo_symbol: str) -> dict[str, Any]:
    ticker = yf.Ticker(yahoo_symbol)
    frames = {
        "income_statement": ticker.income_stmt,
        "balance_sheet": ticker.balance_sheet,
        "cash_flow": ticker.cashflow,
    }
    return {key: statement_to_dict(frame) for key, frame in frames.items()}


def fetch_statements(symbol: str) -> dict[str, Any]:
    """The three statements of a non-A-share symbol; ``None`` when not fetched.

    Runs the download on the calling thread; an event loop should hand it to
    ``asyncio.to_thread``.
    """
    if symbol.isdigit() and len(symbol) == 6:
        return fetch_cn_statements(symbol)
    if not get_settings().yfinance_enabled:
        return None
    try:
        return _sync_fetch_statements(_convert_to_yahoo_symbol(symbol))
    except Exception as e:
        logger.warning(f"[statements] download failed for {symbol}: {e}")
        return None
