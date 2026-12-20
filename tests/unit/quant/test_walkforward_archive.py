"""Opt-in export is bounded, memory-only and contains the actual aligned panel."""

import base64
import io
import json
import zipfile
from dataclasses import replace

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader, router
from app.quant.backtest.walkforward_archive import export_panel_archive
from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.data.panel import MarketPanel
from app.quant.service import run_walkforward_on_panel
from tests.unit.quant.conftest import synthetic_panel


def test_archive_round_trip_preserves_actual_panel_and_run():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    fundamentals = pd.DataFrame(0.0, index=panel.dates, columns=panel.symbols)
    fundamentals.iloc[0, 0] = float("nan")
    close = panel.close.copy()
    close.iloc[2, 1] = float("inf")
    panel = replace(panel, close=close, fundamentals={"strange/field": fundamentals})
    snapshot = {"panel_fingerprint": panel_fingerprint(panel), "walkforward_config": {"train_bars": 180}, "code_version": None}
    exported = export_panel_archive(panel, snapshot)
    assert exported["status"] == "ready"
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["base64"]))) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        arrays = {entry["field"]: np.load(io.BytesIO(archive.read(entry["file"])), allow_pickle=False) for entry in manifest["arrays"]}
        assert all("strange" not in entry["file"] for entry in manifest["arrays"])
    index = pd.DatetimeIndex(manifest["dates"])
    symbols = manifest["symbols"]
    def frame(name):
        return pd.DataFrame(arrays[name], index=index, columns=symbols)
    restored = MarketPanel(
        open=frame("open"), high=frame("high"), low=frame("low"), close=frame("close"),
        volume=frame("volume"), amount=frame("amount") if "amount" in arrays else None,
        market_caps=frame("market_caps") if "market_caps" in arrays else None,
        benchmark_close=pd.Series(arrays["benchmark_close"], index=index) if "benchmark_close" in arrays else None,
        benchmark_unaligned_close=pd.Series(arrays["benchmark_unaligned_close"], index=pd.DatetimeIndex(manifest["benchmark_unaligned_dates"])) if "benchmark_unaligned_close" in arrays else None,
        fundamentals={"strange/field": frame("fundamentals:strange/field")},
        sectors=manifest["sectors"], market=manifest["market"],
    )
    assert panel_fingerprint(restored) == snapshot["panel_fingerprint"]
    assert manifest["run"]["walkforward_config"]["train_bars"] == 180
    assert manifest["run"]["code_version"] is None


def test_default_disabled_and_limit_does_not_change_result(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    args = dict(candidates=["defensive"], train_bars=120, test_bars=40)
    plain = run_walkforward_on_panel(panel, **args)
    assert "input_archive" not in plain
    monkeypatch.setattr("app.quant.backtest.walkforward_archive.MAX_RAW_BYTES", 1)
    limited = run_walkforward_on_panel(panel, export_inputs=True, **args)
    assert limited.pop("input_archive")["reason"] == "raw_size_limit"
    assert limited["input_snapshot"]["reproducibility"]["status"] == "unavailable"
    assert limited["input_snapshot"]["reproducibility"]["reason"] == "raw_size_limit"
    limited["input_snapshot"]["reproducibility"] = plain["input_snapshot"]["reproducibility"]
    assert limited == plain


def test_compressed_and_manifest_limits_reject_without_payload(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    monkeypatch.setattr("app.quant.backtest.walkforward_archive.MAX_ARCHIVE_BYTES", 1)
    result = export_panel_archive(panel, {})
    assert result["reason"] == "archive_size_limit"
    assert "base64" not in result
    monkeypatch.setattr("app.quant.backtest.walkforward_archive.MAX_MANIFEST_BYTES", 1)
    result = export_panel_archive(panel, {})
    assert result["reason"] == "manifest_size_limit"
    assert "base64" not in result


def test_archive_failure_preserves_result(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    def fail(*args):
        raise RuntimeError("internal provider details")
    monkeypatch.setattr("app.quant.service.export_panel_archive", fail)
    response = run_walkforward_on_panel(panel, candidates=["defensive"], export_inputs=True)
    assert response["folds"]
    assert response["input_archive"] == {"status": "unavailable", "reason": "archive_creation_failed"}


def test_api_only_exports_when_explicitly_requested():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    async def loader(**kwargs):
        return panel, {"loaded_symbols": list(panel.symbols)}
    app = FastAPI()
    app.include_router(router, prefix="/api/quant")
    app.dependency_overrides[get_panel_loader] = lambda: loader
    payload = {"universe": "us_core_leaders", "candidates": ["defensive"]}
    with TestClient(app) as client:
        plain = client.post("/api/quant/walkforward", json=payload)
        exported = client.post("/api/quant/walkforward", json={**payload, "export_inputs": True})
    assert plain.status_code == exported.status_code == 200
    assert "input_archive" not in plain.json()
    assert plain.json()["input_snapshot"]["reproducibility"]["status"] == "not_reproducible"
    assert exported.json()["input_snapshot"]["reproducibility"]["status"] == "rerunnable_from_archive"
    assert exported.json()["input_archive"]["status"] == "ready"
    assert exported.headers["cache-control"] == "no-store"
    assert exported.json()["input_snapshot"]["panel_fingerprint"] == panel_fingerprint(panel)
