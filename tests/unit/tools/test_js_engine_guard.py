"""One process-wide lock for AkShare calls that run V8 (``py_mini_racer``).

AkShare decrypts Sina US history and signs CNINFO dividend requests inside a V8
isolate. Two threads entering that engine at once abort the whole process from
native code, which no ``except`` can catch (bpcreech/PyMiniRacer issue #100), so
these tests use fakes only: no network and no real V8. They pin what the shared
guard guarantees and that every V8-backed AkShare call in the repository goes
through it.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import sys
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import app.tools.data.js_engine as js_engine
from app.quant.data.corporate_actions import _default_cninfo_fetch, fetch_corporate_actions
from app.tools.data.fetcher_us import _sina_us_hist
from app.tools.data.js_engine import run_with_js_engine

_APP_DIR = Path(__file__).resolve().parents[3] / "app"
_GUARD = "run_with_js_engine"
_BARRIER_WAIT_S = 0.5
_THREAD_WAIT_S = 10.0


class _Crowd:
    """Counts how many callers are inside at the same moment.

    Every caller increments ``active`` and then waits at a barrier. Unguarded
    callers arrive together and are waved through; a serialized caller arrives
    alone, waits until the barrier times out, and continues once it breaks.
    """

    def __init__(self, parties: int) -> None:
        self._barrier = threading.Barrier(parties)
        self._mutex = threading.Lock()
        self.active = 0
        self.max_active = 0

    def pass_through(self) -> None:
        with self._mutex:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            self._barrier.wait(timeout=_BARRIER_WAIT_S)
        except threading.BrokenBarrierError:
            pass
        time.sleep(0.01)
        with self._mutex:
            self.active -= 1


def _run_on_threads(target: Callable[[], Any], count: int) -> list[Any]:
    """Run ``target`` on ``count`` threads released together; results in thread order."""

    start = threading.Barrier(count)
    results: list[Any] = [None] * count

    def _one(index: int) -> None:
        start.wait(timeout=_BARRIER_WAIT_S)
        results[index] = target()

    threads = [threading.Thread(target=_one, args=(index,)) for index in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=_THREAD_WAIT_S)
    return results


def _fake_akshare(**functions: Callable[..., Any]) -> types.ModuleType:
    module = types.ModuleType("akshare")
    for name, function in functions.items():
        setattr(module, name, function)
    return module


def _bars() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-11-02"],
            "open": [100.0],
            "high": [102.0],
            "low": [99.0],
            "close": [101.5],
            "volume": [1_000.0],
        }
    )


def _hold_engine(entered: threading.Event, release: threading.Event) -> None:
    def _block() -> None:
        entered.set()
        release.wait(timeout=_THREAD_WAIT_S)

    run_with_js_engine(_block)


@pytest.fixture
def _busy_engine(monkeypatch: pytest.MonkeyPatch):
    """Hold the engine from another thread, and make waiters give up quickly."""

    monkeypatch.setattr(js_engine, "JS_ENGINE_WAIT_SECONDS", 0.05)
    entered, release = threading.Event(), threading.Event()
    holder = threading.Thread(target=_hold_engine, args=(entered, release), daemon=True)
    holder.start()
    assert entered.wait(timeout=_THREAD_WAIT_S)
    yield release
    release.set()
    holder.join(timeout=_THREAD_WAIT_S)


def _corporate_action_settings(monkeypatch: pytest.MonkeyPatch, **toggles: bool) -> None:
    monkeypatch.setattr(
        "app.quant.data.corporate_actions.settings", types.SimpleNamespace(**toggles)
    )


class TestRunWithJsEngine:
    def test_threads_take_turns(self) -> None:
        crowd = _Crowd(parties=6)

        def _guarded() -> int:
            run_with_js_engine(crowd.pass_through)
            return 41

        results = _run_on_threads(_guarded, count=6)

        assert crowd.max_active == 1
        assert results == [41] * 6

    def test_unguarded_threads_do_run_at_once(self) -> None:
        """The crowd really does catch concurrency, so the take-turns test cannot pass vacuously."""

        crowd = _Crowd(parties=6)

        _run_on_threads(crowd.pass_through, count=6)

        assert crowd.max_active == 6

    def test_arguments_and_result_pass_through(self) -> None:
        def _join(prefix: str, *, suffix: str) -> str:
            return prefix + suffix

        assert run_with_js_engine(_join, "a", suffix="b") == "ab"

    def test_a_guarded_call_may_guard_again(self) -> None:
        def _outer() -> int:
            return run_with_js_engine(lambda: 41) + 1

        assert run_with_js_engine(_outer) == 42

    def test_a_provider_error_keeps_its_type_and_message(self) -> None:
        def _boom() -> None:
            raise ValueError("sina returned no payload")

        with pytest.raises(ValueError, match="sina returned no payload"):
            run_with_js_engine(_boom)
        assert run_with_js_engine(lambda: "free") == "free"

    def test_the_provider_frame_is_released_before_the_lock(self) -> None:
        """The isolate lives in the provider frame's locals and must not outlive the lock."""

        finalized: list[str] = []

        class _Engine:
            def __del__(self) -> None:
                finalized.append("gone")

        def _raises_after_building_an_engine() -> None:
            engine = _Engine()  # noqa: F841 - owned by the frame, as AkShare's frame owns V8
            raise RuntimeError("decrypt failed")

        try:
            run_with_js_engine(_raises_after_building_an_engine)
        except RuntimeError:
            # The guard is released by the time this handler runs.
            assert finalized == ["gone"], "the engine outlived the lock"

    def test_waiting_for_a_busy_engine_is_bounded(self, _busy_engine) -> None:
        with pytest.raises(TimeoutError, match="JS engine busy"):
            run_with_js_engine(lambda: "never")

        _busy_engine.set()
        assert run_with_js_engine(lambda: "free") == "free"


