"""Reconcile recorded account facts against an explicitly aligned reference.

Reference and attribution adapters must supply values in account-minus-reference
currency units. Missing inputs are not inferred from order quantities.
"""

import base64
import json
import math
from decimal import Decimal
from typing import Protocol

from fastapi import HTTPException

from app.quant.binding.binding import list_bindings
from app.quant.execution.trace import list_traces
from app.quant.plans.experiments import get_experiment
from app.storage.research_store import transaction, workspace


class ReferenceLoader(Protocol):
    def __call__(self, binding: dict, *, start: str | None, end: str | None, now) -> dict: ...


def archived_reference(binding, *, start, end, now):
    del now
    from app.quant.backtest.engine import PortfolioBacktestConfig, run_portfolio_backtest
    from app.quant.backtest.walkforward_repro import read_panel_archive
    from app.quant.backtest.walkforward_snapshot import panel_fingerprint
    from app.quant.service import build_allocator
    from app.quant.strategies.allocator import run_multi_strategy_schedule

    experiment_id = None
    with transaction() as conn:
        row = conn.execute(
            "SELECT payload_json FROM quant_paper_previews WHERE workspace_id=? AND id=?",
            (workspace(), binding.get("preview_id")),
        ).fetchone()
        if not row:
            return {"status": "reference_unavailable", "reason": "preview_not_found"}
        preview = json.loads(row[0])
        experiment_id = ((preview.get("recompute") or {}).get("account_conditions") or {}).get(
            "experiment_id"
        )
        effective = get_experiment(conn, workspace(), experiment_id) if experiment_id else None
        plan_row = conn.execute(
            "SELECT experiment_id FROM quant_plan_versions WHERE workspace_id=? AND plan_id=? AND version=?",
            (workspace(), binding["plan_id"], binding["plan_version"]),
        ).fetchone()
        source = get_experiment(conn, workspace(), plan_row[0]) if plan_row and plan_row[0] else None
    if not effective or not source:
        return {"status": "reference_unavailable", "reason": "experiment_not_found",
                "experiment_id": experiment_id}
    archive = (source.get("inputs") or {}).get("archive")
    if not isinstance(archive, dict) or archive.get("status") != "ready":
        return {"status": "reference_unavailable", "reason": "archive_not_found",
                "experiment_id": experiment_id}
    try:
        panel, _ = read_panel_archive(base64.b64decode(archive["base64"], validate=True))
        fingerprint = panel_fingerprint(panel)
        if (fingerprint != (source.get("inputs") or {}).get("panel_fingerprint")
                or fingerprint != preview.get("input_fingerprint")):
            raise ValueError("fingerprint mismatch")
        params = effective["request"]
        for key in ("target_vol", "max_single_weight", "max_sector_weight", "selection_buffer",
                    "soft_drawdown", "hard_drawdown"):
            if params.get(key) is not None:
                params[key] = float(params[key])
        account_start = binding["created_at"][:10]
        if end and end < account_start:
            return {"status": "available", "experiment_id": experiment_id, "days": [],
                    "initial_state_verified": True, "corporate_actions_verified": False}
        allocator = build_allocator(
            params["strategies"], allocation_method=params.get("allocation_method", "risk_parity"),
            regime_tilts=params.get("regime_tilts", True), target_vol=params.get("target_vol", 0.12),
            max_single_weight=params.get("max_single_weight", 0.25),
            max_sector_weight=params.get("max_sector_weight", 0.40),
            selection_buffer=params.get("selection_buffer", 0),
        )
        schedule = run_multi_strategy_schedule(
            allocator, panel, rebalance_freq=params.get("rebalance_freq", "monthly")
        ).combined_weights
        panel = panel.slice_range(account_start, end or panel.dates[-1])
        schedule = schedule.loc[schedule.index.intersection(panel.dates)]
        cfg = PortfolioBacktestConfig(
            initial_cash=float(params.get("initial_cash", 1_000_000)),
            impact_coeff=float(params.get("impact_coeff", 0.5)),
            turnover_deadband=float(params.get("turnover_deadband", 0.01)),
            soft_drawdown=params.get("soft_drawdown", 0.10),
            hard_drawdown=params.get("hard_drawdown", 0.20),
            min_trade_notional=float(params.get("min_trade_notional", 0)),
            cash_buffer_pct=float(params.get("cash_buffer_pct", 0)),
            fit_target_to_capital=params.get("fit_target_to_capital", False),
            fit_max_weight=float(params.get("max_single_weight", 0.25)),
        )
        result = run_portfolio_backtest(panel, schedule, config=cfg)
        targets = {index.strftime("%Y-%m-%d"): {str(k): str(v) for k, v in row.items()}
                   for index, row in schedule.iterrows()}
        days = [{"date": dt.strftime("%Y-%m-%d"), "equity": str(value),
                 "target": targets.get(dt.strftime("%Y-%m-%d"))}
                for dt, value in result.equity_curve.items()]
        closes = {dt.strftime("%Y-%m-%d"): {
            str(symbol): str(value) for symbol, value in row.items()
            if math.isfinite(float(value)) and float(value) > 0
        } for dt, row in panel.close.iterrows()}
        return {"status": "available", "experiment_id": experiment_id, "days": days,
                "trades": result.trades, "closes": closes, "initial_state_verified": True,
                "adjustment": (source.get("inputs") or {}).get("adjustment") or "unknown"}
    except (KeyError, ValueError, TypeError, OSError) as exc:
        return {"status": "reference_unavailable", "reason": f"archive_replay_failed: {exc}",
                "experiment_id": experiment_id}


