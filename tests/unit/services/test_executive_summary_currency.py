"""Executive summary prices in the symbol's currency.

Every report's first screen quotes the current price. The old seam hardcoded
``$`` — a CN A-share printed ``$1472.36`` on every zh and en report. The
prefix must mirror the market mapping the liquidity block already uses
(assessment.py) and the frontend's currencyForSymbol: 6-digit → ¥,
``.HK`` → HK$, else $.
"""

from app.services.report_service import ReportService


def _data(symbol: str, query: str, price: float | None) -> dict:
    market = {"current_price": price, "company_name": f"Co {symbol}"}
    return {
        "symbols": [symbol],
        "query": query,
        "market_data": {symbol: market},
        # A usable technical block keeps the no-price path off the loud
        # degradation branch so price formatting itself is what's exercised.
        "technical_analysis": {symbol: {"current_price": price}},
    }


def _sections(symbol: str, price: float | None) -> dict:
    return {
        "recommendations": {
            "by_symbol": {symbol: {"action": "buy", "confidence": 0.72, "composite_score": 61}}
        },
        "overview": {
            "market_summary": {symbol: {"current_price": price, "company_name": f"Co {symbol}"}}
        },
        "risk_analysis": {"overall_risk": "medium"},
    }


def test_cn_symbol_prices_in_cny_zh():
    summary = ReportService.executive_summary(
        _data("600519", "分析 600519", 1472.36), _sections("600519", 1472.36)
    )
    assert "当前价 ¥1472.36" in summary
    assert "$" not in summary


def test_cn_symbol_prices_in_cny_en():
    summary = ReportService.executive_summary(
        _data("600519", "analyze 600519", 1472.36), _sections("600519", 1472.36)
    )
    assert "@ ¥1472.36" in summary
    assert "$" not in summary


def test_us_symbol_keeps_dollar():
    summary = ReportService.executive_summary(
        _data("AAPL", "analyze AAPL", 189.5), _sections("AAPL", 189.5)
    )
    assert "@ $189.50" in summary
    assert "¥" not in summary


def test_hk_symbol_prices_in_hkd():
    summary = ReportService.executive_summary(
        _data("0700.HK", "analyze 0700.HK", 315.4), _sections("0700.HK", 315.4)
    )
    assert "@ HK$315.40" in summary


def test_missing_price_stays_na():
    summary = ReportService.executive_summary(
        _data("600519", "分析 600519", None), _sections("600519", None)
    )
    assert "当前价 N/A" in summary


def test_a_query_that_only_names_a_symbol_reads_in_chinese():
    # No language cue reads as Chinese, the way the rule tells an LLM; the
    # summary used to fall to English for want of a Chinese character.
    summary = ReportService.executive_summary(
        _data("AAPL", "AAPL", 100.0), _sections("AAPL", 100.0)
    )

    assert "建议：买入" in summary
    assert "整体风险水平：" in summary
    assert "Report" not in summary
