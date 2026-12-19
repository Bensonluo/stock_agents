// How many of a run's whole calendar day, week, month, quarter and year made
// money, the way a tearsheet's return table states the share of periods that
// gained. A period that broke even counts as not winning; a period the run
// opens or closes inside is left out by the backend.

/** The metrics a result states; only the nested win_periods is read here. */
export type WinPeriodMetrics = { win_periods?: unknown }

export type WinPeriodRow = {
  length: string
  win: string
  /** Null when the result carries no benchmark count at this length. */
  benchmarkWin: string | null
}

const LENGTHS: [string, string][] = [
  ['D', 'Day'],
  ['W', 'Week'],
  ['M', 'Month'],
  ['Q', 'Quarter'],
  ['Y', 'Year'],
]

type Count = { wins: number; periods: number }

function count(record: unknown): Count | null {
  if (record === null || typeof record !== 'object') return null
  const row = record as Record<string, unknown>
  const { wins, periods } = row
  if (
    typeof wins !== 'number' ||
    !Number.isInteger(wins) ||
    typeof periods !== 'number' ||
    !Number.isInteger(periods) ||
    periods <= 0
  ) {
    return null
  }
  return { wins, periods }
}

function cell(reading: Count): string {
  return `${((reading.wins / reading.periods) * 100).toFixed(1)}% (${reading.wins} of ${reading.periods})`
}

/** One row per length that states a count; null when none does. */
export function readWinPeriods(metrics: WinPeriodMetrics): WinPeriodRow[] | null {
  const table = metrics.win_periods
  if (table === null || typeof table !== 'object') return null
  const rows: WinPeriodRow[] = []
  for (const [key, length] of LENGTHS) {
    const record = (table as Record<string, unknown>)[key]
    const run = count(record)
    if (!run) continue
    const benchmark = count((record as Record<string, unknown>).benchmark)
    rows.push({ length, win: cell(run), benchmarkWin: benchmark ? cell(benchmark) : null })
  }
  return rows.length > 0 ? rows : null
}
