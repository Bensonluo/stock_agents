"""Configured secrets stay out of the logs and the provider-health snapshot.

What put an API key into a log line (measured with a dummy key against the
real sinks, before the fix):

* Alpha Vantage answers a rate-limited request with an ``Information`` text
  that repeats the caller's key, and ``_alphavantage_get`` logged it verbatim.
* ``requests`` puts the full URL into the message of the ``HTTPError`` raised
  by ``raise_for_status()`` (urllib3 does the same in ``MaxRetryError``), and
  Alpha Vantage and Finnhub both carry the key in the query string.
* Loguru's ``diagnose`` option defaults to ``True``: every logged traceback
  printed the value of each frame's local variables, so a frame holding a
  key, a keyed URL or a settings object printed the key too.

``app/utils/logging.py`` is the only module that talks to Loguru. One patcher
there covers every application log line and every stdlib record intercepted
from third-party libraries. Dummy values only; no network.
"""

from __future__ import annotations

import ast
import contextlib
import io
import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import requests

import app.tools.data.fetcher as fetcher
import app.tools.data.fetcher_finnhub as fetcher_finnhub
import app.utils.log_redaction as log_redaction
import app.utils.logging as app_logging
from app.config import get_settings
from app.tools.data.provider_health import (
    provider_health_snapshot,
    record_provider_outcome,
    reset_provider_health,
)
from app.utils.log_redaction import (
    MIN_SECRET_LENGTH,
    REDACTED,
    WITHHELD,
    RedactedTracebackError,
    redact,
    redact_log_record,
    secret_field_names,
)
from tests.unit.utils.redaction_support import (
    DUMMY_KEY,
    KEYED_URL,
    OTHER_KEY,
    VARIABLE_VALUE_MARKER,
    Response,
    keyed_record,
    log_provider_failure,
    raise_keyed_error,
    render,
    sink,
    sink_options,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def log_output() -> Iterator[io.StringIO]:
    """Everything sent to Loguru during the test: message and traceback, no colors."""
    with sink() as buffer:
        yield buffer


@pytest.fixture
def configured_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """One dummy value in the real cached settings; monkeypatch restores the original."""
    monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)
    return DUMMY_KEY


class TestRedact:
    def test_replaces_every_occurrence_of_each_configured_secret(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)
        monkeypatch.setattr(get_settings(), "finnhub_api_key", OTHER_KEY)
        text = f"first={DUMMY_KEY} second={OTHER_KEY} first={DUMMY_KEY}"

        assert redact(text) == f"first={REDACTED} second={REDACTED} first={REDACTED}"

    def test_text_without_a_secret_is_returned_unchanged(self, configured_key) -> None:
        text = "[finnhub] rate limited on /quote?symbol=AAPL\nsecond line"

        assert redact(text) == text

    def test_short_values_are_not_secrets(self, monkeypatch) -> None:
        """A placeholder such as ``demo`` must not garble ordinary lines."""
        monkeypatch.setattr(get_settings(), "finnhub_api_key", "demo")

        assert len("demo") < MIN_SECRET_LENGTH
        assert redact("demo mode is on") == "demo mode is on"

    def test_the_longest_secret_is_replaced_first(self, monkeypatch) -> None:
        """Otherwise the shorter key leaves a readable remainder of the longer one."""
        longer = DUMMY_KEY + "-suffix"
        monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)
        monkeypatch.setattr(get_settings(), "finnhub_api_key", longer)

        assert redact(f"token={longer}") == f"token={REDACTED}"

    def test_settings_are_read_at_call_time(self, monkeypatch) -> None:
        """A key set or rotated after import is covered without reloading anything."""
        assert redact(DUMMY_KEY) == DUMMY_KEY

        monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)

        assert redact(DUMMY_KEY) == REDACTED

    def test_unreadable_settings_hide_the_text(self, monkeypatch) -> None:
        """Fail closed: when the secrets cannot be known, nothing is passed through."""
        monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)

        def _boom() -> tuple[str, ...]:
            raise RuntimeError("settings unavailable")

        monkeypatch.setattr(log_redaction, "configured_secrets", _boom)

        assert redact(f"apikey={DUMMY_KEY}") == WITHHELD

    def test_every_key_like_settings_field_is_covered(self) -> None:
        assert {
            "openai_api_key",
            "anthropic_api_key",
            "zhipuai_api_key",
            "tushare_token",
            "alpha_vantage_key",
            "finnhub_api_key",
            "jwt_secret",
        } <= set(secret_field_names())


