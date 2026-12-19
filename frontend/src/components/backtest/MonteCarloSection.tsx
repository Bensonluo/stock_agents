import { MetricCardGroups } from '@/components/quant/MetricCardGroups'
import { formatPercent, formatSignedPercent } from '@/lib/format'
import { readMonteCarlo } from '@/lib/monte-carlo'

interface MonteCarloSectionProps {
  reading: unknown
}

function depth(value: number | null): string {
  return value === null ? '—' : formatPercent(value, 2)
}

function ending(value: number | null): string {
  return value === null ? '—' : formatSignedPercent(value, 2)
}

/**
 * The run's bar returns re-ordered into shuffled paths, as QuantStats' Monte
 * Carlo reads them: the drawdowns the paths sank to, where they ended, and
 * how many of them drew down as deep as the run itself.
 */
export function MonteCarloSection({ reading }: MonteCarloSectionProps) {
  const parsed = readMonteCarlo(reading)
  if (parsed === null) return null
  const title = `打乱顺序模拟 · ${parsed.sims} 条路径`
  return (
    <MetricCardGroups
      columns="grid-cols-2 lg:grid-cols-3"
      groups={[
        {
          title,
          cards: [
            { label: 'Path Max Drawdown', value: depth(parsed.maxDrawdownMedian) },
            { label: 'Path Max Drawdown (95th)', value: depth(parsed.maxDrawdownP95) },
            { label: "Paths Drawing This Run's", value: depth(parsed.runMaxDrawdownShare) },
            { label: 'Path Ending Return (5th)', value: ending(parsed.terminalP5) },
            { label: 'Path Ending Return (95th)', value: ending(parsed.terminalP95) },
          ],
        },
      ]}
    />
  )
}
