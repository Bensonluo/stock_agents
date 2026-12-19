# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A multi-agent stock analysis system with two execution paths over one set of deterministic engines: a LangGraph research pipeline (structured reports) and a ReAct agent (ad-hoc queries). Around them sit a signal-quality loop (rank IC over stored recommendations), a single-symbol backtester, and a separate multi-strategy quant research and paper-trading subsystem (`app/quant/`). Chinese stock symbols (6-digit codes like "600000") trigger an additional AkShare data agent alongside yfinance.

## Common Commands

```bash
# Backend (repo root; Poetry creates an in-project .venv)
poetry install
poetry run uvicorn app.main:app --reload        # API on :8000, docs at /docs
docker-compose up -d                            # full stack: app on http://localhost:3002/stock, API on :8001

# Backend tests (tests marked `network` are deselected by default)
poetry run pytest                                                  # all
poetry run pytest tests/unit/agents/test_data_agent.py             # one file
poetry run pytest tests/unit/test_env_example_sync.py::test_active_env_example_entries_are_real_settings_fields
poetry run pytest -m network tests/unit/tools/test_data_events.py  # the live-provider tests
poetry run pytest --cov=app tests/                                 # with coverage

# Backend lint / format
poetry run ruff check app tests
poetry run black app/
poetry run python test_system.py                 # quick validation (no pytest required)

# Frontend (every command runs from frontend/; Next.js 15, npm)
cd frontend
npm install
npm run dev                                      # http://localhost:3000/stock
npm test                                         # vitest run
npx vitest run src/lib/run-rules.test.ts         # one file
npx vitest run src/lib/run-rules.test.ts -t "reads the five fields"   # tests whose name matches
npx tsc --noEmit --incremental false             # type check
npm run lint                                     # eslint, zero warnings allowed
npm run build
```

Note: `mypy` is referenced in the old docs but is **not** in `pyproject.toml` dev dependencies. The local `.venv` runs Python 3.12 while `pyproject.toml` (`python = "^3.11"`) and ruff/black target 3.11, so keep code 3.11-compatible. Run `tsc` from `frontend/`: from the repo root, `npx tsc` resolves to npm's placeholder `tsc` package instead of the project's TypeScript.

## Architecture

### Two Execution Paths, One Set of Engines

Two front ends produce reports, and both delegate to the same deterministic code:

- **LangGraph pipeline** (`app/orchestration/`, `app/agents/`): the structured path behind `/api/analysis/*` (thread ids prefixed `workflow-`).
- **ReAct agent** (`app/react_agent/`): the ad-hoc path behind `/api/agent/*` (thread ids prefixed `react-`), a separate `StateGraph` of `agent_reason -> tool_execute -> observe -> reflect` nodes. Its tools are registered in `app/tools/`, and its results live in an in-memory dict in `app/api/routes/agent.py`.

The shared code both paths call:

