"""Provider-level back-off for the data chain's fetcher legs.

A provider that rate-limits or drops connections fails every symbol the same
way, and each extra attempt prolongs the block: the AKShare FAQ advises
against calling East Money's quote endpoints during a limit because it
extends the wait, and yfinance raises one rate-limit class for every symbol.
A leg that keeps trying pays the failed attempt for each symbol of a load (a
CSI 300 load measured on 2026-12-05 made 299 failing Yahoo calls before
Tencent served the bars) and slows its own recovery. This module pauses such
a leg.

State machine, one entry per provider name:

- closed: attempts pass. ``failure_threshold`` consecutive provider-level
  failures pause the leg.
- paused: attempts are skipped and counted until ``cooldown_seconds`` pass.
  A failure reported meanwhile belongs to the wave that tripped the leg and
  is counted, nothing more; a success means the provider answered and
  reopens the leg.
- probing: exactly one attempt is let through. A provider-level failure
  pauses the leg for twice the previous pause, up to
  ``max_cooldown_seconds``; any other result means the provider answered and
  reopens the leg. A probe that never reports (its caller was cancelled) is
  replaced once the pause length has passed again.

A path may ask twice for one attempt: where it starts, to leave a held leg
out, and at the choke point where it makes its request. The entry asks with
the default and may start the probe; the choke point asks with
``probe=False``, which follows the pause and never takes the probe.

Failure kinds come from the exception's class names, the convention of
``app.resilience.retry``, so neither yfinance nor akshare is imported here:

- provider: a rate-limit class (yfinance's ``YFRateLimitError``, akshare's
  ``RateLimitError`` and ``Push2RateLimitError``), a connection-level class (a
  dropped, refused or timed-out connection) or an HTTP 429 / 5xx status.
- symbol: anything else, which says nothing about the provider's health.

The shape follows the circuit-breaker pattern's half-open state: a limited
trial request, the timer restarted on failure, and an increasing time-out.

The state is in-process and resets on restart. ``provider_health`` keeps the
call counters; this module keeps the pause state and the skip totals and
serves them through ``provider_backoff_snapshot``. Nothing here may change a
data path's outcome: bookkeeping that fails leaves the leg open, exactly as
it was before this module existed.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from time import monotonic
from typing import Any

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

PROVIDER_FAILURE = "provider"
SYMBOL_FAILURE = "symbol"
VALID_RESULTS = frozenset({"ok", PROVIDER_FAILURE, SYMBOL_FAILURE})

# What a fetcher leg records in provider health for an attempt it did not make.
SKIPPED_DETAIL = "skipped: leg paused by provider back-off"

_CLOSED = "closed"
_PAUSED = "paused"
_PROBING = "probing"

# Matched against every class name in the exception's MRO.
RATE_LIMIT_NAMES = frozenset({"YFRateLimitError", "RateLimitError", "Push2RateLimitError"})
# requests' ConnectionError family, the builtin ConnectionError family (a reset,
# a refused or aborted connection, http.client.RemoteDisconnected), the builtin
# TimeoutError (socket.timeout is an alias), requests' Timeout family, and a
# body that stopped mid-stream.
CONNECTION_NAMES = frozenset({"ConnectionError", "TimeoutError", "Timeout", "ChunkedEncodingError"})

DEFAULT_FAILURE_THRESHOLD = 3
DEFAULT_COOLDOWN_SECONDS = 300.0
DEFAULT_MAX_COOLDOWN_SECONDS = 1800.0

# (log level, message) of a state change that deserves one line.
_Transition = tuple[str, str]


@dataclass(frozen=True)
class BackoffConfig:
    """The knobs, asked for on every call so that a Settings change applies at once."""

    enabled: bool = True
    failure_threshold: int = DEFAULT_FAILURE_THRESHOLD
    cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS
    max_cooldown_seconds: float = DEFAULT_MAX_COOLDOWN_SECONDS

    @classmethod
    def from_settings(cls, settings: Any) -> BackoffConfig:
        """Read the knobs from a Settings object.

        A value that is not a finite number falls back to its default; one
        outside its range is pulled back to the nearest usable value (a
        threshold of at least 1, a cooldown of at least 1 second).
        """
        threshold = _number(
            getattr(settings, "provider_backoff_failure_threshold", None),
            DEFAULT_FAILURE_THRESHOLD,
        )
        cooldown = max(
            1.0,
            _number(
                getattr(settings, "provider_backoff_cooldown_seconds", None),
                DEFAULT_COOLDOWN_SECONDS,
            ),
        )
        cap = max(
            cooldown,
            _number(
                getattr(settings, "provider_backoff_max_cooldown_seconds", None),
                DEFAULT_MAX_COOLDOWN_SECONDS,
            ),
        )
        return cls(
            enabled=bool(getattr(settings, "provider_backoff_enabled", True)),
            failure_threshold=max(1, round(threshold)),
            cooldown_seconds=cooldown,
            max_cooldown_seconds=cap,
        )


def _number(value: Any, default: float) -> float:
    """``value`` as a finite number, else ``default``."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


