// The best and the worst calendar day, week, month, quarter and year of a run,
// each compounded over its period and named by its calendar slot, as a
// tearsheet's return-quantile table states them. A period the run opens or
// closes inside is left out by the backend, so a short run states fewer rows.

/** The metrics a result states; only the nested period_extremes is read here. */
export type PeriodMetrics = { period_extremes?: unknown }

export type PeriodExtremeRow = {
  length: string
  best: string
  worst: string
  /** Null when the result carries no benchmark reading at this length. */
  benchmarkBest: string | null
  benchmarkWorst: string | null
}

const LENGTHS: [string, string][] = [
  ['D', 'Day'],
  ['W', 'Week'],
  ['M', 'Month'],
  ['Q', 'Quarter'],
  ['Y', 'Year'],
]

type Reading = { best: number; worst: number; bestPeriod: string; worstPeriod: string }

function reading(record: unknown): Reading | null {
  if (record === null || typeof record !== 'object') return null
  const row = record as Record<string, unknown>
  const { best, worst, best_period, worst_period } = row
  if (
    typeof best !== 'number' ||
    !Number.isFinite(best) ||
    typeof worst !== 'number' ||
    !Number.isFinite(worst) ||
    typeof best_period !== 'string' ||
    typeof worst_period !== 'string'
  ) {
    return null
  }
  return { best, worst, bestPeriod: best_period, worstPeriod: worst_period }
}

function cell(value: number, period: string): string {
  const sign = value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}% (${period})`
}

function one(record: unknown): Omit<PeriodExtremeRow, 'length'> | null {
  const run = reading(record)
  if (!run) return null
  const benchmark = reading((record as Record<string, unknown>).benchmark)
  return {
    best: cell(run.best, run.bestPeriod),
    worst: cell(run.worst, run.worstPeriod),
    benchmarkBest: benchmark ? cell(benchmark.best, benchmark.bestPeriod) : null,
    benchmarkWorst: benchmark ? cell(benchmark.worst, benchmark.worstPeriod) : null,
  }
}

/** One row per length that states a reading; null when none does. */
export function readPeriodExtremes(metrics: PeriodMetrics): PeriodExtremeRow[] | null {
  const table = metrics.period_extremes
  if (table === null || typeof table !== 'object') return null
  const rows: PeriodExtremeRow[] = []
  for (const [key, length] of LENGTHS) {
    const row = one((table as Record<string, unknown>)[key])
    if (row) rows.push({ length, ...row })
  }
  return rows.length > 0 ? rows : null
}
