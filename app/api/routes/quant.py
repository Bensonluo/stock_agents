"""FastAPI endpoints for the Multi-Strategy Multi-Factor Quantitative Trading System.

Mounted at ``/api/quant`` in ``app/main.py``. Exposes:
- ``GET  /catalog`` — factor library, strategies, allocators, and the universes a request may name
- ``POST /factors/evaluate`` — Alphalens multi-horizon factor tearsheets & correlation
- ``POST /backtest`` — causal multi-strategy portfolio backtest & cost/sleeve attribution
- ``POST /walkforward`` — purged & embargoed walk-forward validation + Deflated Sharpe Ratio
- ``POST /oms/accounts``, ``GET /oms/accounts``, ``GET /oms/accounts/{account_id}``
- ``POST /oms/accounts/{account_id}/kill-switch``
- ``POST /oms/accounts/{account_id}/rebalance``
- ``POST /oms/accounts/{account_id}/mark-to-market``

The automation endpoints built on top of the OMS — account mandates, live
mark-to-market, and the daily cycle — live in ``quant_automation.py``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import settings
from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.data.loader import load_market_panel
from app.quant.data.panel import MarketKind, MarketPanel, RebalanceFreq
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
from app.quant.factors.library import DEFAULT_REGISTRY
from app.quant.plans.experiments import store_experiment
from app.quant.portfolio.capital_fit import DEFAULT_MAX_WEIGHT
from app.quant.service import (
    compute_live_target_weights,
    evaluate_factors_on_panel,
    get_quant_catalog,
    run_backtest_on_panel,
    run_walkforward_on_panel,
    sanitize_json,
    strategies_require_fundamentals,
)
from app.quant.strategies.allocator import AllocationMethod
from app.storage.database import get_database

router = APIRouter()

PanelLoader = Callable[..., Awaitable[tuple[MarketPanel, dict[str, Any]]]]
_LEDGER_SINGLETON: QuantLedger | None = None


def get_quant_ledger() -> QuantLedger:
    """Dependency providing the persistent SQLite paper-trading ledger."""
    global _LEDGER_SINGLETON
    if _LEDGER_SINGLETON is None:
        _LEDGER_SINGLETON = QuantLedger(db_path=Path("data/quant_oms.db"))
    return _LEDGER_SINGLETON


def get_panel_loader() -> PanelLoader:
    """Dependency providing the async universe panel loader (overridable in tests)."""
    return load_market_panel


# ── Request Schemas ──────────────────────────────────────────────────────────


class UniverseSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    universe: str | None = Field(default=None, description="Preset or index universe ID")
    symbols: list[str] | None = Field(default=None, max_length=50)
    period: Literal["6mo", "1y", "2y", "5y"] = Field(default="2y")
    sectors: dict[str, str] | None = Field(default=None)
    include_fundamentals: bool | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_selection(self) -> UniverseSelection:
        if not self.universe and not self.symbols:
            raise ValueError("Provide either 'universe' or non-empty 'symbols'")
        return self


class FactorEvalRequest(UniverseSelection):
    factors: list[str] | None = Field(default=None, max_length=25)
    horizons: list[int] = Field(default=[1, 5, 10, 20], min_length=1, max_length=6)
    n_quantiles: int = Field(default=5, ge=2, le=10)
    neutralize_sectors: bool = Field(default=True)
    rebalance_freq: Literal["daily", "weekly", "biweekly", "monthly"] | None = Field(default=None)


class QuantBacktestRequest(UniverseSelection):
    factor_rule: str | None = Field(default=None, exclude_if=lambda value: value is None)
    strategies: list[str] = Field(
        default=["cross_sectional", "dual_momentum", "mean_reversion", "defensive"],
        min_length=1,
        max_length=8,
    )
    allocation_method: AllocationMethod = Field(default="risk_parity")
    rebalance_freq: Literal["daily", "weekly", "biweekly", "monthly"] = Field(default="monthly")
    regime_tilts: bool = Field(default=True)
    target_vol: float | None = Field(default=0.12, gt=0.01, le=1.0)
    initial_cash: float = Field(default=1_000_000.0, gt=0.0)
    impact_coeff: float = Field(default=0.5, ge=0.0, le=5.0)
    turnover_deadband: float = Field(default=0.01, ge=0.0, le=0.25)
    soft_drawdown: float | None = Field(default=0.10, gt=0.0, lt=1.0)
    hard_drawdown: float | None = Field(default=0.20, gt=0.0, lt=1.0)
    max_single_weight: float = Field(default=0.25, gt=0.0, le=1.0)
    max_sector_weight: float | None = Field(default=0.40, gt=0.0, le=1.0)
    # The two order rules a paper account trades under. Both are off unless asked for.
    min_trade_notional: float = Field(default=0.0, ge=0.0)
    cash_buffer_pct: float = Field(default=0.0, ge=0.0, lt=1.0)
    # Fit each target to the equity before any order is drawn, under max_single_weight.
    fit_target_to_capital: bool = Field(default=False)
    # A name a cross-sectional sleeve holds stays while it ranks within k * (1 + buffer).
    selection_buffer: float = Field(default=0.0, ge=0.0, le=1.0)
    # Read the same run at the other three rebalance frequencies too. Costs three
    # more backtests, so a request that does not name it gets the run it had.
    rebalance_neighbours: bool = Field(default=False)
    export_inputs: bool = Field(default=False)
    plan_version_id: str | None = Field(default=None)
    expected_plan_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class WalkForwardRequest(UniverseSelection):
    candidates: list[str] = Field(
        default=["cross_sectional", "dual_momentum", "mean_reversion", "defensive"],
        min_length=1,
        # A candidate may name a selection buffer (`id@buffer=<share>`), so the list holds
        # three candidates and four buffers tried on each.
        max_length=16,
    )
    train_bars: int = Field(default=180, ge=30, le=2000)
    test_bars: int = Field(default=60, ge=10, le=500)
    purge_bars: int = Field(default=5, ge=0, le=60)
    embargo_bars: int = Field(default=5, ge=0, le=60)
    expanding: bool = Field(default=False)
    rebalance_freq: Literal["daily", "weekly", "biweekly", "monthly"] = Field(default="monthly")
    initial_cash: float = Field(default=1_000_000.0, gt=0.0)
    impact_coeff: float = Field(default=0.25, ge=0.0, le=5.0)
    # The three order rules a paper account trades under. All three are off unless
    # asked for: a walk-forward had no deadband before the request took one.
    turnover_deadband: float = Field(default=0.0, ge=0.0, le=0.25)
    min_trade_notional: float = Field(default=0.0, ge=0.0)
    cash_buffer_pct: float = Field(default=0.0, ge=0.0, lt=1.0)
    # Fit each target to the equity before any order is drawn, under fit_max_weight.
    fit_target_to_capital: bool = Field(default=False)
    # The most one kept name may hold once the fit has scaled the names it keeps
    # up: the engine's own cap unless a request names another.
    fit_max_weight: float = Field(default=DEFAULT_MAX_WEIGHT, gt=0.0, le=1.0)
    # Also run every candidate out of sample in every fold and state the probability
    # of backtest overfitting. Off unless asked for: it costs one more backtest per
    # candidate per fold.
    estimate_pbo: bool = Field(default=False)
    export_inputs: bool = Field(default=False)


class CreateAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    initial_cash: float = Field(default=1_000_000.0, gt=0.0)
    market: MarketKind = Field(default="us")


class KillSwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool


class OMSRebalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rebalance_id: str = Field(..., min_length=1, max_length=80)
    as_of: str | None = Field(default=None)
    # Mode A: explicit target weights + market prices
    target_weights: dict[str, float] | None = Field(default=None)
    prices: dict[str, float] | None = Field(default=None)
    sectors: dict[str, str] | None = Field(default=None)
    # Mode B: generate live multi-strategy target weights from universe/symbols
    universe: str | None = Field(default=None)
    symbols: list[str] | None = Field(default=None, max_length=50)
    period: Literal["6mo", "1y", "2y", "5y"] = Field(default="2y")
    strategies: list[str] = Field(
        default=["cross_sectional", "dual_momentum", "mean_reversion", "defensive"],
        min_length=1,
        max_length=8,
    )
    allocation_method: AllocationMethod = Field(default="risk_parity")
    regime_tilts: bool = Field(default=True)
    target_vol: float | None = Field(default=0.12, gt=0.01, le=1.0)
    include_fundamentals: bool | None = Field(default=None)
    # Risk / execution knobs
    max_single_weight: float = Field(default=0.25, gt=0.0, le=1.0)
    max_sector_weight: float | None = Field(default=0.40, gt=0.0, le=1.0)
    max_drawdown_kill_switch: float = Field(default=0.20, gt=0.0, lt=1.0)
    turnover_deadband: float = Field(default=0.005, ge=0.0, le=0.25)
    impact_coeff: float | None = Field(default=None, ge=0.0)
    min_trade_notional: float | None = Field(default=None, ge=0.0)
    cash_buffer_pct: float | None = Field(default=None, ge=0.0, lt=1.0)
    # The paper desk fits the target to the equity unless the request turns it off.
    fit_target_to_capital: bool = Field(default=True)
    selection_buffer: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_mode(self) -> OMSRebalanceRequest:
        has_explicit = self.target_weights is not None and self.prices is not None
        has_signal = bool(self.universe or self.symbols)
        if not has_explicit and not has_signal:
            raise ValueError(
                "Provide either ('target_weights' and 'prices') or ('universe'/'symbols' for live strategy signal)"
            )
        return self


class MarkToMarketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: str | None = Field(default=None)
    prices: dict[str, float] = Field(..., min_length=1)
    reset_t_plus_1: bool = Field(default=True)


# ── Research & Backtest Endpoints ────────────────────────────────────────────


def _plan_run(req: QuantBacktestRequest) -> tuple[str, dict[str, Any]] | None:
    if not req.plan_version_id:
        return None
    if settings.research_workspace_mode != "single":
        raise HTTPException(403, detail={"code": "personal_writes_disabled"})
    if req.expected_plan_version is None or not req.idempotency_key:
        raise HTTPException(422, detail={"code": "plan_run_confirmation_required"})
    params = req.model_dump(exclude={"plan_version_id", "expected_plan_version", "idempotency_key"})
    with get_database()._get_connection() as conn:
        body = json.dumps(req.model_dump(), sort_keys=True, separators=(",", ":"))
        saved = conn.execute(
            "SELECT body, response FROM quant_plan_requests WHERE workspace_id=? AND key=?",
            ("local", req.idempotency_key),
        ).fetchone()
        if saved:
            if saved[0] != body:
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            return body, json.loads(saved[1])
        row = conn.execute(
            "SELECT v.params, v.experiment_id, v.version, v.plan_id "
            "FROM quant_plan_versions v WHERE v.workspace_id=? AND v.id=?",
            ("local", req.plan_version_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "not_found"})
        latest = conn.execute(
            "SELECT MAX(version) FROM quant_plan_versions WHERE workspace_id=? AND plan_id=?",
            ("local", row[3]),
        ).fetchone()[0]
        if row[2] != req.expected_plan_version or latest != req.expected_plan_version:
            from app.quant.plans.service import get_plan

            raise HTTPException(409, detail={"code": "stale_version",
                                             "latest": get_plan(conn, "local", row[3])})
        try:
            stored = QuantBacktestRequest.model_validate(json.loads(row[0])).model_dump(
                exclude={"plan_version_id", "expected_plan_version", "idempotency_key"}
            )
        except ValueError as exc:
            raise HTTPException(422, detail={"code": "unsupported_plan_params"}) from exc
        if stored != params:
            raise HTTPException(409, detail={"code": "plan_version_mismatch"})
        if row[1] is not None:
            raise HTTPException(409, detail={"code": "plan_version_already_run"})
    return body, {}


def _record_experiment(
    kind: str, req: BaseModel, result: dict[str, Any], panel: MarketPanel
) -> dict[str, Any]:
    if settings.research_workspace_mode != "single":
        return {**result, "experiment_id": None}
    with get_database()._get_connection() as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            version_id = getattr(req, "plan_version_id", None)
            if version_id:
                replay = _plan_run(req)
                if replay and replay[1]:
                    return replay[1]
            snapshot = result.get("input_snapshot") or {
                "market": panel.market,
                "symbols": list(panel.symbols),
                "panel_fingerprint": panel_fingerprint(panel),
                "panel_fingerprint_version": "stock-agents-walkforward-panel-v2",
            }
            record = store_experiment(
                conn, "local", kind, req.model_dump(), {**result, "input_snapshot": snapshot},
                datetime.now(UTC), commit=False,
            )
            response = {**result, "experiment_id": record["id"]}
            if version_id:
                conn.execute(
                    "UPDATE quant_plan_versions SET experiment_id=? WHERE workspace_id=? AND id=?",
                    (record["id"], "local", version_id),
                )
                conn.execute(
                    "INSERT INTO quant_plan_requests VALUES (?, ?, ?, ?)",
                    ("local", req.idempotency_key, replay[0], json.dumps(response, allow_nan=False)),
                )
    return response


@router.get("/catalog")
async def quant_catalog() -> dict[str, Any]:
    """List factors, strategies, allocators, preset universes and index universes."""
    return get_quant_catalog()


def _needs_fundamentals(
    factor_names: list[str] | None,
    explicit: bool | None,
) -> bool:
    if explicit is not None:
        return explicit
    if not factor_names:
        return False
    for name in factor_names:
        try:
            if DEFAULT_REGISTRY.get(name).requires_fundamentals:
                return True
        except KeyError:
            continue
    return False


def _needs_fundamentals_for_strategies(
    strategy_ids: list[str],
    explicit: bool | None,
) -> bool:
    if explicit is not None:
        return explicit
    return strategies_require_fundamentals(strategy_ids)


@router.post("/factors/evaluate")
async def evaluate_factors_endpoint(
    req: FactorEvalRequest,
    loader: PanelLoader = Depends(get_panel_loader),
) -> dict[str, Any]:
    """Evaluate cross-sectional factors across multiple holding horizons (Alphalens-grade)."""
    try:
        panel, data_meta = await loader(
            universe=req.universe,
            symbols=req.symbols,
            period=req.period,
            sectors=req.sectors,
            include_fundamentals=_needs_fundamentals(req.factors, req.include_fundamentals),
        )
        result = evaluate_factors_on_panel(
            panel,
            factor_names=req.factors,
            horizons=req.horizons,
            n_quantiles=req.n_quantiles,
            neutralize_sectors=req.neutralize_sectors,
            rebalance_freq=req.rebalance_freq,
        )
        return _record_experiment("factor", req, {"data_meta": sanitize_json(data_meta), **result}, panel)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/backtest")
async def quant_backtest_endpoint(
    req: QuantBacktestRequest,
    loader: PanelLoader = Depends(get_panel_loader),
) -> dict[str, Any]:
    """Run a causal multi-strategy portfolio backtest with full cost and sleeve attribution."""
    replay = _plan_run(req)
    if replay and replay[1]:
        return replay[1]
    if req.factor_rule is not None:
        if req.factor_rule not in DEFAULT_REGISTRY.names():
            raise HTTPException(400, detail={"code": "factor_not_registered"})
        if not req.plan_version_id:
            raise HTTPException(400, detail={"code": "factor_rule_requires_plan"})
    try:
        panel, data_meta = await loader(
            universe=req.universe,
            symbols=req.symbols,
            period=req.period,
            sectors=req.sectors,
            include_fundamentals=(
                _needs_fundamentals([req.factor_rule], req.include_fundamentals)
                if req.factor_rule is not None else
                _needs_fundamentals_for_strategies(req.strategies, req.include_fundamentals)
            ),
        )
        result = run_backtest_on_panel(
            panel,
            strategy_ids=["cross_sectional"] if req.factor_rule is not None else req.strategies,
            allocation_method=req.allocation_method,
            rebalance_freq=req.rebalance_freq,
            regime_tilts=req.regime_tilts,
            target_vol=req.target_vol,
            initial_cash=req.initial_cash,
            impact_coeff=req.impact_coeff,
            turnover_deadband=req.turnover_deadband,
            soft_drawdown=req.soft_drawdown,
            hard_drawdown=req.hard_drawdown,
            max_single_weight=req.max_single_weight,
            max_sector_weight=req.max_sector_weight,
            min_trade_notional=req.min_trade_notional,
            cash_buffer_pct=req.cash_buffer_pct,
            fit_target_to_capital=req.fit_target_to_capital,
            selection_buffer=req.selection_buffer,
            rebalance_neighbours=req.rebalance_neighbours,
            **({"factor_names": [req.factor_rule]} if req.factor_rule is not None else {}),
        )
        if req.factor_rule is not None:
            result.setdefault("manifest", {}).setdefault("config", {})["factor_mapping"] = {
                "factor": req.factor_rule, "strategy": f"factor_rule:{req.factor_rule}",
                "direction": "assumed_higher",
            }
        if req.export_inputs:
            from app.quant.backtest.walkforward_archive import export_panel_archive

            snapshot = {
                "market": panel.market,
                "symbols": list(panel.symbols),
                "panel_fingerprint": panel_fingerprint(panel),
                "panel_fingerprint_version": "stock-agents-walkforward-panel-v2",
                "backtest_config": req.model_dump(),
            }
            result["input_snapshot"] = snapshot
            try:
                result["input_archive"] = export_panel_archive(panel, snapshot, result)
            except (ValueError, OSError, TypeError):
                result["input_archive"] = {
                    "status": "unavailable", "reason": "archive_creation_failed",
                }
        return _record_experiment("fixed_combination", req, {"data_meta": sanitize_json(data_meta), **result}, panel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/walkforward")
async def quant_walkforward_endpoint(
    req: WalkForwardRequest,
    response: Response,
    loader: PanelLoader = Depends(get_panel_loader),
) -> dict[str, Any]:
    """Run purged & embargoed walk-forward model selection with Deflated Sharpe Ratio."""
    try:
        panel, data_meta = await loader(
            universe=req.universe,
            symbols=req.symbols,
            period=req.period,
            sectors=req.sectors,
            include_fundamentals=_needs_fundamentals_for_strategies(
                req.candidates, req.include_fundamentals
            ),
        )
        freq: RebalanceFreq = req.rebalance_freq
        result = run_walkforward_on_panel(
            panel,
            candidates=req.candidates,
            train_bars=req.train_bars,
            test_bars=req.test_bars,
            purge_bars=req.purge_bars,
            embargo_bars=req.embargo_bars,
            expanding=req.expanding,
            rebalance_freq=freq,
            initial_cash=req.initial_cash,
            impact_coeff=req.impact_coeff,
            turnover_deadband=req.turnover_deadband,
            min_trade_notional=req.min_trade_notional,
            cash_buffer_pct=req.cash_buffer_pct,
            fit_target_to_capital=req.fit_target_to_capital,
            fit_max_weight=req.fit_max_weight,
            estimate_pbo=req.estimate_pbo,
            export_inputs=req.export_inputs,
            benchmark_meta=data_meta.get("benchmark"),
            membership_meta=data_meta.get("membership"),
        )
        if req.export_inputs:
            response.headers["Cache-Control"] = "no-store"
        return _record_experiment("walk_forward", req, {"data_meta": sanitize_json(data_meta), **result}, panel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── Paper Trading OMS Endpoints ──────────────────────────────────────────────


def _serialize_account(acct: Any) -> dict[str, Any]:
    equity = acct.equity_at_prices({})
    return sanitize_json(
        {
            "account_id": acct.account_id,
            "name": acct.name,
            "market": acct.market,
            "initial_cash": acct.initial_cash,
            "cash": round(acct.cash, 4),
            "equity": round(equity, 4),
            "peak_equity": round(acct.peak_equity, 4),
            "drawdown": (
                round(max(0.0, (acct.peak_equity - equity) / acct.peak_equity), 6)
                if acct.peak_equity > 0
                else 0.0
            ),
            "kill_switch_active": acct.kill_switch_active,
            "positions": [
                {
                    "symbol": p.symbol,
                    "shares": p.shares,
                    "avg_cost": round(p.avg_cost, 6),
                    "bought_today": p.bought_today,
                    "last_price": round(p.last_price, 6),
                    "market_value": round(p.market_value, 4),
                    "unrealized_pnl": round(p.unrealized_pnl, 4),
                }
                for p in acct.positions.values()
            ],
        }
    )


@router.post("/oms/accounts")
async def create_oms_account(
    req: CreateAccountRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Create a persistent paper-trading portfolio account."""
    try:
        acct = ledger.create_account(
            account_id=req.account_id,
            name=req.name,
            initial_cash=req.initial_cash,
            market=req.market,
        )
        return _serialize_account(acct)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409, detail=f"Account {req.account_id!r} already exists"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/oms/accounts")
