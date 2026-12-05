// The capital-fit readout as the backend writes it (app/quant/portfolio/capital_fit.py).
// Whole lots keep a name out of a book built from cash when its target is worth less
// than one lot. With the fit on, a rebalance keeps the names the equity can hold in
// lots and scales them up to the weight the whole target asked for, under a cap on
// one kept name. A backtest's `capital_fit` summarises what that did over its
// rebalances; a paper rebalance carries the reading of its own target. Both state
// how many names were kept, what they carried of the target's weight, and the cap.

import { count, isAmount, isObject, lotsClause, percent, readAmounts, type LotFitRun } from './lot-fit'

// What the fit did to one target: the names it held and kept, the weight each of the
// two carries, and the cap on one kept name.
export interface CapitalFitReading {
  target_names: number
  kept_names: number
  target_gross: number
  kept_weight: number
  gross: number
  scale: number
  capped_names: number
  max_weight: number
}

// What the fit did to the target at the last rebalance that had one.
export interface CapitalFitLast extends CapitalFitReading {
  date: string
}

// The capital-fit readout of a backtest, as the backend writes it. Its averages cover
// the rebalances whose target held a position; the others are counted in
// `idle_rebalances`. It sits beside `metrics` rather than inside it because `metrics`
// holds numbers only.
export interface CapitalFitSummary {
  rebalances: number
  idle_rebalances: number
  max_weight: number
  first_target_date: string | null
  avg_target_names: number
  avg_kept_names: number
  avg_kept_share: number
  avg_scale: number
  avg_gross: number
  capped_names_total: number
  last: CapitalFitLast | null
}

// What a backtest carries under `capital_fit`: the switch alone when the rule did not run.
export type CapitalFitReadout = { applied: false } | ({ applied: true } & CapitalFitSummary)

// The reading of one paper rebalance: `capital_fit` on a rebalance response and on an
// account's daily-cycle report. The equity and the lot size come beside the amounts,
// because the same target keeps other names at another equity level or under another
// board lot. Null when the rule did not run at that rebalance; absent on older rows.
export interface PaperCapitalFit extends CapitalFitReading {
  equity: number
  lot_size: number
}

const READING_AMOUNTS = [
  'target_names',
  'kept_names',
  'target_gross',
  'kept_weight',
  'gross',
  'scale',
  'capped_names',
  'max_weight',
] as const

const READING_COUNTS = ['target_names', 'kept_names', 'capped_names'] as const

const SUMMARY_AMOUNTS = [
  'rebalances',
  'idle_rebalances',
  'max_weight',
  'avg_target_names',
  'avg_kept_names',
  'avg_kept_share',
  'avg_scale',
  'avg_gross',
  'capped_names_total',
] as const

const SUMMARY_COUNTS = ['rebalances', 'idle_rebalances', 'capped_names_total'] as const

const SUMMARY_AVERAGES = [
  'avg_target_names',
  'avg_kept_names',
  'avg_kept_share',
  'avg_scale',
  'avg_gross',
] as const

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

/** The cap on one kept name: above none and up to the whole equity. */
function isMaxWeight(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 && value <= 1
}

function allCounts<K extends string>(amounts: Record<K, number>, keys: ReadonlyArray<K>): boolean {
  return keys.every((key) => isCount(amounts[key]))
}

/**
 * The amounts of one reading, or null when one is missing or of another kind, or when
 * they disagree: more names kept than the target held, names kept with no weight to
 * hold them with, or a weight where no name was kept.
 */
function readReading(raw: Record<string, unknown>): CapitalFitReading | null {
  const amounts = readAmounts(raw, READING_AMOUNTS)
  if (amounts === null || !allCounts(amounts, READING_COUNTS)) return null
  if (!isMaxWeight(amounts.max_weight)) return null
  if (amounts.kept_names > amounts.target_names) return null
  const kept = amounts.kept_names > 0
  if (amounts.target_names > 0 && amounts.target_gross <= 0) return null
  if (kept !== (amounts.kept_weight > 0)) return null
  if (kept !== (amounts.gross > 0)) return null
  if (kept !== (amounts.scale > 0)) return null
  return amounts
}

/** The last row: null when the run had no target, undefined when the row does not read. */
function readLast(raw: unknown): CapitalFitLast | null | undefined {
  if (raw === null) return null
  if (!isObject(raw) || typeof raw.date !== 'string') return undefined
  const reading = readReading(raw)
  if (reading === null) return undefined
  return { date: raw.date, ...reading }
}

/**
 * The readout as the backend writes it, or null when the rule did not run, when the
 * readout is absent or has a field missing or of another kind, and when its counts
 * disagree: it is left out rather than shown half-read. The `applied` switch is not
 * part of what is returned.
 */
