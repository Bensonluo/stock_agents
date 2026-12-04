"""Pooling of under-populated sector groups in cross-sectional neutralization.

A sector dummy fits a one-member sector exactly, so such a stock's residual was
always zero, and a cross-section made only of one-member sectors had no residual
degrees of freedom at all. Sectors too small to hold a within-sector mean now share
one reference group, and a summary says how much of the cross-section was pooled.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
import pytest

from app.quant.data.loader import PRESET_UNIVERSES
from app.quant.factors.preprocess import (
    DEFAULT_MIN_GROUP_SIZE,
    POOLED_SYMBOL_LIST_CAP,
    neutralize_cross_sectional,
    preprocess_factor,
    sector_neutralization_summary,
)

_POOLED = "__pooled__"


def _frame(values: Sequence[float]) -> pd.DataFrame:
    """One cross-section on a single date, one column per value in order."""
    symbols = [f"S{i}" for i in range(len(values))]
    dates = pd.bdate_range("2024-01-02", periods=1)
    return pd.DataFrame([list(values)], index=dates, columns=symbols, dtype=float)


def _legacy_residuals(
    symbols: Sequence[str], sectors: Mapping[str, str], values: Sequence[float]
) -> np.ndarray:
    """Residuals from one dummy per sector, however small: the design used before pooling."""
    labels = [sectors[sym] for sym in symbols]
    design = np.column_stack(
        [[1.0 if label == group else 0.0 for label in labels] for group in sorted(set(labels))]
    )
    y = np.asarray(values, dtype=float)
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    return y - design @ coef


class TestSmallSectorPooling:
    def test_singleton_sectors_share_a_reference_group_instead_of_scoring_zero(self):
        sectors = {
            "S0": "Tech",
            "S1": "Tech",
            "S2": "Fin",
            "S3": "Fin",
            "S4": "Energy",
            "S5": "Health",
        }
        resid = neutralize_cross_sectional(
            _frame([1.0, 3.0, 10.0, 20.0, 100.0, 50.0]), sectors=sectors
        )
        row = resid.iloc[0].to_numpy()
        # Two-member sectors keep their own mean, exactly as before.
        np.testing.assert_allclose(row[:4], [-1.0, 1.0, -5.0, 5.0], atol=1e-12)
        # Energy and Health hold one stock each: both are demeaned by their shared mean of 75.
        np.testing.assert_allclose(row[4:], [25.0, -25.0], atol=1e-12)
        assert np.all(row != 0.0)

    def test_all_singleton_universe_is_demeaned_instead_of_returning_nan(self):
        sectors = {f"S{i}": f"Sector {i}" for i in range(10)}
        values = np.arange(1.0, 11.0)
        resid = neutralize_cross_sectional(_frame(values), sectors=sectors)
        np.testing.assert_allclose(resid.iloc[0].to_numpy(), values - 5.5, atol=1e-12)

    def test_a_pool_smaller_than_the_minimum_takes_in_the_smallest_sector(self):
        sectors = {"S0": "Tech", "S1": "Tech", "S2": "Fin", "S3": "Fin", "S4": "Energy"}
        resid = neutralize_cross_sectional(_frame([1.0, 2.0, 10.0, 20.0, 100.0]), sectors=sectors)
        row = resid.iloc[0]
        # Energy alone would still be a one-member group, so a two-member sector joins it.
        # Tech and Fin tie in size; Fin comes first in label order, so Fin is the one that moves.
        np.testing.assert_allclose(row[["S0", "S1"]].to_numpy(), [-0.5, 0.5], atol=1e-12)
        pooled = np.array([10.0, 20.0, 100.0])
        np.testing.assert_allclose(
            row[["S2", "S3", "S4"]].to_numpy(), pooled - pooled.mean(), atol=1e-12
        )
        assert np.all(row.to_numpy() != 0.0)

    @pytest.mark.parametrize("min_group_size", [2, 3, 4])
    def test_no_stock_is_ever_left_alone_in_its_group(self, min_group_size):
        rng = np.random.default_rng(11)
        for _ in range(150):
            n = int(rng.integers(5, 40))
            symbols = [f"S{i}" for i in range(n)]
            n_sectors = int(rng.integers(1, n + 1))
            sectors = {sym: f"G{int(rng.integers(n_sectors))}" for sym in symbols}
            values = rng.normal(size=n)

            resid = neutralize_cross_sectional(
                _frame(values), sectors=sectors, min_group_size=min_group_size
            ).iloc[0]
            sizes = sector_neutralization_summary(symbols, sectors, min_group_size=min_group_size)[
                "group_sizes"
            ].values()

            assert resid.notna().all()
            assert np.all(resid.to_numpy() != 0.0)
            assert sum(sizes) == n
            assert len(sizes) == 1 or min(sizes) >= min_group_size

    def test_a_sector_is_judged_on_the_stocks_present_on_each_date(self):
        dates = pd.bdate_range("2024-01-02", periods=2)
        sectors = {
            "S0": "Tech",
            "S1": "Tech",
            "S2": "Fin",
            "S3": "Fin",
            "S4": "Energy",
            "S5": "Health",
        }
        raw = pd.DataFrame(
            {
                "S0": [1.0, 1.0],
                "S1": [3.0, np.nan],
                "S2": [10.0, 10.0],
                "S3": [20.0, 20.0],
                "S4": [100.0, 100.0],
                "S5": [50.0, 50.0],
            },
            index=dates,
        )
        resid = neutralize_cross_sectional(raw, sectors=sectors)
        assert resid.iloc[0]["S0"] == pytest.approx(-1.0, abs=1e-12)
        # S1 is missing on the second date, so Tech has one member there and S0 joins the
        # reference group with the two other one-member sectors.
        pooled_mean = (1.0 + 100.0 + 50.0) / 3.0
        assert resid.iloc[1]["S0"] == pytest.approx(1.0 - pooled_mean, abs=1e-12)
        assert resid.iloc[1]["S4"] == pytest.approx(100.0 - pooled_mean, abs=1e-12)

    def test_pooled_groups_and_a_continuous_exposure_are_removed_together(self):
        rng = np.random.default_rng(5)
        dates = pd.bdate_range("2024-01-02", periods=2)
        symbols = [f"S{i}" for i in range(12)]
        sectors = {sym: ("Tech" if i < 3 else f"Sector {i}") for i, sym in enumerate(symbols)}
        size = pd.DataFrame(rng.normal(20.0, 1.0, size=(2, 12)), index=dates, columns=symbols)
        bias = pd.Series([5.0 if s == "Tech" else -1.0 for s in sectors.values()], index=symbols)
        raw = pd.DataFrame(rng.normal(0.0, 1.0, size=(2, 12)), index=dates, columns=symbols)
        raw = raw.add(bias, axis=1) + 1.8 * size

        resid = neutralize_cross_sectional(raw, sectors=sectors, exposures={"size": size})
        for dt in dates:
            row = resid.loc[dt]
            assert row[symbols[:3]].mean() == pytest.approx(0.0, abs=1e-10)
            assert row[symbols[3:]].mean() == pytest.approx(0.0, abs=1e-10)
            assert abs(row.corr(size.loc[dt])) < 1e-10


class TestUnchangedWhereNoSectorIsSmall:
    def test_dates_without_small_sectors_match_the_unpooled_design_bit_for_bit(self):
        rng = np.random.default_rng(3)
        symbols = [f"S{i}" for i in range(14)]
        sectors = {sym: f"G{i % 5}" for i, sym in enumerate(symbols)}
        values = rng.normal(0.0, 3.0, size=14)

        resid = neutralize_cross_sectional(_frame(values), sectors=sectors).iloc[0].to_numpy()

        np.testing.assert_array_equal(resid, _legacy_residuals(symbols, sectors, values))

    def test_min_group_size_one_keeps_the_unpooled_design_on_any_universe(self):
        symbols = [f"S{i}" for i in range(7)]
        sectors = {sym: f"G{i // 3}" for i, sym in enumerate(symbols)}
        values = np.arange(1.0, 8.0)

        resid = (
            neutralize_cross_sectional(_frame(values), sectors=sectors, min_group_size=1)
            .iloc[0]
            .to_numpy()
        )

        np.testing.assert_array_equal(resid, _legacy_residuals(symbols, sectors, values))
        # The last sector holds one stock, which the unpooled design fits exactly.
        assert abs(resid[-1]) < 1e-9


class TestSectorNeutralizationSummary:
    @pytest.mark.parametrize(
        ("universe_id", "expected_sizes"),
        [
            ("us_core_leaders", {"Financials": 2, "Healthcare": 2, "Technology": 3, _POOLED: 5}),
            ("cn_csi300_leaders", {"Consumer Staples": 2, "Financials": 2, _POOLED: 6}),
            ("us_sector_etfs", {_POOLED: 10}),
        ],
    )
    def test_preset_universes_report_how_much_is_pooled(self, universe_id, expected_sizes):
        spec = PRESET_UNIVERSES[universe_id]
        counts = Counter(spec.sectors.values())
        one_member = sorted(s for s in spec.symbols if counts[spec.sectors[s]] < 2)

        summary = sector_neutralization_summary(list(spec.symbols), spec.sectors)

        assert DEFAULT_MIN_GROUP_SIZE == 2
        assert summary["min_group_size"] == DEFAULT_MIN_GROUP_SIZE
        assert summary["symbol_count"] == len(spec.symbols)
        assert summary["group_sizes"] == expected_sizes
        assert summary["pooled_symbol_count"] == len(one_member)
        assert summary["pooled_share"] == pytest.approx(
            len(one_member) / len(spec.symbols), abs=5e-5
        )
        assert summary["pooled_symbols"] == one_member

    def test_a_universe_without_small_sectors_reports_nothing_pooled(self):
        sectors = {"S0": "Tech", "S1": "Tech", "S2": "Tech", "S3": "Fin", "S4": "Fin", "S5": "Fin"}

        summary = sector_neutralization_summary(list(sectors), sectors)

        assert summary["group_sizes"] == {"Fin": 3, "Tech": 3}
        assert summary["pooled_symbol_count"] == 0
        assert summary["pooled_share"] == 0.0
        assert summary["pooled_symbols"] == []

    def test_pooled_symbol_list_is_capped_while_the_count_stays_exact(self):
        symbols = [f"S{i}" for i in range(30)]
        sectors = {sym: f"Sector {i}" for i, sym in enumerate(symbols)}

        summary = sector_neutralization_summary(symbols, sectors)

        assert summary["pooled_symbol_count"] == 30
        assert summary["pooled_share"] == pytest.approx(1.0, abs=1e-9)
        assert summary["pooled_symbols"] == sorted(symbols)[:POOLED_SYMBOL_LIST_CAP]

    @pytest.mark.parametrize("bad", [0, -1])
    def test_min_group_size_must_be_at_least_one(self, bad):
        sectors = {"S0": "Tech", "S1": "Tech"}
        with pytest.raises(ValueError, match="min_group_size"):
            neutralize_cross_sectional(_frame([1.0, 2.0]), sectors=sectors, min_group_size=bad)
        with pytest.raises(ValueError, match="min_group_size"):
            sector_neutralization_summary(list(sectors), sectors, min_group_size=bad)


class TestPipeline:
    def test_preprocess_factor_keeps_an_all_singleton_universe_finite(self):
        sectors = {f"S{i}": f"Sector {i}" for i in range(10)}

        out = preprocess_factor(_frame(np.arange(1.0, 11.0)), sectors=sectors).iloc[0]

        assert out.notna().all()
        assert np.all(out.to_numpy() != 0.0)
        assert out.max() > 0.0 and out.min() < 0.0

    def test_pooled_neutralization_never_looks_past_the_bar(self):
        rng = np.random.default_rng(8)
        dates = pd.bdate_range("2024-01-02", periods=6)
        symbols = [f"S{i}" for i in range(10)]
        sectors = {sym: f"Sector {i}" for i, sym in enumerate(symbols)}
        raw = pd.DataFrame(rng.normal(0.0, 1.0, size=(6, 10)), index=dates, columns=symbols)
        baseline = preprocess_factor(raw, sectors=sectors)

        perturbed = raw.copy()
        perturbed.iloc[5] = 9999.0

        pd.testing.assert_frame_equal(
            baseline.iloc[:5], preprocess_factor(perturbed, sectors=sectors).iloc[:5]
        )
