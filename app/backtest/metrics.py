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
    smart = _smart_sharpe(returns)
    smart_sortino = _smart_sortino(returns)
    omega = _omega_ratio(returns)
    curve = _omega_curves(returns, benchmark_equity)
    kelly = _kelly_fraction(returns)
    common_sense = _common_sense_ratio(returns)
    sortino = _sortino(returns)
    max_dd = _max_drawdown(equity)
    calmar = float(cagr / max_dd) if max_dd and max_dd > 0 else None
    cvar_95 = _cvar(returns)
    var_95 = _var(returns)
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
        "omega_ratio": omega,
        "omega_curve": curve,
        "kelly_fraction": kelly,
        "common_sense_ratio": common_sense,
        "autocorr_penalty": smart["autocorr_penalty"],
        "smart_sharpe": smart["smart_sharpe"],
        "smart_sortino": smart_sortino["smart_sortino"],
        "calmar": round(calmar, 6) if calmar is not None else None,
        "max_drawdown": round(max_dd, 6),
        **_underwater(equity),
        "cvar_95_daily": cvar_95,
        "var_95_daily": var_95,
        "tail_ratio": _tail_ratio(returns),
        "sharpe_band": _sharpe_band(returns),
        "stability": _stability(returns),
        "sharpe_above_zero_prob": _probabilistic_sharpe(returns),
        "recovery_factor": _recovery_factor(equity),
        "gain_to_pain_ratio": _gain_to_pain(equity),
        "ulcer_index": ulcer,
        "martin_ratio": round(cagr / ulcer, 6) if ulcer > 0 and cagr is not None else None,
        "excess_vs_benchmark": _excess(equity, benchmark_equity),
        **_benchmark_relative(equity, benchmark_equity),
        "period_extremes": _period_extremes(equity, benchmark_equity),
        "win_periods": _win_periods(equity, benchmark_equity),
    }

    metrics["min_track_record_bars"] = _min_track_record_bars(returns)
    metrics["track_record_bars"] = int(len(returns))
    metrics.update(_rolling_windows(equity))
    metrics["benchmark_rolling_windows"] = _benchmark_rolling_windows(benchmark_equity)
    metrics.update(_return_shape(returns))
    metrics["monte_carlo"] = _monte_carlo(returns)
    metrics.update(_trade_stats(trades or []))
    metrics["time_in_market"] = _time_in_market(trades or [], max(len(equity) - 1, 0))
    metrics["total_cost"] = round(total_cost, 4)
    metrics["cost_ratio"] = round(total_cost / initial_cash, 6) if initial_cash > 0 else None
    return metrics


# The shuffled-return reading: how many paths, the bars a run needs to state it,
# and the seed a reading is drawn from, so a run reads the same every time.
MONTE_CARLO_SIMS = 1000
MONTE_CARLO_MIN_BARS = 20
MONTE_CARLO_SEED = 0


def _recovery_factor(equity: pd.Series) -> float | None:
    """The run's total return over its deepest fall (QuantStats' `recovery_factor`).

    It is not annualized, so it grows with the length of the record: two runs read
    against each other want histories of one length. `None` when the run never fell
    below a peak.
    """
    max_dd = _max_drawdown(equity)
    if not max_dd or max_dd <= 0:
        return None
    value = float(equity.iloc[-1] / equity.iloc[0] - 1) / max_dd
    return round(value, 6) if np.isfinite(value) else None


def _gain_to_pain(equity: pd.Series) -> float | None:
    """Jack Schwager's Gain-to-Pain ratio, read over the months of a run.

    The sum of the monthly returns over the size of the sum of the losing months,
    as Schwager states it and as QuantStats' `gain_to_pain_ratio` computes it at a
    monthly resolution; the first and the last month may be partial. `None` when no
    month lost, or when the run carries no dates to gather its bars by.
    """
    if not isinstance(equity.index, pd.DatetimeIndex):
        return None
    returns = equity.pct_change().dropna()
    if returns.empty:
        return None
    monthly = returns.groupby(returns.index.to_period("M")).sum()
    pain = float(-monthly[monthly < 0].sum())
    if pain <= 0:
        return None
    value = float(monthly.sum()) / pain
    return round(value, 6) if np.isfinite(value) else None


