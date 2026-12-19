"""Backtesting endpoints."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.rate_limit import rate_limit
from app.services.backtest_service import BacktestService
from app.utils.logging import get_logger
from app.utils.validators import validate_stock_symbol

logger = get_logger(__name__)

router = APIRouter()


# Request/Response Models
def _clean_benchmark_symbol(value: str | None) -> str | None:
    # Benchmarks are indices/ETFs (^GSPC, 000300.SS), not stock symbols —
    # the strict stock validator rejects the caret forms.
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid benchmark symbol: {value}")
    return cleaned


class BacktestRequest(BaseModel):
    """Request model for backtesting."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "symbol": "AAPL",
                "strategy": "sma_crossover",
                "start_date": "2023-01-01",
                "end_date": "2024-01-01",
                "initial_cash": 10000,
                "commission": 0.001,
                "sma_short": 20,
                "sma_long": 50,
            }
        },
    )

    symbol: str = Field(..., description="Stock symbol to backtest")
    strategy: Literal[
        "sma_crossover", "rsi_strategy", "macd_strategy", "buy_and_hold", "technical_score"
    ] = Field(..., description="Strategy name")
    start_date: str = Field(
        ..., description="Start date (YYYY-MM-DD)", pattern=r"^\d{4}-\d{2}-\d{2}$"
    )
    end_date: str = Field(..., description="End date (YYYY-MM-DD)", pattern=r"^\d{4}-\d{2}-\d{2}$")
    initial_cash: float = Field(default=10000.0, ge=1000, description="Initial cash amount")
    commission: float = Field(default=0.001, ge=0, le=0.1, description="Commission rate")
    benchmark_symbol: str | None = Field(
        default=None, description="Optional benchmark to read the run against (e.g. '^GSPC')"
    )

    # Strategy parameters
    sma_short: int = Field(default=20, ge=5, le=100)
    sma_long: int = Field(default=50, ge=10, le=200)
    rsi_period: int = Field(default=14, ge=5, le=50)
    rsi_overbought: float = Field(default=70, ge=50, le=100)
    rsi_oversold: float = Field(default=30, ge=0, le=50)
    fast_period: int = Field(default=12, ge=2, le=100)
    slow_period: int = Field(default=26, ge=3, le=200)
    signal_period: int = Field(default=9, ge=2, le=100)
    score_threshold: float = Field(default=10, ge=-100, le=100)

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        """Validate stock symbol."""
        if not validate_stock_symbol(value):
            raise ValueError(f"Invalid stock symbol: {value}")
        return value.upper()

    @field_validator("benchmark_symbol")
    @classmethod
    def _validate_benchmark(cls, value: str | None) -> str | None:
        return _clean_benchmark_symbol(value)

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_calendar_date(cls, value: str) -> str:
        """Reject strings that match the pattern but are not calendar dates."""
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Date must be a valid calendar date in YYYY-MM-DD format") from exc
        return value

    @model_validator(mode="after")
    def validate_strategy_constraints(self) -> "BacktestRequest":
        """Validate relationships that depend on the selected strategy."""
        start = datetime.strptime(self.start_date, "%Y-%m-%d")
        end = datetime.strptime(self.end_date, "%Y-%m-%d")
        if end <= start:
            raise ValueError("End date must be after start date")

        if self.strategy == "sma_crossover" and self.sma_short >= self.sma_long:
            raise ValueError("sma_short must be less than sma_long")
        if self.strategy == "rsi_strategy" and self.rsi_oversold >= self.rsi_overbought:
            raise ValueError("rsi_oversold must be less than rsi_overbought")
        if self.strategy == "macd_strategy" and self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        return self

    @property
    def strategy_params(self) -> dict[str, int | float]:
        """Return only the parameters accepted by the selected strategy."""
        parameter_names = {
            "sma_crossover": ("sma_short", "sma_long"),
            "rsi_strategy": ("rsi_period", "rsi_overbought", "rsi_oversold"),
            "macd_strategy": ("fast_period", "slow_period", "signal_period"),
            "buy_and_hold": (),
            "technical_score": ("score_threshold",),
        }
        return {name: getattr(self, name) for name in parameter_names[self.strategy]}


