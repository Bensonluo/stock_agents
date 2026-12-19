"""Identify the exact loaded panel used for a walk-forward result.

This is an input fingerprint, not a data archive or a promise of reproducibility.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel

MAX_COVERAGE_SYMBOLS = 1000


def close_coverage(panel: MarketPanel) -> dict:
    """Describe finite positive closes on the aligned panel's dates.

    The shared index is the union of loaded histories, not an exchange calendar.
    Missing closes have many possible causes and do not identify suspensions.
    """
    values = panel.close.to_numpy(dtype=float)
    valid = np.isfinite(values) & (values > 0)
    missing = ~np.isfinite(values)
    nonpositive = np.isfinite(values) & (values <= 0)
    entries = []
    for i, symbol in enumerate(panel.symbols):
        positions = np.flatnonzero(valid[:, i])
        entries.append({
            "symbol": symbol,
            "panel_dates": panel.n_bars,
            "valid_closes": int(valid[:, i].sum()),
            "missing_or_nonfinite_closes": int(missing[:, i].sum()),
            "nonpositive_closes": int(nonpositive[:, i].sum()),
            "first_valid_close_date": (
                panel.dates[positions[0]].strftime("%Y-%m-%d") if len(positions) else None
            ),
            "last_valid_close_date": (
                panel.dates[positions[-1]].strftime("%Y-%m-%d") if len(positions) else None
            ),
        })
    entries.sort(
        key=lambda item: (
            -(item["missing_or_nonfinite_closes"] + item["nonpositive_closes"]),
            item["symbol"],
        )
    )
    return {
        "denominator": "aligned_panel_dates",
        "panel_dates": panel.n_bars,
        "symbols_total": len(entries),
        "symbols_returned": min(len(entries), MAX_COVERAGE_SYMBOLS),
        "symbols_omitted": max(0, len(entries) - MAX_COVERAGE_SYMBOLS),
        "ranking": "most_missing_or_invalid_first_then_symbol",
        "rows": entries[:MAX_COVERAGE_SYMBOLS],
        "caveat": (
            "The denominator is the union of loaded panel dates, not the exchange calendar. "
            "Finite positive closes are available observations; missing or invalid closes "
            "do not identify listings, delistings, or suspensions. Failed symbols absent "
            "from the panel are reported separately by data_meta."
        ),
    }


def panel_fingerprint(panel: MarketPanel) -> str:
    """Fingerprint all aligned market, benchmark, fundamental, and sector inputs."""
    digest = hashlib.sha256()

    def put(payload: bytes) -> None:
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)

    def matrix(name: str, value: pd.DataFrame | pd.Series | None) -> None:
        put(name.encode())
        if value is None:
            put(b"absent")
            return
        put(b"present")
        array = np.array(value.to_numpy(), dtype="<f8", order="C", copy=True)
        array[np.isnan(array)] = np.nan
        put(array.tobytes())

    put(b"stock-agents-walkforward-panel-v1")
    for value in (
        panel.market,
        json.dumps(list(panel.symbols), ensure_ascii=False, separators=(",", ":")),
        json.dumps([date.isoformat() for date in panel.dates], separators=(",", ":")),
        json.dumps(panel.sectors, sort_keys=True, ensure_ascii=False, separators=(",", ":")),
    ):
        put(value.encode("utf-8"))
    for name in ("open", "high", "low", "close", "volume", "amount", "market_caps"):
        matrix(name, getattr(panel, name))
    matrix("benchmark_close", panel.benchmark_close)
    for name, values in sorted(panel.fundamentals.items()):
        matrix("fundamentals:" + name, values)
    return digest.hexdigest()
