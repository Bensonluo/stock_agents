"""Multi-strategy engine and meta-allocator for low-frequency quantitative portfolios."""

from __future__ import annotations

from app.quant.strategies.allocator import (
    MetaAllocationResult,
    MultiStrategyAllocator,
    MultiStrategySchedule,
    run_multi_strategy_schedule,
)
from app.quant.strategies.base import Strategy, StrategySignal, generate_weight_schedule
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy

__all__ = [
    "CrossSectionalFactorStrategy",
    "DefensiveRiskStrategy",
    "DualMomentumStrategy",
    "MeanReversionStrategy",
    "MetaAllocationResult",
    "MultiStrategyAllocator",
    "MultiStrategySchedule",
    "Strategy",
    "StrategySignal",
    "generate_weight_schedule",
    "run_multi_strategy_schedule",
]
