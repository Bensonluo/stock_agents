// The lot-fit readout as the backend writes it (app/quant/portfolio/lot_fit.py). Whole
// lots keep a name out of the book when its target is worth less than one lot, and a
// minimum trade amount keeps one out when the lots its target asks for are together worth
// less than the minimum. A backtest's `lot_fit` summarises what that did over its
// rebalances; a paper rebalance carries the reading of its own target. Both state how much
// of the target that left in cash, and the equity at which lots would have left little out.

// What whole lots and a minimum trade amount did to one target: the six amounts every
// reading carries, then the three a backend that takes the rule adds.
export interface LotFitReading {
  target_names: number
  target_gross: number
  below_lot_names: number
  below_lot_weight: number
  capital_full_fit: number
  capital_fit_share: number
  // The minimum the reading was taken under, and the target names whose lots are together
  // worth less than it. A backend that predates the rule writes none of the three.
  min_trade_notional?: number
  below_min_names?: number
  below_min_weight?: number
}

// The three fields on the minimum trade amount, as a reading states all of them.
type MinimumReading = Required<
  Pick<LotFitReading, 'min_trade_notional' | 'below_min_names' | 'below_min_weight'>
>

// What whole lots did to the target at the last rebalance that had one.
export interface LotFitLast extends LotFitReading {
  date: string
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
  // Averages of what the minimum trade amount kept out, written with a reading's three.
  avg_below_min_names?: number
  avg_below_min_weight?: number
  // Rebalances at which every sleeve was short of the history its strategy needs,
  // so that the target was cash alone. Written when there was at least one.
  warmup_rebalances?: number
  capital_fit_share_max: number
  last: LotFitLast | null
}

// The reading of one paper rebalance: `lot_fit` on a rebalance response and on an
// account's daily-cycle report. The equity and the lot size come beside the amounts,
// because the same target reads differently at another equity level or under another
// board lot. Null when the backend had nothing to measure; absent on older rows.
export interface PaperLotFit extends LotFitReading {
  fit_share: number
  lot_size: number
  equity: number
}

/** Lot size and starting capital of the run that wrote a manifest. */
export interface LotFitRun {
  lotSize: number | null
  initialCash: number | null
}

// A readout is stated while lots kept at least this many target names out per
// rebalance on average, and a paper rebalance's while they kept this many names out of
// its book; below it the weight left in cash is a rounding error of the book. The minimum
// trade amount is stated on the same count of names.
const MIN_NAMES_HELD_BACK = 1

const COUNTS = [
  'rebalances',
  'idle_rebalances',
  'avg_target_names',
  'avg_below_lot_names',
  'avg_below_lot_weight',
  'capital_fit_share_max',
] as const

const MINIMUM_AVERAGES = ['avg_below_min_names', 'avg_below_min_weight'] as const

const MINIMUM_NUMBERS = ['min_trade_notional', 'below_min_names', 'below_min_weight'] as const

const READING_NUMBERS = [
  'target_names',
  'target_gross',
  'below_lot_names',
  'below_lot_weight',
  'capital_full_fit',
  'capital_fit_share',
] as const

