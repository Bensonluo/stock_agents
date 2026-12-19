// What a Factor Lab result states about each factor's quantiles: the mean
// forward return of every rank bucket and the top-minus-bottom spread, the way
// Alphalens' quantile return bar chart reads a factor.
import { shortestHorizon } from './factor-ic-calendar'

export const MAX_FACTOR_COLUMNS = 12

export interface QuantileReading {
  horizon: string
  factors: string[]
  // One row per rank bucket, lowest first; a cell is null where a factor states no reading.
  quantiles: { label: string; cells: (number | null)[] }[]
  // The top-minus-bottom mean return of each factor with its t-statistic.
  spread: { mean: number | null; tStat: number | null }[]
  // The periods the first listed factor's spread was read over; 0 when none.
  periods: number
}

function isNum(raw: unknown): raw is number {
  return typeof raw === 'number' && Number.isFinite(raw)
}

interface SheetQuantiles {
  name: string
  horizon: string
  returns: Map<string, number | null>
  spread: { mean: number | null; tStat: number | null }
  periods: number
}

function readSheet(sheet: unknown, asked: string): SheetQuantiles | null {
  if (typeof sheet !== 'object' || sheet === null) return null
  const name = (sheet as { factor_name?: unknown }).factor_name
  const horizons = (sheet as { horizons?: Record<string, unknown> }).horizons
  if (typeof name !== 'string' || !horizons) return null
  const fallback = shortestHorizon(sheet)
  const key = horizons[asked] !== undefined ? asked : fallback
  const metrics = horizons[key]
  if (!metrics || typeof metrics !== 'object') return null
  const quantiles = (metrics as { quantiles?: unknown }).quantiles
  if (!quantiles || typeof quantiles !== 'object') return null
  const { mean_returns, long_short_mean, long_short_t_stat, periods } = quantiles as Record<string, unknown>
  if (typeof mean_returns !== 'object' || mean_returns === null) return null
  const returns = new Map<string, number | null>()
  for (const [label, value] of Object.entries(mean_returns as Record<string, unknown>)) {
    if (label.startsWith('Q')) returns.set(label, isNum(value) ? value : null)
  }
  if (returns.size === 0) return null
  return {
    name,
    horizon: key,
    returns,
    spread: { mean: isNum(long_short_mean) ? long_short_mean : null, tStat: isNum(long_short_t_stat) ? long_short_t_stat : null },
    periods: isNum(periods) ? periods : 0,
  }
}

/** The reading, or null when no factor states a quantile return or none read a period. */
export function buildFactorQuantiles(result: unknown, horizon: string): QuantileReading | null {
  if (typeof result !== 'object' || result === null) return null
  const sheets = (result as { tearsheets?: unknown }).tearsheets
  if (typeof sheets !== 'object' || sheets === null) return null
  const readings: SheetQuantiles[] = []
  for (const sheet of Object.values(sheets as Record<string, unknown>)) {
    const reading = readSheet(sheet, horizon)
    if (reading && reading.periods > 0) readings.push(reading)
  }
  if (readings.length === 0) return null
  const labels = [...new Set(readings.flatMap((r) => [...r.returns.keys()]))].sort()
  return {
    horizon: readings.reduce((low, r) => (Number(r.horizon) < Number(low) ? r.horizon : low), readings[0].horizon),
    factors: readings.map((r) => r.name),
    quantiles: labels.map((label) => ({ label, cells: readings.map((r) => r.returns.get(label) ?? null) })),
    spread: readings.map((r) => r.spread),
    periods: readings[0].periods,
  }
}
