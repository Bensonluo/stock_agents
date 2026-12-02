"""Volatility-targeted time-series / dual momentum strategy.

Combines absolute momentum (excess trailing return over a risk-free hurdle,
allowing natural retreat to cash in bear markets) with optional relative-strength
top-K selection (Antonacci Dual Momentum) and inverse-volatility / portfolio
volatility targeting (Moskowitz-Ooi-Pedersen TSMOM).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel
from app.quant.portfolio.covariance import estimate_covariance
from app.quant.portfolio.optimizer import inverse_volatility_weights
from app.quant.portfolio.risk_overlay import apply_volatility_targeting, enforce_exposure_limits
from app.quant.strategies.base import StrategySignal, tradable_candidates, zero_signal


@dataclass
class DualMomentumStrategy:
    """Multi-horizon absolute + relative momentum with ex-ante volatility targeting."""

    name: str = "dual_momentum"
    family: str = "time_series"
    lookbacks: Sequence[int] = (63, 126, 252)
    skip_bars: int = 5
    rf_annual: float = 0.02
    top_k: int | None = 8
    vol_window: int = 60
    target_vol: float = 0.12
    max_weight: float = 0.25
    max_sector_weight: float | None = 0.40
    max_gross: float = 1.0

    @property
    def min_history(self) -> int:
        return max(int(max(self.lookbacks)) + int(self.skip_bars) + 1, self.vol_window + 5)

    def generate_weights(
        self,
        panel: MarketPanel,
        *,
        current_weights: pd.Series | None = None,
    ) -> StrategySignal:
        del current_weights
        if panel.n_bars < self.min_history:
            return zero_signal(self.name, panel, reason="insufficient_history")

        close = panel.close
        end_pos = -1 - self.skip_bars if self.skip_bars > 0 else -1
        end_prices = close.iloc[end_pos]

        excess_frames: list[pd.Series] = []
        for lb in self.lookbacks:
            start_pos = end_pos - int(lb)
            start_prices = close.iloc[start_pos]
            hurdle = (1.0 + self.rf_annual) ** (float(lb) / 252.0) - 1.0
            with np.errstate(divide="ignore", invalid="ignore"):
                ret = (end_prices / start_prices) - 1.0
            excess_frames.append(ret - hurdle)

        ts_score = pd.concat(excess_frames, axis=1).mean(axis=1)
        candidates = tradable_candidates(panel)
        passing = ts_score.reindex(candidates).dropna()
        passing = passing[passing > 0.0].sort_values(ascending=False)

        if passing.empty:
            return zero_signal(
                self.name, panel, reason="negative_absolute_momentum", scores=ts_score
            )

        if self.top_k is not None:
            passing = passing.iloc[: max(1, int(self.top_k))]
        sel_syms = list(passing.index)

        ret_window = panel.returns().iloc[-self.vol_window :][sel_syms]
        cov = estimate_covariance(ret_window, method="ledoit_wolf")
        feasible_cap = max(self.max_weight, 1.0 / len(sel_syms) + 1e-6)
        raw_sub = inverse_volatility_weights(cov, max_weight=feasible_cap)

        vol_meta: dict[str, float | None] = {"scale": 1.0}
        if self.target_vol > 0:
            raw_sub, vol_meta = apply_volatility_targeting(
                raw_sub, cov, target_vol=self.target_vol, max_leverage=self.max_gross
            )

        full_weights = pd.Series(0.0, index=list(panel.symbols), dtype=float)
        full_weights.loc[sel_syms] = raw_sub.reindex(sel_syms).fillna(0.0)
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
            scores=ts_score,
            metadata={
                "status": "ok",
                "passing_assets": len(sel_syms),
                "vol_targeting": vol_meta,
            },
        )
