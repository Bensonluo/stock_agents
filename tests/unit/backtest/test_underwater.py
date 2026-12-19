"""The metrics state how long a run stayed below its own peak.

The largest drawdown says how deep a fall was, not how long the run sat under
water. Portfolio reports read the two apart (QuantStats, ``drawdown_details``:
an underwater episode runs from the first bar below the peak to the bar the
peak is regained, and one still open at the end runs to the last bar). Here an
episode is counted in bars, the bars the equity was strictly below its peak.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import compute_metrics


def _equity(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2025-01-02", periods=len(values)), name="equity")


class TestUnderwaterBars:
    def test_the_longest_stretch_below_the_peak_is_counted_in_bars(self):
        # 100, 99, 98, 99 (three under water), 100 (peak regained), 101 (peak),
        # 100, 100.5 (two under water), 102.
        equity = _equity([100, 99, 98, 99, 100, 101, 100, 100.5, 102])

        metrics = compute_metrics(equity)

        assert metrics["longest_underwater_bars"] == 3
        assert metrics["ending_underwater_bars"] == 0

    def test_a_run_that_ends_below_its_peak_states_the_still_open_stretch(self):
        equity = _equity([100, 101, 102, 101.5, 101.2])

        metrics = compute_metrics(equity)

        assert metrics["longest_underwater_bars"] == 2
        assert metrics["ending_underwater_bars"] == 2

    def test_a_run_that_never_falls_below_its_peak_reads_zero(self):
        metrics = compute_metrics(_equity([100, 100, 101, 101, 102]))

        assert metrics["longest_underwater_bars"] == 0
        assert metrics["ending_underwater_bars"] == 0

    def test_a_flat_peak_is_not_under_water(self):
        # Sitting at the peak is not below it; the stretch starts one bar later.
        metrics = compute_metrics(_equity([100, 100, 100, 99, 99]))

        assert metrics["longest_underwater_bars"] == 2
        assert metrics["ending_underwater_bars"] == 2

    def test_too_short_a_run_reads_nothing(self):
        assert compute_metrics(_equity([100])) == {}


class TestUlcerIndex:
    # Peter Martin's Ulcer Index: the root mean square of the drawdown over the
    # whole run, so a fall counts by its depth and by how long it lasted.
    def test_it_is_the_root_mean_square_of_the_drawdown_over_the_run(self):
        # Drawdowns: 0, 10 %, 0, 0. Mean of squares 0.0025, root 0.05.
        metrics = compute_metrics(_equity([100, 90, 100, 100]))

        assert metrics["ulcer_index"] == pytest.approx(0.05, abs=1e-9)

    def test_a_long_shallow_stretch_can_outweigh_a_short_deep_one(self):
        # Two bars 10 % down: mean square 0.02 / 4. One bar 15 % down: 0.0225 / 4.
        long_shallow = compute_metrics(_equity([100, 90, 90, 100]))["ulcer_index"]
        short_deep = compute_metrics(_equity([100, 85, 100, 100]))["ulcer_index"]

        assert long_shallow < short_deep
        assert long_shallow == pytest.approx(0.0707107, abs=1e-6)

    def test_a_short_run_is_read_the_same_way(self):
        # Two bars: drawdowns 0 and 10 %, root of 0.01 / 2.
        assert compute_metrics(_equity([100, 90]))["ulcer_index"] == pytest.approx(
            0.0707107, abs=1e-6
        )

    def test_a_run_that_never_falls_below_its_peak_reads_zero_and_no_martin_ratio(self):
        metrics = compute_metrics(_equity([100, 101, 102, 103]))

        assert metrics["ulcer_index"] == 0.0
        assert metrics["martin_ratio"] is None

    def test_the_martin_ratio_is_the_annualized_return_over_the_ulcer_index(self):
        metrics = compute_metrics(_equity([100, 90, 100, 110]))

        assert metrics["martin_ratio"] == pytest.approx(metrics["cagr"] / 0.05)


class TestRollingWindows:
    # A rolling return is the return over each window of n bars that starts on a
    # bar of the run; the share of windows that made money reads the run's
    # consistency across start dates.
    def test_each_window_of_a_monotonic_run_made_money(self):
        metrics = compute_metrics(_equity([100 + i for i in range(67)]))

        assert metrics["rolling_windows_63"] == 4
        assert metrics["rolling_positive_share_63"] == 1.0

    def test_no_window_of_a_run_that_fell_made_money(self):
        metrics = compute_metrics(_equity([100] * 61 + [90] * 6))

        assert metrics["rolling_windows_63"] == 4
        assert metrics["rolling_positive_share_63"] == 0.0

    def test_a_window_that_ends_where_it_started_is_not_money_made(self):
        metrics = compute_metrics(_equity([100] * 66))

        assert metrics["rolling_positive_share_63"] == 0.0

    def test_a_run_shorter_than_a_window_reads_nothing_for_it(self):
        metrics = compute_metrics(_equity([100 + i for i in range(252)]))

        assert metrics["rolling_windows_63"] == 189
        assert metrics["rolling_windows_252"] is None
        assert metrics["rolling_positive_share_252"] is None


def _published(returns: list[float]) -> float:
    """The expression from the paper on a stream: 1 + [1 - g3*SR + (g4-1)/4*SR^2] * (Z95/SR)^2."""
    values = np.asarray(returns, dtype=float)
    std = float(np.std(values, ddof=1))
    sr = float(np.mean(values) / std)
    centered = values - np.mean(values)
    skew = float(np.mean(centered**3) / std**3)
    kurt = float(np.mean(centered**4) / std**4)
    return 1 + (1 - skew * sr + (kurt - 1) / 4 * sr**2) * (1.6448536 / sr) ** 2


class TestMinTrackRecord:
    # The bars a Sharpe needs before it reads as above zero at a stated
    # confidence (Bailey & López de Prado's minimum track record length).
    @staticmethod
    def _metrics(returns: list[float]):
        equity = pd.Series(
            np.concatenate([[100.0], 100.0 * np.cumprod([1 + r for r in returns])]),
            index=pd.bdate_range("2024-01-01", periods=len(returns) + 1),
        )
        return compute_metrics(equity)

    def test_a_steady_stream_needs_about_the_published_number_of_bars(self):
        # Two-point stream: mean 0.001, std 0.01, no skew, raw kurtosis 3.
        metrics = self._metrics([0.011, -0.009] * 150)

        # 1 + [1 - 0 + (3 - 1) / 4 * 0.01] * (Z95 / 0.1)^2, the leading 1 included.
        expected = 1 + 1.005 * (1.6448536 / 0.1) ** 2
        assert metrics["min_track_record_bars"] == pytest.approx(expected, abs=0.6)
        assert metrics["track_record_bars"] == 300

    def test_a_stream_without_a_positive_sharpe_needs_no_length_it_can_reach(self):
        assert self._metrics([-0.001] * 40)["min_track_record_bars"] is None

    def test_a_stream_whose_sharpe_is_exactly_zero_states_nothing(self):
        assert self._metrics([0.01, -0.01] * 150)["min_track_record_bars"] is None

    def test_positive_skew_with_thin_tails_needs_fewer_bars_at_the_same_sharpe(self):
        steady = self._metrics([0.011, -0.009] * 150)
        # Two small losses and one larger gain: the mirror of the rare-loss
        # stream above (mean 0.001, std 0.01, positive skew, raw kurtosis
        # 1.5). Skew alone and kurtosis alone each move the need the other
        # way, so both terms have to be in the reading for this to hold.
        tilted = self._metrics([-0.006073, -0.006073, 0.015141] * 100)

        assert tilted["sharpe"] == pytest.approx(steady["sharpe"], rel=0.01)
        assert tilted["min_track_record_bars"] < steady["min_track_record_bars"] - 10
        assert tilted["min_track_record_bars"] == pytest.approx(
            _published([-0.006073, -0.006073, 0.015141] * 100), abs=0.05
        )

    def test_a_stream_too_short_to_read_shape_states_nothing(self):
        assert self._metrics([0.011, -0.009] * 9)["min_track_record_bars"] is None

    def test_a_higher_sharpe_needs_fewer_bars(self):
        weak = self._metrics([0.011, -0.009] * 150)["min_track_record_bars"]
        strong = self._metrics([0.031, 0.009] * 150)["min_track_record_bars"]

        assert strong < weak / 4

    def test_negative_skew_needs_more_bars(self):
        # Same mean and a similar spread; losses are rare and large.
        steady = self._metrics([0.011, -0.009] * 150)
        skewed = self._metrics([0.000395] * 194 + [-0.008] * 6)

        # Scaled to the same per-bar Sharpe, so only the shape differs
        # (negative skew, raw kurtosis above the two-point stream's 3).
        assert skewed["sharpe"] == pytest.approx(steady["sharpe"], rel=0.01)
        assert skewed["min_track_record_bars"] > steady["min_track_record_bars"] * 1.2
        # Exactly the published expression on this stream's own shape, where
        # the skew term and the kurtosis term each move it by tens of bars.
        assert skewed["min_track_record_bars"] == pytest.approx(
            _published([0.000395] * 194 + [-0.008] * 6), abs=0.05
        )