def _monte_carlo(returns: pd.Series) -> dict[str, Any] | None:
    """Re-order a run's bar returns into shuffled paths, as QuantStats' Monte Carlo does.

    Each path starts at 1 and holds the run's own returns in another order: the return
    distribution stays, the order the returns came in does not. A reading
    states the median, the 95th percentile and the worst of the paths' maximum
    drawdowns, the 5th and 95th percentile of where the paths end, and the
    share of the paths whose maximum drawdown is at least as deep as the run's.
    It says what the run's returns did when re-ordered, not what comes next.
    A run with fewer than `MONTE_CARLO_MIN_BARS` returns, or whose returns do
    not move, states `None`.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < MONTE_CARLO_MIN_BARS or np.unique(values).size < 2:
        return None

    # The first path is the run itself, unshuffled, as QuantStats keeps it.
    rng = np.random.default_rng(MONTE_CARLO_SEED)
    paths = np.empty((len(values), MONTE_CARLO_SIMS))
    paths[:, 0] = values
    for column in range(1, MONTE_CARLO_SIMS):
        paths[:, column] = rng.permutation(values)

    # Each path starts at 1, so a first-bar loss counts as a drawdown.
    growth = np.vstack([np.ones(MONTE_CARLO_SIMS), np.cumprod(1.0 + paths, axis=0)])
    drawdowns = pd.Series((growth / np.maximum.accumulate(growth, axis=0) - 1).min(axis=0))
    terminal = pd.Series(growth[-1] - 1.0)
    return {
        "sims": MONTE_CARLO_SIMS,
        "max_drawdown_median": round(float(-drawdowns.median()), 6),
        "max_drawdown_p95": round(float(-drawdowns.quantile(0.05)), 6),
        "max_drawdown_worst": round(float(-drawdowns.min()), 6),
        "terminal_return_p5": round(float(terminal.quantile(0.05)), 6),
        "terminal_return_p95": round(float(terminal.quantile(0.95)), 6),
        # The first path is the run, so the share counts the run itself.
        "run_max_drawdown_share": round(float((drawdowns <= drawdowns.iloc[0] + 1e-12).mean()), 6),
    }


# Rolling-return windows, in bars: a quarter and a year.
ROLLING_WINDOW_BARS = (63, 252)


def _benchmark_rolling_windows(benchmark_equity: pd.Series | None) -> dict[str, Any] | None:
    """The rolling-window readings of a run's benchmark, read on its own bars.

    The way a fund factsheet states its rolling-year record beside its index's;
    a run without a benchmark states `None`.
    """
    if benchmark_equity is None:
        return None
    return _rolling_windows(benchmark_equity.dropna())


def _rolling_windows(equity: pd.Series) -> dict[str, Any]:
    """Count the windows of n bars that made money, for each n in ROLLING_WINDOW_BARS.

    A window starts on each bar with n bars after it, so a run of L bars holds
    L - n windows of one length. They overlap and are not independent trials.
    A run no longer than n reads `None` for that window. The best and the worst
    window of each length are stated too, with the bar each ended on (the way a
    rolling-return report names the period its extreme fell in); a tie reads the
    window that ended first.
    """
    reading: dict[str, Any] = {}
    extremes: dict[str, Any] = {}
    values = equity.to_numpy(dtype=float)
    for n in ROLLING_WINDOW_BARS:
        count = len(values) - n
        if count <= 0:
            reading[f"rolling_windows_{n}"] = None
            reading[f"rolling_positive_share_{n}"] = None
            extremes[f"{n}"] = None
            continue
        positive = int((values[n:] > values[:-n]).sum())
        reading[f"rolling_windows_{n}"] = count
        reading[f"rolling_positive_share_{n}"] = round(positive / count, 6)
        window_returns = values[n:] / values[:-n] - 1.0
        worst_at, best_at = int(window_returns.argmin()), int(window_returns.argmax())
        extremes[f"{n}"] = {
            "best": round(float(window_returns[best_at]), 6),
            "best_end": _bar_date(equity, best_at + n),
            "worst": round(float(window_returns[worst_at]), 6),
            "worst_end": _bar_date(equity, worst_at + n),
        }
    reading["rolling_extremes"] = extremes
    return reading


# The calendar lengths a run's periods are read at, by pandas period frequency.
PERIOD_LENGTHS = {"D": "D", "W": "W", "M": "M", "Q": "Q", "Y": "Y"}


def _period_label(period: pd.Period) -> str:
    if period.freqstr.startswith("W"):
        return f"{period.year}-W{period.week:02d}"
    if period.freqstr.startswith("M"):
        return f"{period.year}-{period.month:02d}"
    if period.freqstr.startswith("Q"):
        return f"{period.year}Q{period.quarter}"
    if period.freqstr.startswith("Y"):
        return str(period.year)
    return str(period.start_time.date())


def _complete_periods(equity: pd.Series, freq: str) -> pd.Series | None:
    """The compounded return of each calendar period the run covers whole.

    A period the run opens or closes inside is left out, so a two-day month is
    never read as the best month; the run's first bar carries no return, so a
    period the run opens on the first business day of is read over the rest.
    `None` when the run has no dates or no complete period.
    """
    if not isinstance(equity.index, pd.DatetimeIndex) or len(equity) < 2:
        return None
    returns = equity.pct_change().dropna()
    if returns.empty:
        return None
    periods = returns.index.to_period(freq)
    first, last = equity.index[0].date(), equity.index[-1].date()
    complete = [
        period
        for period in returns.groupby(periods).size().index
        if period.start_time.date() >= first and period.end_time.date() <= last
    ]
    if not complete:
        return None
    picked = returns[periods.isin(complete)]
    return (1.0 + picked).groupby(picked.index.to_period(freq)).prod() - 1.0


def _one_length(equity: pd.Series, freq: str) -> dict[str, Any] | None:
    compounded = _complete_periods(equity, freq)
    if compounded is None or compounded.empty:
        return None
    best_at, worst_at = compounded.idxmax(), compounded.idxmin()
    return {
        "best": round(float(compounded[best_at]), 6),
        "best_period": _period_label(best_at),
        "worst": round(float(compounded[worst_at]), 6),
        "worst_period": _period_label(worst_at),
    }


def _period_extremes(
    equity: pd.Series, benchmark: pd.Series | None = None
) -> dict[str, Any] | None:
    """The best and the worst calendar day, week, month, quarter and year of a run.

    Read the way QuantStats' `best` and `worst` read a tearsheet's return
    quantiles: each calendar period's bars compounded, the period named by its
    slot. With a benchmark curve, its own best and worst are stated beside the
    run's, as that table sets the two columns side by side. `None` when the run
    has no dates.
    """
    if not isinstance(equity.index, pd.DatetimeIndex):
        return None
    reading: dict[str, Any] = {}
    for length, freq in PERIOD_LENGTHS.items():
        row = _one_length(equity, freq)
        if row is not None:
            row["benchmark"] = None if benchmark is None else _one_length(benchmark, freq)
        reading[length] = row
    return reading


def _win_share(equity: pd.Series, freq: str) -> dict[str, Any] | None:
    compounded = _complete_periods(equity, freq)
    if compounded is None or compounded.empty:
        return None
    wins = int((compounded > 0).sum())
    return {"wins": wins, "periods": int(len(compounded))}


def _win_periods(equity: pd.Series, benchmark: pd.Series | None = None) -> dict[str, Any] | None:
    """How many of a run's whole calendar day, week, month, quarter and year made money.

    The periods are the ones `_complete_periods` reads for the best and the
    worst period; a period that broke even counts as not winning, the way a
    flat bar does in the Kelly fraction. With a benchmark curve, its own count
    is stated beside the run's. `None` when the run has no dates.
    """
    if not isinstance(equity.index, pd.DatetimeIndex):
        return None
    reading: dict[str, Any] = {}
    for length, freq in PERIOD_LENGTHS.items():
        row = _win_share(equity, freq)
        if row is not None:
            row["benchmark"] = None if benchmark is None else _win_share(benchmark, freq)
        reading[length] = row
    return reading


def omega_readings(equity: pd.Series, benchmark: pd.Series | None = None) -> dict[str, Any]:
    """The Omega curve of one curve, for every surface that draws a curve.

    `omega_curve`, the Omega ratio at each annual threshold for the run and,
    when a curve is given, for its benchmark; `None` when the curve has no return.
    """
    equity = equity.dropna()
    if len(equity) < 2 or float(equity.iloc[0]) <= 0:
        return {"omega_curve": None}
    return {"omega_curve": _omega_curves(equity.pct_change().dropna(), benchmark)}


def period_readings(equity: pd.Series, benchmark: pd.Series | None = None) -> dict[str, Any]:
    """The calendar-period readings of one curve, for every surface that draws a curve.

    `period_extremes`, the best and the worst of each period length, and
    `win_periods`, how many of each made money, read off the same complete
    periods; each is `None` when the curve has no dates.
    """
    return {
        "period_extremes": _period_extremes(equity, benchmark),
        "win_periods": _win_periods(equity, benchmark),
    }


def _bar_date(equity: pd.Series, position: int) -> str | None:
    """The date of a bar as an ISO day; None when the run carries no dates."""
    if not isinstance(equity.index, pd.DatetimeIndex):
        return None
    stamp = equity.index[position]
    return None if pd.isna(stamp) else str(stamp.date())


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


def _smart_sharpe(returns: pd.Series) -> dict[str, Any]:
    """The Sharpe ratio of a run with its returns' autocorrelation penalized.

    QuantStats' `smart_sharpe`: a run whose bar returns follow the one before
    them moves in trends, and the standard deviation of its bars understates
    the risk of the whole move. The divisor of the Sharpe ratio is widened by
    the autocorrelation penalty `_autocorr_penalty` reads. The penalty is 1
    for returns that do not follow each other and grows with `rho`.
    """
    sharpe = _sharpe(returns)
    penalty = _autocorr_penalty(returns)
    smart = round(sharpe / penalty, 6) if sharpe is not None else None
    return {"sharpe": sharpe, "autocorr_penalty": penalty, "smart_sharpe": smart}


def _autocorr_penalty(returns: pd.Series) -> float:
    """How much the standard deviation of a run's bars understates its risk.

    `sqrt(1 + 2 * sum((n - k) / n * rho^k))`, read under a lag-1 correlation
    `rho` taken in absolute value (the form Lo's (2002) annualization of an
    autocorrelated Sharpe ratio takes). 1 under two bars or a correlation that
    does not read.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < 2:
        return 1.0
    with np.errstate(invalid="ignore", divide="ignore"):
        coef = np.corrcoef(values[:-1], values[1:])[0, 1]
    if not np.isfinite(coef):
        return 1.0
    coef = abs(float(coef))
    lags = np.arange(1, len(values))
    return round(float(np.sqrt(1 + 2 * np.sum((len(values) - lags) / len(values) * coef**lags))), 6)


