"""Loggers that bring their own handler never pass the intercept handler.

uvicorn configures three loggers with a ``StreamHandler`` of their own and
stops their propagation before it imports the application. Measured with a
dummy key against that configuration, before the fix, both lines reached the
console with the key intact:

* the access line, because the query string is part of the request line;
* ``Exception in ASGI application``, because the traceback repeats the
  exception text, and a ``requests`` error names the full URL.

``setup_logging`` therefore puts a stdlib ``Filter`` on each of these
loggers. It redacts the record in place, which works on Python 3.11 as well,
where a filter's return value can only let a record pass or drop it.
Dummy values only; no network.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import traceback
from pathlib import Path

import pytest

import app.utils.log_redaction as log_redaction
import app.utils.logging as app_logging
from app.config import get_settings
from app.utils.log_redaction import (
    REDACTED,
    WITHHELD,
    RedactedTracebackError,
    redact_stdlib_record,
)
from tests.unit.utils.redaction_support import (
    DUMMY_KEY,
    KEYED_URL,
    UVICORN_LOGGERS,
    logger_state,
    raise_keyed_error,
    sink_standins,
    uvicorn_logging,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]

_REDACTED_URL = KEYED_URL.replace(DUMMY_KEY, REDACTED)

_ANSI_ESCAPE = chr(27)

# Run in a fresh process that is launched the way the server is: uvicorn
# configures logging, then the application is imported.
_INVENTORY_SCRIPT = """
import copy
import json
import logging
import logging.config

from uvicorn import config as uvicorn_config

logging.config.dictConfig(copy.deepcopy(uvicorn_config.LOGGING_CONFIG))

import app.main
from app.utils.logging import RedactingFilter
from tests.unit.utils.redaction_support import skips_root_handler

unguarded = sorted(
    name
    for name, candidate in logging.Logger.manager.loggerDict.items()
    if isinstance(candidate, logging.Logger)
    and skips_root_handler(candidate)
    and not any(isinstance(item, RedactingFilter) for item in candidate.filters)
)
print(json.dumps(unguarded))
"""


@pytest.fixture
def configured_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """One dummy value in the real cached settings; monkeypatch restores the original."""
    monkeypatch.setattr(get_settings(), "alpha_vantage_key", DUMMY_KEY)
    return DUMMY_KEY


class _KeyedUrl:
    """An argument that is no text itself but renders the keyed URL."""

    def __str__(self) -> str:
        return KEYED_URL


def _raise_settings_error() -> None:
    raise ValueError("settings could not be read")


def _record(message: object, args: object, exc_info: tuple | None = None) -> logging.LogRecord:
    return logging.LogRecord("uvicorn", logging.INFO, __file__, 1, message, args, exc_info)


def _traceback_record() -> logging.LogRecord:
    """The record uvicorn's error logger writes for ``Exception in ASGI application``."""
    try:
        raise_keyed_error(DUMMY_KEY)
    except RuntimeError:
        return logging.LogRecord(
            "uvicorn.error",
            logging.ERROR,
            __file__,
            1,
            "Exception in ASGI application",
            None,
            sys.exc_info(),
        )


def _log_access_line(path: str) -> None:
    """The call uvicorn makes for every answered request (``protocols/http/h11_impl.py``)."""
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        path,
        "1.1",
        200,
    )


def _access_output(path: str) -> str:
    """What uvicorn's access handler wrote for ``path``, with uvicorn's own formatter."""
    with uvicorn_logging() as output:
        _log_access_line(path)
    return output["uvicorn.access"].getvalue()


