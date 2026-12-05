"""The provider back-off behind its module-level functions.

What a fetcher leg calls: ``provider_leg_open``, the two ``note_*`` functions
and ``provider_backoff_snapshot``, bound to Settings. These tests pin the
exception classification (by class name, so neither yfinance nor akshare is
imported), the lines the module writes and their levels, and the rule that a
failure of its own bookkeeping never reaches a data path. The state machine
itself is covered by ``test_provider_backoff``. Pure offline: no network.
"""

from __future__ import annotations

import http.client
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
import requests

import app.tools.data.provider_backoff as backoff_mod
from app.config import get_settings
from app.tools.data.provider_backoff import (
    PROVIDER_FAILURE,
    SYMBOL_FAILURE,
    BackoffConfig,
    ProviderBackoff,
    classify_failure,
    note_provider_failure,
    note_provider_result,
    provider_backoff_snapshot,
    provider_leg_open,
    reset_provider_backoff,
)
from tests.unit.tools.backoff_support import (
    Clock as _Clock,
)
from tests.unit.tools.backoff_support import (
    Push2RateLimitError,
    RateLimitError,
    YFRateLimitError,
    fail_times,
    use_clock,
)


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


def _http_error(status: int | None) -> requests.exceptions.HTTPError:
    error = requests.exceptions.HTTPError(f"HTTP {status}")
    if status is not None:
        error.response = SimpleNamespace(status_code=status)  # type: ignore[attr-defined]
    return error


@pytest.fixture(autouse=True)
def _isolated_registry():
    reset_provider_backoff()
    yield
    reset_provider_backoff()


class TestClassification:
    def test_rate_limit_class_names_are_provider_failures(self) -> None:
        for error in (
            YFRateLimitError("Too Many Requests. Rate limited. Try after a while."),
            RateLimitError("limited"),
            Push2RateLimitError("Remote end closed connection without response"),
        ):
            assert classify_failure(error) == PROVIDER_FAILURE

    def test_a_subclass_of_a_rate_limit_class_is_still_a_provider_failure(self) -> None:
        class ThrottledError(RateLimitError):
            pass

        assert classify_failure(ThrottledError()) == PROVIDER_FAILURE

    @pytest.mark.parametrize(
        "error",
        [
            requests.exceptions.ConnectionError("TCP dropped"),
            requests.exceptions.ConnectTimeout("connect timed out"),
            requests.exceptions.ReadTimeout("read timed out"),
            requests.exceptions.ChunkedEncodingError("dropped mid-body"),
            ConnectionError("connection dropped"),
            ConnectionResetError("reset by peer"),
            http.client.RemoteDisconnected("Remote end closed connection without response"),
            # socket.timeout is an alias of the builtin TimeoutError.
            TimeoutError("timed out"),
        ],
        ids=lambda error: type(error).__name__,
    )
    def test_connection_level_exceptions_are_provider_failures(self, error: Exception) -> None:
        assert classify_failure(error) == PROVIDER_FAILURE

    @pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
    def test_rate_limited_and_server_error_statuses_are_provider_failures(
        self, status: int
    ) -> None:
        assert classify_failure(_http_error(status)) == PROVIDER_FAILURE

    @pytest.mark.parametrize(
        "error",
        [
            ValueError("bad payload"),
            KeyError("date"),
            IndexError("list index out of range"),
            # The existing dead-yfinance test double: the signal is in the
            # message only, and a message is not a class — it must not trip.
            RuntimeError("Too Many Requests"),
            RuntimeError("YFRateLimitError: Too Many Requests"),
            requests.exceptions.InvalidURL("not a url"),
        ],
        ids=lambda error: type(error).__name__,
    )
    def test_anything_else_is_a_symbol_failure(self, error: Exception) -> None:
        assert classify_failure(error) == SYMBOL_FAILURE

    @pytest.mark.parametrize("status", [400, 401, 403, 404])
    def test_client_error_statuses_are_symbol_failures(self, status: int) -> None:
        """4xx names a problem with the request (an unknown symbol, a bad
        parameter), which says nothing about the provider's health."""
        assert classify_failure(_http_error(status)) == SYMBOL_FAILURE

    def test_an_http_error_without_a_response_is_a_symbol_failure(self) -> None:
        assert classify_failure(_http_error(None)) == SYMBOL_FAILURE

    def test_an_error_that_refuses_inspection_names_its_symbol(self) -> None:
        """The classifier runs inside a fetcher's failure handler: reading the
        status off an odd exception object must not raise out of it."""

        class _OddError(Exception):
            @property
            def response(self) -> Any:
                raise RuntimeError("not yours to read")

        assert classify_failure(_OddError()) == SYMBOL_FAILURE


