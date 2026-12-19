import { describe, expect, it } from 'vitest'
import { multipleTestingVerdict, readMultipleTesting } from './multiple-testing'

function block(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    alpha: 0.05,
    method: 'bonferroni',
    factors: 2,
    tests: 3,
    pairs: 4,
    unread: 1,
    p_threshold: 0.01666667,
    conventional_t: 2,
    hlz_t: 3,
    cleared: 1,
    rows: [
      { factor: 'a', horizon: 5, t_stat_nw: 4.25, p_value: 2.1e-5, p_adjusted: 6.4e-5, significant: true },
      { factor: 'a', horizon: 20, t_stat_nw: 0.8, p_value: 0.42, p_adjusted: 1, significant: false },
      { factor: 'b', horizon: 5, t_stat_nw: -2.4, p_value: 0.016, p_adjusted: 0.049, significant: false },
    ],
    ...overrides,
  }
}

describe('readMultipleTesting', () => {
  it('reads the counts and the valid rows', () => {
    const reading = readMultipleTesting({ multiple_testing: block() })

    expect(reading).not.toBeNull()
    expect(reading?.tests).toBe(3)
    expect(reading?.unread).toBe(1)
    expect(reading?.factors).toBe(2)
    expect(reading?.cleared).toBe(1)
    expect(reading?.pThreshold).toBeCloseTo(0.05 / 3, 6)
    expect(reading?.rows.map((row) => [row.factor, row.horizon, row.significant])).toEqual([
      ['a', 5, true],
      ['a', 20, false],
      ['b', 5, false],
    ])
  })

  it('returns null when the result states no reading', () => {
    expect(readMultipleTesting({ tearsheets: {} })).toBeNull()
    expect(readMultipleTesting(null)).toBeNull()
  })

  it('returns null when no test read', () => {
    expect(readMultipleTesting({ multiple_testing: block({ tests: 0, cleared: 0, p_threshold: null, rows: [] }) })).toBeNull()
  })

  it('returns null when the result counts no test, whatever its rows say', () => {
    expect(
      readMultipleTesting({ multiple_testing: block({ tests: 0, cleared: 0, p_threshold: null }) })
    ).toBeNull()
  })

  it('leaves out a row that does not read, and returns null when none does', () => {
    const unreadable = [{ factor: 'a', horizon: 5 }, { factor: 'a', horizon: '20', t_stat_nw: 1, significant: true }]
    const readable = { factor: 'a', horizon: 20, t_stat_nw: 1, significant: false }

    expect(readMultipleTesting({ multiple_testing: block({ rows: [...unreadable, readable] }) })?.rows).toEqual([
      { factor: 'a', horizon: 20, tStat: 1, significant: false },
    ])
    expect(readMultipleTesting({ multiple_testing: block({ rows: unreadable }) })).toBeNull()
  })

  it('reads an inverse factor by the size of its t-statistic', () => {
    const reading = readMultipleTesting({ multiple_testing: block() })

    const verdict = multipleTestingVerdict(reading!)

    expect(verdict).toContain('1 of 3 tests hold at the family-wise rate')
    expect(verdict).toContain('1 of 4 factor and horizon pairs read no t-statistic')
    expect(verdict).toContain('2 are at or past 2.0, the single-test convention')
    expect(verdict).toContain('1 at or past 3.0')
    expect(verdict).toContain('not the factors tried on earlier runs')
  })
})