class TestRecordPatcher:
    def test_message_is_redacted_in_place(self, configured_key) -> None:
        record = {
            "message": f"[alphavantage] request failed: apikey={DUMMY_KEY}",
            "exception": None,
        }

        redact_log_record(record)

        assert record == {
            "message": f"[alphavantage] request failed: apikey={REDACTED}",
            "exception": None,
        }

    def test_a_traceback_carrying_the_key_is_swapped_for_a_redacted_copy(
        self, configured_key
    ) -> None:
        record = keyed_record()

        redact_log_record(record)

        type_, value, tb = record["exception"]
        assert type_ is RedactedTracebackError
        assert tb is None
        rendered = render(record)
        assert DUMMY_KEY not in rendered
        assert "Traceback (most recent call last):" in rendered
        assert "in raise_keyed_error" in rendered
        assert (
            f"RuntimeError: 400 Client Error: Bad Request for url: {KEYED_URL.replace(DUMMY_KEY, REDACTED)}"
            in rendered
        )

    def test_the_carrier_brings_no_exception_chain_of_its_own(self, configured_key) -> None:
        """A chain would let the original exception, key included, be printed again."""
        record = keyed_record()

        redact_log_record(record)

        _, value, _ = record["exception"]
        assert value.__cause__ is None
        assert value.__context__ is None

    def test_the_exception_chain_is_redacted_too(self, configured_key) -> None:
        def _raise_from_keyed_cause(key: str) -> None:
            try:
                raise_keyed_error(key)
            except RuntimeError as cause:
                raise ValueError("history frame is unusable") from cause

        try:
            _raise_from_keyed_cause(DUMMY_KEY)
        except ValueError:
            record = {"message": "failed", "exception": sys.exc_info()}

        redact_log_record(record)

        rendered = render(record)
        assert DUMMY_KEY not in rendered
        assert "The above exception was the direct cause of the following exception:" in rendered
        assert "ValueError: history frame is unusable" in rendered

    def test_a_traceback_without_a_key_is_left_as_it_is(self, configured_key) -> None:
        try:
            raise ValueError("nothing secret here")
        except ValueError:
            original = sys.exc_info()
        record = {"message": "failed", "exception": original}

        redact_log_record(record)

        assert record["exception"] is original
        assert record["message"] == "failed"

    def test_a_failing_redaction_hides_the_text_and_never_raises(self, monkeypatch) -> None:
        """The patcher runs inside every logging call; an error there would break the caller."""
        record = keyed_record()

        def _boom(_text: str) -> str:
            raise RuntimeError("redaction exploded")

        monkeypatch.setattr(log_redaction, "redact", _boom)

        redact_log_record(record)

        assert record["message"] == WITHHELD
        assert DUMMY_KEY not in render(record)

    def test_an_unrenderable_traceback_is_withheld_while_the_message_survives(
        self, monkeypatch
    ) -> None:
        record = keyed_record()

        def _boom(*_args: object) -> list[str]:
            raise TypeError("cannot format this traceback")

        monkeypatch.setattr(log_redaction.traceback, "format_exception", _boom)

        redact_log_record(record)

        # The stdlib formatter is needed again to render what was stored.
        monkeypatch.undo()
        assert record["message"] == "daily history failed"
        assert record["exception"][0] is RedactedTracebackError
        assert DUMMY_KEY not in render(record)


