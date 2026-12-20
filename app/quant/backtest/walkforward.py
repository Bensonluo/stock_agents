"""Purged and embargoed walk-forward validation with Deflated Sharpe Ratio.

Implements Lopez de Prado's purging (dropping overlapping bars between train
and test splits) and embargoing (cooling period after each test segment) while
reusing ``app.backtest.dsr.deflated_sharpe_ratio`` and
``app.backtest.metrics.compute_metrics`` to measure true out-of-sample skill
after multiple-testing selection bias.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd

from app.backtest.dsr import deflated_sharpe_ratio
from app.backtest.metrics import compute_metrics
from app.quant.backtest.engine import (
    PortfolioBacktestConfig,
    PortfolioBacktestResult,
    run_portfolio_backtest,
)
from app.quant.backtest.pbo import probability_of_backtest_overfitting
from app.quant.backtest.walkforward_benchmark import benchmark_test_returns
from app.quant.backtest.wfe import walk_forward_efficiency
from app.quant.data.panel import MarketPanel, RebalanceFreq
from app.quant.factors.library import DEFAULT_REGISTRY
from app.quant.strategies.allocator import MultiStrategyAllocator, run_multi_strategy_schedule
from app.quant.strategies.base import Strategy, cash_reason_kind, generate_weight_schedule
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy

CandidateFactory = Callable[[], Strategy | MultiStrategyAllocator]
MAX_FACTOR_COVERAGE_ROWS = 25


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
    oos_benchmark_coverage: dict[str, Any] | None = None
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
    *,
    test_start: int,
    audit: dict[str, Any] | None = None,
) -> PortfolioBacktestResult:
    """Evaluate the selected strategy from cash, warming signals with prior data.

    Selection is known at the end of training. Form an initial target at the
    close immediately before the test window, then execute it on the first
    test open. Prior bars supply causal indicators and execution-cost inputs,
    but cannot create hypothetical holdings before the winner was selected.
    """
    if test_start < 1 or test_start >= panel.n_bars:
        raise ValueError("test_start must have a preceding observation")
    obj = factory()
    previous = panel.dates[test_start - 1]
    scheduled = panel.rebalance_dates(rebalance_freq)
    dates = pd.DatetimeIndex([previous]).append(
        scheduled[(scheduled >= panel.dates[test_start]) & (scheduled < panel.dates[-1])]
    )
    rows: list[dict[str, Any]] = []
    if isinstance(obj, MultiStrategyAllocator):
        audited = replace(obj, strategies=[_TestAuditedStrategy(s, rows) for s in obj.strategies])
        schedule = run_multi_strategy_schedule(
            audited, panel, rebalance_freq=rebalance_freq, rebalance_dates=dates
        ).combined_weights
    else:
        schedule = generate_weight_schedule(
            _TestAuditedStrategy(obj, rows), panel, rebalance_freq=rebalance_freq,
            rebalance_dates=dates,
        )
    name = "multi_strategy" if isinstance(obj, MultiStrategyAllocator) else obj.name
    result = run_portfolio_backtest(
        panel, schedule, config=bt_cfg, strategy_name=name, execution_assumptions="causal_open"
    )
    if audit is not None:
        audit.update(_test_cash_reading(panel, schedule, rows, result.blocked_orders))
    return result


def _finite_or_none(value: Any) -> float | None:
    """A finite number as a float; anything else as None."""
    if isinstance(value, int | float) and np.isfinite(value):
        return float(value)
    return None


class _TestAuditedStrategy:
    """Record the signals already used to construct the test schedule."""

    def __init__(self, strategy: Strategy, rows: list[dict[str, Any]]) -> None:
        self._strategy = strategy
        self._rows = rows

    def __getattr__(self, name: str) -> Any:
        return getattr(self._strategy, name)

    def generate_weights(self, panel: MarketPanel, *, current_weights: pd.Series | None = None):
        signal = self._strategy.generate_weights(panel, current_weights=current_weights)
        gross = float(signal.target_weights.fillna(0.0).abs().sum())
        reason = signal.metadata.get("reason")
        missing = []
        if isinstance(self._strategy, CrossSectionalFactorStrategy) and reason is None:
            active = set(signal.metadata.get("active_factors", []))
            missing = [name for name in self._strategy.factor_names if name not in active]
        self._rows.append({
            "date": panel.dates[-1].strftime("%Y-%m-%d"),
            "sleeve": self._strategy.name,
            "target_gross": gross,
            "kind": cash_reason_kind(reason) if gross <= 1e-9 else "invested",
            "reason": str(reason) if reason is not None else None,
            "missing_factors": missing,
        })
        return signal


def _test_cash_reading(
    panel: MarketPanel, schedule: pd.DataFrame, rows: list[dict[str, Any]],
    blocked: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize sleeve signals and execution blocks without mutating engine records.

    A nonzero target with a non-finite or non-positive next-bar open implies
    ``missing_open`` even when the engine sizes the target to zero and records
    no order. An engine ``suspended`` record for that symbol and date is
    relabelled in the copied list rather than counted twice.
    """
    kinds = ("missing_data", "active_cash", "untradable", "unknown")
    cash_dates = {
        dt.strftime("%Y-%m-%d")
        for dt, target in schedule.iterrows() if float(target.abs().sum()) <= 1e-9
    }
    counts = {kind: sum(row["kind"] == kind for row in rows) for kind in kinds}
    first = {}
    for kind in kinds:
        row = next((row for row in rows if row["kind"] == kind), None)
        first[f"first_{kind}"] = (
            {key: row[key] for key in ("date", "sleeve", "reason")} if row else None
        )
    orders = [dict(order) for order in blocked]
    recorded = {(str(order["date"]), str(order["symbol"])): order for order in orders}
    for date, target in schedule.iterrows():
        position = panel.dates.get_loc(date) + 1
        if position >= panel.n_bars:
            continue
        execution_date = panel.dates[position].strftime("%Y-%m-%d")
        opens = panel.open.iloc[position]
        for symbol, weight in target.items():
            price = opens[symbol]
            key = (execution_date, str(symbol))
            if abs(float(weight)) > 1e-9 and not (np.isfinite(price) and price > 0):
                existing = recorded.get(key)
                if existing is None:
                    order = {"date": execution_date, "symbol": str(symbol), "reason": "missing_open"}
                    orders.append(order)
                    recorded[key] = order
                elif existing["reason"] == "suspended":
                    existing["reason"] = "missing_open"
    orders.sort(key=lambda order: str(order["date"]))
    by_reason: dict[str, int] = {}
    for order in orders:
        reason = str(order["reason"])
        by_reason[reason] = by_reason.get(reason, 0) + 1
    return {
        "rebalances": len(schedule),
        "book_cash_rebalances": len(cash_dates),
        "counts": counts,
        **first,
        "blocked_orders": {
            "count": len(orders),
            "by_reason": by_reason,
            "first": ({key: str(orders[0][key]) for key in ("date", "symbol", "reason")}
                      if orders else None),
        },
        "rows": rows[:40],
        "rows_omitted": max(0, len(rows) - 40),
    }


