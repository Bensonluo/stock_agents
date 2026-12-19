"""Performance metrics (V2 plan §7.1).

Full metric suite computed from an equity curve and the trade list: return,
risk-adjusted ratios, drawdown, tail risk, trade statistics, turnover and
cost share. All values are plain floats (JSON-safe); a metric that cannot be
computed (e.g. Sharpe with zero variance) is ``None``, never a fabricated 0.
"""

from __future__ import annotations

from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252


def compute_metrics(
    equity: pd.Series,
    *,
    trades: list[dict[str, Any]] | None = None,
    total_cost: float = 0.0,
    benchmark_equity: pd.Series | None = None,
    initial_cash: float = 1.0,
) -> dict[str, Any]:
    """Compute the standard metric suite for one backtest run."""
    equity = equity.dropna()
    if len(equity) < 2 or float(equity.iloc[0]) <= 0:
        return {}

    returns = equity.pct_change().dropna()
    total_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    years = max(len(equity) / TRADING_DAYS_PER_YEAR, 1e-9)
    cagr = float(equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1

    volatility = float(np.std(returns, ddof=1)) if len(returns) > 1 else None
    sharpe = _sharpe(returns)
    sortino = _sortino(returns)
    max_dd = _max_drawdown(equity)
    calmar = float(cagr / max_dd) if max_dd and max_dd > 0 else None
    cvar_95 = _cvar(returns)
    # The Ulcer Index (Peter Martin): the root mean square of the drawdown over
    # the whole run, counted against the running peak, so a fall weighs by its
    # depth and by how many bars it lasted.
    drawdown = 1 - equity / equity.cummax()
    ulcer = float(np.sqrt(np.mean(drawdown**2)))

    metrics: dict[str, Any] = {
        "total_return": round(total_return, 6),
        "cagr": round(cagr, 6),
        "volatility_annualized": (
            round(volatility * np.sqrt(TRADING_DAYS_PER_YEAR), 6)
            if volatility is not None
            else None
        ),
        "sharpe": sharpe,
        "sortino": sortino,
        "calmar": round(calmar, 6) if calmar is not None else None,
        "max_drawdown": round(max_dd, 6),
        **_underwater(equity),
        "cvar_95_daily": cvar_95,
        "ulcer_index": ulcer,
        "martin_ratio": round(cagr / ulcer, 6) if ulcer > 0 and cagr is not None else None,
        "excess_vs_benchmark": _excess(equity, benchmark_equity),
        **_benchmark_relative(equity, benchmark_equity),
    }

    metrics["min_track_record_bars"] = _min_track_record_bars(returns)
    metrics["track_record_bars"] = int(len(returns))
    metrics.update(_rolling_windows(equity))
    metrics.update(_trade_stats(trades or []))
    metrics["total_cost"] = round(total_cost, 4)
    metrics["cost_ratio"] = round(total_cost / initial_cash, 6) if initial_cash > 0 else None
    return metrics


# Rolling-return windows, in bars: a quarter and a year.
ROLLING_WINDOW_BARS = (63, 252)


def _rolling_windows(equity: pd.Series) -> dict[str, Any]:
    """Count the windows of n bars that made money, for each n in ROLLING_WINDOW_BARS.

    A window starts on each bar with n bars after it, so a run of L bars holds
    L - n windows of one length. They overlap and are not independent trials.
    A run no longer than n reads `None` for that window.
    """
    reading: dict[str, Any] = {}
    values = equity.to_numpy(dtype=float)
    for n in ROLLING_WINDOW_BARS:
        count = len(values) - n
        if count <= 0:
            reading[f"rolling_windows_{n}"] = None
            reading[f"rolling_positive_share_{n}"] = None
            continue
        positive = int((values[n:] > values[:-n]).sum())
        reading[f"rolling_windows_{n}"] = count
        reading[f"rolling_positive_share_{n}"] = round(positive / count, 6)
    return reading


def _underwater(equity: pd.Series) -> dict[str, Any]:
    """Count, in bars, the longest stretch and the still-open stretch under water.

    A bar is under water when the equity is strictly below its running peak;
    sitting at the peak is not. A run that ends at or above its peak has no open
    stretch.
    """
    below = equity < equity.cummax()
    lengths = below.astype(int).groupby((~below).cumsum()).sum()
    longest = int(lengths.max()) if len(lengths) else 0
    ending = int(lengths.iloc[-1]) if bool(below.iloc[-1]) else 0
    return {"longest_underwater_bars": longest, "ending_underwater_bars": ending}


def _sharpe(returns: pd.Series) -> float | None:
    if len(returns) < 2:
        return None
    std = float(np.std(returns, ddof=1))
    if std <= np.finfo(float).eps:
        return None
    return round(float(np.mean(returns)) / std * np.sqrt(TRADING_DAYS_PER_YEAR), 6)


MIN_TRACK_RECORD_BARS = 20  # below this, skew and kurtosis are noise
MIN_TRACK_RECORD_Z = NormalDist().inv_cdf(0.95)  # one-sided, 95 %


def _min_track_record_bars(returns: pd.Series) -> float | None:
    """Bars a per-bar Sharpe needs to read as above zero at 95 % confidence.

    Bailey & López de Prado's minimum track record length, with the Sharpe's
    standard error widened by skew and (raw, non-excess) kurtosis:
    ``1 + [1 - g3*SR + (g4-1)/4*SR^2] * (Z / SR)^2``. ``None`` when the
    Sharpe is not above zero (no length reaches it) or the stream is too
    short to read its shape.
    """
    values = returns.to_numpy(dtype=float)
    if len(values) < MIN_TRACK_RECORD_BARS:
        return None
    std = float(np.std(values, ddof=1))
    if std <= np.finfo(float).eps:
        return None
    sr = float(np.mean(values)) / std
    if sr <= 0:
        return None
    centered = values - np.mean(values)
    skew = float(np.mean(centered**3) / std**3)
    kurt = float(np.mean(centered**4) / std**4)
    shape = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    if not np.isfinite(shape) or shape <= 0:
        return None
    return round(1 + shape * (MIN_TRACK_RECORD_Z / sr) ** 2, 2)


def _sortino(returns: pd.Series) -> float | None:
    if len(returns) < 2:
        return None
    downside = returns[returns < 0]
    if downside.empty:
        return None
    deviation = float(np.sqrt(np.mean(downside**2)))
    if deviation <= np.finfo(float).eps:
        return None
    return round(float(np.mean(returns)) / deviation * np.sqrt(TRADING_DAYS_PER_YEAR), 6)


def _max_drawdown(equity: pd.Series) -> float:
    cummax = equity.cummax()
    return float(((cummax - equity) / cummax).max())


def _cvar(returns: pd.Series, level: float = 0.95) -> float | None:
    if len(returns) < 20:
        return None
    cutoff = float(np.percentile(returns, (1 - level) * 100))
    tail = returns[returns <= cutoff]
    return round(float(np.mean(tail)), 6) if len(tail) else None


def _excess(equity: pd.Series, benchmark_equity: pd.Series | None) -> float | None:
    if benchmark_equity is None or len(benchmark_equity) < 2:
        return None
    strategy_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    benchmark_return = float(benchmark_equity.iloc[-1] / benchmark_equity.iloc[0] - 1)
    return round(strategy_return - benchmark_return, 6)


TRADE_STAT_KEYS = (
    "won_trades",
    "lost_trades",
    "profit_factor",
    "avg_trade",
    "avg_win",
    "avg_loss",
    "payoff_ratio",
    "largest_win",
    "largest_loss",
    "avg_bars_held",
    "buy_hold_return",
    "excess_vs_buy_hold",
)


def _trade_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Win rate, profit factor and the distribution of round-trip outcomes.

    A win is a sell whose profit is above zero, so a trade that only covered
    its costs counts as a loss; the readings follow the sells, in the order
    the run closed them.
    """
    closes = [trade for trade in trades if trade.get("action") == "sell"]
    pnls = [trade.get("pnl", 0) for trade in closes]
    wins = [pnl for pnl in pnls if pnl > 0]
    losses = [pnl for pnl in pnls if pnl <= 0]

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = round(gross_profit / gross_loss, 6) if gross_loss > 0 else None

    avg_win = _mean(wins)
    avg_loss = _mean(losses)
    payoff_ratio = (
        round(avg_win / abs(avg_loss), 6)
        if avg_win is not None and avg_loss is not None and avg_loss != 0
        else None
    )

    return {
        "total_trades": len(closes),
        "won_trades": len(wins),
        "lost_trades": len(losses),
        "win_rate": round(len(wins) / len(closes), 6) if closes else None,
        "profit_factor": profit_factor,
        "avg_trade": _mean(pnls),
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        # The average win over the average loss, the way a strategy report
        # states "Avg. win / Avg. loss".
        "payoff_ratio": payoff_ratio,
        "largest_win": max(wins) if wins else None,
        "largest_loss": min(losses) if losses else None,
        # None unless every close states how long the position was held.
        "avg_bars_held": (
            _mean([trade["bars_held"] for trade in closes])
            if closes and all("bars_held" in trade for trade in closes)
            else None
        ),
        "buy_hold_return": None,
        "excess_vs_buy_hold": None,
        "turnover_sides": len(trades),
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def buy_hold_return_of(closes: pd.Series) -> float | None:
    """What a single long trade held over the run would have made, by close.

    The last close against the first, with no costs; the engine states it
    beside the run's own total return.
    """
    closes = closes.dropna()
    if len(closes) < 2 or float(closes.iloc[0]) <= 0:
        return None
    return round(float(closes.iloc[-1]) / float(closes.iloc[0]) - 1, 6)


DRAWDOWN_EPISODES = 5  # the deepest episodes a result states


def _bar_name(index: pd.Index, position: int) -> str:
    value = index[position]
    if pd.api.types.is_datetime64_any_dtype(index) or hasattr(value, "year"):
        stamp = pd.Timestamp(value)
        return stamp.date().isoformat() if not pd.isna(stamp) else str(value)
    return str(value)


def drawdown_episodes(equity: pd.Series, top: int = DRAWDOWN_EPISODES) -> list[dict[str, Any]]:
    """The deepest stretches an equity curve spent under water, deepest first.

    An episode runs from the bar after a peak the curve then fell below to the
    bar it first closed back at or above that peak (or to the last bar, when it
    never did). Stated with the dates of the peak, the trough and the recovery
    and the bars to each, so a drawdown is read by when it happened and how
    long it took to come back, not only by its depth. At most ``top`` episodes.
    """
    values = equity.to_numpy(dtype=float)
    running_peak = equity.cummax().to_numpy(dtype=float)
    below = values < running_peak
    episodes: list[dict[str, Any]] = []
    start = 0
    bars = len(values)
    while start < bars:
        if not below[start]:
            start += 1
            continue
        end = start
        while end + 1 < bars and below[end + 1]:
            end += 1
        window = values[start : end + 1]
        offset = int(window.argmin())
        trough = start + offset
        peak_bar = start - 1  # the bar that set the peak the curve fell below
        recovered = end + 1 < bars
        episodes.append(
            {
                "peak_date": _bar_name(equity.index, peak_bar),
                "trough_date": _bar_name(equity.index, trough),
                "recovery_date": _bar_name(equity.index, end + 1) if recovered else None,
                "depth": round(float(1 - window[offset] / running_peak[start]), 6),
                "bars_to_trough": trough - peak_bar,
                "bars_to_recover": end + 1 - peak_bar if recovered else None,
            }
        )
        start = end + 1
    episodes.sort(key=lambda e: -e["depth"])
    return episodes[: max(0, top)]


MIN_BENCHMARK_BARS = 20  # below this, a beta or a capture is noise


def _capture(strategy: np.ndarray, benchmark: np.ndarray) -> float | None:
    """The run's return over a set of benchmark bars as a share of the
    benchmark's return over the same bars (each summed over the bars)."""
    benchmark_return = float(np.sum(benchmark))
    if abs(benchmark_return) <= np.finfo(float).eps:
        return None
    return round(float(np.sum(strategy)) / benchmark_return, 6)


def _benchmark_relative(equity: pd.Series, benchmark_equity: pd.Series | None) -> dict[str, Any]:
    """Beta, annualized alpha and up / down capture against a benchmark.

    Read on the bars the two curves share. Upside capture is the run's
    return summed over the bars the benchmark gained, as a share of the
    benchmark's return over those bars; downside capture the same over the
    bars it lost (a run that held its value while the benchmark fell reads 0,
    one that fell with it reads 1). A reading with nothing to stand on (no
    overlap long enough, a benchmark with no gains or no losses, no benchmark
    variance) is ``None``.
    """
    reading: dict[str, Any] = {
        "beta": None,
        "alpha_annualized": None,
        "upside_capture": None,
        "downside_capture": None,
        "benchmark_correlation": None,
    }
    if benchmark_equity is None:
        return reading
    shared = pd.concat([equity, benchmark_equity], axis=1, join="inner").dropna()
    if len(shared) < MIN_BENCHMARK_BARS + 1:
        return reading
    changes = shared.pct_change().dropna().to_numpy(dtype=float)
    strategy, benchmark = changes[:, 0], changes[:, 1]
    variance = float(np.var(benchmark))
    if variance > np.finfo(float).eps:
        beta = float(np.cov(strategy, benchmark, bias=True)[0, 1] / variance)
        reading["beta"] = round(beta, 6)
        reading["alpha_annualized"] = round(
            (float(np.mean(strategy)) - beta * float(np.mean(benchmark))) * TRADING_DAYS_PER_YEAR,
            6,
        )
        if float(np.std(strategy)) > np.finfo(float).eps:
            correlation = float(np.corrcoef(strategy, benchmark)[0, 1])
            reading["benchmark_correlation"] = (
                round(correlation, 6) if np.isfinite(correlation) else None
            )
    up = benchmark > 0
    down = benchmark < 0
    reading["upside_capture"] = _capture(strategy[up], benchmark[up])
    reading["downside_capture"] = _capture(strategy[down], benchmark[down])
    return reading