@dataclass(frozen=True)
class _LegState:
    """One leg. The all-default instance is a leg with no history at all."""

    status: str = _CLOSED
    consecutive_failures: int = 0
    escalations: int = 0
    cooldown_seconds: float = 0.0
    paused_until: float = 0.0  # monotonic deadline of the pause in force
    paused_wall_at: str | None = None  # the same deadline as wall-clock time
    probe_started_at: float = 0.0  # monotonic start of the probe in flight
    skipped: int = 0  # attempts skipped since process start


def classify_failure(error: BaseException) -> str:
    """Name the kind of ``error``: ``PROVIDER_FAILURE`` or ``SYMBOL_FAILURE``."""
    names = {klass.__name__ for klass in type(error).__mro__}
    if names & RATE_LIMIT_NAMES or names & CONNECTION_NAMES:
        return PROVIDER_FAILURE
    status = _status_code(error)
    if status == 429 or (status is not None and status >= 500):
        return PROVIDER_FAILURE
    return SYMBOL_FAILURE


def _status_code(error: BaseException) -> int | None:
    """The HTTP status ``error`` carries, if any; reading it must not raise."""
    try:
        status = getattr(getattr(error, "response", None), "status_code", None)
    except Exception:  # noqa: BLE001 - an odd exception object is not a provider failure
        return None
    return status if isinstance(status, int) else None