class TestModuleRegistry:
    def test_three_rate_limit_failures_pause_the_leg(self) -> None:
        for _ in range(3):
            note_provider_failure("yfinance-hist", YFRateLimitError("Too Many Requests"))

        assert provider_leg_open("yfinance-hist") is False
        assert provider_backoff_snapshot()["yfinance-hist"]["state"] == "paused"

    def test_message_only_failures_never_pause_the_leg(self) -> None:
        for _ in range(10):
            note_provider_failure("yfinance-hist", RuntimeError("YFRateLimitError: limited"))

        assert provider_leg_open("yfinance-hist") is True
        assert provider_backoff_snapshot() == {}

    def test_the_settings_knobs_are_read_on_every_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "provider_backoff_failure_threshold", 1)
        monkeypatch.setattr(settings, "provider_backoff_cooldown_seconds", 7)

        note_provider_failure("p", RateLimitError("limited"))

        assert provider_leg_open("p") is False
        assert provider_backoff_snapshot()["p"]["cooldown_seconds"] == 7.0

    def test_switched_off_the_gate_opens_and_nothing_is_reported(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "provider_backoff_enabled", False)

        for _ in range(5):
            note_provider_failure("p", RateLimitError("limited"))

        assert provider_leg_open("p") is True
        assert provider_backoff_snapshot() == {}

    def test_a_pause_is_not_reported_while_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        assert provider_backoff_snapshot()["p"]["state"] == "paused"

        monkeypatch.setattr(get_settings(), "provider_backoff_enabled", False)

        assert provider_backoff_snapshot() == {}

    def test_settings_without_the_new_fields_use_the_defaults(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A Settings stand-in from before the knobs existed must not break a leg."""
        monkeypatch.setattr(backoff_mod, "get_settings", lambda: SimpleNamespace())

        fail_times(backoff_mod._registry, "p", 2)
        assert provider_leg_open("p") is True
        note_provider_failure("p", RateLimitError("limited"))
        assert provider_leg_open("p") is False
        assert provider_backoff_snapshot()["p"]["cooldown_seconds"] == 300.0

    def test_an_unusable_knob_falls_back_to_its_default(self) -> None:
        config = BackoffConfig.from_settings(
            SimpleNamespace(
                provider_backoff_failure_threshold=None,
                provider_backoff_cooldown_seconds="soon",
                provider_backoff_max_cooldown_seconds=float("inf"),
            )
        )

        assert config == BackoffConfig()

    @pytest.mark.parametrize(
        ("field", "value", "expected"),
        [
            ("provider_backoff_failure_threshold", 0, 1),
            ("provider_backoff_failure_threshold", -4, 1),
            ("provider_backoff_cooldown_seconds", -5, 1.0),
            ("provider_backoff_cooldown_seconds", 0, 1.0),
        ],
    )
    def test_a_knob_outside_its_range_is_pulled_back_to_the_nearest_usable_value(
        self, field: str, value: Any, expected: Any
    ) -> None:
        config = BackoffConfig.from_settings(SimpleNamespace(**{field: value}))

        attribute = field.removeprefix("provider_backoff_")
        assert getattr(config, attribute) == expected

    def test_the_cap_never_sits_below_the_cooldown(self) -> None:
        config = BackoffConfig.from_settings(
            SimpleNamespace(provider_backoff_max_cooldown_seconds=3)
        )

        assert config.max_cooldown_seconds == config.cooldown_seconds == 300.0

    def test_a_failed_probe_is_capped_by_the_configured_maximum(
        self, monkeypatch: pytest.MonkeyPatch, clock: _Clock
    ) -> None:
        monkeypatch.setattr(get_settings(), "provider_backoff_max_cooldown_seconds", 400)
        monkeypatch.setattr(
            backoff_mod, "_registry", ProviderBackoff(backoff_mod._settings_config, clock)
        )

        fail_times(backoff_mod._registry, "p", 3)
        clock.advance(300.0)
        assert provider_leg_open("p") is True
        note_provider_failure("p", RateLimitError("limited"))

        assert provider_backoff_snapshot()["p"]["cooldown_seconds"] == 400.0


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every warning and info line the module writes, in order."""
    collected: list[str] = []
    monkeypatch.setattr(backoff_mod.logger, "warning", collected.append)
    monkeypatch.setattr(backoff_mod.logger, "info", collected.append)
    return collected


class _LogBook:
    """Stands in for the module logger and keeps the level of every line."""

    def __init__(self) -> None:
        self.levels: list[str] = []

    def info(self, message: str) -> None:
        self.levels.append("info")

    def warning(self, message: str) -> None:
        self.levels.append("warning")


class TestTransitionLog:
    """One line per pause and one per recovery: a 300-symbol load must not add
    300 warnings to a log that already carries one per failed call."""

    def test_a_pause_logs_once_however_many_symbols_are_skipped(self, lines: list[str]) -> None:
        for _ in range(3):
            note_provider_failure("yfinance-hist", YFRateLimitError("Too Many Requests"))
        for _ in range(50):
            provider_leg_open("yfinance-hist")

        assert len(lines) == 1
        assert "yfinance-hist" in lines[0]
        assert "300" in lines[0]

    def test_a_failed_probe_logs_the_longer_pause(
        self, lines: list[str], monkeypatch: pytest.MonkeyPatch, clock: _Clock
    ) -> None:
        use_clock(monkeypatch, clock)

        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        clock.advance(300.0)
        provider_leg_open("p")
        note_provider_failure("p", RateLimitError("limited"))

        assert len(lines) == 3  # pause, probe let through, longer pause
        assert "600" in lines[2]

    def test_a_recovery_logs_once(
        self, lines: list[str], monkeypatch: pytest.MonkeyPatch, clock: _Clock
    ) -> None:
        use_clock(monkeypatch, clock)

        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        clock.advance(300.0)
        provider_leg_open("p")
        note_provider_result("p", "ok")

        assert len(lines) == 3  # pause, probe let through, resumed
        assert "p" in lines[2]
        assert "resumed" in lines[2]
        # An ordinary success on a closed leg is not a transition.
        note_provider_result("p", "ok")
        assert len(lines) == 3

    def test_a_failure_below_the_threshold_logs_nothing(self, lines: list[str]) -> None:
        note_provider_failure("p", RateLimitError("limited"))
        provider_leg_open("p")

        assert lines == []


class TestTransitionLevel:
    """A pause is worth a warning; a leg that answers again is news at info."""

    @pytest.fixture
    def book(self, monkeypatch: pytest.MonkeyPatch) -> _LogBook:
        book = _LogBook()
        monkeypatch.setattr(backoff_mod, "logger", book)
        return book

    def test_a_pause_is_a_warning(self, book: _LogBook) -> None:
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))

        assert book.levels == ["warning"]

    def test_a_recovered_leg_is_info(
        self, book: _LogBook, monkeypatch: pytest.MonkeyPatch, clock: _Clock
    ) -> None:
        use_clock(monkeypatch, clock)
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        clock.advance(300.0)

        assert provider_leg_open("p") is True
        note_provider_result("p", "ok")

        assert book.levels == ["warning", "info", "info"]

    def test_a_failed_probe_is_a_warning(
        self, book: _LogBook, monkeypatch: pytest.MonkeyPatch, clock: _Clock
    ) -> None:
        use_clock(monkeypatch, clock)
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        clock.advance(300.0)

        assert provider_leg_open("p") is True
        note_provider_failure("p", RateLimitError("limited"))

        assert book.levels == ["warning", "info", "warning"]


