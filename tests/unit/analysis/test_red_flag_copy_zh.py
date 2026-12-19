"""A fundamental red flag states what it saw to a reader in Chinese.

A flag keeps its ``code`` and ``severity``; ``detail`` is the sentence the
report shows (the bear side of the debate quotes it).
"""

from app.analysis.fundamental import engine

BANNED = ("strongest", "best", "the only", "leading")


def _details(result: dict) -> dict[str, str]:
    return {flag["code"]: flag["detail"] for flag in engine._red_flags(result)}


def test_profit_without_cash_names_both_readings() -> None:
    details = _details({"cash_quality": {"cfo_latest": -5.0, "net_income_latest": 3.0}})
    assert list(details) == ["negative_cfo_positive_ni"]
    assert details["negative_cfo_positive_ni"] == "账面盈利,但经营活动现金流为负。"


def test_revenue_decline_states_the_growth() -> None:
    details = _details({"revenue_trend": {"yoy_growth": [{"growth": -0.125}]}})
    assert details["revenue_decline"] == "营收同比 -12.5%,正在收缩。"


def test_margin_erosion_states_the_change_in_points() -> None:
    details = _details({"margin_trend": {"change_pp": -6.25}})
    assert details["margin_erosion"] == "毛利率在报表窗口内下降 6.2 个百分点。"


def test_negative_equity() -> None:
    details = _details({"equity_latest": -1.0})
    assert details["negative_equity"] == "股东权益为负。"


def test_detail_reads_in_chinese_and_makes_no_absolute_claim() -> None:
    result = {
        "cash_quality": {"cfo_latest": -5.0, "net_income_latest": 3.0},
        "revenue_trend": {"yoy_growth": [{"growth": -0.125}]},
        "margin_trend": {"change_pp": -6.25},
        "equity_latest": -1.0,
    }
    flags = engine._red_flags(result)
    assert [flag["code"] for flag in flags] == [
        "negative_cfo_positive_ni",
        "revenue_decline",
        "margin_erosion",
        "negative_equity",
    ]
    assert {flag["severity"] for flag in flags} == {"critical", "warning"}
    for flag in flags:
        assert flag["detail"].endswith("。")
        assert not any(word in flag["detail"].lower() for word in BANNED)


def test_operating_revenue_row_is_read_as_revenue() -> None:
    """yfinance labels the top line ``Operating Revenue`` on current frames."""
    from datetime import UTC, datetime

    from app.analysis.fundamental import financial_quality

    dates = ["2024-09-30", "2025-09-30"]
    block = {
        "income_statement": {"dates": dates, "data": {"Operating Revenue": [390.0, 400.0]}},
        "cash_flow": {"dates": dates, "data": {"Operating Cash Flow": [110.0, 120.0]}},
    }

    quality = financial_quality(
        block, symbol="TEST", as_of=datetime(2025, 12, 1, tzinfo=UTC), source="s"
    )

    assert quality["status"] == "available"
    assert quality["revenue_trend"]["cagr"] is not None
    assert "revenue_cagr" in {record["name"] for record in quality["evidence"]}


def test_a_period_without_a_value_is_left_out_of_the_trend() -> None:
    """yfinance frames end in a column whose cells are still empty."""
    from datetime import UTC, datetime

    from app.analysis.fundamental import financial_quality

    dates = ["2025-09-30", "2024-09-30", "2023-09-30"]
    block = {
        "income_statement": {
            "dates": dates,
            "data": {"Operating Revenue": [400.0, 390.0, float("nan")]},
        },
        "cash_flow": {
            "dates": dates,
            "data": {"Operating Cash Flow": [120.0, 110.0, float("nan")]},
        },
    }

    quality = financial_quality(
        block, symbol="TEST", as_of=datetime(2025, 12, 1, tzinfo=UTC), source="s"
    )

    trend = quality["revenue_trend"]
    assert trend["periods"] == ["2024-09-30", "2025-09-30"]
    assert trend["cagr"] == 0.0256
    assert all(row["growth"] is not None for row in trend["yoy_growth"])
