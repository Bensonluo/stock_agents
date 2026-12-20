"""Service facade orchestrating multi-factor research, backtesting, walk-forward, and OMS signals.

Keeps FastAPI route handlers thin and enforces strict RFC-8259 JSON sanitization
(replacing NaN/Inf floats and NumPy/Pandas types before serialization).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, is_dataclass, replace
from typing import Any

import numpy as np
import pandas as pd

from app.backtest.metrics import drawdown_episodes
from app.quant.backtest.attribution import drawdown_sleeve_contributions
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    _resolve_defaults,
    backtest_multi_strategy,
)
from app.quant.backtest.walkforward import (
    CandidateFactory,
    PurgedWalkForwardConfig,
    run_purged_walk_forward,
)
from app.quant.backtest.walkforward_archive import export_panel_archive
from app.quant.backtest.walkforward_snapshot import (
    close_coverage,
    field_coverage,
    panel_fingerprint,
)
from app.quant.backtest.warmup import since_first_target
from app.quant.data.loader import PRESET_UNIVERSES
from app.quant.data.panel import MarketPanel, RebalanceFreq
from app.quant.data.universe import INDEX_UNIVERSES, MEMBERSHIP_CAVEAT, MEMBERSHIP_POINT_IN_TIME
from app.quant.factors.evaluation import evaluate_factor, factor_correlation_matrix
from app.quant.factors.library import DEFAULT_REGISTRY, compute_factors
from app.quant.factors.multiple_testing import multiple_testing_reading
from app.quant.factors.preprocess import DEFAULT_MIN_GROUP_SIZE, sector_neutralization_summary
from app.quant.portfolio.capital_fit import DEFAULT_MAX_WEIGHT
from app.quant.strategies.allocator import (
    AllocationMethod,
    MultiStrategyAllocator,
    run_multi_strategy_schedule,
)
from app.quant.strategies.base import Strategy
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy
from app.quant.strategies.mean_reversion import MeanReversionStrategy
from app.quant.strategies.time_series import DualMomentumStrategy

# The Chinese name of each universe the page shows beside the English `name`.
UNIVERSE_NAMES_ZH: dict[str, str] = {
    "us_core_leaders": "美股大盘跨行业龙头(12 只)",
    "cn_csi300_leaders": "沪深 300 行业龙头(10 只)",
    "us_sector_etfs": "美股行业与防御类资产 ETF",
    "cn_csi300_index": "沪深 300 指数成分股",
    "cn_csi500_index": "中证 500 指数成分股",
    "cn_csi1000_index": "中证 1000 指数成分股",
}

# The Chinese description and caveat of an index universe, as the page states them beside the
# English `description` and `caveat`, which a log or a test reads.
INDEX_DESCRIPTIONS_ZH: dict[str, str] = {
    "cn_csi300_index": (
        "沪深 300 的公布成分:规模大、流动性好的 A 股,按申万一级行业分类。成分取最新公布名单。"
    ),
    "cn_csi500_index": (
        "中证 500 的公布成分(指数公司称为中证小盘 500 指数),这里按申万一级行业分类。"
        "成分取最新公布名单。"
    ),
    "cn_csi1000_index": (
        "中证 1000 的公布成分:中证 800 以外流动性较好的小盘 A 股,按申万一级行业分类。"
        "成分取最新公布名单。"
    ),
}
MEMBERSHIP_CAVEAT_ZH = (
    "成分与行业分类取最新公布名单,不是按时点的历史成分:后来调入的股票在整个区间都按成分处理,"
    "这会让回测结果偏乐观(幸存者偏差)。"
)

ALLOCATION_METHODS: tuple[AllocationMethod, ...] = (
    "equal",
    "inv_vol",
    "risk_parity",
    "hrp",
    "static",
)

# The catalog a request names a strategy by. `name_zh` is the name the page shows beside the
# English `name`, which the tests and the CSV column read.
FACTOR_NAMES_ZH: dict[str, str] = {
    "momentum_12_1": "12 月动量(跳过近 1 月)",
    "momentum_6_1": "6 月动量(跳过近 1 月)",
    "momentum_risk_adj_6_1": "风险调整 6 月动量",
    "reversal_5d": "5 日反转",
    "reversal_20d": "20 日反转",
    "low_volatility_60d": "60 日低波动",
    "idiosyncratic_vol_60d": "60 日特质波动",
    "trend_ma_ratio_20_60": "20 与 60 日均线比",
    "price_efficiency_20d": "20 日价格效率",
    "liquidity_amihud_20d": "20 日流动性",
    "volume_trend_20_60": "20 与 60 日成交额比",
    "value_ep_ttm": "盈利收益率(滚动 12 月)",
    "value_bp": "市净率倒数",
    "value_sp_ttm": "销售市值比(滚动 12 月)",
    "value_cfp_ttm": "经营现金流收益率(滚动 12 月)",
    "size_small_cap": "小市值",
    "quality_roe_ttm": "净资产收益率(滚动 12 月)",
    "quality_gross_margin": "毛利率",
    "quality_cash_earnings": "现金盈利质量",
    "quality_low_leverage": "低杠杆",
    "growth_ni_yoy": "净利润同比增速",
    "growth_rev_yoy": "营业收入同比增速",
}

# What each factor measures, in the words a reader who does not read the formula
# would use; keyed by factor name as `FACTOR_NAMES_ZH` is.
FACTOR_DESCRIPTIONS_ZH: dict[str, str] = {
    "momentum_12_1": "过去 12 个月的累计收益,去掉近 1 个月;数值越高,前期涨得越多。",
    "momentum_6_1": "过去 6 个月的累计收益,去掉近 1 个月;数值越高,前期涨得越多。",
    "momentum_risk_adj_6_1": "6 月动量除以近 60 日的年化波动;同样的涨幅,波动越小数值越高。",
    "reversal_5d": "近 5 日收益取负;数值越高,近期跌得越多。",
    "reversal_20d": "近 20 日收益取负;数值越高,近一月跌得越多。",
    "low_volatility_60d": "近 60 日年化波动取负;数值越高,波动越小。",
    "idiosyncratic_vol_60d": "近 60 日相对基准的残差波动取负;数值越高,自身波动越小。",
    "trend_ma_ratio_20_60": "20 日均线相对 60 日均线的位置;高于零表示短期均线在长期均线上方。",
    "price_efficiency_20d": "近 20 日的 Kaufman 效率比,带方向;绝对值越接近 1,走势越平滑。",
    "liquidity_amihud_20d": "近 20 日 Amihud 非流动性比率的对数取负;数值越高,流动性越好。",
    "volume_trend_20_60": "20 日平均成交额与 60 日平均成交额之比的对数;高于零表示近期成交额放大。",
    "value_ep_ttm": "滚动 12 个月归母净利润除以总市值;数值越高,估值越便宜。",
    "value_bp": "归母净资产除以总市值;数值越高,估值越便宜。",
    "value_sp_ttm": "滚动 12 个月营业收入除以总市值;数值越高,估值越便宜。",
    "value_cfp_ttm": "滚动 12 个月经营现金流除以总市值;数值越高,估值越便宜。",
    "size_small_cap": "总市值取负对数;数值越高,市值越小。",
    "quality_roe_ttm": "滚动 12 个月净利润除以归母净资产;数值越高,盈利能力越好。",
    "quality_gross_margin": "当期毛利率;金融类公司没有毛利率时不计。",
    "quality_cash_earnings": "经营现金流与净利润之差除以归母净资产;数值越高,应计越少。",
    "quality_low_leverage": "资产负债率取负;数值越高,负债越少。",
    "growth_ni_yoy": "当期归母净利润同比增速。",
    "growth_rev_yoy": "当期营业收入同比增速。",
}

STRATEGY_CATALOG: dict[str, dict[str, Any]] = {
    "cross_sectional": {
        "id": "cross_sectional",
        "name": "Cross-Sectional Multi-Factor",
        "name_zh": "横截面多因子",
        "family": "cross_sectional",
        "description": "Purged multi-factor alpha (momentum, low volatility, trend, liquidity) with sector neutralization and inverse-volatility sizing.",
        "description_zh": (
            "剔除未来数据的横截面多因子选股(动量、低波动、趋势、流动性),做行业中性与反波动率加权。"
        ),
        "requires_fundamentals": False,
    },
    "dual_momentum": {
        "id": "dual_momentum",
        "name": "Dual Momentum (Time-Series + Relative)",
        "name_zh": "双动量(时序 + 相对强弱)",
        "family": "time_series",
        "description": "Multi-horizon excess-return trend gate with top-K relative strength selection and volatility targeting; retreats to cash in bear markets.",
        "description_zh": (
            "多周期超额收益趋势门控,按相对强弱选前 K 名,并做波动率目标;熊市退到现金。"
        ),
        "requires_fundamentals": False,
    },
    "mean_reversion": {
        "id": "mean_reversion",
        "name": "Trend-Gated Mean Reversion",
        "name_zh": "趋势门控均值回归",
        "family": "mean_reversion",
        "description": "Short-term pullback z-score filtered by long-term uptrend and graded market-regime exposure scaling.",
        "description_zh": (
            "短期回调 z 分数,叠加长期上升趋势过滤,并按市场状态分级调整仓位。"
        ),
        "requires_fundamentals": False,
    },
    "defensive": {
        "id": "defensive",
        "name": "Defensive Risk Parity / HRP",
        "name_zh": "防御型风险平价 / HRP",
        "family": "defensive",
        "description": "Ledoit-Wolf shrinkage covariance with Hierarchical Risk Parity and ex-ante volatility targeting for downside resilience.",
        "description_zh": (
            "Ledoit-Wolf 收缩协方差下的分层风险平价(HRP),配事前波动率目标。"
        ),
        "requires_fundamentals": False,
    },
    "fundamental_value_quality": {
        "id": "fundamental_value_quality",
        "name": "Fundamental Value & Quality (CN PIT)",
        "name_zh": "基本面价值与质量(CN PIT)",
        "family": "fundamental",
        "description": "Point-in-time CN A-share Value + Quality composite (EP TTM, CFP TTM, BP, ROE TTM, cash earnings, low leverage) with sector neutralization and inverse-volatility sizing.",
        "description_zh": (
            "按时点读取的 A 股价值与质量复合因子(EP TTM、CFP TTM、BP、ROE TTM、现金盈利、低杠杆),做行业中性与反波动率加权。"
        ),
        "requires_fundamentals": True,
    },
    "quality_value_momentum": {
        "id": "quality_value_momentum",
        "name": "Quality-Value-Momentum Blend (CN PIT)",
        "name_zh": "质量、价值与动量混合(CN PIT)",
        "family": "fundamental",
        "description": "Diversified Value, Quality, 12-1 Momentum, and Low-Volatility sleeve pairing negatively correlated value and momentum signals with PIT CN accounting filters.",
        "description_zh": (
            "价值、质量、12-1 动量与低波动分散配置,价值与动量信号负相关,带按时点的 A 股财报过滤。"
        ),
        "requires_fundamentals": True,
    },
}

WALKFORWARD_COMPOSITES: dict[str, tuple[tuple[str, ...], AllocationMethod]] = {
    "multi_risk_parity": (
        ("cross_sectional", "dual_momentum", "mean_reversion", "defensive"),
        "risk_parity",
    ),
    "multi_hrp": (
        ("cross_sectional", "dual_momentum", "mean_reversion", "defensive"),
        "hrp",
    ),
    "multi_fundamental_risk_parity": (
        ("cross_sectional", "fundamental_value_quality", "dual_momentum", "defensive"),
        "risk_parity",
    ),
}


def strategies_require_fundamentals(strategy_ids: Sequence[str]) -> bool:
    """Return True when any requested strategy or composite candidate requires PIT fundamentals."""
    for raw in strategy_ids:
        key, _ = split_candidate_key(raw)
        if key in STRATEGY_CATALOG:
            if bool(STRATEGY_CATALOG[key].get("requires_fundamentals", False)):
                return True
            continue
        composite = WALKFORWARD_COMPOSITES.get(key)
        if composite is not None:
            member_ids, _ = composite
            if any(
                bool(STRATEGY_CATALOG[m].get("requires_fundamentals", False)) for m in member_ids
            ):
                return True
    return False


def sanitize_json(value: Any) -> Any:
    """Recursively convert NumPy/Pandas/dataclass values to strict JSON primitives."""
    if value is None or isinstance(value, bool | str | int):
        return value
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        f = float(value)
        return f if np.isfinite(f) else None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, np.ndarray):
        return [sanitize_json(v) for v in value.tolist()]
    if isinstance(value, pd.Series):
        return {str(k): sanitize_json(v) for k, v in value.items()}
    if isinstance(value, pd.DataFrame):
        return {
            str(r): {str(c): sanitize_json(value.loc[r, c]) for c in value.columns}
            for r in value.index
        }
    if is_dataclass(value) and not isinstance(value, type):
        return sanitize_json(asdict(value))
    if isinstance(value, dict):
        return {str(k): sanitize_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [sanitize_json(v) for v in value]
    return value


def _index_universe_descriptors() -> dict[str, dict[str, Any]]:
    """The index universes as the catalog lists them.

    A descriptor carries no members: they are read from the provider when a
    load runs, so the catalog stays a static answer that asks nothing.
    """
    return {
        spec.id: {
            "id": spec.id,
            "name": spec.name,
            "name_zh": UNIVERSE_NAMES_ZH[spec.id],
            "market": spec.market,
            "description": spec.description,
            "description_zh": INDEX_DESCRIPTIONS_ZH[spec.id],
            "benchmark": spec.benchmark,
            "index_code": spec.index_code,
            "point_in_time": MEMBERSHIP_POINT_IN_TIME,
            "caveat": MEMBERSHIP_CAVEAT,
            "caveat_zh": MEMBERSHIP_CAVEAT_ZH,
        }
        for spec in INDEX_UNIVERSES.values()
    }


def get_quant_catalog() -> dict[str, Any]:
    """Return factors, strategies, meta-allocation methods, and the universes a request may name.

    ``universes`` are the presets, which list their symbols; ``index_universes``
    are the indices, whose members are read when a load runs.
    """
    factors = [
        {
            "name": spec.name,
            "family": spec.category,
            "min_bars": spec.min_bars,
            "name_zh": FACTOR_NAMES_ZH[spec.name],
            "description": spec.description,
            "description_zh": FACTOR_DESCRIPTIONS_ZH[spec.name],
            "requires_fundamentals": spec.requires_fundamentals,
        }
        for spec in DEFAULT_REGISTRY.specs()
    ]
    universes = {
        uid: {
            "id": u.id,
            "name": u.name,
            "name_zh": UNIVERSE_NAMES_ZH[u.id],
            "market": u.market,
            "description": u.description,
            "benchmark": u.benchmark,
            "symbols": list(u.symbols),
            "sectors": dict(u.sectors),
        }
        for uid, u in PRESET_UNIVERSES.items()
    }
    return {
        "factors": factors,
        "strategies": list(STRATEGY_CATALOG.values()),
        "allocation_methods": list(ALLOCATION_METHODS),
        "universes": universes,
        "index_universes": _index_universe_descriptors(),
    }


def build_strategy(
    strategy_id: str, *, selection_buffer: float = 0.0,
    factor_names: Sequence[str] | None = None,
) -> Strategy:
    """Instantiate one of the built-in low-frequency strategies by catalog key.

    ``selection_buffer`` is read by the cross-sectional strategies only: a name a
    sleeve holds stays while it ranks within ``k * (1 + buffer)``. Zero is the plain
    top-k a run had before the buffer was taken.
    """
    if factor_names is not None:
        if strategy_id.strip().lower() != "cross_sectional" or len(factor_names) != 1:
            raise ValueError("A factor rule requires one cross-sectional factor")
        factor = factor_names[0]
        DEFAULT_REGISTRY.get(factor)
        return CrossSectionalFactorStrategy(name=f"factor_rule:{factor}", factor_names=(factor,))
    return _with_buffer(_build_strategy(strategy_id), selection_buffer)


def _build_strategy(strategy_id: str) -> Strategy:
    """Instantiate one catalog strategy at its own parameters."""
    key = strategy_id.strip().lower()
    if key == "cross_sectional":
        return CrossSectionalFactorStrategy(name="cross_sectional")
    if key == "dual_momentum":
        return DualMomentumStrategy(name="dual_momentum")
    if key == "mean_reversion":
        return MeanReversionStrategy(name="mean_reversion")
    if key == "defensive":
        return DefensiveRiskStrategy(name="defensive")
    if key == "fundamental_value_quality":
        return CrossSectionalFactorStrategy(
            name="fundamental_value_quality",
            family="fundamental",
            factor_names=(
                "value_ep_ttm",
                "value_cfp_ttm",
                "value_bp",
                "quality_roe_ttm",
                "quality_cash_earnings",
                "quality_low_leverage",
            ),
            combine_method="static",
            factor_weights={
                "value_ep_ttm": 0.25,
                "value_cfp_ttm": 0.15,
                "value_bp": 0.10,
                "quality_roe_ttm": 0.20,
                "quality_cash_earnings": 0.15,
                "quality_low_leverage": 0.15,
            },
            top_k=None,
            top_quantile=0.50,
            weighting="inv_vol",
            max_weight=0.25,
            require_fundamental_coverage=True,
            min_history=60,
        )
    if key == "quality_value_momentum":
        return CrossSectionalFactorStrategy(
            name="quality_value_momentum",
            family="fundamental",
            factor_names=(
                "value_ep_ttm",
                "value_cfp_ttm",
                "quality_roe_ttm",
                "quality_cash_earnings",
                "momentum_6_1",
                "low_volatility_60d",
            ),
            combine_method="static",
            factor_weights={
                "value_ep_ttm": 0.20,
                "value_cfp_ttm": 0.10,
                "quality_roe_ttm": 0.15,
                "quality_cash_earnings": 0.15,
                "momentum_6_1": 0.25,
                "low_volatility_60d": 0.15,
            },
            top_k=None,
            top_quantile=0.50,
            weighting="inv_vol",
            max_weight=0.25,
            require_fundamental_coverage=True,
            min_history=140,
        )
    raise ValueError(f"Unknown strategy {strategy_id!r}. Available: {sorted(STRATEGY_CATALOG)}")


def _with_buffer(strategy: Strategy, selection_buffer: float) -> Strategy:
    if isinstance(strategy, CrossSectionalFactorStrategy):
        return replace(strategy, selection_buffer=selection_buffer)
    return strategy


def build_allocator(
    strategy_ids: Sequence[str],
    *,
    allocation_method: AllocationMethod = "risk_parity",
    regime_tilts: bool = True,
    target_vol: float | None = 0.12,
    max_single_weight: float = 0.25,
    max_sector_weight: float | None = 0.40,
    selection_buffer: float = 0.0,
    factor_names: Sequence[str] | None = None,
) -> MultiStrategyAllocator:
    """Build a ``MultiStrategyAllocator`` from catalog strategy IDs."""
    deduped = list(dict.fromkeys(s.strip().lower() for s in strategy_ids if s.strip()))
    if not deduped:
        raise ValueError("At least one strategy must be selected")
    strategies = [
        build_strategy(sid, selection_buffer=selection_buffer, factor_names=factor_names)
        for sid in deduped
    ]
    return MultiStrategyAllocator(
        strategies=strategies,
        method=allocation_method,
        regime_tilts=regime_tilts,
        target_vol=target_vol,
        max_single_weight=max_single_weight,
        max_sector_weight=max_sector_weight,
    )


def _sector_neutralization_summary(
    panel: MarketPanel,
    *,
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
) -> dict[str, Any] | None:
    """Summarize sector-group pooling on ``panel``'s latest cross-section."""
    if not panel.sectors:
        return None
    if panel.close.empty:
        active_symbols = list(panel.symbols)
    else:
        last_close = panel.close.iloc[-1].reindex(list(panel.symbols))
        active_symbols = [str(sym) for sym, val in last_close.items() if np.isfinite(val)]
    if not active_symbols:
        return None
    return sector_neutralization_summary(
        active_symbols,
        panel.sectors,
        min_group_size=min_group_size,
    )


