"""Cross-sectional multi-factor low-frequency alpha strategy."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel
from app.quant.factors.combiner import CombineMethod, combine_factors
from app.quant.factors.library import DEFAULT_REGISTRY, FactorRegistry, compute_factors
from app.quant.factors.preprocess import DEFAULT_MIN_GROUP_SIZE, sector_neutralization_summary
from app.quant.portfolio.covariance import estimate_covariance
from app.quant.portfolio.optimizer import inverse_volatility_weights, mean_variance_weights
from app.quant.portfolio.risk_overlay import enforce_exposure_limits
from app.quant.strategies.base import StrategySignal, tradable_candidates, zero_signal

WeightingMode = Literal["equal", "score_weighted", "inv_vol", "mvo"]


@dataclass
class CrossSectionalFactorStrategy:
    """Rank universe on a multi-factor composite score and allocate to top names."""

    name: str = "cross_sectional_multifactor"
    family: str = "cross_sectional"
    factor_names: Sequence[str] = (
        "momentum_6_1",
        "low_volatility_60d",
        "trend_ma_ratio_20_60",
        "liquidity_amihud_20d",
    )
    combine_method: CombineMethod = "equal"
    factor_weights: Mapping[str, float] | None = None
    top_k: int | None = 10
    top_quantile: float = 0.25
    weighting: WeightingMode = "inv_vol"
    cov_window: int = 120
    risk_aversion: float = 2.5
    turnover_penalty: float = 0.005
    max_weight: float = 0.20
    max_sector_weight: float | None = 0.35
    max_gross: float = 1.0
    neutralize_sector: bool = True
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE
    require_fundamental_coverage: bool = False
    registry: FactorRegistry | None = None
    min_history: int = 140

    def generate_weights(
        self,
        panel: MarketPanel,
        *,
        current_weights: pd.Series | None = None,
    ) -> StrategySignal:
        if panel.n_bars < self.min_history:
            return zero_signal(self.name, panel, reason="insufficient_history")

        reg = self.registry or DEFAULT_REGISTRY
        factors = compute_factors(
            panel,
            list(self.factor_names),
            registry=reg,
            preprocess=True,
            neutralize_sectors=self.neutralize_sector and bool(panel.sectors),
            min_group_size=self.min_group_size,
        )
        candidates = tradable_candidates(panel)
        active_factors: list[str] = []
        fundamental_factors_active: list[str] = []
        for fname, frame in factors.items():
            if not frame.empty and frame.iloc[-1].reindex(candidates).notna().any():
                active_factors.append(fname)
                if reg.get(fname).requires_fundamentals:
                    fundamental_factors_active.append(fname)

        if self.require_fundamental_coverage and not fundamental_factors_active:
            return zero_signal(self.name, panel, reason="missing_fundamentals")

        combined = combine_factors(
            factors,
            method=self.combine_method,
            panel=panel if self.combine_method in ("rolling_ic", "rolling_icir") else None,
            static_weights=self.factor_weights,
        )
        latest_scores = combined.score.iloc[-1].reindex(list(panel.symbols))
        scored = latest_scores.reindex(candidates).dropna().sort_values(ascending=False)

        if scored.empty:
            return zero_signal(self.name, panel, reason="no_valid_scores", scores=latest_scores)

        if self.top_k is not None:
            k = max(1, min(int(self.top_k), len(scored)))
        else:
            k = max(1, int(np.ceil(len(scored) * self.top_quantile)))
        selected = scored.iloc[:k]
        sel_syms = list(selected.index)

        raw_weights = self._size_selected(panel, selected, current_weights)
        full_weights = pd.Series(0.0, index=list(panel.symbols), dtype=float)
        full_weights.loc[sel_syms] = raw_weights.reindex(sel_syms).fillna(0.0)

        clamped = enforce_exposure_limits(
            full_weights,
            max_single_weight=self.max_weight,
            sectors=panel.sectors or None,
            max_sector_weight=self.max_sector_weight,
            max_gross=self.max_gross,
        )
        metadata: dict[str, Any] = {
            "status": "ok",
            "selected_count": len(sel_syms),
            "weighting": self.weighting,
            "combine_method": self.combine_method,
            "active_factors": active_factors,
            "fundamental_factors_active": fundamental_factors_active,
        }
        if self.neutralize_sector and panel.sectors:
            metadata["sector_neutralization"] = sector_neutralization_summary(
                list(scored.index),
                panel.sectors,
                min_group_size=self.min_group_size,
            )
        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=clamped,
            scores=latest_scores,
            metadata=metadata,
        )

    def _size_selected(
        self,
        panel: MarketPanel,
        selected: pd.Series,
        current_weights: pd.Series | None,
    ) -> pd.Series:
        sel_syms = list(selected.index)
        n = len(sel_syms)
        if n == 1 or self.weighting == "equal":
            return pd.Series(1.0 / n, index=sel_syms, dtype=float)

        if self.weighting == "score_weighted":
            shifted = selected - float(selected.min()) + 0.25
            return shifted / float(shifted.sum())

        ret_window = panel.returns().iloc[-self.cov_window :][sel_syms]
        cov = estimate_covariance(ret_window, method="ledoit_wolf")
        feasible_cap = max(self.max_weight, 1.0 / n + 1e-6)

        if self.weighting == "inv_vol":
            return inverse_volatility_weights(cov, max_weight=feasible_cap)

        if self.weighting == "mvo":
            # Map z-score alpha linearly to annualized expected excess return scale (5% per sigma)
            mu = selected * 0.05
            cur = (
                current_weights.reindex(sel_syms).fillna(0.0)
                if current_weights is not None
                else None
            )
            sub_sectors = {s: panel.sectors[s] for s in sel_syms if s in panel.sectors}
            # Only enforce sector cap inside MVO when feasible for full investment
            sec_cap = self.max_sector_weight
            if sub_sectors and sec_cap is not None:
                n_sectors = len(set(sub_sectors.values()))
                if n_sectors * sec_cap < 1.0 - 1e-6:
                    sec_cap = None
            return mean_variance_weights(
                mu,
                cov,
                risk_aversion=self.risk_aversion,
                current_weights=cur,
                turnover_penalty=self.turnover_penalty,
                max_weight=feasible_cap,
                sectors=sub_sectors or None,
                max_sector_weight=sec_cap,
                fully_invested=True,
                gross_limit=min(self.max_gross, 1.0),
            )

        raise ValueError(f"Unknown weighting mode: {self.weighting!r}")
