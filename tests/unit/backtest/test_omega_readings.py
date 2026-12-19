"""The Omega curve of one curve, stated for the surfaces that read a run's curve directly."""

import numpy as np
import pandas as pd

from app.backtest.metrics import compute_metrics, omega_readings


def _curve(seed: int, bars: int = 120) -> pd.Series:
    returns = np.random.default_rng(seed).normal(0.0004, 0.012, bars)
    return pd.Series(100_000.0 * np.cumprod(np.concatenate([[1.0], 1 + returns])))


def test_the_run_curve_matches_what_compute_metrics_states() -> None:
    equity = _curve(3)

    reading = omega_readings(equity)

    assert set(reading) == {"omega_curve"}
    curve = reading["omega_curve"]
    assert curve["run"] == compute_metrics(equity)["omega_curve"]["run"]
    assert curve["run"][0][0] == 0
    assert curve["benchmark"] is None


def test_the_benchmark_curve_is_stated_when_one_is_given() -> None:
    equity, benchmark = _curve(3), _curve(7)

    curve = omega_readings(equity, benchmark)["omega_curve"]

    assert (
        curve["benchmark"]
        == compute_metrics(equity, benchmark_equity=benchmark)["omega_curve"]["benchmark"]
    )
    assert curve["benchmark"][0][0] == 0
    assert curve["run"] == compute_metrics(equity)["omega_curve"]["run"]


def test_a_curve_without_a_whole_return_states_none() -> None:
    assert omega_readings(pd.Series([100_000.0, np.nan])) == {"omega_curve": None}
