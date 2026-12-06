# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A multi-agent stock analysis system using LangGraph sequential workflow orchestration. Agents run in a fixed pipeline: data_collection -> technical_analysis -> sentiment_analysis -> fundamental_analysis -> risk_assessment -> decision_making -> report_generation. Chinese stock symbols (6-digit codes like "600000") trigger an additional AkShare data agent alongside yfinance.

## Common Commands

```bash
# Install dependencies
poetry install

# Run dev server
poetry run uvicorn app.main:app --reload

# Run all tests
poetry run pytest

# Run single test file
poetry run pytest tests/unit/agents/test_data_agent.py

# Run tests with coverage
poetry run pytest --cov=app tests/

# Quick validation (no pytest required)
poetry run python test_system.py

# Format
poetry run black app/

# Lint
poetry run ruff check app/
```

Note: `mypy` is referenced in the old docs but is **not** in `pyproject.toml` dev dependencies.

## Architecture

### Workflow Execution

The orchestrator (`app/orchestration/orchestrator.py`) builds a LangGraph `StateGraph` using the map-reduce fan-out pattern. Each agent is a graph node. The actual execution order is:

```
data_collection -> [technical_analysis, sentiment_analysis, fundamental_analysis]  # parallel superstep
                 -> risk_assessment -> research_synthesis -> decision_making -> report_generation
```

Each node wraps the agent call with monitoring hooks, WebSocket broadcasts, and error handling. Nodes return **partial state updates** (only the keys they changed); shared channels accumulate through reducers (`errors`/`agent_outputs` append, `agent_status`/`retry_count` merge, `current_step` adds), which is what makes the parallel stage safe.

Routing keys off each agent's **last-attempt outcome** (`agent_status`) with `retry_count` as the budget — a transient failure that succeeds on retry continues the pipeline. Analysis agents that exhaust their retry budget **degrade gracefully** (risk still runs with the remaining inputs); pipeline-critical nodes (data, risk, synthesis, decision, report) route to the error handler. Set `parallel_execution=False` in the analyze request or initial state to force the sequential technical -> sentiment -> fundamental order.

### Agent Calling Pattern

The orchestrator calls agents differently depending on their type:
- **BaseAgent subclasses** (data, technical, fundamental): called via `agent.run(state)` which wraps `execute()` with circuit breaker, timeout, and monitoring.
- **StatelessAgent subclasses** (sentiment, risk, decision, report): called via `agent.process(state)` directly in the orchestrator node, which then assigns the result to the corresponding state key.

This means StatelessAgents skip the circuit breaker/timeout/retry wrapper in `BaseAgent.run()` — those protections are handled at the orchestrator node level instead.

### State Management

`app/orchestration/state.py` defines `AgentState` (TypedDict). State is treated as immutable — always use helper functions (`update_state_immutable`, `set_agent_status`, `add_agent_output`, `add_error`) which create new dicts rather than mutating. The `agent_outputs` and `errors` fields use `Annotated[List[Dict], add]` for LangGraph's built-in list accumulation.

### NumPy Serialization

Analysis agents produce numpy types (np.float64, np.int64, np.ndarray) that aren't JSON-serializable. `to_serializable()` (`app/utils/serialization.py`) converts them to native Python types and a float that is not finite to `None`; the orchestrator applies it to all agent results before merging into state, and the `generate_report` tool applies it to the report it returns. Any new agent code that returns data for API responses must ensure numpy types are converted.

### ReAct Report Handoff

The ReAct agent's `tool_execute_node` hands the `generate_report` result to `observe_node` as a dict in the state's `report` channel, and `observe_node` reads it from there; the text in the tool message is only an observation for the model, and is parsed (JSON, then Python literal) only for a report that arrived as text. `app/api/routes/agent.py`'s `_enrich_overview` patches an answer only when the parsed payload carries a `sections` dict, so a markdown answer with JSON blocks is left as it is.

### LLM Integration

