"""Bounded NYSE session schedules for time-aware research replay.

This module does not load prices or attest to their adjustment basis. A
complete exchange schedule alone is not a complete tradable price history.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

# An explicit product-support window, not a claim that the library guarantees
# calendar accuracy. Extend only after validating official exchange schedules.
NYSE_SUPPORTED_START = date(2020, 1, 1)
NYSE_SUPPORTED_END = date(2026, 12, 31)
_NYSE_ZONE = ZoneInfo("America/New_York")


def nyse_sessions(start: date, end: date, *, exchange: str = "XNYS") -> dict:
    """Return UTC closes in the validated NYSE product window, or raise.

    The schedule covers calendar days inclusive, including dates with no
    sessions. It carries no price, adjustment, or tradability assertion.
    """
    if exchange != "XNYS":
        raise ValueError("Only XNYS is supported by this calendar adapter")
    if type(start) is not date or type(end) is not date:
        raise ValueError("start and end must be calendar dates")
    if start > end:
        raise ValueError("start must be on or before end")
    if start < NYSE_SUPPORTED_START or end > NYSE_SUPPORTED_END:
        raise ValueError(
            f"XNYS supported range is {NYSE_SUPPORTED_START} through {NYSE_SUPPORTED_END}"
        )

    # Construct the full supported window to distinguish a valid all-holiday
    # request from a calendar-library error for an empty requested window.
    calendar = xcals.get_calendar(
        "XNYS", start=NYSE_SUPPORTED_START.isoformat(), end=NYSE_SUPPORTED_END.isoformat()
    )
    selected = calendar.schedule.loc[start.isoformat():end.isoformat()]
    return {
        "exchange": "XNYS",
        "timezone": "America/New_York",
        "calendar_provider": "exchange_calendars",
        "calendar_version": xcals.__version__,
        "calendar_start_at": datetime.combine(start, time.min, _NYSE_ZONE).astimezone(UTC).isoformat(),
        "calendar_end_date": end.isoformat(),
        "calendar_complete": True,
        "sessions": [
            {
                "date": day.date().isoformat(),
                "close_at": close.to_pydatetime().astimezone(UTC).isoformat(),
            }
            for day, close in selected["close"].items()
        ],
    }
