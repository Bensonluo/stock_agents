import { drawdownReadingCards } from '@/components/quant/drawdownReadings'
import { MetricCardGroups } from '@/components/quant/MetricCardGroups'

interface DrawdownReadingsSectionProps {
  reading: unknown
}

/**
 * The drawdown readings of the run beside its depth: how long it stayed under
 * water, the Ulcer Index that weighs depth by length, and what the run earned
 * against it (Martin ratio, recovery factor, monthly gain-to-pain ratio).
 */
export function DrawdownReadingsSection({ reading }: DrawdownReadingsSectionProps) {
  const cards = drawdownReadingCards(reading)
  if (cards.length === 0) return null
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[{ title: 'Drawdown Reading', cards }]}
    />
  )
}