`app/api/dependencies.py` creates the LLM via `ChatOpenAI` with Zhipu AI's OpenAI-compatible endpoint (`https://open.bigmodel.cn/api/paas/v4/`). Zhipu AI has priority; falls back to OpenAI if `ZHIPUAI_API_KEY` is not set. The orchestrator is a singleton created by `get_orchestrator()` on first use.

### Data Sources

- **yfinance** (`DataCollectionAgent`): US and international stocks
- **AkShare** (`AkShareDataAgent`): Chinese A-shares (triggered when symbols are 6-digit numbers)
- **V8-backed AkShare calls** (`stock_us_daily`, `stock_dividend_cninfo`) run inside `run_with_js_engine` (`app/tools/data/js_engine.py`): `py_mini_racer`'s single-threaded V8 aborts the whole process when two threads enter it at once, so one process-wide lock spans each call; `tests/unit/tools/test_js_engine_guard.py` fails when a V8-backed AkShare call is added without it
- All three data-source toggles are wired no-op gates (config-off records nothing in provider-health): `AKSHARE_ENABLED=false` gates every akshare collection leg (the CN agent, the CN event calendar, and the CN news feed); `FINNHUB_ENABLED=false` gates every finnhub network leg (single choke point `_finnhub_get`: quote/profile/metric, company news, the consensus recommendation seam, the paid-tier candle probe); `YFINANCE_ENABLED=false` gates every yfinance attempt (history chain first leg, snapshot provider, benchmark first leg, agent market/financial/news legs, backtest direct fetch) — each returns its native miss so the fallback chain serves, mirroring an outage
- A leg paused by the provider back-off (`app/tools/data/provider_backoff.py`) is skipped the same way: a skipped yfinance leg records nothing, a skipped East Money leg keeps its failed-call record with a distinct detail. The keyed providers answer to it too, one leg each (`alphavantage`, `finnhub`): every path asks the back-off where it starts with the default look and again at the choke point (`_alphavantage_get`, `_finnhub_get`) with `probe=False` — the entry may start the one probe a pause lets through, the choke point follows the pause and never takes it; a skipped keyed leg records nothing and the skip is counted on the leg. `tests/unit/tools/` holds its state-machine, module-level, wiring and entry-point tests; `test_backoff_entry_points.py` reads the source and fails when a function reaches a choke point without a registered, gated entry

Finnhub ratings are bypassed when disabled, including its independent cache;
shared market/history cache entries retain their normal TTL.

### API Layer

FastAPI routes in `app/api/routes/`:
- `analysis.py` — `/api/analysis/analyze` (async background), `/api/analysis/analyze/sync` (waits for completion)
- `backtest.py` — `/api/backtest/run`
- `history.py` — `/api/history/` — query past analysis records from SQLite
- `monitor.py` — `/api/monitor/` — in-memory workflow state (separate from the monitoring module)
- `monitoring.py` — `/api/monitoring/` — agent health, metrics, circuit breakers
- `quant.py` — `/api/quant/*` — factor evaluation, multi-strategy backtests, purged walk-forward, paper OMS accounts/rebalance/kill-switch
- `quant_automation.py` — `/api/quant/oms/*` — trading mandates, live mark-to-market, corporate-action backfill, daily cycle trigger, status & audit history
- `websocket.py` — `/api/ws/monitoring` — real-time agent events via WebSocket

Workflow results are stored in an **in-memory dict** (`workflows` in `analysis.py`) and persisted to SQLite via `app/storage/database.py`. The in-memory status cache is lost on restart; completed history survives.

### Quant System (`app/quant/`)

