// The invested share of a book over time, the share of its equity held in
// positions at each close and the share its cash takes up. pyfolio states a
// strategy's exposure as its gross leverage per bar; a long-only book that
// holds cash states it as this share, so the bars on which a volatility target
// or a drawdown rule scaled the book down can be read off the curve.

export interface ExposurePoint {
  date: string
  invested: number
}

export interface ExposureReading {
  points: ExposurePoint[]
  mean: number
  // The lowest share read and the date it was marked on.
  lowest: ExposurePoint
  // When the run names the date its schedule first held a target: how many
  // marks before it the book was all cash, and the mean share from it on.
  sinceFirstTarget: { date: string; barsBefore: number; meanAfter: number } | null
}

/** The reading, or null when no mark states both its equity and its cash. */
export function buildExposure(
  points: ReadonlyArray<{ date: string; equity: number; cash?: number | null }>,
  firstTargetDate: string | null | undefined = null,
): ExposureReading | null {
  const read: ExposurePoint[] = []
  for (const { date, equity, cash } of points) {
    if (!Number.isFinite(equity) || equity <= 0 || cash === undefined || cash === null) continue
    if (!Number.isFinite(cash)) continue
    read.push({ date, invested: 1 - cash / equity })
  }
  if (read.length === 0) return null
  const mean = read.reduce((sum, point) => sum + point.invested, 0) / read.length
  const lowest = read.reduce((low, point) => (point.invested < low.invested ? point : low), read[0])
  return { points: read, mean, lowest, sinceFirstTarget: splitAtFirstTarget(read, firstTargetDate) }
}

/** The marks before the first target and the mean share of those from it on. */
function splitAtFirstTarget(
  points: ReadonlyArray<ExposurePoint>,
  firstTargetDate: string | null | undefined,
): ExposureReading['sinceFirstTarget'] {
  if (!firstTargetDate) return null
  const first = points.findIndex((point) => point.date >= firstTargetDate)
  if (first < 0) return null
  const after = points.slice(first)
  const meanAfter = after.reduce((sum, point) => sum + point.invested, 0) / after.length
  return { date: points[first].date, barsBefore: first, meanAfter }
}
