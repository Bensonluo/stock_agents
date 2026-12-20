"""Bounded exchange session schedules for time-aware research replay and paper runs.

This module does not load prices or attest to their adjustment basis. A
complete exchange schedule alone is not a complete tradable price history.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

# XNYS: the 2027 holiday dates and early close were checked against the NYSE
# calendar (https://www.nyse.com/trade/hours-calendars). Unscheduled market
# closures can still occur and require a calendar update before they are used
# for replay.
# XSHG: the library records the published Shanghai exchange holidays through
# 2026-12-31 and refuses a later end date; its closures for the 2024 to 2026
# spring festivals and national holidays are held in the tests. 2027 and later
# stay unavailable until a library release carries the published dates.
SUPPORTED_WINDOWS = {
    "XNYS": (date(2020, 1, 1), date(2027, 12, 31)),
    "XSHG": (date(2000, 1, 1), date(2026, 12, 31)),
}
_ZONES = {
    "XNYS": ZoneInfo("America/New_York"),
    "XSHG": ZoneInfo("Asia/Shanghai"),
}
EXCHANGE_FOR_MARKET = {"us": "XNYS", "cn": "XSHG"}


def exchange_sessions(start: date, end: date, *, exchange: str = "XNYS") -> dict:
    """Return UTC closes in the exchange's validated window, or raise.

    The schedule covers calendar days inclusive, including dates with no
    sessions. It carries no price, adjustment, or tradability assertion. An
    exchange or a date this adapter does not serve is refused, never guessed.
    """
    if exchange not in SUPPORTED_WINDOWS:
        raise ValueError(f"{exchange} is not supported by this calendar adapter")
    if type(start) is not date or type(end) is not date:
        raise ValueError("start and end must be calendar dates")
    if start > end:
        raise ValueError("start must be on or before end")
    window_start, window_end = SUPPORTED_WINDOWS[exchange]
    if start < window_start or end > window_end:
        raise ValueError(f"{exchange} supported range is {window_start} through {window_end}")

    # Construct the full supported window to distinguish a valid all-holiday
    # request from a calendar-library error for an empty requested window.
    calendar = xcals.get_calendar(
        exchange, start=window_start.isoformat(), end=window_end.isoformat()
    )
    selected = calendar.schedule.loc[start.isoformat():end.isoformat()]
    zone = _ZONES[exchange]
    return {
        "exchange": exchange,
        "timezone": zone.key,
        "calendar_provider": "exchange_calendars",
        "calendar_version": xcals.__version__,
        "calendar_start_at": datetime.combine(start, time.min, zone).astimezone(UTC).isoformat(),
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
