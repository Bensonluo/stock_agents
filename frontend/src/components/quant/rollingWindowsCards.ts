// The rolling-window readings of a curve as cards, the way the /quant result
// states them: how many quarter- and year-length windows made money, and the
// best and the worst window of each length with the day it ended on.
import { extremeReading, readRollingExtremes } from '@/lib/rolling-extremes'
import { readRollingQuarter, readRollingYear, rollingReading } from '@/lib/rolling-windows'

import type { MetricCard } from './MetricCardGroups'

/** The keys the two readers look at; the rest of a result's metrics is not read here. */
type RollingPayload = Parameters<typeof readRollingQuarter>[0] & { rolling_extremes?: unknown }

/**
 * Nothing when the curve stated no reading at all; a window the curve is too
 * short to hold adds no card, so a short run does not read as a row of dashes.
 */
/**
 * How many of the benchmark's quarter- and year-length windows made money, the
 * way a fund factsheet states its rolling record against its index's. Nothing
 * when the result states no benchmark reading; a length the benchmark is too
 * short to hold adds no card.
 */
export function benchmarkWindowCards(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const metrics = payload as RollingPayload
  return [
    {
      label: `${prefix}Benchmark Positive 3M Windows`,
      value: rollingReading(readRollingQuarter(metrics)),
    },
    {
      label: `${prefix}Benchmark Positive 1Y Windows`,
      value: rollingReading(readRollingYear(metrics)),
    },
  ].filter((card) => card.value !== '—')
}

export function rollingWindowsCards(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const metrics = payload as RollingPayload
  const cards: MetricCard[] = [
    {
      label: `${prefix}Positive 3M Windows`,
      value: rollingReading(readRollingQuarter(metrics)),
    },
    { label: `${prefix}Positive 1Y Windows`, value: rollingReading(readRollingYear(metrics)) },
    { label: `${prefix}Best 3M Window`, value: extremeReading(readRollingExtremes(metrics, 63), 'best') },
    { label: `${prefix}Worst 3M Window`, value: extremeReading(readRollingExtremes(metrics, 63), 'worst') },
    { label: `${prefix}Best 1Y Window`, value: extremeReading(readRollingExtremes(metrics, 252), 'best') },
    { label: `${prefix}Worst 1Y Window`, value: extremeReading(readRollingExtremes(metrics, 252), 'worst') },
  ]
  return cards.filter((card) => card.value !== '—')
}
