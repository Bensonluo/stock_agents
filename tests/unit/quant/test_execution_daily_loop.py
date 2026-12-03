"""Tests for the opt-in scheduler that runs the paper-trading daily cycle."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime

import pytest

from app.config import settings
from app.quant.execution import daily_loop
from app.quant.execution.daily_cycle import PaperCycleState
from app.quant.execution.daily_loop import (
    next_paper_cycle_at,
    paper_daily_loop,
    run_scheduled_paper_cycle,
)

MORNING = datetime(2026, 12, 3, 8, 0, 0)
EVENING = datetime(2026, 12, 3, 17, 0, 0)


class _RecordingSleep:
    """``asyncio.sleep`` stand-in: records each requested delay, then cancels the loop."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)
        raise asyncio.CancelledError


async def _drive(coro) -> None:
    """Run a scheduler coroutine until it finishes or stalls for three seconds."""
    task = asyncio.create_task(coro)
    done, _pending = await asyncio.wait({task}, timeout=3.0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert task in done, "scheduler never reached its first sleep"


def _recording_cycle(calls: list[dict]):
    async def _cycle(**kwargs):
        calls.append(kwargs)
        return {"summary": {"total": 0}}

    return _cycle


@pytest.mark.asyncio
async def test_loop_catches_up_when_trigger_already_passed(monkeypatch) -> None:
    """Restart after today's trigger: run immediately, then sleep until tomorrow."""
    monkeypatch.setattr(settings, "quant_paper_daily_time", "16:00")
    calls: list[dict] = []
    sleep = _RecordingSleep()

    await _drive(
        paper_daily_loop(
            ledger="ledger",
            run_cycle=_recording_cycle(calls),
            sleep=sleep,
            clock=lambda: EVENING,
        )
    )

    assert len(calls) == 1, "catch-up should fire exactly once, scheduler sleeps after"
    assert calls[0]["ledger"] == "ledger"
    assert calls[0]["now"] == EVENING
    assert sleep.delays == [23 * 3600]


@pytest.mark.asyncio
async def test_loop_waits_until_todays_trigger(monkeypatch) -> None:
    """Restart before today's trigger: no immediate run, wait for the schedule."""
    monkeypatch.setattr(settings, "quant_paper_daily_time", "16:00")
    calls: list[dict] = []
    sleep = _RecordingSleep()

    await _drive(
        paper_daily_loop(
            ledger="ledger",
            run_cycle=_recording_cycle(calls),
            sleep=sleep,
            clock=lambda: MORNING,
        )
    )

    assert calls == []
    assert sleep.delays == [8 * 3600]


@pytest.mark.asyncio
async def test_scheduled_run_never_raises_and_keeps_state() -> None:
    state = PaperCycleState()
    ledger = object()

    async def _overlapping(**kwargs):
        raise RuntimeError("A paper daily cycle is already running")

    async def _broken(**kwargs):
        raise ValueError("boom")

    assert (
        await run_scheduled_paper_cycle(ledger=ledger, run_cycle=_overlapping, state=state) is None
    )
    assert await run_scheduled_paper_cycle(ledger=ledger, run_cycle=_broken, state=state) is None

    calls: list[dict] = []
    result = await run_scheduled_paper_cycle(
        ledger=ledger, run_cycle=_recording_cycle(calls), state=state, now=MORNING
    )

    assert result == {"summary": {"total": 0}}
    # The scheduler forwards its ledger, shared state, and wake-up time untouched.
    assert calls[0] == {"ledger": ledger, "state": state, "now": MORNING}


def test_next_run_at_validates_the_configured_time(monkeypatch) -> None:
    monkeypatch.setattr(settings, "quant_paper_daily_time", "16:00")
    assert next_paper_cycle_at(MORNING) == datetime(2026, 12, 3, 16, 0)

    monkeypatch.setattr(settings, "quant_paper_daily_time", "25:99")
    with pytest.raises(ValueError):
        next_paper_cycle_at(MORNING)


# --- lifespan wiring ----------------------------------------------------------


def _patched_loop_factory(monkeypatch, trace: list[str]):
    async def fake_loop(*, ledger) -> None:
        trace.append("started")
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(3600)
        trace.append("cancelled")

    monkeypatch.setattr(daily_loop, "paper_daily_loop", fake_loop)
    return fake_loop


@pytest.mark.filterwarnings("error::pydantic.PydanticDeprecatedSince20")
def test_lifespan_default_off_starts_no_paper_cycle_loop(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(settings, "quant_paper_daily_enabled", False)
    trace: list[str] = []
    _patched_loop_factory(monkeypatch, trace)

    with TestClient(app):
        assert trace == []


@pytest.mark.filterwarnings("error::pydantic.PydanticDeprecatedSince20")
def test_lifespan_enabled_starts_and_cancels_paper_cycle_loop(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.api.routes import quant as quant_routes
    from app.main import app

    ledgers: list[object] = []
    stub_ledger = object()
    monkeypatch.setattr(
        quant_routes, "get_quant_ledger", lambda: ledgers.append(stub_ledger) or stub_ledger
    )
    monkeypatch.setattr(settings, "quant_paper_daily_enabled", True)
    monkeypatch.setattr(settings, "quant_paper_daily_time", "16:00")
    trace: list[str] = []
    _patched_loop_factory(monkeypatch, trace)

    with TestClient(app):
        assert trace == ["started"]

    assert trace == ["started", "cancelled"]
    # The scheduler shares the API's ledger instead of opening a second database file.
    assert ledgers == [stub_ledger]


@pytest.mark.filterwarnings("error::pydantic.PydanticDeprecatedSince20")
def test_lifespan_invalid_time_disables_paper_cycle_loop(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(settings, "quant_paper_daily_enabled", True)
    monkeypatch.setattr(settings, "quant_paper_daily_time", "25:99")
    trace: list[str] = []
    _patched_loop_factory(monkeypatch, trace)

    with TestClient(app):
        assert trace == []
