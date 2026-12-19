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
