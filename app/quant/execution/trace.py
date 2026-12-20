"""Explicit, evidence-based explanations of paper execution differences."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from decimal import Decimal
from typing import Any

from app.quant.execution.ledger_migrations import migrate_cycle_traces
from app.quant.execution.rebalancer import plan_rebalance

REASON_CODES = frozenset({
    "lot_below_min", "min_trade_notional", "cash_short", "suspended",
    "price_limit_up", "price_limit_down", "missing_limit_reference",
    "t_plus_one_lock", "no_open_price", "risk_gate", "manual_intervention",
    "unexplained",
})


def explain_orders(
    orders: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Describe recorded target, allocation and holding without inferring causes.

    Each input names ``symbol``, ``target_weight``, ``allocated_shares``,
    ``final_shares`` and optionally ``reasons`` (code/detail mappings). Missing
    quantities remain unknown; a discrepancy without evidence needs review.
    """
    explanations = []
    for order in orders:
        reasons = []
        for reason in order.get("reasons", ()):
            code = reason["code"]
            if code not in REASON_CODES or not reason.get("detail"):
                raise ValueError("A recognized reason and its detail are required")
            reasons.append({"code": code, "detail": reason["detail"]})
        allocated = order.get("allocated_shares")
        final = order.get("final_shares")
        causal = [reason for reason in reasons if reason["code"] != "manual_intervention"]
        pending = allocated is None or final is None or allocated != final and not causal
        if any(reason["code"] == "unexplained" for reason in reasons):
            pending = True
        weight = order.get("target_weight")
        explanations.append({
            "symbol": order["symbol"],
            "client_order_id": order.get("client_order_id"),
            "side": order.get("side"),
            "target_weight": str(Decimal(str(weight))) if weight is not None else None,
            "allocated_shares": allocated,
            "final_shares": final,
            "reasons": reasons,
            "status": "pending_review" if pending else "explained",
        })
    return explanations


def binding_for(ledger: Any, account_id: str) -> dict[str, Any] | None:
    with ledger._connect() as conn:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_paper_bindings'"
        ).fetchone()
        row = conn.execute(
            "SELECT payload_json FROM quant_paper_bindings WHERE account_id=?", (account_id,)
        ).fetchone() if present else None
    return json.loads(row[0])["binding"] if row else None


