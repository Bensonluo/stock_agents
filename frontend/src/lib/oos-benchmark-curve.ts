// The benchmark path of a walk-forward response, laid on its stitched out-of-sample curve.

type OosPoint = { date: string; equity: number; return: number }
type PricedPoint = OosPoint & { benchmark?: number }

/**
 * `points` with the benchmark's close on each bar the path states, matched by date.
 * The response states the two lists apart; the rolling charts and the equity chart read
 * one list whose points carry both closes. A response that states no path, or an older
 * one without the field, returns `points` as they are.
 */
export function withOosBenchmark(
  points: ReadonlyArray<OosPoint>,
  path: ReadonlyArray<{ date: string; equity: number }> | null | undefined,
): PricedPoint[] {
  if (!path) return points as PricedPoint[]
  const byDate = new Map(path.map((point) => [point.date, point.equity]))
  return points.map((point) => {
    const benchmark = byDate.get(point.date)
    return typeof benchmark === 'number' ? { ...point, benchmark } : { ...point }
  })
}

/** Add the initial capital to the equity chart without adding a scored return. */
export function withOosInitialEquity(
  points: ReadonlyArray<PricedPoint>,
  initial: { date: string; equity: number } | null | undefined,
): Array<{ date: string; equity: number; benchmark?: number }> {
  if (!initial || !points.length) return [...points]
  const anchor = points.some((point) => typeof point.benchmark === 'number')
    ? { ...initial, benchmark: initial.equity }
    : { ...initial }
  return [anchor, ...points]
}
