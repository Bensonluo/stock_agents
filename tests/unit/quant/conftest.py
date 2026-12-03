"""Shared fixtures for the quant unit-test package."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd
import pytest

from app.quant.data.panel import MarketKind, MarketPanel

SYMBOLS: tuple[str, ...] = ("AAPL", "MSFT", "NVDA", "JPM", "UNH", "XOM", "PG", "XLU")
SECTORS: dict[str, str] = {
    "AAPL": "Tech",
    "MSFT": "Tech",
    "NVDA": "Tech",
    "JPM": "Finance",
    "UNH": "Health",
    "XOM": "Energy",
    "PG": "Staples",
    "XLU": "Utilities",
}


def synthetic_panel(
    *,
    end: str,
    n_bars: int = 280,
    seed: int = 314,
    market: MarketKind = "us",
    last_open_ratio: float | None = None,
) -> MarketPanel:
    """Deterministic OHLCV panel on business days that ends exactly on ``end``.

    ``last_open_ratio`` scales only the final bar's open, so tests can tell an
    execution at the open apart from a valuation at the close.
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=end, periods=n_bars)
    frames: dict[str, pd.DataFrame] = {}
    for idx, sym in enumerate(SYMBOLS):
        r = rng.normal(0.0006 - 0.0001 * idx, 0.011 + 0.002 * idx, size=n_bars)
        c = 100.0 * np.exp(np.cumsum(r))
        open_px = c * (1.0 + rng.normal(0.0, 0.001, size=n_bars))
        if last_open_ratio is not None:
            open_px[-1] = c[-1] * last_open_ratio
        frames[sym] = pd.DataFrame(
            {
                "open": open_px,
                "high": c * 1.01,
                "low": c * 0.99,
                "close": c,
                "volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )
    bm = pd.Series(4500.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, size=n_bars))), index=dates)
    return MarketPanel.from_symbol_frames(frames, market=market, sectors=SECTORS, benchmark=bm)


@pytest.fixture()
def make_panel() -> Callable[..., MarketPanel]:
    """Factory for synthetic panels; see :func:`synthetic_panel` for the keyword arguments."""
    return synthetic_panel