def execution_snapshot(
    account: Any, targets: Mapping[str, float], prices: Mapping[str, float],
    rules: Any, report: Any, final_account: Any, kind: str,
    blocked_reasons: Mapping[str, dict[str, str]] | None = None,
    allocation_prices: Mapping[str, float] | None = None,
    expected_targets: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    plan = plan_rebalance(account, targets, prices, rebalance_id=report.rebalance_id,
                          config=rules, as_of=report.as_of)
    blocked = {order.symbol: order for order in plan.blocked_orders}
    planned = {order.symbol: order for order in plan.orders}
    rejected = {item.order.symbol: item for item in report.rejected}
    expected = expected_targets if expected_targets is not None else targets
    explanations = []
    for symbol in sorted(set(expected) | set(account.positions) | set(final_account.positions)):
        px = (allocation_prices or prices).get(symbol)
        weight = float(expected.get(symbol, 0))
        allocated = int(weight * plan.equity / px) if px and px > 0 else None
        held = final_account.positions.get(symbol)
        final = held.shares if held else 0
        reasons = []
        if symbol in (blocked_reasons or {}):
            reasons.append(blocked_reasons[symbol])
        # A target the cash buffer cut before any order was drawn: the difference
        # between what the target asked and what the rules let it hold is cash
        # set aside, not a rounding.
        constrained = (plan.constrained_target or {}).get(symbol)
        if constrained is not None and weight > float(constrained) + 1e-12:
            reasons.append({
                "code": "cash_short",
                "detail": f"Target cut to {constrained} by the cash buffer "
                          f"{getattr(rules, 'cash_buffer_pct', None)}",
            })
        if symbol in blocked:
            reasons.append({"code": "min_trade_notional", "detail": str(asdict(blocked[symbol]))})
        if symbol in rejected:
            violations = list(rejected[symbol].violations)
            for violation in violations:
                code = ("cash_short" if "cash" in violation else
                        "t_plus_one_lock" if "t_plus_1" in violation else "risk_gate")
                reasons.append({"code": code, "detail": violation})
        if (px is None or px <= 0) and not reasons:
            reasons.append({"code": "no_open_price", "detail": "No execution price supplied"})
        elif allocated and allocated < plan.lot_size and final == 0 and not reasons:
            reasons.append({"code": "lot_below_min", "detail": f"Lot size {plan.lot_size}"})
        elif (allocated is not None and allocated % plan.lot_size
              and final == allocated - allocated % plan.lot_size and not reasons):
            reasons.append({"code": "lot_below_min", "detail": f"Rounded to lot size {plan.lot_size}"})
        if kind == "manual":
            reasons.append({"code": "manual_intervention", "detail": report.rebalance_id})
        order = planned.get(symbol) or blocked.get(symbol)
        explanations.append({"symbol": symbol, "target_weight": str(weight),
                             "client_order_id": getattr(order, "client_order_id", None),
                             "side": getattr(order, "side", None),
                             "allocated_shares": allocated, "final_shares": final,
                             "reasons": reasons})
    return {
        "target": {str(k): str(v) for k, v in expected.items()},
        "constrained_target": {k: str(v) for k, v in (plan.constrained_target or {}).items()},
        "intended_orders": [asdict(order) for order in plan.orders],
        "rejects": [{"order": asdict(item.order), "reasons": list(item.violations)}
                    for item in report.rejected] + [asdict(item) for item in plan.blocked_orders],
        "fills": [asdict(fill) for fill in report.fills],
        "explanations": explain_orders(explanations),
    }


def save_trace(ledger: Any, trace: dict[str, Any]) -> None:
    account_id, date, kind = trace["account_id"], trace["cycle_date"], trace["kind"]
    with ledger._connect() as conn:
        migrate_cycle_traces(conn)
        previous = conn.execute(
            "SELECT payload_json, rerun_count FROM paper_cycle_traces "
            "WHERE account_id=? AND cycle_date=? AND kind=?", (account_id, date, kind)
        ).fetchone()
        reruns = 0
        if previous:
            old = json.loads(previous["payload_json"])
            in_progress = bool(old.get("_in_progress"))
            reruns = previous["rerun_count"] + (0 if in_progress else 1)
            if old.get("status") == "incomplete" and not trace.get("explanations"):
                trace = {**trace, **old, "status": "incomplete",
                         "pending_review": True, "review_reason": "trace_incomplete"}
            # Replays retain the original execution evidence rather than erasing it.
            if not trace.get("fills") and not trace.get("target"):
                for key in ("target", "constrained_target", "intended_orders", "rejects",
                            "fills", "explanations", "signal_cutoff_at", "data_cutoff",
                            "input_fingerprint"):
                    trace[key] = old.get(key)
            if kind == "manual":
                for key in ("manual_interventions", "intended_orders", "rejects", "fills"):
                    prior = old.get(key) or []
                    current = trace.get(key) or []
                    merged = list(prior)
                    for item in current:
                        if item not in merged:
                            merged.append(item)
                    trace[key] = merged
        trace.pop("_in_progress", None)
        trace["rerun_count"] = reruns
        conn.execute(
            "INSERT OR REPLACE INTO paper_cycle_traces VALUES (?,?,?,?,?)",
            (account_id, date, kind, json.dumps(trace, allow_nan=False), reruns),
        )
        if trace.get("explanations") is not None:
            conn.execute(
                "DELETE FROM paper_order_explanations WHERE account_id=? AND cycle_date=? AND kind=?",
                (account_id, date, kind),
            )
            conn.executemany(
                "INSERT INTO paper_order_explanations VALUES (?,?,?,?,?)",
                [(account_id, date, kind, item["symbol"], json.dumps(item, allow_nan=False))
                 for item in trace["explanations"]],
            )


def list_traces(ledger: Any, account_id: str, start: str | None = None,
                end: str | None = None) -> list[dict[str, Any]]:
    with ledger._connect() as conn:
        migrate_cycle_traces(conn)
        rows = conn.execute(
            "SELECT payload_json FROM paper_cycle_traces WHERE account_id=? "
            "AND (? IS NULL OR cycle_date>=?) AND (? IS NULL OR cycle_date<=?) "
            "ORDER BY cycle_date DESC, kind", (account_id, start, start, end, end)
        ).fetchall()
    traces = [json.loads(row[0]) for row in rows]
    return sorted(traces, key=lambda item: (
        item["cycle_date"], item.get("status") == "incomplete", item.get("recorded_at") or ""
    ), reverse=True)
