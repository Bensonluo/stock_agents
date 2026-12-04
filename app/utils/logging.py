"""Logging configuration for the application."""

import inspect
import logging
import sys
from typing import Any

from loguru import logger as loguru_logger

from app.config import settings
from app.utils.log_redaction import redact_log_record, redact_stdlib_record

# The only logger the application and the stdlib interceptor write through. Its
# patcher removes configured secrets from a record before any sink formats it;
# the sinks themselves are added to the shared core in ``setup_logging``.
_GUARDED_LOGGER = loguru_logger.patch(redact_log_record)

# uvicorn installs a handler of its own on these loggers and stops their
# propagation, so their records (the access line with its query string, the
# "Exception in ASGI application" traceback) never reach the intercept
# handler. The filter goes on each logger, not only on ``uvicorn``: a logger's
# filter is not consulted for records logged through its descendants.
_LOGGERS_WITH_OWN_HANDLERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class InterceptHandler(logging.Handler):
    """Intercept standard logging messages and redirect to Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        """Emit a log record to Loguru."""
        # Get corresponding Loguru level if it exists
        try:
            level = loguru_logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # Find the frame that logged the message: start at this one and step
        # up for as long as the frame lies in the ``logging`` package. The
        # first step is always taken; ``logging.currentframe()`` is the frame
        # of ``emit`` itself, so a walk that starts there never leaves it.
        frame, depth = inspect.currentframe(), 0
        while frame and (depth == 0 or frame.f_code.co_filename == logging.__file__):
            frame = frame.f_back
            depth += 1

        _GUARDED_LOGGER.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


class RedactingFilter(logging.Filter):
    """Remove configured secrets from a record that bypasses the intercept handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact ``record`` in place; the record is always passed on."""
        return redact_stdlib_record(record)


def _guard_loggers_with_own_handlers() -> None:
    """Put one ``RedactingFilter`` on each logger that has a handler of its own.

    Safe to call before or after uvicorn configured logging: configuring a
    logger replaces its handlers, never the filters already on it.
    """
    for name in _LOGGERS_WITH_OWN_HANDLERS:
        candidate = logging.getLogger(name)
        if not any(isinstance(existing, RedactingFilter) for existing in candidate.filters):
            candidate.addFilter(RedactingFilter())


def setup_logging() -> None:
    """Configure logging for the application.

    ``diagnose`` is passed on purpose. Loguru defaults it to ``True``, which
    prints the value of every local variable of a traceback frame, API keys
    included; ``LOG_DIAGNOSE`` turns it back on for local debugging.
    """
    # Remove default handler
    loguru_logger.remove()

    # Add console handler with format
    loguru_logger.add(
        sys.stderr,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        level=settings.log_level,
        colorize=True,
        diagnose=settings.log_diagnose,
    )

    # Add file handler for persistent logs
    loguru_logger.add(
        "logs/app.log",
        rotation="500 MB",
        retention="10 days",
        compression="zip",
        level=settings.log_level,
        diagnose=settings.log_diagnose,
    )

    # Add error file handler
    loguru_logger.add(
        "logs/error.log",
        rotation="100 MB",
        retention="30 days",
        compression="zip",
        level="ERROR",
        diagnose=settings.log_diagnose,
    )

    # Intercept standard logging
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

    # Loggers whose records the intercept handler never sees
    _guard_loggers_with_own_handlers()


def get_logger(name: str) -> Any:
    """Get a logger instance with the given name."""
    return _GUARDED_LOGGER.bind(name=name)
