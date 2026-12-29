"""Personal review and confirmed-preference endpoints."""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.routes.quant import get_quant_ledger
from app.services.research import exec_reconciliation, stock_review

router = APIRouter()


def now():
    return datetime.now(UTC)


class PreferenceInput(BaseModel):
    horizons: list[str] = Field(max_length=100)
    metrics: list[str] = Field(max_length=100)
    topics: list[str] = Field(max_length=100)
    expected_version: int = Field(ge=0)


@router.get("/reviews/timeline")
def timeline(symbol: str | None = None, thesis_id: str | None = None,
             plan_id: str | None = None, kind: str | None = None,
             start: date | None = Query(default=None, alias="from"),
             end: date | None = Query(default=None, alias="to"),
             cursor: str | None = None, limit: int = Query(default=20, ge=1, le=50)):
    return stock_review.timeline(now=now(), symbol=symbol, thesis_id=thesis_id,
                                 plan_id=plan_id, kind=kind, start=start, end=end,
                                 cursor=cursor, limit=limit)


@router.get("/reviews/monthly")
def monthly(month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    try:
        return stock_review.monthly(month, now=now(), ledger_factory=get_quant_ledger)
    except ValueError:
        raise HTTPException(422, detail="Invalid month") from None


@router.get("/reviews/accounts/{account_id}/reconciliation")
def reconciliation(account_id: str, start: date | None = Query(default=None, alias="from"),
                   end: date | None = Query(default=None, alias="to"),
                   ledger=Depends(get_quant_ledger)):
    return exec_reconciliation.reconcile(
        account_id, ledger=ledger, now=now(),
        start=start.isoformat() if start else None, end=end.isoformat() if end else None,
    )


def get_review_history():
    """Install an authorized async per-symbol reader as a dependency override."""
    return None


@router.get("/reviews/{check_id}")
async def detail(check_id: str, history=Depends(get_review_history)):
    return await stock_review.detail(check_id, now=now(), fetch_history=history)


@router.get("/preferences")
def preferences():
    return stock_review.preferences(now=now())


@router.put("/preferences")
def put_preferences(body: PreferenceInput):
    return stock_review.save_preferences(body.model_dump(exclude={"expected_version"}),
                                        body.expected_version, now=now())


@router.delete("/preferences")
def delete_preferences(expected_version: int = Query(ge=0)):
    return stock_review.save_preferences(None, expected_version, now=now(), delete=True)
