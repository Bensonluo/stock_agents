"""Preview and bind fixed plans in the local research workspace."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.routes.quant import get_quant_ledger
from app.quant.binding.binding import bind, list_bindings, reconcile_event, set_paused
from app.quant.binding.preview import create_preview
from app.quant.execution.ledger import QuantLedger
from app.storage.research_store import transaction, workspace

router = APIRouter()


class AccountTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    market: str = Field(min_length=1, max_length=20)
    initial_cash: float = Field(gt=0, allow_inf_nan=False)


class PreviewRequest(BaseModel):
    plan_id: str = Field(min_length=1)
    plan_version: int = Field(ge=1)
    account_template: AccountTemplate
    idempotency_key: str = Field(min_length=1, max_length=120)


class Confirmation(BaseModel):
    plan_version: int = Field(ge=1)
    recompute_experiment_id: str
    first_effective_day_unknown: str | None = None


class BindRequest(BaseModel):
    preview_id: str
    idempotency_key: str = Field(min_length=1, max_length=120)
    confirmed: Confirmation


class StateRequest(BaseModel):
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)


@router.post("/paper-previews")
def preview(req: PreviewRequest):
    ws = workspace(write=True)
    with transaction() as conn:
        return create_preview(conn, ws, req.model_dump(), datetime.now(UTC))


@router.post("/paper-bindings")
def create_binding(req: BindRequest, ledger: QuantLedger = Depends(get_quant_ledger)):
    ws = workspace(write=True)
    stale = None
    with transaction() as conn:
        now = datetime.now(UTC)
        try:
            result = bind(conn, ledger, ws, req.model_dump(), now)
        except HTTPException as exc:
            if not isinstance(exc.detail, dict) or exc.detail.get("code") != "preview_stale":
                raise
            stale = exc
        else:
            reconcile_event(conn, ws, result, now)
    if stale:
        raise stale
    return result


@router.get("/paper-bindings")
def bindings(account_id: str | None = None, ledger: QuantLedger = Depends(get_quant_ledger)):
    ws = workspace()
    items = list_bindings(ledger, ws, account_id=account_id) if ws else []
    if ws:
        with transaction() as conn:
            for item in items:
                reconcile_event(conn, ws, item, datetime.now(UTC))
    return {"items": items}


@router.get("/paper-bindings/{binding_id}")
def binding_detail(binding_id: str, ledger: QuantLedger = Depends(get_quant_ledger)):
    ws = workspace()
    items = list_bindings(ledger, ws, binding_id=binding_id) if ws else []
    if not items:
        raise HTTPException(404, detail={"code": "not_found"})
    with transaction() as conn:
        reconcile_event(conn, ws, items[0], datetime.now(UTC))
    return items[0]


@router.post("/paper-bindings/{binding_id}/pause")
def pause(binding_id: str, req: StateRequest, ledger: QuantLedger = Depends(get_quant_ledger)) -> dict[str, Any]:
    return set_paused(ledger, workspace(write=True), binding_id, req.expected_version, True, req.idempotency_key, datetime.now(UTC))


@router.post("/paper-bindings/{binding_id}/resume")
def resume(binding_id: str, req: StateRequest, ledger: QuantLedger = Depends(get_quant_ledger)) -> dict[str, Any]:
    return set_paused(ledger, workspace(write=True), binding_id, req.expected_version, False, req.idempotency_key, datetime.now(UTC))
