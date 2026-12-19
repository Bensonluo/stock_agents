// The Omega ratio of a run read across the annual thresholds it is asked to
// clear, the way Keating & Shadwick state Omega as a function of the threshold
// and a tearsheet plots it: a falling curve, ending where no bar clears more.

/** The metrics a result states; only the nested omega_curve is read here. */
export type OmegaCurveMetrics = { omega_curve?: unknown }

export type OmegaPoint = { threshold: number; omega: number }

export type OmegaCurveReading = { run: OmegaPoint[]; benchmark: OmegaPoint[] | null }

function points(value: unknown): OmegaPoint[] | null {
  if (!Array.isArray(value)) return null
  const curve: OmegaPoint[] = []
  for (const entry of value.slice(0, 64)) {
    if (!Array.isArray(entry) || entry.length !== 2) return null
    const [threshold, omega] = entry as [unknown, unknown]
    if (typeof threshold !== 'number' || !Number.isFinite(threshold)) return null
    if (typeof omega !== 'number' || !Number.isFinite(omega)) return null
    curve.push({ threshold: threshold * 100, omega })
  }
  return curve.length > 0 ? curve : null
}

/** The curves of the run and of its benchmark; null when the run states none. */
export function readOmegaCurve(metrics: OmegaCurveMetrics): OmegaCurveReading | null {
  const stated = metrics.omega_curve
  if (stated === null || typeof stated !== 'object') return null
  const record = stated as Record<string, unknown>
  const run = points(record.run)
  if (!run) return null
  // A curve that does not open at zero is not the curve the backend states.
  if (run[0].threshold !== 0) return null
  return { run, benchmark: points(record.benchmark) }
}
