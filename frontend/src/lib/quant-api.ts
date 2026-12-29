import { apiErrorMessage, fetchOrUnreachable } from './api-error'
import type { CapitalFitReadout } from './capital-fit'
import type { DrawdownEpisode } from './drawdown-episodes'
import type { LotFitSummary } from './lot-fit'
import type { PaperPerformanceResponse } from './quant-performance-types'
import type { ProviderBackoffRow } from './provider-backoff'
import type { QuantIndexUniverseSpec, QuantMembershipMeta } from './quant-universe-types'
import type {
  ApplyCorporateActionsRequest,
  ApplyCorporateActionsResponse,
  LiveMarkResponse,
  OMSAccount,
  OMSAccountDetail,
  OMSNavSnapshot,
  OMSRebalanceRequest,
  OMSRebalanceResponse,
  PaperCycleHistoryResponse,
  PaperCycleResult,
  PaperCycleStatus,
  PaperCycleTriggerSource,
  PaperMandate,
  PaperMandateRequest,
} from './quant-paper-types'

export type {
  PaperBenchmarkComparison,
  PaperBenchmarkSource,
  PaperBenchmarkStatus,
  PaperExecutionActivity,
  PaperLedgerHistory,
  PaperLedgerTable,
  PaperPerformanceCurvePoint,
  PaperPerformanceResponse,
  PaperPnlBridge,
  PaperPortfolioMetrics,
  PaperSymbolAttribution,
  PaperSymbolAttributionItem,
} from './quant-performance-types'
export type { QuantIndexUniverseSpec, QuantMembershipMeta } from './quant-universe-types'
export type { LotFitLast, LotFitSummary } from './lot-fit'
export type { CapitalFitLast, CapitalFitReadout, CapitalFitSummary } from './capital-fit'
export type {
  AppliedCorporateActionSummary,
  ApplyCorporateActionsRequest,
  ApplyCorporateActionsResponse,
  CorporateActionType,
  LiveMarkResponse,
  MandateAllocationMethod,
  MandatePeriod,
  MandateRebalanceFreq,
  OMSAccount,
  OMSAccountDetail,
  OMSCorporateActionRecord,
  OMSFill,
  OMSNavSnapshot,
  OMSPosition,
  OMSRebalanceRequest,
  OMSRebalanceResponse,
  PaperCycleAccountReport,
  PaperCycleHistoryResponse,
  PaperCycleResult,
  PaperCycleRunRecord,
  PaperCycleStatus,
  PaperCycleStatusKind,
  PaperCycleTriggerSource,
  PaperMandate,
  PaperMandateRequest,
  PaperRebalanceTrigger,
} from './quant-paper-types'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

// Mirrors `UniverseSelection.symbols` (max_length=50) on the backend: every request
// model forbids unknown fields, so payloads must stay inside the published contract.
export const MAX_CUSTOM_SYMBOLS = 50

export interface QuantFactorSpec {
  // The key a request names the factor by.
  name: string
  // What the page shows, stated by the catalog; absent, the English `name` is shown.
  name_zh?: string
  family: string
  min_bars: number
  description: string
  description_zh?: string
  requires_fundamentals?: boolean
}

export interface QuantStrategySpec {
  id: string
  name: string
  // The name the page shows, stated by the catalog; absent, the English `name` is shown.
  name_zh?: string
  family: string
  description: string
  description_zh?: string
  requires_fundamentals?: boolean
}

/** Default to price-volume sleeves so non-CN universes work immediately; CN PIT sleeves opt in. */
export function defaultStrategyIds(strategies: ReadonlyArray<QuantStrategySpec>): string[] {
  const priceOnly = strategies.filter((s) => !s.requires_fundamentals).map((s) => s.id)
  return priceOnly.length > 0 ? priceOnly : strategies.map((s) => s.id)
}

export interface QuantUniverseSpec {
  id: string
  name: string
  // The name the page shows, stated by the catalog; absent, the English `name` is shown.
  name_zh?: string
  market: string
  description: string
  benchmark: string
  symbols: string[]
  sectors: Record<string, string>
}

