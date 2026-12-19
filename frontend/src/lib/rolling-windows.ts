// The share of the rolling windows of a run that made money, read from the
// metrics. The windows overlap, so the count is of start dates, not of
// independent trials.

const QUARTER = '63'
const YEAR = '252'

export type RollingReading = { bars: number; share: number; windows: number } | null

export type RollingMetrics = Record<string, number | null | undefined>

function readOne(metrics: RollingMetrics, key: string, bars: number): RollingReading {
  const windows = metrics[`rolling_windows_${key}`]
  const share = metrics[`rolling_positive_share_${key}`]
  if (windows == null || share == null || !Number.isFinite(windows) || !Number.isFinite(share)) {
    return null
  }
  if (windows <= 0 || share < 0 || share > 1) return null
  return { bars, share, windows }
}

export function readRollingQuarter(metrics: RollingMetrics): RollingReading {
  return readOne(metrics, QUARTER, 63)
}

export function readRollingYear(metrics: RollingMetrics): RollingReading {
  return readOne(metrics, YEAR, 252)
}

export function rollingReading(r: RollingReading): string {
  if (!r) return '—'
  return `${(r.share * 100).toFixed(1)}% of ${r.windows}`
}
