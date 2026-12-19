"""The single-symbol backtest names each strategy in Chinese beside its English name."""

import asyncio

import pytest

from app.api.routes.backtest import list_strategies

EXPECTED_NAMES = {
    "sma_crossover": "简单均线交叉",
    "rsi_strategy": "RSI 超买超卖",
    "macd_strategy": "MACD 信号线交叉",
    "buy_and_hold": "买入持有基准",
    "technical_score": "技术面得分回放",
}


@pytest.mark.asyncio
async def test_every_strategy_names_itself_in_both_languages() -> None:
    strategies = (await list_strategies())["strategies"]
    assert {s["name"] for s in strategies} == set(EXPECTED_NAMES)
    for strategy in strategies:
        assert strategy["name_zh"] == EXPECTED_NAMES[strategy["name"]]
        assert strategy["description_zh"]
        assert strategy["description"]


@pytest.mark.parametrize("key", sorted(EXPECTED_NAMES))
def test_chinese_text_carries_no_absolute_claim_or_promised_return(key: str) -> None:
    listed = asyncio.run(list_strategies())["strategies"]
    strategy = next(s for s in listed if s["name"] == key)
    for text in (strategy["name_zh"], strategy["description_zh"]):
        for banned in ("最", "唯一", "稳赚", "保本", "必", "领先", "strong", "only"):
            assert banned not in text
