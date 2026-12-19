export const PERIOD_RETURN_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const

/** Years a period return table states; older years of a long run are counted, not listed. */
export const PERIOD_RETURN_MAX_YEARS = 15

export type PeriodPoint = { date: string; equity: number }

export type PeriodYear = {
  year: number
  /** Calendar-month returns, January first; a month the run does not touch reads null. */
  months: (number | null)[]
  /** The year's return compounded over the months the run touched. */
  total: number | null
}

export type PeriodReturns = {
  years: PeriodYear[]
  /** Years before the listed ones that the table leaves out. */
  droppedYears: number
}

const INVALID_EQUITY = new Set([0])

function readDate(date: string): { year: number; month: number } | null {
  const match = /^(\d{4})-(\d{2})/.exec(date)
  if (!match) return null
  const month = Number(match[2])
  if (month < 1 || month > 12) return null
  return { year: Number(match[1]), month: month - 1 }
}

function readEquity(equity: number): number | null {
  if (!Number.isFinite(equity) || INVALID_EQUITY.has(equity)) return null
  return equity
}

/**
 * Reads calendar month and year returns off an equity curve: each month is
 * the close of its last bar against the close before the month, so no bar
 * inside a month is double counted and a month the run does not touch is
 * left empty rather than read as zero.
 */
export function buildPeriodReturns(points: PeriodPoint[]): PeriodReturns | null {
  const closes = new Map<string, { key: { year: number; month: number }; equity: number }>()
  let first: number | null = null
  for (const point of points) {
    const equity = readEquity(point.equity)
    const key = readDate(point.date)
    if (!equity || !key) continue
    if (first === null) first = equity
    closes.set(`${key.year}-${key.month}`, { key, equity })
  }
  if (first === null || closes.size < 1) return null

  const byYear = new Map<number, (number | null)[]>()
  let previous = first
  for (const close of closes.values()) {
    const monthReturn = close.equity / previous - 1
    previous = close.equity
    const months = byYear.get(close.key.year) ?? Array<number | null>(12).fill(null)
    months[close.key.month] = monthReturn
    byYear.set(close.key.year, months)
  }

  const all = [...byYear.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([year, months]) => {
      let compounded: number | null = null
      for (const value of months) {
        if (value === null) continue
        compounded = (compounded === null ? 1 + value : compounded * (1 + value)) as number
      }
      return { year, months, total: compounded === null ? null : compounded - 1 }
    })
  const droppedYears = Math.max(0, all.length - PERIOD_RETURN_MAX_YEARS)
  return { years: all.slice(droppedYears), droppedYears }
}
