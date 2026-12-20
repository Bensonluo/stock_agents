"""Automated paper-trading daily cycle: mark every mandated account and, when due,
trade it toward a freshly computed signal.

The cycle mirrors the backtest engine's execution semantics so a paper account
tracks the strategy defined by its mandate:

- a signal computed on bar ``t`` (the last bar of a scheduling period) is executed
  at bar ``t+1``'s open, sells first;
- the account is then valued at that bar's close;
- re-running on the same trading date never applies a second rebalance;
- a mandate saved since the account's last rebalance is built at the next cycle,
  whatever the schedule, and acknowledged so it is not built twice.

Every account is isolated: a failure in one (or in one universe load) is reported
and never stops the others.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, cast

import numpy as np

from app.quant.data.corporate_actions import fetch_corporate_actions
from app.quant.data.loader import load_market_panel
from app.quant.data.marks import DEFAULT_MARKS_PERIOD, SymbolMark, fetch_latest_marks
from app.quant.data.panel import MarketPanel, RebalanceFreq
from app.quant.execution.corporate_actions import AppliedCorporateAction, CorporateActionEvent
from app.quant.execution.cycle_data import cycle_data_meta, with_data_meta
from app.quant.execution.cycle_store import TRIGGER_SOURCE_MANUAL
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import PortfolioAccount
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
from app.quant.portfolio.risk_overlay import drawdown_risk_scale
from app.quant.service import (
    compute_live_target_weights,
    sanitize_json,
    strategies_require_fundamentals,
)
from app.quant.strategies.allocator import AllocationMethod
from app.utils.logging import get_logger

logger = get_logger(__name__)

PanelLoader = Callable[..., Awaitable[tuple[MarketPanel, dict[str, Any]]]]
MarksFetcher = Callable[..., Awaitable[Mapping[str, SymbolMark | None]]]
CorporateActionsFetcher = Callable[..., Awaitable[Mapping[str, Sequence[CorporateActionEvent]]]]

STATUS_MARKED = "marked"
STATUS_REBALANCED = "rebalanced"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

# Defensive exposure floor shared with the backtest engine and the meta-allocator.
DRAWDOWN_MIN_EXPOSURE = 0.25
# Per-symbol diagnostic lists in a report are capped to keep responses bounded.
MAX_LISTED_SYMBOLS = 20
MAX_ERROR_CHARS = 300

# What made a cycle trade an account. The schedule comes first; a mandate saved
# since the account's last rebalance is built off schedule at the next cycle.
TRIGGER_SCHEDULE = "schedule"
TRIGGER_MANDATE_SAVED = "mandate_saved"


class PaperCycleBusyError(RuntimeError):
    """A cycle was requested while another one is still running.

    Kept apart from other failures so callers can answer "try again later" only
    for a genuine overlap.
    """


def auto_rebalance_id(as_of: str) -> str:
    """Deterministic rebalance id of the automated cycle for one trading date."""
    return f"auto-{as_of}"


def is_execution_day(panel: MarketPanel, freq: RebalanceFreq) -> bool:
    """True when the backtest engine would trade on the panel's last bar.

    The engine executes, at bar ``t+1``, the signal computed on the last bar of a
    scheduling period. So the last bar is an execution day exactly when the bar
    before it closes a period.
    """
    dates = panel.dates
    if len(dates) < 2:
        return False
    return bool(panel.rebalance_dates(freq).isin([dates[-2]]).any())


def _rebalance_trigger(
    ledger: QuantLedger, account_id: str, mandate: PaperMandate, panel: MarketPanel
) -> str | None:
    """Why this cycle trades the account, or ``None`` when it only marks it.

    A due scheduled rebalance also settles a mandate saved the same day, so the
    account is not traded twice on consecutive days.
    """
    # A new binding cannot trade an opening that preceded its confirmation.
    with ledger._connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_paper_bindings'"
        ).fetchone()
        row = conn.execute(
            "SELECT payload_json FROM quant_paper_bindings WHERE account_id=?", (account_id,)
        ).fetchone() if exists else None
    if row is not None:
        import json
        from zoneinfo import ZoneInfo

        bound = json.loads(row["payload_json"])["binding"]
        created = datetime.fromisoformat(bound["created_at"])
        market_zone = ZoneInfo("Asia/Shanghai" if panel.market == "cn" else "America/New_York")
        if panel.dates[-1].date() <= created.astimezone(market_zone).date():
            return None
    if is_execution_day(panel, mandate.rebalance_freq):
        return TRIGGER_SCHEDULE
    if ledger.needs_build(account_id):
        return TRIGGER_MANDATE_SAVED
    return None


def _empty_report(account_id: str, as_of: str | None) -> dict[str, Any]:
    return {
        "account_id": account_id,
        "status": STATUS_MARKED,
        "as_of": as_of,
        "reason": None,
        "error": None,
        "nav": None,
        "rebalance_due": False,
        "rebalance_id": None,
        "rebalance_trigger": None,
        "fills": 0,
        "rejected": 0,
        "rejected_orders": [],
        "blocked_symbols": [],
        "drawdown": 0.0,
        "drawdown_breach": False,
        "missing_symbols": [],
        "stale_symbols": [],
        "corporate_actions": [],
        "corporate_actions_unavailable": False,
        "signal_meta": {},
    }


def _fail(report: dict[str, Any], reason: str, *, error: str | None = None) -> dict[str, Any]:
    return {**report, "status": STATUS_FAILED, "reason": reason, "error": error}


def _skip(account_id: str, reason: str) -> dict[str, Any]:
    return {**_empty_report(account_id, None), "status": STATUS_SKIPPED, "reason": reason}


def _describe(exc: BaseException) -> str:
    return (str(exc).strip() or type(exc).__name__)[:MAX_ERROR_CHARS]


def _result(ran_at: datetime, reports: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {"total": len(reports), "marked": 0, "rebalanced": 0, "skipped": 0, "failed": 0}
    for report in reports:
        summary[str(report["status"])] += 1
    as_of_values = [str(r["as_of"]) for r in reports if r["as_of"]]
    return sanitize_json(
        {
            "ran_at": ran_at.isoformat(),
            "as_of": max(as_of_values) if as_of_values else None,
            "accounts": reports,
            "summary": summary,
        }
    )


def _last_close_dates(panel: MarketPanel) -> dict[str, str]:
    """Trading date of each symbol's last valid close; symbols with none are omitted."""
    valid = (panel.close.notna() & (panel.close > 0)).to_numpy()
    dates = panel.dates
    out: dict[str, str] = {}
    for col, sym in enumerate(panel.symbols):
        hits = np.flatnonzero(valid[:, col])
        if hits.size:
            out[sym] = dates[int(hits[-1])].strftime("%Y-%m-%d")
    return out


