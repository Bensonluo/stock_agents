"""Shared fixtures for the quant unit-test package."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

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


def _rules_client(panel: MarketPanel, tmp_path: Path) -> Iterator[Any]:
    """A client whose loader serves ``panel`` and whose ledger is a temp file.

    The app is imported here, not at module level, so that collecting a test
    that never asks for the client does not import it either.
    """
    from fastapi.testclient import TestClient

    from app.api.routes.quant import get_panel_loader, get_quant_ledger
    from app.main import app
    from app.quant.execution.ledger import QuantLedger

    async def _fake_loader(**kwargs: Any) -> tuple[MarketPanel, dict[str, Any]]:
        return panel, {
            "universe": kwargs.get("universe"),
            "loaded_symbols": list(panel.symbols),
            "failed_symbols": [],
            "market": panel.market,
            "bars": panel.n_bars,
            "benchmark": None,
        }

    app.dependency_overrides[get_quant_ledger] = lambda: QuantLedger(
        db_path=tmp_path / "api_oms.db"
    )
    app.dependency_overrides[get_panel_loader] = lambda: _fake_loader
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_quant_ledger, None)
        app.dependency_overrides.pop(get_panel_loader, None)


@pytest.fixture()
def rules_client(tmp_path: Path) -> Iterator[Any]:
    """A client over the CN panel of ``rules_api_support``; see :func:`_rules_client`."""
    from tests.unit.quant.rules_api_support import synthetic_cn_panel

    yield from _rules_client(synthetic_cn_panel(), tmp_path)


@pytest.fixture()
def walkforward_rules_client(tmp_path: Path) -> Iterator[Any]:
    """A client over the same panel, long enough for a walk-forward to trade out of sample.

    On the 280 bars of ``rules_api_support`` the first fold's out-of-sample
    window ends before either candidate's first trade (measured: the first
    returns of ``dual_momentum`` and ``mean_reversion`` fall on bars 260 and
    194), which would leave every rule indistinguishable from none.
    """
    from tests.unit.quant.rules_api_support import synthetic_cn_panel

    yield from _rules_client(synthetic_cn_panel(n_bars=420), tmp_path)
