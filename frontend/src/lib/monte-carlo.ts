export type MonteCarloReading = {
  /** How many paths were drawn, the run itself among them. */
  sims: number
  /** Each null when the run stated no reading for it. */
  maxDrawdownMedian: number | null
  maxDrawdownP95: number | null
  terminalP5: number | null
  terminalP95: number | null
  /** The share of the paths whose maximum drawdown is at least as deep as the run's. */
  runMaxDrawdownShare: number | null
}

function readNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/**
 * What a backtest result states about its bar returns re-ordered into
 * shuffled paths; null when the run was too short to state it.
 */
export function readMonteCarlo(payload: unknown): MonteCarloReading | null {
  if (payload === null || typeof payload !== 'object') return null
  const record = payload as Record<string, unknown>
  const sims = readNumber(record, 'sims')
  if (sims === null || sims <= 0) return null
  return {
    sims,
    maxDrawdownMedian: readNumber(record, 'max_drawdown_median'),
    maxDrawdownP95: readNumber(record, 'max_drawdown_p95'),
    terminalP5: readNumber(record, 'terminal_return_p5'),
    terminalP95: readNumber(record, 'terminal_return_p95'),
    runMaxDrawdownShare: readNumber(record, 'run_max_drawdown_share'),
  }
}
