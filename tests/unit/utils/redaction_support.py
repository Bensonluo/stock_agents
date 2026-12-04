"""Helpers shared by the log-redaction test modules. Not a test module itself.

Dummy values only: nothing here reaches the network or a configured key.
"""

from __future__ import annotations

import contextlib
import copy
import io
import logging
import logging.config
import sys
import traceback
from collections.abc import Iterator
from typing import NamedTuple
from unittest.mock import patch

import requests
from loguru import logger as loguru_logger
from uvicorn import config as uvicorn_config

import app.utils.logging as app_logging

# Long enough to count as a secret, shaped unlike any real key format.
DUMMY_KEY = "dummy-key-0123456789abcdef"
OTHER_KEY = "dummy-finnhub-7f3a9c2e1b8"

KEYED_URL = f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&apikey={DUMMY_KEY}"

# Loguru prints this arrow in front of each local variable value it shows.
# It draws it for sinks that declare a UTF-8 encoding (stderr, the log
# files) and falls back to "-> " otherwise.
VARIABLE_VALUE_MARKER = "\u2514 "

SINK_FORMAT = "{level}|{name}|{message}\n{exception}"

# uvicorn gives these loggers a handler of their own and stops propagation.
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class Utf8Buffer(io.StringIO):
    """A memory sink that Loguru formats like stderr and the log files."""

    encoding = "utf-8"


class LoggerState(NamedTuple):
    """What a test may change about a process-wide logger, to put back afterwards."""

    handlers: list[logging.Handler]
    filters: list[logging.Filter]
    propagate: bool
    level: int
    disabled: bool


@contextlib.contextmanager
def sink(**options: object) -> Iterator[io.StringIO]:
    """A real Loguru sink for the duration of the block, writing to memory."""
    buffer = Utf8Buffer()
    options.setdefault("format", SINK_FORMAT)
    options.setdefault("level", "DEBUG")
    options.setdefault("colorize", False)
    handle = loguru_logger.add(buffer, **options)  # type: ignore[arg-type]
    try:
        yield buffer
    finally:
        loguru_logger.remove(handle)


@contextlib.contextmanager
def sink_standins(recorded: list[dict] | None = None) -> Iterator[None]:
    """Stand-ins for the sink calls of ``setup_logging``: nothing is added or removed.

    With ``recorded``, the keyword arguments of every sink ``setup_logging``
    would add go into that list. The stand-ins live only for the block, and
    ``sink_options`` hands out the recorded arguments as a tuple. A stand-in
    that stayed installed while its list was being iterated kept appending to
    it, and one failing test turned into a loop that consumed memory until
    the process was killed.
    """

    def stand_in(*args: object, **options: dict) -> int:
        if recorded is not None:
            recorded.append(options)
        return 0

    with (
        patch.object(loguru_logger.__class__, "add", stand_in),
        patch.object(loguru_logger.__class__, "remove", lambda *args, **kw: None),
        patch.object(app_logging.logging, "basicConfig", lambda *args, **kw: None),
    ):
        yield


@contextlib.contextmanager
def fake_logging_setup(recorded: list[dict] | None = None) -> Iterator[None]:
    """``setup_logging`` without a trace in process-wide logging state.

    On top of the sink stand-ins, the filters ``setup_logging`` puts on the
    uvicorn loggers are removed again on exit. Use it for a ``setup_logging``
    call whose effect on these loggers is not what the test is about.
    """
    saved = [list(logging.getLogger(name).filters) for name in UVICORN_LOGGERS]
    try:
        with sink_standins(recorded):
            yield
    finally:
        for name, filters in zip(UVICORN_LOGGERS, saved, strict=True):
            logging.getLogger(name).filters[:] = filters


def sink_options(*, diagnose: bool) -> tuple[dict, ...]:
    """Keyword arguments ``setup_logging`` passes to each sink, without adding any sink."""
    recorded: list[dict] = []
    with patch.object(app_logging.settings, "log_diagnose", diagnose), fake_logging_setup(recorded):
        app_logging.setup_logging()

    return tuple(recorded)


