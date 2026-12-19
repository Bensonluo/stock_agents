"""Alphalens-grade cross-sectional factor evaluation and diagnostics.

Reuses the repository's canonical IC/ICIR and Newey-West HAC statistics
(``app.analysis.ic``) and adds:
- Multi-horizon IC decay (with next-open execution to avoid overnight look-ahead).
- Rank-quantile forward return breakdown, long-short spread, and monotonicity.
- Factor rank autocorrelation and top-quantile membership turnover.
- The rank IC read again by calendar month and by year.
- Cross-factor average Spearman correlation matrix for redundancy auditing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.analysis.ic import MIN_IC_SYMBOLS, ic_summary
from app.quant.data.panel import MarketPanel, RebalanceFreq


def _spearman_pair(x: pd.Series, y: pd.Series, *, min_obs: int) -> float | None:
    both = pd.DataFrame({"x": x, "y": y}).replace([np.inf, -np.inf], np.nan).dropna()
    if len(both) < min_obs:
        return None
    if both["x"].nunique() < 2 or both["y"].nunique() < 2:
        return None
    rho = both["x"].corr(both["y"], method="spearman")
    return None if pd.isna(rho) else float(rho)


def compute_factor_ic_series(
    factor: pd.DataFrame,
    forward_returns: pd.DataFrame,
    *,
    min_symbols: int = MIN_IC_SYMBOLS,
) -> pd.Series:
    """Per-date cross-sectional Spearman rank IC between ``factor`` and ``forward_returns``."""
    common_dates = factor.index.intersection(forward_returns.index)
    common_syms = factor.columns.intersection(forward_returns.columns)
    f_aligned = factor.loc[common_dates, common_syms]
    r_aligned = forward_returns.loc[common_dates, common_syms]

    values: list[float] = []
    for dt in common_dates:
        rho = _spearman_pair(f_aligned.loc[dt], r_aligned.loc[dt], min_obs=min_symbols)
        values.append(np.nan if rho is None else rho)
    return pd.Series(values, index=common_dates, dtype=float, name="rank_ic")


def ic_calendar(ic_series: pd.Series, *, nw_lags: int | None = None) -> dict[str, list[Any]]:
    """The rank IC read again by calendar month and by year.

    A mean over the whole window is one number over every year and every
    month of it; the way Alphalens' monthly IC heatmap reads a factor, these
    rows state when the IC was made. A year's row reads its runs through
    ``ic_summary`` (mean IC, the share of runs that were positive and the
    t-statistic with its Newey-West reading); a month's cell states its mean
    IC and its runs alone, since a month holds too few runs for a
    t-statistic to say much. A period the IC never states a value for is
    left out, so a factor with no IC reads two empty lists.
    """
    stated = ic_series.replace([np.inf, -np.inf], np.nan).dropna()
    if stated.empty:
        return {"yearly": [], "monthly": []}

    yearly: list[dict[str, Any]] = []
    for year, part in stated.groupby(stated.index.year):
        summary = ic_summary([float(v) for v in part.to_numpy()], nw_lags=nw_lags)
        if summary is None:
            continue
        yearly.append(
            {
                "year": int(year),
                "runs": summary["runs"],
                "ic_mean": summary["ic_mean"],
                "ic_positive_rate": summary["ic_positive_rate"],
                "t_stat": summary["t_stat"],
                "t_stat_nw": summary.get("t_stat_nw"),
            }
        )

    monthly: list[dict[str, Any]] = []
    for month, part in stated.groupby(stated.index.strftime("%Y-%m")):
        monthly.append(
            {
                "month": str(month),
                "runs": int(len(part)),
                "ic_mean": round(float(part.mean()), 6),
            }
        )
    return {"yearly": yearly, "monthly": monthly}


def _assign_quantile_buckets(series: pd.Series, n_quantiles: int) -> pd.Series:
    """Map finite values into deterministic 1..n_quantiles buckets using average ranks."""
    valid = series.replace([np.inf, -np.inf], np.nan).dropna()
    n = len(valid)
    if n < n_quantiles or valid.nunique() < 2:
        return pd.Series(dtype=int)
    ranks = valid.rank(method="average")
    buckets = np.floor((ranks - 1.0) / n * n_quantiles).astype(int)
    buckets = np.clip(buckets, 0, n_quantiles - 1) + 1
    return pd.Series(buckets.to_numpy(), index=valid.index, dtype=int)


def _quantile_analysis(
    factor: pd.DataFrame,
    forward_returns: pd.DataFrame,
    *,
    n_quantiles: int = 5,
) -> dict[str, Any]:
    """Mean forward returns by factor quantile, long-short spread, and monotonicity."""
    common_dates = factor.index.intersection(forward_returns.index)
    common_syms = factor.columns.intersection(forward_returns.columns)

    q_returns: dict[int, list[float]] = {q: [] for q in range(1, n_quantiles + 1)}
    ls_spreads: list[float] = []

    for dt in common_dates:
        f_row = factor.loc[dt, common_syms]
        r_row = forward_returns.loc[dt, common_syms]
        pair = pd.DataFrame({"f": f_row, "r": r_row}).replace([np.inf, -np.inf], np.nan).dropna()
        if len(pair) < n_quantiles:
            continue
        buckets = _assign_quantile_buckets(pair["f"], n_quantiles)
        if buckets.empty:
            continue
        grouped = pair.loc[buckets.index, "r"].groupby(buckets).mean()
        if len(grouped) < n_quantiles:
            continue
        for q in range(1, n_quantiles + 1):
            q_returns[q].append(float(grouped.loc[q]))
        ls_spreads.append(float(grouped.loc[n_quantiles] - grouped.loc[1]))

    if not ls_spreads:
        return {
            "n_quantiles": n_quantiles,
            "periods": 0,
            "mean_returns": {},
            "long_short_mean": None,
            "long_short_t_stat": None,
            "monotonicity": None,
        }

    means = {q: round(float(np.mean(vals)), 6) for q, vals in q_returns.items()}
    ls_arr = np.asarray(ls_spreads, dtype=float)
    ls_mean = float(np.mean(ls_arr))
    ls_std = float(np.std(ls_arr, ddof=1)) if len(ls_arr) > 1 else None
    ls_t = (
        round(ls_mean / (ls_std / np.sqrt(len(ls_arr))), 4)
        if ls_std is not None and ls_std > 1e-12
        else None
    )

    q_idx = pd.Series(list(range(1, n_quantiles + 1)), dtype=float)
    q_vals = pd.Series([means[q] for q in range(1, n_quantiles + 1)], dtype=float)
    mono = q_idx.corr(q_vals, method="spearman")

    return {
        "n_quantiles": n_quantiles,
        "periods": len(ls_spreads),
        "mean_returns": {f"Q{q}": means[q] for q in range(1, n_quantiles + 1)},
        "long_short_mean": round(ls_mean, 6),
        "long_short_t_stat": ls_t,
        "monotonicity": None if pd.isna(mono) else round(float(mono), 4),
    }


def _turnover_diagnostics(
    factor: pd.DataFrame,
    *,
    n_quantiles: int = 5,
    min_symbols: int = MIN_IC_SYMBOLS,
) -> dict[str, float | None]:
    """Lag-1/Lag-5 cross-sectional rank autocorrelation and top-quantile turnover."""
    autocorr_1: list[float] = []
    autocorr_5: list[float] = []
    top_turnover: list[float] = []

    top_sets: list[set[str] | None] = []
    for dt in factor.index:
        buckets = _assign_quantile_buckets(factor.loc[dt], n_quantiles)
        top_sets.append(
            set(buckets[buckets == n_quantiles].index.astype(str)) if not buckets.empty else None
        )

    for i in range(1, len(factor.index)):
        rho1 = _spearman_pair(factor.iloc[i], factor.iloc[i - 1], min_obs=min_symbols)
        if rho1 is not None:
            autocorr_1.append(rho1)
        prev_top, curr_top = top_sets[i - 1], top_sets[i]
        if prev_top and curr_top:
            retained = len(prev_top & curr_top) / len(prev_top)
            top_turnover.append(1.0 - retained)
        if i >= 5:
            rho5 = _spearman_pair(factor.iloc[i], factor.iloc[i - 5], min_obs=min_symbols)
            if rho5 is not None:
                autocorr_5.append(rho5)

    return {
        "rank_autocorr_1d": round(float(np.mean(autocorr_1)), 4) if autocorr_1 else None,
        "rank_autocorr_5d": round(float(np.mean(autocorr_5)), 4) if autocorr_5 else None,
        "top_quantile_turnover_1d": (
            round(float(np.mean(top_turnover)), 4) if top_turnover else None
        ),
    }


def evaluate_factor(
    factor: pd.DataFrame,
    panel: MarketPanel,
    *,
    horizons: Sequence[int] = (1, 5, 10, 20),
    n_quantiles: int = 5,
    execution: Literal["next_open", "close"] = "next_open",
    rebalance_freq: RebalanceFreq | None = None,
    factor_name: str = "factor",
    min_symbols: int = MIN_IC_SYMBOLS,
) -> dict[str, Any]:
    """Produce an Alphalens-style multi-horizon tearsheet for one cross-sectional factor."""
    if n_quantiles < 2:
        raise ValueError(f"n_quantiles must be >= 2, got {n_quantiles}")

    aligned = factor.reindex(index=panel.dates, columns=panel.close.columns).astype(float)
    eval_dates = (
        panel.rebalance_dates(rebalance_freq) if rebalance_freq is not None else panel.dates
    )
    eval_factor = aligned.loc[eval_dates]

    tradable = panel.tradable_mask().loc[eval_dates]
    finite_mask = np.isfinite(eval_factor) & tradable
    tradable_counts = tradable.sum(axis=1)
    valid_days = tradable_counts > 0
    mean_coverage = (
        round(float((finite_mask.sum(axis=1)[valid_days] / tradable_counts[valid_days]).mean()), 4)
        if bool(valid_days.any())
        else 0.0
    )

    by_horizon: dict[int, dict[str, Any]] = {}
    for horizon in horizons:
        fwd = panel.forward_returns(horizon, execution=execution).loc[eval_dates]
        ic_series = compute_factor_ic_series(eval_factor, fwd, min_symbols=min_symbols)
        valid_ics = [float(v) for v in ic_series.dropna().to_numpy()]
        nw_lags = max(horizon - 1, 1) if rebalance_freq is None else 1
        by_horizon[int(horizon)] = {
            "ic": ic_summary(valid_ics, nw_lags=nw_lags),
            "ic_calendar": ic_calendar(ic_series, nw_lags=nw_lags),
            "quantiles": _quantile_analysis(eval_factor, fwd, n_quantiles=n_quantiles),
        }

    return {
        "factor_name": factor_name,
        "execution": execution,
        "rebalance_freq": rebalance_freq,
        "evaluated_dates": int(len(eval_dates)),
        "mean_coverage": mean_coverage,
        "turnover": _turnover_diagnostics(
            eval_factor, n_quantiles=n_quantiles, min_symbols=min_symbols
        ),
        "by_horizon": by_horizon,
    }


def factor_correlation_matrix(
    factors: Mapping[str, pd.DataFrame],
    *,
    min_symbols: int = MIN_IC_SYMBOLS,
) -> pd.DataFrame:
    """Mean cross-sectional Spearman rank correlation matrix across factors."""
    names = sorted(factors)
    if not names:
        return pd.DataFrame()

    mat = pd.DataFrame(np.nan, index=names, columns=names, dtype=float)
    for i, left_name in enumerate(names):
        mat.loc[left_name, left_name] = 1.0
        left = factors[left_name]
        for j in range(i + 1, len(names)):
            right_name = names[j]
            right = factors[right_name]
            common_dates = left.index.intersection(right.index)
            common_syms = left.columns.intersection(right.columns)
            corrs: list[float] = []
            for dt in common_dates:
                rho = _spearman_pair(
                    left.loc[dt, common_syms], right.loc[dt, common_syms], min_obs=min_symbols
                )
                if rho is not None:
                    corrs.append(rho)
            mean_corr = round(float(np.mean(corrs)), 6) if corrs else np.nan
            mat.loc[left_name, right_name] = mean_corr
            mat.loc[right_name, left_name] = mean_corr
    return mat
