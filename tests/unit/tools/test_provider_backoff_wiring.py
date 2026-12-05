"""The history chain's fetcher legs consult the provider back-off.

``fetch_historical`` makes the two legs measured in the CSI 300 load of
2026-12-05 — the yfinance attempt and the East Money A-share attempt — and in
both a fallback served the bars after the attempt had failed. These tests pin
that a leg pauses after repeated provider-level failures and that the fallback
then serves without the failed attempt, that provider health shows what
happened, and that a healthy leg, or one with one-off failures, is attempted
exactly as before. Pure offline: scripted yfinance and akshare stand-ins.
"""

from __future__ import annotations

import asyncio
import sys
import types
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest

import app.tools.data.fetcher as fetcher_mod
import app.tools.data.provider_backoff as backoff_mod
from app.config import get_settings
from app.tools.data.fetcher import fetch_historical
from app.tools.data.provider_backoff import (
    SKIPPED_DETAIL,
    ProviderBackoff,
    provider_backoff_snapshot,
    reset_provider_backoff,
)
from app.tools.data.provider_health import (
    provider_health_snapshot,
    record_provider_outcome,
    reset_provider_health,
)
from tests.unit.tools.backoff_support import Clock, Push2RateLimitError, YFRateLimitError
from tests.unit.tools.test_tencent_cn_hist_fallback import (
    _DATES,
    _em_frame,
    _RecorderAk,
    _tx_frame,
)

_LIMITED = YFRateLimitError("Too Many Requests. Rate limited. Try after a while.")
_EM_LIMITED = Push2RateLimitError("Remote end closed connection without response")
_NO_YAHOO = ValueError("no Yahoo data")  # a one-off failure for every symbol
_YAHOO_CLOSE = 1700.0  # tells a yfinance answer from an A-share frame (1620+)
_SYMBOLS = tuple(f"6000{number:02d}" for number in (0, 4, 6, 8, 9, 10, 16, 17, 18, 19, 20, 21))


def _yahoo_frame() -> pd.DataFrame:
    """Frame in the shape ``yf.Ticker(...).history`` returns."""
    frame = pd.DataFrame(
        {
            "Open": [_YAHOO_CLOSE] * 3,
            "High": [_YAHOO_CLOSE] * 3,
            "Low": [_YAHOO_CLOSE] * 3,
            "Close": [_YAHOO_CLOSE] * 3,
            "Volume": [1_000] * 3,
        }
    )
    frame.index = pd.to_datetime(list(_DATES))
    return frame


