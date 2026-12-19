"""The strategy catalog names each strategy in Chinese beside its English name."""

import pytest

from app.quant.service import STRATEGY_CATALOG

EXPECTED_NAMES = {
    "cross_sectional": "横截面多因子",
    "dual_momentum": "双动量(时序 + 相对强弱)",
    "mean_reversion": "趋势门控均值回归",
    "defensive": "防御型风险平价 / HRP",
    "fundamental_value_quality": "基本面价值与质量(CN PIT)",
    "quality_value_momentum": "质量、价值与动量混合(CN PIT)",
}


def test_every_strategy_states_a_chinese_name() -> None:
    assert {key: spec["name_zh"] for key, spec in STRATEGY_CATALOG.items()} == EXPECTED_NAMES


@pytest.mark.parametrize("key", sorted(EXPECTED_NAMES))
def test_chinese_name_carries_no_absolute_claim_or_promised_return(key: str) -> None:
    name = STRATEGY_CATALOG[key]["name_zh"]
    for banned in ("最", "唯一", "稳赚", "保本", "必", "领先"):
        assert banned not in name


def test_every_strategy_states_a_chinese_description() -> None:
    for key, spec in STRATEGY_CATALOG.items():
        assert spec["description_zh"], key
        assert spec["description_zh"] != spec["description"]
        assert spec["description_zh"].strip() == spec["description_zh"]
