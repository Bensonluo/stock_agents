"""Compare immutable, fixed experiments without downloading their panel archives."""

from decimal import Decimal, InvalidOperation
from typing import Any

BASIS_LABELS = {
    "panel": "行情面板", "panel_version": "数据版本", "market": "市场",
    "symbols": "实际标的", "start": "起始日", "end": "结束日", "bars": "覆盖天数",
    "benchmark": "基准", "formula": "计算口径", "cost_model": "费用模型",
    "execution": "执行约束", "membership": "股票池成分", "calendar": "交易日历",
}
NUMERIC_PARAMS = {
    "initial_cash", "impact_coeff", "min_trade_notional", "cash_buffer_pct",
    "soft_drawdown", "hard_drawdown", "turnover_deadband", "target_vol",
    "max_single_weight", "max_sector_weight", "selection_buffer",
}
METRICS = ("total_return", "max_drawdown", "annualized_turnover", "total_friction")


def comparison_basis(result: dict[str, Any]) -> dict[str, Any]:
    manifest = result.get("manifest") or {}
    snapshot = result.get("input_snapshot") or {}
    meta = result.get("data_meta") or {}
    config = manifest.get("config") or {}
    schema = manifest.get("schema_version")
    return {
        "panel": snapshot.get("panel_fingerprint"),
        "panel_version": snapshot.get("panel_fingerprint_version"),
        "market": snapshot.get("market"), "symbols": snapshot.get("symbols"),
        "start": manifest.get("start"), "end": manifest.get("end"),
        "bars": manifest.get("bars"), "benchmark": meta.get("benchmark"),
        "formula": {"schema": schema, "revision": manifest.get("code_commit"),
                    "metrics": "portfolio-metrics-v1"} if schema else None,
        "cost_model": manifest.get("cost_model"),
        "execution": {key: config[key] for key in (
            "lot_size", "enforce_t_plus_1", "enforce_price_limits", "max_adv_participation"
        ) if key in config},
        "membership": meta.get("membership"), "calendar": meta.get("calendar_basis"),
    }


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _metric(experiment: dict, key: str) -> Decimal | None:
    source = "cost_attribution" if key == "total_friction" else "results_summary"
    value = _decimal((experiment.get(source) or {}).get(key))
    return abs(value) if key == "max_drawdown" and value is not None else value


def compare_versions(left: dict, right: dict) -> dict:
    a, b = left["params"], right["params"]
    differences = {}
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        if key in NUMERIC_PARAMS and _decimal(x) is not None and _decimal(x) == _decimal(y):
            continue
        if x != y or type(x) is not type(y):
            differences[key] = {"before": x, "after": y}
    experiments = [side.get("experiment") or {} for side in (left, right)]
    bases = [exp.get("comparison_basis") or {} for exp in experiments]
    reasons = []
    for side, experiment, basis in zip((left, right), experiments, bases, strict=True):
        if not experiment:
            reasons.append(f"V{side['version']} 尚未运行")
        elif experiment["kind"] != "fixed_combination":
            reasons.append(f"V{side['version']} 不是固定版本实验")
        elif not basis:
            reasons.append(f"V{side['version']} 缺少输入和计算口径")
        elif not all(basis.get(k) for k in BASIS_LABELS if k not in {"membership", "calendar"}):
            reasons.append(f"V{side['version']} 缺少面板、区间、基准或执行口径")
    if all(bases):
        reasons.extend(f"{label}不同" for key, label in BASIS_LABELS.items()
                       if bases[0].get(key) != bases[1].get(key))
        if (bases[0].get("membership") or {}).get("as_of"):
            reasons.append("按截面指数成分回看，仅作探索")
    for key in ("universe", "symbols", "period", "sectors", "include_fundamentals", "benchmark"):
        if key in differences:
            reasons.append(f"输入范围不同（{key}）")
    metrics = {}
    for key in METRICS:
        before, after = (_metric(exp, key) for exp in experiments)
        delta = after - before if not reasons and before is not None and after is not None else None
        metrics[key] = {name: str(value) if value is not None else None
                        for name, value in (("left", before), ("right", after), ("delta", delta))}
    variables = sorted(set(differences) - {"export_inputs", "rebalance_neighbours"})
    return {
        "versions": [left["version"], right["version"]],
        "experiment_ids": [exp.get("id") for exp in experiments],
        "differences": differences, "variables": variables, "comparable": not reasons,
        "reasons": reasons, "basis": bases, "metrics": metrics,
        "single_variable": variables[0] if not reasons and len(variables) == 1 else None,
    }
