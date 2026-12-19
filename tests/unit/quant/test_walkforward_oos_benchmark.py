"""The benchmark path of a walk-forward's stitched out-of-sample curve."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketPanel
from app.quant.service import run_walkforward_on_panel
from tests.unit.quant.rules_api_support import synthetic_cn_panel


def _with_a_benchmark(panel: MarketPanel, seed: int = 5) -> MarketPanel:
    rng = np.random.default_rng(seed)
    path = pd.Series(
        100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, len(panel.dates)))), index=panel.dates
    )
    return dataclasses.replace(panel, benchmark_close=path)


def test_the_response_states_the_benchmark_path_of_the_out_of_sample_curve():
    bare = run_walkforward_on_panel(synthetic_cn_panel(), candidates=("dual_momentum",))

    assert bare["oos_benchmark_equity"] is None

    response = run_walkforward_on_panel(
        _with_a_benchmark(synthetic_cn_panel()), candidates=("dual_momentum",)
    )
    path = response["oos_benchmark_equity"]

    assert isinstance(path, list)
    assert len(path) == len(response["oos_equity"])
    # Dated on the stitched curve's bars and started at the run's initial cash, so
    # the two lines share an axis the way the backtest's equity chart shares them.
    assert [point["date"] for point in path] == [p["date"] for p in response["oos_equity"]]
    assert path[0]["equity"] == pytest.approx(response["oos_equity"][0]["equity"])
    ratios = [b["equity"] / a["equity"] for a, b in zip(path, path[1:], strict=False)]
    assert any(r != 1.0 for r in ratios)
