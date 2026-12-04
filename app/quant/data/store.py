"""A small persistent store for market reference data that is slow to assemble.

Index membership, sector maps and completed A-share bars change at most once a
day but cost hundreds of network requests to collect, so they are kept as JSON
documents in one SQLite table and reused across restarts. Three properties are
deliberate and pinned by ``tests/unit/quant/test_data_store.py``:

- Fail-open. The store is an optimisation. A read that fails is a miss and a
  write that fails reports ``False``; neither raises into a load, and a broken
  store logs one warning per operation and error type.
- One connection at a time. Every operation opens a short-lived connection
  under a lock, as the paper-trading ledger does, and the file stays in the
  default rollback journal. It never uses WAL: the WAL-reset bug described in
  SQLite's documentation corrupts WAL-mode databases that are written or
  checkpointed from more than one connection at the same instant, and the
  speed of WAL is not needed here.
- Bounded growth. A document replaces the row of its own key, so the table
  holds one row per key ever written: the members of the index universes that
  were loaded, one sector map, and the bars of the symbols that were loaded.
  Freshness is the caller's decision (``StoredDocument.fetched_at``); nothing
  is expired or evicted here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_MARKET_STORE_PATH = Path(__file__).resolve().parents[3] / "data" / "quant_market.db"
# SQLite accepts 999 host parameters per statement before version 3.32.0 and
# 32766 after it, so a chunk well under the lower bound needs no pragma.
MAX_KEYS_PER_QUERY = 500
_DEFAULT_TIMEOUT_SECONDS = 30.0

_CREATE_TABLE = (
    "CREATE TABLE IF NOT EXISTS documents ("
    "key TEXT PRIMARY KEY, "
    "fetched_at REAL NOT NULL, "
    "payload TEXT NOT NULL)"
)
_INSERT = "INSERT OR REPLACE INTO documents (key, fetched_at, payload) VALUES (?, ?, ?)"
_SELECT = "SELECT key, fetched_at, payload FROM documents WHERE key IN ("
# What a row can be wrong in: its stamp is not a number, its text is not JSON.
_ROW_ERRORS = (TypeError, ValueError, OverflowError, OSError)
_NUMPY_SCALAR_PREFIXES = ("float", "int", "uint", "bool")


@dataclass(frozen=True)
class StoredDocument:
    """One stored value and the moment it was fetched (an aware UTC datetime)."""

    payload: Any
    fetched_at: datetime


def _json_default(value: Any) -> Any:
    """Encode what a bar payload or a membership record may legitimately carry."""
    kind = type(value)
    if kind.__module__ == "numpy" and kind.__name__.startswith(_NUMPY_SCALAR_PREFIXES):
        return value.item()
    if isinstance(value, datetime) or isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Object of type {kind.__name__} is not JSON serializable")


class MarketDataStore:
    """JSON documents keyed by name, kept in one SQLite file."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
        max_keys_per_query: int = MAX_KEYS_PER_QUERY,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_MARKET_STORE_PATH
        self.max_keys_per_query = max(1, int(max_keys_per_query))
        self._timeout = timeout
        self._lock = threading.Lock()
        self._warned: set[tuple[str, str]] = set()

    async def get(self, key: str) -> StoredDocument | None:
        """One document, or ``None`` when it is not stored or cannot be read."""
        return (await self.get_many([key])).get(key)

    async def get_many(self, keys: Iterable[str]) -> dict[str, StoredDocument]:
        """The stored documents among ``keys``, by key. An unreadable store reads as empty."""
        wanted = list(dict.fromkeys(keys))
        if not wanted:
            return {}
        return await asyncio.to_thread(self._read, wanted)

    async def put(self, key: str, payload: Any, *, now: datetime | None = None) -> bool:
        """Store ``payload`` under ``key``, replacing what the key held.

        ``now`` is when the payload was fetched (a naive time is read as UTC).
        Returns ``False`` when the payload is not JSON or the store cannot be
        written; nothing is stored then.
        """
        fetched_at = now if now is not None else datetime.now(UTC)
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=UTC)
        try:
            text = json.dumps(payload, ensure_ascii=True, allow_nan=False, default=_json_default)
        except (TypeError, ValueError) as exc:
            self._warn("encode", key, exc)
            return False
        return await asyncio.to_thread(self._write, key, text, fetched_at.timestamp())

    def _read(self, keys: list[str]) -> dict[str, StoredDocument]:
        found: dict[str, StoredDocument] = {}
        try:
            with self._lock, self._connect() as conn:
                for start in range(0, len(keys), self.max_keys_per_query):
                    chunk = keys[start : start + self.max_keys_per_query]
                    placeholders = ",".join("?" * len(chunk))
                    self._read_chunk(conn, f"{_SELECT}{placeholders})", chunk, found)
        except (sqlite3.Error, OSError) as exc:
            self._warn("read", f"{len(keys)} keys", exc)
        return found

    def _read_chunk(
        self, conn: sqlite3.Connection, statement: str, chunk: list[str], found: dict
    ) -> None:
        for key, fetched_at, payload in conn.execute(statement, chunk):
            try:
                found[key] = StoredDocument(
                    payload=json.loads(payload),
                    fetched_at=datetime.fromtimestamp(fetched_at, tz=UTC),
                )
            except _ROW_ERRORS as exc:
                self._warn("row", key, exc)

    def _write(self, key: str, text: str, fetched_at: float) -> bool:
        try:
            with self._lock, self._connect() as conn:
                conn.execute(_INSERT, (key, fetched_at, text))
        except (sqlite3.Error, OSError) as exc:
            self._warn("write", key, exc)
            return False
        return True

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open, create the table if it is missing, commit on success, always close."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=self._timeout)
        try:
            conn.execute(_CREATE_TABLE)
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _warn(self, operation: str, key: str, exc: Exception) -> None:
        """One warning per operation and error type, so a broken store stays quiet.

        The message names the key and the error type, never the error text.
        """
        marker = (operation, type(exc).__name__)
        if marker in self._warned:
            return
        self._warned.add(marker)
        logger.warning(
            "Market data store %s failed for %s (%s); continuing without the store",
            operation,
            key,
            type(exc).__name__,
        )


_market_store: MarketDataStore | None = None
_market_store_lock = threading.Lock()


def get_market_store() -> MarketDataStore | None:
    """The process-wide store, or ``None`` while ``QUANT_MARKET_STORE_ENABLED`` is off."""
    global _market_store
    if not get_settings().quant_market_store_enabled:
        return None
    with _market_store_lock:
        if _market_store is None:
            _market_store = MarketDataStore()
    return _market_store