- `app/analysis/` — the engines (technical, fundamental, risk, valuation, sentiment, regime, IC, sizing). A computed metric is a `MetricEvidence` (`app/domain/schemas/`) carrying unit, as-of time, source and formula; LLMs narrate and may not introduce numbers.
- `app/research/` — research synthesis: Bull/Bear debate -> evidence auditor -> risk committee, deterministic, with optional evidence-bound LLM narration (`narrator.py`, `analysts.py`). It writes the `research_synthesis` state key.
- `app/services/report_service.py` — the single report-section builder both paths use (the pipeline's `report_agent.py` and the ReAct `generate_report` tool).
- `app/services/ic_service.py` + `app/analysis/ic.py` — the signal-quality loop: completed runs are replayed from SQLite history into rank IC / ICIR, calibration and top-k portfolio views (`/api/history/ic*`, `/api/history/portfolio`), and measured IC feeds the decision weights (`IC_ADAPTIVE_WEIGHTS_ENABLED`). The opt-in daily watchlist run (`app/services/daily_run.py`, `DAILY_RUN_*`) feeds it.

`tests/unit/tools/test_path_parity.py` holds the two paths to bit-identical outputs, so new analysis logic goes into a shared module, never into one path's agent or tool. The option-implied, analyst-consensus and fundamental-trend blocks are annotations: no score, weight, size or decision may read them (`OPTION_SIGNALS_ENABLED`, `CONSENSUS_ENABLED`, `TREND_DEPTH_ENABLED`).

### Two Backtest Subsystems

`app/backtest/` and `app/quant/backtest/` are different engines. `app/backtest/` is the single-symbol, signal-level one behind `/api/backtest/*` (reached through `app/services/backtest_service.py`): next-bar-open fills, a cost model, walk-forward parameter selection with the Deflated Sharpe Ratio, signal calibration, and a reproducibility manifest. `app/quant/` is the multi-asset, cross-sectional portfolio one behind `/api/quant/*`, described below. The walk-forward endpoints are distinct as well: `/api/backtest/v2/walkforward` walks a per-symbol parameter grid, `/api/quant/walkforward` walks purged strategy folds.

### Workflow Execution

The orchestrator (`app/orchestration/orchestrator.py`) builds a LangGraph `StateGraph` with two map-reduce fan-outs. Each agent is a graph node (node names carry an `_agent` suffix because they may not match state keys). The actual execution order is:

```
data_collection
  -> [technical_analysis | sentiment_analysis | fundamental_analysis]   # fan-out 1: one parallel superstep
  -> analysis_barrier                                                    # join: releases risk once every branch has settled
  -> risk_assessment
  -> [research_synthesis | decision_making]                              # fan-out 2: decision never reads the synthesis output
  -> synthesis_barrier                                                   # join: releases report once both branches completed
  -> report_generation                                                   # fan-in: reads decision and research_synthesis
```

Each node wraps the agent call with monitoring hooks, WebSocket broadcasts, and error handling. Nodes return **partial state updates** (only the keys they changed); shared channels accumulate through reducers (`errors`/`agent_outputs` append, `agent_status`/`retry_count` merge, `current_step` adds), which is what makes both parallel stages safe. Each barrier is a spin node that re-enters itself (a no-op self-loop) until its branches settle, so its downstream node runs exactly once: the analysis barrier counts a branch as settled when it completed, never started, or used up its retry budget, while the synthesis barrier requires both branches to be strictly `completed` and routes to `END` when one has died.

Routing keys off each agent's **last-attempt outcome** (`agent_status`) with `retry_count` as the budget — a transient failure that succeeds on retry continues the pipeline. Analysis agents that exhaust their retry budget **degrade gracefully** (risk still runs with the remaining inputs); pipeline-critical nodes (data, risk, synthesis, decision, report) route to the error handler. Set `parallel_execution=False` in the analyze request or initial state to force the sequential technical -> sentiment -> fundamental order and the serial synthesis -> decision chain.

### Agent Calling Pattern

The orchestrator calls agents differently depending on their type:
- **BaseAgent subclasses** (data, technical, fundamental): called via `agent.run(state)` which wraps `execute()` with circuit breaker, timeout, and monitoring.
- **StatelessAgent subclasses** (sentiment, risk, synthesis, decision, report): called via `agent.process(state)` directly in the orchestrator node, which then assigns the result to the corresponding state key.

This means StatelessAgents skip the circuit breaker/timeout/retry wrapper in `BaseAgent.run()` — those protections are handled at the orchestrator node level instead.

### State Management

`app/orchestration/state.py` defines `AgentState` (TypedDict). State is treated as immutable — always use helper functions (`update_state_immutable`, `set_agent_status`, `add_agent_output`, `add_error`) which create new dicts rather than mutating. The `agent_outputs` and `errors` fields use `Annotated[List[Dict], add]` for LangGraph's built-in list accumulation.

### NumPy Serialization

Analysis agents produce numpy types (np.float64, np.int64, np.ndarray) that aren't JSON-serializable. `to_serializable()` (`app/utils/serialization.py`) converts them to native Python types and a float that is not finite to `None`; the orchestrator applies it to all agent results before merging into state, and the `generate_report` tool applies it to the report it returns. Any new agent code that returns data for API responses must ensure numpy types are converted.

### ReAct Report Handoff

The ReAct agent's `tool_execute_node` hands the `generate_report` result to `observe_node` as a dict in the state's `report` channel, and `observe_node` reads it from there; the text in the tool message is only an observation for the model, and is parsed (JSON, then Python literal) only for a report that arrived as text. `app/api/routes/agent.py`'s `_enrich_overview` patches an answer only when the parsed payload carries a `sections` dict, so a markdown answer with JSON blocks is left as it is.

### LLM Integration

`app/api/dependencies.py` creates the LLM via `ChatOpenAI` with Zhipu AI's OpenAI-compatible endpoint (`https://open.bigmodel.cn/api/coding/paas/v4/`). Zhipu AI has priority; falls back to OpenAI if `ZHIPUAI_API_KEY` is not set, and returns `None` when neither key is configured. The orchestrator is a singleton created by `get_orchestrator()` on first use.

### Data Sources

- **yfinance** (`DataCollectionAgent`): US and international stocks
- **AkShare** (`AkShareDataAgent`): Chinese A-shares (triggered when symbols are 6-digit numbers)
- **V8-backed AkShare calls** (`stock_us_daily`, `stock_dividend_cninfo`) run inside `run_with_js_engine` (`app/tools/data/js_engine.py`): `py_mini_racer`'s single-threaded V8 aborts the whole process when two threads enter it at once, so one process-wide lock spans each call; `tests/unit/tools/test_js_engine_guard.py` fails when a V8-backed AkShare call is added without it
- All three data-source toggles are wired no-op gates (config-off records nothing in provider-health): `AKSHARE_ENABLED=false` gates every akshare collection leg (the CN agent, the CN event calendar, and the CN news feed); `FINNHUB_ENABLED=false` gates every finnhub network leg (single choke point `_finnhub_get`: quote/profile/metric, company news, the consensus recommendation seam, the paid-tier candle probe); `YFINANCE_ENABLED=false` gates every yfinance attempt (history chain first leg, snapshot provider, benchmark first leg, agent market/financial/news legs, backtest direct fetch) — each returns its native miss so the fallback chain serves, mirroring an outage
- A leg paused by the provider back-off (`app/tools/data/provider_backoff.py`) is skipped the same way: a skipped leg records nothing, except that a skipped East Money leg keeps its failed-call record with a distinct detail. The keyed providers answer to it too, one leg each (`alphavantage`, `finnhub`): every path asks the back-off where it starts with the default look and again at the choke point (`_alphavantage_get`, `_finnhub_get`) with `probe=False` — the entry may start the one probe a pause lets through, the choke point follows the pause and never takes it; a skipped keyed leg records nothing and the skip is counted on the leg. `tests/unit/tools/` holds its state-machine, module-level, wiring and entry-point tests; `test_backoff_entry_points.py` reads the source and fails when a function reaches a choke point without a registered, gated entry
- The tail of the history chain is gated too, one leg each: `tencent-hk-hist`, `eastmoney-hk-hist`, `akshare-hk-hist`, the Tencent A-share fallback `tencent-cn-hist`, `sina-us-hist`, `yahoo-api-hist` and `stooq-hist`. The Sina leg and the Tencent A-share leg report their own outcome to the back-off, because their maker is the one place the outcome is seen; their snapshot and benchmark callers ask the same leg before they call. The snapshot chain's `yahoo-api` provider answers to `yahoo-api-hist`, the leg that reads the same chart endpoint, and raises its failures for the chain to put on the leg (a swallowed failure would come back as `None` and read as an answer without the symbol, reopening a paused leg). The benchmark chain's Yahoo leg (`yfinance-benchmark`) asks it too, and the HK snapshot providers of `fetch_stock_data` are held by the history legs that reach the same endpoints (`tencent-hk`, `eastmoney-hk`), so a pause earned on either chain holds both. A connection-level error counts as a provider failure on every leg, the circuit-breaker convention: with the network down, failing fast on each leg is the wanted behavior and each leg reopens on its own probe. `tests/unit/tools/test_tail_leg_backoff.py` holds the wiring and a static check that each way in asks the leg it reaches

Finnhub ratings are bypassed when disabled, including its independent cache;
shared market/history cache entries retain their normal TTL.

### API Layer

FastAPI routes in `app/api/routes/`:
- `agent.py` — `/api/agent/analyze` (async background), `/api/agent/progress/{thread_id}`, `/api/agent/result/{thread_id}` — the ReAct path
- `health.py` — `/api/health`, `/api/health/ready`, `/api/health/live`
- `analysis.py` — `/api/analysis/analyze` (async background), `/api/analysis/analyze/sync` (waits for completion), `/api/analysis/workflow/{thread_id}`, `/api/analysis/result/{thread_id}`
- `backtest.py` — `/api/backtest/run` (legacy response shape), `/api/backtest/v2/run`, `/v2/walkforward`, `/v2/calibrate`, `/strategies`
- `history.py` — `/api/history/` — query past analysis records from SQLite, plus the signal-quality views (`/ic`, `/ic/decay`, `/ic/calibration`, `/ic/regime`, `/portfolio`)
- `monitor.py` — `/api/monitor/` — in-memory workflow state (separate from the monitoring module)
- `monitoring.py` — `/api/monitoring/` — agent health, metrics, circuit breakers
- `quant.py` — `/api/quant/*` — factor evaluation, multi-strategy backtests, purged walk-forward, paper OMS accounts/rebalance/kill-switch
- `quant_automation.py` — `/api/quant/oms/*` — trading mandates, live mark-to-market, corporate-action backfill, daily cycle trigger, status & audit history
- `websocket.py` — `/api/ws/monitoring` — real-time agent events via WebSocket

Workflow results are stored in an **in-memory dict** (`workflows` in `analysis.py`) and persisted to SQLite via `app/storage/database.py`. The in-memory status cache is lost on restart; completed history survives. ReAct results are held in memory the same way (`_results` / `_progress_states` in `agent.py`). The frontend follows a run by polling (`/api/monitor/workflow/{thread_id}` for the pipeline, `/api/agent/progress/{thread_id}` for ReAct); it has no WebSocket client.

Request guards: the expensive POSTs (analyze, agent analyze, backtest) carry a per-client sliding-window rate limit (`app/api/rate_limit.py`, `RATE_LIMIT_*`); every analyze request passes the symbols-per-request cap (`MAX_SYMBOLS_PER_REQUEST`), and the two background analyze endpoints also reserve a slot from a global cap on in-flight workflows (`app/api/analysis_capacity.py`, `MAX_CONCURRENT_ANALYSES`).

### Frontend (`frontend/`)

Next.js 15 App Router (React 19, Tailwind, Radix UI, Recharts), served under the `/stock` base path (`next.config.js`). Pages live in `src/app`: `/` (submit a request, history), `/result`, `/history`, `/monitoring`, `/backtest`, `/quant`. Components are grouped by feature under `src/components/<feature>/`.

- **Backend access**: `NEXT_PUBLIC_API_URL` (defaults to `http://localhost:8000`; `/stock-api` behind nginx in the Docker setup). `src/lib/utils.ts` holds the pipeline and ReAct calls, `src/lib/quant-api.ts` the quant client, and `src/lib/api-error.ts` turns a backend error detail into the message a form shows.
- **Wire types and readers**: `src/lib` mirrors the backend response models (`quant-paper-types.ts`, `quant-performance-types.ts`, `quant-universe-types.ts`, `monitoring-types.ts`) and reads each payload through a validating `read*` function (`lot-fit.ts`, `capital-fit.ts`, `blocked-orders.ts`, `run-rules.ts`, `provider-backoff.ts`). A reader returns `null` when a result states nothing, and a component renders its note when the reading is present. A page restates a run from its result, not from the form that requested it.
- **Shared form rules**: field bounds and parsing that must match the backend sit in `src/lib` (`parse.ts`, the field readers in `run-rules.ts`), so two forms refuse the same value in the same words.
- **Copy**: the UI is Chinese-first. User-visible copy avoids absolute-claim wording in Chinese and English (superlatives of the strongest / best / only / first / leading kind, e.g. `best`, `strongest`, `the only`) and any promised-return wording. Metric names, time words, stated quantity caps, technical terms and `{/* */}` JSX comments are fine. Keep absolute claims out of new code comments as well.
- **Tests**: vitest files sit next to the code (`src/**/*.test.{ts,tsx}`). The environment is `node` by default; a component test opts into jsdom with `// @vitest-environment jsdom` as its first line. `src/test/setup.ts` stubs the browser APIs Radix needs, and `src/test/form.ts` (`enterOutsideBounds`) enters a value outside a field's bounds, which jsdom otherwise keeps from submitting.

### Quant System (`app/quant/`)

Multi-strategy, multi-factor low-frequency quantitative research and paper-trading subsystem (exposed at `/api/quant/*` and Next.js `/quant`):
- **Data (`app/quant/data/`)**: immutable `MarketPanel` (`panel.py`) with zero-lookahead `next_open` forward returns, A-share board price limits, suspension masks, daily `market_caps`, and aligned PIT `fundamentals`; async universe loader (`loader.py`) with presets and opt-in `include_fundamentals`; CN PIT fundamentals & daily valuation parser/aligner (`fundamentals.py`: split-proof total-CNY TTM and `notice_date + lag_days` alignment) and resilient async fetcher (`fundamentals_fetcher.py`: Eastmoney `stock_financial_analysis_indicator_em` + `stock_value_em` with Baidu fallback and TTL/disk cache); an industry index that does not answer is asked once more after `SECTOR_RETRY_PAUSE` (the log of a failed download names at most `MAX_NAMED_KINDS` kinds of failure); when the Shenwan scheme answers too few of its industries to store a map and no copy is stored, the membership carries the download's shape as `sector_missing_reason` (how many industries answered, raised, came back empty) beside `sector_source: null`, and the membership note and the daily-cycle row state it through `readSectorMissingReason` when a result carries it; a bar audit (`bar_audit.py`): every A-share bar from the sixth of its history is held to its board's daily price limit (10 / 20 / 30 %, 0.5 points of tolerance) against the last close before it, and a bar outside that band, which is not a move the market made, is counted and named in `bar_audit` of the load metadata, served on backtest responses and, through `cycle_data_meta`, on the daily cycle's account reports where the row states it through `readBarAudit`; it states and repairs nothing, and a bonus small enough to stay inside the limit is not seen; latest close mark fetcher (`marks.py`); dual-source CNINFO + yfinance corporate-action fetcher (`corporate_actions.py`, CNINFO calls serialized through `run_with_js_engine` to avoid `py_mini_racer` V8 concurrent aborts).
- **Factors (`app/quant/factors/`)**: cross-sectional preprocessing (`preprocess.py`: winsorize → sector/risk neutralize → standardize; sectors with fewer than `min_group_size` members — default 2 — share one pooled reference group per date, and `sector_neutralization_summary` discloses the pooled share on research responses and strategy metadata), 22-factor low-frequency library (`library.py`: 11 price-volume factors + `fundamental.py`: 11 PIT value/quality/growth/size factors), Alphalens-style multi-horizon IC/quantile/redundancy evaluation (`evaluation.py`), and symmetric Löwdin orthogonalization + purged rolling ICIR combiner (`combiner.py`).
- **Portfolio (`app/quant/portfolio/`)**: Ledoit-Wolf / EWM PSD covariance (`covariance.py`), inverse-vol / convex Spinu Risk Parity / HRP / turnover-penalized MVO (`optimizer.py`), and volatility targeting, graded drawdown de-risking, a turnover deadband that holds only the resize of a name that is held and stays in the target (a name that enters or leaves it always trades, so the band never caps how many names a wide book holds), and exposure clamps (`risk_overlay.py`). `lot_fit.py` measures, at each rebalance a backtest executes, how much of the target whole lots keep out (a name whose target is worth less than one lot gets no shares and its weight stays in cash) and the equity at which 95 % of the target weight would have been affordable; the engine records it after the deadband and serves it as `lot_fit` on a backtest response, next to the count of rebalances whose target was all cash. `trade_rules.py` holds the order rules the paper planner and the backtest engine share, each written once: the share count a target weight asks for and the rounding of a count down to whole lots (with a relative tolerance of `LOT_TOLERANCE`, so that a position the turnover deadband keeps at the weight it holds keeps its lots instead of losing one to rounding), beside the planner's gross cap and minimum trade amount. The engine takes the desk's `min_trade_notional` and `cash_buffer_pct`; both are off by default, so a request that does not name them gets the run it had. A backtest request and a walk-forward request both take the two and `fit_target_to_capital`, and both take `turnover_deadband` (0.01 by default on a backtest request; 0 on a walk-forward request, so a walk-forward that does not name it gets the run it had): a walk-forward holds every fold's backtest to them under the cap its request names (`fit_max_weight`, the engine's own unless named) and states the five order-side fields as `rules` on its response, where a backtest states them in its manifest's `config`; the `/quant` page restates a run's rules from its result alone (`RunRulesNote`, read through `readRunRules` in `frontend/src/lib/run-rules.ts`; a result that states none shows no note), and both forms hold the three rule fields and check them through `readOrderRuleFields` (the backtest form starts at the backend's 0.01 deadband and sends it, the walk-forward form at 0). Both forms read the initial capital and the impact coefficient through `readInitialCash` and `readImpactCoeff` in the same file; the walk-forward form holds the two (it starts at the backend's 1,000,000 and 0.25 and sends them) and the fit cap (`readFitCap`: read and sent with the fit on, left out with the fit off, so the engine's own cap stands). Under them the buffer cuts the target down before the deadband, an order worth less than the minimum is recorded as a blocked row with reason `min_trade_notional` unless it closes a position, the manifest's `config` states the three rules, and the `lot_fit` reading also counts the target names whose whole lots are together worth less than the minimum (`below_min_names`, `below_min_weight`, two averages in the summary). `tests/unit/quant/test_paper_backtest_parity.py` hands the desk and the engine one rule set and holds them to the same orders. `capital_fit.py` fits a target to the equity before any order is drawn (`fit_target_to_capital`: off unless asked for on a backtest request or a walk-forward request, on unless turned off on a paper rebalance request and in a paper mandate; a mandate stored before the field existed reads as on, a stored `false` stays off): a name is kept only when its smallest holding — one lot, or under a minimum trade amount the least whole lots whose order, read as shares times price, is worth the minimum — fits under the cap (`fit_max_weight`, default `DEFAULT_MAX_WEIGHT` of 25 %; the backtest service and the paper paths pass `max_single_weight`) and the names kept so far, itself included, would each be affordable once scaled up; names are walked by weight per lot needed, the kept names are scaled up in their own proportions to the target's gross (cut at `max_gross`) under the cap, and a name that does not fit is passed over without stopping the walk — a heuristic of knapsack type, not an optimum. Both paths apply the rules in one order: cash buffer → fit → turnover deadband → lot-fit reading → orders. The reading is served as `capital_fit`: a per-run summary on a backtest response (`capital_fit_summary`) and one reading per rebalance on the paper desk (`capital_fit_block`; `null` when the rule did not run or there was nothing to fit). On a fitted run or rebalance the lot-fit reading counts no name below one lot, so the page shows one of the two notes.
- **Strategies (`app/quant/strategies/`)**: point-in-time `Strategy` protocol (`base.py`), cross-sectional multi-factor (with opt-in `require_fundamental_coverage` guard that refuses honestly to cash on missing fundamentals), with an opt-in `selection_buffer` (`select_with_buffer`, 0 by default so a run that does not name it gets the plain top-k: a name a sleeve holds stays while it ranks within `ceil(k * (1 + buffer))` and the places left go to the top names not held; the backtest request's `selection_buffer` reaches the cross-sectional sleeves through `build_strategy` / `build_allocator`, a sleeve reads its own last target through the allocator's `sleeve_held` and not the combined book, the signal's metadata states the buffer, the band and how many names the buffer kept, and a backtest response states the buffer and the sleeves it reached as `selection_buffer`, which the `/quant` page restates through `readSelectionBufferReadout`; a walk-forward candidate names one with the key suffix `cross_sectional@buffer=0.5` (`split_candidate_key`, a composite too; any other `@` suffix is refused, and the candidate list holds up to 16 keys for it), so the out-of-sample run can weigh the plain strategy against its buffered variants under the Deflated Sharpe Ratio, and the walk-forward form names the trials from a comma-separated buffer list of at most four values; paper paths do not take it yet), and computes its signal on the last `FACTOR_TAIL_BARS` bars only (`_factor_panel`; no registered factor reaches back further, and `tests/unit/quant/test_factor_tail.py` holds the last row of every factor and combiner to the whole history), with `compute_factors(last_bar_only=True)` preprocessing that bar alone unless a rolling combiner needs the score history and `limit_up_mask(last_bar=True)` reading the limit lock of that bar alone — a signal then costs the same per rebalance however long the slice, where before it grew with every bar CN PIT fundamental sleeves (`fundamental_value_quality`, `quality_value_momentum`), dual momentum, trend-gated mean reversion, defensive HRP/ERC, and `MultiStrategyAllocator` with bounded market-regime tilts and inactive-sleeve diagnostics (`allocator.py`).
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

### Deployment

`deploy/README.md` is the server runbook and `deploy/deploy.sh` / `deploy/install-nginx.sh` its scripts; the images come from `deployment/docker/Dockerfile` (backend) and `frontend/Dockerfile`. `scripts/smoke_data_chain.py` is the post-deploy data-chain probe and runs inside the production container. None of this is part of local verification: a deploy is a remote write and waits for the user to ask for it and approve the plan.

## Configuration

Environment variables loaded via `pydantic-settings` from `.env` (copy from `.env.example`). `.env.example` is the contract for the full list: `tests/unit/test_env_example_sync.py` fails when a `Settings` field has no entry there or an active entry names no field. Settings are strict: an unknown key in `.env` is a validation error at import (the removed `REDIS_URL` is tolerated by a validator). Key variables:
- `ZHIPUAI_API_KEY` — Primary LLM (GLM models via OpenAI-compatible API); `OPENAI_API_KEY` is the fallback
- `PRIMARY_LLM_MODEL` — `glm-5.3-flash` (default)
- `CHECKPOINT_BACKEND`, `CHECKPOINT_DB_PATH` — LangGraph checkpoint saver. `auto` (default) uses PostgreSQL through `DATABASE_URL` when that variable is set in the environment and reachable, otherwise durable SQLite (`data/checkpoints.db`); `sqlite`, `postgres` and `memory` select one explicitly
- `LOG_LEVEL`, `LOG_DIAGNOSE` — Log level for every sink; `LOG_DIAGNOSE` turns Loguru's `diagnose` back on, which prints local variable values inside logged tracebacks (API keys included), so it is off by default and meant for local debugging only
- `MAX_RETRIES`, `TIMEOUT_PER_AGENT` — Resilience settings
- `REACT_TOOL_TIMEOUT`, `REACT_RUN_TIMEOUT`, `PIPELINE_RUN_TIMEOUT` — wall-clock bounds on a tool call and on a whole run; 0 disables
- `RATE_LIMIT_*`, `MAX_CONCURRENT_ANALYSES`, `MAX_SYMBOLS_PER_REQUEST` — request guards; 0 on the latter two disables
- `AKSHARE_ENABLED`, `YFINANCE_ENABLED`, `FINNHUB_ENABLED`, `PROVIDER_BACKOFF_*` — data-source gates and provider back-off (see Data Sources)
- `DAILY_RUN_ENABLED`, `DAILY_RUN_TIME`, `DAILY_RUN_SYMBOLS` — opt-in daily watchlist analysis run that feeds the IC evidence base
- `QUANT_PAPER_DAILY_ENABLED`, `QUANT_PAPER_DAILY_TIME`, `QUANT_PAPER_SHUTDOWN_TIMEOUT` — Opt-in paper-trading daily cycle scheduler and graceful drain timeout
- `QUANT_MARKET_STORE_ENABLED` — Persistent store (`data/quant_market.db`) for index membership, sector maps and completed A-share bars; a broken store is skipped, never a reason to fail a load

## Testing

Tests mirror `app/` structure under `tests/`:
- `tests/unit/` — unit tests per package
- `tests/integration/` — API and pipeline flows run through the real engines
- `tests/eval/` — report-quality regression gate against the deterministic rubric (`app/eval/rubric.py`); the LLM judge is off by default (`EVAL_LLM_JUDGE`)
- `tests/e2e/` — end-to-end tests (placeholder)
- `test_system.py` at root for quick validation without pytest
- Uses `pytest-asyncio` for async agent tests

What `pyproject.toml` pins down:
- Tests marked `network` call live providers and are deselected by default (`addopts = "-m 'not network'"`); run them on purpose with `-m network`.
- Async tests need an explicit `@pytest.mark.asyncio` (strict mode): without it the test fails with `async def functions are not natively supported`. `filterwarnings = ["error::pytest.PytestWarning"]` also turns a stale mark into an error: a sync test tagged asyncio fails as that test, an unknown marker fails at collection and stops the run.
- `tests/conftest.py` isolates process-wide state with autouse fixtures: the quant market store is redirected to a temp path for the session, and the provider back-off is reset around every test.
- Guards that read source instead of running it: `test_path_parity.py` (pipeline vs ReAct), `test_js_engine_guard.py` (V8-backed AkShare calls), `test_backoff_entry_points.py` (back-off gates), `test_env_example_sync.py` (settings vs `.env.example`), and `tests/unit/deploy/` (the rsync excludes of `deploy/deploy.sh` and the checks of the smoke script).

Verification is local: the commands in this file, run on the machine, are the evidence for a change. On the frontend that means `npm test`, `npx tsc --noEmit --incremental false` and `npm run lint`, then `npm run build`.

## Ruff & Black Config

Both configured for line-length 100, target Python 3.11. Ruff selects E, F, I, N, W, UP rules, ignores E501.

## Conventions

- Code comments, docstrings and commit messages are written in English; Chinese belongs in UI strings. Some older files still carry Chinese comments (`deploy/`, `docker-compose.yml`, `app/storage/database.py`, `tests/unit/deploy/`); do not take them as a pattern for new code.
- Commit messages follow `<type>: <description>` (optionally `<type>(<scope>): ...`) with types feat, fix, refactor, docs, test, chore, perf, ci.
