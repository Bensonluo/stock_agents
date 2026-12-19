import { riskAdjustedCards } from '@/components/quant/riskAdjusted'
import { MetricCardGroups } from '@/components/quant/MetricCardGroups'

interface RiskAdjustedReadingsSectionProps {
  reading: unknown
}

/**
 * The risk-adjusted readings of the run: the Sharpe and Sortino ratios divided
 * by their returns' autocorrelation penalty (QuantStats' `smart_sharpe` and
 * `smart_sortino`), the Omega ratio (Keating & Shadwick's) and the Kelly
 * fraction (QuantStats' fixed-odds form).
 */
export function RiskAdjustedReadingsSection({ reading }: RiskAdjustedReadingsSectionProps) {
  // A dash states no reading: a result that names none shows no section.
  const cards = riskAdjustedCards(reading ?? {}).filter((card) => card.value !== '—')
  if (cards.length === 0) return null
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[{ title: 'Risk-Adjusted Readings', cards }]}
    />
  )
}