export interface QuantCatalog {
  factors: QuantFactorSpec[]
  strategies: QuantStrategySpec[]
  allocation_methods: string[]
  universes: Record<string, QuantUniverseSpec>
  // Absent from a backend that predates index universes.
  index_universes?: Record<string, QuantIndexUniverseSpec>
}

export interface QuantFundamentalsMeta {
  enabled: boolean
  pit_lag_days: number
  loaded_symbols: string[]
  failed_symbols: string[]
  market_caps_symbols: string[]
  fields: string[]
  restated_records_count: number
  restatement_caveat: string
}

export interface QuantDataMeta {
  universe?: string | null
  market: string
  period?: string
  bars: number
  start?: string
  end?: string
  loaded_symbols: string[]
  failed_symbols: string[]
  benchmark?: string | null
  data_sha256?: string
  fundamentals?: QuantFundamentalsMeta | null
  // Present when the panel was loaded from an index universe.
  membership?: QuantMembershipMeta | null
  // Present when the provider back-off skipped attempts of a leg during the load, or
  // holds one when the load ends.
  provider_backoff?: Record<string, ProviderBackoffRow> | null
  unpriced_tail_bars?: { names: number; bars: number; last: string } | null
}

export interface FactorICSummary {
  runs: number
  ic_mean: number | null
  ic_std: number | null
  ic_positive_rate: number | null
  icir: number | null
  t_stat: number | null
  t_stat_nw?: number | null
}

export interface FactorHorizonMetrics {
  ic: FactorICSummary | null
  quantiles: {
    n_quantiles: number
    periods: number
    mean_returns: Record<string, number | null>
    long_short_mean: number | null
    long_short_t_stat: number | null
    monotonicity: number | null
  }
}

export interface FactorTearsheet {
  factor_name: string
  execution: string
  rebalance_freq: string | null
  evaluated_dates: number
  mean_coverage: number
  // The bars the factor needs before it has a value, and the bars the window held.
  min_bars?: number
  window_bars?: number
  turnover: {
    rank_autocorr_1d: number | null
    rank_autocorr_5d: number | null
    top_quantile_turnover_1d: number | null
  }
  horizons: Record<string, FactorHorizonMetrics>
}

export interface FactorEvalRequest {
  universe?: string
  symbols?: string[]
  period?: '6mo' | '1y' | '2y' | '5y'
  factors?: string[]
  horizons?: number[]
  n_quantiles?: number
  neutralize_sectors?: boolean
  rebalance_freq?: 'daily' | 'weekly' | 'biweekly' | 'monthly' | null
  include_fundamentals?: boolean | null
}

export interface SectorNeutralizationSummary {
  min_group_size: number
  symbol_count: number
  group_sizes: Record<string, number>
  pooled_symbol_count: number
  pooled_share: number
  pooled_symbols: string[]
}

export interface FactorEvalResponse {
  experiment_id?: string | null
  data_meta: QuantDataMeta
  tearsheets: Record<string, FactorTearsheet>
  correlation_matrix: Record<string, Record<string, number | null>>
  sector_neutralization?: SectorNeutralizationSummary | null
  // Present when the run read at least one IC t-statistic: its tests counted as one family.
  multiple_testing?: {
    alpha: number
    method: string
    factors: number
    tests: number
    p_threshold: number | null
    conventional_t: number
    hlz_t: number
    cleared: number
    pairs: number
    unread: number
    rows: {
      factor: string
      horizon: number
      t_stat_nw: number
      p_value: number
      p_adjusted: number
      significant: boolean
    }[]
  } | null
}

export interface QuantBacktestRequest {
  universe?: string
  symbols?: string[]
  period?: '6mo' | '1y' | '2y' | '5y'
  strategies: string[]
  allocation_method?: string
  rebalance_freq?: 'daily' | 'weekly' | 'biweekly' | 'monthly'
  regime_tilts?: boolean
  target_vol?: number | null
  initial_cash?: number
  impact_coeff?: number
  // The two order rules a paper account trades under. Left out, a backtest runs
  // without them: no minimum trade amount and no cash buffer.
  min_trade_notional?: number
  cash_buffer_pct?: number
  // A share of equity, 0 to 0.25. Left out, the backend holds a backtest to 0.01, which
  // is where the backtest form starts.
  turnover_deadband?: number
  soft_drawdown?: number | null
  hard_drawdown?: number | null
  max_single_weight?: number
  max_sector_weight?: number | null
  include_fundamentals?: boolean | null
  // Fit each target to the equity before any order is drawn: keep the names the equity
  // can hold in whole lots and scale them up to the target's weight. Off, the target
  // is planned as written, as every run was before the rule.
  fit_target_to_capital?: boolean
  // A share of the cut, 0 to 1: a name a cross-sectional sleeve holds stays while it
  // ranks within k * (1 + buffer). Left out, the selection is the plain top-k.
  selection_buffer?: number
  // Read the same run at the other three rebalance frequencies too. Left out, it is not read.
  rebalance_neighbours?: boolean
}

