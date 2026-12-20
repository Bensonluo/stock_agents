"""Calendar-aware benchmark returns for stitched walk-forward test dates."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.tools.data.exchange_sessions import (
    EXCHANGE_FOR_MARKET,
    SUPPORTED_WINDOWS,
    exchange_sessions,
)

MAX_MISSING = 40


def benchmark_test_returns(
    closes: pd.Series | None,
    market: str,
    panel_dates: pd.DatetimeIndex,
    test_dates: pd.DatetimeIndex,
    folds: list[dict[str, Any]],
    *,
    unaligned: bool = True,
) -> tuple[pd.Series, dict[str, Any]]:
    """Read each test return against the immediately preceding known session."""
    # Each market's benchmark is read on its own exchange's sessions while the
    # panel stays inside the range this adapter serves; another market, or a
    # range beyond it, keeps the benchmark's own observed dates and says so.
    exchange_id = EXCHANGE_FOR_MARKET.get(market)
    window_start, window_end = SUPPORTED_WINDOWS[exchange_id] if exchange_id else (None, None)
    exchange = bool(
        unaligned
        and exchange_id
        and len(panel_dates) > 0
        and panel_dates.min().date() >= window_start
        and panel_dates.max().date() <= window_end
    )
    prices = (
        closes.sort_index()
        if closes is not None
        else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    )
    if exchange:
        calendar = exchange_sessions(window_start, panel_dates.max().date(), exchange=exchange_id)
        sessions = pd.DatetimeIndex([row["date"] for row in calendar["sessions"]])
        provider, version, complete = (
            calendar["calendar_provider"],
            calendar["calendar_version"],
            True,
        )
        basis = "exchange_calendar"
    else:
        # Retain explicitly invalid observations as gaps, rather than jumping over them.
        sessions = pd.DatetimeIndex(prices.index).sort_values()
        provider, version, complete = None, None, False
        basis = "benchmark_observed_dates" if unaligned else "panel_dates"
    session_set = set(sessions)
    valid = prices.where(np.isfinite(prices) & (prices > 0))
    missing: list[dict[str, Any]] = []
    returns: dict[pd.Timestamp, float] = {}
    for day in test_dates:
        pos = sessions.searchsorted(day)
        previous = sessions[pos - 1] if pos > 0 else None
        previous_text = previous.strftime("%Y-%m-%d") if previous is not None else None
        value = valid.get(day, np.nan)
        prior = valid.get(previous, np.nan) if previous is not None else np.nan
        if exchange and day not in session_set and pd.notna(value):
            reason = "priced_outside_calendar"
        elif pd.isna(value):
            reason = "missing_close"
        elif previous is None or pd.isna(prior):
            reason = "missing_previous_close"
        else:
            returns[day] = float(value / prior - 1)
            continue
        missing.append(
            {"date": day.strftime("%Y-%m-%d"), "reason": reason, "previous_session": previous_text}
        )
    # A priced non-session within the covered range invalidates the comparison.
    if exchange and len(test_dates):
        for day in valid.dropna().index:
            if panel_dates.min() <= day <= panel_dates.max() and day not in session_set:
                text = day.strftime("%Y-%m-%d")
                if not any(row["date"] == text for row in missing):
                    pos = sessions.searchsorted(day)
                    previous = sessions[pos - 1] if pos else None
                    missing.append(
                        {
                            "date": text,
                            "reason": "priced_outside_calendar",
                            "previous_session": previous.strftime("%Y-%m-%d")
                            if previous is not None
                            else None,
                        }
                    )
    missing.sort(key=lambda row: row["date"])
    affected = [
        fold["fold"]
        for fold in folds
        if any(fold["test_start"] <= row["date"] <= fold["test_end"] for row in missing)
    ]
    coverage = {
        "calendar_basis": basis,
        "calendar_exchange": exchange_id if exchange else None,
        "calendar_provider": provider,
        "calendar_version": version,
        "calendar_complete": complete,
        "test_days": len(test_dates),
        "compared_days": len(returns),
        "missing": missing[:MAX_MISSING],
        "missing_omitted": max(0, len(missing) - MAX_MISSING),
        "folds_affected": affected,
    }
    return pd.Series(returns, dtype=float).reindex(test_dates), coverage