class TestCallSitesShareTheLock:
    @pytest.mark.asyncio
    async def test_concurrent_sina_history_calls_take_turns(self, monkeypatch) -> None:
        crowd = _Crowd(parties=4)
        calls: list[str] = []

        def stock_us_daily(symbol: str, adjust: str = "") -> pd.DataFrame:
            assert adjust == "qfq"
            calls.append(symbol)
            crowd.pass_through()
            return _bars()

        monkeypatch.setitem(sys.modules, "akshare", _fake_akshare(stock_us_daily=stock_us_daily))

        symbols = ["MSFT", "AAPL", "NVDA", "GOOGL"]
        results = await asyncio.gather(*(_sina_us_hist(symbol, "1y") for symbol in symbols))

        assert crowd.max_active == 1
        assert sorted(calls) == sorted(symbols)
        assert all(result is not None and result["close"] == [101.5] for result in results)

    @pytest.mark.asyncio
    async def test_sina_history_and_cninfo_dividends_never_run_together(self, monkeypatch) -> None:
        """Two module-private locks would let the Sina and CNINFO paths enter V8 together."""

        crowd = _Crowd(parties=2)

        def stock_us_daily(symbol: str, adjust: str = "") -> pd.DataFrame:
            crowd.pass_through()
            return _bars()

        def cninfo(code: str) -> pd.DataFrame:
            crowd.pass_through()
            return pd.DataFrame()

        monkeypatch.setitem(sys.modules, "akshare", _fake_akshare(stock_us_daily=stock_us_daily))
        _corporate_action_settings(monkeypatch, akshare_enabled=True, yfinance_enabled=False)

        hist, actions = await asyncio.gather(
            _sina_us_hist("MSFT", "1y"),
            fetch_corporate_actions(
                ["600519"],
                start_date="2026-01-01",
                end_date="2026-12-03",
                cninfo_fn=cninfo,
                use_cache=False,
            ),
        )

        assert crowd.max_active == 1
        assert hist is not None
        assert actions == {"600519": []}

    def test_the_default_cninfo_loader_goes_through_the_guard(self, monkeypatch) -> None:
        crowd = _Crowd(parties=3)

        def stock_dividend_cninfo(symbol: str = "600009") -> pd.DataFrame:
            crowd.pass_through()
            return pd.DataFrame()

        monkeypatch.setitem(
            sys.modules, "akshare", _fake_akshare(stock_dividend_cninfo=stock_dividend_cninfo)
        )

        frames = _run_on_threads(lambda: _default_cninfo_fetch("600519"), count=3)

        assert crowd.max_active == 1
        assert all(isinstance(frame, pd.DataFrame) and frame.empty for frame in frames)

    @pytest.mark.asyncio
    async def test_a_busy_engine_fails_the_sina_leg_without_calling_sina(
        self, monkeypatch, _busy_engine
    ) -> None:
        calls: list[str] = []

        def stock_us_daily(symbol: str, adjust: str = "") -> pd.DataFrame:
            calls.append(symbol)
            return _bars()

        monkeypatch.setitem(sys.modules, "akshare", _fake_akshare(stock_us_daily=stock_us_daily))

        assert await _sina_us_hist("MSFT", "1y") is None
        assert calls == []

        _busy_engine.set()
        assert await _sina_us_hist("MSFT", "1y") is not None
        assert calls == ["MSFT"]

    @pytest.mark.asyncio
    async def test_a_sina_error_still_returns_none(self, monkeypatch) -> None:
        def stock_us_daily(symbol: str, adjust: str = "") -> pd.DataFrame:
            raise RuntimeError("sina returned no payload")

        monkeypatch.setitem(sys.modules, "akshare", _fake_akshare(stock_us_daily=stock_us_daily))

        assert await _sina_us_hist("MSFT", "1y") is None

    @pytest.mark.asyncio
    async def test_a_busy_engine_falls_back_to_yfinance_for_corporate_actions(
        self, monkeypatch, _busy_engine
    ) -> None:
        calls: list[str] = []

        def cninfo(code: str) -> pd.DataFrame:
            calls.append(f"cninfo:{code}")
            return pd.DataFrame()

        def yfinance(symbol: str) -> pd.DataFrame:
            calls.append(f"yfinance:{symbol}")
            return pd.DataFrame(
                {"Dividends": [0.5], "Stock Splits": [0.0]}, index=pd.DatetimeIndex(["2026-06-01"])
            )

        _corporate_action_settings(monkeypatch, akshare_enabled=True, yfinance_enabled=True)

        actions = await fetch_corporate_actions(
            ["600519"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            cninfo_fn=cninfo,
            yfinance_fn=yfinance,
            use_cache=False,
        )

        # The waiter gave up before CNINFO was ever called, then yfinance supplied the event.
        assert calls == ["yfinance:600519.SS"]
        assert [event.value for event in actions["600519"]] == [0.5]


def _akshare_names(tree: ast.AST) -> tuple[set[str], set[str]]:
    """Module aliases (``import akshare as ak``) and names imported from the package."""

    aliases: set[str] = set()
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases.update(
                alias.asname or alias.name for alias in node.names if alias.name == "akshare"
            )
        elif isinstance(node, ast.ImportFrom) and node.module == "akshare":
            imported.update(alias.name for alias in node.names)
    return aliases, imported


def _is_guard_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    function = node.func
    if isinstance(function, ast.Name):
        return function.id == _GUARD
    if isinstance(function, ast.Attribute):
        return function.attr == _GUARD
    return False  # a call of a call, as in getattr(logger, level)(...)


def _unguarded_v8_references(app_dir: Path, v8_names: set[str]) -> tuple[int, list[str]]:
    """Count the V8-backed AkShare references under ``app_dir`` and list the unguarded ones."""

    checked = 0
    offenders: list[str] = []
    for path in sorted(app_dir.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "akshare" not in source:
            continue
        tree = ast.parse(source)
        aliases, imported = _akshare_names(tree)
        guarded = {
            id(call.args[0]) for call in ast.walk(tree) if _is_guard_call(call) and call.args
        }
        for node in ast.walk(tree):
            is_attribute = (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in aliases
            )
            is_imported = isinstance(node, ast.Name) and node.id in imported
            if not (is_attribute or is_imported):
                continue
            name = node.attr if is_attribute else node.id
            if name not in v8_names:
                continue
            checked += 1
            if id(node) not in guarded:
                offenders.append(f"{path.relative_to(app_dir)}:{node.lineno} {name}")
    return checked, offenders


def _v8_backed_akshare_functions() -> set[str]:
    """Functions defined in an AkShare module that imports ``py_mini_racer``."""

    spec = importlib.util.find_spec("akshare")
    if spec is None or not spec.submodule_search_locations:
        pytest.skip("the AkShare package is not installed")
    names: set[str] = set()
    for path in Path(spec.submodule_search_locations[0]).rglob("*.py"):
        module = path.read_text(encoding="utf-8", errors="replace")
        if "py_mini_racer" not in module:
            continue
        names.update(
            node.name
            for node in ast.parse(module).body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        )
    return names


class TestEveryV8BackedAkShareCallIsGuarded:
    def test_v8_backed_akshare_calls_go_through_the_guard(self) -> None:
        """A new V8-backed AkShare call added without the guard reintroduces the abort."""

        v8_names = _v8_backed_akshare_functions()

        # The detection has to be live, and the scan must not pass because it saw nothing.
        assert {"stock_us_daily", "stock_dividend_cninfo"} <= v8_names
        checked, offenders = _unguarded_v8_references(_APP_DIR, v8_names)
        assert checked >= 2
        assert offenders == [], (
            "V8-backed AkShare calls must be passed to "
            f"{_GUARD}(ak.<function>, ...):\n" + "\n".join(offenders)
        )

    @pytest.mark.parametrize("guarded", [True, False], ids=["guarded", "unguarded"])
    def test_the_scan_survives_a_call_of_a_call(self, tmp_path: Path, guarded: bool) -> None:
        """A file that mentions akshare may call the result of a call; the scan
        must neither stop there nor lose the reference that follows it."""
        call = "run_with_js_engine(ak.stock_us_daily)" if guarded else "ak.stock_us_daily()"
        (tmp_path / "module.py").write_text(
            "import akshare as ak\n"
            "from app.tools.data.js_engine import run_with_js_engine\n"
            "def go(logger, level):\n"
            '    getattr(logger, level)("line")\n'
            f"    return {call}\n",
            encoding="utf-8",
        )

        checked, offenders = _unguarded_v8_references(tmp_path, {"stock_us_daily"})

        assert checked == 1
        assert offenders == ([] if guarded else ["module.py:5 stock_us_daily"])
