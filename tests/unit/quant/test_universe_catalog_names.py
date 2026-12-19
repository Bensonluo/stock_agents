"""The catalog names each universe in Chinese beside its English name."""

import pytest

from app.quant.service import (
    INDEX_UNIVERSES,
    PRESET_UNIVERSES,
    UNIVERSE_NAMES_ZH,
    get_quant_catalog,
)

EXPECTED_NAMES = {
    "us_core_leaders": "美股大盘跨行业龙头(12 只)",
    "cn_csi300_leaders": "沪深 300 行业龙头(10 只)",
    "us_sector_etfs": "美股行业与防御类资产 ETF",
    "cn_csi300_index": "沪深 300 指数成分股",
    "cn_csi500_index": "中证 500 指数成分股",
    "cn_csi1000_index": "中证 1000 指数成分股",
}


def test_every_universe_states_a_chinese_name() -> None:
    assert dict(UNIVERSE_NAMES_ZH) == EXPECTED_NAMES


def test_catalog_carries_the_chinese_name_beside_the_english_one() -> None:
    catalog = get_quant_catalog()
    presets = catalog["universes"]
    indices = catalog["index_universes"]
    assert {uid: spec["name_zh"] for uid, spec in presets.items()} == {
        uid: EXPECTED_NAMES[uid] for uid in PRESET_UNIVERSES
    }
    assert {uid: spec["name_zh"] for uid, spec in indices.items()} == {
        uid: EXPECTED_NAMES[uid] for uid in INDEX_UNIVERSES
    }
    # The English name a test or a log reads is left as it was.
    assert presets["us_core_leaders"]["name"] == "US Large-Cap Cross-Sector Leaders"


@pytest.mark.parametrize("name", sorted(EXPECTED_NAMES.values()))
def test_chinese_name_carries_no_absolute_claim(name: str) -> None:
    for banned in ("最", "唯一", "领先", "必"):
        assert banned not in name


def test_every_index_universe_states_a_chinese_description_and_caveat() -> None:
    indices = get_quant_catalog()["index_universes"]
    assert {uid: spec["description_zh"] for uid, spec in indices.items()} == {
        "cn_csi300_index": "沪深 300 的公布成分:规模大、流动性好的 A 股,按申万一级行业分类。成分取最新公布名单。",
        "cn_csi500_index": "中证 500 的公布成分(指数公司称为中证小盘 500 指数),这里按申万一级行业分类。成分取最新公布名单。",
        "cn_csi1000_index": "中证 1000 的公布成分:中证 800 以外流动性较好的小盘 A 股,按申万一级行业分类。成分取最新公布名单。",
    }
    caveats = {spec["caveat_zh"] for spec in indices.values()}
    assert caveats == {
        "成分与行业分类取最新公布名单,不是按时点的历史成分:后来调入的股票在整个区间都按成分处理,这会让回测结果偏乐观(幸存者偏差)。"
    }
