"""The rolling-window readings of a run's benchmark, beside the run's own."""

import numpy as np
import pandas as pd

from app.backtest.metrics import compute_metrics


def _equity(returns, start: str) -> pd.Series:
    values = 100_000.0 * np.cumprod(np.concatenate([[1.0], 1 + returns]))
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)))


def test_the_benchmark_is_read_on_its_own_curve() -> None:
    rng = np.random.default_rng(7)
    returns = rng.normal(0.0, 0.01, 300)
    equity = _equity(returns, "2024-01-02")
    benchmark = _equity(-returns, "2024-01-02")

    metrics = compute_metrics(equity, benchmark_equity=benchmark)

    run = metrics
    read = metrics["benchmark_rolling_windows"]
    assert run["rolling_windows_63"] == 301 - 63
    assert read["rolling_windows_63"] == 301 - 63
    # The two paths mirror each other, so the shares add to one up to a window
    # whose compounded return rounds to the other side of zero.
    windows = read["rolling_windows_63"]
    assert abs(read["rolling_positive_share_63"] + run["rolling_positive_share_63"] - 1) <= (
        1 / windows + 1e-6
    )
    # The sign of each window is flipped, so the benchmark's worst is the run's best.
    assert read["rolling_extremes"]["63"]["worst"] < 0 < run["rolling_extremes"]["63"]["best"]
    assert read["rolling_windows_252"] == 301 - 252


def test_a_run_without_a_benchmark_states_no_benchmark_windows() -> None:
    metrics = compute_metrics(_equity(np.full(80, 0.001), "2024-01-02"))

    assert metrics["benchmark_rolling_windows"] is None
    assert metrics["rolling_windows_63"] == 81 - 63


def test_a_benchmark_too_short_to_hold_a_window_states_none_for_it() -> None:
    run = _equity(np.full(100, 0.001), "2024-01-02")
    benchmark = pd.Series(
        100.0 * np.cumprod(np.concatenate([[1.0], 1 + np.full(9, -0.002)])),
        index=run.index[-10:],
    )

    read = compute_metrics(run, benchmark_equity=benchmark)["benchmark_rolling_windows"]

    assert read["rolling_windows_63"] is None
    assert read["rolling_extremes"]["63"] is None