class TestEverySink:
    def test_get_logger_output_loses_the_key(self, log_output, configured_key) -> None:
        app_logging.get_logger(__name__).warning("[alphavantage] request failed: {}", DUMMY_KEY)

        text = log_output.getvalue()
        assert DUMMY_KEY not in text
        assert f"[alphavantage] request failed: {REDACTED}" in text

    def test_a_traceback_loses_the_key_from_the_exception_text(
        self, log_output, configured_key
    ) -> None:
        try:
            raise_keyed_error(DUMMY_KEY)
        except RuntimeError:
            app_logging.get_logger(__name__).exception("daily history failed")

        text = log_output.getvalue()
        assert DUMMY_KEY not in text
        assert "ERROR|tests.unit.utils.test_log_redaction|daily history failed" in text
        assert RedactedTracebackError.__name__ in text
        assert "Traceback (most recent call last):" in text
        assert (
            f"RuntimeError: 400 Client Error: Bad Request for url: {KEYED_URL.replace(DUMMY_KEY, REDACTED)}"
            in text
        )

    def test_the_placeholder_survives_a_colorized_sink(self, configured_key) -> None:
        """The stderr sink colorizes; the placeholder must reach the terminal as written."""
        with sink(format="<level>{message}</level>", colorize=True) as buffer:
            app_logging.get_logger(__name__).warning("apikey={}", DUMMY_KEY)

        assert f"apikey={REDACTED}" in buffer.getvalue()

    def test_stdlib_records_are_redacted_through_the_intercept_handler(
        self, log_output, configured_key
    ) -> None:
        """Third-party libraries and four app modules log through stdlib ``logging``."""
        std_logger = logging.getLogger("some.library")
        handler = app_logging.InterceptHandler()
        std_logger.addHandler(handler)
        std_logger.setLevel(logging.DEBUG)
        std_logger.propagate = False
        try:
            std_logger.warning("[stdlib] url=%s", KEYED_URL)
            try:
                raise_keyed_error(DUMMY_KEY)
            except RuntimeError:
                std_logger.exception("[stdlib] request failed")
        finally:
            std_logger.removeHandler(handler)

        text = log_output.getvalue()
        assert DUMMY_KEY not in text
        assert f"[stdlib] url={KEYED_URL.replace(DUMMY_KEY, REDACTED)}" in text
        assert "[stdlib] request failed" in text
        assert "Traceback (most recent call last):" in text

    def test_a_line_without_a_key_is_written_as_before(self, log_output, configured_key) -> None:
        app_logging.get_logger(__name__).warning("[finnhub] rate limited on /quote")
        try:
            raise ValueError("nothing secret here")
        except ValueError:
            app_logging.get_logger(__name__).exception("leg failed")

        text = log_output.getvalue()
        assert "WARNING|" in text and "[finnhub] rate limited on /quote" in text
        assert RedactedTracebackError.__name__ not in text
        assert "ValueError: nothing secret here" in text


class TestSetupLogging:
    def test_every_sink_refuses_to_print_local_variable_values(self) -> None:
        options = sink_options(diagnose=False)

        assert len(options) == 3
        assert all(option["diagnose"] is False for option in options)

        # Replay the recorded options on real sinks: the traceback still shows
        # the failing line, but not the value of ``api_key`` next to it. The
        # file sinks take Loguru's default format, so only the stderr one has one.
        # The key here is not a configured one, so only the option stands
        # between that value and the log.
        with contextlib.ExitStack() as stack:
            buffers = [
                stack.enter_context(
                    sink(
                        **{
                            key: option[key]
                            for key in ("format", "level", "diagnose")
                            if key in option
                        }
                    )
                )
                for option in options
            ]
            log_provider_failure()

        for buffer in buffers:
            text = buffer.getvalue()
            assert "[probe] provider failed" in text
            assert "RuntimeError: provider unreachable" in text
            assert 'raise RuntimeError("provider unreachable")' in text
            assert VARIABLE_VALUE_MARKER not in text
            assert DUMMY_KEY not in text

    def test_diagnose_on_is_what_prints_variable_values(self) -> None:
        """The control for the test above: the option is what shows or hides the values."""
        options = sink_options(diagnose=True)

        assert options and all(option["diagnose"] is True for option in options)

        with sink(format=options[0]["format"], diagnose=True) as buffer:
            log_provider_failure()

        # The same exception, the same sink, only the option differs: the
        # value of the local variable is printed, right under its name.
        assert f"{VARIABLE_VALUE_MARKER}'{DUMMY_KEY}'" in buffer.getvalue()


