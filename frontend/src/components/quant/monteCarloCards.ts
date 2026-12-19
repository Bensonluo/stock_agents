import { formatPercent } from '@/lib/format'
import { readMonteCarlo } from '@/lib/monte-carlo'
import type { MetricCard } from './MetricCardGroups'

/**
 * The drawdown readings of a run's bar returns re-ordered into shuffled paths,
 * as cards for a Drawdown section: the median and the 95th percentile of the
 * paths' maximum drawdowns, and the share of the paths that drew down at least
 * as deep as the run. Nothing when the run stated no reading.
 */
export function monteCarloCards(payload: unknown, prefix = ''): MetricCard[] {
  const reading = readMonteCarlo(payload)
  if (reading === null) return []
  const depth = (value: number | null) => (value === null ? '—' : formatPercent(value, 2))
  return [
    { label: `${prefix}Shuffled Max Drawdown`, value: depth(reading.maxDrawdownMedian) },
    { label: `${prefix}Shuffled Max Drawdown (95th)`, value: depth(reading.maxDrawdownP95) },
    {
      label: `${prefix}Shuffled Paths Drawing This Run's`,
      value: depth(reading.runMaxDrawdownShare),
    },
  ]
}
