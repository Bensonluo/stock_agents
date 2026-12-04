"""Keep configured secrets out of whatever the application writes down.

Four things put an API key into a log line (all measured with a dummy key
against the real sinks before this module existed):

* Provider text repeats the key. Alpha Vantage answers a rate-limited request
  with an ``Information`` message that echoes the caller's key, and the
  fetcher logged that text verbatim.
* ``requests`` puts the full URL into the message of the ``HTTPError`` that
  ``raise_for_status()`` raises (urllib3 does the same in ``MaxRetryError``),
  and Alpha Vantage and Finnhub carry their key in the query string.
* Loguru's ``diagnose`` option prints the value of every local variable of a
  traceback frame, so a frame holding a key printed it as well. That one is
  closed by ``Settings.log_diagnose`` defaulting to off, not here.
* A logger that brings its own handler never passes the intercept handler.
  uvicorn writes its access line (query string included) and its ``Exception
  in ASGI application`` traceback through handlers of its own.

``app/utils/logging.py`` is the only module that talks to Loguru. It routes
every record through ``redact_log_record`` before any sink formats it,
application log lines and stdlib records intercepted from third-party
libraries alike, and it puts ``redact_stdlib_record`` on the loggers that
have a handler of their own. ``record_provider_outcome`` runs the detail it
stores through ``redact``, because the monitoring API serves that snapshot.

A secret is the value of a ``str`` settings field whose name ends in one of
``SECRET_FIELD_SUFFIXES`` and that is at least ``MIN_SECRET_LENGTH``
characters long, so placeholders such as ``demo`` never garble ordinary
lines. Credentials embedded in a DSN (``database_url``) are not covered.
"""

from __future__ import annotations

import logging
import traceback
from typing import Any, NamedTuple

from app.config import Settings, get_settings

REDACTED = "<redacted>"

# Shown instead of the text when the secrets cannot be determined or removed.
WITHHELD = "<withheld: secret redaction failed>"

SECRET_FIELD_SUFFIXES = ("_key", "_token", "_secret", "_password")

# Below this length a value is a placeholder ("demo", "test"), not a key.
MIN_SECRET_LENGTH = 8

_HEADER = "Traceback redacted: a configured secret was removed from the text below.\n"

_SECRET_FIELDS = tuple(
    name for name in Settings.model_fields if name.endswith(SECRET_FIELD_SUFFIXES)
)


def secret_field_names() -> tuple[str, ...]:
    """Settings fields whose values are treated as secrets, matched by name suffix."""
    return _SECRET_FIELDS


def configured_secrets() -> tuple[str, ...]:
    """The configured secret values, longest first.

    The settings are read on every call, so a key set or rotated after import
    is covered. Raises whatever reading the settings raises; callers decide.
    """
    settings = get_settings()
    values = {
        value
        for name in _SECRET_FIELDS
        if isinstance(value := getattr(settings, name, None), str)
        and len(value) >= MIN_SECRET_LENGTH
    }
    return tuple(sorted(values, key=len, reverse=True))


def redact(text: str) -> str:
    """``text`` with every configured secret replaced by ``REDACTED``.

    Never raises. When the secrets cannot be read, the text is withheld rather
    than passed through unexamined.
    """
    try:
        secrets = configured_secrets()
    except Exception:
        return WITHHELD
    for secret in secrets:
        if secret in text:
            text = text.replace(secret, REDACTED)
    return text


class RedactedTracebackError(Exception):
    """Stands in for an exception whose rendered traceback carried a secret.

    The argument is the already-rendered traceback with the secrets removed.
    There is no traceback object behind it and no ``__cause__``/``__context__``
    chain, so nothing of the original exception can be printed again.
    """

    def __init__(self, rendered: str) -> None:
        super().__init__(rendered)
        self.__cause__ = None
        self.__suppress_context__ = True


class _StandIn(NamedTuple):
    """Same ``(type, value, traceback)`` shape as the exception Loguru stores in a record."""

    type: type[BaseException]
    value: BaseException
    traceback: None


def _stand_in(rendered: str) -> _StandIn:
    return _StandIn(RedactedTracebackError, RedactedTracebackError(rendered), None)


def _redacted_exception(exception: Any) -> Any:
    """The record's exception, or a stand-in once its rendered text contained a secret.

    ``exception`` is Loguru's ``(type, value, traceback)`` triple or ``None``.
    A traceback that needs no redaction is returned untouched, so the normal
    Loguru formatting (backtrace extension included) still applies to it.
    """
    if not exception:
        return exception
    rendered = "".join(traceback.format_exception(*exception))
    redacted = redact(rendered)
    if redacted == rendered:
        return exception
    return _stand_in(_HEADER + redacted)


def redact_log_record(record: dict[str, Any]) -> None:
    """Loguru patcher: remove configured secrets from the record, in place.

    Runs once per record, after the message is formatted and before any sink
    sees it. It must never raise: a patcher error would surface inside the
    logging call of the application. A part that cannot be redacted is
    withheld instead of passed through.
    """
    try:
        record["message"] = redact(record["message"])
    except Exception:
        record["message"] = WITHHELD
    try:
        record["exception"] = _redacted_exception(record["exception"])
    except Exception:
        record["exception"] = _stand_in(WITHHELD)


def _redacted_args(args: Any) -> Any:
    """``args`` with their text redacted, in the shape a formatter expects.

    The input is returned itself when nothing in it changed.
    """
    if isinstance(args, tuple):
        redacted = tuple(redact(value) if isinstance(value, str) else value for value in args)
        return args if redacted == args else redacted
    if isinstance(args, dict):
        redacted = {
            key: redact(value) if isinstance(value, str) else value for key, value in args.items()
        }
        return args if redacted == args else redacted
    return args


def _withhold_stdlib_record(record: logging.LogRecord) -> bool:
    """Fail closed: what could not be examined is replaced, never passed on."""
    for name, value in list(record.__dict__.items()):
        if isinstance(value, str):
            setattr(record, name, WITHHELD)
    record.msg = WITHHELD
    record.args = None
    if record.exc_info:
        record.exc_info = _stand_in(WITHHELD)
    record.exc_text = None
    return True


def redact_stdlib_record(record: logging.LogRecord) -> bool:
    """``logging`` filter: remove configured secrets from ``record``, in place.

    For records that never reach the intercept handler because their logger
    has a handler of its own, uvicorn's access and error loggers being the
    measured case. A record is changed, never replaced: that is the one thing
    every supported Python version lets a filter do. Three parts are examined.

    * Every text attribute: the format string, extras a formatter may read
      instead (uvicorn's ``color_message``), a traceback text an earlier
      handler cached on the record.
    * The arguments, one by one, so a formatter that takes them apart again
      (uvicorn's access formatter) still finds them; then the assembled
      message, which catches a key that an argument's ``__str__`` adds.
    * The exception, replaced by its redacted text when it carried a secret.

    Always returns ``True``, so no record is dropped, and never raises,
    because it runs inside a logging call of the server. A part that cannot
    be examined withholds the whole record.
    """
    try:
        for name, value in list(record.__dict__.items()):
            if isinstance(value, str):
                setattr(record, name, redact(value))
        record.args = _redacted_args(record.args)
        message = record.getMessage()
        if redact(message) != message:
            record.msg, record.args = redact(message), None
        if record.exc_info:
            redacted = _redacted_exception(record.exc_info)
            if redacted is not record.exc_info:
                record.exc_info = redacted
                record.exc_text = None
    except Exception:
        return _withhold_stdlib_record(record)
    return True
