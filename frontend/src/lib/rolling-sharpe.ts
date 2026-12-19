// The rolling Sharpe ratio of an equity curve, as QuantStats plots it: each
// window of bars read the way the run's whole Sharpe is read.

/** Half a trading year, the window QuantStats plots by default. */
export const ROLLING_SHARPE_WINDOW = 126

const TRADING_DAYS_PER_YEAR = 252

export interface RollingSharpePoint {
  date: string
  sharpe: number
}

/**
 * The annualized Sharpe ratio of each window of `window` bar returns, dated
 * at the bar the window ends on. A window whose returns do not move is left
 * out (nothing to stand a ratio against), and a curve without one whole
 * window states nothing.
 */
export function buildRollingSharpe(
  points: ReadonlyArray<{ date: string; equity: number }>,
  window: number = ROLLING_SHARPE_WINDOW,
): RollingSharpePoint[] {
  const closes = points.filter((point) => Number.isFinite(point.equity) && point.equity > 0)
  if (window < 2 || closes.length < window + 1) return []

  const returns: number[] = []
  for (let i = 1; i < closes.length; i += 1) {
    returns.push(closes[i].equity / closes[i - 1].equity - 1)
  }

  const out: RollingSharpePoint[] = []
  for (let end = window; end <= returns.length; end += 1) {
    const slice = returns.slice(end - window, end)
    const mean = slice.reduce((sum, value) => sum + value, 0) / window
    const variance = slice.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (window - 1)
    if (variance <= 0) continue
    const sharpe = (mean / Math.sqrt(variance)) * Math.sqrt(TRADING_DAYS_PER_YEAR)
    if (Number.isFinite(sharpe)) out.push({ date: closes[end].date, sharpe })
  }
  return out
}
