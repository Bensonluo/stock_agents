"""Request-scoped access to reports. Shared visitors only see their own runs
and explicitly published samples. An old row without a grant stays private.
"""

import hashlib
import re
import secrets
from contextvars import ContextVar

from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from app.config import settings
from app.storage.database import get_database

_session: ContextVar[str | None] = ContextVar("report_session", default=None)
_COOKIE = "research_visit"
_PUBLIC = "json_extract(case when json_valid(result) then result end, '$.visibility') = 'public'"


class ReportAccessMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or settings.research_workspace_mode != "shared":
            return await self.app(scope, receive, send)
        request = Request(scope)
        raw = request.cookies.get(_COOKIE, "")
        fresh = not re.fullmatch(r"[a-zA-Z0-9_-]{43}", raw)
        if fresh:
            raw = secrets.token_urlsafe()
        token = _session.set(hashlib.sha256(raw.encode()).hexdigest())

        async def scoped_send(message):
            if message["type"] == "http.response.start":
                # Starting a report or conversation establishes the visitor. Parallel
                # anonymous dashboard reads must not race to replace that cookie.
                if fresh and request.method == "POST":
                    cookie = Response()
                    cookie.set_cookie(
                        _COOKIE,
                        raw,
                        httponly=True,
                        secure=request.url.scheme == "https",
                        samesite="lax",
                    )
                    message["headers"].append(
                        (b"set-cookie", cookie.headers["set-cookie"].encode("latin-1"))
                    )
                message["headers"].append((b"cache-control", b"private, no-store"))
            await send(message)

        try:
            return await self.app(scope, receive, scoped_send)
        finally:
            _session.reset(token)


def shared_visit() -> bool:
    return _session.get() is not None


def grant_run(thread_id: str) -> None:
    if not shared_visit():
        return
    with get_database()._get_connection() as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS report_visits(thread_id TEXT PRIMARY KEY, visitor TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO report_visits VALUES (?, ?)", (thread_id, _session.get()))


def _grants_exist(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='report_visits'"
    ).fetchone()


def can_read(thread_id: str, *, record=None) -> bool:
    if not shared_visit():
        return True
    with get_database()._get_connection() as conn:
        if (
            _grants_exist(conn)
            and conn.execute(
                "SELECT 1 FROM report_visits WHERE thread_id=? AND visitor=?",
                (thread_id, _session.get()),
            ).fetchone()
        ):
            return True
        return bool(
            conn.execute(
                f"SELECT 1 FROM analysis_history WHERE thread_id=? AND {_PUBLIC}", (thread_id,)
            ).fetchone()
        )


def require_run(thread_id: str) -> None:
    if not can_read(thread_id):
        raise HTTPException(404, "记录不存在")


def visibility_sql(conn):
    """Scope analysis_history before ordering, pagination or truncation."""
    if not shared_visit():
        return "1", []
    if not _grants_exist(conn):
        return _PUBLIC, []
    return (
        f"({_PUBLIC} OR thread_id IN (SELECT thread_id FROM report_visits WHERE visitor=?))",
        [_session.get()],
    )


def visible_history(db, *, limit=0, offset=0, status=None, keyword=None):
    """Scope before counting or paginating, including search and status counts."""
    if not shared_visit():
        if keyword:
            rows = db.search_records(keyword=keyword, limit=limit)
            return rows, len(rows)
        rows = db.list_records(limit=limit, offset=offset, status=status) if limit else []
        return rows, db.count_records(status=status)
    with db._get_connection() as conn:
        where, params = visibility_sql(conn)
        if status:
            where += " AND status=?"
            params.append(status)
        if keyword:
            where += " AND (query LIKE ? OR symbols LIKE ?)"
            params.extend([f"%{keyword}%"] * 2)
        count = conn.execute(
            f"SELECT COUNT(*) FROM analysis_history WHERE {where}", params
        ).fetchone()[0]
        rows = (
            conn.execute(
                f"SELECT * FROM analysis_history WHERE {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
            if limit
            else []
        )
        return [db._row_to_record(row) for row in rows], count


def visitor_key():
    return _session.get() or "local"


def completed_history(db, limit):
    """Keep performance aggregates on the same report set as the history page."""
    if shared_visit():
        return visible_history(db, limit=limit, status="completed")[0]
    return db.list_records(status="completed", limit=limit)