def _execution_prices(panel: MarketPanel) -> dict[str, float]:
    """Last-bar opens of the symbols that can be traded on that bar.

    A missing or non-positive open means the symbol has no bar that day (halt or
    data gap). It is left out so no order is planned for it, matching the backtest
    engine's ``suspended`` handling.
    """
    opens = panel.open.iloc[-1]
    return {sym: float(px) for sym, px in opens.items() if np.isfinite(px) and float(px) > 0.0}


def _valuation_inputs(
    account: PortfolioAccount,
    panel: MarketPanel,
    marks: Mapping[str, SymbolMark | None],
    as_of: str,
) -> tuple[dict[str, float], dict[str, float], list[str], list[str], int]:
    """Resolve closing marks, tradable prices, and freshness for every held symbol.

    Returns ``(close_prices, exec_prices, missing, stale, fresh_count)``. A held
    symbol outside the panel is valued from its fetched mark; a mark older than
    ``as_of`` still carries the valuation but is not traded against.
    """
    close_dates = _last_close_dates(panel)
    carried = panel.close.ffill().iloc[-1]
    close_prices = {
        sym: float(px) for sym, px in carried.items() if np.isfinite(px) and float(px) > 0.0
    }
    exec_prices = _execution_prices(panel)
    missing: list[str] = []
    stale: list[str] = []
    fresh = 0
    for sym in sorted(account.positions):
        if sym in close_dates:
            if close_dates[sym] == as_of:
                fresh += 1
            else:
                stale.append(sym)
            continue
        mark = marks.get(sym)
        if mark is not None and mark.date == as_of:
            fresh += 1
            close_prices[sym] = mark.close
            exec_prices[sym] = mark.close
        elif mark is not None and mark.date < as_of:
            stale.append(sym)
            close_prices[sym] = mark.close
        else:
            # No usable mark: the ledger falls back to the last stored price.
            missing.append(sym)
    return close_prices, exec_prices, missing, stale, fresh


