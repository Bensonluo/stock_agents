"""Recompute fixed plans against their archived panel before a paper binding."""

import base64
import json
import zipfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.quant.backtest.walkforward_repro import read_panel_archive
from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.plans.experiments import get_experiment, store_experiment
from app.quant.plans.service import get_plan
from app.quant.service import run_backtest_on_panel
from app.storage.research_store import encode

RULES = {
    "impact_coeff": (0.5, 0.0, "影响模拟成交的冲击成本；仍计基础费用和滑点。"),
    "turnover_deadband": (0.01, 0.005, "影响已有持仓的小幅调整。"),
    "min_trade_notional": (0.0, 500.0, "低于金额的开仓或调整可能被拦下。"),
    "cash_buffer_pct": (0.0, 0.01, "部分资金保留为现金。"),
    "fit_target_to_capital": (False, True, "按资金和整手约束调整目标。"),
}
RUN_KEYS = ("allocation_method", "rebalance_freq", "regime_tilts", "target_vol", "initial_cash",
            "impact_coeff", "turnover_deadband", "soft_drawdown", "hard_drawdown",
            "max_single_weight", "max_sector_weight", "min_trade_notional", "cash_buffer_pct",
            "fit_target_to_capital", "selection_buffer")
NUMERIC = set(RUN_KEYS) - {"allocation_method", "rebalance_freq", "regime_tilts", "fit_target_to_capital"}

PARITY_COVERAGE = {
    "markets": ["cn", "us"], "impact_coeff": [0.0], "turnover_deadband": [0.005],
    "min_trade_notional": [500.0], "cash_buffer_pct": [0.01],
    "fit_target_to_capital": [True],
    "limits": (
        "Synthetic panels only; real market execution rules remain unverified. "
        "No extra risk or liquidity limits. CN: 100-share lots, T+1, "
        "price limits disabled in the sample, CN cost model. US: 1-share lots, "
        "no T+1 or price limits, US cost model."
    ),
}


def effective_day(market, panel, now):
    from app.tools.data.exchange_sessions import (
        EXCHANGE_FOR_MARKET,
        SUPPORTED_WINDOWS,
        exchange_sessions,
    )

    exchange = EXCHANGE_FOR_MARKET.get(market)
    zone = ZoneInfo("Asia/Shanghai" if market == "cn" else "America/New_York")
    local_date = now.astimezone(zone).date()
    if exchange:
        window_start, window_end = SUPPORTED_WINDOWS[exchange]
        # The day after the reader's own, looked up only where the exchange's
        # recorded holidays reach: a day beyond them is unknown, and a date the
        # archived panel happens to carry is no evidence that the exchange was
        # open (a simulated or erroneous future bar could name a holiday).
        first, last = local_date + timedelta(days=1), local_date + timedelta(days=14)
        if window_start <= first <= window_end:
            schedule = exchange_sessions(first, min(last, window_end), exchange=exchange)
            if schedule["sessions"]:
                return schedule["sessions"][0]["date"], "exchange_calendar"
        return None, "calendar_unverified"
    if panel is not None:
        dates = [day.date().isoformat() for day in panel.dates if day.date() > local_date]
        if dates:
            return min(dates), "archived_panel_sessions"
    return None, "calendar_unverified"


def _run(panel, params):
    args = {key: params[key] for key in RUN_KEYS if key in params}
    for key in NUMERIC & args.keys():
        if args[key] is not None:
            args[key] = float(args[key])
    return run_backtest_on_panel(panel, strategy_ids=params["strategies"], **args)


def _readings(result, capital):
    metrics = result.get("metrics") or {}
    return {"capital": capital, "costs": result.get("cost_attribution"),
            "holdings_count": len(result.get("latest_weights") or {}),
            "turnover": metrics.get("annualized_turnover"), "net_return": metrics.get("total_return"),
            "deepest_fall": metrics.get("max_drawdown")}


