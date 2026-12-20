"""Limited panel-level walk-forward archive reading and comparison."""

from __future__ import annotations

import hashlib
import inspect
import io
import json
import platform
import subprocess
import zipfile
from functools import lru_cache
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.data.panel import MarketPanel

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = ("numpy", "pandas", "scipy", "scikit-learn", "yfinance", "akshare", "exchange-calendars")
FORMAT = "stock-agents-panel-archive-v2"
CAVEAT = (
    "A panel-level rerun from an archive is limited; full reproduction from source is not "
    "possible because provider raw responses, corporate actions and adjustment convention "
    "are not retained. Code and dependencies are identified but not archived. "
    "A null candidate configuration means its parameters are unavailable."
)


@lru_cache(maxsize=1)
def code_info() -> dict:
    try:

        def git(*args):
            return subprocess.run(
                ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True, timeout=10
            ).stdout.strip()

        return {
            "version": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
            "source": "git",
            "reason": None,
        }
    except (OSError, subprocess.SubprocessError):
        return {"version": None, "dirty": None, "source": None, "reason": "git_unavailable"}


def dependency_info() -> dict:
    packages = {}
    reasons = {}
    for name in PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
            reasons[name] = "package_unavailable"
    try:
        lock = hashlib.sha256((ROOT / "poetry.lock").read_bytes()).hexdigest()
    except OSError:
        lock = None
        reasons["lock_sha256"] = "lock_unavailable"
    return {
        "python": platform.python_version(),
        "lock_sha256": lock,
        "packages": packages,
        "missing_reasons": reasons,
    }


def build_reproducibility(
    archive: dict | None = None, membership: dict | None = None, calendar: dict | None = None
) -> dict:
    membership = membership or {}
    as_of = membership.get("as_of")
    missing = ["provider_raw_responses", "corporate_actions", "adjustment_convention"]
    if not as_of:
        missing.append("historical_membership_provenance")
    status = (
        "not_reproducible"
        if archive is None
        else ("rerunnable_from_archive" if archive.get("status") == "ready" else "unavailable")
    )
    return {
        "status": status,
        "reason": archive.get("reason") if archive else None,
        "full_reproduction": False,
        "panel_rerun": status == "rerunnable_from_archive",
        "not_retained": missing,
        "code": code_info().copy(),
        "dependencies": dependency_info(),
        "retained": {
            "panel": status == "rerunnable_from_archive",
            "constituents": {"as_of": as_of, "source": membership.get("source")}
            if as_of or membership.get("source")
            else None,
            "calendar": calendar,
            "corporate_actions": {"retained": False, "reason": "not_archived"},
            "adjustment": {"method": "unknown"},
        },
    }


def read_panel_archive(payload: bytes) -> tuple[MarketPanel, dict]:
    from app.quant.backtest.walkforward_archive import MAX_MANIFEST_BYTES, MAX_RAW_BYTES

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        info = archive.getinfo("manifest.json")
        if info.file_size > MAX_MANIFEST_BYTES:
            raise ValueError("manifest_size_limit")
        manifest = json.loads(archive.read(info))
        if manifest.get("format") != FORMAT:
            raise ValueError("archive_version_unsupported")
        dates = pd.DatetimeIndex(manifest["dates"])
        symbols = manifest["symbols"]
        matrices = {}
        total = 0
        for entry in manifest["arrays"]:
            name, path = entry["field"], entry["file"]
            if name in matrices or not path.startswith("arrays/") or not path.endswith(".npy"):
                raise ValueError("invalid_archive_array")
            info = archive.getinfo(path)
            total += info.file_size
            if total > MAX_RAW_BYTES + 1024 * len(manifest["arrays"]):
                raise ValueError("raw_size_limit")
            arr = np.load(io.BytesIO(archive.read(info)), allow_pickle=False)
            index = (
                pd.DatetimeIndex(manifest["benchmark_unaligned_dates"])
                if name == "benchmark_unaligned_close"
                else dates
            )
            shape = (
                (len(index),)
                if name in ("benchmark_close", "benchmark_unaligned_close")
                else (len(dates), len(symbols))
            )
            if arr.shape != shape or arr.dtype.kind not in "fiu":
                raise ValueError("invalid_archive_array_shape")
            matrices[name] = (
                pd.Series(arr, index=index)
                if len(shape) == 1
                else pd.DataFrame(arr, index=index, columns=symbols)
            )
        allowed = {
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "market_caps",
            "benchmark_close",
            "benchmark_unaligned_close",
        }
        if any(name not in allowed and not name.startswith("fundamentals:") for name in matrices):
            raise ValueError("invalid_archive_array")
        fields = {name: matrices.get(name) for name in allowed}
        fields["fundamentals"] = {
            name.split(":", 1)[1]: value
            for name, value in matrices.items()
            if name.startswith("fundamentals:")
        }
        panel = MarketPanel(**fields, sectors=manifest["sectors"], market=manifest["market"])
        return panel, manifest