export interface EquityPoint {
  date: string
  equity: number
  cash: number
  return: number
  drawdown: number
  turnover: number
  benchmark?: number
}

export interface SleeveSummary {
  avg_weight: number
  annualized_return: number | null
  annualized_volatility: number | null
  sharpe: number | null
  cumulative_return_contribution: number | null
  // Written when the sleeve named no target at least once: how many rebalances, why,
  // and the first date it named one (null when it named none in the run).
  rebalances_without_signal?: number
  first_signal_date?: string | null
  inactive_reasons?: Record<string, number>
}

export interface QuantBacktestResponse {
  experiment_id?: string | null
  data_meta: QuantDataMeta
  equity_curve: EquityPoint[]
  metrics: Record<string, number | null>
  cost_attribution: {
    total_trades_sides: number
    total_traded_notional: number
    total_commission_and_tax: number
    total_slippage_cost: number
    total_impact_cost: number
    total_friction: number
    friction_bps_of_initial_equity: number
    avg_friction_bps_per_side: number
  }
  sleeve_attribution: {
    sleeves: Record<string, SleeveSummary>
    diversification_ratio: number | null
    portfolio_annualized_volatility: number | null
    correlation_matrix: Record<string, Record<string, number | null>>
  } | null
  sleeve_weights_history: Array<Record<string, string | number>>
  latest_weights: Record<string, number>
  // The target the run ends on (the schedule's last row, before the order rules): the
  // quantity a paper desk's live signal reads. Absent on a result from before it existed.
  latest_target?: Record<string, number>
  // The date of that row, and whether the run had a bar left to trade it on. A schedule's
  // last row is usually the panel's last bar, so this is most often false.
  latest_target_date?: string | null
  latest_target_executed?: boolean | null
  trades: Array<{
    date: string
    symbol: string
    action: string
    shares: number
    price: number
    gross_value: number
    commission_and_tax: number
    slippage_cost: number
    impact_cost: number
  }>
  trades_total: number
  blocked_orders: Array<Record<string, string | number>>
  blocked_orders_total: number
  manifest: Record<string, unknown>
  sector_neutralization?: SectorNeutralizationSummary | null
  // Read through `readSelectionBufferReadout` before it is shown: the wire shape is
  // checked there. Absent on a run made with the buffer off.
  selection_buffer?: unknown
  // Read through `readRebalanceNeighbours` before it is shown. Absent unless the request asked.
  rebalance_neighbours?: unknown
  // Read through `readLotFit` before it is shown: the wire shape is checked there.
  drawdown_episodes?: DrawdownEpisode[] | null
  lot_fit?: LotFitSummary | null
  // Read through `readCapitalFit` before it is shown: the wire shape is checked there.
  // Absent on a response written before the reading existed.
  capital_fit?: CapitalFitReadout | null
}