class TestBookkeepingNeverBreaksALeg:
    """The gate runs inside a fetcher's failure handler: a bug of its own must
    not turn a provider outage into a failed data path."""

    @pytest.fixture
    def break_settings(self, monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
        """Hands the module registry knobs that break once the callable runs."""
        state = {"broken": False}

        def _config() -> BackoffConfig:
            if state["broken"]:
                raise RuntimeError("settings unreadable")
            return BackoffConfig()

        monkeypatch.setattr(backoff_mod, "_registry", ProviderBackoff(_config))
        return lambda: state.__setitem__("broken", True)

    def test_a_broken_knob_read_never_closes_a_leg(
        self, break_settings: Callable[[], None]
    ) -> None:
        break_settings()
        for _ in range(5):
            note_provider_failure("p", RateLimitError("limited"))

        assert provider_leg_open("p") is True
        assert provider_backoff_snapshot() == {}

    def test_a_paused_leg_is_attempted_while_its_knobs_cannot_be_read(
        self, break_settings: Callable[[], None]
    ) -> None:
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        assert provider_leg_open("p") is False

        break_settings()

        assert provider_leg_open("p") is True  # the data path goes first

    def test_the_break_is_logged_once_per_failed_call(
        self, break_settings: Callable[[], None], lines: list[str]
    ) -> None:
        for _ in range(3):
            note_provider_failure("p", RateLimitError("limited"))
        break_settings()

        provider_leg_open("p")

        breaks = [line for line in lines if "bookkeeping failed" in line]
        assert len(breaks) == 1
