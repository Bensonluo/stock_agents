// The lot-fit readout as the backend writes it (app/quant/portfolio/lot_fit.py). Whole
// lots keep a name out of the book when its target is worth less than one lot. A
// backtest's `lot_fit` summarises what that did over its rebalances; a paper rebalance
// carries the reading of its own target. Both state how much of the target that left in
// cash, and the equity at which it would have left little out.

// What whole lots did to one target: the six amounts every reading carries.
export interface LotFitReading {
  target_names: number
  target_gross: number
  below_lot_names: number
  below_lot_weight: number
  capital_full_fit: number
  capital_fit_share: number
}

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
// its book; below it the weight left in cash is a rounding error of the book.
const MIN_NAMES_HELD_BACK = 1

const COUNTS = [
  'rebalances',
  'idle_rebalances',
  'avg_target_names',
  'avg_below_lot_names',
  'avg_below_lot_weight',
  'capital_fit_share_max',
] as const

const READING_NUMBERS = [
  'target_names',
  'target_gross',
  'below_lot_names',
  'below_lot_weight',
  'capital_full_fit',
  'capital_fit_share',
] as const

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isAmount(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

/** The share of the target weight a reading's capital makes affordable: below one and above none. */
function isFitShare(value: unknown): value is number {
  return typeof value === 'number' && value > 0 && value < 1
}

/** The amounts named in `keys`, or null when one is missing, negative or not finite. */
function readAmounts(raw: Record<string, unknown>, keys: ReadonlyArray<string>): Record<string, number> | null {
  const amounts: Record<string, number> = {}
  for (const key of keys) {
    if (!isAmount(raw[key])) return null
    amounts[key] = raw[key]
  }
  return amounts
}

/** The six amounts of one reading, or undefined when one is missing or not an amount. */
function readReading(raw: Record<string, unknown>): LotFitReading | undefined {
  const amounts = readAmounts(raw, READING_NUMBERS)
  if (amounts === null) return undefined
  return {
    target_names: amounts.target_names,
    target_gross: amounts.target_gross,
    below_lot_names: amounts.below_lot_names,
    below_lot_weight: amounts.below_lot_weight,
    capital_full_fit: amounts.capital_full_fit,
    capital_fit_share: amounts.capital_fit_share,
  }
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
  const { fit_share, first_target_date, last } = raw
  if (amounts === null) return null
  if (!isFitShare(fit_share)) return null
  if (first_target_date !== null && typeof first_target_date !== 'string') return null
  const lastRow = readLast(last)
  if (lastRow === undefined) return null
  if (amounts.idle_rebalances > amounts.rebalances) return null
  return {
    rebalances: amounts.rebalances,
    idle_rebalances: amounts.idle_rebalances,
    fit_share,
    first_target_date,
    avg_target_names: amounts.avg_target_names,
    avg_below_lot_names: amounts.avg_below_lot_names,
    avg_below_lot_weight: amounts.avg_below_lot_weight,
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

/**
 * The lines of the lot-fit note: its header, then one line on the weight left in
 * cash, then one on the equity at which lots would have kept little of the target
 * out. The last line comes only while more equity would have changed the book.
 */
export function lotFitLines(summary: LotFitSummary, run: LotFitRun): string[] {
  // Floored, so the two averages keep their order.
  const below = Math.floor(summary.avg_below_lot_names)
  const names = Math.floor(summary.avg_target_names)
  const withTarget = summary.rebalances - summary.idle_rebalances
  const average =
    summary.idle_rebalances > 0
      ? `on average over the ${count(withTarget, 'rebalance')} that had a target`
      : `on average over ${count(summary.rebalances, 'rebalance')}`
  const lines = [
    `Lot Fit${lotsClause(run.lotSize)} · ${below} of ${names} target names below one lot`,
    heldWeightLine(summary.avg_below_lot_weight, ` ${average}`),
  ]
  const capital = summary.capital_fit_share_max
  if (capital > 0 && (run.initialCash === null || capital > run.initialCash)) {
    const started =
      run.initialCash === null ? '' : `; this run started from ${whole(run.initialCash)}`
    lines.push(capitalLine(capital, summary.fit_share, ` at every rebalance${started}`))
  }
  return lines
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
    return ['All-cash Target', 'No name carried a target weight, so nothing was bought.']
  }
  if (!paperLotsHeldNamesBack(fit)) return []
  const lines = [
    `Lot Fit${lotsClause(fit.lot_size)} · ${fit.below_lot_names} of ${count(fit.target_names, 'target name')} below one lot`,
    heldWeightLine(fit.below_lot_weight, ''),
  ]
  const capital = fit.capital_fit_share
  if (capital > 0 && capital > fit.equity) {
    lines.push(
      capitalLine(capital, fit.fit_share, `; this rebalance was planned at ${whole(fit.equity)}`)
    )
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
    return 'No name carried a target weight at this rebalance, so nothing was bought.'
  }
  if (!paperLotsHeldNamesBack(fit)) return ''
  return `Lots kept ${fit.below_lot_names} of ${count(fit.target_names, 'target name')} out of the book; ${percent(fit.below_lot_weight)} of equity stayed in cash.`
}

/** The lines of the all-cash note, empty when every rebalance had a target. */
export function cashTargetLines(summary: LotFitSummary): string[] {
  const idle = summary.idle_rebalances
  if (idle <= 0) return []
  const first = summary.first_target_date
  return [
    `All-cash Targets · ${idle} of ${count(summary.rebalances, 'rebalance')}`,
    first === null
      ? 'No name carried a target weight at any rebalance, so nothing was bought.'
      : `No name carried a target weight at those rebalances, so nothing was bought. The first rebalance with a target for positions was executed on ${first}.`,
  ]
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}

function percent(share: number): string {
  return `${(share * 100).toFixed(2)}%`
}

/** Equity as a whole number with thousands separators, the form the capital field takes. */
function whole(amount: number): string {
  return Math.round(amount).toLocaleString('en-US')
}

// The sentences the backtest's note and a paper rebalance's note share, each with a
// `scope` or `tail` that says which book and which rebalances it speaks for.

/** ` · lots of 100 shares`; nothing where the lot size is not on record. */
function lotsClause(lotSize: number | null): string {
  return lotSize === null ? '' : ` · lots of ${count(lotSize, 'share')}`
}

/** The target weight that stayed in cash, and the share of equity it makes. */
function heldWeightLine(weight: number, scope: string): string {
  return `Their target weight, ${percent(weight)} of equity${scope}, stayed in cash: a target worth less than one lot buys no shares.`
}

/** The equity at which lots would have kept a small share of the target weight out. */
function capitalLine(capital: number, share: number, tail: string): string {
  return `With about ${whole(capital)} of equity, lots would have kept under ${Math.round((1 - share) * 100)}% of the target weight out${tail}.`
}