class _AuditedStrategy:
    """Capture data-quality failures from the actual stateful strategy calls."""

    def __init__(
        self,
        strategy: Strategy,
        failures: list[dict[str, Any]],
        coverage: dict[tuple[str, str], dict[str, Any]],
    ) -> None:
        self._strategy = strategy
        self._failures = failures
        self._coverage = coverage

    def __getattr__(self, name: str) -> Any:
        return getattr(self._strategy, name)

    def generate_weights(self, panel: MarketPanel, *, current_weights: pd.Series | None = None):
        signal = self._strategy.generate_weights(panel, current_weights=current_weights)
        for factor, counts in signal.metadata.get("factor_coverage", {}).items():
            key = (self._strategy.name, factor)
            summary = self._coverage.setdefault(key, {
                "strategy": self._strategy.name,
                "factor": factor,
                "observations": 0,
                "zero_denominator_observations": 0,
                "min_ratio": None,
                "min_date": None,
                "min_valid": None,
                "min_eligible": None,
            })
            summary["observations"] += 1
            ratio = counts["ratio"]
            if ratio is None:
                summary["zero_denominator_observations"] += 1
            elif summary["min_ratio"] is None or ratio < summary["min_ratio"]:
                summary.update({
                    "min_ratio": ratio,
                    "min_date": panel.dates[-1].strftime("%Y-%m-%d"),
                    "min_valid": counts["valid"],
                    "min_eligible": counts["eligible"],
                })
        reason = signal.metadata.get("reason")
        invalid_reasons = {
            "insufficient_history",
            "missing_fundamentals",
            "no_valid_scores",
            "no_tradable_assets",
        }
        missing_factors: list[str] = []
        if isinstance(self._strategy, CrossSectionalFactorStrategy) and reason is None:
            active = set(signal.metadata.get("active_factors", []))
            missing_factors = [
                name for name in self._strategy.factor_names if name not in active
            ]
        status = str(reason) if reason in invalid_reasons else None
        if status is None and missing_factors:
            status = "missing_factor_data"
        if status is not None:
            self._failures.append({
                "date": panel.dates[-1].strftime("%Y-%m-%d"),
                "strategy": self._strategy.name,
                "status": status,
                "missing_factors": missing_factors,
            })
        return signal


