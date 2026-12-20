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
MAX_COVERAGE_EVENTS = 5000


def field_coverage(panel: MarketPanel) -> dict:
    """Record bounded invalid cells on the loaded, aligned panel only.

    Coverage describes usability, not why a value is unavailable. For amount
    and volume zero is valid; for prices and market caps it is not. Fundamental
    values may be negative or zero. Unprovided optional fields remain absent.
    """
    specs = [(name, getattr(panel, name), "positive") for name in ("open", "high", "low", "close")]
    specs += [("volume", panel.volume, "nonnegative")]
    specs += [("amount", panel.amount, "nonnegative"), ("market_caps", panel.market_caps, "positive")]
    specs += [("benchmark_close", panel.benchmark_close.to_frame("benchmark") if panel.benchmark_close is not None else None, "positive")]
    specs += [("fundamentals:" + name, frame, "finite") for name, frame in sorted(panel.fundamentals.items())]
    fields = []
    events = []
    total = 0
    for name, frame, rule in specs:
        if frame is None:
            fields.append({"field": name, "status": "not_provided", "invalid_cells": None})
            continue
        values = frame.to_numpy(dtype=float)
        finite = np.isfinite(values)
        invalid = ~finite
        if rule == "positive":
            invalid = invalid | (finite & (values <= 0))
        elif rule == "nonnegative":
            invalid = invalid | (finite & (values < 0))
        count = int(invalid.sum())
        total += count
        fields.append({"field": name, "status": "available", "rule": rule, "invalid_cells": count})
        remaining = MAX_COVERAGE_EVENTS - len(events)
        if remaining > 0 and count:
            for row in range(panel.n_bars):
                for col in np.flatnonzero(invalid[row])[:remaining]:
                    events.append({
                        "field": name,
                        "date": panel.dates[row].strftime("%Y-%m-%d"),
                        "symbol": str(frame.columns[col]),
                        "reason": "nonfinite" if not finite[row, col] else "outside_rule",
                    })
                    remaining -= 1
                if remaining == 0:
                    break
    return {
        "denominator": "aligned_panel_dates_and_loaded_symbols",
        "panel_dates": panel.n_bars,
        "symbols": panel.n_symbols,
        "fields": fields,
        "invalid_cells": total,
        "events_returned": len(events),
        "events_omitted": total - len(events),
        "event_order": "field_then_date_then_panel_symbol_order",
        "events": events,
        "caveat": "Aligned dates are the union of loaded histories, not an exchange calendar; invalid cells do not identify suspensions or listing dates. Finite values do not prove point-in-time correctness.",
    }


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


def panel_fingerprint(panel: MarketPanel, version: str = "v2") -> str:
    """Fingerprint the loaded inputs, retaining the legacy v1 definition."""
    if version not in ("v1", "v2"):
        raise ValueError("fingerprint_version_unsupported")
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

    put(f"stock-agents-walkforward-panel-{version}".encode())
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
    if version == "v2":
        series = panel.benchmark_unaligned_close
        put(json.dumps([d.isoformat() for d in series.index] if series is not None else None).encode())
        matrix("benchmark_unaligned_close", series)
    for name, values in sorted(panel.fundamentals.items()):
        matrix("fundamentals:" + name, values)
    return digest.hexdigest()
