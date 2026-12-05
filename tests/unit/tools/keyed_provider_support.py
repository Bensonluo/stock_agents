"""Stand-ins and helpers for the keyed providers' back-off tests.

Alpha Vantage and Finnhub are reached through one choke point each, and the
paths that lead there ask the provider back-off before they come to it. The
tests script ``requests.get`` (the ``keyed_providers`` fixture closes the
network): nothing reaches a provider, and the keys are stand-ins.
"""

from __future__ import annotations

import sys
import types
from datetime import datetime, timedelta
from typing import Any

import pytest
import requests

import app.tools.data.fetcher as fetcher
from app.config import get_settings
from app.tools.data.provider_backoff import (
    PROVIDER_FAILURE,
    note_provider_result,
    provider_backoff_snapshot,
)
from app.tools.data.provider_health import provider_health_snapshot
from tests.unit.tools.backoff_support import Clock, use_clock

# Stand-in keys; nothing here reaches a network.
AV_KEY = "dummy-key-0123456789abcdef"
FINNHUB_KEY = "dummy-finnhub-7f3a9c2e1b8"

# Leg names as the ``backoff`` block of the monitoring API serves them.
AV_LEG = "alphavantage"
FINNHUB_LEG = "finnhub"

# ── Alpha Vantage ────────────────────────────────────────────────

AV_PARAMS = {"function": "TIME_SERIES_DAILY", "symbol": "AAPL", "outputsize": "compact"}
# A spent daily quota, a call-frequency limit, a rejected request.
QUOTA = {"Information": "Our standard API rate limit is 25 requests/day."}
RATE_LIMIT = {"Note": "Our standard API call frequency is 5 calls per minute."}
BAD_REQUEST = {"Error Message": "Invalid API call. Please retry or visit the documentation."}
QUOTE = {
    "Global Quote": {
        "01. symbol": "AAPL",
        "05. price": "227.50",
        "06. volume": "10",
        "07. latest trading day": "2026-12-04",
        "08. previous close": "225.00",
    }
}
_BAR = {"1. open": "1", "2. high": "2", "3. low": "0.5", "4. close": "1.5", "5. volume": "10"}
SERIES = {"Time Series (Daily)": {"2026-12-04": _BAR}}

# ── Finnhub ──────────────────────────────────────────────────────

NEWS = [{"headline": "Quarterly results"}]
RECOMMENDATIONS = [{"period": "2026-11-01", "strongBuy": 3, "buy": 5, "hold": 4, "sell": 1}]
CANDLE = {
    "s": "ok",
    "t": [1_794_000_000, 1_794_086_400],
    "c": [1.5, 1.6],
    "o": [],
    "h": [],
    "l": [],
    "v": [],
}
# What a snapshot asks Finnhub for, one answer per request. A price no other
# provider of the chain stands in for, so a test can tell who served.


class Response:
    """What ``requests.get`` returns: a status and a JSON body."""

    def __init__(self, status_code: int = 200, payload: Any = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self) -> Any:
        return self._payload


SNAPSHOT_ANSWERS = {
    "/quote": Response(200, {"c": 234.5, "pc": 230.0}),
    "/stock/profile2": Response(200, {"name": "Apple"}),
    "/stock/metric": Response(200, {"metric": {"beta": 1.2}}),
    "/company-news": Response(200, NEWS),
}


class Http:
    """Stands in for ``requests.get``.

    ``base`` is answered from a script (the last answer repeats), or by the
    request's path after ``base`` with ``by_path``; any other URL is refused
    at once, so the later legs of a chain die without a network.
    """

    def __init__(
        self, base: str, *answers: Response | Exception, by_path: dict[str, Response] | None = None
    ) -> None:
        self.base = base
        self.answers = list(answers)
        self.by_path = by_path
        self.calls = 0

    def __call__(self, url: str, **kwargs: Any) -> Response:
        url = str(url)
        if not url.startswith(self.base):
            raise requests.RequestException("blocked")
        self.calls += 1
        if self.by_path is not None:
            return self.by_path[url[len(self.base) :]]
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def recent_series(days: int = 40) -> dict[str, Any]:
    """An Alpha Vantage daily series with a bar for each of the last ``days``
    days, so it covers a month whenever the test runs."""
    today = datetime.now()
    dates = [(today - timedelta(days=ago)).strftime("%Y-%m-%d") for ago in range(days, -1, -1)]
    return {"Time Series (Daily)": dict.fromkeys(dates, _BAR)}


