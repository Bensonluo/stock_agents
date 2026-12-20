"""Saved experiment and plan APIs for the local research workspace."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from app.api.routes.quant import QuantBacktestRequest
from app.quant.plans.experiments import get_experiment
from app.quant.plans.service import PlanError, add_version, copy_plan, create_plan, get_plan
from app.storage.database import get_database
from app.storage.research_store import workspace

router = APIRouter()


class CreatePlan(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source_experiment_id: str
    candidate: str | None = None
    idempotency_key: str = Field(min_length=1, max_length=120)


class CopyPlan(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)


class CreateVersion(BaseModel):
    expected_version: int = Field(ge=1)
    params: dict[str, Any]
    idempotency_key: str = Field(min_length=1, max_length=120)


def _error(exc: PlanError) -> HTTPException:
    if exc.code == "not_found":
        return HTTPException(404, detail={"code": exc.code})
    return HTTPException(422 if exc.code in {"candidate_required", "invalid_candidate"} else 409,
                         detail={"code": exc.code, "latest": exc.latest})


@router.get("/experiments/{experiment_id}")
def experiment_detail(experiment_id: str):
    ws = workspace()
    with get_database()._get_connection() as conn:
        experiment = get_experiment(conn, ws, experiment_id) if ws else None
    if experiment is None:
        raise HTTPException(404, detail={"code": "not_found"})
    return experiment


@router.post("/plans", status_code=201)
def plans_create(req: CreatePlan):
    ws = workspace(write=True)
    try:
        with get_database()._get_connection() as conn:
            return create_plan(conn, ws, req.name, req.source_experiment_id, req.candidate,
                               req.idempotency_key, datetime.now(UTC))
    except PlanError as exc:
        raise _error(exc) from exc


@router.get("/plans")
def plans_list():
    ws = workspace()
    if not ws:
        return {"items": []}
    with get_database()._get_connection() as conn:
        ids = conn.execute("SELECT id FROM quant_plans WHERE workspace_id=? ORDER BY created_at DESC",
                           (ws,)).fetchall()
        return {"items": [get_plan(conn, ws, row[0]) for row in ids]}


@router.get("/plans/{plan_id}")
def plans_detail(plan_id: str):
    ws = workspace()
    with get_database()._get_connection() as conn:
        plan = get_plan(conn, ws, plan_id) if ws else None
    if plan is None:
        raise HTTPException(404, detail={"code": "not_found"})
    return plan


@router.post("/plans/{plan_id}/copy", status_code=201)
def plans_copy(plan_id: str, req: CopyPlan):
    ws = workspace(write=True)
    try:
        with get_database()._get_connection() as conn:
            return copy_plan(conn, ws, plan_id, req.expected_version, req.name,
                             req.idempotency_key, datetime.now(UTC))
    except PlanError as exc:
        raise _error(exc) from exc


@router.post("/plans/{plan_id}/versions")
def plans_version(plan_id: str, req: CreateVersion):
    ws = workspace(write=True)
    if "factor_rule" not in req.params:
        try:
            QuantBacktestRequest.model_validate(req.params)
        except ValidationError as exc:
            raise HTTPException(422, detail={"code": "invalid_plan_params"}) from exc
    try:
        with get_database()._get_connection() as conn:
            return add_version(conn, ws, plan_id, req.expected_version, req.params,
                               datetime.now(UTC), req.idempotency_key)
    except PlanError as exc:
        raise _error(exc) from exc


@router.get("/plans/{plan_id}/compare")
def plans_compare(plan_id: str, versions: str):
    plan = plans_detail(plan_id)
    try:
        a, b = (int(value) for value in versions.split(","))
        left = next(item for item in plan["versions"] if item["version"] == a)
        right = next(item for item in plan["versions"] if item["version"] == b)
    except (ValueError, StopIteration) as exc:
        raise HTTPException(422, detail={"code": "invalid_versions"}) from exc
    keys = set(left["params"]) | set(right["params"])
    return {"versions": [a, b], "differences": {key: {"before": left["params"].get(key),
            "after": right["params"].get(key)} for key in sorted(keys)
            if left["params"].get(key) != right["params"].get(key)}}
