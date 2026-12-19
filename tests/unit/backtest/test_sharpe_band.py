"""The bootstrap band of a run's Sharpe ratio (pyfolio's `calc_bootstrap`)."""

import numpy as np
import pandas as pd

from app.backtest.metrics import BOOTSTRAP_SAMPLES, _sharpe, _sharpe_band, compute_metrics


def test_a_run_shorter_than_twenty_bars_states_nothing() -> None:
    assert _sharpe_band(pd.Series([0.01, -0.02, 0.03])) is None


def test_a_run_whose_returns_never_move_states_nothing() -> None:
    assert _sharpe_band(pd.Series([0.0] * 60)) is None
    assert _sharpe_band(pd.Series([0.01] * 60)) is None


def test_the_band_brackets_the_run_sharpe_on_a_long_random_run() -> None:
    # A resample with replacement keeps the mean and the spread close to the
    # run's own, so nearly every resample reads a Sharpe near the run's.
    rng = np.random.default_rng(7)
    returns = pd.Series(rng.normal(0.0006, 0.01, 300))

    band = _sharpe_band(returns)

    assert band is not None
    assert band["samples"] == BOOTSTRAP_SAMPLES
    assert band["p5"] < band["median"] < band["p95"]
    assert band["p5"] < _sharpe(returns) < band["p95"]


def test_the_band_reads_the_same_on_every_call() -> None:
    rng = np.random.default_rng(3)
    returns = pd.Series(rng.normal(0.0002, 0.02, 120))

    assert _sharpe_band(returns) == _sharpe_band(returns)


def test_a_longer_run_reads_a_narrower_band() -> None:
    # Four times the bars, the same returns repeated: a resample of the longer
    # run draws on four times the draws, so its Sharpe wanders about half as far.
    rng = np.random.default_rng(5)
    base = pd.Series(rng.normal(0.0004, 0.01, 100))

    short = _sharpe_band(base)
    long = _sharpe_band(pd.concat([base] * 4, ignore_index=True))

    assert short is not None and long is not None
    assert (long["p95"] - long["p5"]) < 0.6 * (short["p95"] - short["p5"])


def test_compute_metrics_states_it() -> None:
    rng = np.random.default_rng(7)
    equity = (1.0 + pd.Series(rng.normal(0.0006, 0.01, 300))).cumprod()

    assert compute_metrics(equity)["sharpe_band"] is not None
    assert compute_metrics(pd.Series([1.0, 1.1]))["sharpe_band"] is None
