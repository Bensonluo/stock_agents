"""Read-only XNYS snapshot adapter for strict directional replay."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.tools.data.exchange_sessions import SUPPORTED_WINDOWS, exchange_sessions
from app.tools.data.replay_contract import build_replay_series
from app.tools.data.yahoo_us_snapshot import fetch_nyse_snapshot

NYC = ZoneInfo("America/New_York")


def replay_window_end(now: datetime) -> date:
    """Last New York date whose session has closed at ``now``, inside the calendar's range."""
    end = min(now.astimezone(NYC).date(), SUPPORTED_WINDOWS["XNYS"][1])
    if end < SUPPORTED_WINDOWS["XNYS"][0]:
        return end
    schedule = exchange_sessions(end, end)
    if schedule["sessions"] and datetime.fromisoformat(schedule["sessions"][-1]["close_at"]) > now:
        end -= timedelta(days=1)
    return end


async def fetch_directional_history(symbol: str, *, start: str, end: str) -> dict[str, Any]:
    """Obtain closed sessions only after source use has been confirmed."""
    if not get_settings().directional_replay_source_use_confirmed:
        return {"status": "source_use_not_confirmed"}
    now = datetime.now(UTC)
    try:
        start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
        schedule = exchange_sessions(start_date, end_date)
    except (ValueError, TypeError):
        return {"status": "unavailable", "reason": "calendar_mismatch"}
    snapshot = await fetch_nyse_snapshot(symbol, start_date, end_date, schedule, requested_at=now)
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    if result.series is not None:
        return result.series
    unavailable: dict[str, Any] = {"status": "unavailable", "reason": result.rejection}
    if result.detail is not None:
        unavailable["detail"] = result.detail
    return unavailable