def evaluate_factors_on_panel(
    panel: MarketPanel,
    *,
    factor_names: Sequence[str] | None = None,
    horizons: Sequence[int] = (1, 5, 10, 20),
    n_quantiles: int = 5,
    neutralize_sectors: bool = True,
    rebalance_freq: RebalanceFreq | None = None,
) -> dict[str, Any]:
    """Compute factors, run Alphalens multi-horizon evaluation, and compute correlation matrix."""
    selected = list(factor_names) if factor_names else list(DEFAULT_REGISTRY.names())
    computed = compute_factors(
        panel,
        names=selected,
        preprocess=True,
        neutralize_sectors=neutralize_sectors,
    )
    tearsheets: dict[str, Any] = {}
    for name, df in computed.items():
        raw = evaluate_factor(
            df,
            panel,
            horizons=horizons,
            n_quantiles=n_quantiles,
            rebalance_freq=rebalance_freq,
            factor_name=name,
        )
        tearsheets[name] = {
            "factor_name": raw["factor_name"],
            "execution": raw["execution"],
            "rebalance_freq": raw["rebalance_freq"],
            "evaluated_dates": raw["evaluated_dates"],
            "mean_coverage": raw["mean_coverage"],
            # The bars the factor needs before it has a value, beside the bars the
            # window held: past the second, its rows read no IC and say why.
            "min_bars": DEFAULT_REGISTRY.get(name).min_bars,
            "window_bars": int(len(panel.dates)),
            "turnover": raw["turnover"],
            "horizons": {str(h): payload for h, payload in raw["by_horizon"].items()},
        }

    corr_df = factor_correlation_matrix(computed)
    sector_summary = _sector_neutralization_summary(panel) if neutralize_sectors else None
    return sanitize_json(
        {
            "tearsheets": tearsheets,
            "correlation_matrix": corr_df,
            "sector_neutralization": sector_summary,
            "multiple_testing": multiple_testing_reading(tearsheets),
        }
    )


