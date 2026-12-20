#!/usr/bin/env python3
"""Compare walk-forward results using local cached bars, read-only and offline.

This is an observational check of the loaded cache, not verification of its
provider, corporate actions, adjustment convention or exchange calendar. The
benchmark is one stock from the sample, not a market index. No data is saved.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.quant.backtest.engine import PortfolioBacktestConfig  # noqa: E402
from app.quant.backtest.walkforward import PurgedWalkForwardConfig, run_purged_walk_forward  # noqa: E402
from app.quant.backtest.walkforward_snapshot import close_coverage, field_coverage  # noqa: E402
from app.quant.data.panel import MarketPanel  # noqa: E402
from app.quant.strategies.defensive import DefensiveRiskStrategy  # noqa: E402
from app.quant.strategies.time_series import DualMomentumStrategy  # noqa: E402

FIELDS = ("open", "high", "low", "close", "volume")


def load_frames(path: Path) -> dict[str, pd.DataFrame]:
    if not path.is_file():
        raise ValueError(f"Cache database does not exist: {path}")
    # SQLite read-only mode observes a valid WAL if present; immutable mode
    # would silently ignore it. No store constructor or write API is used.
    uri = path.resolve().as_uri() + "?mode=ro"
    frames: dict[str, pd.DataFrame] = {}
    with sqlite3.connect(uri, uri=True) as conn:
        keys = conn.execute(
            "SELECT key FROM documents WHERE key LIKE 'bars/5y/%' ORDER BY key"
        )
        for (key,) in keys:
            symbol = key.rsplit("/", 1)[-1]
            if len(symbol) != 6 or not symbol.isdecimal():
                continue
            row = conn.execute("SELECT payload FROM documents WHERE key = ?", (key,)).fetchone()
            if row is None:
                continue
            try:
                data = json.loads(row[0])
                dates = data["dates"]
                if len(dates) < 504 or any(len(data.get(k, [])) != len(dates) for k in FIELDS):
                    continue
                frame = pd.DataFrame(
                    {k: data[k] for k in FIELDS}, index=pd.to_datetime(dates, errors="raise")
                )
            except (TypeError, ValueError, KeyError, json.JSONDecodeError):
                continue
            frames[symbol] = frame
            if len(frames) == 8:
                break
    if len(frames) != 8:
        raise ValueError(f"Need 8 cached A-share 5y histories of at least 504 bars; found {len(frames)}")
    return frames


def verify(path: Path) -> dict:
    panel = MarketPanel.from_symbol_frames(load_frames(path), market="cn")
    if panel.n_bars < 504:
        raise ValueError("The aligned cached panel contains fewer than 504 dates")
    panel = panel.slice_range(panel.dates[-504], panel.dates[-1])
    benchmarks = [s for s in panel.symbols if np.isfinite(panel.close[s]).all()
                  and (panel.close[s] > 0).all()]
    if not benchmarks:
        raise ValueError("No sampled stock has complete positive closes for the example benchmark")
    benchmark = benchmarks[0]
    panel = replace(panel, benchmark_close=panel.close[benchmark].copy())
    config = PurgedWalkForwardConfig(
        train_bars=160, test_bars=50, purge_bars=5, embargo_bars=5, rebalance_freq="monthly"
    )
    backtest = PortfolioBacktestConfig()
    factories = {"defensive": DefensiveRiskStrategy, "dual": DualMomentumStrategy}
    result = run_purged_walk_forward(panel, factories, wf_config=config, bt_config=backtest)
    if result.oos_returns.empty or result.oos_benchmark_equity is None:
        raise ValueError("No eligible OOS returns or complete example benchmark for this cache")
    capital = backtest.initial_cash
    for day in result.oos_returns.index:
        i = panel.dates.get_loc(day)
        if i <= 0:
            raise ValueError("Missing previous close for benchmark")
        capital *= panel.benchmark_close.iloc[i] / panel.benchmark_close.iloc[i - 1]
        if not math.isclose(capital, result.oos_benchmark_equity.loc[day], rel_tol=1e-12, abs_tol=1e-6):
            raise ValueError(f"Example benchmark compounding differs on {day.date()}")

    fold = next((item for item in result.folds if item["status"] == "ok"), None)
    if fold is None:
        raise ValueError("No eligible fold to check training isolation")
    cut = pd.Timestamp(fold["test_start"])
    adjusted = {}
    for field in ("open", "high", "low", "close"):
        frame = getattr(panel, field).copy()
        frame.loc[cut:] *= 1.7
        adjusted[field] = frame
    changed = run_purged_walk_forward(
        replace(panel, **adjusted), factories, wf_config=config, bt_config=backtest
    )
    other = changed.folds[fold["fold"]]
    if other["selected_candidate"] != fold["selected_candidate"]:
        raise ValueError("Future price change altered the prior training winner")
    for name, before in fold["candidate_train_sharpes"].items():
        after = other["candidate_train_sharpes"][name]
        if not ((before is None and after is None)
                or (before is not None and after is not None
                    and math.isclose(before, after, abs_tol=1e-12))):
            raise ValueError(f"Future price change altered training Sharpe for {name}")

    coverage = close_coverage(panel)
    for row in coverage["rows"]:
        values = panel.close[row["symbol"]]
        valid = int((np.isfinite(values) & (values > 0)).sum())
        if row["valid_closes"] != valid or row["panel_dates"] != len(values):
            raise ValueError(f"Close coverage mismatch for {row['symbol']}")
    fields = field_coverage(panel)
    for name in FIELDS:
        values = getattr(panel, name).to_numpy(dtype=float)
        invalid = ~np.isfinite(values) | ((values <= 0) if name != "volume" else (values < 0))
        recorded = next(item for item in fields["fields"] if item["field"] == name)["invalid_cells"]
        if int(invalid.sum()) != recorded:
            raise ValueError(f"Field coverage mismatch for {name}")

    return {
        "symbols": list(panel.symbols),
        "sample_benchmark_stock_not_index": benchmark,
        "dates": [str(panel.dates[0].date()), str(panel.dates[-1].date())],
        "panel_bars": panel.n_bars,
        "oos_bars": len(result.oos_returns),
        "folds": [{key: f.get(key) for key in (
            "fold", "train_start", "train_end", "test_start", "test_end", "status",
            "selected_candidate", "candidate_eligibility"
        )} for f in result.folds],
        "valid_close_counts": {row["symbol"]: row["valid_closes"] for row in coverage["rows"]},
        "field_invalid_cells": {item["field"]: item["invalid_cells"] for item in fields["fields"]},
        "benchmark_compounding": "every test day matched, rel_tol=1e-12, abs_tol=1e-6",
        "future_price_check": {"from": str(cut.date()), "fold": fold["fold"], "factor": 1.7,
                               "training_selection_and_sharpes": "unchanged"},
        "limitations": (
            "Local cache only; provider, adjustment and exchange calendar are unverified. "
            "Dates are the union of loaded histories. The example benchmark is one stock, "
            "not an index. Missing fields and point-in-time correctness are not inferred."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data" / "quant_market.db")
    args = parser.parse_args()
    try:
        output = verify(args.database)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        print(f"Cache verification could not complete: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