async def list_oms_accounts(
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """List all paper-trading accounts with current cash, NAV, and positions."""
    return {"accounts": [_serialize_account(a) for a in ledger.list_accounts()]}


@router.get("/oms/accounts/{account_id}")
async def get_oms_account_detail(
    account_id: str,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Fetch complete account state, orders, fills, and NAV history."""
    acct = ledger.get_account(account_id)
    if acct is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")
    mandate = ledger.get_mandate(account_id)
    return sanitize_json(
        {
            "account": _serialize_account(acct),
            # The daily-cycle instruction set (``quant_automation.py``); None when unset.
            "mandate": mandate.to_dict() if mandate is not None else None,
            "orders": ledger.list_orders(account_id, limit=200),
            "fills": ledger.list_fills(account_id, limit=200),
            "nav_history": ledger.list_nav_history(account_id),
            "corporate_actions": ledger.list_corporate_actions(account_id, limit=100),
        }
    )


@router.post("/oms/accounts/{account_id}/kill-switch")
async def set_oms_kill_switch(
    account_id: str,
    req: KillSwitchRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Toggle emergency kill switch (blocks buys while permitting risk-reducing sells)."""
    try:
        acct = ledger.set_kill_switch(account_id, active=req.active)
        return _serialize_account(acct)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/oms/accounts/{account_id}/rebalance")
async def rebalance_oms_account(
    account_id: str,
    req: OMSRebalanceRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
    loader: PanelLoader = Depends(get_panel_loader),
) -> dict[str, Any]:
    """Execute an idempotent rebalance via explicit weights or live multi-strategy signals."""
    acct = ledger.get_account(account_id)
    if acct is None:
        raise HTTPException(status_code=404, detail=f"Unknown account_id: {account_id!r}")

    as_of = req.as_of or datetime.now(UTC).strftime("%Y-%m-%d")
    signal_meta: dict[str, Any] | None = None
    adv_notional: dict[str, float] | None = None
    daily_vols: dict[str, float] | None = None
    sectors = req.sectors

    try:
        if req.target_weights is not None and req.prices is not None:
            target_weights = req.target_weights
            prices = req.prices
        else:
            panel, data_meta = await loader(
                universe=req.universe,
                symbols=req.symbols,
                period=req.period,
                sectors=req.sectors,
                include_fundamentals=_needs_fundamentals_for_strategies(
                    req.strategies, req.include_fundamentals
                ),
            )
            target_weights, prices, adv_notional, daily_vols, alloc_meta = (
                compute_live_target_weights(
                    panel,
                    strategy_ids=req.strategies,
                    allocation_method=req.allocation_method,
                    regime_tilts=req.regime_tilts,
                    target_vol=req.target_vol,
                    selection_buffer=req.selection_buffer,
                )
            )
            sectors = sectors or dict(panel.sectors)
            signal_meta = {"data_meta": data_meta, **alloc_meta}

        from app.backtest.costs import CN_STOCK, US_STOCK
        from app.quant.execution.broker import PaperBroker

        mandate = ledger.get_mandate(account_id)
        impact = req.impact_coeff if req.impact_coeff is not None else (
            mandate.impact_coeff if mandate else 0.0
        )
        minimum = req.min_trade_notional if req.min_trade_notional is not None else (
            mandate.min_trade_notional if mandate else 500.0
        )
        buffer = req.cash_buffer_pct if req.cash_buffer_pct is not None else (
            mandate.cash_buffer_pct if mandate else 0.01
        )
        deadband = req.turnover_deadband if "turnover_deadband" in req.model_fields_set else (
            mandate.turnover_deadband if mandate else req.turnover_deadband
        )
        fit = req.fit_target_to_capital if "fit_target_to_capital" in req.model_fields_set else (
            mandate.fit_target_to_capital if mandate else req.fit_target_to_capital
        )
        oms = PaperOMS(
            ledger=ledger,
            broker=PaperBroker(
                cost_model=CN_STOCK if acct.market == "cn" else US_STOCK,
                impact_coeff=impact,
            ),
            risk_gate=PreTradeRiskGate(
                PreTradeRiskLimits(
                    max_single_order_pct=max(req.max_single_weight, 0.25),
                    max_single_weight=req.max_single_weight,
                    max_sector_weight=req.max_sector_weight,
                    max_drawdown_kill_switch=req.max_drawdown_kill_switch,
                )
            ),
            rebalance_config=RebalanceConfig(
                turnover_deadband=deadband,
                min_trade_notional=minimum,
                cash_buffer_pct=buffer,
                fit_target_to_capital=fit,
                fit_max_weight=req.max_single_weight,
            ),
        )
        from app.quant.execution.trace import binding_for

        binding = binding_for(ledger, account_id)
        report = oms.rebalance_to_weights(
            account_id,
            target_weights,
            prices,
            rebalance_id=req.rebalance_id,
            as_of=as_of,
            sectors=sectors,
            adv_notional=adv_notional,
            daily_vols=daily_vols,
            trace_payload={
                "account_id": account_id, "cycle_date": as_of, "kind": "manual",
                "binding_id": binding.get("id") if binding else None,
                "plan_version": binding.get("plan_version") if binding else None,
                "time_precision": "date_only",
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    updated_acct = ledger.get_account(account_id)
    from app.quant.execution.trace import execution_snapshot, save_trace

    binding = binding_for(ledger, account_id)
    execution = execution_snapshot(acct, target_weights, prices, oms._rules, report, updated_acct, "manual")
    save_trace(ledger, {
        "account_id": account_id, "cycle_date": as_of, "kind": "manual", "status": "completed",
        "time_precision": "date_only", "recorded_at": datetime.now(UTC).isoformat(),
        "signal_cutoff_at": None, "data_cutoff": None, "input_fingerprint": None,
        "binding_id": binding.get("id") if binding else None,
        "plan_version": binding.get("plan_version") if binding else None,
        "close_marks": [], "manual_interventions": [{"rebalance_id": req.rebalance_id}],
        **execution,
    })
    return sanitize_json(
        {
            "rebalance_id": report.rebalance_id,
            "account": _serialize_account(updated_acct) if updated_acct is not None else None,
            "target_weights": target_weights,
            "planned_orders": [
                {
                    "client_order_id": o.client_order_id,
                    "symbol": o.symbol,
                    "side": o.side,
                    "shares": o.shares,
                    "reference_price": o.reference_price,
                    "estimated_notional": o.estimated_notional,
                }
                for o in report.planned_orders
            ],
            "fills": [
                {
                    "client_order_id": f.client_order_id,
                    "symbol": f.symbol,
                    "side": f.side,
                    "shares": f.shares,
                    "fill_price": f.fill_price,
                    "gross_value": f.gross_value,
                    "commission_and_tax": f.commission_and_tax,
                    "slippage_cost": f.slippage_cost,
                    "impact_cost": f.impact_cost,
                    "realized_pnl": f.realized_pnl,
                }
                for f in report.fills
            ],
            "rejected": [
                {
                    "client_order_id": r.order.client_order_id,
                    "symbol": r.order.symbol,
                    "side": r.order.side,
                    "shares": r.order.shares,
                    "violations": list(r.violations),
                }
                for r in report.rejected
            ],
            "nav_snapshot": report.nav_snapshot,
            "signal_meta": signal_meta,
            "lot_fit": report.lot_fit_reading(),
            "capital_fit": report.capital_fit_reading(),
            "blocked_orders": report.blocked_orders_reading(),
        }
    )


@router.post("/oms/accounts/{account_id}/mark-to-market")
async def mark_to_market_oms_account(
    account_id: str,
    req: MarkToMarketRequest,
    ledger: QuantLedger = Depends(get_quant_ledger),
) -> dict[str, Any]:
    """Record daily mark-to-market NAV snapshot and optionally clear CN T+1 locks."""
    as_of = req.as_of or datetime.now(UTC).strftime("%Y-%m-%d")
    try:
        oms = PaperOMS(ledger=ledger)
        snap = oms.mark_to_market(
            account_id,
            req.prices,
            as_of=as_of,
            reset_t_plus_1=req.reset_t_plus_1,
        )
        return sanitize_json(snap)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
