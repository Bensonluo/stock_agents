import { MetricCardGroups } from '@/components/quant/MetricCardGroups'
import { formatSignedPercent } from '@/lib/format'
import { readDistribution } from '@/lib/distribution'

interface DistributionSectionProps {
  distribution: unknown
}

function ratio(value: number | null): string {
  return value === null ? '—' : `${value.toFixed(2)}x`
}

/**
 * The shape of the run's bar returns: the mean of its worst days (the daily
 * CVaR) and, as QuantStats' tail ratio reads it, the 95th percentile gain
 * over the size of the 5th percentile loss.
 */
export function DistributionSection({ distribution }: DistributionSectionProps) {
  const reading = readDistribution(distribution)
  if (reading === null) return null
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[
        {
          title: 'Distribution',
          cards: [
            {
              label: 'Daily CVaR 95%',
              value: reading.cvar95 === null ? '—' : formatSignedPercent(reading.cvar95, 2),
            },
            { label: 'Tail Ratio 95/5', value: ratio(reading.tailRatio) },
            {
              // The loss a day in twenty does not exceed, read off the run's own bars.
              label: 'Daily VaR 95%',
              value: reading.var95 === null ? '—' : formatSignedPercent(reading.var95, 2),
            },
          ],
        },
      ]}
    />
  )
}
