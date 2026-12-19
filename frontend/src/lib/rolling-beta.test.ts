import { describe, expect, it } from 'vitest'
import { buildRollingBeta, ROLLING_BETA_WINDOWS } from './rolling-beta'

const curve = (pairs: Array<[number, number]>) =>
  pairs.map(([equity, benchmark], i) => ({
    date: `2024-01-${String(i + 1).padStart(2, '0')}`,
    equity,
    benchmark,
  }))

describe('buildRollingBeta', () => {
  it('reads each window as the run reads its whole beta', () => {
    // Returns 1 % and 2 % against 0.5 % and 1 %: twice the move, beta 2.
    const points = buildRollingBeta(
      curve([
        [100, 100],
        [101, 100.5],
        [103.02, 101.505],
      ]),
      2,
    )
    expect(points.map((point) => point.date)).toEqual(['2024-01-03'])
    expect(points[0].beta).toBeCloseTo(2, 5)
  })

  it('is signed and leaves out a window whose benchmark does not move', () => {
    expect(buildRollingBeta(curve([[100, 100], [101, 100], [102, 100]]), 2)).toEqual([])
    const against = buildRollingBeta(
      curve([
        [100, 100],
        [99.5, 100.5],
        [98.505, 101.505],
      ]),
      2,
    )
    expect(against[0].beta).toBeCloseTo(-1, 5)
  })

  it('reads only the bars the two curves share', () => {
    const partial = buildRollingBeta(
      [
        { date: '2024-01-01', equity: 100, benchmark: 100 },
        { date: '2024-01-02', equity: 101 },
        { date: '2024-01-03', equity: 103.02, benchmark: 101.505 },
      ],
      2,
    )
    expect(partial).toEqual([])
    const joined = buildRollingBeta(
      [
        { date: '2024-01-01', equity: 100 },
        { date: '2024-01-02', equity: 100, benchmark: 100 },
        { date: '2024-01-03', equity: 101, benchmark: 100.5 },
        { date: '2024-01-04', equity: 103.02, benchmark: 101.505 },
      ],
      2,
    )
    expect(joined.map((point) => point.date)).toEqual(['2024-01-04'])
    expect(joined[0].beta).toBeCloseTo(2, 5)
  })

  it('states nothing until a whole window of returns is in', () => {
    expect(buildRollingBeta([], 2)).toEqual([])
    expect(buildRollingBeta(curve([[100, 100], [101, 100.5]]), 2)).toEqual([])
  })

  it('keeps the two windows at half and a whole trading year', () => {
    expect(ROLLING_BETA_WINDOWS).toEqual([126, 252])
    const long = curve(Array.from({ length: 128 }, (_, i) => [100 * 1.001 ** i, 100 * 1.0005 ** i]))
    expect(buildRollingBeta(long, 126)).toHaveLength(2)
    expect(buildRollingBeta(long, 252)).toEqual([])
  })
})