def logger_state(logger: logging.Logger) -> LoggerState:
    """Read everything a test may change about ``logger``."""
    return LoggerState(
        handlers=list(logger.handlers),
        filters=list(logger.filters),
        propagate=logger.propagate,
        level=logger.level,
        disabled=logger.disabled,
    )


def restore_logger(logger: logging.Logger, state: LoggerState) -> None:
    """Put back what ``logger_state`` read."""
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    for handler in state.handlers:
        logger.addHandler(handler)
    logger.filters[:] = state.filters
    logger.propagate = state.propagate
    logger.setLevel(state.level)
    logger.disabled = state.disabled


def skips_root_handler(logger: logging.Logger) -> bool:
    """True when a record of ``logger`` is offered to a handler other than the root's.

    Either a logger on the way has a handler of its own, or propagation stops
    before the root, where the intercept handler sits.
    """
    candidate = logger
    while candidate.parent is not None:
        if any(not isinstance(handler, logging.NullHandler) for handler in candidate.handlers):
            return True
        if not candidate.propagate:
            return True
        candidate = candidate.parent
    return False


@contextlib.contextmanager
def uvicorn_logging(
    *, uvicorn_configures_first: bool = True, use_colors: bool = False
) -> Iterator[dict[str, io.StringIO]]:
    """uvicorn's own handlers and formatters, writing to memory instead of the console.

    ``uvicorn_configures_first`` is the launch order of this project: uvicorn
    configures logging in ``Config.__init__`` and imports the application
    afterwards, so ``setup_logging`` always runs second. The block yields what
    each logger wrote, keyed by logger name. Everything it changed about the
    three uvicorn loggers is put back on exit.
    """
    saved = [(name, logger_state(logging.getLogger(name))) for name in UVICORN_LOGGERS]
    config = copy.deepcopy(uvicorn_config.LOGGING_CONFIG)
    for formatter in ("default", "access"):
        config["formatters"][formatter]["use_colors"] = use_colors
    streams: list[tuple[logging.StreamHandler, object]] = []
    try:
        if uvicorn_configures_first:
            logging.config.dictConfig(config)
        with sink_standins():
            app_logging.setup_logging()
        if not uvicorn_configures_first:
            logging.config.dictConfig(config)
        outputs: dict[str, io.StringIO] = {}
        for name in UVICORN_LOGGERS:
            for handler in logging.getLogger(name).handlers:
                if type(handler) is logging.StreamHandler:
                    streams.append((handler, handler.stream))
                    handler.stream = outputs.setdefault(name, io.StringIO())
        yield outputs
    finally:
        for handler, stream in streams:
            handler.stream = stream
        for name, state in saved:
            restore_logger(logging.getLogger(name), state)


class Response(requests.Response):
    """A real ``requests.Response`` whose status, URL and JSON body are given."""

    def __init__(
        self,
        *,
        status: int = 200,
        reason: str = "OK",
        url: str = "",
        payload: dict | None = None,
    ) -> None:
        super().__init__()
        self.status_code = status
        self.reason = reason
        self.url = url
        self._payload = payload

    def json(self, **kwargs: object) -> dict:
        return self._payload or {}


def raise_keyed_error(key: str) -> None:
    """Fail the way ``requests`` does: the message carries the full URL, key included."""
    url = f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&apikey={key}"
    raise RuntimeError(f"400 Client Error: Bad Request for url: {url}")


def raise_with_key_in_a_local(key: str) -> None:
    api_key = key  # noqa: F841 - the scenario needs the value in a local variable
    raise RuntimeError("provider unreachable")


def keyed_record() -> dict:
    """A Loguru-shaped record built from a real exception, as Loguru builds it in ``_log``."""
    try:
        raise_keyed_error(DUMMY_KEY)
    except RuntimeError:
        exception = sys.exc_info()
    return {"message": "daily history failed", "exception": exception}


def render(record: dict) -> str:
    return "".join(traceback.format_exception(*record["exception"]))


def log_provider_failure() -> None:
    """Log a traceback whose frame holds the key in a local variable and nothing else."""
    try:
        raise_with_key_in_a_local(DUMMY_KEY)
    except RuntimeError:
        app_logging.get_logger(__name__).exception("[probe] provider failed")
