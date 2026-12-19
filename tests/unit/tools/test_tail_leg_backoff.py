"""The tail legs of the history chain consult the provider back-off.

``fetch_historical`` ends in legs that no keyed choke point guards: Sina's US
daily, Tencent's and East Money's HK klines, the akshare HK wrapper, the
Tencent A-share fallback, Yahoo's chart API and Stooq's CSV. A load of many
symbols paid a failed attempt of each for every symbol, after the legs ahead
of them had already been paused. These tests pin that a tail leg pauses after
repeated provider-level failures, that a skipped attempt records nothing in
provider health, that the chain behind it still serves, and that the Sina
benchmark caller is held by the same leg. Pure offline: scripted stand-ins.
"""

from __future__ import annotations

import ast
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

import app.tools.data.fetcher as fetcher_mod
import app.tools.data.fetcher_benchmarks as bench_mod
import app.tools.data.fetcher_hk as fetcher_hk_mod
import app.tools.data.fetcher_us as fetcher_us_mod
import app.tools.data.provider_backoff as backoff_mod
from app.config import get_settings
from app.tools.data.fetcher import fetch_historical
from app.tools.data.fetcher_benchmarks import SECTOR_BENCHMARK_ETFS, fetch_benchmark_history
from app.tools.data.fetcher_common import _convert_to_yahoo_symbol
from app.tools.data.provider_backoff import (
    PROVIDER_FAILURE,
    ProviderBackoff,
    provider_backoff_snapshot,
    reset_provider_backoff,
)
from app.tools.data.provider_health import (
    provider_health_snapshot,
    reset_provider_health,
)
from tests.unit.tools.backoff_support import Clock
from tests.unit.tools.test_tencent_cn_hist_fallback import _RecorderAk, _tx_frame

_DROPPED = ConnectionError("connection reset by peer")
_ODD = ValueError("odd payload")  # a one-off failure: it names the symbol, not the provider
_US_SYMBOLS = ("AAPL", "MSFT", "NVDA", "TSLA", "AMZN")
_HK_SYMBOLS = ("00700", "0700", "00700.HK", "00800")
_STOOQ_TEXT = "Date,Open,High,Low,Close,Volume\n2026-01-05,1,1,1,1,10\n2026-01-06,1,1,1,2,10\n"

# The legs ``fetch_historical`` ends in, and the leg its Sina benchmark caller shares.
TAIL_LEGS = frozenset(
    {
        "sina-us-hist",
        "tencent-hk-hist",
        "eastmoney-hk-hist",
        "akshare-hk-hist",
        "tencent-cn-hist",
        "yahoo-api-hist",
        "stooq-hist",
    }
)


class _Status:
    status_code = 429


class _Response:
    def __init__(self, payload: dict[str, Any] | None = None, text: str = _STOOQ_TEXT) -> None:
        self._payload = payload
        self.text = text

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload or {}


def _yahoo_get(url: str, **_kwargs: Any) -> _Response:
    if "query1.finance.yahoo.com" in url:
        return _Response({"chart": {"result": []}})  # an answer without the symbol
    return _Response()  # Stooq's CSV


def _raising_get(error: Exception):
    def _get(url: str, **_kwargs: Any) -> _Response:
        raise error

    return _get


def _sina_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-01-05", "2026-01-06"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 11.0],
            "volume": [100, 100],
        }
    )


