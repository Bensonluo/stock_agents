"""Tests for Ledoit-Wolf, EWM, and sample covariance estimators."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.portfolio.covariance import correlation_from_covariance, estimate_covariance


def _synthetic_returns(n_bars: int = 120, n_assets: int = 8, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = [f"A{i}" for i in range(n_assets)]
    factor = rng.normal(0.0, 0.012, size=(n_bars, 1))
    loadings = np.linspace(0.5, 1.5, n_assets).reshape(1, -1)
    idio = rng.normal(0.0, 0.01, size=(n_bars, n_assets))
    return pd.DataFrame(factor @ loadings + idio, index=dates, columns=symbols)


class TestCovarianceEstimation:
    def test_ledoit_wolf_is_symmetric_positive_definite_and_better_conditioned_than_sample(self):
        # Short sample relative to dimension (35 obs x 20 assets) exposes sample cov instability
        rets = _synthetic_returns(n_bars=35, n_assets=20, seed=7)
        cov_lw = estimate_covariance(rets, method="ledoit_wolf", annualize=252)
        cov_sample = estimate_covariance(rets, method="sample", annualize=252)

        assert list(cov_lw.index) == list(rets.columns)
        assert list(cov_lw.columns) == list(rets.columns)
        np.testing.assert_allclose(cov_lw.to_numpy(), cov_lw.to_numpy().T, atol=1e-12)

        eig_lw = np.linalg.eigvalsh(cov_lw.to_numpy())
        assert np.all(eig_lw > 0)
        # Ledoit-Wolf shrinkage compresses extreme eigenvalue ratio vs raw sample covariance
        assert np.linalg.cond(cov_lw.to_numpy()) < np.linalg.cond(cov_sample.to_numpy())

    def test_ewm_covariance_reacts_faster_to_recent_volatility_regime_shift(self):
        rng = np.random.default_rng(13)
        dates = pd.bdate_range("2024-01-02", periods=100)
        calm = rng.normal(0.0, 0.005, size=(80, 4))
        storm = rng.normal(0.0, 0.035, size=(20, 4))
        rets = pd.DataFrame(np.vstack([calm, storm]), index=dates, columns=["A", "B", "C", "D"])

        cov_sample = estimate_covariance(rets, method="sample", annualize=252)
        cov_ewm = estimate_covariance(rets, method="ewm", ewm_halflife=10, annualize=252)

        # Recent storm dominates EWM variance far more than equal-weighted sample variance
        assert float(np.trace(cov_ewm.to_numpy())) > 1.8 * float(np.trace(cov_sample.to_numpy()))

    def test_handles_partial_missing_observations_via_psd_projection(self):
        rets = _synthetic_returns(n_bars=60, n_assets=5, seed=9)
        # Introduce staggered NaNs so complete-case count drops below min_obs
        rets.iloc[:45, 0] = np.nan
        rets.iloc[40:, 4] = np.nan

        cov = estimate_covariance(rets, method="ledoit_wolf", min_obs=20)
        eigvals = np.linalg.eigvalsh(cov.to_numpy())
        assert np.all(eigvals > 0)
        assert np.all(np.isfinite(cov.to_numpy()))

    def test_correlation_from_covariance_has_unit_diagonal_and_bounded_entries(self):
        rets = _synthetic_returns(n_bars=80, n_assets=6, seed=21)
        cov = estimate_covariance(rets, method="ledoit_wolf")
        corr = correlation_from_covariance(cov)

        np.testing.assert_allclose(np.diag(corr.to_numpy()), np.ones(6), atol=1e-12)
        assert float(corr.to_numpy().min()) >= -1.0 - 1e-12
        assert float(corr.to_numpy().max()) <= 1.0 + 1e-12

    def test_single_asset_and_invalid_inputs(self):
        rets = _synthetic_returns(n_bars=40, n_assets=1, seed=3)
        cov = estimate_covariance(rets)
        assert cov.shape == (1, 1)
        assert float(cov.iloc[0, 0]) > 0.0

        with pytest.raises(ValueError, match="non-empty"):
            estimate_covariance(pd.DataFrame())
        with pytest.raises(ValueError, match="Unknown covariance method"):
            estimate_covariance(_synthetic_returns(n_bars=30, n_assets=3), method="bad")  # type: ignore[arg-type]