class TestKeyedProviders:
    """Alpha Vantage and Finnhub carry their key in the query string."""

    def test_requests_puts_the_keyed_url_in_the_http_error_message(self) -> None:
        """The premise of this class, checked against the installed ``requests``."""
        url = f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={DUMMY_KEY}"

        with pytest.raises(requests.exceptions.HTTPError) as error:
            Response(status=401, reason="Unauthorized", url=url).raise_for_status()

        assert str(error.value) == f"401 Client Error: Unauthorized for url: {url}"

    def test_provider_text_that_repeats_the_key_is_logged_redacted(
        self, log_output, monkeypatch, configured_key
    ) -> None:
        monkeypatch.setattr(fetcher, "_AV_COOLDOWN_UNTIL", 0.0)
        text = f"Thank you for using Alpha Vantage! Our standard API rate limit is 25 requests per day. API key: {DUMMY_KEY}"
        response = Response(payload={"Information": text})
        monkeypatch.setattr(fetcher.requests, "get", lambda *a, **kw: response)

        assert fetcher._alphavantage_get({"function": "TIME_SERIES_DAILY"}) is None

        logged = log_output.getvalue()
        assert (
            "WARNING|" in logged and "[alphavantage] Thank you for using Alpha Vantage!" in logged
        )
        assert f"API key: {DUMMY_KEY}" not in logged
        assert f"API key: {REDACTED}" in logged

    def test_the_keyed_url_in_an_http_error_is_logged_redacted(
        self, log_output, monkeypatch, configured_key
    ) -> None:
        monkeypatch.setattr(fetcher, "_AV_COOLDOWN_UNTIL", 0.0)
        response = Response(status=400, reason="Bad Request", url=KEYED_URL)
        monkeypatch.setattr(fetcher.requests, "get", lambda *a, **kw: response)

        assert fetcher._alphavantage_get({"function": "TIME_SERIES_DAILY"}) is None

        logged = log_output.getvalue()
        assert "WARNING|" in logged and "[alphavantage] request failed: 400 Client Error" in logged
        assert DUMMY_KEY not in logged
        assert f"apikey={REDACTED}" in logged

    def test_the_finnhub_token_in_an_http_error_is_logged_redacted(
        self, log_output, monkeypatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "finnhub_enabled", True)
        monkeypatch.setattr(get_settings(), "finnhub_api_key", DUMMY_KEY)
        url = f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={DUMMY_KEY}"
        response = Response(status=401, reason="Unauthorized", url=url)
        monkeypatch.setattr(fetcher_finnhub.requests, "get", lambda *a, **kw: response)

        assert fetcher_finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        logged = log_output.getvalue()
        assert "WARNING|" in logged and "[finnhub] /quote failed: 401 Client Error" in logged
        assert DUMMY_KEY not in logged
        assert f"token={REDACTED}" in logged


class TestProviderHealthDetail:
    """The snapshot is served by the monitoring API, so its detail is as public as a log."""

    @pytest.fixture(autouse=True)
    def _isolated_counters(self) -> Iterator[None]:
        reset_provider_health()
        yield
        reset_provider_health()

    def test_a_detail_carrying_the_key_is_stored_redacted(self, configured_key) -> None:
        detail = f"HTTPError: 400 Client Error: Bad Request for url: {KEYED_URL}"

        record_provider_outcome("alphavantage-hist", "fail", detail)

        last_error = provider_health_snapshot()["providers"]["alphavantage-hist"]["last_error"]
        assert DUMMY_KEY not in last_error
        assert (
            last_error
            == f"HTTPError: 400 Client Error: Bad Request for url: {KEYED_URL.replace(DUMMY_KEY, REDACTED)}"
        )

    def test_redaction_runs_before_the_length_cap(self, configured_key) -> None:
        """Capping first would leave the first characters of the key in the stored line."""
        detail = "x" * 197 + DUMMY_KEY

        record_provider_outcome("alphavantage-hist", "fail", detail)

        last_error = provider_health_snapshot()["providers"]["alphavantage-hist"]["last_error"]
        assert len(last_error) == 200
        assert last_error == "x" * 197 + REDACTED[:3]

    def test_a_detail_without_a_key_is_stored_as_before(self, configured_key) -> None:
        record_provider_outcome(
            "finnhub-quote", "fail", "HTTPError: 429 Client Error: Too Many Requests"
        )

        last_error = provider_health_snapshot()["providers"]["finnhub-quote"]["last_error"]
        assert last_error == "HTTPError: 429 Client Error: Too Many Requests"


def test_loguru_is_imported_only_by_the_logging_module() -> None:
    """A second entry point would bypass the redaction patcher."""
    offenders: list[str] = []
    for path in sorted((_REPO_ROOT / "app").rglob("*.py")):
        if path == _REPO_ROOT / "app" / "utils" / "logging.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            is_import = isinstance(node, ast.Import) and any(
                alias.name.split(".")[0] == "loguru" for alias in node.names
            )
            is_from = (
                isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "loguru"
            )
            if is_import or is_from:
                offenders.append(f"{path.relative_to(_REPO_ROOT)}:{node.lineno}")

    assert offenders == [], "import Loguru through app.utils.logging only"