def _smart_sortino(returns: pd.Series) -> dict[str, Any]:
    """The Sortino ratio of a run under the same autocorrelation penalty.

    QuantStats' `smart_sortino`: the Sortino ratio, its divisor widened by
    `_autocorr_penalty` the way `smart_sharpe` widens the Sharpe ratio's.
    """
    sortino = _sortino(returns)
    penalty = _autocorr_penalty(returns)
    smart = round(sortino / penalty, 6) if sortino is not None else None
    return {"autocorr_penalty": penalty, "smart_sortino": smart}


# The annual thresholds the Omega curve is read at, and the step between them.
OMEGA_CURVE_STEP = 0.025
OMEGA_CURVE_MAX = 0.20


def _omega_at(returns: pd.Series, threshold: float) -> float | None:
    """The Omega ratio at an annual threshold, turned into its bar return first.

    `None` when no bar sits below the threshold, as the ratio would have no bound.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < 2:
        return None
    bar = (1 + threshold) ** (1 / TRADING_DAYS_PER_YEAR) - 1
    losses = float((bar - values[values < bar]).sum())
    if losses <= 0:
        return None
    return float((values[values > bar] - bar).sum()) / losses


def _omega_curve(returns: pd.Series) -> list[tuple[float, float]]:
    """The Omega ratio at each annual threshold from zero up to `OMEGA_CURVE_MAX`.

    Keating & Shadwick state Omega as a function of the threshold, and a
    tearsheet plots it as a falling curve: the lower the curve, or the sooner
    it ends, the less of the run clears a higher hurdle. The curve stops at the
    first threshold no bar clears or every bar clears.
    """
    curve: list[tuple[float, float]] = []
    steps = int(round(OMEGA_CURVE_MAX / OMEGA_CURVE_STEP)) + 1
    for step in range(steps):
        threshold = round(OMEGA_CURVE_STEP * step, 6)
        omega = _omega_at(returns, threshold)
        if omega is None or omega <= 0:
            break
        curve.append((threshold, round(omega, 6)))
    return curve


def _omega_curves(
    returns: pd.Series, benchmark: pd.Series | None
) -> dict[str, list[tuple[float, float]] | None]:
    """The Omega curves of the run and, when one is given and clears a bar, of the benchmark."""
    run = _omega_curve(returns)
    benchmark_curve = (
        None if benchmark is None else _omega_curve(benchmark.dropna().pct_change().dropna())
    )
    return {"run": run, "benchmark": benchmark_curve or None}


def _kelly_fraction(returns: pd.Series) -> float | None:
    """The Kelly fraction of a run, read off its bars the way QuantStats states it.

    The fixed-odds form `W - (1 - W) / R`: `W` the share of bars that gained,
    `R` the average gain over the average loss. A bar that broke even counts
    as one that did not win. It is a reading of the run's own bars, the share
    of capital they would have let a stake grow fastest, and moves with the
    sample: it is negative when the losses outweigh the wins. `None` when the
    run has no losing bar (no payoff to read) or no gaining one.
    """
    values = returns.dropna().to_numpy(dtype=float)
    wins, losses = values[values > 0], values[values < 0]
    if wins.size == 0 or losses.size == 0:
        return None
    win_rate = wins.size / values.size
    payoff = float(wins.mean() / -losses.mean())
    if payoff <= 0:
        return None
    return round(float(win_rate - (1 - win_rate) / payoff), 6)


def _omega_ratio(returns: pd.Series) -> float | None:
    """The Omega ratio of a run at a threshold of zero (Keating & Shadwick, 2002).

    The bar returns above zero, added up, over the size of the sum of those
    below it: the way QuantStats' `omega` and empyrical's `omega_ratio` read
    it at a zero threshold. Every bar counts by its distance from the
    threshold, so the size of a rare loss weighs as much as its frequency,
    where the Sharpe ratio reads the mean over a spread. `None` under two bars
    or when no bar lost, since the ratio would have no bound.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < 2:
        return None
    losses = float(-values[values < 0].sum())
    if losses <= 0:
        return None
    return round(float(values[values > 0].sum()) / losses, 6)


