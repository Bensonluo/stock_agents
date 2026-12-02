"""Tests for the low-frequency cross-sectional factor library and registry."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.factors.library import (
    DEFAULT_REGISTRY,
    FactorRegistry,
    FactorSpec,
    compute_factors,
)


def _synthetic_panel(n_bars: int = 300, n_symbols: int = 10, seed: int = 42) -> MarketPanel:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n_bars)
    bench_rets = rng.normal(0.0004, 0.01, size=n_bars)
    bench = pd.Series(100.0 * np.cumprod(1.0 + bench_rets), index=dates)

    frames: dict[str, pd.DataFrame] = {}
    sectors: dict[str, str] = {}
    for idx in range(n_symbols):
        sym = f"S{idx:02d}"
        beta = 0.6 + 0.1 * idx
        drift = (idx - n_symbols / 2) * 0.0003
        idio_vol = 0.008 + 0.002 * (idx % 4)
        rets = drift + beta * bench_rets + rng.normal(0.0, idio_vol, size=n_bars)
        close = 50.0 * np.cumprod(1.0 + rets)
        open_ = close * (1.0 + rng.normal(0.0, 0.002, size=n_bars))
        high = np.maximum(open_, close) * 1.01
        low = np.minimum(open_, close) * 0.99
        vol = rng.uniform(5e5, 5e6, size=n_bars) * (1.0 + 0.2 * idx)
        frames[sym] = pd.DataFrame(
            {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
            index=dates,
        )
        sectors[sym] = "Tech" if idx < n_symbols // 2 else "Industrials"

    return MarketPanel.from_symbol_frames(frames, benchmark=bench, sectors=sectors, market="us")


class TestFactorRegistryAndLibrary:
    def test_default_registry_contains_core_low_frequency_factor_families(self):
        names = set(DEFAULT_REGISTRY.names())
        expected = {
            "momentum_12_1",
            "momentum_6_1",
            "momentum_risk_adj_6_1",
            "reversal_5d",
            "reversal_20d",
            "low_volatility_60d",
            "idiosyncratic_vol_60d",
            "trend_ma_ratio_20_60",
            "price_efficiency_20d",
            "liquidity_amihud_20d",
            "volume_trend_20_60",
        }
        assert expected.issubset(names)
        categories = {DEFAULT_REGISTRY.get(n).category for n in expected}
        assert {"momentum", "reversal", "volatility", "trend", "liquidity"} <= categories

    def test_momentum_12_1_skips_most_recent_month(self):
        dates = pd.bdate_range("2023-01-02", periods=270)
        # Stock A rises steadily for 11 months then drops sharply in the last 21 bars.
        # Stock B stays flat for 11 months then rallies in the last 21 bars.
        # Classic 12-1 momentum must rank A > B because the last 21 bars are skipped.
        close_a = np.concatenate([np.linspace(100.0, 200.0, 249), np.linspace(200.0, 150.0, 21)])
        close_b = np.concatenate([np.linspace(100.0, 100.0, 249), np.linspace(100.0, 180.0, 21)])
        frames = {}
        for sym, c in (("A", close_a), ("B", close_b)):
            frames[sym] = pd.DataFrame(
                {"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6},
                index=dates,
            )
        panel = MarketPanel.from_symbol_frames(frames)

        mom = DEFAULT_REGISTRY.compute("momentum_12_1", panel)
        # Before warm-up (252 bars), factor must be NaN
        assert mom.iloc[:252].isna().all().all()
        # On the final bar, A's t-21/t-252 return is strongly positive while B's is ~0
        assert mom.iloc[-1]["A"] > 0.8
        assert abs(mom.iloc[-1]["B"]) < 0.05
        assert mom.iloc[-1]["A"] > mom.iloc[-1]["B"]

    def test_reversal_and_low_vol_sign_conventions(self):
        dates = pd.bdate_range("2023-01-02", periods=80)
        rng = np.random.default_rng(7)
        # Calm stock vs noisy stock
        calm_close = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.003, size=80))
        wild_close = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.04, size=80))
        # Make calm_close drop over last 5 days and wild_close surge
        calm_close[-5:] = calm_close[-6] * np.linspace(0.98, 0.90, 5)
        wild_close[-5:] = wild_close[-6] * np.linspace(1.02, 1.15, 5)

        frames = {
            "CALM": pd.DataFrame(
                {
                    "Open": calm_close,
                    "High": calm_close * 1.01,
                    "Low": calm_close * 0.99,
                    "Close": calm_close,
                    "Volume": 1e6,
                },
                index=dates,
            ),
            "WILD": pd.DataFrame(
                {
                    "Open": wild_close,
                    "High": wild_close * 1.01,
                    "Low": wild_close * 0.99,
                    "Close": wild_close,
                    "Volume": 1e6,
                },
                index=dates,
            ),
        }
        panel = MarketPanel.from_symbol_frames(frames)

        low_vol = DEFAULT_REGISTRY.compute("low_volatility_60d", panel)
        rev_5d = DEFAULT_REGISTRY.compute("reversal_5d", panel)
        assert low_vol.iloc[-1]["CALM"] > low_vol.iloc[-1]["WILD"]
        assert rev_5d.iloc[-1]["CALM"] > rev_5d.iloc[-1]["WILD"]

    def test_all_builtin_factors_strictly_point_in_time_invariant(self):
        panel = _synthetic_panel(n_bars=270, n_symbols=8, seed=19)
        cutoff_idx = 260
        cutoff_date = panel.dates[cutoff_idx]
        truncated = panel.slice_until(cutoff_date)

        full_raw = compute_factors(panel, preprocess=False)
        trunc_raw = compute_factors(truncated, preprocess=False)

        for name, full_df in full_raw.items():
            pd.testing.assert_frame_equal(
                full_df.iloc[: cutoff_idx + 1],
                trunc_raw[name],
                check_exact=False,
                atol=1e-12,
                rtol=1e-12,
                obj=f"factor={name}",
            )

    def test_compute_factors_with_preprocessing_standardizes_and_neutralizes(self):
        panel = _synthetic_panel(n_bars=150, n_symbols=10, seed=3)
        factors = compute_factors(
            panel,
            names=["momentum_6_1", "low_volatility_60d", "reversal_5d"],
            preprocess=True,
            neutralize_sectors=True,
            standardize="zscore",
        )
        assert set(factors) == {"momentum_6_1", "low_volatility_60d", "reversal_5d"}
        for name, df in factors.items():
            last = df.iloc[-1].dropna()
            assert len(last) == 10, f"{name} missing symbols"
            assert last.mean() == pytest.approx(0.0, abs=1e-10)
            assert last.std(ddof=1) == pytest.approx(1.0, abs=1e-10)

    def test_custom_registry_registration_and_unknown_factor_rejection(self):
        reg = FactorRegistry()
        spec = FactorSpec(
            name="custom_ret_10d",
            category="momentum",
            min_bars=11,
            description="10-day return",
            fn=lambda p: p.close / p.close.shift(10) - 1.0,
        )
        reg.register(spec)
        assert reg.names() == ("custom_ret_10d",)
        with pytest.raises(KeyError):
            reg.get("nonexistent")
