export type BenchmarkReading = {
  symbol: string
  /** True when the benchmark's data did not arrive and the run went ahead without it. */
  unavailable: boolean
  /** Each null when the run stated no reading for it. */
  totalReturn: number | null
  excess: number | null
  beta: number | null
  alpha: number | null
  upsideCapture: number | null
  downsideCapture: number | null
  /** Annualized standard deviation of the active return; null when the run stated none. */
  trackingError: number | null
  /** Active return annualized over the tracking error; null when the run stated none. */
  informationRatio: number | null
  captureRatio: number | null
  battingAverage: number | null
  correlation: number | null
  rSquared: number | null
  benchmarkMaxDrawdown: number | null
  drawdownReduction: number | null
}

function readNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/** The benchmark the result was read against, or null when it named none. */
export function benchmarkSymbolOf(payload: unknown): string | null {
  return readBenchmarkReading(payload)?.symbol ?? null
}

/**
 * What a backtest result states about the run against the benchmark the
 * request named; null when it named none.
 */
export function readBenchmarkReading(payload: unknown): BenchmarkReading | null {
  if (payload === null || typeof payload !== 'object') return null
  const record = payload as Record<string, unknown>
  const symbol = record.symbol
  if (typeof symbol !== 'string' || !symbol) return null
  return {
    symbol,
    unavailable: record.unavailable === true,
    totalReturn: readNumber(record, 'total_return'),
    excess: readNumber(record, 'excess'),
    beta: readNumber(record, 'beta'),
    alpha: readNumber(record, 'alpha_annualized'),
    upsideCapture: readNumber(record, 'upside_capture'),
    downsideCapture: readNumber(record, 'downside_capture'),
    trackingError: readNumber(record, 'tracking_error'),
    informationRatio: readNumber(record, 'information_ratio'),
    captureRatio: readNumber(record, 'capture_ratio'),
    battingAverage: readNumber(record, 'batting_average'),
    correlation: readNumber(record, 'benchmark_correlation'),
    rSquared: readNumber(record, 'benchmark_r_squared'),
    benchmarkMaxDrawdown: readNumber(record, 'benchmark_max_drawdown'),
    drawdownReduction: readNumber(record, 'drawdown_reduction'),
  }
}