export interface WalkForwardRequest {
  universe?: string
  symbols?: string[]
  period?: '6mo' | '1y' | '2y' | '5y'
  candidates: string[]
  train_bars?: number
  test_bars?: number
  purge_bars?: number
  embargo_bars?: number
  expanding?: boolean
  rebalance_freq?: 'daily' | 'weekly' | 'biweekly' | 'monthly'
  include_fundamentals?: boolean | null
  // The cash a fold's backtest starts with, and the square-root impact coefficient it is
  // costed at. Left out, a walk-forward runs at 1,000,000 and 0.25.
  initial_cash?: number
  impact_coeff?: number
  // The three order rules a paper account trades under. Left out, a walk-forward runs
  // without them: no turnover deadband, no minimum trade amount and no cash buffer.
  turnover_deadband?: number
  min_trade_notional?: number
  cash_buffer_pct?: number
  // Fit each target to the equity before any order is drawn, as the backtest request does.
  fit_target_to_capital?: boolean
  // The most one kept name may hold under the fit. Left out, the engine's own cap of 0.25
  // stands. The walk-forward form sends it with the fit on; with the fit off the cap is
  // not in the run.
  fit_max_weight?: number
  // Also run every candidate out of sample in every fold and state the PBO.
  estimate_pbo?: boolean
  export_inputs?: boolean
}

export interface WalkForwardFold {
  fold: number
  train_start: string
  train_end: string
  test_start: string
  test_end: string
  purge_bars: number
  selected_candidate: string | null
  train_sharpe: number | null
  test_sharpe: number | null
  test_return: number | null
  candidate_train_sharpes?: Record<string, number | null>
  test_cash?: {
    rebalances: number
    book_cash_rebalances: number
    counts: Record<'missing_data' | 'active_cash' | 'untradable' | 'unknown', number>
    first_missing_data: { date: string; sleeve: string; reason: string | null } | null
    first_active_cash: { date: string; sleeve: string; reason: string | null } | null
    first_untradable: { date: string; sleeve: string; reason: string | null } | null
    first_unknown: { date: string; sleeve: string; reason: string | null } | null
    blocked_orders: {
      count: number
      by_reason: Record<string, number>
      first: { date: string; symbol: string; reason: string } | null
    }
    rows: Array<{ date: string; sleeve: string; target_gross: number; kind: string; reason: string | null; missing_factors: string[] }>
    rows_omitted: number
  } | null
  status?: 'ok' | 'no_eligible_candidate' | 'no_rankable_candidate'
  candidate_eligibility?: Record<string, {
    required_history: number
    first_scored_signal: string | null
    scoring_start: string
    status: string
    ranking?: 'rankable' | 'undefined_sharpe'
    checked_rebalances?: number
    invalid_count?: number
    factor_coverage?: {
      basis: string
      factors_total: number
      factors_omitted: number
      rows: Array<{
        strategy: string
        factor: string
        observations: number
        zero_denominator_observations: number
        min_ratio: number | null
        min_date: string | null
        min_valid: number | null
        min_eligible: number | null
      }>
    }
    first_invalid?: {
      date: string
      strategy: string
      status: string
      missing_factors: string[]
    }
  }>
}

