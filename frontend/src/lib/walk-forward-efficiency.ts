// What a walk-forward result states about its efficiency: how much of each fold's
// fitted return reached the window it was held out for, read per bar and taken as the
// median fold. Stated on the response; null when no fold could state a ratio.

export interface WalkForwardEfficiency {
  /** The median fold ratio of per-bar out-of-sample return to per-bar in-sample return. */
  ratio: number
  /** The folds the median was read over. */
  foldsRead: number
  /** Every fold of the run. */
  foldsTotal: number
}

export function readWalkForwardEfficiency(result: unknown): WalkForwardEfficiency | null {
  if (typeof result !== 'object' || result === null) return null
  const raw = (result as { walk_forward_efficiency?: unknown }).walk_forward_efficiency
  if (typeof raw !== 'object' || raw === null) return null
  const { ratio, folds_read, folds_total } = raw as Record<string, unknown>
  if (
    typeof ratio !== 'number' ||
    !Number.isFinite(ratio) ||
    typeof folds_read !== 'number' ||
    !Number.isInteger(folds_read) ||
    folds_read <= 0 ||
    typeof folds_total !== 'number' ||
    !Number.isInteger(folds_total) ||
    folds_total < folds_read
  ) {
    return null
  }
  return { ratio, foldsRead: folds_read, foldsTotal: folds_total }
}

/** The card's label: the reading and the folds it was read over. */
export function wfeLabel(reading: WalkForwardEfficiency): string {
  return `WF Efficiency · ${reading.foldsRead} of ${reading.foldsTotal} fold${reading.foldsTotal === 1 ? '' : 's'}`
}
