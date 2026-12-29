"""Persist run snapshots independently of mutable research inputs."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.quant.plans.comparison import comparison_basis


def _decimal_strings(value: Any) -> Any:
    if isinstance(value, float):
        return str(value)
    if isinstance(value, dict):
        return {key: _decimal_strings(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decimal_strings(item) for item in value]
    return value


def store_experiment(
    conn: sqlite3.Connection, workspace: str, kind: str, request: dict[str, Any],
    result: dict[str, Any], now: datetime, *, commit: bool = True,
) -> dict[str, Any]:
    meta = result.get("data_meta") or {}
    snapshot = result.get("input_snapshot") or {}
    archive = result.get("input_archive")
    archive_ready = isinstance(archive, dict) and archive.get("status") == "ready"
    manifest = result.get("manifest") or {}
    record = {
        "id": uuid4().hex, "kind": kind, "market": snapshot.get("market") or meta.get("market"),
        "universe": request.get("universe"), "symbols": snapshot.get("symbols") or request.get("symbols"),
        "membership": meta.get("membership"),
        "constituents": snapshot.get("symbols") or meta.get("loaded_symbols") or request.get("symbols"),
        "constituents_as_of": (meta.get("membership") or {}).get("as_of"),
        "configuration": manifest.get("config") or snapshot.get("walkforward_config") or request,
        "request": request,
        "inputs": {"panel_fingerprint": snapshot.get("panel_fingerprint"),
                   "version": snapshot.get("panel_fingerprint_version"),
                   "archive": archive if archive_ready else "not_archived",
                   "archive_status": (
                       {"status": archive.get("status"), "reason": archive.get("reason")}
                       if isinstance(archive, dict) and not archive_ready else None
                   ),
                   "calendar_basis": result.get("oos_benchmark_calendar") or meta.get("calendar_basis"),
                   "providers": meta.get("providers") or snapshot.get("benchmark_source")},
        "engine": snapshot.get("reproducibility"),
        "results_summary": result.get("metrics") or result.get("oos_metrics") or result.get("tearsheets"),
        "limitations": {"data_meta": meta, "benchmark_status": result.get("oos_benchmark_status"),
                        "benchmark_coverage": result.get("oos_benchmark_coverage"),
                        "reproducibility": snapshot.get("reproducibility")},
        "view_only": not archive_ready,
        "created_at": now.astimezone(UTC).isoformat(),
    }
    if kind == "fixed_combination":
        record["comparison_basis"] = comparison_basis(result)
        record["cost_attribution"] = result.get("cost_attribution")
    record = _decimal_strings(record)
    conn.execute("INSERT INTO quant_experiments VALUES (?, ?, ?, ?, ?)",
                 (record["id"], workspace, kind, json.dumps(record, allow_nan=False), record["created_at"]))
    if commit:
        conn.commit()
    return record


def get_experiment(conn: sqlite3.Connection, workspace: str, experiment_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT payload FROM quant_experiments WHERE workspace_id=? AND id=?",
                       (workspace, experiment_id)).fetchone()
    return json.loads(row[0]) if row else None
