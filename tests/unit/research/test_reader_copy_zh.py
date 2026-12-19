"""The research synthesis states its arguments, conditions and findings to a reader in Chinese.

Severity, evidence references and verdicts stay keys (``critical``, ``veto``); the claim
around them is what this holds. The numbers are the packet's own, restated as they were.
"""

import datetime as dt

from app.research.auditor import audit_packets
from app.research.committee import committee_review
from app.research.debate import bull_bear_debate

TODAY = dt.date(2026, 12, 19)


def _packet() -> dict:
    return {
        "technical_analysis": {
            "signals": {"trend": "bullish"},
            "sentiment": {"score": 35},
            "weekly_sma": {
                "alignment": {"state": "bullish", "weeks_in_state": 10},
                "crosses": {
                    "sma_10_20": {
                        "status": "observed",
                        "direction": "golden",
                        "weeks_since": 3,
                        "return_since_pct": 4.2,
                    }
                },
            },
        },
        "fundamental_analysis": {
            "quality": {
                "red_flags": [{"code": "REV_DECL", "detail": "", "severity": "warning"}],
                "revenue_trend": {"cagr": 0.12},
            },
            "valuation_scenarios": {
                "scenarios": {"dcf": {"upside_pct": 25.0}, "pe": {"upside_pct": -30.0}}
            },
        },
        "sentiment_analysis": {"score": 40},
        "risk_assessment": {
            "metrics": {"beta": 2.18},
            "stress_scenarios": {"scenarios": {"market_-20pct": -0.44}},
        },
    }


def test_each_argument_states_the_packets_reading_in_chinese():
    debate = bull_bear_debate("NVDA", _packet())

    # Three points a side are kept, the strongest first.
    assert [point["claim"] for point in debate["bull_points"]] == [
        "周线均线呈多头排列,已持续 10 周。",
        "近期出现金叉(3 周前,此后收益 +4.2%)。",
        "乐观情形下的估值对应 +25.0% 的上行空间(基于给定假设)。",
    ]
    assert [point["claim"] for point in debate["bear_points"]] == [
        "市场下跌 20% 的情形下,这里约有 -44% 的回撤(β 2.18)。",
        "悲观情形下的估值对应 -30.0% 的下行空间。",
        "风险警示:REV_DECL",
    ]
    # Strengths and references are what sort and cite the points: unchanged.
    assert [point["strength"] for point in debate["bear_points"]] == [70, 60, 45]
    assert [point["evidence_ref"] for point in debate["bear_points"]] == [
        "risk_assessment.metrics",
        "fundamental_analysis.valuation_scenarios",
        "fundamental_analysis.quality",
    ]


def _claims(packet: dict, side: str) -> list[str]:
    return [point["claim"] for point in bull_bear_debate("NVDA", packet)[side]]


def test_the_bear_side_of_each_reading():
    def bear_only(**changes) -> list[str]:
        packet = _packet()
        packet["fundamental_analysis"] = {"quality": {"revenue_trend": {}}}
        packet["sentiment_analysis"] = {}
        packet["risk_assessment"] = {}
        for path, value in changes.items():
            keys = path.split("__")
            block = packet
            for key in keys[:-1]:
                block = block[key]
            block[keys[-1]] = value
        return _claims(packet, "bear_points")

    assert bear_only(
        fundamental_analysis__quality={
            "red_flags": [{"code": "X", "detail": "auditor resigned", "severity": "critical"}]
        }
    ) == ["风险警示:auditor resigned"]
    assert bear_only(fundamental_analysis__quality={"revenue_trend": {"cagr": -0.05}}) == [
        "营收正在收缩,年复合增速 -5.0%。"
    ]
    assert bear_only(
        fundamental_analysis__valuation_scenarios={"scenarios": {"dcf": {"upside_pct": -30.0}}}
    ) == ["悲观情形下的估值对应 -30.0% 的下行空间。"]
    assert bear_only(sentiment_analysis={"score": -40}) == ["新闻情绪明显偏空(-40)。"]
    assert bear_only(technical_analysis__signals={"trend": "bearish"}) == [
        "日线趋势看跌(技术面情绪 +35)。"
    ]
    assert bear_only(
        technical_analysis__weekly_sma__alignment={"state": "bearish", "weeks_in_state": 6}
    ) == ["周线均线呈空头排列,已持续 6 周。"]
    assert bear_only(
        technical_analysis__weekly_sma__crosses={
            "sma_10_20": {"status": "observed", "direction": "death", "weeks_since": 2}
        }
    ) == ["近期出现死叉(2 周前)。"]


def test_thesis_counter_and_invalidation_read_in_chinese():
    both = bull_bear_debate("NVDA", _packet())
    assert both["invalidation"] == "市场下跌 20% 的情形下,这里约有 -44% 的回撤(β 2.18)。"

    one_sided = _packet()
    one_sided["fundamental_analysis"]["quality"] = {"revenue_trend": {"cagr": 0.12}}
    one_sided["fundamental_analysis"]["valuation_scenarios"] = {
        "scenarios": {"pe": {"upside_pct": 12.0}}
    }
    one_sided["risk_assessment"] = {"metrics": {"beta": 1.1}}
    only_bull = bull_bear_debate("NVDA", one_sided)
    assert only_bull["bear_points"] == []
    assert only_bull["strongest_counter"] == (
        "数据包里没有空头侧的证据;多方论据建立在 6 条信号上"
        "(fundamental_analysis.quality, fundamental_analysis.valuation_scenarios, "
        "sentiment_analysis, technical_analysis.signals+weekly_sma)。"
    )
    # Nothing contradicts the thesis, so its own reversal is the invalidation.
    assert only_bull["invalidation"] == "技术面趋势转为下跌(情绪跌破零轴)。"


