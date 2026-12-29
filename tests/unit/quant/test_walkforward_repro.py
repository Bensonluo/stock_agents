"""Panel archives support bounded comparisons without claiming source reproduction."""

import base64
import io
import json
import zipfile
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from app.quant.backtest.walkforward_repro import read_panel_archive, rerun_from_archive
from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.service import run_walkforward_on_panel
from tests.unit.quant.conftest import synthetic_panel


@pytest.fixture
def archived():
    panel = synthetic_panel(end="2026-01-30", n_bars=520)
    result = run_walkforward_on_panel(
        panel, candidates=["cross_sectional"], train_bars=260, test_bars=40, export_inputs=True
    )
    return panel, base64.b64decode(result["input_archive"]["base64"])


def rewrite(payload, change):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload)) as source, zipfile.ZipFile(out, "w") as dest:
        manifest = json.loads(source.read("manifest.json"))
        change(manifest)
        for item in source.infolist():
            dest.writestr(
                item.filename,
                json.dumps(manifest) if item.filename == "manifest.json" else source.read(item),
            )
    return out.getvalue()


def test_archive_rebuild_and_rerun_match(archived):
    panel, payload = archived
    restored, manifest = read_panel_archive(payload)
    assert panel_fingerprint(restored) == panel_fingerprint(panel)
    assert manifest["reproducibility"]["panel_rerun"] is True
    assert rerun_from_archive(payload)["differences"] == []


def test_changed_array_is_reported(archived):
    _, payload = archived
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload)) as source, zipfile.ZipFile(out, "w") as dest:
        manifest = json.loads(source.read("manifest.json"))
        target = next(row["file"] for row in manifest["arrays"] if row["field"] == "open")
        for item in source.infolist():
            data = source.read(item)
            if item.filename == target:
                values = np.load(io.BytesIO(data), allow_pickle=False)
                values[:, :] = np.nan
                buf = io.BytesIO()
                np.save(buf, values, allow_pickle=False)
                data = buf.getvalue()
            dest.writestr(item.filename, data)
    result = rerun_from_archive(out.getvalue())
    assert any(d["category"] == "input_changed" for d in result["differences"])
    assert any(d["category"] == "result_changed" for d in result["differences"])


def test_changed_code_and_dependency_are_reported(archived, monkeypatch):
    from app.quant.backtest import walkforward_repro as repro

    _, payload = archived
    # Supply both revisions explicitly so this also tests source distributions
    # where Git metadata is unavailable and real revisions cannot be compared.
    original = {"version": "first", "dirty": False, "source": "git", "reason": None}
    payload = rewrite(payload, lambda m: m["reproducibility"].update(code=original))
    monkeypatch.setattr(repro, "code_info", lambda: {**original, "version": "other"})
    original_dependencies = repro.dependency_info()
    monkeypatch.setattr(
        repro, "dependency_info", lambda: {**original_dependencies, "python": "other"}
    )
    categories = {d["category"] for d in rerun_from_archive(payload)["differences"]}
    assert {"code_changed", "dependencies_changed"} <= categories


def test_changed_config_is_reported(archived):
    _, payload = archived
    changed = rewrite(payload, lambda m: m["run"]["walkforward_config"].update(test_bars=41))
    assert any(
        d["category"] == "config_changed" for d in rerun_from_archive(changed)["differences"]
    )


def test_version_one_archive_is_refused(archived):
    _, payload = archived
    changed = rewrite(payload, lambda m: m.update(format="stock-agents-panel-archive-v1"))
    with pytest.raises(ValueError, match="archive_version_unsupported"):
        read_panel_archive(changed)


def test_unaligned_benchmark_changes_v2_and_not_v1():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    extra = pd.Series([10.0], index=[panel.dates[-1] + pd.Timedelta(days=1)])
    altered = replace(panel, benchmark_unaligned_close=pd.concat([panel.benchmark_close, extra]))
    assert panel_fingerprint(panel) != panel_fingerprint(altered)
    assert panel_fingerprint(panel, "v1") == panel_fingerprint(altered, "v1")
    assert panel_fingerprint(panel, "v1") != panel_fingerprint(panel, "v2")


def test_git_unavailable_is_explicit(monkeypatch):
    from app.quant.backtest import walkforward_repro as repro

    repro.code_info.cache_clear()
    monkeypatch.setattr(repro.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert repro.code_info()["reason"] == "git_unavailable"
    repro.code_info.cache_clear()
