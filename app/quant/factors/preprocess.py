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
zeros. A sector too small to hold a mean of its own is not such a case: on that
date it shares a reference group with the other small sectors, so its stocks are
still scored (see :func:`neutralize_cross_sectional`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
import pandas as pd

# Normal-consistency scale factor: 1.4826 * MAD ~= std for Gaussian data.
_MAD_NORMAL_SCALE = 1.4826
_EPS = 1e-12

# A sector is demeaned on its own only while at least this many of its stocks are
# present on the date: two is the smallest count that has a within-sector mean.
DEFAULT_MIN_GROUP_SIZE = 2
# How the reference group of small sectors is named in summaries.
POOLED_GROUP_LABEL = "__pooled__"
# Longest pooled-symbol list a summary carries; the pooled count is never truncated.
POOLED_SYMBOL_LIST_CAP = 20

# A group is keyed by (kind, name), so no sector name can collide with the reference group.
_GroupKey = tuple[str, str]
_POOLED_KEY: _GroupKey = ("pooled", POOLED_GROUP_LABEL)
_UNASSIGNED_SECTOR = "__OTHER__"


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
        raise ValueError(f"Expected 0 <= lower < upper <= 1.0, got ({lower}, {upper})")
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


def _check_min_group_size(min_group_size: int) -> None:
    if min_group_size < 1:
        raise ValueError(f"min_group_size must be at least 1, got {min_group_size}")


def _resolve_groups(
    symbols: Sequence[str],
    sectors: Mapping[str, str],
    *,
    min_group_size: int,
) -> list[_GroupKey]:
    """Name the group whose mean is removed from each symbol on one date.

    Sectors with at least ``min_group_size`` stocks present keep their own mean.
    Every other stock joins the reference group, so no stock is left in a group of
    its own, which a sector dummy would fit exactly. Should the reference group
    itself fall short of the minimum, the smallest sector joins it (ties broken by
    label order) until it does not.
    """
    members: dict[str, list[int]] = {}
    for idx, sym in enumerate(symbols):
        members.setdefault(sectors.get(sym, _UNASSIGNED_SECTOR), []).append(idx)

    pooled: list[int] = []
    retained: dict[str, list[int]] = {}
    for label in sorted(members):
        indices = members[label]
        if len(indices) >= min_group_size:
            retained[label] = indices
        else:
            pooled.extend(indices)
    while pooled and len(pooled) < min_group_size and retained:
        smallest = min(retained, key=lambda label: (len(retained[label]), label))
        pooled.extend(retained.pop(smallest))

    groups = [_POOLED_KEY] * len(symbols)
    for label, indices in retained.items():
        for idx in indices:
            groups[idx] = ("sector", label)
    return groups


def _build_design_matrix(
    n: int,
    *,
    group_keys: Sequence[_GroupKey] | None,
    exposure_rows: list[np.ndarray],
) -> np.ndarray:
    """Assemble the cross-sectional OLS design matrix for one date.

    ``group_keys`` holds the group of every symbol on the date and yields one dummy
    per group with no intercept. That is the one-dummy-per-sector design of a
    cross-section without a reference group. ``None`` means the cross-section is
    not split by sector, and a single intercept is used instead.
    """
    cols: list[np.ndarray] = []
    if group_keys is None:
        cols.append(np.ones(n, dtype=float))
    else:
        for group in sorted(set(group_keys)):
            cols.append(np.array([1.0 if key == group else 0.0 for key in group_keys], dtype=float))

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
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
) -> pd.DataFrame:
    """Remove linear sector and/or risk-exposure effects via per-date OLS residuals.

    Symbols missing any required exposure on date ``t`` are excluded on date
    ``t`` (yielding ``NaN`` rather than zero-imputed exposure). Dates with
    insufficient degrees of freedom (``n_valid <= rank(X)``) yield ``NaN``.

    A sector is demeaned on its own only while at least ``min_group_size`` of its
    stocks are present on the date; the stocks of smaller sectors share one
    reference group. A one-stock sector would otherwise be fitted exactly and
    score zero, and a cross-section of nothing but one-stock sectors would have
    no residual degrees of freedom at all. ``min_group_size=1`` restores one
    dummy per sector, however small.
    """
    _check_min_group_size(min_group_size)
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
        group_keys = (
            _resolve_groups(valid_symbols, sectors, min_group_size=min_group_size)
            if sectors is not None
            else None
        )

        design = _build_design_matrix(n_valid, group_keys=group_keys, exposure_rows=exp_rows)
        rank = int(np.linalg.matrix_rank(design))
        if n_valid <= rank:
            continue

        y_valid = y_row[valid_indices]
        coef, *_ = np.linalg.lstsq(design, y_valid, rcond=None)
        out[row_idx, valid_indices] = y_valid - design @ coef

    return pd.DataFrame(out, index=cleaned.index, columns=cleaned.columns)


def sector_neutralization_summary(
    symbols: Sequence[str],
    sectors: Mapping[str, str],
    *,
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
) -> dict[str, Any]:
    """Describe how sector neutralization groups ``symbols`` on a single date.

    The result is JSON-ready. ``group_sizes`` gives the sectors that keep their
    own mean and the reference group of the rest, ``pooled_symbol_count`` and
    ``pooled_share`` say how much of the cross-section that group holds, and
    ``pooled_symbols`` names its stocks (capped at ``POOLED_SYMBOL_LIST_CAP``).
    """
    _check_min_group_size(min_group_size)
    symbol_list = [str(sym) for sym in symbols]
    group_keys = _resolve_groups(symbol_list, sectors, min_group_size=min_group_size)

    sizes: dict[_GroupKey, int] = {}
    for key in group_keys:
        sizes[key] = sizes.get(key, 0) + 1
    group_sizes = {
        (POOLED_GROUP_LABEL if key[0] == "pooled" else key[1]): size
        for key, size in sorted(sizes.items())
    }
    pooled = sorted(sym for sym, key in zip(symbol_list, group_keys) if key[0] == "pooled")
    total = len(symbol_list)
    return {
        "min_group_size": min_group_size,
        "symbol_count": total,
        "group_sizes": group_sizes,
        "pooled_symbol_count": len(pooled),
        "pooled_share": round(len(pooled) / total, 4) if total else 0.0,
        "pooled_symbols": pooled[:POOLED_SYMBOL_LIST_CAP],
    }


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
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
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
            min_group_size=min_group_size,
        )

    if standardize == "zscore":
        result = zscore_cross_sectional(result, min_valid=min_valid)
    elif standardize == "rank":
        result = rank_cross_sectional(result, center=True, min_valid=min_valid)
    elif standardize != "none":
        raise ValueError(f"Unknown standardize method: {standardize!r}")

    return result
