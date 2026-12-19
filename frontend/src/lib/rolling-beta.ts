// The rolling beta of an equity curve against a benchmark, as pyfolio's tear
// sheet plots it: each window of bars read the way the run's whole beta is.

/** Half and a whole trading year, the two windows pyfolio plots. */
export const ROLLING_BETA_WINDOWS = [126, 252] as const

export interface RollingBetaPoint {
  date: string
  beta: number
}

type Priced = { date: string; equity: number; benchmark?: number }

/**
 * The beta of each window of `window` bar returns, dated at the bar the window
 * ends on: the covariance of the run's returns with the benchmark's over the
 * benchmark's variance. Only the bars the two curves share are read. A window
 * whose benchmark returns do not move is left out, and a curve without one
 * whole window states nothing.
 */
export function buildRollingBeta(
  points: ReadonlyArray<Priced>,
  window: number = ROLLING_BETA_WINDOWS[0],
): RollingBetaPoint[] {
  const closes = points.filter(
    (point) =>
      Number.isFinite(point.equity) &&
      point.equity > 0 &&
      typeof point.benchmark === 'number' &&
      Number.isFinite(point.benchmark) &&
      point.benchmark > 0,
  )
  if (window < 2 || closes.length < window + 1) return []

  const own: number[] = []
  const market: number[] = []
  for (let i = 1; i < closes.length; i += 1) {
    own.push(closes[i].equity / closes[i - 1].equity - 1)
    market.push(closes[i].benchmark! / closes[i - 1].benchmark! - 1)
  }

  const out: RollingBetaPoint[] = []
  for (let end = window; end <= own.length; end += 1) {
    const a = own.slice(end - window, end)
    const b = market.slice(end - window, end)
    const meanA = a.reduce((sum, value) => sum + value, 0) / window
    const meanB = b.reduce((sum, value) => sum + value, 0) / window
    let covariance = 0
    let variance = 0
    for (let i = 0; i < window; i += 1) {
      covariance += (a[i] - meanA) * (b[i] - meanB)
      variance += (b[i] - meanB) ** 2
    }
    if (variance <= 0) continue
    const beta = covariance / variance
    if (Number.isFinite(beta)) out.push({ date: closes[end].date, beta })
  }
  return out
}
