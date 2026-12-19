"""The English reading of the fixed risk, regime and committee sentences."""

from __future__ import annotations

import pytest

from app.analysis.regime import (
    decision_warnings,
    option_regime_warnings,
    regime_warnings,
)
from app.analysis.sentences_en import english_sentence, english_sentences
from app.research.committee import committee_review
from app.tools.risk.assessment import _warnings

CASES = [
    (
        "标的自身风险高,可考虑降低仓位。",
        "The stock's own risk is high; a smaller position is worth considering.",
    ),
    ("日波动较大(3.4%)。", "Large daily volatility (3.4%)."),
    ("历史上出现过深度回撤(45.2%)。", "A deep drawdown has occurred before (45.2%)."),
    ("仓位上限为组合的 5%。", "Position capped at 5% of the portfolio."),
    ("必须设置止损。", "A stop-loss is mandatory."),
    ("引擎建议 12.0% — 被委员会下调。", "The engine's 12.0% suggestion was cut by the committee."),
    (
        "逆势入场:基准处于下跌趋势(+3.2%,相对 200 日均线) — 逆势买入的历史胜率偏低。",
        "Buying against the trend: the benchmark is in a downtrend (+3.2% vs the 200-day "
        "mean) — buying against a downtrend has a lower historical win rate.",
    ),
    (
        "市场波动处于高位(1.6 倍于全窗口水平) — 波动会更大,仓位需相应收敛。",
        "Market volatility is elevated (1.6 times the full-window level) — swings will "
        "be larger, so the position should shrink with them.",
    ),
    (
        "基准较 52 周高点低 23.4% — 有接飞刀的风险;宜分批建仓而非一次入场。",
        "The benchmark sits 23.4% below its 52-week high — catching a falling knife is "
        "a risk; building the position in steps beats one entry.",
    ),
    (
        "期权市场偏自满(QVIX 处于 1 年分位 12%) — 下跌保护便宜,尾部风险可能被低估;"
        "波动率重新定价可能冲击新入场的仓位。",
        "The options market leans complacent (QVIX at the 1-year 12% percentile) — "
        "downside protection is cheap and the tail risk may be understated; a repricing "
        "of volatility can hit a newly opened position.",
    ),
]


@pytest.mark.parametrize("stated,english", CASES)
def test_a_fixed_sentence_reads_in_english(stated: str, english: str) -> None:
    assert english_sentence(stated) == english


def test_a_sentence_no_template_covers_is_left_as_stated() -> None:
    # A red flag's own detail, an LLM's claim: not this module's to restate.
    own = "营收连续两个报告期收缩"
    assert english_sentence(own) is own
    assert english_sentence(f"关键基本面风险警示:{own}") == f"Critical fundamental red flag: {own}"
    assert english_sentences(None) == []


def test_every_sentence_the_generators_state_reads_in_english() -> None:
    # Read from the generators themselves, so a new sentence they state
    # without an English reading fails here.
    risk = {"risk_level": "very_high", "stress_scenarios": {"scenarios": {"market_-20pct": -0.4}}}
    blocked = {"audit_verdict": "blocked"}
    conditions = lambda **kw: committee_review("AAPL", **kw)["conditions"]  # noqa: E731
    stated = [
        *_warnings("high", 0.04, 0.5, "unavailable", "thin"),
        *decision_warnings("strong_buy", risk, 0.3),
        *regime_warnings(
            "buy",
            {
                "status": "ok",
                "trend": "bear",
                "price_vs_sma200": -0.123,
                "volatility_regime": "elevated",
                "vol_ratio_20d_vs_full": 1.6,
                "drawdown_from_52w_high": -0.25,
            },
        ),
        *option_regime_warnings(
            "buy", {"status": "ok", "qvix": {"percentile_1y": 0.12}, "regime": "自满"}
        ),
        *conditions(risk=None, quality={}, **blocked),
        *conditions(risk=None, quality={}, audit_verdict="ok"),
        *conditions(
            risk={**risk, "position_recommendation": {"max_position_size": 12.0}},
            quality={},
            audit_verdict="ok",
        ),
        *conditions(risk={"risk_level": "medium"}, quality={}, audit_verdict="ok"),
        *conditions(risk={"risk_level": "low"}, quality={}, audit_verdict="ok"),
    ]
    assert len(stated) >= 12
    for sentence in stated:
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in english_sentence(sentence)), sentence
    assert conditions(risk={"risk_level": "high"}, quality={}, audit_verdict="ok") == [
        "仓位上限为组合的 5%。",
        "必须设置止损。",
    ]


