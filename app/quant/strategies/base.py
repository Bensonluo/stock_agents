"""Strategy protocol, signal dataclass, and point-in-time schedule generator."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import pandas as pd

from app.quant.data.panel import MarketPanel, RebalanceFreq


@dataclass(frozen=True)
class StrategySignal:
    """Point-in-time target portfolio weights emitted by a strategy on date ``as_of``."""

    strategy_name: str
    as_of: pd.Timestamp
    target_weights: pd.Series
    scores: pd.Series | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class Strategy(Protocol):
    """Unified interface for every low-frequency quantitative strategy sleeve.

    Implementations receive a strictly point-in-time ``MarketPanel`` truncated to
    ``as_of`` and must never mutate the input panel.
    """

    name: str
    family: str
    min_history: int

    def generate_weights(
        self,
        panel: MarketPanel,
        *,
        current_weights: pd.Series | None = None,
    ) -> StrategySignal: ...


CASH_REASON_KINDS = {
    "insufficient_history": "missing_data",
    "missing_fundamentals": "missing_data",
    "no_valid_scores": "missing_data",
    "insufficient_return_history": "missing_data",
    "missing_factor_data": "missing_data",
    "no_tradable_assets": "untradable",
    "no_oversold_uptrend_pullbacks": "active_cash",
    "negative_absolute_momentum": "active_cash",
}


def cash_reason_kind(reason: str | None) -> str:
    """Classify a stated cash reason without assuming unknown reasons are choices."""
    return CASH_REASON_KINDS.get(reason, "unknown")


def zero_signal(
    strategy_name: str,
    panel: MarketPanel,
    *,
    reason: str,
    scores: pd.Series | None = None,
) -> StrategySignal:
    """Emit an honest 0% equity / 100% cash signal with diagnostic metadata."""
    zeros = pd.Series(0.0, index=list(panel.symbols), dtype=float)
    return StrategySignal(
        strategy_name=strategy_name,
        as_of=panel.dates[-1],
        target_weights=zeros,
        scores=scores,
        metadata={"status": "cash", "reason": reason, "passing_assets": 0},
    )


def tradable_candidates(panel: MarketPanel) -> list[str]:
    """Return symbols tradable and not locked limit-up on the latest bar of ``panel``."""
    tradable = panel.tradable_mask().iloc[-1]
    limit_up = panel.limit_up_mask(last_bar=True).iloc[-1]
    eligible = tradable & (~limit_up)
    return [str(sym) for sym in panel.symbols if bool(eligible.get(sym, False))]


def generate_weight_schedule(
    strategy: Strategy,
    panel: MarketPanel,
    *,
    rebalance_freq: RebalanceFreq = "monthly",
    rebalance_dates: Sequence[pd.Timestamp] | None = None,
) -> pd.DataFrame:
    """Generate a ``rebalance_dates x symbols`` target-weight table without lookahead.

    Structurally enforces point-in-time safety by calling ``panel.slice_until(dt)``
    before invoking ``strategy.generate_weights`` on each rebalance date.
    """
    dates = (
        pd.DatetimeIndex(rebalance_dates)
        if rebalance_dates is not None
        else panel.rebalance_dates(rebalance_freq)
    )
    rows: list[pd.Series] = []
    prev_weights: pd.Series | None = None

    for dt in dates:
        pit_panel = panel.slice_until(dt)
        signal = strategy.generate_weights(pit_panel, current_weights=prev_weights)
        aligned = signal.target_weights.reindex(list(panel.symbols)).fillna(0.0).astype(float)
        rows.append(aligned)
        prev_weights = aligned

    return pd.DataFrame(rows, index=dates, columns=list(panel.symbols), dtype=float)
