"""Cross-sectional factor preprocessing, library, evaluation, and combination."""

from __future__ import annotations

from app.quant.factors.combiner import CombinedAlpha, combine_factors, symmetric_orthogonalize
from app.quant.factors.evaluation import (
    compute_factor_ic_series,
    evaluate_factor,
    factor_correlation_matrix,
)
from app.quant.factors.fundamental import (
    FUNDAMENTAL_FACTOR_NAMES,
    build_fundamental_factor_specs,
)
from app.quant.factors.library import (
    DEFAULT_REGISTRY,
    FactorRegistry,
    FactorSpec,
    compute_factors,
)
from app.quant.factors.preprocess import (
    DEFAULT_MIN_GROUP_SIZE,
    POOLED_GROUP_LABEL,
    POOLED_SYMBOL_LIST_CAP,
    neutralize_cross_sectional,
    preprocess_factor,
    rank_cross_sectional,
    sector_neutralization_summary,
    winsorize_mad,
    winsorize_quantile,
    zscore_cross_sectional,
)

__all__ = [
    "CombinedAlpha",
    "DEFAULT_MIN_GROUP_SIZE",
    "DEFAULT_REGISTRY",
    "FUNDAMENTAL_FACTOR_NAMES",
    "FactorRegistry",
    "FactorSpec",
    "POOLED_GROUP_LABEL",
    "POOLED_SYMBOL_LIST_CAP",
    "build_fundamental_factor_specs",
    "combine_factors",
    "compute_factor_ic_series",
    "compute_factors",
    "evaluate_factor",
    "factor_correlation_matrix",
    "neutralize_cross_sectional",
    "preprocess_factor",
    "rank_cross_sectional",
    "sector_neutralization_summary",
    "symmetric_orthogonalize",
    "winsorize_mad",
    "winsorize_quantile",
    "zscore_cross_sectional",
]
