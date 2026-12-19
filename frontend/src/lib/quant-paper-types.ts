// Wire types of the paper-trading OMS: accounts, mandates, the daily cycle.
//
// Mirrors the response models of `/api/quant/oms/*` and of the paper daily cycle.
// A field a row can predate is optional on the reader's side; a new field is added
// at the end of the interface it belongs to. Re-exported from `quant-api.ts`.

import type { PaperBlockedOrders } from './blocked-orders'
import type { PaperCapitalFit } from './capital-fit'
import type { PaperLotFit } from './lot-fit'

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
  // Fit each target to the account's equity before any order is drawn. Optional on the
  // reader's side: a mandate stored before the rule existed carries none, and reads as
  // the desk's default.
  fit_target_to_capital?: boolean
  // The rank band a cross-sectional sleeve keeps a held name in; 0 is the plain top-k.
  // Optional on the reader's side: a mandate stored before the field existed reads as 0.
  selection_buffer?: number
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
  // What whole lots kept out of the book when the cycle rebalanced the account. Null
  // when nothing was measured; absent on a row the cycle only marked or that predates it.
  lot_fit?: PaperLotFit | null
  // What the capital fit kept of the target when the cycle rebalanced the account. Null
  // when the rule did not run at that rebalance; absent on a row that predates it.
  capital_fit?: PaperCapitalFit | null
  // The orders the minimum trade amount held back when the cycle rebalanced the account.
  // Null when it held none back; absent on a row the cycle only marked or that predates it.
  blocked_orders?: PaperBlockedOrders | null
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
  // Fit the target to the account's equity before any order is drawn. Left out, the
  // desk fits the target; false plans on it as written.
  fit_target_to_capital?: boolean
  // The rank band a cross-sectional sleeve keeps a held name in; left out, the plain top-k.
  selection_buffer?: number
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
  // What whole lots kept out of the book at this rebalance: null when nothing was
  // measured, absent on a response written before the reading existed.
  lot_fit?: PaperLotFit | null
  // What the capital fit kept of the target at this rebalance: null when the rule did
  // not run, absent on a response written before the reading existed.
  capital_fit?: PaperCapitalFit | null
  // The orders the minimum trade amount held back at this rebalance: null when it held
  // none back, absent on a response written before the reading existed.
  blocked_orders?: PaperBlockedOrders | null
}
