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


def _book_contributions(
    equity: pd.Series,
    held_weights: pd.DataFrame,
    name_returns: pd.DataFrame,
    book_contrib_history: Mapping[pd.Timestamp, pd.DataFrame],
) -> pd.DataFrame | None:
    """What each sleeve made on the book the run actually held, per bar.

    A bar's profit and loss is split name by name (the weight held on the bar
    before times the name's return), and a name's part goes to the sleeves in
    the shares they asked for it at the rebalance in force, so a fill, a whole
    lot or a held-back resize changes no sleeve's share of what was held. A
    name no sleeve asked for goes to none of them.
    """
    if not book_contrib_history or held_weights is None or name_returns is None:
        return None
    names = held_weights.columns
    sleeves = sorted({str(c) for frame in book_contrib_history.values() for c in frame.columns})
    rebalance_dates = [pd.Timestamp(d) for d in sorted(book_contrib_history)]
    held = held_weights.reindex(equity.index).shift(1).fillna(0.0)
    returns = name_returns.reindex(equity.index).reindex(columns=names).fillna(0.0)
    per_bar = pd.DataFrame(0.0, index=equity.index, columns=sleeves)
    in_force = (
        np.searchsorted(
            np.array(rebalance_dates, dtype="datetime64[ns]"), equity.index.values, side="left"
        )
        - 1
    )
    for k, date in enumerate(rebalance_dates):
        bars = in_force == k
        if not bars.any():
            continue
        asked = book_contrib_history[date].reindex(index=names, columns=sleeves).fillna(0.0)
        asked_abs = asked.abs().sum(axis=1)
        share = asked.div(asked_abs.where(asked_abs > 1e-12, np.nan), axis=0).fillna(0.0)
        pnl = held.loc[bars] * returns.loc[bars]
        per_bar.loc[bars] = pnl.to_numpy() @ share.to_numpy()
    return per_bar


def drawdown_sleeve_contributions(
    episodes: Sequence[Mapping[str, Any]],
    equity: pd.Series,
    sleeve_returns: pd.DataFrame | None,
    sleeve_weights_history: pd.DataFrame | None,
    overlay_scale_history: pd.Series | None = None,
    book_contrib_history: Mapping[pd.Timestamp, pd.DataFrame] | None = None,
    held_weights: pd.DataFrame | None = None,
    name_returns: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Each drawdown episode with what every strategy sleeve made it lose or earn.

    The way a tear sheet names the positions a drawdown came from, an episode
    is read from the bar after its peak through its trough, and each sleeve's
    return over those bars is added up weighted by the sleeve weight held on
    the bar before (``compute_sleeve_attribution`` reads the same weights). A
    sleeve that held no weight on a bar adds nothing. The contributions are
    stated as they add up; the episode's depth is its own, and the two need not
    match to the last digit, since costs and the drift of the book between
    rebalances are the portfolio's and no sleeve's. A sleeve's shadow return is
    read on its own book before the allocator's overlays, so each is scaled by
    the share the overlays left in the target at the rebalance in force
    (``overlay_scale_history``; one when a schedule states none). Each episode
    also states ``sleeve_blend``, the contributions added up: the sleeve book
    moves by more or less than the equity does, so the two are stated side by
    side rather than made to agree. A run that states no sleeve return returns
    its episodes as they were.

    With the book the run held (``held_weights``, ``name_returns``) and what
    each sleeve asked for at each rebalance (``book_contrib_history``), the
    contributions are read off that book instead (``_book_contributions``):
    they then add up to what the held book made over the fall, and the
    shadow returns and the overlay scale are not read.
    """
    if len(episodes) == 0:
        return []
    book = _book_contributions(equity, held_weights, name_returns, book_contrib_history or {})
    if book is not None:
        stated: list[dict[str, Any]] = []
        for episode in episodes:
            window = (equity.index > pd.Timestamp(episode["peak_date"])) & (
                equity.index <= pd.Timestamp(episode["trough_date"])
            )
            row = dict(episode)
            contributions = {str(n): round(float(v), 6) for n, v in book.loc[window].sum().items()}
            row["sleeve_contributions"] = contributions
            row["sleeve_blend"] = round(sum(contributions.values()), 6)
            stated.append(row)
        return stated
    if sleeve_returns is None or sleeve_returns.empty:
        return [dict(episode) for episode in episodes]
    daily_w = (
        sleeve_weights_history.reindex(equity.index)
        .ffill()
        .shift(1)
        .fillna(0.0)
        .reindex(columns=sleeve_returns.columns, fill_value=0.0)
        if sleeve_weights_history is not None and not sleeve_weights_history.empty
        else pd.DataFrame(0.0, index=equity.index, columns=sleeve_returns.columns)
    )
    returns = sleeve_returns.reindex(equity.index).fillna(0.0)
    scale = (
        overlay_scale_history.reindex(equity.index).ffill().shift(1).fillna(1.0)
        if overlay_scale_history is not None and not overlay_scale_history.empty
        else pd.Series(1.0, index=equity.index)
    )
    stated: list[dict[str, Any]] = []
    for episode in episodes:
        after_peak = equity.index > pd.Timestamp(episode["peak_date"])
        through_trough = equity.index <= pd.Timestamp(episode["trough_date"])
        window = after_peak & through_trough
        row = dict(episode)
        row["sleeve_contributions"] = {
            str(name): round(
                float(
                    (
                        daily_w.loc[window, name] * scale.loc[window] * returns.loc[window, name]
                    ).sum()
                ),
                6,
            )
            for name in sleeve_returns.columns
        }
        # The sleeve book's own return over the fall, the contributions added up.
        row["sleeve_blend"] = round(sum(row["sleeve_contributions"].values()), 6)
        stated.append(row)
    return stated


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
