"""Multi-asset low-frequency portfolio backtest engine with realistic microstructure.

Reuses canonical transaction cost presets (``app.backtest.costs``), performance
metrics (``app.backtest.metrics.compute_metrics``), and git commit tracking
(``app.backtest.manifest``) while supporting:
- Multi-asset target-weight schedules executed strictly at ``t + 1`` open.
- CN A-share microstructure: 100-share lots, T+1 sell lock, suspension skips
  with last-close NAV carry, and locked limit-up / limit-down order blocking.
- Explicit commission/stamp-tax/slippage + square-root market impact
  ``Y * sigma_daily * sqrt(notional / ADV)`` + ADV participation limits.
- Live portfolio drawdown de-risking and turnover deadband overlays.
- The order rules a paper account trades under, read from the module its
  planner reads them from (``app.quant.portfolio.trade_rules``): a minimum
  trade amount, a cash buffer and the turnover deadband.
- An opt-in fit of each target to the equity that has to hold it, before any
  order is drawn (``app.quant.portfolio.capital_fit``), so that a small book
  holds the names its whole lots can carry and not the few with the cheapest
  lots.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.backtest.costs import CN_STOCK, US_STOCK, CostModel
from app.backtest.manifest import current_commit
from app.backtest.metrics import TRADING_DAYS_PER_YEAR, compute_metrics
from app.quant.backtest.attribution import compute_cost_attribution, compute_sleeve_attribution
from app.quant.data.panel import MarketPanel, RebalanceFreq, cn_price_limit_pct
from app.quant.portfolio.capital_fit import (
    DEFAULT_MAX_WEIGHT,
    CapitalFit,
    capital_fit_summary,
    fit_target_to_capital,
)
from app.quant.portfolio.lot_fit import (
    LotFit,
    count_warmup_rebalances,
    lot_fit,
    lot_fit_summary,
)
from app.quant.portfolio.risk_overlay import apply_turnover_deadband, drawdown_risk_scale
from app.quant.portfolio.trade_rules import (
    cap_gross,
    floor_lots,
    left_out_by_minimum,
    target_lots,
)
from app.quant.strategies.allocator import MultiStrategyAllocator, run_multi_strategy_schedule
from app.quant.strategies.base import Strategy, generate_weight_schedule

_MAX_IMPACT_RATE = 0.05


@dataclass(frozen=True)
class PortfolioBacktestConfig:
    """Configuration for multi-asset low-frequency portfolio simulation.

    ``turnover_deadband`` is a band on the weight of a position that is held and
    stays in the schedule: the position keeps its current weight when its target
    moved by less than the band. A name that enters or leaves the schedule is
    traded whatever its weight.

    ``min_trade_notional`` and ``cash_buffer_pct`` are the two rules a paper
    account trades under (see ``RebalanceConfig``), so that a backtest can be
    run under the desk's own rules: an order worth less than the minimum is not
    placed, unless it closes a position, and the buffer is held back as cash,
    the target being cut down to what is left. Both are off by default, which is
    the run a backtest had before they were taken.

    ``fit_target_to_capital`` fits each rebalance's target to the equity it has
    to be held at before any order is drawn: the names whose whole lots the
    equity can carry are kept and scaled up to the gross the target asked for
    (see ``capital_fit.py``). The fitted book keeps to ``fit_max_weight``, the
    limit a paper desk holds a book to. Off by default, which is the run a
    backtest had before the rule was taken.
    """

    initial_cash: float = 1_000_000.0
    cost_model: CostModel | None = None
    lot_size: int | None = None
    enforce_t_plus_1: bool | None = None
    enforce_price_limits: bool | None = None
    impact_coeff: float = 0.0
    max_adv_participation: float | None = 0.10
    turnover_deadband: float = 0.0
    soft_drawdown: float | None = None
    hard_drawdown: float | None = None
    min_drawdown_exposure: float = 0.25
    min_trade_notional: float = 0.0
    cash_buffer_pct: float = 0.0
    fit_target_to_capital: bool = False
    fit_max_weight: float = DEFAULT_MAX_WEIGHT

    def __post_init__(self) -> None:
        if self.initial_cash <= 0:
            raise ValueError(f"initial_cash must be positive, got {self.initial_cash}")
        if self.impact_coeff < 0:
            raise ValueError(f"impact_coeff must be non-negative, got {self.impact_coeff}")
        if self.lot_size is not None and self.lot_size <= 0:
            raise ValueError(f"lot_size must be positive, got {self.lot_size}")
        if self.min_trade_notional < 0:
            raise ValueError("min_trade_notional must be non-negative")
        if not (0.0 <= self.cash_buffer_pct < 1.0):
            raise ValueError("cash_buffer_pct must be in [0, 1)")
        if not (0.0 < self.fit_max_weight <= 1.0):
            raise ValueError(f"fit_max_weight must be in (0, 1], got {self.fit_max_weight}")


@dataclass(frozen=True)
class PortfolioBacktestResult:
    """Complete audit-grade output of a multi-asset portfolio backtest."""

    equity_curve: pd.Series
    daily_returns: pd.Series
    cash_series: pd.Series
    # The book as marked at each close. Not the target: weights drift between
    # rebalances and whole lots keep part of a target out.
    weights_history: pd.DataFrame
    turnover_series: pd.Series
    trades: list[dict[str, Any]]
    blocked_orders: list[dict[str, Any]]
    metrics: dict[str, Any]
    cost_attribution: dict[str, Any]
    manifest: dict[str, Any]
    sleeve_weights_history: pd.DataFrame | None = None
    sleeve_returns: pd.DataFrame | None = None
    # The share of the sleeve book the overlays left, one row per rebalance
    overlay_scale_history: pd.Series | None = None
    # What each sleeve asked for at each rebalance; see the schedule
    book_contrib_history: dict[pd.Timestamp, pd.DataFrame] | None = None
    sleeve_attribution: dict[str, Any] | None = None
    # What whole lots did to the target at each executed rebalance; see lot_fit.py
    lot_fit: dict[str, Any] = field(default_factory=dict)
    # What fitting each target to its equity kept, in the runs that asked for it
    capital_fit: dict[str, Any] = field(default_factory=dict)
    # The last row of the strategy schedule: the target the run ends on, before
    # the order rules. None for a run built without a schedule.
    latest_target: pd.Series | None = None


def _resolve_defaults(
    panel: MarketPanel, config: PortfolioBacktestConfig
) -> tuple[CostModel, int, bool, bool]:
    is_cn = panel.market == "cn"
    cost_model = (
        config.cost_model if config.cost_model is not None else (CN_STOCK if is_cn else US_STOCK)
    )
    lot_size = config.lot_size if config.lot_size is not None else (100 if is_cn else 1)
    t_plus_1 = config.enforce_t_plus_1 if config.enforce_t_plus_1 is not None else is_cn
    price_limits = config.enforce_price_limits if config.enforce_price_limits is not None else is_cn
    return cost_model, lot_size, t_plus_1, price_limits


def _impact_rate(
    gross_notional: float,
    adv_notional: float,
    daily_vol: float,
    impact_coeff: float,
) -> float:
    if impact_coeff <= 0.0 or gross_notional <= 0.0:
        return 0.0
    if not (np.isfinite(adv_notional) and adv_notional > 0.0):
        return 0.0
    sigma = daily_vol if (np.isfinite(daily_vol) and daily_vol > 0.0) else 0.015
    raw = impact_coeff * sigma * float(np.sqrt(gross_notional / adv_notional))
    return float(min(raw, _MAX_IMPACT_RATE))


def run_portfolio_backtest(
    panel: MarketPanel,
    target_weights: pd.DataFrame,
    config: PortfolioBacktestConfig | None = None,
    *,
    strategy_name: str = "custom",
    params: dict[str, Any] | None = None,
    configs_tested: int = 1,
    execution_assumptions: Literal["daily_bar", "causal_open"] = "daily_bar",
) -> PortfolioBacktestResult:
    """Simulate a multi-asset target-weight schedule on ``panel``.

    Target weights indexed by signal date ``t`` are executed at bar ``t + 1``
    open, with sells executed before buys to free cash cleanly. The default
    daily-bar execution proxy uses the whole day's price range and volume.
    ``causal_open`` uses the open and earlier data only for order decisions;
    the open is a proxy and does not prove auction liquidity or halt status.
    """
    cfg = config or PortfolioBacktestConfig()
    if execution_assumptions not in {"daily_bar", "causal_open"}:
        raise ValueError("Unsupported execution assumptions")
    cost_model, lot_size, enforce_t_plus_1, enforce_price_limits = _resolve_defaults(panel, cfg)

    dates = panel.dates
    symbols = list(panel.symbols)
    n_bars = len(dates)
    n_syms = len(symbols)
    date_to_pos = {ts: idx for idx, ts in enumerate(dates)}

    # Map each signal date `t` -> execution bar `t + 1`
    pending_rebalances: dict[int, pd.Series] = {}
    aligned_targets = target_weights.reindex(columns=symbols).fillna(0.0).astype(float)
    for sig_dt in aligned_targets.index:
        pos = date_to_pos.get(pd.Timestamp(sig_dt))
        if pos is not None and pos + 1 < n_bars:
            pending_rebalances[pos + 1] = aligned_targets.loc[sig_dt]

    open_arr = panel.open.to_numpy(dtype=float)
    close_arr = panel.close.to_numpy(dtype=float)
    if execution_assumptions == "causal_open":
        # Daily closing prices, volumes and intraday extremes are not known at
        # the open. A valid open is only an execution proxy, not evidence of
        # sufficient auction liquidity or an independently confirmed halt.
        tradable_arr = np.isfinite(open_arr) & (open_arr > 0)
        limit_up_arr = np.zeros_like(tradable_arr)
        limit_down_arr = np.zeros_like(tradable_arr)
        missing_limit_reference = np.zeros_like(tradable_arr)
        if panel.market not in {"us", "hk"}:
            prior = panel.close.shift(1).to_numpy(dtype=float)
            for i, symbol in enumerate(symbols):
                limit = cn_price_limit_pct(symbol)
                if limit is None:
                    continue
                valid_prior = np.isfinite(prior[:, i]) & (prior[:, i] > 0)
                missing_limit_reference[:, i] = ~valid_prior
                limit_up_arr[:, i] = valid_prior & (open_arr[:, i] >= prior[:, i] * (1 + limit - 0.002))
                limit_down_arr[:, i] = valid_prior & (open_arr[:, i] <= prior[:, i] * (1 - limit + 0.002))
    else:
        tradable_arr = panel.tradable_mask().to_numpy(dtype=bool)
        limit_up_arr = panel.limit_up_mask().to_numpy(dtype=bool)
        limit_down_arr = panel.limit_down_mask().to_numpy(dtype=bool)
        missing_limit_reference = np.zeros_like(tradable_arr)

    # Strictly causal (shifted by 1 bar) trailing ADV and daily return volatility
    adv_arr = panel.adv(20).shift(1).to_numpy(dtype=float)
    vol_arr = panel.returns().rolling(20, min_periods=5).std(ddof=1).shift(1).to_numpy(dtype=float)

    cash = float(cfg.initial_cash)
    shares = np.zeros(n_syms, dtype=int)
    avg_cost = np.zeros(n_syms, dtype=float)
    last_valid_close = np.full(n_syms, np.nan, dtype=float)

    equity_vals = np.zeros(n_bars, dtype=float)
    cash_vals = np.zeros(n_bars, dtype=float)
    turnover_vals = np.zeros(n_bars, dtype=float)
    realized_weights = np.zeros((n_bars, n_syms), dtype=float)

    trades: list[dict[str, Any]] = []
    blocked_orders: list[dict[str, Any]] = []
    fit_rows: list[tuple[str, LotFit]] = []
    capital_rows: list[tuple[str, CapitalFit]] = []
    total_cost = 0.0
    peak_equity = float(cfg.initial_cash)

    for t in range(n_bars):
        dt_str = dates[t].strftime("%Y-%m-%d")
        bought_today = np.zeros(n_syms, dtype=int)
        day_traded_notional = 0.0

        # Open valuation prices (carry last valid close if halted / missing)
        open_px = np.where(
            tradable_arr[t] & np.isfinite(open_arr[t]) & (open_arr[t] > 0.0),
            open_arr[t],
            last_valid_close,
        )
        open_px = np.where(np.isfinite(open_px) & (open_px > 0.0), open_px, 0.0)
        pre_equity = cash + float(np.sum(shares * open_px))
        if pre_equity > peak_equity:
            peak_equity = pre_equity

        if t in pending_rebalances and pre_equity > 0.0:
            raw_target = pending_rebalances[t].clip(lower=0.0).copy()

            # Optional live portfolio-drawdown risk scaling
            if cfg.soft_drawdown is not None and cfg.hard_drawdown is not None and peak_equity > 0:
                cur_dd = max(0.0, (peak_equity - pre_equity) / peak_equity)
                dd_mult = drawdown_risk_scale(
                    cur_dd,
                    soft_dd=cfg.soft_drawdown,
                    hard_dd=cfg.hard_drawdown,
                    min_exposure=cfg.min_drawdown_exposure,
                )
                raw_target = raw_target * dd_mult

            cur_w = pd.Series((shares * open_px) / pre_equity, index=symbols, dtype=float)
            # The rules a paper desk applies to a target, in its order: the cash
            # buffer cuts the target down, the fit keeps the names the equity can
            # hold in lots at what is left to invest, and the deadband then keeps
            # held positions where they are without carrying the book over it.
            max_invested = 1.0 - cfg.cash_buffer_pct
            raw_target = cap_gross(raw_target, max_invested)
            open_prices = pd.Series(open_px, index=symbols, dtype=float)
            if cfg.fit_target_to_capital:
                raw_target, fitted = fit_target_to_capital(
                    raw_target,
                    open_prices,
                    pre_equity,
                    lot_size=lot_size,
                    min_trade_notional=cfg.min_trade_notional,
                    max_gross=max_invested,
                    max_weight=cfg.fit_max_weight,
                )
                capital_rows.append((dt_str, fitted))
            if cfg.turnover_deadband > 0.0:
                raw_target = apply_turnover_deadband(
                    raw_target, cur_w, threshold=cfg.turnover_deadband, max_gross=max_invested
                )
            # Measured on the target this rebalance goes on to execute
            fit_rows.append(
                (
                    dt_str,
                    lot_fit(
                        raw_target,
                        open_prices,
                        pre_equity,
                        lot_size=lot_size,
                        min_trade_notional=cfg.min_trade_notional,
                    ),
                )
            )

            target_shares = np.zeros(n_syms, dtype=int)
            for i, sym in enumerate(symbols):
                tw = float(raw_target.iloc[i])
                px = float(open_px[i])
                target_shares[i] = target_lots(tw, px, pre_equity, lot_size=lot_size)

            # PASS 1: SELLS FIRST to free cash cleanly
            for i, sym in enumerate(symbols):
                diff = int(target_shares[i] - shares[i])
                if diff >= 0:
                    continue
                want_sell = -diff
                if not tradable_arr[t, i] or not (
                    np.isfinite(open_arr[t, i]) and open_arr[t, i] > 0
                ):
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "sell",
                            "shares": want_sell,
                            "reason": "suspended",
                        }
                    )
                    continue
                if enforce_price_limits and limit_down_arr[t, i]:
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "sell",
                            "shares": want_sell,
                            "reason": "limit_down",
                        }
                    )
                    continue
                if enforce_price_limits and missing_limit_reference[t, i]:
                    blocked_orders.append({"date": dt_str, "symbol": sym, "side": "sell",
                                           "shares": want_sell, "reason": "missing_limit_reference"})
                    continue

                sellable = int(shares[i] - bought_today[i]) if enforce_t_plus_1 else int(shares[i])
                qty = min(want_sell, sellable)
                if qty <= 0:
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "sell",
                            "shares": want_sell,
                            "reason": "t_plus_1",
                        }
                    )
                    continue

                px = float(open_arr[t, i])
                if (
                    cfg.max_adv_participation is not None
                    and np.isfinite(adv_arr[t, i])
                    and adv_arr[t, i] > 0
                ):
                    max_notional = float(adv_arr[t, i]) * cfg.max_adv_participation
                    adv_cap = floor_lots(max_notional / px, lot_size)
                    if adv_cap < qty:
                        blocked_orders.append(
                            {
                                "date": dt_str,
                                "symbol": sym,
                                "side": "sell",
                                "shares": qty - adv_cap,
                                "reason": "adv_cap",
                            }
                        )
                        qty = adv_cap
                if qty <= 0:
                    continue
                # The minimum trade amount is read on what would trade. A sale
                # that closes the position is placed whatever it is worth.
                if left_out_by_minimum(
                    qty * px, cfg.min_trade_notional, closing=target_shares[i] == 0
                ):
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "sell",
                            "shares": qty,
                            "reason": "min_trade_notional",
                        }
                    )
                    continue

                raw_gross = qty * px
                imp_rate = _impact_rate(
                    raw_gross, float(adv_arr[t, i]), float(vol_arr[t, i]), cfg.impact_coeff
                )
                exec_px = cost_model.sell_price(px) * (1.0 - imp_rate)
                gross_val = qty * exec_px
                comm_tax = cost_model.sell_cost(gross_val)
                slippage_cost = raw_gross * cost_model.slippage_rate
                impact_cost = raw_gross * imp_rate
                realized_pnl = (exec_px - avg_cost[i]) * qty - comm_tax

                cash += gross_val - comm_tax
                shares[i] -= qty
                if shares[i] == 0:
                    avg_cost[i] = 0.0
                total_cost += comm_tax + slippage_cost + impact_cost
                day_traded_notional += raw_gross
                trades.append(
                    {
                        "date": dt_str,
                        "symbol": sym,
                        "action": "sell",
                        "shares": qty,
                        "price": round(exec_px, 6),
                        "gross_value": round(raw_gross, 4),
                        "commission_and_tax": round(comm_tax, 4),
                        "slippage_cost": round(slippage_cost, 4),
                        "impact_cost": round(impact_cost, 4),
                        "pnl": round(realized_pnl, 4),
                    }
                )

            # PASS 2: BUYS funded strictly from available cash
            for i, sym in enumerate(symbols):
                diff = int(target_shares[i] - shares[i])
                if diff <= 0:
                    continue
                want_buy = diff
                if not tradable_arr[t, i] or not (
                    np.isfinite(open_arr[t, i]) and open_arr[t, i] > 0
                ):
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "buy",
                            "shares": want_buy,
                            "reason": "suspended",
                        }
                    )
                    continue
                if enforce_price_limits and limit_up_arr[t, i]:
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "buy",
                            "shares": want_buy,
                            "reason": "limit_up",
                        }
                    )
                    continue
                if enforce_price_limits and missing_limit_reference[t, i]:
                    blocked_orders.append({"date": dt_str, "symbol": sym, "side": "buy",
                                           "shares": want_buy, "reason": "missing_limit_reference"})
                    continue

                px = float(open_arr[t, i])
                qty = floor_lots(want_buy, lot_size)
                if (
                    cfg.max_adv_participation is not None
                    and np.isfinite(adv_arr[t, i])
                    and adv_arr[t, i] > 0
                ):
                    max_notional = float(adv_arr[t, i]) * cfg.max_adv_participation
                    adv_cap = floor_lots(max_notional / px, lot_size)
                    if adv_cap < qty:
                        blocked_orders.append(
                            {
                                "date": dt_str,
                                "symbol": sym,
                                "side": "buy",
                                "shares": qty - adv_cap,
                                "reason": "adv_cap",
                            }
                        )
                        qty = adv_cap

                # Cap to strictly affordable lots including impact and commission
                while qty > 0:
                    raw_gross = qty * px
                    imp_rate = _impact_rate(
                        raw_gross, float(adv_arr[t, i]), float(vol_arr[t, i]), cfg.impact_coeff
                    )
                    exec_px = cost_model.buy_price(px) * (1.0 + imp_rate)
                    gross_val = qty * exec_px
                    comm_tax = cost_model.buy_cost(gross_val)
                    if gross_val + comm_tax <= cash + 1e-9:
                        break
                    # Shrink proportionally by cash ratio, stepping down at least one lot
                    ratio = cash / max(gross_val + comm_tax, 1e-9)
                    next_qty = floor_lots(qty * ratio, lot_size)
                    qty = min(next_qty, qty - lot_size)

                if qty <= 0:
                    continue
                if left_out_by_minimum(qty * px, cfg.min_trade_notional, closing=False):
                    blocked_orders.append(
                        {
                            "date": dt_str,
                            "symbol": sym,
                            "side": "buy",
                            "shares": qty,
                            "reason": "min_trade_notional",
                        }
                    )
                    continue

                raw_gross = qty * px
                imp_rate = _impact_rate(
                    raw_gross, float(adv_arr[t, i]), float(vol_arr[t, i]), cfg.impact_coeff
                )
                exec_px = cost_model.buy_price(px) * (1.0 + imp_rate)
                gross_val = qty * exec_px
                comm_tax = cost_model.buy_cost(gross_val)
                slippage_cost = raw_gross * cost_model.slippage_rate
                impact_cost = raw_gross * imp_rate

                prev_shares = int(shares[i])
                new_shares = prev_shares + qty
                avg_cost[i] = (
                    (prev_shares * avg_cost[i] + gross_val + comm_tax) / new_shares
                    if new_shares > 0
                    else 0.0
                )
                cash -= gross_val + comm_tax
                shares[i] = new_shares
                bought_today[i] += qty
                total_cost += comm_tax + slippage_cost + impact_cost
                day_traded_notional += raw_gross
                trades.append(
                    {
                        "date": dt_str,
                        "symbol": sym,
                        "action": "buy",
                        "shares": qty,
                        "price": round(exec_px, 6),
                        "gross_value": round(raw_gross, 4),
                        "commission_and_tax": round(comm_tax, 4),
                        "slippage_cost": round(slippage_cost, 4),
                        "impact_cost": round(impact_cost, 4),
                    }
                )

        # End-of-day mark-to-market using close (carrying last valid close on halted bars)
        valid_close = np.isfinite(close_arr[t]) & (close_arr[t] > 0.0)
        last_valid_close = np.where(valid_close, close_arr[t], last_valid_close)
        mtm_px = np.where(
            np.isfinite(last_valid_close) & (last_valid_close > 0.0), last_valid_close, 0.0
        )

        pos_values = shares * mtm_px
        eod_equity = cash + float(np.sum(pos_values))
        if eod_equity > peak_equity:
            peak_equity = eod_equity

        equity_vals[t] = eod_equity
        cash_vals[t] = cash
        if eod_equity > 0.0:
            realized_weights[t] = pos_values / eod_equity
        if pre_equity > 0.0:
            turnover_vals[t] = 0.5 * day_traded_notional / pre_equity

    equity_curve = pd.Series(equity_vals, index=dates, name="equity", dtype=float)
    daily_returns = equity_curve.pct_change().fillna(0.0).rename("returns")
    cash_series = pd.Series(cash_vals, index=dates, name="cash", dtype=float)
    turnover_series = pd.Series(turnover_vals, index=dates, name="turnover", dtype=float)
    weights_df = pd.DataFrame(realized_weights, index=dates, columns=symbols, dtype=float)

    bm_equity: pd.Series | None = None
    if panel.benchmark_close is not None and panel.benchmark_close.dropna().shape[0] >= 2:
        bm = panel.benchmark_close.ffill().bfill()
        bm_equity = cfg.initial_cash * (bm / float(bm.iloc[0]))

    cost_attr = compute_cost_attribution(trades, cfg.initial_cash)
    metrics = compute_metrics(
        equity_curve,
        trades=trades,
        total_cost=total_cost,
        benchmark_equity=bm_equity,
        initial_cash=cfg.initial_cash,
    )
    metrics["annualized_turnover"] = round(float(turnover_series.mean() * TRADING_DAYS_PER_YEAR), 6)
    metrics["avg_cash_weight"] = round(
        float((cash_series / equity_curve.replace(0.0, np.nan)).fillna(1.0).mean()), 6
    )
    metrics["avg_active_positions"] = round(float((weights_df > 1e-6).sum(axis=1).mean()), 4)
    metrics["blocked_order_count"] = len(blocked_orders)
    metrics["total_impact_cost"] = cost_attr["total_impact_cost"]

    manifest = {
        "schema_version": "2.0",
        "created_at": datetime.now(UTC).isoformat(),
        "strategy": strategy_name,
        "market": panel.market,
        "symbols": symbols,
        "start": dates[0].strftime("%Y-%m-%d"),
        "end": dates[-1].strftime("%Y-%m-%d"),
        "bars": n_bars,
        "data_sha256": panel.content_hash(),
        "cost_model": asdict(cost_model),
        "config": {
            "initial_cash": cfg.initial_cash,
            "lot_size": lot_size,
            "enforce_t_plus_1": enforce_t_plus_1,
            "enforce_price_limits": enforce_price_limits,
            "impact_coeff": cfg.impact_coeff,
            "max_adv_participation": cfg.max_adv_participation,
            "turnover_deadband": cfg.turnover_deadband,
            "min_trade_notional": cfg.min_trade_notional,
            "cash_buffer_pct": cfg.cash_buffer_pct,
            "fit_target_to_capital": cfg.fit_target_to_capital,
            "fit_max_weight": cfg.fit_max_weight,
        },
        "params": params or {},
        "configs_tested": configs_tested,
        "code_commit": current_commit(),
    }

    return PortfolioBacktestResult(
        equity_curve=equity_curve,
        daily_returns=daily_returns,
        cash_series=cash_series,
        weights_history=weights_df,
        turnover_series=turnover_series,
        trades=trades,
        blocked_orders=blocked_orders,
        metrics=metrics,
        lot_fit=lot_fit_summary(fit_rows),
        capital_fit=capital_fit_summary(
            capital_rows, applied=cfg.fit_target_to_capital, max_weight=cfg.fit_max_weight
        ),
        cost_attribution=cost_attr,
        manifest=manifest,
    )


def backtest_strategy(
    panel: MarketPanel,
    strategy: Strategy,
    *,
    rebalance_freq: RebalanceFreq = "monthly",
    config: PortfolioBacktestConfig | None = None,
) -> PortfolioBacktestResult:
    """Generate a point-in-time weight schedule for ``strategy`` and simulate it."""
    schedule = generate_weight_schedule(strategy, panel, rebalance_freq=rebalance_freq)
    return run_portfolio_backtest(
        panel,
        schedule,
        config=config,
        strategy_name=strategy.name,
        params={"family": strategy.family, "rebalance_freq": str(rebalance_freq)},
    )


def backtest_multi_strategy(
    panel: MarketPanel,
    allocator: MultiStrategyAllocator,
    *,
    rebalance_freq: RebalanceFreq = "monthly",
    config: PortfolioBacktestConfig | None = None,
) -> PortfolioBacktestResult:
    """Run a causal multi-strategy schedule and simulate the combined portfolio."""
    ms = run_multi_strategy_schedule(allocator, panel, rebalance_freq=rebalance_freq)
    base = run_portfolio_backtest(
        panel,
        ms.combined_weights,
        config=config,
        strategy_name=f"multi_strategy:{allocator.method}",
        params={
            "allocation_method": allocator.method,
            "strategies": [s.name for s in allocator.strategies],
            "rebalance_freq": str(rebalance_freq),
            "regime_tilts": allocator.regime_tilts,
        },
    )
    sleeve_attr = compute_sleeve_attribution(
        ms.sleeve_returns,
        ms.sleeve_weights_history,
        base.daily_returns,
        inactive_history=ms.inactive_history,
    )
    lot_fit_readout = dict(base.lot_fit)
    warmup = count_warmup_rebalances(ms.inactive_history, list(ms.sleeve_weights_history.columns))
    if warmup > 0:
        lot_fit_readout["warmup_rebalances"] = warmup
    return PortfolioBacktestResult(
        equity_curve=base.equity_curve,
        daily_returns=base.daily_returns,
        cash_series=base.cash_series,
        weights_history=base.weights_history,
        turnover_series=base.turnover_series,
        trades=base.trades,
        blocked_orders=base.blocked_orders,
        metrics=base.metrics,
        cost_attribution=base.cost_attribution,
        manifest=base.manifest,
        sleeve_weights_history=ms.sleeve_weights_history,
        sleeve_returns=ms.sleeve_returns,
        overlay_scale_history=ms.overlay_scale_history,
        book_contrib_history=ms.book_contrib_history,
        sleeve_attribution=sleeve_attr,
        lot_fit=lot_fit_readout,
        capital_fit=base.capital_fit,
        latest_target=ms.combined_weights.iloc[-1].fillna(0.0),
    )
