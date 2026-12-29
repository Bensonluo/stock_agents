"""Bull vs Bear cross-examination (V2 plan §3.2.H, §6).

Deterministic extraction of the strongest arguments on both sides from an
analysis packet. Every point carries an ``evidence_ref`` pointing at the
block it came from — arguments may not cite numbers that are not in the
packet. LLM narration can wrap this later; the selection itself must stay
reproducible.
"""

from __future__ import annotations

from typing import Any

from app.analysis.copy_zh import TREND_ZH, zh

# Max arguments kept per side.
MAX_POINTS_PER_SIDE = 3

TECHNICAL_REF = "technical_analysis.signals+weekly_sma"
FUNDAMENTAL_REF = "fundamental_analysis"
QUALITY_REF = "fundamental_analysis.quality"
VALUATION_REF = "fundamental_analysis.valuation_scenarios"
SENTIMENT_REF = "sentiment_analysis"
RISK_REF = "risk_assessment.metrics"


def bull_bear_debate(symbol: str, packet: dict[str, Any]) -> dict[str, Any]:
    """Extract bull/bear arguments for one symbol from its analysis blocks."""
    technical = packet.get("technical_analysis") or {}
    fundamental = packet.get("fundamental_analysis") or {}
    sentiment_flat = packet.get("sentiment_analysis") or {}
    risk = packet.get("risk_assessment") or {}

    bull: list[dict[str, Any]] = []
    bear: list[dict[str, Any]] = []

    _technical_arguments(technical, bull, bear)
    _fundamental_arguments(fundamental, bull, bear)
    _sentiment_arguments(sentiment_flat, bull, bear)
    _risk_arguments(risk, bear)

    bull.sort(key=lambda point: point["strength"], reverse=True)
    bear.sort(key=lambda point: point["strength"], reverse=True)

    top_bull = bull[0] if bull else None
    top_bear = bear[0] if bear else None

    counter = top_bear["claim"] if top_bear else None
    invalidation = _invalidation(bear)
    if top_bull and top_bear is None:
        # One-sided packet: a thesis with no named counter reads as
        # unverifiable confidence. State the evidence gap as the counter
        # and mirror the top bull signal as the invalidation — both
        # derived from the packet, no numbers outside it (live 600519,
        # 2026-11-28: every dimension bullish → both fields None).
        refs = sorted({point["evidence_ref"] for point in bull})
        counter = (
            f"数据包里没有空头侧的证据;多方论据建立在 {len(bull)} 条信号上" f"({', '.join(refs)})。"
        )
        invalidation = _mirror_invalidation(top_bull)

    return {
        "symbol": symbol,
        "bull_points": bull[:MAX_POINTS_PER_SIDE],
        "bear_points": bear[:MAX_POINTS_PER_SIDE],
        "thesis": top_bull["claim"] if top_bull else None,
        "strongest_counter": counter,
        "invalidation": invalidation,
    }


def _invalidation(bear: list[dict[str, Any]]) -> str | None:
    """A past observation is evidence, never a future criterion by itself."""
    if not bear:
        return None
    point = next((item for item in bear if item.get("severity") == "critical"), bear[0])
    return {
        TECHNICAL_REF: "下一次收盘后，复查日线趋势是否继续下行。",
        QUALITY_REF: "下一期财报披露后，复查原有财务风险是否仍然存在。",
        VALUATION_REF: "下一次更新盈利假设后，复查估值区间是否仍低于当时市价。",
        SENTIMENT_REF: "下次更新新闻样本后，复查负面情绪是否持续。",
        RISK_REF: "下一次风险评估时，复查相同压力情景下的回撤是否扩大。",
    }.get(point.get("evidence_ref"))


# Mirror texts for the one-sided fallback: the logical negation of the top
# bull signal, keyed by its evidence_ref. Qualitative only — no numbers the
# packet did not already carry.
_INVALIDATION_MIRRORS = {
    TECHNICAL_REF: "技术面趋势转为下跌(情绪跌破零轴)。",
    QUALITY_REF: "基本面趋势转弱(营收转为收缩)。",
    VALUATION_REF: "多方的假设不再成立(给出的上行空间失效)。",
    SENTIMENT_REF: "新闻情绪转为明显偏空。",
    RISK_REF: "风险状况恶化到压力区间之外。",
}


def _mirror_invalidation(top_bull: dict[str, Any]) -> str:
    """Failure condition for a thesis with no bear evidence: the top bull
    signal's own reversal."""
    return _INVALIDATION_MIRRORS.get(top_bull["evidence_ref"]) or (
        f"最强的多方信号({top_bull['evidence_ref']})掉头。"
    )


