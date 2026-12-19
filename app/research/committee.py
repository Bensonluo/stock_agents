"""Risk Committee (V2 plan §3.3, §6).

Gate that reviews audited research and returns approve / limit / veto / watch
per symbol. The committee CANNOT create a buy direction — low risk alone
never justifies a position; it can only restrict or permit what the evidence
already supports.
"""

from __future__ import annotations

from typing import Any

# The committee's high-risk / crash-shock position cap. Stated in the limit
# verdict's conditions AND carried as position_cap_pct — the ReAct gate
# applies `min(position_size, position_cap)`, so a limit verdict without the
# cap field never actually bounded the published position.
LIMIT_POSITION_CAP_PCT = 5.0


def committee_review(
    symbol: str,
    *,
    risk: dict[str, Any] | None,
    quality: dict[str, Any] | None,
    audit_verdict: str,
) -> dict[str, Any]:
    """Decide the risk gate for one symbol.

    Returns a verdict, optional position cap and mandatory conditions.
    """
    conditions: list[str] = []

    if audit_verdict == "blocked":
        return _decision(
            "veto",
            ["证据审计拦下了这份数据包:数据过期或存在关键冲突。"],
        )

    quality = quality or {}
    critical_flags = [
        flag for flag in quality.get("red_flags") or [] if flag.get("severity") == "critical"
    ]
    if critical_flags:
        return _decision(
            "veto",
            [
                f"关键基本面风险警示:{flag.get('detail') or flag.get('code')}"
                for flag in critical_flags
            ],
        )

    risk = risk or {}
    risk_level = str(risk.get("risk_level", "insufficient_data"))
    stress = (risk.get("stress_scenarios") or {}).get("scenarios") or {}
    shock_20 = stress.get("market_-20pct")

    if risk_level == "insufficient_data" or not risk:
        return _decision(
            "watch",
            ["风险指标不足 — 仅作观察,不下仓位结论。"],
        )

    position = risk.get("position_recommendation") or {}
    suggested = position.get("max_position_size")

    if risk_level == "very_high":
        return _decision("veto", ["风险等级为极高。"])

    if risk_level == "high" or (isinstance(shock_20, int | float) and shock_20 <= -0.30):
        conditions.append("仓位上限为组合的 5%。")
        conditions.append("必须设置止损。")
        if isinstance(suggested, int | float):
            conditions.append(f"引擎建议 {suggested}% — 被委员会下调。")
        return _decision("limit", conditions, position_cap_pct=LIMIT_POSITION_CAP_PCT)

    if risk_level == "medium":
        conditions.append("仓位控制在建议上限内;关注波动率分位。")
        return _decision("approve", conditions, position_cap_pct=suggested)

    conditions.append("测算风险偏低本身不足以支持建仓;方向须来自估值或动量方面的证据。")
    return _decision("approve", conditions, position_cap_pct=suggested)


def _decision(
    verdict: str, conditions: list[str], position_cap_pct: float | None = None
) -> dict[str, Any]:
    return {
        "verdict": verdict,
        "conditions": conditions,
        "position_cap_pct": position_cap_pct,
    }
