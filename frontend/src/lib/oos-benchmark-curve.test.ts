import { describe, expect, it } from 'vitest'
import { withOosBenchmark } from './oos-benchmark-curve'

const points = [
  { date: '2024-08-22', equity: 1_000_000, return: 0 },
  { date: '2024-11-15', equity: 1_042_000, return: 0.042 },
]

describe('withOosBenchmark', () => {
  it('lays the benchmark path on the out-of-sample points by date', () => {
    const out = withOosBenchmark(points, [
      { date: '2024-11-15', equity: 990_000 },
      { date: '2024-08-22', equity: 1_000_000 },
    ])

    expect(out).toEqual([
      { ...points[0], benchmark: 1_000_000 },
      { ...points[1], benchmark: 990_000 },
    ])
    // the response's points are left as they were
    expect(points[0]).toEqual({ date: '2024-08-22', equity: 1_000_000, return: 0 })
  })

  it('returns the points unchanged when the response states no path', () => {
    expect(withOosBenchmark(points, null)).toBe(points)
    expect(withOosBenchmark(points, undefined)).toBe(points)
  })

  it('leaves a bar the path does not reach without a benchmark', () => {
    const out = withOosBenchmark(points, [{ date: '2024-08-22', equity: 1_000_000 }])

    expect(out[0].benchmark).toBe(1_000_000)
    expect(out[1]).not.toHaveProperty('benchmark')
  })
})
