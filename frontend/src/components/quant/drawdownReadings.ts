import { fmtNum, fmtPct } from './format'
import type { MetricCard } from './MetricCardGroups'

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function bars(value: unknown): string {
  const count = finite(value)
  return count === null ? '—' : `${count} bars`
}

/**
 * The drawdown readings of a curve: its longest stretch under water (Peter
 * Martin's Ulcer Index, the root mean square of the drawdown, and the Martin
 * ratio read off it), the return over the deepest fall and the monthly
 * gain-to-pain ratio. Nothing when the curve stated no reading at all; a
 * reading it cannot state reads a dash.
 */
export function drawdownReadingCards(payload: unknown, prefix = ''): MetricCard[] {
  if (payload === null || typeof payload !== 'object') return []
  const record = payload as Record<string, unknown>
  return [
    { label: `${prefix}Longest Underwater`, value: bars(record.longest_underwater_bars) },
    { label: `${prefix}Ulcer Index`, value: fmtPct(finite(record.ulcer_index), 2) },
    { label: `${prefix}Martin`, value: fmtNum(finite(record.martin_ratio), 2) },
    { label: `${prefix}Recovery Factor`, value: fmtNum(finite(record.recovery_factor), 2) },
    { label: `${prefix}Gain-to-Pain (Monthly)`, value: fmtNum(finite(record.gain_to_pain_ratio), 2) },
  ]
}
