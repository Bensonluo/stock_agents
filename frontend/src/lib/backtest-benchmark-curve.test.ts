import { describe, expect, it } from 'vitest'
import { mergeBenchmarkCurve } from './backtest-benchmark-curve'

describe('mergeBenchmarkCurve', () => {
  it('sets the benchmark on the run date it was marked at', () => {
    expect(
      mergeBenchmarkCurve(
        [
          { date: '2024-01-02', value: 10000 },
          { date: '2024-01-03', value: 10100 },
          { date: '2024-01-04', value: 10200 },
        ],
        [
          { date: '2024-01-02', value: 10000 },
          { date: '2024-01-04', value: 10300 },
          { date: '2024-01-05', value: 10400 },
        ],
      ),
    ).toEqual([
      { date: '2024-01-02', value: 10000, benchmark: 10000 },
      { date: '2024-01-03', value: 10100, benchmark: undefined },
      { date: '2024-01-04', value: 10200, benchmark: 10300 },
    ])
  })

  it('adds nothing when the result states no benchmark path', () => {
    expect(mergeBenchmarkCurve([{ date: '2024-01-02', value: 1 }], null)).toEqual([
      { date: '2024-01-02', value: 1, benchmark: undefined },
    ])
    expect(mergeBenchmarkCurve([], [{ date: '2024-01-02', value: 1 }])).toEqual([])
  })
})
