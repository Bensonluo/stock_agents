"""Sector-neutralized sleeves and research responses on narrow preset universes.

The preset universes hold 10 to 12 stocks spread over 8 to 10 sectors, so most
sectors have a single member. These tests pin what the pooling of small sectors
changes for the strategies built on it and for the responses that disclose it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
import pytest

from app.quant.data.loader import PRESET_UNIVERSES
from app.quant.data.panel import MarketPanel
from app.quant.factors.library import compute_factors
from app.quant.service import (
    build_strategy,
    compute_live_target_weights,
    evaluate_factors_on_panel,
    run_backtest_on_panel,
)

# The sector map of the shared ``make_panel`` fixture: one three-stock sector, five singletons.
_PANEL_TECH = ["AAPL", "MSFT", "NVDA"]
_PANEL_POOLED = ["JPM", "PG", "UNH", "XLU", "XOM"]


def _panel(
    symbols: Sequence[str], sectors: Mapping[str, str], *, n_bars: int = 280, seed: int = 27
) -> MarketPanel:
    """Synthetic OHLCV panel for ``symbols`` with a given sector map."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2025-06-30", periods=n_bars)
    frames: dict[str, pd.DataFrame] = {}
    for idx, sym in enumerate(symbols):
        rets = rng.normal(0.0004 - 0.0001 * idx, 0.012 + 0.001 * idx, size=n_bars)
        close = 100.0 * np.exp(np.cumsum(rets))
        frames[sym] = pd.DataFrame(
            {
                "open": close * (1.0 + rng.normal(0.0, 0.001, size=n_bars)),
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )
    benchmark = pd.Series(
        4000.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, size=n_bars))), index=dates
    )
    return MarketPanel.from_symbol_frames(
        frames, market="us", sectors=dict(sectors), benchmark=benchmark
    )


def _one_member_sector_stocks(sector_map: Mapping[str, str]) -> list[str]:
    counts = Counter(sector_map.values())
    return sorted(sym for sym, sector in sector_map.items() if counts[sector] < 2)


class TestNeutralizedSleevesOnPresetSectorMaps:
    def test_cross_sectional_sleeve_ranks_every_sector_etf(self):
        spec = PRESET_UNIVERSES["us_sector_etfs"]
        panel = _panel(spec.symbols, spec.sectors)

        signal = build_strategy("cross_sectional").generate_weights(panel)

        assert signal.metadata["status"] == "ok"
        assert signal.scores is not None
        scores = signal.scores.reindex(panel.symbols)
        assert scores.notna().all()
        assert scores.nunique() == len(panel.symbols)
        assert signal.target_weights.sum() > 0.0
        assert signal.metadata["sector_neutralization"] == {
            "min_group_size": 2,
            "symbol_count": 10,
            "group_sizes": {"__pooled__": 10},
            "pooled_symbol_count": 10,
            "pooled_share": 1.0,
            "pooled_symbols": sorted(spec.symbols),
        }

    @pytest.mark.parametrize("universe_id", ["us_core_leaders", "cn_csi300_leaders"])
    def test_no_preset_stock_is_left_with_a_zero_score(self, universe_id):
        spec = PRESET_UNIVERSES[universe_id]
        panel = _panel(spec.symbols, spec.sectors)
        strategy = build_strategy("cross_sectional")
        one_member = _one_member_sector_stocks(spec.sectors)

        factors = compute_factors(panel, list(strategy.factor_names), neutralize_sectors=True)
        latest = pd.DataFrame({name: frame.iloc[-1] for name, frame in factors.items()})
        signal = strategy.generate_weights(panel)

        assert len(one_member) >= 5
        assert latest.notna().all().all()
        assert np.all(latest.to_numpy() != 0.0)
        assert signal.metadata["sector_neutralization"]["pooled_symbols"] == one_member

    def test_live_target_weights_no_longer_go_to_cash_on_the_sector_etf_universe(self):
        spec = PRESET_UNIVERSES["us_sector_etfs"]
        panel = _panel(spec.symbols, spec.sectors)

        target, _, _, _, meta = compute_live_target_weights(
            panel,
            strategy_ids=["cross_sectional"],
            allocation_method="equal",
            target_vol=None,
        )

        assert sum(target.values()) > 0.0
        assert "cross_sectional" not in meta.get("inactive_sleeves", {})

    def test_compute_factors_passes_min_group_size_to_neutralization(self, make_panel):
        panel = make_panel(end="2025-06-30")
        name = "momentum_6_1"

        default = compute_factors(panel, [name], neutralize_sectors=True)[name].iloc[-1]
        coarse = compute_factors(panel, [name], neutralize_sectors=True, min_group_size=4)[name]

        # Three members clear the default of 2, so Tech keeps its own mean of zero...
        assert default[_PANEL_TECH].mean() == pytest.approx(0.0, abs=1e-10)
        # ...and at 4 every stock shares one group, so only the whole cross-section sums to zero.
        assert abs(coarse.iloc[-1][_PANEL_TECH].mean()) > 1e-3
        assert coarse.iloc[-1].mean() == pytest.approx(0.0, abs=1e-10)


class TestResearchResponsesDisclosePooling:
    def test_factor_evaluation_reports_the_pooled_share_only_when_neutralizing(self, make_panel):
        panel = make_panel(end="2025-06-30")
        request = {"factor_names": ("momentum_6_1",), "horizons": (5,), "n_quantiles": 3}

        neutralized = evaluate_factors_on_panel(panel, **request)
        disabled = evaluate_factors_on_panel(panel, neutralize_sectors=False, **request)

        summary = neutralized["sector_neutralization"]
        assert summary["symbol_count"] == 8
        assert summary["pooled_symbol_count"] == 5
        assert summary["pooled_symbols"] == _PANEL_POOLED
        assert disabled["sector_neutralization"] is None

    def test_backtest_reports_pooling_only_when_a_sleeve_neutralizes_sectors(self, make_panel):
        panel = make_panel(end="2025-06-30")
        request = {"allocation_method": "equal", "target_vol": None}

        with_sector_sleeve = run_backtest_on_panel(
            panel, strategy_ids=["cross_sectional", "defensive"], **request
        )
        without = run_backtest_on_panel(
            panel, strategy_ids=["dual_momentum", "defensive"], **request
        )

        assert with_sector_sleeve["sector_neutralization"]["pooled_symbol_count"] == 5
        assert without["sector_neutralization"] is None
