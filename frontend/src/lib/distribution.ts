export type DistributionReading = {
  /** The mean of the worst 5 % of the run's bar returns; null when the run stated none. */
  cvar95: number | null
  /** The bar return at the 5th percentile, the loss a day in twenty does not exceed; null as above. */
  var95: number | null
  /** The 95th percentile return over the size of the 5th percentile one; null as above. */
  tailRatio: number | null
}

function readNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/** The shape of a run's bar returns that a result states; null when it stated none. */
export function readDistribution(payload: unknown): DistributionReading | null {
  if (payload === null || typeof payload !== 'object') return null
  const record = payload as Record<string, unknown>
  if (!('cvar_95_daily' in record) && !('tail_ratio' in record) && !('var_95_daily' in record)) return null
  return {
    cvar95: readNumber(record, 'cvar_95_daily'),
    var95: readNumber(record, 'var_95_daily'),
    tailRatio: readNumber(record, 'tail_ratio'),
  }
}