MIN_TRACK_RECORD_BARS = 20  # below this, skew and kurtosis are noise
MIN_TRACK_RECORD_Z = NormalDist().inv_cdf(0.95)  # one-sided, 95 %


def _probabilistic_sharpe(returns: pd.Series) -> float | None:
    """The probability that a run's Sharpe ratio reads above zero.

    QuantStats' `probabilistic_sharpe_ratio` against a ratio of zero, Bailey
    & López de Prado's PSR: the per-bar Sharpe over its standard error, widened
    by skew and (raw) kurtosis, read through the normal distribution. It is the
    same reading `min_track_record_bars` is built on, stated as a probability
    over the bars the run has. `None` when the stream is too short to read its
    shape or does not move.
    """
    values = returns.to_numpy(dtype=float)
    if len(values) < MIN_TRACK_RECORD_BARS:
        return None
    std = float(np.std(values, ddof=1))
    if std <= np.finfo(float).eps:
        return None
    sr = float(np.mean(values)) / std
    centered = values - np.mean(values)
    skew = float(np.mean(centered**3) / std**3)
    kurt = float(np.mean(centered**4) / std**4)
    variance = (1 - skew * sr + (kurt - 1) / 4 * sr**2) / (len(values) - 1)
    if not np.isfinite(variance) or variance <= 0:
        return None
    return round(float(NormalDist().cdf(sr / np.sqrt(variance))), 4)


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


