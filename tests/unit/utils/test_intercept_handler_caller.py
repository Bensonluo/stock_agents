"""A record intercepted from ``logging`` names the frame that logged it.

Every sink ``setup_logging`` adds prints ``name:function:line``. For a
record logged through the standard ``logging`` module, all three were
wrong, and identical for every record: ``logging:callHandlers:<line>``
(measured on Python 3.11, 3.12 and 3.14 with Loguru 0.8.0). The
application modules that log through ``logging`` (the history route, the
storage, the quant corporate-action and fundamentals fetchers) had their
lines without a location, and so had any library.

The cause was the frame walk in ``InterceptHandler.emit``. It started from
``logging.currentframe()``, which is the frame of ``emit`` itself, and
stepped up for as long as that frame lay in the ``logging`` package, which
it never did. The walk under test is the one in the Loguru documentation:
the first step is always taken, then it continues for as long as the frame
lies in ``logging``.

The fixture puts the intercept handler on the library logger and stops its
propagation. It could sit on the root logger, where the records of every
logger without a handler of its own end up, but any test process that
imported ``app.main`` carries the handler of the real ``setup_logging``
there, and a record would be intercepted twice. ``setup_logging`` as the
server runs it is exercised by one test in a process of its own. No network.
"""

from __future__ import annotations

import functools
import io
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import app.utils.logging as app_logging
from tests.unit.utils.redaction_support import sink, sink_options

_REPO_ROOT = Path(__file__).resolve().parents[3]

_CALLER_FORMAT = "{level}|{name}:{function}:{line}|{message}"

_TRACEBACK_FORMAT = _CALLER_FORMAT + "\n{exception}"

_TRACEBACK_HEAD = "Traceback (most recent call last):\n"

# The logger of a library: no handler of its own, so its records reach the root.
_LIBRARY_LOGGER = "third_party.library"

_METHODS = (
    ("debug", "DEBUG"),
    ("info", "INFO"),
    ("warning", "WARNING"),
    ("error", "ERROR"),
    ("critical", "CRITICAL"),
    ("log", "CRITICAL"),
)

# The server's launch order, in a process of its own: the real
# ``setup_logging``, then one record of a logger without a handler of its own.
# It prints what the sink received, then the location the record was made from.
_SERVER_SCRIPT = f"""
import io
import logging
import sys
from unittest.mock import patch

from loguru import logger as loguru_logger

import app.utils.logging as app_logging

# The three sinks write to the console and to files: keep them out.
with (
    patch.object(loguru_logger.__class__, "add", lambda *args, **kwargs: 0),
    patch.object(loguru_logger.__class__, "remove", lambda *args, **kwargs: None),
):
    app_logging.setup_logging()

buffer = io.StringIO()
loguru_logger.add(buffer, format={ _CALLER_FORMAT!r }, level="DEBUG", colorize=False, diagnose=False)
line = sys._getframe().f_lineno + 1
logging.getLogger({_LIBRARY_LOGGER!r}).warning("from a library")
print(buffer.getvalue(), end="")
print(f"__main__:<module>:{{line}}")
"""


@pytest.fixture
def intercepted() -> Iterator[io.StringIO]:
    """A Loguru sink in memory, and the intercept handler on the library logger, for a block.

    The handler sits on the library logger itself and propagation is stopped,
    so a record is offered to exactly one intercept handler. On the root
    logger it would meet a second one in any test process that imported
    ``app.main``: ``setup_logging`` runs at import and leaves its handler
    there. The frames between ``emit`` and the call are the same either way.
    The library logger gets a level of its own, so the test does not depend
    on the level it would inherit from the root logger.
    """
    logger = logging.getLogger(_LIBRARY_LOGGER)
    handler = app_logging.InterceptHandler()
    saved = (logger.propagate, logger.level)
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    try:
        with sink(format=_CALLER_FORMAT, diagnose=False) as buffer:
            yield buffer
    finally:
        logger.removeHandler(handler)
        logger.propagate, _ = saved
        logger.setLevel(saved[1])


