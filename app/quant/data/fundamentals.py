"""Point-in-time (PIT) CN fundamental filings, TTM construction, and daily market caps.

Primary CN A-share sources (AkShare / Eastmoney, plain HTTP without JS decryption):
- ``ak.stock_financial_analysis_indicator_em(symbol="600519.SH", indicator="按报告期")``:
  quarterly/annual financial indicators including ``REPORT_DATE`` (valid time),
  ``NOTICE_DATE`` (transaction / announcement time), ``UPDATE_DATE``, total revenue,
  parent net profit, recurring net profit, BPS, operating cash flow per share, margins,
  debt-to-asset ratio, and YoY growth rates.
- ``ak.stock_value_em(symbol="600519")``:
  daily unadjusted valuation history providing ``总市值`` (total market cap in CNY)
  and ``总股本`` (total share count).  ``ak.stock_zh_valuation_baidu`` acts as a
  market-cap fallback when Eastmoney valuation history is unavailable.

Split-proof & zero-lookahead guarantees:
1. Per-share ``BPS`` and ``MGJYXJJE`` are multiplied by ``total_shares`` as of
   ``period_end`` (not the later trading date), keeping book equity and operating
   cash flow continuous across bonus issues and capital-reserve transfers.
2. Every record becomes visible strictly on ``max(notice_date + lag_days, period_end)``
   (default ``lag_days = 1`` to prevent same-day after-close filing leakage).
3. Trailing twelve-month (TTM) flows for Q1/Q2/Q3 use ``YTD_cur + FY_prev - YTD_prev_same_q``
   computed exclusively from filings visible as of that date.
4. Caveat disclosed in bundle metadata: Eastmoney stores latest-reported figures per
   period, so restatements occurring between ``NOTICE_DATE`` and ``UPDATE_DATE`` are
   not versioned historically.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_PIT_LAG_DAYS = 1
FUNDAMENTAL_FIELDS: tuple[str, ...] = (
    "ni_ttm",
    "deducted_ni_ttm",
    "revenue_ttm",
    "ocf_ttm",
    "book_equity",
    "roe_ttm",
    "gross_margin",
    "net_margin",
    "debt_to_asset",
    "revenue_yoy",
    "net_profit_yoy",
)
EASTMONEY_RESTATEMENT_CAVEAT = (
    "Eastmoney financial indicators reflect latest-reported values per period; "
    "historical restatements between notice_date and update_date are not versioned."
)

# Mandatory external provider column keys (Eastmoney / Baidu AkShare DataFrames).
_EM_REPORT_TYPE_TO_QUARTER: dict[str, int] = {
    "一季报": 1,  # Q1
    "中报": 2,  # H1 / interim
    "三季报": 3,  # Q3
    "年报": 4,  # Annual
}
_EM_VAL_DATE_COL = "数据日期"
_EM_VAL_MCAP_COL = "总市值"
_EM_VAL_SHARES_COL = "总股本"
_YIYUAN_TO_CNY = 1e8

_CN_SIX_DIGIT_RE = re.compile(r"^(\d{6})(?:\.(SS|SH|SZ|BJ))?$", re.IGNORECASE)
_SHARES_LOOKUP_MAX_GAP_DAYS = 30


@dataclass(frozen=True)
class FundamentalRecord:
    """One bitemporal financial filing snapshot for a single equity."""

    symbol: str
    period_end: pd.Timestamp
    notice_date: pd.Timestamp
    report_quarter: int
    revenue: float | None = None
    net_profit: float | None = None
    deducted_net_profit: float | None = None
    operating_cash_flow: float | None = None
    book_equity: float | None = None
    debt_to_asset: float | None = None
    gross_margin: float | None = None
    net_margin: float | None = None
    roe_ytd: float | None = None
    revenue_yoy: float | None = None
    net_profit_yoy: float | None = None
    update_date: pd.Timestamp | None = None
    source: str = "eastmoney"


@dataclass(frozen=True)
class SymbolValuationHistory:
    """Daily unadjusted market capitalization and optional share-count series."""

    symbol: str
    market_cap: pd.Series
    total_shares: pd.Series | None = None
    source: str = "eastmoney"


@dataclass(frozen=True)
class FundamentalBundle:
    """Batch fetch output combining PIT filings, daily valuations, and audit counts."""

    records_by_symbol: dict[str, list[FundamentalRecord]]
    valuations_by_symbol: dict[str, SymbolValuationHistory]
    failed_symbols: list[str]
    restated_records_count: int = 0
    restatement_caveat: str = EASTMONEY_RESTATEMENT_CAVEAT


def extract_cn_code(symbol: str) -> str | None:
    """Return the bare 6-digit CN A-share code, or ``None`` for non-CN symbols."""
    match = _CN_SIX_DIGIT_RE.match(symbol.strip().upper())
    return match.group(1) if match else None


def to_eastmoney_secucode(symbol: str) -> str | None:
    """Convert a CN A-share ticker to Eastmoney ``SECUCODE`` (e.g. ``600519.SH``)."""
    match = _CN_SIX_DIGIT_RE.match(symbol.strip().upper())
    if match is None:
        return None
    code, suffix = match.group(1), match.group(2)
    if suffix:
        return f"{code}.SH" if suffix.upper() in ("SH", "SS") else f"{code}.{suffix.upper()}"
    if code.startswith(("920", "8", "4")):
        return f"{code}.BJ"
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def _to_timestamp(value: Any) -> pd.Timestamp | None:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    try:
        ts = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(ts):
        return None
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.normalize()


def _to_float(value: Any, *, scale: float = 1.0) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num * scale


def _infer_quarter(report_type: Any, period_end: pd.Timestamp) -> int | None:
    if isinstance(report_type, str) and report_type.strip() in _EM_REPORT_TYPE_TO_QUARTER:
        return _EM_REPORT_TYPE_TO_QUARTER[report_type.strip()]
    return {3: 1, 6: 2, 9: 3, 12: 4}.get(int(period_end.month))


def _shares_as_of(total_shares: pd.Series | None, period_end: pd.Timestamp) -> float | None:
    """Return the latest positive share count strictly ``<= period_end`` within gap guard."""
    if total_shares is None or total_shares.empty:
        return None
    s = total_shares.dropna()
    if s.empty:
        return None
    prior = s.loc[:period_end]
    if prior.empty:
        return None
    matched_date = pd.Timestamp(prior.index[-1])
    if (period_end - matched_date).days > _SHARES_LOOKUP_MAX_GAP_DAYS:
        return None
    val = _to_float(prior.iloc[-1])
    return val if (val is not None and val > 0.0) else None


def parse_eastmoney_valuations(symbol: str, frame: pd.DataFrame | None) -> SymbolValuationHistory:
    """Normalize ``ak.stock_value_em`` daily market cap and share counts."""
    sym = symbol.strip().upper()
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        empty = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
        return SymbolValuationHistory(symbol=sym, market_cap=empty, total_shares=None)
    if _EM_VAL_DATE_COL not in frame.columns or _EM_VAL_MCAP_COL not in frame.columns:
        empty = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
        return SymbolValuationHistory(symbol=sym, market_cap=empty, total_shares=None)

    dates = pd.to_datetime(frame[_EM_VAL_DATE_COL], errors="coerce")
    valid_mask = dates.notna()
    work = frame.loc[valid_mask].copy()
    idx = pd.DatetimeIndex(dates.loc[valid_mask])
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    idx = idx.normalize()

    mcap = pd.Series(
        pd.to_numeric(work[_EM_VAL_MCAP_COL], errors="coerce").to_numpy(dtype=float),
        index=idx,
        dtype=float,
    )
    mcap = mcap[~mcap.index.duplicated(keep="last")].sort_index()
    mcap = mcap.where(np.isfinite(mcap) & (mcap > 0.0)).dropna()

    shares: pd.Series | None = None
    if _EM_VAL_SHARES_COL in work.columns:
        sh = pd.Series(
            pd.to_numeric(work[_EM_VAL_SHARES_COL], errors="coerce").to_numpy(dtype=float),
            index=idx,
            dtype=float,
        )
        sh = sh[~sh.index.duplicated(keep="last")].sort_index()
        sh = sh.where(np.isfinite(sh) & (sh > 0.0)).dropna()
        shares = sh if not sh.empty else None

    return SymbolValuationHistory(
        symbol=sym,
        market_cap=mcap,
        total_shares=shares,
        source="eastmoney",
    )


def parse_baidu_market_cap(symbol: str, frame: pd.DataFrame | None) -> SymbolValuationHistory:
    """Normalize ``ak.stock_zh_valuation_baidu`` total market cap (100M CNY -> CNY)."""
    sym = symbol.strip().upper()
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        empty = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
        return SymbolValuationHistory(
            symbol=sym, market_cap=empty, total_shares=None, source="baidu"
        )
    if "date" not in frame.columns or "value" not in frame.columns:
        empty = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
        return SymbolValuationHistory(
            symbol=sym, market_cap=empty, total_shares=None, source="baidu"
        )

    dates = pd.to_datetime(frame["date"], errors="coerce")
    valid_mask = dates.notna()
    idx = pd.DatetimeIndex(dates.loc[valid_mask])
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    idx = idx.normalize()
    vals = pd.to_numeric(frame.loc[valid_mask, "value"], errors="coerce").to_numpy(dtype=float)
    mcap = pd.Series(vals * _YIYUAN_TO_CNY, index=idx, dtype=float)
    mcap = mcap[~mcap.index.duplicated(keep="last")].sort_index()
    mcap = mcap.where(np.isfinite(mcap) & (mcap > 0.0)).dropna()
    return SymbolValuationHistory(symbol=sym, market_cap=mcap, total_shares=None, source="baidu")


def parse_eastmoney_financials(
    symbol: str,
    frame: pd.DataFrame | None,
    *,
    total_shares: pd.Series | None = None,
) -> list[FundamentalRecord]:
    """Parse ``ak.stock_financial_analysis_indicator_em`` into split-proof records."""
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    sym = symbol.strip().upper()
    records: list[FundamentalRecord] = []

    for _, row in frame.iterrows():
        period_end = _to_timestamp(row.get("REPORT_DATE"))
        notice_date = _to_timestamp(row.get("NOTICE_DATE"))
        if period_end is None or notice_date is None:
            continue
        quarter = _infer_quarter(row.get("REPORT_TYPE"), period_end)
        if quarter is None:
            continue

        shares = _shares_as_of(total_shares, period_end)
        bps = _to_float(row.get("BPS"))
        ocf_ps = _to_float(row.get("MGJYXJJE"))
        book_equity = (bps * shares) if (bps is not None and shares is not None) else None
        ocf_total = (ocf_ps * shares) if (ocf_ps is not None and shares is not None) else None

        records.append(
            FundamentalRecord(
                symbol=sym,
                period_end=period_end,
                notice_date=notice_date,
                report_quarter=quarter,
                revenue=_to_float(row.get("TOTALOPERATEREVE")),
                net_profit=_to_float(row.get("PARENTNETPROFIT")),
                deducted_net_profit=_to_float(row.get("KCFJCXSYJLR")),
                operating_cash_flow=ocf_total,
                book_equity=book_equity,
                debt_to_asset=_to_float(row.get("ZCFZL"), scale=0.01),
                gross_margin=_to_float(row.get("XSMLL"), scale=0.01),
                net_margin=_to_float(row.get("XSJLL"), scale=0.01),
                roe_ytd=_to_float(row.get("ROEJQ"), scale=0.01),
                revenue_yoy=_to_float(row.get("TOTALOPERATEREVETZ"), scale=0.01),
                net_profit_yoy=_to_float(row.get("PARENTNETPROFITTZ"), scale=0.01),
                update_date=_to_timestamp(row.get("UPDATE_DATE")),
                source="eastmoney",
            )
        )

    records.sort(key=lambda r: (r.notice_date, r.period_end))
    return records


# ---------------------------------------------------------------------------
# Strict point-in-time (bitemporal) alignment and TTM engine
# ---------------------------------------------------------------------------


def _ttm_metric(
    cur: FundamentalRecord,
    visible_by_key: Mapping[tuple[int, int], FundamentalRecord],
    attr: str,
) -> float:
    cur_val = getattr(cur, attr)
    if cur_val is None or not math.isfinite(cur_val):
        return np.nan
    if cur.report_quarter == 4:
        return float(cur_val)

    prev_year = int(cur.period_end.year) - 1
    prev_fy = visible_by_key.get((prev_year, 4))
    prev_same_q = visible_by_key.get((prev_year, cur.report_quarter))
    if prev_fy is None or prev_same_q is None:
        return np.nan
    fy_val = getattr(prev_fy, attr)
    same_q_val = getattr(prev_same_q, attr)
    if fy_val is None or same_q_val is None:
        return np.nan
    if not (math.isfinite(fy_val) and math.isfinite(same_q_val)):
        return np.nan
    return float(cur_val + fy_val - same_q_val)


def _snapshot_from_visible(
    visible_by_key: Mapping[tuple[int, int], FundamentalRecord],
) -> dict[str, float]:
    cur = max(visible_by_key.values(), key=lambda r: (r.period_end, r.notice_date))
    ni_ttm = _ttm_metric(cur, visible_by_key, "net_profit")
    deducted_ttm = _ttm_metric(cur, visible_by_key, "deducted_net_profit")
    rev_ttm = _ttm_metric(cur, visible_by_key, "revenue")
    ocf_ttm = _ttm_metric(cur, visible_by_key, "operating_cash_flow")
    book_eq = (
        float(cur.book_equity)
        if (cur.book_equity is not None and math.isfinite(cur.book_equity))
        else np.nan
    )

    if math.isfinite(ni_ttm) and math.isfinite(book_eq) and book_eq > 0.0:
        roe_ttm = float(ni_ttm / book_eq)
    elif cur.book_equity is None:
        roe_ttm = _ttm_metric(cur, visible_by_key, "roe_ytd")
    else:
        roe_ttm = np.nan

    def _opt(val: float | None) -> float:
        return float(val) if (val is not None and math.isfinite(val)) else np.nan

    return {
        "ni_ttm": ni_ttm,
        "deducted_ni_ttm": deducted_ttm,
        "revenue_ttm": rev_ttm,
        "ocf_ttm": ocf_ttm,
        "book_equity": book_eq,
        "roe_ttm": roe_ttm,
        "gross_margin": _opt(cur.gross_margin),
        "net_margin": _opt(cur.net_margin),
        "debt_to_asset": _opt(cur.debt_to_asset),
        "revenue_yoy": _opt(cur.revenue_yoy),
        "net_profit_yoy": _opt(cur.net_profit_yoy),
    }


def _align_symbol_records(
    dates: pd.DatetimeIndex,
    records: Sequence[FundamentalRecord],
    *,
    lag_days: int,
) -> pd.DataFrame:
    if not records or len(dates) == 0:
        return pd.DataFrame(np.nan, index=dates, columns=list(FUNDAMENTAL_FIELDS), dtype=float)

    lag = pd.Timedelta(days=lag_days)
    grouped: dict[pd.Timestamp, list[FundamentalRecord]] = {}
    for rec in records:
        eff = max(rec.notice_date.normalize() + lag, rec.period_end.normalize())
        grouped.setdefault(eff, []).append(rec)

    visible_by_key: dict[tuple[int, int], FundamentalRecord] = {}
    event_dates: list[pd.Timestamp] = []
    event_rows: list[dict[str, float]] = []

    for eff in sorted(grouped):
        for rec in sorted(grouped[eff], key=lambda r: (r.period_end, r.notice_date)):
            key = (int(rec.period_end.year), int(rec.report_quarter))
            prev = visible_by_key.get(key)
            if prev is None or rec.notice_date >= prev.notice_date:
                visible_by_key[key] = rec
        event_dates.append(eff)
        event_rows.append(_snapshot_from_visible(visible_by_key))

    events = pd.DataFrame(event_rows, index=pd.DatetimeIndex(event_dates), dtype=float)
    events = events.reindex(columns=list(FUNDAMENTAL_FIELDS))
    # Map each panel date strictly to the latest event row with effective_date <= date.
    # Positional lookup (rather than column-wise ffill) preserves explicit NaNs in newer
    # snapshots so missing fields (e.g. gross margin on financials) never carry stale values.
    pos = events.index.searchsorted(dates, side="right") - 1
    out = np.full((len(dates), len(FUNDAMENTAL_FIELDS)), np.nan, dtype=float)
    valid = pos >= 0
    if bool(np.any(valid)):
        out[valid] = events.to_numpy(dtype=float)[pos[valid]]
    return pd.DataFrame(out, index=dates, columns=list(FUNDAMENTAL_FIELDS), dtype=float)


def align_fundamentals_to_panel(
    dates: pd.DatetimeIndex,
    symbols: Sequence[str],
    records_by_symbol: Mapping[str, Sequence[FundamentalRecord]],
    *,
    lag_days: int = DEFAULT_PIT_LAG_DAYS,
) -> dict[str, pd.DataFrame]:
    """Align bitemporal fundamental filings onto ``dates x symbols`` with zero look-ahead."""
    if lag_days < 0:
        raise ValueError(f"lag_days must be non-negative, got {lag_days}")
    ordered_syms = [str(s) for s in symbols]
    per_sym = {
        sym: _align_symbol_records(dates, records_by_symbol.get(sym, ()), lag_days=lag_days)
        for sym in ordered_syms
    }
    return {
        field_name: pd.DataFrame(
            {sym: per_sym[sym][field_name] for sym in ordered_syms},
            index=dates,
            dtype=float,
        )
        for field_name in FUNDAMENTAL_FIELDS
    }


def align_market_caps_to_panel(
    dates: pd.DatetimeIndex,
    symbols: Sequence[str],
    valuations_by_symbol: Mapping[str, SymbolValuationHistory],
) -> pd.DataFrame | None:
    """Align daily unadjusted market capitalizations onto ``dates x symbols``."""
    ordered_syms = [str(s) for s in symbols]
    cols: dict[str, pd.Series] = {}
    has_any = False
    for sym in ordered_syms:
        val = valuations_by_symbol.get(sym)
        if val is not None and not val.market_cap.empty:
            aligned = val.market_cap.reindex(dates)
            if aligned.notna().any():
                has_any = True
            cols[sym] = aligned
        else:
            cols[sym] = pd.Series(np.nan, index=dates, dtype=float)
    if not has_any:
        return None
    return pd.DataFrame(cols, index=dates, dtype=float)