def _build_oms(ledger: QuantLedger, mandate: PaperMandate, market: str) -> PaperOMS:
    """Paper OMS whose pre-trade gate and target rules mirror the mandate's."""
    from app.backtest.costs import CN_STOCK, US_STOCK
    from app.quant.execution.broker import PaperBroker

    return PaperOMS(
        ledger=ledger,
        broker=PaperBroker(
            cost_model=CN_STOCK if market == "cn" else US_STOCK,
            impact_coeff=mandate.impact_coeff,
        ),
        risk_gate=PreTradeRiskGate(
            PreTradeRiskLimits(
                max_single_order_pct=max(mandate.max_single_weight, 0.25),
                max_single_weight=mandate.max_single_weight,
                max_sector_weight=mandate.max_sector_weight,
                max_drawdown_kill_switch=mandate.max_drawdown_kill_switch,
            )
        ),
        rebalance_config=RebalanceConfig(
            turnover_deadband=mandate.turnover_deadband,
            min_trade_notional=mandate.min_trade_notional,
            cash_buffer_pct=mandate.cash_buffer_pct,
            fit_target_to_capital=mandate.fit_target_to_capital,
            fit_max_weight=mandate.max_single_weight,
        ),
    )


def _drawdown_scale(drawdown: float, mandate: PaperMandate) -> float:
    """Graded de-risking multiplier, off when the mandate sets no drawdown thresholds."""
    if mandate.soft_drawdown is None or mandate.hard_drawdown is None:
        return 1.0
    return drawdown_risk_scale(
        drawdown,
        soft_dd=mandate.soft_drawdown,
        hard_dd=mandate.hard_drawdown,
        min_exposure=DRAWDOWN_MIN_EXPOSURE,
    )


async def _fetch_outside_marks(
    held: Mapping[str, Any], panel_symbols: tuple[str, ...], marks_fetcher: MarksFetcher | None
) -> Mapping[str, SymbolMark | None]:
    """Fetch marks for held symbols the panel cannot value; failures degrade to missing."""
    outside = sorted(set(held) - set(panel_symbols))
    if not outside or marks_fetcher is None:
        return {}
    try:
        return await marks_fetcher(outside, period=DEFAULT_MARKS_PERIOD) or {}
    except Exception:  # noqa: BLE001 - a missed mark is reported per symbol, never fatal
        logger.exception("[PaperCycle] mark fetch failed")
        return {}


def _acknowledge_build(ledger: QuantLedger, account_id: str, mandate: PaperMandate) -> list[str]:
    """Clear the saved-mandate build flag once a rebalance has applied the mandate.

    Returns the error to report when the flag could not be cleared; the book was
    traded either way, so this never turns the rebalance itself into a failure.
    """
    try:
        ledger.clear_pending_build(account_id, mandate)
    except Exception as exc:  # noqa: BLE001 - isolate the failure to this account
        logger.exception(f"[PaperCycle] pending build not cleared for account {account_id!r}")
        return [_describe(exc)]
    return []


