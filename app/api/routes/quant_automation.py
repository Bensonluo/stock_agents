"""FastAPI endpoints for paper-trading automation.

Mounted at ``/api/quant`` in ``app/main.py`` next to ``quant.py``, which keeps the
research and manual order endpoints. Exposes:

- ``PUT`` / ``DELETE /oms/accounts/{account_id}/mandate`` — the instruction set the
  automated daily cycle follows for one account
- ``POST /oms/accounts/{account_id}/mark-to-market/live`` — value an account from
  freshly fetched closes instead of operator-supplied prices
- ``POST /oms/daily-cycle`` — run one daily cycle now
- ``GET /oms/daily-cycle/status`` — scheduler configuration and the last cycle's report
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.routes.quant import PanelLoader, get_panel_loader, get_quant_ledger
from app.config import settings
from app.quant.data.loader import PRESET_UNIVERSES, infer_market
from app.quant.data.marks import (
    DEFAULT_MARKS_PERIOD,
    fetch_latest_marks,
    resolve_mark_prices,
)
from app.quant.data.panel import MarketKind
from app.quant.execution.daily_cycle import (
    MAX_LISTED_SYMBOLS,
    MarksFetcher,
    PaperCycleBusyError,
    get_paper_cycle_state,
    run_paper_daily_cycle,
)
from app.quant.execution.daily_loop import next_paper_cycle_at
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import DEFAULT_MANDATE_STRATEGIES, PaperMandate
from app.quant.service import STRATEGY_CATALOG, sanitize_json
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()

# ``static`` allocation needs fixed weights the cycle has no way to supply, and a
# biweekly schedule has no stable phase across universes, so neither is offered.
MandateAllocation = Literal["equal", "inv_vol", "risk_parity", "hrp"]
MandateRebalanceFreq = Literal["daily", "weekly", "monthly"]


def get_marks_fetcher() -> MarksFetcher:
    """Dependency providing the latest-close mark fetcher (overridable in tests)."""
    return fetch_latest_marks


def _tidy(items: list[Any], *, upper: bool) -> list[Any]:
    """Trim and case-fold string identifiers, dropping blank ones; keep the rest as-is.

    Non-string items are passed through untouched so the field validation, not this
    helper, decides whether they are acceptable.
    """
    tidy_items: list[Any] = []
    for item in items:
        if not isinstance(item, str):
            tidy_items.append(item)
            continue
        text = item.strip()
        if text:
            tidy_items.append(text.upper() if upper else text.lower())
    return tidy_items


class PaperMandateRequest(BaseModel):
    """Instruction set stored on an account for the automated daily cycle."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=True)
    universe: str | None = Field(default=None, description="Preset universe ID")
    symbols: list[str] | None = Field(default=None, max_length=50)
    period: Literal["6mo", "1y", "2y", "5y"] = Field(default="2y")
    strategies: list[str] = Field(
        default=list(DEFAULT_MANDATE_STRATEGIES), min_length=1, max_length=8
    )
    allocation_method: MandateAllocation = Field(default="risk_parity")
    rebalance_freq: MandateRebalanceFreq = Field(default="monthly")
    regime_tilts: bool = Field(default=True)
    target_vol: float | None = Field(default=0.12, gt=0.01, le=1.0)
    soft_drawdown: float | None = Field(default=0.10, gt=0.0, lt=1.0)
    hard_drawdown: float | None = Field(default=0.20, gt=0.0, lt=1.0)
    max_single_weight: float = Field(default=0.25, gt=0.0, le=1.0)
    max_sector_weight: float | None = Field(default=0.40, gt=0.0, le=1.0)
    max_drawdown_kill_switch: float = Field(default=0.20, gt=0.0, lt=1.0)
    turnover_deadband: float = Field(default=0.005, ge=0.0, le=0.25)

    @model_validator(mode="before")
    @classmethod
    def _normalize_identifiers(cls, data: Any) -> Any:
        """Fold symbol and strategy identifiers before they are checked."""
        if not isinstance(data, dict):
            return data
        cleaned = dict(data)
        for key, upper in (("symbols", True), ("strategies", False)):
            if isinstance(cleaned.get(key), list):
                cleaned[key] = _tidy(cleaned[key], upper=upper)
        return cleaned

    @model_validator(mode="after")
    def _validate_mandate(self) -> PaperMandateRequest:
        if bool(self.universe) == bool(self.symbols):
            raise ValueError("Provide either 'universe' or non-empty 'symbols', not both")
        if self.universe is not None and self.universe not in PRESET_UNIVERSES:
            raise ValueError(
                f"Unknown preset universe {self.universe!r}. "
                f"Available: {sorted(PRESET_UNIVERSES)}"
            )
        unknown = sorted(set(self.strategies) - set(STRATEGY_CATALOG))
        if unknown:
            raise ValueError(f"Unknown strategies {unknown}. Available: {sorted(STRATEGY_CATALOG)}")
        if (self.soft_drawdown is None) != (self.hard_drawdown is None):
            raise ValueError("soft_drawdown and hard_drawdown must be set together")
        if (
            self.soft_drawdown is not None
            and self.hard_drawdown is not None
            and self.hard_drawdown <= self.soft_drawdown
        ):
            raise ValueError("hard_drawdown must be greater than soft_drawdown")
        return self

    def to_mandate(self) -> PaperMandate:
        """The stored form of the request."""
        fields = self.model_dump()
        return PaperMandate(
            symbols=tuple(self.symbols or ()),
            strategies=tuple(self.strategies),
            **{key: value for key, value in fields.items() if key not in ("symbols", "strategies")},
        )


