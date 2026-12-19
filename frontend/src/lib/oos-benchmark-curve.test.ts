import { describe, expect, it } from 'vitest'
import { withOosBenchmark, withOosInitialEquity } from './oos-benchmark-curve'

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

describe('withOosInitialEquity', () => {
  it('shows the initial capital before the first loss on both paths', () => {
    const path = withOosBenchmark([
      { date: '2024-08-22', equity: 900_000, return: -0.1 },
    ], [{ date: '2024-08-22', equity: 950_000 }])
    expect(withOosInitialEquity(path, { date: '2024-08-21', equity: 1_000_000 })).toEqual([
      { date: '2024-08-21', equity: 1_000_000, benchmark: 1_000_000 },
      { date: '2024-08-22', equity: 900_000, return: -0.1, benchmark: 950_000 },
    ])
    expect(path).toHaveLength(1)
  })

  it('does not invent an initial point for old or empty responses', () => {
    expect(withOosInitialEquity(points, undefined)).toEqual(points)
    expect(withOosInitialEquity([], { date: '2024-08-21', equity: 1_000_000 })).toEqual([])
  })
})
