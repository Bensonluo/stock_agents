"""Opt-in scheduler that runs the paper-trading daily cycle once per calendar day.

Reuses the trigger helpers of the watchlist scheduler (``app/services/daily_run.py``)
so both loops share the same wall-clock semantics: one run at ``HH:MM`` server
local time, a catch-up run when the process starts after today's trigger, and a
loop body that never raises. Repeating a cycle on one trading date is harmless —
it re-marks the same NAV row and never applies a second rebalance.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from app.config import settings
from app.quant.execution.cycle_store import TRIGGER_SOURCE_SCHEDULED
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
        return await run_cycle(
            ledger=ledger,
            state=state,
            now=now,
            trigger_source=TRIGGER_SOURCE_SCHEDULED,
        )
    except Exception as exc:  # noqa: BLE001 - the scheduler must survive any run
        logger.error(f"[PaperCycle] scheduled run failed: {exc}")
        return None


def next_paper_cycle_at(now: datetime) -> datetime:
    """Next scheduled trigger; raises ``ValueError`` when the configured time is malformed."""
    return _next_run_at(now, settings.quant_paper_daily_time)


def _already_ran_after_trigger(ledger: QuantLedger, trigger_today: datetime) -> bool:
    """True when the persistent audit store already has a full-fleet cycle for today's trigger."""
    if not hasattr(ledger, "has_cycle_run_since"):
        return False
    return bool(ledger.has_cycle_run_since(trigger_today.isoformat(), full_fleet_only=True))


async def _sleep_or_stop(
    sleep: Callable[[float], Awaitable[None]],
    delay: float,
    stop_event: asyncio.Event | None,
) -> bool:
    """Wait ``delay`` seconds or until ``stop_event`` fires; return True when stopped."""
    if stop_event is None:
        await sleep(delay)
        return False
    if stop_event.is_set():
        return True

    sleep_task = asyncio.create_task(sleep(delay))
    stop_task = asyncio.create_task(stop_event.wait())
    try:
        done, pending = await asyncio.wait(
            {sleep_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        for task in pending:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if stop_task in done and stop_event.is_set():
            return True
        # Propagate any cancellation or error from the injected sleep callable.
        await sleep_task
        return stop_event.is_set()
    finally:
        for task in (sleep_task, stop_task):
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task


async def paper_daily_loop(
    *,
    ledger: QuantLedger,
    run_cycle: CycleRunner = run_paper_daily_cycle,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], datetime] = datetime.now,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Sleep-until-trigger loop; one paper-trading daily cycle per wake-up.

    Before the first sleep, a restart catch-up runs when today's trigger moment
    already passed while the app was down — unless the persistent cycle store
    already recorded a completed full-fleet cycle at or after today's trigger.

    When ``stop_event`` is set, an idle sleep exits immediately; an in-flight
    cycle finishes cleanly before the loop exits.
    """
    hhmm = settings.quant_paper_daily_time
    logger.info(f"[PaperCycle] scheduler started: time={hhmm}")
    if stop_event is not None and stop_event.is_set():
        logger.info("[PaperCycle] scheduler stopped before first cycle")
        return

    now = clock()
    trigger_today = _trigger_today(now, hhmm)
    if now >= trigger_today:
        if _already_ran_after_trigger(ledger, trigger_today):
            logger.info(
                f"[PaperCycle] full-fleet cycle already persisted after "
                f"{trigger_today.isoformat()}; skipping restart catch-up"
            )
        else:
            logger.info("[PaperCycle] trigger already passed today; running catch-up cycle")
            await run_scheduled_paper_cycle(
                ledger=ledger, run_cycle=run_cycle, state=get_paper_cycle_state(), now=now
            )

    while stop_event is None or not stop_event.is_set():
        now = clock()
        delay = (next_paper_cycle_at(now) - now).total_seconds()
        logger.info(f"[PaperCycle] next run in {delay / 3600:.2f}h")
        if await _sleep_or_stop(sleep, delay, stop_event):
            break
        await run_scheduled_paper_cycle(
            ledger=ledger, run_cycle=run_cycle, state=get_paper_cycle_state(), now=clock()
        )
    logger.info("[PaperCycle] scheduler stopped cleanly")
