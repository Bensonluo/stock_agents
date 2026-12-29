"""Persistent trading mandate attached to a paper account for the automated daily cycle.

A mandate is the complete instruction set the paper-trading daily cycle needs to run an
account without operator input: which universe to load, which strategy sleeves to
combine, how often to rebalance, and the risk limits applied on the way in. Catalog
validation (strategy ids, allocator names, universe names) happens at the API
boundary; this module only guarantees the structural invariants.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any

DEFAULT_MANDATE_STRATEGIES: tuple[str, ...] = (
    "cross_sectional",
    "dual_momentum",
    "mean_reversion",
    "defensive",
)


@dataclass(frozen=True)
class PaperMandate:
    """Immutable trading mandate stored alongside a paper account.

    ``soft_drawdown`` / ``hard_drawdown`` mirror the backtest engine's graded
    portfolio-level de-risking (both set, or both ``None`` to disable).
    ``turnover_deadband`` reaches the rebalancer, which keeps a held position at
    its weight when its target moved by less than the band; a name that enters or
    leaves the target is traded whatever its weight.
    ``fit_target_to_capital`` has each target fitted to the account's equity
    before any order is drawn, so that a small account holds the names it can
    carry in lots instead of the ones whose lots happen to be cheap; no kept name
    then weighs over ``max_single_weight``. It is on unless a mandate turns it
    off. ``selection_buffer`` widens the rank band a cross-sectional sleeve keeps
    a held name in; the target is read from the schedule a backtest runs, so no
    held set is stored. 0 is the plain top-k.
    """

    enabled: bool = True
    universe: str | None = None
    symbols: tuple[str, ...] = ()
    period: str = "2y"
    strategies: tuple[str, ...] = DEFAULT_MANDATE_STRATEGIES
    allocation_method: str = "risk_parity"
    rebalance_freq: str = "monthly"
    regime_tilts: bool = True
    target_vol: float | None = 0.12
    soft_drawdown: float | None = 0.10
    hard_drawdown: float | None = 0.20
    max_single_weight: float = 0.25
    max_sector_weight: float | None = 0.40
    max_drawdown_kill_switch: float = 0.20
    turnover_deadband: float = 0.005
    impact_coeff: float = 0.0
    min_trade_notional: float = 500.0
    cash_buffer_pct: float = 0.01
    fit_target_to_capital: bool = True
    selection_buffer: float = 0.0

    def __post_init__(self) -> None:
        if bool(self.universe) == bool(self.symbols):
            raise ValueError("A mandate needs exactly one of 'universe' or 'symbols'")
        if not self.strategies:
            raise ValueError("A mandate needs at least one strategy sleeve")
        if (self.soft_drawdown is None) != (self.hard_drawdown is None):
            raise ValueError("soft_drawdown and hard_drawdown must be set together")
        if self.impact_coeff < 0 or self.min_trade_notional < 0:
            raise ValueError("Impact coefficient and minimum trade amount must be non-negative")
        if not 0 <= self.cash_buffer_pct < 1:
            raise ValueError("Cash buffer must be in [0, 1)")
        if not (0.0 <= self.selection_buffer <= 1.0):
            raise ValueError(
                f"selection_buffer must be within 0 and 1, got {self.selection_buffer}"
            )

    @property
    def panel_key(self) -> tuple[str | None, tuple[str, ...], str]:
        """Identifies mandates that can share one loaded ``MarketPanel`` per cycle."""
        return (self.universe, tuple(self.symbols), self.period)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly mapping (tuples become lists)."""
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PaperMandate:
        """Rebuild a mandate from stored JSON; unknown keys from newer rows are ignored."""
        known = {f.name for f in fields(cls)}
        data: dict[str, Any] = {k: v for k, v in raw.items() if k in known}
        # Preset backtests serialize the unused symbol list as null. Apply the
        # tuple default both on first binding and on reload of older mandates.
        if data.get("symbols") is None:
            data.pop("symbols", None)
        for name in ("symbols", "strategies"):
            if isinstance(data.get(name), list):
                data[name] = tuple(str(item) for item in data[name])
        return cls(**data)
