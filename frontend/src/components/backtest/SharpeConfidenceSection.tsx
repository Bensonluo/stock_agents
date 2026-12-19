import { MetricCardGroups } from '@/components/quant/MetricCardGroups'
import { sharpeConfidenceCards } from '@/components/quant/sharpeConfidence'

interface SharpeConfidenceSectionProps {
  reading: unknown
}

/**
 * How firmly the run's Sharpe ratio is read: the band it wandered over when
 * its returns were resampled (pyfolio's bootstrap), the probability it reads
 * above zero (Bailey & López de Prado's PSR, as QuantStats states it) and the
 * stability of its log equity (pyfolio's stability_of_timeseries).
 */
export function SharpeConfidenceSection({ reading }: SharpeConfidenceSectionProps) {
  const cards = sharpeConfidenceCards(reading)
  if (cards.length === 0) return null
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[{ title: 'Sharpe Confidence', cards }]}
    />
  )
}
