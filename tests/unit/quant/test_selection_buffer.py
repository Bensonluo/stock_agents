"""The selection buffer of the cross-sectional strategy: a held name stays while it ranks
inside a band below the cut.

A top-k selection taken fresh at every rebalance sells a name that slips one place
past the cut and buys the one that took its place, and the reverse a month later. Index
methodologies (Schwab's U.S. Dividend Equity 100, among others) keep a current
constituent while its rank stays within a band; a ranked portfolio does the same with
a rank buffer. The rule: a name held stays while it ranks within ``k * (1 + buffer)``;
the places left are filled from the top by names not held. Nothing held, or a buffer
of zero, is the plain top-k, so a run that does not name a buffer gets the run it had.
"""

from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from app.quant.data.panel import MarketPanel
from app.quant.service import (
    _candidate_factory,
    build_allocator,
    build_strategy,
    compute_live_target_weights,
    run_backtest_on_panel,
    split_candidate_key,
    strategies_require_fundamentals,
)
from app.quant.strategies.allocator import MultiStrategyAllocator, run_multi_strategy_schedule
from app.quant.strategies.base import StrategySignal
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy, select_with_buffer
from tests.unit.quant.test_strategies import _make_multi_regime_panel


def _ranked(scores: dict[str, float]) -> pd.Series:
    """A composite score per name, in the order the strategy sorts them."""
    return pd.Series(scores).sort_values(ascending=False)


_EIGHT = _ranked({f"S{i}": float(8 - i) for i in range(8)})  # S0 best ... S7 worst


class TestSelectWithBuffer:
    def test_without_a_buffer_it_is_the_plain_top_k(self) -> None:
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 4, {"S5", "S6"}, 0.0)
        assert list(selected.index) == ["S0", "S1", "S2", "S3"]
        assert kept_by_buffer == 0

    def test_nothing_held_is_the_plain_top_k(self) -> None:
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 4, set(), 0.5)
        assert list(selected.index) == ["S0", "S1", "S2", "S3"]
        assert kept_by_buffer == 0

    def test_a_held_name_inside_the_band_keeps_its_place(self) -> None:
        # S5 is held and ranks sixth: inside the band of a top-4 with a 50 % buffer (six places).
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 4, {"S5"}, 0.5)
        assert list(selected.index) == ["S0", "S1", "S2", "S5"]
        assert kept_by_buffer == 1

    def test_a_held_name_past_the_band_makes_room_for_the_next_best(self) -> None:
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 4, {"S7"}, 0.5)
        assert list(selected.index) == ["S0", "S1", "S2", "S3"]
        assert kept_by_buffer == 0

    def test_a_held_name_ranked_inside_the_top_k_is_not_counted(self) -> None:
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 4, {"S2", "S5"}, 0.5)
        assert list(selected.index) == ["S0", "S1", "S2", "S5"]
        assert kept_by_buffer == 1

    def test_more_held_names_inside_the_band_than_places_keeps_the_best_of_them(self) -> None:
        # Five of the top six are held: the place that is free goes to the one held name
        # that ranks best, and S4, held and inside the band, is the one left out.
        selected, kept_by_buffer = select_with_buffer(
            _EIGHT, 4, {"S0", "S2", "S3", "S4", "S5"}, 0.5
        )
        assert list(selected.index) == ["S0", "S2", "S3", "S4"]
        assert kept_by_buffer == 1  # S4 only

    def test_fewer_names_than_the_cut_selects_everyone_scored(self) -> None:
        selected, kept_by_buffer = select_with_buffer(_EIGHT, 12, {"S7"}, 0.5)
        assert list(selected.index) == list(_EIGHT.index)
        assert kept_by_buffer == 0

    def test_the_band_is_whole_places_and_never_below_the_cut(self) -> None:
        # k = 5 with a 20 % buffer is a band of six places: S5, held, stays; S6 does not.
        assert list(select_with_buffer(_EIGHT, 5, {"S5"}, 0.2)[0].index) == [
            "S0",
            "S1",
            "S2",
            "S3",
            "S5",
        ]
        assert list(select_with_buffer(_EIGHT, 5, {"S6"}, 0.2)[0].index) == [
            "S0",
            "S1",
            "S2",
            "S3",
            "S4",
        ]

    def test_a_buffer_of_one_doubles_the_band_and_no_further(self) -> None:
        selected, _ = select_with_buffer(_EIGHT, 2, {"S3"}, 1.0)
        assert list(selected.index) == ["S0", "S3"]  # the band is four places, S3 is fourth
        selected, _ = select_with_buffer(_EIGHT, 2, {"S5"}, 1.0)
        assert list(selected.index) == ["S0", "S1"]  # S5 is fifth: past the band

    def test_the_selection_keeps_the_score_order_and_the_scores(self) -> None:
        selected, _ = select_with_buffer(_EIGHT, 4, {"S5"}, 0.5)
        assert list(selected.values) == sorted(selected.values, reverse=True)
        assert selected["S5"] == 3.0

    @pytest.mark.parametrize("buffer", [-0.1, float("nan")])
    def test_a_buffer_that_is_not_a_share_of_the_cut_is_refused(self, buffer: float) -> None:
        with pytest.raises(ValueError, match="selection_buffer"):
            select_with_buffer(_EIGHT, 4, {"S5"}, buffer)


