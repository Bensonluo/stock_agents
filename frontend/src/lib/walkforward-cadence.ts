// What a walk-forward result states about its cadence: the rebalance frequency every
// fold ran at. The request has always taken one; a result read on its own now says it.

import { rebalanceNeighbourLabel, type RebalanceFrequency } from './rebalance-neighbours'

const CADENCES: readonly RebalanceFrequency[] = ['daily', 'weekly', 'biweekly', 'monthly']

/** The cadence a result states, or null when it states none or one outside the four. */
export function readWalkForwardCadence(result: unknown): RebalanceFrequency | null {
  if (typeof result !== 'object' || result === null) return null
  const raw = (result as { rebalance_freq?: unknown }).rebalance_freq
  return typeof raw === 'string' && (CADENCES as readonly string[]).includes(raw)
    ? (raw as RebalanceFrequency)
    : null
}

/** The one line the note shows. */
export function walkForwardCadenceLine(cadence: RebalanceFrequency): string {
  return `Rebalance Cadence · ${rebalanceNeighbourLabel(cadence)}, in every fold`
}
