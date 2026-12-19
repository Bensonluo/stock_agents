"""How a run moved with its benchmark: beta, alpha and up / down capture."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import compute_metrics

KEYS = (
    "beta",
    "alpha_annualized",
    "upside_capture",
    "downside_capture",
    "tracking_error",
    "information_ratio",
)


def _curve(returns: list[float], start: str = "2024-01-01") -> pd.Series:
    equity = np.concatenate([[100.0], 100.0 * np.cumprod([1 + r for r in returns])])
    return pd.Series(equity, index=pd.bdate_range(start, periods=len(equity)))


BENCH = [0.01, -0.01, 0.02, -0.02, 0.005, -0.005] * 20


class TestBenchmarkRelative:
    def test_a_run_that_levers_the_benchmark_states_its_beta_and_alpha(self):
        metrics = compute_metrics(
            _curve([0.002 + 1.5 * r for r in BENCH]), benchmark_equity=_curve(BENCH)
        )

        assert metrics["beta"] == pytest.approx(1.5, rel=0.01)
        assert metrics["alpha_annualized"] == pytest.approx(0.002 * 252, rel=0.02)
        assert metrics["benchmark_correlation"] == pytest.approx(1.0, abs=1e-6)

    def test_capture_states_how_much_of_each_benchmark_move_the_run_took(self):
        # The run doubles every benchmark bar, gain or loss.
        metrics = compute_metrics(_curve([2 * r for r in BENCH]), benchmark_equity=_curve(BENCH))

        assert metrics["upside_capture"] == pytest.approx(2.0, rel=0.01)
        assert metrics["downside_capture"] == pytest.approx(2.0, rel=0.01)

    def test_a_run_that_held_through_the_benchmark_losses_reads_zero_down_capture(self):
        bench = [0.01, -0.01] * 20
        run = [-0.002 if r > 0 else 0.0 for r in bench]
        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        # It sat out the benchmark's gains (0) and lost only when it gained.
        assert metrics["downside_capture"] == pytest.approx(0.0, abs=1e-9)
        assert metrics["upside_capture"] == pytest.approx(-0.2, abs=1e-6)
        assert metrics["beta"] < 0

    def test_without_a_benchmark_the_readings_state_nothing(self):
        metrics = compute_metrics(_curve(BENCH))

        assert [metrics[k] for k in KEYS] == [None] * len(KEYS)

    def test_the_readings_use_the_bars_the_two_curves_share(self):
        strategy = _curve([0.002 + 1.5 * r for r in BENCH])
        benchmark = _curve(BENCH, start="2024-01-01").iloc[40:]
        metrics = compute_metrics(strategy, benchmark_equity=benchmark)

        assert metrics["beta"] == pytest.approx(1.5, rel=0.02)

    def test_a_benchmark_without_a_gain_or_a_loss_states_no_capture_for_it(self):
        up_only = compute_metrics(_curve(BENCH[:40]), benchmark_equity=_curve([0.01] * 40))
        assert up_only["upside_capture"] is not None
        assert up_only["downside_capture"] is None
        assert up_only["beta"] is None

    def test_a_short_overlap_states_nothing(self):
        metrics = compute_metrics(_curve(BENCH), benchmark_equity=_curve(BENCH).iloc[:3])

        assert [metrics[k] for k in KEYS] == [None] * len(KEYS)

    def test_alpha_is_what_the_run_made_beyond_its_beta_times_a_drifting_benchmark(self):
        benchmark = [0.01, -0.004] * 30
        metrics = compute_metrics(
            _curve([0.001 + 1.5 * r for r in benchmark]), benchmark_equity=_curve(benchmark)
        )

        assert metrics["alpha_annualized"] == pytest.approx(0.001 * 252, rel=0.02)

    def test_a_flat_benchmark_bar_belongs_to_neither_capture(self):
        benchmark = [0.01, 0.0, -0.01] * 20
        run = [0.02, -0.003, -0.01] * 20
        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(benchmark))

        assert metrics["upside_capture"] == pytest.approx(2.0, abs=1e-6)
        assert metrics["downside_capture"] == pytest.approx(1.0, abs=1e-6)


class TestActiveRisk:
    def test_a_run_that_took_the_benchmark_bar_for_bar_has_the_benchmarks_own_volatility(self):
        # The run doubles every benchmark bar: its active return is the
        # benchmark's return on every bar.
        metrics = compute_metrics(_curve([2 * r for r in BENCH]), benchmark_equity=_curve(BENCH))

        expected = float(np.std(BENCH)) * np.sqrt(252)
        assert metrics["tracking_error"] == pytest.approx(expected, rel=1e-5)
        assert metrics["information_ratio"] == pytest.approx(
            float(np.mean(BENCH)) * 252 / expected, rel=1e-5
        )

    def test_the_information_ratio_counts_what_the_run_made_beyond_the_benchmark(self):
        metrics = compute_metrics(
            _curve([0.001 + r for r in BENCH]), benchmark_equity=_curve(BENCH)
        )

        active = np.array([0.001] * len(BENCH))
        assert metrics["tracking_error"] == pytest.approx(
            float(np.std(active)) * np.sqrt(252), abs=1e-6
        )
        # Active return with no active risk to stand it against: no ratio.
        assert metrics["information_ratio"] is None

    def test_a_run_that_matched_its_benchmark_bar_for_bar_has_no_active_risk(self):
        metrics = compute_metrics(_curve(BENCH), benchmark_equity=_curve(BENCH))

        assert metrics["tracking_error"] == 0.0
        assert metrics["information_ratio"] is None

    def test_without_enough_shared_bars_the_two_state_nothing(self):
        assert compute_metrics(_curve(BENCH))["tracking_error"] is None
        assert compute_metrics(_curve(BENCH))["information_ratio"] is None
        short = compute_metrics(_curve(BENCH), benchmark_equity=_curve(BENCH).iloc[:3])
        assert short["tracking_error"] is None and short["information_ratio"] is None


class TestCaptureRatioAndBattingAverage:
    def test_the_capture_ratio_is_the_upside_over_the_downside(self):
        # The run takes half of each benchmark gain and a quarter of each loss.
        bench = [0.01, -0.01] * 40
        run = [0.005 if r > 0 else -0.0025 for r in bench]

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        assert metrics["upside_capture"] == pytest.approx(0.5, rel=0.01)
        assert metrics["downside_capture"] == pytest.approx(0.25, rel=0.01)
        assert metrics["capture_ratio"] == pytest.approx(2.0, rel=0.02)

    def test_the_batting_average_counts_the_bars_the_run_beat_the_benchmark(self):
        bench = [0.01, -0.01, 0.01, -0.01] * 15
        run = [0.02, -0.005, -0.002, -0.02] * 15

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        # It beat the benchmark on the first two bars of each four and lost the rest.
        assert metrics["batting_average"] == pytest.approx(0.5, abs=1e-9)

    def test_a_bar_that_matched_the_benchmark_counts_as_not_beating_it(self):
        bench = [0.01, -0.01, 0.01, -0.01] * 15
        run = [0.02, -0.02, *[r for r in bench[2:]]]

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        # Only its first bar beat the benchmark; its second lost twice as much.
        assert metrics["batting_average"] == pytest.approx(1 / 60, abs=1e-6)

    def test_a_run_that_sat_out_the_benchmark_losses_states_no_capture_ratio(self):
        bench = [0.01, -0.01] * 40
        run = [0.002 if r > 0 else 0.0 for r in bench]

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        assert metrics["downside_capture"] == 0.0
        assert metrics["capture_ratio"] is None

    def test_without_a_benchmark_both_state_nothing(self):
        metrics = compute_metrics(_curve(BENCH))

        assert metrics["capture_ratio"] is None
        assert metrics["batting_average"] is None


class TestBenchmarkDrawdown:
    def test_the_deepest_falls_are_read_on_the_shared_bars(self):
        # One losing bar in the middle of a rising record, so each fall is one bar deep.
        bench = [0.01] * 20 + [-0.04] + [0.01] * 20
        run = [0.01] * 20 + [-0.02] + [0.01] * 20

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        assert metrics["benchmark_max_drawdown"] == pytest.approx(0.04, abs=1e-6)
        assert metrics["drawdown_reduction"] == pytest.approx(0.02, abs=1e-6)

    def test_a_run_that_fell_further_than_its_benchmark_states_a_negative_reduction(self):
        bench = [0.01] * 20 + [-0.01] + [0.01] * 20
        run = [0.01] * 20 + [-0.03] + [0.01] * 20

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        assert metrics["drawdown_reduction"] == pytest.approx(-0.02, abs=1e-6)

    def test_a_run_with_noise_against_its_benchmark_states_its_r_squared(self):
        rng = np.random.default_rng(3)
        bench = list(rng.normal(0.0, 0.01, 120))
        run = [r + float(rng.normal(0.0, 0.01)) for r in bench]

        metrics = compute_metrics(_curve(run), benchmark_equity=_curve(bench))

        assert 0.3 < metrics["benchmark_r_squared"] < 0.7
        assert metrics["benchmark_r_squared"] == pytest.approx(
            metrics["benchmark_correlation"] ** 2, abs=2e-6
        )

    def test_without_a_benchmark_the_three_state_nothing(self):
        metrics = compute_metrics(_curve(BENCH))

        assert metrics["benchmark_max_drawdown"] is None
        assert metrics["drawdown_reduction"] is None
        assert metrics["benchmark_r_squared"] is None
