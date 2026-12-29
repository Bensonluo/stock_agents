"""The English reading of the research synthesis's fixed sentences: the
debate's claims and mirrored invalidation conditions, the auditor's findings
and the quality engine's red flag details.

Same contract as `app.analysis.sentences_en`: a sentence is restated only
when it matches a template whole. A detail quoted inside another sentence is
restated on its own, and anything no template covers is left as stated.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_TREND_ZH = {
    "强势看涨": "firmly bullish",
    "看涨": "bullish",
    "中性": "neutral",
    "看跌": "bearish",
    "强势看跌": "firmly bearish",
}
_TREND_RE = "|".join(_TREND_ZH)


def _trend(name: str) -> str:
    return _TREND_ZH[name]


RESEARCH_RULES: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str]]] = [
    (
        re.compile(rf"日线趋势(?P<trend>{_TREND_RE})\(技术面情绪 (?P<score>[^)]+)\)。"),
        lambda m: f"Daily trend {_trend(m['trend'])} (technical sentiment {m['score']}).",
    ),
    (
        re.compile(r"周线均线呈多头排列,已持续 (?P<weeks>\d+) 周。"),
        lambda m: f"The weekly averages sit in a bullish alignment, for {m['weeks']} weeks.",
    ),
    (
        re.compile(r"周线均线呈空头排列,已持续 (?P<weeks>\d+) 周。"),
        lambda m: f"The weekly averages sit in a bearish alignment, for {m['weeks']} weeks.",
    ),
    (
        re.compile(r"近期出现金叉\((?P<weeks>\d+) 周前,此后收益 (?P<ret>[^)]+)\)。"),
        lambda m: f"A golden cross {m['weeks']} weeks ago (return since then {m['ret']}).",
    ),
    (
        re.compile(r"近期出现死叉\((?P<weeks>\d+) 周前\)。"),
        lambda m: f"A death cross {m['weeks']} weeks ago.",
    ),
    (re.compile(r"风险警示:(?P<detail>.+)"), lambda m: f"Red flag: {m['detail']}"),
    (
        re.compile(r"营收在报表窗口内的年复合增速 (?P<cagr>\S+)。"),
        lambda m: f"Revenue grew at a compound annual {m['cagr']} over the statement window.",
    ),
    (
        re.compile(r"营收正在收缩,年复合增速 (?P<cagr>\S+)。"),
        lambda m: f"Revenue is contracting, at a compound annual {m['cagr']}.",
    ),
    (
        re.compile(r"乐观情形下的估值对应 (?P<up>\S+) 的上行空间\(基于给定假设\)。"),
        lambda m: (
            f"The bull-case valuation implies {m['up']} of upside (on the stated assumptions)."
        ),
    ),
    (
        re.compile(r"悲观情形下的估值对应 (?P<down>\S+) 的下行空间。"),
        lambda m: f"The bear-case valuation implies a move of {m['down']} on the downside.",
    ),
    (
        re.compile(r"新闻情绪明显偏多\((?P<score>[^)]+)\)。"),
        lambda m: f"News sentiment is clearly positive ({m['score']}).",
    ),
    (
        re.compile(r"新闻情绪明显偏空\((?P<score>[^)]+)\)。"),
        lambda m: f"News sentiment is clearly negative ({m['score']}).",
    ),
    (
        re.compile(r"市场下跌 20% 的情形下,这里约有 (?P<shock>\S+) 的回撤\(β (?P<beta>[^)]+)\)。"),
        lambda m: (
            f"In a 20% market fall this name draws down about {m['shock']} (β {m['beta']})."
        ),
    ),
    (
        re.compile(
            r"数据包里没有空头侧的证据;多方论据建立在 (?P<count>\d+) 条信号上\((?P<refs>[^)]*)\)。"
        ),
        lambda m: (
            f"The packet carries no bear-side evidence; the bull case rests on "
            f"{m['count']} signals ({m['refs']})."
        ),
    ),
    (
        re.compile(r"最强的多方信号\((?P<ref>[^)]+)\)掉头。"),
        lambda m: f"The strongest bull signal ({m['ref']}) turns.",
    ),
    # Future review checks are distinct from observations in the bear case.
    (re.compile(r"下一次收盘后，复查日线趋势是否继续下行。"),
     lambda m: "After the next close, check whether the daily trend is still falling."),
    (re.compile(r"下一期财报披露后，复查原有财务风险是否仍然存在。"),
     lambda m: "At the next filing, check whether the financial risk persists."),
    (re.compile(r"下一次更新盈利假设后，复查估值区间是否仍低于当时市价。"),
     lambda m: "When earnings estimates change, check the valuation range against the market price."),
    (re.compile(r"下次更新新闻样本后，复查负面情绪是否持续。"),
     lambda m: "When the news sample updates, check whether sentiment remains negative."),
    (re.compile(r"下一次风险评估时，复查相同压力情景下的回撤是否扩大。"),
     lambda m: "At the next risk review, compare drawdowns under the same stress scenario."),
    # Mirrored invalidation conditions.
    (
        re.compile(r"技术面趋势转为下跌\(情绪跌破零轴\)。"),
        lambda m: "The technical trend turns down (sentiment falls below zero).",
    ),
    (
        re.compile(r"基本面趋势转弱\(营收转为收缩\)。"),
        lambda m: "The fundamental trend weakens (revenue turns to contraction).",
    ),
    (
        re.compile(r"多方的假设不再成立\(给出的上行空间失效\)。"),
        lambda m: "The bull assumptions stop holding (the stated upside lapses).",
    ),
    (re.compile(r"新闻情绪转为明显偏空。"), lambda m: "News sentiment turns clearly negative."),
    (
        re.compile(r"风险状况恶化到压力区间之外。"),
        lambda m: "The risk picture worsens beyond the stress band.",
    ),
    # Red flag details (the quality engine).
    (
        re.compile(r"账面盈利,但经营活动现金流为负。"),
        lambda m: "Book profits, but operating cash flow is negative.",
    ),
    (
        re.compile(r"营收同比 (?P<yoy>\S+),正在收缩。"),
        lambda m: f"Revenue is down {m['yoy']} year on year, contracting.",
    ),
    (
        re.compile(r"毛利率在报表窗口内下降 (?P<pp>\S+) 个百分点。"),
        lambda m: f"Gross margin fell {m['pp']} percentage points over the statement window.",
    ),
    (re.compile(r"股东权益为负。"), lambda m: "Stockholders' equity is negative."),
    # Auditor findings.
    (
        re.compile(r"数据已有 (?P<age>\d+) 天\(截至 (?P<as_of>[^)]+)\)。"),
        lambda m: f"The data is {m['age']} days old (as of {m['as_of']}).",
    ),
    (
        re.compile(r"没有可用的行情数据\(缺价格与截止日 — 抓取失败\)。"),
        lambda m: "No usable price data (no price and no as-of date — the fetch failed).",
    ),
    (
        re.compile(r"缺少行情数据块\(抓取失败或未覆盖该代码\)。"),
        lambda m: "The price data block is missing (the fetch failed or the code is not covered).",
    ),
    (
        re.compile(r"没有可用的数据块\(缺失或抓取失败\)。"),
        lambda m: "No usable data block (missing or failed to fetch).",
    ),
    (
        re.compile(r"关键基本面风险警示与看多的动量或新闻同时存在;结论不能无视这些警示。"),
        lambda m: (
            "Critical fundamental red flags sit beside bullish momentum or news; "
            "the conclusion cannot pass them over."
        ),
    ),
    (
        re.compile(r"基本面风险警示与强劲的技术面动量同时存在。"),
        lambda m: "Fundamental red flags sit beside strong technical momentum.",
    ),
    # Event-calendar titles the data layer writes.
    (re.compile(r"财报发布"), lambda m: "Earnings release"),
    (re.compile(r"除息日"), lambda m: "Ex-dividend date"),
    (re.compile(r"股权登记日"), lambda m: "Record date"),
    (re.compile(r"拆股"), lambda m: "Share split"),
    (re.compile(r"业绩预告"), lambda m: "Earnings preannouncement"),
    (re.compile(r"限售解禁"), lambda m: "Share unlock"),
    (re.compile(r"年报/一季报披露截止"), lambda m: "Annual and Q1 report deadline"),
    (re.compile(r"半年报披露截止"), lambda m: "Half-year report deadline"),
    (re.compile(r"三季报披露截止"), lambda m: "Q3 report deadline"),
]
