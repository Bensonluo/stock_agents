// Pure helpers behind the paper-trading automation card: the mandate form state and its
// conversion to the API request, plus one-line renderings of cycle and scheduler output.
// Free of React, so the payload contract is unit-tested on its own.

import {
  MAX_CUSTOM_SYMBOLS,
  defaultStrategyIds,
  type PaperCycleResult,
  type PaperCycleStatus,
  type PaperMandate,
  type PaperMandateRequest,
  type QuantCatalog,
} from '@/lib/quant-api'
import { parseSymbols } from './format'
import { readSelectionBuffer } from '@/lib/selection-buffer'
import { universeOptions, type UniverseOption } from './universe-options'

export interface MandateFormState {
  enabled: boolean
  // A universe named in the catalog (a preset or an index), or a typed-in symbol list.
  universeMode: 'preset' | 'custom'
  universe: string
  // Comma- or whitespace-separated symbols while `universeMode` is 'custom'.
  symbols: string
  period: PaperMandate['period']
  strategies: string[]
  allocationMethod: PaperMandate['allocation_method']
  rebalanceFreq: PaperMandate['rebalance_freq']
  regimeTilts: boolean
  // Numeric fields are held as text: an empty optional field means "off" (null on the wire).
  targetVol: string
  softDrawdown: string
  hardDrawdown: string
  maxSingleWeight: string
  maxSectorWeight: string
  maxDrawdownKillSwitch: string
  turnoverDeadband: string
  selectionBuffer: string
  // The capital fit, on or off: it has no setting of its own.
  fitTargetToCapital: boolean
}

// Starting point for an account that has no mandate yet. It mirrors the backend's
// mandate defaults; the form shows these values explicitly, so what is saved is what
// the operator saw.
const EMPTY_MANDATE_FORM: Omit<MandateFormState, 'strategies'> = {
  enabled: true,
  universeMode: 'preset',
  universe: '',
  symbols: '',
  period: '2y',
  allocationMethod: 'risk_parity',
  rebalanceFreq: 'monthly',
  regimeTilts: true,
  targetVol: '0.12',
  softDrawdown: '0.10',
  hardDrawdown: '0.20',
  maxSingleWeight: '0.25',
  maxSectorWeight: '0.40',
  maxDrawdownKillSwitch: '0.20',
  turnoverDeadband: '0.005',
  selectionBuffer: '0',
  fitTargetToCapital: true,
}

export function formFromMandate(mandate: PaperMandate | null, catalog: QuantCatalog): MandateFormState {
  if (mandate === null) {
    return { ...EMPTY_MANDATE_FORM, strategies: defaultStrategyIds(catalog.strategies) }
  }
  return {
    enabled: mandate.enabled,
    universeMode: mandate.universe ? 'preset' : 'custom',
    universe: mandate.universe ?? '',
    symbols: mandate.symbols.join(', '),
    period: mandate.period,
    strategies: [...mandate.strategies],
    allocationMethod: mandate.allocation_method,
    rebalanceFreq: mandate.rebalance_freq,
    regimeTilts: mandate.regime_tilts,
    targetVol: fieldText(mandate.target_vol),
    softDrawdown: fieldText(mandate.soft_drawdown),
    hardDrawdown: fieldText(mandate.hard_drawdown),
    maxSingleWeight: fieldText(mandate.max_single_weight),
    maxSectorWeight: fieldText(mandate.max_sector_weight),
    maxDrawdownKillSwitch: fieldText(mandate.max_drawdown_kill_switch),
    turnoverDeadband: fieldText(mandate.turnover_deadband),
    // A mandate stored before the field existed names none: the plain top-k.
    selectionBuffer: fieldText(mandate.selection_buffer ?? 0),
    // A mandate stored before the rule existed carries no switch, and reads as the
    // desk's default.
    fitTargetToCapital: mandate.fit_target_to_capital ?? true,
  }
}

function fieldText(value: number | null): string {
  return value === null ? '' : String(value)
}

class FormError extends Error {}

function numberField(label: string, text: string, optional: true): number | null
function numberField(label: string, text: string, optional: false): number
function numberField(label: string, text: string, optional: boolean): number | null {
  const trimmed = text.trim()
  if (trimmed === '') {
    if (optional) return null
    throw new FormError(`${label} is required.`)
  }
  const value = Number(trimmed)
  if (!Number.isFinite(value)) throw new FormError(`${label} must be a number.`)
  return value
}

