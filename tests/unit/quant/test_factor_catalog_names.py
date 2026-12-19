"""The quant catalog names each factor in Chinese beside its English name."""

import pytest

from app.quant.factors.library import DEFAULT_REGISTRY
from app.quant.service import FACTOR_DESCRIPTIONS_ZH, FACTOR_NAMES_ZH, get_quant_catalog

EXPECTED_NAMES = {
    "momentum_12_1": "12 月动量(跳过近 1 月)",
    "momentum_6_1": "6 月动量(跳过近 1 月)",
    "momentum_risk_adj_6_1": "风险调整 6 月动量",
    "reversal_5d": "5 日反转",
    "reversal_20d": "20 日反转",
    "low_volatility_60d": "60 日低波动",
    "idiosyncratic_vol_60d": "60 日特质波动",
    "trend_ma_ratio_20_60": "20 与 60 日均线比",
    "price_efficiency_20d": "20 日价格效率",
    "liquidity_amihud_20d": "20 日流动性",
    "volume_trend_20_60": "20 与 60 日成交额比",
    "value_ep_ttm": "盈利收益率(滚动 12 月)",
    "value_bp": "市净率倒数",
    "value_sp_ttm": "销售市值比(滚动 12 月)",
    "value_cfp_ttm": "经营现金流收益率(滚动 12 月)",
    "size_small_cap": "小市值",
    "quality_roe_ttm": "净资产收益率(滚动 12 月)",
    "quality_gross_margin": "毛利率",
    "quality_cash_earnings": "现金盈利质量",
    "quality_low_leverage": "低杠杆",
    "growth_ni_yoy": "净利润同比增速",
    "growth_rev_yoy": "营业收入同比增速",
}


def test_every_registered_factor_has_a_chinese_name_and_description() -> None:
    names = {spec.name for spec in DEFAULT_REGISTRY.specs()}
    assert set(FACTOR_NAMES_ZH) == names
    assert set(FACTOR_DESCRIPTIONS_ZH) == names


@pytest.mark.parametrize("key", sorted(EXPECTED_NAMES))
def test_chinese_text_carries_no_absolute_claim_or_promised_return(key: str) -> None:
    for text in (FACTOR_NAMES_ZH[key], FACTOR_DESCRIPTIONS_ZH[key]):
        for banned in ("最", "唯一", "稳赚", "保本", "必", "领先", "strong", "only"):
            assert banned not in text


def test_catalog_states_both_for_every_factor() -> None:
    factors = get_quant_catalog()["factors"]
    assert [f["name_zh"] for f in factors] == [FACTOR_NAMES_ZH[f["name"]] for f in factors]
    assert all(f["description_zh"] == FACTOR_DESCRIPTIONS_ZH[f["name"]] for f in factors)
