"""The sentences a report's decision block states to a reader are written in Chinese.

Scores, actions and levels stay keys (``buy``, ``very_high``); the sentence around them
is what this holds, since both execution paths serve these strings to the page as they
are. ``app/eval`` reads ``rationale`` for evidence words, so the pieces it reads are
pinned here too.
"""

from app.analysis.copy_zh import (
    DIMENSION_ZH,
    RECOMMENDATION_ZH,
    RISK_LEVEL_ZH,
    TREND_ZH,
)
from app.analysis.regime import decision_warnings, option_regime_warnings, regime_warnings
from app.services.report_service import ReportService, derive_recommendation
from app.tools.risk.assessment import _warnings

HIGH_RISK = {"risk_level": "very_high", "risk_score": 95, "risk_score_status": "ok"}
FUND = {"overall_score": 79, "recommendation": "strong_buy"}
TECH = {"signals": {"trend": "bullish"}, "sentiment": {"score": 35}}
NEWS = {"score": 12, "article_count": 5}
# The evidence pieces the reasoning names, in the order it names them.
PIECES = "基本面 79/强烈买入, 技术面 看涨/+35, 情绪 +12, 风险 极高"


def test_word_maps_name_the_keys_each_dimension_states():
    assert DIMENSION_ZH == {
        "fundamental": "基本面",
        "technical": "技术面",
        "sentiment": "情绪",
        "risk": "风险",
    }
    assert RISK_LEVEL_ZH["very_high"] == "极高"
    assert TREND_ZH["bullish"] == "看涨"
    assert RECOMMENDATION_ZH["strong_buy"] == "强烈买入"


def test_word_maps_keep_a_key_they_do_not_name():
    from app.analysis.copy_zh import zh

    assert zh(RECOMMENDATION_ZH, "sideways") == "sideways"
    assert zh(RECOMMENDATION_ZH, "strong_buy") == "强烈买入"


def test_reasoning_states_the_score_and_each_dimension_in_chinese():
    result = derive_recommendation("NVDA", FUND, TECH, NEWS, HIGH_RISK)
    assert result["action"] == "add"
    assert result["reasoning"] == (f"综合评分 {result['composite_score']:.0f}/100({PIECES})")


def test_reasoning_names_a_missing_dimension_and_a_stale_price_in_chinese():
    stale = {**TECH, "freshness": {"stale": True, "as_of": "2026-09-01"}}
    result = derive_recommendation("NVDA", FUND, stale, {}, HIGH_RISK)
    assert result["reasoning"].startswith("综合评分 ")
    assert result["reasoning"].endswith(
        "[情绪 不可用 — 权重已重新归一];行情数据截至 2026-09-01 已不新鲜"
    )


def test_gated_decisions_state_why_they_hold_in_chinese_and_keep_the_evidence():
    gated = derive_recommendation("NVDA", FUND, {}, NEWS, HIGH_RISK)
    assert (gated["action"], gated["confidence"]) == ("hold", 0.0)
    assert gated["reasoning"] == (
        "行情数据不可用 — 技术面无从评分;不下方向判断,以零置信度持有"
        "(保留的证据: 基本面 79/强烈买入, 情绪 +12, 风险 极高)"
    )

    only_risk = derive_recommendation("NVDA", {}, {}, {}, HIGH_RISK)
    assert only_risk["reasoning"] == "只有风险数据 — 仅凭风险不足以给出建议;以零置信度持有"
    nothing = derive_recommendation("NVDA", {}, {}, {}, {})
    assert nothing["reasoning"] == "没有任何维度有数据可评;以零置信度持有"


def test_title_names_a_stock_report_in_chinese():
    assert ReportService.build_title("", ["NVDA"]) == "个股研究报告:NVDA"
    assert ReportService.build_title("", ["AAPL", "MSFT", "NVDA", "TSLA"]) == (
        "个股研究报告:AAPL, MSFT, NVDA..."
    )
    assert ReportService.build_title("", []) == "个股研究报告"


def test_risk_warnings_read_in_chinese():
    warnings = _warnings(
        "very_high", 0.033, 0.501, beta_status="insufficient", liquidity_level="thin"
    )
    assert warnings == [
        "标的自身风险高,可考虑降低仓位。",
        "日波动较大(3.3%)。",
        "历史上出现过深度回撤(50.1%)。",
        "β 不可用:对齐后的基准历史不足。",
        "日均成交额偏低:退出较大仓位需要数日而非数小时。",
    ]
    assert _warnings("low", 0.01, 0.05) == []


def test_decision_warnings_read_in_chinese():
    warnings = decision_warnings("strong_buy", HIGH_RISK, 0.3)
    assert warnings == [
        "本条建议的置信度较低,可等信号更清晰后再定。",
        "标的自身风险高 — 买入需严格止损并限制仓位。",
        "信号确信度高 — 请确认它与自己的风险承受度相符。",
    ]
    assert decision_warnings("sell", HIGH_RISK, 0.8) == []


def test_regime_and_option_warnings_read_in_chinese():
    regime = {
        "status": "ok",
        "trend": "bear",
        "price_vs_sma200": -0.064,
        "volatility_regime": "elevated",
        "vol_ratio_20d_vs_full": 1.6,
        "drawdown_from_52w_high": -0.25,
    }
    warnings = regime_warnings("buy", regime)
    assert warnings == [
        "逆势入场:基准处于下跌趋势(-6.4%,相对 200 日均线) — 逆势买入的历史胜率偏低。",
        "市场波动处于高位(1.6 倍于全窗口水平) — 波动会更大,仓位需相应收敛。",
        "基准较 52 周高点低 25.0% — 有接飞刀的风险;宜分批建仓而非一次入场。",
    ]
    assert regime_warnings("sell", regime) == []
    implied = {"status": "ok", "regime": "恐慌", "qvix": {"percentile_1y": 0.93}}
    assert option_regime_warnings("buy", implied) == [
        "期权市场正在定价恐慌(QVIX 处于 1 年分位 93%) — 恐慌中入场波动大、成交不稳;宜分批建仓而非一次入场。"
    ]
    implied["regime"] = "自满"
    assert option_regime_warnings("buy", implied) == [
        "期权市场偏自满(QVIX 处于 1 年分位 93%) — 下跌保护便宜,尾部风险可能被低估;波动率重新定价可能冲击新入场的仓位。"
    ]
