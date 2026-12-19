import { captureReading, readBenchmarkRelative } from '@/lib/benchmark-relative'
import { formatSignedPercent } from '@/lib/format'

import type { MetricCardGroup } from './MetricCardGroups'
import { benchmarkWindowCards } from './rollingWindowsCards'
import { fmtNum, fmtPct } from './format'

/**
 * The benchmark sections of a result's metric cards; empty when the result
 * states none of the benchmark-relative readings. The first states how the run
 * moved with its benchmark; the second, added only when it holds a reading,
 * states how far each fell and how many of the benchmark's own rolling windows
 * made money, which a run's other groups do not read. A walk-forward panel
 * names its sections and readings with an `OOS ` prefix, as it does its other
 * cards.
 */
export function benchmarkGroups(
  metrics: Record<string, number | null>,
  prefix: '' | 'OOS ' = '',
): MetricCardGroup[] {
  const relative = readBenchmarkRelative(metrics)
  if (!relative) return []
  const fallCards = [
    { label: `${prefix}Benchmark Max Drawdown`, value: fmtPct(relative.benchmarkMaxDrawdown, 2) },
    {
      label: `${prefix}Drawdown Reduction`,
      value:
        relative.drawdownReduction === null ? '—' : formatSignedPercent(relative.drawdownReduction, 2),
    },
    // How many of the benchmark's own rolling windows made money.
    ...benchmarkWindowCards(
      (metrics as Record<string, unknown>).benchmark_rolling_windows,
      prefix,
    ),
  ].filter((card) => card.value !== '—')
  return [
    {
      title: `${prefix}vs Benchmark`,
      cards: [
        { label: `${prefix}Beta`, value: fmtNum(relative.beta, 2) },
        { label: `${prefix}Alpha (Annual)`, value: fmtPct(relative.alpha, 2) },
        { label: `${prefix}Upside Capture`, value: captureReading(relative.upsideCapture) },
        { label: `${prefix}Downside Capture`, value: captureReading(relative.downsideCapture) },
        // The upside over the downside, and the share of bars the run beat the benchmark.
        { label: `${prefix}Capture Ratio`, value: captureReading(relative.captureRatio) },
        { label: `${prefix}Batting Average`, value: fmtPct(relative.battingAverage, 1) },
        // How closely the run moved with the benchmark.
        { label: `${prefix}Correlation`, value: fmtNum(relative.correlation, 2) },
        { label: `${prefix}R²`, value: fmtNum(relative.rSquared, 2) },
        { label: `${prefix}Tracking Error`, value: fmtPct(relative.trackingError, 2) },
        { label: `${prefix}Information Ratio`, value: fmtNum(relative.informationRatio, 2) },
      ],
    },
    ...(fallCards.length ? [{ title: `${prefix}Benchmark Fall & Windows`, cards: fallCards }] : []),
  ]
}
