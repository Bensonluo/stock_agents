"""Purged and embargoed walk-forward validation with Deflated Sharpe Ratio.

Implements Lopez de Prado's purging (dropping overlapping bars between train
and test splits) and embargoing (cooling period after each test segment) while
reusing ``app.backtest.dsr.deflated_sharpe_ratio`` and
``app.backtest.metrics.compute_metrics`` to measure true out-of-sample skill
after multiple-testing selection bias.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.backtest.dsr import deflated_sharpe_ratio
from app.backtest.metrics import compute_metrics
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    PortfolioBacktestResult,
    backtest_multi_strategy,
    backtest_strategy,
)
from app.quant.backtest.pbo import probability_of_backtest_overfitting
from app.quant.backtest.wfe import walk_forward_efficiency
from app.quant.data.panel import MarketPanel, RebalanceFreq
from app.quant.strategies.allocator import MultiStrategyAllocator
from app.quant.strategies.base import Strategy

CandidateFactory = Callable[[], Strategy | MultiStrategyAllocator]


@dataclass(frozen=True)
class PurgedWalkForwardConfig:
    """Parameters governing purged/embargoed walk-forward splits."""

    train_bars: int = 180
    test_bars: int = 60
    step_bars: int | None = None
    purge_bars: int = 5
    embargo_bars: int = 5
    expanding: bool = False
    rebalance_freq: RebalanceFreq = "monthly"

    def __post_init__(self) -> None:
        if self.train_bars < 30:
            raise ValueError(f"train_bars must be >= 30, got {self.train_bars}")
        if self.test_bars < 10:
            raise ValueError(f"test_bars must be >= 10, got {self.test_bars}")
        if self.purge_bars < 0 or self.embargo_bars < 0:
            raise ValueError("purge_bars and embargo_bars must be non-negative")


@dataclass(frozen=True)
class WalkForwardSplit:
    """Half-open index bounds ``[start, end)`` for a single purged fold."""

    fold: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int


@dataclass(frozen=True)
class PurgedWalkForwardResult:
    """Aggregated out-of-sample walk-forward results and overfitting diagnostics."""

    folds: list[dict[str, Any]]
    oos_equity: pd.Series
    oos_returns: pd.Series
    oos_metrics: dict[str, Any]
    trial_sharpes: list[float]
    configs_tested: int
    deflated_sharpe: dict[str, Any] | None
    is_vs_oos_degradation: float | None
    # Per fold, every candidate's Sharpe over the fold's out-of-sample window; empty
    # unless the run was asked to estimate the probability of backtest overfitting.
    candidate_test_sharpes: list[dict[str, float | None]] = field(default_factory=list)
    # The probability of backtest overfitting read off the matrix above.
    pbo: dict[str, Any] | None = None
    # The benchmark's path over the stitched out-of-sample bars, started at the
    # initial cash; None when the panel carries no benchmark.
    oos_benchmark_equity: pd.Series | None = None
    # The median fold ratio of out-of-sample to in-sample return, per bar; None when
    # no fold states one.
    walk_forward_efficiency: dict[str, float | int] | None = None


def generate_purged_splits(
    n_bars: int,
    config: PurgedWalkForwardConfig | None = None,
) -> list[WalkForwardSplit]:
    """Generate non-overlapping purged and embargoed walk-forward index splits."""
    cfg = config or PurgedWalkForwardConfig()
    step = cfg.step_bars if cfg.step_bars is not None else cfg.test_bars + cfg.embargo_bars
    step = max(step, cfg.test_bars + cfg.embargo_bars)

    splits: list[WalkForwardSplit] = []
    fold = 0
    train_end = cfg.train_bars

    while True:
        train_start = 0 if cfg.expanding else train_end - cfg.train_bars
        test_start = train_end + cfg.purge_bars
        test_end = test_start + cfg.test_bars
        if test_end > n_bars:
            break
        splits.append(
            WalkForwardSplit(
                fold=fold,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
            )
        )
        fold += 1
        train_end += step

    return splits


def _eval_candidate(
    panel: MarketPanel,
    factory: CandidateFactory,
    rebalance_freq: RebalanceFreq,
    bt_cfg: PortfolioBacktestConfig,
) -> PortfolioBacktestResult:
    obj = factory()
    if isinstance(obj, MultiStrategyAllocator):
        return backtest_multi_strategy(panel, obj, rebalance_freq=rebalance_freq, config=bt_cfg)
    return backtest_strategy(panel, obj, rebalance_freq=rebalance_freq, config=bt_cfg)


def _finite_or_none(value: Any) -> float | None:
    """A finite number as a float; anything else as None."""
    if isinstance(value, int | float) and np.isfinite(value):
        return float(value)
    return None


def _score_result(res: PortfolioBacktestResult) -> tuple[float, float]:
    """Deterministic selection objective: Sharpe primary, total return secondary."""
    sharpe = res.metrics.get("sharpe")
    tot = res.metrics.get("total_return")
    s_val = float(sharpe) if isinstance(sharpe, int | float) and np.isfinite(sharpe) else -1e9
    t_val = float(tot) if isinstance(tot, int | float) and np.isfinite(tot) else -1e9
    return (s_val, t_val)


def run_purged_walk_forward(
    panel: MarketPanel,
    candidates: Mapping[str, CandidateFactory],
    *,
    wf_config: PurgedWalkForwardConfig | None = None,
    bt_config: PortfolioBacktestConfig | None = None,
    estimate_pbo: bool = False,
) -> PurgedWalkForwardResult:
    """Run purged walk-forward model selection and stitch strictly OOS returns.

    ``estimate_pbo`` also runs every candidate, not only the fold's winner, on the
    causal panel through the fold's end and reads the probability of backtest
    overfitting off their out-of-sample Sharpes (one row per fold). It costs one
    more backtest per candidate per fold; off, the run is the one it was.
    """
    if not candidates:
        raise ValueError("At least one candidate strategy factory is required")

    wf_cfg = wf_config or PurgedWalkForwardConfig()
    bt_cfg = bt_config or PortfolioBacktestConfig()
    splits = generate_purged_splits(panel.n_bars, wf_cfg)
    if not splits:
        raise ValueError(
            f"Insufficient history ({panel.n_bars} bars) for walk-forward config "
            f"(train={wf_cfg.train_bars}, purge={wf_cfg.purge_bars}, test={wf_cfg.test_bars})"
        )

    dates = panel.dates
    sorted_names = sorted(str(k) for k in candidates)
    folds_out: list[dict[str, Any]] = []
    trial_sharpes: list[float] = []
    oos_chunks: list[pd.Series] = []
    winner_train_sharpes: list[float] = []
    candidate_test_sharpes: list[dict[str, float | None]] = []

    for sp in splits:
        # Train panel physically stops at `train_end - 1` (zero test-period visibility)
        train_panel = panel.slice_range(dates[sp.train_start], dates[sp.train_end - 1])

        best_name: str | None = None
        best_score = (-1e12, -1e12)
        best_train_return: int | float | None = None
        fold_train_sharpes: dict[str, float | None] = {}

        for name in sorted_names:
            train_res = _eval_candidate(
                train_panel, candidates[name], wf_cfg.rebalance_freq, bt_cfg
            )
            tr_sharpe = train_res.metrics.get("sharpe")
            if isinstance(tr_sharpe, int | float) and np.isfinite(tr_sharpe):
                trial_sharpes.append(float(tr_sharpe))
                fold_train_sharpes[name] = round(float(tr_sharpe), 6)
            else:
                fold_train_sharpes[name] = None

            score = _score_result(train_res)
            if score > best_score:
                best_score = score
                best_name = name
                # Read off the same result the selection read: no second run.
                best_train_return = _finite_or_none(train_res.metrics.get("total_return"))

        assert best_name is not None
        win_tr_sharpe = fold_train_sharpes[best_name]
        if win_tr_sharpe is not None:
            winner_train_sharpes.append(win_tr_sharpe)

        # Evaluate ONLY the train-selected winner on causal panel through `test_end - 1`,
        # then slice strictly the out-of-sample window `[test_start, test_end)`
        eval_panel = panel.slice_until(dates[sp.test_end - 1])
        fold_sharpes: dict[str, float | None] = {}
        oos_slices: dict[str, pd.Series] = {}
        # The winner always runs; the others only when the overfitting reading is asked for.
        oos_names = sorted_names if estimate_pbo else [best_name]
        for name in oos_names:
            full = _eval_candidate(eval_panel, candidates[name], wf_cfg.rebalance_freq, bt_cfg)
            oos_slices[name] = full.daily_returns.iloc[sp.test_start : sp.test_end]
            fold_equity = bt_cfg.initial_cash * (1.0 + oos_slices[name]).cumprod()
            fold_sharpes[name] = compute_metrics(fold_equity, initial_cash=bt_cfg.initial_cash).get(
                "sharpe"
            )
        if estimate_pbo:
            candidate_test_sharpes.append(fold_sharpes)

        oos_slice = oos_slices[best_name]
        oos_chunks.append(oos_slice)

        fold_equity = bt_cfg.initial_cash * (1.0 + oos_slice).cumprod()
        fold_metrics = compute_metrics(fold_equity, initial_cash=bt_cfg.initial_cash)
        folds_out.append(
            {
                "fold": sp.fold,
                "train_start": dates[sp.train_start].strftime("%Y-%m-%d"),
                "train_end": dates[sp.train_end - 1].strftime("%Y-%m-%d"),
                "test_start": dates[sp.test_start].strftime("%Y-%m-%d"),
                "test_end": dates[sp.test_end - 1].strftime("%Y-%m-%d"),
                "purge_bars": wf_cfg.purge_bars,
                "selected_candidate": best_name,
                "train_sharpe": win_tr_sharpe,
                "test_sharpe": fold_metrics.get("sharpe"),
                "test_return": fold_metrics.get("total_return"),
                # The winner's return on the window it was selected on, and the two
                # window lengths the walk-forward efficiency reads the returns per bar with.
                "train_return": best_train_return,
                "train_bars": sp.train_end - sp.train_start,
                "test_bars": sp.test_end - sp.test_start,
                "candidate_train_sharpes": fold_train_sharpes,
            }
        )

    oos_returns = pd.concat(oos_chunks).sort_index()
    oos_equity = bt_cfg.initial_cash * (1.0 + oos_returns).cumprod()
    oos_equity.name = "oos_equity"

    bm_oos: pd.Series | None = None
    if panel.benchmark_close is not None:
        bm_sub = panel.benchmark_close.reindex(oos_equity.index).ffill().bfill()
        if bm_sub.dropna().shape[0] >= 2:
            bm_oos = bt_cfg.initial_cash * (bm_sub / float(bm_sub.iloc[0]))

    oos_metrics = compute_metrics(
        oos_equity,
        benchmark_equity=bm_oos,
        initial_cash=bt_cfg.initial_cash,
    )

    dsr = deflated_sharpe_ratio(
        oos_returns.tolist(),
        trial_sharpes,
        n_configurations=len(sorted_names),
    )

    oos_sharpe = oos_metrics.get("sharpe")
    degradation: float | None = None
    if winner_train_sharpes and isinstance(oos_sharpe, int | float):
        mean_is = float(np.mean(winner_train_sharpes))
        degradation = round(mean_is - float(oos_sharpe), 6)

    result = PurgedWalkForwardResult(
        folds=folds_out,
        oos_equity=oos_equity,
        oos_benchmark_equity=bm_oos,
        oos_returns=oos_returns,
        oos_metrics=oos_metrics,
        trial_sharpes=trial_sharpes,
        configs_tested=len(sorted_names),
        deflated_sharpe=dsr,
        is_vs_oos_degradation=degradation,
        candidate_test_sharpes=candidate_test_sharpes,
        pbo=_fold_matrix_reading(candidate_test_sharpes),
        walk_forward_efficiency=walk_forward_efficiency(folds_out),
    )

    return result


def _fold_matrix_reading(
    candidate_test_sharpes: list[dict[str, float | None]],
) -> dict[str, Any] | None:
    """The probability of backtest overfitting off the folds' candidate Sharpes.

    A window in which a candidate had no Sharpe (it never traded, so its return
    never varied) reads 0: it is a result of the window, not a missing one.
    """
    if not candidate_test_sharpes:
        return None
    names = sorted(candidate_test_sharpes[0])
    matrix = np.array(
        [
            [
                (
                    float(row.get(name))
                    if isinstance(row.get(name), int | float) and np.isfinite(row.get(name))
                    else 0.0
                )
                for name in names
            ]
            for row in candidate_test_sharpes
        ],
        dtype=float,
    )
    return probability_of_backtest_overfitting(matrix)