def create_preview(conn, ws, body, now: datetime):
    request = encode(body)
    existing = conn.execute("SELECT request_json,payload_json FROM quant_paper_previews WHERE workspace_id=? AND request_key=?", (ws, body["idempotency_key"])).fetchone()
    if existing:
        if existing[0] != request:
            raise HTTPException(409, detail={"code": "idempotency_key_reused"})
        return json.loads(existing[1])
    plan = get_plan(conn, ws, body["plan_id"])
    version = next((v for v in (plan or {}).get("versions", []) if v["version"] == body["plan_version"]), None)
    if not version:
        raise HTTPException(404, detail={"code": "not_found"})
    experiment = get_experiment(conn, ws, version["experiment_id"]) if version["experiment_id"] else None
    if not experiment or experiment["kind"] != "fixed_combination":
        raise HTTPException(409, detail={"code": "no_fixed_run"})
    params = version["params"]
    template = body["account_template"]
    blocking = []
    if bool(params.get("symbols")) == bool(params.get("universe")):
        blocking.append({"code": "unsupported_parameter", "detail": "账户委托必须明确选择股票池或自选代码之一。"})
    if params.get("factor_rule"):
        blocking.append({"code": "unsupported_parameter", "detail": "模拟账户不能按单因子规则执行，不能替换为默认组合。"})
    if params.get("include_fundamentals") is not None:
        blocking.append({"code": "unsupported_parameter", "detail": "账户不支持强制指定财务数据加载方式。"})
    if params.get("sectors"):
        blocking.append({"code": "unsupported_parameter", "detail": "账户委托不能保存自定义行业映射。"})
    if experiment.get("market") != template["market"]:
        blocking.append({"code": "market_mismatch", "detail": "账户市场与实验市场不同。"})
    if template["market"] not in ("us", "cn"):
        blocking.append({"code": "unsupported_market", "detail": "该市场不支持模拟账户。"})
    differences = [{"field": key, "plan_value": params.get(key, default), "account_value": value,
                    "source": "模拟账户默认规则", "effect": effect}
                   for key, (default, value, effect) in RULES.items()]
    archived = (experiment.get("inputs") or {}).get("archive")
    same = {"experiment_id": None, "status": "unavailable", "metrics": None}
    account = {"experiment_id": None, "status": "unavailable", "metrics": None, "changes": []}
    fingerprint = (experiment.get("inputs") or {}).get("panel_fingerprint")
    panel = None
    if not isinstance(archived, dict) or archived.get("status") != "ready":
        blocking.append({"code": "data_version_unavailable", "detail": "仅能查看结果；勾选“保存本次输入”重跑后再用于模拟跟踪"})
    elif not blocking:
        try:
            panel, _manifest = read_panel_archive(base64.b64decode(archived["base64"], validate=True))
            if not fingerprint or panel_fingerprint(panel) != fingerprint:
                raise ValueError("input fingerprint mismatch")
            if panel.market != template["market"]:
                raise ValueError("存档与账户市场不一致")
            original = _run(panel, params)
            recorded_metrics = experiment.get("results_summary") or {}
            for key in ("total_return", "max_drawdown", "sharpe"):
                recorded = recorded_metrics.get(key)
                actual = (original.get("metrics") or {}).get(key)
                try:
                    before_metric, after_metric = Decimal(str(recorded)), Decimal(str(actual))
                    if not (before_metric.is_finite() and after_metric.is_finite()):
                        raise InvalidOperation
                except InvalidOperation as exc:
                    raise ValueError(f"关键指标缺失，无法核对 {key}") from exc
                if abs(before_metric - after_metric) > Decimal("0.000001"):
                    raise ValueError(f"复算指标偏移 {key}，归档 {recorded}，复算 {actual}")
            effective = {**params, **{key: value for key, (_, value, _) in RULES.items()}, "initial_cash": template["initial_cash"]}
            adapted = _run(panel, effective)
            lineage = {
                "input_snapshot": {
                    "panel_fingerprint": fingerprint,
                    "panel_fingerprint_version": experiment["inputs"].get("version"),
                    "market": panel.market, "symbols": list(panel.symbols),
                },
                "data_meta": (experiment.get("limitations") or {}).get("data_meta") or {},
            }
            first = store_experiment(conn, ws, "fixed_combination", params,
                                     {**original, **lineage}, now, commit=False)
            second = store_experiment(conn, ws, "fixed_combination", effective,
                                      {**adapted, **lineage}, now, commit=False)
            before = _readings(original, params.get("initial_cash", 1000000))
            after = _readings(adapted, template["initial_cash"])
            same = {"experiment_id": first["id"], "status": "completed", "metrics": before}
            account = {"experiment_id": second["id"], "status": "completed", "metrics": after,
                       "changes": [{"metric": key, "before": before[key], "after": after[key]} for key in before]}
        except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
            blocking.append({"code": "data_version_unavailable", "detail": f"输入无法复算：{exc}"})
    verified = template["market"] in PARITY_COVERAGE["markets"]
    if not verified:
        blocking.append({"code": "execution_rule_unverified", "detail": "该市场尚无对应的三次调仓一致性样例。"})
    day, day_basis = effective_day(template["market"], panel, now)
    result = {"preview_id": uuid4().hex, "expires_at": (now + timedelta(minutes=30)).astimezone(UTC).isoformat(),
              "plan": {"id": plan["id"], "version": version["version"], "params": params},
              "observed_current_version": plan["current_version"],
              "account_template": template, "differences": differences,
              "recompute": {"same_input": same, "account_conditions": account, "blocking": blocking},
              "source_experiment_id": experiment["id"],
              "input_fingerprint": fingerprint, "first_effective_trading_day": day,
              "first_effective_day_basis": day_basis,
              "execution_rule_status": "verified_by_parity_suite" if verified else "unverified",
              "parity_coverage": PARITY_COVERAGE,
              "exception_policy": {"first_effective_day_unknown": "由下一次例行调仓决定"} if day is None else {},
              "effective_day_note": "首个可用交易日；实际建仓在其后首次例行调仓。"}
    conn.execute("INSERT INTO quant_paper_previews VALUES (?,?,?,?,?,?)", (result["preview_id"], ws, body["idempotency_key"], request, encode(result), now.astimezone(UTC).isoformat()))
    return result
