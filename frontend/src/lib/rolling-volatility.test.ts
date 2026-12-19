import { describe, expect, it } from 'vitest'

import { buildRollingVolatility, ROLLING_VOLATILITY_WINDOW } from './rolling-volatility'

const equity = (values: number[], benchmarks: number[] = []) =>
  values.map((value, i) => ({
    date: `2024-01-0${i + 1}`,
    equity: value,
    benchmark: benchmarks[i],
  }))

describe('buildRollingVolatility', () => {
  it('reads each window of bars as the run reads its whole volatility', () => {
    // Returns 1 %, 2 %, 3 %: a two-bar window has sample standard deviation
    // 0.7071 % whatever its mean, so both windows read 0.7071 % a bar.
    const points = buildRollingVolatility(equity([100, 101, 103.02, 106.1106]), 2)
    expect(points.map((point) => point.date)).toEqual(['2024-01-03', '2024-01-04'])
    for (const point of points) expect(point.vol).toBeCloseTo(0.0070711 * Math.sqrt(252), 5)
  })

  it('keeps a window whose returns do not move, read as no volatility', () => {
    // The Sharpe leaves such a window out; a volatility of zero is a reading.
    expect(buildRollingVolatility(equity([100, 100, 100, 100]), 2).map((point) => point.vol)).toEqual([0, 0])
  })

  it('states nothing until a whole window of returns is in', () => {
    expect(buildRollingVolatility(equity([100, 101]), 2)).toEqual([])
    expect(buildRollingVolatility([], ROLLING_VOLATILITY_WINDOW)).toEqual([])
  })

  it('keeps the default window at half a trading year', () => {
    expect(ROLLING_VOLATILITY_WINDOW).toBe(126)
  })
})
