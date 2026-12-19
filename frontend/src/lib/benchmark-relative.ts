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
  if (
    beta === null &&
    alpha === null &&
    upsideCapture === null &&
    downsideCapture === null &&
    trackingError === null &&
    informationRatio === null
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
  }
}

/** A share of the benchmark's move, stated as a multiple; — when it was not read. */
export function captureReading(value: number | null): string {
  return value === null ? '—' : `${value.toFixed(2)}x`
}