async def _apply_rebalance(
    ledger: QuantLedger,
    account_id: str,
    account: PortfolioAccount,
    mandate: PaperMandate,
    panel: MarketPanel,
    exec_prices: Mapping[str, float],
    *,
    as_of: str,
    rebalance_id: str,
) -> dict[str, Any]:
    """Compute the point-in-time signal and trade toward it at the execution-day open."""
    # The signal sees bars strictly before the execution day.
    signal_panel = panel.slice_until(panel.dates[-2])
    targets, _signal_prices, adv_notional, daily_vols, signal_meta = await asyncio.to_thread(
        compute_live_target_weights,
        signal_panel,
        strategy_ids=list(mandate.strategies),
        allocation_method=cast(AllocationMethod, mandate.allocation_method),
        regime_tilts=mandate.regime_tilts,
        target_vol=mandate.target_vol,
        rebalance_freq=cast(RebalanceFreq, mandate.rebalance_freq),
        max_single_weight=mandate.max_single_weight,
        max_sector_weight=mandate.max_sector_weight,
        selection_buffer=mandate.selection_buffer,
    )

    # Portfolio-level drawdown de-risking at execution prices, as the engine applies it.
    pre_equity = account.equity_at_prices(exec_prices)
    peak = max(account.peak_equity, pre_equity)
    drawdown = max(0.0, (peak - pre_equity) / peak) if peak > 0 else 0.0
    scale = _drawdown_scale(drawdown, mandate)
    scaled = {sym: float(weight) * scale for sym, weight in targets.items()}

    oms = _build_oms(ledger, mandate, account.market)
    from app.quant.execution.trace import binding_for, execution_snapshot

    execution_prices = dict(exec_prices)
    blocked_reasons = {}
    up = panel.limit_up_mask(last_bar=True).iloc[-1]
    down = panel.limit_down_mask(last_bar=True).iloc[-1]
    previous_close = panel.close.iloc[:-1].ffill().iloc[-1]
    for symbol in set(scaled) | set(account.positions):
        if symbol not in panel.symbols:
            continue
        px = exec_prices.get(symbol)
        volume = panel.volume.iloc[-1][symbol]
        held = account.positions.get(symbol)
        held_shares = held.shares if held else 0
        target_value = scaled.get(symbol, 0.0) * pre_equity
        current_value = held_shares * px if px else 0.0
        direction = "buy" if target_value > current_value else "sell"
        code = None
        if not np.isfinite(volume) or volume <= 0:
            code = "suspended"
        elif px is None:
            code = "no_open_price"
        elif panel.market == "cn" and (
            not np.isfinite(previous_close[symbol]) or previous_close[symbol] <= 0
        ):
            code = "missing_limit_reference"
        elif direction == "buy" and bool(up[symbol]):
            code = "price_limit_up"
        elif direction == "sell" and bool(down[symbol]):
            code = "price_limit_down"
        if code:
            execution_prices.pop(symbol, None)
            blocked_reasons[symbol] = {"code": code, "detail": f"{code} on {as_of}"}

    binding = binding_for(ledger, account_id)
    fingerprint = signal_panel.content_hash()
    outcome = await asyncio.to_thread(
        oms.rebalance_to_weights,
        account_id,
        scaled,
        execution_prices,
        rebalance_id=rebalance_id,
        as_of=as_of,
        sectors=dict(panel.sectors) or None,
        adv_notional=adv_notional,
        daily_vols=daily_vols,
        trace_payload={
            "account_id": account_id, "cycle_date": as_of, "kind": "automatic",
            "data_cutoff": signal_panel.dates[-1].strftime("%Y-%m-%d"),
            "signal_cutoff_at": None, "input_fingerprint": fingerprint,
            "binding_id": binding.get("id") if binding else None,
            "plan_version": binding.get("plan_version") if binding else None,
            "time_precision": "date_only",
        },
    )
    blocked = sorted(s for s in set(account.positions) | set(scaled) if s not in exec_prices)
    final_account = ledger.get_account(account_id)
    trace = execution_snapshot(
        account, scaled, execution_prices, oms._rules, outcome, final_account, "automatic",
        blocked_reasons=blocked_reasons, allocation_prices=exec_prices, expected_targets=targets,
    )
    trace.update({
        "data_cutoff": signal_panel.dates[-1].strftime("%Y-%m-%d"),
        "signal_cutoff_at": None,
        "input_fingerprint": fingerprint,
    })
    return {
        "_trace": trace,
        "fills": len(outcome.fills),
        "rejected": len(outcome.rejected),
        "rejected_orders": [
            {
                "symbol": check.order.symbol,
                "side": check.order.side,
                "shares": check.order.shares,
                "violations": list(check.violations),
            }
            for check in outcome.rejected[:MAX_LISTED_SYMBOLS]
        ],
        "blocked_symbols": blocked[:MAX_LISTED_SYMBOLS],
        "drawdown": round(drawdown, 6),
        "drawdown_breach": drawdown >= mandate.max_drawdown_kill_switch - 1e-12,
        "signal_meta": {**signal_meta, "drawdown_scale": round(scale, 6)},
        "lot_fit": outcome.lot_fit_reading(),
        "capital_fit": outcome.capital_fit_reading(),
        "blocked_orders": outcome.blocked_orders_reading(),
    }


