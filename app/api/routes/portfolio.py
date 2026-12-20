"""Workspace-scoped observation portfolios and read-only previews."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.api.routes.quant import get_quant_ledger
from app.services.portfolio import service
from app.storage import portfolio_store as store
from app.storage.research_store import workspace

router = APIRouter()


def now():
    return datetime.now(UTC)


def watch_symbols(at):
    from app.services.research.records import list_items

    return sorted({item["symbol"] for item in list_items(status="active", now=at)})


class Create(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    market: str = Field(min_length=1)
    currency: str = Field(min_length=1)
    expected_version: Literal[0] = 0
    idempotency_key: str = Field(min_length=1)


class Position(BaseModel):
    symbol: str
    weight: str


class Positions(BaseModel):
    positions: list[Position]
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1)


class Addition(Position):
    funding: Literal["cash", "proportional"]


class Stress(BaseModel):
    sector: str
    shock: str

    @field_validator("shock")
    @classmethod
    def valid_shock(cls, value: str) -> str:
        try:
            shock = Decimal(value)
            if not shock.is_finite() or shock < -1 or shock > 1:
                raise ValueError("Shock must be between -1 and 1")
        except InvalidOperation as exc:
            raise ValueError("Shock must be a decimal") from exc
        return value


class Scenario(BaseModel):
    add: Addition | None = None
    stress: list[Stress] = Field(default_factory=list)
    window_days: int = Field(default=120, ge=1, le=1000)
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1)


@router.post("/portfolios", status_code=201)
def create_portfolio(body: Create):
    return store.create(body.model_dump(), now())


@router.get("/portfolios")
def portfolios():
    if workspace() is None:
        return {"items": []}
    at = now()
    watch = {"id": "watchlist", "name": "自选", "kind": "watchlist", "symbols": watch_symbols(at)}
    accounts = [{"id": "paper:" + a.account_id, "name": a.name, "kind": "paper"} for a in get_quant_ledger().list_accounts()]
    return {"items": [watch, *store.list_books(), *accounts]}


@router.get("/portfolios/{item_id}")
def portfolio(item_id: str):
    if workspace() is None:
        raise HTTPException(404, detail="Not found")
    if item_id == "watchlist":
        return {"id": item_id, "kind": "watchlist", "symbols": watch_symbols(now())}
    if item_id.startswith("paper:"):
        ledger = get_quant_ledger()
        account = ledger.get_account(item_id[6:])
        if account is None:
            raise HTTPException(404, detail="Not found")
        with ledger._connect() as conn:
            rows = conn.execute("SELECT symbol,shares,last_price,updated_at FROM quant_positions WHERE account_id=? AND shares>0 ORDER BY symbol", (account.account_id,)).fetchall()
        positions = [dict(row) for row in rows]
        return {"id": item_id, "kind": "paper", "name": account.name, "market": account.market, "currency": None, "currency_reason": "not_recorded_in_ledger", "cash": account.cash, "positions": positions, "unpriced": [p["symbol"] for p in positions if not p["last_price"]], "price_time_reason": "position_updated_at_is_not_a_price_timestamp"}
    return store.get(item_id)


@router.put("/portfolios/{item_id}/positions")
def positions(item_id: str, body: Positions):
    return service.update_positions(item_id, body.model_dump(), now())


@router.post("/portfolios/{item_id}/scenario")
def preview(item_id: str, body: Scenario):
    return service.scenario(item_id, body.model_dump(), now())


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: str):
    return store.get_scenario(scenario_id, now())


@router.delete("/scenarios/{scenario_id}", status_code=204)
def cancel(scenario_id: str, expected_version: int = Query(ge=1), idempotency_key: str = Query(min_length=1)):
    store.delete_scenario(scenario_id, expected_version, idempotency_key, now())
