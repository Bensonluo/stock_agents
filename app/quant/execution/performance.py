"""Live performance attribution and benchmark comparison for Paper OMS accounts.

Computes institutional portfolio analytics directly from persisted SQLite ledger state
(``quant_accounts``, ``quant_positions``, ``quant_nav_history``, ``quant_fills``,
``quant_orders``, ``quant_corporate_actions``) and an optional market benchmark series:

- Portfolio return/risk metrics (delegating daily-bar stats to ``compute_metrics``)
- Benchmark-relative analytics: cumulative & annualized active return, tracking error,
  information ratio, OLS beta, annualized Jensen's alpha, correlation / R^2, geometric
  upside/downside capture ratios, batting average (share of overlapping periods with a
  positive active return), and benchmark drawdown comparison
- Exact inception-to-date P&L reconciliation bridge (realized + unrealized + dividends +
  split fractional cash-in-lieu == total P&L)
- Embedded transaction-cost decomposition (reusing ``compute_cost_attribution``)
- Bounded per-symbol P&L attribution ranked by ``abs(net_pnl)`` descending
- Ledger-history coverage disclosure: when the caller caps its ledger reads, the report
  states the row cap and which tables reached it so aggregates are never silently truncated
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from itertools import pairwise
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.analysis.risk.engine import calculate_beta
from app.backtest.metrics import (
    TRADING_DAYS_PER_YEAR,
    _rolling_windows,
    compute_metrics,
    omega_readings,
    period_readings,
)
from app.quant.backtest.attribution import compute_cost_attribution
from app.quant.data.loader import universe_benchmark
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import PortfolioAccount
from app.tools.data.fetcher_benchmarks import BENCHMARK_TICKERS

BenchmarkSource = Literal["override", "mandate_universe", "market_default"]

DEFAULT_TOP_SYMBOLS = 20
MAX_TOP_SYMBOLS = 50
MAX_ANALYTICS_ROWS = 5_000
MIN_BETA_OBSERVATIONS = 5
MIN_CORR_OBSERVATIONS = 3
LOW_SAMPLE_WARNING_THRESHOLD = 20
_EPS = 1e-12


def resolve_account_benchmark(
    account: PortfolioAccount,
    mandate: PaperMandate | None = None,
    *,
    override: str | None = None,
) -> tuple[str, BenchmarkSource]:
    """Resolve the comparison benchmark ticker and provenance for a paper account."""
    if override is not None:
        cleaned = override.strip().upper()
        if cleaned:
            return cleaned, "override"
    if mandate is not None and mandate.universe:
        named = universe_benchmark(mandate.universe)
        if named is not None:
            return named, "mandate_universe"
    default_ticker = BENCHMARK_TICKERS.get(account.market, BENCHMARK_TICKERS["us"])
    return default_ticker, "market_default"


def _infer_periods_per_year(iso_dates: Sequence[str]) -> float:
    """Infer annualization cadence from ordered ISO dates (252 for daily trading bars)."""
    if len(iso_dates) < 2:
        return float(TRADING_DAYS_PER_YEAR)
    parsed: list[date] = []
    for raw in iso_dates:
        try:
            parsed.append(date.fromisoformat(str(raw)[:10]))
        except ValueError:
            continue
    if len(parsed) < 2:
        return float(TRADING_DAYS_PER_YEAR)
    gaps = [(b - a).days for a, b in pairwise(parsed) if (b - a).days > 0]
    if not gaps:
        return float(TRADING_DAYS_PER_YEAR)
    median_gap = float(np.median(gaps))
    # Trading days have 1-day weekday gaps and 3-day weekend gaps; median <= 3 -> daily bars.
    if median_gap <= 3.0:
        return float(TRADING_DAYS_PER_YEAR)
    return round(min(float(TRADING_DAYS_PER_YEAR), max(1.0, 365.25 / median_gap)), 2)


def _max_drawdown_array(values: np.ndarray) -> float:
    if len(values) < 2:
        return 0.0
    peaks = np.maximum.accumulate(values)
    valid = peaks > 0
    if not np.any(valid):
        return 0.0
    drawdowns = (peaks[valid] - values[valid]) / peaks[valid]
    return float(np.max(drawdowns))


def _geometric_capture(port_rets: np.ndarray, bm_rets: np.ndarray, *, upside: bool) -> float | None:
    """Scale-invariant geometric-mean capture ratio over up or down benchmark periods."""
    mask = bm_rets > 0.0 if upside else bm_rets < 0.0
    count = int(np.sum(mask))
    if count == 0:
        return None
    p_slice = port_rets[mask]
    b_slice = bm_rets[mask]
    if np.any(p_slice <= -1.0) or np.any(b_slice <= -1.0):
        return None
    p_geo = float(np.prod(1.0 + p_slice) ** (1.0 / count) - 1.0)
    b_geo = float(np.prod(1.0 + b_slice) ** (1.0 / count) - 1.0)
    if abs(b_geo) <= _EPS:
        return None
    return round(p_geo / b_geo, 4)


def _build_benchmark_map(benchmark_history: Mapping[str, Any] | None) -> dict[str, float]:
    if not isinstance(benchmark_history, Mapping):
        return {}
    dates = benchmark_history.get("dates") or []
    closes = benchmark_history.get("close") or []
    if len(dates) != len(closes):
        return {}
    out: dict[str, float] = {}
    for raw_dt, raw_px in zip(dates, closes, strict=True):
        try:
            px = float(raw_px)
        except (TypeError, ValueError):
            continue
        if math.isfinite(px) and px > 0.0:
            out[str(raw_dt)[:10]] = px
    return out


def _compute_portfolio_metrics(
    account: PortfolioAccount,
    ordered_nav: list[dict[str, Any]],
    periods_per_year: float,
) -> dict[str, Any]:
    initial_cash = float(account.initial_cash)
    current_equity = float(account.equity)
    total_return = (current_equity / initial_cash - 1.0) if initial_cash > 0.0 else 0.0
    base: dict[str, Any] = {
        "observations": len(ordered_nav),
        "start_date": ordered_nav[0]["as_of"] if ordered_nav else None,
        "end_date": ordered_nav[-1]["as_of"] if ordered_nav else None,
        "periods_per_year": periods_per_year,
        "initial_cash": round(initial_cash, 2),
        "current_equity": round(current_equity, 2),
        "peak_equity": round(float(account.peak_equity), 2),
        "current_drawdown": round(float(account.drawdown), 6),
        "total_return": round(total_return, 6),
        "period_return": None,
        "cagr": None,
        "volatility_annualized": None,
        "sharpe": None,
        "sortino": None,
        "calmar": None,
        "max_drawdown": round(float(account.drawdown), 6),
        "cvar_95_daily": None,
        "var_95_daily": None,
        "win_day_rate": None,
        "best_day": None,
        "worst_day": None,
        "monte_carlo": None,
        "tail_ratio": None,
        "sharpe_band": None,
        "stability": None,
        "sharpe_above_zero_prob": None,
        "skew": None,
        "kurtosis": None,
        "risk_adjusted": None,
        "omega_curve": None,
        "rolling_windows": None,
        "period_extremes": None,
        "win_periods": None,
        "longest_underwater_bars": None,
        "ending_underwater_bars": None,
        "ulcer_index": None,
        "martin_ratio": None,
        "recovery_factor": None,
        "gain_to_pain_ratio": None,
    }
    if len(ordered_nav) < 2:
        return base

    equities = pd.Series(
        [float(row["equity"]) for row in ordered_nav],
        index=pd.to_datetime([row["as_of"] for row in ordered_nav]),
        dtype=float,
    )
    daily_stats = compute_metrics(equities, initial_cash=initial_cash)
    if not daily_stats:
        return base

    returns = equities.pct_change().dropna()
    period_return = float(daily_stats["total_return"])
    max_dd = float(daily_stats["max_drawdown"])
    cagr = daily_stats.get("cagr")
    ann_vol = daily_stats.get("volatility_annualized")
    sharpe = daily_stats.get("sharpe")
    sortino = daily_stats.get("sortino")
    calmar = daily_stats.get("calmar")
    ulcer = daily_stats.get("ulcer_index")

    if abs(periods_per_year - TRADING_DAYS_PER_YEAR) > 0.5:
        scale = math.sqrt(periods_per_year / float(TRADING_DAYS_PER_YEAR))
        years = max((len(equities) - 1) / periods_per_year, 1e-9)
        ratio = float(equities.iloc[-1] / equities.iloc[0])
        cagr = round(ratio ** (1.0 / years) - 1.0, 6) if ratio > 0 else None
        ann_vol = round(float(ann_vol) * scale, 6) if ann_vol is not None else None
        sharpe = round(float(sharpe) * scale, 6) if sharpe is not None else None
        sortino = round(float(sortino) * scale, 6) if sortino is not None else None
        calmar = round(float(cagr) / max_dd, 6) if (cagr is not None and max_dd > _EPS) else None

    base.update(
        {
            "period_return": round(period_return, 6),
            "cagr": cagr,
            "volatility_annualized": ann_vol,
            "sharpe": sharpe,
            "sortino": sortino,
            "calmar": calmar,
            "max_drawdown": round(max_dd, 6),
            "cvar_95_daily": daily_stats.get("cvar_95_daily"),
            "var_95_daily": daily_stats.get("var_95_daily"),
            "win_day_rate": (round(float((returns > 0.0).mean()), 4) if len(returns) > 0 else None),
            "best_day": round(float(returns.max()), 6) if len(returns) > 0 else None,
            "worst_day": round(float(returns.min()), 6) if len(returns) > 0 else None,
            # The run's own returns re-ordered into shuffled paths, as the backtests state it.
            "monte_carlo": daily_stats.get("monte_carlo"),
            # How firmly the account's Sharpe ratio is read over so few bars.
            "tail_ratio": daily_stats.get("tail_ratio"),
            "sharpe_band": daily_stats.get("sharpe_band"),
            "stability": daily_stats.get("stability"),
            "sharpe_above_zero_prob": daily_stats.get("sharpe_above_zero_prob"),
            "skew": daily_stats.get("skew"),
            "kurtosis": daily_stats.get("kurtosis"),
            # The Sharpe and Sortino ratios under their autocorrelation penalty, the Omega
            # ratio and the Kelly fraction, as the backtests group them.
            "risk_adjusted": {
                key: daily_stats.get(key)
                for key in (
                    "autocorr_penalty",
                    "smart_sharpe",
                    "smart_sortino",
                    "omega_ratio",
                    "kelly_fraction",
                    "common_sense_ratio",
                )
            },
            # The drawdown readings of the account's own curve. The Martin ratio is read
            # off the cagr stated above, so it follows the pace the account was marked at.
            "longest_underwater_bars": daily_stats.get("longest_underwater_bars"),
            "ending_underwater_bars": daily_stats.get("ending_underwater_bars"),
            "ulcer_index": ulcer,
            "martin_ratio": (
                round(float(cagr) / float(ulcer), 6)
                if cagr is not None and ulcer is not None and ulcer > 0
                else None
            ),
            **period_readings(equities),
            **omega_readings(equities),
            "rolling_windows": _rolling_windows(equities.dropna()),
            "recovery_factor": daily_stats.get("recovery_factor"),
            "gain_to_pain_ratio": daily_stats.get("gain_to_pain_ratio"),
        }
    )
    return base


def _compute_benchmark_comparison(
    ordered_nav: list[dict[str, Any]],
    bm_map: dict[str, float],
    *,
    benchmark_ticker: str | None,
    benchmark_source: str,
    benchmark_unavailable: bool,
    risk_free_rate_annual: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    empty_comparison: dict[str, Any] = {
        "status": "unavailable" if benchmark_unavailable else "insufficient_overlap",
        "benchmark_ticker": benchmark_ticker,
        "benchmark_source": benchmark_source,
        "benchmark_unavailable": benchmark_unavailable,
        "overlap_observations": 0,
        "periods_per_year": float(TRADING_DAYS_PER_YEAR),
        "sample_warning": None,
        "portfolio_period_return": None,
        "benchmark_period_return": None,
        "cumulative_active_return": None,
        "annualized_active_return": None,
        "tracking_error": None,
        "information_ratio": None,
        "beta": None,
        "alpha_annualized": None,
        "correlation": None,
        "r_squared": None,
        "upside_capture": None,
        "downside_capture": None,
        "capture_ratio": None,
        "batting_average": None,
        "benchmark_max_drawdown": None,
        "drawdown_reduction": None,
        "benchmark_rolling_windows": None,
    }

    nav_by_date = {row["as_of"]: float(row["equity"]) for row in ordered_nav}
    common_dates = sorted(d for d in nav_by_date if d in bm_map and nav_by_date[d] > 0.0)

    # Build the chart-ready NAV series, optionally overlaid with normalized benchmark NAV.
    bm_anchor_date = common_dates[0] if len(common_dates) >= 2 else None
    bm_anchor_px = bm_map[bm_anchor_date] if bm_anchor_date is not None else 0.0
    port_anchor_eq = nav_by_date[bm_anchor_date] if bm_anchor_date is not None else 0.0

    # Forward-fill benchmark closes across the NAV window so holidays never leave chart gaps.
    sorted_bm_dates = sorted(bm_map)
    bm_series_all = (
        pd.Series([bm_map[d] for d in sorted_bm_dates], index=sorted_bm_dates, dtype=float)
        if sorted_bm_dates
        else pd.Series(dtype=float)
    )
    nav_dates = [row["as_of"] for row in ordered_nav]
    bm_on_nav = (
        bm_series_all.reindex(sorted(set(sorted_bm_dates) | set(nav_dates)))
        .ffill()
        .reindex(nav_dates)
        if not bm_series_all.empty and nav_dates
        else pd.Series(index=nav_dates, dtype=float)
    )

    curve: list[dict[str, Any]] = []
    for row in ordered_nav:
        dt = row["as_of"]
        eq = float(row["equity"])
        pt: dict[str, Any] = {
            "date": dt,
            "equity": round(eq, 2),
            "drawdown": round(-abs(float(row.get("drawdown", 0.0))), 6),
            "daily_return": (
                round(float(row["daily_return"]), 6)
                if row.get("daily_return") is not None
                else None
            ),
        }
        if bm_anchor_date is not None and dt >= bm_anchor_date and bm_anchor_px > 0.0:
            bm_px = bm_on_nav.get(dt)
            if bm_px is not None and math.isfinite(float(bm_px)) and float(bm_px) > 0.0:
                bm_norm = (float(bm_px) / bm_anchor_px) * port_anchor_eq
                port_cum = (eq / port_anchor_eq) - 1.0
                bm_cum = (float(bm_px) / bm_anchor_px) - 1.0
                pt["benchmark"] = round(bm_norm, 2)
                pt["active_return"] = round(port_cum - bm_cum, 6)
        curve.append(pt)

    if len(common_dates) < 2:
        if not benchmark_unavailable:
            empty_comparison["status"] = "insufficient_overlap"
        return empty_comparison, curve

    port_vals = np.array([nav_by_date[d] for d in common_dates], dtype=float)
    bm_vals = np.array([bm_map[d] for d in common_dates], dtype=float)
    port_rets = np.diff(port_vals) / port_vals[:-1]
    bm_rets = np.diff(bm_vals) / bm_vals[:-1]
    active_rets = port_rets - bm_rets
    n_obs = len(port_rets)
    periods_per_year = _infer_periods_per_year(common_dates)

    port_period_ret = float(port_vals[-1] / port_vals[0] - 1.0)
    bm_period_ret = float(bm_vals[-1] / bm_vals[0] - 1.0)
    cum_active = port_period_ret - bm_period_ret
    ann_active = float(np.mean(active_rets)) * periods_per_year

    te: float | None = None
    info_ratio: float | None = None
    if n_obs >= 2:
        active_std = float(np.std(active_rets, ddof=1))
        if math.isfinite(active_std):
            te = 0.0 if active_std <= _EPS else round(active_std * math.sqrt(periods_per_year), 6)
            if te > _EPS:
                info_ratio = round(ann_active / te, 4)

    beta = calculate_beta(port_rets, bm_rets, min_observations=MIN_BETA_OBSERVATIONS)
    alpha_ann: float | None = None
    if beta is not None:
        rf_period = float(risk_free_rate_annual) / periods_per_year
        alpha_ann = round(
            (float(np.mean(port_rets)) - rf_period - beta * (float(np.mean(bm_rets)) - rf_period))
            * periods_per_year,
            6,
        )
        beta = round(beta, 4)

    corr: float | None = None
    r_squared: float | None = None
    if (
        n_obs >= MIN_CORR_OBSERVATIONS
        and float(np.std(port_rets, ddof=1)) > _EPS
        and float(np.std(bm_rets, ddof=1)) > _EPS
    ):
        raw_corr = float(np.corrcoef(port_rets, bm_rets)[0, 1])
        if math.isfinite(raw_corr):
            corr = round(raw_corr, 4)
            r_squared = round(raw_corr * raw_corr, 4)

    up_cap = _geometric_capture(port_rets, bm_rets, upside=True)
    down_cap = _geometric_capture(port_rets, bm_rets, upside=False)
    cap_ratio = (
        round(up_cap / down_cap, 4)
        if (up_cap is not None and down_cap is not None and abs(down_cap) > _EPS)
        else None
    )
    batting_avg = round(float(np.mean(active_rets > 0.0)), 4) if n_obs > 0 else None

    bm_mdd = _max_drawdown_array(bm_vals)
    port_mdd = _max_drawdown_array(port_vals)
    sample_warning = (
        f"Only {n_obs} overlapping return periods; relative risk ratios stabilize after "
        f"{LOW_SAMPLE_WARNING_THRESHOLD}+ sessions."
        if n_obs < LOW_SAMPLE_WARNING_THRESHOLD
        else None
    )

    comparison = {
        "status": "ok",
        "benchmark_ticker": benchmark_ticker,
        "benchmark_source": benchmark_source,
        "benchmark_unavailable": False,
        "overlap_observations": n_obs,
        "periods_per_year": periods_per_year,
        "sample_warning": sample_warning,
        "portfolio_period_return": round(port_period_ret, 6),
        "benchmark_period_return": round(bm_period_ret, 6),
        "cumulative_active_return": round(cum_active, 6),
        "annualized_active_return": round(ann_active, 6),
        "tracking_error": te,
        "information_ratio": info_ratio,
        "beta": beta,
        "alpha_annualized": alpha_ann,
        "correlation": corr,
        "r_squared": r_squared,
        "upside_capture": up_cap,
        "downside_capture": down_cap,
        "capture_ratio": cap_ratio,
        "batting_average": batting_avg,
        "benchmark_max_drawdown": round(bm_mdd, 6),
        "drawdown_reduction": round(bm_mdd - port_mdd, 6),
        # Read on the benchmark's own closes over the account's dates, the way the
        # chart draws its line.
        "benchmark_rolling_windows": _rolling_windows(
            pd.Series(bm_vals, index=pd.to_datetime(common_dates))
        ),
    }
    return comparison, curve


def _split_fractional_pnl(action: Mapping[str, Any]) -> float:
    """Realized gain/loss from fractional share retirement on a stock split/reverse split."""
    shares_before = float(action.get("shares_before", 0.0))
    avg_before = float(action.get("avg_cost_before", 0.0))
    shares_after = float(action.get("shares_after", 0.0))
    avg_after = float(action.get("avg_cost_after", 0.0))
    retired_cost = shares_before * avg_before - shares_after * avg_after
    return float(action.get("cash_delta", 0.0)) - retired_cost


def _compute_pnl_and_symbol_attribution(
    account: PortfolioAccount,
    fills: Sequence[Mapping[str, Any]],
    corporate_actions: Sequence[Mapping[str, Any]],
    *,
    top_symbols_limit: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    initial_cash = float(account.initial_cash)
    current_equity = float(account.equity)
    total_pnl = current_equity - initial_cash

    per_symbol: dict[str, dict[str, Any]] = {}

    def _bucket(sym: str) -> dict[str, Any]:
        if sym not in per_symbol:
            per_symbol[sym] = {
                "symbol": sym,
                "status": "closed",
                "current_shares": 0,
                "current_weight": 0.0,
                "realized_pnl": 0.0,
                "unrealized_pnl": 0.0,
                "dividend_income": 0.0,
                "split_cash_pnl": 0.0,
                "friction_paid": 0.0,
                "traded_notional": 0.0,
                "fills_count": 0,
            }
        return per_symbol[sym]

    realized_total = 0.0
    for fill in fills:
        sym = str(fill.get("symbol", "")).strip().upper()
        if not sym:
            continue
        b = _bucket(sym)
        rpnl = float(fill.get("realized_pnl", 0.0))
        friction = (
            float(fill.get("commission_and_tax", 0.0))
            + float(fill.get("slippage_cost", 0.0))
            + float(fill.get("impact_cost", 0.0))
        )
        b["realized_pnl"] += rpnl
        b["friction_paid"] += friction
        b["traded_notional"] += float(fill.get("gross_value", 0.0))
        b["fills_count"] += 1
        realized_total += rpnl

    dividend_total = 0.0
    split_cash_pnl_total = 0.0
    for action in corporate_actions:
        sym = str(action.get("symbol", "")).strip().upper()
        if not sym:
            continue
        b = _bucket(sym)
        action_type = str(action.get("action_type", "")).lower()
        if action_type == "dividend":
            cash_delta = float(action.get("cash_delta", 0.0))
            b["dividend_income"] += cash_delta
            dividend_total += cash_delta
        elif action_type == "split":
            spnl = _split_fractional_pnl(action)
            b["split_cash_pnl"] += spnl
            split_cash_pnl_total += spnl

    unrealized_total = 0.0
    for sym, pos in account.positions.items():
        b = _bucket(sym)
        upnl = float(pos.unrealized_pnl)
        b["status"] = "open"
        b["current_shares"] = int(pos.shares)
        b["current_weight"] = (
            round(pos.market_value / current_equity, 6) if current_equity > _EPS else 0.0
        )
        b["unrealized_pnl"] += upnl
        unrealized_total += upnl

    explained_pnl = realized_total + unrealized_total + dividend_total + split_cash_pnl_total
    residual = total_pnl - explained_pnl

    pnl_bridge = {
        "initial_cash": round(initial_cash, 2),
        "current_equity": round(current_equity, 2),
        "total_pnl": round(total_pnl, 2),
        "total_return": round(total_pnl / initial_cash, 6) if initial_cash > _EPS else 0.0,
        "realized_trading_pnl": round(realized_total, 2),
        "unrealized_pnl": round(unrealized_total, 2),
        "dividend_income": round(dividend_total, 2),
        "split_cash_pnl": round(split_cash_pnl_total, 2),
        "reconciliation_residual": round(residual, 2),
    }

    rows: list[dict[str, Any]] = []
    denom = max(initial_cash, _EPS)
    for b in per_symbol.values():
        net_pnl = (
            b["realized_pnl"] + b["unrealized_pnl"] + b["dividend_income"] + b["split_cash_pnl"]
        )
        rows.append(
            {
                "symbol": b["symbol"],
                "status": b["status"],
                "current_shares": b["current_shares"],
                "current_weight": b["current_weight"],
                "realized_pnl": round(b["realized_pnl"], 2),
                "unrealized_pnl": round(b["unrealized_pnl"], 2),
                "dividend_income": round(b["dividend_income"], 2),
                "split_cash_pnl": round(b["split_cash_pnl"], 2),
                "net_pnl": round(net_pnl, 2),
                "return_contribution": round(net_pnl / denom, 6),
                "friction_paid": round(b["friction_paid"], 2),
                "traded_notional": round(b["traded_notional"], 2),
                "fills_count": b["fills_count"],
            }
        )

    rows.sort(key=lambda r: (-abs(float(r["net_pnl"])), str(r["symbol"])))
    cap = max(1, min(int(top_symbols_limit), MAX_TOP_SYMBOLS))
    bounded_rows = rows[:cap]
    symbol_attribution = {
        "items": bounded_rows,
        "total_symbols": len(rows),
        "omitted_symbols": max(0, len(rows) - len(bounded_rows)),
    }
    return pnl_bridge, symbol_attribution


def _compute_execution_activity(
    ordered_nav: list[dict[str, Any]],
    fills: Sequence[Mapping[str, Any]],
    orders: Sequence[Mapping[str, Any]],
    corporate_actions: Sequence[Mapping[str, Any]],
    periods_per_year: float,
) -> dict[str, Any]:
    rebalance_ids = {
        str(item["rebalance_id"])
        for seq in (orders, fills)
        for item in seq
        if item.get("rebalance_id")
    }
    rejected_count = sum(1 for o in orders if str(o.get("status", "")).lower() == "rejected")
    orders_total = len(orders)
    turnovers = [float(row.get("turnover", 0.0)) for row in ordered_nav]
    total_turnover = sum(turnovers)
    positive_turnovers = [t for t in turnovers if t > _EPS]
    avg_reb_turnover = (
        round(sum(positive_turnovers) / len(positive_turnovers), 6) if positive_turnovers else 0.0
    )
    ann_turnover: float | None = None
    if len(ordered_nav) >= 2:
        years = max((len(ordered_nav) - 1) / periods_per_year, 1e-9)
        ann_turnover = round(total_turnover / years, 4)

    return {
        "rebalance_count": len(rebalance_ids),
        "fills_count": len(fills),
        "orders_total": orders_total,
        "orders_rejected": rejected_count,
        "rejection_rate": round(rejected_count / orders_total, 4) if orders_total > 0 else 0.0,
        "total_turnover": round(total_turnover, 6),
        "avg_rebalance_turnover": avg_reb_turnover,
        "annualized_turnover": ann_turnover,
        "corporate_actions_count": len(corporate_actions),
    }


def _describe_history_coverage(
    *,
    fills: Sequence[Mapping[str, Any]],
    orders: Sequence[Mapping[str, Any]],
    corporate_actions: Sequence[Mapping[str, Any]],
    rows_limit: int | None,
) -> dict[str, Any]:
    """Disclose whether capped ledger reads reached their row limit.

    Ledger reads are newest-first with ``LIMIT``, so a table that returns exactly ``rows_limit``
    rows may have dropped older rows. ``None`` means the caller read the tables uncapped.
    """
    if rows_limit is None:
        return {"rows_limit": None, "complete": True, "truncated_tables": []}
    rows_by_table = {
        "fills": len(fills),
        "orders": len(orders),
        "corporate_actions": len(corporate_actions),
    }
    truncated = [name for name, count in rows_by_table.items() if count >= rows_limit]
    return {
        "rows_limit": rows_limit,
        "complete": not truncated,
        "truncated_tables": truncated,
    }


def compute_paper_performance(
    *,
    account: PortfolioAccount,
    nav_history: Sequence[Mapping[str, Any]],
    fills: Sequence[Mapping[str, Any]],
    orders: Sequence[Mapping[str, Any]],
    corporate_actions: Sequence[Mapping[str, Any]],
    benchmark_history: Mapping[str, Any] | None = None,
    benchmark_ticker: str | None = None,
    benchmark_source: str = "market_default",
    benchmark_unavailable: bool = False,
    risk_free_rate_annual: float = 0.0,
    top_symbols_limit: int = DEFAULT_TOP_SYMBOLS,
    history_rows_limit: int | None = None,
) -> dict[str, Any]:
    """Assemble full performance, benchmark-relative, P&L bridge, and cost attribution."""
    ordered_nav = sorted(
        (dict(row) for row in nav_history if row.get("as_of") and float(row.get("equity", 0)) > 0),
        key=lambda r: str(r["as_of"]),
    )
    periods_per_year = _infer_periods_per_year([str(r["as_of"]) for r in ordered_nav])
    bm_map = _build_benchmark_map(benchmark_history)

    portfolio_metrics = _compute_portfolio_metrics(account, ordered_nav, periods_per_year)
    benchmark_comparison, equity_curve = _compute_benchmark_comparison(
        ordered_nav,
        bm_map,
        benchmark_ticker=benchmark_ticker,
        benchmark_source=benchmark_source,
        benchmark_unavailable=benchmark_unavailable,
        risk_free_rate_annual=risk_free_rate_annual,
    )
    pnl_bridge, symbol_attribution = _compute_pnl_and_symbol_attribution(
        account,
        fills,
        corporate_actions,
        top_symbols_limit=top_symbols_limit,
    )
    cost_attribution = compute_cost_attribution(
        [dict(f) for f in fills], initial_cash=float(account.initial_cash)
    )
    execution_activity = _compute_execution_activity(
        ordered_nav, fills, orders, corporate_actions, periods_per_year
    )
    ledger_history = _describe_history_coverage(
        fills=fills,
        orders=orders,
        corporate_actions=corporate_actions,
        rows_limit=history_rows_limit,
    )

    return {
        "account_id": account.account_id,
        "market": account.market,
        "portfolio_metrics": portfolio_metrics,
        "benchmark_comparison": benchmark_comparison,
        "pnl_bridge": pnl_bridge,
        "cost_attribution": cost_attribution,
        "execution_activity": execution_activity,
        "symbol_attribution": symbol_attribution,
        "equity_curve": equity_curve,
        "ledger_history": ledger_history,
    }
