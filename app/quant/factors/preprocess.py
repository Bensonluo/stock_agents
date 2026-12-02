"""Cross-sectional factor preprocessing and neutralization.

Every transformation operates strictly row-by-row (date-by-date) across the
universe so bar ``t`` can never leak information from bar ``t+1``.

Standard institutional ordering:
1. Winsorize outliers (MAD or quantile clipping) so extreme values do not
   distort OLS neutralization slopes.
2. Neutralize against sector dummies and/or continuous risk exposures (size,
   beta, volatility) via cross-sectional OLS residualization.
3. Standardize cross-sectionally (Z-score or symmetric centered rank).

Guards follow the codebase's honest-refusal convention: under-populated,
zero-dispersion, or rank-deficient dates yield ``NaN`` rather than fabricated
zeros.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

import numpy as np
import pandas as pd

# Normal-consistency scale factor: 1.4826 * MAD ~= std for Gaussian data.
_MAD_NORMAL_SCALE = 1.4826
_EPS = 1e-12


def _sanitize_factor(factor: pd.DataFrame) -> pd.DataFrame:
    """Return a float64 copy with non-finite values coerced to NaN."""
    cleaned = factor.astype(float).copy()
    arr = cleaned.to_numpy(copy=True)
    arr[~np.isfinite(arr)] = np.nan
    return pd.DataFrame(arr, index=cleaned.index, columns=cleaned.columns)


def winsorize_mad(
    factor: pd.DataFrame,
    *,
    n_mad: float = 3.0,
    min_valid: int = 3,
) -> pd.DataFrame:
    """Clip cross-sectional outliers outside ``median +/- n_mad * 1.4826 * MAD``.

    Rows with ``MAD == 0`` (e.g. >50% tied values) or fewer than ``min_valid``
    finite observations are returned unclipped rather than collapsed to NaN.
    """
    if n_mad <= 0:
        raise ValueError(f"n_mad must be positive, got {n_mad}")
    cleaned = _sanitize_factor(factor)
    values = cleaned.to_numpy(copy=True)

    for row_idx in range(values.shape[0]):
        row = values[row_idx]
        valid = np.isfinite(row)
        if int(valid.sum()) < min_valid:
            continue
        med = float(np.median(row[valid]))
        mad = float(np.median(np.abs(row[valid] - med)))
        scaled = _MAD_NORMAL_SCALE * mad
        if scaled <= _EPS:
            continue
        bound = n_mad * scaled
        row[valid] = np.clip(row[valid], med - bound, med + bound)

    return pd.DataFrame(values, index=cleaned.index, columns=cleaned.columns)


def winsorize_quantile(
    factor: pd.DataFrame,
    *,
    lower: float = 0.01,
    upper: float = 0.99,
    min_valid: int = 3,
) -> pd.DataFrame:
    """Clip cross-sectional values to empirical ``[lower, upper]`` quantiles per date."""
    if not (0.0 <= lower < upper <= 1.0):
        raise ValueError(f"Expected 0 <= lower < upper <= 1, got ({lower}, {upper})")
    cleaned = _sanitize_factor(factor)
    values = cleaned.to_numpy(copy=True)

    for row_idx in range(values.shape[0]):
        row = values[row_idx]
        valid = np.isfinite(row)
        if int(valid.sum()) < min_valid:
            continue
        lo, hi = np.quantile(row[valid], [lower, upper])
        row[valid] = np.clip(row[valid], float(lo), float(hi))

    return pd.DataFrame(values, index=cleaned.index, columns=cleaned.columns)


def zscore_cross_sectional(
    factor: pd.DataFrame,
    *,
    min_valid: int = 3,
) -> pd.DataFrame:
    """Standardize each cross-section to mean 0 and sample std 1 (ddof=1)."""
    cleaned = _sanitize_factor(factor)
    values = cleaned.to_numpy(copy=True)
    out = np.full_like(values, np.nan)

    for row_idx in range(values.shape[0]):
        row = values[row_idx]
        valid = np.isfinite(row)
        count = int(valid.sum())
        if count < min_valid:
            continue
        sample = row[valid]
        std = float(np.std(sample, ddof=1))
        if std <= _EPS:
            continue
        out[row_idx, valid] = (sample - float(np.mean(sample))) / std

    return pd.DataFrame(out, index=cleaned.index, columns=cleaned.columns)


def rank_cross_sectional(
    factor: pd.DataFrame,
    *,
    center: bool = True,
    min_valid: int = 3,
) -> pd.DataFrame:
    """Map each cross-section to symmetric ranks in ``(-1, 1)`` (or ``(0, 1)``)."""
    cleaned = _sanitize_factor(factor)
    out = pd.DataFrame(np.nan, index=cleaned.index, columns=cleaned.columns, dtype=float)

    for dt, row in cleaned.iterrows():
        valid = row.dropna()
        n = len(valid)
        if n < min_valid:
            continue
        pct = (valid.rank(method="average") - 0.5) / n
        out.loc[dt, valid.index] = (2.0 * pct - 1.0) if center else pct

    return out


def _build_design_matrix(
    valid_symbols: list[str],
    *,
    sectors: Mapping[str, str] | None,
    exposure_rows: list[np.ndarray],
) -> np.ndarray:
    """Assemble the cross-sectional OLS design matrix for one date."""
    n = len(valid_symbols)
    cols: list[np.ndarray] = []

    if sectors is not None:
        labels = [sectors.get(sym, "__OTHER__") for sym in valid_symbols]
        unique_groups = sorted(set(labels))
        for group in unique_groups:
            cols.append(np.array([1.0 if lbl == group else 0.0 for lbl in labels], dtype=float))
    else:
        cols.append(np.ones(n, dtype=float))

    for exp_vals in exposure_rows:
        std = float(np.std(exp_vals, ddof=0))
        if std > _EPS:
            cols.append((exp_vals - float(np.mean(exp_vals))) / std)

    return np.column_stack(cols)


def neutralize_cross_sectional(
    factor: pd.DataFrame,
    *,
    sectors: Mapping[str, str] | None = None,
    exposures: Mapping[str, pd.DataFrame] | None = None,
    min_valid: int = 5,
) -> pd.DataFrame:
    """Remove linear sector and/or risk-exposure effects via per-date OLS residuals.

    Symbols missing any required exposure on date ``t`` are excluded on date
    ``t`` (yielding ``NaN`` rather than zero-imputed exposure).  Dates with
    insufficient degrees of freedom (``n_valid <= rank(X)``) yield ``NaN``.
    """
    cleaned = _sanitize_factor(factor)
    if sectors is None and not exposures:
        return cleaned

    symbols = [str(c) for c in cleaned.columns]
    aligned_exposures: list[np.ndarray] = []
    if exposures:
        for exp_df in exposures.values():
            reindexed = _sanitize_factor(
                exp_df.reindex(index=cleaned.index, columns=cleaned.columns)
            )
            aligned_exposures.append(reindexed.to_numpy())

    y_all = cleaned.to_numpy()
    out = np.full_like(y_all, np.nan)

    for row_idx in range(y_all.shape[0]):
        y_row = y_all[row_idx]
        valid = np.isfinite(y_row)
        for exp_arr in aligned_exposures:
            valid &= np.isfinite(exp_arr[row_idx])

        n_valid = int(valid.sum())
        if n_valid < min_valid:
            continue

        valid_indices = np.flatnonzero(valid)
        valid_symbols = [symbols[i] for i in valid_indices]
        exp_rows = [exp_arr[row_idx, valid_indices] for exp_arr in aligned_exposures]

        design = _build_design_matrix(valid_symbols, sectors=sectors, exposure_rows=exp_rows)
        rank = int(np.linalg.matrix_rank(design))
        if n_valid <= rank:
            continue

        y_valid = y_row[valid_indices]
        coef, *_ = np.linalg.lstsq(design, y_valid, rcond=None)
        out[row_idx, valid_indices] = y_valid - design @ coef

    return pd.DataFrame(out, index=cleaned.index, columns=cleaned.columns)


def preprocess_factor(
    raw: pd.DataFrame,
    *,
    winsorize: Literal["mad", "quantile", "none"] = "mad",
    n_mad: float = 3.0,
    quantile_bounds: tuple[float, float] = (0.01, 0.99),
    sectors: Mapping[str, str] | None = None,
    exposures: Mapping[str, pd.DataFrame] | None = None,
    standardize: Literal["zscore", "rank", "none"] = "zscore",
    min_valid: int = 3,
    neutralize_min_valid: int = 5,
) -> pd.DataFrame:
    """Compose the standard cross-sectional pipeline: Winsorize -> Neutralize -> Standardize."""
    result = _sanitize_factor(raw)

    if winsorize == "mad":
        result = winsorize_mad(result, n_mad=n_mad, min_valid=min_valid)
    elif winsorize == "quantile":
        result = winsorize_quantile(
            result,
            lower=quantile_bounds[0],
            upper=quantile_bounds[1],
            min_valid=min_valid,
        )
    elif winsorize != "none":
        raise ValueError(f"Unknown winsorize method: {winsorize!r}")

    if sectors is not None or exposures:
        result = neutralize_cross_sectional(
            result,
            sectors=sectors,
            exposures=exposures,
            min_valid=max(min_valid, neutralize_min_valid),
        )

    if standardize == "zscore":
        result = zscore_cross_sectional(result, min_valid=min_valid)
    elif standardize == "rank":
        result = rank_cross_sectional(result, center=True, min_valid=min_valid)
    elif standardize != "none":
        raise ValueError(f"Unknown standardize method: {standardize!r}")

    return result
