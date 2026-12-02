"""Tests for Risk Parity (Spinu), HRP (Lopez de Prado), Inverse-Vol, and Constrained MVO."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.portfolio.optimizer import (
    hierarchical_risk_parity_weights,
    inverse_volatility_weights,
    mean_variance_weights,
    risk_contributions,
    risk_parity_weights,
)


def _block_covariance() -> pd.DataFrame:
    """Two tightly correlated tech stocks + two uncorrelated defensive assets."""
    syms = ["TECH1", "TECH2", "UTIL", "GOLD"]
    vols = np.array([0.35, 0.35, 0.15, 0.18])
    corr = np.array(
        [
            [1.00, 0.90, 0.10, -0.05],
            [0.90, 1.00, 0.10, -0.05],
            [0.10, 0.10, 1.00, 0.05],
            [-0.05, -0.05, 0.05, 1.00],
        ]
    )
    cov = np.outer(vols, vols) * corr
    return pd.DataFrame(cov, index=syms, columns=syms)


class TestInverseVolAndRiskParity:
    def test_inverse_volatility_weights_respect_cap_and_sum_to_one(self):
        cov = _block_covariance()
        w = inverse_volatility_weights(cov, max_weight=0.35)

        assert w.sum() == pytest.approx(1.0, abs=1e-9)
        assert w.max() <= 0.35 + 1e-9
        # Lower-vol assets get larger weight than higher-vol assets
        assert w["UTIL"] > w["TECH1"]
        assert w["GOLD"] > w["TECH1"]

    def test_spinu_risk_parity_achieves_exact_equal_risk_contribution(self):
        cov = _block_covariance()
        w = risk_parity_weights(cov)

        assert w.sum() == pytest.approx(1.0, abs=1e-9)
        assert (w > 0).all()

        rc = risk_contributions(w, cov)
        assert rc.sum() == pytest.approx(1.0, abs=1e-9)
        # Every asset must contribute exactly 25% of total portfolio variance
        for sym in cov.index:
            assert rc[sym] == pytest.approx(0.25, abs=1e-4)

        # Because TECH1 and TECH2 are 0.90 correlated, ERC gives them LESS combined weight
        # than naive inverse-vol (which ignores correlation)
        w_iv = inverse_volatility_weights(cov)
        assert (w["TECH1"] + w["TECH2"]) < (w_iv["TECH1"] + w_iv["TECH2"])

    def test_risk_parity_supports_custom_risk_budgets_and_box_bounds(self):
        cov = _block_covariance()
        budgets = pd.Series({"TECH1": 0.10, "TECH2": 0.10, "UTIL": 0.40, "GOLD": 0.40})
        w = risk_parity_weights(cov, budgets=budgets)
        rc = risk_contributions(w, cov)
        for sym, target in budgets.items():
            assert rc[sym] == pytest.approx(target, abs=1e-4)

        w_capped = risk_parity_weights(cov, max_weight=0.35)
        assert w_capped.sum() == pytest.approx(1.0, abs=1e-7)
        assert w_capped.max() <= 0.35 + 1e-6


class TestHierarchicalRiskParity:
    def test_hrp_allocates_less_to_correlated_cluster_without_matrix_inversion(self):
        cov = _block_covariance()
        w = hierarchical_risk_parity_weights(cov)

        assert w.sum() == pytest.approx(1.0, abs=1e-9)
        assert (w > 0).all()
        # Correlated high-vol tech cluster receives substantially less weight than defensive assets
        assert (w["TECH1"] + w["TECH2"]) < 0.30
        assert w["UTIL"] > w["TECH1"]
        assert w["GOLD"] > w["TECH2"]

    def test_hrp_survives_singular_duplicate_asset_covariance(self):
        # Two literally identical assets -> singular covariance matrix (det = 0)
        vols = np.array([0.20, 0.20, 0.20])
        corr = np.array([[1.0, 1.0, 0.0], [1.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        cov = pd.DataFrame(
            np.outer(vols, vols) * corr,
            index=["DUP1", "DUP2", "IND"],
            columns=["DUP1", "DUP2", "IND"],
        )

        w = hierarchical_risk_parity_weights(cov)
        assert w.sum() == pytest.approx(1.0, abs=1e-9)
        assert np.all(np.isfinite(w.to_numpy()))
        # Duplicate pair splits one cluster's budget (~50% total -> ~25% each) vs IND (~50%)
        assert w["IND"] > w["DUP1"]


class TestConstrainedMeanVariance:
    def test_mvo_enforces_single_name_and_sector_caps(self):
        cov = _block_covariance()
        mu = pd.Series({"TECH1": 0.25, "TECH2": 0.24, "UTIL": 0.06, "GOLD": 0.05})
        sectors = {"TECH1": "Tech", "TECH2": "Tech", "UTIL": "Utilities", "GOLD": "Commodities"}

        w = mean_variance_weights(
            mu,
            cov,
            risk_aversion=2.0,
            max_weight=0.35,
            sectors=sectors,
            max_sector_weight=0.45,
            fully_invested=True,
        )

        assert w.sum() == pytest.approx(1.0, abs=1e-6)
        assert w.max() <= 0.35 + 1e-5
        assert (w["TECH1"] + w["TECH2"]) <= 0.45 + 1e-5
        assert (w >= -1e-7).all()

    def test_mvo_turnover_penalty_and_hard_turnover_cap_reduce_churn(self):
        cov = _block_covariance()
        current = pd.Series({"TECH1": 0.10, "TECH2": 0.10, "UTIL": 0.40, "GOLD": 0.40})
        mu = pd.Series({"TECH1": 0.20, "TECH2": 0.18, "UTIL": 0.02, "GOLD": 0.02})

        w_free = mean_variance_weights(
            mu, cov, risk_aversion=2.0, max_weight=0.50, fully_invested=True
        )
        w_penalized = mean_variance_weights(
            mu,
            cov,
            risk_aversion=2.0,
            current_weights=current,
            turnover_penalty=0.15,
            max_weight=0.50,
            fully_invested=True,
        )
        w_capped = mean_variance_weights(
            mu,
            cov,
            risk_aversion=2.0,
            current_weights=current,
            max_turnover=0.15,
            max_weight=0.50,
            fully_invested=True,
        )

        to_free = 0.5 * float((w_free - current).abs().sum())
        to_penalized = 0.5 * float((w_penalized - current).abs().sum())
        to_capped = 0.5 * float((w_capped - current).abs().sum())

        assert to_penalized < to_free
        assert to_capped <= 0.15 + 1e-4