export interface DeflatedSharpeResult {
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

// The order-side rules a walk-forward was held to. A backtest states the same five in
// its manifest's `config`; both are read through `readRunRules` before they are shown.
export interface WalkForwardRules {
  turnover_deadband: number
  min_trade_notional: number
  cash_buffer_pct: number
  fit_target_to_capital: boolean
  fit_max_weight: number
}

export interface WalkForwardReproducibility {
  status: 'not_reproducible' | 'rerunnable_from_archive' | 'unavailable'
  reason: string | null
  full_reproduction: boolean
  panel_rerun: boolean
  not_retained: string[]
  code: { version: string | null; dirty: boolean | null; source: string | null; reason: string | null }
  dependencies: { python: string; lock_sha256: string | null; packages: Record<string, string | null>; missing_reasons: Record<string, string> }
  retained: { panel: boolean; constituents: { as_of: string | null; source: string | null } | null; calendar: { basis: string; provider: string | null; version: string | null; complete: boolean } | null; corporate_actions: { retained: boolean; reason: string }; adjustment: { method: string } }
}

export interface WalkForwardInputSnapshot {
  schema_version: string
  panel_fingerprint: string
  panel_fingerprint_version: string
  market: string
  symbols: string[]
  start: string
  end: string
  bars: number
  close_coverage?: {
    denominator: string
    panel_dates: number
    symbols_total: number
    symbols_returned: number
    symbols_omitted: number
    ranking: string
    rows: Array<{
      symbol: string
      panel_dates: number
      valid_closes: number
      missing_or_nonfinite_closes: number
      nonpositive_closes: number
      first_valid_close_date: string | null
      last_valid_close_date: string | null
    }>
    caveat: string
  }
  field_coverage?: {
    denominator: string
    panel_dates: number
    symbols: number
    fields: Array<{ field: string; status: 'available' | 'not_provided'; rule?: string; invalid_cells: number | null }>
    invalid_cells: number
    events_returned: number
    events_omitted: number
    event_order: string
    events: Array<{ field: string; date: string; symbol: string; reason: string }>
    caveat: string
  }
  walkforward_config: Record<string, unknown>
  backtest_config: Record<string, unknown>
  resolved_cost_model: Record<string, unknown>
  resolved_execution: Record<string, unknown>
  candidate_configurations: Record<string, unknown>
  candidate_configurations_incomplete?: string[]
  estimate_pbo: boolean
  code_version: string | null
  code_dirty?: boolean | null
  reproducibility?: WalkForwardReproducibility
  caveat: string
}

export interface WalkForwardResponse {
  experiment_id?: string | null
  data_meta: QuantDataMeta
  folds: WalkForwardFold[]
  input_snapshot?: WalkForwardInputSnapshot
  input_archive?: { status: 'ready' | 'too_large' | 'unavailable'; reason?: string; format?: string; bytes?: number; base64?: string }
  oos_equity: Array<{ date: string; equity: number; return: number }>
  // Capital before the first test day. This is a chart anchor, not a test return.
  oos_initial_equity?: { date: string; equity: number } | null
  // The benchmark's path over the same bars, started at the initial cash; null when the panel
  // carries none. Absent on an older response.
  oos_benchmark_equity?: Array<{ date: string; equity: number }> | null
  oos_benchmark_status?: 'available' | 'not_provided' | 'incomplete_prices' | 'no_test_periods'
  oos_benchmark_calendar?: { basis: string; provider: string | null; version: string | null; complete: boolean }
  oos_benchmark_coverage?: {
    calendar_basis: string; calendar_exchange?: string | null; calendar_provider: string | null
    calendar_version: string | null
    calendar_complete: boolean; test_days: number; compared_days: number
    missing: Array<{ date: string; reason: string; previous_session: string | null }>
    missing_omitted: number; folds_affected: number[]
  }
  oos_metrics: Record<string, number | null>
  oos_drawdown_episodes?: DrawdownEpisode[] | null
  configs_tested: number
  trial_sharpes: number[]
  deflated_sharpe: DeflatedSharpeResult | null
  is_vs_oos_degradation: number | null
  // The median fold ratio of per-bar out-of-sample to in-sample return of the fold
  // winners; null when no fold states one. Absent on an older response.
  walk_forward_efficiency?: {
    ratio: number
    folds_read: number
    folds_total: number
  } | null
  // Absent on a response written before the rules were restated.
  rules?: WalkForwardRules
  // The probability of backtest overfitting; null unless the request asked for it.
  pbo?: {
    pbo: number
    combinations: number
    blocks: number
    blocks_left_out: number
    strategies: number
    median_logit: number
  } | null
  // The cadence every fold ran at. Absent on a response written before it was stated.
  rebalance_freq?: string
}

// Allocation methods usable without fixed sleeve weights. A whitelist, so a future
// weight-dependent method does not leak into a live-signal request by default.
const WEIGHT_FREE_ALLOCATION_METHODS: readonly string[] = [
  'equal',
  'inv_vol',
  'risk_parity',
  'hrp',
]

export function weightFreeAllocationMethods(methods: readonly string[]): string[] {
  return methods.filter((method) => WEIGHT_FREE_ALLOCATION_METHODS.includes(method))
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
  fallback = 'Quant request failed'
): Promise<T> {
  const response = await fetchOrUnreachable(`${API_BASE_URL}${path}`, init)
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, fallback))
  }
  return (await response.json()) as T
}