class TestStdlibRecord:
    """``redact_stdlib_record`` on records built by hand."""

    def test_the_message_and_its_text_arguments_are_redacted_in_place(
        self, configured_key: str
    ) -> None:
        record = _record("GET %s", (f"/q?apikey={DUMMY_KEY}",))

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == f"GET /q?apikey={REDACTED}"
        # uvicorn's access formatter takes the line apart again: the
        # arguments must stay arguments, with their count and their order.
        assert record.args == (f"/q?apikey={REDACTED}",)

    def test_non_text_arguments_keep_their_place(self, configured_key: str) -> None:
        args = ("127.0.0.1:5000", f"/q?apikey={DUMMY_KEY}", "1.1", 200)
        record = _record("%s %s %s %d", args)

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == f"127.0.0.1:5000 /q?apikey={REDACTED} 1.1 200"
        assert record.args == ("127.0.0.1:5000", f"/q?apikey={REDACTED}", "1.1", 200)

    def test_mapping_arguments_keep_their_keys(self, configured_key: str) -> None:
        # ``LogRecord`` unwraps a single mapping argument into ``args`` itself.
        record = _record("GET %(path)s", ({"path": f"/q?apikey={DUMMY_KEY}"},))

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == f"GET /q?apikey={REDACTED}"
        assert record.args == {"path": f"/q?apikey={REDACTED}"}

    def test_a_key_rendered_by_a_non_text_argument_is_caught(self, configured_key: str) -> None:
        record = _record("failed: %s", (_KeyedUrl(),))

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == f"failed: {_REDACTED_URL}"
        assert record.args is None

    def test_a_traceback_carrying_the_key_is_replaced_by_its_redacted_text(
        self, configured_key: str
    ) -> None:
        record = _traceback_record()

        assert redact_stdlib_record(record) is True

        assert isinstance(record.exc_info[1], RedactedTracebackError)
        text = logging.Formatter("%(message)s").format(record)
        assert DUMMY_KEY not in text
        assert "Traceback redacted:" in text
        assert f"RuntimeError: 400 Client Error: Bad Request for url: {_REDACTED_URL}" in text

    def test_a_cached_traceback_text_is_not_reused(self, configured_key: str) -> None:
        record = _traceback_record()
        # A formatter that ran earlier leaves the rendered traceback on the record.
        record.exc_text = "".join(traceback.format_exception(*record.exc_info))  # type: ignore[arg-type]
        assert DUMMY_KEY in record.exc_text

        assert redact_stdlib_record(record) is True

        text = logging.Formatter("%(message)s").format(record)
        assert DUMMY_KEY not in text
        assert "Traceback redacted:" in text

    def test_extra_text_attributes_are_redacted(self, configured_key: str) -> None:
        # uvicorn reads ``color_message`` instead of ``msg`` when colors are on.
        record = _record("started %d", (4242,))
        record.color_message = f"started with {DUMMY_KEY}"

        assert redact_stdlib_record(record) is True

        assert record.color_message == f"started with {REDACTED}"

    def test_a_record_without_a_secret_is_left_as_it_is(self, configured_key: str) -> None:
        try:
            raise RuntimeError("provider unreachable")
        except RuntimeError:
            exc_info = sys.exc_info()
        args = ("127.0.0.1:5000", "GET", "/api/health", "1.1", 200)
        message = '%s - "%s %s HTTP/%s" %d'
        record = _record(message, args, exc_info)
        record.color_message = "coloured"

        assert redact_stdlib_record(record) is True

        assert record.msg == message
        assert record.args is args
        assert record.exc_info is exc_info
        assert record.exc_text is None
        assert record.color_message == "coloured"

    def test_unreadable_settings_withhold_the_record(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(log_redaction, "configured_secrets", _raise_settings_error)
        record = _traceback_record()

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == WITHHELD
        assert record.args is None
        assert DUMMY_KEY not in logging.Formatter("%(message)s").format(record)

    def test_an_error_inside_the_filter_withholds_the_record_instead_of_raising(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(log_redaction, "redact", _raise_settings_error)
        record = _traceback_record()

        assert redact_stdlib_record(record) is True

        assert record.getMessage() == WITHHELD
        assert record.args is None
        assert DUMMY_KEY not in logging.Formatter("%(message)s").format(record)


class TestUvicornLoggers:
    """The launch order of this project, with uvicorn's real handlers and formatters."""

    def test_the_access_line_loses_the_key_from_the_query_string(self, configured_key: str) -> None:
        line = _access_output(f"/api/quant/evaluate?apikey={DUMMY_KEY}")

        expected = f'INFO:     127.0.0.1:5000 - "GET /api/quant/evaluate?apikey={REDACTED} HTTP/1.1" 200 OK\n'
        assert line == expected

    def test_an_asgi_traceback_loses_the_key_from_the_exception_text(
        self, configured_key: str
    ) -> None:
        with uvicorn_logging() as output:
            # The call uvicorn makes when the application raises.
            try:
                raise_keyed_error(DUMMY_KEY)
            except RuntimeError:
                logging.getLogger("uvicorn.error").error(
                    "Exception in ASGI application", exc_info=True
                )
        text = output["uvicorn"].getvalue()

        assert DUMMY_KEY not in text
        # The stand-in is printed first, as an exception without a traceback
        # of its own; what follows is the original traceback with the key gone.
        assert text.startswith(
            "ERROR:    Exception in ASGI application\n"
            "app.utils.log_redaction.RedactedTracebackError: Traceback redacted: "
            "a configured secret was removed from the text below.\n"
            "Traceback (most recent call last):\n"
        )
        assert text.rstrip().endswith(
            f"RuntimeError: 400 Client Error: Bad Request for url: {_REDACTED_URL}"
        )

    def test_a_line_without_a_secret_is_written_exactly_as_before(
        self, configured_key: str
    ) -> None:
        with uvicorn_logging() as output:
            _log_access_line("/api/health")
            logging.getLogger("uvicorn.error").info("Started server process [%d]", 4242)

        assert output["uvicorn.access"].getvalue() == (
            'INFO:     127.0.0.1:5000 - "GET /api/health HTTP/1.1" 200 OK\n'
        )
        assert output["uvicorn"].getvalue() == "INFO:     Started server process [4242]\n"

    def test_colored_output_is_redacted_too(self, configured_key: str) -> None:
        with uvicorn_logging(use_colors=True) as output:
            _log_access_line(f"/q?apikey={DUMMY_KEY}")
            # uvicorn's startup messages carry a second, colored message.
            logging.getLogger("uvicorn.error").info(
                "Started server process [%d]",
                4242,
                extra={"color_message": f"started with {DUMMY_KEY} [%d]"},
            )
        line = output["uvicorn.access"].getvalue()
        server = output["uvicorn"].getvalue()

        assert _ANSI_ESCAPE in line and _ANSI_ESCAPE in server
        assert f"/q?apikey={REDACTED}" in line
        assert f"started with {REDACTED} [4242]" in server
        assert DUMMY_KEY not in line + server

    def test_the_filter_survives_uvicorn_configuring_logging_afterwards(
        self, configured_key: str
    ) -> None:
        with uvicorn_logging(uvicorn_configures_first=False) as output:
            _log_access_line(f"/q?apikey={DUMMY_KEY}")
        line = output["uvicorn.access"].getvalue()

        assert DUMMY_KEY not in line
        assert f"/q?apikey={REDACTED}" in line

    def test_setup_logging_adds_one_filter_per_logger_and_touches_nothing_else(self) -> None:
        with uvicorn_logging():
            before = {name: logger_state(logging.getLogger(name)) for name in UVICORN_LOGGERS}
            assert all(
                [type(item) for item in state.filters] == [app_logging.RedactingFilter]
                for state in before.values()
            )

            with sink_standins():
                app_logging.setup_logging()

            after = {name: logger_state(logging.getLogger(name)) for name in UVICORN_LOGGERS}

        assert after == before


class TestLoggerInventory:
    def test_every_logger_that_skips_the_root_handler_carries_the_filter(
        self, tmp_path: Path
    ) -> None:
        """A library that brings its own handler is noticed here."""
        result = subprocess.run(
            [sys.executable, "-c", _INVENTORY_SCRIPT],
            cwd=tmp_path,
            env={**os.environ, "PYTHONPATH": str(_REPO_ROOT)},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        assert result.returncode == 0, result.stderr[-2000:]
        assert json.loads(result.stdout.splitlines()[-1]) == []
