"""Institutional portfolio optimizers: Inverse-Vol, Risk Parity, HRP, and Constrained MVO.

Methods:
- ``inverse_volatility_weights``: 1 / sigma_i projected onto box simplex.
- ``risk_parity_weights``: Spinu (2013) strictly convex log-barrier risk
  budgeting (unique global solution), with SLSQP fallback when box bounds bind.
- ``hierarchical_risk_parity_weights``: Lopez de Prado (2016) tree clustering,
  quasi-diagonalization, and recursive bisection (no covariance inversion).
- ``mean_variance_weights``: Regularized constrained MVO with smooth Huber L1
  turnover penalty, single-name caps, sector caps, and hard turnover bounds.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform

from app.quant.portfolio.covariance import correlation_from_covariance

_EPS = 1e-12
_HUBER_EPS = 1e-4


def _validate_cov(cov: pd.DataFrame) -> tuple[list[str], np.ndarray]:
    if cov.empty or cov.shape[0] != cov.shape[1]:
        raise ValueError("cov must be a non-empty square DataFrame")
    symbols = [str(c) for c in cov.columns]
    mat = cov.to_numpy(dtype=float)
    mat = 0.5 * (mat + mat.T)
    return symbols, mat


def _project_box_simplex(
    raw: np.ndarray,
    *,
    min_weight: float = 0.0,
    max_weight: float = 1.0,
    total: float = 1.0,
) -> np.ndarray:
    """Exact Euclidean projection onto ``{sum(w) = total, min_w <= w_i <= max_w}``."""
    n = len(raw)
    if n * min_weight > total + 1e-9 or n * max_weight < total - 1e-9:
        raise ValueError(
            f"Infeasible box bounds [{min_weight}, {max_weight}] for n={n} assets summing to {total}"
        )
    if n == 1:
        return np.array([total], dtype=float)

    lo = float(np.min(raw - max_weight)) - 1.0
    hi = float(np.max(raw - min_weight)) + 1.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        projected = np.clip(raw - mid, min_weight, max_weight)
        s = float(np.sum(projected))
        if abs(s - total) <= 1e-12:
            return projected
        if s > total:
            lo = mid
        else:
            hi = mid
    return np.clip(raw - 0.5 * (lo + hi), min_weight, max_weight)


def risk_contributions(weights: pd.Series, cov: pd.DataFrame) -> pd.Series:
    """Fractional contribution of each asset to total portfolio variance (sums to 1)."""
    symbols, sigma = _validate_cov(cov)
    w = weights.reindex(symbols).fillna(0.0).to_numpy(dtype=float)
    port_var = float(w @ sigma @ w)
    if port_var <= _EPS:
        return pd.Series(np.nan, index=symbols, dtype=float)
    marginal = sigma @ w
    rc = (w * marginal) / port_var
    return pd.Series(rc, index=symbols, dtype=float)


def inverse_volatility_weights(
    cov: pd.DataFrame,
    *,
    max_weight: float = 1.0,
    min_weight: float = 0.0,
) -> pd.Series:
    """Weights proportional to ``1 / sigma_i`` projected onto ``[min_weight, max_weight]``."""
    symbols, sigma = _validate_cov(cov)
    vols = np.sqrt(np.maximum(np.diag(sigma), _EPS))
    inv_vol = 1.0 / vols
    raw = inv_vol / float(np.sum(inv_vol))
    if np.all(raw >= min_weight - 1e-12) and np.all(raw <= max_weight + 1e-12):
        return pd.Series(raw, index=symbols, dtype=float)
    projected = _project_box_simplex(raw, min_weight=min_weight, max_weight=max_weight)
    return pd.Series(projected, index=symbols, dtype=float)


def risk_parity_weights(
    cov: pd.DataFrame,
    *,
    budgets: pd.Series | Mapping[str, float] | None = None,
    max_weight: float = 1.0,
    min_weight: float = 0.0,
) -> pd.Series:
    """Risk-budgeting / Equal Risk Contribution weights via Spinu (2013) convex log-barrier.

    Solves the strictly convex program ``min_{x>0} 0.5 x^T Sigma x - sum b_i ln(x_i)``
    and normalizes ``w = x / sum(x)``.  When box bounds ``[min_weight, max_weight]``
    bind on the unconstrained optimum, refines via constrained SLSQP minimizing
    squared risk-contribution error.
    """
    symbols, sigma = _validate_cov(cov)
    n = len(symbols)
    if n == 1:
        return pd.Series([1.0], index=symbols, dtype=float)

    if budgets is None:
        b = np.full(n, 1.0 / n, dtype=float)
    else:
        b_series = pd.Series(budgets, dtype=float).reindex(symbols)
        if b_series.isna().any() or (b_series <= 0).any():
            raise ValueError("All risk budgets must be finite and strictly positive")
        b = b_series.to_numpy(dtype=float)
        b = b / float(np.sum(b))

    # Spinu (2013) self-concordant convex formulation
    inv_vol = 1.0 / np.sqrt(np.maximum(np.diag(sigma), _EPS))
    x0 = inv_vol / float(np.sqrt(inv_vol @ sigma @ inv_vol))

    def _spinu_obj(x: np.ndarray) -> tuple[float, np.ndarray]:
        sx = sigma @ x
        val = 0.5 * float(x @ sx) - float(np.sum(b * np.log(x)))
        grad = sx - (b / x)
        return val, grad

    res = minimize(
        _spinu_obj,
        x0,
        method="L-BFGS-B",
        jac=True,
        bounds=[(1e-10, None)] * n,
        options={"ftol": 1e-14, "gtol": 1e-12, "maxiter": 500},
    )
    x_opt = np.maximum(res.x, 1e-10)
    w = x_opt / float(np.sum(x_opt))

    if np.all(w >= min_weight - 1e-8) and np.all(w <= max_weight + 1e-8):
        return pd.Series(w, index=symbols, dtype=float)

    # Box bounds bind: solve constrained risk-budget tracking via SLSQP
    w_init = _project_box_simplex(w, min_weight=min_weight, max_weight=max_weight)

    def _erc_sq_err(weights_vec: np.ndarray) -> float:
        sw = sigma @ weights_vec
        port_var = float(weights_vec @ sw)
        if port_var <= _EPS:
            return 1e6
        rc = (weights_vec * sw) / port_var
        return float(np.sum((rc - b) ** 2))

    constrained = minimize(
        _erc_sq_err,
        w_init,
        method="SLSQP",
        bounds=[(min_weight, max_weight)] * n,
        constraints=[{"type": "eq", "fun": lambda v: float(np.sum(v)) - 1.0}],
        options={"ftol": 1e-12, "maxiter": 400},
    )
    w_final = constrained.x if constrained.success else w_init
    w_final = _project_box_simplex(w_final, min_weight=min_weight, max_weight=max_weight)
    return pd.Series(w_final, index=symbols, dtype=float)


def _cluster_variance(sigma: np.ndarray, indices: list[int]) -> float:
    sub = sigma[np.ix_(indices, indices)]
    inv_diag = 1.0 / np.maximum(np.diag(sub), _EPS)
    ivp = inv_diag / float(np.sum(inv_diag))
    return float(ivp @ sub @ ivp)


def hierarchical_risk_parity_weights(
    cov: pd.DataFrame,
    *,
    linkage_method: str = "single",
    max_weight: float = 1.0,
) -> pd.Series:
    """Hierarchical Risk Parity (Lopez de Prado, 2016) without matrix inversion."""
    symbols, sigma = _validate_cov(cov)
    n = len(symbols)
    if n == 1:
        return pd.Series([1.0], index=symbols, dtype=float)

    corr = correlation_from_covariance(cov).to_numpy(dtype=float)
    dist = np.sqrt(np.maximum(0.5 * (1.0 - corr), 0.0))
    np.fill_diagonal(dist, 0.0)
    condensed = squareform(dist, checks=False)
    link = linkage(condensed, method=linkage_method)
    sorted_idx = [int(i) for i in leaves_list(link)]

    weights = np.ones(n, dtype=float)
    clusters: list[list[int]] = [sorted_idx]
    while clusters:
        next_clusters: list[list[int]] = []
        for cluster in clusters:
            if len(cluster) <= 1:
                continue
            mid = len(cluster) // 2
            left, right = cluster[:mid], cluster[mid:]
            var_left = _cluster_variance(sigma, left)
            var_right = _cluster_variance(sigma, right)
            denom = var_left + var_right
            alpha = 0.5 if denom <= _EPS else 1.0 - (var_left / denom)
            weights[left] *= alpha
            weights[right] *= 1.0 - alpha
            next_clusters.append(left)
            next_clusters.append(right)
        clusters = next_clusters

    weights /= float(np.sum(weights))
    if max_weight < 1.0 and np.any(weights > max_weight + 1e-12):
        weights = _project_box_simplex(weights, min_weight=0.0, max_weight=max_weight)
    return pd.Series(weights, index=symbols, dtype=float)


def mean_variance_weights(
    expected_returns: pd.Series | Mapping[str, float],
    cov: pd.DataFrame,
    *,
    risk_aversion: float = 2.0,
    current_weights: pd.Series | Mapping[str, float] | None = None,
    turnover_penalty: float = 0.0,
    max_weight: float = 0.20,
    min_weight: float = 0.0,
    max_turnover: float | None = None,
    sectors: Mapping[str, str] | None = None,
    max_sector_weight: float | None = None,
    fully_invested: bool = True,
    gross_limit: float = 1.0,
) -> pd.Series:
    """Constrained mean-variance optimization with turnover penalty and sector caps.

    Minimizes ``0.5 * gamma * w^T Sigma w - mu^T w + lambda_to * sum(huber(w - w0))``
    subject to single-name bounds, budget, optional sector caps, and optional
    hard one-way turnover cap ``0.5 * sum(|w - w0|) <= max_turnover``.
    """
    symbols, sigma = _validate_cov(cov)
    n = len(symbols)
    if risk_aversion <= 0:
        raise ValueError(f"risk_aversion must be positive, got {risk_aversion}")
    if turnover_penalty < 0:
        raise ValueError(f"turnover_penalty must be non-negative, got {turnover_penalty}")

    mu = pd.Series(expected_returns, dtype=float).reindex(symbols).fillna(0.0).to_numpy()
    if current_weights is None:
        w0 = np.zeros(n, dtype=float)
    else:
        w0 = pd.Series(current_weights, dtype=float).reindex(symbols).fillna(0.0).to_numpy()

    def _objective(w: np.ndarray) -> tuple[float, np.ndarray]:
        sw = sigma @ w
        val = 0.5 * risk_aversion * float(w @ sw) - float(mu @ w)
        grad = risk_aversion * sw - mu
        if turnover_penalty > 0.0:
            diff = w - w0
            smooth = np.sqrt(diff * diff + _HUBER_EPS**2)
            val += turnover_penalty * float(np.sum(smooth - _HUBER_EPS))
            grad = grad + turnover_penalty * (diff / smooth)
        return val, grad

    constraints: list[dict[str, Any]] = []
    if fully_invested:
        constraints.append(
            {
                "type": "eq",
                "fun": lambda w: float(np.sum(w)) - gross_limit,
                "jac": lambda w: np.ones(n, dtype=float),
            }
        )
    else:
        constraints.append(
            {
                "type": "ineq",
                "fun": lambda w: gross_limit - float(np.sum(w)),
                "jac": lambda w: -np.ones(n, dtype=float),
            }
        )

    if sectors and max_sector_weight is not None:
        by_sector: dict[str, list[int]] = {}
        for idx, sym in enumerate(symbols):
            sec = sectors.get(sym)
            if sec:
                by_sector.setdefault(sec, []).append(idx)
        for indices in by_sector.values():
            mask = np.zeros(n, dtype=float)
            mask[indices] = 1.0
            constraints.append(
                {
                    "type": "ineq",
                    "fun": lambda w, m=mask, cap=max_sector_weight: cap - float(m @ w),
                    "jac": lambda w, m=mask: -m,
                }
            )

    if max_turnover is not None:
        if max_turnover < 0:
            raise ValueError(f"max_turnover must be non-negative, got {max_turnover}")

        def _to_fun(w: np.ndarray) -> float:
            diff = w - w0
            smooth_l1 = float(np.sum(np.sqrt(diff * diff + _HUBER_EPS**2) - _HUBER_EPS))
            return max_turnover - 0.5 * smooth_l1

        def _to_jac(w: np.ndarray) -> np.ndarray:
            diff = w - w0
            return -0.5 * (diff / np.sqrt(diff * diff + _HUBER_EPS**2))

        constraints.append({"type": "ineq", "fun": _to_fun, "jac": _to_jac})

    # Feasible starting point: current weights if usable, else equal weight clipped to bounds
    if (
        current_weights is not None
        and np.all(w0 >= min_weight - 1e-9)
        and np.all(w0 <= max_weight + 1e-9)
    ):
        w_init = w0.copy()
    else:
        w_init = _project_box_simplex(
            np.full(n, gross_limit / n),
            min_weight=min_weight,
            max_weight=max_weight,
            total=gross_limit,
        )

    res = minimize(
        _objective,
        w_init,
        method="SLSQP",
        jac=True,
        bounds=[(min_weight, max_weight)] * n,
        constraints=constraints,
        options={"ftol": 1e-10, "maxiter": 400},
    )
    w_opt = np.clip(res.x if res.success else w_init, min_weight, max_weight)

    # Exact post-solve projection onto the hard one-way turnover ball if needed
    if max_turnover is not None:
        actual_to = 0.5 * float(np.sum(np.abs(w_opt - w0)))
        if actual_to > max_turnover + 1e-9 and actual_to > _EPS:
            blend = max_turnover / actual_to
            w_opt = w0 + blend * (w_opt - w0)

    return pd.Series(w_opt, index=symbols, dtype=float)
