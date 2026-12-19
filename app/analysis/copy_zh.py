"""The sentences a report's decision block states to a reader, in Chinese.

Scores, actions, levels and trends stay keys on the wire (``buy``, ``very_high``,
``bullish``): the pages and the engines read them. What this module holds is the
sentence around them, since both execution paths serve these strings as they are.
"""

from collections.abc import Mapping
from dataclasses import dataclass

DIMENSION_ZH: dict[str, str] = {
    "fundamental": "基本面",
    "technical": "技术面",
    "sentiment": "情绪",
    "risk": "风险",
}

RECOMMENDATION_ZH: dict[str, str] = {
    "strong_buy": "强烈买入",
    "buy": "买入",
    "add": "加仓",
    "hold": "持有",
    "reduce": "减持",
    "sell": "卖出",
    "strong_sell": "强烈卖出",
}

TREND_ZH: dict[str, str] = {
    "strong_bullish": "强势看涨",
    "bullish": "看涨",
    "neutral": "中性",
    "bearish": "看跌",
    "strong_bearish": "强势看跌",
}

COMMITTEE_VERDICT_ZH: dict[str, str] = {
    "approve": "通过",
    "limit": "限制",
    "veto": "否决",
    "watch": "观察",
}

RISK_LEVEL_ZH: dict[str, str] = {
    "very_low": "极低",
    "low": "低",
    "medium": "中",
    "high": "高",
    "very_high": "极高",
}


# The same keys in English, for a report asked for in English.
DIMENSION_EN: dict[str, str] = {
    "fundamental": "Fundamental",
    "technical": "Technical",
    "sentiment": "Sentiment",
    "risk": "Risk",
}

RECOMMENDATION_EN: dict[str, str] = {
    "strong_buy": "Firm Buy",
    "buy": "Buy",
    "add": "Add",
    "hold": "Hold",
    "reduce": "Reduce",
    "sell": "Sell",
    "strong_sell": "Firm Sell",
}

TREND_EN: dict[str, str] = {
    "strong_bullish": "firmly bullish",
    "bullish": "bullish",
    "neutral": "neutral",
    "bearish": "bearish",
    "strong_bearish": "firmly bearish",
}

# Where the price sits among the valuation's own cases ("what is priced in").
PRICED_IN: dict[str, dict[str, str]] = {
    "zh": {
        "bear": "悲观情形",
        "base": "基准情形",
        "bull": "乐观情形",
        "within": "现价落在三种情形之间,最接近{case}(距{short} {distance})。",
        "above_bear": "三种情形都高于现价,悲观情形也高出 {distance}。",
        "below_bull": "三种情形都低于现价,乐观情形也低出 {distance}。",
    },
    "en": {
        "bear": "bear case",
        "base": "base case",
        "bull": "bull case",
        "within": "The price sits within the three cases, closest to the {case} ({distance} from it).",
        "above_bear": "All three cases sit above the price; even the bear case is {distance} above it.",
        "below_bull": "All three cases sit below the price; even the bull case is {distance} below it.",
    },
}

# The per-horizon watch lines of the recommendations block.
WATCH_EN: dict[str, str] = {
    "alignment": "Weekly averages in a {state} alignment ({weeks} weeks)",
    "alignment_plain": "Weekly averages in a {state} alignment",
    "cross": "{direction} cross",
    "weeks_ago": " ({weeks} weeks ago)",
    "scenario_range": "Scenario range {low} ~ {high}",
    "red_flags": "Red flags: {count}",
    "invalidation": "Invalidation: {text}",
}

RISK_LEVEL_EN: dict[str, str] = {
    "very_low": "very low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "very_high": "very high",
}


def zh(names: Mapping[str, str], key: object) -> str:
    """A key's Chinese name; the key itself when the map does not name it."""
    return names.get(str(key), str(key))


@dataclass(frozen=True)
class DecisionCopy:
    """The words a decision's reasoning is written with, in one language."""

    dimension: Mapping[str, str]
    recommendation: Mapping[str, str]
    trend: Mapping[str, str]
    risk_level: Mapping[str, str]
    only_risk: str
    nothing: str
    no_quotes: str
    kept: str
    composite: str
    missing: str
    stale: str
    unknown_date: str
    joiner: str
    names_joiner: str


DECISION_COPY: dict[str, DecisionCopy] = {
    "zh": DecisionCopy(
        dimension=DIMENSION_ZH,
        recommendation=RECOMMENDATION_ZH,
        trend=TREND_ZH,
        risk_level=RISK_LEVEL_ZH,
        only_risk="只有风险数据 — 仅凭风险不足以给出建议;以零置信度持有",
        nothing="没有任何维度有数据可评;以零置信度持有",
        no_quotes="行情数据不可用 — 技术面无从评分;不下方向判断,以零置信度持有",
        kept="(保留的证据: {evidence})",
        composite="综合评分",
        missing="{names} 不可用 — 权重已重新归一",
        stale=";行情数据截至 {as_of} 已不新鲜",
        unknown_date="未知日期",
        joiner=", ",
        names_joiner="、",
    ),
    "en": DecisionCopy(
        dimension=DIMENSION_EN,
        recommendation=RECOMMENDATION_EN,
        trend=TREND_EN,
        risk_level=RISK_LEVEL_EN,
        only_risk="Only risk data — risk alone does not support a recommendation; "
        "holding at zero confidence",
        nothing="No dimension has data to score; holding at zero confidence",
        no_quotes="Market data unavailable — the technical dimension cannot be scored; "
        "no direction is called, holding at zero confidence",
        kept=" (evidence kept: {evidence})",
        composite="Composite score",
        missing="{names} unavailable — weights renormalized",
        stale="; price data as of {as_of} is stale",
        unknown_date="an unknown date",
        joiner=", ",
        names_joiner=", ",
    ),
}


def decision_copy(lang: str = "zh") -> DecisionCopy:
    """A decision's words; Chinese, or English for a report asked for in English."""
    return DECISION_COPY["en"] if lang == "en" else DECISION_COPY["zh"]
