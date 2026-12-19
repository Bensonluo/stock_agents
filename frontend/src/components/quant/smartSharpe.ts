import type { MetricCard } from './MetricCardGroups'

/** The metrics a result states; only the keys read here are declared. */
export type SmartSharpeMetrics = {
  smart_sharpe?: number | null
  smart_sortino?: number | null
  autocorr_penalty?: number | null
}

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/**
 * The Sharpe ratio with its returns' autocorrelation penalized (QuantStats'
 * `smart_sharpe`) and the penalty it was divided by, 1x for returns that do
 * not follow the bar before them, and the Sortino ratio under the same penalty
 * (QuantStats' `smart_sortino`). A result that states neither adds no card.
 */
export function smartSharpeCards(metrics: SmartSharpeMetrics, prefix = ''): MetricCard[] {
  const smart = finite(metrics.smart_sharpe)
  const penalty = finite(metrics.autocorr_penalty)
  const cards: MetricCard[] = []
  if (penalty !== null && penalty >= 1) {
    cards.push({ label: `${prefix}Autocorr Penalty`, value: `${penalty.toFixed(2)}x` })
  }
  if (smart !== null) {
    cards.push({ label: `${prefix}Smart Sharpe`, value: smart.toFixed(2) })
  }
  const smartSortino = finite(metrics.smart_sortino)
  if (smartSortino !== null) {
    cards.push({ label: `${prefix}Smart Sortino`, value: smartSortino.toFixed(2) })
  }
  return cards
}