def _summarize_action(record: AppliedCorporateAction) -> dict[str, Any]:
    return {
        "symbol": record.symbol,
        "ex_date": record.ex_date,
        "action_type": record.action_type,
        "value": record.value,
        "share_delta": record.share_delta,
        "cash_delta": round(record.cash_delta, 4),
    }


async def _apply_account_corporate_actions(
    ledger: QuantLedger,
    account_id: str,
    account: PortfolioAccount,
    *,
    as_of: str,
    reference_prices: Mapping[str, float],
    actions_fetcher: CorporateActionsFetcher | None,
) -> tuple[list[AppliedCorporateAction], bool, str | None]:
    """Fetch and apply ex-date corporate actions for open positions up to ``as_of``."""
    if actions_fetcher is None or not account.positions:
        return [], False, None
    start_date = ledger.earliest_open_position_date(account_id)
    if start_date is None or start_date > as_of:
        return [], False, None
    try:
        fetched = await actions_fetcher(
            sorted(account.positions), start_date=start_date, end_date=as_of
        )
    except Exception as exc:  # noqa: BLE001 - report outage, keep cycle running
        logger.warning(
            f"[PaperCycle] corporate-action lookup failed for account {account_id!r}: {exc}"
        )
        return [], True, _describe(exc)

    flat_events: list[CorporateActionEvent] = [
        event for events in (fetched or {}).values() for event in events
    ]
    if not flat_events:
        return [], False, None
    applied = await asyncio.to_thread(
        PaperOMS(ledger=ledger).apply_corporate_actions,
        account_id,
        flat_events,
        as_of=as_of,
        reference_prices=reference_prices,
    )
    return applied, False, None