class _Counter:
    """A stand-in that counts its calls and answers as scripted; past the end
    of the script the last outcome repeats."""

    def __init__(self, *script: Any) -> None:
        self.calls = 0
        self._script = list(script)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        outcome = self._script[min(self.calls, len(self._script)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _AsyncScript(_Counter):
    """The counter's answer wrapped in a coroutine, for a stand-in the chain awaits."""

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        async def _go() -> Any:
            return super(_AsyncScript, self).__call__(*args, **kwargs)

        return _go()


def _state(leg: str) -> str:
    """A leg's state; a closed leg with nothing skipped is not reported."""
    return provider_backoff_snapshot().get(leg, {}).get("state", "closed")


def _install(monkeypatch: pytest.MonkeyPatch, ak: Any, get: Any = _yahoo_get) -> None:
    """yfinance off and no keyed provider: the chain starts at its akshare block."""
    settings = get_settings()
    monkeypatch.setattr(settings, "yfinance_enabled", False)
    monkeypatch.setattr(settings, "finnhub_api_key", None)
    monkeypatch.setattr(settings, "finnhub_enabled", False)
    monkeypatch.setattr(settings, "alpha_vantage_key", None)
    _install_akshare(monkeypatch, ak)
    monkeypatch.setattr(fetcher_mod.requests, "get", get)


def _install_akshare(monkeypatch: pytest.MonkeyPatch, ak: Any) -> None:
    module = types.ModuleType("akshare")
    module.stock_zh_a_hist = ak.stock_zh_a_hist  # type: ignore[attr-defined]
    module.stock_zh_a_hist_tx = ak.stock_zh_a_hist_tx  # type: ignore[attr-defined]
    module.stock_hk_hist = getattr(ak, "stock_hk_hist", _Counter(_ODD))  # type: ignore[attr-defined]
    module.stock_us_daily = lambda **kwargs: None  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "akshare", module)


async def _fetch(symbol: str) -> dict[str, Any]:
    fetcher_mod._cache.clear()
    return await fetch_historical(symbol, "3y")


def _health(provider: str) -> dict[str, Any]:
    return provider_health_snapshot()["providers"].get(provider, {})


@pytest.fixture(autouse=True)
def _offline_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every leg starts closed and every counter at 0; no tail leg reaches a network."""
    reset_provider_health()
    reset_provider_backoff()
    monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", _Counter(_DROPPED))
    monkeypatch.setattr(fetcher_mod, "_tencent_hk_fetch", _Counter(_DROPPED))
    monkeypatch.setattr(fetcher_mod, "_eastmoney_hk_klines", _Counter(_DROPPED))
    # The snapshot provider calls it from its own module, not through the facade.
    monkeypatch.setattr(fetcher_hk_mod, "_eastmoney_hk_klines", _Counter(_DROPPED))
    yield
    fetcher_mod._cache.clear()
    reset_provider_health()
    reset_provider_backoff()


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Hands the module registry a clock the test moves (Settings knobs stay live)."""
    clock = Clock()
    monkeypatch.setattr(
        backoff_mod, "_registry", ProviderBackoff(backoff_mod._settings_config, clock)
    )
    return clock


class TestUsTailLegs:
    @pytest.mark.asyncio
    async def test_dropped_connections_pause_a_leg_and_the_chain_still_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sina = _Counter(_DROPPED)
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", sina)
        _install(monkeypatch, _RecorderAk())

        results = [await _fetch(symbol) for symbol in _US_SYMBOLS]

        assert [result["close"] for result in results] == [[1.0, 2.0]] * 5  # Stooq's bars
        assert sina.calls == 3
        row = provider_backoff_snapshot()["sina-us-hist"]
        assert (row["state"], row["skipped"]) == ("paused", 2)
        # The three attempts are on record; the two the pause kept from being made are not.
        assert _health("sina-us-hist")["fail"] == 3

    @pytest.mark.asyncio
    async def test_a_rate_limited_chart_api_pauses_and_stooq_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        limited = requests.exceptions.HTTPError("429 Too Many Requests")
        limited.response = _Status()  # type: ignore[attr-defined]
        yahoo = _Counter(limited)
        _install(monkeypatch, _RecorderAk(), get=_split_get(yahoo))

        results = [await _fetch(symbol) for symbol in _US_SYMBOLS]

        assert all(result.get("close") == [1.0, 2.0] for result in results)
        assert yahoo.calls == 3
        assert provider_backoff_snapshot()["yahoo-api-hist"]["state"] == "paused"
        assert _health("yahoo-api-hist")["fail"] == 3

    @pytest.mark.asyncio
    async def test_the_last_leg_pauses_too_and_the_load_fails_fast(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get = _Counter(_DROPPED)
        _install(monkeypatch, _RecorderAk(), get=get)

        results = [await _fetch(symbol) for symbol in _US_SYMBOLS]

        assert all("error" in result for result in results)
        assert provider_backoff_snapshot()["stooq-hist"]["state"] == "paused"
        # Three symbols x (Sina is a stand-in of its own, Yahoo, Stooq); then nothing asked.
        # Three symbols x (Yahoo, Stooq); Sina is a stand-in of its own. Then nothing asked.
        assert get.calls == 6

    @pytest.mark.asyncio
    async def test_one_off_failures_never_pause_a_tail_leg(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sina = _Counter(_ODD)
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", sina)
        _install(monkeypatch, _RecorderAk())

        for symbol in _US_SYMBOLS:
            assert (await _fetch(symbol)).get("close") == [1.0, 2.0]

        assert sina.calls == 5
        assert _health("sina-us-hist")["fail"] == 5
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_one_probe_after_the_cooldown_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        sina = _Counter(_DROPPED, _DROPPED, _DROPPED, _sina_frame())  # the probe is answered
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", sina)
        _install(monkeypatch, _RecorderAk())
        for symbol in _US_SYMBOLS[:4]:
            await _fetch(symbol)
        assert sina.calls == 3

        registry.advance(299.0)
        assert (await _fetch(_US_SYMBOLS[4])).get("close") == [1.0, 2.0]  # the pause still holds
        assert sina.calls == 3
        registry.advance(1.0)
        assert (await _fetch("GOOG"))["close"] == [10.0, 11.0]  # the probe is served by Sina

        assert sina.calls == 4
        assert provider_backoff_snapshot()["sina-us-hist"]["state"] == "closed"

    @pytest.mark.asyncio
    async def test_an_empty_sina_frame_is_an_answer_that_never_pauses(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empty = _Counter(pd.DataFrame())
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", empty)
        _install(monkeypatch, _RecorderAk())

        for symbol in _US_SYMBOLS:
            assert (await _fetch(symbol)).get("close") == [1.0, 2.0]

        assert empty.calls == 5
        assert provider_backoff_snapshot() == {}


async def _no_sleep(_seconds: float) -> None:
    """Stands in for the pause between snapshot providers; nothing to wait for offline."""


def _split_get(yahoo: Any) -> Any:
    def _get(url: str, **kwargs: Any) -> _Response:
        return yahoo(url, **kwargs) if "yahoo" in url else _Response()

    return _get


class TestHkTailLegs:
    @pytest.mark.asyncio
    async def test_three_dropped_hk_legs_pause_and_the_chain_still_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tencent, eastmoney, akshare = _Counter(_DROPPED), _Counter(_DROPPED), _Counter(_DROPPED)
        monkeypatch.setattr(fetcher_mod, "_tencent_hk_fetch", tencent)
        monkeypatch.setattr(fetcher_mod, "_eastmoney_hk_klines", eastmoney)
        ak = _RecorderAk()
        ak.stock_hk_hist = akshare  # type: ignore[attr-defined]
        _install(monkeypatch, ak)

        results = [await _fetch(symbol) for symbol in _HK_SYMBOLS]

        assert [result.get("close") for result in results] == [[1.0, 2.0]] * 4  # Stooq
        assert (tencent.calls, eastmoney.calls, akshare.calls) == (3, 3, 3)
        assert {
            name: row["state"]
            for name, row in provider_backoff_snapshot().items()
            if name in {"tencent-hk-hist", "eastmoney-hk-hist", "akshare-hk-hist"}
        } == {
            "tencent-hk-hist": "paused",
            "eastmoney-hk-hist": "paused",
            "akshare-hk-hist": "paused",
        }


class TestTencentCnFallbackLeg:
    @pytest.mark.asyncio
    async def test_a_dropping_tencent_pauses_behind_a_dropping_east_money(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ak = _RecorderAk(em_error=_DROPPED, tx_error=_DROPPED)
        _install(monkeypatch, ak)
        symbols = ("600000", "600004", "600006", "600008")

        for symbol in symbols:
            await _fetch(symbol)  # the tail legs behind serve every symbol

        assert (len(ak.em_calls), len(ak.tx_calls)) == (3, 3)
        states = {name: row["state"] for name, row in provider_backoff_snapshot().items()}
        assert states == {"akshare-cn-hist": "paused", "tencent-cn-hist": "paused"}

    @pytest.mark.asyncio
    async def test_a_paused_tencent_leg_is_skipped_without_a_record(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """East Money serves; a Tencent leg held by the back-off is left out
        the way a switched-off provider is."""
        ak = _RecorderAk(em_frame=pd.DataFrame(), tx_error=_DROPPED)
        _install(monkeypatch, ak)

        for symbol in ("600000", "600004", "600006"):
            await _fetch(symbol)
        assert len(ak.tx_calls) == 3
        ak._tx_frame, ak._tx_error = _tx_frame(), None
        await _fetch("600008")

        assert len(ak.tx_calls) == 3  # the pause kept the fourth attempt from being made
        health = _health("tencent-cn-hist")
        assert health["fail"] == 3 and health["total_calls"] == 3


class TestTheSinaBenchmarkCaller:
    @pytest.mark.asyncio
    async def test_a_held_leg_keeps_the_sector_etf_attempt_from_being_made(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        for _ in range(3):
            backoff_mod._registry.note_result("sina-us-hist", PROVIDER_FAILURE)
        sina = _Counter(_sina_frame())
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", sina)
        monkeypatch.setattr(get_settings(), "yfinance_enabled", False)
        _install_akshare(monkeypatch, _RecorderAk())
        fetcher_mod._cache.clear()

        assert await fetch_benchmark_history(sorted(SECTOR_BENCHMARK_ETFS.values())[0]) is None

        assert sina.calls == 0
        assert "sina-benchmark" not in provider_health_snapshot()["providers"]
        assert provider_backoff_snapshot()["sina-us-hist"]["skipped"] == 1


class TestAnAnswerReopensTheLeg:
    """The probe after a pause: a served frame, an empty frame too, means the
    provider answered, and the leg is open again for every caller."""

    @pytest.mark.asyncio
    async def test_a_tencent_hk_frame_served_by_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        served = {
            _convert_to_yahoo_symbol(_HK_SYMBOLS[3]): {
                "historical_data": {"dates": ["2026-01-05"], "close": [300.0]}
            }
        }
        tencent = _AsyncScript(_DROPPED, _DROPPED, _DROPPED, {"market_data": served})
        monkeypatch.setattr(fetcher_mod, "_tencent_hk_fetch", tencent)
        _install(monkeypatch, _RecorderAk())
        for symbol in _HK_SYMBOLS[:3]:
            await _fetch(symbol)
        registry.advance(300.0)

        result = await _fetch(_HK_SYMBOLS[3])

        assert result["close"] == [300.0]  # served by Tencent, not by the tail
        assert tencent.calls == 4
        assert _state("tencent-hk-hist") == "closed"

    @pytest.mark.asyncio
    async def test_a_tencent_cn_frame_served_by_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        ak = _RecorderAk(em_frame=pd.DataFrame(), tx_error=_DROPPED)
        _install(monkeypatch, ak)
        for symbol in ("600000", "600004", "600006"):
            await _fetch(symbol)
        registry.advance(300.0)
        ak._tx_frame, ak._tx_error = _tx_frame(), None

        assert (await _fetch("600008")).get("error") is None

        assert len(ak.tx_calls) == 4
        assert _state("tencent-cn-hist") == "closed"

    @pytest.mark.asyncio
    async def test_an_empty_sina_frame_on_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        sina = _Counter(_DROPPED, _DROPPED, _DROPPED, pd.DataFrame())
        monkeypatch.setattr(fetcher_us_mod, "run_with_js_engine", sina)
        _install(monkeypatch, _RecorderAk())
        for symbol in _US_SYMBOLS[:3]:
            await _fetch(symbol)
        registry.advance(300.0)

        assert (await _fetch(_US_SYMBOLS[3])).get("close") == [1.0, 2.0]  # Stooq serves

        assert sina.calls == 4
        assert _state("sina-us-hist") == "closed"


class TestTheBenchmarkYahooLeg:
    """The benchmark chain's Yahoo leg, on the Tencent Cloud host the one
    that has been rate-limited since 2026-09-25."""

    def _install_yf(self, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
        calls: list[str] = []

        class _Ticker:
            def __init__(self, symbol: str) -> None:
                calls.append(symbol)

            def history(self, **_kwargs: Any) -> pd.DataFrame:
                raise error

        monkeypatch.setattr(get_settings(), "yfinance_enabled", True)
        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Ticker))
        bench = {"symbol": "000001.SS", "dates": ["2026-01-05"], "close": [5100.0]}
        monkeypatch.setattr(bench_mod, "tencent_index_history", lambda symbol: dict(bench))
        return calls

    def test_rate_limits_pause_the_leg_and_tencent_serves_every_time(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = self._install_yf(monkeypatch, ConnectionError("connection dropped"))

        results = [bench_mod._sync_fetch_benchmark_history("000001.SS") for _ in range(5)]

        assert all(result is not None for result in results)
        assert len(calls) == 3  # the fourth and fifth are never asked of Yahoo
        assert _state("yfinance-benchmark") == "paused"
        # Three failed calls on record; the two the pause kept from being made are not.
        health = _health("yfinance-benchmark")
        assert health["fail"] == 3 and health["total_calls"] == 3
        assert _health("tencent-benchmark")["ok"] == 5

    def test_an_empty_frame_is_an_answer_that_never_pauses(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._install_yf(monkeypatch, ValueError("odd payload"))

        for _ in range(5):
            assert bench_mod._sync_fetch_benchmark_history("000001.SS") is not None

        assert "yfinance-benchmark" not in provider_backoff_snapshot()

    def test_a_probe_that_gets_an_empty_frame_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        calls: list[str] = []

        class _Ticker:
            def __init__(self, symbol: str) -> None:
                calls.append(symbol)

            def history(self, **_kwargs: Any) -> pd.DataFrame:
                raise _DROPPED if len(calls) <= 3 else ValueError("odd payload")

        monkeypatch.setattr(get_settings(), "yfinance_enabled", True)
        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Ticker))
        bench = {"symbol": "000001.SS", "dates": ["2026-01-05"], "close": [5100.0]}
        monkeypatch.setattr(bench_mod, "tencent_index_history", lambda symbol: dict(bench))
        for _ in range(3):
            bench_mod._sync_fetch_benchmark_history("000001.SS")
        registry.advance(300.0)

        assert bench_mod._sync_fetch_benchmark_history("000001.SS") is not None

        assert len(calls) == 4
        assert _state("yfinance-benchmark") == "closed"

    def _yahoo_frame(self) -> pd.DataFrame:
        frame = pd.DataFrame({"Close": [5000.0, 5010.0]})
        frame.index = pd.to_datetime(["2026-01-05", "2026-01-06"])
        return frame

    def _install_scripted_yf(
        self, monkeypatch: pytest.MonkeyPatch, *script: pd.DataFrame | Exception
    ) -> list[str]:
        calls: list[str] = []

        class _Ticker:
            def __init__(self, symbol: str) -> None:
                calls.append(symbol)

            def history(self, **_kwargs: Any) -> pd.DataFrame:
                outcome = script[min(len(calls), len(script)) - 1]
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        monkeypatch.setattr(get_settings(), "yfinance_enabled", True)
        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Ticker))
        bench = {"symbol": "000001.SS", "dates": ["2026-01-05"], "close": [5100.0]}
        monkeypatch.setattr(bench_mod, "tencent_index_history", lambda symbol: dict(bench))
        return calls

    def test_a_frame_served_by_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        calls = self._install_scripted_yf(
            monkeypatch, _DROPPED, _DROPPED, _DROPPED, self._yahoo_frame()
        )
        for _ in range(3):
            bench_mod._sync_fetch_benchmark_history("000001.SS")
        registry.advance(300.0)

        result = bench_mod._sync_fetch_benchmark_history("000001.SS")

        assert result["close"] == [5000.0, 5010.0]  # served by Yahoo, not by Tencent
        assert len(calls) == 4
        assert _state("yfinance-benchmark") == "closed"

    def test_an_empty_frame_on_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock
    ) -> None:
        calls = self._install_scripted_yf(monkeypatch, _DROPPED, _DROPPED, _DROPPED, pd.DataFrame())
        for _ in range(3):
            bench_mod._sync_fetch_benchmark_history("000001.SS")
        registry.advance(300.0)

        assert bench_mod._sync_fetch_benchmark_history("000001.SS") is not None  # Tencent serves

        assert len(calls) == 4
        assert _state("yfinance-benchmark") == "closed"


class TestTheHkSnapshotLegs:
    """The snapshot chain reaches the same Tencent and East Money endpoints as
    the history chain, so it is held by the same legs."""

    @pytest.mark.asyncio
    async def test_held_legs_are_left_out_of_the_snapshot_chain(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fetcher_mod.asyncio, "sleep", _no_sleep)
        monkeypatch.setattr(fetcher_mod, "_akshare_fetch", _AsyncScript(None))
        monkeypatch.setattr(fetcher_mod, "_yahoo_api_fetch", _AsyncScript(None))
        _install(monkeypatch, _RecorderAk())

        snapshots = [await fetcher_mod.fetch_stock_data(symbol) for symbol in _HK_SYMBOLS]

        assert snapshots == [None] * 4  # nothing serves an HK snapshot offline
        assert fetcher_mod._tencent_hk_fetch.calls == 3  # the fourth is never asked of Tencent
        assert _state("tencent-hk-hist") == "paused"
        assert _state("eastmoney-hk-hist") == "paused"

    @pytest.mark.asyncio
    async def test_the_history_chain_is_held_by_a_leg_the_snapshot_chain_paused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One provider, one leg: a pause earned on either chain holds both."""
        monkeypatch.setattr(fetcher_mod.asyncio, "sleep", _no_sleep)
        monkeypatch.setattr(fetcher_mod, "_akshare_fetch", _AsyncScript(None))
        monkeypatch.setattr(fetcher_mod, "_yahoo_api_fetch", _AsyncScript(None))
        _install(monkeypatch, _RecorderAk())
        for symbol in _HK_SYMBOLS[:3]:
            await fetcher_mod.fetch_stock_data(symbol)

        assert _state("tencent-hk-hist") == "paused"
        monkeypatch.setattr(fetcher_mod, "_tencent_hk_fetch", _AsyncScript(RuntimeError("reached")))
        await _fetch(_HK_SYMBOLS[3])

        assert provider_backoff_snapshot()["tencent-hk-hist"]["skipped"] == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("priced", [True, False], ids=["a-priced-snapshot", "no-price"])
    async def test_an_answer_on_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock, priced: bool
    ) -> None:
        """A snapshot with a price, and one without (an answer for a symbol
        the provider does not list), both mean the provider answered."""
        monkeypatch.setattr(fetcher_mod.asyncio, "sleep", _no_sleep)
        monkeypatch.setattr(fetcher_mod, "_akshare_fetch", _AsyncScript(None))
        monkeypatch.setattr(fetcher_mod, "_yahoo_api_fetch", _AsyncScript(None))
        _install(monkeypatch, _RecorderAk())
        served = {
            "market_data": {_convert_to_yahoo_symbol(_HK_SYMBOLS[3]): {"current_price": 300.0}}
        }
        tencent = _AsyncScript(_DROPPED, _DROPPED, _DROPPED, served if priced else None)
        monkeypatch.setattr(fetcher_mod, "_tencent_hk_fetch", tencent)
        for symbol in _HK_SYMBOLS[:3]:
            await fetcher_mod.fetch_stock_data(symbol)
        assert _state("tencent-hk-hist") == "paused"
        registry.advance(300.0)

        snapshot = await fetcher_mod.fetch_stock_data(_HK_SYMBOLS[3])

        assert (snapshot is not None) is priced
        assert tencent.calls == 4
        assert _state("tencent-hk-hist") == "closed"


class TestEveryTailLegAsksFirst:
    """Static: the source is read, nothing is imported or run."""

    def _gated_legs(self, relative: str, function: str) -> set[str]:
        source = (Path(fetcher_mod.__file__).parent / relative).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == function:
                return {
                    call.args[0].value
                    for call in ast.walk(node)
                    if isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "provider_leg_open"
                    and call.args
                    and isinstance(call.args[0], ast.Constant)
                }
        raise AssertionError(f"{relative}:{function} not found")

    def test_the_history_chain_gates_every_tail_leg(self) -> None:
        assert TAIL_LEGS <= self._gated_legs("fetcher.py", "fetch_historical")

    @pytest.mark.parametrize(
        ("module", "function", "leg"),
        [
            ("fetcher_benchmarks.py", "fetch_benchmark_history", "sina-us-hist"),
            ("fetcher.py", "_akshare_us", "sina-us-hist"),
            ("fetcher_cn.py", "_akshare_cn", "tencent-cn-hist"),
            ("fetcher_benchmarks.py", "_sync_fetch_benchmark_history", "yfinance-benchmark"),
        ],
    )
    def test_every_other_way_in_gates_the_leg_it_reaches(
        self, module: str, function: str, leg: str
    ) -> None:
        assert leg in self._gated_legs(module, function)


class TestTheYahooApiSnapshotLeg:
    """The snapshot chain's Yahoo provider reads the chart API the history chain's Yahoo leg
    reads, so both answer to one leg. The maker swallows its own exceptions, so it reports a
    failure itself; the chain only sees ``None``."""

    def _snapshot_chain(self, monkeypatch: pytest.MonkeyPatch, get: Any) -> None:
        monkeypatch.setattr(fetcher_mod.asyncio, "sleep", _no_sleep)
        monkeypatch.setattr(fetcher_mod, "_akshare_fetch", _AsyncScript(None))
        _install(monkeypatch, _RecorderAk(), get)

    @pytest.mark.asyncio
    async def test_dropped_connections_pause_the_leg_the_history_chain_shares(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get = _Counter(_DROPPED)
        self._snapshot_chain(monkeypatch, get)
        symbols = _US_SYMBOLS[:3]

        snapshots = [await fetcher_mod.fetch_stock_data(symbol) for symbol in symbols]

        assert snapshots == [None, None, None]
        assert _state("yahoo-api-hist") == "paused"
        health = _health("yahoo-api")
        assert (health["ok"], health["fail"]) == (0, 3)
        assert await fetcher_mod.fetch_stock_data(_US_SYMBOLS[3]) is None
        assert _health("yahoo-api")["fail"] == 3  # a skipped attempt records nothing
        assert provider_backoff_snapshot()["yahoo-api-hist"]["skipped"] == 1

        await _fetch(_US_SYMBOLS[4])

        assert provider_backoff_snapshot()["yahoo-api-hist"]["skipped"] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("priced", [True, False], ids=["a-priced-snapshot", "no-price"])
    async def test_an_answer_on_the_probe_reopens_the_leg(
        self, monkeypatch: pytest.MonkeyPatch, registry: Clock, priced: bool
    ) -> None:
        # An answer with the symbol's price, and one without the symbol at all.
        result = (
            [{"meta": {"regularMarketPrice": 10.0}, "timestamp": [1704067200]}] if priced else []
        )
        chart = {"chart": {"result": result}}
        get = _Counter(_DROPPED, _DROPPED, _DROPPED, _Response(chart))
        self._snapshot_chain(monkeypatch, get)
        for symbol in _US_SYMBOLS[:3]:
            await fetcher_mod.fetch_stock_data(symbol)
        assert _state("yahoo-api-hist") == "paused"
        registry.advance(300.0)

        snapshot = await fetcher_mod.fetch_stock_data(_US_SYMBOLS[3])

        assert (snapshot is not None) is priced
        assert get.calls == 4
        assert _state("yahoo-api-hist") == "closed"
        # A priced answer is an ok; one without the symbol is a recorded miss, not an ok.
        assert _health("yahoo-api")["ok"] == (1 if priced else 0)
        if not priced:
            # An answer without the symbol is an ordinary miss, not an error of the provider.
            assert _health("yahoo-api")["fail"] == 4
            assert _health("yahoo-api")["last_error"] == "no price"

    @pytest.mark.asyncio
    async def test_a_one_off_failure_names_the_symbol_not_the_provider(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._snapshot_chain(monkeypatch, _Counter(_ODD))

        for symbol in _US_SYMBOLS[:5]:
            await fetcher_mod.fetch_stock_data(symbol)

        assert _state("yahoo-api-hist") == "closed"
        assert _health("yahoo-api")["fail"] == 5
