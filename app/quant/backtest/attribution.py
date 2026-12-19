"""Strategy-sleeve diversification attribution and transaction-cost decomposition."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from app.backtest.metrics import TRADING_DAYS_PER_YEAR


def compute_cost_attribution(
    trades: list[dict[str, Any]],
    initial_cash: float,
) -> dict[str, Any]:
    """Decompose realized trading friction into commission/tax, slippage, and market impact."""
    total_commission_and_tax = sum(float(t.get("commission_and_tax", 0.0)) for t in trades)
    total_slippage = sum(float(t.get("slippage_cost", 0.0)) for t in trades)
    total_impact = sum(float(t.get("impact_cost", 0.0)) for t in trades)
    total_notional = sum(float(t.get("gross_value", 0.0)) for t in trades)
    total_friction = total_commission_and_tax + total_slippage + total_impact

    denom = max(float(initial_cash), 1e-12)
    return {
        "total_trades_sides": len(trades),
        "total_traded_notional": round(total_notional, 2),
        "total_commission_and_tax": round(total_commission_and_tax, 4),
        "total_slippage_cost": round(total_slippage, 4),
        "total_impact_cost": round(total_impact, 4),
        "total_friction": round(total_friction, 4),
        "friction_bps_of_initial_equity": round((total_friction / denom) * 10_000.0, 2),
        "avg_friction_bps_per_side": (
            round((total_friction / total_notional) * 10_000.0, 2) if total_notional > 1e-9 else 0.0
        ),
    }


def compute_sleeve_attribution(
    sleeve_returns: pd.DataFrame,
    sleeve_weights_history: pd.DataFrame,
    portfolio_returns: pd.Series,
    inactive_history: Sequence[Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Attribute return, volatility, Sharpe, and diversification across strategy sleeves."""
    if sleeve_returns.empty:
        return {"sleeves": {}, "diversification_ratio": None, "correlation_matrix": {}}

    aligned_dates = sleeve_returns.index.intersection(portfolio_returns.index)
    sr = sleeve_returns.reindex(aligned_dates).fillna(0.0)
    pr = portfolio_returns.reindex(aligned_dates).fillna(0.0)

    # Forward-fill rebalance-date sleeve weights onto daily trading dates, shifted by 1 bar
    daily_w = (
        sleeve_weights_history.reindex(aligned_dates)
        .ffill()
        .shift(1)
        .fillna(0.0)
        .reindex(columns=sr.columns, fill_value=0.0)
    )

    sleeves_summary: dict[str, dict[str, float | None]] = {}
    weighted_vol_sum = 0.0

    for name in sr.columns:
        col = sr[name]
        w_col = daily_w[name]
        avg_w = float(w_col.mean())
        ann_ret = float(col.mean() * TRADING_DAYS_PER_YEAR)
        std = float(col.std(ddof=1)) if len(col) > 1 else 0.0
        ann_vol = float(std * np.sqrt(TRADING_DAYS_PER_YEAR))
        sharpe = round(ann_ret / ann_vol, 4) if ann_vol > 1e-12 else None
        contrib = float((w_col * col).sum())

        weighted_vol_sum += avg_w * ann_vol
        sleeves_summary[str(name)] = {
            "avg_weight": round(avg_w, 4),
            "annualized_return": round(ann_ret, 6),
            "annualized_volatility": round(ann_vol, 6),
            "sharpe": sharpe,
            "cumulative_return_contribution": round(contrib, 6),
        }

    if inactive_history is not None and len(inactive_history) == len(sleeve_weights_history):
        _state_sleeves_without_signal(
            sleeves_summary, sleeve_weights_history.index, inactive_history
        )

    # Combine weighted sleeve stream for an apples-to-apples diversification ratio
    blended_stream = (daily_w * sr).sum(axis=1)
    blended_std = float(blended_stream.std(ddof=1)) if len(blended_stream) > 1 else 0.0
    blended_ann_vol = float(blended_std * np.sqrt(TRADING_DAYS_PER_YEAR))
    div_ratio = (
        round(weighted_vol_sum / blended_ann_vol, 4)
        if blended_ann_vol > 1e-12 and weighted_vol_sum > 0.0
        else None
    )

    corr_dict: dict[str, dict[str, float | None]] = {}
    if len(sr) >= 5:
        corr_df = sr.corr()
        for r_name in corr_df.index:
            corr_dict[str(r_name)] = {
                str(c_name): (
                    round(float(corr_df.loc[r_name, c_name]), 4)
                    if np.isfinite(corr_df.loc[r_name, c_name])
                    else None
                )
                for c_name in corr_df.columns
            }

    port_vol = (
        round(float(pr.std(ddof=1) * np.sqrt(TRADING_DAYS_PER_YEAR)), 6) if len(pr) > 1 else None
    )
    return {
        "sleeves": sleeves_summary,
        "diversification_ratio": div_ratio,
        "portfolio_annualized_volatility": port_vol,
        "correlation_matrix": corr_dict,
    }


def _state_sleeves_without_signal(
    sleeves: dict[str, dict[str, Any]],
    dates: pd.Index,
    inactive_history: Sequence[Mapping[str, str]],
) -> None:
    """Write onto each sleeve how often, until when and why it named no target.

    ``inactive_history`` holds one row per rebalance date of ``dates``. The
    three fields are written to a sleeve that was inactive at least once; a
    sleeve always active keeps the fields it had. A sleeve that named no target
    through the last rebalance reads ``first_signal_date`` as ``None``.
    """
    for name in sleeves:
        rows = [(date, row[name]) for date, row in zip(dates, inactive_history) if name in row]
        if not rows:
            continue
        reasons: dict[str, int] = {}
        for _, reason in rows:
            reasons[reason] = reasons.get(reason, 0) + 1
        first = next((date for date, row in zip(dates, inactive_history) if name not in row), None)
        sleeves[name] = {
            **sleeves[name],
            "rebalances_without_signal": len(rows),
            "first_signal_date": None if first is None else first.strftime("%Y-%m-%d"),
            "inactive_reasons": reasons,
        }
