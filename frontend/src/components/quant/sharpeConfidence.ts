import { fmtNum, fmtPct } from './format'
import type { MetricCard } from './MetricCardGroups'
import { sharpeBandCard } from './sharpeBand'

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/**
 * How firmly a curve's Sharpe ratio is read over the bars it has: the band of
 * its resampled Sharpes, the probability it reads above zero and the stability
 * of its log equity. Nothing when the curve stated no reading at all; a reading
 * it cannot state reads a dash, as the metric cards beside it do.
 */
export function sharpeConfidenceCards(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const record = payload as Record<string, unknown>
  return [
    ...sharpeBandCard(record.sharpe_band, prefix),
    { label: `${prefix}Prob. Sharpe > 0`, value: fmtPct(finite(record.sharpe_above_zero_prob), 1) },
    { label: `${prefix}Stability`, value: fmtNum(finite(record.stability), 2) },
  ]
}

/** QuantStats' tail ratio: the 95th percentile gain over the size of the 5th percentile loss. */
export function tailRatioCard(value: unknown, prefix = ''): MetricCard {
  const ratio = finite(value)
  return { label: `${prefix}Tail Ratio 95/5`, value: ratio === null ? '—' : `${ratio.toFixed(2)}x` }
}

/** Keating & Shadwick's Omega ratio at a threshold of zero; a dash when the run never lost. */
export function omegaCard(value: unknown, prefix = ''): MetricCard {
  const ratio = finite(value)
  return { label: `${prefix}Omega`, value: ratio === null ? '—' : `${ratio.toFixed(2)}x` }
}

/**
 * The Kelly fraction read off a run's own bars (QuantStats' `kelly_criterion`,
 * `W - (1 - W) / R`): what share of a stake those bars' win rate and payoff
 * add up to, negative when the losses outweigh the wins. A dash when the run
 * states none.
 */
export function kellyCard(value: unknown, prefix = ''): MetricCard {
  const fraction = finite(value)
  return { label: `${prefix}Kelly Fraction`, value: fraction === null ? '—' : fmtPct(fraction, 1) }
}
