"""How a run moved with its benchmark: beta, alpha and up / down capture."""

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import compute_metrics

KEYS = ("beta", "alpha_annualized", "upside_capture", "downside_capture")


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

        assert [metrics[k] for k in KEYS] == [None] * 4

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

        assert [metrics[k] for k in KEYS] == [None] * 4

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
