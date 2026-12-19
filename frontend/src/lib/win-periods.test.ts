import { describe, expect, it } from 'vitest'

import { readWinPeriods } from './win-periods'

const table = {
  win_periods: {
    D: { wins: 112, periods: 240, benchmark: { wins: 120, periods: 240 } },
    W: { wins: 28, periods: 49, benchmark: null },
    M: { wins: 0, periods: 2, benchmark: null },
    Q: null,
    Y: { wins: 'all', periods: 1, benchmark: null },
  },
}

describe('the share of calendar periods that made money', () => {
  // A length that states no reading, and one whose counts do not read, add no row.
  it('reads each length that states counts as a share beside the count', () => {
    expect(readWinPeriods(table)).toEqual([
      { length: '日', win: '46.7% (112 / 240)', benchmarkWin: '50.0% (120 / 240)' },
      { length: '周', win: '57.1% (28 / 49)', benchmarkWin: null },
      { length: '月', win: '0.0% (0 / 2)', benchmarkWin: null },
    ])
  })

  it('states nothing for a result that carries no reading', () => {
    expect(readWinPeriods({})).toBeNull()
    expect(readWinPeriods({ win_periods: null })).toBeNull()
    expect(readWinPeriods({ win_periods: { D: null } })).toBeNull()
  })
})
