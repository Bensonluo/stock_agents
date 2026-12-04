"""The market data store keeps JSON documents across restarts and never blocks a load.

Index membership, sector maps and completed A-share bars change at most once a
day but cost hundreds of network requests to assemble, so they are kept in one
SQLite file. The store is an optimisation: broken, unreadable or full, it must
not stop a load that can still run on the network alone.

Two tests pin a decision rather than a behaviour. The file stays in SQLite's
default rollback journal and the store never holds two connections at once, so
it is not exposed to the WAL-reset bug that SQLite's documentation describes
for WAL-mode databases written from more than one connection at a time.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import app.quant.data.store as store_mod
from app.config import get_settings
from app.quant.data.store import MarketDataStore, StoredDocument, get_market_store

_NOW = datetime(2026, 12, 5, 2, 0, tzinfo=UTC)
# An A-share company name, built from its code points so that this file stays ASCII.
_CN_NAME = "".join(chr(point) for point in (0x8D35, 0x5DDE, 0x8305, 0x53F0))


def _rows(path: Path) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            "SELECT key, fetched_at, payload FROM documents ORDER BY key"
        ).fetchall()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_a_document_round_trips_with_its_fetch_time(tmp_path: Path) -> None:
    store = MarketDataStore(tmp_path / "market.db")
    payload = {
        "symbol": "600519",
        "dates": ["2026-12-03", "2026-12-04"],
        "close": [10.0, 10.5],
        "nested": {"amount": [1, 2]},
    }

    assert await store.put("bars/2y/600519", payload, now=_NOW) is True

    assert await store.get("bars/2y/600519") == StoredDocument(payload=payload, fetched_at=_NOW)
    assert await store.get("bars/2y/000001") is None


@pytest.mark.asyncio
async def test_without_a_fetch_time_the_store_stamps_now_in_utc(tmp_path: Path) -> None:
    store = MarketDataStore(tmp_path / "market.db")
    before = datetime.now(UTC)

    await store.put("k", 1)

    stored = await store.get("k")
    assert stored is not None
    assert stored.fetched_at.utcoffset() == UTC.utcoffset(stored.fetched_at)
    assert before <= stored.fetched_at <= datetime.now(UTC)


@pytest.mark.asyncio
async def test_a_naive_fetch_time_is_read_as_utc(tmp_path: Path) -> None:
    store = MarketDataStore(tmp_path / "market.db")

    await store.put("k", 1, now=datetime(2026, 12, 5, 2, 0))

    stored = await store.get("k")
    assert stored is not None
    assert stored.fetched_at == _NOW


@pytest.mark.asyncio
async def test_the_same_key_is_replaced_in_place(tmp_path: Path) -> None:
    path = tmp_path / "market.db"
    store = MarketDataStore(path)

    await store.put("k", {"version": 1}, now=_NOW)
    await store.put("k", {"version": 2}, now=_NOW)

    stored = await store.get("k")
    assert stored is not None
    assert stored.payload == {"version": 2}
    assert len(_rows(path)) == 1


class _CountingConnection:
    """A connection that reports every statement and every moment it is open."""

    def __init__(self, conn: sqlite3.Connection, state: dict[str, Any]) -> None:
        self._conn = conn
        self._state = state

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

    def execute(self, statement: str, *args: Any):
        if statement.lstrip().upper().startswith("SELECT"):
            self._state["selects"] += 1
        return self._conn.execute(statement, *args)

    def close(self) -> None:
        self._state["open"] -= 1
        self._conn.close()


def _count_connections(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """From here on every connection the store opens is counted."""
    real_connect = sqlite3.connect
    state: dict[str, Any] = {"open": 0, "peak": 0, "selects": 0}

    def counting_connect(*args: Any, **kwargs: Any) -> _CountingConnection:
        state["open"] += 1
        state["peak"] = max(state["peak"], state["open"])
        return _CountingConnection(real_connect(*args, **kwargs), state)

    monkeypatch.setattr(store_mod.sqlite3, "connect", counting_connect)
    return state


@pytest.mark.asyncio
async def test_get_many_reads_in_chunks_and_skips_missing_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 keys in chunks of 7: four statements, one row per distinct key back."""
    store = MarketDataStore(tmp_path / "market.db", max_keys_per_query=7)
    keys = [f"bars/2y/{number:06d}" for number in range(23)]
    for key in keys:
        await store.put(key, {"key": key}, now=_NOW)
    state = _count_connections(monkeypatch)

    found = await store.get_many([*keys, "bars/2y/999999", keys[0]])

    assert state["selects"] == 4
    assert sorted(found) == sorted(keys)
    assert found[keys[5]].payload == {"key": keys[5]}
    assert await store.get_many([]) == {}
    assert await store.get_many(["bars/2y/999999"]) == {}


def test_the_chunk_size_sits_under_the_smallest_host_parameter_ceiling(tmp_path: Path) -> None:
    """SQLite allows 999 host parameters per statement before version 3.32.0."""
    assert MarketDataStore(tmp_path / "market.db").max_keys_per_query == 500


