import { describe, expect, it } from 'vitest'

import { readPeriodExtremes } from './period-extremes'

const table = {
  period_extremes: {
    D: { best: 0.0123, best_period: '2025-01-03', worst: -0.0201, worst_period: '2025-02-28', benchmark: null },
    W: {
      best: 0.03,
      best_period: '2025-W01',
      worst: -0.0485,
      worst_period: '2025-W05',
      benchmark: {
        best: 0.011,
        best_period: '2025-W02',
        worst: -0.0119,
        worst_period: '2025-W05',
      },
    },
    M: null,
    Q: { best: 0.028, best_period: '2025Q1', worst: -0.028, worst_period: '2025Q1', benchmark: null },
    Y: { best: -0.02, best_period: '2025', worst: null, worst_period: '2025', benchmark: null },
  },
}

describe('the best and the worst calendar period', () => {
  // A month the run never covers whole and a year without its worst state no row.
  it('reads each length that states a reading with the slot it fell in', () => {
    expect(readPeriodExtremes(table)).toEqual([
      {
        length: 'Day',
        best: '+1.23% (2025-01-03)',
        worst: '-2.01% (2025-02-28)',
        benchmarkBest: null,
        benchmarkWorst: null,
      },
      {
        length: 'Week',
        best: '+3.00% (2025-W01)',
        worst: '-4.85% (2025-W05)',
        benchmarkBest: '+1.10% (2025-W02)',
        benchmarkWorst: '-1.19% (2025-W05)',
      },
      {
        length: 'Quarter',
        best: '+2.80% (2025Q1)',
        worst: '-2.80% (2025Q1)',
        benchmarkBest: null,
        benchmarkWorst: null,
      },
    ])
  })

  it('reads nothing from a result that states no table or none that holds', () => {
    expect(readPeriodExtremes({})).toBeNull()
    expect(readPeriodExtremes({ period_extremes: null })).toBeNull()
    expect(readPeriodExtremes({ period_extremes: { D: null, W: {}, M: { best: 0.1 } } })).toBeNull()
    expect(readPeriodExtremes({ period_extremes: { W: { best: 'x', worst: -0.1 } } })).toBeNull()
  })
})