def reconcile(account_id, *, ledger, now, start=None, end=None, reference_loader=None,
              trace_loader=None):
    ws = workspace()
    if not ws:
        raise HTTPException(404, detail="Not found")
    if start and end and start > end:
        raise HTTPException(422, detail="Invalid date range")
    if ledger.get_account(account_id) is None:
        raise HTTPException(404, detail="Not found")
    bindings = list_bindings(ledger, ws, account_id=account_id)
    binding = bindings[0]["binding"] if len(bindings) == 1 else None
    cutoff = min(end, now.date().isoformat()) if end else now.date().isoformat()
    all_traces = (trace_loader or list_traces)(ledger, account_id, None, cutoff)
    traces = [t for t in all_traces if not start or t["cycle_date"] >= start]
    nav = [x for x in ledger.list_nav_history(account_id) if x["as_of"] <= cutoff]
    orders = [x for x in ledger.list_orders(account_id, limit=-1)
              if (not start or x["created_at"][:10] >= start)
              and x["created_at"][:10] <= cutoff]
    all_fills = [x for x in ledger.list_fills(account_id, limit=-1)
                 if x["filled_at"][:10] <= cutoff]
    fills = [x for x in all_fills if not start or x["filled_at"][:10] >= start]
    reference = ((reference_loader or archived_reference)(binding, start=start, end=cutoff, now=now)
                 if binding else {"status": "reference_unavailable", "reason": "binding_not_found"})
    actions = ledger.list_corporate_actions(account_id, limit=5000)
    account_start = binding.get("created_at", "")[:10] if binding else ""
    action_in_window = any(account_start <= action["ex_date"] <= cutoff for action in actions)
    actions_unknown = len(actions) == 5000
    actions_match = not action_in_window and not actions_unknown
    if reference.get("status") == "available" and not reference.get("initial_state_verified"):
        reference = {**reference, "status": "reference_unavailable",
                     "reason": "alignment_not_verified"}
    result = {"window": {"from": start, "to": end}, "alignment_days": 0,
              "reference": {"status": reference.get("status"), "reason": reference.get("reason"),
                            "experiment_id": reference.get("experiment_id"),
                            "plan_version": binding.get("plan_version") if binding else None},
              "totals": {k: None for k in ("total", "costs", "unexecuted", "unexplained")},
              "days": [], "items": [], "facts": {"orders": orders, "fills": fills, "traces": traces},
              "curve": {"dates": [], "reference": [], "account": [], "markers": []},
              "comparability": {"corporate_actions": "none_recorded" if actions_match else "unverified",
                                "adjustment": reference.get("adjustment", "unknown")},
              "comparison_reason": ("corporate_action_alignment_unverified"
                                    if reference.get("status") == "available" and not actions_match
                                    else None)}
    by_account = {r["as_of"]: r for r in nav}
    by_ref = ({r["date"]: r for r in reference.get("days", []) if r["date"] <= cutoff}
              if reference.get("status") == "available" else {})
    by_trace = {}
    previous_version = None
    for trace in sorted(traces, key=lambda x: x["cycle_date"]):
        day = trace["cycle_date"]
        by_trace.setdefault(day, []).append(trace)
        version = (trace.get("plan_id"), trace.get("plan_version"))
        if previous_version is not None and version != previous_version:
            result["curve"]["markers"].append({"date": day, "kind": "version_switch", "label": str(version[1])})
        previous_version = version
        for intervention in trace.get("manual_interventions") or []:
            result["curve"]["markers"].append({"date": day, "kind": "manual_intervention", "label": str(intervention)})
        for correction in trace.get("corrections") or []:
            result["curve"]["markers"].append({"date": day, "kind": "correction", "label": str(correction)})
    ref_trades = reference.get("trades")
    trace_by_date = {}
    for trace in all_traces:
        trace_by_date.setdefault(trace["cycle_date"], []).append(trace)
    previous_marks = None
    previous_equity = None
    previous_explanations = None
    unexecuted_total = Decimal(0)
    unexecuted_known = True
    for day in sorted(set(by_account) | set(by_ref)):
        a, r = by_account.get(day), by_ref.get(day)
        av = str(a["equity"]) if a and a.get("equity") is not None else None
        rv = str(r["equity"]) if r and r.get("equity") is not None else None
        entry = {"date": day, "account_equity": av, "reference_equity": rv,
                 "difference": None, "costs": None, "unexecuted": None, "unexplained": None,
                 "account_targets": [t.get("target") for t in by_trace.get(day, [])],
                 "reference_target": r.get("target") if r else None,
                 "reason": None if av is not None and rv is not None else "missing_side"}
        if (av is not None and rv is not None and reference.get("status") == "available"
                and actions_match):
            entry["difference"] = str(Decimal(av) - Decimal(rv))
            if not start or day >= start:
                result["alignment_days"] += 1
            current_traces = trace_by_date.get(day, [])
            current_marks = next((t.get("close_marks") for t in reversed(current_traces)
                                  if t.get("close_marks")), None)
            if isinstance(current_marks, list):
                current_marks = {mark["symbol"]: mark["price"] for mark in current_marks
                                 if not mark.get("stale") and mark.get("price") is not None}
            current_marks = {**(reference.get("closes", {}).get(day) or {}), **(current_marks or {})}
            if previous_explanations:
                for explanation in previous_explanations:
                    allocated = explanation.get("allocated_shares")
                    held = explanation.get("final_shares")
                    if allocated is None or held is None:
                        unexecuted_known = False
                        continue
                    if allocated == held:
                        continue
                    symbol = explanation["symbol"]
                    old = (previous_marks or {}).get(symbol)
                    new = (current_marks or {}).get(symbol)
                    target = explanation.get("target_weight")
                    if old is None or new is None or target is None or not previous_equity:
                        unexecuted_known = False
                        continue
                    old, new = Decimal(str(old)), Decimal(str(new))
                    if old <= 0:
                        unexecuted_known = False
                        continue
                    held_weight = Decimal(str(held)) * old / previous_equity
                    unexecuted_total -= (Decimal(str(target)) - held_weight) * (new / old - 1) * previous_equity
            if current_traces:
                latest = current_traces[-1]
                if latest.get("explanations") is not None:
                    previous_explanations = latest["explanations"]
            if ref_trades is not None and previous_explanations is None:
                unexecuted_known = False
            previous_marks = current_marks
            previous_equity = Decimal(av)
            costs_value = r.get("costs")
            unexecuted_value = r.get("unexecuted")
            if ref_trades is not None:
                components = ("commission_and_tax", "slippage_cost", "impact_cost")
                account_cost = sum((Decimal(str(f[key])) for f in all_fills
                                    if f["filled_at"][:10] <= day for key in components), Decimal(0))
                reference_cost = sum((Decimal(str(t[key])) for t in ref_trades
                                      if t["date"] <= day for key in components), Decimal(0))
                costs_value = reference_cost - account_cost
                unexecuted_value = unexecuted_total if unexecuted_known else None
                entry["unexecuted_method"] = "computed_from_prior_target_holdings_and_close_returns"
                if not unexecuted_known:
                    entry["unexecuted_reason"] = "missing_marks_or_explanations"
            # Attributions are cumulative value effects at this date, not order notionals.
            if costs_value is not None and unexecuted_value is not None:
                costs, unexecuted = Decimal(str(costs_value)), Decimal(str(unexecuted_value))
                unexplained = Decimal(entry["difference"]) - costs - unexecuted
                entry.update(costs=str(costs), unexecuted=str(unexecuted), unexplained=str(unexplained))
                for kind, amount in (("cost", costs), ("unexecuted", unexecuted), ("unexplained", unexplained)):
                    evidence = (r.get("evidence") or {}).get(kind) or {}
                    if ref_trades is not None and kind == "cost":
                        evidence = {"fills": [f for f in all_fills if f["filled_at"][:10] <= day],
                                    "orders": [o for o in orders if o["created_at"][:10] <= day]}
                    elif ref_trades is not None and kind == "unexecuted":
                        evidence = {"orders": [o for o in orders if o["created_at"][:10] <= day],
                                    "fills": [f for f in all_fills if f["filled_at"][:10] <= day],
                                    "reason": "computed_from_target_holdings_and_close_returns"}
                    if not start or day >= start:
                        result["items"].append({"kind": kind, "amount": str(amount), "date": day,
                                                "orders": evidence.get("orders", []), "fills": evidence.get("fills", []),
                                                "reason": evidence.get("reason") or ("unknown" if kind == "unexplained" else None)})
        elif av is not None and rv is not None and reference.get("status") == "available":
            entry["difference"] = str(Decimal(av) - Decimal(rv))
            entry["reason"] = "corporate_action_alignment_unverified"
            if not start or day >= start:
                result["alignment_days"] += 1
        elif av is None or rv is None:
            unexecuted_known = False
            previous_marks = None
            previous_equity = None
        if start and day < start:
            continue
        result["days"].append(entry)
        result["curve"]["dates"].append(day)
        result["curve"]["reference"].append(rv)
        result["curve"]["account"].append(av)
    if result["days"]:
        last = result["days"][-1]
        if last["difference"] is not None:
            result["totals"] = {"total": last["difference"], "costs": last["costs"],
                                "unexecuted": last["unexecuted"], "unexplained": last["unexplained"]}
    return result