async def _run_account(
    ledger: QuantLedger,
    account_id: str,
    mandate: PaperMandate,
    panel: MarketPanel,
    marks_fetcher: MarksFetcher | None,
    actions_fetcher: CorporateActionsFetcher | None,
    today: str,
    paused: bool = False,
) -> dict[str, Any]:
    """Mark one account and trade it when its schedule or a freshly saved mandate says so."""
    as_of = panel.dates[-1].strftime("%Y-%m-%d")
    report = _empty_report(account_id, as_of)
    if panel.n_bars < 2:
        return _fail(report, "insufficient_bars")
    if as_of > today:
        return _fail(report, "future_dated_bar")

    account = ledger.get_account(account_id)
    if account is None:
        return _fail(report, "unknown_account")

    marks = await _fetch_outside_marks(account.positions, panel.symbols, marks_fetcher)
    close_prices, exec_prices, missing, stale, fresh = _valuation_inputs(
        account, panel, marks, as_of
    )
    report = {
        **report,
        "missing_symbols": missing[:MAX_LISTED_SYMBOLS],
        "stale_symbols": stale[:MAX_LISTED_SYMBOLS],
    }
    if account.positions and fresh == 0:
        return _fail(report, "no_fresh_marks")

    applied_actions, actions_unavailable, actions_note = await _apply_account_corporate_actions(
        ledger,
        account_id,
        account,
        as_of=as_of,
        reference_prices=close_prices,
        actions_fetcher=actions_fetcher,
    )
    if applied_actions:
        reloaded = ledger.get_account(account_id)
        if reloaded is not None:
            account = reloaded
    report = {
        **report,
        "corporate_actions": [_summarize_action(a) for a in applied_actions[:MAX_LISTED_SYMBOLS]],
        "corporate_actions_unavailable": actions_unavailable,
    }
    if actions_note is not None:
        report = {**report, "error": actions_note}

    from app.quant.execution.trace import list_traces

    rebalance_id = auto_rebalance_id(as_of)
    previous_runs = list_traces(ledger, account_id, as_of, as_of)
    already_run = any(
        item["kind"] == "automatic" and item.get("target") is not None
        for item in previous_runs
    )
    trigger = _rebalance_trigger(ledger, account_id, mandate, panel)
    due = trigger is not None
    report = {**report, "rebalance_due": due, "rebalance_trigger": trigger}
    errors: list[str] = []

    if due:
        report = {**report, "rebalance_id": rebalance_id}
        if paused:
            report = {**report, "reason": "binding_paused"}
        elif account.kill_switch_active:
            # An operator kill switch pauses automated trading; marking continues.
            # The saved mandate stays owed until the switch is released.
            report = {**report, "reason": "kill_switch_active"}
        elif already_run or ledger.has_rebalance(account_id, rebalance_id):
            report = {**report, "reason": "already_applied"}
        else:
            try:
                applied = await _apply_rebalance(
                    ledger,
                    account_id,
                    account,
                    mandate,
                    panel,
                    exec_prices,
                    as_of=as_of,
                    rebalance_id=rebalance_id,
                )
            except Exception as exc:  # noqa: BLE001 - isolate the failure to this account
                logger.exception(f"[PaperCycle] rebalance failed for account {account_id!r}")
                errors.append(_describe(exc))
            else:
                report = {**report, **applied}
                errors.extend(_acknowledge_build(ledger, account_id, mandate))

    # Value at the close after trading, so the gate's price collar compared the
    # open against the previous mark and the NAV reflects closing prices. The
    # close table is passed whole: ``record_nav`` reads only held symbols, and
    # the pre-trade snapshot would miss positions the rebalance just opened.
    try:
        nav = await asyncio.to_thread(
            PaperOMS(ledger=ledger).mark_to_market,
            account_id,
            close_prices,
            as_of=as_of,
            reset_t_plus_1=True,
        )
        report = {**report, "nav": asdict(nav)}
    except Exception as exc:  # noqa: BLE001 - isolate the failure to this account
        logger.exception(f"[PaperCycle] mark-to-market failed for account {account_id!r}")
        errors.append(_describe(exc))

    if errors:
        return _fail(report, "cycle_error", error="; ".join(errors))
    if due and report["reason"] is None:
        return {**report, "status": STATUS_REBALANCED}
    return report