def row(leg: str) -> dict[str, Any]:
    """The back-off's snapshot row of ``leg``."""
    return provider_backoff_snapshot()[leg]


def health() -> dict[str, dict[str, Any]]:
    """The provider-health counters by provider name."""
    return provider_health_snapshot()["providers"]


def pause(leg: str) -> None:
    """Hold ``leg``: three provider failures in a row."""
    for _ in range(3):
        note_provider_result(leg, PROVIDER_FAILURE)
    assert row(leg)["state"] == "paused"


def pause_is_over(monkeypatch: pytest.MonkeyPatch, leg: str) -> None:
    """A held leg whose pause has just ended, on a clock the test moves.

    The module registry is replaced for the test, so the pause ends when the
    test says so and stays ended until it moves the clock again.
    """
    clock = Clock()
    use_clock(monkeypatch, clock)
    pause(leg)
    clock.advance(300.0)


def ask_alphavantage(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any] | None:
    """One Alpha Vantage request, with the fetcher's own minute cooldown lifted."""
    monkeypatch.setattr(fetcher, "_AV_COOLDOWN_UNTIL", 0.0)
    return fetcher._alphavantage_get(AV_PARAMS)


async def must_not_run(*args: Any, **kwargs: Any) -> None:
    pytest.fail("a leg the back-off holds must not be reached")


async def no_price(symbol: str, *args: Any) -> None:
    return None


async def priced(symbol: str) -> dict[str, Any]:
    return {"market_data": {"symbol": symbol, "current_price": 123.0}}


async def sina_history(symbol: str, period: str = "1mo") -> dict[str, Any]:
    return {"dates": ["2026-10-22", "2026-10-23"], "close": [10.0, 11.0]}


def record_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The seconds the snapshot chain sleeps between providers, recorded instead of waited."""
    sleeps: list[float] = []

    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(fetcher.asyncio, "sleep", _sleep)
    return sleeps


def us_history_chain(
    monkeypatch: pytest.MonkeyPatch, *, finnhub_keyed: bool = False, sina_serves: bool = True
) -> None:
    """The US history chain down to Alpha Vantage, without a network.

    yfinance is switched off and Sina answers as told, so a name reaches
    Alpha Vantage in one step (Finnhub first when it is keyed).
    """
    settings = get_settings()
    monkeypatch.setattr(settings, "yfinance_enabled", False)
    monkeypatch.setattr(settings, "finnhub_enabled", finnhub_keyed)
    monkeypatch.setattr(settings, "finnhub_api_key", FINNHUB_KEY if finnhub_keyed else None)
    monkeypatch.setitem(sys.modules, "akshare", types.ModuleType("akshare"))
    monkeypatch.setattr(fetcher, "_sina_us_hist", sina_history if sina_serves else no_price)


def snapshot_chain(monkeypatch: pytest.MonkeyPatch, **stand_ins: Any) -> list[float]:
    """The snapshot chain with stand-ins for its providers, named by provider.

    yfinance is a miss and akshare serves a price, so a name every other
    provider misses still ends in one. ``alphavantage`` and ``finnhub`` take
    the stand-in for those two (a miss unless given; ``None`` keeps the real
    leg, for a test that scripts its answers).
    """
    monkeypatch.setattr(fetcher, "_yfinance_fetch", no_price)
    monkeypatch.setattr(fetcher, "_akshare_fetch", priced)
    for name, attribute in (("alphavantage", "_alphavantage_fetch"), ("finnhub", "_finnhub_fetch")):
        stand_in = stand_ins.get(name, no_price)
        if stand_in is not None:
            monkeypatch.setattr(fetcher, attribute, stand_in)
    return record_sleeps(monkeypatch)


def network_closed(url: str, **kwargs: Any) -> None:
    """``requests.get`` while no test scripted answers: a request fails the test."""
    pytest.fail(f"network closed in this test: {url.split('?')[0]}")
