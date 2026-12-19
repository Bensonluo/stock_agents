import { formatSignedPercent } from '@/lib/format'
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
    // The shape behind the probability: a longer losing tail reads a negative skew,
    // and an excess kurtosis above zero heavier tails than a normal distribution's.
    ...shapeCards(record, prefix),
  ]
}

/** QuantStats' skew and excess kurtosis of the bar returns; a dash when the run states none. */
export function shapeCards(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const record = payload as Record<string, unknown>
  return [
    { label: `${prefix}Skew`, value: fmtNum(finite(record.skew), 2) },
    { label: `${prefix}Kurtosis (excess)`, value: fmtNum(finite(record.kurtosis), 2) },
  ]
}

/** QuantStats' tail ratio: the 95th percentile gain over the size of the 5th percentile loss. */
export function tailRatioCard(value: unknown, prefix = ''): MetricCard {
  const ratio = finite(value)
  return { label: `${prefix}Tail Ratio 95/5`, value: ratio === null ? '—' : `${ratio.toFixed(2)}x` }
}

/**
 * The daily Value-at-Risk beside the expected shortfall read over the same tail:
 * the loss a day in twenty does not exceed, and the mean of the days beyond it.
 * A reading the run cannot state reads a dash.
 */
export function tailRiskCards(payload: unknown, prefix = ''): MetricCard[] {
  const record = (payload ?? {}) as Record<string, unknown>
  const percent = (value: unknown) => {
    const number = finite(value)
    return number === null ? '—' : formatSignedPercent(number, 2)
  }
  return [
    { label: `${prefix}VaR 95% (Daily)`, value: percent(record.var_95_daily) },
    { label: `${prefix}CVaR 95% (Daily)`, value: percent(record.cvar_95_daily) },
  ]
}

/** Keating & Shadwick's Omega ratio at a threshold of zero; a dash when the run never lost. */
export function omegaCard(value: unknown, prefix = ''): MetricCard {
  const ratio = finite(value)
  return { label: `${prefix}Omega`, value: ratio === null ? '—' : `${ratio.toFixed(2)}x` }
}

/**
 * QuantStats' `common_sense_ratio`: the bar profit factor over the tail ratio,
 * one factor for the run's gains against its losses as a whole and one for its
 * largest gains against its largest losses. A dash when the run states none.
 */
export function commonSenseCard(value: unknown, prefix = ''): MetricCard {
  const ratio = finite(value)
  return { label: `${prefix}Common Sense Ratio`, value: ratio === null ? '—' : `${ratio.toFixed(2)}x` }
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
