"""Bounded, opt-in export of one run's loaded inputs; never writes to disk."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from datetime import UTC, datetime

import numpy as np

from app.quant.data.panel import MarketPanel

MAX_RAW_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024


def export_panel_archive(panel: MarketPanel, snapshot: dict, result: dict | None = None) -> dict:
    """Return a small JSON-compatible archive envelope, or a bounded failure.

    NPY members are numeric arrays, not pickles. Manifest names map safe fixed
    ZIP paths to panel fields; arbitrary field names never become paths.
    """
    from app.quant.backtest.walkforward_repro import CAVEAT, FORMAT, config_digest

    matrices = [
        (name, getattr(panel, name))
        for name in (
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "market_caps",
            "benchmark_close",
            "benchmark_unaligned_close",
        )
    ]
    matrices.extend(
        ("fundamentals:" + name, frame) for name, frame in sorted(panel.fundamentals.items())
    )
    matrices = [(name, frame) for name, frame in matrices if frame is not None]
    raw_bytes = sum(int(frame.size) * 8 for _, frame in matrices)
    if raw_bytes > MAX_RAW_BYTES:
        return {"status": "too_large", "reason": "raw_size_limit", "max_raw_bytes": MAX_RAW_BYTES}
    config_keys = (
        "panel_fingerprint",
        "panel_fingerprint_version",
        "walkforward_config",
        "backtest_config",
        "resolved_cost_model",
        "resolved_execution",
        "candidate_configurations",
        "candidate_configurations_incomplete",
        "estimate_pbo",
        "code_version",
    )
    manifest = {
        "format": FORMAT,
        "created_at": datetime.now(UTC).isoformat(),
        "benchmark_unaligned_dates": (
            [date.isoformat() for date in panel.benchmark_unaligned_close.index]
            if panel.benchmark_unaligned_close is not None
            else None
        ),
        "market": panel.market,
        "symbols": list(panel.symbols),
        "dates": [date.isoformat() for date in panel.dates],
        "sectors": panel.sectors,
        "arrays": [
            {"field": name, "file": f"arrays/{index:04d}.npy"}
            for index, (name, _) in enumerate(matrices)
        ],
        "run": {key: snapshot.get(key) for key in config_keys},
        "reproducibility": snapshot.get("reproducibility"),
        "dependencies": (snapshot.get("reproducibility") or {}).get("dependencies"),
        "calendar": (result or {}).get("oos_benchmark_calendar"),
        "result": {
            key: (result or {}).get(key)
            for key in ("folds", "oos_metrics", "deflated_sharpe", "walk_forward_efficiency")
        },
        "caveat": CAVEAT + " Source data licensing applies.",
    }
    manifest["config_digest"] = config_digest(manifest["run"])
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        return {"status": "too_large", "reason": "manifest_size_limit"}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", manifest_bytes)
        for entry, (_, frame) in zip(manifest["arrays"], matrices, strict=True):
            data = io.BytesIO()
            np.save(data, np.asarray(frame.to_numpy(), dtype="<f8"), allow_pickle=False)
            archive.writestr(entry["file"], data.getvalue())
    payload = buffer.getvalue()
    if len(payload) > MAX_ARCHIVE_BYTES:
        return {
            "status": "too_large",
            "reason": "archive_size_limit",
            "max_archive_bytes": MAX_ARCHIVE_BYTES,
        }
    return {
        "status": "ready",
        "format": "zip",
        "bytes": len(payload),
        "base64": base64.b64encode(payload).decode("ascii"),
    }
