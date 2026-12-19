"""A cross-sectional signal is computed on a bounded tail of the history.

Every factor in the library, the preprocessing, the combiners and the sizing read at
most the last ``FACTOR_TAIL_BARS`` bars, so a strategy asked for its weights on a slice
computes them on that tail instead of the whole slice. A backtest that re-asks on a
longer slice at every rebalance then costs the same per rebalance however far it has
come, instead of more with every bar. This file holds the tail to the whole history:
for every registered factor and both rolling combiners the last row is the same.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.factors.combiner import combine_factors
from app.quant.factors.library import DEFAULT_REGISTRY, compute_factors
from app.quant.strategies import cross_sectional as cs
from app.quant.strategies.base import tradable_candidates
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from tests.unit.quant.test_strategies import _make_multi_regime_panel

N_BARS = 700


@pytest.fixture(scope="module")
def panel():
    return _make_multi_regime_panel(n_bars=N_BARS, seed=20)


def _tail(panel):
    return panel.slice_range(start=panel.dates[-cs.FACTOR_TAIL_BARS], end=None)


def _same_last_row(whole: pd.DataFrame, tail: pd.DataFrame) -> bool:
    a = whole.iloc[-1].reindex(whole.columns).to_numpy(dtype=float)
    b = tail.iloc[-1].reindex(whole.columns).to_numpy(dtype=float)
    return bool(np.allclose(a, b, equal_nan=True, atol=1e-10, rtol=0.0))


def test_the_tail_is_longer_than_the_longest_lookback_in_the_library() -> None:
    # 12-month momentum with a one-month skip is the longest reach of a registered factor;
    # the rolling combiners look back 60 bars and need a horizon beyond.
    assert cs.FACTOR_TAIL_BARS >= 252 + 21 + 1
    assert cs.FACTOR_TAIL_BARS >= 60 + 10


@pytest.mark.parametrize("name", sorted(DEFAULT_REGISTRY.names()))
def test_every_registered_factor_scores_the_last_bar_alike_on_the_tail(panel, name) -> None:
    whole = compute_factors(panel, [name], preprocess=True, neutralize_sectors=False)[name]
    tail = compute_factors(_tail(panel), [name], preprocess=True, neutralize_sectors=False)[name]
    if whole.empty:
        assert tail.empty
        return
    assert _same_last_row(whole, tail), name


@pytest.mark.parametrize("name", sorted(DEFAULT_REGISTRY.names()))
def test_a_last_bar_only_run_preprocesses_that_bar_alone(panel, name) -> None:
    whole = compute_factors(
        panel,
        [name],
        preprocess=True,
        neutralize_sectors=bool(panel.sectors),
        last_bar_only=True,
    )[name]
    if whole.empty:
        return
    assert len(whole) == 1
    full = compute_factors(panel, [name], preprocess=True, neutralize_sectors=bool(panel.sectors))[
        name
    ]
    assert _same_last_row(full, whole), name


def test_a_plain_run_still_returns_every_bar(panel) -> None:
    for last_bar_only, rows in ((False, panel.n_bars), (True, 1)):
        frame = compute_factors(
            panel, ["momentum_6_1"], preprocess=True, last_bar_only=last_bar_only
        )["momentum_6_1"]
        assert len(frame) == rows
    # And the default is the whole history.
    assert len(compute_factors(panel, ["momentum_6_1"])["momentum_6_1"]) == panel.n_bars


def test_a_last_bar_only_run_is_taken_unless_the_combiner_needs_history(panel) -> None:
    seen: list[bool] = []
    real = cs.compute_factors

    def spy(work, names, **kwargs):
        seen.append(bool(kwargs.get("last_bar_only")))
        return real(work, names, **kwargs)

    cs.compute_factors = spy
    try:
        for method, expected in (("equal", True), ("static", True), ("rolling_ic", False)):
            strategy = CrossSectionalFactorStrategy(
                factor_names=("momentum_6_1",), combine_method=method, top_k=4
            )
            if method == "static":
                strategy.factor_weights = {"momentum_6_1": 1.0}
            strategy.generate_weights(panel)
            assert seen[-1] is expected, method
    finally:
        cs.compute_factors = real


def test_a_short_panel_is_taken_whole(panel) -> None:
    assert cs._factor_panel(panel.slice_range(start=panel.dates[-100], end=None)).n_bars == 100


def test_the_strategy_reads_the_tail_and_matches_the_whole_history(panel) -> None:
    strategy = CrossSectionalFactorStrategy(
        factor_names=("momentum_12_1", "low_volatility_60d", "trend_ma_ratio_20_60"),
        top_k=8,
        neutralize_sector=False,
    )
    for method in ("equal", "rolling_ic", "rolling_icir"):
        probed = CrossSectionalFactorStrategy(**{**strategy.__dict__, "combine_method": method})
        on_whole = probed.generate_weights(panel)
        on_tail = probed.generate_weights(_tail(panel))
        assert cs._factor_panel(panel).n_bars == cs.FACTOR_TAIL_BARS
        pd.testing.assert_series_equal(on_tail.target_weights, on_whole.target_weights)
        assert on_whole.as_of == on_tail.as_of


def test_the_combiners_last_row_matches_on_the_tail(panel) -> None:
    names = ["momentum_6_1", "low_volatility_60d"]
    for method in ("equal", "static", "orthogonalized_equal", "rolling_ic", "rolling_icir"):
        kwargs = {"static_weights": {n: 1.0 for n in names}} if method == "static" else {}
        whole = combine_factors(
            compute_factors(panel, names, preprocess=True, neutralize_sectors=False),
            method=method,
            panel=panel,
            **kwargs,
        )
        tail = combine_factors(
            compute_factors(_tail(panel), names, preprocess=True, neutralize_sectors=False),
            method=method,
            panel=_tail(panel),
            **kwargs,
        )
        assert _same_last_row(whole.score, tail.score), method


class TestTheLastBarsLimitLock:
    """``tradable_candidates`` reads one bar of the limit-lock mask; that bar alone is computed."""

    @pytest.fixture()
    def cn_panel(self):
        symbols = ["600001", "300002", "688003", "830004", "AAPL"]
        rng = np.random.default_rng(7)
        dates = pd.bdate_range("2024-01-02", periods=60)
        close = pd.DataFrame(
            10.0 * np.exp(np.cumsum(rng.normal(0, 0.02, (60, 5)), axis=0)),
            index=dates,
            columns=symbols,
        )
        open_ = close.shift(1).fillna(close) * 1.0005
        high = (
            pd.DataFrame(
                np.maximum(open_.to_numpy(), close.to_numpy()), index=dates, columns=symbols
            )
            * 1.001
        )
        low = (
            pd.DataFrame(
                np.minimum(open_.to_numpy(), close.to_numpy()), index=dates, columns=symbols
            )
            * 0.999
        )
        # One name locked limit-up on the last bar, one locked limit-down.
        open_.iloc[-1, 0] = close.iloc[-2, 0] * 1.10
        low.iloc[-1, 0] = open_.iloc[-1, 0]
        close.iloc[-1, 0] = open_.iloc[-1, 0]
        open_.iloc[-1, 1] = close.iloc[-2, 1] * 0.80
        high.iloc[-1, 1] = open_.iloc[-1, 1]
        close.iloc[-1, 1] = open_.iloc[-1, 1]
        volume = pd.DataFrame(1e6, index=dates, columns=symbols)
        return MarketPanel(open=open_, high=high, low=low, close=close, volume=volume, market="cn")

    def test_the_last_bar_alone_is_the_last_bar_of_the_whole_mask(self, cn_panel) -> None:
        whole_up = cn_panel.limit_up_mask()
        whole_down = cn_panel.limit_down_mask()
        assert whole_up.iloc[-1]["600001"] and not whole_up.iloc[-1]["300002"]
        assert whole_down.iloc[-1]["300002"]

        last_up = cn_panel.limit_up_mask(last_bar=True)
        last_down = cn_panel.limit_down_mask(last_bar=True)
        assert len(last_up) == 1 and len(last_down) == 1
        pd.testing.assert_series_equal(last_up.iloc[0], whole_up.iloc[-1], check_names=False)
        pd.testing.assert_series_equal(last_down.iloc[0], whole_down.iloc[-1], check_names=False)

    def test_a_suspended_bar_before_the_last_one_still_uses_the_last_close_before_it(
        self, cn_panel
    ) -> None:
        cn_panel.close.iloc[-2, 2] = np.nan
        cn_panel.close.iloc[-3, 2] = 11.0
        cn_panel.open.iloc[-1, 2] = 11.0 * 1.20
        cn_panel.low.iloc[-1, 2] = cn_panel.open.iloc[-1, 2]
        cn_panel.close.iloc[-1, 2] = cn_panel.open.iloc[-1, 2]

        assert cn_panel.limit_up_mask(last_bar=True).iloc[0]["688003"]
        assert cn_panel.limit_up_mask().iloc[-1]["688003"]

    def test_one_bar_alone_has_no_previous_close_and_locks_nothing(self, cn_panel) -> None:
        one = cn_panel.slice_range(start=cn_panel.dates[-1], end=None)
        assert not one.limit_up_mask(last_bar=True).any().any()

    def test_the_tradable_names_are_unchanged(self, cn_panel) -> None:
        expected = [s for s in cn_panel.symbols if not cn_panel.limit_up_mask().iloc[-1][s]]
        assert tradable_candidates(cn_panel) == expected