async def _run_cycle(
    ledger: QuantLedger,
    loader: PanelLoader,
    marks_fetcher: MarksFetcher | None,
    actions_fetcher: CorporateActionsFetcher | None,
    account_id: str | None,
    ran_at: datetime,
) -> dict[str, Any]:
    today = ran_at.date().isoformat()
    if account_id is not None:
        if ledger.get_account(account_id) is None:
            return _result(ran_at, [_fail(_empty_report(account_id, None), "unknown_account")])
        mandates = {account_id: ledger.get_mandate(account_id)}
    else:
        mandates = {
            aid: ledger.get_mandate(aid)
            for aid in ledger.list_mandated_account_ids(enabled_only=False)
        }

    from app.quant.execution.trace import binding_for, save_trace

    reports: dict[str, dict[str, Any]] = {}
    saved_accounts: set[str] = set()
    paused_accounts: set[str] = set()
    # Mandates that share a universe and period share one panel load.
    groups: dict[tuple[str | None, tuple[str, ...], str], list[str]] = {}
    for aid, mandate in mandates.items():
        if mandate is None:
            reports[aid] = _skip(aid, "no_mandate")
        elif not mandate.enabled:
            binding = binding_for(ledger, aid)
            if binding and binding.get("status") == "paused":
                paused_accounts.add(aid)
                groups.setdefault(mandate.panel_key, []).append(aid)
            else:
                reports[aid] = _skip(aid, "mandate_disabled")
        else:
            groups.setdefault(mandate.panel_key, []).append(aid)

    for key, account_ids in groups.items():
        needs_fundamentals = any(
            strategies_require_fundamentals(mandates[aid].strategies)
            for aid in account_ids
            if mandates.get(aid) is not None
        )
        loader_kwargs: dict[str, Any] = {
            "universe": key[0],
            "symbols": list(key[1]) or None,
            "period": key[2],
        }
        if needs_fundamentals:
            loader_kwargs["include_fundamentals"] = True
        try:
            panel, meta = await loader(**loader_kwargs)
        except Exception as exc:  # noqa: BLE001 - report per account, keep other groups
            logger.error(f"[PaperCycle] panel load failed for {key}: {exc}")
            for aid in account_ids:
                reports[aid] = _fail(
                    _empty_report(aid, None), "panel_load_failed", error=_describe(exc)
                )
            continue
        data_meta = cycle_data_meta(meta)
        for aid in account_ids:
            mandate = mandates.get(aid)
            if mandate is None:
                continue
            try:
                report = await _run_account(
                    ledger, aid, mandate, panel, marks_fetcher, actions_fetcher, today,
                    paused=aid in paused_accounts,
                )
            except Exception as exc:  # noqa: BLE001 - one account never stops the rest
                logger.exception(f"[PaperCycle] account {aid!r} failed unexpectedly")
                report = _fail(
                    _empty_report(aid, panel.dates[-1].strftime("%Y-%m-%d")),
                    "unexpected_error",
                    error=_describe(exc),
                )
            execution = report.pop("_trace", {})
            binding = binding_for(ledger, aid)
            current = ledger.get_account(aid)
            close_dates = _last_close_dates(panel)
            marks = [
                {"symbol": symbol, "price": position.last_price,
                 "price_time": None, "price_date": close_dates.get(symbol),
                 "time_precision": "date_only",
                 "stale": close_dates.get(symbol) != report.get("as_of")}
                for symbol, position in (current.positions.items() if current else [])
            ]
            status = ("paused" if aid in paused_accounts else
                      "failed" if report["status"] == STATUS_FAILED else
                      "skipped" if report["status"] == STATUS_SKIPPED else "completed")
            save_trace(ledger, {
                "account_id": aid, "cycle_date": report.get("as_of") or today,
                "kind": "automatic", "status": status, "time_precision": "date_only",
                "recorded_at": (ran_at.replace(tzinfo=UTC) if ran_at.tzinfo is None
                                else ran_at.astimezone(UTC)).isoformat(),
                "signal_cutoff_at": None, "data_cutoff": None, "input_fingerprint": None,
                "binding_id": binding.get("id") if binding else None,
                "plan_version": binding.get("plan_version") if binding else None,
                "target": None, "constrained_target": None, "intended_orders": [],
                "rejects": [], "fills": [], "close_marks": marks,
                "manual_interventions": [],
                "allowed_actions": ["valuation", "manual_rebalance", "kill_switch"] if status == "paused" else [],
                **execution,
            })
            saved_accounts.add(aid)
            # Whatever came of the account, its report states the data it was built on.
            reports[aid] = with_data_meta(report, data_meta)

    for aid, report in reports.items():
        if aid in saved_accounts or ledger.get_account(aid) is None:
            continue
        binding = binding_for(ledger, aid)
        save_trace(ledger, {
            "account_id": aid, "cycle_date": report.get("as_of") or today, "kind": "automatic",
            "status": "failed" if report["status"] == STATUS_FAILED else "skipped",
            "reason": report.get("reason"), "error": report.get("error"),
            "recorded_at": (ran_at.replace(tzinfo=UTC) if ran_at.tzinfo is None
                            else ran_at.astimezone(UTC)).isoformat(),
            "binding_id": binding.get("id") if binding else None,
            "plan_version": binding.get("plan_version") if binding else None,
            "signal_cutoff_at": None, "data_cutoff": None, "input_fingerprint": None,
            "target": None, "constrained_target": None, "intended_orders": [],
            "rejects": [], "fills": [], "close_marks": [], "manual_interventions": [],
            "time_precision": "date_only",
        })
    return _result(ran_at, [reports[aid] for aid in mandates])


