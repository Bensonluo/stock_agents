"""Declarative low-frequency cross-sectional factor library and registry.

Every built-in factor obeys two strict contracts:
1. **Point-in-time (zero look-ahead)**: value on date ``t`` depends only on
   market data up to bar ``t`` close.
2. **Consistent directional sign**: higher cross-sectional values correspond
   to higher expected forward returns (e.g. volatility and illiquidity factors
   are negated so low-vol and liquid stocks score higher).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel
from app.quant.factors.fundamental import build_fundamental_factor_specs
from app.quant.factors.preprocess import DEFAULT_MIN_GROUP_SIZE, preprocess_factor

FactorCategory = Literal[
    "momentum",
    "reversal",
    "volatility",
    "trend",
    "liquidity",
    "value",
    "quality",
    "growth",
    "size",
    "custom",
]
FactorFn = Callable[[MarketPanel], pd.DataFrame]

_TRADING_DAYS_SQRT = float(np.sqrt(252.0))


@dataclass(frozen=True)
class FactorSpec:
    """Metadata and compute function for one cross-sectional factor."""

    name: str
    category: FactorCategory
    min_bars: int
    description: str
    fn: FactorFn
    requires_fundamentals: bool = False


class FactorRegistry:
    """Registry of named low-frequency cross-sectional factors."""

    def __init__(self) -> None:
        self._specs: dict[str, FactorSpec] = {}

    def register(self, spec: FactorSpec) -> None:
        if not spec.name:
            raise ValueError("Factor name must be non-empty")
        self._specs[spec.name] = spec

    def get(self, name: str) -> FactorSpec:
        if name not in self._specs:
            raise KeyError(f"Unknown factor: {name!r}")
        return self._specs[name]

    def names(self, *, category: FactorCategory | None = None) -> tuple[str, ...]:
        if category is None:
            return tuple(self._specs)
        return tuple(name for name, spec in self._specs.items() if spec.category == category)

    def specs(self) -> tuple[FactorSpec, ...]:
        return tuple(self._specs.values())

    def compute(self, name: str, panel: MarketPanel) -> pd.DataFrame:
        spec = self.get(name)
        raw = spec.fn(panel)
        return raw.reindex(index=panel.dates, columns=panel.close.columns).astype(float)


# ---------------------------------------------------------------------------
# Built-in low-frequency factor formulas (strictly backward-looking)
# ---------------------------------------------------------------------------


def _momentum_skip(panel: MarketPanel, *, lookback: int, skip: int) -> pd.DataFrame:
    """Cumulative return over ``[t - lookback, t - skip]``."""
    base = panel.close.shift(lookback)
    recent = panel.close.shift(skip)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (recent / base.where(base > 0)) - 1.0


def _momentum_12_1(panel: MarketPanel) -> pd.DataFrame:
    return _momentum_skip(panel, lookback=252, skip=21)


def _momentum_6_1(panel: MarketPanel) -> pd.DataFrame:
    return _momentum_skip(panel, lookback=126, skip=21)


def _momentum_risk_adj_6_1(panel: MarketPanel) -> pd.DataFrame:
    mom = _momentum_skip(panel, lookback=126, skip=21)
    vol = panel.returns().rolling(60, min_periods=40).std() * _TRADING_DAYS_SQRT
    with np.errstate(divide="ignore", invalid="ignore"):
        return mom / vol.where(vol > 1e-8)


def _reversal(panel: MarketPanel, *, window: int) -> pd.DataFrame:
    base = panel.close.shift(window)
    with np.errstate(divide="ignore", invalid="ignore"):
        return -((panel.close / base.where(base > 0)) - 1.0)


def _reversal_5d(panel: MarketPanel) -> pd.DataFrame:
    return _reversal(panel, window=5)


def _reversal_20d(panel: MarketPanel) -> pd.DataFrame:
    return _reversal(panel, window=20)


def _low_volatility_60d(panel: MarketPanel) -> pd.DataFrame:
    vol = panel.returns().rolling(60, min_periods=40).std() * _TRADING_DAYS_SQRT
    return -vol


def _idiosyncratic_vol_60d(panel: MarketPanel) -> pd.DataFrame:
    """Negated 60-day residual volatility vs benchmark (or equal-weighted universe)."""
    rets = panel.returns()
    if panel.benchmark_close is not None and panel.benchmark_close.notna().sum() >= 40:
        mkt = panel.benchmark_close.pct_change()
    else:
        mkt = rets.mean(axis=1)

    window = 60
    min_periods = 40
    var_m = mkt.rolling(window, min_periods=min_periods).var()
    out: dict[str, pd.Series] = {}
    for sym in panel.symbols:
        r = rets[sym]
        var_i = r.rolling(window, min_periods=min_periods).var()
        cov_im = r.rolling(window, min_periods=min_periods).cov(mkt)
        with np.errstate(divide="ignore", invalid="ignore"):
            explained = (cov_im * cov_im) / var_m.where(var_m > 1e-12)
        resid_var = (var_i - explained).clip(lower=0.0)
        out[sym] = -np.sqrt(resid_var) * _TRADING_DAYS_SQRT
    return pd.DataFrame(out, index=panel.dates)


def _trend_ma_ratio_20_60(panel: MarketPanel) -> pd.DataFrame:
    sma_short = panel.close.rolling(20, min_periods=20).mean()
    sma_long = panel.close.rolling(60, min_periods=60).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        return (sma_short / sma_long.where(sma_long > 0)) - 1.0


def _price_efficiency_20d(panel: MarketPanel) -> pd.DataFrame:
    """Signed Kaufman efficiency ratio: net 20-day move / cumulative path length."""
    net = panel.close - panel.close.shift(20)
    path = panel.close.diff().abs().rolling(20, min_periods=20).sum()
    with np.errstate(divide="ignore", invalid="ignore"):
        return net / path.where(path > 1e-12)


def _liquidity_amihud_20d(panel: MarketPanel) -> pd.DataFrame:
    """Negated log Amihud illiquidity ratio (higher = deeper liquidity)."""
    rets = panel.returns().abs()
    dv = panel.dollar_volume()
    with np.errstate(divide="ignore", invalid="ignore"):
        daily_illiq = (rets / dv.where(dv > 0)) * 1e6
    amihud = daily_illiq.rolling(20, min_periods=10).mean()
    return -np.log1p(amihud.clip(lower=0.0))


def _volume_trend_20_60(panel: MarketPanel) -> pd.DataFrame:
    """Log ratio of 20-day to 60-day average dollar volume."""
    adv_short = panel.adv(20, min_periods=10)
    adv_long = panel.adv(60, min_periods=30)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = adv_short / adv_long.where(adv_long > 0)
        return np.log(ratio.where(ratio > 0))


def _build_default_registry() -> FactorRegistry:
    registry = FactorRegistry()
    specs = (
        FactorSpec(
            name="momentum_12_1",
            category="momentum",
            min_bars=253,
            description="12-month minus 1-month cumulative return (Carhart/JT skip-month momentum)",
            fn=_momentum_12_1,
        ),
        FactorSpec(
            name="momentum_6_1",
            category="momentum",
            min_bars=127,
            description="6-month minus 1-month cumulative return",
            fn=_momentum_6_1,
        ),
        FactorSpec(
            name="momentum_risk_adj_6_1",
            category="momentum",
            min_bars=127,
            description="6-1 momentum divided by trailing 60-day annualized volatility",
            fn=_momentum_risk_adj_6_1,
        ),
        FactorSpec(
            name="reversal_5d",
            category="reversal",
            min_bars=6,
            description="Negated 5-day return (short-term mean reversion)",
            fn=_reversal_5d,
        ),
        FactorSpec(
            name="reversal_20d",
            category="reversal",
            min_bars=21,
            description="Negated 20-day return (1-month reversal)",
            fn=_reversal_20d,
        ),
        FactorSpec(
            name="low_volatility_60d",
            category="volatility",
            min_bars=61,
            description="Negated 60-day annualized realized volatility",
            fn=_low_volatility_60d,
        ),
        FactorSpec(
            name="idiosyncratic_vol_60d",
            category="volatility",
            min_bars=61,
            description="Negated 60-day benchmark-residual volatility (Barra RESVOL / IVOL)",
            fn=_idiosyncratic_vol_60d,
        ),
        FactorSpec(
            name="trend_ma_ratio_20_60",
            category="trend",
            min_bars=60,
            description="Relative distance between 20-day and 60-day simple moving averages",
            fn=_trend_ma_ratio_20_60,
        ),
        FactorSpec(
            name="price_efficiency_20d",
            category="trend",
            min_bars=21,
            description="Signed 20-day Kaufman efficiency ratio (directional drift vs noise)",
            fn=_price_efficiency_20d,
        ),
        FactorSpec(
            name="liquidity_amihud_20d",
            category="liquidity",
            min_bars=21,
            description="Negated log 20-day Amihud illiquidity ratio (higher = more liquid)",
            fn=_liquidity_amihud_20d,
        ),
        FactorSpec(
            name="volume_trend_20_60",
            category="liquidity",
            min_bars=60,
            description="Log ratio of 20-day to 60-day average dollar volume",
            fn=_volume_trend_20_60,
        ),
    )
    for spec in specs:
        registry.register(spec)
    for spec in build_fundamental_factor_specs():
        registry.register(spec)
    return registry


DEFAULT_REGISTRY = _build_default_registry()


def compute_factors(
    panel: MarketPanel,
    names: Iterable[str] | None = None,
    *,
    registry: FactorRegistry = DEFAULT_REGISTRY,
    preprocess: bool = True,
    winsorize: Literal["mad", "quantile", "none"] = "mad",
    neutralize_sectors: bool = False,
    exposures: Mapping[str, pd.DataFrame] | None = None,
    standardize: Literal["zscore", "rank", "none"] = "zscore",
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
    last_bar_only: bool = False,
) -> dict[str, pd.DataFrame]:
    """Compute and optionally preprocess a set of factors on ``panel``.

    ``last_bar_only`` preprocesses the last bar of each factor alone and returns
    one-row frames. Winsorizing, neutralizing and standardizing each act on one
    cross-section at a time, so that row is the last row of the full result; a
    caller that reads nothing but the last bar pays for that bar only.
    """
    selected = list(names) if names is not None else list(registry.names())
    sectors = panel.sectors if (neutralize_sectors and panel.sectors) else None

    result: dict[str, pd.DataFrame] = {}
    for name in selected:
        raw = registry.compute(name, panel)
        if preprocess and last_bar_only and not raw.empty:
            result[name] = preprocess_factor(
                raw.iloc[[-1]],
                winsorize=winsorize,
                sectors=sectors,
                exposures=exposures,
                standardize=standardize,
                min_group_size=min_group_size,
            )
        elif preprocess:
            result[name] = preprocess_factor(
                raw,
                winsorize=winsorize,
                sectors=sectors,
                exposures=exposures,
                standardize=standardize,
                min_group_size=min_group_size,
            )
        else:
            result[name] = raw
    return result