REBALANCE_FREQUENCIES: tuple[RebalanceFreq, ...] = ("daily", "weekly", "biweekly", "monthly")


def rebalance_neighbours_reading(
    panel: MarketPanel,
    *,
    allocator: MultiStrategyAllocator,
    config: PortfolioBacktestConfig,
    run_freq: RebalanceFreq,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    """Read one run at every rebalance frequency, the one it was asked for first.

    The asked-for row comes from the run itself and is not run again; the other
    three are the same panel, strategies, allocator and order rules at another
    frequency. Each row carries a Sharpe ratio and a total return, nothing more.
    """
    rows: list[dict[str, Any]] = [
        {
            "rebalance_freq": run_freq,
            "sharpe": metrics.get("sharpe"),
            "total_return": metrics.get("total_return"),
        }
    ]
    for freq in REBALANCE_FREQUENCIES:
        if freq == run_freq:
            continue
        other = backtest_multi_strategy(panel, allocator, rebalance_freq=freq, config=config)
        other_metrics = other.metrics
        rows.append(
            {
                "rebalance_freq": freq,
                "sharpe": other_metrics.get("sharpe"),
                "total_return": other_metrics.get("total_return"),
            }
        )
    return {"run": run_freq, "rows": rows}


def run_backtest_on_panel(
    panel: MarketPanel,
    *,
    strategy_ids: Sequence[str],
    allocation_method: AllocationMethod = "risk_parity",
    rebalance_freq: RebalanceFreq = "monthly",
    regime_tilts: bool = True,
    target_vol: float | None = 0.12,
    initial_cash: float = 1_000_000.0,
    impact_coeff: float = 0.5,
    turnover_deadband: float = 0.01,
    soft_drawdown: float | None = 0.10,
    hard_drawdown: float | None = 0.20,
    max_single_weight: float = 0.25,
    max_sector_weight: float | None = 0.40,
    min_trade_notional: float = 0.0,
    cash_buffer_pct: float = 0.0,
    fit_target_to_capital: bool = False,
    selection_buffer: float = 0.0,
    rebalance_neighbours: bool = False,
    factor_names: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run causal multi-strategy backtest and format a bounded JSON response.

    ``selection_buffer`` widens the rank band a cross-sectional sleeve keeps a
    held name in (0 is the plain top-k); the response states it when it is on.

    ``min_trade_notional`` and ``cash_buffer_pct`` are the two order rules a
    paper account trades under. Both default to off: a request that does not
    name them gets the run it had before they were taken.

    ``fit_target_to_capital`` fits each target to the equity that has to hold
    it before any order is drawn, and the fitted book keeps to the request's
    own ``max_single_weight``. It is off by default too.

    ``rebalance_neighbours`` reads the same run at the other three rebalance
    frequencies, so a result can be told from a lucky frequency. It is off by
    default: the reading costs three more backtests, and a daily one is the slowest.
    """
    allocator = build_allocator(
        strategy_ids,
        allocation_method=allocation_method,
        regime_tilts=regime_tilts,
        target_vol=target_vol,
        max_single_weight=max_single_weight,
        max_sector_weight=max_sector_weight,
        selection_buffer=selection_buffer,
        factor_names=factor_names,
    )
    bt_cfg = PortfolioBacktestConfig(
        initial_cash=initial_cash,
        impact_coeff=impact_coeff,
        turnover_deadband=turnover_deadband,
        soft_drawdown=soft_drawdown,
        hard_drawdown=hard_drawdown,
        min_trade_notional=min_trade_notional,
        cash_buffer_pct=cash_buffer_pct,
        fit_target_to_capital=fit_target_to_capital,
        fit_max_weight=max_single_weight,
    )
    res = backtest_multi_strategy(panel, allocator, rebalance_freq=rebalance_freq, config=bt_cfg)
    neighbours = (
        rebalance_neighbours_reading(
            panel,
            allocator=allocator,
            config=bt_cfg,
            run_freq=rebalance_freq,
            metrics=res.metrics,
        )
        if rebalance_neighbours
        else None
    )

    # Compute drawdown & normalized benchmark series for UI charting
    eq = res.equity_curve
    peak = eq.cummax().replace(0.0, np.nan)
    dd = ((eq / peak) - 1.0).fillna(0.0)

    bm_norm: pd.Series | None = None
    if panel.benchmark_close is not None:
        bm = panel.benchmark_close.reindex(eq.index).ffill()
        first_valid = bm.dropna()
        if not first_valid.empty and float(first_valid.iloc[0]) > 0:
            bm_norm = (bm / float(first_valid.iloc[0])) * initial_cash

    equity_points = []
    for dt in eq.index:
        point: dict[str, Any] = {
            "date": dt.strftime("%Y-%m-%d"),
            "equity": round(float(eq.loc[dt]), 2),
            "cash": round(float(res.cash_series.loc[dt]), 2),
            "return": round(float(res.daily_returns.loc[dt]), 6),
            "drawdown": round(float(dd.loc[dt]), 6),
            "turnover": round(float(res.turnover_series.loc[dt]), 6),
        }
        if bm_norm is not None and np.isfinite(bm_norm.loc[dt]):
            point["benchmark"] = round(float(bm_norm.loc[dt]), 2)
        equity_points.append(point)

    latest_w = res.weights_history.iloc[-1]
    latest_weights = {
        str(sym): round(float(w), 6)
        for sym, w in latest_w.items()
        if np.isfinite(w) and abs(float(w)) > 1e-6
    }

    # The target the run ends on: the schedule's last row, the one a paper desk's
    # live signal reads for the same panel, strategies and buffer. `latest_weights`
    # above is the book as marked at the last close, after drift and whole lots.
    latest_target: dict[str, float] = {}
    # Whether the run had a bar left to trade the last target on. A schedule's last
    # row is usually the panel's last bar, so the book the run ends on is the one the
    # rebalance before built; a paper desk's live signal reads that last row.
    latest_target_date: str | None = None
    latest_target_executed: bool | None = None
    if res.latest_target is not None:
        target_date = pd.Timestamp(res.latest_target.name)
        if not pd.isna(target_date):
            latest_target_date = target_date.strftime("%Y-%m-%d")
            latest_target_executed = bool(target_date < panel.dates[-1])
        latest_target = {
            str(sym): round(float(w), 6)
            for sym, w in res.latest_target.items()
            if np.isfinite(w) and float(w) > 1e-6
        }

    sleeve_weight_points: list[dict[str, Any]] = []
    if res.sleeve_weights_history is not None and not res.sleeve_weights_history.empty:
        for dt, row in res.sleeve_weights_history.iterrows():
            entry: dict[str, Any] = {"date": pd.Timestamp(dt).strftime("%Y-%m-%d")}
            for col in res.sleeve_weights_history.columns:
                entry[str(col)] = round(float(row[col]), 6)
            sleeve_weight_points.append(entry)

    cross_sectional_sleeves = [
        s for s in allocator.strategies if isinstance(s, CrossSectionalFactorStrategy)
    ]
    neutralizing = [s for s in cross_sectional_sleeves if s.neutralize_sector]
    sector_summary = (
        _sector_neutralization_summary(panel, min_group_size=neutralizing[0].min_group_size)
        if neutralizing
        else None
    )

    buffered = [s.name for s in allocator.strategies if getattr(s, "selection_buffer", 0.0) > 0]
    return sanitize_json(
        {
            **(
                {"selection_buffer": {"buffer": selection_buffer, "strategies": buffered}}
                if buffered
                else {}
            ),
            "equity_curve": equity_points,
            "metrics": res.metrics,
            "drawdown_episodes": drawdown_sleeve_contributions(
                drawdown_episodes(eq),
                eq,
                res.sleeve_returns,
                res.sleeve_weights_history,
                res.overlay_scale_history,
                res.book_contrib_history,
                res.weights_history,
                panel.returns(),
            ),
            "cost_attribution": res.cost_attribution,
            "sleeve_attribution": res.sleeve_attribution,
            "sleeve_weights_history": sleeve_weight_points,
            "latest_weights": latest_weights,
            "latest_target": latest_target,
            "latest_target_date": latest_target_date,
            "latest_target_executed": latest_target_executed,
            "trades": res.trades[-200:],
            "trades_total": len(res.trades),
            "blocked_orders": res.blocked_orders[-100:],
            "blocked_orders_total": len(res.blocked_orders),
            "manifest": res.manifest,
            "sector_neutralization": sector_summary,
            "lot_fit": res.lot_fit,
            "since_first_target": since_first_target(eq, res.lot_fit, benchmark_equity=bm_norm),
            "capital_fit": res.capital_fit,
            **({"rebalance_neighbours": neighbours} if neighbours is not None else {}),
        }
    )


BUFFER_SUFFIX = "@buffer="


def split_candidate_key(raw: str) -> tuple[str, float | None]:
    """A walk-forward candidate key and the selection buffer it names, if any.

    ``cross_sectional@buffer=0.5`` is the catalog strategy built with a buffer of
    0.5; a key without the suffix is the strategy at its own parameters. A suffix
    that is not a buffer within 0 and 1 is refused.
    """
    clean = raw.strip().lower()
    if BUFFER_SUFFIX not in clean:
        if "@" in clean:
            raise ValueError(
                f"Candidate {raw!r} names a parameter the walk-forward does not take; "
                f"only '{BUFFER_SUFFIX}<share>' is read"
            )
        return clean, None
    base, _, value = clean.partition(BUFFER_SUFFIX)
    buffer: float | None = None
    try:
        buffer = float(value)
    except ValueError:
        buffer = None
    if buffer is None or not (0.0 <= buffer <= 1.0):
        raise ValueError(f"Candidate {raw!r} names a selection_buffer that is not within 0 and 1")
    return base.strip(), buffer


def _candidate_factory(key: str) -> CandidateFactory:
    base, buffer = split_candidate_key(key)
    composite = WALKFORWARD_COMPOSITES.get(base)
    if composite is not None:
        member_ids, alloc_method = composite
        return lambda m=member_ids, a=alloc_method, b=buffer: build_allocator(
            m, allocation_method=a, selection_buffer=b or 0.0
        )

    def _make() -> Strategy:
        return build_strategy(base, selection_buffer=buffer or 0.0)

    # Validate eagerly so invalid keys raise clear ValueError before running splits
    _make()
    return _make


def _order_rules(bt_cfg: PortfolioBacktestConfig) -> dict[str, Any]:
    """The order-side rules a run was held to, as a response states them."""
    return {
        "turnover_deadband": bt_cfg.turnover_deadband,
        "min_trade_notional": bt_cfg.min_trade_notional,
        "cash_buffer_pct": bt_cfg.cash_buffer_pct,
        "fit_target_to_capital": bt_cfg.fit_target_to_capital,
        "fit_max_weight": bt_cfg.fit_max_weight,
    }


def _benchmark_points(path: pd.Series | None) -> list[dict[str, Any]] | None:
    """A benchmark path as date-and-equity points, the shape ``oos_equity`` takes."""
    if path is None:
        return None
    return [
        {"date": dt.strftime("%Y-%m-%d"), "equity": round(float(path.loc[dt]), 2)}
        for dt in path.index
    ]


def run_walkforward_on_panel(
    panel: MarketPanel,
    *,
    candidates: Sequence[str],
    train_bars: int = 180,
    test_bars: int = 60,
    purge_bars: int = 5,
    embargo_bars: int = 5,
    expanding: bool = False,
    rebalance_freq: RebalanceFreq = "monthly",
    initial_cash: float = 1_000_000.0,
    impact_coeff: float = 0.25,
    turnover_deadband: float = 0.0,
    min_trade_notional: float = 0.0,
    cash_buffer_pct: float = 0.0,
    fit_target_to_capital: bool = False,
    fit_max_weight: float = DEFAULT_MAX_WEIGHT,
    estimate_pbo: bool = False,
    export_inputs: bool = False,
    benchmark_meta: Mapping[str, Any] | str | None = None,
    membership_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute purged & embargoed walk-forward selection and return OOS diagnostics + DSR.

    ``estimate_pbo`` also runs every candidate out of sample in every fold and
    states the probability of backtest overfitting as ``pbo``; a run that does
    not ask for it carries ``None`` and costs what it did.

    ``turnover_deadband``, ``min_trade_notional`` and ``cash_buffer_pct`` are the
    three order rules a paper account trades under, and ``fit_target_to_capital``
    the capital fit, both as a backtest request takes them; they apply to the
    backtests of every fold. All four default to off: a call that does not name
    them gets the run it had before they were taken. ``rules`` states what the
    run was held to; the fit keeps to ``fit_max_weight``, the engine's own cap
    unless a call names another.
    """
    deduped = list(dict.fromkeys(c.strip().lower() for c in candidates if c.strip()))
    if not deduped:
        raise ValueError("At least one candidate strategy is required")

    factories: dict[str, Callable[[], Strategy | MultiStrategyAllocator]] = {
        name: _candidate_factory(name) for name in deduped
    }
    candidate_configurations = {}
    candidate_configurations_incomplete = []
    for name, factory in factories.items():
        candidate = factory()
        if is_dataclass(candidate) and not isinstance(candidate, type):
            candidate_configurations[name] = asdict(candidate)
        else:
            candidate_configurations[name] = None
            candidate_configurations_incomplete.append(name)
    wf_cfg = PurgedWalkForwardConfig(
        train_bars=train_bars,
        test_bars=test_bars,
        purge_bars=purge_bars,
        embargo_bars=embargo_bars,
        expanding=expanding,
        rebalance_freq=rebalance_freq,
    )
    bt_cfg = PortfolioBacktestConfig(
        initial_cash=initial_cash,
        impact_coeff=impact_coeff,
        turnover_deadband=turnover_deadband,
        min_trade_notional=min_trade_notional,
        cash_buffer_pct=cash_buffer_pct,
        fit_target_to_capital=fit_target_to_capital,
        fit_max_weight=fit_max_weight,
    )
    cost, lot_size, t_plus_1, price_limits = _resolve_defaults(panel, bt_cfg)
    res = run_purged_walk_forward(
        panel, factories, wf_config=wf_cfg, bt_config=bt_cfg, estimate_pbo=estimate_pbo
    )

    oos_points = [
        {
            "date": dt.strftime("%Y-%m-%d"),
            "equity": round(float(res.oos_equity.loc[dt]), 2),
            "return": round(float(res.oos_returns.loc[dt]), 6),
        }
        for dt in res.oos_equity.index
    ]
    # This point is the capital immediately before the first scored day, not
    # a test return. Use it for the chart and drawdown episode calculation.
    initial_point = None
    episode_equity = res.oos_equity
    if not res.oos_equity.empty:
        first_index = panel.dates.get_loc(res.oos_equity.index[0])
        start_date = (
            panel.dates[first_index - 1]
            if first_index > 0
            else res.oos_equity.index[0] - pd.Timedelta(days=1)
        )
        initial_point = {"date": start_date.strftime("%Y-%m-%d"), "equity": initial_cash}
        anchor = pd.Series([initial_cash], index=pd.DatetimeIndex([start_date]))
        episode_equity = pd.concat([anchor, res.oos_equity])
    source = {"symbol": benchmark_meta} if isinstance(benchmark_meta, str) else (benchmark_meta or {})
    benchmark_source = {key: source.get(key) for key in ("symbol", "provider", "version", "fetched_at")}
    benchmark_source["missing_reasons"] = {
        key: "source_metadata_unavailable" for key, value in benchmark_source.items() if value is None
    }
    result = sanitize_json(
        {
            "folds": res.folds,
            "input_snapshot": {
                "schema_version": "1.0",
                "panel_fingerprint": panel_fingerprint(panel),
                "panel_fingerprint_version": "stock-agents-walkforward-panel-v2",
                "market": panel.market,
                "symbols": list(panel.symbols),
                "start": panel.dates[0].strftime("%Y-%m-%d"),
                "end": panel.dates[-1].strftime("%Y-%m-%d"),
                "bars": panel.n_bars,
                "close_coverage": close_coverage(panel),
                "field_coverage": field_coverage(panel),
                "walkforward_config": asdict(wf_cfg),
                "backtest_config": asdict(bt_cfg),
                "resolved_cost_model": asdict(cost),
                "resolved_execution": {
                    "lot_size": lot_size,
                    "enforce_t_plus_1": t_plus_1,
                    "enforce_price_limits": price_limits,
                    "execution_assumptions": "causal_open_proxy_v1",
                },
                "candidate_configurations": candidate_configurations,
                "candidate_configurations_incomplete": candidate_configurations_incomplete,
                "estimate_pbo": estimate_pbo,
                "code_version": None,
                "benchmark_source": benchmark_source,
            },
            "oos_equity": oos_points,
            "oos_metrics": res.oos_metrics,
            "oos_execution_assumptions": "causal_open_proxy_v1",
            "oos_initial_equity": initial_point,
            "oos_drawdown_episodes": drawdown_episodes(episode_equity),
            "oos_benchmark_equity": _benchmark_points(res.oos_benchmark_equity),
            "oos_benchmark_coverage": res.oos_benchmark_coverage,
            "oos_benchmark_calendar": ({
                "basis": res.oos_benchmark_coverage["calendar_basis"],
                "provider": res.oos_benchmark_coverage["calendar_provider"],
                "version": res.oos_benchmark_coverage["calendar_version"],
                "complete": res.oos_benchmark_coverage["calendar_complete"],
            } if res.oos_benchmark_coverage is not None else None),
            "oos_benchmark_status": (
                "no_test_periods" if res.oos_equity.empty else
                "not_provided" if panel.benchmark_close is None else
                "incomplete_prices" if res.oos_benchmark_equity is None else
                "available"
            ),
            "configs_tested": res.configs_tested,
            "trial_sharpes": res.trial_sharpes,
            "deflated_sharpe": res.deflated_sharpe,
            "is_vs_oos_degradation": res.is_vs_oos_degradation,
            "walk_forward_efficiency": res.walk_forward_efficiency,
            "rules": _order_rules(bt_cfg),
            # The cadence every fold ran at; a result read on its own says which one it was.
            "rebalance_freq": rebalance_freq,
            "pbo": res.pbo,
        }
    )
    from app.quant.backtest.walkforward_repro import CAVEAT, build_reproducibility

    snapshot = result["input_snapshot"]
    calendar = result["oos_benchmark_calendar"]
    snapshot["reproducibility"] = build_reproducibility(
        {"status": "ready"} if export_inputs else None, membership_meta, calendar
    )
    snapshot["code_version"] = snapshot["reproducibility"]["code"]["version"]
    snapshot["code_dirty"] = snapshot["reproducibility"]["code"]["dirty"]
    snapshot["caveat"] = CAVEAT
    if export_inputs:
        try:
            result["input_archive"] = export_panel_archive(panel, snapshot, result)
        except Exception:
            result["input_archive"] = {"status": "unavailable", "reason": "archive_creation_failed"}
        if result["input_archive"]["status"] != "ready":
            snapshot["reproducibility"] = build_reproducibility(
                result["input_archive"], membership_meta, calendar
            )
    return result


def compute_live_target_weights(
    panel: MarketPanel,
    *,
    strategy_ids: Sequence[str],
    allocation_method: AllocationMethod = "risk_parity",
    regime_tilts: bool = True,
    target_vol: float | None = 0.12,
    rebalance_freq: RebalanceFreq = "monthly",
    max_single_weight: float = 0.25,
    max_sector_weight: float | None = 0.40,
    selection_buffer: float = 0.0,
) -> tuple[dict[str, float], dict[str, float], dict[str, float], dict[str, float], dict[str, Any]]:
    """Generate latest point-in-time target weights and market inputs for PaperOMS.

    ``selection_buffer`` is the one a backtest request takes. The target is the
    last row of the schedule a backtest runs, so a buffered sleeve reads the names
    it held at the rebalance before, as it does in a backtest; the allocation
    metadata states the buffer when it is on.
    """
    allocator = build_allocator(
        strategy_ids,
        allocation_method=allocation_method,
        regime_tilts=regime_tilts,
        target_vol=target_vol,
        max_single_weight=max_single_weight,
        max_sector_weight=max_sector_weight,
        selection_buffer=selection_buffer,
    )
    sched = run_multi_strategy_schedule(allocator, panel, rebalance_freq=rebalance_freq)
    latest_weights_series = sched.combined_weights.iloc[-1].fillna(0.0)
    target_weights = {
        str(sym): round(float(w), 6)
        for sym, w in latest_weights_series.items()
        if np.isfinite(w) and float(w) > 0.0
    }

    last_close = panel.close.ffill().iloc[-1]
    prices = {
        str(sym): float(px) for sym, px in last_close.items() if np.isfinite(px) and float(px) > 0.0
    }
    adv_series = panel.adv(window=20).ffill().iloc[-1]
    adv_notional = {
        str(sym): float(v) for sym, v in adv_series.items() if np.isfinite(v) and float(v) > 0.0
    }
    vol_series = panel.returns().rolling(20, min_periods=5).std().ffill().iloc[-1]
    daily_vols = {
        str(sym): float(v) for sym, v in vol_series.items() if np.isfinite(v) and float(v) > 0.0
    }
    latest_sleeves = (
        {
            str(k): round(float(v), 6)
            for k, v in sched.sleeve_weights_history.iloc[-1].items()
            if np.isfinite(v)
        }
        if not sched.sleeve_weights_history.empty
        else {}
    )
    alloc_meta: dict[str, Any] = {
        "sleeve_weights": latest_sleeves,
        "as_of_bar": panel.dates[-1].strftime("%Y-%m-%d"),
    }
    if sched.latest_inactive_sleeves:
        alloc_meta["inactive_sleeves"] = dict(sched.latest_inactive_sleeves)
    buffered = [s.name for s in allocator.strategies if getattr(s, "selection_buffer", 0.0) > 0]
    if selection_buffer > 0 and buffered:
        alloc_meta["selection_buffer"] = {
            "buffer": selection_buffer,
            "strategies": buffered,
        }
    return (
        target_weights,
        prices,
        adv_notional,
        daily_vols,
        alloc_meta,
    )