class TestTheStrategy:
    def _panel(self) -> MarketPanel:
        return _make_multi_regime_panel(n_bars=220, seed=10)

    def _strategy(self, **overrides) -> CrossSectionalFactorStrategy:
        settings = {
            "factor_names": ("momentum_6_1", "trend_ma_ratio_20_60"),
            "top_k": 4,
            "weighting": "equal",
            "max_weight": 0.35,
            "max_sector_weight": 1.0,
            "neutralize_sector": False,
        }
        return CrossSectionalFactorStrategy(**{**settings, **overrides})

    def _held(self, panel: MarketPanel, names: set[str]) -> pd.Series:
        held = pd.Series(0.0, index=list(panel.symbols))
        held[list(names)] = 0.25
        return held

    def test_the_default_names_no_buffer_and_states_none(self) -> None:
        signal = self._strategy().generate_weights(self._panel())
        assert self._strategy().selection_buffer == 0.0
        assert "selection_buffer" not in signal.metadata

    def test_a_buffer_of_zero_changes_nothing_even_when_names_are_held(self) -> None:
        panel = self._panel()
        plain = self._strategy().generate_weights(panel).target_weights
        held = {sym for sym in panel.symbols if plain[sym] <= 0}

        buffered = (
            self._strategy(selection_buffer=0.0)
            .generate_weights(panel, current_weights=self._held(panel, held))
            .target_weights
        )

        pd.testing.assert_series_equal(buffered, plain)

    def test_a_held_name_past_the_cut_is_kept_and_the_move_is_stated(self) -> None:
        panel = self._panel()
        plain = self._strategy().generate_weights(panel).target_weights
        scores = self._strategy().generate_weights(panel).scores
        ranked = scores.dropna().sort_values(ascending=False)
        assert len(ranked) >= 5
        fifth = ranked.index[4]
        assert plain[fifth] <= 0  # S-rank five is out of a plain top-4

        signal = self._strategy(selection_buffer=0.5).generate_weights(
            panel, current_weights=self._held(panel, {fifth})
        )

        assert signal.target_weights[fifth] > 0
        assert signal.metadata["selection_buffer"] == 0.5
        assert signal.metadata["selection_band"] == 6  # ceil(4 * 1.5)
        assert signal.metadata["held_by_buffer"] == 1
        assert "rank" in signal.metadata["selection_buffer_rule"]

    def test_with_a_buffer_and_nothing_held_the_selection_is_the_plain_one(self) -> None:
        panel = self._panel()
        plain = self._strategy().generate_weights(panel).target_weights
        signal = self._strategy(selection_buffer=0.5).generate_weights(panel, current_weights=None)
        pd.testing.assert_series_equal(signal.target_weights, plain)
        assert signal.metadata["held_by_buffer"] == 0

    def test_a_buffer_outside_zero_to_one_is_refused(self) -> None:
        with pytest.raises(ValueError, match="selection_buffer"):
            self._strategy(selection_buffer=1.5)