class ProviderBackoff:
    """Pause state of the fetcher legs, one entry per provider name.

    ``config`` is asked on every call; ``clock`` is injectable. Every change
    runs under one lock because the fetcher's sync legs execute inside
    ``asyncio.to_thread`` workers: concurrent calls are the production shape.
    """

    def __init__(
        self,
        config: Callable[[], BackoffConfig] | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._config = config or _settings_config
        self._clock = clock
        self._lock = threading.Lock()
        self._legs: dict[str, _LegState] = {}

    def try_acquire(self, provider: str, *, probe: bool = True) -> bool:
        """True when the caller may attempt the provider now.

        ``probe=False`` is the look inside an attempt whose entry already
        asked with the default: it obeys a pause, and counts the request it
        keeps from being made as a skipped attempt, but never takes the one
        probe away from the entry that was let through.
        """
        with self._lock:
            admitted, probe_started = self._admit_locked(provider, probe)
        if probe_started:
            logger.info(f"[provider-backoff] {provider} pause over, letting one probe through")
        return admitted

    def note_result(self, provider: str, kind: str) -> None:
        """Record how an attempt ended: ``ok`` or a failure kind.

        An unknown kind or an empty name changes nothing.
        """
        if not provider or kind not in VALID_RESULTS:
            return
        config = self._config()
        if not config.enabled:
            return
        with self._lock:
            leg = self._legs.get(provider, _LegState())
            updated, transition = _next_state(leg, kind, config, self._clock())
            self._store(provider, updated)
        if transition is not None:
            _log_transition(provider, transition)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """A copy of every leg worth reporting; the caller may change it freely.

        A leg is worth reporting while it is paused or probing, and afterwards
        for as long as it has skipped attempts. A closed leg that is still
        counting toward the threshold is kept, but not reported.
        """
        with self._lock:
            reported = {name: leg for name, leg in self._legs.items() if _worth_reporting(leg)}
            return {name: _row(leg) for name, leg in sorted(reported.items())}

    def reset(self) -> None:
        with self._lock:
            self._legs.clear()

    def _admit_locked(self, provider: str, probe: bool = True) -> tuple[bool, bool]:
        """(admitted, probe started) for a caller; the lock is held."""
        leg = self._legs.get(provider)
        if not provider or leg is None or leg.status == _CLOSED:
            return True, False
        if not self._config().enabled:
            return True, False
        now = self._clock()
        if not probe:
            # The look inside an attempt: it keeps a request from being made
            # under a pause, and leaves the probe to the entry that took it.
            if leg.status == _PAUSED:
                self._store(provider, replace(leg, skipped=leg.skipped + 1))
                return False, False
            return True, False
        if leg.status == _PAUSED:
            if now < leg.paused_until:
                self._store(provider, replace(leg, skipped=leg.skipped + 1))
                return False, False
        elif now - leg.probe_started_at < leg.cooldown_seconds:
            self._store(provider, replace(leg, skipped=leg.skipped + 1))
            return False, False
        # The pause is over, or the earlier probe never reported.
        self._store(provider, _probing(leg, now))
        return True, True

    def _store(self, provider: str, leg: _LegState) -> None:
        if leg == _LegState():  # closed, no failures counted, nothing skipped
            self._legs.pop(provider, None)
        else:
            self._legs[provider] = leg


def _settings_config() -> BackoffConfig:
    return BackoffConfig.from_settings(get_settings())


def _probing(leg: _LegState, now: float) -> _LegState:
    return replace(leg, status=_PROBING, probe_started_at=now, paused_wall_at=None)


def _next_state(
    leg: _LegState, kind: str, config: BackoffConfig, now: float
) -> tuple[_LegState, _Transition | None]:
    """The leg after an attempt ended as ``kind``."""
    if kind == PROVIDER_FAILURE:
        return _on_provider_failure(leg, config, now)
    if leg.status == _CLOSED:
        return replace(leg, consecutive_failures=0), None
    # Any other answer, an empty frame included, means the provider is reachable.
    resumed = (
        "probe succeeded, leg resumed" if leg.status == _PROBING else "answered again, leg resumed"
    )
    return replace(_LegState(), skipped=leg.skipped), ("info", resumed)


def _on_provider_failure(
    leg: _LegState, config: BackoffConfig, now: float
) -> tuple[_LegState, _Transition | None]:
    failures = leg.consecutive_failures + 1
    if leg.status == _PROBING:
        escalations = leg.escalations + 1
        cooldown = min(
            2 * max(leg.cooldown_seconds, config.cooldown_seconds),
            config.max_cooldown_seconds,
        )
        return _paused(failures, cooldown, escalations, leg.skipped, now), (
            "warning",
            f"probe failed, paused for {cooldown:.0f} s (pause {escalations} in a row)",
        )
    if leg.status == _PAUSED:
        # Another call of the wave that tripped the leg came home late.
        return replace(leg, consecutive_failures=failures), None
    if failures >= config.failure_threshold:
        cooldown = config.cooldown_seconds
        return _paused(failures, cooldown, 0, leg.skipped, now), (
            "warning",
            f"paused for {cooldown:.0f} s after {failures} consecutive " "provider-level failures",
        )
    return replace(leg, consecutive_failures=failures), None


def _paused(
    failures: int, cooldown: float, escalations: int, skipped: int, now: float
) -> _LegState:
    """A freshly paused leg; the pause ends at ``now + cooldown``."""
    return _LegState(
        status=_PAUSED,
        consecutive_failures=failures,
        escalations=escalations,
        cooldown_seconds=cooldown,
        paused_until=now + cooldown,
        paused_wall_at=(datetime.now().astimezone() + timedelta(seconds=cooldown)).isoformat(
            timespec="seconds"
        ),
        skipped=skipped,
    )


def _worth_reporting(leg: _LegState) -> bool:
    return leg.status != _CLOSED or leg.skipped > 0


def _log_transition(provider: str, transition: _Transition) -> None:
    level, message = transition
    getattr(logger, level)(f"[provider-backoff] {provider} {message}")


def _row(leg: _LegState) -> dict[str, Any]:
    return {
        "state": leg.status,
        "paused_until": leg.paused_wall_at,
        "cooldown_seconds": leg.cooldown_seconds,
        "consecutive_failures": leg.consecutive_failures,
        "escalations": leg.escalations,
        "skipped": leg.skipped,
    }


_registry = ProviderBackoff()


def _guarded(action: Callable[[], Any], fallback: Any) -> Any:
    """Run bookkeeping so that its own failure never reaches a data path.

    A leg whose bookkeeping broke stays open: the caller attempts the provider
    exactly as it did before this module existed.
    """
    try:
        return action()
    except Exception as exc:  # noqa: BLE001 - a bookkeeping bug must not fail a fetch
        logger.warning(f"[provider-backoff] bookkeeping failed: {type(exc).__name__}")
        return fallback


def provider_leg_open(provider: str, *, probe: bool = True) -> bool:
    """True when the caller may attempt the provider now.

    False while the leg is paused; the caller then takes its fallback and
    reports nothing further for this attempt.

    ``probe=False`` is for a request inside an attempt whose entry already
    asked with the default. A path that is gated where it starts and again
    where it makes its request must not ask twice for the one probe: the
    entry would take it and the request still be refused.
    """
    return _guarded(lambda: _registry.try_acquire(provider, probe=probe), True)


def note_provider_result(provider: str, kind: str) -> None:
    """Record that an attempt of the provider leg ended as ``kind``."""
    _guarded(lambda: _registry.note_result(provider, kind), None)


def note_provider_failure(provider: str, error: BaseException) -> None:
    """Record a failed attempt: the exception is classified first."""
    _guarded(lambda: _registry.note_result(provider, classify_failure(error)), None)


def provider_backoff_snapshot() -> dict[str, dict[str, Any]]:
    """Legs worth disclosing; empty while the switch is off.

    A row appears while its leg is paused or probing, and afterwards for as
    long as the leg has skipped attempts. Each row carries ``state``,
    ``paused_until`` (wall-clock ISO time with its offset, fixed when the
    pause began), ``cooldown_seconds``, ``consecutive_failures``,
    ``escalations`` and ``skipped`` (a running total since process start, so a
    load can difference two snapshots to disclose its own skips).
    """

    def _rows() -> dict[str, dict[str, Any]]:
        return {} if not _settings_config().enabled else _registry.snapshot()

    return _guarded(_rows, {})


def reset_provider_backoff() -> None:
    """Forget every leg; the test session calls this around every test."""
    _guarded(_registry.reset, None)
