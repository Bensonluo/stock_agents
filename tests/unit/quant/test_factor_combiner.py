"""Tests for zero-lookahead multi-factor alpha combination and orthogonalization."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.factors.combiner import combine_factors, symmetric_orthogonalize


def _multi_factor_fixture(n_bars: int = 120, n_symbols: int = 15, seed: int = 77):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = [f"S{i:02d}" for i in range(n_symbols)]

    alpha_good = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )
    alpha_noise = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )
    alpha_bad = -alpha_good + pd.DataFrame(
        rng.normal(0.0, 0.3, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )

    # 5-bar forward open-to-open returns driven strongly by alpha_good
    open_ret = pd.DataFrame(
        rng.normal(0.0, 0.008, size=(n_bars, n_symbols)), index=dates, columns=symbols
    )
    open_ret.iloc[2:] += 0.015 * alpha_good.iloc[:-2].to_numpy()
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
    factors = {"good": alpha_good, "noise": alpha_noise, "bad": alpha_bad}
    return panel, factors


class TestSymmetricOrthogonalization:
    def test_lowdin_orthogonalization_decorrelates_and_is_order_invariant(self):
        rng = np.random.default_rng(5)
        dates = pd.bdate_range("2024-01-02", periods=10)
        symbols = [f"S{i:02d}" for i in range(16)]
        base = pd.DataFrame(rng.normal(0.0, 1.0, size=(10, 16)), index=dates, columns=symbols)
        f1 = base + pd.DataFrame(rng.normal(0.0, 0.4, size=(10, 16)), index=dates, columns=symbols)
        f2 = 0.8 * base + pd.DataFrame(
            rng.normal(0.0, 0.5, size=(10, 16)), index=dates, columns=symbols
        )
        f3 = -0.6 * base + pd.DataFrame(
            rng.normal(0.0, 0.6, size=(10, 16)), index=dates, columns=symbols
        )

        orth_abc = symmetric_orthogonalize({"a": f1, "b": f2, "c": f3})
        orth_cba = symmetric_orthogonalize({"c": f3, "b": f2, "a": f1})

        # Order invariance: permuting input dict order yields identical orthogonalized factors
        for name in ("a", "b", "c"):
            pd.testing.assert_frame_equal(orth_abc[name], orth_cba[name], atol=1e-10, rtol=1e-10)

        # Pairwise cross-sectional correlation on every date is ~0
        for dt in dates:
            mat = np.column_stack([orth_abc[n].loc[dt].to_numpy() for n in ("a", "b", "c")])
            corr = np.corrcoef(mat, rowvar=False)
            off_diag = corr - np.eye(3)
            assert np.max(np.abs(off_diag)) < 1e-8


class TestMultiFactorCombiner:
    def test_equal_and_static_combination(self):
        panel, factors = _multi_factor_fixture(n_bars=20, n_symbols=10)
        eq = combine_factors(factors, method="equal", standardize=None)
        expected = (factors["good"] + factors["noise"] + factors["bad"]) / 3.0
        pd.testing.assert_frame_equal(eq.score, expected)
        assert eq.weights.iloc[-1]["good"] == pytest.approx(1.0 / 3.0)

        st = combine_factors(
            factors,
            method="static",
            static_weights={"good": 0.7, "noise": 0.3, "bad": 0.0},
            standardize=None,
        )
        expected_st = 0.7 * factors["good"] + 0.3 * factors["noise"]
        pd.testing.assert_frame_equal(st.score, expected_st)

    def test_rolling_icir_overweights_predictive_factor_and_zeros_negative_ic(self):
        panel, factors = _multi_factor_fixture(n_bars=120, n_symbols=15)
        combined = combine_factors(
            factors,
            panel=panel,
            method="rolling_icir",
            horizon=5,
            lookback=40,
            min_periods=15,
            shrink_k=10,
            execution="next_open",
            standardize="zscore",
        )

        # After warm-up + purge gap, "good" should clearly dominate "noise" and "bad"
        final_w = combined.weights.iloc[-1]
        assert final_w["good"] > 0.65
        assert final_w["good"] > final_w["noise"]
        assert final_w["bad"] < 0.20  # shrunk from equal prior toward 0 target

    def test_rolling_ic_enforces_strict_purge_gap_with_zero_lookahead(self):
        panel, factors = _multi_factor_fixture(n_bars=90, n_symbols=12)
        cutoff_idx = 65
        cutoff_date = panel.dates[cutoff_idx]

        # Run on full panel vs panel truncated at cutoff_date
        full = combine_factors(
            factors,
            panel=panel,
            method="rolling_ic",
            horizon=5,
            lookback=30,
            min_periods=10,
            execution="next_open",
            standardize="zscore",
        )

        trunc_panel = panel.slice_until(cutoff_date)
        trunc_factors = {k: v.iloc[: cutoff_idx + 1].copy() for k, v in factors.items()}
        truncated = combine_factors(
            trunc_factors,
            panel=trunc_panel,
            method="rolling_ic",
            horizon=5,
            lookback=30,
            min_periods=10,
            execution="next_open",
            standardize="zscore",
        )

        # Weights and composite scores up to cutoff_date MUST be bit-for-bit identical!
        # Without the purge gap (horizon + 1), dates (cutoff - 5..cutoff] would have seen
        # prices AFTER cutoff_date in the full run and diverged from the truncated run.
        pd.testing.assert_frame_equal(
            full.weights.iloc[: cutoff_idx + 1], truncated.weights, atol=1e-12, rtol=1e-12
        )
        pd.testing.assert_frame_equal(
            full.score.iloc[: cutoff_idx + 1], truncated.score, atol=1e-12, rtol=1e-12
        )

    def test_orthogonalized_equal_combination_runs_cleanly(self):
        panel, factors = _multi_factor_fixture(n_bars=30, n_symbols=12)
        res = combine_factors(factors, method="orthogonalized_equal", standardize="zscore")
        assert res.method == "orthogonalized_equal"
        assert res.score.iloc[-1].dropna().mean() == pytest.approx(0.0, abs=1e-10)