def _mandate_market(req: PaperMandateRequest) -> MarketKind:
    """Market the mandate trades: the preset's, or the one its symbol list implies."""
    if req.universe is not None:
        return PRESET_UNIVERSES[req.universe].market
    return infer_market(req.symbols or [])


@router.put("/oms/accounts/{account_id}/mandate")
async def set_account_mandate(
    account_id: str,
    req: PaperMandateRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Create or replace the mandate the automated daily cycle follows for one account."""
    account = ledger.get_account(account_id)
    if account is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    market = _mandate_market(req)
    if market != account.market:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Mandate trades the {market!r} market but account {account_id!r} "
                f"is a {account.market!r} account"
            ),
        )
    mandate = ledger.set_mandate(account_id, req.to_mandate())
    return {"account_id": account_id, "mandate": mandate.to_dict()}


@router.delete("/oms/accounts/{account_id}/mandate")
async def delete_account_mandate(
    account_id: str,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Detach the mandate; the account, its positions, and its history are untouched."""
    if ledger.get_account(account_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    return {"account_id": account_id, "mandate": None, "deleted": ledger.delete_mandate(account_id)}


class LiveMarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # History window searched for each symbol's latest published close.
    period: Literal["1mo", "3mo", "6mo", "1y"] = Field(default=DEFAULT_MARKS_PERIOD)
    reset_t_plus_1: bool = Field(default=True)


@router.post("/oms/accounts/{account_id}/mark-to-market/live")
async def mark_to_market_live(
    account_id: str,
    req: LiveMarkRequest | None = None,
    ledger: QuantLedger = Depends(get_quant_ledger),
    marks_fetcher: MarksFetcher = Depends(get_marks_fetcher),
) -> dict[str, Any]:
    """Value every holding at its latest published close and record the NAV snapshot.

    The snapshot is dated by the newest mark, so it lands on the trading session the
    prices belong to rather than on the wall clock. A holding whose mark is older is
    still valued and listed under ``stale_symbols``; a holding with no mark at all is
    an error rather than a silently reused price.
    """
    account = ledger.get_account(account_id)
    if account is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    held = sorted(account.positions)
    if not held:
        raise HTTPException(status_code=400, detail=f"Account {account_id!r} holds no positions")

    body = req or LiveMarkRequest()
    try:
        marks = await marks_fetcher(held, period=body.period) or {}
    except Exception as exc:  # noqa: BLE001 - surfaced as an upstream outage, never a 500
        logger.exception(f"[QuantAPI] live mark fetch failed for account {account_id!r}")
        raise HTTPException(
            status_code=503, detail="Market data for the live mark is unavailable"
        ) from exc

    resolved = resolve_mark_prices(held, marks)
    if resolved.missing:
        raise HTTPException(
            status_code=400,
            detail=f"No market mark found for symbols: {resolved.missing[:MAX_LISTED_SYMBOLS]}",
        )
    prices = resolved.prices
    snapshot = PaperOMS(ledger=ledger).mark_to_market(
        account_id,
        prices,
        as_of=resolved.as_of,
        reset_t_plus_1=body.reset_t_plus_1,
    )
    mark_dates = {symbol: mark.date for symbol in held if (mark := marks.get(symbol)) is not None}
    return sanitize_json(
        {
            **asdict(snapshot),
            "prices": prices,
            "mark_dates": mark_dates,
            "stale_symbols": resolved.stale,
        }
    )


class DailyCycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Omit to run every account that carries a mandate.
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


@router.post("/oms/daily-cycle")
async def run_daily_cycle_endpoint(
    req: DailyCycleRequest | None = None,
    ledger: QuantLedger = Depends(get_quant_ledger),
    loader: PanelLoader = Depends(get_panel_loader),
    marks_fetcher: MarksFetcher = Depends(get_marks_fetcher),
) -> dict[str, Any]:
    """Run one paper-trading daily cycle now and return its per-account report.

    Account-level problems are reported inside the result; only a cycle already in
    flight is refused, so a double click cannot trade an account twice.
    """
    account_id = req.account_id if req is not None else None
    if account_id is not None and ledger.get_account(account_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    try:
        return await run_paper_daily_cycle(
            ledger=ledger,
            loader=loader,
            marks_fetcher=marks_fetcher,
            account_id=account_id,
            state=get_paper_cycle_state(),
        )
    except PaperCycleBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/oms/daily-cycle/status")
async def daily_cycle_status() -> dict[str, Any]:
    """Scheduler configuration plus the outcome of the last cycle."""
    try:
        next_at: datetime | None = next_paper_cycle_at(datetime.now())
    except ValueError:
        # A malformed QUANT_PAPER_DAILY_TIME disabled the scheduler at startup.
        next_at = None
    state = get_paper_cycle_state()
    return sanitize_json(
        {
            "scheduler": {
                "enabled": settings.quant_paper_daily_enabled,
                "time": settings.quant_paper_daily_time,
                "next_run_at": next_at.isoformat() if next_at is not None else None,
            },
            "last_run_at": state.last_run_at,
            "last_result": state.last_result,
            "running": state.running,
        }
    )
