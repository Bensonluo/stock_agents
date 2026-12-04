"""One lock for every AkShare call that runs V8 (``py_mini_racer``).

AkShare decrypts Sina US history (``stock_us_daily``) and signs CNINFO dividend
requests (``stock_dividend_cninfo``) inside a V8 isolate. The bundled V8 is built
``--single-threaded`` and is not safe to enter from two threads at once: workers
that build or use isolates concurrently abort the whole process from native code
(``SIGTRAP`` on macOS, ``SIGSEGV`` on Linux), which no Python ``except`` can catch
(bpcreech/PyMiniRacer issue #100). Each provider call builds its own isolate and
tears it down when the call returns, so the lock has to span the whole call.

Call sites pass the AkShare function itself::

    run_with_js_engine(ak.stock_us_daily, symbol=symbol, adjust="qfq")

``tests/unit/tools/test_js_engine_guard.py`` fails when a V8-backed AkShare call is
added to the application without the guard.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")

# One Sina history call makes two HTTP requests with AkShare's default (10, 60) timeout,
# so even a slow healthy call holds the lock for under 140 seconds. A waiter gives up
# only when at least two such calls are ahead of it or the holder is wedged.
JS_ENGINE_WAIT_SECONDS = 180.0

# Re-entrant: a guarded function may call another guarded one.
_LOCK = threading.RLock()


def run_with_js_engine(fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Call the synchronous ``fn`` while holding the process-wide JS engine lock.

    Raises ``TimeoutError`` when the engine stays busy for ``JS_ENGINE_WAIT_SECONDS``.
    A failure of ``fn`` is re-raised unchanged, with its traceback cut back to this
    function: the traceback is the last reference to the provider frame, and that
    frame owns the V8 isolate. Cutting it here tears the isolate down before the
    lock is released, instead of on whichever thread drops the exception later.
    """
    if not _LOCK.acquire(timeout=JS_ENGINE_WAIT_SECONDS):
        raise TimeoutError(f"JS engine busy: no slot within {JS_ENGINE_WAIT_SECONDS:g}s")
    try:
        return fn(*args, **kwargs)
    except BaseException as exc:
        exc.with_traceback(None)
        raise
    finally:
        _LOCK.release()