class BacktestResponse(BaseModel):
    """Response model for backtesting results."""

    symbol: str
    strategy: str
    period: dict[str, str]
    initial_cash: float
    final_value: float
    total_return: float
    total_return_pct: float
    annual_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    equity: list[dict[str, float | str]]
    # Random-entry Monte Carlo null ("signal or noise"); None when the run
    # has no meaningful null (buy-and-hold style exposure, too few trades).
    null_benchmark: dict | None = None
    # The five deepest stretches under water; empty when the run had none.
    drawdown_episodes: list[dict] = Field(default_factory=list)
    # The distribution of the run's round trips (counts, averages, the largest
    # win and loss) beside buy-and-hold; a reading a run cannot state is None.
    trade_stats: dict = Field(default_factory=dict)
    # The reading of the run's bar returns re-ordered into shuffled paths; None
    # when the run was too short to state it.
    monte_carlo: dict | None = None
    # The run read against a named benchmark; None when the request named none.
    benchmark: dict | None = None
    # The shape of the run's bar returns: its daily CVaR and tail ratio.
    distribution: dict | None = None
    # How firmly the run's Sharpe ratio is read: its resampling band, the
    # stability of its log equity and the probability it reads above zero.
    sharpe_confidence: dict | None = None
    # The drawdown readings of the run: its stretches under water, the Ulcer Index,
    # the Martin ratio, the recovery factor and the monthly gain-to-pain ratio.
    drawdown_readings: dict | None = None
    # The Sharpe and Sortino ratios under their autocorrelation penalty, the
    # Omega ratio, the Kelly fraction and the common sense ratio.
    risk_adjusted_readings: dict | None = None
    # The best and the worst calendar period of the run and of its benchmark, and
    # how many of each length made money.
    period_extremes: dict | None = None
    win_periods: dict | None = None
    # The Omega ratio of the run and of its benchmark at each annual threshold.
    omega_curve: dict | None = None
    benchmark_rolling_windows: dict | None = None
    # How many rolling quarter- and year-length windows made money, and their extremes.
    rolling_windows: dict | None = None
    # The benchmark's path over the run's dates, drawn beside the equity; None as above.
    benchmark_equity: list[dict] | None = None
    # The run's fills in order, as the engine recorded them.
    trades: list[dict] = Field(default_factory=list)
    execution_time: float


