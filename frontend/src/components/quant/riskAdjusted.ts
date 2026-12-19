import type { MetricCard } from './MetricCardGroups'
import { commonSenseCard, kellyCard, omegaCard } from './sharpeConfidence'
import { smartSharpeCards } from './smartSharpe'

/** The payload a result states; only the keys read here are declared. */
export type RiskAdjustedMetrics = {
  smart_sharpe?: number | null
  smart_sortino?: number | null
  autocorr_penalty?: number | null
  omega_ratio?: number | null
  kelly_fraction?: number | null
  common_sense_ratio?: number | null
}

/**
 * The risk-adjusted readings a tearsheet groups together, each card added only
 * when the result states it: the Sharpe and Sortino ratios under their
 * autocorrelation penalty, the Omega ratio, the Kelly fraction and the common
 * sense ratio.
 */
export function riskAdjustedCards(metrics: RiskAdjustedMetrics, prefix = ''): MetricCard[] {
  return [
    ...smartSharpeCards(metrics, prefix),
    ...(metrics.omega_ratio == null ? [] : [omegaCard(metrics.omega_ratio, prefix)]),
    kellyCard(metrics.kelly_fraction, prefix),
    ...(metrics.common_sense_ratio == null ? [] : [commonSenseCard(metrics.common_sense_ratio, prefix)]),
  ]
}
