import { apiErrorMessage } from './api-error'
import type { PaperPerformanceResponse } from './quant-performance-types'
import type { ProviderBackoffRow } from './provider-backoff'
import type { QuantIndexUniverseSpec, QuantMembershipMeta } from './quant-universe-types'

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

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

// Mirrors `UniverseSelection.symbols` (max_length=50) on the backend: every request
// model forbids unknown fields, so payloads must stay inside the published contract.
export const MAX_CUSTOM_SYMBOLS = 50

export interface QuantFactorSpec {
  name: string
  family: string
  min_bars: number
  description: string
  requires_fundamentals?: boolean
}

export interface QuantStrategySpec {
  id: string
  name: string
  family: string
  description: string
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

// What whole lots did to the target at the last rebalance that had one.
export interface LotFitLast {
  date: string
  target_names: number
  target_gross: number
  below_lot_names: number
  below_lot_weight: number
  capital_full_fit: number
  capital_fit_share: number
}

// The lot-fit readout of a backtest, as the backend writes it. Its averages cover the
// rebalances whose target held a position; the others are counted in `idle_rebalances`.
// It sits beside `metrics` rather than inside it because `metrics` holds numbers only.
export interface LotFitSummary {
  rebalances: number
  idle_rebalances: number
  fit_share: number
  first_target_date: string | null
  avg_target_names: number
  avg_below_lot_names: number
  avg_below_lot_weight: number
  capital_fit_share_max: number
  last: LotFitLast | null
}

export interface FactorEvalResponse {
  data_meta: QuantDataMeta
  tearsheets: Record<string, FactorTearsheet>
  correlation_matrix: Record<string, Record<string, number | null>>
  sector_neutralization?: SectorNeutralizationSummary | null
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
  turnover_deadband?: number
  soft_drawdown?: number | null
  hard_drawdown?: number | null
  max_single_weight?: number
  max_sector_weight?: number | null
  include_fundamentals?: boolean | null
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
}

export interface QuantBacktestResponse {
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
  // Read through `readLotFit` before it is shown: the wire shape is checked there.
  lot_fit?: LotFitSummary | null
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
}

export interface WalkForwardFold {
  fold: number
  train_start: string
  train_end: string
  test_start: string
  test_end: string
  purge_bars: number
  selected_candidate: string
  train_sharpe: number | null
  test_sharpe: number | null
  test_return: number | null
  candidate_train_sharpes?: Record<string, number | null>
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

export interface WalkForwardResponse {
  data_meta: QuantDataMeta
  folds: WalkForwardFold[]
  oos_equity: Array<{ date: string; equity: number; return: number }>
  oos_metrics: Record<string, number | null>
  configs_tested: number
  trial_sharpes: number[]
  deflated_sharpe: DeflatedSharpeResult | null
  is_vs_oos_degradation: number | null
}

export interface OMSPosition {
  symbol: string
  shares: number
  avg_cost: number
  bought_today: number
  last_price: number
  market_value: number
  unrealized_pnl: number
}

export interface OMSAccount {
  account_id: string
  name: string
  market: string
  initial_cash: number
  cash: number
  equity: number
  peak_equity: number
  drawdown: number
  kill_switch_active: boolean
  positions: OMSPosition[]
}

export interface OMSFill {
  // Ledger rows (account detail) carry the full record; the rebalance response
  // projects a subset, so everything but the order id is optional on the wire.
  client_order_id: string
  fill_id?: string
  rebalance_id?: string
  symbol: string
  side: string
  shares: number
  fill_price: number
  gross_value: number
  commission_and_tax: number
  slippage_cost: number
  impact_cost: number
  realized_pnl: number
  filled_at?: string
}

export interface OMSNavSnapshot {
  account_id: string
  as_of: string
  equity: number
  cash: number
  market_value: number
  drawdown: number
  daily_return: number | null
  positions_count: number
  turnover: number
}

export type MandatePeriod = '6mo' | '1y' | '2y' | '5y'
// "static" sizing needs fixed sleeve weights that no live-signal request can carry,
// so it is absent from both the mandate wire type and the automation dropdowns.
export type MandateAllocationMethod = 'equal' | 'inv_vol' | 'risk_parity' | 'hrp'
// A biweekly schedule has no stable phase across universes, so it is not offered.
export type MandateRebalanceFreq = 'daily' | 'weekly' | 'monthly'

/** Instruction set the automated daily cycle follows for one paper account. */
export interface PaperMandate {
  enabled: boolean
  universe: string | null
  // Empty when `universe` names a preset; otherwise the custom symbol list.
  symbols: string[]
  period: MandatePeriod
  strategies: string[]
  allocation_method: MandateAllocationMethod
  rebalance_freq: MandateRebalanceFreq
  regime_tilts: boolean
  target_vol: number | null
  soft_drawdown: number | null
  hard_drawdown: number | null
  max_single_weight: number
  max_sector_weight: number | null
  max_drawdown_kill_switch: number
  turnover_deadband: number
}

/** Mirrors `PaperMandateRequest` on the backend: exactly one of universe / symbols. */
export type PaperMandateRequest = Omit<PaperMandate, 'symbols'> & { symbols?: string[] }

export interface OMSAccountDetail {
  account: OMSAccount
  // The daily-cycle instruction set; null while the account has none.
  mandate: PaperMandate | null
  orders: Array<Record<string, unknown>>
  fills: OMSFill[]
  nav_history: OMSNavSnapshot[]
  corporate_actions?: OMSCorporateActionRecord[]
}

export type CorporateActionType = 'split' | 'dividend'

export interface AppliedCorporateActionSummary {
  symbol: string
  ex_date: string
  action_type: CorporateActionType
  value: number
  share_delta: number
  cash_delta: number
}

export interface OMSCorporateActionRecord extends AppliedCorporateActionSummary {
  action_id: string
  account_id: string
  entitled_shares: number
  shares_before: number
  shares_after: number
  avg_cost_before: number
  avg_cost_after: number
  source: string
  description: string
  applied_at: string
}

export interface ApplyCorporateActionsRequest {
  events: Array<{
    symbol: string
    ex_date: string
    action_type: CorporateActionType
    value: number
    source?: string
    description?: string
  }>
  as_of?: string
  reference_prices?: Record<string, number>
  dividend_tax_rate?: number
}

export interface ApplyCorporateActionsResponse {
  account_id: string
  as_of: string
  applied_count: number
  cash_delta_total: number
  applied: OMSCorporateActionRecord[]
  account: OMSAccount | null
}

export interface LiveMarkResponse extends OMSNavSnapshot {
  prices: Record<string, number>
  mark_dates: Record<string, string>
  // Holdings valued from an older close than `as_of`.
  stale_symbols: string[]
  corporate_actions?: AppliedCorporateActionSummary[]
  corporate_actions_unavailable?: boolean
}

export type PaperCycleStatusKind = 'marked' | 'rebalanced' | 'skipped' | 'failed'

// What made a cycle rebalance an account: its rebalance schedule, or a mandate saved
// since the account's last rebalance (built at the next cycle, outside the schedule).
export type PaperRebalanceTrigger = 'schedule' | 'mandate_saved'

export interface PaperCycleAccountReport {
  account_id: string
  status: PaperCycleStatusKind
  as_of: string | null
  // Machine-readable outcome code (see `describeCycleReason`); null when nothing was amiss.
  reason: string | null
  error: string | null
  nav: OMSNavSnapshot | null
  rebalance_due: boolean
  rebalance_id: string | null
  // Why a due rebalance was run; null when the cycle only marked the account.
  rebalance_trigger: PaperRebalanceTrigger | null
  fills: number
  rejected: number
  rejected_orders: Array<{
    symbol: string
    side: string
    shares: number
    violations: string[]
  }>
  blocked_symbols: string[]
  drawdown: number
  drawdown_breach: boolean
  missing_symbols: string[]
  stale_symbols: string[]
  corporate_actions?: AppliedCorporateActionSummary[]
  corporate_actions_unavailable?: boolean
  signal_meta: Record<string, unknown>
}

export interface PaperCycleResult {
  ran_at: string
  as_of: string | null
  accounts: PaperCycleAccountReport[]
  summary: {
    total: number
    marked: number
    rebalanced: number
    skipped: number
    failed: number
  }
  // Set only when the cycle itself failed before any account was processed.
  error?: string
}

export type PaperCycleTriggerSource = 'manual' | 'scheduled'

export interface PaperCycleRunRecord {
  run_id: string
  ran_at: string
  as_of: string | null
  trigger_source: PaperCycleTriggerSource
  account_filter: string | null
  duration_ms: number
  summary: PaperCycleResult['summary']
  error: string | null
  result: PaperCycleResult
}

export interface PaperCycleHistoryResponse {
  runs: PaperCycleRunRecord[]
  count: number
  limit: number
}

export interface PaperCycleStatus {
  scheduler: { enabled: boolean; time: string; next_run_at: string | null }
  last_run_at: string | null
  last_result: PaperCycleResult | null
  running: boolean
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

export interface OMSRebalanceRequest {
  rebalance_id: string
  as_of?: string
  universe?: string
  symbols?: string[]
  period?: '6mo' | '1y' | '2y' | '5y'
  strategies?: string[]
  allocation_method?: string
  regime_tilts?: boolean
  target_vol?: number | null
  include_fundamentals?: boolean | null
  target_weights?: Record<string, number>
  prices?: Record<string, number>
}

export interface OMSRebalanceResponse {
  rebalance_id: string
  account: OMSAccount | null
  target_weights: Record<string, number>
  planned_orders: Array<Record<string, unknown>>
  fills: OMSFill[]
  rejected: Array<{
    client_order_id: string
    symbol: string
    side: string
    shares: number
    violations: string[]
  }>
  nav_snapshot: OMSNavSnapshot
  signal_meta: Record<string, unknown> | null
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
  fallback = 'Quant request failed'
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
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
