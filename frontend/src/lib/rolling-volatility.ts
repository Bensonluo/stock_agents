// The rolling volatility of an equity curve, as pyfolio plots it: each window
// of bars read the way the run's whole volatility is read.

/** Half a trading year, the window pyfolio plots. */
export const ROLLING_VOLATILITY_WINDOW = 126

const TRADING_DAYS_PER_YEAR = 252

export interface RollingVolatilityPoint {
  date: string
  vol: number
  /** The benchmark's own reading at the same window; absent without a benchmark. */
  benchmarkVol?: number
}

/** The bar returns of a curve, dropping the marks a ratio cannot read. */
function barReturns(values: ReadonlyArray<number>): number[] {
  const closes = values.filter((value) => Number.isFinite(value) && value > 0)
  const out: number[] = []
  for (let i = 1; i < closes.length; i += 1) out.push(closes[i] / closes[i - 1] - 1)
  return out
}

/** The sample standard deviation of a slice of returns, annualized. */
function windowVolatility(slice: ReadonlyArray<number>): number {
  const n = slice.length
  const mean = slice.reduce((sum, value) => sum + value, 0) / n
  const variance = slice.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (n - 1)
  return Math.sqrt(variance) * Math.sqrt(TRADING_DAYS_PER_YEAR)
}

/**
 * The annualized volatility of each window of `window` bar returns, dated at
 * the bar the window ends on. A window whose returns do not move reads zero,
 * and a curve without one whole window states nothing.
 */
export function buildRollingVolatility(
  points: ReadonlyArray<{ date: string; equity: number; benchmark?: number | null }>,
  window: number = ROLLING_VOLATILITY_WINDOW,
): RollingVolatilityPoint[] {
  if (window < 2 || points.length < window + 1) return []

  const closes = points.map((point) => point.equity)
  const returns = barReturns(closes)
  // A dropped mark would date the windows wrongly, so the run's curve is held to its own marks.
  if (closes.filter((value) => Number.isFinite(value) && value > 0).length !== closes.length) return []

  // The benchmark is read on the run's windows: a benchmark mark that cannot
  // be read leaves that window without a benchmark reading.
  const benchmarkReturns = points.slice(1).map((point, i) => {
    const previous = points[i].benchmark
    const current = point.benchmark
    if (previous == null || current == null || !Number.isFinite(previous) || previous <= 0) return null
    if (!Number.isFinite(current) || current <= 0) return null
    return current / previous - 1
  })
  const benchmarkAt = (end: number): number | undefined => {
    const slice = benchmarkReturns.slice(end - window, end)
    return slice.length === window && slice.every((value): value is number => value !== null)
      ? windowVolatility(slice)
      : undefined
  }

  const out: RollingVolatilityPoint[] = []
  for (let end = window; end <= returns.length; end += 1) {
    const vol = windowVolatility(returns.slice(end - window, end))
    if (!Number.isFinite(vol)) continue
    const benchmarkVol = benchmarkAt(end)
    out.push({ date: points[end].date, vol, ...(benchmarkVol === undefined ? {} : { benchmarkVol }) })
  }
  return out
}
