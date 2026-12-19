import { captureReading, readBenchmarkRelative } from '@/lib/benchmark-relative'

import type { MetricCardGroup } from './MetricCardGroups'
import { benchmarkWindowCards } from './rollingWindowsCards'
import { fmtNum, fmtPct } from './format'

/**
 * The `vs Benchmark` section of a result's metric cards; empty when the result
 * states none of the benchmark-relative readings. A walk-forward panel names
 * its out-of-sample section and readings with an `OOS ` prefix, as it does its
 * other cards.
 */
export function benchmarkGroups(
  metrics: Record<string, number | null>,
  prefix: '' | 'OOS ' = '',
): MetricCardGroup[] {
  const relative = readBenchmarkRelative(metrics)
  if (!relative) return []
  return [
    {
      title: `${prefix}vs Benchmark`,
      cards: [
        { label: `${prefix}Beta`, value: fmtNum(relative.beta, 2) },
        { label: `${prefix}Alpha (Annual)`, value: fmtPct(relative.alpha, 2) },
        { label: `${prefix}Upside Capture`, value: captureReading(relative.upsideCapture) },
        { label: `${prefix}Downside Capture`, value: captureReading(relative.downsideCapture) },
        { label: `${prefix}Tracking Error`, value: fmtPct(relative.trackingError, 2) },
        { label: `${prefix}Information Ratio`, value: fmtNum(relative.informationRatio, 2) },
        // How many of the benchmark's own rolling windows made money.
        ...benchmarkWindowCards(
          (metrics as Record<string, unknown>).benchmark_rolling_windows,
          prefix,
        ),
      ],
    },
  ]
}