class TestThePlumbing:
    """The buffer as a backtest request names it: built into the cross-sectional sleeves only."""

    def _panel(self) -> MarketPanel:
        return _make_multi_regime_panel(n_bars=320, seed=11)

    def _run(self, **overrides) -> dict:
        settings = {
            "strategy_ids": ["cross_sectional"],
            "allocation_method": "static",
            "regime_tilts": False,
            "target_vol": None,
        }
        return run_backtest_on_panel(self._panel(), **{**settings, **overrides})

    def test_the_builders_keep_the_default_off(self) -> None:
        assert build_strategy("cross_sectional").selection_buffer == 0.0
        assert build_allocator(["cross_sectional"]).strategies[0].selection_buffer == 0.0

    def test_the_buffer_reaches_the_cross_sectional_sleeves_and_no_other(self) -> None:
        allocator = build_allocator(
            ["cross_sectional", "dual_momentum", "mean_reversion"],
            selection_buffer=0.3,
        )
        buffers = [getattr(s, "selection_buffer", None) for s in allocator.strategies]
        assert buffers == [0.3, None, None]
        for name in ("fundamental_value_quality", "quality_value_momentum"):
            assert build_strategy(name, selection_buffer=0.3).selection_buffer == 0.3

    def test_an_invalid_buffer_is_refused_by_the_builder(self) -> None:
        with pytest.raises(ValueError, match="selection_buffer"):
            build_allocator(["cross_sectional"], selection_buffer=1.2)

    def test_a_request_without_a_buffer_gets_the_run_it_had(self) -> None:
        plain = self._run()
        explicit = self._run(selection_buffer=0.0)
        assert "selection_buffer" not in plain
        assert explicit["equity_curve"] == plain["equity_curve"]
        assert explicit["metrics"] == plain["metrics"]

    def test_a_buffered_run_changes_the_book_and_states_the_rule_source(self) -> None:
        plain = self._run()
        buffered = self._run(selection_buffer=0.5, rebalance_freq="weekly")
        assert buffered["selection_buffer"] == {
            "buffer": 0.5,
            "strategies": ["cross_sectional"],
        }
        assert plain["latest_weights"] != buffered["latest_weights"]

    def test_a_buffer_on_a_book_without_a_cross_sectional_sleeve_states_nothing(self) -> None:
        result = self._run(strategy_ids=["dual_momentum"], selection_buffer=0.5)
        assert "selection_buffer" not in result

    def test_the_request_model_bounds_the_buffer(self) -> None:
        from app.api.routes.quant import QuantBacktestRequest

        with pytest.raises(ValidationError):
            QuantBacktestRequest(symbols=["A"], selection_buffer=1.5)
        with pytest.raises(ValidationError):
            QuantBacktestRequest(symbols=["A"], selection_buffer=-0.1)
        assert QuantBacktestRequest(symbols=["A"]).selection_buffer == 0.0


class _Recorder:
    """A strategy stub that notes the weights it was handed and holds one fixed name."""

    selection_buffer = 0.3
    family = "cross_sectional"

    def __init__(self, name: str, holds: str) -> None:
        self.name = name
        self.holds = holds
        self.handed: list[pd.Series] = []

    def generate_weights(self, panel, *, current_weights=None):
        self.handed.append(None if current_weights is None else current_weights.copy())
        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=pd.Series(1.0, index=[self.holds]),
            scores=pd.Series(dtype=float),
            metadata={"status": "ok"},
        )


class TestASleeveReadsItsOwnBook:
    def test_a_buffered_sleeve_is_held_to_what_it_held_not_to_the_combined_book(self) -> None:
        panel = _make_multi_regime_panel(n_bars=120, seed=12)
        symbols = list(panel.symbols)
        buffered, other = _Recorder("buffered", symbols[0]), _Recorder("other", symbols[1])
        allocator = MultiStrategyAllocator(
            strategies=[buffered, other],
            method="static",
            static_weights={"buffered": 0.5, "other": 0.5},
        )

        run_multi_strategy_schedule(allocator, panel, rebalance_freq="biweekly")

        assert len(buffered.handed) >= 3
        second = buffered.handed[1].reindex(symbols).fillna(0.0)
        assert second[symbols[0]] > 0  # its own name
        assert second[symbols[1]] == 0.0  # the other sleeve's name is not held by it
        # A sleeve without a buffer still reads the combined book.
        assert other.handed[1].reindex(symbols).fillna(0.0)[symbols[1]] > 0


