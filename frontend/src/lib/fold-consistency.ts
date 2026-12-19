// How alike a walk-forward's folds performed, read off the fold table: how many of the
// folds that state an out-of-sample return made money, and how far those returns sit
// from their mean. One good fold can carry a stitched curve; the share says whether
// the others did too.

export interface FoldConsistency {
  /** The folds whose out-of-sample return is above zero. */
  profitable: number
  /** The folds that state a finite out-of-sample return. */
  total: number
  /** `profitable / total`. */
  share: number
  /** Sample standard deviation of the fold returns; null under two of them. */
  dispersion: number | null
  /** The middle fold return (the mean of the two middle ones over an even count). */
  median: number
}

export function readFoldConsistency(result: unknown): FoldConsistency | null {
  if (typeof result !== 'object' || result === null) return null
  const folds = (result as { folds?: unknown }).folds
  if (!Array.isArray(folds)) return null
  const returns = folds
    .map((fold) => (fold as { test_return?: unknown } | null)?.test_return)
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  if (returns.length === 0) return null
  const sorted = [...returns].sort((a, b) => a - b)
  const middle = sorted.length >> 1
  const mean = returns.reduce((sum, value) => sum + value, 0) / returns.length
  return {
    profitable: returns.filter((value) => value > 0).length,
    total: returns.length,
    share: returns.filter((value) => value > 0).length / returns.length,
    dispersion:
      sorted.length >= 2
        ? Math.sqrt(returns.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (sorted.length - 1))
        : null,
    median:
      sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2,
  }
}

/** The one line the note shows. */
export function foldConsistencyLine(reading: FoldConsistency): string {
  const share = (reading.share * 100).toFixed(1)
  let line = `Fold Consistency · ${reading.profitable} of ${reading.total} folds made money (${share}%)`
  if (reading.dispersion !== null) {
    line += `; fold returns spread ${(reading.dispersion * 100).toFixed(2)} percentage points (sample std)`
  }
  return line
}
