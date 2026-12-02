"""Zero-lookahead multi-factor alpha combination and symmetric orthogonalization.

Supports:
- ``equal``: equal-weighted mean over available standardized factors.
- ``static``: explicit user-defined factor weights.
- ``rolling_ic`` / ``rolling_icir``: strictly purged rolling Rank-IC / ICIR
  weighting with Bayesian shrinkage toward equal weight.  On date ``t``, only
  IC observations whose forward return has fully realized by bar ``t`` close
  (``s <= t - purge_bars``) enter the weighting window — mathematically
  eliminating look-ahead leakage.
- ``orthogonalized_equal``: Klein-Chow / Lowdin symmetric orthogonalization
  (``F @ S^{-1/2}``), which removes cross-factor collinearity independently of
  factor ordering before combination.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel
from app.quant.factors.evaluation import compute_factor_ic_series
from app.quant.factors.preprocess import rank_cross_sectional, zscore_cross_sectional

CombineMethod = Literal[
    "equal",
    "static",
    "rolling_ic",
    "rolling_icir",
    "orthogonalized_equal",
]


@dataclass(frozen=True)
class CombinedAlpha:
    """Output of multi-factor alpha combination with full weight audit trail."""

    score: pd.DataFrame
    weights: pd.DataFrame
    method: str
    purge_bars: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


def _align_factor_dict(
    factors: Mapping[str, pd.DataFrame],
) -> tuple[list[str], pd.DatetimeIndex, pd.Index, dict[str, pd.DataFrame]]:
    if not factors:
        raise ValueError("At least one factor is required")
    names = sorted(str(name) for name in factors)
    first = factors[names[0]]
    dates = first.index
    symbols = first.columns
    for name in names[1:]:
        dates = dates.union(factors[name].index)
        symbols = symbols.union(factors[name].columns)
    dates = dates.sort_values()
    symbols = symbols.sort_values()
    aligned = {
        name: factors[name]
        .reindex(index=dates, columns=symbols)
        .replace([np.inf, -np.inf], np.nan)
        .astype(float)
        for name in names
    }
    return names, dates, symbols, aligned


def symmetric_orthogonalize(
    factors: Mapping[str, pd.DataFrame],
    *,
    min_valid: int | None = None,
    eps: float = 1e-6,
) -> dict[str, pd.DataFrame]:
    """Lowdin symmetric orthogonalization per date (order-invariant).

    For each cross-section, standardizes the ``K`` factor columns on symbols
    where all ``K`` factors are finite, forms ``S = Z^T Z / (n - 1)``, and
    projects ``Z_orth = Z @ S^{-1/2}`` via eigendecomposition with eigenvalue
    floor ``eps``.  Sorting factor names ensures exact order invariance.
    """
    names, dates, symbols, aligned = _align_factor_dict(factors)
    k = len(names)
    if k == 1:
        return {names[0]: zscore_cross_sectional(aligned[names[0]])}

    req_valid = min_valid if min_valid is not None else max(k + 2, 5)
    stack = np.stack([aligned[n].to_numpy() for n in names], axis=-1)  # (T, N, K)
    out = np.full_like(stack, np.nan)

    for t in range(len(dates)):
        mat = stack[t]  # (N, K)
        valid = np.all(np.isfinite(mat), axis=1)
        n_valid = int(valid.sum())
        if n_valid < req_valid:
            continue
        sub = mat[valid]
        means = np.mean(sub, axis=0)
        stds = np.std(sub, axis=0, ddof=1)
        if np.any(stds <= 1e-12):
            continue
        z = (sub - means) / stds
        gram = (z.T @ z) / (n_valid - 1)
        eigvals, eigvecs = np.linalg.eigh(gram)
        eigvals = np.maximum(eigvals, eps)
        inv_sqrt = (eigvecs * (1.0 / np.sqrt(eigvals))) @ eigvecs.T
        out[t, valid, :] = z @ inv_sqrt

    return {
        name: pd.DataFrame(out[:, :, idx], index=dates, columns=symbols, dtype=float)
        for idx, name in enumerate(names)
    }


def _weighted_blend(
    aligned: dict[str, pd.DataFrame],
    names: list[str],
    weights_df: pd.DataFrame,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
) -> pd.DataFrame:
    """Combine factors with per-date weights, renormalizing across available factors."""
    stack = np.stack([aligned[n].to_numpy() for n in names], axis=-1)  # (T, N, K)
    w = weights_df[names].to_numpy()[:, np.newaxis, :]  # (T, 1, K)
    finite = np.isfinite(stack)
    safe_vals = np.where(finite, stack, 0.0)
    eff_w = np.where(finite, w, 0.0)

    denom = np.sum(np.abs(eff_w), axis=-1)
    numer = np.sum(safe_vals * eff_w, axis=-1)
    with np.errstate(divide="ignore", invalid="ignore"):
        blended = np.where(denom > 1e-12, numer / denom, np.nan)
    return pd.DataFrame(blended, index=dates, columns=symbols, dtype=float)


def _rolling_ic_weights(
    aligned: dict[str, pd.DataFrame],
    names: list[str],
    panel: MarketPanel,
    *,
    dates: pd.DatetimeIndex,
    method: Literal["rolling_ic", "rolling_icir"],
    horizon: int,
    lookback: int,
    min_periods: int,
    shrink_k: float,
    execution: Literal["next_open", "close"],
    allow_negative: bool,
) -> tuple[pd.DataFrame, int]:
    """Compute strictly purged rolling IC/ICIR factor weights with shrinkage."""
    if horizon <= 0 or lookback <= 0:
        raise ValueError("horizon and lookback must be positive")
    fwd = panel.forward_returns(horizon, execution=execution)
    ic_df = pd.DataFrame(
        {name: compute_factor_ic_series(aligned[name], fwd).reindex(dates) for name in names},
        index=dates,
    )

    # Exact realization boundary:
    # next_open fwd[s] = open[s + horizon + 1] / open[s + 1] - 1 -> realized at bar s + horizon + 1
    # close     fwd[s] = close[s + horizon]    / close[s]    - 1 -> realized at bar s + horizon
    purge_bars = horizon + 1 if execution == "next_open" else horizon
    k = len(names)
    equal = np.full(k, 1.0 / k, dtype=float)
    ic_arr = ic_df[names].to_numpy()
    weights_arr = np.tile(equal, (len(dates), 1))

    for t in range(len(dates)):
        end_excl = t - purge_bars + 1
        if end_excl <= 0:
            continue
        start_incl = max(0, end_excl - lookback)
        window = ic_arr[start_incl:end_excl]  # (W, K)

        counts = np.sum(np.isfinite(window), axis=0)
        n_min = int(np.min(counts))
        if n_min < min_periods:
            continue

        raw_scores = np.zeros(k, dtype=float)
        for j in range(k):
            col = window[:, j]
            valid = col[np.isfinite(col)]
            mean_ic = float(np.mean(valid))
            if method == "rolling_ic":
                score = mean_ic
            else:
                std_ic = float(np.std(valid, ddof=1)) if len(valid) > 1 else 0.0
                score = mean_ic / std_ic if std_ic > 1e-12 else 0.0
            raw_scores[j] = score if allow_negative else max(score, 0.0)

        norm = float(np.sum(np.abs(raw_scores)))
        if norm <= 1e-12:
            continue
        target = raw_scores / norm
        lam = n_min / (n_min + shrink_k) if shrink_k > 0 else 1.0
        weights_arr[t] = (1.0 - lam) * equal + lam * target

    return pd.DataFrame(weights_arr, index=dates, columns=names, dtype=float), purge_bars


def combine_factors(
    factors: Mapping[str, pd.DataFrame],
    *,
    method: CombineMethod = "equal",
    panel: MarketPanel | None = None,
    static_weights: Mapping[str, float] | None = None,
    horizon: int = 5,
    lookback: int = 60,
    min_periods: int = 20,
    shrink_k: float = 20.0,
    execution: Literal["next_open", "close"] = "next_open",
    allow_negative: bool = False,
    standardize: Literal["zscore", "rank"] | None = "zscore",
) -> CombinedAlpha:
    """Combine multiple cross-sectional factors into one composite alpha score."""
    names, dates, symbols, aligned = _align_factor_dict(factors)
    k = len(names)
    purge_bars = 0

    if method == "equal":
        weights_df = pd.DataFrame(1.0 / k, index=dates, columns=names, dtype=float)
        work = aligned
    elif method == "static":
        if not static_weights:
            raise ValueError("static_weights must be provided when method='static'")
        vec = np.array([float(static_weights.get(n, 0.0)) for n in names], dtype=float)
        total = float(np.sum(np.abs(vec)))
        if total <= 1e-12:
            raise ValueError("static_weights must have non-zero total magnitude")
        vec = vec / total
        weights_df = pd.DataFrame(np.tile(vec, (len(dates), 1)), index=dates, columns=names)
        work = aligned
    elif method == "orthogonalized_equal":
        work = symmetric_orthogonalize(aligned)
        weights_df = pd.DataFrame(1.0 / k, index=dates, columns=names, dtype=float)
    elif method in ("rolling_ic", "rolling_icir"):
        if panel is None:
            raise ValueError(f"panel is required for method={method!r}")
        weights_df, purge_bars = _rolling_ic_weights(
            aligned,
            names,
            panel,
            dates=dates,
            method=method,
            horizon=horizon,
            lookback=lookback,
            min_periods=min_periods,
            shrink_k=shrink_k,
            execution=execution,
            allow_negative=allow_negative,
        )
        work = aligned
    else:
        raise ValueError(f"Unknown combination method: {method!r}")

    score = _weighted_blend(work, names, weights_df, dates, symbols)
    if standardize == "zscore":
        score = zscore_cross_sectional(score)
    elif standardize == "rank":
        score = rank_cross_sectional(score, center=True)
    elif standardize is not None:
        raise ValueError(f"Unknown standardize mode: {standardize!r}")

    return CombinedAlpha(
        score=score,
        weights=weights_df,
        method=method,
        purge_bars=purge_bars,
        metadata={
            "factors": names,
            "horizon": horizon if method in ("rolling_ic", "rolling_icir") else None,
            "lookback": lookback if method in ("rolling_ic", "rolling_icir") else None,
            "execution": execution if method in ("rolling_ic", "rolling_icir") else None,
        },
    )
