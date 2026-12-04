"""Point-in-time fundamental, valuation, quality, growth, and size cross-sectional factors.

Every formula follows the repository's two factor-library contracts:
1. **Point-in-time & split-proof**: reads pre-aligned PIT total-currency matrices
   from ``panel.fundamentals`` and daily unadjusted ``panel.market_caps`` rather
   than mixing front-adjusted prices with unadjusted per-share accounting figures.
2. **Consistent directional sign & honest refusal**: higher values represent
   stronger expected forward returns (cheaper valuation, smaller cap, higher ROE /
   margins / cash-backed earnings, lower leverage, faster growth). Missing inputs
   or non-positive denominators yield ``NaN`` rather than fabricated zeros.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from app.quant.data.panel import MarketPanel

if TYPE_CHECKING:
    from app.quant.factors.library import FactorSpec

FUNDAMENTAL_FACTOR_NAMES: tuple[str, ...] = (
    "value_ep_ttm",
    "value_bp",
    "value_sp_ttm",
    "value_cfp_ttm",
    "size_small_cap",
    "quality_roe_ttm",
    "quality_gross_margin",
    "quality_cash_earnings",
    "quality_low_leverage",
    "growth_ni_yoy",
    "growth_rev_yoy",
)


def _nan_frame(panel: MarketPanel) -> pd.DataFrame:
    return pd.DataFrame(np.nan, index=panel.dates, columns=panel.close.columns, dtype=float)


def _get_fundamental(panel: MarketPanel, field: str) -> pd.DataFrame | None:
    df = panel.fundamentals.get(field)
    if df is None:
        return None
    return df.reindex(index=panel.dates, columns=panel.close.columns).astype(float)


def _safe_ratio(
    numer: pd.DataFrame | None,
    denom: pd.DataFrame | None,
    panel: MarketPanel,
    *,
    require_positive_numer: bool = False,
) -> pd.DataFrame:
    if numer is None or denom is None:
        return _nan_frame(panel)
    num = numer.reindex(index=panel.dates, columns=panel.close.columns).astype(float)
    den = denom.reindex(index=panel.dates, columns=panel.close.columns).astype(float)
    if require_positive_numer:
        num = num.where(np.isfinite(num) & (num > 0.0))
    den = den.where(np.isfinite(den) & (den > 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = num / den
    return ratio.replace([np.inf, -np.inf], np.nan)


def _value_ep_ttm(panel: MarketPanel) -> pd.DataFrame:
    """Earnings yield: trailing 12-month parent net profit / total market cap."""
    return _safe_ratio(_get_fundamental(panel, "ni_ttm"), panel.market_caps, panel)


def _value_bp(panel: MarketPanel) -> pd.DataFrame:
    """Book-to-price ratio (Fama-French HML): PIT positive book equity / total market cap."""
    return _safe_ratio(
        _get_fundamental(panel, "book_equity"),
        panel.market_caps,
        panel,
        require_positive_numer=True,
    )


def _value_sp_ttm(panel: MarketPanel) -> pd.DataFrame:
    """Sales-to-price ratio: trailing 12-month operating revenue / total market cap."""
    return _safe_ratio(
        _get_fundamental(panel, "revenue_ttm"),
        panel.market_caps,
        panel,
        require_positive_numer=True,
    )


def _value_cfp_ttm(panel: MarketPanel) -> pd.DataFrame:
    """Operating cash flow yield: trailing 12-month OCF / total market cap."""
    return _safe_ratio(_get_fundamental(panel, "ocf_ttm"), panel.market_caps, panel)


def _size_small_cap(panel: MarketPanel) -> pd.DataFrame:
    """Negated log total market cap (Fama-French SMB: smaller firms score higher)."""
    if panel.market_caps is None:
        return _nan_frame(panel)
    mc = panel.market_caps.reindex(index=panel.dates, columns=panel.close.columns).astype(float)
    pos = mc.where(np.isfinite(mc) & (mc > 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        return (-np.log(pos)).replace([np.inf, -np.inf], np.nan)


def _quality_roe_ttm(panel: MarketPanel) -> pd.DataFrame:
    """Trailing 12-month return on equity (NI_TTM / PIT book equity)."""
    roe = _get_fundamental(panel, "roe_ttm")
    return _nan_frame(panel) if roe is None else roe.replace([np.inf, -np.inf], np.nan)


def _quality_gross_margin(panel: MarketPanel) -> pd.DataFrame:
    """Latest PIT gross profit margin (NaN for financial firms without gross margin)."""
    gm = _get_fundamental(panel, "gross_margin")
    return _nan_frame(panel) if gm is None else gm.replace([np.inf, -np.inf], np.nan)


def _quality_cash_earnings(panel: MarketPanel) -> pd.DataFrame:
    """Cash-backed earnings quality (Sloan accrual inverse): (OCF_TTM - NI_TTM) / Book Equity."""
    ocf = _get_fundamental(panel, "ocf_ttm")
    ni = _get_fundamental(panel, "ni_ttm")
    bv = _get_fundamental(panel, "book_equity")
    if ocf is None or ni is None or bv is None:
        return _nan_frame(panel)
    return _safe_ratio(ocf - ni, bv, panel)


def _quality_low_leverage(panel: MarketPanel) -> pd.DataFrame:
    """Negated debt-to-asset ratio (higher = more conservative balance sheet)."""
    lev = _get_fundamental(panel, "debt_to_asset")
    return _nan_frame(panel) if lev is None else (-lev).replace([np.inf, -np.inf], np.nan)


def _growth_ni_yoy(panel: MarketPanel) -> pd.DataFrame:
    """Latest PIT YoY parent net profit growth rate."""
    g = _get_fundamental(panel, "net_profit_yoy")
    return _nan_frame(panel) if g is None else g.replace([np.inf, -np.inf], np.nan)


def _growth_rev_yoy(panel: MarketPanel) -> pd.DataFrame:
    """Latest PIT YoY operating revenue growth rate."""
    g = _get_fundamental(panel, "revenue_yoy")
    return _nan_frame(panel) if g is None else g.replace([np.inf, -np.inf], np.nan)


def build_fundamental_factor_specs() -> tuple[FactorSpec, ...]:
    """Return ``FactorSpec`` definitions for all built-in PIT fundamental factors."""
    from app.quant.factors.library import FactorSpec

    return (
        FactorSpec(
            name="value_ep_ttm",
            category="value",
            min_bars=1,
            description="Earnings yield (PIT trailing 12-month parent net profit / total market cap)",
            fn=_value_ep_ttm,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="value_bp",
            category="value",
            min_bars=1,
            description="Book-to-price ratio (PIT shareholders book equity / total market cap)",
            fn=_value_bp,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="value_sp_ttm",
            category="value",
            min_bars=1,
            description="Sales-to-price ratio (PIT trailing 12-month revenue / total market cap)",
            fn=_value_sp_ttm,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="value_cfp_ttm",
            category="value",
            min_bars=1,
            description="Operating cash flow yield (PIT trailing 12-month OCF / total market cap)",
            fn=_value_cfp_ttm,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="size_small_cap",
            category="size",
            min_bars=1,
            description="Negated log total market cap (SMB size factor; smaller cap scores higher)",
            fn=_size_small_cap,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="quality_roe_ttm",
            category="quality",
            min_bars=1,
            description="PIT trailing 12-month return on equity (NI_TTM / book equity)",
            fn=_quality_roe_ttm,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="quality_gross_margin",
            category="quality",
            min_bars=1,
            description="Latest PIT gross profit margin (NaN for financials without gross margin)",
            fn=_quality_gross_margin,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="quality_cash_earnings",
            category="quality",
            min_bars=1,
            description="Cash-backed earnings quality ((OCF_TTM - NI_TTM) / book equity; lower accruals)",
            fn=_quality_cash_earnings,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="quality_low_leverage",
            category="quality",
            min_bars=1,
            description="Negated PIT debt-to-asset ratio (balance-sheet conservatism)",
            fn=_quality_low_leverage,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="growth_ni_yoy",
            category="growth",
            min_bars=1,
            description="Latest PIT year-over-year parent net profit growth rate",
            fn=_growth_ni_yoy,
            requires_fundamentals=True,
        ),
        FactorSpec(
            name="growth_rev_yoy",
            category="growth",
            min_bars=1,
            description="Latest PIT year-over-year operating revenue growth rate",
            fn=_growth_rev_yoy,
            requires_fundamentals=True,
        ),
    )