@router.post("/run", dependencies=[Depends(rate_limit("backtest"))])
async def run_backtest(request: BacktestRequest) -> BacktestResponse:
    """Run a backtest for the given strategy and symbol.

    Args:
        request: Backtest request

    Returns:
        Backtest results
    """
    from time import time

    logger.info(
        f"Running backtest for {request.symbol} with {request.strategy} strategy "
        f"from {request.start_date} to {request.end_date}"
    )

    start_time = time()

    try:
        backtest_service = BacktestService()

        # Run backtest
        result = await backtest_service.run_backtest(
            symbol=request.symbol,
            strategy=request.strategy,
            start_date=request.start_date,
            end_date=request.end_date,
            initial_cash=request.initial_cash,
            commission=request.commission,
            strategy_params=request.strategy_params,
            benchmark_symbol=request.benchmark_symbol,
        )

        execution_time = time() - start_time

        logger.info(f"Backtest completed in {execution_time:.2f}s")

        return BacktestResponse(
            symbol=request.symbol,
            strategy=request.strategy,
            period={
                "start": request.start_date,
                "end": request.end_date,
            },
            initial_cash=request.initial_cash,
            final_value=result["final_value"],
            total_return=result["total_return"],
            total_return_pct=result["total_return_pct"],
            annual_return=result["annual_return"],
            sharpe_ratio=result["sharpe_ratio"],
            max_drawdown=result["max_drawdown"],
            win_rate=result["win_rate"],
            total_trades=result["total_trades"],
            trade_stats=result.get("trade_stats") or {},
            monte_carlo=result.get("monte_carlo"),
            distribution=result.get("distribution"),
            sharpe_confidence=result.get("sharpe_confidence"),
            drawdown_readings=result.get("drawdown_readings"),
            risk_adjusted_readings=result.get("risk_adjusted_readings"),
            period_extremes=result.get("period_extremes"),
            omega_curve=result.get("omega_curve"),
            rolling_windows=result.get("rolling_windows"),
            benchmark_rolling_windows=result.get("benchmark_rolling_windows"),
            win_periods=result.get("win_periods"),
            benchmark=result.get("benchmark"),
            benchmark_equity=result.get("benchmark_equity"),
            equity=result["equity"],
            null_benchmark=result.get("null_benchmark"),
            drawdown_episodes=result.get("drawdown_episodes") or [],
            trades=result.get("trades_list") or [],
            execution_time=execution_time,
        )

    except ValueError as e:
        # Semantic engine rejection (unknown strategy param, no data for the
        # window, ...) — a client error, same mapping as the /v2 routes.
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        logger.error(f"Backtest failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


BACKTEST_STRATEGY_NAMES_ZH = {
    "sma_crossover": "简单均线交叉",
    "rsi_strategy": "RSI 超买超卖",
    "macd_strategy": "MACD 信号线交叉",
    "buy_and_hold": "买入持有基准",
    "technical_score": "技术面得分回放",
}

BACKTEST_STRATEGY_DESCRIPTIONS_ZH = {
    "sma_crossover": "简单均线交叉:快慢两条均线交叉时买卖",
    "rsi_strategy": "RSI 超买超卖:进入超买区卖出、超卖区买入",
    "macd_strategy": "MACD 信号线交叉:MACD 线与信号线交叉时买卖",
    "buy_and_hold": "买入持有基准:期初买入后一直持有的对照",
    "technical_score": (
        "技术面得分回放:按决策层的技术面得分复算"
        "(趋势、RSI、MACD、布林带、成交量,沿用线上的固定窗口);"
        "只回放技术面一项,约占综合权重的三成"
    ),
}


@router.get("/strategies")
async def list_strategies():
    """List available backtesting strategies.

    Each strategy is named in Chinese beside its English name.

    Returns:
        List of available strategies
    """
    strategies = [
        {
            "name": "sma_crossover",
            "description": "Simple Moving Average Crossover",
            "parameters": {
                "sma_short": "Short SMA period (default: 20)",
                "sma_long": "Long SMA period (default: 50)",
            },
        },
        {
            "name": "rsi_strategy",
            "description": "RSI Overbought/Oversold",
            "parameters": {
                "rsi_period": "RSI period (default: 14)",
                "rsi_overbought": "Overbought threshold (default: 70)",
                "rsi_oversold": "Oversold threshold (default: 30)",
            },
        },
        {
            "name": "macd_strategy",
            "description": "MACD Signal Line Crossover",
            "parameters": {
                "fast_period": "Fast EMA period (default: 12)",
                "slow_period": "Slow EMA period (default: 26)",
                "signal_period": "Signal line period (default: 9)",
            },
        },
        {
            "name": "buy_and_hold",
            "description": "Buy and Hold Benchmark",
            "parameters": {},
        },
        {
            "name": "technical_score",
            "description": (
                "Replay of the decision layer's technical dimension score "
                "(trend/RSI/MACD/Bollinger/volume, fixed live windows) — "
                "backtests what the agent actually recommends on the "
                "technical dimension only (~30% of the composite weight)"
            ),
            "parameters": {
                "score_threshold": "Buy-ish score cutoff (default: 10, the live "
                "pipeline's moderate_buy floor)",
            },
        },
    ]
    return {
        "strategies": [
            {
                **strategy,
                "name_zh": BACKTEST_STRATEGY_NAMES_ZH[strategy["name"]],
                "description_zh": BACKTEST_STRATEGY_DESCRIPTIONS_ZH[strategy["name"]],
            }
            for strategy in strategies
        ]
    }


@router.get("/results/{backtest_id}")
async def get_backtest_result(backtest_id: str):
    """Get a specific backtest result by ID.

    Args:
        backtest_id: Backtest result ID

    Returns:
        Backtest result details
    """
    # In a real implementation, this would fetch from a database
    raise HTTPException(status_code=501, detail="Not implemented - results are not persisted")


# ---------------------------------------------------------------------------
# V2 endpoints: deterministic engine, full costs, walk-forward, manifest
# ---------------------------------------------------------------------------


class V2BacktestRequest(BaseModel):
    """Request for the V2 deterministic backtest engine."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(..., description="Stock symbol to backtest")
    strategy: Literal[
        "sma_crossover", "rsi_strategy", "macd_strategy", "buy_and_hold", "technical_score"
    ] = Field(..., description="Strategy name")
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    initial_cash: float = Field(default=10000.0, ge=1000)
    market: Literal["us", "cn"] = Field(
        default="us",
        description="Cost preset: 'us' (commission+slippage) or 'cn' (+stamp tax, min fee)",
    )
    strategy_params: dict[str, float | int] = Field(
        default_factory=dict, description="Only the selected strategy's parameters"
    )
    benchmark_symbol: str | None = Field(
        default=None, description="Optional benchmark for the excess-return metric (e.g. '^GSPC')"
    )
    null_iterations: int = Field(
        default=300,
        ge=0,
        le=10_000,
        description="Random-entry Monte Carlo draws for the signal-or-noise benchmark "
        "(/v2/run only; 0 disables)",
    )

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        if not validate_stock_symbol(value):
            raise ValueError(f"Invalid stock symbol: {value}")
        return value.upper()

    @field_validator("benchmark_symbol")
    @classmethod
    def _validate_benchmark(cls, value: str | None) -> str | None:
        return _clean_benchmark_symbol(value)

    @model_validator(mode="after")
    def _dates_in_order(self) -> "V2BacktestRequest":
        start, end = datetime.strptime(self.start_date, "%Y-%m-%d"), datetime.strptime(
            self.end_date, "%Y-%m-%d"
        )
        if end <= start:
            raise ValueError("End date must be after start date")
        return self


class WalkForwardRequest(V2BacktestRequest):
    """Request for a rolling walk-forward experiment."""

    param_grid: dict[str, list[float | int]] = Field(
        ..., description="Parameter name -> candidate values (cartesian product is tested)"
    )
    train_bars: int = Field(..., ge=50, description="Training window size in bars")
    test_bars: int = Field(..., ge=10, description="Test window size in bars")
    selection_metric: Literal["sharpe", "cagr"] = Field(
        default="sharpe", description="Metric maximized on the train segment"
    )


@router.post("/v2/run", dependencies=[Depends(rate_limit("backtest"))])
async def run_backtest_v2(request: V2BacktestRequest) -> dict:
    """V2 backtest: fills at the next bar's open with full costs, benchmark
    comparison, the complete metric suite and a reproducibility manifest."""
    from time import time

    start_time = time()
    try:
        service = BacktestService()
        result = await service.run_backtest_v2(
            symbol=request.symbol,
            strategy=request.strategy,
            start_date=request.start_date,
            end_date=request.end_date,
            initial_cash=request.initial_cash,
            market=request.market,
            strategy_params=request.strategy_params,
            benchmark_symbol=request.benchmark_symbol,
            null_iterations=request.null_iterations,
        )
        result["execution_time"] = round(time() - start_time, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"V2 backtest failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/v2/walkforward", dependencies=[Depends(rate_limit("backtest"))])
async def run_walk_forward(request: WalkForwardRequest) -> dict:
    """Rolling walk-forward: parameters chosen on train, scored on unseen test
    windows; reports every window (including losers) and configs tested."""
    from time import time

    start_time = time()
    try:
        service = BacktestService()
        result = await service.run_walk_forward(
            symbol=request.symbol,
            strategy=request.strategy,
            start_date=request.start_date,
            end_date=request.end_date,
            param_grid=request.param_grid,
            train_bars=request.train_bars,
            test_bars=request.test_bars,
            initial_cash=request.initial_cash,
            market=request.market,
            selection_metric=request.selection_metric,
        )
        result["execution_time"] = round(time() - start_time, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"Walk-forward failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


class CalibrateRequest(BaseModel):
    """Request for historical signal hit-rate calibration."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(..., description="Stock symbol to calibrate on")
    strategy: Literal[
        "sma_crossover", "rsi_strategy", "macd_strategy", "buy_and_hold", "technical_score"
    ] = Field(..., description="Strategy whose entry signals are calibrated")
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    horizons: list[int] = Field(
        default=[20, 60], description="Forward horizons in bars for hit measurement"
    )
    benchmark_symbol: str | None = Field(
        default=None, description="Hits are measured as excess over this benchmark"
    )
    strategy_params: dict[str, float | int] = Field(default_factory=dict)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        if not validate_stock_symbol(value):
            raise ValueError(f"Invalid stock symbol: {value}")
        return value.upper()

    @field_validator("benchmark_symbol")
    @classmethod
    def _validate_benchmark(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise ValueError(f"Invalid benchmark symbol: {value}")
        return cleaned

    @field_validator("start_date", "end_date")
    @classmethod
    def _validate_calendar_date(cls, value: str) -> str:
        """Reject strings that match the pattern but are not calendar dates."""
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Date must be a valid calendar date in YYYY-MM-DD format") from exc
        return value

    @model_validator(mode="after")
    def _dates_in_order(self) -> "CalibrateRequest":
        start, end = datetime.strptime(self.start_date, "%Y-%m-%d"), datetime.strptime(
            self.end_date, "%Y-%m-%d"
        )
        if end <= start:
            raise ValueError("End date must be after start date")
        return self

    @field_validator("horizons")
    @classmethod
    def _validate_horizons(cls, value: list[int]) -> list[int]:
        if not value or any(h <= 0 or h > 750 for h in value):
            raise ValueError("horizons must be within 1..750 bars")
        return value


@router.post("/v2/calibrate", dependencies=[Depends(rate_limit("backtest"))])
async def calibrate_signals(request: CalibrateRequest) -> dict:
    """Empirical hit rates of the strategy's entry signals per horizon, with
    Wilson lower bounds and per-year breakdowns — the grounding for any
    reported confidence."""
    from time import time

    start_time = time()
    try:
        service = BacktestService()
        result = await service.calibrate_signals(
            symbol=request.symbol,
            strategy=request.strategy,
            start_date=request.start_date,
            end_date=request.end_date,
            horizons=request.horizons,
            benchmark_symbol=request.benchmark_symbol,
            strategy_params=request.strategy_params,
        )
        result["execution_time"] = round(time() - start_time, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"Calibration failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e