def _bound(logger: logging.Logger, method: str) -> Callable[[str], None]:
    """The logger's ``method``, reduced to taking one message.

    ``functools.partial`` adds no Python frame, so the test function stays
    the frame that calls into ``logging``.
    """
    if method == "log":
        return functools.partial(logger.log, logging.CRITICAL)
    return getattr(logger, method)


def _where(line: int) -> str:
    """``name:function:line`` of the test function that asks, which is this one's caller."""
    caller = sys._getframe(1)
    return f"{caller.f_globals['__name__']}:{caller.f_code.co_name}:{line}"


def _log_both_ways(message: str) -> tuple[int, int]:
    """Log through ``logging`` (intercepted) and through Loguru directly.

    Returns the two lines the calls were made from, the intercepted one first.
    """
    intercepted_line = sys._getframe().f_lineno + 1
    logging.getLogger(_LIBRARY_LOGGER).warning(message)
    direct_line = sys._getframe().f_lineno + 1
    app_logging.get_logger(__name__).warning(message)
    return intercepted_line, direct_line


class TestCaller:
    @pytest.mark.parametrize(("method", "level"), _METHODS)
    def test_a_direct_call_names_the_line_it_was_made_from(
        self, intercepted, method, level
    ) -> None:
        line = sys._getframe().f_lineno + 1
        _bound(logging.getLogger(_LIBRARY_LOGGER), method)("direct call")

        assert intercepted.getvalue() == f"{level}|{_where(line)}|direct call\n"

    def test_an_exception_call_names_the_line_and_keeps_the_traceback(self, intercepted) -> None:
        """``exception`` passes through ``error`` first: one more frame inside ``logging``."""
        logger = logging.getLogger(_LIBRARY_LOGGER)
        with sink(format=_TRACEBACK_FORMAT, diagnose=False) as with_traceback:
            try:
                raise RuntimeError("nothing secret here")
            except RuntimeError:
                line = sys._getframe().f_lineno + 1
                logger.exception("leg failed")

        text = with_traceback.getvalue()
        assert text.startswith(f"ERROR|{_where(line)}|leg failed\n{_TRACEBACK_HEAD}")
        assert text.rstrip().endswith("RuntimeError: nothing secret here")

    def test_the_two_routes_name_the_same_frame(self, intercepted) -> None:
        """The one that logged: here the helper, not the test that called the helper."""
        intercepted_line, direct_line = _log_both_ways("both routes")

        function = f"{__name__}:{_log_both_ways.__name__}"
        assert intercepted.getvalue() == (
            f"WARNING|{function}:{intercepted_line}|both routes\n"
            f"WARNING|{function}:{direct_line}|both routes\n"
        )

    def test_a_level_without_a_name_names_the_line_too(self, intercepted) -> None:
        """A level of neither module: the handler passes its number on to Loguru."""
        line = sys._getframe().f_lineno + 1
        logging.getLogger(_LIBRARY_LOGGER).log(23, "unregistered level")

        assert intercepted.getvalue() == f"Level 23|{_where(line)}|unregistered level\n"

    def test_the_console_format_prints_the_caller_of_an_intercepted_record(
        self, intercepted
    ) -> None:
        console = sink_options(diagnose=False)[0]
        with sink(format=console["format"], diagnose=False) as seen_by_the_operator:
            line = sys._getframe().f_lineno + 1
            logging.getLogger(_LIBRARY_LOGGER).warning("from a library")

        assert _where(line) in seen_by_the_operator.getvalue()


def test_setup_logging_intercepts_the_records_of_a_library(tmp_path: Path) -> None:
    """``setup_logging`` as the server runs it: the record reaches Loguru, with its location."""
    result = subprocess.run(
        [sys.executable, "-c", _SERVER_SCRIPT],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(_REPO_ROOT)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    logged, location = result.stdout.splitlines()
    assert logged == f"WARNING|{location}|from a library"