function buildRequest(form: MandateFormState): PaperMandateRequest {
  if (form.strategies.length === 0) throw new FormError('Select at least one strategy sleeve.')

  const targetVol = numberField('Target volatility', form.targetVol, true)
  const softDrawdown = numberField('Soft drawdown', form.softDrawdown, true)
  const hardDrawdown = numberField('Hard drawdown', form.hardDrawdown, true)
  const maxSingleWeight = numberField('Max single weight', form.maxSingleWeight, false)
  const maxSectorWeight = numberField('Max sector weight', form.maxSectorWeight, true)
  const maxDrawdownKillSwitch = numberField('Drawdown kill switch', form.maxDrawdownKillSwitch, false)
  const turnoverDeadband = numberField('Turnover deadband', form.turnoverDeadband, false)
  // The same reader the backtest form uses, so both refuse a value in the same words.
  const buffer = readSelectionBuffer(form.selectionBuffer)
  if (typeof buffer === 'string') throw new FormError(buffer)
  const selectionBuffer = buffer
  if ((softDrawdown === null) !== (hardDrawdown === null)) {
    throw new FormError('Soft and hard drawdown are set together.')
  }
  if (softDrawdown !== null && hardDrawdown !== null && hardDrawdown <= softDrawdown) {
    throw new FormError('Hard drawdown must be greater than soft drawdown.')
  }

  let universe: string | null = form.universe
  let symbols: string[] = []
  if (form.universeMode === 'custom') {
    symbols = parseSymbols(form.symbols)
    if (symbols.length === 0) throw new FormError('Enter at least one symbol.')
    if (symbols.length > MAX_CUSTOM_SYMBOLS) {
      // The backend caps the list, so an over-long one is reported rather than truncated.
      throw new FormError(`Custom symbol lists are capped at ${MAX_CUSTOM_SYMBOLS} tickers.`)
    }
    universe = null
  } else if (!form.universe) {
    throw new FormError('Choose a universe.')
  }

  return {
    enabled: form.enabled,
    universe,
    symbols,
    period: form.period,
    strategies: [...form.strategies],
    allocation_method: form.allocationMethod,
    rebalance_freq: form.rebalanceFreq,
    regime_tilts: form.regimeTilts,
    target_vol: targetVol,
    soft_drawdown: softDrawdown,
    hard_drawdown: hardDrawdown,
    max_single_weight: maxSingleWeight,
    max_sector_weight: maxSectorWeight,
    max_drawdown_kill_switch: maxDrawdownKillSwitch,
    turnover_deadband: turnoverDeadband,
    selection_buffer: selectionBuffer,
    fit_target_to_capital: form.fitTargetToCapital,
  }
}

/** Validates the form locally; a problem is returned as a message, never thrown. */
export function mandateRequestFromForm(
  form: MandateFormState
): { request: PaperMandateRequest } | { error: string } {
  try {
    return { request: buildRequest(form) }
  } catch (err) {
    return { error: err instanceof FormError ? err.message : 'The mandate form is invalid.' }
  }
}

/** Universes a mandate for this account may trade: those of its market, presets and index universes alike. */
export function mandateUniverseOptions(
  catalog: QuantCatalog,
  market: string,
  current: string | null
): UniverseOption[] {
  const listed = universeOptions(catalog)
  const matching = listed.filter((option) => option.market === market)
  if (current === null || matching.some((option) => option.id === current)) return matching
  // A stored mandate that no longer matches the account stays selectable, not hidden.
  const stored = listed.find((option) => option.id === current)
  return stored ? [...matching, stored] : matching
}

// Outcome codes reported by the backend daily cycle, in operator-facing words.
const CYCLE_REASONS: ReadonlyMap<string, string> = new Map([
  ['no_mandate', 'No mandate on this account.'],
  ['mandate_disabled', 'Mandate paused.'],
  ['kill_switch_active', 'Kill switch active: marked only, not rebalanced.'],
  ['already_applied', 'Already rebalanced on this date.'],
  ['no_fresh_marks', 'No fresh market mark for any holding.'],
  ['panel_load_failed', 'Universe data could not be loaded.'],
  ['insufficient_bars', 'Not enough price history.'],
  ['future_dated_bar', 'The latest price bar is dated after today.'],
  ['unknown_account', 'Account not found.'],
  ['cycle_error', 'The cycle hit an error on this account.'],
  ['unexpected_error', 'The cycle hit an unexpected error on this account.'],
])

/** An unknown code is shown as-is, so a newer backend is never rendered as a blank. */
export function describeCycleReason(reason: string | null): string {
  if (reason === null) return ''
  return CYCLE_REASONS.get(reason) ?? reason
}

export function cycleSummaryLine(summary: PaperCycleResult['summary']): string {
  const accounts = summary.total === 1 ? 'account' : 'accounts'
  return `${summary.total} ${accounts}: ${summary.marked} marked, ${summary.rebalanced} rebalanced, ${summary.skipped} skipped, ${summary.failed} failed`
}

export function schedulerLine(scheduler: PaperCycleStatus['scheduler']): string {
  if (!scheduler.enabled) return 'Scheduler off — the cycle runs only when started from this panel.'
  const next =
    scheduler.next_run_at === null
      ? 'no valid next run (check QUANT_PAPER_DAILY_TIME)'
      : `next run ${scheduler.next_run_at}`
  return `Scheduled daily at ${scheduler.time} · ${next}`
}

/** The newer of two cycle results. `ran_at` is the server's wall-clock start time. */
export function latestCycleResult(
  here: PaperCycleResult | null,
  scheduler: PaperCycleResult | null
): PaperCycleResult | null {
  if (here === null || scheduler === null) return here ?? scheduler
  return Date.parse(scheduler.ran_at) > Date.parse(here.ran_at) ? scheduler : here
}

export function mandateStatusLine(mandate: PaperMandate | null): string {
  if (mandate === null) return 'No mandate — the daily cycle leaves this account untouched.'
  if (!mandate.enabled) return 'Mandate paused — the daily cycle skips this account.'
  return `Mandate active — ${mandate.rebalance_freq} rebalance, ${mandate.strategies.length} sleeves.`
}
