"""Application configuration management."""

from functools import lru_cache
from typing import Any, Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    @model_validator(mode="before")
    @classmethod
    def ignore_removed_redis_setting(cls, values: Any) -> Any:
        """Accept existing dotenv files after removing the unused Redis setting."""
        if isinstance(values, dict) and "redis_url" in values:
            return {key: value for key, value in values.items() if key != "redis_url"}
        return values

    # Database
    database_url: str = "postgresql://admin:password@localhost:5432/stockdb"

    # Checkpoint persistence: auto | sqlite | postgres | memory
    # auto = postgres when DATABASE_URL is explicitly set, else durable sqlite
    checkpoint_backend: str = "auto"
    checkpoint_db_path: str = "data/checkpoints.db"

    # API Keys
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    zhipuai_api_key: str | None = None
    tushare_token: str | None = None
    alpha_vantage_key: str | None = None
    finnhub_api_key: str | None = None

    # JWT
    jwt_secret: str = "change-this-secret-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration: int = 86400  # 24 hours

    # Application
    app_name: str = "Stock Analysis Multi-Agent System"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"
    # Print the value of local variables inside logged tracebacks (Loguru
    # "diagnose"). Off by default: a frame that holds an API key prints it.
    log_diagnose: bool = False

    # Agent Settings
    max_retries: int = 3
    timeout_per_agent: int = 300
    parallel_execution: bool = True

    # Decision layer: blend dimension weights toward measured IC once every
    # directional dimension clears the evidence gates (runs + dispersion).
    # False = the fixed 45/30/15 blend, always.
    ic_adaptive_weights_enabled: bool = True
    # Strict replay requires verified exchange sessions and adjusted prices.
    # Opt-in while the production provider contract is still incomplete.
    directional_replay_v2_enabled: bool = False
    directional_replay_source_use_confirmed: bool = False

    # Personal research records (Phase 1 onwards). "single" is an isolated
    # single-user local trial: personal writes are accepted under the server-set
    # workspace "local". "shared", the default, keeps personal writes closed and
    # personalized views hidden until identity and isolation are accepted.
    research_workspace_mode: Literal["single", "shared"] = "shared"
    research_check_enabled: bool = False
    research_check_interval_minutes: int = 15
    research_check_lease_minutes: int = 10
    research_check_batch_size: int = 50
    research_check_provider_concurrency: int = 2
    research_check_extra_retries: int = 2
    research_correction_watch_days: int = 30
    research_automation_announcement_enabled: bool = False
    research_automation_counter_enabled: bool = False
    research_automation_experiment_enabled: bool = False
    # Later phases register their personal-record settings below this block.

    # Daily watchlist auto-run (opt-in scheduler; off by default — behavior is
    # unchanged until explicitly enabled). One analysis workflow per calendar
    # day at DAILY_RUN_TIME (server local time) over the comma-separated
    # DAILY_RUN_SYMBOLS, persisted to analysis_history like a manual run so
    # IC replay / calibration gates accumulate evidence without hand-feeding.
    daily_run_enabled: bool = False
    # Cross-sector CN universe (茅台/招行/神华/恒瑞/海康/伊利): the scheduler
    # exists to feed the IC views, which need >= 3 scored symbols per run to
    # rank — and server-side US symbols sit behind Yahoo-429, where a dead
    # leg silently shrinks the cross-section. Pinned by test_default_universe_*.
    daily_run_symbols: str = "600519,600036,601088,600276,002415,600887"
    # 16:00 ≈ after the A-share close, with the overnight US session decided.
    daily_run_time: str = "16:00"

    # Paper-trading daily cycle (opt-in scheduler; off by default). One cycle per
    # calendar day at QUANT_PAPER_DAILY_TIME (server local time) that marks every
    # account carrying an enabled trading mandate and, on the mandate's rebalance
    # schedule, trades it toward a freshly computed signal.
    quant_paper_daily_enabled: bool = False
    quant_paper_daily_time: str = "16:00"
    # Bounded seconds to drain an in-flight scheduled paper cycle on app shutdown
    # before falling back to hard task cancellation.
    quant_paper_shutdown_timeout: float = 15.0

    # Persistent store (data/quant_market.db) for market reference data that is
    # slow to assemble and changes at most once a day: index membership, sector
    # maps and completed A-share bars. Off means every load fetches again; a
    # broken or unwritable store degrades the same way instead of failing a load.
    quant_market_store_enabled: bool = True

    # Monitoring
    enable_metrics: bool = True
    metrics_port: int = 9090
    alert_success_rate_threshold: float = 0.95
    alert_health_score_threshold: float = 70.0
    alert_execution_time_threshold: float = 30.0

    # Circuit Breaker
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_recovery_timeout: int = 300  # 5 minutes

    # Provider back-off: a data leg pauses after repeated provider-level failures
    provider_backoff_enabled: bool = True
    provider_backoff_failure_threshold: int = 3
    provider_backoff_cooldown_seconds: int = 300  # 5 minutes
    provider_backoff_max_cooldown_seconds: int = 1800  # 30 minutes

    # CORS
    frontend_url: str = "http://localhost:3000"
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:8000",
    ]

    # LLM Settings
    primary_llm_model: str = "glm-5.3-flash"  # fast tier for analysis
    secondary_llm_model: str = "glm-5.3-flash"
    batch_llm_model: str = "glm-5.3-flash"
    llm_temperature: float = 0.3
    llm_max_tokens: int = 4096
    # HTTP request ceiling for every LLM client (pipeline, ReAct, judge). The
    # research enhancement budgets below must stay at/below this — the client
    # cuts first, making a larger wait_for budget decorative.
    llm_timeout: int = 90
    # Optional LLM narrative overlay on the pipeline report (bounded, degrades to None)
    report_llm_enabled: bool = False
    report_llm_timeout: float = 60.0
    # Research synthesis LLM enhancement budgets (narrator + analyst panel).
    # Measured glm-5.3-flash latency on the Tencent Cloud deploy (2026-09-25,
    # single-symbol degraded payload): narrator 33.6s, panel 36.6/41.6/47.0/>60s
    # — the old 20s/25s budgets timed out on EVERY production call, silently
    # disabling both enhancement layers. Narrator stays under panel (sequential
    # calls, one node); both stay at/below llm_timeout (the client ceiling —
    # a wait_for budget above it is decorative, the client cuts first) and far
    # below timeout_per_agent. Panel gets 90s because a 60s budget cut ~1/4 of
    # the 09-25 samples, so the client ceiling moved with it.
    narration_timeout_seconds: float = 45.0
    panel_timeout_seconds: float = 90.0
    # LLM semantic per-article news scoring (keyword scorer stays the floor)
    llm_sentiment_enabled: bool = False
    # Jensen's alpha risk-free rate (annualized, cash T-bill level; alpha only)
    risk_free_rate_annual: float = 0.04
    # Liquidity floors for the risk annotation: 20-day average daily traded
    # value below this flags exit-liquidity risk (per source currency).
    min_adv_usd: float = 2_000_000
    min_adv_cny: float = 20_000_000
    # Eval harness: LLM-as-judge opt-in (deterministic rubric is always on in tests)
    eval_llm_judge: bool = False

    # Data Sources
    akshare_enabled: bool = True
    yfinance_enabled: bool = True
    finnhub_enabled: bool = True
    cache_ttl: int = 300  # 5 minutes
    # CN options implied-signal layer (iteration 155): SSE official options
    # trio + QVIX, attached as a market-level annotation for CN runs — pure
    # label, no scoring path reads it.
    option_signals_enabled: bool = True
    # Analyst-consensus annotation layer, dispatched by market: iteration
    # 163 CN (THS annual EPS forecasts + Sina institute ratings for 6-digit
    # symbols) + iteration 167 US (Finnhub ratings-only). Attached under
    # financial_data[symbol]["consensus"] — pure annotation, no scoring
    # reads it.
    consensus_enabled: bool = True
    # Per-stock catalyst/event calendar (report-layer contract): US/HK ride
    # the yfinance ticker the financial leg already constructs (calendar/
    # dividends/splits); 6-digit CN symbols take the akshare seam (业绩预告/
    # 解禁/分红送配) plus the network-free statutory earnings window (年报&
    # 一季报 4-30 / 半年报 8-31 / 三季报 10-31). Attached under
    # financial_data[symbol]["event_calendar"] — pure annotation, no scoring
    # reads it.
    events_enabled: bool = True
    # Multi-period trend depth (audit gap #1): US/HK financial legs also
    # fetch the three quarterly statements under
    # financial_data[symbol]["statements_quarterly"] (same ticker, no new
    # session); CN keeps the FULL Sina indicator history under
    # financial_data[symbol]["indicators_history"] (YTD-cumulative rows —
    # same-period-prior-year comparison only). False = annual-only
    # statements and latest-row CN metrics, exactly the pre-trend behavior.
    trend_depth_enabled: bool = True
    # US quarterly trend fallback (East Money 单季报): the Tencent Cloud
    # deploy host is Yahoo-rate-limited on every endpoint (verified
    # 2026-09-25), so the yfinance quarterly frames behind
    # trend_depth_enabled are dark in production. akshare's
    # stock_financial_us_report_em serves pre-differenced discrete quarters
    # over the CN network the akshare CN legs already use, filling ONLY a
    # missing financial_data[symbol]["statements_quarterly"] — a live
    # yfinance result keeps precedence. False = yfinance-only.
    us_quarterly_em_enabled: bool = True

    # Agent Settings (ReAct)
    agent_max_iterations: int = 15
    agent_cost_limit: float = 0.50  # USD
    agent_reasoning_model: str = "glm-5.3-flash"
    # Per-tool-invocation wall clock in the ReAct loop (iteration 175). The
    # fetch HTTP ceilings are 15-20s and the LLM client 90s, but a tool whose
    # internal upstream call hangs never raises — the loop stalls forever and
    # holds an analysis-capacity slot (iteration 170). 0 disables the bound.
    react_tool_timeout: float = 120.0
    # Overall wall clock for one ReAct run (iteration 177). Iterations are
    # capped (agent_max_iterations) and every tool call bounded (above), but
    # the worst-case bounded run still holds an analysis-capacity slot for
    # tens of minutes. 0 disables the bound.
    react_run_timeout: float = 900.0
    # Overall wall clock for one pipeline run (iteration 178) — the pipeline
    # twin of react_run_timeout. Every node is bounded (timeout_per_agent),
    # but 8 nodes x per-node budget x retry attempts is still tens of
    # minutes holding a capacity slot; a legitimate run is ~162s. 0 disables.
    pipeline_run_timeout: float = 1800.0

    # Backtesting
    backtest_initial_cash: float = 10000.0
    backtest_commission: float = 0.001
    # CPU-bound engine runs execute on this dedicated bounded pool instead of
    # the API event loop (the default 300-draw null benchmark blocks the loop
    # for seconds per backtest); concurrent backtests queue rather than fan out.
    backtest_executor_workers: int = 2

    # Rate limiting (iteration 169): in-process sliding window per client key
    # fencing the expensive POSTs — every analyze spends ~162s of real
    # multi-agent LLM work, every backtest burns executor CPU. Analysis is
    # the LLM-heavy bucket; backtest is compute-only. GET endpoints
    # (health/history/monitoring/progress) stay unlimited.
    rate_limit_enabled: bool = True
    rate_limit_analysis_limit: int = 10
    rate_limit_analysis_window_seconds: int = 600
    rate_limit_backtest_limit: int = 30
    rate_limit_backtest_window_seconds: int = 600

    # Analysis capacity (iteration 170): global in-flight cap on analysis
    # workflows. The rate limiter bounds ONE client; this bounds the server
    # total — concurrent full pipelines (each ~162s of multi-agent LLM work)
    # stack unbounded otherwise. 0 disables the guard.
    max_concurrent_analyses: int = 2

    # Request size (iteration 174): cap on symbols per analyze request. The
    # rate limiter bounds requests per client and the capacity gate bounds
    # in-flight workflows, but neither bounds request SIZE — each symbol
    # multiplies fetches/analysis/LLM work, so one 500-symbol POST would
    # hold a capacity slot indefinitely. 0 disables the cap.
    max_symbols_per_request: int = 10


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Global settings instance
settings = get_settings()
