import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { apiErrorMessage, fetchOrUnreachable, BACKEND_UNREACHABLE } from './api-error'
import type {
  AlertsResponse,
  CircuitBreakersResponse,
  DataSourceHealthResponse,
  EventsResponse,
  RetryStatsResponse,
  SystemHealth,
  TimeoutStatsResponse,
} from './monitoring-types'
import type { DrawdownEpisode } from './drawdown-episodes'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export const API = {
  base: API_BASE_URL,

  // Analysis endpoints
  analyze: async (data: AnalysisRequest) => {
    console.log('[API] Starting analyze request to:', `${API_BASE_URL}/api/analysis/analyze`)
    console.log('[API] Request data:', data)

    let response: Response
    try {
      response = await fetchOrUnreachable(`${API_BASE_URL}/api/analysis/analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      })
      console.log('[API] Response status:', response.status, response.statusText)
    } catch (fetchError) {
      console.error('[API] Fetch error:', fetchError)
      throw new Error(BACKEND_UNREACHABLE)
    }

    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Analysis request failed'))
    }

    const result = await response.json() as Promise<AnalysisResponse>
    console.log('[API] Success response:', result)
    return result
  },

  analyzeSync: async (data: AnalysisRequest) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/analysis/analyze/sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Sync analysis failed'))
    }
    return response.json() as Promise<AnalysisResultResponse>
  },

  getWorkflowStatus: async (threadId: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/analysis/workflow/${threadId}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get workflow status'))
    }
    return response.json() as Promise<WorkflowStatusResponse>
  },

  getAnalysisResult: async (threadId: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/analysis/result/${threadId}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get analysis result'))
    }
    return response.json()
  },

  // Backtest endpoints
  runBacktest: async (data: BacktestRequest) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/backtest/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Backtest failed'))
    }
    return response.json() as Promise<BacktestResponse>
  },

  getStrategies: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/backtest/strategies`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get strategies'))
    }
    return response.json() as Promise<StrategiesResponse>
  },

  runWalkForward: async (data: WalkForwardRequest) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/backtest/v2/walkforward`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Walk-forward failed'))
    }
    return response.json() as Promise<WalkForwardResponse>
  },

  calibrateSignals: async (data: CalibrateRequest) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/backtest/v2/calibrate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Calibration failed'))
    }
    return response.json() as Promise<CalibrateResponse>
  },

  // Decision-layer signal quality endpoints
  getDecisionIC: async (horizonBars = 20) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history/ic?horizon_bars=${horizonBars}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get decision IC'))
    }
    return response.json() as Promise<DecisionICResponse>
  },

  getDecisionICDecay: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history/ic/decay`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get IC decay'))
    }
    return response.json() as Promise<ICDecayResponse>
  },

  getRegimeConditionalIC: async (horizonBars = 20) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/history/ic/regime?horizon_bars=${horizonBars}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get regime-conditional IC'))
    }
    return response.json() as Promise<RegimeConditionalICResponse>
  },

  getConfidenceCalibration: async (horizonBars = 20) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/history/ic/calibration?horizon_bars=${horizonBars}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get confidence calibration'))
    }
    return response.json() as Promise<ConfidenceCalibrationResponse>
  },
  getConfidenceCalibrationGroups: async (horizonBars = 20) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/history/ic/calibration/groups?horizon_bars=${horizonBars}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get grouped calibration'))
    }
    return response.json() as Promise<ConfidenceCalibrationGroupsResponse>
  },

  getStrictDirectionReplay: async (horizonBars = 20) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/history/direction-v2?horizon_bars=${horizonBars}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to check strict replay'))
    }
    return response.json() as Promise<StrictDirectionReplayResponse>
  },

  getTopKPortfolio: async (horizonBars = 20, topK = 1) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/history/portfolio?horizon_bars=${horizonBars}&top_k=${topK}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get top-k portfolio'))
    }
    return response.json() as Promise<TopKPortfolioResponse>
  },

  // History endpoints —— SQLite 持久化的历次分析记录
  getHistory: async (page = 1, pageSize = 20, status = '') => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    })
    if (status) params.set('status', status)
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history?${params}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, '获取历史记录失败'))
    }
    return response.json() as Promise<HistoryListResponse>
  },

  searchHistory: async (keyword: string, limit = 20) => {
    const params = new URLSearchParams({ keyword, limit: String(limit) })
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history/search?${params}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, '搜索历史记录失败'))
    }
    return response.json() as Promise<HistorySearchResponse>
  },

  getHistoryStats: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history/stats`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, '获取历史统计失败'))
    }
    return response.json() as Promise<HistoryStatsResponse>
  },

  deleteHistory: async (threadId: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/history/${threadId}`, {
      method: 'DELETE',
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, '删除历史记录失败'))
    }
  },

  // Monitoring endpoints
  getHealth: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/health`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get health'))
    }
    return response.json() as Promise<SystemHealth>
  },

  getDataSourceHealth: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/data-sources`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get data source health'))
    }
    return response.json() as Promise<DataSourceHealthResponse>
  },

  getMetrics: async (agentName?: string) => {
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/monitoring/metrics${agentName ? `?agent_name=${agentName}` : ''}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get metrics'))
    }
    return response.json()
  },

  getCircuitBreakers: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/circuit-breakers`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get circuit breakers'))
    }
    return response.json() as Promise<CircuitBreakersResponse>
  },

  getEvents: async (agentName?: string, eventType?: string, limit = 100) => {
    const params = new URLSearchParams({ limit: limit.toString() })
    if (agentName) params.set('agent_name', agentName)
    if (eventType) params.set('event_type', eventType)
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/monitoring/events?${params.toString()}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get events'))
    }
    return response.json() as Promise<EventsResponse>
  },

  getAlerts: async (severity?: string, agentName?: string, activeOnly = true, limit = 50) => {
    const params = new URLSearchParams({
      active_only: activeOnly.toString(),
      limit: limit.toString(),
    })
    if (severity) params.set('severity', severity)
    if (agentName) params.set('agent_name', agentName)
    const response = await fetchOrUnreachable(
      `${API_BASE_URL}/api/monitoring/alerts?${params.toString()}`
    )
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get alerts'))
    }
    return response.json() as Promise<AlertsResponse>
  },

  getRetryStats: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/retry/stats`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get retry stats'))
    }
    return response.json() as Promise<RetryStatsResponse>
  },

  getTimeoutStats: async () => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/timeout/stats`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get timeout stats'))
    }
    return response.json() as Promise<TimeoutStatsResponse>
  },

  resetCircuitBreaker: async (name?: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/monitoring/circuit-breakers/reset`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(name ? { name } : {}),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to reset circuit breaker'))
    }
    return response.json()
  },

  // ReAct Agent endpoints
  reactAnalyze: async (data: ReactAnalyzeRequest) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/agent/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, '启动智能体分析失败'))
    }
    return response.json() as Promise<ReactAnalyzeResponse>
  },

  getReactProgress: async (threadId: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/agent/progress/${threadId}`)
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get progress'))
    }
    return response.json() as Promise<ReactProgressResponse>
  },

  getReactResult: async (threadId: string) => {
    const response = await fetchOrUnreachable(`${API_BASE_URL}/api/agent/result/${threadId}`)
    if (response.status === 202) {
      return { status: 'processing', answer: '', report: null, iterations: 0, tools_used: [], cost: 0 } as ReactResultResponse
    }
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Failed to get result'))
    }
    return response.json() as Promise<ReactResultResponse>
  },
}

// Type definitions
export interface AnalysisRequest {
  query: string
  symbols: string[]
  max_retries?: number
  timeout_per_agent?: number
  parallel_execution?: boolean
}

export interface AnalysisResponse {
  thread_id: string
  status: string
  message: string
  report_url?: string
}

export interface WorkflowStatusResponse {
  thread_id: string
  current_step: number
  current_agent: string | null
  agent_status: Record<string, string>
  has_errors: boolean
  is_complete: boolean
}

export interface AnalysisResultResponse {
  thread_id: string
  query: string
  symbols: string[]
  technical_analysis: any
  fundamental_analysis: any
  sentiment_analysis: any
  risk_assessment: any
  decisions: any
  report: any
  execution_time: number
  timestamp: string
}

export interface BacktestRequest {
  symbol: string
  strategy: 'sma_crossover' | 'rsi_strategy' | 'buy_and_hold' | 'macd_strategy' | 'technical_score'
  start_date: string
  end_date: string
  initial_cash?: number
  commission?: number
  sma_short?: number
  sma_long?: number
  rsi_period?: number
  rsi_overbought?: number
  rsi_oversold?: number
  fast_period?: number
  slow_period?: number
  signal_period?: number
  score_threshold?: number
  // Sent only when named; the run is then read against it.
  benchmark_symbol?: string
}

export interface NullBenchmark {
  method: string
  iterations: number
  seed: number
  segments: number
  matched_round_trips: number
  strategy_return: number
  null_return_mean: number
  null_return_std: number
  null_return_p05: number
  null_return_p50: number
  null_return_p95: number
  percentile: number
  p_value: number
}

export interface BacktestResponse {
  symbol: string
  strategy: string
  period: { start: string; end: string }
  initial_cash: number
  final_value: number
  total_return: number
  total_return_pct: number
  annual_return: number
  sharpe_ratio: number
  max_drawdown: number
  win_rate: number
  total_trades: number
  equity: Array<{ date: string; value: number }>
  null_benchmark?: NullBenchmark | null
  // The five deepest stretches under water; absent on a response written before it was stated.
  drawdown_episodes?: DrawdownEpisode[] | null
  // The distribution of the run's round trips; absent on a response written before it was stated.
  trade_stats?: Record<string, unknown> | null
  // The run's bar returns re-ordered into shuffled paths; absent on a response written before it was stated.
  monte_carlo?: Record<string, unknown> | null
  // The shape of the run's bar returns; absent as above.
  distribution?: Record<string, unknown> | null
  // How firmly the run's Sharpe ratio is read; absent on a response written before it was stated.
  sharpe_confidence?: Record<string, unknown> | null
  // The drawdown readings of the run; absent on a response written before it was stated.
  drawdown_readings?: Record<string, unknown> | null
  risk_adjusted_readings?: Record<string, unknown> | null
  // The best and the worst calendar period of the run and of its benchmark, and
  // how many of each length made money; null when the run carries no dates.
  period_extremes?: Record<string, unknown> | null
  /** The Omega ratio at each annual threshold, the run's and its benchmark's. */
  omega_curve?: { run?: unknown; benchmark?: unknown } | null
  /** How many rolling quarter- and year-length windows made money, and their extremes. */
  rolling_windows?: Record<string, unknown> | null
  /** The benchmark's own rolling-window readings; absent when no benchmark was named. */
  benchmark_rolling_windows?: Record<string, unknown> | null
  win_periods?: Record<string, unknown> | null
  // The run against the benchmark the request named; null when it named none.
  benchmark?: Record<string, unknown> | null
  // The benchmark's path on the run's dates; null when no benchmark was named or it had no data.
  benchmark_equity?: Array<{ date: string; value: number }> | null
  // The run's fills in order (action, date, price, cost; a sell also states pnl).
  trades?: Array<Record<string, unknown>>
  execution_time: number
}

export interface DeflatedSharpe {
  status: string
  dsr: number
  sharpe_annualized: number
  sr0_annualized: number
  n_trials: number
  trial_sharpe_std_annualized: number
  oos_bars: number
  skew: number
  kurtosis: number
}

export interface WalkForwardWindow {
  test_start: string
  test_end: string
  chosen_params: Record<string, number>
  /** Pardo's plateau test on the fold's train scores; null when the grid holds no neighbour */
  plateau_share?: number | null
  train_score: number | null
  train_results: Array<{
    params: Record<string, number>
    score: number | null
    sharpe: number | null
  }>
  test_metrics: Record<string, number | null>
  test_return: number | null
}

export interface WalkForwardAggregate {
  windows_run: number
  oos_return_mean: number | null
  oos_sharpe_mean: number | null
  losing_windows: number
  worst_window: { test_start: string; test_end: string; test_return: number } | null
  param_stability: number | null
  /** Mean of the folds' plateau shares; null when no fold states one */
  plateau_mean?: number | null
  /** The band each fold's plateau share was read against, as a share of the grid's score range */
  plateau_band?: number | null
  deflated_sharpe: DeflatedSharpe | null
  error?: string
}

export interface WalkForwardRequest {
  symbol: string
  strategy: 'sma_crossover' | 'rsi_strategy' | 'macd_strategy' | 'technical_score'
  start_date: string
  end_date: string
  param_grid: Record<string, number[]>
  train_bars: number
  test_bars: number
  initial_cash?: number
  market?: 'us' | 'cn'
  selection_metric?: 'sharpe' | 'cagr'
}

export interface WalkForwardResponse {
  windows: WalkForwardWindow[]
  aggregate: WalkForwardAggregate
  configs_tested: number
  manifest?: Record<string, unknown>
  execution_time?: number
}

export interface CalibrationHorizon {
  events: number
  hit_rate: number | null
  wilson_lower: number | null
  avg_forward_return?: number
  by_year: Record<string, { events: number; hit_rate: number }>
}

export interface CalibrateRequest {
  symbol: string
  strategy: 'sma_crossover' | 'rsi_strategy' | 'macd_strategy' | 'technical_score'
  start_date: string
  end_date: string
  horizons?: number[]
  benchmark_symbol?: string | null
  strategy_params?: Record<string, number>
}

export interface CalibrateResponse {
  strategy: string
  params: Record<string, number>
  entries_total: number
  by_horizon: Record<string, CalibrationHorizon>
  manifest?: Record<string, unknown>
  execution_time?: number
}

export interface StrategiesResponse {
  strategies: Array<{
    name: string
    description: string
    description_zh?: string
    parameters: Record<string, string>
  }>
}

export interface DimensionSummary {
  runs: number
  ic_mean: number
  ic_std: number | null
  icir: number | null
  t_stat: number | null
  // Newey-West HAC t: prices the autocorrelation overlapping forward
  // windows introduce; null when not estimable (or absent pre-correction).
  t_stat_nw?: number | null
  ic_positive_rate: number
}

export interface DecisionICResponse {
  method: string
  horizon_bars: number
  records_examined: number
  runs_evaluated: number
  runs_pending_maturity: number
  runs_skipped: number
  // Emitted unconditionally by _bucket_payload (ok and insufficient alike) —
  // same-replay dedup transparency the calib/topk sections already render.
  runs_duplicate: number
  per_run: Array<{
    thread_id: string
    date: string
    symbols: number
    ic: number
    regime_trend?: string | null
  }>
  dimensions?: Record<string, DimensionSummary | null>
  caveat: string
  status: 'ok' | 'insufficient_history'
  runs?: number
  ic_mean?: number
  ic_std?: number | null
  icir?: number | null
  t_stat?: number | null
  t_stat_nw?: number | null
  ic_positive_rate?: number
  execution_time?: number
}

export interface ICDecayPoint extends Omit<DecisionICResponse, 'dimensions'> {}

export interface ICDecayResponse {
  method: string
  horizons: ICDecayPoint[]
  status: 'ok' | 'insufficient_history'
  caveat: string
  execution_time?: number
}

export interface RegimeBinSummary {
  runs: number
  ic_mean?: number
  ic_std?: number | null
  icir?: number | null
  t_stat?: number | null
  t_stat_nw?: number | null
  ic_positive_rate?: number
  status: 'ok' | 'insufficient_history'
}

export interface RegimeConditionalICResponse {
  method: string
  horizon_bars: number
  records_examined: number
  runs_evaluated: number
  runs_pending_maturity: number
  runs_skipped: number
  runs_duplicate: number
  regimes: Record<'bull' | 'bear' | 'neutral' | 'unknown', RegimeBinSummary>
  status: 'ok' | 'insufficient_history'
  caveat: string
  regime_caveat: string
  execution_time?: number
}

export interface ReliabilityBin {
  bin_low: number
  bin_high: number
  n: number
  avg_confidence: number
  empirical_rate: number
}

export interface ConfidenceCalibrationResponse {
  method: string
  horizon_bars: number
  records_examined: number
  runs_evaluated: number
  runs_pending_maturity: number
  runs_skipped: number
  runs_duplicate?: number
  caveat: string
  status: 'ok' | 'insufficient_history'
  predictions?: number
  base_rate?: number
  avg_confidence?: number
  brier_score?: number | null
  brier_skill_score?: number | null
  reliability?: ReliabilityBin[]
  execution_time?: number
  reconciliation?: {
    candidates: number
    counted: number
    pending_maturity: number
    excluded: number
    balanced: boolean
  }
  runs_reconciliation?: {
    records_examined: number
    evaluated: number
    pending: number
    skipped: number
    duplicate: number
    other_vintage: number
    balanced: boolean
  }
}

export interface ConfidenceCalibrationGroup extends ConfidenceCalibrationResponse {
  source: 'react' | 'pipeline' | 'daily' | 'unknown'
  formula_version: string | null
  formula_version_known: boolean
  runs_skipped_reasons: Record<string, number>
  claim_counts?: Record<string, number>
}

export interface ConfidenceCalibrationGroupsResponse {
  method: string
  horizon_bars: number
  records_examined: number
  groups: ConfidenceCalibrationGroup[]
  caveat: string
}

export interface StrictDirectionReplayResponse {
  status: 'disabled' | 'unavailable' | 'ok'
  reason: string | null
  horizon_bars: number
  records_examined?: number
  symbols_attempted?: number
  symbols_omitted_by_limit?: number
  counts: Record<string, number>
  rank_ic?: { value: number | null; reason: string }
  source_rejections?: Array<{ symbol: string; reason: string }>
  source_rejections_omitted?: number
  observations: Array<{
    symbol: string
    source: string | null
    formula_version: string | null
    strength: number | null
    action: string
    entry_date: string
    exit_date: string
    correct: boolean
  }>
}

export interface TopKPortfolioResponse {
  method: string
  top_k: number
  horizon_bars: number
  records_examined: number
  runs_evaluated: number
  runs_pending_maturity: number
  runs_skipped: number
  runs_duplicate: number
  runs_narrow: number
  caveat: string
  status: 'ok' | 'insufficient_history'
  excess_mean?: number
  excess_std?: number | null
  excess_t_stat?: number | null
  // Newey-West HAC t over the per-run excesses (null below 3 runs).
  excess_t_stat_nw?: number | null
  hit_rate?: number
  per_run: Array<{
    thread_id: string
    date: string
    symbols: number
    top_return: number
    baseline_return: number
    excess: number
    regime_trend?: string | null
  }>
  execution_time?: number
}

// The wire types of the monitoring endpoints moved to `./monitoring-types`; they are
// re-exported here so that the pages and hooks that import them from this module
// keep doing so.
export type {
  AlertsResponse,
  CircuitBreakerStats,
  CircuitBreakersResponse,
  DataSourceHealthResponse,
  EventsResponse,
  MonitorAlert,
  MonitorEvent,
  ProviderHealthStats,
  RetryStatsResponse,
  SystemHealth,
  TimeoutStatsResponse,
} from './monitoring-types'

// ---- 历史记录（SQLite 持久化）----

export interface HistoryListItem {
  can_delete?: boolean
  id: number
  thread_id: string
  symbols: string[]
  query: string
  status: string
  created_at: string
  updated_at: string
  execution_time: number
}

export interface HistoryListResponse {
  items: HistoryListItem[]
  total: number
  page: number
  page_size: number
  has_more: boolean
}

export interface HistorySearchResponse {
  items: HistoryListItem[]
  keyword: string
  count: number
}

export interface HistoryStatsResponse {
  total_analyses: number
  completed: number
  failed: number
  pending: number
  running: number
}

// ReAct Agent types
export interface ReactAnalyzeRequest {
  query: string
  symbols: string[]
  max_iterations?: number
}

export interface ReactAnalyzeResponse {
  thread_id: string
  status: string
}

export interface ReactProgressResponse {
  thread_id: string
  status: 'processing' | 'completed' | 'failed'
  iteration: number
  max_iterations: number
  tools_used: string[]
  tool_names_zh?: Record<string, string>
  /** What the run was asked for; absent on a backend that predates the two fields. */
  query?: string | null
  symbols?: string[]
  tool_call_history: Array<{
    tool: string
    args: Record<string, any>
    status: string
  }>
  current_step: string
  started_at: string | null
  completed_at: string | null
}

export interface ReactResultResponse {
  status?: string
  answer: string
  report: Record<string, any> | null
  iterations: number
  tools_used: string[]
  tool_names_zh?: Record<string, string>
  cost: number
  /** What was asked; absent for a run stored before the result carried it. */
  query?: string | null
  symbols?: string[] | null
}
