"""Transactional storage primitives for research records."""

import json
import uuid
from contextlib import contextmanager
from datetime import UTC

from fastapi import HTTPException

from app.config import settings
from app.storage.database import get_database


def workspace_context():
    mode = settings.research_workspace_mode
    return {"mode": mode, "writable": mode == "single", "workspace_id": "local" if mode == "single" else None}


def workspace(write=False):
    context = workspace_context()
    if write and not context["writable"]:
        raise HTTPException(403, detail={"code": "personal_writes_disabled"})
    return context["workspace_id"]


def uid():
    return uuid.uuid4().hex


def stamp(now):
    return now.astimezone(UTC).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def row(value):
    if value is None:
        return None
    result = dict(value)
    for key in ("counter_evidence", "source_snapshot", "evidence"):
        if key in result and result[key] is not None:
            result[key] = json.loads(result[key])
    result.pop("workspace_id", None)
    result.pop("watch_item_id_internal", None)
    return result


@contextmanager
def transaction():
    db = get_database()
    with db._get_connection() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def one(conn, sql, params=()):
    return row(conn.execute(sql, params).fetchone())


def all_rows(conn, sql, params=()):
    return [row(r) for r in conn.execute(sql, params).fetchall()]


def require(conn, table, item_id, workspace_id):
    result = one(conn, f"SELECT * FROM {table} WHERE id=? AND workspace_id=?", (item_id, workspace_id))
    if result is None:
        raise HTTPException(404, detail="Not found")
    return result


def replay(conn, workspace_id, key, body):
    saved = conn.execute("SELECT body,response FROM research_idempotency WHERE workspace_id=? AND key=?", (workspace_id, key)).fetchone()
    if saved:
        if saved["body"] != encode(body):
            raise HTTPException(409, detail={"code": "idempotency_key_reused"})
        return json.loads(saved["response"])
    return None


def save_replay(conn, workspace_id, key, body, response):
    conn.execute("INSERT INTO research_idempotency VALUES (?,?,?,?)", (workspace_id, key, encode(body), encode(response)))
