"""Tests for MultiStrategyAllocator: ERC/HRP/inv-vol blending, regime tilts, and PIT safety."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.strategies.allocator import MultiStrategyAllocator, run_multi_strategy_schedule
from app.quant.strategies.base import StrategySignal
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy


class _StubStrategy:
    """Deterministic stub strategy for testing meta-allocator algebra."""

    def __init__(self, name: str, family: str, weights: dict[str, float]) -> None:
        self.name = name
        self.family = family
        self.min_history = 1
        self._weights = weights

    def generate_weights(
        self, panel: MarketPanel, *, current_weights: pd.Series | None = None
    ) -> StrategySignal:
        w = pd.Series(0.0, index=panel.symbols, dtype=float)
        for sym, val in self._weights.items():
            if sym in w.index:
                w[sym] = val
        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=w,
            scores=None,
            metadata={},
        )


def _make_panel_with_benchmark(
    n_bars: int = 240, *, benchmark_trend: str = "bull", seed: int = 77
) -> MarketPanel:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = ["A", "B", "C", "D", "E", "F"]
    sectors = {
        "A": "Tech",
        "B": "Tech",
        "C": "Finance",
        "D": "Health",
        "E": "Utilities",
        "F": "Utilities",
    }
    frames = {}
    for idx, sym in enumerate(symbols):
        r = rng.normal(0.0004 - 0.0001 * idx, 0.012 + 0.002 * idx, size=n_bars)
        close = 100.0 * np.exp(np.cumsum(r))
        frames[sym] = pd.DataFrame(
            {
                "open": close,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )

    if benchmark_trend == "bull":
        bm_vals = np.linspace(3000.0, 4200.0, n_bars)
    else:
        # Bear + elevated recent volatility
        head = np.linspace(4200.0, 3900.0, n_bars - 20)
        tail = 3500.0 + np.array([(-1) ** i * 180.0 for i in range(20)])
        bm_vals = np.concatenate([head, tail])
    bm_close = pd.Series(bm_vals, index=dates, name="benchmark")
    return MarketPanel.from_symbol_frames(frames, market="us", sectors=sectors, benchmark=bm_close)


class TestMultiStrategyAllocator:
    def test_static_and_equal_sleeve_blending_with_exact_contributions(self):
        panel = _make_panel_with_benchmark(n_bars=80)
        s1 = _StubStrategy("cs", "cross_sectional", {"A": 0.6, "B": 0.4})
        s2 = _StubStrategy("def", "defensive", {"E": 0.5, "F": 0.5})

        alloc = MultiStrategyAllocator(
            strategies=[s1, s2],
            method="static",
            static_weights={"cs": 0.6, "def": 0.4},
            regime_tilts=False,
            target_vol=None,
            max_single_weight=0.50,
            max_sector_weight=None,
        )
        res = alloc.allocate(panel)

        assert res.sleeve_weights["cs"] == pytest.approx(0.6)
        assert res.sleeve_weights["def"] == pytest.approx(0.4)
        assert res.combined_weights["A"] == pytest.approx(0.36)
        assert res.combined_weights["B"] == pytest.approx(0.24)
        assert res.combined_weights["E"] == pytest.approx(0.20)
        assert res.combined_weights["F"] == pytest.approx(0.20)
        # Contributions sum across sleeves to exact combined weights
        pd.testing.assert_series_equal(
            res.sleeve_contributions.sum(axis=1),
            res.combined_weights,
            atol=1e-12,
        )

    def test_risk_parity_overweights_lower_vol_uncorrelated_sleeve(self):
        panel = _make_panel_with_benchmark(n_bars=120)
        s_hi = _StubStrategy("hi_vol", "cross_sectional", {"A": 0.5, "B": 0.5})
        s_lo = _StubStrategy("lo_vol", "defensive", {"E": 0.5, "F": 0.5})

        rng = np.random.default_rng(101)
        idx = panel.dates
        sleeve_rets = pd.DataFrame(
            {
                "hi_vol": rng.normal(0.0005, 0.025, size=len(idx)),
                "lo_vol": rng.normal(0.0003, 0.008, size=len(idx)),
            },
            index=idx,
        )

        alloc = MultiStrategyAllocator(
            strategies=[s_hi, s_lo],
            method="risk_parity",
            regime_tilts=False,
            target_vol=None,
            max_sleeve_weight=0.85,
            max_single_weight=0.80,
            max_sector_weight=None,
        )
        res = alloc.allocate(panel, sleeve_returns=sleeve_rets)

        # Lower-vol sleeve must receive substantially larger capital weight for equal risk
        assert res.sleeve_weights["lo_vol"] > 0.65
        assert res.sleeve_weights["hi_vol"] < 0.35
        assert sum(res.sleeve_weights.values()) == pytest.approx(1.0)
        assert res.sleeve_correlation is not None

    def test_hrp_penalizes_redundant_correlated_strategy_pair(self):
        panel = _make_panel_with_benchmark(n_bars=120)
        s_dup1 = _StubStrategy("mom_a", "cross_sectional", {"A": 1.0})
        s_dup2 = _StubStrategy("mom_b", "time_series", {"B": 1.0})
        s_ind = _StubStrategy("def_c", "defensive", {"E": 1.0})

        rng = np.random.default_rng(55)
        shared = rng.normal(0.0, 0.015, size=len(panel.dates))
        sleeve_rets = pd.DataFrame(
            {
                "mom_a": shared + rng.normal(0.0, 0.001, size=len(panel.dates)),
                "mom_b": shared + rng.normal(0.0, 0.001, size=len(panel.dates)),
                "def_c": rng.normal(0.0, 0.015, size=len(panel.dates)),
            },
            index=panel.dates,
        )

        alloc = MultiStrategyAllocator(
            strategies=[s_dup1, s_dup2, s_ind],
            method="hrp",
            regime_tilts=False,
            target_vol=None,
            max_single_weight=1.0,
        )
        res = alloc.allocate(panel, sleeve_returns=sleeve_rets)

        # Independent sleeve gets roughly ~50% while correlated pair splits the other ~50%
        assert res.sleeve_weights["def_c"] > res.sleeve_weights["mom_a"] * 1.4
        assert res.sleeve_weights["def_c"] > res.sleeve_weights["mom_b"] * 1.4

    def test_regime_tilt_shifts_smoothly_toward_defensive_in_bear_elevated_market(self):
        bull_panel = _make_panel_with_benchmark(n_bars=240, benchmark_trend="bull")
        bear_panel = _make_panel_with_benchmark(n_bars=240, benchmark_trend="bear")

        s_cs = _StubStrategy("cs", "cross_sectional", {"A": 0.5, "B": 0.5})
        s_def = _StubStrategy("def", "defensive", {"E": 0.5, "F": 0.5})

        alloc = MultiStrategyAllocator(
            strategies=[s_cs, s_def],
            method="equal",
            regime_tilts=True,
            target_vol=None,
            max_single_weight=1.0,
        )
        res_bull = alloc.allocate(bull_panel)
        res_bear = alloc.allocate(bear_panel)

        assert res_bull.regime is not None and res_bull.regime["trend"] == "bull"
        assert res_bear.regime is not None and res_bear.regime["trend"] == "bear"
        # Smooth graded tilt: defensive increases in bear, but cross_sectional is NOT zeroed out
        assert res_bear.sleeve_weights["def"] > res_bull.sleeve_weights["def"]
        assert res_bear.sleeve_weights["cs"] > 0.15

    def test_drawdown_overlay_and_exposure_limits_apply_to_combined_portfolio(self):
        panel = _make_panel_with_benchmark(n_bars=100)
        s1 = _StubStrategy("s1", "cross_sectional", {"A": 0.6, "B": 0.4})
        alloc = MultiStrategyAllocator(
            strategies=[s1],
            method="equal",
            regime_tilts=False,
            target_vol=None,
            max_single_weight=0.35,
            max_sector_weight=0.50,
            soft_drawdown=0.08,
            hard_drawdown=0.16,
            min_drawdown_exposure=0.20,
        )
        res_ok = alloc.allocate(panel, current_drawdown=0.02)
        res_dd = alloc.allocate(panel, current_drawdown=0.12)  # midpoint -> 0.6x scale

        # Tech sector (A + B) capped at 0.50 before drawdown scale
        assert (res_ok.combined_weights["A"] + res_ok.combined_weights["B"]) <= 0.50 + 1e-9
        assert res_dd.combined_weights.sum() == pytest.approx(
            0.60 * res_ok.combined_weights.sum(), rel=1e-6
        )

    def test_turnover_deadband_trades_names_that_enter_or_leave_the_book(self):
        # Six names at a tenth each sit below a band of a fifth. The band saves
        # the trade of a held name whose weight barely moved; it does not keep
        # a name that joins the book out of it, nor a name that leaves it in.
        panel = _make_panel_with_benchmark(n_bars=80)

        def allocator(weights: dict[str, float], *, deadband: float) -> MultiStrategyAllocator:
            return MultiStrategyAllocator(
                strategies=[_StubStrategy("wide", "defensive", weights)],
                method="static",
                static_weights={"wide": 1.0},
                regime_tilts=False,
                target_vol=None,
                max_single_weight=0.50,
                max_sector_weight=None,
                turnover_deadband=deadband,
            )

        full = {sym: 0.10 for sym in "ABCDEF"}
        slim = {sym: 0.15 for sym in "CDEF"}
        empty_book = pd.Series(0.0, index=panel.symbols)

        opened = allocator(full, deadband=0.20).allocate(panel, current_weights=empty_book)
        opened_without_band = allocator(full, deadband=0.0).allocate(panel)
        pd.testing.assert_series_equal(
            opened.combined_weights, opened_without_band.combined_weights, atol=1e-12
        )

        closed = allocator(slim, deadband=0.20).allocate(
            panel, current_weights=opened.combined_weights
        )
        # A and B left the book and are closed. C to F stay where they are:
        # their move from 0.10 to 0.15 is a resize inside the band.
        assert closed.combined_weights.to_dict() == pytest.approx(
            {"A": 0.0, "B": 0.0, "C": 0.10, "D": 0.10, "E": 0.10, "F": 0.10}
        )


class TestMultiStrategyScheduleZeroLookahead:
    def test_end_to_end_four_strategy_schedule_is_point_in_time_invariant(self):
        panel = _make_panel_with_benchmark(n_bars=260, benchmark_trend="bull", seed=88)
        cutoff = panel.dates[210]
        truncated = panel.slice_until(cutoff)

        def _build_allocator() -> MultiStrategyAllocator:
            return MultiStrategyAllocator(
                strategies=[
                    CrossSectionalFactorStrategy(
                        factor_names=("momentum_6_1", "low_volatility_60d"),
                        top_k=3,
                        weighting="inv_vol",
                    ),
                    DualMomentumStrategy(lookbacks=(63, 126), top_k=3, target_vol=0.12),
                    MeanReversionStrategy(reversion_window=20, trend_window=120),
                    DefensiveRiskStrategy(cov_window=80, method="hrp", target_vol=0.10),
                ],
                method="risk_parity",
                regime_tilts=True,
                target_vol=0.12,
                max_single_weight=0.35,
                max_sector_weight=0.55,
            )

        full_sched = run_multi_strategy_schedule(
            _build_allocator(), panel, rebalance_freq="monthly"
        )
        trunc_sched = run_multi_strategy_schedule(
            _build_allocator(), truncated, rebalance_freq="monthly"
        )

        common = full_sched.combined_weights.index.intersection(trunc_sched.combined_weights.index)
        assert len(common) >= 4
        pd.testing.assert_frame_equal(
            full_sched.combined_weights.loc[common],
            trunc_sched.combined_weights.loc[common],
            atol=1e-12,
        )
        pd.testing.assert_frame_equal(
            full_sched.sleeve_weights_history.loc[common],
            trunc_sched.sleeve_weights_history.loc[common],
            atol=1e-12,
        )
        assert full_sched.sleeve_returns.shape[1] == 4


def test_schedule_states_the_scale_each_rebalances_overlays_put_on_the_sleeve_book():
    panel = _make_panel_with_benchmark()
    allocator = MultiStrategyAllocator(
        strategies=[
            CrossSectionalFactorStrategy(factor_names=("momentum_6_1",), top_k=3),
            DualMomentumStrategy(lookbacks=(63, 126), top_k=3, target_vol=0.12),
        ],
        method="risk_parity",
        regime_tilts=False,
        target_vol=0.12,
    )
    sched = run_multi_strategy_schedule(allocator, panel, rebalance_freq="monthly")
    scale = sched.overlay_scale_history

    assert scale.index.equals(sched.combined_weights.index)
    assert (scale.dropna() > 0).all() and (scale.dropna() <= 1 + 1e-9).all()
    # The last rebalance read on its own: the sleeve book before the overlays,
    # times the scale, is the book the overlays left.
    res = allocator.allocate(panel.slice_until(sched.combined_weights.index[-1]))
    pre_gross = float(res.sleeve_contributions.to_numpy().sum())
    assert pre_gross > 1e-9
    # A per-name cap can take more from one name than another, so the share is
    # read as the gross says it, to within a point.
    assert float(scale.iloc[-1]) * pre_gross == pytest.approx(
        float(res.combined_weights.sum()), abs=0.01
    )


def test_a_schedule_whose_overlays_change_nothing_states_a_scale_of_one():
    panel = _make_panel_with_benchmark()
    allocator = MultiStrategyAllocator(
        strategies=[CrossSectionalFactorStrategy(factor_names=("momentum_6_1",), top_k=3)],
        method="equal",
        regime_tilts=False,
        target_vol=None,
    )
    sched = run_multi_strategy_schedule(allocator, panel, rebalance_freq="monthly")

    assert (sched.overlay_scale_history.dropna() == 1.0).all()
