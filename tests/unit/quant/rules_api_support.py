"""Shared stand-ins for the API tests that send the paper order rules.

``test_backtest_rules_api.py`` sends them to ``/api/quant/backtest`` and
``test_walkforward_rules_api.py`` to ``/api/quant/walkforward``. Both need the
same panel, twelve A-shares whose prices span 2 to 60 CNY so that at a small
book whole lots leave names out, and the same requests. The client that serves
the panel is the ``rules_client`` fixture in this package's ``conftest.py``.
No test here leaves the machine: the panel is built in memory.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel

UNIVERSE = "synthetic_twelve"
CASH = 100_000
# A book small enough that whole lots leave names of the panel out.
SMALL = 20_000
# The rules a paper account trades under; ``RebalanceConfig`` holds the same three.
PAPER_RULES = {
    "turnover_deadband": 0.005,
    "min_trade_notional": 500.0,
    "cash_buffer_pct": 0.01,
}


def synthetic_cn_panel(n_bars: int = 280, seed: int = 23) -> MarketPanel:
    """Twelve A-shares whose prices span 2 to 60 CNY, on business days."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_bars)
    symbols = [f"{index:06d}" for index in range(1, 13)]
    frames = {}
    for sym in symbols:
        close = rng.uniform(2.0, 60.0) * np.exp(np.cumsum(rng.normal(0.0, 0.006, n_bars)))
        open_px = close * (1.0 + rng.normal(0.0, 0.001, n_bars))
        frames[sym] = pd.DataFrame(
            {
                "open": open_px,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": np.full(n_bars, 5_000_000.0),
            },
            index=dates,
        )
    sectors = {sym: f"S{index // 3}" for index, sym in enumerate(symbols)}
    return MarketPanel.from_symbol_frames(frames, market="cn", sectors=sectors)