export function readCapitalFit(raw: unknown): CapitalFitSummary | null {
  if (!isObject(raw) || raw.applied !== true) return null
  const amounts = readAmounts(raw, SUMMARY_AMOUNTS)
  if (amounts === null || !allCounts(amounts, SUMMARY_COUNTS)) return null
  if (!isMaxWeight(amounts.max_weight)) return null
  const { first_target_date, last } = raw
  if (first_target_date !== null && typeof first_target_date !== 'string') return null
  const lastRow = readLast(last)
  if (lastRow === undefined) return null
  if (amounts.idle_rebalances > amounts.rebalances) return null
  if (amounts.avg_kept_names > amounts.avg_target_names) return null
  // The averages cover the rebalances that had a target. There was one when the last
  // row and the first date are on record, and only then.
  const withTarget = amounts.rebalances - amounts.idle_rebalances
  const hadTarget = lastRow !== null
  if (hadTarget !== withTarget > 0) return null
  if (hadTarget !== (first_target_date !== null)) return null
  // No rebalance had a target, so nothing was fitted: the averages state none.
  if (!hadTarget && amounts.capped_names_total !== 0) return null
  if (!hadTarget && !SUMMARY_AVERAGES.every((key) => amounts[key] === 0)) return null
  return {
    rebalances: amounts.rebalances,
    idle_rebalances: amounts.idle_rebalances,
    max_weight: amounts.max_weight,
    first_target_date,
    avg_target_names: amounts.avg_target_names,
    avg_kept_names: amounts.avg_kept_names,
    avg_kept_share: amounts.avg_kept_share,
    avg_scale: amounts.avg_scale,
    avg_gross: amounts.avg_gross,
    capped_names_total: amounts.capped_names_total,
    last: lastRow,
  }
}

/**
 * The reading of one paper rebalance as the backend writes it, or null when it is
 * absent or has a field missing or of another kind: it is left out rather than shown
 * half-read. A reading whose counts disagree does not read either.
 */
export function readPaperCapitalFit(raw: unknown): PaperCapitalFit | null {
  if (!isObject(raw)) return null
  const reading = readReading(raw)
  if (reading === null) return null
  const { equity, lot_size } = raw
  if (typeof lot_size !== 'number' || !Number.isInteger(lot_size) || lot_size <= 0) return null
  if (!isAmount(equity) || equity <= 0) return null
  return { ...reading, equity, lot_size }
}

/**
 * The lines of the capital-fit note on a backtest: its header, then one line on what
 * the kept names carried, then one on the cap on a kept name. Empty for a run whose
 * every rebalance had a target of cash alone.
 */
export function capitalFitLines(summary: CapitalFitSummary, run: LotFitRun): string[] {
  if (summary.last === null) return []
  // Floored, so the two averages keep their order.
  const kept = Math.floor(summary.avg_kept_names)
  const names = Math.floor(summary.avg_target_names)
  const lines = [
    `Capital Fit${lotsClause(run.lotSize)} · ${kept} of ${count(names, 'target name')} kept on average`,
  ]
  if (summary.avg_kept_names === 0) {
    lines.push(
      'No target name could be held in lots at this equity on average, so every fitted book was cash alone.'
    )
    return lines
  }
  lines.push(
    `The kept names carried ${percent(summary.avg_kept_share)} of the target's weight on average and were scaled up by ${summary.avg_scale.toFixed(2)}, to ${percent(summary.avg_gross)} of equity.`
  )
  lines.push(
    capLine(summary.max_weight, summary.capped_names_total, ' over the run; a name counts once a rebalance')
  )
  return lines
}

/**
 * The lines of the capital-fit note on a paper rebalance, in the backtest note's
 * words: its header, then one line on what the kept names carried, then one on the
 * cap on a kept name. Empty without a reading it can read, and for a target of cash
 * alone, which the fit had no name to work on.
 */
export function paperCapitalFitLines(fit: PaperCapitalFit | null): string[] {
  if (fit === null || fit.target_names === 0) return []
  const lines = [
    `Capital Fit${lotsClause(fit.lot_size)} · ${fit.kept_names} of ${count(fit.target_names, 'target name')} kept`,
  ]
  if (fit.kept_names === 0) {
    lines.push(
      'No target name could be held in lots at this equity, so the fitted book is cash alone.'
    )
    return lines
  }
  lines.push(
    `The kept names carried ${percent(fit.kept_weight / fit.target_gross)} of the target's weight and were scaled up by ${fit.scale.toFixed(2)}, to ${percent(fit.gross)} of equity.`
  )
  lines.push(capLine(fit.max_weight, fit.capped_names, ''))
  return lines
}

/**
 * The capital-fit note on a paper rebalance in one line, for the row of the daily
 * cycle's report: what the fit kept of the target. Empty while there is nothing to state.
 */
export function paperCapitalFitLine(fit: PaperCapitalFit | null): string {
  if (fit === null || fit.target_names === 0) return ''
  if (fit.kept_names === 0) {
    return `The capital fit kept none of the ${count(fit.target_names, 'target name')}: none could be held in lots at this equity, so the fitted book was cash alone.`
  }
  return `The capital fit kept ${fit.kept_names} of ${count(fit.target_names, 'target name')} and scaled them up by ${fit.scale.toFixed(2)} to ${percent(fit.gross)} of equity; the kept names carried ${percent(fit.kept_weight / fit.target_gross)} of the target's weight.`
}

/** The cap on one kept name, and whether it cut any name down to it. */
function capLine(maxWeight: number, cappedNames: number, tail: string): string {
  if (cappedNames === 0) return `No kept name was cut to the cap of ${percent(maxWeight)} of equity.`
  return `The cap of ${percent(maxWeight)} of equity cut ${count(cappedNames, 'kept name')} down to it${tail}.`
}
