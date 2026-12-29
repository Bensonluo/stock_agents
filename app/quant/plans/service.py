"""Versioned plans; experiments are never inherited by edited drafts."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.quant.plans.experiments import _decimal_strings, get_experiment


class PlanError(Exception):
    def __init__(self, code: str, latest: Any = None):
        self.code = code
        self.latest = latest
        super().__init__(code)


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def get_plan(conn: sqlite3.Connection, workspace: str, plan_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT id, name, created_at FROM quant_plans WHERE workspace_id=? AND id=?",
                       (workspace, plan_id)).fetchone()
    if not row:
        return None
    versions = []
    previous = None
    for item in conn.execute(
        "SELECT id, version, params, source_experiment_id, experiment_id, created_at "
        "FROM quant_plan_versions WHERE workspace_id=? AND plan_id=? ORDER BY version",
        (workspace, plan_id),
    ):
        params = json.loads(item[2])
        experiment = get_experiment(conn, workspace, item[4]) if item[4] else None
        source = get_experiment(conn, workspace, item[3])
        if source:
            source = {key: value for key, value in source.items() if key not in {"inputs", "results_summary"}}
        if experiment:
            experiment = {key: value for key, value in experiment.items() if key != "inputs"}
        diff = {key: {"before": (previous or {}).get(key), "after": params.get(key)}
                for key in sorted(set(previous or {}) | set(params))
                if previous is not None and previous.get(key) != params.get(key)}
        mapping = None
        if "factor_rule" in params:
            from app.quant.factors.library import DEFAULT_REGISTRY
            from app.quant.service import FACTOR_NAMES_ZH

            factor = params["factor_rule"]
            registered = isinstance(factor, str) and factor in DEFAULT_REGISTRY.names()
            mapping = {
                "factor": factor,
                "name_zh": FACTOR_NAMES_ZH.get(factor) if registered else None,
                "direction": "assumed_higher" if registered else None,
                "reason": None if registered else "factor_not_registered",
            }
        versions.append({"id": item[0], "version": item[1], "params": params,
                         "source_experiment_id": item[3], "experiment_id": item[4],
                         "performance": experiment.get("results_summary") if experiment else None,
                         "source": source, "experiment": experiment, "factor_mapping": mapping,
                         "diff_from_previous": diff, "created_at": item[5]})
        previous = params
    return {"id": row[0], "name": row[1], "created_at": row[2], "versions": versions,
            "current_version": versions[-1]["version"] if versions else None}


def create_plan(conn: sqlite3.Connection, workspace: str, name: str, source_id: str,
                candidate: str | None, key: str, now: datetime) -> dict[str, Any]:
    body = _dump({"name": name, "source_experiment_id": source_id, "candidate": candidate})
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT body, response FROM quant_plan_requests WHERE workspace_id=? "
                                "AND key=?", (workspace, key)).fetchone()
        if existing:
            if existing[0] != body:
                raise PlanError("idempotency_key_reused")
            return json.loads(existing[1])
        source = get_experiment(conn, workspace, source_id)
        if source is None:
            raise PlanError("not_found")
        if source["kind"] != "fixed_combination" and not candidate:
            raise PlanError("candidate_required")
        params = dict(source.get("request") or {})
        for field in ("plan_version_id", "expected_plan_version", "idempotency_key"):
            params.pop(field, None)
        if source["kind"] == "walk_forward":
            if candidate not in params.get("candidates", []):
                raise PlanError("invalid_candidate")
            from app.api.routes.quant import QuantBacktestRequest
            from app.quant.service import WALKFORWARD_COMPOSITES

            base, _, buffer = candidate.partition("@buffer=")
            if params.get("fit_target_to_capital") and params.get("fit_max_weight") is not None:
                params["max_single_weight"] = params["fit_max_weight"]
            allowed = set(QuantBacktestRequest.model_fields)
            params = {field: value for field, value in params.items() if field in allowed}
            composite = WALKFORWARD_COMPOSITES.get(base)
            if composite:
                params["strategies"] = list(composite[0])
                params["allocation_method"] = composite[1]
            else:
                params["strategies"] = [base]
            if buffer:
                params["selection_buffer"] = float(buffer)
            params = QuantBacktestRequest.model_validate(params).model_dump(
                exclude={"plan_version_id", "expected_plan_version", "idempotency_key"}
            )
        elif source["kind"] == "factor":
            if candidate not in (params.get("factors") or list(source.get("results_summary") or {})):
                raise PlanError("invalid_candidate")
            params = {**{field: params[field] for field in (
                "universe", "symbols", "period", "sectors", "include_fundamentals", "rebalance_freq",
            ) if params.get(field) is not None}, "factor_rule": candidate}
        plan_id, version_id = uuid4().hex, uuid4().hex
        stamp = now.astimezone(UTC).isoformat()
        conn.execute("INSERT INTO quant_plans VALUES (?, ?, ?, ?, ?, ?)",
                     (plan_id, workspace, name, key, body, stamp))
        conn.execute("INSERT INTO quant_plan_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (version_id, workspace, plan_id, 1, _dump(_decimal_strings(params)), source_id,
                      source_id if source["kind"] == "fixed_combination" else None, stamp))
        response = get_plan(conn, workspace, plan_id)
        conn.execute("INSERT INTO quant_plan_requests VALUES (?, ?, ?, ?)",
                     (workspace, key, body, _dump(response)))
    return response


def copy_plan(conn: sqlite3.Connection, workspace: str, plan_id: str, expected: int,
              name: str, key: str, now: datetime) -> dict[str, Any]:
    body = _dump({"copy_plan": plan_id, "expected_version": expected, "name": name})
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT body, response FROM quant_plan_requests WHERE workspace_id=? AND key=?",
            (workspace, key),
        ).fetchone()
        if existing:
            if existing[0] != body:
                raise PlanError("idempotency_key_reused")
            return json.loads(existing[1])
        original = get_plan(conn, workspace, plan_id)
        if original is None:
            raise PlanError("not_found")
        if original["current_version"] != expected:
            raise PlanError("stale_version", original)
        previous = original["versions"][-1]
        new_id, version_id = uuid4().hex, uuid4().hex
        stamp = now.astimezone(UTC).isoformat()
        conn.execute("INSERT INTO quant_plans VALUES (?, ?, ?, ?, ?, ?)",
                     (new_id, workspace, name, key, body, stamp))
        conn.execute("INSERT INTO quant_plan_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (version_id, workspace, new_id, 1, _dump(previous["params"]),
                      previous["source_experiment_id"], previous["experiment_id"], stamp))
        response = get_plan(conn, workspace, new_id)
        conn.execute("INSERT INTO quant_plan_requests VALUES (?, ?, ?, ?)",
                     (workspace, key, body, _dump(response)))
    return response


def add_version(conn: sqlite3.Connection, workspace: str, plan_id: str, expected: int,
                params: dict[str, Any], now: datetime, key: str | None = None) -> dict[str, Any]:
    body = _dump({"plan_id": plan_id, "expected_version": expected, "params": params})
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if key:
            existing = conn.execute(
                "SELECT body, response FROM quant_plan_requests WHERE workspace_id=? AND key=?",
                (workspace, key),
            ).fetchone()
            if existing:
                if existing[0] != body:
                    raise PlanError("idempotency_key_reused")
                return json.loads(existing[1])
        plan = get_plan(conn, workspace, plan_id)
        if plan is None:
            raise PlanError("not_found")
        if plan["current_version"] != expected:
            raise PlanError("stale_version", plan)
        source = plan["versions"][-1]["source_experiment_id"]
        conn.execute("INSERT INTO quant_plan_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (uuid4().hex, workspace, plan_id, expected + 1, _dump(_decimal_strings(params)), source,
                      None, now.astimezone(UTC).isoformat()))
        response = get_plan(conn, workspace, plan_id)
        if key:
            conn.execute("INSERT INTO quant_plan_requests VALUES (?, ?, ?, ?)",
                         (workspace, key, body, _dump(response)))
    return response
