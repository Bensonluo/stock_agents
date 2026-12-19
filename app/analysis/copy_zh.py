"""The sentences a report's decision block states to a reader, in Chinese.

Scores, actions, levels and trends stay keys on the wire (``buy``, ``very_high``,
``bullish``): the pages and the engines read them. What this module holds is the
sentence around them, since both execution paths serve these strings as they are.
"""

from collections.abc import Mapping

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


def zh(names: Mapping[str, str], key: object) -> str:
    """A key's Chinese name; the key itself when the map does not name it."""
    return names.get(str(key), str(key))