Multi-strategy, multi-factor low-frequency quantitative research and paper-trading subsystem (exposed at `/api/quant/*` and Next.js `/quant`):
- **Data (`app/quant/data/`)**: immutable `MarketPanel` (`panel.py`) with zero-lookahead `next_open` forward returns, A-share board price limits, suspension masks, daily `market_caps`, and aligned PIT `fundamentals`; async universe loader (`loader.py`) with presets and opt-in `include_fundamentals`; CN PIT fundamentals & daily valuation parser/aligner (`fundamentals.py`: split-proof total-CNY TTM and `notice_date + lag_days` alignment) and resilient async fetcher (`fundamentals_fetcher.py`: Eastmoney `stock_financial_analysis_indicator_em` + `stock_value_em` with Baidu fallback and TTL/disk cache); latest close mark fetcher (`marks.py`); dual-source CNINFO + yfinance corporate-action fetcher (`corporate_actions.py`, CNINFO calls serialized through `run_with_js_engine` to avoid `py_mini_racer` V8 concurrent aborts).
- **Factors (`app/quant/factors/`)**: cross-sectional preprocessing (`preprocess.py`: winsorize → sector/risk neutralize → standardize; sectors with fewer than `min_group_size` members — default 2 — share one pooled reference group per date, and `sector_neutralization_summary` discloses the pooled share on research responses and strategy metadata), 22-factor low-frequency library (`library.py`: 11 price-volume factors + `fundamental.py`: 11 PIT value/quality/growth/size factors), Alphalens-style multi-horizon IC/quantile/redundancy evaluation (`evaluation.py`), and symmetric Löwdin orthogonalization + purged rolling ICIR combiner (`combiner.py`).
- **Portfolio (`app/quant/portfolio/`)**: Ledoit-Wolf / EWM PSD covariance (`covariance.py`), inverse-vol / convex Spinu Risk Parity / HRP / turnover-penalized MVO (`optimizer.py`), and volatility targeting, graded drawdown de-risking, a turnover deadband that holds only the resize of a name that is held and stays in the target (a name that enters or leaves it always trades, so the band never caps how many names a wide book holds), and exposure clamps (`risk_overlay.py`). `lot_fit.py` measures, at each rebalance a backtest executes, how much of the target whole lots keep out (a name whose target is worth less than one lot gets no shares and its weight stays in cash) and the equity at which 95 % of the target weight would have been affordable; the engine records it after the deadband and serves it as `lot_fit` on a backtest response, next to the count of rebalances whose target was all cash. `trade_rules.py` holds the order rules the paper planner and the backtest engine share, each written once: the share count a target weight asks for and the rounding of a count down to whole lots (with a relative tolerance of `LOT_TOLERANCE`, so that a position the turnover deadband keeps at the weight it holds keeps its lots instead of losing one to rounding), beside the planner's gross cap and minimum trade amount. The engine takes the desk's `min_trade_notional` and `cash_buffer_pct`; both are off by default, so a request that does not name them gets the run it had. A backtest request and a walk-forward request both take the two and `fit_target_to_capital`, and both take `turnover_deadband` (0.01 by default on a backtest request; 0 on a walk-forward request, so a walk-forward that does not name it gets the run it had): a walk-forward holds every fold's backtest to them under the engine's own fit cap and states the five order-side fields as `rules` on its response, where a backtest states them in its manifest's `config`; the `/quant` page restates a run's rules from its result alone (`RunRulesNote`, read through `readRunRules` in `frontend/src/lib/run-rules.ts`; a result that states none shows no note), and both forms hold the three rule fields and check them through `readOrderRuleFields` (the backtest form starts at the backend's 0.01 deadband and sends it, the walk-forward form at 0). Under them the buffer cuts the target down before the deadband, an order worth less than the minimum is recorded as a blocked row with reason `min_trade_notional` unless it closes a position, the manifest's `config` states the three rules, and the `lot_fit` reading also counts the target names whose whole lots are together worth less than the minimum (`below_min_names`, `below_min_weight`, two averages in the summary). `tests/unit/quant/test_paper_backtest_parity.py` hands the desk and the engine one rule set and holds them to the same orders. `capital_fit.py` fits a target to the equity before any order is drawn (`fit_target_to_capital`: off unless asked for on a backtest request or a walk-forward request, on unless turned off on a paper rebalance request and in a paper mandate; a mandate stored before the field existed reads as on, a stored `false` stays off): a name is kept only when its smallest holding — one lot, or under a minimum trade amount the least whole lots whose order, read as shares times price, is worth the minimum — fits under the cap (`fit_max_weight`, default `DEFAULT_MAX_WEIGHT` of 25 %; the backtest service and the paper paths pass `max_single_weight`) and the names kept so far, itself included, would each be affordable once scaled up; names are walked by weight per lot needed, the kept names are scaled up in their own proportions to the target's gross (cut at `max_gross`) under the cap, and a name that does not fit is passed over without stopping the walk — a heuristic of knapsack type, not an optimum. Both paths apply the rules in one order: cash buffer → fit → turnover deadband → lot-fit reading → orders. The reading is served as `capital_fit`: a per-run summary on a backtest response (`capital_fit_summary`) and one reading per rebalance on the paper desk (`capital_fit_block`; `null` when the rule did not run or there was nothing to fit). On a fitted run or rebalance the lot-fit reading counts no name below one lot, so the page shows one of the two notes.
- **Strategies (`app/quant/strategies/`)**: point-in-time `Strategy` protocol (`base.py`), cross-sectional multi-factor (with opt-in `require_fundamental_coverage` guard that refuses honestly to cash on missing fundamentals), CN PIT fundamental sleeves (`fundamental_value_quality`, `quality_value_momentum`), dual momentum, trend-gated mean reversion, defensive HRP/ERC, and `MultiStrategyAllocator` with bounded market-regime tilts and inactive-sleeve diagnostics (`allocator.py`).
- **Backtest (`app/quant/backtest/`)**: multi-asset `t` close → `t+1` open execution simulator with CN 100-share lots, T+1 lock, limit-lock rejection, ADV participation cap, and square-root market impact (`engine.py`); cost & sleeve attribution (`attribution.py`); purged/embargoed walk-forward + deflated Sharpe ratio (`walkforward.py`, including `multi_fundamental_risk_parity`).
- **Paper Execution & Automation (`app/quant/execution/`)**: `RebalanceConfig` diffing (`rebalancer.py`; `plan_rebalance` returns the order slate with the lot-fit reading of the target it was planned from, taken after the cash buffer and the deadband — `RebalanceExecutionReport.lot_fit_reading()` serves it as `lot_fit` on the rebalance response and on the daily cycle's account report, `None` when nothing was measured), the orders the minimum trade amount held back (`RebalancePlan.blocked_orders`; `RebalanceExecutionReport.blocked_orders_reading()` serves them as `blocked_orders` on the rebalance response and the daily cycle's account report — the largest `MAX_LISTED_BLOCKED_ORDERS` by notional beside the total, `None` when the minimum held none back), a capital fit (`RebalanceConfig` takes `fit_target_to_capital` / `fit_max_weight`, `plan_rebalance` returns the fit in `RebalancePlan.capital_fit`, `RebalanceExecutionReport.capital_fit_reading()` serves it as `capital_fit` on the rebalance response and the daily cycle's account report, and `PaperMandate.fit_target_to_capital` is read by the daily cycle; the desk fits by default and the manual rebalance request carries the switch with the request's `max_single_weight` as the cap), 10-check pre-trade risk gate (`risk_gate.py`), pluggable `BrokerAdapter` / `PaperBroker` (`broker.py`), SQLite `QuantLedger` + `PaperOMS` (`ledger.py`; `ledger_migrations.py`, which holds the order/fill table definitions and moves an older ledger to account-scoped `(account_id, client_order_id)` keys in one lossless transaction; `mandate_store.py`, `corporate_actions.py`, `cycle_store.py`), live P&L/friction/benchmark performance attribution (`performance.py`), daily mark/corporate-action/rebalance cycle (`daily_cycle.py`, auto-requesting PIT fundamentals only for groups whose mandates need them; `cycle_data.py` keeps a compact form of the panel-load metadata in each account's `signal_meta.data_meta`, so the report can state what the day's data left out), and opt-in cooperative-shutdown daily scheduler (`daily_loop.py`).

### Monitoring & Resilience

- `app/monitoring/monitor.py` — `AgentMonitor` tracks agent execution metrics, health scores, and broadcasts WebSocket events
- `app/monitoring/broadcast.py` — `ConnectionManager` handles WebSocket connections and real-time event broadcasting
- `app/resilience/` — circuit breaker (`CLOSED/OPEN/HALF_OPEN`), exponential backoff with jitter, per-agent timeout
- `app/tools/data/provider_backoff.py` — provider back-off for the history chain's fetcher legs (`yfinance-hist`, `akshare-cn-hist`) and for the keyed choke points (`alphavantage`: Alpha Vantage carries its quota, rate-limit and error messages inside HTTP 200; `finnhub`: its HTTP 429 counts for the provider): three consecutive provider-level failures (rate-limit or connection-level exception classes matched by name, HTTP 429 / 5xx) pause a leg for 5 minutes, one probe is let through at the deadline, a failed probe doubles the pause up to 30 minutes — `provider_leg_open(name)` gates an attempt (`probe=False` is the look inside an attempt whose entry already asked), `note_provider_result` / `note_provider_failure` report how it ended, and bookkeeping that fails leaves the leg open. Served under `backoff` of `/api/monitoring/data-sources` and, per load, in the quant `data_meta.provider_backoff`; `PROVIDER_BACKOFF_*` settings, reset around every test
- `app/utils/logging.py` — the single logging entry point: `setup_logging()` adds the console and file sinks, routes stdlib `logging` records into Loguru through `InterceptHandler` (each attributed to the frame that logged it, so `name:function:line` names the application module or library that wrote the line; guarded by `tests/unit/utils/test_intercept_handler_caller.py`), and puts a redacting `logging.Filter` on the loggers that bring their own handlers (`uvicorn`, `uvicorn.error`, `uvicorn.access` — uvicorn configures them before the app is imported, so their access line and ASGI tracebacks never reach the intercept handler). Only this module talks to Loguru; the application uses `get_logger(__name__)`.
- `app/utils/log_redaction.py` — removes configured secrets (settings fields ending in `_key`/`_token`/`_secret`/`_password`, 8+ characters) from every record before a sink formats it: messages, tracebacks, stdlib records of loggers with their own handlers, and the provider-health details served by the monitoring API. Fail-closed: text that cannot be examined is withheld, never passed through.
- Global singletons accessed via `get_monitor()`, `get_circuit_breaker_registry()`, `get_retry_manager()`, `get_time_limiter()`

## Configuration

Environment variables loaded via `pydantic-settings` from `.env` (copy from `.env.example`). Key variables:
- `ZHIPUAI_API_KEY` — Primary LLM (GLM models via OpenAI-compatible API)
- `PRIMARY_LLM_MODEL` — `glm-5.3-flash` (default)
- `DATABASE_URL` — optional PostgreSQL connection for the checkpoint manager; the active LangGraph saver is currently memory-backed
- `REDIS_URL` — Redis for caching (configured but usage varies)
- `LOG_LEVEL`, `LOG_DIAGNOSE` — Log level for every sink; `LOG_DIAGNOSE` turns Loguru's `diagnose` back on, which prints local variable values inside logged tracebacks (API keys included), so it is off by default and meant for local debugging only
- `MAX_RETRIES`, `TIMEOUT_PER_AGENT` — Resilience settings
- `QUANT_PAPER_DAILY_ENABLED`, `QUANT_PAPER_DAILY_TIME`, `QUANT_PAPER_SHUTDOWN_TIMEOUT` — Opt-in paper-trading daily cycle scheduler and graceful drain timeout
- `QUANT_MARKET_STORE_ENABLED` — Persistent store (`data/quant_market.db`) for index membership, sector maps and completed A-share bars; a broken store is skipped, never a reason to fail a load

## Testing

Tests mirror `app/` structure under `tests/`:
- `tests/unit/` — unit tests for agents, orchestration, monitoring, resilience
- `tests/integration/` — integration tests
- `tests/e2e/` — end-to-end tests (placeholder)
- `test_system.py` at root for quick validation without pytest
- Uses `pytest-asyncio` for async agent tests

## Ruff & Black Config

Both configured for line-length 100, target Python 3.11. Ruff selects E, F, I, N, W, UP rules, ignores E501.
