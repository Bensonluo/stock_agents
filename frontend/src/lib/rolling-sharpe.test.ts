import { describe, expect, it } from 'vitest'
import { buildRollingSharpe, ROLLING_SHARPE_WINDOW } from './rolling-sharpe'

const equity = (values: number[], startDay = 1) =>
  values.map((value, i) => ({
    date: `2024-01-${String(startDay + i).padStart(2, '0')}`,
    equity: value,
  }))

describe('buildRollingSharpe', () => {
  it('reads each window of bars as the run reads its whole Sharpe', () => {
    // Returns 1 %, 2 %, 3 %: a two-bar window has sample standard deviation
    // 0.7071 % whatever its mean, so the first window (mean 1.5 %) reads 2.1213
    // before annualizing and the second (mean 2.5 %) 3.5355.
    const points = buildRollingSharpe(equity([100, 101, 103.02, 106.1106]), 2)
    expect(points).toHaveLength(2)
    expect(points.map((point) => point.date)).toEqual(['2024-01-03', '2024-01-04'])
    expect(points[0].sharpe).toBeCloseTo(2.1213 * Math.sqrt(252), 3)
    expect(points[1].sharpe).toBeCloseTo(3.5355 * Math.sqrt(252), 2)
  })

  it('is signed and leaves out a window whose returns do not move', () => {
    expect(buildRollingSharpe(equity([100, 100, 100, 100]), 2)).toEqual([])
    // Up a tenth, down a tenth of that: +10 % then -10 %, mean exactly zero
    // (the level does not come back, the arithmetic mean is what the ratio reads).
    const even = buildRollingSharpe(equity([100, 110, 99]), 2)
    expect(even[0].sharpe).toBeCloseTo(0, 9)
    const down = buildRollingSharpe(equity([100, 100.5, 100.4, 100.3]), 2)
    // +0.5 % then two slips: the last two returns share one sign, below zero.
    expect(down[1].sharpe).toBeLessThan(0)
  })

  it('states nothing until a whole window of returns is in', () => {
    expect(buildRollingSharpe(equity([100, 101]), 2)).toEqual([])
    expect(buildRollingSharpe([], ROLLING_SHARPE_WINDOW)).toEqual([])
    expect(buildRollingSharpe(equity([100, 101, 100]), 2)).toHaveLength(1)
  })

  it('keeps the default window at half a trading year', () => {
    expect(ROLLING_SHARPE_WINDOW).toBe(126)
    const long = equity(Array.from({ length: 128 }, (_, i) => 100 * 1.001 ** i))
    expect(buildRollingSharpe(long)).toHaveLength(2)
  })

  it('passes over a bar without a usable close', () => {
    const broken = [...equity([100, 101, 103.02, 106.1106]), { date: '2024-01-05', equity: Number.NaN }]
    expect(buildRollingSharpe(broken, 2)).toHaveLength(2)
  })

  it('reads the benchmark on the same windows when the curve carries one', () => {
    // A benchmark that makes the same returns reads the same Sharpe.
    const base = [100, 101, 103.02, 106.1106]
    const points = base.map((equity, i) => ({
      date: `2024-01-0${i + 1}`,
      equity,
      benchmark: equity * 2,
    }))
    const read = buildRollingSharpe(points, 2)
    expect(read.map((point) => point.benchmarkSharpe)).toEqual(read.map((point) => point.sharpe))

    // A benchmark that does not move has no Sharpe; the run's reading stands alone.
    const flat = buildRollingSharpe(
      base.map((equity, i) => ({ date: `2024-01-0${i + 1}`, equity, benchmark: 100 })),
      2,
    )
    expect(flat.map((point) => point.sharpe).length).toBe(2)
    expect(flat.every((point) => point.benchmarkSharpe === undefined)).toBe(true)
  })
})
