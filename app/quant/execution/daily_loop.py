"""Opt-in scheduler that runs the paper-trading daily cycle once per calendar day.

Reuses the trigger helpers of the watchlist scheduler (``app/services/daily_run.py``)
so both loops share the same wall-clock semantics: one run at ``HH:MM`` server
local time, a catch-up run when the process starts after today's trigger, and a
loop body that never raises. Repeating a cycle on one trading date is harmless —
it re-marks the same NAV row and never applies a second rebalance.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from app.config import settings
from app.quant.execution.daily_cycle import (
    PaperCycleState,
    get_paper_cycle_state,
    run_paper_daily_cycle,
)
from app.quant.execution.ledger import QuantLedger
from app.services.daily_run import _next_run_at, _trigger_today
from app.utils.logging import get_logger

logger = get_logger(__name__)

CycleRunner = Callable[..., Awaitable[dict[str, Any]]]


async def run_scheduled_paper_cycle(
    *,
    ledger: QuantLedger,
    run_cycle: CycleRunner = run_paper_daily_cycle,
    state: PaperCycleState | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Run one cycle on the scheduler's behalf; never raises."""
    try:
        return await run_cycle(ledger=ledger, state=state, now=now)
    except Exception as exc:  # noqa: BLE001 - the scheduler must survive any run
        logger.error(f"[PaperCycle] scheduled run failed: {exc}")
        return None


def next_paper_cycle_at(now: datetime) -> datetime:
    """Next scheduled trigger; raises ``ValueError`` when the configured time is malformed."""
    return _next_run_at(now, settings.quant_paper_daily_time)


async def paper_daily_loop(
    *,
    ledger: QuantLedger,
    run_cycle: CycleRunner = run_paper_daily_cycle,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], datetime] = datetime.now,
) -> None:
    """Sleep-until-trigger loop; one paper-trading daily cycle per wake-up.

    Before the first sleep, a restart catch-up runs: if today's trigger moment
    already passed while the app was down, the cycle fires immediately (and is a
    no-op re-mark when today's trading was already applied). An invalid
    ``QUANT_PAPER_DAILY_TIME`` surfaces as ``ValueError`` on the first schedule
    computation and is pre-checked by the lifespan caller, which then abandons
    the scheduler instead.
    """
    hhmm = settings.quant_paper_daily_time
    logger.info(f"[PaperCycle] scheduler started: time={hhmm}")
    now = clock()
    if now >= _trigger_today(now, hhmm):
        logger.info("[PaperCycle] trigger already passed today; running catch-up cycle")
        await run_scheduled_paper_cycle(
            ledger=ledger, run_cycle=run_cycle, state=get_paper_cycle_state(), now=now
        )
    while True:
        now = clock()
        delay = (next_paper_cycle_at(now) - now).total_seconds()
        logger.info(f"[PaperCycle] next run in {delay / 3600:.2f}h")
        await sleep(delay)
        await run_scheduled_paper_cycle(
            ledger=ledger, run_cycle=run_cycle, state=get_paper_cycle_state(), now=clock()
        )