class TestWalkForwardCandidates:
    """A walk-forward candidate may name its buffer: ``cross_sectional@buffer=0.5``."""

    @pytest.mark.parametrize(
        "key, buffer",
        [
            ("cross_sectional", 0.0),
            ("cross_sectional@buffer=0.5", 0.5),
            (" CROSS_SECTIONAL@BUFFER=0.25 ", 0.25),
        ],
    )
    def test_a_candidate_may_name_a_buffer(self, key, buffer) -> None:
        assert _candidate_factory(key)().selection_buffer == buffer

    def test_a_buffered_candidate_builds_its_sleeves_with_the_buffer(self) -> None:
        allocator = _candidate_factory("multi_fundamental_risk_parity@buffer=0.5")()
        buffers = [getattr(s, "selection_buffer", None) for s in allocator.strategies]
        assert buffers == [0.5, 0.5, None, None]  # cross-sectional sleeves only
        plain = _candidate_factory("cross_sectional")()
        assert plain.selection_buffer == 0.0

    @pytest.mark.parametrize(
        "key, match",
        [
            ("cross_sectional@buffer=1.5", "selection_buffer"),
            ("cross_sectional@buffer=abc", "selection_buffer"),
            ("cross_sectional@buffer=nan", "selection_buffer"),
            ("cross_sectional@deadband=0.5", "buffer"),
        ],
    )
    def test_a_suffix_that_is_not_a_buffer_in_bounds_is_refused(self, key, match) -> None:
        with pytest.raises(ValueError, match=match):
            _candidate_factory(key)

    def test_the_key_is_split_at_the_suffix_and_nothing_else_is_read(self) -> None:
        assert split_candidate_key(" CROSS_SECTIONAL@BUFFER=0.25 ") == ("cross_sectional", 0.25)
        assert split_candidate_key("multi_hrp") == ("multi_hrp", None)
        with pytest.raises(ValueError, match="selection_buffer"):
            split_candidate_key("cross_sectional@buffer=nan")

    def test_an_unknown_strategy_with_a_buffer_keeps_its_own_error(self) -> None:
        with pytest.raises(ValueError, match="Unknown strategy"):
            _candidate_factory("nope@buffer=0.5")

    def test_a_buffered_candidate_still_asks_for_what_its_base_needs(self) -> None:
        assert strategies_require_fundamentals(["fundamental_value_quality@buffer=0.5"])
        assert not strategies_require_fundamentals(["cross_sectional@buffer=0.5"])
        assert strategies_require_fundamentals(["multi_fundamental_risk_parity@buffer=0.5"])


class TestLiveTargetBuffer:
    """The paper desk's live target takes the buffer the backtest does.

    The live target is the last row of the schedule the backtest runs, so the
    band is measured against the names each sleeve held in that schedule, as in
    a backtest. A mandate that names no buffer gets the target it had.
    """

    @staticmethod
    def _target(**kwargs):
        panel = _make_multi_regime_panel(n_bars=320, seed=13)
        weights, _prices, _adv, _vols, meta = compute_live_target_weights(
            panel,
            strategy_ids=["cross_sectional"],
            rebalance_freq="weekly",
            **kwargs,
        )
        return weights, meta

    def test_a_live_target_without_a_buffer_is_the_plain_top_k_target(self):
        weights, meta = self._target()
        plain, plain_meta = self._target(selection_buffer=0.0)

        assert weights == plain
        assert "selection_buffer" not in meta
        assert plain_meta == meta

    def test_the_live_target_takes_the_buffer_and_states_it(self):
        plain, _ = self._target()
        buffered, meta = self._target(selection_buffer=0.5)

        assert meta["selection_buffer"] == {
            "buffer": 0.5,
            "strategies": ["cross_sectional"],
        }
        assert sum(buffered.values()) > 0
        assert set(buffered) <= {"S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"}

    def test_a_live_target_refuses_a_buffer_outside_0_to_1(self):
        for buffer in (-0.1, 1.5):
            with pytest.raises(ValueError, match="selection_buffer"):
                self._target(selection_buffer=buffer)
