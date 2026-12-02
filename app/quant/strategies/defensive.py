"""Defensive low-volatility / HRP / Risk Parity sleeve."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel
from app.quant.portfolio.covariance import CovMethod, estimate_covariance
from app.quant.portfolio.optimizer import (
    hierarchical_risk_parity_weights,
    inverse_volatility_weights,
    risk_parity_weights,
)
from app.quant.portfolio.risk_overlay import apply_volatility_targeting, enforce_exposure_limits
from app.quant.strategies.base import StrategySignal, tradable_candidates, zero_signal

DefensiveMethod = Literal["hrp", "risk_parity", "inv_vol"]


@dataclass
class DefensiveRiskStrategy:
    """Risk-balanced defensive sleeve built on shrinkage covariance and HRP/ERC."""

    name: str = "defensive_hrp"
    family: str = "defensive"
    cov_window: int = 120
    cov_method: CovMethod = "ledoit_wolf"
    method: DefensiveMethod = "hrp"
    low_vol_quantile: float | None = None
    target_vol: float = 0.10
    max_weight: float = 0.25
    max_sector_weight: float | None = 0.40
    max_gross: float = 1.0

    @property
    def min_history(self) -> int:
        return max(self.cov_window, 40) + 5

    def generate_weights(
        self,
        panel: MarketPanel,
        *,
        current_weights: pd.Series | None = None,
    ) -> StrategySignal:
        del current_weights
        if panel.n_bars < self.min_history:
            return zero_signal(self.name, panel, reason="insufficient_history")

        candidates = tradable_candidates(panel)
        if not candidates:
            return zero_signal(self.name, panel, reason="no_tradable_assets")

        rets = panel.returns().iloc[-self.cov_window :][candidates]
        valid_cols = [c for c in candidates if int(rets[c].notna().sum()) >= 20]
        if not valid_cols:
            return zero_signal(self.name, panel, reason="insufficient_return_history")

        rets = rets[valid_cols]
        ann_vols = rets.std(axis=0, ddof=1) * np.sqrt(252.0)
        low_vol_score = -ann_vols

        sel_syms = valid_cols
        if self.low_vol_quantile is not None and len(valid_cols) >= 4:
            cutoff = float(ann_vols.quantile(self.low_vol_quantile))
            filtered = [s for s in valid_cols if float(ann_vols[s]) <= cutoff + 1e-12]
            if filtered:
                sel_syms = filtered

        cov = estimate_covariance(rets[sel_syms], method=self.cov_method)
        feasible_cap = max(self.max_weight, 1.0 / len(sel_syms) + 1e-6)

        if self.method == "hrp":
            sub_w = hierarchical_risk_parity_weights(cov, max_weight=feasible_cap)
        elif self.method == "risk_parity":
            sub_w = risk_parity_weights(cov, max_weight=feasible_cap)
        elif self.method == "inv_vol":
            sub_w = inverse_volatility_weights(cov, max_weight=feasible_cap)
        else:
            raise ValueError(f"Unknown defensive method: {self.method!r}")

        vol_meta: dict[str, float | None] = {"scale": 1.0}
        if self.target_vol > 0:
            sub_w, vol_meta = apply_volatility_targeting(
                sub_w, cov, target_vol=self.target_vol, max_leverage=self.max_gross
            )

        full_weights = pd.Series(0.0, index=list(panel.symbols), dtype=float)
        full_weights.loc[sel_syms] = sub_w.reindex(sel_syms).fillna(0.0)
        clamped = enforce_exposure_limits(
            full_weights,
            max_single_weight=self.max_weight,
            sectors=panel.sectors or None,
            max_sector_weight=self.max_sector_weight,
            max_gross=self.max_gross,
        )

        return StrategySignal(
            strategy_name=self.name,
            as_of=panel.dates[-1],
            target_weights=clamped,
            scores=low_vol_score.reindex(list(panel.symbols)),
            metadata={
                "status": "ok",
                "passing_assets": len(sel_syms),
                "method": self.method,
                "vol_targeting": vol_meta,
            },
        )
