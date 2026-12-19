"""The English reading of the fixed sentences the risk, regime and committee
engines state in Chinese.

Those engines write one sentence per situation and carry no language of
their own, so a report asked for in English restates each sentence here, at
the report builder, before a reader sees it. A sentence is restated only when
it matches one template whole; anything else (a red flag's own detail, an
LLM-written claim) is left as stated.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

_WHERE = r"(?P<where>\([^)]*\))?"
_SCALE = r"(?P<scale>\([^)]*\))?"

_RULES: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str]]] = [
    # Risk committee conditions.
    (
        re.compile(r"证据审计拦下了这份数据包:数据过期或存在关键冲突。"),
        lambda m: (
            "The evidence audit blocked this packet: the data is stale or "
            "carries a key conflict."
        ),
    ),
    (
        re.compile(r"关键基本面风险警示:(?P<rest>.+)"),
        lambda m: f"Critical fundamental red flag: {m['rest']}",
    ),
    (
        re.compile(r"风险指标不足 — 仅作观察,不下仓位结论。"),
        lambda m: "Risk readings are insufficient — watch only, no position conclusion.",
    ),
    (re.compile(r"风险等级为极高。"), lambda m: "The risk level is very high."),
    (re.compile(r"仓位上限为组合的 5%。"), lambda m: "Position capped at 5% of the portfolio."),
    (re.compile(r"必须设置止损。"), lambda m: "A stop-loss is mandatory."),
    (
        re.compile(r"引擎建议 (?P<size>\S+)% — 被委员会下调。"),
        lambda m: f"The engine's {m['size']}% suggestion was cut by the committee.",
    ),
    (
        re.compile(r"仓位控制在建议上限内;关注波动率分位。"),
        lambda m: ("Keep the position within the suggested cap; watch the volatility percentile."),
    ),
    (
        re.compile(r"测算风险偏低本身不足以支持建仓;方向须来自估值或动量方面的证据。"),
        lambda m: (
            "Low measured risk alone does not support a position; the direction must "
            "come from valuation or momentum evidence."
        ),
    ),
    # Risk assessment warnings.
    (
        re.compile(r"标的自身风险高,可考虑降低仓位。"),
        lambda m: "The stock's own risk is high; a smaller position is worth considering.",
    ),
    (
        re.compile(r"日波动较大\((?P<vol>[^)]+)\)。"),
        lambda m: f"Large daily volatility ({m['vol']}).",
    ),
    (
        re.compile(r"历史上出现过深度回撤\((?P<dd>[^)]+)\)。"),
        lambda m: f"A deep drawdown has occurred before ({m['dd']}).",
    ),
    (
        re.compile(r"β 不可用:对齐后的基准历史不足。"),
        lambda m: "Beta unavailable: too little aligned benchmark history.",
    ),
    (
        re.compile(r"日均成交额偏低:退出较大仓位需要数日而非数小时。"),
        lambda m: "Low average daily turnover: exiting a large position takes days, not hours.",
    ),
    (
        re.compile(r"数据不足以做详细的风险评估"),
        lambda m: "Not enough data for a detailed risk assessment",
    ),
    # Decision warnings.
    (
        re.compile(r"本条建议的置信度较低,可等信号更清晰后再定。"),
        lambda m: (
            "This recommendation rests on low confidence; waiting for a clearer "
            "signal is an option."
        ),
    ),
    (
        re.compile(r"标的自身风险高 — 买入需严格止损并限制仓位。"),
        lambda m: (
            "The stock's own risk is high — a buy needs a strict stop-loss and "
            "a capped position."
        ),
    ),
    (
        re.compile(r"信号确信度高 — 请确认它与自己的风险承受度相符。"),
        lambda m: ("The signal is high-conviction — check that it fits your own risk tolerance."),
    ),
    # Market-regime warnings.
    (
        re.compile(r"逆势入场:基准处于下跌趋势" + _WHERE + r" — 逆势买入的历史胜率偏低。"),
        lambda m: (
            "Buying against the trend: the benchmark is in a downtrend"
            + (f" {_b(m['where'])}" if m["where"] else "")
            + " — buying against a downtrend has a lower historical win rate."
        ),
    ),
    (
        re.compile(r"市场波动处于高位" + _SCALE + r" — 波动会更大,仓位需相应收敛。"),
        lambda m: (
            "Market volatility is elevated"
            + (f" {_b(m['scale'])}" if m["scale"] else "")
            + " — swings will be larger, so the position should shrink with them."
        ),
    ),
    (
        re.compile(r"基准较 52 周高点低 (?P<dd>\S+) — 有接飞刀的风险;宜分批建仓而非一次入场。"),
        lambda m: (
            f"The benchmark sits {m['dd']} below its 52-week high — catching a "
            "falling knife is a risk; building the position in steps beats one entry."
        ),
    ),
    # Option-implied regime warnings.
    (
        re.compile(
            r"期权市场正在定价恐慌"
            + _WHERE
            + r" — 恐慌中入场波动大、成交不稳;宜分批建仓而非一次入场。"
        ),
        lambda m: (
            "The options market is pricing panic"
            + (f" {_b(m['where'])}" if m["where"] else "")
            + " — entering in a panic brings large swings and unstable fills; "
            "building the position in steps beats one entry."
        ),
    ),
    (
        re.compile(
            r"期权市场偏自满"
            + _WHERE
            + r" — 下跌保护便宜,尾部风险可能被低估;波动率重新定价可能冲击新入场的仓位。"
        ),
        lambda m: (
            "The options market leans complacent"
            + (f" {_b(m['where'])}" if m["where"] else "")
            + " — downside protection is cheap and the tail risk may be understated; "
            "a repricing of volatility can hit a newly opened position."
        ),
    ),
]

# The research synthesis's sentences, restated by the same whole-match rule.
# Imported here: that module restates nothing this one does, and the sentence
# entry point stays `english_sentence`.
from app.analysis.research_sentences_en import RESEARCH_RULES  # noqa: E402

_RULES += RESEARCH_RULES

# The optional brackets above are stated in Chinese; the English reading of each.
_BRACKETS: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str]]] = [
    (re.compile(r"\((?P<v>[^,]+),相对 200 日均线\)"), lambda m: f"({m['v']} vs the 200-day mean)"),
    (
        re.compile(r"\((?P<r>\S+) 倍于全窗口水平\)"),
        lambda m: f"({m['r']} times the full-window level)",
    ),
    (
        re.compile(r"\(QVIX 处于 1 年分位 (?P<p>\S+)\)"),
        lambda m: f"(QVIX at the 1-year {m['p']} percentile)",
    ),
]


def english_sentence(sentence: str) -> str:
    """The English reading of one fixed sentence; itself when it states another."""
    text = sentence.strip()
    for pattern, write in _RULES:
        match = pattern.fullmatch(text)
        if match:
            # A quoted detail is a sentence of its own (a red flag inside a claim).
            restated = write(match)
            if pattern.groupindex.get("detail"):
                restated = restated[: -len(match["detail"])] + english_sentence(match["detail"])
            return _english_brackets(restated)
    return sentence


def english_sentences(sentences: Iterable[str] | None) -> list[str]:
    """`english_sentence` over a list; a list left as given when it states none."""
    if not sentences:
        return []
    return [english_sentence(item) for item in sentences]


def _b(bracket: str) -> str:
    """The English reading of a bracket; an empty one stays empty."""
    return _english_brackets(bracket) if bracket else ""


def _english_brackets(text: str) -> str:
    for pattern, write in _BRACKETS:
        match = pattern.fullmatch(text)
        if match:
            return write(match)
    return text
