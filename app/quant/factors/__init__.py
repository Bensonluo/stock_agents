"""Cross-sectional factor preprocessing, library, evaluation, and combination."""

from __future__ import annotations

from app.quant.factors.combiner import CombinedAlpha, combine_factors, symmetric_orthogonalize
from app.quant.factors.evaluation import (
    compute_factor_ic_series,
    evaluate_factor,
    factor_correlation_matrix,
)
from app.quant.factors.library import (
    DEFAULT_REGISTRY,
    FactorRegistry,
    FactorSpec,
    compute_factors,
)
from app.quant.factors.preprocess import (
    neutralize_cross_sectional,
    preprocess_factor,
    rank_cross_sectional,
    winsorize_mad,
    winsorize_quantile,
    zscore_cross_sectional,
)

__all__ = [
    "CombinedAlpha",
    "DEFAULT_REGISTRY",
    "FactorRegistry",
    "FactorSpec",
    "combine_factors",
    "compute_factor_ic_series",
    "compute_factors",
    "evaluate_factor",
    "factor_correlation_matrix",
    "neutralize_cross_sectional",
    "preprocess_factor",
    "rank_cross_sectional",
    "symmetric_orthogonalize",
    "winsorize_mad",
    "winsorize_quantile",
    "zscore_cross_sectional",
]