def _same(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if (
        isinstance(a, (float, int))
        and not isinstance(a, bool)
        and isinstance(b, (float, int))
        and not isinstance(b, bool)
    ):
        return bool(np.isclose(a, b, rtol=1e-9, atol=1e-9))
    return a == b


def rerun_from_archive(payload: bytes) -> dict:
    from app.quant.service import run_walkforward_on_panel

    panel, manifest = read_panel_archive(payload)
    run = manifest["run"]
    version = run.get("panel_fingerprint_version", "")
    differences = []
    matched = []

    def compare(category, name, expected, actual):
        same = _same(expected, actual)
        (matched if same else differences).append(
            name
            if same
            else {"category": category, "field": name, "expected": expected, "actual": actual}
        )
        return same

    if version not in ("stock-agents-walkforward-panel-v1", "stock-agents-walkforward-panel-v2"):
        actual = None
        differences.append(
            {
                "category": "fingerprint_version_changed",
                "field": "panel_fingerprint_version",
                "expected": version,
                "actual": "stock-agents-walkforward-panel-v2",
            }
        )
        fingerprint_matches = False
    else:
        actual = panel_fingerprint(panel, version=version[-2:])
        fingerprint_matches = compare(
            "input_changed", "panel_fingerprint", run.get("panel_fingerprint"), actual
        )
        if version.endswith("v1"):
            differences.append(
                {
                    "category": "fingerprint_version_changed",
                    "field": "panel_fingerprint_version",
                    "expected": version,
                    "actual": "stock-agents-walkforward-panel-v2",
                }
            )
    archived_code, current_code = manifest["reproducibility"]["code"], code_info()
    code_comparison = (
        "available"
        if archived_code.get("version") and current_code.get("version")
        else "unavailable"
    )
    code_matches = (
        compare("code_changed", "code", archived_code, current_code)
        if code_comparison == "available"
        else None
    )
    old_deps, new_deps = manifest["dependencies"], dependency_info()
    changed = [
        key
        for key in ("python", "lock_sha256", "packages")
        if not _same(old_deps.get(key), new_deps.get(key))
    ]
    compare("dependencies_changed", "dependencies", old_deps, new_deps)
    config = {**run["walkforward_config"], **run["backtest_config"]}
    accepted = inspect.signature(run_walkforward_on_panel).parameters
    config = {key: value for key, value in config.items() if key in accepted}
    result = run_walkforward_on_panel(
        panel,
        candidates=list(run["candidate_configurations"]),
        estimate_pbo=run["estimate_pbo"],
        **config,
    )
    current_snapshot = result["input_snapshot"]
    config_matches = True
    for key in (
        "walkforward_config",
        "backtest_config",
        "resolved_cost_model",
        "resolved_execution",
        "candidate_configurations",
        "candidate_configurations_incomplete",
    ):
        config_matches = (
            compare("config_changed", key, run.get(key), current_snapshot.get(key))
            and config_matches
        )
    config_matches = (
        compare(
            "config_changed",
            "archived_config_digest",
            manifest.get("config_digest"),
            config_digest(run),
        )
        and config_matches
    )
    result_matches = True
    for key in ("folds", "oos_metrics", "deflated_sharpe", "walk_forward_efficiency"):
        result_matches = (
            compare("result_changed", key, manifest["result"].get(key), result.get(key))
            and result_matches
        )
    return {
        "archive_format": manifest["format"],
        "fingerprint": {
            "expected": run.get("panel_fingerprint"),
            "actual": actual,
            "matches": fingerprint_matches,
            "version": version,
        },
        "code": {"archived": archived_code, "current": current_code, "matches": code_matches},
        "code_comparison": code_comparison,
        "dependencies": {"archived": old_deps, "current": new_deps, "changed": changed},
        "config_matches": config_matches,
        "result_matches": result_matches,
        "matched": matched,
        "differences": differences,
    }


def config_digest(run: dict) -> str:
    keys = (
        "walkforward_config",
        "backtest_config",
        "resolved_cost_model",
        "resolved_execution",
        "candidate_configurations",
        "candidate_configurations_incomplete",
        "estimate_pbo",
    )
    return hashlib.sha256(
        json.dumps({k: run.get(k) for k in keys}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
