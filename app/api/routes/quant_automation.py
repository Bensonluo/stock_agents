"""FastAPI endpoints for paper-trading automation.

Mounted at ``/api/quant`` in ``app/main.py`` next to ``quant.py``, which keeps the
research and manual order endpoints. Exposes:

- ``PUT`` / ``DELETE /oms/accounts/{account_id}/mandate`` — the instruction set the
  automated daily cycle follows for one account
- ``POST /oms/accounts/{account_id}/mark-to-market/live`` — value an account from
  freshly fetched closes instead of operator-supplied prices
- ``POST /oms/daily-cycle`` — run one daily cycle now
- ``GET /oms/daily-cycle/status`` — scheduler configuration and the last cycle's report
- ``GET /oms/daily-cycle/history`` — bounded persisted audit log of daily cycles
- ``GET /oms/accounts/{account_id}/performance`` — live performance attribution, P&L bridge,
  cost decomposition, and benchmark comparison
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.routes.quant import (
    PanelLoader,
    _serialize_account,
    get_panel_loader,
    get_quant_ledger,
)
from app.config import settings
from app.quant.data.corporate_actions import fetch_corporate_actions
from app.quant.data.loader import infer_market, universe_market, unknown_universe_message
from app.quant.data.marks import (
    DEFAULT_MARKS_PERIOD,
    fetch_latest_marks,
    resolve_mark_prices,
)
from app.quant.data.panel import MarketKind
from app.quant.execution.corporate_actions import CorporateActionEvent
from app.quant.execution.cycle_store import (
    DEFAULT_CYCLE_HISTORY_LIMIT,
    MAX_CYCLE_HISTORY_LIMIT,
)
from app.quant.execution.daily_cycle import (
    MAX_LISTED_SYMBOLS,
    CorporateActionsFetcher,
    MarksFetcher,
    PaperCycleBusyError,
    _summarize_action,
    get_paper_cycle_state,
    run_paper_daily_cycle,
)
from app.quant.execution.daily_loop import next_paper_cycle_at
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import DEFAULT_MANDATE_STRATEGIES, PaperMandate
from app.quant.execution.performance import (
    DEFAULT_TOP_SYMBOLS,
    MAX_ANALYTICS_ROWS,
    MAX_TOP_SYMBOLS,
    compute_paper_performance,
    resolve_account_benchmark,
)
from app.quant.service import STRATEGY_CATALOG, sanitize_json
from app.tools.data.fetcher import fetch_benchmark_history
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()

BenchmarkFetcher = Callable[[str], Awaitable[dict[str, Any] | None]]

# ``static`` allocation needs fixed weights the cycle has no way to supply, and a
# biweekly schedule has no stable phase across universes, so neither is offered.
MandateAllocation = Literal["equal", "inv_vol", "risk_parity", "hrp"]
MandateRebalanceFreq = Literal["daily", "weekly", "monthly"]


def get_marks_fetcher() -> MarksFetcher:
    """Dependency providing the latest-close mark fetcher (overridable in tests)."""
    return fetch_latest_marks


def get_corporate_actions_fetcher() -> CorporateActionsFetcher:
    """Dependency providing the corporate-action fetcher (overridable in tests)."""
    return fetch_corporate_actions


def get_benchmark_fetcher() -> BenchmarkFetcher:
    """Dependency providing the benchmark index history fetcher (overridable in tests)."""
    return fetch_benchmark_history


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
    universe: str | None = Field(default=None, description="Preset or index universe ID")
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
    impact_coeff: float = Field(default=0.0, ge=0.0)
    min_trade_notional: float = Field(default=500.0, ge=0.0)
    cash_buffer_pct: float = Field(default=0.01, ge=0.0, lt=1.0)
    # A mandate asks for the fit unless it turns it off.
    fit_target_to_capital: bool = Field(default=True)
    # 0 is the plain top-k; the backtest request takes the same field.
    selection_buffer: float = Field(default=0.0, ge=0.0, le=1.0)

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
        if self.universe is not None and universe_market(self.universe) is None:
            raise ValueError(unknown_universe_message(self.universe))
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
    """Market the mandate trades: that of its named universe, or the one its symbols imply."""
    if req.universe is None:
        return infer_market(req.symbols or [])
    market = universe_market(req.universe)
    if market is None:
        raise ValueError(unknown_universe_message(req.universe))
    return market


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
    actions_fetcher: CorporateActionsFetcher = Depends(get_corporate_actions_fetcher),
) -> dict[str, Any]:
    """Value every holding at its latest published close and record the NAV snapshot.

    The snapshot is dated by the newest mark, so it lands on the trading session the
    prices belong to rather than on the wall clock. Pending corporate actions up to
    that date are applied before valuing so split/dividend ex-dates keep NAV continuous.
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
    as_of = str(resolved.as_of)

    applied_actions: list[dict[str, Any]] = []
    actions_unavailable = False
    start_date = ledger.earliest_open_position_date(account_id)
    if start_date is not None and start_date <= as_of:
        try:
            fetched = await actions_fetcher(held, start_date=start_date, end_date=as_of) or {}
        except Exception as exc:  # noqa: BLE001 - mark still succeeds, surface flag
            logger.warning(
                f"[QuantAPI] corporate-action lookup failed during live mark for {account_id!r}: {exc}"
            )
            actions_unavailable = True
        else:
            flat_events = [event for events in fetched.values() for event in events]
            if flat_events:
                applied = PaperOMS(ledger=ledger).apply_corporate_actions(
                    account_id,
                    flat_events,
                    as_of=as_of,
                    reference_prices=prices,
                )
                applied_actions = [_summarize_action(a) for a in applied[:MAX_LISTED_SYMBOLS]]

    snapshot = PaperOMS(ledger=ledger).mark_to_market(
        account_id,
        prices,
        as_of=as_of,
        reset_t_plus_1=body.reset_t_plus_1,
    )
    mark_dates = {symbol: mark.date for symbol in held if (mark := marks.get(symbol)) is not None}
    return sanitize_json(
        {
            **asdict(snapshot),
            "prices": prices,
            "mark_dates": mark_dates,
            "stale_symbols": resolved.stale,
            "corporate_actions": applied_actions,
            "corporate_actions_unavailable": actions_unavailable,
        }
    )


class CorporateActionItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(..., min_length=1, max_length=20)
    ex_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    action_type: Literal["split", "dividend"]
    value: float = Field(..., gt=0.0)
    source: str = Field(default="manual", min_length=1, max_length=32)
    description: str = Field(default="", max_length=200)


class ApplyCorporateActionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[CorporateActionItemRequest] = Field(..., min_length=1, max_length=100)
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    reference_prices: dict[str, float] | None = None
    dividend_tax_rate: float = Field(default=0.0, ge=0.0, le=0.5)


@router.post("/oms/accounts/{account_id}/corporate-actions")
async def apply_account_corporate_actions(
    account_id: str,
    req: ApplyCorporateActionsRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Manually apply or backfill splits, bonus shares, and cash dividends idempotently."""
    if ledger.get_account(account_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    try:
        events = [
            CorporateActionEvent(
                symbol=item.symbol,
                ex_date=item.ex_date,
                action_type=item.action_type,
                value=item.value,
                source=item.source,
                description=item.description,
            )
            for item in req.events
        ]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    as_of = req.as_of or max(e.ex_date for e in events)
    applied = PaperOMS(ledger=ledger).apply_corporate_actions(
        account_id,
        events,
        as_of=as_of,
        reference_prices=req.reference_prices,
        dividend_tax_rate=req.dividend_tax_rate,
    )
    updated = ledger.get_account(account_id)
    return sanitize_json(
        {
            "account_id": account_id,
            "as_of": as_of,
            "applied_count": len(applied),
            "cash_delta_total": round(sum(a.cash_delta for a in applied), 4),
            "applied": [a.to_dict() for a in applied],
            "account": _serialize_account(updated) if updated is not None else None,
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
    actions_fetcher: CorporateActionsFetcher = Depends(get_corporate_actions_fetcher),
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
            actions_fetcher=actions_fetcher,
            account_id=account_id,
            state=get_paper_cycle_state(),
        )
    except PaperCycleBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/oms/daily-cycle/status")
async def daily_cycle_status(
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Scheduler configuration plus the outcome of the last cycle.

    Hydrates from the persistent SQLite cycle audit table on cold start when the
    in-memory state has no run yet.
    """
    try:
        next_at: datetime | None = next_paper_cycle_at(datetime.now())
    except ValueError:
        # A malformed QUANT_PAPER_DAILY_TIME disabled the scheduler at startup.
        next_at = None
    state = get_paper_cycle_state()
    last_run_at = state.last_run_at
    last_result = state.last_result
    if last_result is None:
        persisted = ledger.get_latest_cycle_run()
        if persisted is not None:
            last_run_at = persisted["ran_at"]
            last_result = persisted["result"]
    return sanitize_json(
        {
            "scheduler": {
                "enabled": settings.quant_paper_daily_enabled,
                "time": settings.quant_paper_daily_time,
                "next_run_at": next_at.isoformat() if next_at is not None else None,
            },
            "last_run_at": last_run_at,
            "last_result": last_result,
            "running": state.running,
        }
    )


@router.get("/oms/daily-cycle/history")
async def daily_cycle_history(
    limit: int = Query(default=DEFAULT_CYCLE_HISTORY_LIMIT, ge=1, le=MAX_CYCLE_HISTORY_LIMIT),
    account_id: str | None = Query(default=None, min_length=1, max_length=64),
    trigger_source: Literal["manual", "scheduled"] | None = Query(default=None),
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Bounded newest-first audit log of persisted paper-trading daily cycles."""
    runs = ledger.list_cycle_runs(
        limit=limit,
        account_id=account_id,
        trigger_source=trigger_source,
        include_result=True,
    )
    return sanitize_json(
        {
            "runs": runs,
            "count": len(runs),
            "limit": limit,
        }
    )


@router.get("/oms/accounts/{account_id}/performance")
async def account_performance_attribution(
    account_id: str,
    benchmark: str | None = Query(default=None, min_length=1, max_length=24),
    top_symbols: int = Query(default=DEFAULT_TOP_SYMBOLS, ge=1, le=MAX_TOP_SYMBOLS),
    ledger: QuantLedger = Depends(get_quant_ledger),
    benchmark_fetcher: BenchmarkFetcher = Depends(get_benchmark_fetcher),
) -> dict[str, Any]:
    """Live portfolio performance, P&L bridge, friction attribution, and benchmark comparison.

    Upstream benchmark outages degrade gracefully (``benchmark_comparison.status="unavailable"``)
    so operators still see full account metrics, P&L reconciliation, and symbol attribution.
    """
    account = ledger.get_account(account_id)
    if account is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")

    mandate = ledger.get_mandate(account_id)
    bm_ticker, bm_source = resolve_account_benchmark(account, mandate, override=benchmark)

    bm_history: dict[str, Any] | None = None
    bm_unavailable = False
    try:
        bm_history = await benchmark_fetcher(bm_ticker)
        if not bm_history:
            bm_unavailable = True
    except Exception as exc:  # noqa: BLE001 - degrade gracefully instead of failing the report
        logger.warning(
            f"[QuantAPI] benchmark history fetch failed for {bm_ticker!r} (account {account_id!r}): {exc}"
        )
        bm_unavailable = True

    report = compute_paper_performance(
        account=account,
        nav_history=ledger.list_nav_history(account_id),
        fills=ledger.list_fills(account_id, limit=MAX_ANALYTICS_ROWS),
        orders=ledger.list_orders(account_id, limit=MAX_ANALYTICS_ROWS),
        corporate_actions=ledger.list_corporate_actions(account_id, limit=MAX_ANALYTICS_ROWS),
        benchmark_history=bm_history,
        benchmark_ticker=bm_ticker,
        benchmark_source=bm_source,
        benchmark_unavailable=bm_unavailable,
        risk_free_rate_annual=settings.risk_free_rate_annual,
        top_symbols_limit=top_symbols,
        history_rows_limit=MAX_ANALYTICS_ROWS,
    )
    return sanitize_json(report)
