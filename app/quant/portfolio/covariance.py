"""Shrinkage, exponentially-weighted, and sample covariance estimators.

Every estimator guarantees a symmetric, strictly positive-definite covariance
matrix aligned to the input symbols so downstream optimizers (Risk Parity, HRP,
constrained MVO) never fail on ill-conditioned or partially missing return
panels.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

CovMethod = Literal["ledoit_wolf", "sample", "ewm"]
_MIN_EIGENVALUE = 1e-8


def _project_psd(matrix: np.ndarray, *, min_eig: float = _MIN_EIGENVALUE) -> np.ndarray:
    """Symmetrize and project a covariance matrix onto the positive-definite cone."""
    sym = 0.5 * (matrix + matrix.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    clipped = np.maximum(eigvals, min_eig)
    psd = (eigvecs * clipped) @ eigvecs.T
    return 0.5 * (psd + psd.T)


def _ewm_covariance(values: np.ndarray, *, halflife: int) -> np.ndarray:
    """Unbiased exponentially-weighted sample covariance matrix."""
    n_obs, n_assets = values.shape
    alpha = 1.0 - float(np.exp(-np.log(2.0) / halflife))
    exponents = np.arange(n_obs - 1, -1, -1, dtype=float)
    weights = (1.0 - alpha) ** exponents
    weights /= float(np.sum(weights))

    mean = weights @ values
    centered = values - mean
    weighted_cov = (centered * weights[:, np.newaxis]).T @ centered
    denom = 1.0 - float(np.sum(weights**2))
    if denom > 1e-12:
        weighted_cov = weighted_cov / denom
    return weighted_cov.reshape(n_assets, n_assets)


def _pairwise_fallback(returns: pd.DataFrame) -> np.ndarray:
    """Pairwise covariance fallback when complete-case observations are scarce."""
    raw = returns.cov(min_periods=2).to_numpy(dtype=float, copy=True)
    diag = np.diag(raw)
    valid_diag = diag[np.isfinite(diag) & (diag > 0)]
    fallback_var = float(np.median(valid_diag)) if len(valid_diag) > 0 else 1e-4

    raw = np.where(np.isfinite(raw), raw, 0.0)
    for idx in range(raw.shape[0]):
        if raw[idx, idx] <= 0 or not np.isfinite(raw[idx, idx]):
            raw[idx, idx] = fallback_var
    return raw


def estimate_covariance(
    returns: pd.DataFrame,
    *,
    method: CovMethod = "ledoit_wolf",
    annualize: int = 252,
    min_obs: int = 20,
    ewm_halflife: int = 30,
) -> pd.DataFrame:
    """Estimate an annualized symmetric positive-definite covariance matrix.

    Args:
        returns: Daily simple returns frame (``dates x symbols``).
        method: ``"ledoit_wolf"`` (analytical optimal shrinkage via scikit-learn),
            ``"sample"``, or ``"ewm"`` (exponentially weighted).
        annualize: Periods per year scaling factor (252 for daily equity bars).
        min_obs: Minimum complete-case rows before falling back to PSD-projected
            pairwise covariance.
        ewm_halflife: Decay half-life in bars for ``method="ewm"``.
    """
    if returns.empty:
        raise ValueError("returns DataFrame must be non-empty")
    if annualize <= 0:
        raise ValueError(f"annualize must be positive, got {annualize}")
    if ewm_halflife <= 0:
        raise ValueError(f"ewm_halflife must be positive, got {ewm_halflife}")

    symbols = list(returns.columns)
    clean = returns.replace([np.inf, -np.inf], np.nan).astype(float)
    complete = clean.dropna(how="any")

    if len(symbols) == 1:
        col = clean.iloc[:, 0].dropna()
        var = float(col.var(ddof=1)) if len(col) >= 2 else 1e-4
        mat = np.array([[max(var * annualize, _MIN_EIGENVALUE)]], dtype=float)
        return pd.DataFrame(mat, index=symbols, columns=symbols)

    if len(complete) < min_obs:
        daily_cov = _pairwise_fallback(clean)
    else:
        values = complete.to_numpy(dtype=float)
        if method == "ledoit_wolf":
            lw = LedoitWolf(assume_centered=False)
            lw.fit(values)
            daily_cov = np.asarray(lw.covariance_, dtype=float)
        elif method == "sample":
            daily_cov = np.cov(values, rowvar=False, ddof=1)
        elif method == "ewm":
            daily_cov = _ewm_covariance(values, halflife=ewm_halflife)
        else:
            raise ValueError(f"Unknown covariance method: {method!r}")

    psd = _project_psd(daily_cov * float(annualize))
    return pd.DataFrame(psd, index=symbols, columns=symbols, dtype=float)


def correlation_from_covariance(cov: pd.DataFrame) -> pd.DataFrame:
    """Convert a covariance matrix to a bounded correlation matrix with unit diagonal."""
    mat = cov.to_numpy(dtype=float)
    stds = np.sqrt(np.maximum(np.diag(mat), _MIN_EIGENVALUE))
    outer = np.outer(stds, stds)
    corr = np.clip(mat / outer, -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)
    corr = 0.5 * (corr + corr.T)
    return pd.DataFrame(corr, index=cov.index, columns=cov.columns, dtype=float)