export function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function isAmount(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

/** The share of the target weight a reading's capital makes affordable: below one and above none. */
function isFitShare(value: unknown): value is number {
  return typeof value === 'number' && value > 0 && value < 1
}

/** The amounts named in `keys`, or null when one is missing, negative or not finite. */
export function readAmounts<K extends string>(
  raw: Record<string, unknown>,
  keys: ReadonlyArray<K>
): Record<K, number> | null {
  const amounts = {} as Record<K, number>
  for (const key of keys) {
    if (!isAmount(raw[key])) return null
    amounts[key] = raw[key]
  }
  return amounts
}

/**
 * The amounts of a group a backend may not write at all, named in `keys`: undefined
 * where it wrote none of them, null where it wrote some and left the rest out or
 * unreadable. A group is read together, so no note shows one amount without the others.
 */
function readGroup<K extends string>(
  raw: Record<string, unknown>,
  keys: ReadonlyArray<K>
): Record<K, number> | null | undefined {
  if (!keys.some((key) => raw[key] !== undefined)) return undefined
  return readAmounts(raw, keys)
}

/** The amounts of one reading, or undefined when one is missing or not an amount. */
function readReading(raw: Record<string, unknown>): LotFitReading | undefined {
  const amounts = readAmounts(raw, READING_NUMBERS)
  if (amounts === null) return undefined
  const minimum = readGroup(raw, MINIMUM_NUMBERS)
  if (minimum === null) return undefined
  return {
    target_names: amounts.target_names,
    target_gross: amounts.target_gross,
    below_lot_names: amounts.below_lot_names,
    below_lot_weight: amounts.below_lot_weight,
    capital_full_fit: amounts.capital_full_fit,
    capital_fit_share: amounts.capital_fit_share,
    ...minimum,
  }
}

/** True of a reading that carries the three fields on the minimum trade amount. */
function hasMinimum(reading: LotFitReading): boolean {
  return reading.min_trade_notional !== undefined
}

/** The last row: null when the run had no target, undefined when the row does not read. */
function readLast(raw: unknown): LotFitLast | null | undefined {
  if (raw === null) return null
  if (!isObject(raw) || typeof raw.date !== 'string') return undefined
  const reading = readReading(raw)
  if (reading === undefined) return undefined
  return { date: raw.date, ...reading }
}

/**
 * The readout as the backend writes it, or null when it is absent or has a field
 * missing or of another kind: it is left out rather than shown half-read.
 */
export function readLotFit(raw: unknown): LotFitSummary | null {
  if (!isObject(raw)) return null
  const amounts = readAmounts(raw, COUNTS)
  const minimum = readGroup(raw, MINIMUM_AVERAGES)
  const { fit_share, first_target_date, last } = raw
  if (amounts === null || minimum === null) return null
  if (!isWarmup(raw.warmup_rebalances, amounts.idle_rebalances)) return null
  if (!isFitShare(fit_share)) return null
  if (first_target_date !== null && typeof first_target_date !== 'string') return null
  const lastRow = readLast(last)
  if (lastRow === undefined) return null
  // The two averages and the last reading's three fields are written together; a
  // readout that carries one group without the other is left out.
  if (lastRow !== null && hasMinimum(lastRow) !== (minimum !== undefined)) return null
  if (amounts.idle_rebalances > amounts.rebalances) return null
  return {
    rebalances: amounts.rebalances,
    idle_rebalances: amounts.idle_rebalances,
    fit_share,
    first_target_date,
    avg_target_names: amounts.avg_target_names,
    avg_below_lot_names: amounts.avg_below_lot_names,
    avg_below_lot_weight: amounts.avg_below_lot_weight,
    ...minimum,
    ...(typeof raw.warmup_rebalances === 'number' ? { warmup_rebalances: raw.warmup_rebalances } : {}),
    capital_fit_share_max: amounts.capital_fit_share_max,
    last: lastRow,
  }
}

/**
 * The reading of one paper rebalance as the backend writes it, or null when it is
 * absent or has a field missing or of another kind: it is left out rather than shown
 * half-read. A reading that puts more names below one lot than the target held does
 * not read either.
 */
export function readPaperLotFit(raw: unknown): PaperLotFit | null {
  if (!isObject(raw)) return null
  const reading = readReading(raw)
  if (reading === undefined) return null
  const { fit_share, lot_size, equity } = raw
  if (!isFitShare(fit_share)) return null
  if (typeof lot_size !== 'number' || !Number.isInteger(lot_size) || lot_size <= 0) return null
  if (!isAmount(equity) || equity <= 0) return null
  if (reading.below_lot_names > reading.target_names) return null
  return { ...reading, fit_share, lot_size, equity }
}

/** Lot size and starting capital the run recorded in its manifest, each null where absent. */
export function lotFitRun(manifest: unknown): LotFitRun {
  const config = isObject(manifest) && isObject(manifest.config) ? manifest.config : {}
  const { initial_cash: cash, lot_size: size } = config
  const lotSize = typeof size === 'number' && Number.isInteger(size) && size > 0 ? size : null
  const initialCash = isAmount(cash) && cash > 0 ? cash : null
  return { lotSize, initialCash }
}

/** True while lots kept enough target names out of the book to be stated. */
export function lotsHeldNamesBack(summary: LotFitSummary): boolean {
  return summary.avg_below_lot_names >= MIN_NAMES_HELD_BACK
}

/** True while lots kept enough target names out of a paper rebalance's book to be stated. */
export function paperLotsHeldNamesBack(fit: PaperLotFit): boolean {
  return fit.below_lot_names >= MIN_NAMES_HELD_BACK
}

/** True while a minimum trade amount held enough target names out of the book to be stated. */
export function minimumHeldNamesBack(summary: LotFitSummary): boolean {
  return summary.avg_below_min_names !== undefined && summary.avg_below_min_names >= MIN_NAMES_HELD_BACK
}

/** True while a minimum trade amount held enough target names out of a paper rebalance's book. */
export function paperMinimumHeldNamesBack(fit: PaperLotFit): boolean {
  return fit.below_min_names !== undefined && fit.below_min_names >= MIN_NAMES_HELD_BACK
}

/**
 * The lines of the lot-fit note: its header, then one line on the weight left in
 * cash, then one on the equity at which lots would have kept little of the target
 * out. The last line comes only while more equity would have changed the book.
 */
export function lotFitLines(summary: LotFitSummary, run: LotFitRun): string[] {
  // Floored, so the two averages keep their order.
  const below = Math.floor(summary.avg_below_lot_names)
  const names = Math.floor(summary.avg_target_names)
  const lines = [
    `整手取舍${lotsClause(run.lotSize)} · ${names} 个目标股票里 ${below} 个不足一手`,
    heldWeightLine(summary.avg_below_lot_weight, averageScope(summary)),
  ]
  const capital = summary.capital_fit_share_max
  if (capital > 0 && (run.initialCash === null || capital > run.initialCash)) {
    const scope = ['每次调仓都是如此']
    if (run.initialCash !== null) scope.push(`这次运行从 ${whole(run.initialCash)} 起步`)
    lines.push(capitalLine(capital, summary.fit_share, scope))
  }
  return lines
}

/**
 * The lines of the note on the minimum trade amount: its header, then one line on the
 * weight that stayed in cash. Empty while the minimum held less than one target name out
 * per rebalance on average, and where the readout does not state the minimum its last
 * reading was taken under.
 */
export function minimumTradeLines(summary: LotFitSummary): string[] {
  const { avg_below_min_names: below, avg_below_min_weight: weight } = summary
  const minimum = summary.last?.min_trade_notional
  if (below === undefined || weight === undefined || minimum === undefined) return []
  if (!minimumHeldNamesBack(summary)) return []
  // Floored, as the lot-fit header floors its two counts.
  const names = Math.floor(summary.avg_target_names)
  return [
    minimumTitle(minimum, names, Math.floor(below)),
    belowMinimumLine(weight, averageScope(summary)),
  ]
}

/**
 * The lines of the lot-fit note on a paper rebalance, in the backtest note's words: its
 * header, then one line on the weight left in cash, then one on the equity at which lots
 * would have kept little of the target out. The last line comes only while more equity
 * would have changed this book. Empty while lots kept no target name out of it.
 */
export function paperLotFitLines(fit: PaperLotFit | null): string[] {
  if (fit === null) return []
  if (fit.target_names === 0) {
    return ['目标全为现金', '没有股票带目标权重,所以什么都没买。']
  }
  if (!paperLotsHeldNamesBack(fit)) return []
  const lines = [
    `整手取舍${lotsClause(fit.lot_size)} · ${fit.target_names} 个目标股票里 ${fit.below_lot_names} 个不足一手`,
    heldWeightLine(fit.below_lot_weight, ''),
  ]
  const capital = fit.capital_fit_share
  if (capital > 0 && capital > fit.equity) {
    lines.push(capitalLine(capital, fit.fit_share, [`这次调仓按 ${whole(fit.equity)} 规划`]))
  }
  return lines
}

/**
 * The lot-fit note on a paper rebalance in one line, for the row of the daily cycle's
 * report: what the lots kept out of the book. Empty while there is nothing to state.
 */
export function paperLotFitLine(fit: PaperLotFit | null): string {
  if (fit === null) return ''
  if (fit.target_names === 0) {
    return '没有股票带目标权重,所以这次调仓什么都没买。'
  }
  if (!paperLotsHeldNamesBack(fit)) return ''
  return `整手取舍让 ${fit.target_names} 个目标股票里的 ${fit.below_lot_names} 个没有进入持仓;${percent(fit.below_lot_weight)} 的资金留在了现金里。`
}

/**
 * The lines of the note on the minimum trade amount at a paper rebalance, in the
 * backtest note's words. Empty while the minimum kept no target name out of the book,
 * and without a reading it can read.
 */
export function paperMinimumTradeLines(fit: PaperLotFit | null): string[] {
  const minimum = statedMinimum(fit)
  if (minimum === null || fit === null) return []
  return [minimumTitle(minimum.min_trade_notional, fit.target_names, minimum.below_min_names), belowMinimumLine(minimum.below_min_weight, '')]
}

/**
 * The note on the minimum trade amount in one line, for the row of the daily cycle's
 * report: what the minimum kept out of the book. '' while there is nothing to state.
 */
export function paperMinimumTradeLine(fit: PaperLotFit | null): string {
  const minimum = statedMinimum(fit)
  if (minimum === null || fit === null) return ''
  return `最小交易金额 ${plain(minimum.min_trade_notional)} 让 ${fit.target_names} 个目标股票里的 ${minimum.below_min_names} 个在未持有时没有开仓;${percent(minimum.below_min_weight)} 的资金留在了现金里。`
}

/** What a paper rebalance's reading states about the minimum trade amount, once it states enough to be shown. */
function statedMinimum(fit: PaperLotFit | null): MinimumReading | null {
  if (fit === null || fit.target_names === 0) return null
  const { min_trade_notional, below_min_names, below_min_weight } = fit
  if (min_trade_notional === undefined || below_min_names === undefined) return null
  if (below_min_weight === undefined || !paperMinimumHeldNamesBack(fit)) return null
  return { min_trade_notional, below_min_names, below_min_weight }
}

/**
 * A warm-up count is a whole number from 0 to one past the idle count: the backend counts
 * it on signal dates and the idle count on executed rebalances, and a last signal date
 * without a next bar is counted by the one and not by the other. A result that states
 * none is read as none.
 */
function isWarmup(value: unknown, idle: number): boolean {
  if (value === undefined) return true
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= idle + 1
}

/** The lines of the all-cash note, empty when every rebalance had a target. */
export function cashTargetLines(summary: LotFitSummary): string[] {
  const idle = summary.idle_rebalances
  if (idle <= 0) return []
  const first = summary.first_target_date
  const warmup = summary.warmup_rebalances ?? 0
  const warming =
    warmup >= idle
      ? '每次都是所有策略还在预热:策略要等历史长度够用才会给出目标。'
      : warmup > 0
        ? `其中 ${warmup} 次是所有策略还在预热:策略要等历史长度够用才会给出目标。`
        : ''
  return [
    `目标全为现金的调仓 · ${idle} / ${summary.rebalances} 次`,
    first === null
      ? '没有哪次调仓有股票带目标权重,所以什么都没买。'
      : `这几次调仓没有股票带目标权重,所以什么都没买。${warming}第一次带持仓目标的调仓在 ${first} 执行。`,
  ]
}

export function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}