@pytest.mark.asyncio
async def test_numpy_scalars_dates_and_paths_are_stored_as_plain_json(tmp_path: Path) -> None:
    """Providers hand back numpy scalars; a payload must not be refused for carrying one."""
    path = tmp_path / "market.db"
    store = MarketDataStore(path)
    payload = {
        "close": [np.float64(1.0), np.float32(2.5)],
        "count": np.int64(3),
        "small": np.uint8(7),
        "flag": np.bool_(True),
        "when": _NOW,
        "day": date(2026, 12, 4),
        "where": Path("data/x"),
        "name": _CN_NAME,
    }

    assert await store.put("k", payload, now=_NOW) is True

    stored = await store.get("k")
    assert stored is not None
    assert stored.payload == {
        "close": [1.0, pytest.approx(2.5)],
        "count": 3,
        "small": 7,
        "flag": True,
        "when": "2026-12-05T02:00:00+00:00",
        "day": "2026-12-04",
        "where": "data/x",
        "name": _CN_NAME,
    }
    # What is on disk is ASCII JSON whatever the payload carried.
    assert _rows(path)[0][2].isascii()


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
async def test_a_non_finite_float_is_refused_and_nothing_is_stored(
    tmp_path: Path, value: float
) -> None:
    """JSON has no literal for these: a reader would get a number it cannot trust."""
    path = tmp_path / "market.db"
    store = MarketDataStore(path)

    assert await store.put("k", {"close": [1.0, value]}, now=_NOW) is False

    assert await store.get("k") is None
    assert _rows(path) == []


@pytest.mark.asyncio
async def test_a_value_json_cannot_describe_is_refused(tmp_path: Path) -> None:
    store = MarketDataStore(tmp_path / "market.db")

    assert await store.put("k", {"tags": {1, 2}}, now=_NOW) is False

    assert await store.get("k") is None


@pytest.mark.asyncio
async def test_an_unwritable_location_reads_as_empty_and_refuses_writes(tmp_path: Path) -> None:
    """The parent of the database file is a plain file: no directory can be made."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    store = MarketDataStore(blocker / "nested" / "market.db")

    assert await store.get("k") is None
    assert await store.get_many(["a", "b"]) == {}
    assert await store.put("k", 1, now=_NOW) is False


@pytest.mark.asyncio
async def test_a_file_that_is_not_a_database_does_not_raise(tmp_path: Path) -> None:
    path = tmp_path / "market.db"
    path.write_bytes(b"this is not a sqlite file" * 40)
    store = MarketDataStore(path)

    assert await store.get("k") is None
    assert await store.put("k", 1, now=_NOW) is False


@pytest.mark.asyncio
async def test_a_corrupt_row_is_skipped_and_the_others_are_served(tmp_path: Path) -> None:
    path = tmp_path / "market.db"
    store = MarketDataStore(path)
    await store.put("good", {"v": 1}, now=_NOW)
    conn = sqlite3.connect(path)
    try:
        conn.executemany(
            "INSERT OR REPLACE INTO documents (key, fetched_at, payload) VALUES (?, ?, ?)",
            [("bad-json", 1.0, "{not json"), ("bad-time", "abc", "{}"), ("bad-both", 1.0, "[1,")],
        )
        conn.commit()
    finally:
        conn.close()

    found = await store.get_many(["good", "bad-json", "bad-time", "bad-both"])

    assert sorted(found) == ["good"]
    assert found["good"].payload == {"v": 1}
    assert await store.get("bad-json") is None


@pytest.mark.asyncio
async def test_a_broken_store_warns_a_bounded_number_of_times(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A thousand-symbol load against a broken store must not print a thousand lines."""
    path = tmp_path / "market.db"
    path.write_bytes(b"this is not a sqlite file" * 40)
    store = MarketDataStore(path)

    with caplog.at_level(logging.WARNING, logger="app.quant.data.store"):
        for _ in range(5):
            await store.get("k")
            await store.get_many(["a", "b"])
            await store.put("k", 1, now=_NOW)
            await store.put("k", {"tags": {1}})

    messages = [
        record.getMessage() for record in caplog.records if record.levelno == logging.WARNING
    ]
    operations = sorted(message.split()[3] for message in messages)
    assert operations == ["encode", "read", "write"]
    assert all("TypeError" in m for m in messages if " encode " in m)
    assert all("DatabaseError" in m for m in messages if " encode " not in m)


@pytest.mark.asyncio
async def test_the_store_never_holds_more_than_one_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The property the no-WAL decision rests on: no second connection, ever."""
    store = MarketDataStore(tmp_path / "market.db")
    await store.put("seed", 0, now=_NOW)
    state = _count_connections(monkeypatch)

    async def read(number: int) -> None:
        await store.get_many([f"k{number}", f"k{number + 1}"])

    async def write(number: int) -> None:
        await store.put(f"k{number}", number, now=_NOW)

    await asyncio.gather(*(read(n) for n in range(20)), *(write(n) for n in range(20)))

    assert state["peak"] == 1
    assert state["open"] == 0
    assert len(await store.get_many([f"k{n}" for n in range(20)])) == 20


def test_the_store_stays_in_the_default_rollback_journal(tmp_path: Path) -> None:
    path = tmp_path / "market.db"

    asyncio.run(MarketDataStore(path).put("k", 1, now=_NOW))

    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        conn.close()


def test_the_shared_store_follows_the_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(store_mod, "_market_store", None)
    monkeypatch.setattr(settings, "quant_market_store_enabled", False)
    assert get_market_store() is None

    monkeypatch.setattr(settings, "quant_market_store_enabled", True)
    store = get_market_store()

    assert isinstance(store, MarketDataStore)
    assert get_market_store() is store


def test_no_test_can_reach_the_developers_own_store() -> None:
    """``tests/conftest.py`` redirects the default path for the whole session."""
    repo = Path(__file__).resolve().parents[3]

    assert repo not in store_mod.DEFAULT_MARKET_STORE_PATH.resolve().parents
    assert MarketDataStore().db_path == store_mod.DEFAULT_MARKET_STORE_PATH
