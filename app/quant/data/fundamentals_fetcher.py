"""Resilient async fetcher and TTL/disk cache for CN PIT fundamentals and valuations.

Fetches Eastmoney financial indicators (``ak.stock_financial_analysis_indicator_em``)
and daily valuation histories (``ak.stock_value_em``, with ``ak.stock_zh_valuation_baidu``
market-cap fallback) under bounded concurrency, request pacing, transient-error retries,
and ``settings.akshare_enabled`` gating.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import settings
from app.quant.data.fundamentals import (
    EASTMONEY_RESTATEMENT_CAVEAT,
    FundamentalBundle,
    FundamentalRecord,
    SymbolValuationHistory,
    extract_cn_code,
    parse_baidu_market_cap,
    parse_eastmoney_financials,
    parse_eastmoney_valuations,
    to_eastmoney_secucode,
)

logger = logging.getLogger(__name__)

# Mandatory external provider query arguments (AkShare Eastmoney / Baidu APIs).
_EM_INDICATOR_ARG = "按报告期"
_BAIDU_MCAP_INDICATOR = "总市值"
_BAIDU_PERIOD_ARG = "近五年"

_CACHE_TTL_SECONDS = 6 * 3600
_CACHE_MAX_ENTRIES = 256
_RESTATEMENT_GAP_DAYS = 30

_MEM_CACHE: dict[str, tuple[float, list[FundamentalRecord], SymbolValuationHistory | None]] = {}


def clear_fundamentals_cache() -> None:
    """Clear the bounded in-memory fundamentals/valuation cache."""
    _MEM_CACHE.clear()


def _serialize_cache_entry(
    records: Sequence[FundamentalRecord],
    valuation: SymbolValuationHistory | None,
) -> dict[str, Any]:
    def _iso(ts: pd.Timestamp | None) -> str | None:
        return ts.strftime("%Y-%m-%d") if ts is not None else None

    return {
        "saved_at": time.time(),
        "records": [
            {
                "symbol": r.symbol,
                "period_end": _iso(r.period_end),
                "notice_date": _iso(r.notice_date),
                "report_quarter": r.report_quarter,
                "revenue": r.revenue,
                "net_profit": r.net_profit,
                "deducted_net_profit": r.deducted_net_profit,
                "operating_cash_flow": r.operating_cash_flow,
                "book_equity": r.book_equity,
                "debt_to_asset": r.debt_to_asset,
                "gross_margin": r.gross_margin,
                "net_margin": r.net_margin,
                "roe_ytd": r.roe_ytd,
                "revenue_yoy": r.revenue_yoy,
                "net_profit_yoy": r.net_profit_yoy,
                "update_date": _iso(r.update_date),
                "source": r.source,
            }
            for r in records
        ],
        "valuation": (
            {
                "symbol": valuation.symbol,
                "source": valuation.source,
                "dates": [d.strftime("%Y-%m-%d") for d in valuation.market_cap.index],
                "market_cap": [float(v) for v in valuation.market_cap.to_numpy()],
                "shares_dates": (
                    [d.strftime("%Y-%m-%d") for d in valuation.total_shares.index]
                    if valuation.total_shares is not None
                    else None
                ),
                "total_shares": (
                    [float(v) for v in valuation.total_shares.to_numpy()]
                    if valuation.total_shares is not None
                    else None
                ),
            }
            if valuation is not None
            else None
        ),
    }


def _deserialize_cache_entry(
    payload: Mapping[str, Any],
) -> tuple[list[FundamentalRecord], SymbolValuationHistory | None]:
    records = [
        FundamentalRecord(
            symbol=str(item["symbol"]),
            period_end=pd.Timestamp(item["period_end"]),
            notice_date=pd.Timestamp(item["notice_date"]),
            report_quarter=int(item["report_quarter"]),
            revenue=item.get("revenue"),
            net_profit=item.get("net_profit"),
            deducted_net_profit=item.get("deducted_net_profit"),
            operating_cash_flow=item.get("operating_cash_flow"),
            book_equity=item.get("book_equity"),
            debt_to_asset=item.get("debt_to_asset"),
            gross_margin=item.get("gross_margin"),
            net_margin=item.get("net_margin"),
            roe_ytd=item.get("roe_ytd"),
            revenue_yoy=item.get("revenue_yoy"),
            net_profit_yoy=item.get("net_profit_yoy"),
            update_date=(pd.Timestamp(item["update_date"]) if item.get("update_date") else None),
            source=str(item.get("source", "eastmoney")),
        )
        for item in payload.get("records", [])
    ]
    val_raw = payload.get("valuation")
    valuation: SymbolValuationHistory | None = None
    if isinstance(val_raw, Mapping):
        mcap = pd.Series(
            val_raw.get("market_cap") or [],
            index=pd.to_datetime(val_raw.get("dates") or []),
            dtype=float,
        )
        shares: pd.Series | None = None
        if val_raw.get("shares_dates") and val_raw.get("total_shares"):
            shares = pd.Series(
                val_raw["total_shares"],
                index=pd.to_datetime(val_raw["shares_dates"]),
                dtype=float,
            )
        valuation = SymbolValuationHistory(
            symbol=str(val_raw["symbol"]),
            market_cap=mcap,
            total_shares=shares,
            source=str(val_raw.get("source", "eastmoney")),
        )
    return records, valuation


def _cache_read(
    symbol: str, *, cache_dir: Path | None, ttl_seconds: float
) -> tuple[list[FundamentalRecord], SymbolValuationHistory | None] | None:
    mem = _MEM_CACHE.get(symbol)
    if mem is not None:
        ts, recs, val = mem
        if (time.monotonic() - ts) <= ttl_seconds:
            return list(recs), val
        _MEM_CACHE.pop(symbol, None)

    if cache_dir is None:
        return None
    path = cache_dir / f"cn_fundamentals_{re.sub(r'[^A-Za-z0-9_.-]', '_', symbol)}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if (time.time() - float(payload.get("saved_at", 0.0))) > ttl_seconds:
            return None
        recs, val = _deserialize_cache_entry(payload)
        _cache_write_mem(symbol, recs, val)
        return recs, val
    except Exception as exc:  # noqa: BLE001 - corrupt cache must not block fresh fetch
        logger.debug("Ignoring unreadable fundamental cache %s: %s", path, exc)
        return None


def _cache_write_mem(
    symbol: str,
    records: list[FundamentalRecord],
    valuation: SymbolValuationHistory | None,
) -> None:
    if len(_MEM_CACHE) >= _CACHE_MAX_ENTRIES:
        oldest = min(_MEM_CACHE, key=lambda k: _MEM_CACHE[k][0])
        _MEM_CACHE.pop(oldest, None)
    _MEM_CACHE[symbol] = (time.monotonic(), list(records), valuation)


def _cache_write_disk(
    symbol: str,
    records: list[FundamentalRecord],
    valuation: SymbolValuationHistory | None,
    *,
    cache_dir: Path | None,
) -> None:
    if cache_dir is None:
        return
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", symbol)
        target = cache_dir / f"cn_fundamentals_{safe}.json"
        tmp = cache_dir / f".cn_fundamentals_{safe}.{os.getpid()}.tmp"
        tmp.write_text(
            json.dumps(_serialize_cache_entry(records, valuation)),
            encoding="utf-8",
        )
        os.replace(tmp, target)
    except OSError as exc:
        logger.warning("Failed writing fundamental cache for %s: %s", symbol, exc)


def _default_em_financials(secucode: str) -> pd.DataFrame:
    import akshare as ak

    return ak.stock_financial_analysis_indicator_em(symbol=secucode, indicator=_EM_INDICATOR_ARG)


def _default_em_valuations(cn_code: str) -> pd.DataFrame:
    import akshare as ak

    return ak.stock_value_em(symbol=cn_code)


def _default_baidu_mcap(cn_code: str) -> pd.DataFrame:
    import akshare as ak

    return ak.stock_zh_valuation_baidu(
        symbol=cn_code, indicator=_BAIDU_MCAP_INDICATOR, period=_BAIDU_PERIOD_ARG
    )


async def _call_with_retry(
    fn: Callable[[str], pd.DataFrame],
    arg: str,
    *,
    max_retries: int,
    base_delay_sec: float,
) -> pd.DataFrame:
    attempts = max(1, int(max_retries) + 1)
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            return await asyncio.to_thread(fn, arg)
        except (ConnectionError, TimeoutError, OSError) as exc:
            last_exc = exc
            if idx + 1 >= attempts:
                raise
            await asyncio.sleep(base_delay_sec * (2**idx))
    assert last_exc is not None  # pragma: no cover
    raise last_exc


def _count_restated_records(records_by_symbol: Mapping[str, Sequence[FundamentalRecord]]) -> int:
    gap = pd.Timedelta(days=_RESTATEMENT_GAP_DAYS)
    count = 0
    for recs in records_by_symbol.values():
        for rec in recs:
            if rec.update_date is not None and (rec.update_date - rec.notice_date) > gap:
                count += 1
    return count


async def fetch_cn_fundamentals_and_valuations(
    symbols: Sequence[str],
    *,
    max_concurrency: int = 2,
    request_pause_sec: float = 0.15,
    max_retries: int = 2,
    use_cache: bool = True,
    cache_dir: Path | None = None,
    cache_ttl_seconds: float = _CACHE_TTL_SECONDS,
    financials_fn: Callable[[str], pd.DataFrame] | None = None,
    valuations_fn: Callable[[str], pd.DataFrame] | None = None,
    baidu_mcap_fn: Callable[[str], pd.DataFrame] | None = None,
) -> FundamentalBundle:
    """Concurrently fetch CN PIT financials and daily market caps with bounded concurrency.

    Respects ``settings.akshare_enabled`` (config-off skips all provider calls cleanly).
    Non-CN tickers are ignored rather than counted as failures.
    """
    unique = list(dict.fromkeys(s.strip().upper() for s in symbols if s and s.strip()))
    if not unique or not bool(getattr(settings, "akshare_enabled", True)):
        return FundamentalBundle(records_by_symbol={}, valuations_by_symbol={}, failed_symbols=[])

    fin_loader = financials_fn or _default_em_financials
    val_loader = valuations_fn or _default_em_valuations
    baidu_loader = baidu_mcap_fn or _default_baidu_mcap
    sem = asyncio.Semaphore(max(1, int(max_concurrency)))
    retry_delay = max(0.05, float(request_pause_sec))

    async def _one(
        sym: str,
    ) -> tuple[str, list[FundamentalRecord], SymbolValuationHistory | None, bool]:
        cn_code = extract_cn_code(sym)
        secucode = to_eastmoney_secucode(sym)
        if cn_code is None or secucode is None:
            return sym, [], None, False

        if use_cache:
            cached = _cache_read(sym, cache_dir=cache_dir, ttl_seconds=cache_ttl_seconds)
            if cached is not None:
                return sym, cached[0], cached[1], False

        async with sem:
            valuation: SymbolValuationHistory | None = None
            try:
                val_df = await _call_with_retry(
                    val_loader, cn_code, max_retries=max_retries, base_delay_sec=retry_delay
                )
                parsed_val = parse_eastmoney_valuations(sym, val_df)
                if not parsed_val.market_cap.empty:
                    valuation = parsed_val
            except Exception as exc:  # noqa: BLE001 - fall back to Baidu market cap
                logger.warning("Eastmoney valuation fetch failed for %s: %s", sym, exc)

            if valuation is None:
                try:
                    baidu_df = await _call_with_retry(
                        baidu_loader, cn_code, max_retries=max_retries, base_delay_sec=retry_delay
                    )
                    parsed_fb = parse_baidu_market_cap(sym, baidu_df)
                    if not parsed_fb.market_cap.empty:
                        valuation = parsed_fb
                except Exception as exc:  # noqa: BLE001 - valuation stays None
                    logger.warning("Baidu market-cap fallback failed for %s: %s", sym, exc)

            if request_pause_sec > 0:
                await asyncio.sleep(request_pause_sec)

            records: list[FundamentalRecord] = []
            fin_failed = False
            try:
                fin_df = await _call_with_retry(
                    fin_loader, secucode, max_retries=max_retries, base_delay_sec=retry_delay
                )
                records = parse_eastmoney_financials(
                    sym,
                    fin_df,
                    total_shares=valuation.total_shares if valuation is not None else None,
                )
            except Exception as exc:  # noqa: BLE001 - isolate provider error
                logger.warning("Eastmoney financials fetch failed for %s: %s", sym, exc)
                fin_failed = True

            if (records or valuation is not None) and use_cache:
                _cache_write_mem(sym, records, valuation)
                _cache_write_disk(sym, records, valuation, cache_dir=cache_dir)

            failed = fin_failed and valuation is None
            return sym, records, valuation, failed

    outcomes = await asyncio.gather(*(_one(sym) for sym in unique))
    records_map: dict[str, list[FundamentalRecord]] = {}
    valuations_map: dict[str, SymbolValuationHistory] = {}
    failed_syms: list[str] = []

    for sym, recs, val, failed in outcomes:
        if recs:
            records_map[sym] = recs
        if val is not None and not val.market_cap.empty:
            valuations_map[sym] = val
        if failed:
            failed_syms.append(sym)

    return FundamentalBundle(
        records_by_symbol=records_map,
        valuations_by_symbol=valuations_map,
        failed_symbols=sorted(failed_syms),
        restated_records_count=_count_restated_records(records_map),
        restatement_caveat=EASTMONEY_RESTATEMENT_CAVEAT,
    )