export function percent(share: number): string {
  return `${(share * 100).toFixed(2)}%`
}

/** An amount with thousands separators and the digits it was written with. */
function plain(value: number): string {
  return value.toLocaleString('en-US')
}

/** `(18 次有目标的调仓平均)`: the rebalances a readout's averages cover. */
function averageScope(summary: LotFitSummary): string {
  const withTarget = summary.rebalances - summary.idle_rebalances
  return summary.idle_rebalances > 0
    ? `(${withTarget} 次有目标的调仓平均)`
    : `(${summary.rebalances} 次调仓平均)`
}

/** Equity as a whole number with thousands separators, the form the capital field takes. */
function whole(amount: number): string {
  return Math.round(amount).toLocaleString('en-US')
}

// The sentences the backtest's note and a paper rebalance's note share, each with a
// `scope` or `scope` lines that say which book and which rebalances it speaks for.

/** ` · 每手 100 股`; nothing where the lot size is not on record. */
export function lotsClause(lotSize: number | null): string {
  return lotSize === null ? '' : ` · 每手 ${lotSize} 股`
}

/** The minimum trade amount, and how many of the target names are below it. */
function minimumTitle(minimum: number, names: number, below: number): string {
  return `最小交易金额 ${plain(minimum)} · ${names} 个目标股票里 ${below} 个低于它`
}

/** The target weight that stayed in cash, and the share of equity it makes. */
function heldWeightLine(weight: number, scope: string): string {
  return `它们的目标权重占资金 ${percent(weight)}${scope},留在了现金里:不足一手的目标不买入。`
}

/** The target weight the minimum trade amount kept out, where it stayed in cash, and why. */
function belowMinimumLine(weight: number, scope: string): string {
  return `它们的目标权重占资金 ${percent(weight)}${scope},在该股票未持有时留在现金里:低于最小交易金额的仓位不开仓。`
}

/** The equity at which lots would have kept a small share of the target weight out. */
function capitalLine(capital: number, share: number, scope: string[]): string {
  const tail = scope.length === 0 ? '' : `(${scope.join(';')})`
  return `资金大约 ${whole(capital)} 时,整手取舍只会让不到 ${Math.round((1 - share) * 100)}% 的目标权重落空${tail}。`
}
