// The order-side rules a run was held to, as the backend states them. A backtest writes
// them in its manifest's `config` (app/quant/backtest/engine.py); a walk-forward writes
// the same five fields under `rules` (app/quant/service.py), since it has no manifest.
// A result states them, so the page restates the run rather than the form, which may
// have been edited since.

import { isObject, percent, readAmounts } from './lot-fit'

export interface RunRules {
  turnoverDeadband: number
  minTradeNotional: number
  cashBufferPct: number
  fitTargetToCapital: boolean
  fitMaxWeight: number
}

// The two order rules a form holds as text, as the form holds them.
export interface OrderRuleFields {
  minTrade: string
  cashBuffer: string
}

// The same two as numbers, once each is a value the backend takes.
export interface OrderRuleNumbers {
  minTrade: number
  cashBuffer: number
}

const RULE_NUMBERS = [
  'turnover_deadband',
  'min_trade_notional',
  'cash_buffer_pct',
  'fit_max_weight',
] as const

/** The cap on one kept name: above none and up to the whole equity. */
function isMaxWeight(value: number): boolean {
  return value > 0 && value <= 1
}

/**
 * The rules a run states, or null when it states none, or when a field is missing or of
 * another kind, or outside the bounds the engine itself enforces: it is left out rather
 * than shown half-read.
 */
export function readRunRules(raw: unknown): RunRules | null {
  if (!isObject(raw) || typeof raw.fit_target_to_capital !== 'boolean') return null
  const numbers = readAmounts(raw, RULE_NUMBERS)
  if (numbers === null) return null
  if (numbers.cash_buffer_pct >= 1) return null
  if (!isMaxWeight(numbers.fit_max_weight)) return null
  return {
    turnoverDeadband: numbers.turnover_deadband,
    minTradeNotional: numbers.min_trade_notional,
    cashBufferPct: numbers.cash_buffer_pct,
    fitTargetToCapital: raw.fit_target_to_capital,
    fitMaxWeight: numbers.fit_max_weight,
  }
}

/**
 * The lines of the run-rules note: its header, then one line per rule. A run held to no
 * rule gets the header and a single line that says so.
 */
export function runRulesLines(rules: RunRules): string[] {
  const applied = [
    rules.turnoverDeadband > 0,
    rules.minTradeNotional > 0,
    rules.cashBufferPct > 0,
    rules.fitTargetToCapital,
  ].filter(Boolean).length
  if (applied === 0) {
    return [
      'Order Rules · none applied',
      'No turnover deadband, no minimum trade amount, no cash buffer, and the target was not fitted to the equity.',
    ]
  }
  return [
    `Order Rules · ${applied} of 4 applied`,
    `Turnover deadband ${rules.turnoverDeadband > 0 ? percent(rules.turnoverDeadband) : 'none'}`,
    `Minimum trade amount ${rules.minTradeNotional > 0 ? plain(rules.minTradeNotional) : 'none'}`,
    `Cash buffer ${rules.cashBufferPct > 0 ? `${percent(rules.cashBufferPct)} of equity` : 'none'}`,
    rules.fitTargetToCapital
      ? `Capital fit on, at most ${percent(rules.fitMaxWeight)} of equity per name`
      : 'Capital fit off',
  ]
}

/**
 * The two order rules a form holds, read once, or the line that says why one of them
 * cannot run. The request sends what was checked. The backtest form and the walk-forward
 * form ask for the same rules in the same words.
 */
export function readOrderRuleFields(fields: OrderRuleFields): OrderRuleNumbers | string {
  const minTrade = Number.parseFloat(fields.minTrade)
  const cashBuffer = Number.parseFloat(fields.cashBuffer)
  if (!Number.isFinite(minTrade) || minTrade < 0) return 'Minimum trade amount must be 0 or more.'
  if (!Number.isFinite(cashBuffer) || cashBuffer < 0 || cashBuffer >= 1) {
    return 'Cash buffer must be at least 0 and below 1.'
  }
  return { minTrade, cashBuffer }
}

/** An amount with thousands separators and the digits it was written with. */
function plain(value: number): string {
  return value.toLocaleString('en-US')
}
