"""Read paper execution traces and recorded holding deviations."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.routes.quant import get_quant_ledger
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.trace import list_traces

router = APIRouter(prefix="/oms")


@router.get("/accounts/{account_id}/trace")
def account_trace(
    account_id: str,
    date_: Annotated[date | None, Query(alias="date")] = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    ledger: QuantLedger = Depends(get_quant_ledger),
):
    if ledger.get_account(account_id) is None:
        raise HTTPException(status_code=404, detail="Unknown account")
    if date_ and (start or end):
        raise HTTPException(status_code=422, detail="Use date or from/to")
    start = date_ or start
    end = date_ or end
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="Invalid date range")
    return {"traces": list_traces(ledger, account_id, str(start) if start else None,
                                  str(end) if end else None)}


@router.get("/accounts/{account_id}/deviations")
def account_deviations(
    account_id: str,
    date_: Annotated[date | None, Query(alias="date")] = None,
    ledger: QuantLedger = Depends(get_quant_ledger),
):
    if ledger.get_account(account_id) is None:
        raise HTTPException(status_code=404, detail="Unknown account")
    day = str(date_) if date_ else None
    traces = list_traces(ledger, account_id, day, day)
    latest = traces[0] if traces else None
    incomplete = bool(latest and latest.get("status") == "incomplete")
    rows = (latest.get("explanations") or []) if incomplete else next(
        (trace.get("explanations") for trace in traces if trace.get("explanations")), []
    )
    if incomplete:
        rows = [{**row, "status": "pending_review"} for row in rows]
    return {"deviations": rows, "pending_review": incomplete,
            "review_reason": "trace_incomplete" if incomplete else None}