def test_a_watch_or_condition_list_keeps_its_order_and_length() -> None:
    assert english_sentences(["必须设置止损。", "own words", "仓位上限为组合的 5%。"]) == [
        "A stop-loss is mandatory.",
        "own words",
        "Position capped at 5% of the portfolio.",
    ]


def test_the_debates_claims_read_in_english() -> None:
    # Read from the generators, so a new claim without an English reading fails here.
    from app.research import debate as debate_mod

    bull: list = []
    bear: list = []
    tech = {
        "signals": {"trend": "strong_bearish"},
        "sentiment": {"score": -65},
        "weekly_sma": {
            "alignment": {"state": "bearish", "weeks_in_state": 3},
            "crosses": {"sma_5_10": {"status": "observed", "weeks_since": 2, "direction": "death"}},
        },
    }
    debate_mod._technical_arguments(tech, bull, bear)
    debate_mod._fundamental_arguments(
        {
            "quality": {
                "red_flags": [
                    {
                        "severity": "critical",
                        "detail": "营收同比 -4.0%,正在收缩。",
                        "code": "revenue_decline",
                    },
                    {"severity": "warning", "code": "negative_equity"},
                ],
                "revenue_trend": {"cagr": 0.12},
            },
            "valuation_scenarios": {"scenarios": {"m": {"upside_pct": 30.0}}},
        },
        bull,
        bear,
    )
    debate_mod._fundamental_arguments(
        {
            "quality": {"revenue_trend": {"cagr": -0.03}},
            "valuation_scenarios": {"scenarios": {"m": {"upside_pct": -25.0}}},
        },
        bull,
        bear,
    )
    debate_mod._sentiment_arguments({"score": 40}, bull, bear)
    debate_mod._sentiment_arguments({"score": -40}, bull, bear)
    debate_mod._risk_arguments(
        {"metrics": {"beta": 1.2}, "stress_scenarios": {"scenarios": {"market_-20pct": -0.34}}},
        bear,
    )
    assert bull and bear
    claims = [point["claim"] for point in bull + bear]
    for claim in claims:
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in english_sentence(claim)), claim
    assert english_sentence("日线趋势强势看跌(技术面情绪 -65)。") == (
        "Daily trend firmly bearish (technical sentiment -65)."
    )
    assert "Red flag: Revenue is down -4.0% year on year, contracting." in [
        english_sentence(c) for c in claims
    ]
    mirrors = [
        *debate_mod._INVALIDATION_MIRRORS.values(),
        "最强的多方信号(deterministic_synthesis)掉头。",
    ]
    for sentence in mirrors:
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in english_sentence(sentence)), sentence


def test_the_auditors_findings_read_in_english() -> None:
    for stated in (
        "数据已有 5 天(截至 2026-12-01)。",
        "没有可用的行情数据(缺价格与截止日 — 抓取失败)。",
        "缺少行情数据块(抓取失败或未覆盖该代码)。",
        "没有可用的数据块(缺失或抓取失败)。",
        "关键基本面风险警示与看多的动量或新闻同时存在;结论不能无视这些警示。",
        "基本面风险警示与强劲的技术面动量同时存在。",
        "账面盈利,但经营活动现金流为负。",
        "毛利率在报表窗口内下降 3.2 个百分点。",
        "股东权益为负。",
    ):
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in english_sentence(stated)), stated
