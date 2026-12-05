"""Portfolio-level risk overlays: volatility targeting, drawdown scaling, deadband, limits.

All functions are pure and non-mutating: they transform target weights before
execution without touching strategy alpha scores.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

_EPS = 1e-12


def apply_volatility_targeting(
    weights: pd.Series,
    cov: pd.DataFrame,
    *,
    target_vol: float = 0.12,
    max_leverage: float = 1.0,
    min_scale: float = 0.0,
) -> tuple[pd.Series, dict[str, float | None]]:
    """Scale portfolio exposure so ex-ante annualized volatility meets ``target_vol``.

    With ``max_leverage=1.0`` (default for long-only cash accounts), high-vol
    regimes smoothly de-risk into cash while calm regimes stay unlevered.
    """
    if target_vol <= 0:
        raise ValueError(f"target_vol must be positive, got {target_vol}")
    if max_leverage <= 0 or min_scale < 0 or min_scale > max_leverage:
        raise ValueError("Invalid leverage/scale bounds")

    common = [str(s) for s in weights.index if s in cov.index]
    if not common:
        return weights.copy(), {"ex_ante_vol": None, "scale": 1.0}

    w_vec = weights.reindex(common).fillna(0.0).to_numpy(dtype=float)
    sigma = cov.loc[common, common].to_numpy(dtype=float)
    port_var = float(w_vec @ sigma @ w_vec)
    if port_var <= _EPS:
        return weights.copy(), {"ex_ante_vol": 0.0, "scale": 1.0}

    ex_ante_vol = float(np.sqrt(port_var))
    raw_scale = target_vol / ex_ante_vol
    scale = float(np.clip(raw_scale, min_scale, max_leverage))
    scaled = weights * scale
    return scaled, {
        "ex_ante_vol": round(ex_ante_vol, 6),
        "target_vol": target_vol,
        "scale": round(scale, 6),
        "post_vol": round(ex_ante_vol * scale, 6),
    }


def drawdown_risk_scale(
    current_drawdown: float,
    *,
    soft_dd: float = 0.08,
    hard_dd: float = 0.16,
    min_exposure: float = 0.20,
) -> float:
    """Graded linear de-risking multiplier based on positive peak-to-trough drawdown.

    - ``dd <= soft_dd`` -> ``1.0`` (full risk budget).
    - ``dd >= hard_dd`` -> ``min_exposure`` (defensive floor).
    - ``soft_dd < dd < hard_dd`` -> linear interpolation between ``1.0`` and ``min_exposure``.
    """
    if soft_dd < 0 or hard_dd <= soft_dd:
        raise ValueError(f"Require 0 <= soft_dd < hard_dd, got ({soft_dd}, {hard_dd})")
    if not (0.0 <= min_exposure <= 1.0):
        raise ValueError(f"min_exposure must be in [0, 1], got {min_exposure}")

    dd = abs(float(current_drawdown))
    if dd <= soft_dd:
        return 1.0
    if dd >= hard_dd:
        return float(min_exposure)
    frac = (dd - soft_dd) / (hard_dd - soft_dd)
    return float(1.0 - frac * (1.0 - min_exposure))


def apply_turnover_deadband(
    target_weights: pd.Series,
    current_weights: pd.Series,
    *,
    threshold: float = 0.01,
    max_gross: float = 1.0,
) -> pd.Series:
    """Suppress tiny rebalance deltas below ``threshold`` to avoid churn costs.

    The band holds the drift of a position that is held and stays in the
    target: when its absolute weight change is strictly smaller than
    ``threshold``, it keeps its current weight. A name that enters the target
    is opened and a name that leaves it is closed, however small its weight,
    so the band never acts as a cap on how many names a book can hold. If
    keeping small drifts causes gross exposure to exceed ``max_gross``, excess
    is trimmed proportionally.
    """
    if threshold < 0:
        raise ValueError(f"threshold must be non-negative, got {threshold}")

    all_syms = sorted(
        set(target_weights.index.astype(str)) | set(current_weights.index.astype(str))
    )
    target = target_weights.reindex(all_syms).fillna(0.0).astype(float)
    current = current_weights.reindex(all_syms).fillna(0.0).astype(float)

    delta = (target - current).abs()
    held_and_kept = (target.abs() > _EPS) & (current.abs() > _EPS)
    adjusted = target.where(~held_and_kept | (delta >= threshold), current)

    gross = float(adjusted.abs().sum())
    if gross > max_gross + 1e-12 and gross > _EPS:
        adjusted = adjusted * (max_gross / gross)
    return adjusted


def enforce_exposure_limits(
    weights: pd.Series,
    *,
    max_single_weight: float = 0.20,
    sectors: Mapping[str, str] | None = None,
    max_sector_weight: float | None = None,
    max_gross: float = 1.0,
) -> pd.Series:
    """Deterministic post-combination safety clamp for single-name, sector, and gross caps.

    Excess weight trimmed by single-name or sector caps flows into cash rather
    than forcing leverage onto remaining names.
    """
    if max_single_weight <= 0 or max_gross <= 0:
        raise ValueError("max_single_weight and max_gross must be positive")

    out = weights.astype(float).copy()
    out = out.clip(lower=-max_single_weight, upper=max_single_weight)

    if sectors and max_sector_weight is not None:
        if max_sector_weight <= 0:
            raise ValueError("max_sector_weight must be positive")
        by_sector: dict[str, list[str]] = {}
        for sym in out.index:
            sec = sectors.get(str(sym))
            if sec:
                by_sector.setdefault(sec, []).append(str(sym))
        for syms in by_sector.values():
            sec_gross = float(out.loc[syms].abs().sum())
            if sec_gross > max_sector_weight + 1e-12:
                out.loc[syms] = out.loc[syms] * (max_sector_weight / sec_gross)

    gross = float(out.abs().sum())
    if gross > max_gross + 1e-12:
        out = out * (max_gross / gross)
    return out