@dataclass
class PaperCycleState:
    """In-memory record of the last cycle plus a guard against overlapping runs."""

    last_run_at: str | None = None
    last_result: dict[str, Any] | None = None
    running: bool = False


_CYCLE_STATE: PaperCycleState | None = None


def get_paper_cycle_state() -> PaperCycleState:
    """Process-wide cycle state shared by the scheduler and the HTTP endpoints."""
    global _CYCLE_STATE
    if _CYCLE_STATE is None:
        _CYCLE_STATE = PaperCycleState()
    return _CYCLE_STATE


def _persist_cycle_run(
    ledger: QuantLedger,
    result: dict[str, Any],
    *,
    trigger_source: str,
    account_id: str | None,
    duration_ms: int,
) -> None:
    """Persist one cycle audit record without letting an audit-write error discard trades."""
    if not hasattr(ledger, "record_cycle_run"):
        return
    try:
        ledger.record_cycle_run(
            result=result,
            trigger_source=trigger_source,
            account_filter=account_id,
            duration_ms=max(0, duration_ms),
        )
    except Exception as exc:  # noqa: BLE001 - never discard a finished cycle report
        logger.warning(f"[PaperCycle] failed to persist cycle audit record: {exc}")


async def run_paper_daily_cycle(
    *,
    ledger: QuantLedger,
    loader: PanelLoader = load_market_panel,
    marks_fetcher: MarksFetcher | None = fetch_latest_marks,
    actions_fetcher: CorporateActionsFetcher | None = fetch_corporate_actions,
    account_id: str | None = None,
    state: PaperCycleState | None = None,
    now: datetime | None = None,
    trigger_source: str = TRIGGER_SOURCE_MANUAL,
    persist: bool = True,
) -> dict[str, Any]:
    """Run one daily cycle for every enabled mandated account (or a single one).

    When ``state`` is given the run is recorded there and an overlapping run
    raises ``PaperCycleBusyError`` instead of trading twice. Completed runs and
    top-level failures are persisted to ``quant_daily_cycle_runs`` when ``persist``
    is enabled so restarts preserve the latest report and audit history.
    """
    ran_at = now or datetime.now()
    started = time.monotonic()

    if state is not None:
        if state.running:
            raise PaperCycleBusyError("A paper daily cycle is already running")
        state.running = True

    try:
        result = await _run_cycle(
            ledger, loader, marks_fetcher, actions_fetcher, account_id, ran_at
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        if state is not None:
            state.last_result = result
        if persist:
            _persist_cycle_run(
                ledger,
                result,
                trigger_source=trigger_source,
                account_id=account_id,
                duration_ms=duration_ms,
            )
        return result
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        failed_result = {**_result(ran_at, []), "error": _describe(exc)}
        if state is not None:
            state.last_result = failed_result
        if persist:
            _persist_cycle_run(
                ledger,
                failed_result,
                trigger_source=trigger_source,
                account_id=account_id,
                duration_ms=duration_ms,
            )
        raise
    finally:
        if state is not None:
            state.running = False
            state.last_run_at = ran_at.isoformat()