def _technical_arguments(technical: dict, bull: list, bear: list) -> None:
    signals = technical.get("signals") or {}
    trend = str(signals.get("trend", "neutral"))
    score = (technical.get("sentiment") or {}).get("score", 0) or 0

    if trend in ("bullish", "strong_bullish"):
        bull.append(
            {
                "claim": f"日线趋势{zh(TREND_ZH, trend)}(技术面情绪 {score:+.0f})。",
                "evidence_ref": TECHNICAL_REF,
                "strength": 60 if trend == "strong_bullish" else 40,
            }
        )
    elif trend in ("bearish", "strong_bearish"):
        bear.append(
            {
                "claim": f"日线趋势{zh(TREND_ZH, trend)}(技术面情绪 {score:+.0f})。",
                "evidence_ref": TECHNICAL_REF,
                "strength": 60 if trend == "strong_bearish" else 40,
            }
        )

    weekly = technical.get("weekly_sma") or {}
    alignment = (weekly.get("alignment") or {}).get("state")
    weeks = (weekly.get("alignment") or {}).get("weeks_in_state") or 0
    if alignment == "bullish":
        bull.append(
            {
                "claim": f"周线均线呈多头排列,已持续 {weeks} 周。",
                "evidence_ref": TECHNICAL_REF,
                "strength": min(90, 50 + weeks),
            }
        )
    elif alignment == "bearish":
        bear.append(
            {
                "claim": f"周线均线呈空头排列,已持续 {weeks} 周。",
                "evidence_ref": TECHNICAL_REF,
                "strength": min(90, 50 + weeks),
            }
        )

    for _pair, cross in (weekly.get("crosses") or {}).items():
        if cross.get("status") == "observed" and (cross.get("weeks_since") or 99) <= 8:
            if cross.get("direction") == "golden":
                bull.append(
                    {
                        "claim": f"近期出现金叉({cross['weeks_since']} 周前,此后收益 {cross.get('return_since_pct', 0):+.1f}%)。",
                        "evidence_ref": TECHNICAL_REF,
                        "strength": 55,
                    }
                )
            else:
                bear.append(
                    {
                        "claim": f"近期出现死叉({cross['weeks_since']} 周前)。",
                        "evidence_ref": TECHNICAL_REF,
                        "strength": 55,
                    }
                )


def _fundamental_arguments(fundamental: dict, bull: list, bear: list) -> None:
    quality = fundamental.get("quality") or {}
    for flag in quality.get("red_flags") or []:
        bear.append(
            {
                "claim": f"风险警示:{flag.get('detail') or flag.get('code')}",
                "evidence_ref": QUALITY_REF,
                "strength": 85 if flag.get("severity") == "critical" else 45,
                "severity": flag.get("severity"),
            }
        )

    revenue = quality.get("revenue_trend") or {}
    cagr = revenue.get("cagr") if isinstance(revenue, dict) else None
    if isinstance(cagr, int | float):
        if cagr >= 0.10:
            bull.append(
                {
                    "claim": f"营收在报表窗口内的年复合增速 {cagr:+.1%}。",
                    "evidence_ref": QUALITY_REF,
                    "strength": min(80, 40 + int(cagr * 100)),
                }
            )
        elif cagr < 0:
            bear.append(
                {
                    "claim": f"营收正在收缩,年复合增速 {cagr:+.1%}。",
                    "evidence_ref": QUALITY_REF,
                    "strength": 50,
                }
            )

    scenarios = (fundamental.get("valuation_scenarios") or {}).get("scenarios") or {}
    bull_upside = _upside_from(scenarios, "bull")
    bear_upside = _upside_from(scenarios, "bear")
    if bull_upside is not None and bull_upside >= 10:
        bull.append(
            {
                "claim": f"乐观情形下的估值对应 {bull_upside:+.1f}% 的上行空间(基于给定假设)。",
                "evidence_ref": VALUATION_REF,
                "strength": min(75, 30 + int(bull_upside)),
            }
        )
    if bear_upside is not None and bear_upside <= -20:
        bear.append(
            {
                "claim": f"悲观情形下的估值对应 {bear_upside:+.1f}% 的下行空间。",
                "evidence_ref": VALUATION_REF,
                "strength": min(75, 30 + int(abs(bear_upside))),
            }
        )


def _upside_from(scenarios: dict[str, Any], side: str) -> float | None:
    values = []
    for _method, blocks in scenarios.items():
        upside = (blocks or {}).get("upside_pct")
        if isinstance(upside, int | float):
            values.append(upside)
    return min(values) if side == "bear" and values else (max(values) if values else None)


def _sentiment_arguments(sentiment: dict, bull: list, bear: list) -> None:
    score = sentiment.get("score", 0) or 0
    if score >= 30:
        bull.append(
            {
                "claim": f"新闻情绪明显偏多({score:+.0f})。",
                "evidence_ref": SENTIMENT_REF,
                "strength": min(50, 20 + int(score / 2)),
            }
        )
    elif score <= -30:
        bear.append(
            {
                "claim": f"新闻情绪明显偏空({score:+.0f})。",
                "evidence_ref": SENTIMENT_REF,
                "strength": min(50, 20 + int(abs(score) / 2)),
            }
        )


def _risk_arguments(risk: dict, bear: list) -> None:
    metrics = risk.get("metrics") or {}
    stress = (risk.get("stress_scenarios") or {}).get("scenarios") or {}
    shock = stress.get("market_-20pct")
    if isinstance(shock, int | float) and shock <= -0.30:
        bear.append(
            {
                "claim": f"市场下跌 20% 的情形下,这里约有 {shock:+.0%} 的回撤(β {metrics.get('beta')})。",
                "evidence_ref": RISK_REF,
                "strength": min(70, 40 + int(abs(shock) * 100)),
            }
        )