def _train_candidate(
    panel: MarketPanel,
    start: int,
    end: int,
    factory: CandidateFactory,
    cadence: RebalanceFreq,
    config: PortfolioBacktestConfig,
) -> tuple[PortfolioBacktestResult | None, dict[str, Any]]:
    """Warm indicators with causal history, but trade and score only in the training window."""
    obj = factory()
    causal = panel.slice_until(panel.dates[end - 1])
    rebalance_dates = causal.rebalance_dates(cadence)
    eligible_dates = rebalance_dates[(rebalance_dates >= panel.dates[start]) &
                                     (rebalance_dates < panel.dates[end - 1])]
    members = obj.strategies if isinstance(obj, MultiStrategyAllocator) else [obj]
    def required_history(strategy: Strategy) -> int:
        minimum = int(getattr(strategy, "min_history", 1))
        if isinstance(strategy, CrossSectionalFactorStrategy):
            registry = strategy.registry or DEFAULT_REGISTRY
            minimum = max([minimum, *(registry.get(name).min_bars for name in strategy.factor_names)])
        return minimum

    required = max((required_history(s) for s in members), default=1)
    valid_dates = [dt for dt in eligible_dates if causal.dates.get_loc(dt) + 1 >= required]
    detail: dict[str, Any] = {
        "required_history": required,
        "first_scored_signal": valid_dates[0].strftime("%Y-%m-%d") if valid_dates else None,
        "scoring_start": panel.dates[start].strftime("%Y-%m-%d"),
    }
    if not valid_dates or valid_dates[0] != eligible_dates[0]:
        detail["status"] = "insufficient_history"
        return None, detail
    failures: list[dict[str, Any]] = []
    coverage: dict[tuple[str, str], dict[str, Any]] = {}
    if isinstance(obj, MultiStrategyAllocator):
        audited = replace(
            obj, strategies=[_AuditedStrategy(member, failures, coverage) for member in members]
        )
        schedule = run_multi_strategy_schedule(
            audited, causal, rebalance_freq=cadence, rebalance_dates=eligible_dates
        ).combined_weights
    else:
        schedule = generate_weight_schedule(
            _AuditedStrategy(obj, failures, coverage), causal, rebalance_freq=cadence, rebalance_dates=eligible_dates
        )
    detail["checked_rebalances"] = len(eligible_dates)
    if coverage:
        entries = sorted(
            coverage.values(),
            key=lambda entry: (
                entry["min_ratio"] is None,
                entry["min_ratio"] if entry["min_ratio"] is not None else 0,
                entry["strategy"],
                entry["factor"],
            ),
        )
        detail["factor_coverage"] = {
            "basis": "postprocessed_finite_scores_among_tradable_candidates",
            "factors_total": len(entries),
            "factors_omitted": max(0, len(entries) - MAX_FACTOR_COVERAGE_ROWS),
            "rows": entries[:MAX_FACTOR_COVERAGE_ROWS],
        }
    if failures:
        detail["status"] = failures[0]["status"]
        detail["invalid_count"] = len(failures)
        detail["first_invalid"] = failures[0]
        return None, detail
    detail["status"] = "eligible"
    schedule = schedule.loc[(schedule.index >= panel.dates[start]) &
                            (schedule.index <= panel.dates[end - 1])]
    train = panel.slice_range(panel.dates[start], panel.dates[end - 1])
    result = run_portfolio_backtest(
        train, schedule, config=config,
        strategy_name=obj.name if not isinstance(obj, MultiStrategyAllocator) else "multi_strategy",
        execution_assumptions="causal_open",
    )
    return result, detail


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
        best_name: str | None = None
        best_score = (-1e12, -1e12)
        best_train_return: int | float | None = None
        fold_train_sharpes: dict[str, float | None] = {}
        eligibility: dict[str, dict[str, Any]] = {}

        for name in sorted_names:
            train_res, detail = _train_candidate(
                panel, sp.train_start, sp.train_end, candidates[name], wf_cfg.rebalance_freq, bt_cfg
            )
            eligibility[name] = detail
            if train_res is None:
                fold_train_sharpes[name] = None
                continue
            tr_sharpe = train_res.metrics.get("sharpe")
            if isinstance(tr_sharpe, int | float) and np.isfinite(tr_sharpe):
                trial_sharpes.append(float(tr_sharpe))
                fold_train_sharpes[name] = round(float(tr_sharpe), 6)
            else:
                fold_train_sharpes[name] = None
                detail["ranking"] = "undefined_sharpe"
                continue

            detail["ranking"] = "rankable"
            score = _score_result(train_res)
            if score > best_score:
                best_score = score
                best_name = name
                # Read off the same result the selection read: no second run.
                best_train_return = _finite_or_none(train_res.metrics.get("total_return"))

        if best_name is None:
            folds_out.append({
                "fold": sp.fold,
                "train_start": dates[sp.train_start].strftime("%Y-%m-%d"),
                "train_end": dates[sp.train_end - 1].strftime("%Y-%m-%d"),
                "test_start": dates[sp.test_start].strftime("%Y-%m-%d"),
                "test_end": dates[sp.test_end - 1].strftime("%Y-%m-%d"),
                "purge_bars": wf_cfg.purge_bars,
                "selected_candidate": None,
                "train_sharpe": None,
                "test_sharpe": None,
                "test_return": None,
                "train_return": None,
                "train_bars": sp.train_end - sp.train_start,
                "test_bars": sp.test_end - sp.test_start,
                "candidate_train_sharpes": fold_train_sharpes,
                "candidate_eligibility": eligibility,
                "test_cash": None,
                "status": (
                    "no_rankable_candidate"
                    if any(info["status"] == "eligible" for info in eligibility.values())
                    else "no_eligible_candidate"
                ),
            })
            continue
        win_tr_sharpe = fold_train_sharpes[best_name]
        if win_tr_sharpe is not None:
            winner_train_sharpes.append(win_tr_sharpe)

        # Evaluate ONLY the train-selected winner on causal panel through `test_end - 1`,
        # then slice strictly the out-of-sample window `[test_start, test_end)`
        eval_panel = panel.slice_until(dates[sp.test_end - 1])
        fold_sharpes: dict[str, float | None] = {}
        oos_slices: dict[str, pd.Series] = {}
        # The winner always runs; the others only when the overfitting reading is asked for.
        oos_names = ([name for name in sorted_names if eligibility[name]["status"] == "eligible"]
                     if estimate_pbo else [best_name])
        test_cash: dict[str, Any] = {}
        for name in oos_names:
            full = _eval_candidate(
                eval_panel, candidates[name], wf_cfg.rebalance_freq, bt_cfg,
                test_start=sp.test_start, audit=test_cash if name == best_name else None,
            )
            oos_slices[name] = full.daily_returns.iloc[sp.test_start : sp.test_end]
            fold_curve = bt_cfg.initial_cash * (1.0 + oos_slices[name]).cumprod()
            fold_equity = pd.concat([
                pd.Series([bt_cfg.initial_cash], index=pd.DatetimeIndex([dates[sp.test_start - 1]])),
                fold_curve,
            ])
            fold_sharpes[name] = compute_metrics(fold_equity, initial_cash=bt_cfg.initial_cash).get(
                "sharpe"
            )
        if estimate_pbo and len(oos_names) == len(sorted_names):
            candidate_test_sharpes.append(fold_sharpes)

        oos_slice = oos_slices[best_name]
        oos_chunks.append(oos_slice)

        fold_curve = bt_cfg.initial_cash * (1.0 + oos_slice).cumprod()
        fold_equity = pd.concat([
            pd.Series([bt_cfg.initial_cash], index=pd.DatetimeIndex([dates[sp.test_start - 1]])),
            fold_curve,
        ])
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
                "candidate_eligibility": eligibility,
                "test_cash": test_cash,
                "status": "ok",
            }
        )

    oos_returns = (pd.concat(oos_chunks).sort_index() if oos_chunks
                   else pd.Series(dtype=float, index=pd.DatetimeIndex([])))
    oos_equity = bt_cfg.initial_cash * (1.0 + oos_returns).cumprod()
    oos_equity.name = "oos_equity"

    bm_oos: pd.Series | None = None
    benchmark_returns, benchmark_coverage = benchmark_test_returns(
        panel.benchmark_unaligned_close if panel.benchmark_unaligned_close is not None
        else panel.benchmark_close,
        panel.market, dates, oos_returns.index, folds_out,
        unaligned=panel.benchmark_unaligned_close is not None,
    )
    if (panel.benchmark_close is not None and len(benchmark_returns)
            and not benchmark_coverage["missing"] and not benchmark_coverage["missing_omitted"]):
        bm_oos = bt_cfg.initial_cash * (1.0 + benchmark_returns).cumprod()

    # compute_metrics reads returns between equity points. Supply the common
    # initial capital immediately before the first scored day so that both
    # paths include the first test-day return, including in relative metrics.
    metric_equity = oos_equity
    metric_benchmark = bm_oos
    if not oos_returns.empty:
        first_index = dates.get_loc(oos_returns.index[0])
        anchor_date = (
            dates[first_index - 1]
            if first_index > 0
            else oos_returns.index[0] - pd.Timedelta(days=1)
        )
        anchor = pd.Series([bt_cfg.initial_cash], index=pd.DatetimeIndex([anchor_date]))
        metric_equity = pd.concat([anchor, oos_equity])
        metric_benchmark = pd.concat([anchor, bm_oos]) if bm_oos is not None else None
    oos_metrics = compute_metrics(
        metric_equity,
        benchmark_equity=metric_benchmark,
        initial_cash=bt_cfg.initial_cash,
    )

    complete_candidate_set = all(
        all(
            item["status"] == "eligible" and item.get("ranking") == "rankable"
            for item in fold["candidate_eligibility"].values()
        )
        for fold in folds_out if fold["status"] == "ok"
    )
    dsr = (
        deflated_sharpe_ratio(oos_returns.tolist(), trial_sharpes, n_configurations=len(sorted_names))
        if complete_candidate_set else None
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
        oos_benchmark_coverage=benchmark_coverage,
        oos_returns=oos_returns,
        oos_metrics=oos_metrics,
        trial_sharpes=trial_sharpes,
        configs_tested=len(sorted_names),
        deflated_sharpe=dsr,
        is_vs_oos_degradation=degradation,
        candidate_test_sharpes=candidate_test_sharpes,
        pbo=_fold_matrix_reading(candidate_test_sharpes) if complete_candidate_set else None,
        walk_forward_efficiency=walk_forward_efficiency(folds_out),
    )

    return result


def _fold_matrix_reading(
    candidate_test_sharpes: list[dict[str, float | None]],
) -> dict[str, Any] | None:
    """Read PBO from measured Sharpes; an undefined Sharpe is not a zero."""
    if not candidate_test_sharpes:
        return None
    names = sorted(candidate_test_sharpes[0])
    matrix = np.array(
        [
            [
                (
                    float(row.get(name))
                    if isinstance(row.get(name), int | float) and np.isfinite(row.get(name))
                    else np.nan
                )
                for name in names
            ]
            for row in candidate_test_sharpes
        ],
        dtype=float,
    )
    return probability_of_backtest_overfitting(matrix)
