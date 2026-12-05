"""Stand-ins and helpers shared by the provider back-off tests.

The back-off classifies an exception by the class names in its MRO and never
imports yfinance or akshare, so the tests only need classes that carry the
same names in the same shape. The helpers build a machine on a clock the test
moves.
"""

from __future__ import annotations

from typing import Any

import pytest
import requests

import app.tools.data.provider_backoff as backoff_mod
from app.tools.data.provider_backoff import PROVIDER_FAILURE, BackoffConfig, ProviderBackoff


class RateLimitError(Exception):
    """Carries the name akshare exports as ``ak.RateLimitError``."""


class YFRateLimitError(Exception):
    """Carries the name yfinance raises on HTTP 429."""


class Push2RateLimitError(RateLimitError, requests.exceptions.ConnectionError):
    """akshare's East Money limit: both a RateLimitError and a ConnectionError."""


class Clock:
    """Monotonic clock the test moves by hand."""

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# What a snapshot row of a leg carries.
ROW_KEYS = {
    "state",
    "paused_until",
    "cooldown_seconds",
    "consecutive_failures",
    "escalations",
    "skipped",
}
CLOSED_ROW = {
    "state": "closed",
    "paused_until": None,
    "cooldown_seconds": 0.0,
    "consecutive_failures": 0,
    "escalations": 0,
    "skipped": 0,
}


def make_machine(clock: Clock, **overrides: Any) -> ProviderBackoff:
    config = BackoffConfig(**overrides)
    return ProviderBackoff(lambda: config, clock)


def fail_times(machine: ProviderBackoff, provider: str, times: int) -> None:
    for _ in range(times):
        machine.note_result(provider, PROVIDER_FAILURE)


def paused_machine(clock: Clock, cooldown: float = 300.0, **overrides: Any) -> ProviderBackoff:
    """A machine whose leg ``p`` has just been paused for ``cooldown`` seconds."""
    machine = make_machine(clock, **overrides)
    fail_times(machine, "p", 3)
    assert machine.snapshot()["p"]["cooldown_seconds"] == cooldown
    return machine


def use_clock(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    """Hands the module registry a clock the test moves (Settings knobs stay live)."""
    monkeypatch.setattr(
        backoff_mod, "_registry", ProviderBackoff(backoff_mod._settings_config, clock)
    )
