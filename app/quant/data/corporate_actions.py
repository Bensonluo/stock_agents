"""Multi-source corporate-action fetcher for CN A-shares (CNINFO) and US/HK (yfinance).

Both providers are normalized to the canonical ``CorporateActionEvent`` units used by
``CorporateActionStore``:
  * ``split``: share multiplier (``> 0``, ``!= 1.0``)
  * ``dividend``: cash per **post-split** share on ``ex_date``

Provider quirks handled explicitly:
  * **yfinance** (``Ticker.actions``) retroactively divides historical ``Dividends`` by
    every split strictly after the dividend's ex-date. We invert that adjustment using
    ``effective_div(d) = yf_div(d) * prod(split(s) for s > d)`` across the full actions
    history before filtering to ``[start_date, end_date]``.
  * **CNINFO** (``ak.stock_dividend_cninfo``) reports CN bonus/transfer/cash ratios per
    10 **pre-split** shares and can emit multiple rows on the same ``除权日`` (e.g.
    regular + special dividends). We aggregate rows per ``ex_date`` and divide per-share
    cash by the same-day ``split_ratio`` so post-split shares receive the exact payout.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import math
import re
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

import pandas as pd

from app.config import settings
from app.quant.execution.corporate_actions import (
    CorporateActionEvent,
    coalesce_corporate_actions,
)

logger = logging.getLogger(__name__)

_CN_SIX_DIGIT_RE = re.compile(r"^(\d{6})(?:\.(?:SS|SH|SZ|BJ))?$", re.IGNORECASE)
_HK_CODE_RE = re.compile(r"^(\d{4,5})\.HK$", re.IGNORECASE)
_CA_CACHE_TTL_SECONDS = 6 * 3600
_CA_CACHE_MAX_ENTRIES = 256
_CA_CACHE: dict[tuple[str, str, str], tuple[float, list[CorporateActionEvent]]] = {}
# AkShare's CNINFO endpoint invokes py_mini_racer (V8), whose address pool aborts
# the process if initialized or entered concurrently from multiple worker threads.
_CNINFO_LOCK = threading.RLock()

CorporateActionsFetcher = Callable[..., Any]


def _extract_cn_code(symbol: str) -> str | None:
    match = _CN_SIX_DIGIT_RE.match(symbol.strip().upper())
    return match.group(1) if match else None


def _to_yfinance_symbol(symbol: str) -> str:
    clean = symbol.strip().upper()
    cn = _extract_cn_code(clean)
    if cn is not None:
        if "." in clean:
            return clean.replace(".SH", ".SS")
        if cn.startswith(("6", "9")):
            return f"{cn}.SS"
        if cn.startswith(("4", "8")):
            return f"{cn}.BJ"
        return f"{cn}.SZ"
    if _HK_CODE_RE.match(clean):
        return clean
    return clean


def _normalize_date(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (pd.Timestamp, datetime.datetime, datetime.date)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text or text.lower() in ("nat", "nan", "none"):
        return None
    try:
        parsed = pd.Timestamp(text)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(parsed) else parsed.strftime("%Y-%m-%d")


def _safe_float(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    return num if math.isfinite(num) else 0.0


def parse_yfinance_actions(
    symbol: str,
    frame: pd.DataFrame | None,
    *,
    start_date: str,
    end_date: str,
) -> list[CorporateActionEvent]:
    """Normalize a yfinance ``Ticker.actions`` DataFrame into canonical events."""
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return []

    sym = symbol.strip().upper()
    has_div = "Dividends" in frame.columns
    has_split = "Stock Splits" in frame.columns
    if not has_div and not has_split:
        return []

    all_splits: list[tuple[str, float]] = []
    raw_divs: list[tuple[str, float]] = []

    for idx, row in frame.iterrows():
        ex_date = _normalize_date(idx)
        if ex_date is None:
            continue
        if has_split:
            split_val = _safe_float(row.get("Stock Splits"))
            if split_val > 0.0 and abs(split_val - 1.0) > 1e-9:
                all_splits.append((ex_date, split_val))
        if has_div:
            div_val = _safe_float(row.get("Dividends"))
            if div_val > 0.0:
                raw_divs.append((ex_date, div_val))

    events: list[CorporateActionEvent] = []
    for ex_date, split_val in all_splits:
        if start_date <= ex_date <= end_date:
            events.append(
                CorporateActionEvent(
                    symbol=sym,
                    ex_date=ex_date,
                    action_type="split",
                    value=split_val,
                    source="yfinance",
                    description=f"Split {split_val:g}x",
                )
            )

    for ex_date, div_val in raw_divs:
        if not (start_date <= ex_date <= end_date):
            continue
        # Undo retroactive split-adjustment for any splits strictly after this ex-date.
        later_factor = 1.0
        for split_date, split_val in all_splits:
            if split_date > ex_date:
                later_factor *= split_val
        effective_div = div_val * later_factor
        if effective_div > 0.0:
            events.append(
                CorporateActionEvent(
                    symbol=sym,
                    ex_date=ex_date,
                    action_type="dividend",
                    value=effective_div,
                    source="yfinance",
                    description=f"Cash dividend {effective_div:.4f}",
                )
            )

    return coalesce_corporate_actions(events)


def parse_cninfo_actions(
    symbol: str,
    frame: pd.DataFrame | None,
    *,
    start_date: str,
    end_date: str,
) -> list[CorporateActionEvent]:
    """Normalize an AkShare CNINFO dividend/split DataFrame into canonical events."""
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return []

    sym = symbol.strip().upper()
    ex_col = (
        "除权日"
        if "除权日" in frame.columns
        else ("除权除息日" if "除权除息日" in frame.columns else None)
    )
    if ex_col is None:
        return []

    per_day: dict[str, dict[str, Any]] = {}
    for _, row in frame.iterrows():
        ex_date = _normalize_date(row.get(ex_col))
        if ex_date is None or not (start_date <= ex_date <= end_date):
            continue
        bonus = max(0.0, _safe_float(row.get("送股比例")))
        transfer = max(0.0, _safe_float(row.get("转增比例")))
        cash_per_10 = max(0.0, _safe_float(row.get("派息比例")))
        if bonus <= 0.0 and transfer <= 0.0 and cash_per_10 <= 0.0:
            continue
        bucket = per_day.setdefault(
            ex_date, {"bonus": 0.0, "transfer": 0.0, "cash_per_10": 0.0, "notes": []}
        )
        bucket["bonus"] += bonus
        bucket["transfer"] += transfer
        bucket["cash_per_10"] += cash_per_10
        note = str(row.get("实施方案分红说明") or "").strip()
        if note and note.lower() != "nan" and note not in bucket["notes"]:
            bucket["notes"].append(note)

    events: list[CorporateActionEvent] = []
    for ex_date, bucket in per_day.items():
        split_ratio = 1.0 + (bucket["bonus"] + bucket["transfer"]) / 10.0
        desc = "; ".join(bucket["notes"])
        if abs(split_ratio - 1.0) > 1e-9:
            events.append(
                CorporateActionEvent(
                    symbol=sym,
                    ex_date=ex_date,
                    action_type="split",
                    value=split_ratio,
                    source="cninfo",
                    description=desc or f"Bonus/transfer {split_ratio:g}x",
                )
            )
        if bucket["cash_per_10"] > 0.0:
            # CNINFO quotes cash per 10 pre-split shares; convert to per post-split share.
            post_split_div = (bucket["cash_per_10"] / 10.0) / split_ratio
            events.append(
                CorporateActionEvent(
                    symbol=sym,
                    ex_date=ex_date,
                    action_type="dividend",
                    value=post_split_div,
                    source="cninfo",
                    description=desc or f"Cash dividend {post_split_div:.4f}",
                )
            )

    return coalesce_corporate_actions(events)


def _default_cninfo_fetch(cn_code: str) -> pd.DataFrame:
    with _CNINFO_LOCK:
        import akshare as ak

        return ak.stock_dividend_cninfo(symbol=cn_code)


def _default_yfinance_fetch(yf_symbol: str) -> pd.DataFrame:
    import yfinance as yf

    return yf.Ticker(yf_symbol).actions


def _cache_get(key: tuple[str, str, str]) -> list[CorporateActionEvent] | None:
    entry = _CA_CACHE.get(key)
    if entry is None:
        return None
    ts, events = entry
    if (time.monotonic() - ts) > _CA_CACHE_TTL_SECONDS:
        _CA_CACHE.pop(key, None)
        return None
    return list(events)


def _cache_put(key: tuple[str, str, str], events: list[CorporateActionEvent]) -> None:
    if len(_CA_CACHE) >= _CA_CACHE_MAX_ENTRIES:
        oldest_key = min(_CA_CACHE, key=lambda k: _CA_CACHE[k][0])
        _CA_CACHE.pop(oldest_key, None)
    _CA_CACHE[key] = (time.monotonic(), list(events))


async def fetch_corporate_actions(
    symbols: Sequence[str],
    *,
    start_date: str,
    end_date: str,
    max_concurrency: int = 4,
    cninfo_fn: Callable[[str], pd.DataFrame] | None = None,
    yfinance_fn: Callable[[str], pd.DataFrame] | None = None,
    use_cache: bool = True,
) -> dict[str, list[CorporateActionEvent]]:
    """Fetch canonical corporate actions for ``symbols`` within ``[start_date, end_date]``.

    Respects ``AKSHARE_ENABLED`` and ``YFINANCE_ENABLED`` toggles (config-off skips the
    provider without calling it). Failures on one symbol are logged and isolated.
    """
    unique = list(dict.fromkeys(s.strip().upper() for s in symbols if s and s.strip()))
    if not unique or start_date > end_date:
        return {sym: [] for sym in unique}

    ak_on = bool(getattr(settings, "akshare_enabled", True))
    yf_on = bool(getattr(settings, "yfinance_enabled", True))

    cn_loader = cninfo_fn or _default_cninfo_fetch
    yf_loader = yfinance_fn or _default_yfinance_fetch
    sem = asyncio.Semaphore(max(1, int(max_concurrency)))

    async def _one(sym: str) -> list[CorporateActionEvent]:
        cache_key = (sym, start_date, end_date)
        if use_cache:
            cached = _cache_get(cache_key)
            if cached is not None:
                return cached

        async with sem:
            cn_code = _extract_cn_code(sym)
            if cn_code is not None and ak_on:
                try:

                    def _serialized_cninfo(code: str = cn_code) -> pd.DataFrame:
                        with _CNINFO_LOCK:
                            return cn_loader(code)

                    frame = await asyncio.to_thread(_serialized_cninfo)
                    events = parse_cninfo_actions(
                        sym, frame, start_date=start_date, end_date=end_date
                    )
                    if use_cache:
                        _cache_put(cache_key, events)
                    return events
                except Exception as exc:  # noqa: BLE001 - isolate provider error and fall back
                    logger.warning("CNINFO corporate-action fetch failed for %s: %s", sym, exc)

            if yf_on:
                try:
                    yf_sym = _to_yfinance_symbol(sym)
                    frame = await asyncio.to_thread(yf_loader, yf_sym)
                    events = parse_yfinance_actions(
                        sym, frame, start_date=start_date, end_date=end_date
                    )
                    if use_cache:
                        _cache_put(cache_key, events)
                    return events
                except Exception as exc:  # noqa: BLE001 - isolate provider error
                    logger.warning("yfinance corporate-action fetch failed for %s: %s", sym, exc)

            return []

    batches = await asyncio.gather(*(_one(sym) for sym in unique))
    return dict(zip(unique, batches, strict=True))
