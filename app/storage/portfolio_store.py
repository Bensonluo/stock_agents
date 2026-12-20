"""Transactions for workspace-scoped observation portfolios."""

import json

from fastapi import HTTPException

from app.storage.research_store import (
    encode,
    replay,
    save_replay,
    stamp,
    transaction,
    uid,
    workspace,
)


def _book(conn, ws, item_id):
    item = conn.execute("SELECT id,name,market,currency,version,created_at FROM portfolio_portfolios WHERE workspace_id=? AND id=?", (ws, item_id)).fetchone()
    if item is None:
        raise HTTPException(404, detail="Not found")
    result = dict(item)
    result["kind"] = "observation"
    result["positions"] = [dict(row) for row in conn.execute("SELECT symbol,weight FROM portfolio_positions WHERE workspace_id=? AND portfolio_id=? ORDER BY symbol", (ws, item_id))]
    return result


def create(data, now):
    ws = workspace(True)
    key = "portfolio:create:" + data["idempotency_key"]
    with transaction() as conn:
        cached = replay(conn, ws, key, data)
        if cached is not None:
            return cached
        item_id = uid()
        conn.execute("INSERT INTO portfolio_portfolios VALUES (?,?,?,?,?,?,?)", (item_id, ws, data["name"], data["market"], data["currency"], 1, stamp(now)))
        result = _book(conn, ws, item_id)
        save_replay(conn, ws, key, data, result)
        return result


def list_books():
    ws = workspace()
    if ws is None:
        return []
    with transaction() as conn:
        return [_book(conn, ws, row[0]) for row in conn.execute("SELECT id FROM portfolio_portfolios WHERE workspace_id=? ORDER BY created_at,id", (ws,)).fetchall()]


def get(item_id):
    ws = workspace()
    if ws is None:
        raise HTTPException(404, detail="Not found")
    with transaction() as conn:
        return _book(conn, ws, item_id)


def put_positions(item_id, data, now):
    ws = workspace(True)
    key = "portfolio:positions:" + item_id + ":" + data["idempotency_key"]
    with transaction() as conn:
        cached = replay(conn, ws, key, data)
        if cached is not None:
            return cached
        book = _book(conn, ws, item_id)
        if book["version"] != data["expected_version"]:
            raise HTTPException(409, detail={"code": "stale_version", "latest_version": book["version"]})
        conn.execute("DELETE FROM portfolio_positions WHERE workspace_id=? AND portfolio_id=?", (ws, item_id))
        conn.executemany("INSERT INTO portfolio_positions VALUES (?,?,?,?)", [(ws, item_id, p["symbol"], p["weight"]) for p in data["positions"]])
        conn.execute("UPDATE portfolio_portfolios SET version=version+1 WHERE workspace_id=? AND id=?", (ws, item_id))
        result = _book(conn, ws, item_id)
        save_replay(conn, ws, key, data, result)
        return result


def replay_scenario(item_id, request):
    ws = workspace(True)
    key = "portfolio:scenario:" + item_id + ":" + request["idempotency_key"]
    with transaction() as conn:
        return replay(conn, ws, key, request)


def save_scenario(item_id, response, request, now):
    ws = workspace(True)
    key = "portfolio:scenario:" + item_id + ":" + request["idempotency_key"]
    with transaction() as conn:
        cached = replay(conn, ws, key, request)
        if cached is not None:
            return cached
        book = _book(conn, ws, item_id)
        if book["version"] != request["expected_version"]:
            raise HTTPException(409, detail={"code": "stale_version", "latest_version": book["version"]})
        conn.execute("INSERT INTO portfolio_scenarios VALUES (?,?,?,?,?)", (response["scenario_id"], ws, item_id, response["expires_at"], encode(response)))
        save_replay(conn, ws, key, request, response)
        return response


def get_scenario(scenario_id, now):
    ws = workspace()
    with transaction() as conn:
        result = conn.execute("SELECT response,expires_at FROM portfolio_scenarios WHERE workspace_id=? AND id=?", (ws, scenario_id)).fetchone()
        if result is None or result["expires_at"] <= stamp(now):
            raise HTTPException(404, detail="Not found")
        return json.loads(result["response"])


def delete_scenario(scenario_id, expected_version, idempotency_key, now):
    ws = workspace(True)
    key = "portfolio:cancel:" + idempotency_key
    request = {"scenario_id": scenario_id, "expected_version": expected_version}
    with transaction() as conn:
        if replay(conn, ws, key, request) is not None:
            return
        row = conn.execute("SELECT id FROM portfolio_scenarios WHERE workspace_id=? AND id=?", (ws, scenario_id)).fetchone()
        if row is None:
            raise HTTPException(404, detail="Not found")
        if expected_version != 1:
            raise HTTPException(409, detail={"code": "stale_version", "latest_version": 1})
        conn.execute("DELETE FROM portfolio_scenarios WHERE workspace_id=? AND id=?", (ws, scenario_id))
        save_replay(conn, ws, key, request, {"deleted": True})
