"""Tests for portfolio risk overlays: vol targeting, drawdown control, deadband, limits."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.portfolio.risk_overlay import (
    apply_turnover_deadband,
    apply_volatility_targeting,
    drawdown_risk_scale,
    enforce_exposure_limits,
)


class TestVolatilityTargeting:
    def test_scales_down_high_vol_portfolio_and_caps_leverage(self):
        cov = pd.DataFrame(np.diag([0.30**2, 0.30**2]), index=["A", "B"], columns=["A", "B"])
        w = pd.Series({"A": 0.5, "B": 0.5})
        # Portfolio vol = sqrt(0.25*0.09 + 0.25*0.09) = 0.212132
        scaled, meta = apply_volatility_targeting(w, cov, target_vol=0.10, max_leverage=1.0)
        ex_ante_vol = float(np.sqrt(scaled.to_numpy() @ cov.to_numpy() @ scaled.to_numpy()))

        assert ex_ante_vol == pytest.approx(0.10, abs=1e-6)
        assert scaled.sum() < 1.0
        assert meta["scale"] < 1.0

        # Calm portfolio does not lever above max_leverage=1.0
        calm_cov = pd.DataFrame(np.diag([0.05**2, 0.05**2]), index=["A", "B"], columns=["A", "B"])
        calm_scaled, calm_meta = apply_volatility_targeting(
            w, calm_cov, target_vol=0.15, max_leverage=1.0
        )
        pd.testing.assert_series_equal(calm_scaled, w)
        assert calm_meta["scale"] == pytest.approx(1.0)


class TestDrawdownRiskScale:
    def test_graded_linear_derisking_between_soft_and_hard_drawdown(self):
        assert drawdown_risk_scale(
            0.03, soft_dd=0.08, hard_dd=0.16, min_exposure=0.20
        ) == pytest.approx(1.0)
        assert drawdown_risk_scale(
            0.08, soft_dd=0.08, hard_dd=0.16, min_exposure=0.20
        ) == pytest.approx(1.0)
        # Halfway between 8% and 16% -> halfway between 1.0 and 0.20 = 0.60
        assert drawdown_risk_scale(
            0.12, soft_dd=0.08, hard_dd=0.16, min_exposure=0.20
        ) == pytest.approx(0.60)
        assert drawdown_risk_scale(
            0.16, soft_dd=0.08, hard_dd=0.16, min_exposure=0.20
        ) == pytest.approx(0.20)
        assert drawdown_risk_scale(
            0.25, soft_dd=0.08, hard_dd=0.16, min_exposure=0.20
        ) == pytest.approx(0.20)


class TestTurnoverDeadbandAndExposureLimits:
    def test_turnover_deadband_suppresses_small_drifts_and_keeps_large_moves(self):
        current = pd.Series({"A": 0.40, "B": 0.35, "C": 0.25})
        target = pd.Series({"A": 0.405, "B": 0.20, "C": 0.395})

        adjusted = apply_turnover_deadband(target, current, threshold=0.01)

        # A moved by 0.005 < 0.01 -> frozen at 0.40
        assert adjusted["A"] == pytest.approx(0.40)
        # B and C moved > 0.01 -> updated (normalized if sum > 1)
        assert adjusted["B"] < 0.25
        assert adjusted["C"] > 0.35
        assert adjusted.sum() <= 1.0 + 1e-9

    def test_turnover_deadband_opens_and_closes_names_however_small_their_weight(self):
        # A broad portfolio gives each name less weight than the band. The band
        # holds the resize of a name that is held and stays in the target; a
        # name that enters or leaves the target is traded in full.
        current = pd.Series({"STAYS": 0.0040, "RESIZED": 0.0120, "ENTER": 0.0, "EXIT": 0.0030})
        target = pd.Series({"STAYS": 0.0043, "RESIZED": 0.0020, "ENTER": 0.0020, "EXIT": 0.0})

        adjusted = apply_turnover_deadband(target, current, threshold=0.01)

        assert adjusted["STAYS"] == pytest.approx(0.0040)  # moved 0.0003: kept where it was
        assert adjusted["RESIZED"] == pytest.approx(0.0020)  # moved 0.0100, the band: traded
        assert adjusted["ENTER"] == pytest.approx(0.0020)  # entered the target: opened
        assert adjusted["EXIT"] == pytest.approx(0.0)  # left the target: closed

    def test_turnover_deadband_closes_a_name_that_is_no_longer_in_the_target(self):
        current = pd.Series({"A": 0.30, "OLD": 0.0020})

        adjusted = apply_turnover_deadband(pd.Series({"A": 0.30}), current, threshold=0.01)

        assert adjusted["A"] == pytest.approx(0.30)
        assert adjusted["OLD"] == pytest.approx(0.0)

    def test_turnover_deadband_keeps_a_broad_portfolio_whole(self):
        names = [f"S{i:03d}" for i in range(300)]
        target = pd.Series(0.003, index=names)
        flat = pd.Series(0.0, index=names)

        opened = apply_turnover_deadband(target, flat, threshold=0.01)
        closed = apply_turnover_deadband(flat, target, threshold=0.01)

        assert opened.sum() == pytest.approx(0.9)
        assert closed.abs().sum() == pytest.approx(0.0)

    def test_enforce_exposure_limits_clamps_single_sector_and_gross(self):
        raw = pd.Series({"T1": 0.35, "T2": 0.35, "U1": 0.25, "G1": 0.25})
        sectors = {"T1": "Tech", "T2": "Tech", "U1": "Utilities", "G1": "Gold"}

        clamped = enforce_exposure_limits(
            raw, max_single_weight=0.25, sectors=sectors, max_sector_weight=0.40, max_gross=1.0
        )

        assert clamped.max() <= 0.25 + 1e-9
        assert (clamped["T1"] + clamped["T2"]) <= 0.40 + 1e-9
        assert clamped.abs().sum() <= 1.0 + 1e-9
