#!/usr/bin/env python3
"""One-off, read-only Yahoo index comparison; no market data is saved.

Run: .venv/bin/python scripts/verify_yahoo_index_walkforward.py
Yahoo's public endpoint may be unavailable or change. This experiment does not
establish production licensing, index methodology, source independence, or the
quality and adjustment convention of the local stock cache.
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.quant.backtest.engine import PortfolioBacktestConfig  # noqa: E402
from app.quant.backtest.walkforward import PurgedWalkForwardConfig, run_purged_walk_forward  # noqa: E402
from app.quant.data.panel import MarketPanel  # noqa: E402
from app.quant.strategies.defensive import DefensiveRiskStrategy  # noqa: E402
from app.quant.strategies.time_series import DualMomentumStrategy  # noqa: E402
from scripts.verify_cached_walkforward import load_frames  # noqa: E402

URL = "https://query1.finance.yahoo.com/v8/finance/chart/000001.SS"
TZ = ZoneInfo("Asia/Shanghai")


def fetch_index(dates: pd.DatetimeIndex) -> pd.Series:
    """Fetch a bounded range in memory and require every requested close."""
    start = dates[0].tz_localize(TZ)
    end = (dates[-1] + pd.Timedelta(days=1)).tz_localize(TZ)
    response = requests.get(
        URL,
        params={"period1": int(start.timestamp()), "period2": int(end.timestamp()), "interval": "1d"},
        headers={"User-Agent": "Mozilla/5.0"}, timeout=25,
    )
    response.raise_for_status()
    result = response.json()["chart"]["result"][0]
    stamps, closes = result["timestamp"], result["indicators"]["quote"][0]["close"]
    if len(stamps) != len(closes):
        raise ValueError("Yahoo timestamp/close lengths differ")
    observations = [(pd.Timestamp(t, unit="s", tz=TZ).tz_localize(None).normalize(), float(c))
                    for t, c in zip(stamps, closes) if c is not None]
    series = pd.Series([c for _, c in observations], index=pd.DatetimeIndex([d for d, _ in observations]), dtype=float)
    if series.index.has_duplicates:
        raise ValueError("Yahoo returned duplicate dates")
    return series


def compare_daily(dates: pd.DatetimeIndex, benchmark: pd.Series, equity: pd.Series,
                  initial_cash: float) -> tuple[float, float]:
    """Independently compound each OOS day's preceding-calendar-close return."""
    if equity.empty or equity.index.has_duplicates or not equity.index.is_monotonic_increasing:
        raise ValueError("OOS equity must contain ordered, unique dates")
    capital, max_error = initial_cash, 0.0
    for day, actual in equity.items():
        i = dates.get_indexer([day])[0]
        if i <= 0:
            raise ValueError("OOS day missing from calendar or lacking previous close")
        previous, current = float(benchmark.iloc[i - 1]), float(benchmark.iloc[i])
        if not all(math.isfinite(x) and x > 0 for x in (previous, current)):
            raise ValueError("Invalid benchmark close")
        capital *= current / previous
        error = abs(float(actual) - capital)
        max_error = max(max_error, error)
        if not math.isclose(float(actual), capital, rel_tol=1e-12, abs_tol=1e-6):
            raise ValueError(f"Benchmark mismatch on {day.date()}")
    return capital, max_error


def coverage_table(panel_dates: pd.DatetimeIndex, benchmark: pd.Series, test_dates: pd.DatetimeIndex,
                   coverage: dict) -> dict:
    index_dates = benchmark.index[np.isfinite(benchmark) & (benchmark > 0)]
    def as_dates(values):
        return [day.strftime("%Y-%m-%d") for day in values]

    return {
        "index_close_dates": as_dates(index_dates),
        "panel_dates": as_dates(panel_dates),
        "index_dates_absent_from_panel": as_dates(index_dates.difference(panel_dates)),
        "panel_dates_absent_from_index": as_dates(panel_dates.difference(index_dates)),
        "oos_test_days": as_dates(test_dates),
        "compared_days": coverage["compared_days"],
        "missing_previous_close_dates": [
            row["date"] for row in coverage["missing"] if row["reason"] == "missing_previous_close"
        ],
        "missing_omitted": coverage["missing_omitted"],
    }


def verify(path: Path) -> dict:
    panel = MarketPanel.from_symbol_frames(load_frames(path), market="cn")
    if panel.n_bars < 504:
        raise ValueError("The aligned panel contains fewer than 504 dates")
    panel = panel.slice_range(panel.dates[-504], panel.dates[-1])
    benchmark = fetch_index(panel.dates)
    fetched_at = datetime.now(UTC).isoformat()
    panel = replace(panel, benchmark_close=benchmark.reindex(panel.dates),
                    benchmark_unaligned_close=benchmark)
    config = PurgedWalkForwardConfig(train_bars=270, test_bars=50, purge_bars=5,
                                     embargo_bars=5, rebalance_freq="monthly")
    backtest = PortfolioBacktestConfig()
    result = run_purged_walk_forward(
        panel, {"defensive": DefensiveRiskStrategy, "dual": DualMomentumStrategy},
        wf_config=config, bt_config=backtest, estimate_pbo=True,
    )
    final, error = None, None
    comparison_failure = None
    if result.oos_benchmark_equity is None or not result.oos_benchmark_equity.index.equals(result.oos_returns.index):
        comparison_failure = "no_aligned_oos_index_equity"
    else:
        final, error = compare_daily(benchmark.index, benchmark, result.oos_benchmark_equity, backtest.initial_cash)
    return {
        "symbols": list(panel.symbols), "panel_dates": [str(panel.dates[0].date()), str(panel.dates[-1].date())],
        "panel_bars": panel.n_bars, "index": "Yahoo 000001.SS", "oos_bars": len(result.oos_returns),
        "folds": [{k: f.get(k) for k in ("fold", "status", "selected_candidate", "test_start", "test_end")}
                  for f in result.folds],
        "final_compounded_capital": final, "max_absolute_difference": error,
        "comparison_failure": comparison_failure,
        "pbo_available": result.pbo is not None,
        "date_coverage": coverage_table(panel.dates, benchmark, result.oos_returns.index,
                                        result.oos_benchmark_coverage),
        "previous_close_basis": result.oos_benchmark_coverage["calendar_basis"],
        # The endpoint publishes no data version; the client library version is
        # stated for its own sake and must not be read as one.
        "source_version": {"provider": "Yahoo chart endpoint", "data_version": None,
                           "client_library": f"requests {requests.__version__}",
                           "fetched_at": fetched_at},
        "limitations": "Temporary Yahoo read; licensing, index methodology, source independence and cache adjustment are unverified. Eight stocks are not the full index. No raw market data was saved.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data" / "quant_market.db")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.database), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError, TypeError, requests.RequestException) as exc:
        print(f"Index comparison could not complete: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
