"""Why a load's metadata says a name was not loaded.

The history chain answers a name no source could serve with a payload that
states it and carries no bars: ``{"error": "All providers failed for <symbol>"}``.
The loader used to read every such answer as a thin name, ``insufficient bars
(0 < 30)``, and a report repeating that hides what happened: no source was
reached. The chain's statement is now the name's reason.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.quant.data.loader import load_market_panel

_CHAIN_ANSWER = {"error": "All providers failed for 600519", "symbol": "600519"}
_SERVED = "600036"
_MISSING = "600519"


def _history(symbol: str, n_bars: int = 40) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "period": "1y",
        "dates": [f"2026-{1 + number // 28:02d}-{1 + number % 28:02d}" for number in range(n_bars)],
        "open": [10.0] * n_bars,
        "high": [10.5] * n_bars,
        "low": [9.5] * n_bars,
        "close": [10.0] * n_bars,
        "volume": [1_000.0] * n_bars,
    }


async def _load(answer_for_missing: dict[str, Any], *, min_bars: int = 30):
    """A load of one served name and one whose answer is the case under test."""

    async def _fetch(symbol: str, period: str = "1y") -> dict[str, Any]:
        return _history(symbol) if symbol == _SERVED else answer_for_missing

    async def _no_benchmark(ticker: str) -> None:
        return None

    return await load_market_panel(
        symbols=[_SERVED, _MISSING],
        market="cn",
        include_benchmark=False,
        min_bars=min_bars,
        fetch_history_fn=_fetch,
        fetch_benchmark_fn=_no_benchmark,
        use_market_store=False,
    )


class TestTheReasonOfANameNotLoaded:
    @pytest.mark.asyncio
    async def test_a_name_no_source_answered_is_stated_so(self):
        panel, meta = await _load(_CHAIN_ANSWER)

        assert panel.symbols == (_SERVED,)
        assert meta["failed_symbols"] == [_MISSING]
        assert meta["failed_reasons"] == {_MISSING: "All providers failed for 600519"}

    @pytest.mark.asyncio
    async def test_a_thin_name_keeps_its_bar_count(self):
        _, meta = await _load(_history(_MISSING, 5))

        assert meta["failed_reasons"] == {_MISSING: "insufficient bars (5 < 30)"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("stated", [None, "", "   ", 7, ["no source"]])
    async def test_a_statement_that_is_not_text_leaves_the_bar_count(self, stated: Any):
        _, meta = await _load({**_CHAIN_ANSWER, "error": stated})

        assert meta["failed_reasons"] == {_MISSING: "insufficient bars (0 < 30)"}

    @pytest.mark.asyncio
    async def test_enough_bars_decide_before_any_statement(self):
        """A statement beside a full history is no reason: the bars are what the load needs."""

        panel, meta = await _load({**_CHAIN_ANSWER, **_history(_MISSING)})

        assert panel.symbols == (_SERVED, _MISSING)
        assert meta["failed_reasons"] == {}

    @pytest.mark.asyncio
    async def test_a_statement_reaches_the_metadata_whole(self):
        """The load passes the statement on as it was given; a report keeps what fits."""

        stated = "x" * 300
        _, meta = await _load({**_CHAIN_ANSWER, "error": stated})

        assert meta["failed_reasons"][_MISSING] == stated

    @pytest.mark.asyncio
    async def test_a_short_history_that_also_states_its_cause_states_the_cause(self):
        """Bars under the minimum with a statement: the statement names what went wrong."""

        answer = {**_CHAIN_ANSWER, **_history(_MISSING, 5)}
        _, meta = await _load(answer)

        assert meta["failed_reasons"] == {_MISSING: "All providers failed for 600519"}