def test_a_mirrored_invalidation_negates_the_top_bull_signal_in_chinese():
    news_only = _packet()
    news_only["technical_analysis"] = {}
    news_only["fundamental_analysis"] = {}
    news_only["risk_assessment"] = {}
    only_news = bull_bear_debate("NVDA", news_only)
    assert only_news["bull_points"][0]["evidence_ref"] == "sentiment_analysis"
    assert only_news["invalidation"] == "新闻情绪转为明显偏空。"

    revenue_only = _packet()
    revenue_only["technical_analysis"] = {}
    revenue_only["sentiment_analysis"] = {}
    revenue_only["risk_assessment"] = {}
    revenue_only["fundamental_analysis"]["valuation_scenarios"] = {}
    revenue_only["fundamental_analysis"]["quality"] = {"revenue_trend": {"cagr": 0.12}}
    assert (
        bull_bear_debate("NVDA", revenue_only)["invalidation"] == "基本面趋势转弱(营收转为收缩)。"
    )


RISKY = {
    "risk_level": "high",
    "position_recommendation": {"max_position_size": 12},
    "stress_scenarios": {"scenarios": {}},
}


def _review(risk: dict | None, quality: dict | None = None, audit: str = "pass") -> dict:
    return committee_review("TEST", risk=risk, quality=quality or {}, audit_verdict=audit)


def test_committee_conditions_read_in_chinese():
    limited = _review(RISKY)
    assert (limited["verdict"], limited["position_cap_pct"]) == ("limit", 5)
    assert limited["conditions"] == [
        "仓位上限为组合的 5%。",
        "必须设置止损。",
        "引擎建议 12% — 被委员会下调。",
    ]

    blocked = _review(RISKY, audit="blocked")
    assert blocked["conditions"] == ["证据审计拦下了这份数据包:数据过期或存在关键冲突。"]

    flagged = _review(
        None, {"red_flags": [{"severity": "critical", "code": "X", "detail": "flag text"}]}
    )
    assert flagged["verdict"] == "veto"
    assert flagged["conditions"] == ["关键基本面风险警示:flag text"]

    insufficient = _review({"risk_level": "insufficient_data"})
    assert insufficient["verdict"] == "watch"
    assert insufficient["conditions"] == ["风险指标不足 — 仅作观察,不下仓位结论。"]

    very_high = _review({**RISKY, "risk_level": "very_high"})
    assert very_high["conditions"] == ["风险等级为极高。"]

    medium = _review({**RISKY, "risk_level": "medium"})
    assert medium["conditions"] == ["仓位控制在建议上限内;关注波动率分位。"]

    low = _review({**RISKY, "risk_level": "low"})
    assert low["verdict"] == "approve"
    assert low["conditions"] == ["测算风险偏低本身不足以支持建仓;方向须来自估值或动量方面的证据。"]


def test_auditor_findings_read_in_chinese():
    findings = audit_packets(
        {
            "symbols": ["MISSING"],
            "market_data": {"OLD": {"current_price": 10, "as_of": "2026-11-19"}, "NONE": {}},
        },
        today=TODAY,
    )
    stale = {(f["symbol"], f["subject"]): f["detail"] for f in findings["stale"]}
    insufficient = {(f["symbol"], f["subject"]): f["detail"] for f in findings["insufficient"]}
    assert stale[("OLD", "market_data.as_of")] == "数据已有 30 天(截至 2026-11-19)。"
    assert (
        insufficient[("NONE", "market_data")] == "没有可用的行情数据(缺价格与截止日 — 抓取失败)。"
    )
    assert insufficient[("MISSING", "market_data")] == "缺少行情数据块(抓取失败或未覆盖该代码)。"
    assert insufficient[("MISSING", "technical_analysis")] == "没有可用的数据块(缺失或抓取失败)。"


def test_auditor_states_a_conflict_between_flags_and_momentum_in_chinese():
    def conflicts(tech_score: int, severity: str) -> list[str]:
        findings = audit_packets(
            {
                "market_data": {},
                "technical_analysis": {"TEST": {"sentiment": {"score": tech_score}}},
                "fundamental_analysis": {
                    "TEST": {"quality": {"red_flags": [{"code": "X", "severity": severity}]}}
                },
                "sentiment_analysis": {},
            },
            today=TODAY,
        )
        return [f["detail"] for f in findings["conflicts"]]

    assert conflicts(30, "critical") == [
        "关键基本面风险警示与看多的动量或新闻同时存在;结论不能无视这些警示。"
    ]
    assert conflicts(45, "warning") == ["基本面风险警示与强劲的技术面动量同时存在。"]
