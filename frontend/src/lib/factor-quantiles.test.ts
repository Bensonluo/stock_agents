import { describe, expect, it } from 'vitest'
import { buildFactorQuantiles } from './factor-quantiles'

const q = (n: number) => ({
  periods: 240,
  mean_returns: Object.fromEntries(Array.from({ length: n }, (_, i) => [`Q${i + 1}`, (i - 2) * 0.01])),
  long_short_mean: 0.04,
  long_short_t_stat: 2.3,
  monotonicity: 1,
})
const sheet = (name: string) => ({
  factor_name: name,
  horizons: { '5': { quantiles: q(5) }, '10': { quantiles: { periods: 0, mean_returns: {}, long_short_mean: null, long_short_t_stat: null, monotonicity: null } } },
})

describe('buildFactorQuantiles', () => {
  it('lays one row per quantile with every factor beside it, and the long-short spread last', () => {
    const reading = buildFactorQuantiles({ tearsheets: { a: sheet('a'), b: sheet('b') } }, '5')!
    expect(reading.factors).toEqual(['a', 'b'])
    expect(reading.quantiles).toEqual([
      { label: 'Q1', cells: [-0.02, -0.02] },
      { label: 'Q2', cells: [-0.01, -0.01] },
      { label: 'Q3', cells: [0, 0] },
      { label: 'Q4', cells: [0.01, 0.01] },
      { label: 'Q5', cells: [0.02, 0.02] },
    ])
    expect(reading.spread).toEqual([{ mean: 0.04, tStat: 2.3 }, { mean: 0.04, tStat: 2.3 }])
    expect(reading.horizon).toBe('5')
    expect(reading.periods).toBe(240)
  })

  it('reads null when nothing is stated, or every factor reads no period', () => {
    expect(buildFactorQuantiles({}, '5')).toBeNull()
    expect(buildFactorQuantiles({ tearsheets: { a: { factor_name: 'a' } } }, '5')).toBeNull()
    expect(buildFactorQuantiles({ tearsheets: { a: sheet('a') } }, '10')).toBeNull()
  })

  it('falls back to the shortest horizon a factor states and pads a factor with fewer quantiles', () => {
    const short = { factor_name: 'b', horizons: { '5': { quantiles: q(3) } } }
    const reading = buildFactorQuantiles({ tearsheets: { a: sheet('a'), ...{ b: short } } }, '20')!
    expect(reading.horizon).toBe('5')
    expect(reading.quantiles).toHaveLength(5)
    expect(reading.quantiles[4].cells).toEqual([0.02, null])
  })
})
