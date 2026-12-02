"""Tests for Alphalens-grade cross-sectional factor evaluation and diagnostics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.factors.evaluation import (
    compute_factor_ic_series,
    evaluate_factor,
    factor_correlation_matrix,
)


def _panel_with_known_alpha(
    n_bars: int = 90, n_symbols: int = 15, seed: int = 101
) -> tuple[MarketPanel, pd.DataFrame, pd.DataFrame]:
    """Create a panel where ``good_factor`` predicts next-open forward returns."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = [f"S{i:02d}" for i in range(n_symbols)]

    # Generate true latent signal at each bar t; bar t+1 -> t+2 open return responds to signal[t].
    signal = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )
    noise = pd.DataFrame(
        rng.normal(0.0, 0.008, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )

    # Open-to-open return from t+1 open to t+2 open is driven by signal at t.
    open_ret = pd.DataFrame(0.0, index=dates, columns=symbols)
    open_ret.iloc[2:] = 0.012 * signal.iloc[:-2].to_numpy() + noise.iloc[2:].to_numpy()

    opens = 100.0 * np.cumprod(1.0 + open_ret, axis=0)
    closes = opens * (1.0 + rng.normal(0.0, 0.001, size=(n_bars, n_symbols)))
    frames = {
        sym: pd.DataFrame(
            {
                "Open": opens[sym],
                "High": np.maximum(opens[sym], closes[sym]) * 1.005,
                "Low": np.minimum(opens[sym], closes[sym]) * 0.995,
                "Close": closes[sym],
                "Volume": np.full(n_bars, 1e6),
            },
            index=dates,
        )
        for sym in symbols
    }
    panel = MarketPanel.from_symbol_frames(frames)
    noise_factor = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )
    return panel, signal, noise_factor


class TestFactorEvaluation:
    def test_evaluate_factor_detects_strong_alpha_monotonicity_and_nw_tstat(self):
        panel, good_factor, _ = _panel_with_known_alpha(n_bars=100, n_symbols=15)

        report = evaluate_factor(
            good_factor,
            panel,
            horizons=(1, 5, 10),
            n_quantiles=5,
            execution="next_open",
            factor_name="planted_alpha",
        )

        assert report["factor_name"] == "planted_alpha"
        assert report["execution"] == "next_open"
        assert report["mean_coverage"] == pytest.approx(1.0)

        h1 = report["by_horizon"][1]
        assert h1["ic"]["ic_mean"] > 0.5
        assert h1["ic"]["t_stat"] > 5.0
        assert h1["ic"]["t_stat_nw"] is not None
        assert h1["ic"]["t_stat_nw"] > 4.0
        # Top quantile beats bottom quantile with monotonic ordering
        assert h1["quantiles"]["long_short_mean"] > 0.015
        assert h1["quantiles"]["monotonicity"] == pytest.approx(1.0)

        # IC decays at longer horizons for a 1-bar signal
        h10 = report["by_horizon"][10]
        assert h1["ic"]["ic_mean"] > h10["ic"]["ic_mean"]

    def test_factor_turnover_and_autocorrelation_distinguish_persistent_vs_fast_factors(self):
        panel, fast_factor, _ = _panel_with_known_alpha(n_bars=60, n_symbols=15)
        # Persistent factor: cumulative sum of tiny innovations -> very slow turnover
        persistent = fast_factor.cumsum()

        fast_report = evaluate_factor(fast_factor, panel, horizons=(1,), n_quantiles=5)
        slow_report = evaluate_factor(persistent, panel, horizons=(1,), n_quantiles=5)

        assert slow_report["turnover"]["rank_autocorr_1d"] > 0.85
        assert abs(fast_report["turnover"]["rank_autocorr_1d"]) < 0.25
        assert (
            slow_report["turnover"]["top_quantile_turnover_1d"]
            < fast_report["turnover"]["top_quantile_turnover_1d"]
        )

    def test_compute_factor_ic_series_honestly_returns_nan_for_thin_cross_sections(self):
        dates = pd.bdate_range("2024-01-02", periods=3)
        factor = pd.DataFrame({"A": [1.0, 1.0, 1.0], "B": [2.0, 2.0, np.nan]}, index=dates)
        fwd = pd.DataFrame({"A": [0.01, 0.02, 0.03], "B": [0.02, 0.01, 0.04]}, index=dates)
        # Only 2 symbols < MIN_IC_SYMBOLS=3 -> all NaN
        ics = compute_factor_ic_series(factor, fwd, min_symbols=3)
        assert ics.isna().all()

    def test_factor_correlation_matrix_detects_redundant_and_orthogonal_factors(self):
        rng = np.random.default_rng(12)
        dates = pd.bdate_range("2024-01-02", periods=30)
        symbols = [f"S{i:02d}" for i in range(15)]
        f1 = pd.DataFrame(rng.normal(0.0, 1.0, size=(30, 15)), index=dates, columns=symbols)
        f2 = 2.0 * f1 + rng.normal(0.0, 0.1, size=(30, 15))  # nearly duplicate
        f3 = pd.DataFrame(rng.normal(0.0, 1.0, size=(30, 15)), index=dates, columns=symbols)

        corr = factor_correlation_matrix({"f1": f1, "f2": f2, "f3": f3})
        assert corr.loc["f1", "f1"] == pytest.approx(1.0)
        assert corr.loc["f1", "f2"] > 0.95
        assert abs(corr.loc["f1", "f3"]) < 0.25
