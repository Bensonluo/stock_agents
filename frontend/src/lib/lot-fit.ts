// The lot-fit readout of a portfolio backtest, as the backend writes it: `lot_fit` on a
// research response (app/quant/portfolio/lot_fit.py). Whole lots keep a name out of the
// book when its target is worth less than one lot. The readout states how much of the
// target that left in cash, and the equity at which it would have left little out.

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

/** Lot size and starting capital of the run that wrote a manifest. */
export interface LotFitRun {
  lotSize: number | null
  initialCash: number | null
}

// A readout is stated while lots kept at least this many target names out per
// rebalance on average; below it the weight left in cash is a rounding error of the book.
const MIN_NAMES_HELD_BACK = 1

const COUNTS = [
  'rebalances',
  'idle_rebalances',
  'avg_target_names',
  'avg_below_lot_names',
  'avg_below_lot_weight',
  'capital_fit_share_max',
] as const

const LAST_NUMBERS = [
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

/** The amounts named in `keys`, or null when one is missing, negative or not finite. */
function readAmounts(raw: Record<string, unknown>, keys: ReadonlyArray<string>): Record<string, number> | null {
  const amounts: Record<string, number> = {}
  for (const key of keys) {
    if (!isAmount(raw[key])) return null
    amounts[key] = raw[key]
  }
  return amounts
}

/** The last row: null when the run had no target, undefined when the row does not read. */
function readLast(raw: unknown): LotFitLast | null | undefined {
  if (raw === null) return null
  if (!isObject(raw) || typeof raw.date !== 'string') return undefined
  const amounts = readAmounts(raw, LAST_NUMBERS)
  if (amounts === null) return undefined
  return {
    date: raw.date,
    target_names: amounts.target_names,
    target_gross: amounts.target_gross,
    below_lot_names: amounts.below_lot_names,
    below_lot_weight: amounts.below_lot_weight,
    capital_full_fit: amounts.capital_full_fit,
    capital_fit_share: amounts.capital_fit_share,
  }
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
  if (typeof fit_share !== 'number' || !(fit_share > 0 && fit_share < 1)) return null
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

/**
 * The lines of the lot-fit note: its header, then one line on the weight left in
 * cash, then one on the equity at which lots would have kept little of the target
 * out. The last line comes only while more equity would have changed the book.
 */
export function lotFitLines(summary: LotFitSummary, run: LotFitRun): string[] {
  // Floored, so the two averages keep their order.
  const below = Math.floor(summary.avg_below_lot_names)
  const names = Math.floor(summary.avg_target_names)
  const lots = run.lotSize === null ? '' : ` · lots of ${count(run.lotSize, 'share')}`
  const withTarget = summary.rebalances - summary.idle_rebalances
  const average =
    summary.idle_rebalances > 0
      ? `on average over the ${count(withTarget, 'rebalance')} that had a target`
      : `on average over ${count(summary.rebalances, 'rebalance')}`
  const lines = [
    `Lot Fit${lots} · ${below} of ${names} target names below one lot`,
    `Their target weight, ${percent(summary.avg_below_lot_weight)} of equity ${average}, stayed in cash: a target worth less than one lot buys no shares.`,
  ]
  const capital = summary.capital_fit_share_max
  if (capital > 0 && (run.initialCash === null || capital > run.initialCash)) {
    const started =
      run.initialCash === null ? '' : `; this run started from ${whole(run.initialCash)}`
    lines.push(
      `With about ${whole(capital)} of equity, lots would have kept under ${Math.round((1 - summary.fit_share) * 100)}% of the target weight out at every rebalance${started}.`
    )
  }
  return lines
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
