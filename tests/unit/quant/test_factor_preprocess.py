"""Tests for cross-sectional factor preprocessing and neutralization."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.factors.preprocess import (
    neutralize_cross_sectional,
    preprocess_factor,
    rank_cross_sectional,
    winsorize_mad,
    winsorize_quantile,
    zscore_cross_sectional,
)


class TestWinsorize:
    def test_winsorize_mad_clips_extreme_outlier_without_mutating_input(self):
        dates = pd.bdate_range("2024-01-02", periods=2)
        raw = pd.DataFrame(
            {
                "A": [1.0, 10.0],
                "B": [2.0, 11.0],
                "C": [3.0, 12.0],
                "D": [4.0, 13.0],
                "E": [100.0, -50.0],
            },
            index=dates,
        )
        original = raw.copy()

        clipped = winsorize_mad(raw, n_mad=3.0)

        pd.testing.assert_frame_equal(raw, original)
        # Row 0: median=3, |x-3|=[2,1,0,1,97] -> mad=1, scaled=1.4826, upper=3+4.4478=7.4478
        assert clipped.loc[dates[0], "E"] == pytest.approx(3.0 + 3.0 * 1.4826)
        assert clipped.loc[dates[0], "A"] == pytest.approx(1.0)
        # Row 1: median=11, |x-11|=[1,0,1,2,61] -> mad=1, lower=11-4.4478=6.5522
        assert clipped.loc[dates[1], "E"] == pytest.approx(11.0 - 3.0 * 1.4826)

    def test_winsorize_mad_handles_zero_mad_and_infinities(self):
        dates = pd.bdate_range("2024-01-02", periods=2)
        raw = pd.DataFrame(
            {
                "A": [1.0, 1.0],
                "B": [1.0, 2.0],
                "C": [1.0, 3.0],
                "D": [5.0, np.inf],
            },
            index=dates,
        )
        clipped = winsorize_mad(raw, n_mad=3.0)
        # Row 0 has MAD=0 -> values preserved, not collapsed to NaN
        assert clipped.loc[dates[0], "D"] == pytest.approx(5.0)
        # Row 1 has +inf -> converted to NaN before clipping
        assert pd.isna(clipped.loc[dates[1], "D"])

    def test_winsorize_quantile_clips_tails(self):
        dates = pd.bdate_range("2024-01-02", periods=1)
        raw = pd.DataFrame(
            {f"S{i}": [float(i)] for i in range(1, 11)},
            index=dates,
        )
        clipped = winsorize_quantile(raw, lower=0.10, upper=0.90)
        assert clipped.iloc[0]["S1"] == pytest.approx(1.9)
        assert clipped.iloc[0]["S10"] == pytest.approx(9.1)


class TestStandardize:
    def test_zscore_produces_zero_mean_unit_std_and_refuses_thin_or_flat_rows(self):
        dates = pd.bdate_range("2024-01-02", periods=3)
        raw = pd.DataFrame(
            {
                "A": [1.0, 5.0, 1.0],
                "B": [2.0, 5.0, 2.0],
                "C": [3.0, 5.0, np.nan],
                "D": [4.0, 5.0, np.nan],
            },
            index=dates,
        )
        z = zscore_cross_sectional(raw, min_valid=3)

        assert z.iloc[0].mean() == pytest.approx(0.0, abs=1e-12)
        assert z.iloc[0].std(ddof=1) == pytest.approx(1.0, abs=1e-12)
        # Row 1 is constant -> zero dispersion -> honest NaN
        assert z.iloc[1].isna().all()
        # Row 2 has only 2 valid observations < min_valid=3 -> honest NaN
        assert z.iloc[2].isna().all()

    def test_rank_cross_sectional_is_symmetric_and_centered(self):
        dates = pd.bdate_range("2024-01-02", periods=1)
        raw = pd.DataFrame({"A": [10.0], "B": [30.0], "C": [20.0], "D": [40.0]}, index=dates)
        ranked = rank_cross_sectional(raw, center=True, min_valid=3)
        # (rank - 0.5)/4 -> [0.125, 0.625, 0.375, 0.875]; 2*pct - 1 -> [-0.75, 0.25, -0.25, 0.75]
        assert ranked.iloc[0]["A"] == pytest.approx(-0.75)
        assert ranked.iloc[0]["C"] == pytest.approx(-0.25)
        assert ranked.iloc[0]["B"] == pytest.approx(0.25)
        assert ranked.iloc[0]["D"] == pytest.approx(0.75)
        assert ranked.iloc[0].mean() == pytest.approx(0.0, abs=1e-12)


class TestNeutralization:
    def test_sector_neutralization_removes_sector_means_exactly(self):
        dates = pd.bdate_range("2024-01-02", periods=2)
        sectors = {"T1": "Tech", "T2": "Tech", "T3": "Tech", "F1": "Fin", "F2": "Fin", "F3": "Fin"}
        raw = pd.DataFrame(
            {
                "T1": [10.0, 20.0],
                "T2": [12.0, 24.0],
                "T3": [14.0, 22.0],
                "F1": [1.0, 2.0],
                "F2": [3.0, 4.0],
                "F3": [5.0, 6.0],
            },
            index=dates,
        )
        resid = neutralize_cross_sectional(raw, sectors=sectors, min_valid=4)

        for dt in dates:
            assert resid.loc[dt, ["T1", "T2", "T3"]].mean() == pytest.approx(0.0, abs=1e-10)
            assert resid.loc[dt, ["F1", "F2", "F3"]].mean() == pytest.approx(0.0, abs=1e-10)
        # Within-sector ordering is preserved
        assert resid.loc[dates[0], "T3"] > resid.loc[dates[0], "T2"] > resid.loc[dates[0], "T1"]

    def test_continuous_exposure_neutralization_removes_size_correlation(self):
        rng = np.random.default_rng(7)
        dates = pd.bdate_range("2024-01-02", periods=3)
        symbols = [f"S{i}" for i in range(12)]
        log_mcap = pd.DataFrame(rng.normal(22.0, 1.5, size=(3, 12)), index=dates, columns=symbols)
        pure_alpha = pd.DataFrame(rng.normal(0.0, 1.0, size=(3, 12)), index=dates, columns=symbols)
        # Contaminate factor heavily with size exposure
        contaminated = pure_alpha + 2.5 * log_mcap

        resid = neutralize_cross_sectional(contaminated, exposures={"size": log_mcap}, min_valid=5)
        for dt in dates:
            corr = resid.loc[dt].corr(log_mcap.loc[dt])
            assert abs(corr) < 1e-10

    def test_combined_sector_and_size_neutralization(self):
        rng = np.random.default_rng(11)
        dates = pd.bdate_range("2024-01-02", periods=2)
        symbols = [f"S{i}" for i in range(12)]
        sectors = {s: ("Tech" if i < 6 else "Health") for i, s in enumerate(symbols)}
        log_mcap = pd.DataFrame(rng.normal(20.0, 1.0, size=(2, 12)), index=dates, columns=symbols)
        sector_bias = pd.Series(
            [5.0 if sectors[s] == "Tech" else -3.0 for s in symbols], index=symbols
        )
        raw = pd.DataFrame(rng.normal(0.0, 1.0, size=(2, 12)), index=dates, columns=symbols)
        raw = raw.add(sector_bias, axis=1) + 1.8 * log_mcap

        resid = neutralize_cross_sectional(
            raw, sectors=sectors, exposures={"size": log_mcap}, min_valid=6
        )
        for dt in dates:
            tech = [s for s in symbols if sectors[s] == "Tech"]
            health = [s for s in symbols if sectors[s] == "Health"]
            assert resid.loc[dt, tech].mean() == pytest.approx(0.0, abs=1e-10)
            assert resid.loc[dt, health].mean() == pytest.approx(0.0, abs=1e-10)
            assert abs(resid.loc[dt].corr(log_mcap.loc[dt])) < 1e-10

    def test_neutralize_returns_nan_when_underdetermined(self):
        dates = pd.bdate_range("2024-01-02", periods=1)
        raw = pd.DataFrame({"A": [1.0], "B": [2.0], "C": [3.0]}, index=dates)
        exposures = {
            "size": pd.DataFrame({"A": [1.0], "B": [2.0], "C": [4.0]}, index=dates),
            "beta": pd.DataFrame({"A": [2.0], "B": [1.0], "C": [5.0]}, index=dates),
        }
        # 3 observations, an implicit intercept and 2 exposures -> rank 3, 0 degrees of freedom
        resid = neutralize_cross_sectional(raw, exposures=exposures, min_valid=3)
        assert resid.iloc[0].isna().all()


class TestPreprocessPipelineAndZeroLookahead:
    def test_preprocess_factor_point_in_time_invariance(self):
        rng = np.random.default_rng(42)
        dates = pd.bdate_range("2024-01-02", periods=6)
        symbols = [f"S{i}" for i in range(10)]
        sectors = {s: ("A" if i < 5 else "B") for i, s in enumerate(symbols)}
        raw = pd.DataFrame(rng.normal(0.0, 1.0, size=(6, 10)), index=dates, columns=symbols)
        size = pd.DataFrame(rng.normal(10.0, 1.0, size=(6, 10)), index=dates, columns=symbols)

        baseline = preprocess_factor(
            raw, winsorize="mad", sectors=sectors, exposures={"size": size}, standardize="zscore"
        )

        # Mutate future bar (t=5) drastically; all bars t <= 4 must be bit-for-bit unchanged
        raw_future_changed = raw.copy()
        size_future_changed = size.copy()
        raw_future_changed.iloc[5] = 9999.0
        size_future_changed.iloc[5] = -9999.0

        perturbed = preprocess_factor(
            raw_future_changed,
            winsorize="mad",
            sectors=sectors,
            exposures={"size": size_future_changed},
            standardize="zscore",
        )
        pd.testing.assert_frame_equal(baseline.iloc[:5], perturbed.iloc[:5])
