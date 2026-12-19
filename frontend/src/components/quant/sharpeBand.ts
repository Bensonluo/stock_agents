import type { MetricCard } from './MetricCardGroups'

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/**
 * The band a run's Sharpe ratio wandered over when its bar returns were
 * resampled with replacement (pyfolio's bootstrap): the 5th to the 95th
 * percentile of the resampled Sharpes. Nothing when the run stated no band.
 */
export function sharpeBandCard(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const record = payload as Record<string, unknown>
  const p5 = finite(record.p5)
  const p95 = finite(record.p95)
  if (p5 === null || p95 === null) return []
  return [{ label: `${prefix}Sharpe 95% Band`, value: `${p5.toFixed(2)} – ${p95.toFixed(2)}` }]
}
