"""Tests for low-frequency quantitative strategies and zero-lookahead scheduling."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.strategies.base import generate_weight_schedule
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy


def _make_multi_regime_panel(
    n_bars: int = 260,
    seed: int = 42,
    *,
    drift_overrides: dict[str, float] | None = None,
    vol_overrides: dict[str, float] | None = None,
    benchmark_drift: float = 0.0004,
) -> MarketPanel:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]
    sectors = {
        "S0": "Tech",
        "S1": "Tech",
        "S2": "Finance",
        "S3": "Finance",
        "S4": "Health",
        "S5": "Health",
        "S6": "Utilities",
        "S7": "Utilities",
    }
    drifts = drift_overrides or {
        "S0": 0.0012,
        "S1": 0.0009,
        "S2": 0.0005,
        "S3": 0.0003,
        "S4": 0.0001,
        "S5": -0.0002,
        "S6": -0.0005,
        "S7": -0.0008,
    }
    vols = vol_overrides or {
        "S0": 0.014,
        "S1": 0.016,
        "S2": 0.015,
        "S3": 0.018,
        "S4": 0.012,
        "S5": 0.022,
        "S6": 0.008,
        "S7": 0.009,
    }

    frames: dict[str, pd.DataFrame] = {}
    for sym in symbols:
        r = rng.normal(drifts[sym], vols[sym], size=n_bars)
        close = 100.0 * np.exp(np.cumsum(r))
        open_ = close * (1.0 + rng.normal(0.0, 0.002, size=n_bars))
        high = np.maximum(open_, close) * 1.008
        low = np.minimum(open_, close) * 0.992
        vol = rng.integers(500_000, 3_000_000, size=n_bars).astype(float)
        frames[sym] = pd.DataFrame(
            {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
            index=dates,
        )

    bm_r = rng.normal(benchmark_drift, 0.01, size=n_bars)
    bm_close = pd.Series(4000.0 * np.exp(np.cumsum(bm_r)), index=dates, name="benchmark")
    return MarketPanel.from_symbol_frames(frames, market="us", sectors=sectors, benchmark=bm_close)


class TestCrossSectionalFactorStrategy:
    def test_selects_top_ranked_names_and_respects_single_and_sector_caps(self):
        drifts = {
            "S0": 0.0050,
            "S1": 0.0045,
            "S2": 0.0020,
            "S3": 0.0010,
            "S4": -0.0005,
            "S5": -0.0015,
            "S6": -0.0025,
            "S7": -0.0035,
        }
        panel = _make_multi_regime_panel(n_bars=220, seed=10, drift_overrides=drifts)
        strat = CrossSectionalFactorStrategy(
            factor_names=("momentum_6_1", "trend_ma_ratio_20_60"),
            top_k=4,
            weighting="inv_vol",
            max_weight=0.35,
            max_sector_weight=0.50,
            neutralize_sector=False,
        )
        sig = strat.generate_weights(panel)

        assert sig.strategy_name == strat.name
        assert sig.as_of == panel.dates[-1]
        assert sig.scores is not None
        active = sig.target_weights[sig.target_weights > 1e-9]
        expected_top4 = set(sig.scores.dropna().sort_values(ascending=False).iloc[:4].index)
        assert set(active.index) == expected_top4
        assert sig.target_weights.max() <= 0.35 + 1e-9
        assert sig.target_weights.sum() <= 1.0 + 1e-9
        # Tech sector (S0 + S1) capped at 0.50 despite strong top-2 scores
        assert (sig.target_weights["S0"] + sig.target_weights["S1"]) <= 0.50 + 1e-9
        assert "S0" in active.index and "S1" in active.index

    def test_mvo_weighting_mode_and_short_history_graceful_zero(self):
        panel = _make_multi_regime_panel(n_bars=200, seed=11)
        strat = CrossSectionalFactorStrategy(
            factor_names=("momentum_6_1", "low_volatility_60d"),
            top_k=5,
            weighting="mvo",
            max_weight=0.30,
            max_sector_weight=0.50,
        )
        sig = strat.generate_weights(panel)
        assert sig.target_weights.max() <= 0.30 + 1e-6
        assert sig.target_weights.sum() <= 1.0 + 1e-6

        # Short history (< min_history) produces honest zero-exposure (100% cash)
        short_panel = panel.slice_until(panel.dates[30])
        short_sig = strat.generate_weights(short_panel)
        assert short_sig.target_weights.sum() == pytest.approx(0.0)


class TestDualMomentumStrategy:
    def test_goes_full_cash_when_all_assets_have_negative_absolute_momentum(self):
        bear_drifts = {f"S{i}": -0.0025 for i in range(8)}
        panel = _make_multi_regime_panel(
            n_bars=260, seed=20, drift_overrides=bear_drifts, benchmark_drift=-0.002
        )
        strat = DualMomentumStrategy(
            lookbacks=(63, 126, 252),
            rf_annual=0.02,
            top_k=4,
            target_vol=0.12,
            max_weight=0.35,
        )
        sig = strat.generate_weights(panel)
        assert sig.target_weights.sum() == pytest.approx(0.0)
        assert sig.metadata["passing_assets"] == 0

    def test_allocates_only_to_positive_trend_assets_with_vol_targeting(self):
        drifts = {
            "S0": 0.0040,
            "S1": 0.0038,
            "S2": 0.0035,
            "S3": -0.0060,
            "S4": -0.0060,
            "S5": -0.0060,
            "S6": -0.0060,
            "S7": -0.0060,
        }
        vols = {f"S{i}": 0.025 for i in range(8)}  # high ~40% annual vol
        panel = _make_multi_regime_panel(
            n_bars=260, seed=21, drift_overrides=drifts, vol_overrides=vols
        )
        strat = DualMomentumStrategy(
            lookbacks=(63, 126),
            top_k=3,
            target_vol=0.12,
            max_weight=0.40,
        )
        sig = strat.generate_weights(panel)
        # Positive-trend symbols selected, negative-trend symbols strictly zero
        assert sig.scores is not None
        for sym in panel.symbols:
            if sig.scores[sym] <= 0.0:
                assert sig.target_weights[sym] == pytest.approx(0.0)
        assert sig.target_weights[["S0", "S1", "S2"]].sum() > 0.0
        assert sig.target_weights[["S3", "S4", "S5", "S6", "S7"]].sum() == pytest.approx(0.0)
        # High-vol assets are vol-targeted down below full investment (cash buffer)
        assert sig.target_weights.sum() < 0.85


class TestMeanReversionStrategy:
    def test_buys_oversold_pullback_in_uptrend_and_ignores_downtrend_falling_knife(self):
        dates = pd.bdate_range("2024-01-02", periods=160)
        # UP_PULLBACK: steady uptrend for 145 bars, then sharp 15-bar pullback (still > SMA120)
        up_prices = np.concatenate([np.linspace(100.0, 170.0, 145), np.linspace(170.0, 148.0, 15)])
        # DOWN_KNIFE: persistent downtrend + recent drop (below SMA120)
        down_prices = np.concatenate([np.linspace(170.0, 100.0, 145), np.linspace(100.0, 82.0, 15)])
        # STEADY: steady uptrend with no pullback (not oversold)
        steady_prices = np.linspace(100.0, 140.0, 160)

        frames = {}
        for name, arr in [
            ("UP_PULLBACK", up_prices),
            ("DOWN_KNIFE", down_prices),
            ("STEADY", steady_prices),
        ]:
            frames[name] = pd.DataFrame(
                {
                    "open": arr,
                    "high": arr * 1.01,
                    "low": arr * 0.99,
                    "close": arr,
                    "volume": np.full(len(dates), 1_000_000.0),
                },
                index=dates,
            )
        panel = MarketPanel.from_symbol_frames(frames, market="us")
        strat = MeanReversionStrategy(
            reversion_window=20,
            trend_window=120,
            entry_z=1.0,
            max_weight=0.50,
            regime_scale=False,
        )
        sig = strat.generate_weights(panel)

        assert sig.target_weights["UP_PULLBACK"] > 0.0
        assert sig.target_weights["DOWN_KNIFE"] == pytest.approx(0.0)
        assert sig.target_weights["STEADY"] == pytest.approx(0.0)


class TestDefensiveRiskStrategy:
    def test_hrp_defensive_overweights_low_vol_and_respects_vol_target(self):
        vols = {
            "S0": 0.030,
            "S1": 0.030,
            "S2": 0.025,
            "S3": 0.025,
            "S4": 0.020,
            "S5": 0.020,
            "S6": 0.006,
            "S7": 0.006,
        }
        panel = _make_multi_regime_panel(n_bars=180, seed=30, vol_overrides=vols)
        strat = DefensiveRiskStrategy(
            cov_window=120,
            method="hrp",
            target_vol=0.10,
            max_weight=0.35,
        )
        sig = strat.generate_weights(panel)
        # Low-vol defensive pair S6+S7 gets more weight than high-vol S0+S1
        assert (sig.target_weights["S6"] + sig.target_weights["S7"]) > (
            sig.target_weights["S0"] + sig.target_weights["S1"]
        )
        assert sig.target_weights.max() <= 0.35 + 1e-6
        assert sig.target_weights.sum() <= 1.0 + 1e-6


class TestZeroLookaheadSchedule:
    def test_schedule_weights_at_cutoff_are_identical_with_or_without_future_bars(self):
        panel = _make_multi_regime_panel(n_bars=250, seed=40)
        cutoff = panel.dates[180]
        truncated = panel.slice_until(cutoff)

        strat = CrossSectionalFactorStrategy(
            factor_names=("momentum_6_1", "low_volatility_60d"),
            top_k=4,
            weighting="inv_vol",
        )
        full_sched = generate_weight_schedule(strat, panel, rebalance_freq="monthly")
        trunc_sched = generate_weight_schedule(strat, truncated, rebalance_freq="monthly")

        common_dates = full_sched.index.intersection(trunc_sched.index)
        assert len(common_dates) >= 3
        pd.testing.assert_frame_equal(
            full_sched.loc[common_dates],
            trunc_sched.loc[common_dates],
            atol=1e-12,
        )
