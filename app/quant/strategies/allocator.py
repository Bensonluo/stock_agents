"""Multi-strategy meta-allocator with ERC/HRP sleeve weighting, regime tilts, and overlays.

Combines heterogeneous low-frequency strategies (cross-sectional multi-factor,
time-series dual momentum, trend-filtered mean reversion, defensive HRP) into a
single risk-controlled target portfolio while tracking per-sleeve contributions
and cross-strategy correlations.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.analysis.regime import classify_market_regime
from app.quant.data.panel import MarketPanel, RebalanceFreq
from app.quant.portfolio.covariance import correlation_from_covariance, estimate_covariance
from app.quant.portfolio.optimizer import (
    hierarchical_risk_parity_weights,
    inverse_volatility_weights,
    risk_parity_weights,
)
from app.quant.portfolio.risk_overlay import (
    apply_turnover_deadband,
    apply_volatility_targeting,
    drawdown_risk_scale,
    enforce_exposure_limits,
)
from app.quant.strategies.base import Strategy

AllocationMethod = Literal["equal", "static", "inv_vol", "risk_parity", "hrp"]

# Smooth, bounded family multipliers keyed by benchmark regime (never binary 0/1)
_TREND_TILTS: dict[str, dict[str, float]] = {
    "bull": {
        "cross_sectional": 1.15,
        "fundamental": 1.00,
        "time_series": 1.10,
        "mean_reversion": 1.00,
        "defensive": 0.80,
    },
    "neutral": {
        "cross_sectional": 1.00,
        "fundamental": 1.15,
        "time_series": 0.95,
        "mean_reversion": 1.10,
        "defensive": 1.00,
    },
    "bear": {
        "cross_sectional": 0.70,
        "fundamental": 0.90,
        "time_series": 1.10,
        "mean_reversion": 0.65,
        "defensive": 1.45,
    },
}

_VOL_TILTS: dict[str, dict[str, float]] = {
    "calm": {
        "cross_sectional": 1.05,
        "fundamental": 1.00,
        "time_series": 1.05,
        "mean_reversion": 1.05,
        "defensive": 0.90,
    },
    "normal": {
        "cross_sectional": 1.00,
        "fundamental": 1.00,
        "time_series": 1.00,
        "mean_reversion": 1.00,
        "defensive": 1.00,
    },
    "elevated": {
        "cross_sectional": 0.85,
        "fundamental": 1.05,
        "time_series": 1.05,
        "mean_reversion": 0.80,
        "defensive": 1.30,
    },
}


@dataclass(frozen=True)
class MetaAllocationResult:
    """Point-in-time output of combining multiple strategies into one portfolio."""

    as_of: pd.Timestamp
    combined_weights: pd.Series
    sleeve_weights: dict[str, float]
    sleeve_targets: dict[str, pd.Series]
    sleeve_contributions: pd.DataFrame
    sleeve_correlation: pd.DataFrame | None = None
    regime: dict[str, Any] | None = None
    overlay_meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MultiStrategySchedule:
    """Multi-period causal allocation output across a rebalance schedule."""

    combined_weights: pd.DataFrame
    sleeve_weights_history: pd.DataFrame
    sleeve_returns: pd.DataFrame
    sleeve_correlation: pd.DataFrame | None
    latest_inactive_sleeves: dict[str, str] = field(default_factory=dict)
    # One row per rebalance date: the sleeves that named no target, and why
    inactive_history: list[dict[str, str]] = field(default_factory=list)
    # One row per rebalance date: the share of the sleeve book the overlays left
    # in the target (the book's gross after the overlays over its gross before)
    overlay_scale_history: pd.Series | None = None
    # One frame per rebalance date: what each sleeve asked for in each name,
    # before the allocator's overlays
    book_contrib_history: dict[pd.Timestamp, pd.DataFrame] | None = None


@dataclass
class MultiStrategyAllocator:
    """Capital allocator across multiple independent low-frequency strategy sleeves.

    ``turnover_deadband`` acts on the combined weights against ``current_weights``:
    a name that is held and stays in the target keeps its weight when its target
    moved by less than the band, while a name that enters or leaves the target is
    traded whatever its weight.
    """

    strategies: Sequence[Strategy]
    method: AllocationMethod = "risk_parity"
    static_weights: Mapping[str, float] | None = None
    min_sleeve_weight: float = 0.05
    max_sleeve_weight: float = 0.65
    sleeve_cov_window: int = 120
    min_cov_obs: int = 25
    regime_tilts: bool = True
    target_vol: float | None = 0.12
    portfolio_cov_window: int = 120
    soft_drawdown: float = 0.08
    hard_drawdown: float = 0.16
    min_drawdown_exposure: float = 0.25
    turnover_deadband: float = 0.0
    max_single_weight: float = 0.20
    max_sector_weight: float | None = 0.35
    max_gross: float = 1.0

    def __post_init__(self) -> None:
        if not self.strategies:
            raise ValueError("MultiStrategyAllocator requires at least one strategy")
        names = [s.name for s in self.strategies]
        if len(set(names)) != len(names):
            raise ValueError(f"Duplicate strategy names: {names}")

    def allocate(
        self,
        panel: MarketPanel,
        *,
        sleeve_returns: pd.DataFrame | None = None,
        current_weights: pd.Series | None = None,
        current_drawdown: float = 0.0,
        sleeve_held: Mapping[str, pd.Series] | None = None,
    ) -> MetaAllocationResult:
        """Compute point-in-time combined weights and full sleeve attribution.

        ``sleeve_held`` gives each sleeve's own last target. Only a sleeve that
        selects with a buffer reads it, so its band is measured against the
        names that sleeve held and not against the combined book; every other
        sleeve keeps reading ``current_weights``.
        """
        symbols = list(panel.symbols)
        strat_names = [s.name for s in self.strategies]

        sleeve_targets: dict[str, pd.Series] = {}
        inactive_sleeves: dict[str, str] = {}
        for strat in self.strategies:
            held_by_sleeve = getattr(strat, "selection_buffer", 0.0) > 0 and sleeve_held is not None
            sig = strat.generate_weights(
                panel,
                current_weights=(
                    sleeve_held.get(strat.name, current_weights)
                    if held_by_sleeve
                    else current_weights
                ),
            )
            sleeve_targets[strat.name] = (
                sig.target_weights.reindex(symbols).fillna(0.0).astype(float)
            )
            status = str(sig.metadata.get("status", "ok"))
            if status != "ok":
                inactive_sleeves[strat.name] = str(sig.metadata.get("reason") or status)

        base_sleeve_w, sleeve_corr = self._compute_sleeve_weights(strat_names, sleeve_returns)
        regime = self._detect_regime(panel)
        final_sleeve_w = self._apply_regime_tilt(base_sleeve_w, regime)

        # Symbol x strategy contribution matrix before portfolio-level risk overlays
        contrib_cols = {name: sleeve_targets[name] * final_sleeve_w[name] for name in strat_names}
        contributions = pd.DataFrame(contrib_cols, index=symbols, dtype=float)
        combined = contributions.sum(axis=1)

        overlay_meta: dict[str, Any] = {}
        if inactive_sleeves:
            overlay_meta["inactive_sleeves"] = inactive_sleeves
        if self.target_vol is not None and float(combined.abs().sum()) > 1e-9:
            active_syms = [s for s in symbols if abs(float(combined[s])) > 1e-9]
            ret_hist = panel.returns().iloc[-self.portfolio_cov_window :][active_syms]
            if len(ret_hist.dropna(how="all")) >= 20:
                port_cov = estimate_covariance(ret_hist, method="ledoit_wolf")
                scaled_sub, vol_meta = apply_volatility_targeting(
                    combined.loc[active_syms],
                    port_cov,
                    target_vol=self.target_vol,
                    max_leverage=self.max_gross,
                )
                combined = pd.Series(0.0, index=symbols, dtype=float)
                combined.loc[active_syms] = scaled_sub
                overlay_meta["vol_targeting"] = vol_meta

        # Enforce single-name / sector / gross limits before graded drawdown de-risking
        combined = enforce_exposure_limits(
            combined,
            max_single_weight=self.max_single_weight,
            sectors=panel.sectors or None,
            max_sector_weight=self.max_sector_weight,
            max_gross=self.max_gross,
        )

        dd_scale = drawdown_risk_scale(
            current_drawdown,
            soft_dd=self.soft_drawdown,
            hard_dd=self.hard_drawdown,
            min_exposure=self.min_drawdown_exposure,
        )
        if dd_scale < 1.0:
            combined = combined * dd_scale
        overlay_meta["drawdown_scale"] = round(dd_scale, 6)

        if self.turnover_deadband > 0.0 and current_weights is not None:
            combined = apply_turnover_deadband(
                combined,
                current_weights,
                threshold=self.turnover_deadband,
                max_gross=self.max_gross,
            )

        return MetaAllocationResult(
            as_of=panel.dates[-1],
            combined_weights=combined,
            sleeve_weights=final_sleeve_w,
            sleeve_targets=sleeve_targets,
            sleeve_contributions=contributions,
            sleeve_correlation=sleeve_corr,
            regime=regime,
            overlay_meta=overlay_meta,
        )

    def _compute_sleeve_weights(
        self,
        strat_names: list[str],
        sleeve_returns: pd.DataFrame | None,
    ) -> tuple[dict[str, float], pd.DataFrame | None]:
        n = len(strat_names)
        equal = {name: 1.0 / n for name in strat_names}
        if n == 1:
            return equal, None

        if self.method == "equal":
            return equal, self._safe_sleeve_corr(sleeve_returns, strat_names)

        if self.method == "static":
            if not self.static_weights:
                raise ValueError("static_weights must be provided when method='static'")
            raw = np.array(
                [max(float(self.static_weights.get(nm, 0.0)), 0.0) for nm in strat_names]
            )
            total = float(raw.sum())
            if total <= 1e-12:
                raise ValueError("static_weights must sum to a positive value")
            w_dict = {nm: float(val / total) for nm, val in zip(strat_names, raw, strict=True)}
            return w_dict, self._safe_sleeve_corr(sleeve_returns, strat_names)

        # Risk-based methods require causal trailing sleeve returns
        if sleeve_returns is None or sleeve_returns.empty:
            return equal, None
        sub = (
            sleeve_returns.reindex(columns=strat_names)
            .iloc[-self.sleeve_cov_window :]
            .dropna(how="any")
        )
        # Ensure at least two sleeves have non-zero variance before risk-based optimization
        if len(sub) < self.min_cov_obs or (sub.std(axis=0, ddof=1) > 1e-10).sum() < 2:
            return equal, None

        cov = estimate_covariance(sub, method="ledoit_wolf")
        corr = correlation_from_covariance(cov)
        lo = min(self.min_sleeve_weight, 1.0 / n)
        hi = max(self.max_sleeve_weight, 1.0 / n)

        if self.method == "inv_vol":
            w_ser = inverse_volatility_weights(cov, min_weight=lo, max_weight=hi)
        elif self.method == "risk_parity":
            w_ser = risk_parity_weights(cov, min_weight=lo, max_weight=hi)
        elif self.method == "hrp":
            w_ser = hierarchical_risk_parity_weights(cov, max_weight=hi)
        else:
            raise ValueError(f"Unknown allocation method: {self.method!r}")

        return {nm: float(w_ser[nm]) for nm in strat_names}, corr

    def _safe_sleeve_corr(
        self, sleeve_returns: pd.DataFrame | None, strat_names: list[str]
    ) -> pd.DataFrame | None:
        if sleeve_returns is None or sleeve_returns.empty:
            return None
        sub = (
            sleeve_returns.reindex(columns=strat_names)
            .iloc[-self.sleeve_cov_window :]
            .dropna(how="any")
        )
        if len(sub) < 10:
            return None
        return correlation_from_covariance(estimate_covariance(sub, method="sample"))

    def _detect_regime(self, panel: MarketPanel) -> dict[str, Any] | None:
        if panel.benchmark_close is None:
            return None
        bm = panel.benchmark_close.dropna().tolist()
        return classify_market_regime(bm)

    def _apply_regime_tilt(
        self,
        base_weights: dict[str, float],
        regime: dict[str, Any] | None,
    ) -> dict[str, float]:
        if not self.regime_tilts or not isinstance(regime, dict) or regime.get("status") != "ok":
            return dict(base_weights)

        trend_map = _TREND_TILTS.get(str(regime.get("trend")), {})
        vol_map = _VOL_TILTS.get(str(regime.get("volatility_regime")), {})
        tilted: dict[str, float] = {}
        for strat in self.strategies:
            mult = trend_map.get(strat.family, 1.0) * vol_map.get(strat.family, 1.0)
            tilted[strat.name] = base_weights[strat.name] * mult

        total = sum(tilted.values())
        if total <= 1e-12:
            return dict(base_weights)
        return {name: val / total for name, val in tilted.items()}


def run_multi_strategy_schedule(
    allocator: MultiStrategyAllocator,
    panel: MarketPanel,
    *,
    rebalance_freq: RebalanceFreq = "monthly",
    rebalance_dates: Sequence[pd.Timestamp] | None = None,
) -> MultiStrategySchedule:
    """Run a causal multi-strategy allocation across a rebalance schedule.

    Tracks shadow daily returns of each individual strategy sleeve strictly
    from realized bars ``<= dt`` (entry at ``t+1`` open, close-to-close holding
    thereafter) so dynamic risk-based meta-allocation has zero lookahead.
    """
    dates = (
        pd.DatetimeIndex(rebalance_dates)
        if rebalance_dates is not None
        else panel.rebalance_dates(rebalance_freq)
    )
    strat_names = [s.name for s in allocator.strategies]
    symbols = list(panel.symbols)
    all_dates = panel.dates
    close_rets = panel.returns().fillna(0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        open_to_close = (
            (panel.close / panel.open - 1.0).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        )

    sleeve_ret_mat = pd.DataFrame(0.0, index=all_dates, columns=strat_names, dtype=float)
    combined_rows: list[pd.Series] = []
    sleeve_w_rows: list[dict[str, float]] = []
    scale_rows: list[float] = []
    asked_rows: dict[pd.Timestamp, pd.DataFrame] = {}
    last_inactive_sleeves: dict[str, str] = {}
    inactive_history: list[dict[str, str]] = []

    prev_combined: pd.Series | None = None
    prev_targets: dict[str, pd.Series] | None = None
    prev_rebal_pos: int | None = None

    date_to_pos = {ts: idx for idx, ts in enumerate(all_dates)}

    for dt in dates:
        cur_pos = date_to_pos[dt]

        # Realize causal shadow returns for every sleeve strictly up through bar `cur_pos`
        if prev_targets is not None and prev_rebal_pos is not None:
            entry_pos = prev_rebal_pos + 1
            if entry_pos <= cur_pos:
                for name in strat_names:
                    w_vec = prev_targets[name].reindex(symbols).fillna(0.0).to_numpy(dtype=float)
                    # Entry day: open-to-close return; subsequent days through cur_pos: close-to-close
                    sleeve_ret_mat.iloc[entry_pos, sleeve_ret_mat.columns.get_loc(name)] = float(
                        open_to_close.iloc[entry_pos].to_numpy(dtype=float) @ w_vec
                    )
                    if entry_pos + 1 <= cur_pos:
                        r_slice = close_rets.iloc[entry_pos + 1 : cur_pos + 1].to_numpy(dtype=float)
                        sleeve_ret_mat.iloc[
                            entry_pos + 1 : cur_pos + 1,
                            sleeve_ret_mat.columns.get_loc(name),
                        ] = (
                            r_slice @ w_vec
                        )

        pit_panel = panel.slice_until(dt)
        causal_sleeve_rets = (
            sleeve_ret_mat.iloc[: cur_pos + 1] if prev_rebal_pos is not None else None
        )
        res = allocator.allocate(
            pit_panel,
            sleeve_returns=causal_sleeve_rets,
            current_weights=prev_combined,
            sleeve_held=prev_targets,
        )
        pre_overlay = getattr(res, "sleeve_contributions", None)
        pre_gross = float(pre_overlay.to_numpy().sum()) if pre_overlay is not None else 0.0
        if pre_overlay is not None:
            asked_rows[dt] = pre_overlay.copy()
        scale_rows.append(
            float(res.combined_weights.sum()) / pre_gross if pre_gross > 1e-9 else np.nan
        )
        combined_rows.append(res.combined_weights.reindex(symbols).fillna(0.0))
        sleeve_w_rows.append(res.sleeve_weights)
        raw_inactive = res.overlay_meta.get("inactive_sleeves")
        last_inactive_sleeves = dict(raw_inactive) if isinstance(raw_inactive, dict) else {}
        inactive_history.append(dict(last_inactive_sleeves))

        prev_combined = res.combined_weights
        prev_targets = res.sleeve_targets
        prev_rebal_pos = cur_pos

    # Finish shadow returns after the final rebalance date through panel end
    if prev_targets is not None and prev_rebal_pos is not None:
        entry_pos = prev_rebal_pos + 1
        last_pos = len(all_dates) - 1
        if entry_pos <= last_pos:
            for name in strat_names:
                w_vec = prev_targets[name].reindex(symbols).fillna(0.0).to_numpy(dtype=float)
                col_idx = sleeve_ret_mat.columns.get_loc(name)
                sleeve_ret_mat.iloc[entry_pos, col_idx] = float(
                    open_to_close.iloc[entry_pos].to_numpy(dtype=float) @ w_vec
                )
                if entry_pos + 1 <= last_pos:
                    r_slice = close_rets.iloc[entry_pos + 1 : last_pos + 1].to_numpy(dtype=float)
                    sleeve_ret_mat.iloc[entry_pos + 1 : last_pos + 1, col_idx] = r_slice @ w_vec

    sleeve_corr: pd.DataFrame | None = None
    if len(sleeve_ret_mat) >= 10 and (sleeve_ret_mat.std(axis=0, ddof=1) > 1e-10).sum() >= 2:
        sleeve_corr = correlation_from_covariance(
            estimate_covariance(sleeve_ret_mat, method="sample")
        )

    return MultiStrategySchedule(
        combined_weights=pd.DataFrame(combined_rows, index=dates, columns=symbols, dtype=float),
        sleeve_weights_history=pd.DataFrame(
            sleeve_w_rows, index=dates, columns=strat_names, dtype=float
        ),
        sleeve_returns=sleeve_ret_mat,
        sleeve_correlation=sleeve_corr,
        latest_inactive_sleeves=last_inactive_sleeves,
        inactive_history=inactive_history,
        overlay_scale_history=pd.Series(scale_rows, index=dates, dtype=float),
        book_contrib_history=asked_rows,
    )
