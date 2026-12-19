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
    throw new FormError(`${label} 必须填写。`)
  }
  const value = Number(trimmed)
  if (!Number.isFinite(value)) throw new FormError(`${label} 必须是数字。`)
  return value
}

function buildRequest(form: MandateFormState): PaperMandateRequest {
  if (form.strategies.length === 0) throw new FormError('请至少选择一个策略。')

  const targetVol = numberField('目标波动率(年化)', form.targetVol, true)
  const softDrawdown = numberField('软回撤线', form.softDrawdown, true)
  const hardDrawdown = numberField('硬回撤线', form.hardDrawdown, true)
  const maxSingleWeight = numberField('单只上限', form.maxSingleWeight, false)
  const maxSectorWeight = numberField('行业上限', form.maxSectorWeight, true)
  const maxDrawdownKillSwitch = numberField('熔断回撤线', form.maxDrawdownKillSwitch, false)
  const turnoverDeadband = numberField('换手死区', form.turnoverDeadband, false)
  // The same reader the backtest form uses, so both refuse a value in the same words.
  const buffer = readSelectionBuffer(form.selectionBuffer)
  if (typeof buffer === 'string') throw new FormError(buffer)
  const selectionBuffer = buffer
  if ((softDrawdown === null) !== (hardDrawdown === null)) {
    throw new FormError('软回撤线和硬回撤线需要同时填写或同时留空。')
  }
  if (softDrawdown !== null && hardDrawdown !== null && hardDrawdown <= softDrawdown) {
    throw new FormError('硬回撤线必须高于软回撤线。')
  }

  let universe: string | null = form.universe
  let symbols: string[] = []
  if (form.universeMode === 'custom') {
    symbols = parseSymbols(form.symbols)
    if (symbols.length === 0) throw new FormError('请至少填写一个代码。')
    if (symbols.length > MAX_CUSTOM_SYMBOLS) {
      // The backend caps the list, so an over-long one is reported rather than truncated.
      throw new FormError(`自定义代码最多 ${MAX_CUSTOM_SYMBOLS} 个。`)
    }
    universe = null
  } else if (!form.universe) {
    throw new FormError('选择股票池.')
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
    return { error: err instanceof FormError ? err.message : '委托表单填写有误。' }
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
  ['no_mandate', '这个账户没有交易委托。'],
  ['mandate_disabled', '委托已暂停。'],
  ['kill_switch_active', '熔断中:只更新估值,不调仓。'],
  ['already_applied', '这一天已经调过仓。'],
  ['no_fresh_marks', '没有持仓拿到新的收盘价。'],
  ['panel_load_failed', '股票池数据读取失败。'],
  ['insufficient_bars', '历史行情不够长。'],
  ['future_dated_bar', '最新一根行情的日期晚于今天。'],
  ['unknown_account', '找不到这个账户。'],
  ['cycle_error', '每日循环在这个账户上出错。'],
  ['unexpected_error', '每日循环在这个账户上遇到未预期的错误。'],
])

/** An unknown code is shown as-is, so a newer backend is never rendered as a blank. */
export function describeCycleReason(reason: string | null): string {
  if (reason === null) return ''
  return CYCLE_REASONS.get(reason) ?? reason
}

/** The outcome of one account's row, in Chinese; a code this build does not know is shown as-is. */
export function describeCycleStatus(status: string): string {
  const WORDS: ReadonlyMap<string, string> = new Map([
    ['marked', '已估值'],
    ['rebalanced', '已调仓'],
    ['skipped', '已跳过'],
    ['failed', '失败'],
  ])
  return WORDS.get(status) ?? status
}

export function cycleSummaryLine(summary: PaperCycleResult['summary']): string {
  return `${summary.total} 个账户:${summary.marked} 个估值,${summary.rebalanced} 个调仓,${summary.skipped} 个跳过,${summary.failed} 个失败`
}

export function schedulerLine(scheduler: PaperCycleStatus['scheduler']): string {
  if (!scheduler.enabled) return '定时运行已关闭,每日循环只在本页手动启动时运行。'
  const next =
    scheduler.next_run_at === null
      ? '没有有效的下次运行时间(请检查 QUANT_PAPER_DAILY_TIME)'
      : `下次运行 ${scheduler.next_run_at}`
  return `每个交易日 ${scheduler.time} 定时运行 · ${next}`
}

/** The newer of two cycle results. `ran_at` is the server's wall-clock start time. */
export function latestCycleResult(
  here: PaperCycleResult | null,
  scheduler: PaperCycleResult | null
): PaperCycleResult | null {
  if (here === null || scheduler === null) return here ?? scheduler
  return Date.parse(scheduler.ran_at) > Date.parse(here.ran_at) ? scheduler : here
}

// The cadence a stored mandate names, in the words the mandate form lists it.
const REB_FREQ: ReadonlyMap<string, string> = new Map([
  ['daily', '每日'],
  ['weekly', '每周'],
  ['biweekly', '双周'],
  ['monthly', '每月'],
])

export function mandateStatusLine(mandate: PaperMandate | null): string {
  if (mandate === null) return '没有交易委托,每日循环不会动这个账户。'
  if (!mandate.enabled) return '委托已暂停,每日循环会跳过这个账户。'
  return `委托生效中 · ${REB_FREQ.get(mandate.rebalance_freq) ?? mandate.rebalance_freq}调仓,${mandate.strategies.length} 个策略。`
}