export const QUANT_API = {
  getCatalog: () =>
    requestJson<QuantCatalog>('/api/quant/catalog', undefined, 'Failed to load quant catalog'),

  evaluateFactors: (payload: FactorEvalRequest) =>
    requestJson<FactorEvalResponse>(
      '/api/quant/factors/evaluate',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Factor evaluation failed'
    ),

  runBacktest: (payload: QuantBacktestRequest) =>
    requestJson<QuantBacktestResponse>(
      '/api/quant/backtest',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Multi-strategy backtest failed'
    ),

  runWalkForward: (payload: WalkForwardRequest) =>
    requestJson<WalkForwardResponse>(
      '/api/quant/walkforward',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Purged walk-forward validation failed'
    ),

  listAccounts: () =>
    requestJson<{ accounts: OMSAccount[] }>(
      '/api/quant/oms/accounts',
      undefined,
      'Failed to list OMS accounts'
    ),

  createAccount: (payload: {
    account_id: string
    name: string
    initial_cash: number
    market: string
  }) =>
    requestJson<OMSAccount>(
      '/api/quant/oms/accounts',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Failed to create paper account'
    ),

  getAccountDetail: (accountId: string) =>
    requestJson<OMSAccountDetail>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}`,
      undefined,
      'Failed to fetch account details'
    ),

  setKillSwitch: (accountId: string, active: boolean) =>
    requestJson<OMSAccount>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/kill-switch`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
      },
      'Failed to update kill switch'
    ),

  rebalanceAccount: (accountId: string, payload: OMSRebalanceRequest) =>
    requestJson<OMSRebalanceResponse>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/rebalance`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Rebalance execution failed'
    ),

  markToMarket: (
    accountId: string,
    payload: { as_of?: string; prices: Record<string, number>; reset_t_plus_1?: boolean }
  ) =>
    requestJson<OMSNavSnapshot>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/mark-to-market`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Mark-to-market failed'
    ),

  setMandate: (accountId: string, payload: PaperMandateRequest) =>
    requestJson<{ account_id: string; mandate: PaperMandate }>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/mandate`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Failed to save the trading mandate'
    ),

  deleteMandate: (accountId: string) =>
    requestJson<{ account_id: string; mandate: null; deleted: boolean }>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/mandate`,
      { method: 'DELETE' },
      'Failed to remove the trading mandate'
    ),

  // Values every holding at its latest published close; the snapshot is dated by
  // the newest mark. `period` bounds the history searched for that close.
  markToMarketLive: (
    accountId: string,
    payload: { period?: '1mo' | '3mo' | '6mo' | '1y'; reset_t_plus_1?: boolean } = {}
  ) =>
    requestJson<LiveMarkResponse>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/mark-to-market/live`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Live mark-to-market failed'
    ),

  // Runs one daily cycle now: every mandated account, or a single one by id.
  runDailyCycle: (payload: { account_id?: string } = {}) =>
    requestJson<PaperCycleResult>(
      '/api/quant/oms/daily-cycle',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Daily cycle failed'
    ),

  getCycleStatus: () =>
    requestJson<PaperCycleStatus>(
      '/api/quant/oms/daily-cycle/status',
      undefined,
      'Failed to load the daily-cycle status'
    ),

  getCycleHistory: (
    params?: {
      limit?: number
      account_id?: string
      trigger_source?: PaperCycleTriggerSource
    }
  ) => {
    const query = new URLSearchParams()
    if (params?.limit !== undefined) query.set('limit', String(params.limit))
    if (params?.account_id) query.set('account_id', params.account_id)
    if (params?.trigger_source) query.set('trigger_source', params.trigger_source)
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return requestJson<PaperCycleHistoryResponse>(
      `/api/quant/oms/daily-cycle/history${suffix}`,
      undefined,
      'Failed to load daily-cycle history'
    )
  },

  applyCorporateActions: (accountId: string, payload: ApplyCorporateActionsRequest) =>
    requestJson<ApplyCorporateActionsResponse>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/corporate-actions`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      'Failed to apply corporate actions'
    ),

  getAccountPerformance: (
    accountId: string,
    params?: { benchmark?: string; top_symbols?: number }
  ) => {
    const query = new URLSearchParams()
    if (params?.benchmark) query.set('benchmark', params.benchmark)
    if (params?.top_symbols !== undefined) query.set('top_symbols', String(params.top_symbols))
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return requestJson<PaperPerformanceResponse>(
      `/api/quant/oms/accounts/${encodeURIComponent(accountId)}/performance${suffix}`,
      undefined,
      'Failed to load account performance attribution'
    )
  },
}
