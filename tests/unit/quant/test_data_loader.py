"""Tests for async universe data loader and preset universes."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import app.quant.data.loader as loader_mod
from app.quant.data.loader import PRESET_UNIVERSES, infer_market, load_market_panel


def _fake_history(symbol: str, n_bars: int = 120, seed_offset: int = 0) -> dict:
    rng = np.random.default_rng(42 + seed_offset)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=n_bars)))
    return {
        "symbol": symbol,
        "period": "1y",
        "dates": [d.strftime("%Y-%m-%d") for d in dates],
        "open": (close * 0.999).tolist(),
        "high": (close * 1.01).tolist(),
        "low": (close * 0.99).tolist(),
        "close": close.tolist(),
        "volume": np.full(n_bars, 1_500_000.0).tolist(),
    }


class TestUniverseLoader:
    def test_preset_universes_and_market_inference(self):
        assert {"us_core_leaders", "cn_csi300_leaders", "us_sector_etfs"} <= set(
            PRESET_UNIVERSES.keys()
        )
        assert infer_market(["AAPL", "MSFT"]) == "us"
        assert infer_market(["600519", "600036", "300750"]) == "cn"
        assert infer_market(["0700.HK", "9988.HK"]) == "hk"
        assert infer_market(["AAPL", "600519"]) == "mixed"

    @pytest.mark.asyncio
    async def test_load_market_panel_tolerates_partial_failures_and_aligns_benchmark(self):
        async def _mock_fetch(symbol: str, period: str = "1y") -> dict:
            if symbol == "BROKEN":
                raise RuntimeError("upstream timeout")
            if symbol == "THIN":
                return _fake_history(symbol, n_bars=5, seed_offset=99)
            return _fake_history(symbol, n_bars=120, seed_offset=sum(ord(c) for c in symbol))

        async def _mock_bm(ticker: str) -> dict:
            hist = _fake_history(ticker, n_bars=120, seed_offset=7)
            return {"symbol": ticker, "dates": hist["dates"], "close": hist["close"]}

        panel, meta = await load_market_panel(
            symbols=["AAPL", "MSFT", "BROKEN", "THIN"],
            period="1y",
            sectors={"AAPL": "Tech", "MSFT": "Tech"},
            min_bars=30,
            fetch_history_fn=_mock_fetch,
            fetch_benchmark_fn=_mock_bm,
        )

        assert panel.symbols == ("AAPL", "MSFT")
        assert panel.market == "us"
        assert panel.benchmark_close is not None
        assert panel.n_bars == 120
        assert meta["loaded_symbols"] == ["AAPL", "MSFT"]
        assert set(meta["failed_symbols"]) == {"BROKEN", "THIN"}

    @pytest.mark.asyncio
    async def test_load_preset_universe_resolves_symbols_sectors_and_raises_if_all_fail(self):
        async def _always_empty(symbol: str, period: str = "1y") -> dict:
            return {
                "symbol": symbol,
                "dates": [],
                "open": [],
                "high": [],
                "low": [],
                "close": [],
                "volume": [],
            }

        with pytest.raises(ValueError, match="No symbols loaded"):
            await load_market_panel(
                universe="cn_csi300_leaders",
                fetch_history_fn=_always_empty,
                include_benchmark=False,
            )


@pytest.mark.asyncio
async def test_the_loader_asks_for_the_traded_value_of_each_bar(monkeypatch) -> None:
    """A-share volume arrives in 手 (100-share lots): without the traded value
    the panel's dollar volume is about one hundredth of the truth, and every
    liquidity cap that reads it is a hundred times too small."""
    calls: list[dict] = []

    async def _spy(symbol: str, period: str = "2y", **kwargs) -> dict:
        calls.append({"symbol": symbol, "period": period, **kwargs})
        return _fake_history(symbol)

    async def _no_benchmark(ticker: str) -> None:
        return None

    monkeypatch.setattr(loader_mod, "fetch_historical", _spy)

    panel, _meta = await load_market_panel(
        symbols=["600519", "600036"], fetch_benchmark_fn=_no_benchmark
    )

    assert sorted(panel.symbols) == ["600036", "600519"]
    assert calls == [
        {"symbol": "600519", "period": "2y", "include_amount": True},
        {"symbol": "600036", "period": "2y", "include_amount": True},
    ]