class _ScriptedYf:
    """Stands in for the yfinance module: ``Ticker(symbol).history`` follows a
    script; past the end of the script the last outcome repeats."""

    def __init__(self, *script: pd.DataFrame | Exception) -> None:
        self.calls: list[str] = []
        self._script = list(script)

    def Ticker(self, symbol: str) -> _ScriptedYf:  # noqa: N802 - yfinance API shape
        self.calls.append(symbol)
        return self

    def history(self, period: str) -> pd.DataFrame:
        outcome = self._script[min(len(self.calls), len(self._script)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _ScriptedAk(_RecorderAk):
    """The recorder with a scripted East Money answer; past the end of the
    script the last outcome repeats."""

    def __init__(self, *script: pd.DataFrame | Exception, tx_frame: pd.DataFrame) -> None:
        super().__init__(tx_frame=tx_frame)
        self._em_script = list(script)

    def stock_zh_a_hist(self, **kwargs: Any) -> pd.DataFrame:
        self.em_calls.append(kwargs)
        outcome = self._em_script[min(len(self.em_calls), len(self._em_script)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _install(monkeypatch: pytest.MonkeyPatch, yf: Any, ak: _RecorderAk) -> None:
    monkeypatch.setitem(sys.modules, "yfinance", yf)
    module = types.ModuleType("akshare")
    module.stock_zh_a_hist = ak.stock_zh_a_hist  # type: ignore[attr-defined]
    module.stock_zh_a_hist_tx = ak.stock_zh_a_hist_tx  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "akshare", module)


async def _fetch(symbol: str) -> dict[str, Any]:
    fetcher_mod._cache.clear()
    return await fetch_historical(symbol, "3y")


def _served(result: dict[str, Any]) -> bool:
    return result.get("dates") == list(_DATES)


def _health(provider: str) -> dict[str, Any]:
    return provider_health_snapshot()["providers"].get(provider, {})


@pytest.fixture(autouse=True)
def _offline_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Finnhub and Alpha Vantage stay out of the chain; every counter starts at 0."""
    settings = get_settings()
    monkeypatch.setattr(settings, "finnhub_api_key", None)
    monkeypatch.setattr(settings, "alpha_vantage_key", None)
    monkeypatch.setattr(settings, "yfinance_enabled", True)
    reset_provider_health()
    reset_provider_backoff()
    yield
    fetcher_mod._cache.clear()
    reset_provider_health()
    reset_provider_backoff()


class TestYfinanceLeg:
    @pytest.mark.asyncio
    async def test_three_rate_limit_failures_pause_the_leg_and_the_fallback_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        yf = _ScriptedYf(_LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        results = [await _fetch(symbol) for symbol in _SYMBOLS[:4]]

        assert all(_served(result) for result in results)
        assert len(yf.calls) == 3  # the fourth symbol is never attempted
        assert _health("yfinance-hist")["fail"] == 3
        row = provider_backoff_snapshot()["yfinance-hist"]
        assert row["state"] == "paused"
        assert row["skipped"] == 1

    @pytest.mark.asyncio
    async def test_the_first_wave_is_attempted_and_its_late_failures_do_not_extend_the_pause(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Calls already in flight when the leg trips all come home as
        failures; the pause they caused must not grow with them."""
        yf = _ScriptedYf(_LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        results = await asyncio.gather(*(_fetch(symbol) for symbol in _SYMBOLS))

        assert all(_served(result) for result in results)
        row = provider_backoff_snapshot()["yfinance-hist"]
        assert 3 <= len(yf.calls) == row["consecutive_failures"] <= len(_SYMBOLS)
        assert row["state"] == "paused"
        assert row["cooldown_seconds"] == 300.0
        assert row["escalations"] == 0

        assert _served(await _fetch("600028"))
        assert len(yf.calls) == row["consecutive_failures"]  # nothing further

    @pytest.mark.asyncio
    async def test_one_off_failures_never_pause_the_leg(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An odd payload names that symbol, not the provider."""
        yf = _ScriptedYf(ValueError("odd payload"))
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(yf.calls) == 5
        assert _health("yfinance-hist")["fail"] == 5
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_rate_limits_separated_by_successes_never_pause_the_leg(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        yf = _ScriptedYf(_LIMITED, _yahoo_frame(), _LIMITED, _yahoo_frame(), _LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        results = [await _fetch(symbol) for symbol in _SYMBOLS[:5]]

        assert len(yf.calls) == 5
        assert [result["close"][0] for result in results] == [
            1620.0,
            _YAHOO_CLOSE,
            1620.0,
            _YAHOO_CLOSE,
            1620.0,
        ]
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_an_empty_frame_is_an_answer_not_an_outage(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        yf = _ScriptedYf(pd.DataFrame())
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(yf.calls) == 5
        assert _health("yfinance-hist")["last_error"] == "empty frame"
        assert provider_backoff_snapshot() == {}


class TestEastMoneyLeg:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [_EM_LIMITED, ConnectionError("connection dropped")],
        ids=["akshare-limit", "builtin-connection-error"],
    )
    async def test_repeated_provider_failures_pause_the_leg_and_tencent_serves(
        self, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        ak = _RecorderAk(em_error=error, tx_frame=_tx_frame())
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        results = [await _fetch(symbol) for symbol in _SYMBOLS[:4]]

        assert all(_served(result) for result in results)
        assert len(ak.em_calls) == 3
        assert len(ak.tx_calls) == 4  # every symbol still gets its bars
        assert provider_backoff_snapshot()["akshare-cn-hist"]["skipped"] == 1

    @pytest.mark.asyncio
    async def test_a_skipped_attempt_is_still_a_failed_call_in_provider_health(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ak = _RecorderAk(em_error=_EM_LIMITED, tx_frame=_tx_frame())
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        for symbol in _SYMBOLS[:4]:
            await _fetch(symbol)

        health = _health("akshare-cn-hist")
        assert health["total_calls"] == health["fail"] == 4  # four symbols, three attempts
        assert health["last_error"] == SKIPPED_DETAIL

    @pytest.mark.asyncio
    @pytest.mark.parametrize("outcome", ["empty-frame", "odd-payload"])
    async def test_an_answer_for_one_symbol_never_pauses_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, outcome: str
    ) -> None:
        """An empty frame or an odd payload for one symbol names that symbol."""
        error = ValueError("odd payload") if outcome == "odd-payload" else None
        ak = _RecorderAk(em_frame=pd.DataFrame(), em_error=error, tx_frame=_tx_frame())
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(ak.em_calls) == 5
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_a_healthy_answer_clears_the_count(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Two drops, a good answer, then one more drop: one failure in a row,
        not three, so the leg stays open."""
        ak = _ScriptedAk(
            ConnectionError("drop"),
            ConnectionError("drop"),
            _em_frame(),
            ConnectionError("drop"),
            tx_frame=_tx_frame(),
        )
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(ak.em_calls) == 5
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_an_empty_frame_is_an_answer_that_clears_the_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """East Money answering with no bars is reachable: the run of drops
        before it does not count towards a pause."""
        ak = _ScriptedAk(
            ConnectionError("drop"),
            ConnectionError("drop"),
            pd.DataFrame(),
            ConnectionError("drop"),
            tx_frame=_tx_frame(),
        )
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(ak.em_calls) == 5  # the drop after the answer is a run of one
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_a_healthy_leg_reports_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ak = _RecorderAk(em_frame=_em_frame())
        _install(monkeypatch, _ScriptedYf(_NO_YAHOO), ak)

        for symbol in _SYMBOLS[:5]:
            await _fetch(symbol)

        assert len(ak.em_calls) == 5
        assert _health("akshare-cn-hist")["ok"] == 5
        assert provider_backoff_snapshot() == {}


class TestRecoveryAndSwitch:
    @pytest.fixture
    def registry(self, monkeypatch: pytest.MonkeyPatch) -> Clock:
        """Hands the module registry a clock the test moves (Settings knobs stay live)."""
        clock = Clock()
        monkeypatch.setattr(
            backoff_mod, "_registry", ProviderBackoff(backoff_mod._settings_config, clock)
        )
        return clock

    @pytest.mark.asyncio
    async def test_one_probe_after_the_cooldown_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        yf = _ScriptedYf(_LIMITED, _LIMITED, _LIMITED, _yahoo_frame())  # the probe is answered
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))
        for symbol in _SYMBOLS[:4]:
            await _fetch(symbol)
        assert len(yf.calls) == 3

        registry.advance(299.0)
        await _fetch(_SYMBOLS[4])
        assert len(yf.calls) == 3  # the pause still holds
        registry.advance(1.0)
        result = await _fetch(_SYMBOLS[5])

        assert result["close"] == [_YAHOO_CLOSE] * 3  # the probe is served by yfinance
        assert len(yf.calls) == 4
        # Reopened; the two skips of this load stay disclosed as a running total.
        assert provider_backoff_snapshot() == {
            "yfinance-hist": {
                "state": "closed",
                "paused_until": None,
                "cooldown_seconds": 0.0,
                "consecutive_failures": 0,
                "escalations": 0,
                "skipped": 2,
            }
        }

    @pytest.mark.asyncio
    async def test_a_probe_that_gets_an_empty_frame_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        """An empty frame is an answer: the provider is reachable again."""
        yf = _ScriptedYf(_LIMITED, _LIMITED, _LIMITED, pd.DataFrame(), _yahoo_frame())
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))
        for symbol in _SYMBOLS[:4]:
            await _fetch(symbol)
        registry.advance(300.0)

        assert _served(await _fetch(_SYMBOLS[4]))  # the probe: an empty frame
        assert provider_backoff_snapshot()["yfinance-hist"]["state"] == "closed"
        assert (await _fetch(_SYMBOLS[5]))["close"] == [_YAHOO_CLOSE] * 3  # attempted again

    @pytest.mark.asyncio
    async def test_a_failed_probe_doubles_the_pause(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        yf = _ScriptedYf(_LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))
        for symbol in _SYMBOLS[:4]:
            await _fetch(symbol)

        registry.advance(300.0)
        await _fetch(_SYMBOLS[4])
        row = provider_backoff_snapshot()["yfinance-hist"]
        assert len(yf.calls) == 4  # the probe
        assert row["cooldown_seconds"] == 600.0
        assert row["escalations"] == 1

        registry.advance(599.0)
        await _fetch(_SYMBOLS[5])
        assert len(yf.calls) == 4

    @pytest.mark.asyncio
    async def test_the_switch_off_keeps_every_attempt_and_reports_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "provider_backoff_enabled", False)
        yf = _ScriptedYf(_LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        for symbol in _SYMBOLS[:5]:
            assert _served(await _fetch(symbol))

        assert len(yf.calls) == 5
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_the_yfinance_toggle_still_skips_the_leg_and_records_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "yfinance_enabled", False)
        yf = _ScriptedYf(AssertionError("the leg must stay skipped"))
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        for symbol in _SYMBOLS[:3]:
            assert _served(await _fetch(symbol))

        assert yf.calls == []
        assert "yfinance-hist" not in provider_health_snapshot()["providers"]
        assert provider_backoff_snapshot() == {}


class TestTransitionLog:
    @pytest.fixture
    def lines(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        collected: list[str] = []
        monkeypatch.setattr(backoff_mod.logger, "warning", collected.append)
        monkeypatch.setattr(backoff_mod.logger, "info", collected.append)
        return collected

    @pytest.mark.asyncio
    async def test_a_whole_load_logs_one_pause(
        self, monkeypatch: pytest.MonkeyPatch, lines: list[str]
    ) -> None:
        yf = _ScriptedYf(_LIMITED)
        _install(monkeypatch, yf, _RecorderAk(em_frame=_em_frame()))

        for symbol in _SYMBOLS:
            await _fetch(symbol)

        assert len(lines) == 1
        assert "yfinance-hist" in lines[0]
        assert "paused" in lines[0]


def test_the_back_off_never_writes_provider_health() -> None:
    """A pause is not a call: recording a skipped attempt is the fetcher's job."""
    record_provider_outcome("akshare-cn-hist", "fail", "connection dropped")
    for _ in range(3):
        backoff_mod.note_provider_failure("akshare-cn-hist", ConnectionError("drop"))

    assert _health("akshare-cn-hist")["total_calls"] == 1
    assert provider_backoff_snapshot()["akshare-cn-hist"]["state"] == "paused"