# The bootstrap of the Sharpe ratio: how many resamples, the bars a run needs
# to state one, and the seed a reading is drawn from.
BOOTSTRAP_SAMPLES = 1000
BOOTSTRAP_MIN_BARS = 20
BOOTSTRAP_SEED = 0


def _sharpe_band(returns: pd.Series) -> dict[str, Any] | None:
    """Resample a run's bar returns with replacement and read a Sharpe on each.

    pyfolio's `calc_bootstrap` over the Sharpe ratio: each resample holds as
    many bars as the run, drawn with replacement, so some bars come twice and
    others are left out. The reading states the 5th percentile, the median and
    the 95th percentile of those Sharpes: how far the ratio wanders over
    resamples of the same run. A resample that does not move states no Sharpe
    and is left out of the count. A run under `BOOTSTRAP_MIN_BARS` bars states
    `None`.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < BOOTSTRAP_MIN_BARS or np.unique(values).size < 2:
        return None

    rng = np.random.default_rng(BOOTSTRAP_SEED)
    drawn = values[rng.integers(0, len(values), size=(BOOTSTRAP_SAMPLES, len(values)))]
    std = np.std(drawn, axis=1, ddof=1)
    sharpes = np.divide(
        np.mean(drawn, axis=1) * np.sqrt(TRADING_DAYS_PER_YEAR),
        std,
        out=np.full(BOOTSTRAP_SAMPLES, np.nan),
        where=std > np.finfo(float).eps,
    )
    sharpes = sharpes[~np.isnan(sharpes)]
    if sharpes.size == 0:
        return None
    return {
        "samples": int(sharpes.size),
        "p5": round(float(np.percentile(sharpes, 5)), 6),
        "median": round(float(np.percentile(sharpes, 50)), 6),
        "p95": round(float(np.percentile(sharpes, 95)), 6),
    }


def _stability(returns: pd.Series) -> float | None:
    """How close a run's log equity stays to a straight line.

    pyfolio's `stability_of_timeseries`: an ordinary least-squares line fitted
    to the cumulative log returns against the bar count, read by its R-squared.
    1 is a log equity that climbs (or sinks) at one pace throughout; lower is
    one that wanders off its line. A run under 20 returns, or with a bar that
    loses everything, states `None`.
    """
    values = returns.dropna().to_numpy(dtype=float)
    if len(values) < MIN_TRACK_RECORD_BARS or np.any(values <= -1):
        return None
    path = np.cumsum(np.log1p(values))
    if np.ptp(path) <= np.finfo(float).eps:
        return None
    # With an intercept, the R-squared of a line fitted by least squares is the
    # squared correlation of the two series.
    r = float(np.corrcoef(np.arange(len(path), dtype=float), path)[0, 1])
    return round(r * r, 6)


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


def _common_sense_ratio(returns: pd.Series) -> float | None:
    """QuantStats' `common_sense_ratio`: the bar profit factor over the tail ratio.

    The bar profit factor is the run's gaining bars added up over the size of
    its losing bars added up, read bar by bar and not trade by trade; the tail
    ratio is `_tail_ratio`'s. One factor reads how the whole run's gains stand
    against its losses, the other how its largest ones do. `None` when either
    does not read: under 20 bars, or with no bar gaining or none losing.
    """
    if len(returns.dropna()) < 20:
        return None
    tail = _tail_ratio(returns)
    values = returns.dropna().to_numpy(dtype=float)
    gains = float(values[values > 0].sum())
    losses = float(-values[values < 0].sum())
    if tail is None or gains <= 0 or losses <= 0:
        return None
    return round(gains / losses * tail, 6)


def _max_drawdown(equity: pd.Series) -> float:
    cummax = equity.cummax()
    return float(((cummax - equity) / cummax).max())


def _var(returns: pd.Series, level: float = 0.95) -> float | None:
    """The historical daily Value-at-Risk: the bar return at the 5th percentile.

    The loss a run's worst day in twenty does not exceed, read as QuantStats'
    `value_at_risk` reads it in its historical form: the empirical cut-off of the
    tail, not a normal distribution's. The expected shortfall in `_cvar` averages
    the bars at or beyond this cut-off. `None` under the bars that reading needs.
    """
    if len(returns) < MIN_TRACK_RECORD_BARS:
        return None
    value = float(np.percentile(returns, (1 - level) * 100))
    return round(value, 6) if np.isfinite(value) else None


def _cvar(returns: pd.Series, level: float = 0.95) -> float | None:
    if len(returns) < 20:
        return None
    cutoff = float(np.percentile(returns, (1 - level) * 100))
    tail = returns[returns <= cutoff]
    return round(float(np.mean(tail)), 6) if len(tail) else None


def _return_shape(returns: pd.Series) -> dict[str, float | None]:
    """The skewness and the excess kurtosis of a run's bar returns, as QuantStats states them.

    QuantStats' `skew` and `kurtosis`: pandas' adjusted skewness (a longer tail on
    the losing side reads negative) and its excess kurtosis (0 for a normal
    distribution, above it heavier tails). Both are `None` under the bars the
    Sharpe ratio's confidence needs to read a shape, or when the returns do not
    move. The Sharpe readings are widened by their own, unadjusted moments, which
    need not equal these two.
    """
    skew: float | None = None
    kurtosis: float | None = None
    if len(returns) >= MIN_TRACK_RECORD_BARS and float(np.std(returns.to_numpy(dtype=float))) > 0:
        skew = float(returns.skew())
        kurtosis = float(returns.kurt())
        if not np.isfinite(skew):
            skew = None
        if not np.isfinite(kurtosis):
            kurtosis = None
    return {
        "skew": None if skew is None else round(skew, 6),
        "kurtosis": None if kurtosis is None else round(kurtosis, 6),
    }


def _tail_ratio(returns: pd.Series) -> float | None:
    """The 95th percentile return over the size of the 5th percentile one.

    QuantStats' `tail_ratio`: how the large gains of a run stand against its
    large losses. 1 reads as tails of one size, above 1 as gains out-sizing
    the losses. A run under 20 returns, or whose 5th percentile does not lose,
    has no left tail to read and states `None`.
    """
    if len(returns) < 20:
        return None
    upper = float(np.percentile(returns, 95))
    lower = float(np.percentile(returns, 5))
    if lower >= 0:
        return None
    return round(upper / abs(lower), 6)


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
    "time_in_market",
    "sqn",
    "sqn_trades",
    "max_win_streak",
    "max_loss_streak",
    "buy_hold_return",
    "excess_vs_buy_hold",
)


def _time_in_market(trades: list[dict[str, Any]], bars: int) -> float | None:
    """The share of the run's bars that ended with a position held.

    A position fills at a bar's open and leaves at a later bar's open, so it
    is held through the closes from the bar it filled on to the bar before it
    left: the ``bars_held`` each close states. ``None`` when a close does not
    state it or the run has no bar.
    """
    closes = [trade for trade in trades if trade.get("action") == "sell"]
    if bars <= 0:
        return None
    if any("bars_held" not in trade for trade in closes):
        return None
    return round(min(sum(trade["bars_held"] for trade in closes) / bars, 1.0), 6)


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

    spread = float(np.std(pnls))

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
        # System Quality Number, the way backtrader states it: the square
        # root of the trades times their mean profit over the population
        # standard deviation; None under two trades or with no spread.
        "sqn": (
            round(float(np.sqrt(len(pnls)) * float(np.mean(pnls)) / spread), 6)
            if len(pnls) > 1 and spread > 0
            else None
        ),
        # The closes the number was read off; it reads thin under 30.
        "sqn_trades": len(pnls),
        # The longest run of wins, and of losses, read off the closes in the
        # order the run made them; a trade that only covered its costs
        # counts as a loss here as above, where backtrader counts it a win.
        "max_win_streak": _longest_run(pnls, lambda pnl: pnl > 0),
        "max_loss_streak": _longest_run(pnls, lambda pnl: pnl <= 0),
        "buy_hold_return": None,
        "excess_vs_buy_hold": None,
        "turnover_sides": len(trades),
    }


def _longest_run(values: list[float], member) -> int:
    """The most values in a row that ``member`` holds for."""
    longest = current = 0
    for value in values:
        current = current + 1 if member(value) else 0
        longest = max(longest, current)
    return longest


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


# A bar return is read to six decimals; two curves holding the same bar leave a
# rounding difference far below this.
_BATTING_TOLERANCE = 1e-9


def _benchmark_relative(equity: pd.Series, benchmark_equity: pd.Series | None) -> dict[str, Any]:
    """Beta, annualized alpha, up / down capture and its ratio, the batting
    average, the deepest fall of each curve over the shared bars, tracking error
    and the information ratio against a benchmark.

    Tracking error is the standard deviation of the active return (the run's
    bar return less the benchmark's), annualized with the square root of the
    trading days; the information ratio is the active return annualized, over
    it, and ``None`` when the active return never varied (a ratio with
    nothing to stand against; an active risk that rounds away at the stated
    precision reads as none). Read on the bars the two curves share. Upside capture is the run's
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
        "tracking_error": None,
        "information_ratio": None,
        "benchmark_correlation": None,
        "capture_ratio": None,
        "batting_average": None,
        "benchmark_max_drawdown": None,
        "drawdown_reduction": None,
        "benchmark_r_squared": None,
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
            reading["benchmark_r_squared"] = (
                round(correlation * correlation, 6) if np.isfinite(correlation) else None
            )
    active = strategy - benchmark
    tracking_error = float(np.std(active)) * np.sqrt(TRADING_DAYS_PER_YEAR)
    reading["tracking_error"] = round(tracking_error, 6)
    # A ratio over an active risk that rounds away at the stated precision
    # has nothing to stand against.
    if round(tracking_error, 6) > 0:
        reading["information_ratio"] = round(
            float(np.mean(active)) * TRADING_DAYS_PER_YEAR / tracking_error, 6
        )
    up = benchmark > 0
    down = benchmark < 0
    reading["upside_capture"] = _capture(strategy[up], benchmark[up])
    reading["downside_capture"] = _capture(strategy[down], benchmark[down])
    # The upside over the downside, the way a capture report states the pair as
    # one number: above 1 took more of the gains than the losses. A downside
    # that rounds away has nothing to stand against.
    upside, downside = reading["upside_capture"], reading["downside_capture"]
    if upside is not None and downside is not None and abs(downside) > 1e-9:
        reading["capture_ratio"] = round(float(upside) / float(downside), 6)
    # The share of the shared bars on which the run made more than the
    # benchmark; a bar that matched it counts as not beating it, the same bar
    # returns read off two curves leaving a rounding difference well under it.
    reading["batting_average"] = round(float(np.mean(active > _BATTING_TOLERANCE)), 6)
    # The deepest fall of each curve over the shared bars, and how much less the
    # run fell than its benchmark (negative when it fell further).
    run_drawdown = _max_drawdown(shared.iloc[:, 0])
    benchmark_drawdown = _max_drawdown(shared.iloc[:, 1])
    reading["benchmark_max_drawdown"] = round(benchmark_drawdown, 6)
    reading["drawdown_reduction"] = round(benchmark_drawdown - run_drawdown, 6)
    return reading
