// The order-side rules a run was held to, as the backend states them. A backtest writes
// them in its manifest's `config` (app/quant/backtest/engine.py); a walk-forward writes
// the same five fields under `rules` (app/quant/service.py), since it has no manifest.
// A result states them, so the page restates the run rather than the form, which may
// have been edited since.
//
// The forms that ask for a run read their number fields through this file as well: the
// three order rules, the cash a run starts with, the impact coefficient it is costed at,
// and the cap on one kept name of a fitted book. Each reader holds to the bound the
// backend puts on its field, so the backtest form and the walk-forward form refuse the
// same value in the same words.

import { isObject, percent, readAmounts } from './lot-fit'

export interface RunRules {
  turnoverDeadband: number
  minTradeNotional: number
  cashBufferPct: number
  fitTargetToCapital: boolean
  fitMaxWeight: number
}

// The three order rules a form holds as text, as the form holds them.
export interface OrderRuleFields {
  turnoverDeadband: string
  minTrade: string
  cashBuffer: string
}

// The same three as numbers, once each is a value the backend takes.
export interface OrderRuleNumbers {
  turnoverDeadband: number
  minTrade: number
  cashBuffer: number
}

// The bounds a backend request puts on a turnover deadband (a share of equity, 0 to 0.25),
// as the field of a form states them.
export const DEADBAND_BOUNDS = { min: 0, max: 0.25, step: 0.001 } as const

// The cash a run starts with, as the field of a form states it. The backend takes any
// positive amount; the floor and the step are the form's own, the same on the backtest
// form and the walk-forward form, so that capital is entered in units of 10,000.
export const CASH_FIELD = { min: 10000, step: 10000 } as const

// The bounds a backend request puts on the square-root impact coefficient a run is costed
// at. A backtest request and a walk-forward request take the same two; each form states
// its own step.
export const IMPACT_BOUNDS = { min: 0, max: 5 } as const

// The bounds a backend request puts on the cap on one kept name of a fitted book, the
// bound the engine itself enforces: above none and up to the whole equity. A number
// field cannot say "above none", so its `min` is 0 and the reader turns none away.
export const FIT_CAP_BOUNDS = { min: 0, max: 1, step: 0.001 } as const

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
 * The three order rules a form holds, read once, or the line that says why one of them
 * cannot run. The request sends what was checked. The backtest form and the walk-forward
 * form ask for the same rules in the same words.
 */
export function readOrderRuleFields(fields: OrderRuleFields): OrderRuleNumbers | string {
  const turnoverDeadband = Number.parseFloat(fields.turnoverDeadband)
  const minTrade = Number.parseFloat(fields.minTrade)
  const cashBuffer = Number.parseFloat(fields.cashBuffer)
  if (
    !Number.isFinite(turnoverDeadband) ||
    turnoverDeadband < DEADBAND_BOUNDS.min ||
    turnoverDeadband > DEADBAND_BOUNDS.max
  ) {
    return `Turnover deadband must be at least ${DEADBAND_BOUNDS.min} and at most ${DEADBAND_BOUNDS.max}.`
  }
  if (!Number.isFinite(minTrade) || minTrade < 0) return 'Minimum trade amount must be 0 or more.'
  if (!Number.isFinite(cashBuffer) || cashBuffer < 0 || cashBuffer >= 1) {
    return 'Cash buffer must be at least 0 and below 1.'
  }
  return { turnoverDeadband, minTrade, cashBuffer }
}

/** The cash a run starts with, or the line that says why the field cannot run. */
export function readInitialCash(field: string): number | string {
  const cash = Number.parseFloat(field)
  if (!Number.isFinite(cash) || cash <= 0) return 'Initial capital must be a positive number.'
  return cash
}

/**
 * The square-root impact coefficient a run is costed at, or the line that says why the
 * field cannot run.
 */
export function readImpactCoeff(field: string): number | string {
  const impact = Number.parseFloat(field)
  if (!Number.isFinite(impact) || impact < IMPACT_BOUNDS.min || impact > IMPACT_BOUNDS.max) {
    return `Square-root impact coefficient must be between ${IMPACT_BOUNDS.min} and ${IMPACT_BOUNDS.max}.`
  }
  return impact
}

/**
 * The cap on one kept name of a fitted book, or the line that says why the field cannot
 * run. The walk-forward form reads it with the fit on: with the fit off the cap is not in
 * the run, so the form sends none and the engine's own stands.
 */
export function readFitCap(field: string): number | string {
  const cap = Number.parseFloat(field)
  if (!Number.isFinite(cap) || cap <= FIT_CAP_BOUNDS.min || cap > FIT_CAP_BOUNDS.max) {
    return `Capital fit cap must be above ${FIT_CAP_BOUNDS.min} and at most ${FIT_CAP_BOUNDS.max}.`
  }
  return cap
}

/** An amount with thousands separators and the digits it was written with. */
function plain(value: number): string {
  return value.toLocaleString('en-US')
}
