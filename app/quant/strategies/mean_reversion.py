"""Trend-filtered low-frequency mean reversion strategy.

Avoids catching falling knives by requiring assets to trade above their
long-term moving average while pulling back significantly below their
medium-term mean.  Optionally scales exposure smoothly using the repository's
canonical ``classify_market_regime`` when benchmark prices are available.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.analysis.regime import classify_market_regime
from app.quant.data.panel import MarketPanel
from app.quant.portfolio.risk_overlay import enforce_exposure_limits
from app.quant.strategies.base import StrategySignal, tradable_candidates, zero_signal


@dataclass
class MeanReversionStrategy:
    """Buy oversold pullbacks inside persistent uptrends with regime scaling."""

    name: str = "mean_reversion_pullback"
    family: str = "mean_reversion"
    reversion_window: int = 20
    trend_window: int = 120
    entry_z: float = 1.0
    require_uptrend: bool = True
    top_k: int | None = 8
    vol_window: int = 40
    max_weight: float = 0.20
    max_sector_weight: float | None = 0.35
    max_gross: float = 1.0
    regime_scale: bool = True
    bear_scale: float = 0.45
    elevated_vol_scale: float = 0.70

    @property
    def min_history(self) -> int:
        return max(self.trend_window, self.reversion_window, self.vol_window) + 5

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
        latest = close.iloc[-1]
        sma_short = close.iloc[-self.reversion_window :].mean(axis=0)
        std_short = close.iloc[-self.reversion_window :].std(axis=0, ddof=1)
        sma_trend = close.iloc[-self.trend_window :].mean(axis=0)

        with np.errstate(divide="ignore", invalid="ignore"):
            z_score = (latest - sma_short) / std_short.replace(0.0, np.nan)

        # Positive score = deeper oversold pullback
        rev_score = -z_score
        candidates = tradable_candidates(panel)
        qualifying: dict[str, float] = {}
        for sym in candidates:
            z_val = float(z_score.get(sym, np.nan))
            px = float(latest.get(sym, np.nan))
            tr = float(sma_trend.get(sym, np.nan))
            if not (np.isfinite(z_val) and np.isfinite(px) and np.isfinite(tr)):
                continue
            if self.require_uptrend and px <= tr:
                continue
            if z_val <= -self.entry_z:
                qualifying[sym] = min(-z_val, 3.0)

        if not qualifying:
            return zero_signal(
                self.name, panel, reason="no_oversold_uptrend_pullbacks", scores=rev_score
            )

        ranked = pd.Series(qualifying, dtype=float).sort_values(ascending=False)
        if self.top_k is not None:
            ranked = ranked.iloc[: max(1, int(self.top_k))]
        sel_syms = list(ranked.index)

        # Conviction / volatility weighting
        rets = panel.returns().iloc[-self.vol_window :][sel_syms]
        vols = rets.std(axis=0, ddof=1).replace(0.0, np.nan)
        med_vol = float(vols.median()) if vols.notna().any() else 0.015
        vols = vols.fillna(med_vol).clip(lower=1e-4)

        raw_score_w = ranked / vols
        norm_w = raw_score_w / float(raw_score_w.sum())

        # Smooth regime scaling via canonical app.analysis.regime
        scale = 1.0
        regime_info = None
        if self.regime_scale and panel.benchmark_close is not None:
            bm = panel.benchmark_close.dropna().tolist()
            regime_info = classify_market_regime(bm)
            if isinstance(regime_info, dict) and regime_info.get("status") == "ok":
                if regime_info.get("trend") == "bear":
                    scale *= self.bear_scale
                if regime_info.get("volatility_regime") == "elevated":
                    scale *= self.elevated_vol_scale

        full_weights = pd.Series(0.0, index=list(panel.symbols), dtype=float)
        full_weights.loc[sel_syms] = norm_w * scale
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
            scores=rev_score,
            metadata={
                "status": "ok",
                "passing_assets": len(sel_syms),
                "regime_scale": round(scale, 4),
                "regime": regime_info,
            },
        )
