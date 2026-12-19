type Point = { date: string; value: number }

export type CurveRow = Point & { benchmark: number | undefined }

function readPoints(payload: unknown): Point[] {
  if (!Array.isArray(payload)) return []
  return payload
    .filter(
      (p): p is Point =>
        p !== null &&
        typeof p === 'object' &&
        typeof (p as Point).date === 'string' &&
        typeof (p as Point).value === 'number' &&
        Number.isFinite((p as Point).value),
    )
    .map((p) => ({ date: p.date, value: p.value }))
}

/**
 * The run's equity rows with the benchmark's value set on the date it was
 * marked at: a date the benchmark has no mark for leaves it unset (the line
 * joins across), and a benchmark date the run does not hold is dropped.
 */
export function mergeBenchmarkCurve(equity: Point[], benchmark: unknown): CurveRow[] {
  const marks = new Map(readPoints(benchmark).map((p) => [p.date, p.value]))
  return equity.map((row) => ({ ...row, benchmark: marks.get(row.date) }))
}
