type Metrics = Record<string, number | null>

export type BenchmarkRelative = {
  /** Each null when the run stated no reading for it. */
  beta: number | null
  alpha: number | null
  upsideCapture: number | null
  downsideCapture: number | null
  /** Annualized standard deviation of the active return; null when the run stated none. */
  trackingError: number | null
  /** Active return annualized over the tracking error; null when the run stated none. */
  informationRatio: number | null
  /** The upside capture over the downside; null when the downside reads away. */
  captureRatio: number | null
  /** The share of the shared bars on which the run made more than the benchmark. */
  battingAverage: number | null
  /** The benchmark's correlation with the run over the shared bars, and its square. */
  correlation: number | null
  rSquared: number | null
  /** The benchmark's deepest fall over the shared bars, a positive share. */
  benchmarkMaxDrawdown: number | null
  /** The benchmark's fall less the run's; negative when the run fell further. */
  drawdownReduction: number | null
}

function readNumber(metrics: Metrics, key: string): number | null {
  const value = metrics[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/**
 * The readings that place a run against its benchmark; null when the result
 * states none of them (no benchmark in the run, or too little overlap).
 */
export function readBenchmarkRelative(metrics: Metrics): BenchmarkRelative | null {
  const beta = readNumber(metrics, 'beta')
  const alpha = readNumber(metrics, 'alpha_annualized')
  const upsideCapture = readNumber(metrics, 'upside_capture')
  const downsideCapture = readNumber(metrics, 'downside_capture')
  const trackingError = readNumber(metrics, 'tracking_error')
  const informationRatio = readNumber(metrics, 'information_ratio')
  const captureRatio = readNumber(metrics, 'capture_ratio')
  const battingAverage = readNumber(metrics, 'batting_average')
  const correlation = readNumber(metrics, 'benchmark_correlation')
  const rSquared = readNumber(metrics, 'benchmark_r_squared')
  const benchmarkMaxDrawdown = readNumber(metrics, 'benchmark_max_drawdown')
  const drawdownReduction = readNumber(metrics, 'drawdown_reduction')
  if (
    beta === null &&
    alpha === null &&
    upsideCapture === null &&
    downsideCapture === null &&
    trackingError === null &&
    informationRatio === null &&
    captureRatio === null &&
    battingAverage === null &&
    correlation === null &&
    rSquared === null &&
    benchmarkMaxDrawdown === null &&
    drawdownReduction === null
  ) {
    return null
  }
  return {
    beta,
    alpha,
    upsideCapture,
    downsideCapture,
    trackingError,
    informationRatio,
    captureRatio,
    battingAverage,
    correlation,
    rSquared,
    benchmarkMaxDrawdown,
    drawdownReduction,
  }
}

/** A share of the benchmark's move, stated as a multiple; — when it was not read. */
export function captureReading(value: number | null): string {
  return value === null ? '—' : `${value.toFixed(2)}x`
}
