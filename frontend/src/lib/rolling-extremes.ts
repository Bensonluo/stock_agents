// The best and the worst of a run's rolling windows of one length, each with the
// day it ended on, as a rolling-return report names the period an extreme fell
// in. The windows overlap, so these are two of many start dates, not the ends of
// a range the next window will stay inside.

export type RollingExtreme = {
  best: number
  /** The day the best window ended; null when the run carries no dates. */
  bestEnd: string | null
  worst: number
  /** The day the worst window ended; null as above. */
  worstEnd: string | null
}

/** The metrics a result states; only the nested rolling_extremes is read here. */
export type RollingMetrics = { rolling_extremes?: unknown }

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function endDay(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

/** The extremes of windows of `bars`; null when the run stated none for that length. */
export function readRollingExtremes(metrics: RollingMetrics, bars: number): RollingExtreme | null {
  const extremes = metrics.rolling_extremes
  if (extremes === null || typeof extremes !== 'object') return null
  const record = (extremes as Record<string, unknown>)[String(bars)]
  if (record === null || typeof record !== 'object') return null
  const row = record as Record<string, unknown>
  const best = finite(row.best)
  const worst = finite(row.worst)
  if (best === null || worst === null) return null
  return {
    best,
    bestEnd: endDay(row.best_end),
    worst,
    worstEnd: endDay(row.worst_end),
  }
}

/** A window's return with its sign, and the day it ended on when the run has one. */
export function extremeReading(
  reading: RollingExtreme | null,
  which: 'best' | 'worst',
): string {
  if (!reading) return '—'
  const value = reading[which]
  const day = reading[which === 'best' ? 'bestEnd' : 'worstEnd']
  const sign = value > 0 ? '+' : ''
  return `${sign}${(value * 100).toFixed(2)}%${day === null ? '' : ` (${day})`}`
}
